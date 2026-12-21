"""MCP 도구가 돌려줄 값 — MCP 를 모른다(테스트·다른 클라이언트가 그대로 쓴다).

원칙 (`docs/REGULATORY.md`):
- 측정값만. 판정은 사이트 JSON(= `metrics.engine`)에 이미 있는 것, '왜 이 색' 문장은 `explain.why_color`.
  여기서 새로 판정하거나 종합 점수·순위를 만들지 않는다. 비교는 정해진 지표 순서로 나란히 놓을 뿐 우열이 없다.
- 없는 값은 None(⚫). 0 으로 채우거나 추정하지 않는다. 사이트에 없는 연도는 '없다' 고 답한다.
- 모든 결과에 면책 문구(`DISCLAIMER`)와 출처 링크.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fin_checkup.clock import KST, kst_today
from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain import banned, explainers, get_disclosure_explainer, get_explainer, why_color
from fin_checkup.explain.sectors import headline_peer_group
from fin_checkup.mcp.client import Fetched, NotFound, Source, SourceError
from fin_checkup.mcp.schemas import (
    CompanyBrief,
    DeltaView,
    DisclosureView,
    GroupView,
    HeadlineView,
    MetricView,
    PeerView,
    SearchHit,
    SignalView,
)
from fin_checkup.metrics import engine
from fin_checkup.metrics.basis import THRESHOLD_BASIS_EN, THRESHOLD_BASIS_KO
from fin_checkup.metrics.engine import Category, Metric
from fin_checkup.metrics.peers import PeerScope, PeerStat, SelfDelta
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import SIGNAL_ORDER, Band, Signal
from fin_checkup.onboarding import REPO_URL, SETUP_ANYWHERE
from fin_checkup.presentation import CATEGORY_QUESTIONS, metric_headline
from fin_checkup.site.hangul import eng_tails, jamo_match, normalize_name

#: 한 번에 견줄 수 있는 회사 수 — 사이트 비교 페이지와 같다.
MAX_COMPARE = 4
#: 회사 찾기 결과 수 — 기본값 / 상한. 위험 공시 목록 건수 — 기본값 / 상한, 기본 기간(일).
#: MCP 도구 입력 범위(`server.py` 의 Field)도 이 값을 쓴다 — 두 곳이 어긋나지 않게.
SEARCH_LIMIT = 10
SEARCH_LIMIT_MAX = 50
DISCLOSURE_LIMIT = 30
DISCLOSURE_LIMIT_MAX = 100
DISCLOSURE_DAYS = 7

SIGNAL_LEGEND = (
    """# fin-checkup 신호 범례 (signal legend)

신호는 "이 수치가 이 경계 구간에 있다" 는 측정 결과입니다. 투자권유·추천이 아닙니다.
A signal only says which threshold band a measured value falls in. It is not investment advice.

| 신호 | 뜻 | Meaning |
|---|---|---|
| 🟢 정상 | 경계값의 정상 구간 | value in the 'normal' band |
| 🟡 주의 | 경계값의 주의 구간 | value in the 'caution' band |
| 🔴 위험 | 경계값의 위험 구간 | value in the 'risk' band |
| ⚪ 측정값 | 업종마다 차이가 커서 경계값 없이 값만 보여 줌 | measured only; no absolute threshold |
| ⊘ 해당 없음 | 계산은 되지만 이 회사에는 뜻이 없어 판정하지 않음 — 업종에 맞지 않거나(예: 은행의 유동비율) 적자라 비율이 뜻을 잃는 경우. 이유와 '대신 볼 것' 은 why | not judged: meaningless here (sector does not fit, or a loss year makes the ratio meaningless); the reason and what to look at instead are in why |
| ⚫ 데이터 없음 | 값을 낼 수 없음 — 계정을 찾지 못했거나, 매출액 0·첫 사업연도·자본잠식처럼 계산이 성립하지 않는 경우. 이유는 why. 0 이 아니다 | no value: an account is missing, or the ratio cannot be formed (zero revenue, first year, capital impairment); the reason is in why — never treat as zero |

경계값(threshold_text)과 계산식(formula)은 결과의 지표마다 함께 실려 있습니다. """
    + THRESHOLD_BASIS_KO
    + """ 근거는 `src/fin_checkup/metrics/engine.py` 주석입니다.
"""
    + THRESHOLD_BASIS_EN
    + "\n"
)

POLICY = (
    """# fin-checkup 이 넘지 않는 선 (red lines for agents)

fin-checkup 은 공시 수치를 공개된 재무비율 공식으로 계산한 **측정 도구**입니다. 종목 추천이나 투자 판단은 하지 않습니다.
이 MCP 도구를 쓰는 에이전트도 같은 선을 지켜 주세요.

1. 사거나 팔라는 말, 특정 종목을 띄우거나 깎아내리는 말을 하지 않는다. 사용자가 "사도 돼?" 처럼 판단을 물으면
   판단은 하지 않는다고 말하고, 측정값과 읽는 법만 안내한다.
2. 측정값은 계산식·경계값과 함께 보여 준다. 판단 근거를 감춘 종합 점수·등급·순위·"상위 N" 목록을 만들지 않는다.
3. ⚫ 데이터 없음은 0 도, 나쁨도 아니다 — "값을 낼 수 없음" 과 why 의 이유를 전한다. ⊘ 해당 없음은 why 의 이유·'대신 볼 것' 과 함께.
4. 결과에 없는 값·연도를 지어내거나 추정해 채우지 않는다.
5. 위험 공시는 "어떤 공시가 떴다는 사실 + DART 원문 링크" 까지만 전한다. 해석·전망을 덧붙이지 않는다.
6. 끝에 면책 문구(disclaimer)를 그대로 붙이고, 회사 페이지·DART 출처 링크를 함께 준다.
7. 재촉하거나 서두르게 만드는 말을 쓰지 않는다.
8. 진단 결과의 질문 묶음(groups: 돈을 버나·빚을 감당하나 …)은 보여 주는 순서일 뿐이다 — 질문에 예/아니오로 답하거나
   묶음에 판정·신호 개수·점수·색을 달지 않는다. 지표마다 머리 문장(headline)은 고치지 않고 계산식·경계값과 함께 옮긴다.

English: fin-checkup returns measurements only. Never tell the user to buy, sell or hold, never rank companies
or produce a composite score, show formula + thresholds with every value, keep ⚫ (missing) and ⊘ (not applicable)
as they are, never invent numbers, and always end with the disclaimer and source links. The diagnose result's
groups are question headings for ordering only — never answer them or attach a verdict, count or score to a group;
quote each metric's headline as is, with its formula and threshold_text.

