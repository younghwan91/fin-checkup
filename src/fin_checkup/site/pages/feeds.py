"""Atom 피드 — `/feeds/c/<종목코드>.xml` (회사별) · `/feeds/disclosures.xml` (시장 전체, 심각 공시만).

텔레그램 없이 받아 보는 길이다. RSS 리더·Slack/Discord 의 RSS 앱이 이 주소를 구독한다(/watch/ 에 안내).

회사 피드의 항목
- 사업연도마다 하나: 그해 신호 개수. 날짜는 **사업보고서 법정 제출 기한**(사업연도 종료 후 90일, `season`) —
  캐시에 실제 공시일이 없어서다. 본문에 그 사실을 적는다.
- 직전 사업연도와 신호가 달라진 지표가 있으면 하나: "부채비율: 🟡 주의 → 🔴 위험" (방향과 무관하게 전부,
  ⚫ 가 낀 변화는 뺀다 — 비교할 해·계정이 없어서 생긴 것이지 값이 바뀐 게 아니다).
- `--disclosures` JSON 에 그 회사의 위험 공시가 있으면 공시마다 하나 (날짜 = 접수일, 링크 = DART 원문).

id 는 `urn:uuid:` + uuid5(URL 이름공간, `fin-checkup:<이름>`) 다. 이름은 내용의 정체(`c/005930/fy/2024`,
`dart/<접수번호>`)라 빌드 날짜·`--base-url` 이 바뀌어도 같다 — 리더가 같은 항목을 두 번 보여 주지 않는다.
`updated` 도 데이터에서만 온다(빌드 날짜 아님). 공시가 없는 시장 피드만 예외로 빌드 날짜를 쓴다.
"""

from __future__ import annotations

import re
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.metrics.engine import CheckupResult, checkup
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import Financials, FsDiv
from fin_checkup.presentation import summary_chips
from fin_checkup.quarter import LatestQuarter, annual_period_months
from fin_checkup.site.context import CompanyEntry, Site, root_for
from fin_checkup.site.disclosures import DisclosureItem
from fin_checkup.site.registry import Output, page
from fin_checkup.site.season import ANNUAL_DAYS, filings_of

ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("", ATOM)

MARKET_FEED = "feeds/disclosures.xml"
#: XML 1.0 에 들어갈 수 없는 제어 문자. 공시 제목에 섞여 오면 피드 전체가 깨진다.
_XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
SOURCE = "출처: 금융감독원 전자공시시스템(DART)."


def company_feed_path(stock_code: str) -> str:
    """회사 Atom 피드 경로.

    Args:
        stock_code: 종목코드.

    Returns:
        `feeds/c/<종목코드>.xml`.
    """
    return f"feeds/c/{stock_code}.xml"


def feed_id(name: str) -> str:
    """내용의 정체에서 만든 안정된 id. 주소·빌드 날짜와 무관하다.

    Args:
        name: 내용의 정체 (`c/005930/fy/2024`, `dart/<접수번호>` …).

    Returns:
        `urn:uuid:` + uuid5.
    """
    return f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'fin-checkup:' + name)}"


def _clean(text: str) -> str:
    """XML 1.0 에 들어갈 수 없는 제어 문자를 지운다.

    Args:
        text: 원래 글.

    Returns:
        제어 문자를 뺀 글.
    """
    return _XML_INVALID.sub("", text)


def _stamp(day: date) -> str:
    """날짜를 Atom 시각(KST 자정)으로.

    Args:
        day: 날짜.

    Returns:
        `YYYY-MM-DDT00:00:00+09:00`.
    """
    return f"{day.isoformat()}T00:00:00+09:00"


@dataclass(frozen=True)
class FeedEntry:
    """Atom 항목 하나.

    Attributes:
        name: 내용의 정체 — id 를 만드는 재료.
        title: 항목 제목.
        updated: 항목 날짜 (데이터에서 온 것, 빌드 날짜 아님).
        content: 본문 (출처·면책은 `atom_feed` 가 붙인다).
        link: 항목 링크, 없으면 None.
    """

    name: str
    title: str
    updated: date
    content: str
    link: str | None = None

    @property
    def id(self) -> str:
        """항목의 안정된 id.

        Returns:
            `feed_id(name)`.
        """
        return feed_id(self.name)


