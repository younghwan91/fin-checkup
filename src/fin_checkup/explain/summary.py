"""회사 하나의 측정 결과를 평이한 한국어 사실 문단으로 — 정적 JSON `summary_ko`, 회사 마크다운 첫머리.

사실만 적는다: 어느 보고서로 쟀는지, 신호 개수(`presentation.summary_chips` 와 같은 칸), 🔴·🟡 구간의 지표
(엔진 순서), ⊘·⚫ 지표와 그 이유(엔진 메모에서), 재무제표로 확인된 위험 신호. 회사 전체를 평가하는 말·순위·권유는 넣지 않는다.
끝 문장은 신호등이 판단이 아니라는 것 (회사 화면 '한눈에 보기' 와 같은 뜻).
"""

from __future__ import annotations

from fin_checkup.explain.why import short_reason
from fin_checkup.format import format_metric
from fin_checkup.metrics.engine import Metric
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import FsDiv
from fin_checkup.presentation import summary_chips
from fin_checkup.service import Checkup

#: 끝 문장. 테스트가 이 문장을 본다.
NOT_A_JUDGMENT = "각 신호는 지표 하나가 경계값의 어느 구간에 있는지 잰 결과이며, 회사 전체에 대한 평가나 투자 판단이 아닙니다."


def statement_label(fs_div: FsDiv) -> str:
    """재무제표 구분의 한국어 이름.

    Args:
        fs_div: 연결(CFS)·개별(OFS) 구분.

    Returns:
        "연결재무제표" 또는 "개별재무제표".
    """
    return "연결재무제표" if fs_div is FsDiv.CFS else "개별재무제표"


def by_reason(metrics: list[Metric], signal: Signal) -> list[tuple[str, list[str]]]:
    """그 신호(⊘·⚫)인 지표를 이유별로 묶는다 — 이유는 엔진 메모에서(`why.short_reason`), 처음 나온 순서.

    ⊘ 를 모두 '업종에 맞지 않아', ⚫ 를 모두 '계정을 찾지 못함' 이라고 적으면 적자로 ⊘ 가 된 현금흐름 비율·
    매출 0·첫 사업연도·자본잠식 칸이 틀린 이유를 말한다(2026-12-14 감사: ⊘ 1,010칸, ⚫ 201칸).

    Args:
        metrics: 지표 목록(엔진 순서).
        signal: 묶을 신호.

    Returns:
        (이유, 지표 이름들) 목록.
    """
    groups: dict[str, list[str]] = {}
    for m in metrics:
        if m.signal is signal:
            groups.setdefault(short_reason(m), []).append(m.label)
    return list(groups.items())


def facts_summary(data: Checkup) -> str:
    """회사 하나의 측정 결과를 사실만 담은 한국어 문단으로.

    Args:
        data: 회사 진단 결과(이력·지표·위험 신호).

    Returns:
        보고서·신호 개수·구간별 지표·위험 신호·끝 문장을 이은 문단.
    """
    latest = data.history[-1]
    result = data.result
    market = data.company.market.value if data.company and data.company.market else ""
    who = f"{data.corp.corp_name}({data.corp.stock_code}{', ' + market if market else ''})"
    parts = [
        f"{who}의 {latest.bsns_year} 사업연도 {latest.reprt_code.label}({statement_label(latest.fs_div)}) 기준으로"
        f" 재무비율 {len(result.metrics)}개를 잰 결과입니다.",
        " · ".join(f"{s.emoji} {s.label} {n}개" for s, n in summary_chips(result)) + ".",
    ]

    def named(signal: Signal, with_value: bool) -> list[str]:
        """그 신호인 지표 이름(값을 붙이거나 말거나) 목록, 엔진 순서.

        Args:
            signal: 고를 신호.
            with_value: 이름 뒤에 측정값을 붙일지.

        Returns:
            지표 이름(또는 "이름 값") 목록.
        """
        out = []
        for m in result.metrics:
            if m.signal is signal:
                out.append(f"{m.label} {format_metric(m, result.currency)}" if with_value else m.label)
        return out

    for signal, lead in (
        (Signal.RED, "🔴 위험 구간"),
        (Signal.YELLOW, "🟡 주의 구간"),
    ):
        names = named(signal, with_value=True)
        if names:
            parts.append(f"{lead}: {', '.join(names)}.")
    for signal, lead in (
        (Signal.NOT_APPLICABLE, "⊘ 해당 없음(판정하지 않음)"),
        (Signal.UNKNOWN, "⚫ 데이터 없음(값을 낼 수 없음)"),
    ):
        grouped = by_reason(result.metrics, signal)
        if grouped:
            parts.append(f"{lead}: " + "; ".join(f"{', '.join(names)}({why})" for why, names in grouped) + ".")
    if data.red_flags:
        flags = "; ".join(f"{f.label} — {f.detail.rstrip('.')}" for f in data.red_flags)
        parts.append(f"재무제표로 확인된 위험 신호: {flags}.")
    else:
        parts.append("재무제표로 확인된 위험 신호는 없습니다.")
    parts.append(NOT_A_JUDGMENT)
    return " ".join(parts)
