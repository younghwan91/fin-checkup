"""회사 페이지 오른쪽 기둥의 금액 5년 띠와 '표로 보기' 값 — 그림 자체는 `site/charts.py` 가 만든다."""

from __future__ import annotations

from typing import Any

from fin_checkup.site.charts import amount_strip, trend_series
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import company_context


@company_context("trend")
def trend_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """금액 띠와 값 표. 비율의 해마다 그림은 지표 상세의 5년 선(`board.py`)이 싣는다.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트 (쓰지 않는다 — 공급자 형식에 맞춘 인자).

    Returns:
        `amounts`·`trend_series`·`trend_years` 키.
    """
    series = trend_series(entry.checkup)
    return {
        "amounts": amount_strip(entry.checkup),
        "trend_series": series,
        "trend_years": [p.year for p in series[0].points] if series else [],
    }