def _href(site: Site, feed_path: str, target: str) -> str:
    """피드 안의 링크. 절대 base 가 없으면 피드 파일 기준 상대경로 — `/c/…` 는 하위 경로 사이트에서 틀린다.

    Args:
        site: 빌드 중인 사이트.
        feed_path: 이 피드 파일의 출력 경로.
        target: 가리킬 사이트 안 경로.

    Returns:
        절대주소 또는 피드 파일 기준 상대경로.
    """
    if site.has_absolute_base:
        return site.absolute_url(target)
    return root_for(feed_path) + target


# ── 회사 ──────────────────────────────────────────────────────────


def year_results(entry: CompanyEntry) -> list[tuple[Financials, CheckupResult]]:
    """캐시에 있는 사업연도마다 판정 결과. 최신 해는 페이지와 같은 결과, 그 앞은 같은 업종으로 다시 계산.

    Args:
        entry: 회사.

    Returns:
        (재무제표, 판정 결과) 쌍, 이력 순서 그대로.
    """
    data = entry.checkup
    by_year = {f.bsns_year: f for f in data.history}
    sector = data.result.sector
    out: list[tuple[Financials, CheckupResult]] = []
    for fin in data.history:
        if fin is data.history[-1]:
            out.append((fin, data.result))
        else:
            out.append((fin, checkup(fin, by_year.get(fin.bsns_year - 1), sector=sector)))
    return out


def _chips_text(result: CheckupResult) -> str:
    """신호별 개수를 한 줄로.

    Args:
        result: 한 해의 판정 결과.

    Returns:
        `정상 5 · 주의 3 …` 같은 글.
    """
    return " · ".join(f"{s.label} {n}" for s, n in summary_chips(result))


def company_entries(entry: CompanyEntry, site: Site) -> list[FeedEntry]:
    """회사 피드 항목 — 사업연도별 신호 개수, 직전 해와 달라진 신호, 위험 공시.

    Args:
        entry: 회사.
        site: 빌드 중인 사이트.

    Returns:
        정렬 전 항목들 (정렬은 `atom_feed`).
    """
    code, name = entry.stock_code, entry.name
    feed_path = company_feed_path(code)
    page_link = _href(site, feed_path, entry.path)
    entries: list[FeedEntry] = []
    by_year: dict[int, CheckupResult] = {}
    quarter = site.quarters.get(entry.corp.corp_code)
    for fin, result in year_results(entry):
        year = fin.bsns_year
        by_year[year] = result
        year_end = fiscal_year_end(quarter, year)
        due = year_end + timedelta(ANNUAL_DAYS) if year_end else filings_of(year)[-1].due
        basis = "" if year_end else "12월 결산으로 본 "
        statement = "연결재무제표" if fin.fs_div is FsDiv.CFS else "개별재무제표"
        entries.append(
            FeedEntry(
                name=f"c/{code}/fy/{year}",
                title=f"{name} {year} 사업연도 재무 신호등",
                updated=due,
                link=page_link,
                content=(
                    f"{year}년 {fin.reprt_code.label} · {statement} 기준 지표 {len(result.metrics)}개: "
                    f"{_chips_text(result)}.\n"
                    "지표마다 계산식과 경계값은 회사 페이지에 있습니다.\n"
                    f"날짜({due.isoformat()})는 {basis}사업보고서 법정 제출 기한(사업연도 종료 후 90일)이며 "
                    "실제 공시일과 다를 수 있습니다."
                ),
            )
        )
        prior = by_year.get(year - 1)
        if prior is None:
            continue
        before = {m.key: m.signal for m in prior.metrics}
        lines = [
            f"{m.label}: {before[m.key].emoji} {before[m.key].label} → {m.signal.emoji} {m.signal.label}"
            for m in result.metrics
            if m.key in before
            and before[m.key] is not m.signal
            and Signal.UNKNOWN not in (before[m.key], m.signal)
        ]
        if lines:
            entries.append(
                FeedEntry(
                    name=f"c/{code}/fy/{year}/signals",
                    title=f"{name} {year - 1}→{year} 사업연도 신호가 바뀐 지표 {len(lines)}개",
                    updated=due,
                    link=page_link,
                    content="\n".join(lines) + "\n같은 업종 기준으로 두 해를 각각 판정해 견준 결과입니다. "
                    "⚫(데이터 없음)이 낀 변화는 값이 바뀐 게 아니라 "
                    "비교할 해가 없거나 계정을 못 찾은 것이라 뺐습니다.",
                )
            )
    entries += [_disclosure_entry(d) for d in _company_disclosures(site, code)]
    return entries


