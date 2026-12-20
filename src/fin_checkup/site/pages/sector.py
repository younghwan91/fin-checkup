"""업종 페이지 `/s/<묶음코드>/` · 목록 `/s/`.

묶음은 회사 페이지 대조군과 같은 KSIC 앞 두 자리(`metrics.sector.peer_group_for`). 페이지에는
그 묶음의 쉬운 설명, 지표마다 분포(회사 수·1사분위·중앙값·3사분위 — `site.groups`), 소속 회사 **이름순**.
순위표·"상위 N" 은 만들지 않는다. 지표 값으로 회사를 고르거나 줄 세우지 않는다.

회사 페이지는 `company_context("peer_group")` 가 넘기는 `peer_group` 으로 자기 업종 페이지에 링크한다.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from markupsafe import Markup

from fin_checkup.explain.metrics import get_explainer, threshold_text
from fin_checkup.explain.sectors import PeerGroupInfo, peer_group_info
from fin_checkup.metrics.engine import NOT_APPLICABLE_BY_SECTOR
from fin_checkup.metrics.peers import MIN_PEERS
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import SIGNAL_ORDER, Signal
from fin_checkup.site.charts import (
    SMALL_SAMPLE,
    SectorHeatCell,
    SectorHeatRow,
    dist_strip_svg,
    sector_heatmap_svg,
    signal_meter_svg,
    signal_overview_svg,
)
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.groups import (
    Distribution,
    distributions,
    peer_group_of,
    peer_groups,
    sector_path,
)
from fin_checkup.site.registry import Output, company_context, page
from fin_checkup.site.view import SignalView


@dataclass(frozen=True)
class GroupLink:
    """업종 묶음 페이지로 가는 링크 — 묶음 정보·경로·소속 회사 수."""

    info: PeerGroupInfo
    path: str
    count: int


@dataclass(frozen=True)
class Caveat:
    """이 업종에서 ⊘ 로 두는 지표와 대신 볼 것 (`explain.metrics` 의 문장 그대로)."""

    key: str
    label: str
    why: str
    instead: str


@dataclass(frozen=True)
class ThresholdLine:
    """경계값 한 줄 — 어느 판정 기준의 경계값인지와 그 문장."""

    #: 묶음 안에 판정 기준이 둘 이상일 때만 붙는다 (지주회사가 섞인 64).
    sector_label: str
    text: str


@dataclass(frozen=True)
class MetricBlock:
    """지표 하나의 분포 카드 — 분포·경계값 문장·차트."""

    dist: Distribution
    thresholds: tuple[ThresholdLine, ...]
    #: 지표 해설 페이지 경로 (`/m/<key>/`).
    explainer_path: str
    chart: Markup | None = None
    has_band: bool = False
    signal_meter: Markup | None = None


def caveats_for(sector: Sector) -> list[Caveat]:
    """이 판정 기준에서 ⊘ 로 두는 지표와 대신 볼 것.

    Args:
        sector: 판정 기준(업종 구분).

    Returns:
        `NOT_APPLICABLE_BY_SECTOR` 순서, 해설 문장이 있는 지표만.
    """
    out: list[Caveat] = []
    for key in NOT_APPLICABLE_BY_SECTOR.get(sector, {}):
        explainer = get_explainer(key)
        caveat = explainer.caveat_for(sector)
        if caveat is not None:
            out.append(Caveat(key, explainer.label, caveat.why, caveat.instead))
    return out


def member_sectors(entries: list[CompanyEntry]) -> list[Sector]:
    """회사들에 실제로 적용된 판정 기준, Sector 정의 순서. 묶음 하나에 둘이 섞일 수 있다(64992).

    Args:
        entries: 회사들.

    Returns:
        겹치지 않는 판정 기준들.
    """
    used = {e.checkup.result.sector for e in entries}
    return [s for s in Sector if s in used]


def threshold_lines(key: str, sectors: list[Sector]) -> tuple[ThresholdLine, ...]:
    """기준마다 경계값 한 줄. 문장이 같은 기준은 한 줄로 합친다(라벨 "일반·부동산업").

    기준이 하나뿐이거나 모든 기준의 문장이 같으면 라벨 없이 한 줄.

    Args:
        key: 지표 키.
        sectors: 묶음에 적용된 판정 기준들.

    Returns:
        경계값 줄들.
    """
    texts: dict[str, list[str]] = {}
    for sector in sectors:
        texts.setdefault(threshold_text(key, sector), []).append(sector.label)
    if len(texts) == 1:
        return (ThresholdLine("", next(iter(texts))),)
    return tuple(ThresholdLine("·".join(labels), text) for text, labels in texts.items())


def metric_blocks(entries: list[CompanyEntry], sectors: list[Sector]) -> list[MetricBlock]:
    """지표마다 분포 + 경계값 문장. 기준이 둘 이상이면 기준마다 (어느 쪽도 감추지 않는다).

    Args:
        entries: 분포를 낼 회사들.
        sectors: 그 회사들에 적용된 판정 기준들 (`member_sectors`).

    Returns:
        지표마다 블록 하나. 차트의 경계값 띠는 기준이 하나이고 그 지표가 ⊘ 가 아닐 때만 그린다.
    """
    out: list[MetricBlock] = []
    single_sector = sectors[0] if len(sectors) == 1 else None
    for d in distributions(entries):
        if single_sector is not None and d.key not in NOT_APPLICABLE_BY_SECTOR.get(single_sector, {}):
            band = d.spec.sector_bands.get(single_sector, d.spec.band) if d.spec.sector_bands else d.spec.band
        else:
            band = None
        chart = dist_strip_svg(
            label=d.spec.label,
            count=d.count,
            p10=d.p10,
            q1=d.q1,
            median=d.median,
            q3=d.q3,
            p90=d.p90,
            unit=d.spec.unit,
            band=band,
            chart_id=f"dist-{d.key}",
            q1_text=d.text(d.q1),
            median_text=d.text(d.median),
            q3_text=d.text(d.q3),
        )
        meter = signal_meter_svg([(s.signal.value, s.signal.label, s.count) for s in d.signals])
        out.append(
            MetricBlock(
                dist=d,
                thresholds=threshold_lines(d.key, sectors),
                explainer_path=f"m/{d.key}/",
                chart=chart,
                has_band=band is not None,
                signal_meter=meter,
            )
        )
    return out


@company_context("peer_group")
def company_peer_group(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 페이지가 링크할 자기 업종 묶음.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트.

    Returns:
        `peer_group` 키 하나 — 업종 묶음이 없으면 값이 None.
    """
    code = peer_group_of(entry)
    if not code:
        return {"peer_group": None}
    members = peer_groups(site).get(code, [])
    return {"peer_group": GroupLink(peer_group_info(code), sector_path(code), len(members))}


