"""사업연도 전환 리허설 — 3/20 수집 연도 전환 · 4/1 사이트 기준연도 전환 (시계 주입).

4/1 에 `site build` 의 기본 연도가 한 해 넘어가면, 그날까지 새 사업보고서가 없는 회사(지각 제출,
12월 결산이 아닌 회사)는 페이지가 통째로 사라졌다. 정책: 직전 사업연도 페이지를 남기고
"<기준연도> 사업보고서 제출 전 — <직전 연도> 사업연도 기준" 이라고 적는다. 시장·업종 분포처럼
"<기준연도> 사업연도" 라고 적는 집계에는 넣지 않는다 — 두 해의 숫자를 한 분포에 섞지 않게.
"""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
import respx
from hub_seed import HLB, KB, SAMSUNG, seed_site_cache, statements
from site_text import unmark

import fin_checkup.fiscal as fiscal
from fin_checkup.cli import main
from fin_checkup.collect import collect
from fin_checkup.config import Settings, settings
from fin_checkup.fiscal import collect_years, default_fiscal_year, miss_ttl_days
from fin_checkup.models import Company, CorpCode, Market
from fin_checkup.site.build import build_site, collect_companies
from fin_checkup.site.buildinfo import BUILD_JSON
from fin_checkup.site.guard import check_coverage
from fin_checkup.storage import Cache

STATEMENTS = "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"
FOUND = {
    "status": "000",
    "list": [
        {
            "sj_div": "IS",
            "account_id": "ifrs-full_Revenue",
            "account_nm": "매출액",
            "thstrm_amount": "1",
            "ord": "1",
        }
    ],
}
ROLLOVER = date(2027, 4, 1)


def seed_rollover(cache: Cache) -> None:
    """2025 사업보고서는 삼성전자만 냈다. KB금융·에이치엘비는 2024 가 마지막."""
    seed_site_cache(cache)
    cache.save_statements(statements(SAMSUNG.corp_code, 2025, 1000.0, 120.0))


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "rollover.duckdb") as c:
        seed_rollover(c)
        yield c


def page(out, code: str) -> str:
    return unmark((out / "c" / code / "index.html").read_text(encoding="utf-8"))


# ── 페이지를 남긴다 ─────────────────────────────────────────────────


async def test_companies_without_the_new_report_keep_last_years_page(cache):
    entries, skipped = await collect_companies(cache, 2025)
    by_code = {e.stock_code: e for e in entries}
    assert sorted(by_code) == ["005930", "028300", "105560"]
    assert skipped == 0
    assert by_code["005930"].pending_year is None
    assert by_code["005930"].checkup.history[-1].bsns_year == 2025
    for corp in (KB, HLB):
        entry = by_code[corp.stock_code]
        assert entry.pending_year == 2025
        assert entry.checkup.history[-1].bsns_year == 2024


async def test_kept_page_measures_a_full_window_ending_the_year_before(cache):
    """직전 연도 기준이면 이력도 그 해에서 끝나는 5년 창이다 — 기준연도 창에 맞추면 한 해가 빠진다."""
    entries, _ = await collect_companies(cache, 2025)
    kb = next(e for e in entries if e.stock_code == KB.stock_code)
    assert [f.bsns_year for f in kb.checkup.history] == [2023, 2024]


async def test_json_and_mcp_say_the_new_report_is_not_filed_yet(cache, tmp_path):
    out = tmp_path / "out"
    await build_site(cache, out, 2025, built_on=ROLLOVER)
    kb = json.loads((out / "api" / "c" / "105560.json").read_text(encoding="utf-8"))
    samsung = json.loads((out / "api" / "c" / "005930.json").read_text(encoding="utf-8"))
    assert "2025 사업보고서 제출 전" in kb["pending_notice"] and samsung["pending_notice"] is None


async def test_only_one_year_back_is_kept(cache):
    """두 해 전 숫자까지 끌고 오지 않는다 — 그건 '제출 전' 이 아니라 사라진 회사다."""
    entries, _ = await collect_companies(cache, 2026)
    assert [(e.stock_code, e.pending_year) for e in entries] == [("005930", 2026)]


async def test_entries_stay_in_stock_code_order(cache):
    entries, _ = await collect_companies(cache, 2025)
    assert [e.stock_code for e in entries] == sorted(e.stock_code for e in entries)


async def test_limit_counts_kept_pages_too(cache):
    entries, _ = await collect_companies(cache, 2025, limit=2)
    assert [e.stock_code for e in entries] == ["005930", "028300"]


@pytest.fixture
async def built(cache, tmp_path):
    out = tmp_path / "out"
    report = await build_site(cache, out, 2025, built_on=ROLLOVER, images=False)
    return out, report


