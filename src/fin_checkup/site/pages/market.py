"""시장 전체 분포 `/market/` — 지표 하나씩: 값 축 히스토그램(경계 구간 띠 위)과 판정된 회사 몫(막대·100칸).

모집단은 업종 페이지와 같이 기준 사업연도 숫자로 페이지가 생기는 회사(`site.current_companies`), 계산은
`site.groups.market_distributions` 하나다 — 회사 페이지의 🔴 문장(T6)·`/m/<key>/`·`api/market/<key>.json` 이
같은 객체를 쓴다(⚫·⊘·비원화 금액은 분포에서 빼고 이유별로 센다). 신호 비율은 회사마다 **자기 업종 기준**으로
판정된 결과를 센 것이라, 경계값을 기준(일반·금융업·부동산업)마다 한 줄씩 적는다. 시장 몫의 분모는 판정된
회사(🟢🟡🔴)다(PLAN §3) — ⊘·⚫·⚪ 는 따로 센다.

같은 분포에서 시장 집계 이력 `api/market/history.json` 의 오늘 줄도 만든다(`site/history.py`) — 화면 숫자와
이력 숫자가 따로 계산되지 않게 한 빌더에서 낸다.

회사 이름은 싣지 않는다 — 시장 전체 페이지에 회사 목록이 붙으면 "값 좋은 회사 모음" 이 되기 쉽다.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass

from markupsafe import Markup

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain.metrics import MetricExplainer, get_explainer
from fin_checkup.metrics.basis import THRESHOLD_BASIS_KO
from fin_checkup.metrics.engine import NOT_APPLICABLE_BY_SECTOR, Category
from fin_checkup.metrics.peers import MIN_PEERS
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import SIGNAL_ORDER, Band, Signal
from fin_checkup.presentation import market_headline
from fin_checkup.site.buildinfo import git_sha
from fin_checkup.site.charts import (
    HIST_BINS,
    Histogram,
    histogram,
    histogram_svg,
    share_bar_svg,
    waffle_cells,
    waffle_svg,
)
from fin_checkup.site.context import Site
from fin_checkup.site.groups import JUDGED, Distribution, market_distributions
from fin_checkup.site.history import HISTORY_PATH, append_row, dump, history_row
from fin_checkup.site.images.market import MARKET_OG_PATH
from fin_checkup.site.pages.sector import ThresholdLine, member_sectors, threshold_lines
from fin_checkup.site.registry import Output, page
from fin_checkup.site.view import SignalView

PATH = "market/index.html"
#: 지표 하나의 히스토그램 JSON. 필드는 더하기만 한다(`MARKET_METRIC_SCHEMA_VERSION`).
METRIC_JSON = "api/market/{key}.json"
MARKET_METRIC_SCHEMA_VERSION = 1
#: 처음 보이는 지표 — 엔진 순서 첫째(목업 §8).
FIRST_KEY = "operating_margin"


def metric_json_path(key: str) -> str:
    """지표 히스토그램 JSON 의 사이트 안 경로.

    Args:
        key: 지표 key.

    Returns:
        `api/market/<key>.json`.
    """
    return METRIC_JSON.format(key=key)


@dataclass(frozen=True)
class Share:
    """판정된 회사 가운데 한 신호의 몫."""

    signal: SignalView
    count: int
    percent: float


@dataclass(frozen=True)
class Outside:
    """분포 밖으로 센 회사 — 축 위에 놓지 않는다."""

    #: 신호 키(모양) — 값 없이 판정·원화 아닌 금액은 빈 문자열.
    key: str
    text: str
    count: int


@dataclass(frozen=True)
class MarketPanel:
    """지표 하나의 시장 그림 묶음 — `/market/` 패널과 `/m/<key>/` 가 같이 쓴다."""

    dist: Distribution
    e: MetricExplainer
    thresholds: tuple[ThresholdLine, ...]
    headline: str
    #: 뒤 띠 경계값(일반 업종). ⚪ 지표는 None.
    band: Band | None
    hist: Histogram | None
    hist_svg: Markup | None
    shares: tuple[Share, ...]
    neutral: int
    outside: tuple[Outside, ...]
    share_svg: Markup | None
    waffle: Markup | None
    waffle_cells: int

    @property
    def key(self) -> str:
        """지표 key.

        Returns:
            `dist.key`.
        """
        return self.dist.key

    @property
    def short_label(self) -> str:
        """칩에 쓸 짧은 이름(괄호 덧말을 뗀다).

        Returns:
            "ROE (자기자본이익률)" → "ROE".
        """
        return self.dist.spec.label.split(" (")[0]


def _outside(d: Distribution, counts: dict[Signal, int]) -> tuple[Outside, ...]:
    """분포 밖 회사들 — 이유별로. 0곳은 적지 않는다.

    Args:
        d: 분포.
        counts: 신호 → 회사 수.

    Returns:
        ⊘ · ⚫ · 값 없이 판정 · 원화 아닌 금액 순서.
    """
    rows = [
        Outside("not_applicable", "해당 없음", counts.get(Signal.NOT_APPLICABLE, 0)),
        Outside("unknown", "데이터 없음", d.missing),
        Outside("", "값 없이 판정(적자 지속·자본잠식 등)", d.judged_without_value),
        Outside("", "원화가 아닌 금액", d.other_currency),
    ]
    return tuple(o for o in rows if o.count)


def market_panel(d: Distribution, sectors: list[Sector], *, cid: str = "mk") -> MarketPanel:
    """지표 하나의 히스토그램·판정 몫·100칸·분포 밖 개수·머리 문장.

    Args:
        d: 시장 분포(`market_distributions`).
        sectors: 모집단에 쓰인 판정 기준(경계값 줄).
        cid: 그림 id 앞머리(한 페이지에 같은 지표가 두 번 그려지지 않게).

    Returns:
        패널 값.
    """
    counts = {s.signal: s.count for s in d.signals}
    band = d.spec.band
    hist = histogram(d.key, d.spec.unit, d.points, band)
    svg = histogram_svg(hist, label=d.spec.label, band=band, chart_id=f"{cid}-h-{d.key}") if hist else None
    shares = tuple(
        Share(SignalView.of(s), counts[s], d.judged_percent(s))
        for s in (Signal.RED, Signal.YELLOW, Signal.GREEN)
        if counts.get(s)
    )
    red = counts.get(Signal.RED, 0)
    return MarketPanel(
        dist=d,
        e=get_explainer(d.key),
        thresholds=threshold_lines(d.key, sectors),
        headline=market_headline(d.spec.label, counts, d.count),
        band=band,
        hist=hist,
        hist_svg=svg,
        shares=shares,
        neutral=counts.get(Signal.NEUTRAL, 0),
        outside=_outside(d, counts),
        share_svg=share_bar_svg(counts, chart_id=f"{cid}-s-{d.key}"),
        waffle=waffle_svg(red, d.judged, chart_id=f"{cid}-w-{d.key}"),
        waffle_cells=waffle_cells(red, d.judged),
    )


def metric_json(site: Site, d: Distribution, hist: Histogram | None, sectors: list[Sector]) -> str:
    """`api/market/<key>.json` — 히스토그램(값 축)·판정 분모·분포 밖 개수(DE §3 A). 회사 이름·코드 없음.

    Args:
        site: 빌드 중인 사이트.
        d: 시장 분포.
        hist: 그 히스토그램(표본이 모자라면 None).
        sectors: 모집단에 쓰인 판정 기준.

    Returns:
        JSON 글자.
    """
    counts = {s.signal.value: s.count for s in d.signals}
    thresholds = []
    for sector in sectors:
        band = d.spec.band_for(sector)
        if band is None or d.key in NOT_APPLICABLE_BY_SECTOR.get(sector, {}):
            continue
        thresholds.append(
            {
                "sector": sector.value,
                "good": band.good,
                "warn": band.warn,
                "higher_is_better": band.higher_is_better,
            }
        )
    doc = {
        "schema_version": MARKET_METRIC_SCHEMA_VERSION,
        "disclaimer": DISCLAIMER,
        "fiscal_year": site.year,
        "metric": d.key,
        "label": d.spec.label,
        "unit": d.spec.unit,
        "formula": d.spec.formula,
        "total": d.total,
        "n": d.count,
        "excluded": {
            "missing": d.missing,
            "judged_without_value": d.judged_without_value,
            "not_applicable": d.not_applicable,
            "other_currency": d.other_currency,
        },
        "signals": {s.value: counts[s.value] for s in SIGNAL_ORDER},
        "judged": d.judged,
        "quantiles": {"p10": d.p10, "q1": d.q1, "median": d.median, "q3": d.q3, "p90": d.p90},
        "bins": hist.to_json() if hist is not None else None,
        "thresholds": thresholds,
    }
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"


@page("market")
def market_page(site: Site) -> Iterator[Output]:
    """시장 전체 분포 페이지 `/market/`, 지표마다 히스토그램 JSON, 시장 집계 이력.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `market/index.html`, `api/market/<key>.json` 17개, `api/market/history.json`.
    """
    sectors = member_sectors(site.current_companies)
    dists = list(market_distributions(site).values())
    panels = [market_panel(d, sectors) for d in dists]
    picker = [
        (cat.value, [p for p in panels if p.dist.spec.category is cat])
        for cat in Category
        if any(p.dist.spec.category is cat for p in panels)
    ]
    yield site.render(
        "market/index.html",
        PATH,
        total=len(site.current_companies),
        sectors=sectors,
        panels=panels,
        picker=picker,
        first_key=FIRST_KEY,
        bins=HIST_BINS,
        basis=THRESHOLD_BASIS_KO,
        judged_signals=[SignalView.of(s) for s in JUDGED],
        legend=[SignalView.of(s) for s in SIGNAL_ORDER],
        min_peers=MIN_PEERS,
        og_image=site.image_url(MARKET_OG_PATH),
    )
    for p in panels:
        yield Output(metric_json_path(p.key), metric_json(site, p.dist, p.hist, sectors))
    row = history_row(site, dists, git_sha())
    yield Output(HISTORY_PATH, dump(append_row(site.market_history, row)))
