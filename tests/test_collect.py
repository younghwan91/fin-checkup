"""증분 수집 (collect.py) — 빈 곳만, 예산 안에서, 멈춰도 받은 건 남긴다.

Actions 가 매일 같은 인증키로 돌린다. 예산을 넘기거나 020 뒤에도 계속 때리면 그날 로컬·Pages 의
호출까지 막히고, 빈 응답을 매번 다시 물으면 예산이 '없는 회사' 에 다 쓰인다.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime, timedelta

import httpx
import pytest
import respx

from fin_checkup.cli import main
from fin_checkup.collect import STOP_BUDGET, STOP_ERRORS, STOP_QUOTA, STOP_TIME, collect
from fin_checkup.config import Settings, settings
from fin_checkup.models import (
    AccountLine,
    Company,
    CorpCode,
    FsDiv,
    Market,
    RawStatements,
    ReportCode,
)
from fin_checkup.service import CallBudgetExhausted, CheckupService
from fin_checkup.storage import Cache

BASE = "https://opendart.fss.or.kr/api"
STATEMENTS = f"{BASE}/fnlttSinglAcntAll.json"
MULTI = f"{BASE}/fnlttMultiAcnt.json"
COMPANY = f"{BASE}/company.json"
CORP_CODES = f"{BASE}/corpCode.xml"
OFF_SEASON = date(2026, 11, 22)
IN_SEASON = date(2026, 4, 10)

FOUND = {
    "status": "000",
    "list": [
        {
            "sj_div": "IS",
            "account_id": "ifrs-full_Revenue",
            "account_nm": "매출액",
            "thstrm_amount": "2,000",
            "ord": "1",
        }
    ],
}
NO_DATA = {"status": "013", "message": "조회된 데이타가 없습니다."}
QUOTA = {"status": "020", "message": "요청 제한을 초과하였습니다."}
BAD_KEY = {"status": "010", "message": "등록되지 않은 키입니다."}
#: 재시도 대상(800·900·901)도 인증키 문제(010·011·012·101)도 아닌 오류.
BROKEN = {"status": "100", "message": "필드의 부적절한 값입니다."}


def profile(name: str, cls: str = "K") -> httpx.Response:
    """기업개황 성공 응답 — `corp_cls` 가 시장 구분 (Y 코스피·K 코스닥·N 코넥스·E 기타)."""
    return httpx.Response(200, json={"status": "000", "corp_name": name, "corp_cls": cls})


@pytest.fixture(autouse=True)
def no_quarter_step(monkeypatch):
    """이 파일은 사업보고서 수집만 본다. 분기 주요계정 단계(호출 수가 달라진다)는 test_quarter.py 가 본다."""
    monkeypatch.setattr("fin_checkup.collect.interim_targets", lambda today: [])


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "collect.duckdb") as c:
        yield c


def corp(i: int) -> CorpCode:
    return CorpCode(corp_code=f"{i:08d}", corp_name=f"회사{i}", stock_code=f"{i:06d}")


def seed(cache: Cache, listed: int, delisted: int = 0) -> list[CorpCode]:
    corps = [corp(i) for i in range(listed + delisted)]
    cache.save_corp_codes(corps)
    for n, c in enumerate(corps):
        market = Market.KOSPI if n < listed else Market.OTHER
        cache.save_company(
            Company(corp_code=c.corp_code, corp_name=c.corp_name, stock_code=c.stock_code, market=market)
        )
    return corps[:listed]


def raw(c: CorpCode, year: int) -> RawStatements:
    return RawStatements(
        corp_code=c.corp_code,
        bsns_year=year,
        reprt_code=ReportCode.ANNUAL,
        fs_div=FsDiv.CFS,
        lines=[
            AccountLine(
                sj_div="IS", account_id="ifrs-full_Revenue", account_nm="매출액", thstrm_amount=1.0, ord=1
            )
        ],
    )


def age_misses(cache: Cache, days: float) -> None:
    cache.conn.execute("UPDATE fetch_misses SET fetched_at = ?", [datetime.now() - timedelta(days=days)])


def stale_corp_codes(cache: Cache) -> None:
    cache.conn.execute("UPDATE corp_codes SET fetched_at = ?", [datetime.now() - timedelta(days=30)])


@pytest.fixture
def two_quarters(monkeypatch):
    monkeypatch.setattr(
        "fin_checkup.collect.interim_targets",
        lambda today: [(2026, ReportCode.Q3), (2026, ReportCode.HALF)],
    )


@respx.mock
async def test_fetches_only_missing_listed_pairs(cache, test_settings: Settings):
    a, b = seed(cache, listed=2, delisted=1)
    cache.save_statements(raw(a, 2025))
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025, 2024], today=OFF_SEASON, progress=lambda _: None
    )

    # 상장사 2곳 × 2년 = 4조합 중 a·2025 는 이미 있다. 상장폐지 회사는 묻지 않는다.
    assert summary.listed == 2
    assert summary.missing == 3
    assert summary.fetched == 3
    assert route.call_count == 3 == summary.calls
    asked = {(r.request.url.params["corp_code"], r.request.url.params["bsns_year"]) for r in route.calls}
    assert asked == {(b.corp_code, "2025"), (a.corp_code, "2024"), (b.corp_code, "2024")}
    assert summary.stopped is None and summary.remaining == 0
    assert summary.new_data and summary.changed


@respx.mock
async def test_known_miss_within_ttl_is_skipped(cache, test_settings: Settings):
    (a,) = seed(cache, listed=1)
    for fs in (FsDiv.CFS, FsDiv.OFS):
        cache.record_miss(a.corp_code, 2025, ReportCode.ANNUAL, fs)
    age_misses(cache, days=5)
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=NO_DATA))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert route.call_count == 0
    assert summary.skipped == 1 and summary.missing == 1
    assert summary.miss_ttl_days == 30
    assert not summary.changed, "아무것도 묻지 않았으면 스냅샷을 새로 올릴 이유가 없다"


@respx.mock
async def test_filing_season_rechecks_misses_after_three_days(cache, test_settings: Settings):
    (a,) = seed(cache, listed=1)
    for fs in (FsDiv.CFS, FsDiv.OFS):
        cache.record_miss(a.corp_code, 2025, ReportCode.ANNUAL, fs)
    age_misses(cache, days=5)
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=IN_SEASON, progress=lambda _: None
    )

    assert summary.miss_ttl_days == 3
    assert route.call_count == 1
    assert summary.fetched == 1 and summary.skipped == 0


async def test_miss_ttl_settings_are_configurable(cache):
    s = Settings(dart_api_key="k", miss_ttl_days=10, miss_ttl_season_days=1)
    service = CheckupService(cache, s)
    assert service.miss_ttl(OFF_SEASON) == timedelta(days=10)
    assert service.miss_ttl(IN_SEASON) == timedelta(days=1)


@respx.mock
async def test_stops_before_the_budget_and_keeps_what_was_saved(cache, test_settings: Settings):
    seed(cache, listed=3)
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=NO_DATA))

    # 조합 하나에 CFS·OFS 2건. 5건이면 두 조합까지 — 세 번째는 시작하지 않는다.
    summary = await collect(
        cache, test_settings, budget=5, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_BUDGET
    assert route.call_count == 4 == summary.calls
    assert summary.empty == 2 and summary.remaining == 1
    assert summary.changed and not summary.new_data, "빈 응답 기록도 남긴다 — 안 남기면 내일 또 묻는다"
    assert cache.conn.execute("SELECT count(*) FROM fetch_misses").fetchone()[0] == 4


@respx.mock
async def test_budget_counts_todays_calls_against_the_daily_quota(cache):
    s = Settings(dart_api_key="test-key-0123456789", dart_min_delay=0.0, dart_daily_quota=10)
    seed(cache, listed=3)
    for _ in range(7):
        cache.record_dart_call("fnlttSinglAcntAll.json", OFF_SEASON.isoformat())
    respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=NO_DATA))

    summary = await collect(cache, s, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None)

    assert summary.budget == 3
    assert summary.calls == 2 and summary.stopped == STOP_BUDGET


@respx.mock
async def test_quota_020_stops_without_retry(cache, test_settings: Settings):
    a, b, c = seed(cache, listed=3)
    route = respx.get(STATEMENTS).mock(
        side_effect=[httpx.Response(200, json=FOUND), httpx.Response(200, json=QUOTA)]
    )

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_QUOTA
    assert route.call_count == 2, "020 뒤엔 한 건도 더 보내지 않는다"
    assert summary.fetched == 1 and summary.remaining == 2
    assert cache.get_statements(a.corp_code, 2025) is not None


@respx.mock
async def test_new_listing_gets_company_profile_first(cache, test_settings: Settings):
    seed(cache, listed=0)
    new, gone = corp(1), corp(2)
    cache.save_corp_codes([new, gone])
    respx.get(COMPANY, params={"corp_code": new.corp_code}).mock(
        return_value=profile("회사1")
    )
    respx.get(COMPANY, params={"corp_code": gone.corp_code}).mock(
        return_value=profile("회사2", "E")
    )
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.companies == 2
    assert summary.listed == 1
    assert [r.request.url.params["corp_code"] for r in stmts.calls] == [new.corp_code]
    assert summary.calls == 3


def corp_code_zip() -> bytes:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><result>'
        "<list><corp_code>00000000</corp_code><corp_name>회사0</corp_name>"
        "<stock_code>000000</stock_code><modify_date>20260101</modify_date></list></result>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", xml.encode("utf-8"))
    return buf.getvalue()


@respx.mock
async def test_refreshes_stale_corp_codes_within_budget(cache, test_settings: Settings):
    seed(cache, listed=1)
    stale_corp_codes(cache)
    sync = respx.get(CORP_CODES).mock(return_value=httpx.Response(200, content=corp_code_zip()))
    respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert sync.call_count == 1
    assert summary.corp_codes_refreshed == 1
    assert summary.calls == 2


@respx.mock
async def test_bad_key_stops_at_first_error(cache, test_settings: Settings):
    seed(cache, listed=3)
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=BAD_KEY))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_ERRORS
    assert route.call_count == 1 and summary.failed == 1


async def test_time_limit_stops_between_pairs(cache, test_settings: Settings):
    seed(cache, listed=2)
    ticks = iter([0.0, 100.0])
    with respx.mock:
        summary = await collect(
            cache,
            test_settings,
            budget=100,
            years=[2025],
            today=OFF_SEASON,
            max_seconds=10,
            clock=lambda: next(ticks),
            progress=lambda _: None,
        )
    assert summary.stopped == STOP_TIME and summary.calls == 0 and summary.remaining == 2


def ticking(*times: float):
    """앞의 값들을 차례로 돌려주고, 다 쓰면 마지막 값을 계속 돌려주는 가짜 시계."""
    it = iter(times)
    last = [0.0]

    def clock() -> float:
        last[0] = next(it, last[0])
        return last[0]

    return clock


async def test_time_limit_stops_in_the_company_step(cache, test_settings: Settings):
    """시장을 모르는 회사가 많아도 개황 호출 사이에서 시간을 본다 (#186)."""
    seed(cache, listed=0)
    cache.save_corp_codes([corp(1), corp(2), corp(3)])
    with respx.mock:
        company = respx.get(COMPANY).mock(
            return_value=profile("회사")
        )
        stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))
        summary = await collect(
            cache, test_settings, budget=100, years=[2025], today=OFF_SEASON,
            max_seconds=10, clock=ticking(0.0, 0.0, 100.0), progress=lambda _: None,
        )
    assert summary.stopped == STOP_TIME
    assert company.call_count == 1, "시간이 다 된 뒤엔 개황을 더 묻지 않는다"
    assert stmts.call_count == 0
    assert summary.remaining == 1, "받은 상장사 1곳의 재무가 남았다 — '남음 0' 이 아니다"


