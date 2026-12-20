"""위험 신호 경계값 — 자본잠식 50%·0, 소유주지분 우선, 연속 기록이 끊기는 조건, 규정 안내 범위.

기대값은 `metrics/redflags.py` 와 `models.Financials.capital_impairment_rate` 를 읽고 정했다.
"""

from __future__ import annotations

import pytest

from fin_checkup.metrics.redflags import detect_red_flags, reference_for
from fin_checkup.models import Financials, FsDiv, Market, ReportCode


def fin(year: int = 2024, **kwargs) -> Financials:
    return Financials(
        corp_code="00000001", bsns_year=year, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, **kwargs
    )


def keys(flags) -> set[str]:
    return {f.key for f in flags}


# ── 자본잠식률 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("capital", "equity", "expected"),
    [
        (1000.0, 500.0, 50.0),
        (1000.0, 1500.0, -50.0),  # 음수 = 잠식 아님
        (0.0, 100.0, None),  # 자본금 0 — 나누지 않는다
        (-10.0, 100.0, None),
        (None, 100.0, None),  # 자본금을 못 찾으면 추정하지 않는다
        (1000.0, None, None),
    ],
)
def test_capital_impairment_rate_edges(capital, equity, expected):
    assert fin(capital_stock=capital, total_equity=equity).capital_impairment_rate == expected


def test_zero_owners_equity_is_used_not_skipped_as_falsy():
    # 0 은 '없음' 이 아니다 — 자본총계로 떨어지면 안 된다.
    assert fin(total_equity=100, owners_equity=0).impairment_equity == 0.0


def test_partial_impairment_fires_at_exactly_50_percent():
    flags = detect_red_flags([fin(capital_stock=1000, total_equity=500)], market=Market.KOSPI)
    flag = next(f for f in flags if f.key == "partial_capital_impairment")
    assert flag.label == "자본잠식률 50% 이상"
    assert flag.detail == "2024년 자본잠식률이 50.0%다."


def test_partial_impairment_is_silent_just_below_50_percent():
    flags = detect_red_flags([fin(capital_stock=1000, total_equity=501)])
    assert "partial_capital_impairment" not in keys(flags)


def test_zero_equity_is_full_impairment_only():
    flags = detect_red_flags([fin(capital_stock=1000, total_equity=0)])
    assert keys(flags) == {"full_capital_impairment"}
    assert flags[0].detail == "2024년 자기자본이 0원으로 0 이하다."


def test_zero_owners_equity_is_full_impairment_and_names_the_basis():
    flags = detect_red_flags([fin(capital_stock=1000, total_equity=100, owners_equity=0)])
    assert keys(flags) == {"full_capital_impairment"}
    assert flags[0].detail == "2024년 지배기업 소유주지분(비지배지분을 뺀 자기자본)이 0원으로 0 이하다."


def test_zero_capital_stock_raises_no_partial_flag():
    assert detect_red_flags([fin(capital_stock=0, total_equity=100)]) == []


def test_unit_suspect_latest_year_is_not_judged_at_all():
    flags = detect_red_flags([fin(capital_stock=1000, total_equity=-1, unit_suspect="의심")])
    assert flags == []


def test_single_year_with_no_values_has_no_flags():
    assert detect_red_flags([fin()]) == []


# ── 연속 영업손실 ────────────────────────────────────────────────────────


def test_break_even_year_breaks_the_loss_streak():
    history = [fin(2021, operating_income=-1), fin(2022, operating_income=0)]
    history += [fin(2023, operating_income=-1), fin(2024, operating_income=-1)]
    assert "consecutive_operating_loss" not in keys(detect_red_flags(history))


def test_missing_year_value_breaks_the_loss_streak():
    history = [fin(2022, operating_income=-5), fin(2023), fin(2024, operating_income=-5)]
    assert "consecutive_operating_loss" not in keys(detect_red_flags(history))


def test_four_year_loss_streak_states_its_length_and_span():
    history = [fin(y, operating_income=-1) for y in (2021, 2022, 2023, 2024)]
    flag = next(f for f in detect_red_flags(history) if f.key == "consecutive_operating_loss")
    assert flag.label == "4년 연속 영업손실"
    assert flag.detail == "2021~2024년 영업이익이 연속 음수다."


# ── 이자보상배율 1 미만 연속 ─────────────────────────────────────────────


@pytest.mark.parametrize(("operating_income", "flagged"), [(100, False), (99, True)])
def test_zombie_streak_needs_coverage_strictly_below_one(operating_income, flagged):
    history = [fin(y, operating_income=operating_income, interest_expense=100) for y in (2022, 2023, 2024)]
    assert ("zombie_streak" in keys(detect_red_flags(history))) is flagged


# ── 흑자인데 영업현금 유출 ───────────────────────────────────────────────


@pytest.mark.parametrize(
    ("net_income", "ocf", "flagged"),
    [(0, -1, False), (1, 0, False), (1, -1, True)],
)
def test_profit_without_cash_needs_strict_profit_and_strict_outflow(net_income, ocf, flagged):
    flags = detect_red_flags([fin(net_income=net_income, operating_cash_flow=ocf)])
    assert ("profit_without_cash" in keys(flags)) is flagged


# ── 규정 안내 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("key", "market"),
    [
        ("full_capital_impairment", None),
        ("full_capital_impairment", Market.KONEX),
        ("full_capital_impairment", Market.OTHER),
        ("profit_without_cash", Market.KOSPI),
        ("no_such_flag", Market.KOSDAQ),
    ],
)
def test_reference_is_empty_outside_known_rules(key, market):
    assert reference_for(key, market) == ""


def test_reference_cites_the_kospi_partial_impairment_article():
    assert "제47조제1항" in reference_for("partial_capital_impairment", Market.KOSPI)
