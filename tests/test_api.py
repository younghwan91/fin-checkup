from __future__ import annotations

from datetime import datetime

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from fin_checkup import __version__
from fin_checkup.api import create_app
from fin_checkup.api.app import seconds_until_quota_reset
from fin_checkup.clock import KST
from fin_checkup.config import Settings
from fin_checkup.dart.client import DartError, RateLimitExceeded
from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.models import AccountLine, Company, CorpCode, FsDiv, RawStatements, ReportCode
from fin_checkup.storage import Cache

SAMSUNG = CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930")
KB = CorpCode(corp_code="00105560", corp_name="KB금융", stock_code="105560")


def statements(corp_code: str, year: int, revenue: float) -> RawStatements:
    def ln(sj, aid, nm, amount, order):
        return AccountLine(sj_div=sj, account_id=aid, account_nm=nm, thstrm_amount=amount, ord=order)

    return RawStatements(
        corp_code=corp_code, bsns_year=year, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
        lines=[
            ln("BS", "ifrs-full_Assets", "자산총계", 10000.0, 1),
            ln("BS", "ifrs-full_Liabilities", "부채총계", 4000.0, 2),
            ln("BS", "ifrs-full_Equity", "자본총계", 6000.0, 3),
            ln("IS", "ifrs-full_Revenue", "매출액", revenue, 4),
            ln("IS", "dart_OperatingIncomeLoss", "영업이익", revenue * 0.1, 5),
            ln("IS", "ifrs-full_ProfitLoss", "당기순이익", revenue * 0.08, 6),
        ],
    )


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "api.duckdb") as c:
        c.save_corp_codes([SAMSUNG, KB])
        c.save_company(Company(corp_code=SAMSUNG.corp_code, corp_name="삼성전자",
                               stock_code="005930", industry_code="264"))
        c.save_company(Company(corp_code=KB.corp_code, corp_name="KB금융",
                               stock_code="105560", industry_code="64992"))
        for year, rev in [(2022, 900.0), (2023, 1000.0), (2024, 1200.0)]:
            c.save_statements(statements(SAMSUNG.corp_code, year, rev))
            c.save_statements(statements(KB.corp_code, year, rev))
        yield c