async def test_time_limit_stops_in_the_quarter_step(cache, test_settings: Settings, two_quarters):
    """분기 배치 사이에서도 시간을 보고, 멈춰도 남은 연간 조합을 센다 (#186)."""
    seed(cache, listed=2)
    with respx.mock:
        multi = respx.get(MULTI).mock(return_value=httpx.Response(200, json=NO_DATA))
        stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))
        summary = await collect(
            cache, test_settings, budget=100, years=[2025], today=OFF_SEASON,
            max_seconds=10, clock=ticking(0.0, 0.0, 100.0), progress=lambda _: None,
        )
    assert summary.stopped == STOP_TIME
    assert multi.call_count == 1, "두 번째 분기 배치는 보내지 않는다"
    assert stmts.call_count == 0
    assert summary.missing == 2 and summary.remaining == 2


@respx.mock
async def test_call_limit_blocks_the_request_itself(cache, test_settings: Settings):
    """사전 계산이 빗나가도(재시도 등) 예산을 넘는 요청은 보내지 않는다."""
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=NO_DATA))
    service = CheckupService(cache, test_settings)
    service.call_limit = 1
    with pytest.raises(CallBudgetExhausted):
        await service.get_financials("00000001", 2025)
    assert route.call_count == 1


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    path = tmp_path / "cli.duckdb"
    monkeypatch.setattr(settings, "fin_checkup_db_path", path)
    monkeypatch.setattr(settings, "dart_api_key", "test-key-0123456789")
    monkeypatch.setattr(settings, "dart_min_delay", 0.0)
    with Cache(path) as c:
        seed(c, listed=2)
    return path


