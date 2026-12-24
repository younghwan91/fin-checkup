"""CLI 배선 테스트 — 명령이 캐시까지 제대로 이어지는지 확인한다."""

from __future__ import annotations

import httpx
import pytest

from fin_checkup import cli
from fin_checkup.alerts.scheduler import LAST_POLL_KEY
from fin_checkup.alerts.worker import PollReport
from fin_checkup.cli import main
from fin_checkup.config import Settings, settings
from fin_checkup.models import CorpCode
from fin_checkup.sec.client import SecError
from fin_checkup.storage import Cache


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "cli.duckdb"
    monkeypatch.setattr(settings, "fin_checkup_db_path", path)
    monkeypatch.setattr(settings, "dart_api_key", "")
    monkeypatch.setattr(settings, "sec_user_agent", "test test@example.com")
    return path


def seed(db, corps: int = 0) -> None:
    with Cache(db) as cache:
        cache.save_corp_codes(
            [
                CorpCode(corp_code=f"c{i}", corp_name=f"회사{i}", stock_code=f"00000{i}")
                for i in range(max(corps, 1))
            ]
        )


def test_watchlist_has_no_limit(db, capsys):
    """등록 개수에 상한이 없다."""
    seed(db, corps=5)
    with Cache(db) as cache:
        for i in range(9):
            cache.add_watch("local", CorpCode(corp_code=f"x{i}", corp_name=f"기존{i}"))

    assert main(["watch", "add", "000000"]) == 0
    assert "등록" in capsys.readouterr().out


def test_watch_list_and_remove(db, capsys):
    seed(db, corps=2)
    main(["watch", "add", "000000"])
    capsys.readouterr()
    main(["watch", "list"])
    assert "회사0" in capsys.readouterr().out
    main(["watch", "remove", "000000"])
    assert "해제" in capsys.readouterr().out


def test_operator_can_issue_a_key_for_a_locked_out_user(db, capsys):
    """키는 발급 때 한 번만 보이고, 같은 이메일로 /accounts 를 다시 칠 수 없다(409).
    키를 잃으면 API 로는 복구가 안 되므로 운영자 CLI 가 유일한 길이다."""
    from fin_checkup.auth import hash_key

    assert main(["account", "issue-key", "Young@Example.com"]) == 0
    out = capsys.readouterr().out
    key = next(tok for tok in out.split() if tok.startswith("fck_"))
    assert "새 계정" in out

    assert main(["account", "issue-key", "young@example.com"]) == 0
    out = capsys.readouterr().out
    second = next(tok for tok in out.split() if tok.startswith("fck_"))
    assert "기존 계정" in out and second != key

    with Cache(db) as cache:
        assert cache.resolve_api_key(hash_key(key)) == cache.resolve_api_key(hash_key(second))

    assert main(["account", "issue-key", "not-an-email"]) == 1


# ── cli us: 미국 은행은 국내 은행과 같은 업종 규칙으로 (#46) ───────────────


def _bank_facts() -> dict:
    """JPM FY2025 모양 — 유동·비유동 구분이 없고 예금이 부채라 부채비율이 1,000% 를 넘는다."""

    def point(val):
        return {"units": {"USD": [{"end": "2025-12-31", "val": val, "fy": 2025, "fp": "FY",
                                   "form": "10-K", "filed": "2026-02-13"}]}}

    def flow(val):
        return {"units": {"USD": [{"start": "2025-01-01", "end": "2025-12-31", "val": val, "fy": 2025,
                                   "fp": "FY", "form": "10-K", "filed": "2026-02-13"}]}}

    return {"cik": 19617, "entityName": "JPMorgan Chase & Co.", "facts": {"us-gaap": {
        "Assets": point(4_424_900e6),
        "Liabilities": point(4_062_462e6),
        "StockholdersEquity": point(362_438e6),
        "NetIncomeLoss": flow(57_048e6),
        "Revenues": flow(182_447e6),
    }}}


