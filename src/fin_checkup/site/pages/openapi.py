"""`/openapi.json` — 정적 GET 엔드포인트를 OpenAPI 3.1 로. 에이전트·도구가 스키마를 읽고 바로 부르게.

서버가 없는 정적 파일이라 GET 뿐이고 키·호출 제한이 없다. 스키마의 열거값(신호·묶음·업종·시장·보고서·
대조군 범위·지표 키)은 코드의 Enum·`engine.METRIC_DEFS` 에서 만든다 — 엔진이 바뀌면 스키마도 따라간다.
필드 모양은 `pages/api.py`·`pages/search_index.py`·`buildinfo.build_json` 과 같아야 하고,
`tests/test_site_openapi.py` 가 빌드한 JSON 을 이 스키마로 검증한다(선언하지 않은 필드도 잡는다).

공개 스키마에는 `additionalProperties: false` 를 두지 않는다 — 필드를 더하는 건 판을 올리지 않는 변경이라
(`docs/api-static.md`) 받는 쪽이 새 필드에 깨지면 안 된다.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain.agents import AGENT_GUIDANCE
from fin_checkup.metrics.engine import METRIC_DEFS, Category
from fin_checkup.metrics.peers import PeerPosition, PeerScope
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import FsDiv, Market, ReportCode
from fin_checkup.onboarding import REPO_URL
from fin_checkup.site.buildinfo import BUILD_JSON
from fin_checkup.site.buildinfo import SCHEMA_VERSION as BUILD_SCHEMA_VERSION
from fin_checkup.site.charts import HIST_SIGNALS
from fin_checkup.site.context import Site
from fin_checkup.site.history import HISTORY_PATH, SIGNAL_KEYS
from fin_checkup.site.history import SCHEMA_VERSION as HISTORY_SCHEMA_VERSION
from fin_checkup.site.pages.api import SCHEMA_VERSION
from fin_checkup.site.pages.feeds import MARKET_FEED
from fin_checkup.site.pages.llms import API_DOC, LLMS, LLMS_FULL
from fin_checkup.site.pages.market import MARKET_METRIC_SCHEMA_VERSION
from fin_checkup.site.pages.search_index import PATH as SEARCH_INDEX
from fin_checkup.site.registry import Output, page
from fin_checkup.site.structured import DART_TERMS

PATH = "openapi.json"
CODE_PATTERN = "^[0-9A-Z]{6}$"

_REF = "#/components/schemas/"


def _ref(name: str) -> dict[str, str]:
    """components 스키마 참조.

    Args:
        name: 스키마 이름.

    Returns:
        `{"$ref": "#/components/schemas/<name>"}`.
    """
    return {"$ref": _REF + name}


def _obj(props: dict[str, Any], description: str = "") -> dict[str, Any]:
    """모든 필드가 늘 있는 객체 (값이 null 일 수는 있다).

    Args:
        props: 필드 이름 → 스키마. 전부 `required` 가 된다.
        description: 스키마 설명, 비면 싣지 않는다.

    Returns:
        object 스키마.
    """
    schema: dict[str, Any] = {"type": "object", "required": list(props), "properties": props}
    if description:
        schema["description"] = description
    return schema


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    """스키마에 null 을 허용한다.

    Args:
        schema: 원래 스키마 (참조면 `oneOf` 로 감싼다).

    Returns:
        null 도 받는 새 스키마. 원래 dict 는 바꾸지 않는다.
    """
    if "$ref" in schema:
        return {"oneOf": [schema, {"type": "null"}]}
    out = dict(schema)
    kind = out.get("type")
    out["type"] = [kind, "null"] if isinstance(kind, str) else [*kind, "null"]
    if "enum" in out:
        out["enum"] = [*out["enum"], None]
    return out


STR = {"type": "string"}
INT = {"type": "integer"}
NUM = {"type": "number"}
BOOL = {"type": "boolean"}
DATE = {"type": "string", "format": "date"}
SOURCE_CODE = {
    "type": "string",
    "format": "uri",
    "const": REPO_URL,
    "description": "계산식·경계값을 만든 코드의 저장소 (MIT)",
}
CODE = {
    "type": "string",
    "pattern": CODE_PATTERN,
    "description": "KRX 6자리 종목코드",
    "examples": ["005930"],
}


def _enum(values: list[str], description: str = "") -> dict[str, Any]:
    """문자열 열거 스키마.

    Args:
        values: 허용 값들.
        description: 스키마 설명, 비면 싣지 않는다.

    Returns:
        string enum 스키마.
    """
    schema: dict[str, Any] = {"type": "string", "enum": values}
    if description:
        schema["description"] = description
    return schema


def schemas() -> dict[str, Any]:
    """components 의 스키마 전부 — 열거값은 코드의 Enum·`METRIC_DEFS` 에서.

    Returns:
        스키마 이름 → 스키마.
    """
    market = _enum([m.value for m in Market])
    signal = _obj(
        {
            "key": _enum(
                [s.value for s in Signal],
                "green 정상 · yellow 주의 · red 위험 · neutral 측정값(절대 기준 없음) · "
                "not_applicable 해당 없음(⊘, 이 회사에는 뜻이 없어 판정하지 않음 — 업종·적자 등, "
                "이유와 대신 볼 것은 note) · "
                "unknown 데이터 없음(⚫, 값을 낼 수 없음 — 이유는 note. 0 이 아니다)",
            ),
            "emoji": _enum([s.emoji for s in Signal]),
            "label": _enum([s.label for s in Signal]),
        }
    )
    return {
        "Signal": signal,
        "Thresholds": _obj(
            {"good": NUM, "warn": NUM, "higher_is_better": BOOL},
            "higher_is_better 면 값 ≥ good 🟢, ≥ warn 🟡, 그 아래 🔴. 아니면 ≤ good 🟢, ≤ warn 🟡, 그 위 🔴.",
        ),
        "Peer": _obj(
            {
                "scope": _enum([s.value for s in PeerScope], "industry 동종업계 / market 전체 상장사"),
                "scope_label": STR,
                "sample_size": INT,
                "median": _nullable(NUM),
                "median_text": STR,
                "percentile": _nullable(
                    {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 100,
                        "description": "높을수록 그 지표 기준 나은 쪽",
                    }
                ),
                "summary": {
                    "type": "string",
                    "description": "한 줄 — '동종업계 N개사 중앙값 X · "
                    "이 회사는 가운데 50%(q1 ~ q3) 위/안/아래'. 순위·백분위는 문장에 쓰지 않는다",
                },
                "p10": _nullable(NUM),
                "q1": _nullable(NUM),
                "q3": _nullable(NUM),
                "p90": _nullable(NUM),
                "position": _nullable(
                    _enum(
                        [p.value for p in PeerPosition],
                        "이 회사 값이 대조군 가운데 50%(q1~q3) 위(above)·안(within)·아래(below). "
                        "값의 자리이지 좋고 나쁨이 아니다. ⊘·⚫ 이거나 표본이 10개사 미만이면 null",
                    )
                ),
            },
            "대조군 분포. 표본이 5개사 미만이면 metric.peer 가 null. "
            "p10·q1·q3·p90·position 은 schema 1 에 더한 필드.",
        ),
        "Delta": _obj(
            {
                "previous": _nullable(NUM),
                "current": _nullable(NUM),
                "improved": _nullable(
                    {
                        "type": "boolean",
                        "description": "엔진 경계값 방향으로 좋아진 쪽인가. 같거나 경계값이 없는 지표면 null",
                    }
                ),
                "summary": {
                    "type": "string",
                    "description": "한 줄 — '작년 X → 올해 Y (차이 높아짐/낮아짐 · "
                    "높을수록/낮을수록 좋게 보는 지표라 좋아진/나빠진 쪽)'. "
                    "경계값이 없는 지표는 평가 없이 차이만, 같으면 '작년과 같음 (X)'",
                },
            },
            "작년 대비. 작년 값이 없거나 ⊘ 면 metric.delta 가 null.",
        ),
        "Metric": _obj(
            {
                "key": _enum([d.key for d in METRIC_DEFS]),
                "label": STR,
                "category": _enum([c.value for c in Category]),
                "value": _nullable(
                    {"type": "number", "description": "값이 없으면 null(⚫) — 0 으로 채우지 않는다"}
                ),
                "unit": {"type": "string", "description": "%·배·회·money (money 의 통화는 currency)"},
                "value_text": {
                    "type": "string",
                    "description": "화면과 같은 표시 문자열 — '—' 는 쓰지 않는다. ⚫ '데이터 없음', "
                    "값 없는 ⊘ '판정 안 함', 값 없이 판정된 신호는 사유('적자 지속'·'흑자 전환' 등)",
                },
                "signal": _ref("Signal"),
                "formula": {"type": "string", "description": "계산식 — 신호와 함께 늘 보여 준다"},
                "thresholds": _nullable(_ref("Thresholds")),
                "threshold_text": {
                    "type": "string",
                    "description": "경계값 한 줄 — 신호와 함께 늘 보여 준다",
                },
                "note": {"type": "string", "description": "⊘ 면 대신 볼 것, ⚫ 면 왜 값이 없는지"},
                "peer": _nullable(_ref("Peer")),
                "delta": _nullable(_ref("Delta")),
                "previous_signal": {
                    **_nullable(_ref("Signal")),
                    "description": "작년 같은 지표의 신호(delta.previous 를 잰 신호, "
                    "delta 가 없으면 5년 선의 작년 칸). "
                    "작년 재무가 없으면 null. 2026-12 추가",
                },
            }
        ),
        "RedFlag": _obj({"key": STR, "label": STR, "detail": STR, "reference": STR}),
        "Source": {
            "type": "object",
            "required": ["name", "url"],
            "properties": {
                "name": STR,
                "url": {"type": "string", "format": "uri"},
                "params": {
                    "type": "object",
                    "additionalProperties": STR,
                    "description": "OpenDART 요청 파라미터. 인증키는 싣지 않는다 — 각자 발급받아 붙인다",
                },
            },
        },
        "Company": _obj(
            {
                "schema_version": {"type": "integer", "const": SCHEMA_VERSION},
                "disclaimer": {"type": "string", "const": DISCLAIMER},
                "built_on": DATE,
                "fiscal_year": INT,
                "summary_ko": {
                    "type": "string",
                    "description": "측정 결과의 평이한 사실 문단 (평가·권유 없음)",
                },
                "agent_guidance": {"type": "string", "const": AGENT_GUIDANCE},
                "source_code": SOURCE_CODE,
                "company": _obj(
                    {
                        "name": STR,
                        "stock_code": CODE,
                        "corp_code": {"type": "string", "pattern": "^[0-9]{8}$"},
                        "market": _nullable(market),
                        "industry_code": _nullable(STR),
                        "peer_group": _nullable(STR),
                        "sector": _enum([s.value for s in Sector]),
                        "sector_label": STR,
                        "page": STR,
                    }
                ),
                "report": _obj(
                    {
                        "reprt_code": _enum([r.value for r in ReportCode]),
                        "label": STR,
                        "fs_div": _enum([f.value for f in FsDiv], "CFS 연결 / OFS 개별"),
                        "period_months": _nullable(
                            {
                                **INT,
                                "description": "사업연도 한 기간의 개월 수(6개월 결산이면 6). "
                                "분기보고서로 가를 수 없으면 null",
                            }
                        ),
                    }
                ),
                "pending_notice": {
                    **_nullable(STR),
                    "description": "기준 사업연도 보고서가 아직 없어 직전 연도 숫자를 실은 회사의 안내. "
                    "아니면 null. 2026-12 추가",
                },
                "currency": STR,
                "years": {"type": "array", "items": INT},
                "metrics": {"type": "array", "items": _ref("Metric"), "minItems": len(METRIC_DEFS)},
                "restated": {
                    "type": "object",
                    "description": (
                        "재작성 — 추이 키(revenue·operating_income·net_income·operating_cash_flow·"
                        "operating_margin·debt_ratio·current_ratio) → {연도: 다음 해 보고서의 같은 해 값}. "
                        "그해 보고서 값과 1% 넘게 다른 칸만. 없으면 빈 객체"
                    ),
                    "additionalProperties": {
                        "type": "object",
                        "propertyNames": {"pattern": "^[0-9]{4}$"},
                        "additionalProperties": {"type": "number"},
                    },
                },
                "latest_quarter": {
                    "type": ["object", "null"],
                    "description": (
                        "사업보고서 뒤에 나온 최근 분기보고서의 주요계정 (판정 없음). "
                        "flows 는 그 분기 석 달 손익"
                        "(prior = 1년 전 같은 분기), stocks 는 분기 말 재무상태(prior = 직전 사업연도 말). "
                        "못 찾은 값은 null. 그런 분기가 없으면 null"
                    ),
                },
                "red_flags": {"type": "array", "items": _ref("RedFlag")},
                "sources": {"type": "array", "items": _ref("Source")},
            },
            "회사 하나의 측정 결과 (api/c/<code>.json).",
        ),
        "CompanyIndex": _obj(
            {
                "schema_version": {"type": "integer", "const": SCHEMA_VERSION},
                "disclaimer": {"type": "string", "const": DISCLAIMER},
                "built_on": DATE,
                "fiscal_year": INT,
                "source_code": SOURCE_CODE,
                "companies": {
                    "type": "array",
                    "items": _obj(
                        {
                            "stock_code": CODE,
                            "name": STR,
                            "market": _nullable(market),
                            "json": STR,
                            "page": STR,
                        }
                    ),
                },
            },
            "회사 목록, 종목코드순 (api/index.json).",
        ),
        "SearchIndex": _obj(
            {
                "year": INT,
                "built_on": DATE,
                "companies": {
                    "type": "array",
                    "items": _obj(
                        {
                            "name": STR,
                            "code": CODE,
                            "market": {"type": "string", "description": "모르면 빈 문자열"},
                            "sector": STR,
                            "chosung": {"type": "string", "description": "이름의 초성 (ㅅㅅㅈㅈ)"},
                            "aliases": {
                                "type": "array",
                                "items": STR,
                                "description": "공시 이름과 다르게 부르는 이름 — KRX 종목 약명·한글 표기·"
                                "줄임말 표와 로마자 약어 읽기(LG → 엘지). 없으면 빈 목록",
                            },
                            "eng": {
                                "type": "string",
                                "description": "DART 의 영문 회사명 (corpCode.xml corp_eng_name). "
                                "모르면 빈 문자열",
                            },
                        }
                    ),
                },
            },
            "찾기용 최소 필드, 이름순 — 지표 값은 없다 (search-index.json).",
        ),
        "BuildInfo": _obj(
            {
                "schema_version": {"type": "integer", "const": BUILD_SCHEMA_VERSION},
                "disclaimer": {"type": "string", "const": DISCLAIMER},
                "built_at": {"type": "string", "format": "date-time"},
                "built_on": DATE,
                "fiscal_year": INT,
                "fiscal_years_in_data": {"type": "array", "items": INT},
                "expected_fiscal_year": INT,
                "fresh": BOOL,
                "snapshot": _nullable(
                    _obj({"built_on": STR, "built_at": STR, "bsns_years": {"type": "array", "items": INT}})
                ),
                "disclosures": _nullable(_obj({"begin": DATE, "end": DATE, "count": INT})),
                "checked_on": _nullable(DATE),
                "stages": _obj(
                    {
                        "disclosures": {"type": "string", "enum": ["ok", "failed", "skipped"]},
                        "images": {"type": "string", "enum": ["ok", "skipped"]},
                    }
                ),
                "git_sha": _nullable(STR),
                "source_code": SOURCE_CODE,
                "counts": _obj(
                    {"companies": INT, "pending": INT, "skipped": INT, "pages": INT, "files": INT}
                ),
            },
            "빌드 메타 (build.json).",
        ),
        "MarketMetric": _market_metric(),
        "MarketHistory": _obj(
            {
                "schema_version": {"type": "integer", "const": HISTORY_SCHEMA_VERSION},
                "disclaimer": {"type": "string", "const": DISCLAIMER},
                "rows": {
                    "type": "array",
                    "items": _obj(
                        {
                            "built_on": DATE,
                            "fiscal_year": INT,
                            "snapshot": _nullable(
                                {"type": "string", "description": "스냅샷 manifest 의 built_on, 없으면 null"}
                            ),
                            "git_sha": _nullable(STR),
                            "companies": INT,
                            "signals": _metric_map(
                                _obj({k: {"type": "integer", "minimum": 0} for k in SIGNAL_KEYS}),
                                "지표 → 신호별 회사 수. 값이 없는 회사는 unknown(⚫) 에만 센다",
                            ),
                            "median": _metric_map(
                                _nullable(NUM), "지표 → 값이 있는 회사만의 중앙값. 표본이 모자라면 null"
                            ),
                        }
                    ),
                },
            },
            "시장 전체 집계 이력, 오래된 것부터 — signals·median 이 바뀐 빌드만 한 줄씩"
            " (api/market/history.json).",
        ),
    }


def _market_metric() -> dict[str, Any]:
    """`api/market/<metric>.json` — 지표 하나의 시장 히스토그램(`pages/market.metric_json`).

    Returns:
        object 스키마.
    """
    count = {"type": "integer", "minimum": 0}
    per_signal = _obj({s.value: count for s in HIST_SIGNALS})
    return _obj(
        {
            "schema_version": {"type": "integer", "const": MARKET_METRIC_SCHEMA_VERSION},
            "disclaimer": {"type": "string", "const": DISCLAIMER},
            "fiscal_year": INT,
            "metric": _enum([d.key for d in METRIC_DEFS]),
            "label": STR,
            "unit": STR,
            "formula": STR,
            "total": count,
            "n": {**count, "description": "값이 있어 분포에 든 회사 수 = 구간 합 + under + over"},
            "excluded": _obj(
                {
                    "missing": {**count, "description": "⚫ 데이터 없음 — 0 으로 세지 않는다"},
                    "judged_without_value": count,
                    "not_applicable": {**count, "description": "⊘ — 분포에 올리지 않는다"},
                    "other_currency": count,
                },
                "분포에서 뺀 회사. n + 이 네 값 = total",
            ),
            "signals": _obj({k: count for k in SIGNAL_KEYS}, "신호별 회사 수(자기 업종 기준), 합 = total"),
            "judged": {**count, "description": "판정된 회사(🟢🟡🔴) — 시장 몫의 분모"},
            "quantiles": _obj(
                {k: _nullable(NUM) for k in ("p10", "q1", "median", "q3", "p90")},
                "값이 있는 회사만의 분위수. 표본이 모자라면 null",
            ),
            "bins": _nullable(
                _obj(
                    {
                        "scale": _enum(["linear", "log", "symlog"]),
                        "linthresh": _nullable(NUM),
                        "edges": {
                            "type": "array",
                            "items": NUM,
                            "description": "구간 경계(값), 그려진 축에서 같은 폭",
                        },
                        "counts": _obj(
                            {s.value: {"type": "array", "items": count} for s in HIST_SIGNALS},
                            "신호 → 구간마다 회사 수",
                        ),
                        "under": per_signal,
                        "over": per_signal,
                    }
                )
            ),
            "thresholds": {
                "type": "array",
                "items": _obj(
                    {
                        "sector": _enum([s.value for s in Sector]),
                        "good": NUM,
                        "warn": NUM,
                        "higher_is_better": BOOL,
                    }
                ),
            },
        },
        "지표 하나의 시장 분포 (api/market/<metric>.json). 회사 이름·코드 없음.",
    )


def _metric_map(value: dict[str, Any], description: str) -> dict[str, Any]:
    """지표 키 17개 → 같은 모양의 값. 키는 `METRIC_DEFS` 에서.

    Args:
        value: 지표마다의 값 스키마.
        description: 스키마 설명.

    Returns:
        object 스키마 (지표 키 전부 required).
    """
    return _obj({d.key: value for d in METRIC_DEFS}, description)


def _get(
    op_id: str,
    summary: str,
    content: dict[str, Any],
    description: str = "",
    params: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """GET 하나뿐인 path item.

    Args:
        op_id: operationId.
        summary: 한 줄 요약.
        content: 200 응답의 media type → 스키마.
        description: 긴 설명, 비면 싣지 않는다.
        params: 경로 파라미터들, 없으면 None.

    Returns:
        `{"get": <operation>}`.
    """
    op: dict[str, Any] = {
        "operationId": op_id,
        "summary": summary,
        "responses": {"200": {"description": "OK", "content": content}},
    }
    if description:
        op["description"] = description
    if params:
        op["parameters"] = params
    return {"get": op}


def _json_body(name: str) -> dict[str, Any]:
    """JSON 응답 본문 — components 스키마 참조.

    Args:
        name: 스키마 이름.

    Returns:
        `application/json` media type 객체.
    """
    return {"application/json": {"schema": _ref(name)}}


def _text(media: str) -> dict[str, Any]:
    """문자열 응답 본문.

    Args:
        media: media type (`text/markdown` …).

    Returns:
        그 media type 의 string 스키마.
    """
    return {media: {"schema": {"type": "string"}}}


_CODE_PARAM = [{"name": "code", "in": "path", "required": True, "schema": CODE, "example": "005930"}]
_METRIC_PARAM = [
    {
        "name": "metric",
        "in": "path",
        "required": True,
        "schema": _enum([d.key for d in METRIC_DEFS]),
        "example": "operating_margin",
    }
]

DESCRIPTION = (
    "Static JSON/Markdown files of fin-checkup: measured financial-ratio checkups of Korean listed companies,"
    " computed from DART filings. GET only, no key, no rate limit. Find a code with getCompanyIndex or"
    " getSearchIndex, then call getCompany (or getCompanyMarkdown). "
    + AGENT_GUIDANCE
    + f" Full rules for agents: {LLMS}. Field reference: {API_DOC}. Disclaimer: {DISCLAIMER}"
)


def openapi_doc(site: Site) -> dict[str, Any]:
    """`/openapi.json` 문서 (OpenAPI 3.1).

    Args:
        site: 빌드 중인 사이트 (서버 주소·판 번호의 날짜).

    Returns:
        info·servers·paths·components 를 담은 문서.
    """
    server = site.base_url.rstrip("/") if site.has_absolute_base else "."
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "fin-checkup static API",
            "version": f"{SCHEMA_VERSION}.{site.built_on:%Y%m%d}",
            "summary": "Korean listed companies' financial ratios with signal, formula and thresholds.",
            "description": DESCRIPTION,
            # 데이터에 MIT 를 붙이지 않는다 — MIT 는 코드의 라이선스다
            # (docs/api-static.md, structured.py 의 Dataset 과 같은 말).
            "license": {
                "name": "Source data: OpenDART terms of use (MIT covers the fin-checkup code, not this data)",
                "url": DART_TERMS,
            },
            "x-disclaimer": DISCLAIMER,
            "x-agent-guidance": AGENT_GUIDANCE,
        },
        "servers": [{"url": server}],
        "externalDocs": {"description": "JSON field reference", "url": API_DOC},
        "paths": {
            "/api/index.json": _get(
                "getCompanyIndex",
                "Every company: code, name, market, JSON and page paths",
                _json_body("CompanyIndex"),
            ),
            "/api/c/{code}.json": _get(
                "getCompany",
                "One company's 17 metrics with signal, formula, thresholds, peer median, red flags",
                _json_body("Company"),
                "404 if the site has no checkup for that code.",
                _CODE_PARAM,
            ),
            "/c/{code}/index.md": _get(
                "getCompanyMarkdown",
                "The same measurements as one compact Markdown page",
                _text("text/markdown"),
                params=_CODE_PARAM,
            ),
            "/c/{code}.md": _get(
                "getCompanyMarkdownAlias",
                "Alias of getCompanyMarkdown",
                _text("text/markdown"),
                params=_CODE_PARAM,
            ),
            f"/{SEARCH_INDEX}": _get(
                "getSearchIndex",
                "Name, code, market, sector and 초성 for fuzzy lookup (no metric values)",
                _json_body("SearchIndex"),
            ),
            f"/{BUILD_JSON}": _get("getBuildInfo", "Build time, data years, counts", _json_body("BuildInfo")),
            f"/{HISTORY_PATH}": _get(
                "getMarketHistory",
                "Market-wide signal counts and medians per metric, one row per build where they changed",
                _json_body("MarketHistory"),
                "Append-only. Counts come from the same distributions as /market/; companies without a value"
                " are counted only under unknown, never as 0.",
            ),
            "/api/market/{metric}.json": _get(
                "getMarketMetric",
                "One metric's market-wide histogram, judged-company counts and thresholds",
                _json_body("MarketMetric"),
                "Same numbers as /market/. Bins are equal-width on the drawn axis; companies without a value"
                " (unknown) or not applicable are counted in excluded, never in a bin.",
                params=_METRIC_PARAM,
            ),
            f"/{MARKET_FEED}": _get(
                "getDisclosureFeed",
                "Atom feed of recent risk-related DART filings",
                _text("application/atom+xml"),
            ),
            "/feeds/c/{code}.xml": _get(
                "getCompanyFeed", "One company's Atom feed", _text("application/atom+xml"), params=_CODE_PARAM
            ),
            f"/{LLMS}": _get("getLlmsTxt", "Rules and recipe for agents (llmstxt.org)", _text("text/plain")),
            f"/{LLMS_FULL}": _get(
                "getLlmsFullTxt", "llms.txt plus every metric explainer inline", _text("text/plain")
            ),
        },
        "components": {"schemas": schemas()},
    }


@page("openapi")
def openapi_file(site: Site) -> Iterator[Output]:
    """`/openapi.json` 을 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `openapi.json` 하나.
    """
    yield Output(PATH, json.dumps(openapi_doc(site), ensure_ascii=False, indent=1) + "\n")