@respx.mock
def test_cli_prints_machine_readable_summary_without_key(cli_db, tmp_path, capsys):
    respx.get(STATEMENTS).mock(side_effect=[httpx.Response(200, json=FOUND), httpx.Response(200, json=QUOTA)])
    out = tmp_path / "out" / "summary.json"

    code = main(["collect", "--budget", "50", "--years", "2025", "--summary-json", str(out)])

    assert code == 0, "020 으로 멈춰도 받은 건 남았으니 실패가 아니다"
    printed = capsys.readouterr().out
    assert "test-key-0123456789" not in printed
    last = printed.strip().splitlines()[-1]
    assert last.startswith("collect-summary ")
    data = json.loads(last.removeprefix("collect-summary "))
    assert data == json.loads(out.read_text(encoding="utf-8"))
    assert data["stopped"] == "quota" and data["fetched"] == 1 and data["calls"] == 2
    assert {"fetched", "missing", "empty", "skipped", "calls", "budget", "new_data", "changed"} <= set(data)


@respx.mock
def test_cli_exits_nonzero_when_errors_stop_collection(cli_db, capsys):
    respx.get(STATEMENTS).mock(
        return_value=httpx.Response(200, json={"status": "011", "message": "사용할 수 없는 키입니다."})
    )
    assert main(["collect", "--budget", "50", "--years", "2025"]) == 1
    assert "test-key-0123456789" not in capsys.readouterr().out


