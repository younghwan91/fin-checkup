"""회사 페이지 보드 — 질문 패널 5개 × 큰 신호 타일, 누르면 그 패널 바로 아래에 상세가 열린다(viz 레인 R2).

템플릿(`company/_board.html` · `_tile.html` · `_detail.html`)은 판정하지 않고 배치만 한다.
문장·숫자·그림은 여기서 만든다.

넘지 않는 선 (`docs/REGULATORY.md`, 가드: `tests/test_site_board.py`):
- 패널 제목은 질문 그대로이고 그 옆에는 "<분류> · 지표 N개" 뿐이다. 패널에는 답·색·신호 개수·점수·등급이 없다.
  합산은 페이지 맨 위 T8(`presentation.company_headline`, 상태별 개수)뿐이다.
- 판정한 타일(🟢🟡🔴)마다 경계값 숫자를 적는다(`presentation.band_marks`). 계산식·경계값·근거는 같은 페이지의
  상세에서 한 번 누르면 나온다.
- ⚫ 는 0 이 아니다 — 값 칸에 숫자가 없고, 상세에는 업종 가운데 50% 범위를 글로만 적는다(점 없음).
- ⊘ 는 분포에 올리지 않는다 — 상세에 자·5년 선이 없다. 패널 안 ⊘ 가 2개 이상이면 타일 하나로 접는다.
- 업종 안 자리는 "가운데 50%보다 위/안/아래" 로만(머리 문장 T5). 순위 말을 쓰지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from markupsafe import Markup

from fin_checkup.explain.metrics import get_explainer
from fin_checkup.explain.why import short_reason
from fin_checkup.format import format_value
from fin_checkup.metrics.engine import Category, Metric
from fin_checkup.metrics.peers import POSITION_MIN_PEERS, PeerScope, PeerStat, SelfDelta
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.presentation import (
    CATEGORY_QUESTIONS,
    JUDGED_FALLBACK,
    Headline,
    band_marks,
    band_text,
    judged_reason,
    metric_headline,
    short_label,
    value_text,
)
from fin_checkup.service import Checkup
from fin_checkup.site.charts import (
    SparkYear,
    dumbbell_svg,
    signal_ruler_svg,
    spark5_svg,
    zone_spark_years,
)
from fin_checkup.site.view import SignalView

#: 패널 — 엔진 `Category` 순서 그대로. (앵커 이름, 질문). 질문은 MCP `groups` 와 같은 `CATEGORY_QUESTIONS`.
#: 질문에 답(예/아니오)을 달지 않는다.
_ANCHORS: dict[Category, str] = {
    Category.PROFITABILITY: "prof",
    Category.STABILITY: "stab",
    Category.GROWTH: "grow",
    Category.EARNINGS_QUALITY: "qual",
    Category.EFFICIENCY: "eff",
}
PANELS: dict[Category, tuple[str, str]] = {c: (_ANCHORS[c], CATEGORY_QUESTIONS[c]) for c in Category}
#: 한 패널에서 ⊘ 가 이만큼 이상이면 타일 하나("판정하지 않음 N개")로 접는다.
NA_COLLAPSE_MIN = 2
#: ⚫ 타일의 둘째 줄 — 계정을 못 찾은 경우. 다른 사유면 `short_reason` 을 쓴다.
MISSING_LINE = "공시에서 계정을 못 찾음"
_MISSING_ACCOUNT_SHORT = "계정을 찾지 못함"


@dataclass(frozen=True)
class Tile:
    """큰 신호 타일 하나 — 모양·색 + 값 + 경계값 숫자 + 이름 + 쉬운 이름. `<a href="#m-<key>">`."""

    key: str
    signal: SignalView
    #: 값 칸. ⚫ "값 없음"(숫자 없음), ⊘ "판정하지 않음", 값 없이 판정이면 그 사유.
    value: str
    #: 값 칸 모양 — "num"(숫자) · "none"(⚫) · "grey"(⊘) · "reason"(값 없이 판정).
    value_kind: str
    #: 경계값 줄 — ("정상 7%↑", "주의 0%↑") 등. ⚫·⊘·⚪ 는 그 사실.
    lines: tuple[str, ...]
    label: str
    easy_name: str
    href: str
    aria: str
    #: "왜? ›" 를 붙일지(⊘).
    why: bool = False
    #: ⊘ 묶음 타일이면 True — 이름 자리에 묶인 지표 이름들.
    group: bool = False


@dataclass(frozen=True)
class Detail:
    """패널 바로 아래 `<details>` 하나 — 상세 내용 블록의 id 가 `m-<key>`(조각 주소로 JS 없이 열린다)."""

    key: str
    label: str
    signal: SignalView
    headline: Headline
    formula: str
    threshold: str
    basis: str
    one_liner: str
    #: 판정 지표만: 신호 자·덤벨·5년 선. ⊘·⚫ 는 None.
    ruler: Markup | None = None
    dumbbell: Markup | None = None
    spark: Markup | None = None
    #: ⚫: 업종 가운데 50% 범위 글(점 없음). 없으면 빈 문자열.
    peer_range: str = ""
    #: ⊘: 판정하지 않는 이유(엔진 메모)·값(참고만)·대신 볼 것.
    note: str = ""
    reference_value: str = ""
    #: 요약 줄 덧말 — "자세히 — 계산식·경계값·근거·업종·5년".
    summary_hint: str = ""

    @property
    def lead_template(self) -> str:
        """머리 문장 틀(T0~T7).

        Returns:
            `headline.template`.
        """
        return self.headline.template

    @property
    def detail_lines(self) -> tuple[tuple[str, str], ...]:
        """부제 문장과 그 틀 — 업종 문장(T5)은 휴대폰에서 숨긴다(그림이 같은 것을 보여 준다).

        Returns:
            (틀, 문장) 목록.
        """
        return tuple(zip(self.headline.detail_templates, self.headline.details, strict=True))


@dataclass(frozen=True)
class NaReason:
    """⊘ 묶음 안 한 사유와 그 사유의 지표들."""

    reason: str
    items: tuple[Detail, ...]


@dataclass(frozen=True)
class NaGroup:
    """한 패널의 ⊘ 2개 이상을 접은 것 — 타일 하나 + 상세 하나(사유별 목록, 대신 볼 것은 한 번)."""

    ident: str
    count: int
    names: str
    reasons: tuple[NaReason, ...]
    instead: tuple[str, ...]
    #: 요약 줄 덧말 — 사유가 하나면 그 사유, 여럿이면 "이유는 지표마다 다름".
    summary_hint: str


@dataclass(frozen=True)
class Panel:
    """질문 패널 하나 — 제목(질문)·분류·지표 수, 타일, 패널 아래 상세. 색·개수·판정 없음."""

    key: str
    category: str
    question: str
    count: int
    tiles: tuple[Tile, ...]
    details: tuple[Detail, ...]
    na_group: NaGroup | None = None

    @property
    def all_na(self) -> bool:
        """판정하지 않는 지표뿐인 패널인가(넓은 점선 타일 한 장).

        Returns:
            타일이 ⊘ 묶음 하나뿐이면 True.
        """
        return len(self.tiles) == 1 and self.tiles[0].group


@dataclass(frozen=True)
class BoardInputs:
    """보드를 그리는 데 쓰는 이 회사 밖의 사실들 — 빌드가 한 번 만든 것에서 잘라 넘긴다."""

    #: 지표 key → 대조군 값(자기 제외, 오름차순). `site/peer_values.py`.
    peer_values: Mapping[str, Sequence[float]] = field(default_factory=dict)
    #: 지표 key → (🔴 곳 수, 판정된 곳 수) — 시장 전체(`/market/` 과 같은 수).
    market_red: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    #: 업종 이름(머리 문장 T5). 비면 "같은 업종".
    peer_group: str = ""


def _on_screen(text: str) -> str:
    """화면 문장의 신호 이모지를 이름으로 — 화면은 CSS 모양과 이름으로 말한다(이모지 글꼴에 기대지 않는다).

    Args:
        text: 피드·API 와 같은 글자 문장 (예: 경계값 출처의 "🟢 선").

    Returns:
        이모지 대신 신호 이름을 쓴 문장. ⊘ 는 흔한 수학 기호라 그대로 둔다.
    """
    for signal in Signal:
        if signal is not Signal.NOT_APPLICABLE:
            text = text.replace(signal.emoji, signal.label)
    return text


def _signal_view(metric: Metric) -> SignalView:
    """지표 신호의 화면 값.

    Args:
        metric: 지표.

    Returns:
        `SignalView`.
    """
    return SignalView.of(metric.signal)


def _missing_line(metric: Metric) -> str:
    """⚫ 타일 둘째 줄 — "0이 아님 · 공시에서 계정을 못 찾음"(사유가 다르면 그 사유).

    Args:
        metric: ⚫ 지표.

    Returns:
        한 줄.
    """
    reason = short_reason(metric)
    return f"0이 아님 · {MISSING_LINE if reason == _MISSING_ACCOUNT_SHORT else reason}"


def tile_for(metric: Metric, currency: str, href: str) -> Tile:
    """지표 하나의 타일.

    Args:
        metric: 지표.
        currency: 금액 통화.
        href: 타일 링크(`#m-<key>`).

    Returns:
        타일.
    """
    explainer = get_explainer(metric.key)
    name = short_label(metric)
    signal = metric.signal
    view = _signal_view(metric)
    if signal is Signal.UNKNOWN:
        line = _missing_line(metric)
        return Tile(metric.key, view, "값 없음", "none", (line,), name, explainer.easy_name, href,
                    f"{name}: 데이터 없음 — 값 없음, {line}. 자세히")
    if signal is Signal.NOT_APPLICABLE:
        reason = short_reason(metric)
        return Tile(metric.key, view, "판정하지 않음", "grey", (reason,), name, explainer.easy_name, href,
                    f"{name}: 해당 없음 — {reason}. 이유 보기", why=True)
    marks = band_marks(metric, currency)
    if metric.value is None:
        reason = judged_reason(metric)
        value, kind = ("값 없이 판정" if reason == JUDGED_FALLBACK else reason), "reason"
    else:
        value, kind = value_text(metric, currency), "num"
    if signal is Signal.NEUTRAL or not marks:
        lines = ("경계값 없음", "측정값만") if signal is Signal.NEUTRAL else (band_text(metric),)
    else:
        lines = marks
    aria = f"{name} {value} {view.label} — {band_text(metric)}. 자세히"
    return Tile(metric.key, view, value, kind, lines, name, explainer.easy_name, href, aria)


def _ru_peer_range(metric: Metric, stat: PeerStat | None, currency: str) -> str:
    """⚫ 상세 — 업종 가운데 50% 범위를 글로만(점을 찍지 않는다). 표본이 작으면 말하지 않는다.

    Args:
        metric: ⚫ 지표(단위).
        stat: 대조군 분포.
        currency: 금액 통화.

    Returns:
        문장, 없으면 빈 문자열.
    """
    if stat is None or stat.q1 is None or stat.q3 is None or stat.sample_size < POSITION_MIN_PEERS:
        return ""
    who = "전체 상장사" if stat.scope is PeerScope.MARKET else "같은 업종"
    low, high = format_value(stat.q1, metric.unit, currency), format_value(stat.q3, metric.unit, currency)
    return (
        f"{who} {stat.sample_size:,}곳의 가운데 50%: {low} ~ {high}. "
        "이 회사는 값이 없어 그 위에 점을 찍지 않습니다."
    )


def previous_signal(
    points: Sequence[SparkYear], year: int, delta: SelfDelta | None = None
) -> Signal | None:
    """작년 신호 — 머리 문장 T4 의 "신호는 주의 → 정상으로" 에 쓴다.

    작년 대비가 있으면 그 작년 값을 잰 신호를, 없으면 작년 칸(`zone_spark_years`)의 신호를 쓴다.

    Args:
        points: 해마다 한 칸.
        year: 올해 사업연도.
        delta: 작년 대비 변화.

    Returns:
        작년 신호, 칸이 없으면 None.
    """
    if delta is not None and delta.previous_signal is not None:
        return delta.previous_signal
    return next((p.signal for p in points if p.year == year - 1), None)


def detail_for(
    metric: Metric,
    data: Checkup,
    spark_years: Mapping[str, Sequence[SparkYear]],
    inputs: BoardInputs,
) -> Detail:
    """지표 하나의 상세 — 머리 문장(T0~T2 가 먼저), 자·덤벨·5년 선, 계산식·경계값·근거.

    Args:
        metric: 지표.
        data: 회사 진단 결과(작년·대조군·업종).
        spark_years: 지표 key → 5년 칸(`zone_spark_years`).
        inputs: 대조군 값·시장 🔴 수·업종 이름.

    Returns:
        상세.
    """
    result = data.result
    currency = result.currency
    key = metric.key
    explainer = get_explainer(key)
    stat = data.peers.get(key)
    delta = data.deltas.get(key)
    points = spark_years.get(key, ())
    year = data.history[-1].bsns_year
    headline = metric_headline(
        metric,
        sector=result.sector,
        currency=currency,
        delta=delta,
        peer=stat,
        peer_group=inputs.peer_group if stat is not None and stat.scope is PeerScope.INDUSTRY else "",
        market_red=inputs.market_red.get(key),
        previous_signal=previous_signal(points, year, delta),
    )
    base = dict(
        key=key,
        label=short_label(metric),
        signal=_signal_view(metric),
        headline=headline,
        formula=metric.formula,
        threshold=band_text(metric),
        basis=_on_screen(headline.basis),
        one_liner=explainer.one_liner,
    )
    if metric.signal is Signal.NOT_APPLICABLE:
        caveat = explainer.caveat_for(result.sector)
        return Detail(
            **base,
            note=metric.note,
            reference_value=value_text(metric, currency) if metric.value else "",
            summary_hint="자세히 — 판정하지 않는 이유·계산식" + (" · 대신 볼 것" if caveat else ""),
        )
    if metric.signal is Signal.UNKNOWN:
        return Detail(**base, peer_range=_ru_peer_range(metric, stat, currency), note=metric.note,
                      summary_hint="자세히 — 값이 없는 이유·계산식·경계값")
    peers = inputs.peer_values.get(key)
    ruler = signal_ruler_svg(metric, chart_id=f"ru-{key}", stat=stat, peer_values=peers, delta=delta,
                             currency=currency)
    return Detail(
        **base,
        ruler=ruler.svg if ruler is not None else None,
        dumbbell=dumbbell_svg(metric, delta, chart_id=f"db-{key}", stat=stat, peer_values=peers,
                              currency=currency),
        spark=spark5_svg(metric, points, chart_id=f"sp-{key}", currency=currency) if points else None,
        summary_hint="자세히 — 계산식·경계값·근거·업종·5년",
    )


def _na_reason(metric: Metric) -> str:
    """⊘ 사유 — 엔진 메모에서 업종 머리("<업종>에는 적용하지 않는다 — ")를 뗀 문장.

    Args:
        metric: ⊘ 지표.

    Returns:
        사유 문장.
    """
    note = metric.note.strip()
    return note.split(" — ", 1)[1] if " — " in note else note or "이 지표로 판정하지 않습니다."


def na_group_for(pkey: str, metrics: Sequence[Metric], details: Sequence[Detail], sector: Sector) -> NaGroup:
    """한 패널의 ⊘ 들을 접는다 — 사유별로 묶고, 대신 볼 것은 한 번만.

    Args:
        pkey: 패널 앵커 이름.
        metrics: 그 패널의 ⊘ 지표(엔진 순서).
        details: 같은 순서의 상세.
        sector: 회사 업종(대신 볼 것).

    Returns:
        ⊘ 묶음.
    """
    by: dict[str, list[Detail]] = {}
    for metric, detail in zip(metrics, details, strict=True):
        by.setdefault(_na_reason(metric), []).append(detail)
    instead: list[str] = []
    for metric in metrics:
        caveat = get_explainer(metric.key).caveat_for(sector)
        if caveat is not None and caveat.instead not in instead:
            instead.append(caveat.instead)
    shorts = {short_reason(m) for m in metrics}
    hint = next(iter(shorts)) if len(shorts) == 1 else "이유는 지표마다 다름"
    return NaGroup(
        ident=f"na-{pkey}",
        count=len(metrics),
        names=" · ".join(short_label(m) for m in metrics),
        reasons=tuple(NaReason(r, tuple(ds)) for r, ds in by.items()),
        instead=tuple(instead),
        summary_hint=hint,
    )


def _na_tile(group: NaGroup) -> Tile:
    """⊘ 묶음 타일 — "판정하지 않음 N개 — 왜?".

    Args:
        group: ⊘ 묶음.

    Returns:
        타일.
    """
    view = SignalView.of(Signal.NOT_APPLICABLE)
    return Tile(
        group.ident, view, f"판정하지 않음 {group.count}개", "grey", (group.summary_hint,), group.names, "",
        f"#{group.ident}", f"판정하지 않음 {group.count}개 — {group.names}. 이유 보기", why=True, group=True,
    )


def board(data: Checkup, inputs: BoardInputs | None = None) -> list[Panel]:
    """패널 5개(엔진 `Category` 순서) — 패널 안 지표도 엔진 순서다(회사마다 같은 자리에 같은 지표).

    Args:
        data: 회사 진단 결과.
        inputs: 대조군 값·시장 🔴 수·업종 이름. None 이면 비운 값.

    Returns:
        지표가 있는 분류만, 엔진 순서의 패널.
    """
    inputs = inputs or BoardInputs()
    result = data.result
    spark_years = zone_spark_years(data)
    panels: list[Panel] = []
    for category, (pkey, question) in PANELS.items():
        metrics = result.by_category(category)
        if not metrics:
            continue
        na = [m for m in metrics if m.signal is Signal.NOT_APPLICABLE]
        # 판정한 것(엔진 순서) 먼저, ⊘ 는 뒤 — 하나면 회색 타일, 둘 이상이면 묶음 타일 하나.
        shown = [m for m in metrics if m not in na] + (na if len(na) < NA_COLLAPSE_MIN else [])
        tiles = [tile_for(m, result.currency, f"#m-{m.key}") for m in shown]
        details = [detail_for(m, data, spark_years, inputs) for m in shown]
        group = None
        if len(na) >= NA_COLLAPSE_MIN:
            na_details = [detail_for(m, data, spark_years, inputs) for m in na]
            group = na_group_for(pkey, na, na_details, result.sector)
            tiles.append(_na_tile(group))
        panels.append(
            Panel(pkey, category.value, question, len(metrics), tuple(tiles), tuple(details), group)
        )
    return panels