def _run_us(db, capsys, submissions, args: tuple[str, ...] = ("--year", "2025"), facts=None):
    import httpx
    import respx

    with Cache(db) as cache:
        cache.save_sec_tickers([("19617", "JPM", "JPMorgan Chase & Co.")])
    with respx.mock:
        respx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000019617.json").mock(
            return_value=httpx.Response(200, json=facts or _bank_facts())
        )
        respx.get("https://data.sec.gov/submissions/CIK0000019617.json").mock(return_value=submissions)
        assert main(["us", "JPM", *args, "--years", "1"]) == 0
    return capsys.readouterr().out


def _line(out: str, label: str) -> str:
    return next(line for line in out.splitlines() if f" {label} " in line)


def test_us_bank_gets_the_banking_sector_rules(db, capsys):
    import httpx

    out = _run_us(db, capsys, httpx.Response(200, json={"sic": "6021"}))
    assert "은행·증권·금융지주" in out and "SIC 6021" in out
    assert "⊘" in _line(out, "부채비율")  # 일반 기준이면 🔴 1,120.87%
    assert "⊘" in _line(out, "자기자본비율")


def test_us_checkup_still_runs_when_sic_lookup_fails(db, capsys):
    import httpx

    out = _run_us(db, capsys, httpx.Response(503))
    assert "업종을 확인하지 못함" in out, "장애를 'SEC 에 업종이 없다' 로 말하지 않는다"
    assert "🔴" in _line(out, "부채비율")  # 업종을 모르면 일반 기준 — 그 사실을 화면에 적는다


def test_us_checkup_says_when_sec_has_no_sector(db, capsys):
    out = _run_us(db, capsys, httpx.Response(200, json={"sic": ""}))
    assert "업종 정보 없음" in out


def _september_facts() -> dict:
    """9월 결산 회사 모양 — FY2026 10-K 를 2026-10-30 에 냈다."""
    point = {"units": {"USD": [{"end": "2026-09-26", "val": 100e6, "fy": 2026, "fp": "FY",
                                "form": "10-K", "filed": "2026-10-30"}]}}
    return {"cik": 19617, "entityName": "September Co.", "facts": {"us-gaap": {"Assets": point}}}


def test_us_without_year_shows_the_latest_10k(db, capsys):
    """--year 없이 부르면 달력이 아니라 그 회사가 낸 가장 최근 10-K 의 회계연도를 본다(#46)."""
    import httpx

    out = _run_us(db, capsys, httpx.Response(503), args=(), facts=_september_facts())
    assert "FY2026" in out


def test_us_lines_show_formula_and_thresholds(db, capsys):
    """미국 기업도 같은 출력 — 경계값 없이 색만 내지 않는다."""
    import httpx

    out = _run_us(db, capsys, httpx.Response(503))
    lines = out.splitlines()
    debt = next(i for i, line in enumerate(lines) if " 부채비율 " in line)
    assert "계산식: 부채총계 ÷ 자기자본 × 100" in lines[debt + 1]
    assert "정상 100% 이하" in lines[debt + 1]


def test_us_negative_equity_is_not_called_capital_impairment(db, capsys):
    """자사주 매입으로 자기자본이 음수인 미국 기업에 국내 상장규정 용어를 붙이지 않는다 (#185)."""
    import httpx

    facts = _bank_facts()
    us_gaap = facts["facts"]["us-gaap"]
    us_gaap["StockholdersEquity"]["units"]["USD"][0]["val"] = -5_000e6
    out = _run_us(db, capsys, httpx.Response(200, json={"sic": "5812"}), facts=facts)
    flag = next(line for line in out.splitlines() if line.strip().startswith("🔴 자기자본 0 이하"))
    assert "자본잠식" not in flag
    assert "완전자본잠식" not in out


# ── 모호한 이름은 고르지 않는다 (#184) ───────────────────────────────


def _seed_samsung(db) -> None:
    with Cache(db) as cache:
        cache.save_corp_codes([
            CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930"),
            CorpCode(corp_code="00126362", corp_name="삼성SDI", stock_code="006400"),
        ])


def test_watch_add_with_an_ambiguous_name_lists_candidates(db, capsys):
    _seed_samsung(db)
    assert main(["watch", "add", "삼성"]) == 1
    out = capsys.readouterr().out
    assert "005930" in out and "006400" in out and "등록:" not in out
    with Cache(db) as cache:
        assert cache.list_watch("local") == []


