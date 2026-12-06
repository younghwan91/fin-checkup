"""SEC companyfacts 정규화 경계값 — 날짜 파싱, 1월 초 결산, 연간 기간 300일 경계, 잘못된 값 타입.

기대값은 `sec/normalize.py` 를 읽고 정했다.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from fin_checkup.models import FsDiv, InterestSource, ReportCode
from fin_checkup.sec import normalize as sec

END = "2023-09-30"


def entry(val, *, end: str = END, start: str | None = None, form: str = "10-K", filed: str = "2023-11-03"):
    e = {"end": end, "val": val, "form": form, "filed": filed}
    if start is not None:
        e["start"] = start
    return e


def facts(cik=None, **tags) -> dict:
    data: dict = {"facts": {"us-gaap": {tag: {"units": {"USD": entries}} for tag, entries in tags.items()}}}
    if cik is not None:
        data["cik"] = cik
    return data


def annual_start(days: int) -> str:
    return (date.fromisoformat(END) - timedelta(days=days)).isoformat()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2023-09-30", date(2023, 9, 30)),
        ("2023-9-30", None),  # 10자가 아니다
        ("2023-02-30", None),  # 달력에 없다
        (20230930, None),
        (None, None),
    ],
)
def test_parse_date_accepts_only_iso_calendar_dates(value, expected):
    assert sec._parse_date(value) == expected


@pytest.mark.parametrize(
    ("end", "expected"),
    [
        (date(2022, 1, 7), 2021),
        (date(2022, 1, 8), 2022),
        (date(2022, 2, 1), 2022),
        (date(2022, 12, 31), 2022),
    ],
)
def test_early_january_cutoff_is_the_seventh(end, expected):
    assert sec._fiscal_year_of(end) == expected


@pytest.mark.parametrize(("days", "kept"), [(sec.MIN_ANNUAL_DAYS, True), (sec.MIN_ANNUAL_DAYS - 1, False)])
def test_annual_flow_needs_at_least_min_annual_days(days, kept):
    fin = sec.normalize_company_facts(
        facts(OperatingIncomeLoss=[entry(50.0, start=annual_start(days))]), 2023
    )
    if kept:
        assert fin is not None and fin.operating_income == 50.0
    else:
        assert fin is None


def test_flow_without_a_start_date_is_not_annual():
    assert sec.normalize_company_facts(facts(OperatingIncomeLoss=[entry(50.0)]), 2023) is None


@pytest.mark.parametrize("bad", ["100", None, [100]])
def test_non_numeric_values_are_skipped(bad):
    assert sec.normalize_company_facts(facts(Assets=[entry(bad)]), 2023) is None


def test_only_usd_units_are_read():
    data = {"facts": {"us-gaap": {"Assets": {"units": {"EUR": [entry(100.0)]}}}}}
    assert sec.normalize_company_facts(data, 2023) is None


@pytest.mark.parametrize("data", [{}, {"facts": {}}, {"facts": {"us-gaap": {}}}])
def test_missing_fact_tree_is_none(data):
    assert sec.normalize_company_facts(data, 2023) is None
    assert sec.latest_fiscal_year(data) is None


def test_negative_gross_interest_expense_is_a_positive_cost():
    fin = sec.normalize_company_facts(facts(InterestExpense=[entry(-80.0, start=annual_start(365))]), 2023)
    assert fin.interest_expense == 80.0
    assert fin.interest_expense_source is InterestSource.INCOME_STATEMENT


def test_negative_interest_paid_is_a_positive_cash_flow_cost():
    fin = sec.normalize_company_facts(
        facts(Assets=[entry(1.0)], InterestPaidNet=[entry(-70.0, start=annual_start(365))]), 2023
    )
    assert fin.interest_expense == 70.0
    assert fin.interest_expense_source is InterestSource.CASH_FLOW


@pytest.mark.parametrize(
    ("cik_in_facts", "cik_arg", "expected"),
    [(None, "", ""), (320193, "", "320193"), (320193, "0000320193", "0000320193")],
)
def test_corp_code_comes_from_the_argument_then_the_facts(cik_in_facts, cik_arg, expected):
    fin = sec.normalize_company_facts(facts(cik_in_facts, Assets=[entry(1.0)]), 2023, cik=cik_arg)
    assert fin.corp_code == expected
    assert (fin.currency, fin.reprt_code, fin.fs_div) == ("USD", ReportCode.ANNUAL, FsDiv.CFS)


def test_zero_minority_interest_counts_as_none_so_parent_equity_is_enough():
    data = facts(
        Assets=[entry(1000.0)],
        LiabilitiesAndStockholdersEquity=[entry(1000.0)],
        StockholdersEquity=[entry(400.0)],
        MinorityInterest=[entry(0.0)],
    )
    assert sec.normalize_company_facts(data, 2023).total_liabilities == 600.0


def test_liabilities_are_not_derived_without_any_equity_line():
    data = facts(Assets=[entry(1000.0)], LiabilitiesAndStockholdersEquity=[entry(1000.0)])
    assert sec.normalize_company_facts(data, 2023).total_liabilities is None
