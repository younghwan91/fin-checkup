"""회사 페이지 '최근 분기' 섹션에 넘길 값.

사업보고서보다 뒤에 나온 분기보고서가 있을 때만 (`fin_checkup.quarter`).
"""

from __future__ import annotations

from typing import Any

from fin_checkup.quarter import annual_period_months, debt_ratio_not_applicable, newer_than_annual
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import company_context


@company_context("quarter")
def quarter_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """'최근 분기' 섹션 값.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트 (분기 값은 `site.quarters`).

    Returns:
        `quarter`(사업보고서보다 새 분기가 없으면 None)·`quarter_debt_na`(부채비율 ⊘ 사유 또는 None)·
        `period_months`(사업연도 한 기간의 개월 수, 가를 수 없으면 None — `annual_period_months`) 키.
    """
    result = entry.checkup.result
    latest = site.quarters.get(entry.corp.corp_code)
    return {
        "quarter": newer_than_annual(latest, result.bsns_year),
        "quarter_debt_na": debt_ratio_not_applicable(result),
        "period_months": annual_period_months(latest),
    }