def _overview(blocks: list[MetricBlock], chart_id: str) -> Markup:
    """지표마다 신호 비율을 한 그림으로.

    Args:
        blocks: 지표 블록들.
        chart_id: 차트 id (페이지 안에서 겹치지 않게).

    Returns:
        인라인 SVG.
    """
    return signal_overview_svg(
        [
            (
                b.dist.key,
                b.dist.spec.label,
                [(s.signal.value, s.signal.label, s.count) for s in b.dist.signals],
            )
            for b in blocks
        ],
        chart_id,
    )


#: 판정된 신호 — 섹터 히트맵 비율의 분모. ⊘(해당 없음)·⚫(데이터 없음)·⚪(경계값 없는 측정값)는 판정이 아니다.
JUDGED = (Signal.GREEN, Signal.YELLOW, Signal.RED)


def heat_cell(d: Distribution) -> SectorHeatCell:
    """분포 하나를 섹터 히트맵 한 칸으로 — 위험 회사 수와 판정된 회사 수.

    Args:
        d: 한 섹터 한 지표의 분포.

    Returns:
        히트맵 칸.
    """
    counts = {s.signal: s.count for s in d.signals}
    judged = sum(counts.get(s, 0) for s in JUDGED)
    return SectorHeatCell(
        label=d.spec.label,
        key=d.key,
        red=counts.get(Signal.RED, 0),
        judged=judged,
        not_applicable=judged == 0 and d.not_applicable > 0,
    )


@page("sector")
def sector_pages(site: Site) -> Iterator[Output]:
    """업종 목록 `/s/` 와 묶음마다 업종 페이지를 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `s/index.html` 과 `s/<묶음코드>/index.html` 들.
    """
    groups = peer_groups(site)
    links = [GroupLink(peer_group_info(code), sector_path(code), len(m)) for code, m in groups.items()]
    hm_rows = []
    for link in links:
        members = groups[link.info.code]
        if len(members) < MIN_PEERS:
            continue
        cells = []
        for d in distributions(members):
            if d.spec.band is None and not d.spec.sector_bands:
                continue
            cells.append(heat_cell(d))
        hm_rows.append(SectorHeatRow(link.info.code, link.info.name, link.count, tuple(cells)))
    yield site.render(
        "sector/index.html",
        "s/index.html",
        groups=links,
        ungrouped=len(site.companies) - sum(len(m) for m in groups.values()),
        min_peers=MIN_PEERS,
        small_sample=SMALL_SAMPLE,
        sector_heatmap=sector_heatmap_svg(hm_rows),
    )
    for link in links:
        members = groups[link.info.code]
        sectors = member_sectors(members)
        blocks = metric_blocks(members, sectors)
        yield site.render(
            "sector/group.html",
            link.path + "index.html",
            group=link,
            members=members,
            sectors=sectors,
            blocks=blocks,
            signal_overview=_overview(blocks, f"overview-{link.info.code}"),
            legend=[SignalView.of(s) for s in SIGNAL_ORDER],
            caveats=[c for s in sectors for c in caveats_for(s)],
            min_peers=MIN_PEERS,
        )