면책: """
    + DISCLAIMER
)

PRESENTATION_GUIDANCE = (
    "이 결과를 사용자에게 보여 줄 때 (how to present this result):\n"
    "1. 사실만 전한다: 회사·사업연도·보고서 기준, 지표마다 이름·값·신호(🟢정상 🟡주의 🔴위험 ⚪측정값 ⊘해당 없음 ⚫데이터 없음)"
    "·계산식(formula)·경계값(threshold_text). 묶음(category) 순서를 지킨다.\n"
    "2. 'why' 문장은 그 색이 된 이유를 그대로 옮긴다. 동종업계 분포(peer.summary)·작년 대비(delta.summary)는 있을 때만, "
    "문장 그대로 — 백분위로 순위를 만들지 않는다.\n"
    "3. ⚫ 은 값을 낼 수 없다는 것(이유는 why — 계정 없음·매출 0·첫 사업연도·자본잠식 등) — 0 이나 나쁨으로 바꾸지 않는다. "
    "⊘ 는 이 회사에는 뜻이 없어 판정하지 않는 지표(업종·적자 등, 이유는 why) — '대신 볼 것' 이 있으면 함께.\n"
    "4. 결과에 없는 값·연도를 지어내지 않는다. 종합 점수·등급·순위를 만들지 않는다.\n"
    "5. 사고팔라는 말이나 종목 평가를 하지 않는다. 종목 추천이나 투자 판단은 하지 않습니다. "
    "사용자가 판단을 물으면 판단은 하지 않는다고 말하고 측정값과 읽는 법(explain_metric)만 안내한다.\n"
    "6. 위험 신호(red_flags)·최근 위험 공시는 사실과 DART 원문 링크만. 해석·전망을 덧붙이지 않는다.\n"
    "7. 끝에 disclaimer 를 그대로, 그리고 page_url 과 DART 출처 링크를 붙인다.\n"
    "8. 지표는 groups 의 질문 순서대로(질문 하나에 그 metrics 키들) 묶어 보여 준다. 질문(묶음)에는 판정·신호 개수·"
    "점수·색을 달지 않고, 질문에 예/아니오로 답하지 않는다.\n"
    "9. 지표마다 headline 의 lead·details 를 고치지 말고 그대로 옮기고, 그 지표의 formula·threshold_text 를 함께 적는다.\n"
    "English: report the measured facts with formula and thresholds, keep ⚫/⊘ as-is, never invent values, "
    "never advise buying or selling or rank companies, and end with the disclaimer and the source links. "
    "Present metrics grouped by the groups questions in order, never attach a verdict, count or score to a group, "
    "and quote each headline (lead, details) as is together with its formula and threshold_text."
)

COMPARE_GUIDANCE = (
    "회사 순서는 입력한 순서이며 우열이 아닙니다. 지표마다 값·신호·경계값을 나란히 전하고, 어느 회사가 낫다고 "
    "말하지 않는다. 업종이 다르면 경계값·⊘ 가 다를 수 있다 — 회사별 threshold_text 를 함께. "
    "끝에 disclaimer 와 회사별 page_url. "
    "English: columns follow the input order, not a ranking; present side by side and never name a winner."
)


class ToolInputError(ValueError):
    """도구 입력이 잘못됐다. 메시지는 사용자·모델에게 그대로 보여 줄 문장."""


# ── 회사 찾기 ─────────────────────────────────────────────────────


def _rank(item: dict[str, Any], q: str, qe: str = "") -> tuple[int, str]:
    """`static/search.js` 의 rank 와 같은 단계 — 얼마나 맞았나만 본다. 지표로 줄 세우지 않는다.

    Args:
        item: 색인 항목(name·code·chosung·aliases·eng).
        q: 정규화한 검색어.
        qe: 영문 검색어를 영숫자만 남긴 것(한글이 섞인 검색어면 "").

    Returns:
        (맞은 정도, 맞은 별칭·영문명 — 그것으로 맞지 않았으면 ""). 맞은 정도는 0 이름·종목코드·별칭·
        영문명이 그대로 같음 · 1 이름·종목코드의 앞부분(조합 중인 글자 포함) · 2 별칭·영문명의 앞부분 ·
        3 이름 안(글자 경계)·영문명의 다른 낱말부터·숫자 3자리 이상이 종목코드 안 · 4 초성 앞부분 ·
        5 초성 안. 안 맞으면 -1.
    """
    name = normalize_name(str(item.get("name", "")))
    code = str(item.get("code", "")).lower()
    cho = str(item.get("chosung") or "")
    raw_aliases = [str(a) for a in item.get("aliases") or []]
    aliases = [normalize_name(a) for a in raw_aliases]
    eng = str(item.get("eng") or "")
    tails = eng_tails(eng)
    if name == q or code == q:
        return 0, ""
    for raw, alias in zip(raw_aliases, aliases, strict=True):
        if alias == q:
            return 0, raw
    if qe and tails and tails[0] == qe:
        return 0, eng
    if name.startswith(q) or code.startswith(q):
        return 1, ""
    in_name = jamo_match(name, q)
    if in_name == 0:
        return 1, ""
    for raw, alias in zip(raw_aliases, aliases, strict=True):
        if alias.startswith(q) or jamo_match(alias, q) == 0:
            return 2, raw
    if qe and tails and tails[0].startswith(qe):
        return 2, eng
    if in_name == 1 or q in name[1:]:
        return 3, ""
    if qe and any(t.startswith(qe) for t in tails[1:]):
        return 3, eng
    if q.isdigit() and len(q) >= 3 and q in code[1:]:
        return 3, ""
    if cho.startswith(q):
        return 4, ""
    if q in cho:
        return 5, ""
    return -1, ""


def _search(items: list[dict[str, Any]], query: str) -> list[tuple[int, str, dict[str, Any]]]:
    """색인에서 맞는 회사를 전부 '얼마나 맞았나 → 짧은 이름 → 이름순' 으로 늘어놓는다. 자르는 것은 부른 쪽.

    같은 단계 안에서 짧은 이름(검색어가 더 많이 덮는 이름)이 먼저다 — '삼성' 의 접두 일치 21곳을 가나다순으로만
    자르면 삼성전자가 10곳 안에 들지 않는다. 키를 넣은 터미널(`Cache.search_by_name`)과 같은 순서다.

    Args:
        items: 색인 항목들.
        query: 검색어(정규화 전).

    Returns:
        (맞은 정도, 맞은 별칭, 항목) 목록. 검색어가 비면 빈 목록.
    """
    q = normalize_name(query or "")
    if not q:
        return []
    # 영문으로 친 검색어만 영문명과 견준다 — search.js 와 같다.
    qe = next(iter(eng_tails(query)), "") if query.isascii() else ""
    ranked = [(_rank(item, q, qe), item) for item in items]
    hits = [(r, via, item) for (r, via), item in ranked if r >= 0]
    hits.sort(key=lambda h: (h[0], len(normalize_name(str(h[2].get("name", "")))), str(h[2].get("name", ""))))
    return hits


def count_note(total: int, shown: int) -> str:
    """몇 곳 중 몇 곳을 보여 주는지 — 잘렸으면 '외 N곳' 까지. 다 보여 주면 빈 문자열.

    Args:
        total: 맞은 회사 수.
        shown: 보여 주는 회사 수.

    Returns:
        `21곳 중 10곳 (외 11곳)` 같은 문구, 또는 "".
    """
    if total <= shown:
        return ""
    return f"{total}곳 중 {shown}곳 (외 {total - shown}곳)"


def _company_brief(source: Source, item: dict[str, Any]) -> CompanyBrief:
    """색인 항목을 도구 결과의 회사 한 줄로.

    Args:
        source: 링크에 쓸 출처(`base_url`).
        item: 색인 항목.

    Returns:
        이름·종목코드·시장·업종·회사 페이지 주소.
    """
    code = str(item.get("code", ""))
    return {
        "name": item.get("name"),
        "stock_code": code,
        "market": item.get("market"),
        "sector": item.get("sector"),
        "page_url": f"{source.base_url}c/{code}/",
    }


def _search_hit(source: Source, item: dict[str, Any], via: str) -> SearchHit:
    """검색 결과 한 줄 — 회사 한 줄 + 맞은 별칭.

    Args:
        source: 링크에 쓸 출처.
        item: 색인 항목.
        via: 맞은 별칭(공시 이름과 다른 이름, 예: 현대차 → 현대자동차). 별칭으로 맞지 않았으면 "".

    Returns:
        `CompanyBrief` 필드와 `matched_alias`(없으면 None).
    """
    return {**_company_brief(source, item), "matched_alias": via or None}


async def _index_items(source: Source) -> list[dict[str, Any]]:
    """출처의 회사 찾기 색인에서 종목코드가 있는 항목만.

    Args:
        source: 데이터 출처.

    Returns:
        색인 항목 목록.

    Raises:
        SourceError: 색인을 받지 못했거나 `companies` 목록이 없을 때.
    """
    fetched = await source.search_index()
    companies = fetched.data.get("companies") if isinstance(fetched.data, dict) else None
    if not isinstance(companies, list):
        raise SourceError("검색 인덱스 형식이 예상과 다릅니다 (companies 가 없음).")
    return [c for c in companies if isinstance(c, dict) and c.get("code")]


async def _refresh(source: Source) -> bool:
    """출처가 색인을 넓힐 수 있으면(개인 DART 키 — 사이트에 없는 회사) 넓힌다.

    Args:
        source: 데이터 출처. `refresh_companies` 가 없으면 아무것도 하지 않는다.

    Returns:
        색인을 넓혔으면 True.

    Raises:
        SourceError: 넓히려다 DART·개인 캐시에서 실패했을 때.
    """
    refresh = getattr(source, "refresh_companies", None)
    return bool(refresh is not None and await refresh())


async def search_companies(source: Source, query: str, limit: int = SEARCH_LIMIT) -> dict[str, Any]:
    """`search_companies` 도구의 결과 — 이름·종목코드·초성으로 상장사를 찾는다.

    못 찾으면 (키가 있을 때) 색인을 한 번 넓혀 다시 찾는다.

    Args:
        source: 데이터 출처.
        query: 회사 이름·6자리 종목코드·초성.
        limit: 최대 결과 수(1~`SEARCH_LIMIT_MAX` 로 자른다).

    Returns:
        query·count·results·note·disclaimer 사전.

    Raises:
        ToolInputError: 검색어가 비었을 때.
        SourceError: 색인을 받지 못했을 때.
    """
    query = (query or "").strip()
    if not query:
        raise ToolInputError(
            "검색어가 비어 있습니다. 회사 이름·6자리 종목코드·초성(예: ㅅㅅㅈㅈ)을 넣어 주세요."
        )
    limit = max(1, min(int(limit), SEARCH_LIMIT_MAX))
    items = await _index_items(source)
    hits = _search(items, query)
    if not hits and await _refresh(source):
        hits = _search(await _index_items(source), query)
    shown = hits[:limit]
    note = "결과 순서는 '얼마나 맞았나 → 짧은 이름 → 이름순' 입니다. 지표로 줄 세운 것이 아닙니다."
    if cut := count_note(len(hits), len(shown)):
        note = (
            f"맞는 상장사 {cut} 을 보여 줍니다 — 나머지는 더 정확한 이름·종목코드로 좁히거나 limit 을 늘려 찾습니다. "
            + note
        )
    return {
        "query": query,
        "count": len(shown),
        "total": len(hits),
        "results": [_search_hit(source, item, via) for _, via, item in shown],
        "note": note
        if hits
        else "맞는 상장사가 없습니다. 다른 표기(예: 영문 이름·종목코드·초성)로 다시 찾아 보세요.",
        "disclaimer": DISCLAIMER,
    }


async def resolve_company(
    source: Source, query: str
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], int]:
    """(정확히 한 회사, 후보들, 맞은 수). 이름이 정확히 같거나 종목코드가 같거나 후보가 하나뿐이면 그 회사.

    Args:
        source: 데이터 출처.
        query: 회사 이름 또는 종목코드.

    Returns:
        (정해진 색인 항목 또는 None, 후보 목록(최대 `SEARCH_LIMIT`), 자르기 전 맞은 회사 수).
        아무것도 없으면 (None, [], 0).

    Raises:
        SourceError: 색인을 받지 못했을 때.
    """
    found, candidates, total = await _resolve(source, query)
    if found is None and not candidates and await _refresh(source):
        found, candidates, total = await _resolve(source, query)
    return found, candidates, total


async def _resolve(source: Source, query: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]], int]:
    """`resolve_company` 의 한 번 찾기(색인을 넓히지 않는다).

    Args:
        source: 데이터 출처.
        query: 회사 이름 또는 종목코드.

    Returns:
        (정해진 색인 항목 또는 None, 후보 목록, 맞은 회사 수).

    Raises:
        SourceError: 색인을 받지 못했을 때.
    """
    items = await _index_items(source)
    q = normalize_name(query or "")
    if not q:
        return None, [], 0
    # 그대로 같음(이름·종목코드·별칭)이 하나뿐이면 그 회사 — 사이트 검색의 Enter 와 같은 규칙.
    matched = _search(items, query)
    exact = [item for rank, _, item in matched if rank == 0]
    if len(exact) == 1:
        return exact[0], [], 1
    if exact:
        return None, exact[:SEARCH_LIMIT], len(exact)
    hits = [item for _, _, item in matched]
    if len(hits) == 1:
        return hits[0], [], 1
    return None, hits[:SEARCH_LIMIT], len(hits)


def _unresolved(
    source: Source, query: str, candidates: list[dict[str, Any]], total: int | None = None
) -> dict[str, Any]:
    """회사를 하나로 정하지 못했을 때의 결과.

    Args:
        source: 링크에 쓸 출처.
        query: 받은 검색어.
        candidates: 후보들(가까운 순, 잘렸을 수 있다). 비면 not_found.
        total: 자르기 전 맞은 회사 수. None 이면 후보 수.

    Returns:
        status(ambiguous·not_found)·query·message·total_matches·candidates·disclaimer 사전.
    """
    total = len(candidates) if total is None else max(total, len(candidates))
    status = "ambiguous" if candidates else "not_found"
    if candidates:
        cut = count_note(total, len(candidates))
        message = (
            f"'{query}' 에 맞는 회사가 여럿입니다"
            + (f" — {cut}을 가까운 순으로 candidates 에 담았습니다" if cut else "")
            + ". candidates 중 하나의 종목코드(stock_code)로 다시 불러 주세요."
            + (" 목록에 없으면 search_companies 로 더 찾습니다." if cut else "")
        )
    else:
        message = f"'{query}' 에 맞는 상장사를 찾지 못했습니다. search_companies 로 표기를 확인해 주세요."
    return {
        "status": status,
        "query": query,
        "message": message,
        "total_matches": total,
        "candidates": [_company_brief(source, c) for c in candidates],
        "disclaimer": DISCLAIMER,
    }


# ── 진단 ─────────────────────────────────────────────────────────


def _finite(value: Any) -> float | None:
    """유한한 수만 float 로. bool·문자열·None·NaN·무한대는 None(⚫).

    Args:
        value: JSON 에서 읽은 값.

    Returns:
        유한한 float 또는 None.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _bound(value: Any) -> float:
    """경계값을 읽는다. 정수는 정수 그대로 둔다(경계값 문장이 사이트와 같게).

    Args:
        value: JSON 의 경계값.

    Returns:
        int(bool 제외)면 그대로, 아니면 float.

    Raises:
        ValueError: 수로 바꿀 수 없는 문자열일 때.
        TypeError: 수로 바꿀 수 없는 값(None 등)일 때.
    """
    return value if isinstance(value, int) and not isinstance(value, bool) else float(value)