def fiscal_year_end(quarter: LatestQuarter | None, year: int) -> date | None:
    """`year` 사업연도가 끝난 날 — 최근 분기보고서에 적힌 직전 사업연도 말에서 햇수만 옮긴다.

    Args:
        quarter: 그 회사의 최근 분기. 사업보고서 API 는 기간 종료일을 주지 않는다.
        year: 사업연도.

    Returns:
        사업연도 말일. 분기 자료가 없거나 한 해짜리 사업연도로 볼 수 없으면 None.
    """
    if quarter is None or quarter.prior_year_end is None or annual_period_months(quarter) != 12:
        return None
    end = quarter.prior_year_end
    # 2월 결산의 윤년(2/28 ↔ 2/29)을 넘기려고 다음 날에서 옮긴 뒤 하루를 뺀다.
    # 윤년에 2/28 로 적은 공시는 다음 날이 2/29 라 다른 해로 옮길 수 없다 — 3/1 로 본다.
    after = end + timedelta(1)
    if (after.month, after.day) == (2, 29):
        after += timedelta(1)
    return after.replace(year=after.year + year - (quarter.bsns_year - 1)) - timedelta(1)


def _company_disclosures(site: Site, code: str) -> list[DisclosureItem]:
    """그 회사의 위험 공시.

    Args:
        site: 빌드 중인 사이트.
        code: 종목코드.

    Returns:
        공시 목록, 공시 파일이 없으면 빈 목록.
    """
    return site.disclosures.for_company(code) if site.disclosures else []


def _disclosure_entry(d: DisclosureItem, with_company: bool = False) -> FeedEntry:
    """위험 공시 하나를 피드 항목으로 — 날짜는 접수일, 링크는 DART 원문.

    Args:
        d: 위험 공시.
        with_company: 제목에 회사 이름을 넣을지 (시장 전체 피드).

    Returns:
        피드 항목.
    """
    # 항목 검증(접수번호·접수일·유형)과 DART 원문 주소는 site/disclosures.py 가 이미 했다.
    day, url, category, title, corp = d.rcept_dt, d.url, d.label, d.report_nm, d.corp_name
    heading = f"[{category}] {corp} — {title}" if with_company else f"[{category}] {title}"
    correction = " (정정 공시)" if d.is_correction else ""
    return FeedEntry(
        name=f"dart/{d.rcept_no}",
        title=heading,
        updated=day,
        link=url,
        content=(
            f"{corp} · 접수일 {day.isoformat()} · 분류 {category}{correction}\n"
            "분류는 공시 제목으로 자동으로 매긴 것입니다. 내용은 DART 원문에서 확인하세요."
            + (f"\n원문: {url}" if url else "")
        ),
    )


# ── Atom ──────────────────────────────────────────────────────────


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    """Atom 이름공간의 자식 요소를 붙인다.

    Args:
        parent: 부모 요소.
        tag: 이름공간 없는 태그 이름.
        text: 요소 글 (제어 문자는 지운다), 없으면 None.
        **attrs: 요소 속성.

    Returns:
        새 자식 요소.
    """
    node = ET.SubElement(parent, f"{{{ATOM}}}{tag}", attrs)
    if text is not None:
        node.text = _clean(text)
    return node


