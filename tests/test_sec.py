from __future__ import annotations

import httpx
import pytest
import respx

from fin_checkup.config import Settings
from fin_checkup.metrics.engine import checkup
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import CapexSource, InterestSource, ReceivableSource
from fin_checkup.sec.client import SecClient, SecError
from fin_checkup.sec.normalize import normalize_company_facts


@pytest.fixture
def sec_settings() -> Settings:
    return Settings(sec_user_agent="fin-checkup test test@example.com")


@pytest.fixture
def client(sec_settings) -> SecClient:
    return SecClient(settings=sec_settings)


def units(*entries: dict) -> dict:
    return {"units": {"USD": list(entries)}}


def entry(end: str, val: float, *, start: str | None = None, fy: int = 2023,
          form: str = "10-K", filed: str = "2023-11-03") -> dict:
    e = {"end": end, "val": val, "fy": fy, "fp": "FY", "form": form, "filed": filed}
    if start:
        e["start"] = start
    return e


def facts(**tags) -> dict:
    return {"cik": 320193, "entityName": "Apple Inc.", "facts": {"us-gaap": tags}}


# ── 정규화 ────────────────────────────────────────────────────────


def test_picks_the_value_matching_the_fiscal_year_end():
    # 10-K 하나에 전년도 값이 함께 들어 있다. 2023을 요청하면 2023-09-30을 골라야 한다.
    data = facts(
        Assets=units(
            entry("2022-09-24", 352755000000),
            entry("2023-09-30", 352583000000),
        )
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None
    assert fin.total_assets == 352583000000

    prior = normalize_company_facts(data, 2022)
    assert prior is not None
    assert prior.total_assets == 352755000000


def test_quarterly_flows_are_excluded():
    data = facts(
        Revenues=units(
            entry("2023-09-30", 90000000, start="2023-07-01"),   # 분기
            entry("2023-09-30", 383285000000, start="2022-10-01"),  # 연간
        )
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None
    assert fin.revenue == 383285000000


def test_point_in_time_items_do_not_require_a_start_date():
    fin = normalize_company_facts(facts(Assets=units(entry("2023-09-30", 100.0))), 2023)
    assert fin is not None and fin.total_assets == 100.0


def test_non_10k_forms_are_ignored():
    data = facts(Assets=units(entry("2023-09-30", 100.0, form="10-Q")))
    assert normalize_company_facts(data, 2023) is None


def test_10ka_amendment_is_accepted():
    data = facts(Assets=units(entry("2023-09-30", 100.0, form="10-K/A")))
    fin = normalize_company_facts(data, 2023)
    assert fin is not None and fin.total_assets == 100.0


def test_latest_filing_wins_on_restatement():
    data = facts(
        Assets=units(
            entry("2023-09-30", 100.0, filed="2023-11-03"),
            entry("2023-09-30", 111.0, filed="2024-02-01"),
        )
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None and fin.total_assets == 111.0


@pytest.mark.parametrize(("total", "contract"), [(1000.0, 100.0), (100.0, 1000.0)])
def test_revenue_is_the_larger_of_total_and_contract_revenue(total, contract):
    """임대·보험 수익은 계약매출에 빠지고(MetLife), 일부 회사는 Revenues 를 일부 매출에 붙인다(BNSF)."""
    data = facts(
        Revenues=units(entry("2023-09-30", total, start="2022-10-01")),
        RevenueFromContractWithCustomerExcludingAssessedTax=units(
            entry("2023-09-30", contract, start="2022-10-01")
        ),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None and fin.revenue == 1000.0


def test_all_figures_come_from_one_fiscal_year_end():
    """6월 결산 → 12월 전환보고(10-KT). 12월 말 자산에 6월까지의 순이익을 나누면 안 된다."""
    data = facts(
        Assets=units(
            entry("2023-06-30", 1000.0, filed="2023-08-20"),
            entry("2023-12-31", 3000.0, form="10-KT", filed="2024-02-20"),
        ),
        NetIncomeLoss=units(
            entry("2023-06-30", 60.0, start="2022-07-01", filed="2023-08-20"),
            entry("2023-12-31", 20.0, start="2023-07-01", form="10-KT", filed="2024-02-20"),
        ),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None and (fin.total_assets, fin.net_income) == (1000.0, 60.0)


def test_multi_year_cumulative_flows_are_not_annual():
    data = facts(NetIncomeLoss=units(
        entry("2023-09-30", -10.0, start="2022-10-01"),
        entry("2023-09-30", -90.0, start="2015-01-01"),
    ))
    fin = normalize_company_facts(data, 2023)
    assert fin is not None and fin.net_income == -10.0


def test_net_interest_income_is_not_treated_as_interest_expense():
    """InterestIncomeExpenseNet 은 양수면 순이자수익이다. abs() 로 비용 취급하면 현금이 많아
    이자수익이 큰 기업일수록 이자보상배율이 낮아져 좀비로 찍힌다."""
    income = facts(
        Assets=units(entry("2023-09-30", 1)),
        InterestIncomeExpenseNet=units(entry("2023-09-30", 2_000_000_000, start="2022-10-01")),
    )
    fin = normalize_company_facts(income, 2023)
    assert fin is not None
    assert fin.interest_expense is None
    assert fin.interest_expense_source is None


def test_net_interest_expense_is_kept_as_a_proxy_not_as_interest_expense():
    """순이자비용 = 이자비용 − 이자수익. 이자수익만큼 분모가 작아져 배율이 부풀려진다
    (CY2023 둘 다 공시한 135곳: 순액이 총액의 80% 미만인 곳 24%, p10 13%)."""
    expense = facts(
        Assets=units(entry("2023-09-30", 1)),
        InterestIncomeExpenseNet=units(entry("2023-09-30", -500_000_000, start="2022-10-01")),
    )
    fin = normalize_company_facts(expense, 2023)
    assert fin is not None
    assert fin.interest_expense == 500_000_000
    assert fin.interest_expense_source is InterestSource.NET_INTEREST


def test_zero_net_interest_is_not_read_as_debt_free():
    # 이자비용 = 이자수익이면 순액이 0 이다. 빚이 없다는 뜻이 아니다 — 🟢 무차입으로 찍으면 안 된다.
    data = facts(
        Assets=units(entry("2023-09-30", 1)),
        InterestIncomeExpenseNet=units(entry("2023-09-30", 0, start="2022-10-01")),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None
    assert fin.interest_expense is None


@pytest.mark.parametrize("tag", ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"])
def test_gross_interest_expense_tags_beat_net(tag):
    """2024 택소노미부터 InterestExpenseNonoperating 이 늘었다(CY2023 158곳 → CY2024 456곳)."""
    data = facts(
        **{tag: units(entry("2023-09-30", 800, start="2022-10-01"))},
        InterestIncomeExpenseNet=units(entry("2023-09-30", -300, start="2022-10-01")),
        InterestPaidNet=units(entry("2023-09-30", 700, start="2022-10-01")),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin.interest_expense == 800
    assert fin.interest_expense_source is InterestSource.INCOME_STATEMENT


def test_interest_paid_is_preferred_to_net_interest():
    data = facts(
        InterestIncomeExpenseNet=units(entry("2023-09-30", -300, start="2022-10-01")),
        InterestPaidNet=units(entry("2023-09-30", 700, start="2022-10-01")),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin.interest_expense == 700
    assert fin.interest_expense_source is InterestSource.CASH_FLOW


def test_zero_interest_paid_falls_through_to_net():
    # 현금 지급 0 은 무차입의 증거가 아니다(DART 와 같은 규칙).
    data = facts(
        InterestIncomeExpenseNet=units(entry("2023-09-30", -300, start="2022-10-01")),
        InterestPaidNet=units(entry("2023-09-30", 0, start="2022-10-01")),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin.interest_expense == 300
    assert fin.interest_expense_source is InterestSource.NET_INTEREST


def test_net_interest_coverage_is_shown_but_not_judged():
    data = facts(
        OperatingIncomeLoss=units(entry("2023-09-30", 50, start="2022-10-01")),
        InterestIncomeExpenseNet=units(entry("2023-09-30", -100, start="2022-10-01")),
    )
    m = checkup(normalize_company_facts(data, 2023)).by_key("interest_coverage")
    assert m.value == pytest.approx(0.5)
    assert m.signal is Signal.NEUTRAL, "순액으로 🔴 를 내지 않는다"
    assert m.proxy is True
    assert "순이자" in m.note and "판정하지 않음" in m.note


def test_fiscal_years_ending_in_early_january_belong_to_the_prior_year():
    """52/53주 결산 기업은 토요일에 마감해 FY2021 이 2022-01-01 에 끝나기도 한다.
    end.year 로 고르면 그 해가 통째로 사라져 다음 해의 전년 비교(성장성 3개)가 ⚫가 된다."""
    data = facts(
        Assets=units(
            entry("2022-01-01", 100, fy=2021, filed="2022-02-20"),
            entry("2022-12-31", 120, fy=2022, filed="2023-02-20"),
        )
    )
    assert normalize_company_facts(data, 2021).total_assets == 100
    assert normalize_company_facts(data, 2022).total_assets == 120


@pytest.mark.parametrize("tag,source", [
    ("AccountsReceivableNetCurrent", ReceivableSource.TRADE),
    ("ReceivablesNetCurrent", ReceivableSource.TRADE_AND_OTHER),
])
def test_receivable_source_follows_the_tag(tag, source):
    fin = normalize_company_facts(facts(**{tag: units(entry("2023-09-30", 100.0))}), 2023)
    assert fin.trade_receivables == 100.0
    assert fin.trade_receivables_source is source


def test_capex_is_positive():
    data = facts(
        PaymentsToAcquirePropertyPlantAndEquipment=units(
            entry("2023-09-30", -10949000000, start="2022-10-01")
        ),
        NetCashProvidedByUsedInOperatingActivities=units(
            entry("2023-09-30", 110543000000, start="2022-10-01")
        ),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None
    assert fin.capex == 10949000000
    assert fin.free_cash_flow == 110543000000 - 10949000000


@pytest.mark.parametrize("tag,source", [
    ("PaymentsToAcquirePropertyPlantAndEquipment", CapexSource.PPE),
    # '생산적 자산' 취득 — 유형자산에 소프트웨어·무형자산이 더해진 태그다.
    ("PaymentsToAcquireProductiveAssets", CapexSource.PPE_AND_INTANGIBLE),
])
def test_capex_source_follows_the_tag(tag, source):
    data = facts(**{tag: units(entry("2023-09-30", -100.0, start="2022-10-01"))})
    fin = normalize_company_facts(data, 2023)
    assert fin.capex == 100.0
    assert fin.capex_source is source


# ── 총부채 태그가 없는 회사 (#46, Walmart FY2025) ─────────────────────

WMT_END = "2025-01-31"


def _wmt(**extra) -> dict:
    """Walmart FY2025 10-K 재무상태표 — `Liabilities` 줄 없이 부채및자본총계와 자본만 적는다."""
    tags = {
        "LiabilitiesAndStockholdersEquity": units(entry(WMT_END, 260_823e6)),
        "StockholdersEquity": units(entry(WMT_END, 91_013e6)),
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest": units(
            entry(WMT_END, 97_421e6)
        ),
        "MinorityInterest": units(entry(WMT_END, 6_408e6)),
        "RedeemableNoncontrollingInterestEquityCarryingAmount": units(entry(WMT_END, 271e6)),
    }
    tags.update(extra)
    return facts(**tags)


def test_total_liabilities_derived_when_the_liabilities_line_is_missing():
    # 부채및자본총계 − 비지배지분 포함 자본 − 상환가능 비지배지분(임시자본) = 163,131M.
    # 10-K 재무상태표 부채 줄 합(유동 96,584 + 장기차입 33,401 + 운용리스 12,825 + 금융리스 5,923
    # + 이연법인세 등 14,398)과 같다. 회계 항등식이라 대체값이 아니라 같은 값이다.
    fin = normalize_company_facts(_wmt(), 2025)
    assert fin is not None
    assert fin.total_liabilities == pytest.approx(163_131e6)


def test_reported_liabilities_line_wins_over_the_derivation():
    fin = normalize_company_facts(_wmt(Liabilities=units(entry(WMT_END, 1.0))), 2025)
    assert fin.total_liabilities == 1.0


def test_no_derivation_without_equity_including_noncontrolling_interest():
    # 지배주주 몫 자본만 있고 비지배지분이 따로 있으면, 빼는 자본이 비지배지분만큼 모자라
    # 부채가 부풀려진다 — 추정하지 않고 ⚫ 로 둔다.
    data = _wmt()
    del data["facts"]["us-gaap"]["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
    assert normalize_company_facts(data, 2025).total_liabilities is None


def test_parent_equity_is_enough_when_there_is_no_noncontrolling_interest():
    data = _wmt()
    gaap = data["facts"]["us-gaap"]
    del gaap["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
    del gaap["MinorityInterest"]
    del gaap["RedeemableNoncontrollingInterestEquityCarryingAmount"]
    assert normalize_company_facts(data, 2025).total_liabilities == pytest.approx(260_823e6 - 91_013e6)


def test_combined_temporary_equity_is_not_subtracted_twice():
    # 임시자본 합계 태그가 있으면 그것 하나만 뺀다 — 상환가능 비지배지분이 이미 들어 있다.
    data = _wmt(
        TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests=units(
            entry(WMT_END, 500e6)
        )
    )
    assert normalize_company_facts(data, 2025).total_liabilities == pytest.approx(
        260_823e6 - 97_421e6 - 500e6
    )


def test_capital_stock_is_left_empty_for_us_filers():
    # 자본잠식률은 한국 규정 개념이라 미국 기업에 붙이지 않는다.
    data = facts(CommonStockValue=units(entry("2023-09-30", 73812000000)))
    fin = normalize_company_facts(data, 2023)
    assert fin is None or fin.capital_stock is None


def test_missing_year_returns_none():
    assert normalize_company_facts(facts(Assets=units(entry("2023-09-30", 1.0))), 2019) is None


def test_empty_facts_returns_none():
    assert normalize_company_facts({"facts": {}}, 2023) is None


def test_non_numeric_values_are_skipped():
    data = facts(Assets=units({"end": "2023-09-30", "val": None, "form": "10-K"}))
    assert normalize_company_facts(data, 2023) is None


# ── 지표 엔진 재사용 ──────────────────────────────────────────────


def test_metrics_engine_works_unchanged_on_us_data():
    data = facts(
        Assets=units(entry("2023-09-30", 352583000000)),
        Liabilities=units(entry("2023-09-30", 290437000000)),
        StockholdersEquity=units(entry("2023-09-30", 62146000000)),
        RevenueFromContractWithCustomerExcludingAssessedTax=units(
            entry("2023-09-30", 383285000000, start="2022-10-01")
        ),
        OperatingIncomeLoss=units(entry("2023-09-30", 114301000000, start="2022-10-01")),
        NetIncomeLoss=units(entry("2023-09-30", 96995000000, start="2022-10-01")),
    )
    fin = normalize_company_facts(data, 2023)
    assert fin is not None

    result = checkup(fin)
    margin = result.by_key("operating_margin")
    assert margin is not None
    assert margin.value == pytest.approx(29.82, abs=0.1)

    debt = result.by_key("debt_ratio")
    assert debt is not None
    assert debt.value == pytest.approx(467.3, abs=1.0)


# ── 클라이언트 ────────────────────────────────────────────────────


def test_user_agent_is_required():
    with pytest.raises(ValueError, match="SEC_USER_AGENT"):
        SecClient(settings=Settings(sec_user_agent=""))


@respx.mock
async def test_fetch_tickers(client: SecClient):
    respx.get("https://www.sec.gov/files/company_tickers.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
                "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
            },
        )
    )
    tickers = await client.fetch_tickers()
    assert [t.ticker for t in tickers] == ["NVDA", "AAPL"]
    assert tickers[1].cik_padded == "0000320193"
    await client.aclose()


@respx.mock
async def test_user_agent_header_is_sent(client: SecClient):
    route = respx.get("https://www.sec.gov/files/company_tickers.json").mock(
        return_value=httpx.Response(200, json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple"}})
    )
    await client.fetch_tickers()
    assert "test@example.com" in route.calls.last.request.headers["user-agent"]
    await client.aclose()


@respx.mock
async def test_company_facts_404_returns_none(client: SecClient):
    respx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json").mock(
        return_value=httpx.Response(404)
    )
    assert await client.fetch_company_facts("1") is None
    await client.aclose()


@respx.mock
async def test_company_facts_error_raises(client: SecClient):
    respx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json").mock(
        return_value=httpx.Response(403, text="denied")
    )
    with pytest.raises(SecError):
        await client.fetch_company_facts("1")
    await client.aclose()


@respx.mock
async def test_fetch_history_makes_one_request_for_many_years(client: SecClient):
    data = facts(
        Assets=units(
            entry("2021-09-25", 351002000000),
            entry("2022-09-24", 352755000000),
            entry("2023-09-30", 352583000000),
        )
    )
    route = respx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json").mock(
        return_value=httpx.Response(200, json=data)
    )
    history = await client.fetch_history("320193", end_year=2023, years=5)
    assert [f.bsns_year for f in history] == [2021, 2022, 2023]
    assert route.call_count == 1, "여러 해를 위해 한 번만 호출해야 한다"
    await client.aclose()


# ── 기본 회계연도: 가장 최근 10-K (#46) ─────────────────────────────────────
# 회계연도가 12월에 끝나지 않는 회사(AAPL 9월·MSFT 6월·WMT 1월)는 달력 기준 기본값으로 보면
# 이미 낸 최신 10-K 를 건너뛰고 한 해 전을 보여 준다.

from fin_checkup.sec.normalize import latest_fiscal_year  # noqa: E402


def test_latest_fiscal_year_is_the_newest_10k_period():
    data = facts(
        Assets=units(
            entry("2024-09-28", 1.0),
            entry("2025-09-27", 2.0, filed="2025-10-31"),
            entry("2026-03-28", 3.0, form="10-Q", filed="2026-05-01"),
        )
    )
    assert latest_fiscal_year(data) == 2025


def test_latest_fiscal_year_follows_the_early_january_rule():
    # 52/53주 결산으로 1월 초에 끝난 해는 전년도다 — normalize 와 같은 규칙이어야 그 해를 찾는다.
    data = facts(Assets=units(entry("2026-01-03", 1.0)))
    assert latest_fiscal_year(data) == 2025


def test_latest_fiscal_year_is_none_without_a_10k():
    assert latest_fiscal_year(facts(Assets=units(entry("2026-03-28", 1.0, form="10-Q")))) is None
    assert latest_fiscal_year({"facts": {}}) is None


@respx.mock
async def test_fetch_history_without_end_year_ends_at_the_latest_10k(client: SecClient):
    data = facts(
        Assets=units(
            entry("2024-09-28", 1.0),
            entry("2025-09-27", 2.0),
            entry("2026-09-26", 3.0, filed="2026-10-30"),
        )
    )
    respx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json").mock(
        return_value=httpx.Response(200, json=data)
    )
    history = await client.fetch_history("320193", end_year=None, years=2)
    assert [f.bsns_year for f in history] == [2025, 2026]
    await client.aclose()


# ── 업종: SEC SIC 코드 → 국내와 같은 업종 규칙 (#46, JPM) ─────────────────

from fin_checkup.metrics.sector import Sector, sector_for_sic  # noqa: E402
from fin_checkup.models import Financials, FsDiv, ReportCode  # noqa: E402

GENERAL_SHAPE = Financials(
    corp_code="1", bsns_year=2025, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
    current_assets=10.0, current_liabilities=5.0, total_liabilities=20.0,
)
FINANCIAL_SHAPE = Financials(
    corp_code="1", bsns_year=2025, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
    total_liabilities=20.0,
)


@pytest.mark.parametrize(
    ("sic", "expected"),
    [
        ("6021", Sector.BANKING),  # JPM·BAC 국법은행
        ("6022", Sector.BANKING),
        ("6035", Sector.BANKING),  # 저축기관
        ("6211", Sector.BANKING),  # GS·MS 증권 — 국내 증권(6612)과 같이 매출 기반 지표 제외
        ("6311", Sector.FINANCIAL),  # 생명보험 (MET)
        ("6331", Sector.FINANCIAL),  # 손해보험 (AIG)
        ("6199", Sector.FINANCIAL),  # 금융 서비스 (AXP)
        ("6798", Sector.REAL_ESTATE),  # 리츠
        ("6500", Sector.REAL_ESTATE),
        ("5331", Sector.GENERAL),  # WMT
        ("3571", Sector.GENERAL),  # AAPL
        ("", Sector.GENERAL),
        (None, Sector.GENERAL),
    ],
)
def test_sector_for_sic(sic, expected):
    assert sector_for_sic(sic, GENERAL_SHAPE) is expected


def test_holding_and_blank_check_sic_depends_on_statement_shape():
    # 67xx(지주·기타 투자회사)는 국내 KSIC 64 처럼 비금융 지주도 섞인다 — 재무제표 모양으로 가른다.
    assert sector_for_sic("6719", GENERAL_SHAPE) is Sector.GENERAL
    assert sector_for_sic("6719", FINANCIAL_SHAPE) is Sector.FINANCIAL
    assert sector_for_sic("6770", None) is Sector.FINANCIAL


async def test_fetch_sic(client: SecClient):
    url = "https://data.sec.gov/submissions/CIK0000019617.json"
    with respx.mock:
        respx.get(url).mock(return_value=httpx.Response(200, json={"sic": "6021", "name": "JPM"}))
        assert await client.fetch_sic("19617") == ("6021", True)
    with respx.mock:
        respx.get(url).mock(return_value=httpx.Response(200, json={"sic": ""}))
        assert await client.fetch_sic("19617") == (None, True), "SEC 에 업종이 없는 회사"
    with respx.mock:
        respx.get(url).mock(return_value=httpx.Response(404))
        assert await client.fetch_sic("19617") == (None, False)


async def test_an_unreadable_sic_reply_is_unknown_not_an_exception(client: SecClient):
    url = "https://data.sec.gov/submissions/CIK0000019617.json"
    with respx.mock:
        respx.get(url).mock(return_value=httpx.Response(200, text="<html>maintenance</html>"))
        assert await client.fetch_sic("19617") == (None, False)


@pytest.mark.parametrize("body", ["{}", "<html>maintenance</html>"])
async def test_an_empty_or_unreadable_ticker_list_is_an_error(client: SecClient, body):
    """빈 목록을 받아들이면 모든 티커가 '찾지 못했습니다' 가 된다."""
    with respx.mock:
        respx.get("https://www.sec.gov/files/company_tickers.json").mock(
            return_value=httpx.Response(200, text=body)
        )
        with pytest.raises(SecError):
            await client.fetch_tickers()
