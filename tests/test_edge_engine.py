"""지표 엔진 경계값 — 경계값 포함 여부, 분모 0·None, 자본잠식 경계, 잘못된 입력 타입.

기대값은 `metrics/engine.py`·`metrics/signals.py` 를 읽고 정했다. 경계값 테스트에 쓰는 입력은
나눗셈 결과가 부동소수점으로 정확히 떨어지는 값(100%·150%·200%·1.0배·0.5배 등)만 쓴다.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fin_checkup.metrics import engine
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Band, Signal
from fin_checkup.models import Financials, FsDiv, ReportCode

G, Y, R = Signal.GREEN, Signal.YELLOW, Signal.RED


def fin(**kwargs) -> Financials:
    base = dict(corp_code="00000001", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS)
    return Financials(**{**base, **kwargs})


def measure(key: str, prior: Financials | None = None, **kwargs) -> engine.Metric:
    metric = engine.checkup(fin(**kwargs), prior).by_key(key)
    assert metric is not None, key
    return metric


# ── Band.evaluate: 경계값은 좋은 쪽에 포함된다 ─────────────────────────────


@pytest.mark.parametrize(
    ("value", "expected"),
    [(7.0, G), (6.999, Y), (0.0, Y), (-0.001, R), (float("inf"), G), (float("-inf"), R)],
)
def test_higher_is_better_band_includes_its_boundaries(value, expected):
    assert Band(good=7, warn=0).evaluate(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(-50.0, G), (100.0, G), (100.001, Y), (200.0, Y), (200.001, R)],
)
def test_lower_is_better_band_includes_its_boundaries(value, expected):
    assert Band(good=100, warn=200, higher_is_better=False).evaluate(value) is expected


@pytest.mark.parametrize(("value", "expected"), [(0.0, G), (1.0, G), (-0.01, R)])
def test_band_with_equal_good_and_warn_never_yields_yellow(value, expected):
    # 영업활동현금흐름·FCF 의 경계(0, 0) — 0 은 🟢, 음수는 바로 🔴.
    assert Band(good=0, warn=0).evaluate(value) is expected


# ── 계산 헬퍼: 0 으로 나누지 않고, 없는 값은 None ────────────────────────────


@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [(1.0, 0.0, None), (None, 1.0, None), (1.0, None, None), (0.0, 5.0, 0.0), (-1.0, -4.0, 0.25)],
)
def test_ratio_returns_none_for_missing_or_zero_denominator(numerator, denominator, expected):
    assert engine._ratio(numerator, denominator) == expected


@pytest.mark.parametrize(
    ("current", "prior", "expected"),
    [
        (150.0, 100.0, 50.0),
        (0.0, 100.0, -100.0),
        (100.0, 0.0, None),
        (100.0, -50.0, None),
        (None, 100.0, None),
        (100.0, None, None),
    ],
)
def test_growth_pct_needs_a_positive_base(current, prior, expected):
    assert engine._growth_pct(current, prior) == expected


# ── checkup: 정확히 경계에 놓인 실제 지표 ──────────────────────────────────

PRIOR_REVENUE_1000 = fin(bsns_year=2023, revenue=1000, operating_income=100)

BOUNDARIES = [
    # 부채비율 (낮을수록 좋다, 100/200)
    ("debt_ratio", dict(total_liabilities=1000, total_equity=1000), G),
    ("debt_ratio", dict(total_liabilities=1001, total_equity=1000), Y),
    ("debt_ratio", dict(total_liabilities=2000, total_equity=1000), Y),
    ("debt_ratio", dict(total_liabilities=2001, total_equity=1000), R),
    # 유동비율 (150/100)
    ("current_ratio", dict(current_assets=1500, current_liabilities=1000), G),
    ("current_ratio", dict(current_assets=1499, current_liabilities=1000), Y),
    ("current_ratio", dict(current_assets=1000, current_liabilities=1000), Y),
    ("current_ratio", dict(current_assets=999, current_liabilities=1000), R),
    # 자기자본비율 (50/30)
    ("equity_ratio", dict(total_equity=500, total_assets=1000), G),
    ("equity_ratio", dict(total_equity=499, total_assets=1000), Y),
    ("equity_ratio", dict(total_equity=0, total_assets=1000), R),
    # 이자보상배율 (3/1) — 정확히 1배는 '다 갚는다' 쪽이다
    ("interest_coverage", dict(operating_income=300, interest_expense=100), G),
    ("interest_coverage", dict(operating_income=299, interest_expense=100), Y),
    ("interest_coverage", dict(operating_income=100, interest_expense=100), Y),
    ("interest_coverage", dict(operating_income=99, interest_expense=100), R),
    # 현금흐름/순이익 (1.0/0.5)
    ("ocf_to_net_income", dict(operating_cash_flow=100, net_income=100), G),
    ("ocf_to_net_income", dict(operating_cash_flow=99, net_income=100), Y),
    ("ocf_to_net_income", dict(operating_cash_flow=50, net_income=100), Y),
    ("ocf_to_net_income", dict(operating_cash_flow=49, net_income=100), R),
    # 영업활동현금흐름·FCF (0/0)
    ("operating_cash_flow", dict(operating_cash_flow=0), G),
    ("operating_cash_flow", dict(operating_cash_flow=-1), R),
    ("fcf", dict(operating_cash_flow=100, capex=100), G),
    ("fcf", dict(operating_cash_flow=100, capex=101), R),
    # 수익성 — 손익분기(0)는 적자가 아니다
    ("operating_margin", dict(revenue=1000, operating_income=0), Y),
    ("net_margin", dict(revenue=1000, net_income=0), Y),
    ("roe", dict(net_income=0, total_equity=1000), Y),
    ("roa", dict(net_income=0, total_assets=1000), Y),
]


@pytest.mark.parametrize(
    ("key", "values", "expected"), BOUNDARIES, ids=[f"{k}-{i}" for i, (k, _, _) in enumerate(BOUNDARIES)]
)
def test_signal_at_exact_band_boundaries(key, values, expected):
    assert measure(key, **values).signal is expected


@pytest.mark.parametrize("key", ["revenue_growth", "operating_income_growth"])
def test_flat_year_is_zero_growth_yellow_without_a_turnaround_note(key):
    m = measure(key, prior=PRIOR_REVENUE_1000, revenue=1000, operating_income=100)
    assert m.value == 0.0
    assert m.signal is Y
    assert m.note == ""


@pytest.mark.parametrize(
    ("operating_income", "expected_signal", "has_note"),
    [(10.0, G, True), (-10.0, R, True), (9.0, G, False)],
)
def test_tiny_revenue_note_starts_at_exactly_1000_percent(operating_income, expected_signal, has_note):
    m = measure("operating_margin", revenue=1, operating_income=operating_income)
    assert m.signal is expected_signal
    assert (engine.TINY_REVENUE_NOTE in m.note) is has_note


# ── 분모 0·None: 0 으로 채우지 않는다 ───────────────────────────────────────


def test_zero_equity_makes_roe_unknown_with_the_impairment_reason():
    m = measure("roe", net_income=100, total_equity=0)
    assert m.value is None
    assert m.signal is Signal.UNKNOWN
    assert "자본잠식" in m.note


def test_zero_equity_makes_debt_ratio_red_without_a_value():
    m = measure("debt_ratio", total_liabilities=500, total_equity=0)
    assert m.value is None
    assert m.signal is R
    assert "자본잠식" in m.note


@pytest.mark.parametrize(
    ("key", "values"),
    [
        ("interest_coverage", dict(operating_income=100)),
        ("interest_coverage", dict(interest_expense=100)),
        ("ocf_to_net_income", dict(operating_cash_flow=100)),
        ("fcf", dict(operating_cash_flow=100)),
    ],
)
def test_missing_input_is_unknown_with_the_missing_account_note(key, values):
    m = measure(key, **values)
    assert m.value is None
    assert m.signal is Signal.UNKNOWN
    assert m.note == engine.MISSING_ACCOUNT_NOTE


def test_growth_with_a_prior_but_no_current_value_is_unknown_not_zero():
    m = measure("revenue_growth", prior=PRIOR_REVENUE_1000)
    assert m.value is None
    assert m.signal is Signal.UNKNOWN
    assert m.note == engine.MISSING_ACCOUNT_NOTE


# ── 업종별 경계 ─────────────────────────────────────────────────────────


def _spec(key: str) -> engine.MetricDef:
    return next(d for d in engine.METRIC_DEFS if d.key == key)


@pytest.mark.parametrize(
    ("sector", "expected"),
    [
        (Sector.GENERAL, Band(good=5, warn=0)),
        (Sector.REAL_ESTATE, Band(good=5, warn=0)),
        (Sector.FINANCIAL, Band(good=1.0, warn=0.5)),
        (Sector.BANKING, Band(good=1.0, warn=0.5)),
    ],
)
def test_roa_band_follows_the_sector(sector, expected):
    assert _spec("roa").band_for(sector) == expected


@pytest.mark.parametrize(("value", "expected"), [(1.0, G), (0.5, Y), (0.49, R)])
def test_bank_roa_boundaries(value, expected):
    assert _spec("roa").band_for(Sector.BANKING).evaluate(value) is expected


# ── 결과 묶음 · 입력 타입 ────────────────────────────────────────────────


def test_empty_result_has_unknown_worst_and_no_counts():
    result = engine.CheckupResult(corp_code="x", bsns_year=2024)
    assert result.worst is Signal.UNKNOWN
    assert not result.counts
    assert result.by_key("roe") is None


def test_numeric_string_amounts_are_coerced():
    assert fin(revenue="1000").revenue == 1000.0


@pytest.mark.parametrize("bad", [dict(revenue="abc"), dict(revenue="1,000"), dict(reprt_code="99999")])
def test_non_numeric_amounts_and_unknown_report_codes_are_rejected(bad):
    base = dict(corp_code="1", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS)
    with pytest.raises(ValidationError):
        Financials(**{**base, **bad})