def test_ambiguous_name_says_how_many_matched_and_how_many_were_left_out(db, capsys):
    from fin_checkup.service import CANDIDATE_LIMIT

    with Cache(db) as cache:
        cache.save_corp_codes(
            [
                CorpCode(corp_code=f"c{i}", corp_name=f"삼성스팩{i:02d}호", stock_code=f"9{i:05d}")
                for i in range(20)
            ]
            + [CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930")]
        )
    assert main(["watch", "add", "삼성"]) == 1
    out = capsys.readouterr().out
    assert f"21곳 중 {CANDIDATE_LIMIT}곳" in out and f"외 {21 - CANDIDATE_LIMIT}곳" in out
    assert "삼성전자 (005930)" in out  # 짧은 이름 먼저 — 가나다순이었다면 스팩 뒤로 밀렸다


def test_watch_add_with_the_exact_name_registers(db, capsys):
    _seed_samsung(db)
    assert main(["watch", "add", "삼성전자"]) == 0
    assert "등록: 삼성전자" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (httpx.ConnectTimeout("https://x/?crtfc_key=SECRETKEY"), "네트워크 오류"),
        (SecError("티커 목록이 비어 있다"), "SEC 오류"),
    ],
)
def test_outside_failures_end_in_one_line_not_a_traceback(monkeypatch, capsys, error, text):
    async def failing(_args):
        raise error

    monkeypatch.setattr(cli, "cmd_sync", failing)
    assert cli.main(["sync"]) == 1
    out = capsys.readouterr().out
    assert text in out and "SECRETKEY" not in out


@pytest.mark.parametrize(
    ("days", "failed", "code", "marked"), [(0, 0, 0, True), (0, 1, 1, True), (1, 0, 0, False)]
)
def test_poll_exit_code_and_record(monkeypatch, tmp_path, days, failed, code, marked):
    """보내지 못한 알림이 있으면 1. `--days` 로 밀린 날보다 짧게 보면 마지막 확인 시각을 옮기지 않는다."""
    db = tmp_path / "poll.duckdb"
    long_ago = "2020-01-01T00:00:00"
    with Cache(db) as cache:
        cache.set_meta(LAST_POLL_KEY, long_ago)
    monkeypatch.setattr(cli, "settings", Settings(
        _env_file=None, dart_api_key="k", telegram_bot_token="1:T", fin_checkup_db_path=db,
    ))

    async def poll(self, days=1, today=None):
        return PollReport(failed=failed)

    monkeypatch.setattr(cli.AlertWorker, "poll", poll)
    assert cli.main(["poll", *(["--days", str(days)] if days else [])]) == code
    with Cache(db) as cache:
        assert (cache.get_meta(LAST_POLL_KEY) != long_ago) is marked


# ── 처음 쓰는 사람이 부딪힌 것 (2026-12-24) ─────────────────────────


