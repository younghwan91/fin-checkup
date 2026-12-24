"""기본 기준연도 — 하드코딩된 2024 를 대체한다.

사업보고서는 결산 후 90일 안에 제출된다(12월 결산이면 이듬해 3월 말).
그래서 4월부터는 직전 연도를, 1~3월에는 그 전 연도를 기본값으로 삼아야
"재무제표가 없습니다"로 시작하지 않는다.
"""

from __future__ import annotations

from datetime import date

from fin_checkup.clock import kst_today
from fin_checkup.fiscal import default_fiscal_year


def test_after_filing_deadline_uses_previous_year():
    assert default_fiscal_year(date(2026, 10, 5)) == 2025
    assert default_fiscal_year(date(2026, 4, 1)) == 2025


def test_before_filing_deadline_uses_two_years_back():
    assert default_fiscal_year(date(2026, 1, 15)) == 2024
    assert default_fiscal_year(date(2026, 3, 31)) == 2024


def test_defaults_to_today_when_not_given():
    today = kst_today()  # 코드와 같은 시계 — UTC 러너는 3/31 15시부터 한 해가 어긋난다
    expected = today.year - 1 if today.month >= 4 else today.year - 2
    assert default_fiscal_year() == expected


# ---------------------------------------------------------------------------
# 증분 수집(collect) — 어느 연도를 볼지, '없음' 을 며칠 믿을지
# ---------------------------------------------------------------------------

from fin_checkup.fiscal import (  # noqa: E402
    collect_years,
    in_filing_season,
    latest_filing_year,
    miss_ttl_days,
)


def test_filing_season_is_march_20_to_april_30_inclusive():
    assert not in_filing_season(date(2026, 3, 19))
    assert in_filing_season(date(2026, 3, 20))
    assert in_filing_season(date(2026, 4, 30))
    assert not in_filing_season(date(2026, 5, 1))
    assert not in_filing_season(date(2026, 11, 22))


def test_latest_filing_year_switches_when_season_starts():
    # 3/20 부터 직전 연도 사업보고서가 들어오기 시작한다 — 사이트 기본값(4월)보다 먼저 받는다.
    assert latest_filing_year(date(2026, 3, 19)) == 2024
    assert latest_filing_year(date(2026, 3, 20)) == 2025
    assert latest_filing_year(date(2026, 11, 22)) == 2025
    assert latest_filing_year(date(2027, 1, 5)) == 2025


def test_collect_years_are_latest_and_previous_newest_first():
    assert collect_years(date(2026, 11, 22)) == [2025, 2024]
    assert collect_years(date(2027, 3, 25)) == [2026, 2025]


def test_miss_ttl_is_short_during_filing_season():
    assert miss_ttl_days(date(2026, 4, 10)) == 3
    assert miss_ttl_days(date(2026, 11, 22)) == 30
    assert miss_ttl_days(date(2026, 4, 10), normal=10, season=1) == 1
    assert miss_ttl_days(date(2026, 6, 1), normal=10, season=1) == 10
