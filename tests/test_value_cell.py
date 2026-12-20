"""값 칸 글자 — "—" 하나로 세 상태(⚫·값 없는 ⊘·값 없이 판정된 🔴)를 섞지 않는다.

국내 재무제표에서 "-" 는 0 을 뜻하는 관행이라 "—" 가 0 으로 읽힌다(2026-12-14 분석 보고). 그래서
⚫ 는 "데이터 없음", ⊘ 는 "판정 안 함", 값 없이 판정된 신호는 그 사유("적자 지속" 등)를 적는다.
⊘ 에 "0.00회" 같은 값을 적지 않는다 — 판정하지 않는 지표의 0 은 나쁜 값으로 읽힌다.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fin_checkup.metrics.engine import (
    Category,
    Metric,
    _debt_ratio_override,
    _interest_coverage_override,
    _turnaround,
)
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import InterestSource
from fin_checkup.presentation import (
    JUDGED_FALLBACK,
    NO_DATA_TEXT,
    NOT_JUDGED_TEXT,
    judged_reason,
    value_text,
)


def metric(value: float | None, signal: Signal, note: str = "", unit: str = "%") -> Metric:
    return Metric(
        key="k", label="지표", category=Category.PROFITABILITY, value=value, unit=unit,
        signal=signal, description="", formula="a ÷ b", note=note,
    )


def test_missing_says_no_data_instead_of_a_dash():
    assert value_text(metric(None, Signal.UNKNOWN)) == NO_DATA_TEXT == "데이터 없음"


@pytest.mark.parametrize("value", [None, 0.0])
def test_not_applicable_without_a_meaningful_value_says_not_judged(value):
    assert value_text(metric(value, Signal.NOT_APPLICABLE, unit="회")) == NOT_JUDGED_TEXT == "판정 안 함"


def test_not_applicable_with_a_value_keeps_the_number():
    assert value_text(metric(1211.734, Signal.NOT_APPLICABLE)) == "1,211.73%"


def test_judged_without_value_shows_the_reason():
    m = metric(None, Signal.RED, "적자가 이어지고 손실 폭이 커졌다.")
    assert value_text(m) == "적자 지속"


def _engine_judged_without_value_notes() -> list[tuple[Signal, str]]:
    """엔진이 값 없이 신호를 붙이는 모든 경로의 (신호, 비고)."""
    turnarounds = [_turnaround(c, p) for c, p in ((5, -1), (0, -1), (-1, -1), (-0.5, -1), (-2, -1))]
    equity = _debt_ratio_override(SimpleNamespace(total_equity=-1), None, None)
    no_interest = [
        SimpleNamespace(interest_expense=0, interest_expense_source=src)
        for src in (InterestSource.FINANCE_COSTS, InterestSource.INCOME_STATEMENT)
    ]
    interest = [_interest_coverage_override(cur, None, None) for cur in no_interest]
    return [r for r in (*turnarounds, equity, *interest) if r is not None and r[0] is not Signal.UNKNOWN]


@pytest.mark.parametrize("signal,note", _engine_judged_without_value_notes())
def test_every_engine_judged_without_value_note_has_a_short_reason(signal, note):
    """엔진에 값 없이 판정하는 경로를 더하면 사유도 함께 더해야 한다 — 빠지면 '카드 참고' 로 떨어진다."""
    reason = judged_reason(metric(None, signal, note))
    assert reason != JUDGED_FALLBACK, note
    assert "—" not in reason


@pytest.mark.parametrize("signal", list(Signal))
def test_no_state_ever_renders_a_dash(signal):
    for value in (None, 0.0, 3.0):
        assert "—" not in value_text(metric(value, signal, "아무 비고"))