@respx.mock
async def test_one_connection_pool_serves_the_whole_run(cache, test_settings: Settings, monkeypatch):
    """회사·연도마다 새 연결(TCP·TLS)을 맺으면 하루 12,000건 수집에서 핸드셰이크에만 수십 분이 간다."""
    seed(cache, listed=3)
    respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))
    made: list[int] = []
    real_client = httpx.AsyncClient

    class CountingClient(real_client):
        def __init__(self, *args, **kwargs):
            made.append(1)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", CountingClient)
    summary = await collect(
        cache, test_settings, budget=100, years=[2025, 2024], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.fetched == 6
    assert len(made) == 1


@respx.mock
async def test_one_html_response_fails_only_that_pair(cache, test_settings: Settings):
    """DART 가 한 조합에만 점검 HTML 을 200 으로 돌려줘도 수집은 다음 조합으로 넘어간다 (#182)."""
    a, b, c = seed(cache, listed=3)

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.params["corp_code"] == b.corp_code:
            return httpx.Response(200, text="<html>점검 중</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, json=FOUND)

    respx.get(STATEMENTS).mock(side_effect=responder)
    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.failed == 1
    assert summary.fetched == 2
    assert summary.stopped is None
    assert cache.corp_codes_with_statements(2025) == {a.corp_code, c.corp_code}


# ── 멈춤·오류 규약 (단계마다 같은 규약을 쓴다) ─────────────────────────────

def failing_for(*bad: CorpCode):
    codes = {c.corp_code for c in bad}

    def responder(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=BROKEN if request.url.params["corp_code"] in codes else FOUND)

    return responder


@respx.mock
async def test_five_errors_in_a_row_stop_the_run(cache, test_settings: Settings):
    seed(cache, listed=8)
    route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=BROKEN))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_ERRORS
    assert route.call_count == 5 == summary.failed
    assert summary.missing == 8 and summary.remaining == 3
    assert len(summary.errors) == 5


