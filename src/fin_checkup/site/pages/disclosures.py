"""'최근 위험 공시' — 회사 페이지 섹션 · 첫 화면 시장 전체 목록 · `/data/disclosures.json`.

재료는 `site build --disclosures <파일>` (`site/disclosures.py`). 파일이 없으면 셋 다 생기지 않는다.
회사 페이지는 그 회사의 공시가 한 건도 없을 때도 섹션을 그리지 않는다 — '없음' 상자는 '안전' 으로 읽히기 쉽고,
목록은 제목 기준 분류라 빠진 공시가 있을 수 있다.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from fin_checkup.alerts.classify import Severity
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.disclosures import COMPANY_LIMIT, MARKET_LIMIT, DisclosureItem
from fin_checkup.site.pages.feeds import MARKET_FEED, company_feed_path
from fin_checkup.site.registry import Output, company_context, page

DATA_PATH = "data/disclosures.json"


@dataclass(frozen=True)
class DisclosureSection:
    """화면에 그리는 위험 공시 목록 한 덩이 (회사 페이지 섹션 · 첫 화면 목록)."""

    items: list[DisclosureItem]
    #: 목록 상한 밖에 더 있는 건수.
    more: int
    begin: date
    end: date
    truncated: bool
    #: 같은 공시를 받아 보는 Atom 피드 (pages/feeds.py).
    feed_path: str


def _section(site: Site, items: list[DisclosureItem], limit: int, feed_path: str) -> DisclosureSection | None:
    """목록을 상한까지 자르고 수집 기간·잘림 여부를 붙인다.

    Args:
        site: 빌드 중인 사이트 (`site.disclosures` 가 수집 기간을 준다).
        items: 보여 줄 공시, 이미 정렬된 것.
        limit: 목록에 싣는 최대 건수.
        feed_path: 같은 공시를 받아 보는 Atom 피드 경로.

    Returns:
        공시 파일이 없거나 항목이 없으면 None — '없음' 상자를 그리지 않는다.
    """
    feed = site.disclosures
    if feed is None or not items:
        return None
    return DisclosureSection(
        items=items[:limit],
        more=max(len(items) - limit, 0),
        begin=feed.begin,
        end=feed.end,
        truncated=feed.truncated,
        feed_path=feed_path,
    )


#: 회사 페이지 맨 위 배너에 올리는 최소 알림 강도 — 알림 채널(`alerts.worker`)과 같은 `RiskKind.severity`.
#: 부도·회생·상장 지위(CRITICAL)와 감사의견·감자·CB·유상증자(HIGH).
#: 대량보유·임원 소유 변동(MEDIUM)은 목록에만.
BANNER_MIN_SEVERITY = Severity.HIGH


@dataclass(frozen=True)
class RiskBanner:
    """회사 페이지 맨 위 한 줄 — 중대한 유형의 최근 위험 공시. 사실만(접수일·유형·제목·DART 원문·건수)."""

    #: 배너 유형의 공시(최근 것부터).
    items: tuple[DisclosureItem, ...]
    #: 이 회사의 최근 위험 공시 전체 건수('더 보기' 목록, MEDIUM 포함).
    total: int

    @property
    def first(self) -> DisclosureItem:
        """배너에 적는 공시 — 가장 최근 것.

        Returns:
            첫 공시.
        """
        return self.items[0]

    @property
    def count(self) -> int:
        """배너 유형의 건수.

        Returns:
            `len(items)`.
        """
        return len(self.items)


def risk_banner(items: list[DisclosureItem]) -> RiskBanner | None:
    """배너 값 — 알림 강도가 `BANNER_MIN_SEVERITY` 이상인 공시가 한 건이라도 있을 때만.

    Args:
        items: 이 회사의 최근 위험 공시(최근 것부터, 상한 없이).

    Returns:
        배너, 그런 공시가 없으면 None.
    """
    major = tuple(i for i in items if i.kind.severity.rank >= BANNER_MIN_SEVERITY.rank)
    if not major:
        return None
    return RiskBanner(major, len(items))


@company_context("disclosures")
def company_disclosures(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 페이지 '최근 위험 공시' 목록('더 보기')과 맨 위 배너 값.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트.

    Returns:
        `recent_disclosures`(그릴 것이 없으면 None)·`risk_banner`(배너가 없으면 None) 키.
    """
    items = site.disclosures.for_company(entry.stock_code) if site.disclosures else []
    section = _section(site, items, COMPANY_LIMIT, company_feed_path(entry.stock_code))
    return {"recent_disclosures": section, "risk_banner": risk_banner(items)}


def market_disclosures(site: Site) -> DisclosureSection | None:
    """첫 화면 목록 — 알림 채널과 같은 '시장 전체' 유형만 (`alerts.classify.is_market_wide`).

    Args:
        site: 빌드 중인 사이트.

    Returns:
        공시 파일이 없거나 해당 공시가 없으면 None.
    """
    items = site.disclosures.market_wide() if site.disclosures else []
    return _section(site, items, MARKET_LIMIT, MARKET_FEED)


@page("disclosures-data")
def disclosures_data(site: Site) -> Iterator[Output]:
    """공개용 공시 목록 `/data/disclosures.json` 을 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        공시 파일이 있을 때만 `data/disclosures.json` 하나.
    """
    if site.disclosures is not None:
        text = json.dumps(site.disclosures.public, ensure_ascii=False, separators=(",", ":"))
        yield Output(DATA_PATH, text + "\n")
