"""정적 JSON `/api/c/<종목코드>.json` · `/api/index.json` — 개발자가 같은 데이터를 다시 쓰게.

스키마는 `docs/api-static.md` 에 적는다. 필드를 빼거나 뜻을 바꾸면 `SCHEMA_VERSION` 을 올린다
(필드를 더하는 것만으로는 올리지 않는다).

회사 페이지와 같은 값만 싣는다 — 판정은 `metrics.engine`, 경계값 문장은 `presentation.band_text`,
대조군·작년 대비는 `service.Checkup` 이 이미 만든 것. 여기서 새로 판정하지 않는다.
없는 값은 `null`(⚫), 업종에 맞지 않는 지표는 `signal.key == "not_applicable"`(⊘) + `note` 에 대신 볼 것.
DART 인증키는 어디에도 싣지 않는다 — 출처는 요청 파라미터만 적는다.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain.agents import AGENT_GUIDANCE
from fin_checkup.explain.summary import facts_summary
from fin_checkup.metrics.engine import Metric
from fin_checkup.metrics.peers import PeerStat, SelfDelta
from fin_checkup.metrics.sector import peer_group_for
from fin_checkup.metrics.signals import Signal
from fin_checkup.onboarding import REPO_URL
from fin_checkup.presentation import band_text, value_text
from fin_checkup.quarter import (
    annual_period_months,
    debt_ratio_not_applicable,
    newer_than_annual,
    quarter_json,
)
from fin_checkup.site.board import previous_signal
from fin_checkup.site.charts import trend_series, zone_spark_years
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import Output, page

if TYPE_CHECKING:
    from fin_checkup.service import Checkup

SCHEMA_VERSION = 1

DART_API = "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"


def _number(value: float | None) -> float | None:
    """JSON 에 NaN·Infinity 는 없다. 유한하지 않은 값은 '없음' 으로 낸다 — 0 으로 채우지 않는다.

    Args:
        value: 원래 값.

    Returns:
        소수 여섯째 자리로 반올림한 값, 없거나 유한하지 않으면 None.
    """
    if value is None or not math.isfinite(value):
        return None
    return round(value, 6)


def _signal(signal: Signal) -> dict[str, str]:
    """신호를 JSON 객체로.

    Args:
        signal: 판정된 신호.

    Returns:
        `key`·`emoji`·`label`.
    """
    return {"key": signal.value, "emoji": signal.emoji, "label": signal.label}


def _peer(stat: PeerStat | None) -> dict[str, Any] | None:
    """대조군 통계를 JSON 객체로 (MCP `diagnose_company` 와 같은 모양 — `PeerStat.to_json`).

    Args:
        stat: 대조군 통계 (없을 수 있다).

    Returns:
        범위·표본 수·중앙값·백분위·요약 문장 + 분포(p10·q1·q3·p90)·자리(position), 통계가 없으면 None.
    """
    return None if stat is None else stat.to_json()


def _delta(delta: SelfDelta | None) -> dict[str, Any] | None:
    """작년 대비 변화를 JSON 객체로.

    Args:
        delta: 작년 대비 변화 (없을 수 있다).

    Returns:
        작년·올해 값·나아졌는지(그대로면 None)·요약 문장, 변화 정보가 없으면 None.
    """
    if delta is None:
        return None
    return {
        "previous": _number(delta.previous),
        "current": _number(delta.current),
        "improved": None if delta.unchanged else delta.improved,
        "summary": delta.summary,
    }


def previous_signals(data: Checkup) -> dict[str, Signal | None]:
    """지표 key → 작년 신호 — `delta.previous` 를 잰 신호, 작년 대비가 없으면 5년 선의 작년 칸.

    두 해만 엔진을 돌린다(올해·작년). 작년 재무가 없거나 단위가 의심스러우면 None.

    Args:
        data: 회사 진단 결과.

    Returns:
        지표 key → 작년 신호 또는 None.
    """
    if not data.history:
        return {}
    year = data.history[-1].bsns_year
    return {
        key: previous_signal(points, year, data.deltas.get(key))
        for key, points in zone_spark_years(data, years=2).items()
    }


def _metric(
    metric: Metric,
    peer: PeerStat | None,
    delta: SelfDelta | None,
    currency: str,
    previous: Signal | None = None,
) -> dict[str, Any]:
    """지표 하나를 JSON 객체로 — 값·신호·계산식·경계값·대조군·작년 대비·작년 신호.

    Args:
        metric: 엔진이 판정한 지표.
        peer: 그 지표의 대조군 통계 (없을 수 있다).
        delta: 그 지표의 작년 대비 변화 (없을 수 있다).
        currency: 금액 표시 통화.
        previous: 작년 신호(`previous_signals`). 없으면 None.

    Returns:
        `docs/api-static.md` 의 `metrics[]` 항목 하나.
    """
    band = metric.band
    return {
        "key": metric.key,
        "label": metric.label,
        "category": metric.category.value,
        "value": _number(metric.value),
        "unit": metric.unit,
        # 화면과 같은 표시 문자열 (`presentation.value_text`). "—" 는 없다 — ⚫ "데이터 없음",
        # 값 없는 ⊘ "판정 안 함", 값 없이 판정된 신호는 사유("적자 지속" 등). 숫자는 `value` 에.
        "value_text": value_text(metric, currency),
        "signal": _signal(metric.signal),
        "formula": metric.formula,
        "thresholds": None
        if band is None
        else {"good": band.good, "warn": band.warn, "higher_is_better": band.higher_is_better},
        "threshold_text": band_text(metric),
        "note": metric.note,
        "peer": _peer(peer),
        "delta": _delta(delta),
        # 작년 같은 지표의 신호(`previous_signals`). 없으면 null. 2026-12 에 더한 필드(판 그대로).
        "previous_signal": None if previous is None else _signal(previous),
    }


def restated_values(data: Checkup) -> dict[str, dict[str, float]]:
    """추이 키(revenue·operating_margin …) → {"연도": 다음 해 보고서 기준 값}. 재작성 칸이 없으면 뺀다.

    Args:
        data: 회사 진단 결과 (추이를 만들 이력 포함).

    Returns:
        재작성된 칸이 있는 추이만, 추이 키 → {연도 문자열: 값}.
    """
    out: dict[str, dict[str, float]] = {}
    for series in trend_series(data):
        found = {str(p.year): _number(p.restated) for p in series.points if p.restated is not None}
        if found:
            out[series.key] = found
    return out


def company_json(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 하나의 `/api/c/<종목코드>.json` 문서.

    Args:
        entry: 회사.
        site: 빌드 중인 사이트. MCP 로컬·실시간 모드는 `built_on` 만 있는 간이 객체를 넘긴다.

    Returns:
        스키마 `SCHEMA_VERSION` 의 회사 문서 (면책 문구·출처 포함, 인증키 없음).
    """
    data = entry.checkup
    latest = data.history[-1]
    result = data.result
    company = data.company
    industry_code = company.industry_code if company else None
    previous = previous_signals(data)
    return {
        "schema_version": SCHEMA_VERSION,
        "disclaimer": DISCLAIMER,
        "built_on": site.built_on.isoformat(),
        "fiscal_year": latest.bsns_year,
        # 기준 사업연도 보고서가 아직 없어 직전 연도로 남긴 회사의 안내. 아니면 null. 2026-12 에 더한 필드.
        "pending_notice": entry.pending_notice or None,
        # 평이한 사실 문단과 에이전트용 고정 안내 (schema 1 에 더한 필드 — 판은 그대로).
        "summary_ko": facts_summary(data),
        "agent_guidance": AGENT_GUIDANCE,
        # 계산식·경계값을 만든 코드의 출처(MIT). 2026-12 에 더한 필드 — 판은 그대로.
        "source_code": REPO_URL,
        "company": {
            "name": entry.name,
            "stock_code": entry.stock_code,
            "corp_code": entry.corp.corp_code,
            "market": company.market.value if company and company.market else None,
            "industry_code": industry_code or None,
            "peer_group": peer_group_for(industry_code) or None,
            "sector": result.sector.value,
            "sector_label": result.sector.label,
            "page": entry.path,
        },
        "report": {
            "reprt_code": latest.reprt_code.value,
            "label": latest.reprt_code.label,
            "fs_div": latest.fs_div.value,
            # 사업연도 한 기간의 개월 수(6개월 결산 리츠는 6). 분기보고서로 가를 수 없으면 null.
            # 2026-12 에 더한 키.
            "period_months": annual_period_months(getattr(site, "quarters", {}).get(entry.corp.corp_code)),
        },
        "currency": result.currency,
        "years": [f.bsns_year for f in data.history],
        "metrics": [
            _metric(m, data.peers.get(m.key), data.deltas.get(m.key), result.currency, previous.get(m.key))
            for m in result.metrics
        ],
        # 추이 칸 중 다음 해 보고서가 같은 해를 1% 넘게 다르게 적은 값(재작성). 추이 키 → {연도: 값}.
        # 2026-11 에 더한 필드 — 판(schema_version)은 그대로, 없던 키가 생길 뿐이다.
        "restated": restated_values(data),
        # 사업보고서 뒤에 나온 최근 분기 주요계정 (판정 없음). 없으면 null. 2026-11 에 더한 필드.
        "latest_quarter": quarter_json(
            # MCP 로컬·실시간 모드는 Site 대신 간이 객체를 넘긴다 — 분기 값이 없으면 null.
            newer_than_annual(getattr(site, "quarters", {}).get(entry.corp.corp_code), result.bsns_year),
            debt_ratio_not_applicable(result),
        ),
        "red_flags": [
            {"key": f.key, "label": f.label, "detail": f.detail, "reference": f.reference}
            for f in data.red_flags
        ],
        "sources": [
            {
                "name": "OpenDART 단일회사 전체 재무제표",
                "url": DART_API,
                # 인증키(crtfc_key)는 싣지 않는다 — 각자 발급받아 붙인다.
                "params": {
                    "corp_code": entry.corp.corp_code,
                    "bsns_year": str(latest.bsns_year),
                    "reprt_code": latest.reprt_code.value,
                    "fs_div": latest.fs_div.value,
                },
            },
            {"name": "금융감독원 전자공시시스템(DART)", "url": "https://dart.fss.or.kr/"},
        ],
    }


