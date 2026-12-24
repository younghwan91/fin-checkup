from __future__ import annotations

from fin_checkup.metrics.changes import detect_changes
from fin_checkup.metrics.engine import checkup
from fin_checkup.models import Financials, FsDiv, ReportCode


def fin(year: int, **kwargs) -> Financials:
    return Financials(
        corp_code="1", bsns_year=year, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, **kwargs
    )


def keys(changes) -> list[str]:
    return [c.key for c in changes]


def test_signal_downgrade_is_detected():
    prior = checkup(fin(2023, total_liabilities=500, total_equity=1000))  # 50% 🟢
    current = checkup(fin(2024, total_liabilities=2500, total_equity=1000))  # 250% 🔴
    changes = detect_changes(current, prior)
    assert "debt_ratio" in keys(changes)
    assert changes[0].downgraded is True


def test_improvement_is_not_reported():
    prior = checkup(fin(2023, total_liabilities=2500, total_equity=1000))
    current = checkup(fin(2024, total_liabilities=500, total_equity=1000))
    assert "debt_ratio" not in keys(detect_changes(current, prior))


def test_large_move_within_same_grade_is_reported():
    # 영업이익률 20% → 12%: 둘 다 🟢이지만 40% 악화.
    prior = checkup(fin(2023, revenue=1000, operating_income=200))
    current = checkup(fin(2024, revenue=1000, operating_income=120))
    changes = detect_changes(current, prior)
    assert "operating_margin" in keys(changes)
    assert changes[0].downgraded is False


def test_small_move_is_ignored():
    prior = checkup(fin(2023, revenue=1000, operating_income=200))
    current = checkup(fin(2024, revenue=1000, operating_income=190))
    assert "operating_margin" not in keys(detect_changes(current, prior))


def test_lower_is_better_direction_is_respected():
    # 부채비율은 낮을수록 좋다. 100%→140%는 악화(둘 다 🟡 경계 안이어도 잡혀야 함).
    prior = checkup(fin(2023, total_liabilities=1000, total_equity=1000))
    current = checkup(fin(2024, total_liabilities=1400, total_equity=1000))
    assert "debt_ratio" in keys(detect_changes(current, prior))


def test_unknown_to_known_is_not_a_downgrade():
    prior = checkup(fin(2023))
    current = checkup(fin(2024, total_liabilities=2500, total_equity=1000))
    for change in detect_changes(current, prior):
        assert change.downgraded is False


def test_nothing_changed_yields_empty():
    prior = checkup(fin(2023, revenue=1000, operating_income=150))
    current = checkup(fin(2024, revenue=1000, operating_income=150))
    assert detect_changes(current, prior) == []


def test_threshold_is_configurable():
    prior = checkup(fin(2023, revenue=1000, operating_income=200))
    current = checkup(fin(2024, revenue=1000, operating_income=190))
    assert "operating_margin" in keys(detect_changes(current, prior, move_threshold=1.0))


def test_not_applicable_metric_is_never_reported_as_a_change():
    """⊘ 는 판정하지 않는다는 뜻이다. 급변 목록에 올리면 판정한 셈이 된다.

    ⊘ 지표엔 경계값이 없어 "높을수록 좋다" 로 기본 처리된다. 은행 부채비율이 1,200% → 800% 로
    줄면 "33% 나쁜 방향" 으로 잡혔다 — 예금이 부채로 잡히는 업종이라 방향 자체에 뜻이 없다.
    """
    from fin_checkup.metrics.sector import Sector

    prior = checkup(fin(2023, total_liabilities=12000, total_equity=1000), sector=Sector.FINANCIAL)
    current = checkup(fin(2024, total_liabilities=8000, total_equity=1000), sector=Sector.FINANCIAL)
    assert "debt_ratio" not in keys(detect_changes(current, prior))


def test_no_move_is_reported_against_a_finance_cost_proxy_year():
    # 작년은 이자 지급액(40배), 올해는 금융원가 대체값(2.5배). 분모가 달라 '94% 악화' 는 거짓이다.
    from fin_checkup.models import InterestSource

    prior = checkup(fin(2023, operating_income=400, interest_expense=10,
                        interest_expense_source=InterestSource.CASH_FLOW))
    current = checkup(fin(2024, operating_income=400, interest_expense=160,
                          interest_expense_source=InterestSource.FINANCE_COSTS))
    assert "interest_coverage" not in keys(detect_changes(current, prior))


def test_a_metric_without_a_band_has_no_bad_direction():
    """회전율은 경계값이 없다 — 줄었다고 "나쁜 방향" 이라 하면 정하지 않은 방향을 지어내는 것이다."""
    prior = checkup(fin(2023, revenue=1000, trade_receivables=100))
    current = checkup(fin(2024, revenue=1000, trade_receivables=400))
    turnover = next(m for m in current.metrics if m.key == "receivable_turnover")
    assert turnover.band is None and turnover.value is not None
    assert "receivable_turnover" not in keys(detect_changes(current, prior))