def _metric_from_json(raw: dict[str, Any]) -> Metric:
    """사이트 JSON 의 지표 한 칸 → `Metric` (판정은 다시 하지 않는다 — signal 그대로).

    Args:
        raw: 사이트 JSON 의 지표 한 칸.

    Returns:
        `why_color` 에 넘길 `Metric`(description 은 비움).

    Raises:
        KeyError: key·label·category·signal 이 없을 때.
        ValueError: 신호·묶음 값이 열거형에 없을 때.
        TypeError: 경계값이 수가 아닐 때.
    """
    thresholds = raw.get("thresholds")
    # JSON 의 7 을 7.0 으로 바꾸지 않는다 — 경계값 문장(band_text)이 사이트와 같아야 한다('주의 0.0%' 가 아니라 '0%').
    band = (
        Band(
            good=_bound(thresholds["good"]),
            warn=_bound(thresholds["warn"]),
            higher_is_better=bool(thresholds.get("higher_is_better", True)),
        )
        if isinstance(thresholds, dict)
        else None
    )
    signal = Signal(raw["signal"]["key"])
    return Metric(
        key=raw["key"],
        label=raw["label"],
        category=Category(raw["category"]),
        value=_finite(raw.get("value")),
        unit=raw.get("unit", ""),
        signal=signal,
        description="",
        formula=raw.get("formula", ""),
        note=raw.get("note") or "",
        band=band,
        # 경계값이 있는데 ⚪ 면 엔진이 대체 계정(금융원가 등)이라 판정하지 않은 것이다 (engine 의 is_proxy).
        proxy=signal is Signal.NEUTRAL and band is not None,
    )