@respx.mock
async def test_a_success_resets_the_error_count(cache, test_settings: Settings):
    corps = seed(cache, listed=10)
    bad = [*corps[0:4], *corps[5:9]]
    respx.get(STATEMENTS).mock(side_effect=failing_for(*bad))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped is None
    assert summary.failed == 8 and summary.fetched == 2 and summary.remaining == 0


@respx.mock
async def test_corp_code_refresh_failure_keeps_going_and_counts_toward_the_error_limit(
    cache, test_settings: Settings
):
    seed(cache, listed=8)
    stale_corp_codes(cache)
    sync = respx.get(CORP_CODES).mock(return_value=httpx.Response(200, json=BROKEN))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=BROKEN))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    # 매핑 갱신 실패 1 + 재무 실패 4 = 연달아 5번.
    assert sync.call_count == 1 and summary.corp_codes_refreshed == 0
    assert summary.listed == 8, "갱신이 실패해도 가진 목록으로 계속한다"
    assert stmts.call_count == 4
    assert summary.failed == 5 and summary.stopped == STOP_ERRORS
    assert summary.errors[0].startswith("corp_code 갱신: DartError ")


@respx.mock
async def test_corp_code_refresh_with_a_bad_key_stops_before_anything_else(cache, test_settings: Settings):
    seed(cache, listed=2)
    stale_corp_codes(cache)
    respx.get(CORP_CODES).mock(return_value=httpx.Response(200, json=BAD_KEY))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_ERRORS and summary.failed == 1 and summary.calls == 1
    assert stmts.call_count == 0
    assert summary.listed == 0 and summary.missing == 0, "목록을 세기 전에 돌아간다"


@respx.mock
async def test_corp_code_refresh_quota_stops_the_run(cache, test_settings: Settings):
    seed(cache, listed=2)
    stale_corp_codes(cache)
    respx.get(CORP_CODES).mock(return_value=httpx.Response(200, json=QUOTA))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_QUOTA and summary.failed == 0 and summary.calls == 1
    assert stmts.call_count == 0


@respx.mock
async def test_company_profile_failure_skips_only_that_company(cache, test_settings: Settings):
    seed(cache, listed=0)
    broken, new = corp(1), corp(2)
    cache.save_corp_codes([broken, new])
    respx.get(COMPANY, params={"corp_code": broken.corp_code}).mock(
        return_value=httpx.Response(200, json=BROKEN)
    )
    respx.get(COMPANY, params={"corp_code": new.corp_code}).mock(
        return_value=profile("회사2")
    )
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped is None
    assert summary.failed == 1 and summary.companies == 1 and summary.listed == 1
    assert summary.errors == ["회사1 기업개황: DartError [100] 필드의 부적절한 값입니다. (company(00000001))"]
    assert [r.request.url.params["corp_code"] for r in stmts.calls] == [new.corp_code]


@respx.mock
async def test_company_profile_quota_stops_the_run(cache, test_settings: Settings):
    seed(cache, listed=0)
    cache.save_corp_codes([corp(1), corp(2)])
    company = respx.get(COMPANY).mock(return_value=httpx.Response(200, json=QUOTA))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_QUOTA
    assert company.call_count == 1 and stmts.call_count == 0
    assert summary.listed == 0 and summary.missing == 0, "020 은 그 자리에서 끝낸다"


@respx.mock
async def test_budget_stop_in_the_company_step_still_counts_what_is_left(cache, test_settings: Settings):
    seed(cache, listed=0)
    cache.save_corp_codes([corp(1), corp(2)])
    company = respx.get(COMPANY).mock(
        return_value=profile("회사")
    )
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=1, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_BUDGET
    assert company.call_count == 1 == summary.calls and stmts.call_count == 0
    assert summary.companies == 1 and summary.listed == 1, "받은 데까지의 상장사로 남은 조합을 센다"
    assert summary.missing == 1 and summary.remaining == 1


@respx.mock
async def test_limit_looks_at_the_first_companies_only(cache, test_settings: Settings):
    a, b, _ = seed(cache, listed=3)
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, limit=2, progress=lambda _: None
    )

    assert summary.listed == 2 and summary.missing == 2 and summary.fetched == 2
    assert [r.request.url.params["corp_code"] for r in stmts.calls] == [a.corp_code, b.corp_code]