def index_json(site: Site) -> dict[str, Any]:
    """회사 목록 `/api/index.json` 문서.

    Args:
        site: 빌드 중인 사이트.

    Returns:
        회사마다 코드·이름·시장·JSON 경로·페이지 경로, 종목코드 순.
    """
    return {
        "schema_version": SCHEMA_VERSION,
        "disclaimer": DISCLAIMER,
        "built_on": site.built_on.isoformat(),
        "fiscal_year": site.year,
        "source_code": REPO_URL,
        "companies": [
            {
                "stock_code": e.stock_code,
                "name": e.name,
                "market": e.checkup.company.market.value
                if e.checkup.company and e.checkup.company.market
                else None,
                "json": f"api/c/{e.stock_code}.json",
                "page": e.path,
            }
            for e in sorted(site.companies, key=lambda e: e.stock_code)
        ],
    }


def _dump(doc: dict[str, Any]) -> str:
    """JSON 문서를 공백 없는 한 줄 문자열로.

    Args:
        doc: 직렬화할 문서.

    Returns:
        줄바꿈으로 끝나는 JSON 텍스트.

    Raises:
        ValueError: NaN·Infinity 가 섞여 있을 때 (`allow_nan=False`).
    """
    return json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


@page("api")
def api_files(site: Site) -> Iterator[Output]:
    """정적 JSON 파일 — 회사마다 하나와 회사 목록.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `api/c/<종목코드>.json` 들과 `api/index.json`.
    """
    for entry in site.companies:
        yield Output(f"api/c/{entry.stock_code}.json", _dump(company_json(entry, site)))
    yield Output("api/index.json", _dump(index_json(site)))