@pytest.fixture
def client(cache, tmp_path):
    settings = Settings(dart_api_key="", fin_checkup_db_path=tmp_path / "api.duckdb")
    app = create_app(settings=settings, cache=cache, run_worker=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def api_key(client) -> str:
    resp = client.post("/accounts", json={"email": "young@example.com"})
    assert resp.status_code == 201
    return resp.json()["api_key"]


def auth(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


# ── 공개 엔드포인트 ───────────────────────────────────────────────


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["corp_codes"] == 2


def test_health_reports_the_worker_is_off_when_not_started(client):
    assert client.get("/health").json()["alerts_worker"] == "off"


def test_worker_is_not_started_without_a_telegram_token(cache, tmp_path):
    # 서버 안에서 콘솔로 찍는 알림은 아무에게도 가지 않는다. 띄우지 않는다.
    settings = Settings(dart_api_key="k", telegram_bot_token="", fin_checkup_db_path=tmp_path / "x")
    app = create_app(settings=settings, cache=cache, run_worker=True)
    with TestClient(app) as c:
        assert c.get("/health").json()["alerts_worker"] == "off"


def test_worker_runs_inside_the_server_and_stops_with_it(cache, tmp_path):
    settings = Settings(
        dart_api_key="k", telegram_bot_token="TOKEN", dart_min_delay=0.0,
        fin_checkup_db_path=tmp_path / "x",
    )
    app = create_app(settings=settings, cache=cache, run_worker=True)
    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://opendart.fss.or.kr/api/list.json").mock(
            return_value=httpx.Response(
                200, json={"status": "000", "total_page": 1, "page_no": 1, "list": []}
            )
        )
        with TestClient(app) as c:
            assert c.get("/health").json()["alerts_worker"] == "running"
            task = app.state.ctx.worker_task
    assert task.cancelled() or task.done(), "서버가 내려가면 워커도 같이 끝나야 한다"


def test_account_creation_returns_the_key_once(client):
    body = client.post("/accounts", json={"email": "a@b.com"}).json()
    assert body["api_key"].startswith("fck_")
    assert "한 번만" in body["warning"]


def test_invalid_email_is_rejected(client):
    assert client.post("/accounts", json={"email": "없음"}).status_code == 422


def test_creating_the_same_account_twice_is_rejected(client):
    """이메일을 검증하지 않으므로 같은 이메일로 다시 만들게 두면 누구나 남의 user_id 에
    묶인 유효한 키를 받아 그 사람의 관심종목을 읽고 지울 수 있었다."""
    first = client.post("/accounts", json={"email": "a@b.com"})
    assert first.status_code == 201
    second = client.post("/accounts", json={"email": "A@B.COM"})
    assert second.status_code == 409
    assert "api_key" not in second.json()
    assert "/me/keys" in second.json()["detail"]


def test_email_is_not_accepted_in_the_query_string(client):
    # 쿼리스트링은 접근 로그에 그대로 남는다. 이메일은 본문으로만 받는다.
    assert client.post("/accounts", params={"email": "a@b.com"}).status_code == 422


def test_additional_keys_require_an_existing_key(client, api_key):
    anonymous = client.post("/me/keys")
    assert anonymous.status_code == 401

    issued = client.post("/me/keys", headers=auth(api_key))
    assert issued.status_code == 201
    new_key = issued.json()["api_key"]
    assert new_key != api_key
    me_old = client.get("/me", headers=auth(api_key)).json()
    me_new = client.get("/me", headers=auth(new_key)).json()
    assert me_old["user_id"] == me_new["user_id"]


# ── 인증 ──────────────────────────────────────────────────────────


def test_protected_endpoints_require_a_key(client):
    for path in ("/me", "/search?q=삼성", "/checkup/005930", "/watchlist"):
        assert client.get(path).status_code == 401


def test_bad_key_is_rejected(client):
    assert client.get("/me", headers=auth("fck_wrong")).status_code == 401


def test_bearer_token_also_works(client, api_key):
    resp = client.get("/me", headers={"Authorization": f"Bearer {api_key}"})
    assert resp.status_code == 200


def test_revoked_key_stops_working(client, cache, api_key):
    from fin_checkup.auth import hash_key

    cache.revoke_api_key(hash_key(api_key))
    assert client.get("/me", headers=auth(api_key)).status_code == 401


# ── 조회 ──────────────────────────────────────────────────────────


def test_me_reports_the_account_only(client, api_key):
    body = client.get("/me", headers=auth(api_key)).json()
    assert body["user_id"]
    assert body["watchlist_count"] == 0
    # 계정 응답은 식별자와 관심종목 수만 담는다.
    assert set(body) == {"user_id", "watchlist_count"}


def test_search(client, api_key):
    body = client.get("/search", params={"q": "삼성"}, headers=auth(api_key)).json()
    assert [h["corp_name"] for h in body] == ["삼성전자"]


def test_checkup_returns_metrics_and_bands(client, api_key):
    body = client.get("/checkup/005930", params={"year": 2024}, headers=auth(api_key)).json()
    assert body["corp_name"] == "삼성전자"
    assert body["sector"] == "general"
    keys = {m["key"] for m in body["metrics"]}
    assert "debt_ratio" in keys and "operating_margin" in keys

    debt = next(m for m in body["metrics"] if m["key"] == "debt_ratio")
    assert debt["band_good"] == 100
    assert debt["higher_is_better"] is False


def test_interest_coverage_source_note_reaches_the_api(client, cache, api_key):
    """금융원가 대체값은 ⚪ 와 그 이유가 응답에 같이 나가야 한다 — 값만 나가면 이자로 읽힌다."""
    raw = statements(SAMSUNG.corp_code, 2024, 1200.0)
    raw.lines.append(AccountLine(sj_div="IS", account_id="ifrs-full_FinanceCosts",
                                 account_nm="금융비용", thstrm_amount=200.0, ord=7))
    cache.save_statements(raw)
    body = client.get("/checkup/005930", params={"year": 2024}, headers=auth(api_key)).json()
    ic = next(m for m in body["metrics"] if m["key"] == "interest_coverage")
    assert ic["signal"] == "neutral"
    assert "금융원가" in ic["note"] and "판정하지 않음" in ic["note"]


def test_receivable_aggregate_note_reaches_the_api(client, cache, api_key):
    """매출채권및기타채권 합계로 나눈 회전율은 그 사실이 응답에 같이 나가야 한다."""
    raw = statements(SAMSUNG.corp_code, 2024, 1200.0)
    raw.lines.append(AccountLine(sj_div="BS", account_id="ifrs-full_TradeAndOtherCurrentReceivables",
                                 account_nm="매출채권및기타채권", thstrm_amount=300.0, ord=7))
    cache.save_statements(raw)
    body = client.get("/checkup/005930", params={"year": 2024}, headers=auth(api_key)).json()
    rt = next(m for m in body["metrics"] if m["key"] == "receivable_turnover")
    assert rt["value"] == 4.0
    assert "매출채권및기타채권 합계" in rt["note"]


def test_itemized_capex_note_reaches_the_api(client, cache, api_key):
    """종류별 유형자산 취득을 더한 설비투자는 그 사실이 FCF 비고로 나가야 한다."""
    raw = statements(SAMSUNG.corp_code, 2024, 1200.0)
    raw.lines += [
        AccountLine(sj_div="CF", account_id="ifrs-full_CashFlowsFromUsedInOperatingActivities",
                    account_nm="영업활동현금흐름", thstrm_amount=500.0, ord=8),
        AccountLine(sj_div="CF", account_id="dart_PurchaseOfMachinery",
                    account_nm="기계장치의 취득", thstrm_amount=-150.0, ord=9),
        AccountLine(sj_div="CF", account_id="dart_PurchaseOfOtherPropertyPlantAndEquipment",
                    account_nm="기타유형자산의 취득", thstrm_amount=-50.0, ord=10),
    ]
    cache.save_statements(raw)
    body = client.get("/checkup/005930", params={"year": 2024}, headers=auth(api_key)).json()
    fcf = next(m for m in body["metrics"] if m["key"] == "fcf")
    assert fcf["value"] == 300.0
    assert "종류별 취득" in fcf["note"]


def test_checkup_response_always_carries_the_disclaimer(client, api_key):
    body = client.get("/checkup/005930", headers=auth(api_key)).json()
    assert body["disclaimer"] == DISCLAIMER


def test_bank_is_reported_with_its_sector(client, api_key):
    body = client.get("/checkup/105560", headers=auth(api_key)).json()
    assert body["sector"] == "banking"
    debt = next(m for m in body["metrics"] if m["key"] == "debt_ratio")
    assert debt["signal"] == "not_applicable"


def test_unknown_company_is_404(client, api_key):
    assert client.get("/checkup/없는회사", headers=auth(api_key)).status_code == 404


def test_response_never_leaks_the_email_or_key(client, api_key):
    body = client.get("/checkup/005930", headers=auth(api_key)).text
    assert "young@example.com" not in body
    assert api_key not in body


# ── 조회 제약 없음 ────────────────────────────────────────────────


def test_checkup_is_not_rate_limited(client, api_key):
    """조회 횟수를 제한하지 않는다."""
    for _ in range(8):
        assert client.get("/checkup/005930", headers=auth(api_key)).status_code == 200


def test_history_is_not_capped(client, api_key):
    body = client.get(
        "/checkup/005930", params={"years": 10}, headers=auth(api_key)
    ).json()
    assert "상한" not in body["disclaimer"]


# ── 관심종목 ──────────────────────────────────────────────────────


def test_watchlist_add_list_remove(client, api_key):
    assert client.get("/watchlist", headers=auth(api_key)).json() == []

    added = client.post("/watchlist/005930", headers=auth(api_key))
    assert added.status_code == 201
    assert [w["corp_name"] for w in added.json()] == ["삼성전자"]

    assert client.delete("/watchlist/00126380", headers=auth(api_key)).status_code == 200
    assert client.get("/watchlist", headers=auth(api_key)).json() == []


def test_watchlist_has_no_limit(client, cache, api_key):
    from fin_checkup.auth import hash_key

    user_id = cache.resolve_api_key(hash_key(api_key))
    for i in range(9):
        cache.add_watch(user_id, CorpCode(corp_code=f"x{i}", corp_name=f"기존{i}"))
    assert client.post("/watchlist/005930", headers=auth(api_key)).status_code == 201


def test_watchlists_are_isolated_between_users(client, api_key):
    other = client.post("/accounts", json={"email": "other@b.com"}).json()["api_key"]
    client.post("/watchlist/005930", headers=auth(api_key))
    assert client.get("/watchlist", headers=auth(other)).json() == []


def test_removing_something_not_watched_is_404(client, api_key):
    assert client.delete("/watchlist/00126380", headers=auth(api_key)).status_code == 404


# ── 문서 ──────────────────────────────────────────────────────────


def test_openapi_states_it_is_not_advice(client):
    schema = client.get("/openapi.json").json()
    assert "투자권유" in schema["info"]["description"]


# ── 모호한 이름은 고르지 않는다 (#184) ───────────────────────────────

SDI = CorpCode(corp_code="00126362", corp_name="삼성SDI", stock_code="006400")


@pytest.mark.parametrize("method,path", [("get", "/checkup/삼성"), ("post", "/watchlist/삼성")])
def test_ambiguous_name_is_409_with_candidates(client, cache, api_key, method, path):
    cache.save_corp_codes([SAMSUNG, KB, SDI])
    resp = getattr(client, method)(path, headers=auth(api_key))
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert {c["stock_code"] for c in detail["candidates"]} == {"005930", "006400"}
    assert client.get("/watchlist", headers=auth(api_key)).json() == []


def test_exact_name_still_resolves_when_others_contain_it(client, cache, api_key):
    cache.save_corp_codes([SAMSUNG, KB, SDI])
    added = client.post("/watchlist/삼성전자", headers=auth(api_key))
    assert added.status_code == 201
    assert [w["stock_code"] for w in added.json()] == ["005930"]


# ── DART 일별 한도·미래 연도 (#183) ───────────────────────────────


@pytest.fixture
def keyed_client(cache, tmp_path):
    """DART 인증키가 있는 서버. DART 요청은 전부 respx 가 받는다(실제 API 를 부르지 않는다)."""
    settings = Settings(
        dart_api_key="k", dart_min_delay=0.0, dart_daily_quota=100,
        fin_checkup_db_path=tmp_path / "api.duckdb",
    )
    app = create_app(settings=settings, cache=cache, run_worker=False)
    with respx.mock(base_url="https://opendart.fss.or.kr/api", assert_all_called=False) as mock:
        route = mock.route().mock(
            return_value=httpx.Response(200, json={"status": "013", "message": "조회된 데이타가 없습니다."})
        )
        with TestClient(app) as c:
            key = c.post("/accounts", json={"email": "quota@example.com"}).json()["api_key"]
            yield c, key, route


def test_checkup_fetches_from_dart_when_quota_has_room(keyed_client):
    c, key, route = keyed_client
    body = c.get("/checkup/005930", params={"year": 2024}, headers=auth(key)).json()
    assert route.call_count > 0, "2020·2021 년이 캐시에 없으니 DART 에 물어야 한다"
    assert body["cache_only_reason"] is None


def test_checkup_uses_cache_only_near_the_daily_quota(keyed_client, cache):
    from fin_checkup.storage import today_key

    c, key, route = keyed_client
    cache.record_dart_call("list.json", today_key(), count=100)
    resp = c.get("/checkup/005930", params={"year": 2024}, headers=auth(key))
    assert resp.status_code == 200
    assert route.call_count == 0
    assert "한도" in resp.json()["cache_only_reason"]
    assert resp.json()["bsns_year"] == 2024, "캐시에 있는 해는 그대로 보여 준다"


def test_checkup_does_not_ask_dart_for_impossible_years(keyed_client):
    c, key, route = keyed_client
    resp = c.get("/checkup/005930", params={"year": 2100}, headers=auth(key))
    assert route.call_count == 0
    assert resp.status_code == 404
    assert "아직 나올 수 없어" in resp.json()["detail"]


def test_api_docs_version_comes_from_the_package():
    """OpenAPI 문서의 버전이 0.1.0 에 멈춰 있었다 — `fin_checkup.__version__` 한 곳에서."""
    assert create_app(run_worker=False).version == __version__


# ── DART 쪽 실패 ──────────────────────────────────────────────────

_REQUEST = httpx.Request("GET", "https://opendart.fss.or.kr/api/x.json?crtfc_key=SECRETKEY")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (RateLimitExceeded(), 503),
        (DartError("800", "시스템 점검"), 502),
        (httpx.HTTPStatusError("x?crtfc_key=SECRETKEY", request=_REQUEST,
                               response=httpx.Response(500, request=_REQUEST)), 502),
        (httpx.ConnectTimeout("crtfc_key=SECRETKEY", request=_REQUEST), 504),
    ],
)
def test_dart_failures_have_their_own_status_and_never_show_the_key(
    client, api_key, monkeypatch, error, expected
):
    async def failing(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(client.app.state.ctx.service, "run", failing)
    resp = client.get("/checkup/005930", headers=auth(api_key))
    assert resp.status_code == expected
    assert "SECRETKEY" not in resp.text
    assert ("Retry-After" in resp.headers) is (expected == 503)


def test_quota_reset_is_the_next_kst_midnight():
    assert seconds_until_quota_reset(datetime(2026, 12, 24, 23, 0, tzinfo=KST)) == 3600
    assert seconds_until_quota_reset(datetime(2026, 12, 24, 0, 0, tzinfo=KST)) == 86400


def test_missing_setup_is_not_reported_as_missing_data(client, cache, api_key):
    """키가 없거나 회사 목록을 받은 적이 없는 서버가 '그런 회사·재무가 없다' 고 말하면 안 된다."""
    other = CorpCode(corp_code="00000009", corp_name="미수집", stock_code="000009")
    cache.save_corp_codes([SAMSUNG, KB, other])
    resp = client.get("/checkup/000009", headers=auth(api_key))
    assert resp.status_code == 404 and "인증키가 없어" in resp.json()["detail"]

    cache.conn.execute("DELETE FROM corp_codes")
    resp = client.get("/checkup/005930", headers=auth(api_key))
    assert resp.status_code == 503 and "sync" in resp.json()["detail"]


def test_an_unknown_sector_is_said_out_loud(client, cache, api_key):
    assert client.get("/checkup/005930", headers=auth(api_key)).json()["sector_notice"] == ""
    cache.conn.execute("DELETE FROM companies")
    body = client.get("/checkup/005930", headers=auth(api_key)).json()
    assert "업종 정보를 받지 못해" in body["sector_notice"]


def test_concurrent_checkups_do_not_share_the_same_remaining_quota(keyed_client, cache, monkeypatch):
    """가드는 기다리기 전에 본다. 잡아 두지 않으면 동시 요청이 모두 같은 잔량을 보고 한도를 넘긴다."""
    client, key, _ = keyed_client
    state = client.app.state.ctx
    allowed = []

    async def run(corp, end_year, years, allow_fetch):
        allowed.append((allow_fetch, state.reserved_calls))
        raise DartError("800", "점검")

    monkeypatch.setattr(state.service, "run", run)
    used, quota = state.service.dart_budget()
    state.reserved_calls = quota - used - 5
    client.get("/checkup/005930?years=5", headers=auth(key))
    state.reserved_calls = 0
    client.get("/checkup/005930?years=5", headers=auth(key))
    assert [fetch for fetch, _ in allowed] == [False, True]
    assert allowed[1][1] == 11, "도는 동안 최대 호출 수를 잡아 둔다"
    assert state.reserved_calls == 0, "실패해도 돌려놓는다"


def test_a_year_without_a_report_is_said_not_swapped_silently(client, api_key):
    asked = client.get("/checkup/005930", params={"year": 2025}, headers=auth(api_key)).json()
    assert asked["bsns_year"] == 2024
    assert asked["year_notice"] == "2025 사업연도 재무제표를 찾지 못해 2024 사업연도 값을 보여 줍니다."
    same = client.get("/checkup/005930", params={"year": 2024}, headers=auth(api_key)).json()
    assert same["year_notice"] == ""


@pytest.mark.parametrize("code", ["005930", SAMSUNG.corp_code])
def test_a_company_can_be_removed_with_the_code_it_was_added_with(client, api_key, code):
    client.post("/watchlist/005930", headers=auth(api_key))
    assert client.delete(f"/watchlist/{code}", headers=auth(api_key)).json() == {"removed": code}
    assert client.get("/watchlist", headers=auth(api_key)).json() == []
    assert client.delete(f"/watchlist/{code}", headers=auth(api_key)).status_code == 404
