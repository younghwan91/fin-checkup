"""최근 분기 주요계정 경계값 — 빈 입력, 못 읽는 날짜, 해를 넘는 분기 이름, 윤일, 0·음수 자본.

기대값은 `quarter.py` 를 읽고 정했다. DART·캐시 없이 도는 순수 함수만 본다.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from fin_checkup import quarter
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import ReportCode


def row(
    reprt: str = "11014",
    sj: str = "BS",
    name: str = "자산총계",
    amount: float | None = 100.0,
    *,
    corp: str = "00000001",
    year: int = 2026,
    fs: str = "CFS",
    dt: str = "2026.09.30 현재",
    order: int = 1,
    currency: str = "KRW",
) -> quarter.KeyAccountRow:
    return quarter.KeyAccountRow(
        corp_code=corp, bsns_year=year, reprt_code=reprt, fs_div=fs, sj_div=sj, account_nm=name,
        ord=order, thstrm_dt=dt, thstrm_amount=amount, frmtrm_dt="2025.12.31 현재",
        frmtrm_amount=None, currency=currency, rcept_no="20261116000001",
    )


def latest(
    liabilities: tuple[float | None, float | None] = (100.0, 80.0),
    equity: tuple[float | None, float | None] = (50.0, 40.0),
    *,
    rcept_no: str = "20261116000001",
    prior_year_end: date | None = date(2025, 12, 31),
    period_end: date = date(2026, 9, 30),
) -> quarter.LatestQuarter:
    flows = tuple(
        quarter.QuarterLine(k, quarter.ACCOUNTS[k][0], None, None, "KRW") for k in quarter.FLOW_KEYS
    )
    stocks = (
        quarter.QuarterLine("total_assets", "자산총계", None, None, "KRW"),
        quarter.QuarterLine("total_liabilities", "부채총계", *liabilities, "KRW"),
        quarter.QuarterLine("total_equity", "자본총계", *equity, "KRW"),
    )
    return quarter.LatestQuarter(
        corp_code="00000001", bsns_year=2026, reprt_code=ReportCode.Q3, fs_div="OFS", rcept_no=rcept_no,
        period_end=period_end, prior_year_end=prior_year_end, currency="KRW", flows=flows, stocks=stocks,
    )


# ── 날짜·기간 이름 ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026.01.01 ~ 2026.09.30", date(2026, 9, 30)),  # 누적 기간이면 끝 날짜
        ("2026.06.30 현재", date(2026, 6, 30)),
        ("2026.13.01", None),  # 달력에 없는 날짜
        ("", None),
        (None, None),
    ],
)
def test_parse_date_takes_the_last_date_or_none(text, expected):
    assert quarter._parse_date(text) == expected


@pytest.mark.parametrize(
    ("end", "expected"),
    [
        (date(2026, 3, 31), "2026년 1~3월"),
        (date(2026, 12, 31), "2026년 10~12월"),
        (date(2026, 2, 28), "2025년 12월~2026년 2월"),
        (date(2026, 1, 31), "2025년 11월~2026년 1월"),
    ],
)
def test_quarter_label_crosses_the_year_when_needed(end, expected):
    assert quarter._quarter_label(end) == expected


def test_prior_period_of_a_leap_day_quarter_end_falls_back_to_feb_28():
    q = latest(period_end=date(2024, 2, 29))
    assert q.prior_period_label == "2022년 12월~2023년 2월"


# ── 수집 대상 분기 ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("today", "count", "expected"),
    [
        # 분기 말일 당일은 아직 끝나지 않은 분기다(엄격한 <).
        (date(2026, 9, 30), 2, [(2026, ReportCode.HALF), (2026, ReportCode.Q1)]),
        (date(2026, 10, 1), 2, [(2026, ReportCode.Q3), (2026, ReportCode.HALF)]),
        (date(2026, 1, 1), 2, [(2025, ReportCode.Q3), (2025, ReportCode.HALF)]),
        (date(2026, 1, 1), 10, [(2025, ReportCode.Q3), (2025, ReportCode.HALF), (2025, ReportCode.Q1)]),
        (date(2026, 11, 26), 0, []),
    ],
)
def test_interim_targets_edges(today, count, expected):
    assert quarter.interim_targets(today, count) == expected


# ── 값 만들기 ───────────────────────────────────────────────────────────


def test_build_quarter_of_nothing_is_none():
    assert quarter.build_quarter([]) is None


def test_build_quarter_without_a_readable_date_is_none():
    assert quarter.build_quarter([row(dt="기준일 없음"), row(sj="IS", name="매출액", dt="")]) is None


def test_period_falls_back_to_the_income_statement_date_without_a_balance_sheet():
    q = quarter.build_quarter([row(sj="IS", name="매출액", dt="2026.01.01 ~ 2026.06.30", currency="")])
    assert q is not None
    assert q.period_end == date(2026, 6, 30)
    assert q.prior_year_end is None
    assert q.prior_year_end_label == "직전 사업연도 말"
    assert q.currency == "KRW", "빈 통화는 KRW"


def test_unknown_report_code_is_rejected():
    with pytest.raises(ValueError):
        quarter.latest_quarters([row(reprt="99999")])


def test_annual_report_rows_are_not_quarters():
    assert quarter.latest_quarters([row(reprt=ReportCode.ANNUAL.value)]) == {}


def test_an_all_empty_newer_quarter_falls_back_to_the_previous_one():
    rows = [row(reprt="11014", amount=None), row(reprt="11012", amount=7.0, dt="2026.06.30 현재")]
    q = quarter.latest_quarters(rows)["00000001"]
    assert q.reprt_code is ReportCode.HALF
    assert q.line("total_assets").current == 7.0


def test_newer_than_annual_of_nothing_is_nothing():
    assert quarter.newer_than_annual(None, 2025) is None


# ── 부채비율·변화 ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("liabilities", "equity", "expected"),
    [
        ((100.0, 80.0), (50.0, 40.0), 200.0),
        ((100.0, 80.0), (0.0, 40.0), None),  # 완전잠식 — 뜻이 없다
        ((100.0, 80.0), (-1.0, 40.0), None),
        ((None, 80.0), (50.0, 40.0), None),
        ((100.0, 80.0), (None, 40.0), None),
    ],
)
def test_debt_ratio_is_none_when_it_has_no_meaning(liabilities, equity, expected):
    assert latest(liabilities, equity).debt_ratio() == expected


def test_has_any_ignores_prior_only_values():
    assert latest((None, 80.0), (None, 40.0)).has_any is False


@pytest.mark.parametrize(
    ("key", "now", "before", "expected"),
    [
        ("operating_income", 5.0, 0.0, "흑자 전환"),
        ("operating_income", 0.0, 5.0, "적자 전환"),
        ("net_income", 0.0, 0.0, ""),
        ("net_income", -5.0, 0.0, ""),
        ("revenue", 0.0, 100.0, "-100.0%"),
        ("revenue", 150.0, 100.0, "+50.0%"),
        ("total_assets", 100.0, -1.0, ""),
    ],
)
def test_change_at_zero_and_sign_boundaries(key, now, before, expected):
    assert quarter.QuarterLine(key, "x", now, before, "KRW").change == expected


def test_missing_line_value_prints_a_dash():
    line = quarter.QuarterLine("revenue", "매출액", None, None, "KRW")
    assert line.current_text == "—" and line.prior_text == "—"


# ── JSON ───────────────────────────────────────────────────────────────


def test_quarter_json_of_nothing_is_null():
    assert quarter.quarter_json(None) is None


def test_quarter_json_without_receipt_number_has_no_links():
    doc = quarter.quarter_json(latest(rcept_no="", prior_year_end=None))
    assert doc["rcept_no"] is None and doc["dart_url"] is None
    assert doc["prior_year_end"] is None
    assert doc["fs_div"] == "OFS"


def test_quarter_json_hides_debt_ratio_values_when_not_applicable():
    doc = quarter.quarter_json(latest(), debt_ratio_na="사유")
    assert doc["debt_ratio"] == {"value": None, "prior": None, "not_applicable": "사유"}


def test_quarter_json_carries_both_debt_ratios_otherwise():
    ratio = quarter.quarter_json(latest())["debt_ratio"]
    assert ratio["value"] == 200.0 and ratio["prior"] == 200.0
    assert "not_applicable" not in ratio


def _result(signal: Signal, note: str) -> SimpleNamespace:
    return SimpleNamespace(metrics=[SimpleNamespace(key="debt_ratio", signal=signal, note=note)])


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (object(), None),
        (SimpleNamespace(metrics=[]), None),
        (_result(Signal.RED, "x"), None),
        (_result(Signal.NOT_APPLICABLE, ""), "이 업종에는 뜻이 없는 지표입니다."),
        (_result(Signal.NOT_APPLICABLE, "a  \n b"), "a b"),
    ],
)
def test_debt_ratio_not_applicable_reason(result, expected):
    assert quarter.debt_ratio_not_applicable(result) == expected