def _peer_from_json(raw: dict[str, Any], metric: Metric, currency: str) -> PeerStat | None:
    """사이트 JSON 의 동종업계 중앙값 → `PeerStat`.

    Args:
        raw: 사이트 JSON 의 지표 한 칸.
        metric: 그 칸에서 만든 `Metric`(방향·단위).
        currency: 통화 코드.

    Returns:
        `PeerStat`. 중앙값이 없거나 유한하지 않으면 None.

    Raises:
        ValueError: scope 가 `PeerScope` 에 없을 때.
    """
    peer = raw.get("peer")
    if not isinstance(peer, dict) or _finite(peer.get("median")) is None:
        return None
    hib = metric.band.higher_is_better if metric.band else None  # 경계값 없는 지표는 방향을 말하지 않는다
    # ⊘·⚫ 값은 분포에 놓지 않는다 — 사이트(`peers.peer_stats`)와 같은 규칙.
    placed = None if metric.signal in (Signal.NOT_APPLICABLE, Signal.UNKNOWN) else metric.value
    return PeerStat(
        metric_key=metric.key,
        median=float(peer["median"]),
        sample_size=int(peer.get("sample_size") or 0),
        scope=PeerScope(peer.get("scope", "industry")),
        percentile=_finite(peer.get("percentile")),
        higher_is_better=hib,
        unit=metric.unit,
        currency=currency,
        p10=_finite(peer.get("p10")),
        q1=_finite(peer.get("q1")),
        q3=_finite(peer.get("q3")),
        p90=_finite(peer.get("p90")),
        value=placed,
    )


def _why(raw: dict[str, Any], sector: Sector | None, currency: str) -> str | None:
    """'왜 이 색' 한 문장 — 사이트 회사 페이지 카드와 같은 함수·같은 인자(`why_color`, 업종·작년 괄호 없이).

    업종 분포·작년 대비는 같은 칸의 `peer.summary`·`delta.summary` 가 말한다. 괄호로 또 붙이면 한 칸에 같은
    말이 두 번 들어간다(2026-12-14 분석: MCP 응답의 약 35% 가 중복).

    Args:
        raw: 사이트 JSON 의 지표 한 칸.
        sector: 회사 업종. 모르면 None.
        currency: 통화 코드.

    Returns:
        한 문장. 스키마가 달라 만들 수 없으면 None.
    """
    try:
        return why_color(_metric_from_json(raw), sector=sector, currency=currency)
    except (KeyError, ValueError, TypeError):
        # 스키마가 바뀌어 문장을 못 만들면 비워 둔다 — 지어내지 않는다.
        return None


def _peer_view(raw: dict[str, Any], currency: str) -> PeerView | None:
    """사이트 JSON 의 대조군 → 같은 이름·같은 모양의 대조군에서 문장에 필요한 필드만 (`PeerStat.to_json`).

    기계용 숫자(median·percentile·p10·q1·q3·p90)는 싣지 않는다 — `summary` 가 중앙값·가운데 50% 범위를 말하고,
    백분위 숫자는 순위로 옮겨지기 쉽다. 숫자가 필요하면 정적 JSON(`sources` 의 회사 JSON)에 그대로 있다.

    옛 사이트 JSON 의 `summary` 는 "상위 N%" 였다 — 그대로 옮기면 순위 문장이 에이전트에게 간다.
    분포(q1·q3)가 없는 옛 JSON 이면 자리 없이 중앙값만 말한다.

    Args:
        raw: 사이트 JSON 의 지표 한 칸.
        currency: 통화 코드.

    Returns:
        대조군 객체, 없거나 읽을 수 없으면 None.
    """
    try:
        stat = _peer_from_json(raw, _metric_from_json(raw), currency)
    except (KeyError, ValueError, TypeError):
        return None
    if stat is None:
        return None
    full = stat.to_json()
    return {k: full[k] for k in PeerView.__annotations__}  # type: ignore[return-value]


def _delta_view(raw: dict[str, Any]) -> DeltaView | None:
    """사이트 JSON 의 작년 대비 → 같은 이름·같은 모양 (current 는 value 와 같아 뺀다).

    Args:
        raw: 사이트 JSON 의 지표 한 칸.

    Returns:
        작년 대비 객체, 없으면 None.
    """
    delta = raw.get("delta")
    if not isinstance(delta, dict):
        return None
    # current 는 같은 칸의 value 와 같다 — 싣지 않는다.
    return {
        "previous": _finite(delta.get("previous")),
        "improved": delta.get("improved"),
        "summary": delta.get("summary"),
    }


def _previous_signal(raw: dict[str, Any]) -> Signal | None:
    """사이트 JSON 의 작년 신호(`previous_signal`, 2026-12 추가). 옛 JSON 이거나 읽을 수 없으면 None.

    Args:
        raw: 사이트 JSON 의 지표 한 칸.

    Returns:
        작년 신호 또는 None.
    """
    prev = raw.get("previous_signal")
    if not isinstance(prev, dict):
        return None
    try:
        return Signal(prev.get("key"))
    except ValueError:
        return None


def _headline(raw: dict[str, Any], sector: Sector | None, currency: str, peer_group: str) -> HeadlineView | None:
    """머리 문장 — 회사 페이지 보드와 같은 생성기(`presentation.metric_headline`)·같은 입력.

    MCP 에 없는 입력(시장 전체 🔴 수, T6)은 넘기지 않아 그 문장이 빠진다 — 지어내지 않는다. 작년 신호(T4)는
    사이트 JSON 에 있을 때만. 계산식·경계값은 같은 칸의 formula·threshold_text 에, 경계값 근거는
    `fin-checkup://legend`·explain_metric 에 있어 되풀이하지 않는다.

    Args:
        raw: 사이트 JSON 의 지표 한 칸.
        sector: 회사 업종. 모르면 None(일반으로 보고, ⊘ 업종은 엔진 메모에서 읽는다).
        currency: 통화 코드.
        peer_group: 업종 이름(`headline_peer_group`). 비면 "같은 업종".

    Returns:
        lead·details, 스키마가 달라 만들 수 없으면 None.
    """
    try:
        metric = _metric_from_json(raw)
        peer = _peer_from_json(raw, metric, currency)
        delta_raw = raw.get("delta")
        delta = None
        if isinstance(delta_raw, dict):
            previous, current = _finite(delta_raw.get("previous")), _finite(delta_raw.get("current"))
            if previous is not None and current is not None:
                delta = SelfDelta(
                    metric_key=metric.key,
                    previous=previous,
                    current=current,
                    higher_is_better=metric.band.higher_is_better if metric.band else None,
                    unit=metric.unit,
                    currency=currency,
                )
        headline = metric_headline(
            metric,
            sector=sector or Sector.GENERAL,
            currency=currency,
            delta=delta,
            peer=peer,
            peer_group=peer_group if peer is not None and peer.scope is PeerScope.INDUSTRY else "",
            previous_signal=_previous_signal(raw),
        )
    except (KeyError, ValueError, TypeError):
        return None
    return {"lead": headline.lead, "details": list(headline.details)}


