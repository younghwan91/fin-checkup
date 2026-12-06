"""DART 계정 정규화 경계값 — 빈 보고서, 금액 없는 줄, 중복 줄, 음수 비용 계정, 잘못된 입력 타입.

기대값은 `dart/normalize.py` 를 읽고 정했다. 못 찾은 값은 0 이 아니라 None 이어야 한다.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fin_checkup.dart.normalize import normalize_statements
from fin_checkup.models import AccountLine, FsDiv, InterestSource, RawStatements, ReportCode

NUMERIC_FIELDS = (
    "total_assets", "total_liabilities", "total_equity", "owners_equity", "current_assets",
    "current_liabilities", "inventories", "trade_receivables", "capital_stock", "revenue",
    "operating_income", "net_income", "interest_expense", "operating_cash_flow", "capex",
    "customer_fund_liabilities",
)


ASSETS = "ifrs-full_Assets"


def line(sj: str, account_id: str, name: str, amount: float | None, currency: str = "KRW") -> AccountLine:
    return AccountLine(
        sj_div=sj, account_id=account_id, account_nm=name, thstrm_amount=amount, currency=currency
    )


def raw(*lines: AccountLine) -> RawStatements:
    return RawStatements(
        corp_code="00000001", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
        lines=list(lines),
    )


def test_report_without_lines_is_all_missing_not_zero():
    fin = normalize_statements(raw())
    for name in NUMERIC_FIELDS:
        assert getattr(fin, name) is None, name
    assert fin.currency == "KRW"
    assert fin.comparative is None
    assert fin.interest_expense_source is None
    assert fin.trade_receivables_source is None
    assert fin.capex_source is None


def test_lines_without_amounts_are_all_missing_and_do_not_set_the_currency():
    fin = normalize_statements(
        raw(
            line("BS", "ifrs-full_Assets", "자산총계", None, "USD"),
            line("IS", "ifrs-full_Revenue", "매출액", None, "USD"),
            line("CF", "ifrs-full_InterestPaid", "이자의 지급", None, "USD"),
        )
    )
    for name in NUMERIC_FIELDS:
        assert getattr(fin, name) is None, name
    assert fin.currency == "KRW", "금액이 있는 줄의 통화만 센다"


def test_duplicated_line_keeps_the_first_value():
    fin = normalize_statements(
        raw(line("BS", ASSETS, "자산총계", 100.0), line("BS", ASSETS, "자산총계", 200.0))
    )
    assert fin.total_assets == 100.0


def test_an_empty_duplicate_does_not_hide_a_later_value():
    fin = normalize_statements(
        raw(line("BS", ASSETS, "자산총계", None), line("BS", ASSETS, "자산총계", 200.0))
    )
    assert fin.total_assets == 200.0


def test_negative_interest_expense_is_stored_as_a_positive_cost():
    fin = normalize_statements(raw(line("IS", "ifrs-full_InterestExpense", "이자비용", -50.0)))
    assert fin.interest_expense == 50.0
    assert fin.interest_expense_source is InterestSource.INCOME_STATEMENT


def test_negative_finance_costs_are_stored_as_a_positive_proxy():
    fin = normalize_statements(raw(line("IS", "ifrs-full_FinanceCosts", "금융원가", -70.0)))
    assert fin.interest_expense == 70.0
    assert fin.interest_expense_source is InterestSource.FINANCE_COSTS


def test_net_income_parts_with_one_empty_line_are_not_summed():
    fin = normalize_statements(
        raw(
            line("IS", "ifrs-full_ProfitLossAttributableToOwnersOfParent", "지배기업 소유주지분", 90.0),
            line("IS", "ifrs-full_ProfitLossAttributableToNoncontrollingInterests", "비지배지분", None),
        )
    )
    assert fin.net_income is None


# ── 입력 타입 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("given", "expected"), [("12.5", 12.5), ("-3", -3.0), (None, None)])
def test_account_line_coerces_plain_numeric_strings(given, expected):
    parsed = AccountLine(sj_div="BS", account_id="a", account_nm="n", thstrm_amount=given)
    assert parsed.thstrm_amount == expected


@pytest.mark.parametrize("given", ["1,234", "-", "abc"])
def test_account_line_rejects_unparsed_dart_amount_text(given):
    # 쉼표·'-' 는 클라이언트(`dart.client._amount`)가 먼저 걸러야 한다. 모델은 그대로 받지 않는다.
    with pytest.raises(ValidationError):
        AccountLine(sj_div="BS", account_id="a", account_nm="n", thstrm_amount=given)


def test_raw_statements_reject_an_unknown_report_code():
    with pytest.raises(ValidationError):
        RawStatements(corp_code="1", bsns_year=2024, reprt_code="99999", fs_div=FsDiv.CFS)


def test_raw_statements_accept_the_report_code_value():
    statements = RawStatements(corp_code="1", bsns_year=2024, reprt_code="11011", fs_div="OFS")
    assert statements.reprt_code is ReportCode.ANNUAL
    assert statements.fs_div is FsDiv.OFS
