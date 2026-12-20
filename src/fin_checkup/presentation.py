"""화면이 공통으로 쓰는 표시 규칙 — Streamlit·정적 사이트가 같은 문장을 내게 한다.

판정은 `metrics/` 가 한다. 여기는 그 판정을 사람이 읽는 문장·순서로 옮기는 자리다.
같은 규칙을 화면마다 따로 쓰면 한쪽만 고쳐져 두 화면이 서로 다른 말을 한다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fin_checkup.explain._korean import ro
from fin_checkup.format import format_metric
from fin_checkup.metrics.changes import Change, detect_changes
from fin_checkup.metrics.engine import BREAK_EVEN_NOTE, MONEY, Category, CheckupResult, Metric, checkup
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import SEVERITY, Band, Signal
from fin_checkup.service import Checkup

#: 요약 줄에 항상 보일 신호. 나머지(측정값·해당없음·데이터없음)는 0이면 감춘다.
PRIMARY_SIGNALS = (Signal.RED, Signal.YELLOW, Signal.GREEN)
SECONDARY_SIGNALS = (Signal.NEUTRAL, Signal.NOT_APPLICABLE, Signal.UNKNOWN)


#: 값 칸 글자. "—" 를 쓰지 않는다 — 국내 재무제표에서 "-" 는 0 을 뜻하는 관행이라 ⚫·⊘·값 없이 판정된
#: 신호가 한 기호로 섞여 0 으로 읽혔다(2026-12-14 분석 보고). 상태마다 다른 말을 적는다.
NO_DATA_TEXT = "데이터 없음"
NOT_JUDGED_TEXT = "판정 안 함"
#: 값 없이 판정된 신호의 짧은 사유 — (엔진 비고에 든 말, 값 칸 글자). 앞에서부터 맞춰 본다.
#: 엔진에 값 없이 판정하는 경로를 더하면 여기에도 더한다 (`tests/test_value_cell.py` 가 본다).
_JUDGED_REASONS: tuple[tuple[str, str], ...] = (
    (BREAK_EVEN_NOTE, "손익 0"),
    ("흑자로 돌아섰다", "흑자 전환"),
    ("적자가 이어", "적자 지속"),
    ("자본잠식", "자본잠식"),
    ("무차입", "이자비용 0"),
)
#: 사유를 짧게 못 줄인 경우 — 카드의 '왜 이 색' 문장이 말한다.
JUDGED_FALLBACK = "값 없이 판정 · 카드 참고"


def judged_reason(metric: Metric) -> str:
    """값 없이 판정된 신호의 사유를 값 칸에 들어갈 만큼 짧게.

    Args:
        metric: 값이 없고 신호가 붙은 지표.

    Returns:
        "적자 지속" 같은 사유, 맞는 것이 없으면 `JUDGED_FALLBACK`.
    """
    for needle, reason in _JUDGED_REASONS:
        if needle in metric.note:
            return reason
    return JUDGED_FALLBACK


def value_text(metric: Metric, currency: str = "KRW") -> str:
    """값 칸 한 줄 — 화면·정적 JSON(`value_text`)·카드 그림이 같은 글자를 쓴다. "—" 는 내지 않는다.

    - ⚫ → "데이터 없음"
    - ⊘ → 값이 없거나 0 이면 "판정 안 함"(판정하지 않는 지표의 0.00회는 나쁜 값으로 읽힌다), 아니면 값
    - 값 없이 판정된 신호(흑자 전환·적자 지속·자본잠식 …) → 그 사유
    - 그 밖 → `format.format_metric`

    Args:
        metric: 지표.
        currency: 금액 지표의 통화.

    Returns:
        값 칸 글자.
    """
    if metric.signal is Signal.UNKNOWN:
        return NO_DATA_TEXT
    if metric.signal is Signal.NOT_APPLICABLE and not metric.value:
        return NOT_JUDGED_TEXT
    if metric.value is None:
        return judged_reason(metric)
    return format_metric(metric, currency)


def band_text(metric: Metric) -> str:
    """판정 경계값을 한 줄로. 왜 이 색인지 감추지 않는다.

    Args:
        metric: 지표.

    Returns:
        경계값 문장(⊘·경계값 없는 지표는 그 사실).
    """
    if metric.signal is Signal.NOT_APPLICABLE and metric.band is None:
        return "이 업종에는 판정 기준을 적용하지 않음 — 아래 '대신 볼 것' 참고."
    if metric.band is None:
        return "절대 기준 없음 — 추이와 업종 비교로 판단할 항목."
    return band_phrase(metric.band, metric.unit)


def band_phrase(band: Band, metric_unit: str) -> str:
    """경계값 하나를 한 줄로 (회사 카드·시장 전체 카드가 같은 말을 쓴다).

    Args:
        band: 경계값 묶음.
        metric_unit: 지표 단위(금액 지표는 단위를 붙이지 않는다).

    Returns:
        "정상 … 이상 · 주의 … 이상 · 그 미만은 위험" 같은 문장.
    """
    unit = "" if metric_unit == MONEY else metric_unit
    # 정상과 주의 경계가 같으면(영업활동현금흐름·FCF 의 0) 🟡 구간이 없다. "주의 0 이상" 을 적으면
    # 주의 구간이 있는 것처럼 읽힌다 — 에이전트 답에도 그대로 옮겨졌다(2026-11-22 직접 써 보고 발견).
    if band.higher_is_better:
        if band.good == band.warn:
            return f"정상 {band.good}{unit} 이상 · 그 미만은 위험 (주의 구간 없음)"
        return f"정상 {band.good}{unit} 이상 · 주의 {band.warn}{unit} 이상 · 그 미만은 위험"
    if band.good == band.warn:
        return f"정상 {band.good}{unit} 이하 · 그 초과는 위험 (주의 구간 없음)"
    return f"정상 {band.good}{unit} 이하 · 주의 {band.warn}{unit} 이하 · 그 초과는 위험"


def band_short(metric: Metric) -> str:
    """요약표 한 줄에 들어갈 만큼 줄인 경계값 — 숫자는 `band_phrase` 와 같고 '그 미만은 위험' 꼬리만 뺀다.

    Args:
        metric: 지표.

    Returns:
        "정상 7% 이상 · 주의 0% 이상" 같은 글자(⊘·경계값 없는 지표는 그 사실).
    """
    if metric.signal is Signal.NOT_APPLICABLE and metric.band is None:
        return "이 업종엔 적용 안 함"
    band = metric.band
    if band is None:
        return "절대 기준 없음 · 업종과 견줌"
    unit = "" if metric.unit == MONEY else metric.unit
    side = "이상" if band.higher_is_better else "이하"
    if band.good == band.warn:
        rest = "미만 위험" if band.higher_is_better else "초과 위험"
        return f"정상 {band.good}{unit} {side} · {rest}"
    return f"정상 {band.good}{unit} {side} · 주의 {band.warn}{unit} {side}"


def summary_chips(result: CheckupResult) -> list[tuple[Signal, int]]:
    """신호 개수 요약. 정상/주의/위험은 늘 보이고, 나머지는 실제로 있을 때만.

    Args:
        result: 진단 결과.

    Returns:
        (신호, 개수) 목록 — 정상·주의·위험 순, 그 뒤에 0 이 아닌 나머지.
    """
    counts = result.counts
    chips = [(s, counts[s]) for s in PRIMARY_SIGNALS]
    chips += [(s, counts[s]) for s in SECONDARY_SIGNALS if counts[s]]
    return chips


def metrics_by_category(result: CheckupResult) -> list[tuple[Category, list[Metric]]]:
    """지표 묶음별로, 묶음 안에서는 나쁜 것부터. 사용자가 먼저 봐야 할 건 위험한 쪽이다.

    Args:
        result: 진단 결과.

    Returns:
        (분류, 나쁜 순으로 정렬한 지표 목록) 목록, 지표가 있는 분류만.
    """
    groups: list[tuple[Category, list[Metric]]] = []
    for category in Category:
        metrics = result.by_category(category)
        if metrics:
            groups.append((category, sorted(metrics, key=lambda m: -SEVERITY[m.signal])))
    return groups


@dataclass(frozen=True)
class RecentChanges:
    """직전 사업연도 대비 급격히 나빠진 지표."""

    prior_year: int
    latest_year: int
    changes: list[Change]


def recent_changes(data: Checkup) -> RecentChanges | None:
    """직전 사업연도와 견준 급변. 두 해가 없으면 None.

    업종을 넘긴다 — 빼면 은행의 부채비율이 일반 기업 기준으로 판정돼 ⊘ 가 🔴 로 둔갑한다.
    전전년은 있으면 쓴다(작년 성장성 지표용). 없으면 성장성만 비교에서 빠진다.

    Args:
        data: 회사 진단 결과(재무 이력 포함).

    Returns:
        급변 목록, 직전 사업연도가 없으면 None.
    """
    by_year = {f.bsns_year: f for f in data.history}
    latest = data.history[-1] if data.history else None
    prev = by_year.get(latest.bsns_year - 1) if latest else None
    if latest is None or prev is None:
        return None
    prev2 = by_year.get(prev.bsns_year - 1)
    sector = data.result.sector
    changes = detect_changes(data.result, checkup(prev, prev2, sector=sector))
    return RecentChanges(prior_year=prev.bsns_year, latest_year=latest.bsns_year, changes=changes)


def sector_notice(data: Checkup) -> str:
    """일반 업종이 아니면, 일부 지표를 ⊘ 로 두는 이유를 한 줄로.

    Args:
        data: 회사 진단 결과.

    Returns:
        안내 문장, 일반 업종이면 빈 문자열.
    """
    sector = data.result.sector
    if sector is Sector.GENERAL:
        return ""
    return (
        f"이 회사는 {ro(sector.label)} 분류돼, 업종에 맞지 않는 지표는 ⊘으로 표시하고 판정하지 않습니다. "
        "각 지표의 '대신 볼 것'을 참고하세요."
    )