def _groups(metrics: list[MetricView]) -> list[GroupView]:
    """질문 묶음 5개(엔진 `Category` 순서) — 질문과 지표 키만. 판정·개수·색·점수를 달지 않는다.

    Args:
        metrics: 지표 칸들(엔진 순서).

    Returns:
        묶음마다 key(분류 값)·question·metrics(지표 키, 받은 순서).
    """
    return [
        {
            "key": category.value,
            "question": question,
            "metrics": [m["key"] for m in metrics if m["category"] == category.value],
        }
        for category, question in CATEGORY_QUESTIONS.items()
    ]


def _signal_view(signal: dict[str, Any] | None) -> SignalView:
    """신호 — 사이트 JSON 과 같은 `key`·`emoji`·`label` 객체. 모르는 신호면 ⚫.

    Args:
        signal: 사이트 JSON 의 signal.

    Returns:
        신호 객체.
    """
    try:
        s = Signal((signal or {}).get("key"))
    except ValueError:
        s = Signal.UNKNOWN
    return {"key": s.value, "emoji": s.emoji, "label": s.label}


def _metric_view(
    source: Source, raw: dict[str, Any], sector: Sector | None, currency: str, peer_group: str = ""
) -> MetricView:
    """사이트 JSON 의 지표 한 칸을 `diagnose_company` 결과의 지표 한 칸으로.

    정적 JSON 지표 칸과 같은 이름·같은 모양이고, 문장과 같은 말을 되풀이하는 기계용 숫자만 뺀다.
    MCP 에만 있는 것은 why·headline·explain_url 뿐이다 (`tests/test_mcp.py` 가 openapi 스키마로 잰다).

    Args:
        source: 해설 링크에 쓸 출처.
        raw: 사이트 JSON 의 지표 한 칸.
        sector: 회사 업종. 모르면 None.
        currency: 통화 코드.
        peer_group: 머리 문장 T5 의 업종 이름. 비면 "같은 업종".

    Returns:
        정적 JSON 지표 칸과 같은 모양의 `MetricView`. 없는 값은 None.
    """
    signal = _signal_view(raw.get("signal"))
    why = _why(raw, sector, currency)
    note = raw.get("note") or ""
    # ⊘·⚫ 는 why 가 사유와 대신 볼 것을 다시 말한다(`why._not_applicable`·`_missing_reason`) — 한 번만 싣는다.
    if why and signal["key"] in (Signal.NOT_APPLICABLE.value, Signal.UNKNOWN.value):
        note = ""
    return {
        "key": raw.get("key"),
        "label": raw.get("label"),
        "category": raw.get("category"),
        "value": _finite(raw.get("value")),
        "unit": raw.get("unit"),
        "value_text": raw.get("value_text"),
        "signal": signal,
        "formula": raw.get("formula"),
        # 숫자 경계값(thresholds)은 threshold_text 와 같은 말이라 싣지 않는다 — explain_metric 에 있다.
        "threshold_text": raw.get("threshold_text"),
        "note": note,
        "peer": _peer_view(raw, currency),
        "delta": _delta_view(raw),
        "why": why,
        "headline": _headline(raw, sector, currency, peer_group),
        "explain_url": f"{source.base_url}m/{raw.get('key')}/",
    }


def _counts(metrics: list[MetricView]) -> dict[str, int]:
    """신호별 지표 개수(신호등 순서, 0 개도 싣는다).

    Args:
        metrics: 지표 칸들.

    Returns:
        {'🟢 정상': n, ...}. 모르는 신호 키는 세지 않는다.
    """
    counts = {f"{s.emoji} {s.label}": 0 for s in SIGNAL_ORDER}
    for m in metrics:
        key = m["signal"]["key"]
        try:
            s = Signal(key)
        except ValueError:
            continue
        counts[f"{s.emoji} {s.label}"] += 1
    return counts


def _summary(
    doc: dict[str, Any], metrics: list[MetricView], disclosures: list[DisclosureView] | None
) -> list[str]:
    """진단 결과 맨 앞의 사실 요약 — 기준 보고서, 업종, 신호 수, 신호별 지표 이름, 위험 신호·공시 건수.

    Args:
        doc: 사이트 회사 JSON.
        metrics: 지표 칸들.
        disclosures: 이 회사의 최근 위험 공시. 목록을 못 읽었으면 None(줄을 넣지 않는다).

    Returns:
        사실 문장 목록. 평가·판단 문장은 넣지 않는다.
    """
    company = doc.get("company") or {}
    report = doc.get("report") or {}
    fs = {"CFS": "연결", "OFS": "개별"}.get(report.get("fs_div"), report.get("fs_div") or "")
    facts = [
        f"{company.get('name')}({company.get('stock_code')}, {company.get('market') or '시장 정보 없음'}) "
        f"{doc.get('fiscal_year')} 사업연도 {report.get('label') or ''}({fs}재무제표) 기준, 지표 {len(metrics)}개.",
        f"업종 구분: {company.get('sector_label') or '알 수 없음'}"
        + (f" (KSIC {company['industry_code']})" if company.get("industry_code") else "")
        + ".",
        "신호 수: " + " · ".join(f"{k} {v}" for k, v in _counts(metrics).items()) + ".",
    ]
    for s in (Signal.RED, Signal.YELLOW, Signal.NOT_APPLICABLE, Signal.UNKNOWN):
        names = [m["label"] for m in metrics if m["signal"]["key"] == s.value]
        if names:
            facts.append(f"{s.emoji} {s.label}: {', '.join(names)}.")
    flags = doc.get("red_flags") or []
    facts.append(
        "재무제표로 확인된 위험 신호: " + (", ".join(f["label"] for f in flags) if flags else "없음") + "."
    )
    if disclosures is not None:
        facts.append(f"공시 목록 기간 안의 이 회사 위험 공시: {len(disclosures)}건.")
    return facts


def _disclosure_view(source: Source, item: Any) -> DisclosureView:
    """공시 피드 항목 하나를 도구 결과의 공시 한 건으로 — 사실과 원문 링크만.

    Args:
        source: 유형 해설 링크에 쓸 출처.
        item: `site.disclosures` 피드의 공시 항목.

    Returns:
        날짜·회사·제목·유형·유형 설명·DART 링크를 담은 `DisclosureView`.
    """
    try:
        what = get_disclosure_explainer(item.kind).what
    except KeyError:
        what = None
    return {
        "date": item.rcept_dt.isoformat(),
        "company": item.corp_name,
        "stock_code": item.stock_code,
        "title": item.report_nm,
        "category": item.kind.value,
        "category_label": item.label,
        "is_correction": item.is_correction,
        "what_this_type_is": what,
        "dart_url": item.url,
        "type_explainer_url": f"{source.base_url}{item.explainer_path}",
    }