@pytest.fixture
def one_company_a_batch(monkeypatch):
    monkeypatch.setattr("fin_checkup.collect.MULTI_ACCOUNT_BATCH", 1)


@respx.mock
async def test_quarter_batch_failure_moves_on_to_the_next_batch(
    cache, test_settings: Settings, two_quarters, one_company_a_batch
):
    seed(cache, listed=2)
    multi = respx.get(MULTI).mock(
        side_effect=[httpx.Response(200, json=BROKEN), *[httpx.Response(200, json=NO_DATA)] * 3]
    )
    respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert multi.call_count == 4
    assert summary.quarter_reports == ["2026-11014", "2026-11012"]
    assert summary.failed == 1 and summary.stopped is None
    assert summary.errors == [
        "분기 주요계정 2026 3분기보고서: DartError [100] 필드의 부적절한 값입니다. "
        "(key_accounts(1곳,2026,11014))"
    ]
    assert summary.fetched == 2, "분기 실패가 연간 수집을 막지 않는다"
    assert summary.missing == 2 and summary.remaining == 0


@respx.mock
async def test_bad_key_in_the_quarter_step_stops_before_the_next_quarter(
    cache, test_settings: Settings, two_quarters, one_company_a_batch
):
    seed(cache, listed=2)
    multi = respx.get(MULTI).mock(return_value=httpx.Response(200, json=BAD_KEY))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=100, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_ERRORS
    assert multi.call_count == 1 and stmts.call_count == 0
    assert summary.quarter_reports == ["2026-11014"], "멈춘 뒤엔 다음 분기를 묻지 않는다"
    assert summary.missing == 2 and summary.remaining == 2, "분기 실패는 연간 조합을 줄이지 않는다"


@respx.mock
async def test_budget_stop_in_the_quarter_step_skips_the_rest(
    cache, test_settings: Settings, two_quarters, one_company_a_batch
):
    seed(cache, listed=2)
    multi = respx.get(MULTI).mock(return_value=httpx.Response(200, json=NO_DATA))
    stmts = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))

    summary = await collect(
        cache, test_settings, budget=1, years=[2025], today=OFF_SEASON, progress=lambda _: None
    )

    assert summary.stopped == STOP_BUDGET
    assert multi.call_count == 1 and stmts.call_count == 0
    assert summary.quarter_reports == ["2026-11014"], "멈춘 뒤엔 다음 분기를 묻지 않는다"
    assert summary.missing == 2 and summary.remaining == 2


@respx.mock
async def test_progress_lines(cache, test_settings: Settings, monkeypatch):
    """진행 문장은 Actions 로그에 그대로 찍힌다 — 문구와 순서를 고정한다."""
    monkeypatch.setattr("fin_checkup.collect.interim_targets", lambda today: [(2026, ReportCode.Q3)])
    corps = seed(cache, listed=100)
    # 가운데 98곳은 빈 응답 기록이 있어 묻지 않는다 — 첫 회사는 오류, 마지막 회사는 '없음'.
    for c in corps[1:99]:
        for fs in (FsDiv.CFS, FsDiv.OFS):
            cache.record_miss(c.corp_code, 2025, ReportCode.ANNUAL, fs)
    respx.get(MULTI).mock(return_value=httpx.Response(200, json=NO_DATA))

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.params["corp_code"] == corps[0].corp_code:
            # 오류 문장에 인증키가 섞여 와도 가려서 찍는다.
            return httpx.Response(200, json={"status": "100", "message": "bad crtfc_key=test-key-0123456789"})
        return httpx.Response(200, json=NO_DATA)

    respx.get(STATEMENTS).mock(side_effect=responder)
    lines: list[str] = []

    await collect(cache, test_settings, budget=1000, years=[2025], today=OFF_SEASON, progress=lines.append)

    assert lines == [
        "최근 분기 주요계정 2026-11014 — 새로 받은 회사 0곳",
        "상장사 100곳 · 2025년 중 재무 없는 조합 100건 · 예산 1,000건 · 빈 응답 30일 믿음",
        "  !! 회사0 2025: DartError [100] bad crtfc_key=*** (statements(00000000,2025,11011,CFS))",
        "[100/100] 수집 0 · 없음 1 · 건너뜀 98 · 실패 1 · 호출 4",
    ]
