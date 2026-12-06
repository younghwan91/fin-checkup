"""KST 날짜·기준 사업연도 경계값 — 연말 자정, naive datetime, 공시 시즌 첫날·마지막 날.

기대값은 `clock.py`·`fiscal.py` 를 읽고 정했다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from fin_checkup.clock import kst_now, kst_today
from fin_checkup.fiscal import (
    collect_years,
    default_fiscal_year,
    in_filing_season,
    latest_filing_year,
    miss_ttl_days,
)


@pytest.mark.parametrize("call", [kst_now, kst_today])
def test_naive_datetime_is_rejected(call):
    with pytest.raises(ValueError, match="naive"):
        call(datetime(2026, 12, 31, 23, 0))


@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        (datetime(2026, 12, 31, 14, 59, 59, tzinfo=UTC), date(2026, 12, 31)),
        (datetime(2026, 12, 31, 15, 0, 0, tzinfo=UTC), date(2027, 1, 1)),
    ],
)
def test_kst_year_rolls_over_at_15_00_utc(utc, expected):
    assert kst_today(utc) == expected


def test_kst_now_keeps_the_instant_and_uses_plus_nine_hours():
    instant = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    converted = kst_now(instant)
    assert converted == instant
    assert converted.utcoffset() == timedelta(hours=9)
    assert converted.hour == 9


@pytest.mark.parametrize(
    ("today", "expected"),
    [(date(2026, 12, 31), 2025), (date(2027, 1, 1), 2025), (date(2027, 4, 1), 2026)],
)
def test_default_fiscal_year_across_the_year_end(today, expected):
    assert default_fiscal_year(today) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [(date(2026, 12, 31), 2025), (date(2027, 1, 1), 2025), (date(2027, 3, 20), 2026)],
)
def test_latest_filing_year_across_the_year_end(today, expected):
    assert latest_filing_year(today) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2028, 2, 29), False),  # 윤일
        (date(2026, 3, 31), True),
        (date(2026, 4, 1), True),
        (date(2026, 12, 31), False),
    ],
)
def test_filing_season_membership(today, expected):
    assert in_filing_season(today) is expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [(date(2026, 3, 19), 30), (date(2026, 3, 20), 3), (date(2026, 4, 30), 3), (date(2026, 5, 1), 30)],
)
def test_miss_ttl_switches_on_the_first_and_last_season_day(today, expected):
    assert miss_ttl_days(today) == expected


@pytest.mark.parametrize(
    ("today", "expected"),
    [(date(2026, 3, 19), [2024, 2023]), (date(2026, 3, 20), [2025, 2024])],
)
def test_collect_years_move_forward_when_the_season_opens(today, expected):
    assert collect_years(today) == expected