async def _feed(source: Source) -> tuple[Any | None, str | None, Fetched | None]:
    """(검증한 공시 피드, 못 읽었을 때 사유, 원본).

    Args:
        source: 데이터 출처.

    Returns:
        (피드 또는 None, 사유 또는 None, 받은 원본 또는 None). 받지 못했거나 형식이 틀리면 피드가 None.
    """
    from fin_checkup.site.disclosures import DisclosureFormatError, feed_from_payload

    try:
        fetched = await source.disclosures()
    except NotFound as exc:
        return None, str(exc), None
    except SourceError as exc:
        return None, str(exc), None
    try:
        return feed_from_payload(fetched.data), None, fetched
    except DisclosureFormatError as exc:
        return None, f"공시 목록 형식을 읽지 못했습니다: {exc}", fetched


def _stamp(fetched: Fetched) -> str:
    """받은 시각을 KST ISO 문자열로.

    Args:
        fetched: 받은 문서.

    Returns:
        초 단위 ISO 8601 문자열(+09:00).
    """
    return datetime.fromtimestamp(fetched.fetched_at, KST).isoformat(timespec="seconds")


def _freshness(fetched: Fetched) -> dict[str, Any]:
    """결과의 `data_freshness` — 받은 시각과 예전 사본 여부.

    Args:
        fetched: 받은 문서.

    Returns:
        fetched_at·stale(·note) 사전.
    """
    out: dict[str, Any] = {"fetched_at": _stamp(fetched), "stale": fetched.stale}
    if fetched.stale:
        out["note"] = "출처에 새로 연결하지 못해 예전에 받은 사본입니다. 최신 값과 다를 수 있습니다."
    return out


async def diagnose_company(source: Source, company: str, year: int | None = None) -> dict[str, Any]:
    """`diagnose_company` 도구의 결과 — 회사 하나의 지표·위험 신호·최근 위험 공시·출처·보여 주는 법.

    Args:
        source: 데이터 출처.
        company: 회사 이름 또는 6자리 종목코드.
        year: 사업연도. None 이면 출처의 최신.

    Returns:
        status 가 ok·ambiguous·not_found·no_data·year_unavailable 인 사전. 모두 disclaimer 를 싣는다.

    Raises:
        ToolInputError: 회사가 비었을 때.
        SourceError: 색인·회사 문서를 받지 못했을 때.
    """
    company = (company or "").strip()
    if not company:
        raise ToolInputError("회사 이름 또는 6자리 종목코드를 넣어 주세요.")
    found, candidates, total = await resolve_company(source, company)
    if found is None:
        return _unresolved(source, company, candidates, total)
    code = str(found["code"])

    try:
        fetched = await source.company(code, year)
    except NotFound:
        return {
            "status": "no_data",
            "query": company,
            "company": _company_brief(source, found),
            "message": f"{found.get('name')}({code}) 의 "
            + (f"{year} 사업연도 " if year else "")
            + "진단 데이터가 출처에 없습니다. 값을 추정해 채우지 않습니다.",
            "disclaimer": DISCLAIMER,
        }
    doc = fetched.data
    fiscal_year = doc.get("fiscal_year")
    if year is not None and fiscal_year != year:
        return {
            "status": "year_unavailable",
            "query": company,
            "company": _company_brief(source, found),
            "requested_year": year,
            "available_fiscal_year": fiscal_year,
            "message": f"공개 사이트는 사업연도 {fiscal_year} 하나만 싣습니다. {year} 사업연도 값은 여기서 줄 수 없습니다 "
            f"(작년 값은 지표마다 delta 에 있습니다). 사용자가 개인 DART 인증키를 넣으면(직접 `{SETUP_ANYWHERE}` 실행, "
            "setup_guide 도구 참고) 다른 사업연도를 DART 에서 받아 옵니다. 로컬 모드(FIN_CHECKUP_MCP_SOURCE=local)도 있습니다.",
            "disclaimer": DISCLAIMER,
        }

    info = doc.get("company") or {}
    currency = doc.get("currency") or "KRW"
    try:
        sector: Sector | None = Sector(info.get("sector"))
    except ValueError:
        sector = None
    group = headline_peer_group(info.get("peer_group"))
    metrics = [_metric_view(source, m, sector, currency, group) for m in doc.get("metrics") or []]

    feed, feed_problem, _ = await _feed(source)
    company_disclosures = None
    if feed is not None:
        company_disclosures = [_disclosure_view(source, i) for i in feed.for_company(code)]

    live = doc.get("source") == "dart-live"
    # DART 에서 받은 회사가 사이트에 없으면 사이트 링크를 내지 않는다 (없는 주소를 출처로 주지 않게).
    on_site = found.get("on_site", True) is not False
    page = info.get("page") or f"c/{code}/"
    site_sources = (
        [
            {"name": "fin-checkup 회사 페이지", "url": f"{source.base_url}{page}"},
            {"name": "fin-checkup 회사 JSON", "url": f"{source.base_url}api/c/{code}.json"},
        ]
        if on_site and not live
        else [{"name": "fin-checkup 회사 페이지 (최신 사업연도)", "url": f"{source.base_url}{page}"}]
        if on_site
        else []
    )
    result: dict[str, Any] = {
        "status": "ok",
        "company": {
            "name": info.get("name"),
            "stock_code": info.get("stock_code") or code,
            "market": info.get("market"),
            "sector": info.get("sector"),
            "sector_label": info.get("sector_label"),
            "industry_code": info.get("industry_code"),
            "page_url": f"{source.base_url}{page}" if on_site else None,
        },
        "fiscal_year": fiscal_year,
        "report": doc.get("report"),
        "currency": currency,
        "years_in_data": doc.get("years"),
        "built_on": doc.get("built_on"),
        "summary": _summary(doc, metrics, company_disclosures),
        # 회사 페이지 질문 패널과 같은 묶음 — 질문·지표 키만(판정·개수 없음). 2026-12 에 더한 필드.
        "groups": _groups(metrics),
        "metrics": metrics,
        "red_flags": doc.get("red_flags") or [],
        "recent_risk_disclosures": company_disclosures,
        "sources": [*site_sources, *(doc.get("sources") or [])],
        "data_freshness": _freshness(fetched),
        "source_mode": source.mode,
        "source": "dart-live" if live else source.mode.split("+")[0],
        "presentation_guidance": PRESENTATION_GUIDANCE,
        "disclaimer": doc.get("disclaimer") or DISCLAIMER,
    }
    if live:
        result["live_note"] = doc.get("live_note")
    # 사업보고서 뒤 최근 분기 주요계정 — 사이트 JSON 에 있을 때만 (판정 없음, 없는 값은 null 그대로).
    if doc.get("latest_quarter"):
        result["latest_quarter"] = doc["latest_quarter"]
    if feed is not None:
        result["disclosure_window"] = {"begin": feed.begin.isoformat(), "end": feed.end.isoformat()}
    elif feed_problem:
        result["disclosures_note"] = f"최근 위험 공시 목록을 불러오지 못했습니다: {feed_problem}"
    # 사이트 JSON 의 summary_ko·agent_guidance 는 옮기지 않는다 — 위 summary·presentation_guidance 가 같은 말이다.
    return result


# ── 비교 ─────────────────────────────────────────────────────────


