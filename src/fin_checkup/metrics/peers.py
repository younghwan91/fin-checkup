"""업종 평균 비교 (계획서 4절 "수치 + 업종평균 대비").

절대 임계값만으로는 업종 차이를 못 담는다. 조선사의 부채비율과 소프트웨어사의
부채비율을 같은 자로 재는 건 정확하지 않다. 그래서 같은 업종코드(induty_code)
기업들의 중앙값을 함께 보여준다.

여기서 하는 일은 분포(중앙값·사분위)와 그 안에서 이 회사 값의 자리까지다. 문장에는 등수·백분위를
쓰지 않고 "가운데 50% 위·안·아래" 로만 말한다 — 사이트 분포 띠와 같은 말이고, 순위로 읽히지 않는다.
기계용 숫자 `percentile` 은 정적 JSON 호환을 위해 남긴다.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from enum import Enum

from fin_checkup.metrics.engine import MONEY, Metric
from fin_checkup.metrics.signals import Band, Signal

#: 이보다 표본이 적으면 중앙값을 내지 않는다. 3개사 평균은 평균이라 부르기 어렵다.
MIN_PEERS = 5


class PeerScope(str, Enum):
    """무엇과 견줬는지. 이걸 숨기면 사용자가 근거를 확인할 수 없다."""

    INDUSTRY = "industry"
    MARKET = "market"

    @property
    def label(self) -> str:
        """대조군 범위의 한국어 이름.

        Returns:
            "동종업계" 또는 "전체 상장사".
        """
        return {"industry": "동종업계", "market": "전체 상장사"}[self.value]


class PeerPosition(str, Enum):
    """대조군 가운데 50%(q1~q3)에 견준 이 회사 값의 자리. 값의 크기 쪽이지 좋고 나쁨이 아니다."""

    ABOVE = "above"
    WITHIN = "within"
    BELOW = "below"

    @property
    def text(self) -> str:
        """화면에 쓰는 말 — 사이트 신호 자(`charts.signal_ruler_svg`)·머리 문장과 같다.

        Returns:
            "가운데 50% 위" · "가운데 50% 안" · "가운데 50% 아래".
        """
        return {"above": "가운데 50% 위", "within": "가운데 50% 안", "below": "가운데 50% 아래"}[self.value]


def peer_position(value: float | None, q1: float | None, q3: float | None) -> PeerPosition | None:
    """값이 가운데 50% 위·안·아래 중 어디인가. q1·q3 와 같은 값은 '안'.

    Args:
        value: 이 회사 값.
        q1: 대조군 25 백분위수.
        q3: 대조군 75 백분위수.

    Returns:
        자리, 셋 중 하나라도 없으면 None.
    """
    if value is None or q1 is None or q3 is None:
        return None
    if value > q3:
        return PeerPosition.ABOVE
    if value < q1:
        return PeerPosition.BELOW
    return PeerPosition.WITHIN


def _json_number(value: float | None) -> float | None:
    """JSON 숫자 — 유한하지 않으면 없음(0 으로 채우지 않는다), 소수 여섯째 자리 반올림.

    Args:
        value: 원래 값.

    Returns:
        반올림한 값 또는 None.
    """
    if value is None or not math.isfinite(value):
        return None
    return round(value, 6)


#: 업종 안 자리를 말할 최소 표본(DS E1). 그보다 작으면 다섯에 하나꼴로 자리 판정이 표본 우연으로 뒤집힌다.
POSITION_MIN_PEERS = 10


@dataclass(frozen=True)
class PeerStat:
    """한 지표의 대조군 분포."""

    metric_key: str
    median: float
    sample_size: int
    scope: PeerScope = PeerScope.INDUSTRY
    #: 대상 기업의 값이 업종 내에서 차지하는 백분위(0~100). 값이 없으면 None.
    percentile: float | None = None
    higher_is_better: bool = True
    #: 표시 단위. 금액 지표를 그대로 찍으면 -846,681,792.00 같은 게 나온다.
    unit: str = ""
    currency: str = "KRW"
    #: 분포 모양 — 10·25·75·90 백분위수 (inclusive 방식). 분포 그림(`site/charts.py`)이 쓴다.
    p10: float | None = None
    q1: float | None = None
    q3: float | None = None
    p90: float | None = None
    #: 분포에 놓아 볼 이 회사 값. ⊘·⚫ 이면 None — 자리를 말하지 않는다(분포 띠도 그리지 않는다).
    value: float | None = None

    def _text(self, value: float) -> str:
        """값을 화면에 쓰는 모양으로(금액 지표는 통화 단위).

        Args:
            value: 분포의 한 값.

        Returns:
            값 문자열.
        """
        from fin_checkup.format import format_money

        if self.unit == MONEY:
            return format_money(value, self.currency)
        return f"{value:,.2f}{self.unit}"

    @property
    def median_text(self) -> str:
        """중앙값을 화면에 쓰는 모양으로(금액 지표는 통화 단위).

        Returns:
            중앙값 문자열.
        """
        return self._text(self.median)

    @property
    def position(self) -> PeerPosition | None:
        """이 회사 값이 가운데 50% 위·안·아래 중 어디인가.

        Returns:
            자리. 값이나 사분위가 없거나 표본이 `POSITION_MIN_PEERS` 보다 작으면 None.
        """
        if self.sample_size < POSITION_MIN_PEERS:
            return None
        return peer_position(self.value, self.q1, self.q3)

    @property
    def position_text(self) -> str | None:
        """"가운데 50% 위" 처럼 자리를 말로. 등수·백분위는 쓰지 않는다 — 순위로 읽힌다.

        Returns:
            자리 문장 조각, 자리가 없으면 None.
        """
        position = self.position
        return position.text if position else None

    @property
    def summary(self) -> str:
        """무엇과, 몇 곳과 견줬고, 이 회사 값이 분포의 어디쯤인지를 한 줄로.

        "동종업계 34개사 중앙값 4.30% · 이 회사는 가운데 50%(2.10% ~ 8.40%) 위". 예전 "상위 N%" 는 순위로
        읽혔고 화면(분포 띠)과 말이 달랐다(2026-12-14 분석).

        Returns:
            대조군 요약 문장.
        """
        head = f"{self.scope.label} {self.sample_size}개사 중앙값 {self.median_text}"
        if self.q1 is None or self.q3 is None:
            return head
        spread = f"가운데 50%({self._text(self.q1)} ~ {self._text(self.q3)})"
        position = self.position
        if position is None:
            return f"{head} · {spread}"
        side = {PeerPosition.ABOVE: " 위", PeerPosition.WITHIN: " 안", PeerPosition.BELOW: " 아래"}[position]
        return f"{head} · 이 회사는 {spread}{side}"

    def to_json(self) -> dict[str, object]:
        """정적 JSON `metrics[].peer` 와 MCP `metrics[].peer` 의 한 모양 (`docs/api-static.md`).

        앞의 일곱 필드는 schema 1 그대로이고 분포·자리는 그 뒤에 더한다 — 지우거나 뜻을 바꾸지 않는다.

        Returns:
            대조군 객체.
        """
        position = self.position
        return {
            "scope": self.scope.value,
            "scope_label": self.scope.label,
            "sample_size": self.sample_size,
            "median": _json_number(self.median),
            "median_text": self.median_text,
            "percentile": _json_number(self.percentile),
            "summary": self.summary,
            "p10": _json_number(self.p10),
            "q1": _json_number(self.q1),
            "q3": _json_number(self.q3),
            "p90": _json_number(self.p90),
            "position": position.value if position else None,
        }


@dataclass(frozen=True)
class SelfDelta:
    """작년의 자기 자신과 견준 결과.

    업종·시장 대조군이 "남들과 비교해 어디쯤"이라면 이건 "우리가 나아졌나"다.
    둘은 서로를 대신하지 못한다 — 업종 전체가 나빠진 해에는 업종 가운데 50% 위여도 작년보다
    나쁠 수 있다.
    """

    metric_key: str
    previous: float
    current: float
    #: 엔진 경계값(Band.higher_is_better)의 방향. 경계값이 없는 지표(회전율)는 None —
    #: 좋아졌다·나빠졌다를 말하지 않는다.
    higher_is_better: bool | None
    unit: str = ""
    currency: str = "KRW"
    #: `previous` 를 잰 신호. 작년 보고서의 신호를 옆에 두면 재작성된 회사에서 "-0.16% … 주의" 가 된다.
    previous_signal: Signal | None = None
    #: 판정한 경계값. 지표 값과 같은 자릿수로 적는다 — 0.99917 이 한쪽에선 0.999배, 다른 쪽에선 1.00배였다.
    band: Band | None = None

    @property
    def unchanged(self) -> bool:
        """화면에 같은 숫자로 보이면 같다 — "10.00% → 10.00% (0.00%p 낮아짐)" 을 쓰지 않는다.

        Returns:
            화면에 보이는 숫자가 같으면 True.
        """
        if self.unit == MONEY:
            return self.current == self.previous
        return self._text(self.previous) == self._text(self.current)

    @property
    def improved(self) -> bool | None:
        """엔진 기준으로 좋아진 쪽인가. 같거나 경계값이 없는 지표면 None.

        Returns:
            좋아졌으면 True, 나빠졌으면 False, 말할 수 없으면 None.
        """
        if self.unchanged or self.higher_is_better is None:
            return None
        return self.current > self.previous if self.higher_is_better else self.current < self.previous

    def _text(self, value: float) -> str:
        """값을 화면에 쓰는 모양으로(금액 지표는 통화 단위).

        Args:
            value: 지표 값.

        Returns:
            값 문자열.
        """
        from fin_checkup.format import format_value

        return format_value(value, self.unit, self.currency, self.band)

    @property
    def before_text(self) -> str:
        """작년 값 문자열.

        Returns:
            `previous` 를 화면 모양으로.
        """
        return self._text(self.previous)

    @property
    def after_text(self) -> str:
        """올해 값 문자열.

        Returns:
            `current` 를 화면 모양으로.
        """
        return self._text(self.current)

    @property
    def values_text(self) -> str:
        """"작년 27.93% → 올해 29.94%".

        Returns:
            작년·올해 값을 이은 문자열.
        """
        return f"작년 {self.before_text} → 올해 {self.after_text}"

    @property
    def change_text(self) -> str:
        """값이 어느 쪽으로 얼마나 움직였나 — 평가 없이. "2.01%p 높아짐"·"80억원 늘어남".

        퍼센트 지표의 차이는 %p(118% → 142% 는 '24% 늘었다' 가 아니다). 배는 단위를 떼어 적는다 —
        "1.50배 높아짐" 은 '1.5배가 됐다' 로 읽힌다.

        Returns:
            움직인 크기와 방향 문자열.
        """
        up = self.current > self.previous
        if self.unit == MONEY:
            return f"{self._text(abs(self.current - self.previous))} {'늘어남' if up else '줄어듦'}"
        # 보이는 두 숫자의 차이로 — 0.5847 → 0.5884 를 "0.58 → 0.59 (0.00 높아짐)" 으로 쓰지 않는다.
        from fin_checkup.format import value_decimals

        digits = max(value_decimals(self.current, self.band), value_decimals(self.previous, self.band))
        gap = abs(round(self.current, digits) - round(self.previous, digits))
        unit = {"%": "%p", "배": ""}.get(self.unit, self.unit)
        return f"{gap:,.{digits}f}{unit} {'높아짐' if up else '낮아짐'}"

    @property
    def direction_text(self) -> str:
        """그 움직임이 엔진 경계값의 방향으로 어느 쪽인가. 경계값이 없으면 빈 문자열.

        Returns:
            "높을수록 좋게 보는 지표라 좋아진 쪽" 같은 문자열, 경계값이 없으면 빈 문자열.
        """
        if self.improved is None:
            return ""
        side = "높을수록" if self.higher_is_better else "낮을수록"
        return f"{side} 좋게 보는 지표라 {'좋아진' if self.improved else '나빠진'} 쪽"

    @property
    def summary(self) -> str:
        """한 줄 — "작년 118.70% → 올해 142.16% (23.46%p 높아짐 · 낮을수록 좋게 보는 지표라 나빠진 쪽)".

        값의 움직임(높아짐)과 평가(나빠진 쪽)를 따로 적는다. 예전 "작년 118.70% ↑ 악화" 는 화살표와
        낱말이 서로 반대로 읽혔다(2026-11-21 사용성 조사). JSON `delta.summary`·Streamlit·MCP 가
        이 문장을 쓴다.

        Returns:
            전년 대비 한 줄 문장.
        """
        if self.unchanged:
            return f"작년과 같음 ({self.before_text})"
        tail = " · ".join(t for t in (self.change_text, self.direction_text) if t)
        return f"{self.values_text} ({tail})"


def self_delta(
    metric: Metric,
    previous_value: float | None,
    currency: str = "KRW",
    previous_signal: Signal | None = None,
) -> SelfDelta | None:
    """지표 하나의 전년 대비. 어느 한쪽이라도 없으면 None.

    Args:
        metric: 올해 지표.
        previous_value: 작년 값.
        currency: 금액 지표에 쓸 통화.
        previous_signal: 작년 값을 잰 신호.

    Returns:
        전년 대비 결과, 값이 모자라면 None.
    """
    if metric.value is None or previous_value is None:
        return None
    return SelfDelta(
        metric_key=metric.key,
        previous=previous_value,
        current=metric.value,
        higher_is_better=metric.band.higher_is_better if metric.band else None,
        unit=metric.unit,
        currency=currency,
        previous_signal=previous_signal,
        band=metric.band,
    )


def peer_stats(
    metric: Metric,
    peer_values: list[float],
    min_peers: int = MIN_PEERS,
    currency: str = "KRW",
    scope: PeerScope = PeerScope.INDUSTRY,
) -> PeerStat | None:
    """같은 업종 기업들의 같은 지표 값 목록으로 분포를 낸다.

    peer_values에는 대상 기업 자신의 값이 포함돼 있어도 되고 없어도 된다.

    Args:
        metric: 대상 기업의 지표.
        peer_values: 대조군 기업들의 같은 지표 값.
        min_peers: 분포를 낼 최소 표본 수.
        currency: 금액 지표에 쓸 통화.
        scope: 대조군 범위(동종업계·전체 상장사).

    Returns:
        대조군 분포, 표본이 모자라면 None.
    """
    values = [v for v in peer_values if v is not None]
    if len(values) < min_peers:
        return None

    higher_is_better = metric.band.higher_is_better if metric.band is not None else True
    median = statistics.median(values)
    q1 = q3 = p10 = p90 = None
    if len(values) >= 2:
        q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
        deciles = statistics.quantiles(values, n=10, method="inclusive")
        p10, p90 = deciles[0], deciles[-1]

    percentile: float | None = None
    if metric.value is not None:
        below = sum(1 for v in values if v < metric.value)
        ties = sum(1 for v in values if v == metric.value)
        # 동점은 절반만 아래로 세는 통상적 정의.
        raw = (below + ties / 2) / len(values) * 100
        percentile = raw if higher_is_better else 100 - raw

    # ⊘·⚫ 값은 분포에 놓아 보이지 않는다 — 업종에 맞지 않는 값의 자리는 뜻이 없다.
    placed = None if metric.signal in (Signal.NOT_APPLICABLE, Signal.UNKNOWN) else metric.value

    return PeerStat(
        metric_key=metric.key,
        median=median,
        sample_size=len(values),
        percentile=percentile,
        value=placed,
        higher_is_better=higher_is_better,
        unit=metric.unit,
        currency=currency,
        scope=scope,
        p10=p10,
        q1=q1,
        q3=q3,
        p90=p90,
    )