async def test_kept_page_says_the_new_report_is_not_in_yet(built):
    out, _ = built
    text = page(out, KB.stock_code)
    assert "2025 사업보고서 제출 전 — 2024 사업연도 기준" in text
    assert "2024년 사업보고서" in text
    assert "제출 전" not in page(out, SAMSUNG.stock_code)


async def test_kept_page_markdown_says_so_too(built):
    out, _ = built
    md = (out / "c" / KB.stock_code / "index.md").read_text(encoding="utf-8")
    assert "2025 사업보고서 제출 전 — 2024 사업연도 기준" in md


async def test_market_distribution_counts_only_the_base_year(built):
    """시장 분포는 '2025 사업연도' 라고 적는다 — 2024 숫자를 섞으면 그 문장이 틀린다."""
    out, _ = built
    text = unmark((out / "market" / "index.html").read_text(encoding="utf-8"))
    assert "상장사 1곳의 2025 사업연도" in text


async def test_build_json_counts_kept_pages(built):
    out, report = built
    doc = json.loads((out / BUILD_JSON).read_text(encoding="utf-8"))
    assert doc["counts"]["companies"] == 3
    assert doc["counts"]["pending"] == 2
    assert report.pending == 2


# ── 회사 수 가드 ───────────────────────────────────────────────────


async def test_coverage_guard_counts_only_base_year_pages(built):
    """4/1 에 수집이 멈춰 있으면 거의 모든 페이지가 '제출 전' 이다. 그 사이트는 막고 지난 사이트를 둔다."""
    out, _ = built
    assert check_coverage(out, 1) == []
    (violation,) = check_coverage(out, 2)
    assert violation.rule == "coverage"
    assert "1곳" in violation.detail and "제출 전 2곳" in violation.detail


async def test_coverage_guard_without_build_json_counts_every_page(built):
    out, _ = built
    (out / BUILD_JSON).unlink()
    assert check_coverage(out, 3) == []


# ── 날짜 리허설 ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("today", "years", "ttl"),
    [
        (date(2027, 3, 19), [2025, 2024], 30),
        (date(2027, 3, 20), [2026, 2025], 3),
        (date(2027, 4, 30), [2026, 2025], 3),
        (date(2027, 5, 1), [2026, 2025], 30),
    ],
)
def test_collect_years_and_miss_ttl_turn_on_march_20(today, years, ttl):
    assert collect_years(today) == years
    assert miss_ttl_days(today) == ttl


@pytest.mark.parametrize(
    ("today", "year"), [(date(2027, 3, 15), 2025), (date(2027, 3, 31), 2025), (ROLLOVER, 2026)]
)
def test_site_base_year_turns_on_april_1(today, year):
    assert default_fiscal_year(today) == year


@respx.mock
@pytest.mark.parametrize(
    ("today", "asked"), [(date(2027, 3, 19), {"2025", "2024"}), (date(2027, 3, 20), {"2026", "2025"})]
)
async def test_collect_asks_the_new_year_from_march_20(
    tmp_path, monkeypatch, test_settings: Settings, today, asked
):
    """DART 호출 없이(respx) 3/20 수집이 어느 해를 묻는지 본다. 분기 단계는 test_quarter.py 몫이라 끈다."""
    monkeypatch.setattr("fin_checkup.collect.interim_targets", lambda today: [])
    corp = CorpCode(corp_code="00000001", corp_name="회사1", stock_code="000001")
    with Cache(tmp_path / "collect.duckdb") as c:
        c.save_corp_codes([corp])
        c.save_company(
            Company(
                corp_code=corp.corp_code,
                corp_name=corp.corp_name,
                stock_code=corp.stock_code,
                market=Market.KOSPI,
            )
        )
        route = respx.get(STATEMENTS).mock(return_value=httpx.Response(200, json=FOUND))
        summary = await collect(c, test_settings, budget=10, today=today, progress=lambda _: None)
    assert summary.years == sorted((int(y) for y in asked), reverse=True)
    assert {r.request.url.params["bsns_year"] for r in route.calls} == asked


def test_cli_build_on_april_1_keeps_last_years_pages(tmp_path, monkeypatch, capsys):
    """4/1 의 기본 연도(2026)로 빌드한다 — 2025 를 낸 회사는 '제출 전' 페이지로 남는다."""
    db = tmp_path / "cli.duckdb"
    with Cache(db) as c:
        seed_rollover(c)
    monkeypatch.setattr(settings, "fin_checkup_db_path", db)
    monkeypatch.setattr(fiscal, "kst_today", lambda: ROLLOVER)
    out = tmp_path / "site-out"
    assert main(["site", "build", "--out", str(out), "--no-images"]) == 0
    printed = capsys.readouterr().out
    assert "제출 전 1곳" in printed
    assert "2026 사업보고서 제출 전 — 2025 사업연도 기준" in page(out, SAMSUNG.stock_code)
    assert main(["site", "check", str(out), "--min-companies", "1"]) == 1, "기준연도 페이지가 0곳이면 막는다"
