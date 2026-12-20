"""회사 페이지에 넘길 값 — 문장과 숫자를 미리 만들어 템플릿이 판정하지 않게 한다.

숫자는 `fin_checkup.format`, 경계값 문장·순서·급변은 `fin_checkup.presentation` 을 그대로 쓴다.
Streamlit 화면과 같은 함수라 두 화면의 숫자·문장이 어긋나지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fin_checkup.explain.metrics import get_explainer
from fin_checkup.explain.why import why_color
from fin_checkup.metrics.engine import Metric
from fin_checkup.metrics.peers import PeerStat, SelfDelta, peer_position
from fin_checkup.metrics.redflags import RedFlag
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import FsDiv
from fin_checkup.presentation import (
    NOT_JUDGED_TEXT,
    band_short,
    band_text,
    metrics_by_category,
    recent_changes,
    sector_notice,
    summary_chips,
    value_text,
)
from fin_checkup.service import Checkup
from fin_checkup.site.charts import signal_heatmap


@dataclass(frozen=True)
class SignalView:
    """신호 하나. 색만으로 말하지 않는다 — 기호와 글자를 늘 함께 낸다."""

    key: str
    emoji: str
    label: str

    @classmethod
    def of(cls, signal: Signal) -> SignalView:
        """신호 열거값에서 만든다.

        Args:
            signal: 신호.

        Returns:
            CSS 키·이모지·이름을 담은 값.
        """
        return cls(key=signal.value, emoji=signal.emoji, label=signal.label)


@dataclass(frozen=True)
class Chip:
    """요약 칩 하나 — 신호와 그 신호를 받은 지표 수."""

    signal: SignalView
    count: int


@dataclass(frozen=True)
class YearSignal:
    """요약표의 연도별 신호 한 칸 — 히트맵 한 칸을 기호 하나로."""

    year: int
    signal: SignalView


@dataclass(frozen=True)
class MetricRow:
    """지표 카드 하나에 넘길 문장·숫자."""

    key: str
    label: str
    why_text: str
    description: str
    one_liner: str
    signal: SignalView
    #: 표시 값 (`presentation.value_text`) — "—" 는 없다: ⚫ 데이터 없음 · ⊘ 판정 안 함 · 값 없는 판정은 사유.
    value_text: str
    formula: str
    band_text: str
    #: 요약표용으로 줄인 경계값 (`presentation.band_short`).
    band_short: str
    #: 엔진의 비고. ⊘ 면 "대신 볼 것", ⚫ 면 왜 값이 없는지.
    note: str
    #: 작년의 자기 자신과 견준 한 줄(JSON `delta.summary` 와 같은 문장). 견줄 값이 없으면 빈 문자열.
    delta_text: str
    #: 카드에서는 같은 내용을 짧게 나눠 쓴다 — "27.93% → 29.94%" / "2.01%p 높아짐" / 평가(없으면 빈 문자열).
    #: 같으면 delta_values 만 "작년과 같음 (…)".
    delta_values: str
    delta_change: str
    delta_direction: str
    missing: bool
    not_applicable: bool
    #: ⊘ 인데 값이 있으면 "판정 안 함" — 값은 흐리게 보이고 이 말이 곁에 붙는다. 아니면 빈 문자열.
    value_note: str = ""
    #: 값 칸을 흐리게 쓸지 (⚫·⊘). 일반 업종 경계값으로 보면 ⊘ 값이 위험처럼 읽힌다.
    dim: bool = False
    #: 요약표 한 줄용 — "동종업계 중앙값 4.30% · 가운데 50% 위". 대조군이 없거나 ⊘·⚫ 이면 빈 문자열.
    peer_text: str = ""
    #: 요약표 한 줄용 — "작년 10.88%" / "작년과 같음". 견줄 값이 없으면 빈 문자열.
    delta_short: str = ""
    #: 요약표의 연도별 신호 (오래된 해부터). 히트맵을 대신한다.
    history: tuple[YearSignal, ...] = ()


@dataclass(frozen=True)
class MetricGroup:
    """지표 분류 하나와 그 분류의 지표 카드들."""

    category: str
    rows: list[MetricRow]


@dataclass(frozen=True)
class ChangeRow:
    """작년보다 나빠진 지표 하나 — 등급이 내려갔거나, 같은 등급 안에서 크게 움직였다(`metrics.changes`)."""

    label: str
    summary: str
    prior: SignalView
    current: SignalView
    #: 등급이 내려갔는지. 아니면 같은 등급 안에서 나쁜 방향으로 크게 움직인 것이다.
    downgraded: bool = False


@dataclass(frozen=True)
class ChangesView:
    """직전 사업연도보다 나빠진 지표들(등급 하락 + 같은 등급 안의 큰 움직임)."""

    prior_year: int
    latest_year: int
    rows: list[ChangeRow]


@dataclass(frozen=True)
class CompanyView:
    """회사 페이지 템플릿에 넘길 값 전부."""

    name: str
    stock_code: str
    corp_code: str
    market: str
    year: int
    report_label: str
    statement_label: str
    sector_label: str
    sector_notice: str
    currency: str
    years: list[int]
    chips: list[Chip]
    groups: list[MetricGroup]
    red_flags: list[RedFlag]
    #: 직전 사업연도가 캐시에 없으면 None.
    changes: ChangesView | None
    glance_points: list[str]
    #: 요약표 연도 칸 (오래된 해부터). 이력이 없으면 빈 튜플.
    history_years: tuple[int, ...] = ()


def _row(
    metric: Metric,
    currency: str,
    delta: SelfDelta | None,
    peer_stat: PeerStat | None,
    sector: Sector,
    history: tuple[YearSignal, ...] = (),
) -> MetricRow:
    """지표 하나를 카드·요약표 값으로 — 표시 값·계산식·경계값 문장·작년 대비·대조군 위치·연도별 신호.

    Args:
        metric: 엔진이 계산한 지표.
        currency: 금액 통화 코드.
        delta: 작년의 자기 자신과 견준 값. 없으면 None.
        peer_stat: 대조군 통계. 요약표의 중앙값·위치 글자에만 쓴다.
        sector: 회사 업종.
        history: 연도별 신호 (오래된 해부터).

    Returns:
        카드 하나의 값.

    Raises:
        KeyError: 지표 해설이 없는 key 일 때 (`get_explainer`).
    """
    explainer = get_explainer(metric.key)
    return MetricRow(
        key=metric.key,
        label=metric.label,
        why_text=why_color(metric, None, None, sector=sector, currency=currency),
        description=explainer.why_look,
        one_liner=explainer.one_liner,
        signal=SignalView.of(metric.signal),
        value_text=value_text(metric, currency),
        value_note=NOT_JUDGED_TEXT
        if metric.signal is Signal.NOT_APPLICABLE and metric.value
        else "",
        dim=metric.signal in (Signal.UNKNOWN, Signal.NOT_APPLICABLE),
        formula=metric.formula,
        band_text=band_text(metric),
        band_short=band_short(metric),
        note=metric.note,
        delta_text=delta.summary if delta is not None else "",
        delta_values=""
        if delta is None
        else delta.summary
        if delta.unchanged
        else f"{delta.before_text} → {delta.after_text}",
        delta_change="" if delta is None or delta.unchanged else delta.change_text,
        delta_direction="" if delta is None else delta.direction_text,
        missing=metric.signal is Signal.UNKNOWN,
        not_applicable=metric.signal is Signal.NOT_APPLICABLE,
        peer_text=_peer_text(metric, peer_stat),
        delta_short=_delta_short(metric, delta),
        history=history,
    )


def _peer_text(metric: Metric, stat: PeerStat | None) -> str:
    """요약표의 대조군 글자 — 중앙값과 가운데 50% 위/안/아래. 순위·백분위 숫자는 쓰지 않는다.

    회사 카드의 분포 띠(`charts.peer_strip`)와 같은 조건에서만 낸다 — ⊘·⚫ 를 분포에 올리면 판정처럼 읽힌다.

    Args:
        metric: 이 회사의 지표.
        stat: 대조군 분포. 없으면 None.

    Returns:
        "동종업계 중앙값 4.30% · 가운데 50% 위", 낼 수 없으면 빈 문자열.
    """
    if stat is None or metric.value is None or metric.signal in (Signal.NOT_APPLICABLE, Signal.UNKNOWN):
        return ""
    head = f"{stat.scope.label} 중앙값 {stat.median_text}"
    if stat.q1 is None or stat.q3 is None:
        return head
    position = peer_position(metric.value, stat.q1, stat.q3)
    return f"{head} · {position.text}" if position else head


def _delta_short(metric: Metric, delta: SelfDelta | None) -> str:
    """요약표의 작년 대비 — 값의 움직임만, 평가 없이 (평가는 카드가 따로 적는다).

    Args:
        metric: 이 회사의 지표.
        delta: 작년의 자기 자신과 견준 값. 없으면 None.

    Returns:
        "작년 10.88%" · "작년과 같음", 견줄 값이 없으면 빈 문자열. 움직인 크기·평가는 카드가 적는다.
    """
    if delta is None or metric.value is None:
        return ""
    return "작년과 같음" if delta.unchanged else f"작년 {delta.before_text}"


def _glance_points(data: Checkup, changes: ChangesView | None) -> list[str]:
    """한눈에 보기 맨 위 '측정 요약' — LLM 없이 공시 수치·신호만으로 '그래서 무엇을 먼저 볼까'를 짚는다.

    Args:
        data: 회사 건강검진 결과.
        changes: 작년보다 나빠진 지표들. 직전 사업연도가 없으면 None.

    Returns:
        요약 문장들 (위험 신호·경계값 밖 지표·작년 대비 변화·⊘/⚫ 지표 수).
    """
    result = data.result
    currency = result.currency
    points: list[str] = []

    if data.red_flags:
        labels = ", ".join(f.label for f in data.red_flags)
        points.append(f"재무제표로 확인된 위험 신호 {len(data.red_flags)}건이 있습니다: {labels}.")

    reds = [m for m in result.metrics if m.signal is Signal.RED]
    yellows = [m for m in result.metrics if m.signal is Signal.YELLOW]
    greens = [m for m in result.metrics if m.signal is Signal.GREEN]
    if reds or yellows:
        chunks = []
        if reds:
            chunks.append("위험 " + ", ".join(f"{m.label}({value_text(m, currency)})" for m in reds[:3]))
        if yellows:
            names = ", ".join(f"{m.label}({value_text(m, currency)})" for m in yellows[:3])
            chunks.append(f"주의 {names}")
        points.append("경계값을 벗어난 지표를 먼저 보세요: " + " · ".join(chunks) + ".")
    elif greens and not data.red_flags:
        points.append(
            f"판정 가능한 지표 {len(greens)}개가 모두 정상 구간이며, "
            "자본잠식·연속 영업손실 같은 위험 신호는 없습니다."
        )

    if changes is not None and changes.rows:
        # 목록에는 등급이 그대로인 큰 움직임도 들어 있다 — 전부 '등급이 바뀐' 이라고 세면 등급 변화가 0 인
        # 회사(2025 사업연도 552곳)에서 거짓이 된다(2026-12-14 감사). 두 가지를 따로 센다.
        names = ", ".join(r.label for r in changes.rows[:3])
        more = " 외" if len(changes.rows) > 3 else ""
        down = sum(1 for r in changes.rows if r.downgraded)
        kinds = []
        if down:
            kinds.append(f"등급이 내려간 것 {down}개")
        if len(changes.rows) - down:
            kinds.append(f"같은 등급 안에서 크게 움직인 것 {len(changes.rows) - down}개")
        points.append(
            f"작년보다 나쁜 방향으로 움직인 지표 {len(changes.rows)}개가 있습니다"
            f" — {' · '.join(kinds)} ({names}{more})."
        )
    elif data.deltas:
        better = sum(1 for d in data.deltas.values() if d.improved is True)
        worse = sum(1 for d in data.deltas.values() if d.improved is False)
        if better or worse:
            points.append(
                f"작년과 견주면 경계값 기준으로 좋아진 쪽 {better}개, "
                f"나빠진 쪽 {worse}개입니다 — 변화 폭은 아래 카드에서 확인하세요."
            )

    na_cnt = sum(1 for m in result.metrics if m.signal is Signal.NOT_APPLICABLE)
    unk_cnt = sum(1 for m in result.metrics if m.signal is Signal.UNKNOWN)
    if na_cnt or unk_cnt:
        extra = []
        if na_cnt:
            extra.append(f"판정하지 않는 지표(해당 없음) {na_cnt}개")
        if unk_cnt:
            extra.append(f"값을 낼 수 없는 지표(데이터 없음) {unk_cnt}개")
        points.append(" · ".join(extra) + "가 있습니다.")

    return points


def company_view(data: Checkup) -> CompanyView:
    """건강검진 결과를 회사 페이지 값으로 — 템플릿은 판정하지 않고 배치만 한다.

    Args:
        data: 회사 건강검진 결과 (`history` 가 비어 있지 않아야 한다).

    Returns:
        회사 페이지 템플릿에 넘길 값.
    """
    latest = data.history[-1]
    result = data.result
    currency = result.currency

    window = recent_changes(data)
    changes = (
        None
        if window is None
        else ChangesView(
            prior_year=window.prior_year,
            latest_year=window.latest_year,
            rows=[
                ChangeRow(
                    label=c.label,
                    summary=c.summary,
                    prior=SignalView.of(c.prior_signal),
                    current=SignalView.of(c.current_signal),
                    downgraded=c.downgraded,
                )
                for c in window.changes
            ],
        )
    )

    heatmap = signal_heatmap(data)
    history: dict[str, tuple[YearSignal, ...]] = {}
    if heatmap is not None:
        for hm_row in heatmap.rows:
            history[hm_row.key] = tuple(
                YearSignal(cell.year, SignalView.of(Signal(cell.signal_key))) for cell in hm_row.cells
            )

    return CompanyView(
        name=data.corp.corp_name,
        stock_code=data.corp.stock_code,
        corp_code=data.corp.corp_code,
        market=data.company.market.value if data.company and data.company.market else "",
        year=latest.bsns_year,
        report_label=latest.reprt_code.label,
        statement_label="연결재무제표" if latest.fs_div is FsDiv.CFS else "개별재무제표",
        sector_label=result.sector.label,
        sector_notice=sector_notice(data),
        currency=currency,
        years=[f.bsns_year for f in data.history],
        chips=[Chip(SignalView.of(s), n) for s, n in summary_chips(result)],
        groups=[
            MetricGroup(
                category=category.value,
                rows=[
                    _row(
                        m, currency, data.deltas.get(m.key), data.peers.get(m.key), result.sector,
                        history.get(m.key, ()),
                    )
                    for m in metrics
                ],
            )
            for category, metrics in metrics_by_category(result)
        ],
        red_flags=list(data.red_flags),
        changes=changes,
        glance_points=_glance_points(data, changes),
        history_years=heatmap.years if heatmap is not None else (),
    )
