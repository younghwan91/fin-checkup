"""금액·지표 표시 경계값 — 단위가 바뀌는 지점, 0·음수, 압축하지 않는 형식, 잘못된 타입.

기대값은 `format.py` 의 분기 순서를 그대로 따라가 정했다.
"""

from __future__ import annotations

import pytest

from fin_checkup.format import MISSING, chart_scale, format_metric, format_money, format_value
from fin_checkup.metrics.engine import MONEY, Category, Metric
from fin_checkup.metrics.signals import Band, Signal


def metric(value: float | None, unit: str) -> Metric:
    return Metric(
        key="k", label="l", category=Category.STABILITY, value=value, unit=unit,
        signal=Signal.NEUTRAL, description="d", formula="f",
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1e12, "1.0조원"),
        (1e8, "1억원"),
        (12_345_678, "1,235만원"),
        (1e4, "1만원"),
        (9_999, "9,999원"),
        (0, "0원"),
        (-1e4, "-1만원"),
    ],
)
def test_compact_krw_switches_unit_exactly_at_the_unit_size(value, expected):
    assert format_money(value, "KRW") == expected


@pytest.mark.parametrize(
    ("value", "currency", "expected"),
    [
        (999, "USD", "$999"),
        (1_000, "USD", "$1.0K"),
        (1e6, "USD", "$1.0M"),
        (1e9, "USD", "$1.0B"),
        (0, "USD", "$0"),
        (-2_500_000, "USD", "-$2.5M"),
        (2_500_000, "EUR", "EUR 2.5M"),
    ],
)
def test_compact_foreign_currency_units(value, currency, expected):
    assert format_money(value, currency) == expected


@pytest.mark.parametrize(
    ("value", "currency", "expected"),
    [
        (1_234_567, "KRW", "1,234,567원"),
        (-1_234, "KRW", "-1,234원"),
        (1_500_000, "USD", "$1,500,000"),
        (2_500_000, "EUR", "EUR 2,500,000"),
    ],
)
def test_full_format_keeps_every_digit(value, currency, expected):
    assert format_money(value, currency, compact=False) == expected


@pytest.mark.parametrize("currency", ["KRW", "USD"])
def test_missing_money_is_a_dash_in_every_currency(currency):
    assert format_money(None, currency) == MISSING
    assert format_money(None, currency, compact=False) == MISSING


def test_non_numeric_money_is_a_type_error_not_a_silent_string():
    with pytest.raises(TypeError):
        format_money("abc", "KRW")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (None, "%", MISSING),
        (1234.567, "%", "1,234.57%"),
        (0.0, "회", "0.00회"),
        (-12.5, "배", "-12.50배"),
    ],
)
def test_format_metric_ratio_values(value, unit, expected):
    assert format_metric(metric(value, unit)) == expected


@pytest.mark.parametrize(("currency", "expected"), [("KRW", "350억원"), ("USD", "$35.0B")])
def test_money_metric_uses_the_money_formatter(currency, expected):
    assert format_metric(metric(35_000_000_000, MONEY), currency) == expected


@pytest.mark.parametrize(
    ("values", "currency", "expected"),
    [
        ([1e12], "KRW", (1e12, "조원")),
        ([999_999_999_999], "KRW", (1e8, "억원")),
        ([1e8], "KRW", (1e8, "억원")),
        ([99_999_999], "KRW", (1e4, "만원")),
        ([-5e12, 1.0], "KRW", (1e12, "조원")),
        ([1e9], "USD", (1e9, "십억 달러")),
        ([999_999_999], "USD", (1e6, "백만 달러")),
        ([999_999], "USD", (1e3, "천 달러")),
        ([], "USD", (1e3, "천 달러")),
    ],
)
def test_chart_scale_boundaries_use_the_absolute_largest_value(values, currency, expected):
    assert chart_scale(values, currency) == expected


@pytest.mark.parametrize(
    ("value", "band", "expected"),
    [
        (0.99917, Band(3, 1), "0.999배"),  # 디엘 2025 — "1.00배는 1배 미만" 이라고 적혔다
        (2.9982, Band(3, 1), "2.998배"),
        (-0.0004, Band(7, 0), "-0.0004배"),
        (100.004, Band(100, 200, higher_is_better=False), "100.004배"),
        (3.0, Band(3, 1), "3.00배"),
        (1.234, Band(3, 1), "1.23배"),
        (0.99917, None, "1.00배"),
    ],
)
def test_a_value_next_to_its_threshold_never_reads_as_the_other_side(value, band, expected):
    assert format_value(value, "배", band=band) == expected