async def compare_companies(source: Source, companies: list[str]) -> dict[str, Any]:
    """`compare_companies` 도구의 결과 — 회사 2~4곳을 엔진 지표 순서로 나란히. 우열을 매기지 않는다.

    Args:
        source: 데이터 출처.
        companies: 회사 이름 또는 종목코드들(입력 순서가 열 순서). 같은 회사는 한 번만.

    Returns:
        status(ok·insufficient)·companies·metrics·unresolved·note·presentation_guidance·disclaimer 사전.

    Raises:
        ToolInputError: 회사가 2곳 미만이거나 `MAX_COMPARE` 를 넘을 때.
        SourceError: 색인·회사 문서를 받지 못했을 때.
    """
    queries = [c.strip() for c in companies or [] if c and c.strip()]
    if len(queries) < 2:
        raise ToolInputError("비교할 회사를 2곳 이상 넣어 주세요 (최대 4곳).")
    if len(queries) > MAX_COMPARE:
        raise ToolInputError(
            f"한 번에 최대 {MAX_COMPARE}곳까지 견줄 수 있습니다. {len(queries)}곳을 받았습니다."
        )

    columns: list[dict[str, Any]] = []
    docs: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in queries:
        found, candidates, total = await resolve_company(source, q)
        if found is None:
            unresolved.append(_unresolved(source, q, candidates, total))
            continue
        code = str(found["code"])
        if code in seen:
            continue
        seen.add(code)
        try:
            fetched = await source.company(code)
        except NotFound:
            unresolved.append(
                {"status": "no_data", "query": q, "company": _company_brief(source, found), "candidates": []}
            )
            continue
        doc = fetched.data
        info = doc.get("company") or {}
        columns.append(
            {
                "name": info.get("name"),
                "stock_code": code,
                "sector_label": info.get("sector_label"),
                "fiscal_year": doc.get("fiscal_year"),
                "report": doc.get("report"),
                "page_url": f"{source.base_url}{info.get('page') or f'c/{code}/'}",
                "red_flags": [f.get("label") for f in doc.get("red_flags") or []],
            }
        )
        docs.append(doc)

    rows = []
    for spec in engine.METRIC_DEFS:
        values = []
        for doc in docs:
            raw = next((m for m in doc.get("metrics") or [] if m.get("key") == spec.key), None)
            if raw is None:
                values.append({"signal": _signal_view(None), "value": None})
                continue
            values.append(
                {
                    "signal": _signal_view(raw.get("signal")),
                    "value": _finite(raw.get("value")),
                    "value_text": raw.get("value_text"),
                    "threshold_text": raw.get("threshold_text"),
                    "note": raw.get("note") or "",
                }
            )
        rows.append(
            {
                "key": spec.key,
                "label": spec.label,
                "category": spec.category.value,
                "formula": spec.formula,
                "values": values,
                "explain_url": f"{source.base_url}m/{spec.key}/",
            }
        )
    return {
        "status": "ok" if len(columns) >= 2 else "insufficient",
        "companies": columns,
        "metrics": rows,
        "unresolved": unresolved,
        "note": "values[i] 는 companies[i] 의 값입니다. 지표 순서는 엔진 정의 순서로 고정, 회사 순서는 입력 순서 — 우열이 아닙니다.",
        "presentation_guidance": COMPARE_GUIDANCE,
        "disclaimer": DISCLAIMER,
    }


# ── 지표 해설 ─────────────────────────────────────────────────────


def explain_metric(source: Source, key_or_label: str) -> dict[str, Any]:
    """`explain_metric` 도구의 결과 — 지표 하나의 정의·계산식·업종별 경계값과 근거·한계·⊘ 업종.

    Args:
        source: 해설 페이지 링크에 쓸 출처.
        key_or_label: 지표 키(debt_ratio)·이름(부채비율)·쉬운 이름. 부분이 하나에만 맞아도 된다.

    Returns:
        status 가 ok(해설) 또는 not_found(고를 수 있는 지표 목록)인 사전.

    Raises:
        ToolInputError: 입력이 비었을 때.
    """
    q = normalize_name(key_or_label or "")
    if not q:
        raise ToolInputError("지표 키(예: debt_ratio) 또는 이름(예: 부채비율)을 넣어 주세요.")
    every = explainers()

    def names(e: Any) -> list[str]:
        """해설 하나를 찾을 때 맞대 볼 이름들(정규화).

        Args:
            e: 지표 해설.

        Returns:
            키·이름·쉬운 이름을 정규화한 목록.
        """
        return [normalize_name(x) for x in (e.key, e.label, e.easy_name)]

    match = next((e for e in every if q in names(e)), None)
    if match is None:
        partial = [e for e in every if any(q in n or (len(n) > 1 and n in q) for n in names(e))]
        if len(partial) == 1:
            match = partial[0]
    if match is None:
        return {
            "status": "not_found",
            "query": key_or_label,
            "message": "그런 지표가 없습니다. 아래 17개 중에서 골라 주세요.",
            "available": [{"key": e.key, "label": e.label, "category": e.category.value} for e in every],
            "disclaimer": DISCLAIMER,
        }
    e = get_explainer(match.key)
    return {
        "status": "ok",
        "key": e.key,
        "label": e.label,
        "easy_name": e.easy_name,
        "category": e.category.value,
        "unit": e.unit,
        "formula": e.formula,
        "one_liner": e.one_liner,
        "why_look": e.why_look,
        "threshold_basis": e.basis,
        "pitfalls": list(e.pitfalls),
        "thresholds_by_sector": {s.label: e.threshold_text(s) for s in Sector},
        "not_applicable_in": [
            {"sector": c.sector.label, "why": c.why, "instead": c.instead} for c in e.sector_caveats
        ],
        "special_rules": [
            {"when": r.when, "signal": f"{r.signal.emoji} {r.signal.label}"} for r in e.special_rules
        ],
        "page_url": f"{source.base_url}m/{e.key}/",
        "disclaimer": DISCLAIMER,
    }


# ── 최근 위험 공시 ────────────────────────────────────────────────


async def recent_risk_disclosures(
    source: Source, company: str | None = None, days: int = DISCLOSURE_DAYS, limit: int = DISCLOSURE_LIMIT
) -> dict[str, Any]:
    """`recent_risk_disclosures` 도구의 결과 — 최근 위험 공시의 사실 목록과 DART 원문 링크.

    Args:
        source: 데이터 출처.
        company: 회사 이름 또는 종목코드. 비우면 시장 전체 유형(같은 사건은 하나로).
        days: 최근 며칠(1~수집 기간으로 자른다).
        limit: 최대 건수(1~`DISCLOSURE_LIMIT_MAX` 로 자른다).

    Returns:
        status·scope·company·window·count·shown·items·note·disclaimer 사전.
        회사를 하나로 정하지 못하면 status 가 ambiguous·not_found 인 사전.

    Raises:
        SourceError: 공시 목록을 받지 못했거나 형식이 틀렸을 때, 또는 색인을 받지 못했을 때.
    """
    feed, problem, fetched = await _feed(source)
    if feed is None:
        raise SourceError(problem or "최근 위험 공시 목록을 불러오지 못했습니다.")
    window = (feed.end - feed.begin).days + 1
    days = max(1, min(int(days), window))
    limit = max(1, min(int(limit), DISCLOSURE_LIMIT_MAX))
    since = feed.end - timedelta(days=days - 1)

    target = None
    if company and company.strip():
        found, candidates, total = await resolve_company(source, company)
        if found is None:
            return _unresolved(source, company.strip(), candidates, total)
        target = _company_brief(source, found)
        items = feed.for_company(target["stock_code"])
        scope = f"{target['name']}({target['stock_code']}) 의 위험 공시"
    else:
        items = feed.market_wide()
        scope = (
            "시장 전체로 올리는 유형의 위험 공시 (같은 사건은 하나로 묶음 — 사이트 첫 화면·알림과 같은 기준)"
        )
    items = [i for i in items if i.rcept_dt >= since]
    return {
        "status": "ok",
        "scope": scope,
        "company": target,
        "window": {"begin": since.isoformat(), "end": feed.end.isoformat(), "days": days, "max_days": window},
        "count": len(items),
        "shown": min(len(items), limit),
        "items": [_disclosure_view(source, i) for i in items[:limit]],
        "truncated_types": list(feed.truncated_types),
        "note": "공시 제목으로 분류한 사실 목록입니다(최근 것부터). 해석·전망이 아니며, 원문은 dart_url 에서 확인하세요."
        + (
            " 수집 상한에 걸려 빠졌을 수 있는 공시유형이 있습니다(truncated_types)." if feed.truncated else ""
        ),
        "data_freshness": _freshness(fetched) if fetched else None,
        "disclaimer": DISCLAIMER,
    }


