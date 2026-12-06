"""회사 페이지 차트 섹션에 넘길 값 — 그림 자체는 `site/charts.py` 가 만든다."""

from __future__ import annotations

from typing import Any

from fin_checkup.site.charts import peer_strips, signal_heatmap, trend_panels, years_of
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import company_context


@company_context("trend")
def trend_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """추이 패널과 신호 히트맵 값.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트 (쓰지 않는다 — 공급자 형식에 맞춘 인자).

    Returns:
        `trend_panels`·`trend_years`·`signal_heatmap` 키.
    """
    panels = trend_panels(entry.checkup)
    return {
        "trend_panels": panels,
        "trend_years": years_of(panels),
        "signal_heatmap": signal_heatmap(entry.checkup),
    }


@company_context("peer_strip")
def peer_strip_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """대조군 안 위치 띠 값.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트 (쓰지 않는다 — 공급자 형식에 맞춘 인자).

    Returns:
        `peer_strips` 키 하나.
    """
    return {"peer_strips": peer_strips(entry.checkup)}
