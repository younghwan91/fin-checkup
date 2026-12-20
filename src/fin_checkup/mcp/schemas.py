"""MCP 도구 결과 안에 되풀이해 들어가는 조각의 모양 — `TypedDict` 라 실행 중엔 그냥 dict 다.

JSON 키·순서·값은 그대로다(직렬화가 바뀌지 않는다). 키를 더하거나 빼면 여기도 고친다 —
`tests/test_config_schemas.py` 가 실제 도구 결과의 키와 여기 선언을 맞대 본다.

값은 사이트 JSON(`docs/api-static.md`)에서 그대로 옮긴 것이 많다. 출처에 없으면 None 이다 — 지어내지 않는다.
"""

from __future__ import annotations

from typing import Any, TypedDict


class CompanyBrief(TypedDict):
    """회사 찾기 결과 한 줄·후보·`recent_risk_disclosures` 의 company (`core._company_brief`)."""

    name: str | None
    stock_code: str
    market: str | None
    sector: str | None
    page_url: str


class SearchHit(CompanyBrief):
    """`search_companies` 결과 한 줄 — 회사 한 줄 + 어떤 별칭으로 맞았는지(`core.search_companies`)."""

    matched_alias: str | None


class PeerView(TypedDict):
    """동종업계 비교 — 사이트 JSON 의 문장을 그대로."""

    scope: str | None
    sample_size: int | None
    median_text: str | None
    summary: str | None


class LastYearView(TypedDict):
    """전년 대비 — 전년 값과 사이트 JSON 의 문장을 그대로."""

    previous: float | None
    summary: str | None


class MetricView(TypedDict):
    """`diagnose_company` 의 지표 한 칸 (`core._metric_view`). 순서는 엔진 정의 순서."""

    key: str
    label: str
    category: str
    #: '🟢 정상' 처럼 이모지 + 이름.
    signal: str
    #: green·yellow·red·neutral·not_applicable·unknown.
    signal_key: str | None
    #: 유한한 수만. 없거나 NaN 이면 None(⚫ — 0 이 아니다).
    value: float | None
    unit: str | None
    value_text: str | None
    formula: str | None
    thresholds: dict[str, Any] | None
    threshold_text: str | None
    peer: PeerView | None
    peer_median: str | None
    last_year: LastYearView | None
    note: str
    why: str | None
    explain_url: str


class DisclosureView(TypedDict):
    """최근 위험 공시 한 건 (`core._disclosure_view`) — 사실과 DART 원문 링크만."""

    date: str
    company: str
    stock_code: str
    title: str
    category: str
    category_label: str
    is_correction: bool
    what_this_type_is: str | None
    dart_url: str
    type_explainer_url: str