# ── 데이터 상태 ───────────────────────────────────────────────────


def _build_age_days(built_on: Any, today: date) -> int | None:
    """빌드 날짜로부터 지난 날 수. 날짜가 없거나 형식이 틀리면 None.

    Args:
        built_on: build.json 의 `built_on` (YYYY-MM-DD).
        today: 기준 날짜 (KST).

    Returns:
        지난 날 수 또는 None.
    """
    try:
        return (today - date.fromisoformat(str(built_on))).days
    except ValueError:
        return None


async def data_status(source: Source, today: date | None = None) -> dict[str, Any]:
    """`data_status` 도구의 결과 — 빌드 날짜·사업연도·신선도·공시 수집 기간·회사 수·출처 모드.

    `build_age_days` 는 사이트 빌드(`built_on`)가 오늘(KST)로부터 며칠 전인가 — 매일 07:00 KST 에 다시 빌드하므로
    평소 0~1 이다. 스냅샷 날짜가 오래돼도 `checked_on`(수집기가 DART 를 마지막으로 확인한 날)이 최근이면
    새 공시가 없었을 뿐이다.

    Args:
        source: 데이터 출처.
        today: 기준 날짜. None 이면 `kst_today()` (테스트가 시계를 주입한다).

    Returns:
        출처의 빌드 정보 중 정해진 키만 옮긴 사전(없는 키는 싣지 않는다).

    Raises:
        SourceError: 빌드 정보를 받지 못했을 때.
    """
    fetched = await source.build_info()
    info = fetched.data if isinstance(fetched.data, dict) else {}
    keep = (
        "built_at",
        "built_on",
        "fiscal_year",
        "fiscal_years_in_data",
        "expected_fiscal_year",
        "fresh",
        "checked_on",
        "stages",
        "disclosures",
        "counts",
        "git_sha",
        "db_path",
    )
    status = {k: info[k] for k in keep if k in info}
    if "built_on" in info:
        age = _build_age_days(info["built_on"], today or kst_today())
        if age is not None:
            status["build_age_days"] = age
    return {
        "status": "ok",
        "source_mode": source.mode,
        "base_url": source.base_url,
        **status,
        "note": "사이트는 회사마다 최신 사업연도 하나(fiscal_year)를 싣고, 성장성·작년 대비는 그 전 해와 견줍니다. "
        "fresh 가 false 면 기대한 사업연도(expected_fiscal_year)가 아직 반영되지 않은 것입니다.",
        "data_freshness": _freshness(fetched),
        # 계산 코드의 출처(MIT) — 링크만. 사이트 build.json 이 옛 판이어도 같은 값.
        "source_code": REPO_URL,
        "disclaimer": DISCLAIMER,
    }


# ── 설치 상태 ─────────────────────────────────────────────────────


async def setup_status(source: Source, check_key: bool = False) -> dict[str, Any]:
    """무엇이 설치·설정됐나. 인증키 값은 절대 싣지 않는다 — 있다/없다, 어디서 오나(파일 경로·환경변수)만.

    Args:
        source: 데이터 출처. `settings` 가 없으면 설정을 새로 읽는다.
        check_key: True 이고 키가 있으면 DART 를 한 번 불러 키가 통하는지 본다.

    Returns:
        버전·출처 모드·사이트 연결·키 설정 여부·개인 캐시·다음에 할 일을 담은 사전.
    """
    import sys

    from fin_checkup import __version__ as package_version
    from fin_checkup import onboarding
    from fin_checkup.config import Settings

    settings = getattr(source, "settings", None) or Settings()

    site: dict[str, Any]
    try:
        fetched = await source.build_info()
        info = fetched.data if isinstance(fetched.data, dict) else {}
        site = {
            "reachable": not fetched.stale,
            "stale_copy": fetched.stale,
            "fiscal_year": info.get("fiscal_year"),
            "built_on": info.get("built_on"),
        }
    except SourceError as exc:
        site = {"reachable": False, "detail": str(exc)}

    key: dict[str, Any] = {
        "configured": bool(settings.has_api_key),
        "from": onboarding.key_source() if settings.has_api_key else None,
        "checked": None,
    }
    if check_key and settings.has_api_key:
        check = await onboarding.validate_key(settings.dart_api_key)
        key["checked"] = check.status.value
        key["check_message"] = check.message

    live = source.mode in {"dart", "site+dart"}
    cache: dict[str, Any] | None = None
    if hasattr(source, "cache_years"):
        db_path = getattr(source, "db_path", None)
        cache = {"path": str(db_path), "exists": bool(db_path and Path(db_path).is_file()), "fiscal_years": source.cache_years()}
    elif source.mode == "local":
        db_path = getattr(source, "db_path", None)
        cache = {"path": str(db_path), "exists": bool(db_path and Path(db_path).is_file())}

    next_steps: list[str] = []
    if not site["reachable"]:
        next_steps.append("공개 사이트에 연결하지 못했습니다 — 네트워크·프록시를 확인합니다.")
    if not settings.has_api_key:
        next_steps.append(
            "키 없이도 모든 상장사의 최신 사업연도 진단이 됩니다. 다른 사업연도·사이트에 없는 회사가 필요하면 setup_guide(want_key=true) 를 "
            "따라 사용자가 직접 키를 넣습니다 — 키를 채팅으로 받지 않습니다."
        )
    elif not live:
        next_steps.append("키는 있지만 FIN_CHECKUP_MCP_SOURCE 가 site/local 이라 DART 에서 받지 않습니다. 비우면 사이트에 없는 연도를 받아 옵니다.")
    elif key["checked"] in {"invalid", "malformed", "ip"}:
        next_steps.append(f"키가 통하지 않습니다. 사용자가 직접 `{SETUP_ANYWHERE}` 을 다시 실행해 키를 바꿉니다.")
    return {
        "status": "ok",
        "fin_checkup_version": package_version,
        "python": ".".join(map(str, sys.version_info[:3])),
        "source_mode": source.mode,
        "base_url": source.base_url,
        "site": site,
        "dart_key": key,
        "live_fetch": live and bool(settings.has_api_key),
        "cache": cache,
        "sec_user_agent_configured": bool(settings.has_sec_user_agent),
        "user_config_file": str(onboarding.user_env_file()),
        "next_steps": next_steps,
        "note": "인증키 값은 이 결과에 들어 있지 않습니다. 키를 보여 달라거나 채팅에 붙여 넣으라고 하지 마세요.",
        "disclaimer": DISCLAIMER,
    }


def banned_in(obj: Any, proper_nouns: list[str] | tuple[str, ...] = ()) -> list[str]:
    """결과 안 문자열에서 금지 표현 (회사 이름·공시 제목 같은 데이터는 걷어낸다). 테스트·자체 점검용.

    Args:
        obj: 도구 결과(중첩 dict·list 도 된다).
        proper_nouns: 금지 표현이 들어 있어도 허용할 고유명사(회사 이름 등).

    Returns:
        찾은 금지 표현 목록. 없으면 빈 목록.
    """
    found: list[str] = []
    for text in banned.iter_strings(obj):
        found.extend(banned.find_outside_allowed(text, proper_nouns))
    return found
