"""급변 감지 — 전기 대비 급격히 나빠진 지표를 골라낸다 (계획서 3절 4번 화면).

"나빠졌다"는 두 가지로 본다.
1. 신호등 등급이 내려갔다 (🟢→🟡, 🟡→🔴).
2. 등급은 같아도 값이 나쁜 방향으로 크게 움직였다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fin_checkup.explain._korean import ro
from fin_checkup.metrics.engine import CheckupResult, Metric
from fin_checkup.metrics.signals import SEVERITY, Signal

#: 등급이 그대로여도 이만큼 나빠졌으면 짚어준다 (상대 변화율, %).
DEFAULT_MOVE_THRESHOLD = 30.0


@dataclass(frozen=True)
class Change:
    """전기 대비 나빠진 지표 하나 — 전후 값·신호와 나빠진 정도."""

    key: str
    label: str
    prior_value: float | None
    current_value: float | None
    prior_signal: Signal
    current_signal: Signal
    unit: str
    #: 등급이 내려갔는지.
    downgraded: bool
    #: 나쁜 방향 상대 변화율(%). 값이 없으면 None.
    move_pct: float | None

    @property
    def summary(self) -> str:
        """나빠진 모양을 한 문장으로(등급 하락, 비율 지표는 %p 차이, 그 밖은 나쁜 방향 변화율).

        Returns:
            요약 문장.
        """
        if self.downgraded:
            return f"{self.prior_signal.label} → {ro(self.current_signal.label)} 내려갔다."
        if self.unit == "%" and self.prior_value is not None and self.current_value is not None:
            # 비율·증가율은 %p 로 적는다. 상대 변화율은 398.3%→33.2% 를 "92%", -1.94%→-8.49% 를 "338%" 로 적어
            # 무엇이 얼마나 움직였는지 거꾸로 읽히게 한다(2026-12-14 감사). 고르는 기준(상대 30%)은 그대로다.
            gap = abs(self.current_value - self.prior_value)
            return (
                f"전기 {self.prior_value:,.2f}% → 당기 {self.current_value:,.2f}%, "
                f"나쁜 방향으로 {gap:,.2f}%p 움직였다."
            )
        return f"전기 대비 {abs(self.move_pct or 0):.0f}% 나쁜 방향으로 움직였다."


def _higher_is_better(metric: Metric) -> bool:
    """지표가 높을수록 좋은 쪽인가(경계값이 없으면 True).

    Args:
        metric: 지표.

    Returns:
        높을수록 좋으면 True.
    """
    return metric.band.higher_is_better if metric.band is not None else True


def detect_changes(
    current: CheckupResult,
    prior: CheckupResult,
    move_threshold: float = DEFAULT_MOVE_THRESHOLD,
) -> list[Change]:
    """나빠진 지표만 심한 순서로 반환.

    Args:
        current: 올해 진단 결과.
        prior: 전기 진단 결과.
        move_threshold: 등급이 같을 때 짚어 줄 나쁜 방향 상대 변화율(%).

    Returns:
        등급 하락을 앞에, 변화율이 큰 순서로 정렬한 변화 목록.
    """
    prior_by_key = {m.key: m for m in prior.metrics}
    changes: list[Change] = []

    for metric in current.metrics:
        before = prior_by_key.get(metric.key)
        if before is None:
            continue
        # ⊘ 는 "이 업종엔 판정하지 않는다" 다. 경계값이 없어 방향도 없다 — 급변이라 부를 근거가 없다.
        if Signal.NOT_APPLICABLE in (metric.signal, before.signal):
            continue
        # 대체 계정으로 낸 값은 분모가 다르다(이자 지급 40배 → 금융원가 2.5배). 움직임이 아니다.
        if metric.proxy or before.proxy:
            continue

        downgraded = SEVERITY[metric.signal] > SEVERITY[before.signal] and {
            metric.signal,
            before.signal,
        } <= {Signal.GREEN, Signal.YELLOW, Signal.RED}

        move = _bad_move_pct(before.value, metric.value, _higher_is_better(metric))
        if not downgraded and (move is None or move < move_threshold):
            continue

        changes.append(
            Change(
                key=metric.key,
                label=metric.label,
                prior_value=before.value,
                current_value=metric.value,
                prior_signal=before.signal,
                current_signal=metric.signal,
                unit=metric.unit,
                downgraded=downgraded,
                move_pct=move,
            )
        )

    changes.sort(key=lambda c: (c.downgraded, c.move_pct or 0), reverse=True)
    return changes


def _bad_move_pct(
    before: float | None, after: float | None, higher_is_better: bool
) -> float | None:
    """나쁜 방향으로 움직인 정도(%). 좋아졌으면 음수.

    Args:
        before: 전기 값.
        after: 당기 값.
        higher_is_better: 높을수록 좋은 지표인가.

    Returns:
        나쁜 방향 상대 변화율(%), 값이 없거나 전기 값이 0 이면 None.
    """
    if before is None or after is None or before == 0:
        return None
    delta = (after - before) / abs(before) * 100
    return -delta if higher_is_better else delta