@pytest.mark.parametrize("argv", [
    ["checkup", "005930", "--years", "0"], ["us", "AAPL", "--years", "-1"], ["poll", "--days", "-3"],
])
def test_out_of_range_numbers_are_refused(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(argv)
    assert stop.value.code == 2 and "이상의 정수" in capsys.readouterr().err


def test_an_empty_name_or_a_bad_ttl_is_one_line_not_a_traceback(monkeypatch, capsys):
    monkeypatch.setattr(cli.settings, "dart_api_key", "")
    monkeypatch.setenv("FIN_CHECKUP_MCP_CACHE_DIR", "off")
    assert cli.main(["checkup", ""]) == 1
    assert "종목코드를 넣어 주세요" in capsys.readouterr().out
    monkeypatch.setenv("FIN_CHECKUP_MCP_TTL", "abc")
    assert cli.main(["checkup", "005930"]) == 1
    assert "FIN_CHECKUP_MCP_TTL" in capsys.readouterr().out


def test_a_path_that_is_not_a_cache_is_one_line_not_a_traceback(monkeypatch, tmp_path, capsys):
    bad = tmp_path / "notes.duckdb"
    bad.write_text("not a database " * 500, encoding="utf-8")
    monkeypatch.setattr(cli.settings, "fin_checkup_db_path", bad)
    assert cli.main(["watch", "list"]) == 1
    assert "캐시 파일을 열 수 없습니다" in capsys.readouterr().out


def test_checkup_says_when_it_shows_an_older_year(monkeypatch, tmp_path, capsys):
    from fin_checkup.models import AccountLine, CorpCode, FsDiv, RawStatements, ReportCode

    db = tmp_path / "year.duckdb"
    monkeypatch.setattr(cli.settings, "fin_checkup_db_path", db)
    monkeypatch.setattr(cli.settings, "dart_api_key", "k" * 40)
    with cli.Cache(db) as cache:
        cache.save_corp_codes([CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930")])
        cache.save_statements(RawStatements(
            corp_code="00126380", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
            lines=[AccountLine(sj_div="BS", account_id="ifrs-full_Assets", account_nm="자산총계",
                               thstrm_amount=10.0, ord=1)],
        ))
    real = cli.CheckupService.run

    async def offline(self, corp, **kw):
        return await real(self, corp, **{**kw, "allow_fetch": False})

    monkeypatch.setattr(cli.CheckupService, "run", offline)
    assert cli.main(["checkup", "005930", "--year", "2025"]) == 0
    assert "2025 사업연도 재무제표를 찾지 못해 2024 사업연도" in capsys.readouterr().out
    assert cli.main(["checkup", "005930", "--year", "2024"]) == 0
    assert "찾지 못해" not in capsys.readouterr().out


@pytest.mark.parametrize(("argv", "token"), [(["poll", "--dry-run"], "1:T"), (["poll"], "")])
def test_poll_preview_leaves_no_record(monkeypatch, tmp_path, argv, token):
    """미리보기·콘솔 출력이 발송으로 기록되면 그 공시는 영영 나가지 않는다."""
    db = tmp_path / "poll.duckdb"
    monkeypatch.setattr(cli, "settings", Settings(
        _env_file=None, dart_api_key="k", telegram_bot_token=token, fin_checkup_db_path=db,
    ))
    seen = []

    async def poll(self, days=1, today=None):
        seen.append(self.record)
        return PollReport()

    monkeypatch.setattr(cli.AlertWorker, "poll", poll)
    assert cli.main(argv) == 0
    assert seen == [False]
    with Cache(db) as cache:
        assert not cache.get_meta(LAST_POLL_KEY)


def test_backfill_covers_the_base_year_and_the_years_before(db, capsys):
    """수집·사이트 워크플로가 대조군 값을 이 명령으로 다시 계산한다 — 기준 연도가 빠지면 옛 값이 남는다."""
    from hub_seed import SAMSUNG, statements

    with Cache(db) as cache:
        cache.save_corp_codes([SAMSUNG])
        for year in (2022, 2023, 2024):
            cache.save_statements(statements(SAMSUNG.corp_code, year, 900.0, 60.0))
        cache.conn.execute("DELETE FROM metric_values")
    assert main(["backfill", "--year", "2024", "--years", "2"]) == 0
    with Cache(db) as cache:
        counts = {y: cache.metric_values_count(y) for y in (2022, 2023, 2024)}
    assert counts[2022] == 0 and counts[2023] > 0 and counts[2024] > 0


def test_watch_add_without_a_company_list_says_so(db, capsys):
    """키 없이 처음 쓰는 사람에게 "그런 상장기업이 없다" 고 하면 안 된다."""
    assert main(["watch", "add", "005930"]) == 1
    out = capsys.readouterr().out
    assert "회사 목록이 아직 없습니다" in out and "찾지 못했습니다" not in out


def test_the_env_example_sets_nothing_until_edited():
    """빈 `DART_API_KEY=` 가 켜져 있으면 복사하는 순간 사용자 설정 파일에 저장한 키가 꺼진다."""
    from pathlib import Path

    from dotenv import dotenv_values

    assert dotenv_values(Path(__file__).parents[1] / ".env.example") == {}
