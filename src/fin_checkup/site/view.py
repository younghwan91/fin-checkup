"""회사 페이지에 넘길 값 — 문장과 숫자를 미리 만들어 템플릿이 판정하지 않게 한다.

숫자는 `fin_checkup.format`, 경계값 문장·순서·급변은 `fin_checkup.presentation` 을 그대로 쓴다.
Streamlit 화면과 같은 함수라 두 화면의 숫자·문장이 어긋나지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fin_checkup.metrics.redflags import RedFlag
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import FsDiv
from fin_checkup.presentation import (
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
    """지표 하나 — 공유 그림(`site/images`)의 값과 '5년 신호 표' 한 줄."""

    key: str
    label: str
    signal: SignalView
    #: 표시 값 (`presentation.value_text`) — "—" 는 없다: ⚫ 데이터 없음 · ⊘ 판정 안 함 · 값 없는 판정은 사유.
    value_text: str
    #: 연도별 신호 (오래된 해부터).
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
    #: 요약표 연도 칸 (오래된 해부터). 이력이 없으면 빈 튜플.
    history_years: tuple[int, ...] = ()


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
                    MetricRow(
                        key=m.key,
                        label=m.label,
                        signal=SignalView.of(m.signal),
                        value_text=value_text(m, currency),
                        history=history.get(m.key, ()),
                    )
                    for m in metrics
                ],
            )
            for category, metrics in metrics_by_category(result)
        ],
        red_flags=list(data.red_flags),
        changes=changes,
        history_years=heatmap.years if heatmap is not None else (),
    )
