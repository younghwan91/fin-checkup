"""MCP 도구 결과 안에 되풀이해 들어가는 조각의 모양 — `TypedDict` 라 실행 중엔 그냥 dict 다.

JSON 키·순서·값은 그대로다(직렬화가 바뀌지 않는다). 키를 더하거나 빼면 여기도 고친다 —
`tests/test_config_schemas.py` 가 실제 도구 결과의 키와 여기 선언을 맞대 본다.

값은 사이트 JSON(`docs/api-static.md`)에서 그대로 옮긴 것이 많다. 출처에 없으면 None 이다 — 지어내지 않는다.
"""

from __future__ import annotations

from typing import TypedDict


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


class SignalView(TypedDict):
    """신호 — 정적 JSON `metrics[].signal` 과 같은 모양."""

    #: green·yellow·red·neutral·not_applicable·unknown.
    key: str
    emoji: str
    label: str


class PeerView(TypedDict):
    """대조군 — 정적 JSON `metrics[].peer` 의 필드 가운데 문장에 쓰는 것만 (`PeerStat.to_json`).

    `summary` 는 MCP 가 같은 함수로 다시 쓴다 — 옛 사이트 JSON 의 "상위 N%" 문장을 옮기지 않게.
    기계용 숫자(median·percentile·p10·q1·q3·p90)는 정적 JSON 에만 있다.
    """

    scope: str
    scope_label: str
    sample_size: int
    median_text: str
    summary: str
    #: above·within·below — 가운데 50%(q1~q3)에 견준 값의 자리. ⊘·⚫·분포 없음이면 None.
    position: str | None


class DeltaView(TypedDict):
    """작년 대비 — 정적 JSON `metrics[].delta` 와 같은 이름 (current 는 같은 칸 value 와 같아 뺀다)."""

    previous: float | None
    improved: bool | None
    summary: str | None


class HeadlineView(TypedDict):
    """머리 문장 — 회사 페이지 보드와 같은 생성기(`presentation.metric_headline`)의 굵은 한 줄과 그 틀.

    사이트 부제(작년·업종·시장 문장)는 싣지 않는다 — 같은 칸 delta.summary·peer.summary 가 말한다.
    계산식·경계값도 같은 칸의 formula·threshold_text 에 있다(되풀이하지 않는다).
    """

    #: 머리 문장을 고른 틀(`presentation` 의 T0 ⚫·T1 ⊘·T2 값 없이 판정·T3 구간·T7 ⚪).
    template: str
    lead: str


class MetricView(TypedDict):
    """`diagnose_company` 의 지표 한 칸 (`core._metric_view`). 순서는 엔진 정의 순서.

    `why`·`headline`·`explain_url` 말고는 정적 JSON `metrics[]` 의 필드를 같은 이름·같은 모양으로 싣는다(되풀이하는
    기계용 숫자 thresholds 는 뺀다) — `tests/test_mcp.py` 가 `openapi.json` 의 Metric 스키마로 잰다.
    """

    key: str
    label: str
    category: str
    #: 유한한 수만. 없거나 NaN 이면 None(⚫ — 0 이 아니다).
    value: float | None
    unit: str | None
    value_text: str | None
    signal: SignalView
    formula: str | None
    threshold_text: str | None
    #: 엔진 메모. ⊘·⚫ 는 why 가 같은 사유와 대신 볼 것을 담으니 빈 문자열이다.
    note: str
    peer: PeerView | None
    delta: DeltaView | None
    #: 사이트 회사 페이지 카드와 같은 '왜 이 색' 문장(업종·작년 괄호 없이 — peer·delta 에 있다).
    why: str | None
    #: 회사 페이지 보드와 같은 머리 문장. 사이트 JSON 이 낯선 모양이라 만들 수 없으면 None.
    headline: HeadlineView | None
    explain_url: str


class GroupView(TypedDict):
    """`diagnose_company` 의 질문 묶음 하나 — 회사 페이지 질문 패널과 같다. 판정·개수·색·점수가 없다."""

    #: 엔진 `Category` 값(수익성·안정성·성장성·이익의 질·효율성).
    key: str
    #: `presentation.CATEGORY_QUESTIONS` 의 질문. 답(예/아니오)을 달지 않는다.
    question: str
    #: 그 묶음의 지표 키(metrics 순서).
    metrics: list[str]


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
