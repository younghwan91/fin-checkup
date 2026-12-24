"""회사 페이지 차트 — JS·CDN 없이 서버에서 만드는 인라인 SVG 문자열.

원칙
- **없는 해는 그리지 않는다.** 이어 긋거나 0 막대로 메우지 않고, 그 칸에 ⚫ 데이터 없음(또는 ⊘ 해당 없음)을
  글자로 적는다. 선 그래프 대신 연도별 막대를 쓰는 것도 그래서다 — 선은 빈 해를 건너 이어 보인다.
- **색은 CSS 변수로만.** 모양은 클래스(`fc-ch-*`)만 달고 색·글꼴은 `static/site.css` 가 정한다.
  다크 모드가 따라오고, CSP(`style-src 'self'`) 가 막는 인라인 style 을 쓰지 않는다.
- **글자는 전부 이스케이프.** 지표 이름은 코드에서 오지만 회사명·값 문자열이 섞여도 SVG 가 깨지지 않게
  `_esc` 를 거친다. 결과는 `Markup` 이라 템플릿이 다시 이스케이프하지 않는다.
- **색만으로 말하지 않는다.** 모든 그림에 `<title>`·`<desc>`, 막대마다 `<title>`(마우스를 올리면 값),
  템플릿은 같은 값을 `<details>` 표로 한 번 더 싣는다.

확장 지점: 새 그림은 `(데이터) -> Markup` 함수 하나 + `tests/test_site_charts.py`.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from html import escape

from markupsafe import Markup

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.format import chart_scale, format_metric, format_money, format_value
from fin_checkup.metrics.engine import METRIC_DEFS, MONEY, CheckupResult, Metric, checkup
from fin_checkup.metrics.peers import MIN_PEERS, PeerPosition, PeerScope, PeerStat, SelfDelta, peer_position
from fin_checkup.metrics.signals import SIGNAL_ORDER, Band, Signal
from fin_checkup.metrics.units import UNIT_SUSPECT_NOTE
from fin_checkup.models import Financials
from fin_checkup.presentation import (
    JUDGED_FALLBACK,
    NO_DATA_TEXT,
    band_text,
    judged_reason,
    value_text,
)
from fin_checkup.service import Checkup
from fin_checkup.theme import SIGNAL_COLORS

#: 추이에 그릴 금액 계정 (Financials 필드, 이름). 순서가 화면 순서다.
AMOUNT_SERIES: tuple[tuple[str, str], ...] = (
    ("revenue", "매출액"),
    ("operating_income", "영업이익"),
    ("net_income", "당기순이익"),
    ("operating_cash_flow", "영업활동현금흐름"),
)
#: 추이에 그릴 비율 지표 (engine 의 key). 이름·단위·⊘ 여부는 엔진이 정한다.
RATIO_SERIES: tuple[str, ...] = (
    "operating_margin",
    "net_margin",
    "roe",
    "debt_ratio",
    "current_ratio",
    "equity_ratio",
)


def _esc(text: object) -> str:
    """SVG 글자·속성에 넣을 수 있게 HTML 이스케이프 (따옴표 포함).

    Args:
        text: 넣을 값 (문자열로 바꾼다).

    Returns:
        이스케이프한 문자열.
    """
    return escape(str(text), quote=True)


# ── 추이 데이터 ───────────────────────────────────────────────────


class Gap(str, Enum):
    """그 해 값이 없는 이유. 칸을 비울 때 무엇 때문인지 감추지 않는다."""

    NO_YEAR = "no_year"
    NO_ACCOUNT = "no_account"
    NOT_APPLICABLE = "not_applicable"
    #: 그해 보고서 금액이 단위 오류(×1000) 의심이라 그리지 않는다(`metrics.units`).
    UNIT_SUSPECT = "unit_suspect"
    #: 금액이 바로 앞 해 보고서의 10³·10⁶ 배로 뛰어 같은 축에 그리지 않는다(`metrics.units.unit_checks`).
    #: 값은 표에 공시 그대로 적는다 — ⚫ 가 아니다.
    UNIT_CHECK = "unit_check"
    #: 최신 연도와 다른 통화로 공시한 해. 같은 축에 그리지 않고 표에는 그해 통화로 적는다.
    OTHER_CURRENCY = "other_currency"

    @property
    def mark(self) -> str:
        """빈 칸에 찍는 기호.

        Returns:
            해당 없음이면 '⊘', 값은 있지만 축에서 뺀 해(단위 확인·통화 다름)면 '※', 나머지는 '⚫'.
        """
        if self in (Gap.UNIT_CHECK, Gap.OTHER_CURRENCY):
            return "※"
        return "⊘" if self is Gap.NOT_APPLICABLE else "⚫"

    @property
    def label(self) -> str:
        """빈 칸에 적는 이름.

        Returns:
            '단위 의심' · '단위 확인' · '통화 다름' · '해당 없음' · '데이터 없음' 중 하나.
        """
        if self is Gap.UNIT_SUSPECT:
            return "단위 의심"
        if self is Gap.UNIT_CHECK:
            return "단위 확인"
        if self is Gap.OTHER_CURRENCY:
            return "통화 다름"
        return "해당 없음" if self is Gap.NOT_APPLICABLE else "데이터 없음"

    @property
    def reason(self) -> str:
        """값이 없는 이유 한 문장.

        Returns:
            이유 문장.
        """
        return {
            "no_year": "이 해의 사업보고서 재무가 아직 수집되지 않았습니다",
            "no_account": "공시에서 이 계정을 찾지 못했습니다",
            "not_applicable": "이 업종에는 뜻이 없는 지표라 판정하지 않습니다",
            "unit_suspect": UNIT_SUSPECT_NOTE,
            "unit_check": (
                "금액이 바로 앞 해 보고서의 1,000배·1,000,000배(또는 그 역수)라 같은 축에 그리지 않습니다"
                " — 값은 공시 그대로이며, 원문에서 금액 단위를 확인하세요"
            ),
            "other_currency": (
                "최신 연도와 다른 통화로 공시한 해라 같은 축에 그리지 않습니다"
                " — 금액은 그해 통화 그대로입니다"
            ),
        }[self.value]


@dataclass(frozen=True)
class TrendPoint:
    """추이 한 해 — 값과 표시 글자, 값이 없으면 그 이유, 재작성이면 다음 해 보고서 값."""

    year: int
    value: float | None
    #: 표시 문자열. 값이 없으면 "⚫ 데이터 없음" / "⊘ 해당 없음".
    text: str
    gap: Gap | None = None
    #: 다음 해 보고서(전기 열)가 같은 해를 1% 넘게 다르게 적었을 때 그 값 — 재작성(분할·합병 재분류 등).
    #: 막대는 그해 보고서 값 그대로 그리고 "재작성" 표시만 단다.
    restated: float | None = None
    restated_text: str = ""

    @property
    def restated_line(self) -> str:
        """재작성 안내 한 줄.

        Returns:
            재작성이면 다음 해 보고서 기준 값을 적은 줄, 아니면 빈 문자열.
        """
        return f"재작성 — 다음 해 보고서 기준 값: {self.restated_text}" if self.restated is not None else ""


@dataclass(frozen=True)
class TrendSeries:
    """계정·지표 하나의 연도별 추이."""

    key: str
    label: str
    #: `MONEY` 또는 엔진 지표의 단위(%, 배 …).
    unit: str
    currency: str
    points: tuple[TrendPoint, ...]
    #: 비율 지표의 경계값(엔진이 올해 판정에 쓴 것). 금액 계정·⚪ 측정값 지표는 None — 점선을 긋지 않는다.
    band: Band | None = None

    @property
    def present(self) -> list[TrendPoint]:
        """값이 있는 해만.

        Returns:
            빈 칸을 뺀 점들.
        """
        return [p for p in self.points if p.gap is None]

    @property
    def has_restated(self) -> bool:
        """재작성된 해가 있는가.

        Returns:
            한 해라도 재작성이면 True.
        """
        return any(p.restated is not None for p in self.points)

    @property
    def has_unit_suspect(self) -> bool:
        """단위 오류 의심으로 비운 해가 있는가.

        Returns:
            한 해라도 단위 의심이면 True.
        """
        return any(p.gap is Gap.UNIT_SUSPECT for p in self.points)

    @property
    def has_unit_check(self) -> bool:
        """전년 대비 단위 점프로 축에서 뺀 해가 있는가.

        Returns:
            한 해라도 단위 확인이면 True.
        """
        return any(p.gap is Gap.UNIT_CHECK for p in self.points)

    @property
    def has_other_currency(self) -> bool:
        """최신 연도와 통화가 다른 해가 있는가.

        Returns:
            한 해라도 통화가 다르면 True.
        """
        return any(p.gap is Gap.OTHER_CURRENCY for p in self.points)


def _gap_point(year: int, gap: Gap) -> TrendPoint:
    """값이 없는 해의 칸.

    Args:
        year: 사업연도.
        gap: 값이 없는 이유.

    Returns:
        기호·이름을 표시 글자로 단 빈 칸.
    """
    return TrendPoint(year=year, value=None, text=f"{gap.mark} {gap.label}", gap=gap)


#: 그해 보고서 값과 다음 해 보고서의 같은 해 값이 이만큼(상대) 넘게 다르면 재작성으로 본다.
RESTATED_TOLERANCE = 0.01


def is_restated(own: float | None, later: float | None) -> bool:
    """그해 보고서 값과 다음 해 보고서의 같은 해 값이 `RESTATED_TOLERANCE` 넘게 다른가.

    Args:
        own: 그해 보고서 값.
        later: 다음 해 보고서의 전기 값.

    Returns:
        둘 다 있고 상대 차이가 허용치를 넘으면 True.
    """
    if own is None or later is None:
        return False
    return abs(own - later) > RESTATED_TOLERANCE * max(abs(own), abs(later))


def _following_comparative(by_year: dict[int, Financials], year: int) -> Financials | None:
    """다음 해 보고서의 전기 열(같은 해). 어느 쪽이든 단위 오류 의심이면 견주지 않는다.

    Args:
        by_year: 사업연도 → 그해 재무.
        year: 볼 사업연도.

    Returns:
        다음 해 보고서의 전기 재무, 견줄 수 없으면 None.
    """
    own, following = by_year.get(year), by_year.get(year + 1)
    if own is None or following is None:
        return None
    if own.unit_suspect or following.unit_suspect or own.unit_check or following.unit_check:
        return None
    if own.currency != following.currency:
        return None
    return following.comparative


def _amount_points(
    field: str, by_year: dict[int, Financials], span: range, currency: str
) -> tuple[TrendPoint, ...]:
    """금액 계정 하나의 해마다 칸 — 없는 해는 이유와 함께(0 으로 채우지 않는다), 재작성이면 다음 해 보고서 값.

    Args:
        field: `Financials` 의 금액 필드 이름.
        by_year: 사업연도 → 그해 재무.
        span: 그릴 사업연도들.
        currency: 최신 연도의 통화(다른 통화인 해는 축에서 뺀다).

    Returns:
        해마다 한 칸.
    """
    points = []
    for year in span:
        fin = by_year.get(year)
        value = getattr(fin, field) if fin is not None else None
        if fin is None:
            points.append(_gap_point(year, Gap.NO_YEAR))
        elif fin.unit_suspect:
            points.append(_gap_point(year, Gap.UNIT_SUSPECT))
        elif value is None:
            points.append(_gap_point(year, Gap.NO_ACCOUNT))
        elif fin.unit_check or fin.currency != currency:
            # 값은 있지만 다른 해와 같은 축에 둘 수 없다 — 표에는 그해 보고서 그대로(그해 통화로) 적는다.
            gap = Gap.UNIT_CHECK if fin.unit_check else Gap.OTHER_CURRENCY
            text = f"{format_money(value, fin.currency)} ({gap.mark} {gap.label})"
            points.append(TrendPoint(year=year, value=None, text=text, gap=gap))
        else:
            later_fin = _following_comparative(by_year, year)
            later = getattr(later_fin, field) if later_fin is not None else None
            restated = later if is_restated(value, later) else None
            text = format_money(value, currency)
            later_text = format_money(restated, currency) if restated is not None else ""
            if later_text == text:  # 1~5% 차이는 축약하면 같은 글자다 — 원 단위로 적는다
                later_text = format_money(restated, currency, compact=False)
            points.append(TrendPoint(year, value, text, restated=restated, restated_text=later_text))
    return tuple(points)


def trend_series(data: Checkup, years: int = 5) -> list[TrendSeries]:
    """최근 `years` 개 사업연도(최신 연도 포함)의 금액·비율 추이.

    캐시에 없는 해도 칸으로 남긴다 — 5칸 중 2칸만 차 있으면 그렇게 보여야 한다.
    비율 지표가 이 업종에 ⊘ 이면(최신 연도 기준) 그 추이는 통째로 뺀다.

    Args:
        data: 회사 진단 결과 (`history` 가 비어 있지 않아야 한다).
        years: 그릴 사업연도 수.

    Returns:
        금액 계정(`AMOUNT_SERIES`) 다음 비율 지표(`RATIO_SERIES`) 순서의 추이들.
    """
    latest = data.history[-1]
    currency = latest.currency
    by_year: dict[int, Financials] = {f.bsns_year: f for f in data.history}
    span = range(latest.bsns_year - years + 1, latest.bsns_year + 1)
    sector = data.result.sector

    series: list[TrendSeries] = [
        TrendSeries(field, label, MONEY, currency, _amount_points(field, by_year, span, currency))
        for field, label in AMOUNT_SERIES
    ]

    yearly = {year: checkup(fin, by_year.get(year - 1), sector=sector) for year, fin in by_year.items()}
    #: 다음 해 보고서의 전기 열로 잰 결과. 해마다 한 번만 잰다 — 지표마다 재면 같은 계산이 지표 수만큼 돈다.
    restated_results: dict[int, CheckupResult] = {}
    for key in RATIO_SERIES:
        current = data.result.by_key(key)
        if current is None or current.signal is Signal.NOT_APPLICABLE:
            continue
        points = []
        for year in span:
            result = yearly.get(year)
            metric = result.by_key(key) if result is not None else None
            if result is None:
                points.append(_gap_point(year, Gap.NO_YEAR))
            elif by_year[year].unit_suspect:
                points.append(_gap_point(year, Gap.UNIT_SUSPECT))
            elif metric is None or metric.signal is Signal.NOT_APPLICABLE:
                points.append(_gap_point(year, Gap.NOT_APPLICABLE))
            elif metric.value is None:
                points.append(_gap_point(year, Gap.NO_ACCOUNT))
            else:
                later_fin = _following_comparative(by_year, year)
                later = None
                if later_fin is not None:
                    if year not in restated_results:
                        restated_results[year] = checkup(later_fin, sector=sector)
                    later = restated_results[year].by_key(key)
                later_value = later.value if later is not None else None
                restated = later_value if is_restated(metric.value, later_value) else None
                points.append(TrendPoint(
                    year, metric.value, format_metric(metric, currency), restated=restated,
                    restated_text=format_metric(later, currency) if restated is not None else "",
                ))
        series.append(
            TrendSeries(key, current.label, current.unit, currency, tuple(points), band=current.band)
        )
    return series


# ── 눈금 ──────────────────────────────────────────────────────────


def nice_ticks(lo: float, hi: float, count: int = 3) -> list[float]:
    """0 을 지나는 깔끔한 눈금(1·2·2.5·5 × 10ⁿ 간격). 막대는 0 에서 자라므로 0 은 늘 포함.

    Args:
        lo: 그릴 값의 최솟값.
        hi: 그릴 값의 최댓값.
        count: 바라는 칸 수.

    Returns:
        오름차순 눈금 값.
    """
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    if hi == lo:
        hi = lo + 1.0
    raw = (hi - lo) / max(count, 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    start = math.floor(lo / step) * step
    ticks: list[float] = []
    value = start
    while value < hi + step * 0.999:
        ticks.append(round(value, 10))
        value += step
    return ticks


_SHORT_KRW = {"조원": "조", "억원": "억", "만원": "만"}
_SHORT_FOREIGN = {"십억": "B", "백만": "M", "천": "K"}


def _tick_text(value: float, unit: str, divisor: float, scale_label: str) -> str:
    """눈금·값 글자 — 금액은 축 단위로 나눠 짧은 단위(조·억·B·M …)를 붙인다.

    Args:
        value: 값.
        unit: `MONEY` 또는 지표 단위.
        divisor: 금액 축 단위의 크기 (`chart_scale`).
        scale_label: 금액 축 단위 이름 (`chart_scale`).

    Returns:
        눈금 글자.
    """
    if unit == MONEY:
        scaled = value / divisor
        digits = 0 if abs(scaled) >= 10 or scaled == int(scaled) else 1
        short = _SHORT_KRW.get(scale_label) or _SHORT_FOREIGN.get(scale_label.partition(" ")[0], "")
        return f"{scaled:,.{digits}f}{short}"
    digits = 0 if abs(value) >= 10 or value == int(value) else 1
    return f"{value:,.{digits}f}{unit}"


def scale_note(series: TrendSeries) -> str:
    """패널 캡션에 붙일 단위 설명.

    Args:
        series: 추이 하나.

    Returns:
        '단위 …' 한 마디.
    """
    if series.unit == MONEY:
        _, label = chart_scale([p.value for p in series.points], series.currency)
        return f"단위 {label}"
    return f"단위 {series.unit}"


# ── 추이 SVG ──────────────────────────────────────────────────────

#: viewBox 크기. 폭 100% 로 늘어나므로 360px 화면에서는 약 0.9배, 넓은 화면 2단에서는 약 1.1배.
TREND_W, TREND_H = 320, 128
_LEFT, _RIGHT, _TOP, _BOTTOM = 46, 6, 20, 24
_BAR_MAX = 24
_RADIUS = 4


def _bar_path(x: float, width: float, y_zero: float, y_end: float) -> str:
    """0 에서 자라는 막대. 데이터 끝만 4px 둥글게, 기준선 쪽은 각지게.

    Args:
        x: 막대 왼쪽 x.
        width: 막대 폭.
        y_zero: 0 기준선 y.
        y_end: 값 끝 y.

    Returns:
        SVG path `d` 값.
    """
    height = abs(y_end - y_zero)
    r = min(_RADIUS, height, width / 2)
    left, right = x, x + width
    if y_end <= y_zero:  # 양수 — 위로
        return (
            f"M{left:.1f},{y_zero:.1f}V{y_end + r:.1f}"
            f"Q{left:.1f},{y_end:.1f} {left + r:.1f},{y_end:.1f}"
            f"H{right - r:.1f}Q{right:.1f},{y_end:.1f} {right:.1f},{y_end + r:.1f}"
            f"V{y_zero:.1f}Z"
        )
    return (  # 음수 — 아래로
        f"M{left:.1f},{y_zero:.1f}V{y_end - r:.1f}"
        f"Q{left:.1f},{y_end:.1f} {left + r:.1f},{y_end:.1f}"
        f"H{right - r:.1f}Q{right:.1f},{y_end:.1f} {right:.1f},{y_end - r:.1f}"
        f"V{y_zero:.1f}Z"
    )


def _desc(series: TrendSeries) -> str:
    """화면 읽기 프로그램용 설명 — 연도마다 표시 글자.

    Args:
        series: 추이 하나.

    Returns:
        '2024년 … · 2025년 …' 꼴.
    """
    return " · ".join(f"{p.year}년 {p.text}" for p in series.points)


def trend_band_edges(series: TrendSeries) -> tuple[list[float], list[float]]:
    """추이 그림에 점선으로 그을 경계값과, 값에서 너무 멀어 긋지 않는 경계값.

    값 범위에서 폭의 `_NEAR` 배 안쪽 경계값만 긋는다 — 0.1~0.3배 막대 옆에 300% 선을 넣으면
    막대가 한 줄로 짜부라진다(분포 띠와 같은 규칙).

    Args:
        series: 추이 하나.

    Returns:
        (그을 경계값, 긋지 않는 경계값), 각각 오름차순. 경계값이 없거나 값이 없으면 둘 다 빈 목록.
    """
    values = [p.value for p in series.present if p.value is not None]
    if series.band is None or series.unit == MONEY or not values:
        return [], []
    edges = _band_edges(series.band)
    lo, hi = min(values), max(values)
    drawn = [e for e in edges if _near(e, lo, hi)]
    return drawn, [e for e in edges if e not in drawn]


def band_note(series: TrendSeries) -> str:
    """추이 패널 캡션에 붙일 경계값 설명 — 그림의 점선이 무엇인지, 긋지 않은 경계값은 무엇인지.

    Args:
        series: 추이 하나.

    Returns:
        "점선: 경계값 0%·7%" 같은 글자, 경계값이 없으면 빈 문자열.
    """
    drawn, far = trend_band_edges(series)

    def text(edges: list[float]) -> str:
        """경계값들을 '·' 로 잇는다.

        Args:
            edges: 경계값들.

        Returns:
            이은 글자.
        """
        return "·".join(_value_text(e, series.unit, series.currency) for e in edges)

    parts = []
    if drawn:
        parts.append(f"점선: 경계값 {text(drawn)}")
    if far:
        parts.append(f"그림 범위 밖 경계값 {text(far)}")
    return " · ".join(parts)


def trend_svg(series: TrendSeries, chart_id: str) -> Markup:
    """연도별 막대 한 칸 그림(작은 배수 한 장). 값이 없는 해는 ⚫/⊘ 칸. 비율 지표는 경계값을 점선으로.

    Args:
        series: 추이 하나.
        chart_id: 페이지 안에서 겹치지 않는 그림 id (`aria-labelledby` 에 쓴다).

    Returns:
        SVG 마크업.
    """
    cid = _esc(chart_id)
    values = [p.value for p in series.present if p.value is not None]
    divisor, scale_label = chart_scale(values, series.currency) if series.unit == MONEY else (1.0, "")
    edges, _far = trend_band_edges(series)
    ticks = nice_ticks(min([*values, *edges], default=0.0), max([*values, *edges], default=0.0))
    lo, hi = ticks[0], ticks[-1]

    plot_top, plot_bottom = _TOP, TREND_H - _BOTTOM
    # 음수가 있으면 맨 아래 막대 끝 밑에 값 글자가 들어갈 자리를 남긴다.
    floor = plot_bottom - (14 if lo < 0 else 0)

    def y(value: float) -> float:
        """값 → 그림 y.

        Args:
            value: 값.

        Returns:
            viewBox 안 y.
        """
        return floor - (value - lo) / (hi - lo) * (floor - plot_top)

    slot = (TREND_W - _LEFT - _RIGHT) / len(series.points)
    bar = min(_BAR_MAX, slot * 0.55)
    y_zero = y(0.0)
    latest = series.points[-1]

    parts = [
        f'<svg class="fc-ch fc-ch-trend" viewBox="0 0 {TREND_W} {TREND_H}" role="img" '
        f'aria-labelledby="{cid}-t {cid}-d" xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{cid}-t">{_esc(series.label)} {len(series.points)}개년 추이</title>',
        f'<desc id="{cid}-d">{_esc(_desc(series))}</desc>',
    ]
    for tick in ticks:
        ty = y(tick)
        cls = "fc-ch-zero" if tick == 0 else "fc-ch-grid"
        parts.append(
            f'<line class="{cls}" x1="{_LEFT}" x2="{TREND_W - _RIGHT}" y1="{ty:.1f}" y2="{ty:.1f}"/>'
        )
        parts.append(
            f'<text class="fc-ch-tick" x="{_LEFT - 6}" y="{ty + 4:.1f}" text-anchor="end">'
            f"{_esc(_tick_text(tick, series.unit, divisor, scale_label))}</text>"
        )
    # 경계값 점선 — 막대 뒤에. 신호가 왜 바뀌었는지 그림에서 보이게(이 선을 넘나들면 색이 바뀐다).
    for edge in edges:
        ey = y(edge)
        parts.append(
            f'<line class="fc-ch-band-line" x1="{_LEFT}" x2="{TREND_W - _RIGHT}" y1="{ey:.1f}" y2="{ey:.1f}">'
            f"<title>경계값 {_esc(_value_text(edge, series.unit, series.currency))}</title></line>"
        )

    for i, point in enumerate(series.points):
        cx = _LEFT + slot * (i + 0.5)
        is_latest = point is latest
        parts.append(f'<g class="fc-ch-year{" fc-ch-latest" if is_latest else ""}">')
        tooltip = f"{point.year}년 {series.label}: {point.text}"
        if point.restated is not None:
            tooltip += f" · {point.restated_line}"
        parts.append(f"<title>{_esc(tooltip)}</title>")
        if point.gap is not None or point.value is None:
            gap = point.gap or Gap.NO_ACCOUNT
            gx = cx - slot / 2 + 3
            mid = (plot_top + plot_bottom) / 2
            parts.append(
                f'<rect class="fc-ch-gap" x="{gx:.1f}" y="{plot_top}" width="{slot - 6:.1f}" '
                f'height="{plot_bottom - plot_top}" rx="4"/>'
            )
            parts.append(
                f'<text class="fc-ch-gap-mark" x="{cx:.1f}" y="{mid - 6:.1f}" text-anchor="middle">'
                f"{gap.mark}</text>"
            )
            for line, text in enumerate(gap.label.split(" ")):
                parts.append(
                    f'<text class="fc-ch-gap-text" x="{cx:.1f}" y="{mid + 10 + line * 12:.1f}" '
                    f'text-anchor="middle">{_esc(text)}</text>'
                )
        else:
            y_end = y(point.value)
            parts.append(f'<path class="fc-ch-bar" d="{_bar_path(cx - bar / 2, bar, y_zero, y_end)}"/>')
            if point.restated is not None:
                # 막대는 그해 보고서 값 그대로. 그림 맨 위 줄에 작게 표시만 한다(최신 연도는 다음 해가 없다).
                parts.append(
                    f'<text class="fc-ch-gap-text fc-ch-restated" x="{cx:.1f}" y="{plot_top - 8}" '
                    'text-anchor="middle">재작성</text>'
                )
            if is_latest:
                label_y = y_end - 5 if point.value >= 0 else y_end + 12
                # 비율은 카드·요약표와 같은 모양(4.44%) — 금액은 축 단위로 줄인 수(캡션이 단위를 말한다).
                latest_text = (
                    _tick_text(point.value, series.unit, divisor, scale_label)
                    if series.unit == MONEY
                    else format_value(point.value, series.unit)
                )
                parts.append(
                    f'<text class="fc-ch-value" x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle">'
                    f"{_esc(latest_text)}</text>"
                )
        parts.append(
            f'<text class="fc-ch-x" x="{cx:.1f}" y="{TREND_H - 6}" text-anchor="middle">'
            f"{_esc(point.year)}</text>"
        )
        parts.append("</g>")
    parts.append("</svg>")
    return Markup("".join(parts))


@dataclass(frozen=True)
class TrendPanel:
    """'5개년 추이' 패널 하나 — 추이, 그림, 단위 설명."""

    series: TrendSeries
    svg: Markup
    scale_note: str
    #: 그림의 경계값 점선 설명 (`band_note`). 경계값이 없으면 빈 문자열.
    band_note: str = ""


def trend_panels(data: Checkup, years: int = 5) -> list[TrendPanel]:
    """회사 페이지 '5개년 추이' 섹션이 쓰는 패널 목록.

    Args:
        data: 회사 진단 결과.
        years: 그릴 사업연도 수.

    Returns:
        `trend_series` 순서의 패널들.
    """
    code = data.corp.stock_code or data.corp.corp_code
    return [
        TrendPanel(s, trend_svg(s, f"trend-{code}-{s.key}"), scale_note(s), band_note(s))
        for s in trend_series(data, years)
    ]


def years_of(panels: Sequence[TrendPanel]) -> list[int]:
    """표 머리에 쓸 연도. 모든 패널이 같은 연도 칸을 쓴다.

    Args:
        panels: 추이 패널들.

    Returns:
        첫 패널의 연도들. 패널이 없으면 빈 목록.
    """
    return [p.year for p in panels[0].series.points] if panels else []


# ── 금액 5년 띠 (회사 페이지 오른쪽 기둥) ─────────────────────────

#: 금액 띠에 싣는 계정 — 손익 셋과 재무상태 둘. 영업활동현금흐름은 지표 타일(5년 선)이 싣는다.
AMOUNT_STRIP: tuple[tuple[str, str], ...] = (
    ("revenue", "매출액"),
    ("operating_income", "영업이익"),
    ("net_income", "당기순이익"),
    ("total_assets", "자산총계"),
    ("total_liabilities", "부채총계"),
)
_AMT_W, _AMT_H, _AMT_BAR, _AMT_STEP = 150, 34, 20, 29


@dataclass(frozen=True)
class AmountRow:
    """금액 띠 한 줄 — 계정 이름, 최근 연도 글자, 5년 막대."""

    key: str
    label: str
    #: 최근 연도 값 글자. 값이 없으면 그 이유("데이터 없음") — 0 으로 적지 않는다.
    latest_text: str
    latest_missing: bool
    svg: Markup


def _amount_svg(label: str, points: Sequence[TrendPoint]) -> Markup:
    """막대 다섯 개 — 높이는 이 줄의 최댓값(절댓값) 기준, 값이 없는 해는 점선 빈 칸.

    Args:
        label: 계정 이름(그림 이름).
        points: 해마다 한 칸(오래된 해부터).

    Returns:
        SVG.
    """
    values = [p.value for p in points if p.value is not None]
    top = max((abs(v) for v in values), default=1.0) or 1.0
    base = _AMT_H - 3.0 if all(v >= 0 for v in values) else _AMT_H / 2
    desc = ", ".join(f"{p.year}년 {p.text}" for p in points)
    parts = [
        f'<svg class="fc-amt-svg" viewBox="0 0 {_AMT_W} {_AMT_H}" width="{_AMT_W}" height="{_AMT_H}" '
        f'role="img" aria-label="{_esc(label)} {len(points)}년: {_esc(desc)}">',
        f'<line class="fc-amt-base" x1="0" x2="{_AMT_W}" y1="{base:.1f}" y2="{base:.1f}"/>',
    ]
    for i, point in enumerate(points):
        x = 4 + i * _AMT_STEP
        if point.value is None:
            parts.append(
                f'<rect class="fc-amt-gap" x="{x}" y="{base - 10:.1f}" width="{_AMT_BAR}" height="10" rx="2">'
                f"<title>{_esc(point.year)}년 {_esc(point.text)}</title></rect>"
            )
            continue
        h = max(abs(point.value) / top * (base - 3), 1.0)
        y = base - h if point.value >= 0 else base
        cls = "fc-amt-bar is-latest" if i == len(points) - 1 else "fc-amt-bar"
        parts.append(
            f'<rect class="{cls}" x="{x}" y="{y:.1f}" width="{_AMT_BAR}" height="{h:.1f}" rx="1.5"/>'
        )
    parts.append("</svg>")
    return Markup("".join(parts))


def amount_strip(data: Checkup, years: int = 5) -> list[AmountRow]:
    """재무제표 금액 5년 — 매출·영업이익·순이익·자산·부채. 값이 없는 해는 0 이 아니라 빈 칸.

    Args:
        data: 회사 진단 결과 (`history` 가 비어 있지 않아야 한다).
        years: 막대 수.

    Returns:
        `AMOUNT_STRIP` 순서의 줄.
    """
    latest = data.history[-1]
    by_year: dict[int, Financials] = {f.bsns_year: f for f in data.history}
    span = range(latest.bsns_year - years + 1, latest.bsns_year + 1)
    rows = []
    for field, label in AMOUNT_STRIP:
        points = _amount_points(field, by_year, span, latest.currency)
        last = points[-1]
        missing = last.value is None and last.gap is not None and last.gap.mark == "⚫"
        text = last.gap.label if missing and last.gap is not None else last.text
        rows.append(AmountRow(field, label, text, missing, _amount_svg(label, points)))
    return rows


# ── 동종업계 분포 위 이 회사의 위치 ──────────────────────────────

#: viewBox 크기. 지표 카드 안에 들어가므로 낮고 넓게.
STRIP_W, STRIP_H = 320, 76
_STRIP_X0, _STRIP_X1 = 10, 310
_DIST_Y = 24  # 상자·수염·표식의 가운데 줄
_BAND_Y = 42  # 경계값 띠
#: 띠 아래 구간 이름(정상·주의·위험) 줄. 색만으로 구간을 가르지 않게 글자로도 적는다.
#: 경계값 숫자는 그 아래 줄.
_BAND_LABEL_Y = 58
#: 구간 이름을 적을 최소 폭(px). 더 좁으면 뺀다 — 그 구간은 경계값 숫자와 카드의 경계값 문장이 말해 준다.
BAND_LABEL_MIN_WIDTH = 30
_LABEL_GAP = 36  # 경계값 선 사이가 이보다 가까우면 두 선의 이름표를 하나("1배·3배")로 합친다.
#: 분포(10~90%)에서 폭의 이만큼 넘게 떨어진 값은 범위에 넣지 않는다 — 이 회사 값은 끝에 화살표로,
#: 경계값은 끝에 "경계 200% →" 로. 억지로 넣으면 분포가 한 점으로 짜부라진다.
_NEAR = 0.6
_TICK_ROW = STRIP_H - 2
_TICK_ROW_2 = STRIP_H + 11  # 이름표가 겹치면 쓰는 아랫줄. 그때만 viewBox 를 늘린다.
_STRIP_VIEWBOX = f"0 0 {STRIP_W} {STRIP_H}"


def _label_width(text: str, size: float = 11) -> float:
    """11px 산세리프 글자 폭 어림 — 이름표끼리 겹치는지만 본다.

    Args:
        text: 이름표 글자.
        size: 글자 크기(px).

    Returns:
        어림 폭(px).
    """
    return sum(size * (0.95 if ord(ch) >= 0x1100 else 0.6) for ch in text)


def _value_text(value: float, unit: str, currency: str) -> str:
    """경계값 이름표 글자 — 금액은 축약, 비율은 소수 한 자리까지 (경계값은 7%·0.5배 같은 짧은 수다).

    회사 값·분위수는 본문과 같은 모양(`format.format_value`)으로 쓴다 — 여기는 경계값만.

    Args:
        value: 값.
        unit: `MONEY` 또는 지표 단위.
        currency: 금액 통화.

    Returns:
        값 글자.
    """
    if unit == MONEY:
        return format_money(value, currency)
    if value == int(value) or abs(value) >= 100:
        return f"{value:,.0f}{unit}"
    return f"{value:,.1f}{unit}"


def _band_segments(band: Band, lo: float, hi: float) -> list[tuple[float, float, Signal]]:
    """경계값이 나누는 구간을 [lo, hi] 안으로 자른 것. 폭이 0 인 구간(good == warn)은 뺀다.

    Args:
        band: 경계값.
        lo: 그린 범위의 왼쪽 끝 값.
        hi: 그린 범위의 오른쪽 끝 값.

    Returns:
        (시작 값, 끝 값, 신호) 구간들, 작은 값부터.
    """
    if band.higher_is_better:
        raw = [
            (-math.inf, band.warn, Signal.RED),
            (band.warn, band.good, Signal.YELLOW),
            (band.good, math.inf, Signal.GREEN),
        ]
    else:
        raw = [
            (-math.inf, band.good, Signal.GREEN),
            (band.good, band.warn, Signal.YELLOW),
            (band.warn, math.inf, Signal.RED),
        ]
    out = []
    for a, b, signal in raw:
        a, b = max(a, lo), min(b, hi)
        if b > a:
            out.append((a, b, signal))
    return out


def _edge_labels(
    edges: list[float],
    lo: float,
    hi: float,
    x: Callable[[float], float],
    unit: str,
    currency: str,
    *,
    width: float = STRIP_W,
    rows: tuple[int, int] = (_TICK_ROW, _TICK_ROW_2),
) -> list[tuple[str, str, float, str, int]]:
    """경계값 이름표 (class, 글자, x, text-anchor, y). 경계값은 하나도 빼지 않는다.

    - 그린 범위 안: 선 아래 숫자. 두 선이 `_LABEL_GAP` 보다 가까우면 "1배·3배" 한 이름표로.
    - 범위 밖: 그쪽 끝에 "← 경계 0%" / "경계 100%·200% →".
    - 이름표끼리 겹치면 뒤의 것을 아랫줄로.

    Args:
        edges: 경계값들 (오름차순).
        lo: 그린 범위의 왼쪽 끝 값.
        hi: 그린 범위의 오른쪽 끝 값.
        x: 값 → 그림 x.
        unit: `MONEY` 또는 지표 단위.
        currency: 금액 통화.
        width: 그림 폭(오른쪽 끝 이름표 자리). 기본은 분포 띠 폭.
        rows: (윗줄 y, 겹칠 때 쓰는 아랫줄 y).

    Returns:
        (class, 글자, x, text-anchor, y) 이름표들.
    """
    row, row_2 = rows

    def text(values: list[float]) -> str:
        """경계값 여럿을 '·' 로 이은 글자.

        Args:
            values: 경계값들.

        Returns:
            이름표 글자.
        """
        return "·".join(_value_text(v, unit, currency) for v in values)

    inside = [e for e in edges if lo < e < hi]
    groups: list[list[float]] = []
    for edge in inside:
        if groups and x(edge) - x(groups[-1][-1]) < _LABEL_GAP:
            groups[-1].append(edge)
        else:
            groups.append([edge])
    labels: list[tuple[str, str, float, str, int]] = []
    left = [e for e in edges if e <= lo]
    if left:
        labels.append(("fc-ch-off", f"← 경계 {text(left)}", 0.0, "start", row))
    for group in groups:
        label = text(group)
        half = _label_width(label) / 2
        centre = sum(x(e) for e in group) / len(group)
        labels.append(("fc-ch-tick", label, min(max(centre, half), width - half), "middle", row))
    right = [e for e in edges if e >= hi]
    if right:
        labels.append(("fc-ch-off", f"경계 {text(right)} →", float(width), "end", row))

    def span(label: tuple[str, str, float, str, int]) -> tuple[float, float]:
        """이름표가 차지하는 가로 범위 (text-anchor 를 따른다).

        Args:
            label: 이름표.

        Returns:
            (왼쪽 x, 오른쪽 x).
        """
        _, t, lx, anchor, _ = label
        w = _label_width(t)
        return {"start": (lx, lx + w), "end": (lx - w, lx)}.get(anchor, (lx - w / 2, lx + w / 2))

    placed: list[tuple[str, str, float, str, int]] = []
    for label in labels:
        a, b = span(label)
        clash = any(p[4] == row and span(p)[0] < b + 4 and a - 4 < span(p)[1] for p in placed)
        placed.append((*label[:4], row_2) if clash else label)
    return placed


def _near(v: float, lo: float, hi: float) -> bool:
    """v 가 [lo, hi] 에서 폭의 `_NEAR` 배 안쪽에 있는가.

    Args:
        v: 볼 값.
        lo: 범위 왼쪽 끝.
        hi: 범위 오른쪽 끝.

    Returns:
        가까우면 True.
    """
    span = hi - lo or max(abs(hi), 1.0)
    return lo - span * _NEAR <= v <= hi + span * _NEAR


def _strip_scale(lo: float, hi: float) -> tuple[float, float, Callable[[float], float]]:
    """그릴 범위에 양쪽 6% 여백을 붙이고, 값 → 그림 x 함수를 만든다.

    Args:
        lo: 범위 왼쪽 끝 값.
        hi: 범위 오른쪽 끝 값.

    Returns:
        (여백을 붙인 왼쪽 끝, 오른쪽 끝, 값 → viewBox 안 x). 범위 밖 값은 끝에 붙인다.
    """
    pad = (hi - lo or 1.0) * 0.06
    lo, hi = lo - pad, hi + pad

    def x(v: float) -> float:
        """값 → 그림 x (범위 밖은 끝에 붙인다).

        Args:
            v: 값.

        Returns:
            viewBox 안 x.
        """
        v = min(max(v, lo), hi)
        return _STRIP_X0 + (v - lo) / (hi - lo) * (_STRIP_X1 - _STRIP_X0)

    return lo, hi, x


def _band_edges(band: Band | None) -> list[float]:
    """경계값 선의 값들 (오름차순, good == warn 이면 하나).

    Args:
        band: 경계값. 없으면(⚪ 측정값 지표) 빈 목록.

    Returns:
        경계값들.
    """
    return sorted({band.warn, band.good}) if band else []


def _strip_open(cid: str, title: str, desc: str) -> list[str]:
    """분포 띠 SVG 의 여는 태그와 제목·설명. 첫 조각의 viewBox 는 `_draw_bands` 가 늘릴 수 있다.

    Args:
        cid: 이스케이프한 그림 id.
        title: 그림 제목 (이스케이프 전).
        desc: 그림 설명 (이스케이프 전).

    Returns:
        SVG 조각 셋.
    """
    return [
        f'<svg class="fc-ch fc-ch-peer" viewBox="{_STRIP_VIEWBOX}" role="img" '
        f'aria-labelledby="{cid}-t {cid}-d" xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{cid}-t">{_esc(title)}</title>',
        f'<desc id="{cid}-d">{_esc(desc)}</desc>',
    ]


def _draw_bands(
    parts: list[str],
    band: Band,
    lo: float,
    hi: float,
    x: Callable[[float], float],
    unit: str,
    currency: str,
) -> None:
    """경계값 띠·선·이름표를 `parts` 에 붙인다. 이름표가 아랫줄로 내려가면 `parts[0]` 의 viewBox 를 늘린다.

    Args:
        parts: `_strip_open` 으로 시작한 SVG 조각들.
        band: 경계값.
        lo: 그린 범위의 왼쪽 끝 값.
        hi: 그린 범위의 오른쪽 끝 값.
        x: 값 → 그림 x.
        unit: `MONEY` 또는 지표 단위.
        currency: 금액 통화.
    """
    edges = _band_edges(band)
    parts.append('<g class="fc-ch-bands">')
    segments = _band_segments(band, lo, hi)
    for i, (a, b, signal) in enumerate(segments):
        x0 = x(a) + (1 if i else 0)
        x1 = x(b) - (1 if i < len(segments) - 1 else 0)
        parts.append(
            f'<rect class="fc-ch-band sig-{signal.value}" x="{x0:.1f}" y="{_BAND_Y}" '
            f'width="{max(x1 - x0, 0):.1f}" height="4" rx="2">'
            f"<title>{_esc(signal.emoji)} {_esc(signal.label)} 구간</title></rect>"
        )
        if x1 - x0 >= BAND_LABEL_MIN_WIDTH:
            parts.append(
                f'<text class="fc-ch-band-label" x="{(x0 + x1) / 2:.1f}" y="{_BAND_LABEL_Y}" '
                f'text-anchor="middle">{_esc(signal.label)}</text>'
            )
    labels = _edge_labels(edges, lo, hi, x, unit, currency)
    for edge in edges:
        if lo < edge < hi:
            parts.append(
                f'<line class="fc-ch-edge" x1="{x(edge):.1f}" x2="{x(edge):.1f}" '
                f'y1="{_BAND_Y - 3}" y2="{_BAND_Y + 7}"/>'
            )
    for cls, text, lx, anchor, row in labels:
        parts.append(f'<text class="{cls}" x="{lx:.1f}" y="{row}" text-anchor="{anchor}">{_esc(text)}</text>')
    if any(row == _TICK_ROW_2 for *_, row in labels):
        parts[0] = parts[0].replace(_STRIP_VIEWBOX, f"0 0 {STRIP_W} {_TICK_ROW_2 + 2}")
    parts.append("</g>")


def _box_and_whisker(
    x: Callable[[float], float], p10: float, q1: float, median: float, q3: float, p90: float
) -> list[str]:
    """10~90% 수염, Q1~Q3 상자, 중앙값 선.

    Args:
        x: 값 → 그림 x.
        p10: 10% 값.
        q1: 25% 값.
        median: 중앙값.
        q3: 75% 값.
        p90: 90% 값.

    Returns:
        SVG 조각 셋.
    """
    return [
        f'<line class="fc-ch-whisker" x1="{x(p10):.1f}" x2="{x(p90):.1f}" y1="{_DIST_Y}" y2="{_DIST_Y}"/>',
        f'<rect class="fc-ch-box" x="{x(q1):.1f}" y="{_DIST_Y - 7}" '
        f'width="{max(x(q3) - x(q1), 1.5):.1f}" height="14" rx="3"/>',
        f'<line class="fc-ch-median" x1="{x(median):.1f}" x2="{x(median):.1f}" '
        f'y1="{_DIST_Y - 9}" y2="{_DIST_Y + 9}"/>',
    ]


# ── 임베드 배지 ───────────────────────────────────────────────────

#: 배지는 다른 사이트에 <img> 로 붙는 독립 SVG 파일이라 CSS 변수를 못 쓴다. 색을 박는다.
#: 신호색은 theme.SIGNAL_COLORS(밝은 모드)와 같다.
_BADGE_LEFT_BG = "#3b3b38"
_BADGE_RIGHT_BG = "#f7f7f5"
_BADGE_INK = "#1b1b19"
_BADGE_BORDER = "#d4d4cf"
#: 배지에 싣는 순서 (`SIGNAL_ORDER`). 정상·주의·위험은 늘, 나머지는 있을 때만(`_ALWAYS`).
BADGE_ORDER = SIGNAL_ORDER
_ALWAYS = {Signal.GREEN, Signal.YELLOW, Signal.RED}


def _badge_text_width(text: str) -> float:
    """11px 산세리프 글자 폭 어림. textLength 로 실제 렌더를 이 폭에 맞추므로 크게 어긋나지 않는다.

    Args:
        text: 배지 글자.

    Returns:
        어림 폭(px).
    """
    width = 0.0
    for ch in text:
        if ch.isdigit():
            width += 6.6
        elif ch == " ":
            width += 3.3
        elif ch in "·.-|":
            width += 3.6
        elif ord(ch) > 0x2E80:  # 한글·한자
            width += 11.0
        else:
            width += 6.4
    return width


def badge_counts(counts: dict[Signal, int]) -> list[tuple[Signal, int]]:
    """배지·카드에 싣는 (신호, 개수) — 정상·주의·위험은 늘, 나머지는 1개 이상일 때만.

    Args:
        counts: 신호별 지표 개수.

    Returns:
        `BADGE_ORDER` 순서의 (신호, 개수).
    """
    return [(s, counts.get(s, 0)) for s in BADGE_ORDER if s in _ALWAYS or counts.get(s, 0)]


def badge_label(counts: dict[Signal, int], year: int) -> str:
    """'fin-checkup | 🟢9 🟡4 🔴2 ⊘1 ⚫1 · 2024' — 배지가 말하는 전부. 점수가 아니라 개수다.

    Args:
        counts: 신호별 지표 개수.
        year: 사업연도.

    Returns:
        배지 한 줄.
    """
    chips = " ".join(f"{s.emoji}{n}" for s, n in badge_counts(counts))
    return f"fin-checkup | {chips} · {year}"


def _badge_dot(signal: Signal, cx: float, cy: float, colors: dict[Signal, str]) -> str:
    """배지의 신호 점 — ⊘ 는 사선 원, ⚪ 는 테두리 흰 원, 나머지는 색 원.

    Args:
        signal: 신호.
        cx: 중심 x.
        cy: 중심 y.
        colors: 신호 → 색.

    Returns:
        SVG 조각.
    """
    r = 4.5
    if signal is Signal.NOT_APPLICABLE:  # ⊘ — 빈 원 + 사선
        return (
            f'<circle cx="{cx:.1f}" cy="{cy}" r="{r - 0.6}" fill="none" stroke="{colors[signal]}" '
            f'stroke-width="1.2"/><path d="M{cx - 3:.1f},{cy + 3}L{cx + 3:.1f},{cy - 3}" '
            f'stroke="{colors[signal]}" stroke-width="1.2"/>'
        )
    if signal is Signal.NEUTRAL:  # ⚪ — 흰 원 + 테두리
        return (
            f'<circle cx="{cx:.1f}" cy="{cy}" r="{r - 0.5}" fill="#ffffff" '
            f'stroke="{colors[signal]}" stroke-width="1"/>'
        )
    return f'<circle cx="{cx:.1f}" cy="{cy}" r="{r}" fill="{colors[signal]}"/>'


def badge_svg(counts: dict[Signal, int], year: int, company: str = "") -> str:
    """블로그에 붙이는 배지 — 신호 개수와 사업연도. 종합 점수·등급·순위는 없다(REGULATORY.md).

    `<img>` 로 다른 사이트에 붙으므로 그 자체로 완결된 SVG 문서이고, 면책 문구와 출처를 `<desc>` 에 싣는다.

    Args:
        counts: 신호별 지표 개수.
        year: 사업연도.
        company: 회사 이름 (`<title>` 에 쓴다). 비면 배지 한 줄만.

    Returns:
        SVG 문서 (끝 줄바꿈 포함).
    """
    colors = {s: SIGNAL_COLORS[s] for s in BADGE_ORDER}
    height, pad, cy = 20, 7, 10
    left_text = "fin-checkup"
    left_w = _badge_text_width(left_text) + pad * 2

    pieces: list[str] = []
    x = left_w + pad
    for signal, n in badge_counts(counts):
        pieces.append(_badge_dot(signal, x + 4.5, cy, colors))
        x += 9 + 2
        # 정상·주의·위험 점은 모양이 같고 색만 다르다 — 색을 못 가르는 사람도 읽게 이름을 붙인다.
        # ⚪·⊘·⚫ 는 점 모양(흰 원·사선 원)과 이름 없는 숫자로 갈린다.
        text = f"{signal.label} {n}" if signal in _ALWAYS else str(n)
        tw = _badge_text_width(text)
        pieces.append(
            f'<text x="{x:.1f}" y="14" textLength="{tw:.1f}" lengthAdjust="spacingAndGlyphs">'
            f"{_esc(text)}</text>"
        )
        x += tw + 6
    tail = f"· DART {year}"
    tw = _badge_text_width(tail)
    pieces.append(
        f'<text x="{x:.1f}" y="14" textLength="{tw:.1f}" lengthAdjust="spacingAndGlyphs">{_esc(tail)}</text>'
    )
    width = x + tw + pad

    label = badge_label(counts, year)
    title = f"{company} {year} 재무 신호등 — {label}" if company else label
    desc = f"{year} 사업연도 신호 개수(점수 아님). 출처: 금융감독원 전자공시시스템(DART). {DISCLAIMER}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height}" '
        f'viewBox="0 0 {width:.1f} {height}" role="img" aria-label="{_esc(title)}">'
        f"<title>{_esc(title)}</title><desc>{_esc(desc)}</desc>"
        f'<rect width="{width:.1f}" height="{height}" rx="3" fill="{_BADGE_RIGHT_BG}" '
        f'stroke="{_BADGE_BORDER}"/>'
        f'<path d="M3,0H{left_w:.1f}V{height}H3a3,3 0 0 1-3-3V3a3,3 0 0 1 3-3z" fill="{_BADGE_LEFT_BG}"/>'
        f'<g font-family="Verdana,DejaVu Sans,Geneva,sans-serif" font-size="11">'
        f'<text x="{pad}" y="14" fill="#ffffff" textLength="{left_w - pad * 2:.1f}" '
        f'lengthAdjust="spacingAndGlyphs">{left_text}</text>'
        f'<g fill="{_BADGE_INK}">{"".join(pieces)}</g></g></svg>\n'
    )


def dist_strip_svg(
    *,
    label: str,
    count: int,
    p10: float | None,
    q1: float | None,
    median: float | None,
    q3: float | None,
    p90: float | None,
    unit: str,
    band: Band | None,
    chart_id: str,
    q1_text: str | None = None,
    median_text: str | None = None,
    q3_text: str | None = None,
) -> Markup | None:
    """업종·시장 분포 카드용 박스앤위스커 그림 — 10~90% 수염, Q1~Q3 상자, 중앙값 선, 경계값 띠.

    Args:
        label: 지표 이름.
        count: 분포에 든 회사 수.
        p10: 10% 값.
        q1: 25% 값.
        median: 중앙값.
        q3: 75% 값.
        p90: 90% 값.
        unit: `MONEY` 또는 지표 단위.
        band: 경계값. 없으면(⚪ 측정값 지표) 띠를 그리지 않는다.
        chart_id: 페이지 안에서 겹치지 않는 그림 id.
        q1_text: 25% 값 글자. None 이면 값으로 만든다.
        median_text: 중앙값 글자. None 이면 값으로 만든다.
        q3_text: 75% 값 글자. None 이면 값으로 만든다.

    Returns:
        SVG 마크업, 분위수가 하나라도 없으면 None.
    """
    if None in (p10, q1, median, q3, p90):
        return None
    assert p10 is not None and q1 is not None and median is not None and q3 is not None and p90 is not None
    lo, hi = p10, p90
    edges = _band_edges(band)

    kept = [e for e in edges if _near(e, lo, hi)]
    lo, hi, x = _strip_scale(min([lo, *kept]), max([hi, *kept]))

    cid = _esc(chart_id)
    title = f"{label} 분포 ({count:,}곳)"
    spread = (
        f"가운데 50% {format_value(q1, unit)} ~ {format_value(q3, unit)}"
        f" · 중앙값 {format_value(median, unit)}"
    )
    parts = _strip_open(cid, title, spread)
    if band is not None:
        _draw_bands(parts, band, lo, hi, x, unit, "KRW")

    parts.append(f'<g class="fc-ch-dist"><title>{_esc(spread)}</title>')
    parts += _box_and_whisker(x, p10, q1, median, q3, p90)
    med_x = x(median)
    med_txt = median_text or format_value(median, unit)
    q1_txt = q1_text or format_value(q1, unit)
    q3_txt = q3_text or format_value(q3, unit)
    med_anchor = "start" if med_x < 42 else "end" if med_x > STRIP_W - 42 else "middle"
    parts.append(
        f'<text class="fc-ch-value" x="{med_x:.1f}" y="{_DIST_Y - 12}" text-anchor="{med_anchor}">'
        f"{_esc(med_txt)}</text>"
    )
    if x(q1) <= med_x - 36:
        parts.append(
            f'<text class="fc-ch-q" x="{x(q1):.1f}" y="{_DIST_Y - 12}" text-anchor="end">'
            f"{_esc(q1_txt)}</text>"
        )
    if x(q3) >= med_x + 36:
        parts.append(
            f'<text class="fc-ch-q" x="{x(q3):.1f}" y="{_DIST_Y - 12}" text-anchor="start">'
            f"{_esc(q3_txt)}</text>"
        )
    parts.append("</g></svg>")
    return Markup("".join(parts))


@dataclass(frozen=True)
class HeatmapCell:
    """히트맵 한 칸 — 한 해 한 지표의 신호와 값 글자."""

    year: int
    signal_key: str
    signal_label: str
    value_text: str
    title: str


@dataclass(frozen=True)
class HeatmapRow:
    """히트맵 한 줄 — 지표 하나의 연도별 칸."""

    key: str
    label: str
    cells: tuple[HeatmapCell, ...]


@dataclass(frozen=True)
class SignalHeatmap:
    """연도 × 지표 신호 히트맵."""

    years: tuple[int, ...]
    rows: tuple[HeatmapRow, ...]


def signal_heatmap(data: Checkup, years: int = 5) -> SignalHeatmap | None:
    """5개년 × 17개 지표 신호 — 회사 페이지 요약표의 연도별 신호 칸(`view.MetricRow.history`)이 쓴다.

    Args:
        data: 회사 진단 결과.
        years: 칸으로 둘 사업연도 수 (최신 연도 포함).

    Returns:
        히트맵, 재무 이력이 없으면 None.
    """
    if not data.history:
        return None
    by_year = {f.bsns_year: f for f in data.history}
    latest = max(by_year)
    span = tuple(range(latest - years + 1, latest + 1))
    sector = data.result.sector
    currency = data.result.currency
    yearly = {
        y: (None if by_year[y].unit_suspect else checkup(by_year[y], by_year.get(y - 1), sector=sector))
        for y in span
        if y in by_year
    }
    rows: list[HeatmapRow] = []
    for spec in METRIC_DEFS:
        cells: list[HeatmapCell] = []
        for yr in span:
            res = yearly.get(yr)
            if yr not in by_year:
                sig = Signal.UNKNOWN
                val_txt = "미수집"
                tip = f"{yr}년 {spec.label}: {sig.label} (미수집)"
            elif res is None:
                sig = Signal.UNKNOWN
                val_txt = "의심"
                tip = f"{yr}년 {spec.label}: {sig.label} (단위 의심)"
            else:
                m = res.by_key(spec.key)
                if m is None:
                    sig = Signal.UNKNOWN
                    val_txt = NO_DATA_TEXT
                    tip = f"{yr}년 {spec.label}: {sig.label}"
                else:
                    sig = m.signal
                    val_txt = value_text(m, currency)
                    tip = f"{yr}년 {spec.label}: {sig.label} ({val_txt})"
            cells.append(HeatmapCell(yr, sig.value, sig.label, val_txt, tip))
        rows.append(HeatmapRow(spec.key, spec.label, tuple(cells)))
    return SignalHeatmap(span, tuple(rows))


#: 섹터 히트맵 칸을 비율로 칠하는 최소 표본(판정된 회사 수). 그보다 작으면 빗금 + "위험 수/판정 수".
SMALL_SAMPLE = 10
#: 줄 높이(px). 줄 이름이 링크라 휴대폰 탭 영역(24px 이상)이 되게 — 그림은 축소하지 않고 옆으로 민다.
SECTOR_HM_ROW_H = 26.0
OVERVIEW_ROW_H = 24.0


@dataclass(frozen=True)
class SectorHeatCell:
    """섹터 히트맵 한 칸 — 한 섹터 한 지표에서 판정된 회사 수와 그 가운데 위험(🔴) 회사 수."""

    label: str
    key: str
    #: 위험(🔴) 회사 수.
    red: int
    #: 판정된(🟢🟡🔴) 회사 수 — 비율의 분모. ⊘·⚫·⚪ 는 넣지 않는다.
    judged: int
    #: 판정된 회사가 없고 ⊘ 회사가 있는가 (금융업의 부채비율처럼).
    not_applicable: bool = False


@dataclass(frozen=True)
class SectorHeatRow:
    """섹터 히트맵 한 줄."""

    code: str
    name: str
    #: 섹터 회사 수 (이름 옆 괄호).
    total: int
    cells: tuple[SectorHeatCell, ...]


def signal_overview_svg(
    rows: Sequence[tuple[str, str, Sequence[tuple[str, str, int]]]],
    chart_id: str,
) -> Markup:
    """17개 지표 신호 구성 100% 누적 막대 — 섹터·시장 전체의 신호 분포를 한 축에서 비교.

    Args:
        rows: (지표 키, 지표 이름, [(신호 키, 신호 이름, 회사 수), …]) 목록.
        chart_id: 페이지 안에서 겹치지 않는 그림 id.

    Returns:
        SVG 마크업. 줄이 없으면 빈 마크업.
    """
    if not rows:
        return Markup("")
    label_w, bar_w, right_w, row_h = 168.0, 240.0, 124.0, OVERVIEW_ROW_H
    total_w = label_w + bar_w + right_w
    total_h = len(rows) * row_h + 6.0
    cid = _esc(chart_id)
    parts = [
        f'<svg class="fc-ch fc-ch-overview" viewBox="0 0 {total_w:.0f} {total_h:.0f}" '
        f'role="img" aria-labelledby="{cid}-t" xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{cid}-t">17개 지표 신호 구성 비율</title>',
    ]
    for ri, (key, label, shares) in enumerate(rows):
        ry = 3.0 + ri * row_h + (row_h - 21.0) / 2
        parts.append(
            f'<a class="fc-hm-link" href="#d-{_esc(key)}">'
            f'<rect class="fc-hm-hit" x="0" y="{3.0 + ri * row_h:.1f}" '
            f'width="{label_w - 4:.0f}" height="{row_h:.0f}"/>'
            f'<text class="fc-hm-label" x="0" y="{ry + 13:.1f}">{_esc(label)}</text></a>'
        )
        total = sum(cnt for _, _, cnt in shares)
        if total > 0:
            x = label_w
            active = [(k, lbl, cnt) for k, lbl, cnt in shares if cnt > 0]
            for i, (k, lbl, cnt) in enumerate(active):
                w = (cnt / total) * bar_w if i < len(active) - 1 else max(label_w + bar_w - x, 0.5)
                pct = round(cnt / total * 100)
                parts.append(
                    f'<rect class="fc-ch-meter-seg seg-{_esc(k)}" x="{x:.1f}" y="{ry + 3:.1f}" '
                    f'width="{max(w, 0.5):.1f}" height="12" rx="2">'
                    f"<title>{_esc(label)} · {_esc(lbl)} {pct}% ({cnt:,}곳)</title></rect>"
                )
                x += w
            green_cnt = sum(cnt for k, _, cnt in shares if k == "green")
            red_cnt = sum(cnt for k, _, cnt in shares if k == "red")
            g_pct = round(green_cnt / total * 100)
            r_pct = round(red_cnt / total * 100)
            parts.append(
                f'<text class="fc-ch-x" x="{label_w + bar_w + 8:.1f}" y="{ry + 13:.1f}">'
                f"정상 {g_pct}% · 위험 {r_pct}%</text>"
            )
    parts.append("</svg>")
    return Markup("".join(parts))


def sector_heatmap_svg(rows: Sequence[SectorHeatRow]) -> Markup:
    """섹터 × 지표 위험 비중 히트맵 — KSIC 코드순 고정, 색+수치 병행.

    색은 신호색이 아니라 한 가지 색의 농도 5단계(`--hm-0`~`--hm-4`, 밝기 단조) — 35% 칸이
    '🟡 주의' 로 읽히지 않게. 비율의 분모는 판정된 회사(🟢🟡🔴)뿐이다 — ⊘·⚫ 회사를 넣으면 비율이 낮아
    보인다. 판정된 회사가 `SMALL_SAMPLE` 곳 미만인 칸은 비율로 칠하지 않고 빗금 위에 "위험 수/판정 수" 를
    적는다(5곳 중 5곳이 "100%" 로 큰 섹터와 같은 무게로 보이지 않게).

    Args:
        rows: 섹터마다 한 줄. 모든 줄의 지표 순서가 같아야 한다 (첫 줄로 열 머리를 만든다).

    Returns:
        SVG 마크업. 줄이 없으면 빈 마크업.
    """
    if not rows:
        return Markup("")
    metrics = rows[0].cells
    label_w, col_w, gap, row_h, head_h = 180.0, 34.0, 2.0, SECTOR_HM_ROW_H, 96.0
    total_w = label_w + len(metrics) * (col_w + gap) + 28.0
    total_h = head_h + len(rows) * row_h + 6.0
    parts = [
        f'<svg class="fc-ch fc-ch-sector-hm" viewBox="0 0 {total_w:.0f} {total_h:.0f}" '
        f'role="img" aria-label="섹터별 지표 위험 구간 비중 히트맵" xmlns="http://www.w3.org/2000/svg">',
        "<title>섹터별 지표 위험(🔴) 비중 히트맵</title>",
        # 표본이 작은 칸의 빗금. 선 색은 CSS(.fc-hm-hatch-line) — 테마를 따른다.
        '<defs><pattern id="fc-hm-hatch" width="6" height="6" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)">'
        '<line class="fc-hm-hatch-line" x1="0" y1="0" x2="0" y2="6"/></pattern></defs>',
    ]
    for ci, cell in enumerate(metrics):
        cx = label_w + ci * (col_w + gap) + col_w / 2
        short = cell.label.split(" (")[0]
        parts.append(
            f'<text class="fc-hm-col" x="{cx:.1f}" y="{head_h - 6:.1f}" '
            f'transform="rotate(-45 {cx:.1f} {head_h - 6:.1f})" text-anchor="start">{_esc(short)}</text>'
        )
    for ri, row in enumerate(rows):
        ry = head_h + ri * row_h
        ty = ry + row_h / 2 + 4
        short_name = row.name[:14] + ("…" if len(row.name) > 14 else "")
        parts.append(
            f'<a class="fc-hm-link" href="{_esc(row.code)}/">'
            f'<rect class="fc-hm-hit" x="0" y="{ry:.1f}" width="{label_w - 4:.0f}" height="{row_h:.0f}"/>'
            f'<text class="fc-hm-label" x="0" y="{ty:.1f}">'
            f"{_esc(row.code)} {_esc(short_name)} ({row.total})</text></a>"
        )
        for ci, cell in enumerate(row.cells):
            cx = label_w + ci * (col_w + gap)
            hatch = ""
            if cell.judged == 0:
                if cell.not_applicable:
                    cls, txt = "fc-hm-na", "⊘"
                    tip = f"{row.name} · {cell.label}: 해당 없음(⊘)"
                else:
                    cls, txt = "fc-hm-none", "없음"
                    tip = f"{row.name} · {cell.label}: 판정된 회사 없음(데이터 없음)"
            elif cell.judged < SMALL_SAMPLE:
                cls, txt = "fc-hm-small", f"{cell.red}/{cell.judged}"
                tip = (
                    f"{row.name} · {cell.label}: 판정된 {cell.judged}곳 중 위험 {cell.red}곳 "
                    f"— {SMALL_SAMPLE}곳 미만이라 비율로 칠하지 않음"
                )
                hatch = (
                    f'<rect class="fc-hm-hatch" x="{cx:.1f}" y="{ry + 2:.1f}" width="{col_w:.0f}" '
                    f'height="{row_h - 4:.0f}" rx="3" fill="url(#fc-hm-hatch)"/>'
                )
            else:
                pct = cell.red / cell.judged * 100
                pct_i = round(pct)
                bucket = 0 if pct_i == 0 else 1 if pct_i < 20 else 2 if pct_i < 35 else 3 if pct_i < 50 else 4
                cls, txt = f"fc-hm-rate-{bucket}", f"{pct_i}%"
                tip = f"{row.name} · {cell.label}: 위험 {pct:.1f}% (판정된 {cell.judged}곳 중 {cell.red}곳)"
            parts.append(
                f'<g class="fc-hm-cell {cls}"><title>{_esc(tip)}</title>'
                f'<rect class="fc-hm-rect" x="{cx:.1f}" y="{ry + 2:.1f}" '
                f'width="{col_w:.0f}" height="{row_h - 4:.0f}" rx="3"/>{hatch}'
                f'<text class="fc-hm-glyph" x="{cx + col_w / 2:.1f}" y="{ty:.1f}" '
                f'text-anchor="middle">{txt}</text></g>'
            )
    parts.append("</svg>")
    return Markup("".join(parts))


# ── 신호 자 · 작년→올해 덤벨 · 5년 선 (viz 레인 R1) ─────────────────
#
# 한 지표의 "숫자 → 경계값 → 색" 을 한 축에 놓는다 (`viz/ui.md` S1·S2, `viz/ds.md` E1·E2·E6·E9).
# - 구간 = 옅은 신호색 띠, 이 회사 = 신호 모양(● ▲ ■ ▬), 업종 = 회색(점·가운데 50% 상자·중앙값).
# - ⚫ 는 점으로 그리지 않는다(0 자리에도, 어디에도).
# - ⊘ 는 분포·자·5년 선 어디에도 올리지 않는다 — 함수가 None.
# - 축은 지표마다(로그·대칭로그·선형). 업종 값 범위 밖은 지우지 않고 끝에 "N곳 밖" 으로 센다.
# - viewBox 폭 340 기준 — 390px 화면에서 글자가 11px 그대로다(`.fc-ru` 최대 폭 27.5rem).

#: 그림 폭(viewBox). 휴대폰 본문 폭에 맞춰 그리고 넓은 화면에서는 키우기만 한다.
RULER_W = 340
_RU_X0, _RU_X1 = 14.0, RULER_W - 14.0
#: 업종 점을 하나씩(점 하나 = 1곳) 찍되 가운데 50% 상자·위치 문구는 쓰지 않는 표본 상한(미만). DS E1:
#: n 5~9 에서는 "가운데 50% 위/안/아래" 판정이 부트스트랩으로 다섯에 하나꼴(21.8%) 뒤집힌다.
RULER_BOX_MIN = 10
#: 이 표본부터는 점 하나 = 5%(20개 분위 점), 축은 1~99% 로 자른다(DS E1·E2).
RULER_QUANTILE_DOTS_MIN = 30
#: 지표별 축(DS §1 의 '권하는 축'). (종류, 대칭로그의 선형 구간 폭). 없으면 선형.
#: 로그축은 그릴 값이 모두 양수일 때만 쓰고, 아니면 대칭로그(폭 1)로 바꾼다.
RULER_SCALES: dict[str, tuple[str, float]] = {
    "debt_ratio": ("log", 0.0),
    "current_ratio": ("log", 0.0),
    "inventory_turnover": ("log", 0.0),
    "receivable_turnover": ("log", 0.0),
    "interest_coverage": ("symlog", 1.0),
    "operating_income_growth": ("symlog", 10.0),
    "net_income_growth": ("symlog", 10.0),
    "operating_cash_flow": ("symlog", 1e9),
    "fcf": ("symlog", 1e9),
}
_SPARK_LABEL = {
    "no_year": "미수집",
    "unit_suspect": "단위 의심",
    "other_currency": "통화 다름",
}


@dataclass(frozen=True)
class _Scale:
    """값 → 그림 공간 변환. 같은 간격의 그림 공간이 같은 폭이다(DS E9)."""

    kind: str
    linthresh: float = 1.0

    def t(self, v: float) -> float:
        """값을 그림 공간으로.

        Args:
            v: 값.

        Returns:
            변환한 값.
        """
        if self.kind == "log":
            return math.log10(v)
        if self.kind == "symlog":
            return math.copysign(math.log10(1 + abs(v) / self.linthresh), v)
        return v

    def inv(self, t: float) -> float:
        """그림 공간을 값으로 되돌린다.

        Args:
            t: 변환한 값.

        Returns:
            원래 값.
        """
        if self.kind == "log":
            return 10**t
        if self.kind == "symlog":
            return math.copysign(self.linthresh * (10 ** abs(t) - 1), t)
        return t


def _ruler_scale(key: str, values: Sequence[float], currency: str) -> _Scale:
    """지표 key 와 그릴 값들로 축 종류를 고른다.

    Args:
        key: 지표 key.
        values: 축에 놓일 값 전부(업종 값·경계값·이 회사·작년).
        currency: 금액 통화 — 원화가 아니면 대칭로그 선형 구간을 1,000 분의 1 로.

    Returns:
        축.
    """
    kind, linthresh = RULER_SCALES.get(key, ("linear", 1.0))
    if kind == "log" and any(v <= 0 for v in values):
        return _Scale("symlog", 1.0)
    if kind == "symlog" and linthresh >= 1e9 and currency != "KRW":
        linthresh /= 1000
    return _Scale(kind, linthresh)


def _quantile(sorted_values: Sequence[float], f: float) -> float:
    """선형 보간 분위수 — `statistics.quantiles(method="inclusive")` 와 같은 정의.

    Args:
        sorted_values: 오름차순 값(하나 이상).
        f: 0~1.

    Returns:
        분위수.
    """
    pos = f * (len(sorted_values) - 1)
    i = int(math.floor(pos))
    j = min(i + 1, len(sorted_values) - 1)
    return sorted_values[i] + (sorted_values[j] - sorted_values[i]) * (pos - i)


@dataclass(frozen=True)
class _RulerPeers:
    """자에 그릴 대조군 — 값 목록이 있으면 점까지, 없으면 `PeerStat` 의 분위수만."""

    n: int
    scope: PeerScope
    values: tuple[float, ...]
    q1: float | None
    median: float | None
    q3: float | None
    p10: float | None
    p90: float | None

    @property
    def boxed(self) -> bool:
        """가운데 50% 상자·중앙값·위치 문구를 쓸 만큼 큰가(DS E1).

        Returns:
            n 이 `RULER_BOX_MIN` 이상이고 사분위가 있으면 True.
        """
        return self.n >= RULER_BOX_MIN and self.q1 is not None and self.q3 is not None

    @property
    def scope_text(self) -> str:
        """대조군 이름.

        Returns:
            "같은 업종" 또는 "전체 상장사".
        """
        return "전체 상장사" if self.scope is PeerScope.MARKET else "같은 업종"

    def span(self) -> tuple[float, float] | None:
        """축을 정할 대조군 범위 — n≥30 이면 1~99%, 그보다 작으면 최솟값~최댓값, 값이 없으면 10~90%.

        Returns:
            (왼쪽, 오른쪽) 값, 그릴 것이 없으면 None.
        """
        if self.values:
            if self.n >= RULER_QUANTILE_DOTS_MIN:
                return _quantile(self.values, 0.01), _quantile(self.values, 0.99)
            return self.values[0], self.values[-1]
        if self.p10 is not None and self.p90 is not None and self.boxed:
            return self.p10, self.p90
        return None

    def dots(self) -> list[float]:
        """점 자리 — n≥30 이면 20개 분위(점 하나 = 5%), 그보다 작으면 회사마다 하나.

        Returns:
            점 값들(오름차순).
        """
        if not self.values:
            return []
        if self.n >= RULER_QUANTILE_DOTS_MIN:
            return [_quantile(self.values, (i + 0.5) / 20) for i in range(20)]
        return list(self.values)


def _ruler_peers(
    metric: Metric, stat: PeerStat | None, peer_values: Sequence[float] | None
) -> _RulerPeers | None:
    """자에 그릴 대조군. ⊘·⚫·대체 계정 지표, `MIN_PEERS` 미만 표본은 그리지 않는다.

    값 목록(`peer_values`, 자기 회사 제외)이 있으면 점·"N곳 밖" 을 그린다. `PeerStat` 만 있으면 사분위 상자와
    10~90% 선만 그린다(n 5~9 는 아무것도 그리지 않는다 — 점이 없으면 상자도 그리지 않는 구간이다).

    Args:
        metric: 이 회사 지표.
        stat: 대조군 분포(사분위·범위·표본 수).
        peer_values: 대조군 값 목록.

    Returns:
        대조군, 그릴 것이 없으면 None.
    """
    if metric.signal is Signal.NOT_APPLICABLE or metric.proxy:
        return None
    values = tuple(sorted(v for v in (peer_values or ()) if v is not None and math.isfinite(v)))
    n = len(values) if peer_values is not None else (stat.sample_size if stat else 0)
    if n < MIN_PEERS:
        return None
    scope = stat.scope if stat is not None else PeerScope.INDUSTRY
    if stat is not None and stat.q1 is not None and stat.q3 is not None:
        q1, median, q3 = stat.q1, stat.median, stat.q3
    elif values:
        q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
        median = statistics.median(values)
    else:
        q1 = median = q3 = None
    p10 = stat.p10 if stat is not None else None
    p90 = stat.p90 if stat is not None else None
    return _RulerPeers(n, scope, values, q1, median, q3, p10, p90)


def _judged_band(metric: Metric) -> Band | None:
    """구간 띠를 그릴 경계값 — 판정에 쓰인 경계만. ⚪·⊘·대체 계정 지표는 None.

    Args:
        metric: 지표.

    Returns:
        경계값, 띠를 그리지 않으면 None.
    """
    if metric.band is None or metric.proxy or metric.signal in (Signal.NEUTRAL, Signal.NOT_APPLICABLE):
        return None
    return metric.band


@dataclass(frozen=True)
class _RulerAxis:
    """자·덤벨이 함께 쓰는 축 — 같은 인자로 만들면 두 그림의 x 가 같다."""

    scale: _Scale
    lo: float
    hi: float

    @property
    def lo_value(self) -> float:
        """왼쪽 끝 값.

        Returns:
            원래 값.
        """
        return self.scale.inv(self.lo)

    @property
    def hi_value(self) -> float:
        """오른쪽 끝 값.

        Returns:
            원래 값.
        """
        return self.scale.inv(self.hi)

    def side(self, v: float) -> int:
        """값이 축 밖이면 그쪽.

        Args:
            v: 값.

        Returns:
            왼쪽 밖 -1, 안 0, 오른쪽 밖 1.
        """
        t = self.scale.t(v)
        return -1 if t < self.lo else 1 if t > self.hi else 0

    def x(self, v: float) -> float:
        """값 → 그림 x. 축 밖은 끝에 붙인다.

        Args:
            v: 값.

        Returns:
            viewBox 안 x.
        """
        t = min(max(self.scale.t(v), self.lo), self.hi)
        return _RU_X0 + (t - self.lo) / (self.hi - self.lo) * (_RU_X1 - _RU_X0)


#: 자 축의 몸통은 경계값·업종 가운데 50% 다. 이 회사·작년 값은 몸통에서 그 폭의 이 배 안에 있을 때만
#: 축에 넣고, 더 멀면 끝 화살표로 둔다 — 한 값 때문에 경계 구간이 몇 px 로 눌리지 않게.
_RU_REACH = 1.5
#: 몸통 양쪽으로 업종 값 쪽을 더 보여 주는 한도(몸통 폭의 몫). 그 너머 업종 값은 "N곳 밖" 으로 센다(DS E2).
_RU_PEER_ROOM = 0.25
#: 그 밖 최소 여백(폭의 몫).
_RU_PAD = 0.05


def _ruler_axis(
    metric: Metric, peers: _RulerPeers | None, previous: float | None, currency: str
) -> _RulerAxis:
    """자·덤벨의 축 — 경계값·업종 가운데 50%·이 회사 값을 담고, 나머지 업종 값은 잘라 끝에서 센다.

    업종 값 꼬리(영업이익률 -600% 같은)에 맞추면 경계 0%~7% 가 몇 px 로 눌린다(R1 뒤 실데이터). 그래서
    1) 몸통 = 경계값 + 업종 가운데 50%(사분위), 2) 이 회사·작년 값은 몸통 폭의 `_RU_REACH` 배 안이면 넣고
    아니면 화살표, 3) 양쪽에 업종 값 범위 쪽으로 폭의 `_RU_PEER_ROOM` 까지 더 보여 주고(최소 `_RU_PAD`),
    그 밖 업종 값은 "← N곳 밖" 으로 센다. 대조군 사분위가 없으면 경계값·이 회사·작년을 모두 넣는다.
    같은 인자로 부르면 같은 축이다 — 자와 덤벨이 한 축을 쓴다.

    Args:
        metric: 이 회사 지표.
        peers: 대조군.
        previous: 작년 값.
        currency: 금액 통화.

    Returns:
        축.
    """
    edges = _band_edges(_judged_band(metric))
    marks = [v for v in (metric.value, previous) if v is not None]
    middle = (
        [peers.q1, peers.q3]
        if peers is not None and peers.q1 is not None and peers.q3 is not None
        else []
    )
    span = peers.span() if peers is not None else None
    every = [*edges, *marks, *middle, *(peers.values if peers else ()), *(span or ())]
    scale = _ruler_scale(metric.key, every, currency)

    tmarks = [scale.t(v) for v in marks]
    core = [scale.t(v) for v in (*edges, *middle)]
    if not middle:
        core += tmarks
        tmarks = []
    if not core:
        core = [0.0]
    lo, hi = min(core), max(core)
    for t in tmarks:
        reach = (hi - lo or max(abs(hi), 1.0)) * _RU_REACH
        if lo - reach <= t <= hi + reach:
            lo, hi = min(lo, t), max(hi, t)
    if hi - lo <= 1e-12:
        half = abs(hi) * 0.5 or 1.0
        lo, hi = lo - half, hi + half
    width = hi - lo
    room, pad = width * _RU_PEER_ROOM, width * _RU_PAD
    left = right = pad
    extent = (peers.values[0], peers.values[-1]) if peers is not None and peers.values else span
    if extent is not None:
        left = max(pad, min(room, lo - scale.t(extent[0])))
        right = max(pad, min(room, scale.t(extent[1]) - hi))
    return _RulerAxis(scale, lo - left, hi + right)


def _ru_mark(signal: Signal, x: float, y: float, r: float) -> str:
    """이 회사 신호 모양 — ● 정상 · ▲ 주의 · ■ 위험 · ▬ 측정값. 색은 `sig-<신호>` 클래스(CSS)로.

    Args:
        signal: 신호(⚫·⊘ 는 그리지 않는다).
        x: 중심 x.
        y: 중심 y.
        r: 반지름 크기.

    Returns:
        SVG 조각.

    Raises:
        ValueError: ⚫·⊘ 를 점으로 그리려 할 때 — ⚫ 는 0 이 아니고, ⊘ 는 분포 밖이다.
    """
    if signal in (Signal.UNKNOWN, Signal.NOT_APPLICABLE):
        raise ValueError(f"{signal.value} 는 그림 위 점으로 그리지 않는다")
    cls = f"fc-ru-mark sig-{signal.value}"
    if signal is Signal.GREEN:
        return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}"/>'
    if signal is Signal.YELLOW:
        s = r * 1.25
        return (
            f'<polygon class="{cls}" points="{x:.1f},{y - s:.1f} {x + s:.1f},{y + s * 0.8:.1f} '
            f'{x - s:.1f},{y + s * 0.8:.1f}"/>'
        )
    if signal is Signal.RED:
        return (
            f'<rect class="{cls}" x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" '
            f'height="{2 * r:.1f}" rx="1.5"/>'
        )
    return (
        f'<rect class="{cls}" x="{x - r * 1.3:.1f}" y="{y - r * 0.5:.1f}" width="{r * 2.6:.1f}" '
        f'height="{r:.1f}" rx="1.5"/>'
    )


def _ru_arrow(side: int, y: float) -> str:
    """축 밖 화살표 — 이 회사·작년 값이 그쪽 끝 너머에 있다.

    Args:
        side: -1 왼쪽, 1 오른쪽.
        y: 줄 y.

    Returns:
        SVG 조각.
    """
    tip = RULER_W - 2.0 if side > 0 else 2.0
    back = tip - 7 * side
    return f'<path class="fc-ru-arrow" d="M{back:.1f},{y - 5:.1f}L{tip:.1f},{y:.1f}L{back:.1f},{y + 5:.1f}"/>'


def _anchor(x: float, text: str) -> tuple[float, str]:
    """이름표가 그림 밖으로 나가지 않는 자리.

    Args:
        x: 가리킬 x.
        text: 이름표 글자.

    Returns:
        (x, text-anchor).
    """
    w = _label_width(text)
    if x - w / 2 < 4:
        return 4.0, "start"
    if x + w / 2 > RULER_W - 4:
        return RULER_W - 4.0, "end"
    return x, "middle"


def _ru_open(cls: str, cid: str, title: str, desc: str, height: float, width: int = RULER_W) -> list[str]:
    """그림 여는 태그와 제목·설명(값을 글로 다 적는다).

    Args:
        cls: 그림 종류 클래스.
        cid: 이스케이프 전 그림 id.
        title: 제목.
        desc: 설명.
        height: viewBox 높이.
        width: viewBox 폭.

    Returns:
        SVG 조각 셋.
    """
    c = _esc(cid)
    return [
        f'<svg class="fc-ch fc-ru {cls}" viewBox="0 0 {width} {height:.0f}" role="img" '
        f'aria-labelledby="{c}-t {c}-d" xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{c}-t">{_esc(title)}</title>',
        f'<desc id="{c}-d">{_esc(desc)}</desc>',
    ]


def _ru_track(
    parts: list[str],
    metric: Metric,
    axis: _RulerAxis,
    y: float,
    h: float,
    currency: str,
    avoid: Sequence[float] = (),
) -> tuple[int, ...]:
    """구간 띠(판정 지표) 또는 회색 트랙(⚪) 또는 점선 빈 트랙(⚫)과 경계값 이름표를 붙인다.

    Args:
        parts: SVG 조각들.
        metric: 지표.
        axis: 축.
        y: 트랙 가운데 y.
        h: 트랙 높이.
        currency: 금액 통화.
        avoid: 트랙 위에 모양이 놓일 x 들 — 구간 이름(정상·주의·위험)을 그 자리에 쓰지 않는다.

    Returns:
        경계값 이름표가 쓴 줄들의 y.
    """
    band = _judged_band(metric)
    top = y - h / 2
    if metric.signal is Signal.UNKNOWN:
        parts.append(
            f'<rect class="fc-ru-track-none" x="{_RU_X0:.1f}" y="{top:.1f}" '
            f'width="{_RU_X1 - _RU_X0:.1f}" height="{h:.1f}" rx="{h / 2:.1f}"/>'
        )
        return ()
    if band is None:
        parts.append(
            f'<rect class="fc-ru-track" x="{_RU_X0:.1f}" y="{top:.1f}" '
            f'width="{_RU_X1 - _RU_X0:.1f}" height="{h:.1f}" rx="{h / 2:.1f}"/>'
        )
        return ()
    lo, hi = axis.lo_value, axis.hi_value
    segments = _band_segments(band, lo, hi)
    for i, (a, b, signal) in enumerate(segments):
        x0 = axis.x(a) + (1 if i else 0)
        x1 = axis.x(b) - (1 if i < len(segments) - 1 else 0)
        parts.append(
            f'<rect class="fc-ru-zone sig-{signal.value}" x="{x0:.1f}" y="{top:.1f}" '
            f'width="{max(x1 - x0, 0):.1f}" height="{h:.1f}" rx="2"/>'
        )
        lx = _zone_label_x(signal.label, x0, x1, avoid) if h >= 12 else None
        if lx is not None:
            parts.append(
                f'<text class="fc-ru-zone-label" x="{lx:.1f}" y="{y + 4:.1f}" '
                f'text-anchor="middle">{_esc(signal.label)}</text>'
            )
    edges = _band_edges(band)
    for edge in edges:
        if lo < edge < hi:
            xe = axis.x(edge)
            parts.append(
                f'<line class="fc-ch-edge" x1="{xe:.1f}" x2="{xe:.1f}" '
                f'y1="{top - 3:.1f}" y2="{top + h + 3:.1f}"/>'
            )
    row = int(top + h + 17)
    labels = _edge_labels(
        edges, lo, hi, axis.x, metric.unit, currency, width=RULER_W, rows=(row, row + 13)
    )
    for cls, text, lx, anchor, ly in labels:
        parts.append(f'<text class="{cls}" x="{lx:.1f}" y="{ly}" text-anchor="{anchor}">{_esc(text)}</text>')
    return tuple(sorted({ly for *_, ly in labels}))


def _zone_label_x(label: str, x0: float, x1: float, avoid: Sequence[float]) -> float | None:
    """구간 이름을 쓸 x — 가운데, 안 되면 왼쪽 끝·오른쪽 끝. 구간이 좁거나 모양과 겹치면 None.

    Args:
        label: 구간 이름.
        x0: 구간 왼쪽 x.
        x1: 구간 오른쪽 x.
        avoid: 모양이 놓인 x 들(반지름 + 여백만큼 비운다).

    Returns:
        이름표 가운데 x, 쓸 자리가 없으면 None.
    """
    half = _label_width(label) / 2
    if x1 - x0 < 2 * half + 12:
        return None
    for cx in ((x0 + x1) / 2, x0 + half + 5, x1 - half - 5):
        if all(abs(cx - a) > half + 10 for a in avoid):
            return cx
    return None


@dataclass(frozen=True)
class SignalRuler:
    """신호 자 — 그림과, 화면·머리 문장이 같이 쓸 사실들."""

    svg: Markup
    #: 그린 대조군 곳 수(없으면 0).
    peer_count: int
    #: 가운데 50% 위·안·아래. 대조군이 10곳 미만이거나(DS E1) 값이 없으면 None — 말하지 않는다.
    position: PeerPosition | None
    #: 축 밖으로 센 대조군 (왼쪽, 오른쪽) 곳 수.
    outside: tuple[int, int] = (0, 0)


def _fmt(value: float, metric: Metric, currency: str) -> str:
    """본문과 같은 값 글자.

    Args:
        value: 값.
        metric: 지표(단위).
        currency: 금액 통화.

    Returns:
        값 글자.
    """
    return format_value(value, metric.unit, currency, metric.band)


def signal_ruler_svg(
    metric: Metric,
    *,
    chart_id: str,
    stat: PeerStat | None = None,
    peer_values: Sequence[float] | None = None,
    delta: SelfDelta | None = None,
    currency: str = "KRW",
) -> SignalRuler | None:
    """신호 자(full) — 경계 구간 띠 위에 이 회사 신호 모양, 위에 업종(회색 점·가운데 50% 상자·중앙값).

    - ⊘ 이면 None. 판정하지 않는 지표를 분포 위에 올리면 판정처럼 읽힌다.
    - ⚫ 이면 점선 빈 트랙에 점이 없다("데이터 없음 (0이 아님)"). 업종 분포는 그대로 그린다.
    - 값 없이 판정된 신호(자본잠식·적자 지속 …)는 구간 띠만 있고 점이 없다 — 숫자가 없으니 자리가 없다.
    - 대조군 표본(DS E1): 5곳 미만 그리지 않음 · 5~9 점만(위치 문구 없음) · 10~29 점 + 상자 ·
      30 이상 20개 분위 점 + 상자.
    - 축은 지표마다(`RULER_SCALES`). 대조군 범위(30곳 이상은 1~99%) 밖은 끝에 "← N곳 밖 · N곳 밖 →".
    - `delta` 를 주면 작년 값도 축 범위에 넣는다 — 같은 인자로 `dumbbell_svg` 를 그리면 두 그림의 축이 같다.

    Args:
        metric: 이 회사 지표.
        chart_id: 페이지 안에서 겹치지 않는 그림 id.
        stat: 대조군 분포(`Checkup.peers`). 사분위·중앙값은 여기 것을 쓴다 — JSON `peer.position` 과
            같은 자리.
        peer_values: 대조군 값 목록(자기 회사 제외). 있으면 점과 "N곳 밖" 을 그린다.
        delta: 작년의 자기 자신(축 범위만 맞춘다).
        currency: 금액 통화.

    Returns:
        신호 자, ⊘ 이면 None.
    """
    if metric.signal is Signal.NOT_APPLICABLE:
        return None
    peers = _ruler_peers(metric, stat, peer_values)
    previous = delta.previous if delta is not None else None
    axis = _ruler_axis(metric, peers, previous, currency)
    value = metric.value
    signal = metric.signal

    body: list[str] = []
    desc: list[str] = [f"경계값: {band_text(metric)}"]
    y = 0.0
    outside = (0, 0)
    position: PeerPosition | None = None
    if peers is not None:
        dots = peers.dots()
        if peers.n >= RULER_QUANTILE_DOTS_MIN and dots:
            caption = f"{peers.scope_text} {peers.n:,}곳 · 점 하나 = 5%"
        elif dots:
            caption = f"{peers.scope_text} {peers.n:,}곳 · 점 하나 = 1곳"
        elif peers.boxed:
            caption = f"{peers.scope_text} {peers.n:,}곳 · 선 = 10~90%"
        else:
            caption = f"{peers.scope_text} {peers.n:,}곳 — 곳 수가 적어 분포를 그리지 않습니다"
        if peers.boxed:
            caption += " · 상자 = 가운데 50%"
        body.append(f'<text class="fc-ru-caption" x="4" y="{y + 12:.0f}">{_esc(caption)}</text>')
        y += 18
        drawn = bool(dots) or peers.boxed
        if drawn:
            py = y + 12
            body.append(f'<g class="fc-ru-peers"><title>{_esc(caption)}</title>')
            if peers.boxed:
                assert peers.q1 is not None and peers.q3 is not None
                if not dots and peers.p10 is not None and peers.p90 is not None:
                    body.append(
                        f'<line class="fc-ch-whisker" x1="{axis.x(peers.p10):.1f}" '
                        f'x2="{axis.x(peers.p90):.1f}" y1="{py:.1f}" y2="{py:.1f}"/>'
                    )
                x1, x3 = axis.x(peers.q1), axis.x(peers.q3)
                body.append(
                    f'<rect class="fc-ru-box" x="{x1:.1f}" y="{py - 7:.1f}" width="{max(x3 - x1, 1.5):.1f}" '
                    f'height="14" rx="3"/>'
                )
            last_x, row = -99.0, 0
            for d in dots:
                if axis.side(d):
                    continue
                dx = axis.x(d)
                row = (row + 1) % 3 if dx - last_x < 5 else 0
                last_x = dx
                dy = py + (0, -4, 4)[row]
                body.append(f'<circle class="fc-ru-dot" cx="{dx:.1f}" cy="{dy:.1f}" r="2.4"/>')
            if peers.boxed and peers.median is not None:
                xm = axis.x(peers.median)
                body.append(
                    f'<line class="fc-ru-median" x1="{xm:.1f}" x2="{xm:.1f}" '
                    f'y1="{py - 9:.1f}" y2="{py + 9:.1f}"/>'
                )
            body.append("</g>")
            y += 24
        if peers.values:
            left = sum(1 for v in peers.values if axis.side(v) < 0)
            right = sum(1 for v in peers.values if axis.side(v) > 0)
            outside = (left, right)
            if left or right:
                if left:
                    body.append(f'<text class="fc-ru-out" x="4" y="{y + 10:.0f}">← {left:,}곳 밖</text>')
                if right:
                    body.append(
                        f'<text class="fc-ru-out" x="{RULER_W - 4}" y="{y + 10:.0f}" text-anchor="end">'
                        f"{right:,}곳 밖 →</text>"
                    )
                y += 14
        if peers.boxed:
            assert peers.q1 is not None and peers.q3 is not None and peers.median is not None
            desc.append(
                f"{peers.scope_text} {peers.n:,}곳의 가운데 50%는 {_fmt(peers.q1, metric, currency)}"
                f"~{_fmt(peers.q3, metric, currency)}, 중앙값 {_fmt(peers.median, metric, currency)}"
            )
            if value is not None:
                position = peer_position(value, peers.q1, peers.q3)
        elif dots:
            desc.append(
                f"{peers.scope_text} {peers.n}곳 — 점 하나가 한 곳. 곳 수가 적어 가운데 50%와 견주지 않습니다"
            )
        else:
            desc.append(f"{peers.scope_text} {peers.n}곳 — 곳 수가 적어 분포를 그리지 않습니다")
        if outside != (0, 0):
            desc.append(f"그림 범위 밖 왼쪽 {outside[0]:,}곳, 오른쪽 {outside[1]:,}곳")

    ty = y + 14
    on_track = [axis.x(value)] if value is not None and signal is not Signal.UNKNOWN else []
    rows = _ru_track(body, metric, axis, ty, 14, currency, on_track)
    label_y = (max(rows) if rows else ty + 7) + 16
    if value is not None and signal is not Signal.UNKNOWN:
        side = axis.side(value)
        mx = axis.x(value)
        if side:
            body.append(_ru_arrow(side, ty))
        body.append(_ru_mark(signal, mx, ty, 7))
        text = f"이 회사 {_fmt(value, metric, currency)}" + (" (축 밖)" if side else "")
        lx, anchor = _anchor(mx, text)
        far = " (그림 범위 밖)" if side else ""
        desc.append(f"이 회사 {_fmt(value, metric, currency)} — {signal.label}{far}")
    elif signal is Signal.UNKNOWN:
        text, lx, anchor = "이 회사: 데이터 없음 (0이 아님)", 4.0, "start"
        desc.append("이 회사: 데이터 없음 (0이 아님) — 점을 찍지 않습니다")
    else:
        reason = judged_reason(metric)
        reason = "" if reason == JUDGED_FALLBACK else f" ({reason})"
        text, lx, anchor = f"이 회사: 값 없이 {signal.label} 판정{reason}", 4.0, "start"
        desc.append(f"이 회사: 숫자 없이 {signal.label} 판정{reason}")
    if position is not None:
        desc.append(f"이 회사 값은 {position.text}")
    body.append(
        f'<text class="fc-ru-value" x="{lx:.1f}" y="{label_y:.0f}" text-anchor="{anchor}">{_esc(text)}</text>'
    )
    body.append("</svg>")

    title = f"{metric.label} {value_text(metric, currency)} — {signal.label}"
    parts = _ru_open("fc-ru-full", chart_id, title, ". ".join(desc) + ".", label_y + 6)
    return SignalRuler(
        Markup("".join(parts + body)), peers.n if peers else 0, position, outside
    )


def dumbbell_svg(
    metric: Metric,
    delta: SelfDelta | None,
    *,
    chart_id: str,
    stat: PeerStat | None = None,
    peer_values: Sequence[float] | None = None,
    currency: str = "KRW",
) -> Markup | None:
    """작년 → 올해 덤벨(DS E6) — 같은 구간 띠 위에 작년 빈 점, 올해 신호 모양, 둘을 잇는 선.

    막대 높이로 견주지 않는다. "유의"·"크게" 같은 평가 말도 없다 — 두 값과 움직인 크기만.
    `stat`·`peer_values` 는 축만 맞춘다(점은 그리지 않는다) — `signal_ruler_svg` 와 같은 인자를 주면
    축이 같다.

    Args:
        metric: 올해 지표.
        delta: 작년의 자기 자신(`Checkup.deltas`).
        chart_id: 페이지 안에서 겹치지 않는 그림 id.
        stat: 대조군 분포(축 범위용).
        peer_values: 대조군 값 목록(축 범위용).
        currency: 금액 통화.

    Returns:
        SVG, ⊘·⚫·작년이나 올해 값이 없으면 None.
    """
    if (
        delta is None
        or metric.value is None
        or metric.signal in (Signal.NOT_APPLICABLE, Signal.UNKNOWN)
    ):
        return None
    peers = _ruler_peers(metric, stat, peer_values)
    axis = _ruler_axis(metric, peers, delta.previous, currency)
    ty = 30.0
    body: list[str] = []
    rows = _ru_track(body, metric, axis, ty, 10, currency)
    xp, xc = axis.x(delta.previous), axis.x(metric.value)
    sp, sc = axis.side(delta.previous), axis.side(metric.value)
    body.append(f'<line class="fc-ru-link" x1="{xp:.1f}" x2="{xc:.1f}" y1="{ty:.1f}" y2="{ty:.1f}"/>')
    for side in {sp, sc} - {0}:
        body.append(_ru_arrow(side, ty))
    body.append(f'<circle class="fc-ru-prev" cx="{xp:.1f}" cy="{ty:.1f}" r="5"/>')
    body.append(_ru_mark(metric.signal, xc, ty, 6))
    before = f"작년 {delta.before_text}" + (" (축 밖)" if sp else "")
    after = f"올해 {delta.after_text}" + (" (축 밖)" if sc else "")
    bx, ba = _anchor(xp, before)
    body.append(
        f'<text class="fc-ru-prev-label" x="{bx:.1f}" y="12" text-anchor="{ba}">{_esc(before)}</text>'
    )
    label_y = (max(rows) if rows else ty + 5) + 16
    ax_, aa = _anchor(xc, after)
    body.append(
        f'<text class="fc-ru-value" x="{ax_:.1f}" y="{label_y:.0f}" text-anchor="{aa}">{_esc(after)}</text>'
    )
    body.append("</svg>")
    title = f"{metric.label} 작년 → 올해"
    desc = f"{delta.summary}. 경계값: {band_text(metric)}. 올해 신호: {metric.signal.label}."
    return Markup("".join(_ru_open("fc-ru-dumbbell", chart_id, title, desc, label_y + 6) + body))


@dataclass(frozen=True)
class SparkYear:
    """5년 선의 한 해 — 값이 없으면 그 이유를 글자로(0 으로 내리지 않는다)."""

    year: int
    #: 그해 신호. 수집 안 됨·단위 의심·통화 다름이면 None.
    signal: Signal | None
    #: 그릴 값. ⚫·⊘·값 없이 판정·수집 안 됨이면 None.
    value: float | None
    #: 칸 글자 — 값("13.07%") 또는 "미수집"·"데이터 없음"·"해당 없음"·"적자 지속" 같은 이유.
    text: str


def zone_spark_years(data: Checkup, years: int = 5) -> dict[str, tuple[SparkYear, ...]]:
    """지표 key → 최근 `years` 개 사업연도(최신 포함)의 값·신호. 해마다 엔진을 한 번씩만 돌린다.

    판정은 `signal_heatmap` 과 같다(그해 재무 + 작년 재무, 같은 업종) — 5년 선과 요약표 칸이 같은 신호를 낸다.

    Args:
        data: 회사 진단 결과.
        years: 칸 수.

    Returns:
        지표 key → 해마다 한 칸. 재무 이력이 없으면 빈 dict.
    """
    if not data.history:
        return {}
    by_year = {f.bsns_year: f for f in data.history}
    latest = max(by_year)
    currency = by_year[latest].currency
    span = range(latest - years + 1, latest + 1)
    sector = data.result.sector
    yearly = {
        y: checkup(by_year[y], by_year.get(y - 1), sector=sector)
        for y in span
        if y in by_year and not by_year[y].unit_suspect
    }
    out: dict[str, tuple[SparkYear, ...]] = {}
    for spec in METRIC_DEFS:
        cells: list[SparkYear] = []
        for y in span:
            if y not in by_year:
                cells.append(SparkYear(y, None, None, _SPARK_LABEL["no_year"]))
                continue
            if y not in yearly:
                cells.append(SparkYear(y, None, None, _SPARK_LABEL["unit_suspect"]))
                continue
            m = yearly[y].by_key(spec.key)
            if m is None:
                cells.append(SparkYear(y, Signal.UNKNOWN, None, NO_DATA_TEXT))
            elif m.signal is Signal.NOT_APPLICABLE:
                cells.append(SparkYear(y, m.signal, None, Signal.NOT_APPLICABLE.label))
            elif m.value is None:
                text = NO_DATA_TEXT if m.signal is Signal.UNKNOWN else judged_reason(m)
                text = "값 없이 판정" if text == JUDGED_FALLBACK else text
                cells.append(SparkYear(y, m.signal, None, text))
            elif m.unit == MONEY and by_year[y].currency != currency:
                cells.append(SparkYear(y, None, None, _SPARK_LABEL["other_currency"]))
            else:
                cells.append(SparkYear(y, m.signal, m.value, value_text(m, currency)))
        out[spec.key] = tuple(cells)
    return out


_SP_TOP, _SP_BOTTOM = 10.0, 58.0
_SP_X0, _SP_X1 = 26.0, 282.0
_SP_YEAR_Y = 76
SPARK_H = 84


def spark5_svg(
    metric: Metric, points: Sequence[SparkYear], *, chart_id: str, currency: str = "KRW"
) -> Markup | None:
    """5년 선(S2 큰 판) — 배경에 올해 경계 구간 띠, 회색 선, 해마다 그해 신호 모양, 아래에 연도.

    - 값이 없는 해는 선을 끊고 모양 없이 그 자리에 이유 글자("미수집"·"데이터 없음"·"해당 없음"·"적자 지속").
      0 으로 내리거나 건너 잇지 않는다.
    - 축 종류는 `RULER_SCALES`(지표별). 다른 해와 동떨어진 값 하나는 끝에 붙이고 화살표를 단다.
    - ⊘(올해) 이면 None. ⚪ 은 띠 없이 선만.

    Args:
        metric: 올해 지표(경계값·단위·이름).
        points: 해마다 한 칸(`zone_spark_years`), 오래된 해부터.
        chart_id: 페이지 안에서 겹치지 않는 그림 id.
        currency: 금액 통화.

    Returns:
        SVG, ⊘ 이거나 칸이 없으면 None.
    """
    if metric.signal is Signal.NOT_APPLICABLE or not points:
        return None
    band = _judged_band(metric)
    edges = _band_edges(band)
    present = {i: p.value for i, p in enumerate(points) if p.value is not None}
    scale = _ruler_scale(metric.key, [*edges, *present.values()], currency)
    tvals = {i: scale.t(v) for i, v in present.items()}
    tedges = [scale.t(e) for e in edges]

    # 동떨어진 값(다른 값·경계값 범위 폭의 60% 넘게 밖)은 범위에 넣지 않고 끝에 붙인다.
    pinned: set[int] = set()
    if len(tvals) >= 3:
        for i, t in tvals.items():
            rest = [v for j, v in tvals.items() if j != i] + tedges
            lo, hi = min(rest), max(rest)
            if hi > lo and not _near(t, lo, hi):
                pinned.add(i)
    core = [t for i, t in tvals.items() if i not in pinned] + tedges or [0.0]
    lo, hi = min(core), max(core)
    if hi - lo <= 1e-12:
        half = abs(hi) * 0.5 or 1.0
        lo, hi = lo - half, hi + half
    pad = (hi - lo) * 0.12
    lo, hi = lo - pad, hi + pad

    def ys(t: float) -> float:
        """그림 공간 값 → y (범위 밖은 끝에).

        Args:
            t: 그림 공간 값.

        Returns:
            viewBox 안 y.
        """
        t = min(max(t, lo), hi)
        return _SP_BOTTOM - (t - lo) / (hi - lo) * (_SP_BOTTOM - _SP_TOP)

    n = len(points)

    def xs(i: int) -> float:
        """칸 → x.

        Args:
            i: 칸 번호.

        Returns:
            viewBox 안 x.
        """
        return (_SP_X0 + _SP_X1) / 2 if n == 1 else _SP_X0 + i * (_SP_X1 - _SP_X0) / (n - 1)

    body: list[str] = []
    if band is not None:
        for a, b, signal in _band_segments(band, scale.inv(lo), scale.inv(hi)):
            y0, y1 = ys(scale.t(b)), ys(scale.t(a))
            body.append(
                f'<rect class="fc-ru-zone sig-{signal.value}" x="0" y="{y0:.1f}" width="300" '
                f'height="{max(y1 - y0, 0):.1f}"/>'
            )
        for e, te in zip(edges, tedges, strict=True):
            if lo < te < hi:
                ye = ys(te)
                body.append(f'<line class="fc-ch-edge" x1="0" x2="300" y1="{ye:.1f}" y2="{ye:.1f}"/>')
                body.append(
                    f'<text class="fc-ch-tick" x="{RULER_W - 2}" y="{ye + 4:.1f}" text-anchor="end">'
                    f"{_esc(_value_text(e, metric.unit, currency))}</text>"
                )
    segment: list[str] = []
    for i in range(len(points)):
        if i in tvals:
            segment.append(f"{xs(i):.1f},{ys(tvals[i]):.1f}")
            continue
        if len(segment) > 1:
            body.append(f'<polyline class="fc-ru-line" points="{" ".join(segment)}"/>')
        segment = []
    if len(segment) > 1:
        body.append(f'<polyline class="fc-ru-line" points="{" ".join(segment)}"/>')
    for i, p in enumerate(points):
        x = xs(i)
        last = i == n - 1
        if i in tvals and p.signal is not None and p.signal not in (Signal.UNKNOWN, Signal.NOT_APPLICABLE):
            t = tvals[i]
            body.append(_ru_mark(p.signal, x, ys(t), 4.6 if last else 3.6))
            if i in pinned:
                up = t > hi
                tip = 2.0 if up else _SP_BOTTOM + 6
                base = tip + (4 if up else -4)
                body.append(
                    f'<path class="fc-ru-arrow" d="M{x - 4:.1f},{base:.1f}L{x:.1f},{tip:.1f}'
                    f'L{x + 4:.1f},{base:.1f}"/>'
                )
        else:
            body.append(
                f'<text class="fc-ru-gap" x="{x:.1f}" y="{(_SP_TOP + _SP_BOTTOM) / 2 + 4:.1f}" '
                f'text-anchor="middle">{_esc(p.text)}</text>'
            )
        cls = "fc-ru-year fc-ru-latest" if last else "fc-ru-year"
        body.append(f'<text class="{cls}" x="{x:.1f}" y="{_SP_YEAR_Y}" text-anchor="middle">{p.year}</text>')
    body.append("</svg>")

    def cell(p: SparkYear) -> str:
        """한 해를 글로.

        Args:
            p: 한 해.

        Returns:
            "2024 정상 13.07%" · "2022 미수집".
        """
        if p.value is not None and p.signal is not None:
            return f"{p.year} {p.signal.label} {p.text}"
        if p.signal is not None and p.signal not in (Signal.UNKNOWN, Signal.NOT_APPLICABLE):
            return f"{p.year} {p.signal.label} ({p.text}, 값 없이 판정)"
        return f"{p.year} {p.text}"

    years = f"{points[0].year}~{points[-1].year}" if n > 1 else str(points[0].year)
    title = f"{metric.label} {years}"
    desc = f"{' · '.join(cell(p) for p in points)}. 경계값(올해 기준): {band_text(metric)}."
    return Markup("".join(_ru_open("fc-ru-spark5", chart_id, title, desc, SPARK_H) + body))


# ── 시장 분포 (viz R5 · PLAN V4) ─────────────────────────────────────
# 값 축 그림(히스토그램)과 개수 축 그림(판정 막대·100칸)은 모양을 다르게 한다(UX C5) — 하나는 "값이 어디에",
# 하나는 "판정된 회사 몇 곳이". 지키는 것:
# - 분포에는 값이 있는 회사만(`groups.Distribution.points`). ⊘·⚫·값 없이 판정·원화 아닌 금액은 축 위에 없다.
# - 구간은 그려진 공간에서 같은 폭(DS E9). 축 종류는 지표마다(`RULER_SCALES`).
# - 축은 1~99% 로 자르고, 선형 축은 사분위 범위 2.5배 안으로 더 좁힌다(목업 §8 — 영업이익률 1% 지점이
#   −623% 라 몸통이 눌린다). 경계값은 늘 축 안. 축 밖은 지우지 않고 `under`·`over` 로 센다.
# - 막대 색은 회사마다 자기 업종 기준으로 받은 실제 신호, 뒤 띠는 일반 업종 경계값.
# - 회사 이름·종목코드·순위 없음. 개수 축 그림의 분모는 판정된 회사(🟢🟡🔴, PLAN §3).

#: 히스토그램 구간 수(DE §3 A).
HIST_BINS = 30
#: 선형 축을 자르는 사분위 범위 배수. 회사가 `RULER_QUANTILE_DOTS_MIN` 미만이면 자르지 않는다
#: (최솟값~최댓값, DS E2).
HIST_IQR_FENCE = 2.5
#: 막대를 쌓는 순서(아래부터). 그 밖 신호(⚫·⊘)는 분포에 들어오지 않는다.
HIST_SIGNALS = (Signal.RED, Signal.YELLOW, Signal.GREEN, Signal.NEUTRAL)
JUDGED_SIGNALS = (Signal.RED, Signal.YELLOW, Signal.GREEN)
_SCALE_NAME = {"linear": "선형", "log": "로그", "symlog": "대칭 로그"}
#: 그림 폭(viewBox). 카드 안 본문 폭(390px 화면에서 약 314px)에서 글자가 11px 아래로 줄지 않게 자보다 좁다.
HIST_W = 310
#: 그림 x 범위 — 폭 270 이라 구간 30개가 정수 폭(9)이다(좌표를 짧게).
_HI_X0, _HI_X1 = 34.0, HIST_W - 6.0
_HI_TOP, _HI_PLOT = 20.0, 104.0


@dataclass(frozen=True)
class Histogram:
    """지표 하나의 시장 히스토그램 — 그려진 공간에서 같은 폭의 구간, 구간마다 신호별 회사 수."""

    key: str
    unit: str
    scale: _Scale
    #: 그려진 공간의 왼쪽·오른쪽 끝.
    lo: float
    hi: float
    #: 신호 → 구간마다 회사 수(`HIST_BINS` 개).
    counts: dict[Signal, tuple[int, ...]]
    #: 축 왼쪽 밖·오른쪽 밖 회사 수(신호별).
    under: dict[Signal, int]
    over: dict[Signal, int]

    @property
    def n(self) -> int:
        """그림에 센 회사 수(축 밖 포함) — 분포의 회사 수와 같다.

        Returns:
            구간 합 + 축 밖.
        """
        return sum(map(sum, self.counts.values())) + sum(self.under.values()) + sum(self.over.values())

    @property
    def edges(self) -> list[float]:
        """구간 경계(값), `HIST_BINS` + 1 개.

        Returns:
            왼쪽 끝부터 오른쪽 끝까지.
        """
        w = (self.hi - self.lo) / HIST_BINS
        return [self.scale.inv(self.lo + i * w) for i in range(HIST_BINS + 1)]

    @property
    def totals(self) -> list[int]:
        """구간마다 회사 수(신호 합).

        Returns:
            `HIST_BINS` 개.
        """
        return [sum(c[i] for c in self.counts.values()) for i in range(HIST_BINS)]

    @property
    def scale_name(self) -> str:
        """축 이름.

        Returns:
            "선형" · "로그" · "대칭 로그".
        """
        return _SCALE_NAME[self.scale.kind]

    def to_json(self) -> dict[str, object]:
        """`api/market/<key>.json` 의 `bins`.

        Returns:
            edges·counts·under·over — 신호 키는 `Signal.value`.
        """
        return {
            "scale": self.scale.kind,
            "linthresh": self.scale.linthresh if self.scale.kind == "symlog" else None,
            "edges": [float(f"{e:.6g}") for e in self.edges],
            "counts": {s.value: list(c) for s, c in self.counts.items()},
            "under": {s.value: c for s, c in self.under.items()},
            "over": {s.value: c for s, c in self.over.items()},
        }


def histogram(
    key: str, unit: str, points: Sequence[tuple[float, Signal]], band: Band | None
) -> Histogram | None:
    """시장 히스토그램 — 축을 고르고 같은 폭 구간에 신호별로 센다.

    Args:
        key: 지표 key(축 종류).
        unit: 단위.
        points: (값, 신호) — 분포에 든 회사만(`Distribution.points`).
        band: 뒤 띠로 그릴 경계값(일반 업종). 축이 늘 담는다.

    Returns:
        히스토그램, 회사가 `MIN_PEERS` 미만이면 None.
    """
    if len(points) < MIN_PEERS:
        return None
    edges = _band_edges(band)
    scale = _ruler_scale(key, [*(v for v, _ in points), *edges], "KRW")
    ts = sorted(scale.t(v) for v, _ in points)
    lo, hi = ts[0], ts[-1]
    if len(ts) >= RULER_QUANTILE_DOTS_MIN:
        lo, hi = _quantile(ts, 0.01), _quantile(ts, 0.99)
    if scale.kind == "linear" and len(ts) >= RULER_QUANTILE_DOTS_MIN:
        q1, q3 = _quantile(ts, 0.25), _quantile(ts, 0.75)
        fence = (q3 - q1) * HIST_IQR_FENCE
        lo, hi = max(lo, q1 - fence), min(hi, q3 + fence)
    if edges:
        te = [scale.t(e) for e in edges]
        lo, hi = min(lo, *te), max(hi, *te)
        # 경계값이 축 끝에 딱 붙으면 그 바깥 구간 띠가 안 보인다 — 조금 비운다.
        room = (hi - lo or 1.0) * 0.04
        lo = lo - room if min(te) - lo < room else lo
        hi = hi + room if hi - max(te) < room else hi
    if hi - lo <= 1e-12:
        lo, hi = lo - 1.0, hi + 1.0
    width = (hi - lo) / HIST_BINS
    counts = {s: [0] * HIST_BINS for s in HIST_SIGNALS}
    under = dict.fromkeys(HIST_SIGNALS, 0)
    over = dict.fromkeys(HIST_SIGNALS, 0)
    for v, signal in points:
        t = scale.t(v)
        if t < lo:
            under[signal] += 1
        elif t > hi:
            over[signal] += 1
        else:
            counts[signal][min(int((t - lo) / width), HIST_BINS - 1)] += 1
    return Histogram(key, unit, scale, lo, hi, {s: tuple(c) for s, c in counts.items()}, under, over)


def histogram_svg(hist: Histogram, *, label: str, band: Band | None, chart_id: str) -> Markup:
    """경계 구간 띠 위 히스토그램(값 축). 막대 하나 = 같은 폭 구간, 높이 = 회사 수.

    Args:
        hist: 히스토그램.
        label: 지표 이름.
        band: 뒤 띠 경계값(일반 업종). None 이면 띠 없음(⚪).
        chart_id: 페이지 안에서 겹치지 않는 그림 id.

    Returns:
        SVG.
    """
    lo_v, hi_v = hist.scale.inv(hist.lo), hist.scale.inv(hist.hi)

    def x(v: float) -> float:
        """값 → x(축 밖은 끝).

        Args:
            v: 값.

        Returns:
            viewBox 안 x.
        """
        t = min(max(hist.scale.t(v), hist.lo), hist.hi)
        return _HI_X0 + (t - hist.lo) / (hist.hi - hist.lo) * (_HI_X1 - _HI_X0)

    base = _HI_TOP + _HI_PLOT
    body: list[str] = []
    if band is not None:
        for a, b, signal in _band_segments(band, lo_v, hi_v):
            x0, x1 = x(a), x(b)
            body.append(
                f'<rect class="fc-ru-zone sig-{signal.value}" x="{x0:.1f}" y="{_HI_TOP:.0f}" '
                f'width="{x1 - x0:.1f}" height="{_HI_PLOT:.0f}"/>'
            )
            name = f"{signal.label} 구간"
            if x1 - x0 > _label_width(name) + 8:
                body.append(
                    f'<text class="fc-ch-x" x="{(x0 + x1) / 2:.1f}" y="{_HI_TOP - 6:.0f}" '
                    f'text-anchor="middle">{name}</text>'
                )
    top = max(hist.totals) or 1
    bw = (_HI_X1 - _HI_X0) / HIST_BINS
    stack = [0] * HIST_BINS
    for signal in HIST_SIGNALS:
        # 막대마다 아래 왼쪽 모서리에서 상대 좌표로 — 같은 조각이 되풀이돼 압축이 잘 된다.
        d: list[str] = []
        at: tuple[float, float] | None = None
        for i, c in enumerate(hist.counts[signal]):
            if not c:
                continue
            x0 = _HI_X0 + i * bw + 1
            y0 = round(base - stack[i] / top * _HI_PLOT, 1)
            h = round(c / top * _HI_PLOT, 1) or 0.1
            stack[i] += c
            move = f"M{x0:g} {y0:g}" if at is None else f"m{x0 - at[0]:g} {round(y0 - at[1], 1):g}"
            d.append(f"{move}v-{h:g}h{bw - 2:g}v{h:g}z")
            at = (x0, y0)
        if d:
            body.append(f'<path class="fc-hb sig-{signal.value}" d="{"".join(d)}"/>')
    body.append(
        f'<line class="fc-hb-base" x1="{_HI_X0:.0f}" x2="{_HI_X1:.0f}" y1="{base:.0f}" y2="{base:.0f}"/>'
    )
    body.append(
        f'<text class="fc-ch-x" x="{_HI_X0 - 4:.0f}" y="{_HI_TOP + 9:.0f}" text-anchor="end">{top:,}</text>'
    )
    body.append(f'<text class="fc-ch-x" x="{_HI_X0 - 4:.0f}" y="{base:.0f}" text-anchor="end">0</text>')
    edges = _band_edges(band)
    for e in edges:
        xe = x(e)
        body.append(
            f'<line class="fc-ch-edge" x1="{xe:.1f}" x2="{xe:.1f}" y1="{_HI_TOP:.0f}" y2="{base + 3:.0f}"/>'
        )
    row = int(base + 15)
    for cls, text, lx, anchor, ly in _edge_labels(
        edges, lo_v, hi_v, x, hist.unit, "KRW", width=HIST_W, rows=(row, row + 13)
    ):
        body.append(f'<text class="{cls}" x="{lx:.1f}" y="{ly}" text-anchor="{anchor}">{_esc(text)}</text>')
    under, over = sum(hist.under.values()), sum(hist.over.values())
    lo_t, hi_t = format_value(lo_v, hist.unit, "KRW"), format_value(hi_v, hist.unit, "KRW")
    left = f"← {under:,}곳 · {lo_t} 미만" if under else lo_t
    right = f"{hi_t} 초과 · {over:,}곳 →" if over else hi_t
    end_y = row + 28
    body.append(f'<text class="fc-ru-out" x="{_HI_X0:.0f}" y="{end_y}">{_esc(left)}</text>')
    body.append(
        f'<text class="fc-ru-out" x="{_HI_X1:.0f}" y="{end_y}" text-anchor="end">{_esc(right)}</text>'
    )
    body.append("</svg>")
    title = f"{label} — 상장사 {hist.n:,}곳의 값 분포"
    shown = [s for s in HIST_SIGNALS if any(hist.counts[s]) or (band is not None and s in JUDGED_SIGNALS)]
    names = "·".join(s.label for s in shown)
    desc = [
        f"{hist.scale_name} 축, 같은 폭 구간 {HIST_BINS}개, 막대 높이 = 회사 수",
        f"축 {lo_t} ~ {hi_t}" + (f", 밖 왼쪽 {under:,}곳·오른쪽 {over:,}곳" if under or over else ""),
        f"막대 색 = 받은 신호({names}), "
        + ("뒤 띠 = 일반 업종 경계값" if band is not None else "경계값 없음"),
    ]
    parts = _ru_open("fc-hist", chart_id, title, ". ".join(desc) + ".", end_y + 6, HIST_W)
    return Markup("".join(parts + body))


def share_bar_svg(counts: dict[Signal, int], *, chart_id: str) -> Markup | None:
    """판정 막대(개수 축) — 판정된 회사(🟢🟡🔴) = 100%, 위험·주의·정상 순서 고정(정렬 없음).

    Args:
        counts: 신호 → 회사 수.
        chart_id: 그림 id.

    Returns:
        SVG, 판정된 회사가 없으면 None.
    """
    order = (Signal.RED, Signal.YELLOW, Signal.GREEN)
    judged = sum(counts.get(s, 0) for s in order)
    if not judged:
        return None
    body, x, w = [], 0.0, float(RULER_W)
    active = [s for s in order if counts.get(s, 0)]
    for i, s in enumerate(active):
        seg = counts[s] / judged * w
        gap = 2.0 if i < len(active) - 1 else 0.0
        body.append(
            f'<rect class="fc-share-seg sig-{s.value}" x="{x:.1f}" y="1" width="{max(seg - gap, 1):.1f}" '
            f'height="14" rx="2"/>'
        )
        x += seg
    body.append("</svg>")
    desc = " · ".join(f"{s.label} {counts[s]:,}곳" for s in active)
    parts = _ru_open("fc-share", chart_id, f"판정된 {judged:,}곳의 신호", desc + ".", 16)
    return Markup("".join(parts + body))


def waffle_cells(red: int, judged: int) -> int:
    """100칸 가운데 위험 칸 수 — 반올림(나머지는 판정된 다른 칸). 1칸이 안 되면 0.

    Args:
        red: 🔴 회사 수.
        judged: 판정된 회사 수.

    Returns:
        위험 칸 수(0~100).
    """
    return round(red / judged * 100) if judged else 0


def waffle_svg(red: int, judged: int, *, chart_id: str) -> Markup | None:
    """100칸(UI S4) — 한 칸 = 판정된 회사의 1%. 위험 칸은 신호색 ■, 나머지 판정 칸은 회색.

    Args:
        red: 🔴 회사 수.
        judged: 판정된 회사 수.
        chart_id: 그림 id.

    Returns:
        SVG. 위험 칸이 1칸도 안 되거나 판정된 곳이 100곳 미만이면(한 칸이 1곳도 안 된다) None — 문장으로만.
    """
    cells = waffle_cells(red, judged)
    if not cells or judged < 100:
        return None
    # 칸마다 상대 좌표 — 같은 조각이 되풀이돼 압축이 잘 된다.
    paths: dict[str, list[str]] = {"sig-red": [], "rest": []}
    last: dict[str, tuple[int, int]] = {}
    for i in range(100):
        cls = "sig-red" if i < cells else "rest"
        cx, cy = (i % 10) * 13, (i // 10) * 13
        px, py = last.get(cls, (0, 0))
        paths[cls].append(f"{'m' if cls in last else 'M'}{cx - px} {cy - py}h11v11h-11z")
        last[cls] = (cx, cy)
    body = [f'<path class="fc-wf {cls}" d="{"".join(d)}"/>' for cls, d in paths.items() if d]
    body.append("</svg>")
    c = _esc(chart_id)
    parts = [
        f'<svg class="fc-ch fc-wf-svg" viewBox="0 0 128 128" role="img" aria-labelledby="{c}-t" '
        'xmlns="http://www.w3.org/2000/svg">',
        f'<title id="{c}-t">판정된 {judged:,}곳을 100칸으로: 위험 {cells}칸</title>',
    ]
    return Markup("".join(parts + body))