def atom_feed(
    *,
    name: str,
    title: str,
    subtitle: str,
    self_href: str,
    alternate: str | None,
    entries: list[FeedEntry],
    fallback_updated: date,
) -> str:
    """Atom 피드 문서를 만든다. 항목은 날짜가 새로운 것부터.

    Args:
        name: 피드의 정체 — id 를 만드는 재료.
        title: 피드 제목.
        subtitle: 피드 부제.
        self_href: 이 피드 주소.
        alternate: 사람이 볼 페이지 주소, 없으면 None.
        entries: 항목들.
        fallback_updated: 항목이 없을 때 피드 `updated` 에 쓸 날짜.

    Returns:
        XML 선언으로 시작하는 Atom 문서.
    """
    ordered = sorted(entries, key=lambda e: (e.updated, e.name), reverse=True)
    feed = ET.Element(f"{{{ATOM}}}feed")
    _sub(feed, "id", feed_id(name))
    _sub(feed, "title", title)
    _sub(feed, "subtitle", subtitle)
    _sub(feed, "updated", _stamp(ordered[0].updated if ordered else fallback_updated))
    _sub(feed, "link", rel="self", type="application/atom+xml", href=self_href)
    if alternate:
        _sub(feed, "link", rel="alternate", type="text/html", href=alternate)
    author = _sub(feed, "author")
    _sub(author, "name", "fin-checkup")
    _sub(feed, "rights", DISCLAIMER)
    for e in ordered:
        node = _sub(feed, "entry")
        _sub(node, "id", e.id)
        _sub(node, "title", e.title)
        _sub(node, "updated", _stamp(e.updated))
        if e.link:
            _sub(node, "link", rel="alternate", href=e.link)
        _sub(node, "content", f"{e.content}\n\n{SOURCE} {DISCLAIMER}", type="text")
    ET.indent(feed, space=" ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(feed, encoding="unicode") + "\n"


def company_feed(entry: CompanyEntry, site: Site) -> str:
    """회사 하나의 Atom 피드.

    Args:
        entry: 회사.
        site: 빌드 중인 사이트.

    Returns:
        Atom 문서.
    """
    path = company_feed_path(entry.stock_code)
    return atom_feed(
        name=path.removesuffix(".xml"),
        title=f"{entry.name}({entry.stock_code}) 재무 신호등 · fin-checkup",
        subtitle=(
            "사업연도별 신호 개수, 직전 해와 달라진 신호, 최근 위험 공시. 측정값이며 투자 판단이 아닙니다."
        ),
        self_href=_href(site, path, path),
        alternate=_href(site, path, entry.path),
        entries=company_entries(entry, site),
        fallback_updated=site.built_on,
    )


def market_feed(site: Site) -> str:
    """시장 전체 위험 공시(심각) Atom 피드.

    Args:
        site: 빌드 중인 사이트.

    Returns:
        Atom 문서. 공시 파일이 없으면 항목 없이 빌드 날짜만.
    """
    # 알림 채널·첫 화면과 같은 기준(is_market_wide)과 같은 사건 묶기 — DisclosureFeed.market_wide.
    feed = site.disclosures
    entries = [_disclosure_entry(d, with_company=True) for d in feed.market_wide()] if feed else []
    period = ""
    if feed:
        period = f" 수집 기간 {feed.begin:%Y%m%d}~{feed.end:%Y%m%d}."
    return atom_feed(
        name="feeds/disclosures",
        title="상장사 위험 공시(심각) · fin-checkup",
        subtitle=(
            "유가증권·코스닥·코넥스 상장사의 최근 위험 공시 중 제목 기준 분류가 '심각' 인 것만."
            f"{period} 측정·분류 결과이며 투자 판단이 아닙니다."
        ),
        self_href=_href(site, MARKET_FEED, MARKET_FEED),
        alternate=_href(site, MARKET_FEED, ""),
        entries=entries,
        fallback_updated=site.built_on,
    )


@page("feeds")
def feed_files(site: Site) -> Iterator[Output]:
    """회사별 피드와 시장 전체 피드를 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `feeds/c/<종목코드>.xml` 들과 `feeds/disclosures.xml`.
    """
    for entry in site.companies:
        yield Output(company_feed_path(entry.stock_code), company_feed(entry, site))
    yield Output(MARKET_FEED, market_feed(site))
