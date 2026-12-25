"""관심종목 `/watch/` — 빈 틀만 정적으로 만들고, 목록은 브라우저(static/watch.js)가 localStorage 로 채운다.

회사 페이지의 "관심종목에 담기" 버튼은 `@company_context("watch")` 가 넘기는 `watch_entry`
(종목코드·이름·사업연도·지표별 신호)를 담을 때의 기준으로 저장한다. 서버에는 아무것도 가지 않는다 —
캐시 DB 의 `watchlist` 테이블(텔레그램 봇용)과 무관하고, 그 테이블은 산출물에 들어가지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import Output, company_context, page

PATH = "watch/index.html"


def watch_entry(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """localStorage 항목 하나의 기준값 (watch.js 상단의 형식과 같다).

    `saved` 는 방문한 날이 아니라 이 빌드가 실은 공시의 마지막 날이다 — 00:30 에 담은 사람의 화면에는 전날
    낮 공시가 없고, 방문한 날을 적으면 그 공시는 다음 빌드에서도 '바뀐 것' 에 들지 않는다.

    Args:
        entry: 회사.
        site: 빌드 중인 사이트.

    Returns:
        `code`·`name`·`year`(최신 사업연도)·`saved`(ISO 날짜)·`signals`(지표 키 → 신호 키)·`seen`(그 마지막
        날에 접수돼 이 페이지에 이미 실린 공시의 접수번호 — 담자마자 '바뀐 것' 으로 뜨지 않게).
    """
    data = entry.checkup
    shown = site.disclosures.for_company(entry.stock_code) if site.disclosures else []
    return {
        "code": entry.stock_code,
        "name": entry.name,
        "year": data.history[-1].bsns_year,
        "saved": (site.disclosures.end if site.disclosures else site.built_on).isoformat(),
        "signals": {m.key: m.signal.value for m in data.result.metrics},
        "seen": [d.rcept_no for d in shown if site.disclosures and d.rcept_dt == site.disclosures.end],
    }


@company_context("watch")
def watch_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 페이지 '관심종목에 담기' 버튼이 저장할 값.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트.

    Returns:
        `watch_entry` 키 하나.
    """
    return {"watch_entry": watch_entry(entry, site)}


@page("watch")
def watch_page(site: Site) -> Iterator[Output]:
    """관심종목 빈 틀 `/watch/` 를 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `watch/index.html` 하나.
    """
    yield site.render("watch/index.html", PATH)
