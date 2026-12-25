"""화면이 공통으로 쓰는 표시 규칙 — Streamlit·정적 사이트가 같은 문장을 내게 한다.

판정은 `metrics/` 가 한다. 여기는 그 판정을 사람이 읽는 문장·순서로 옮기는 자리다.
같은 규칙을 화면마다 따로 쓰면 한쪽만 고쳐져 두 화면이 서로 다른 말을 한다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from fin_checkup.explain._korean import has_final_consonant, ro, topic
from fin_checkup.explain.metrics import get_explainer
from fin_checkup.explain.why import short_reason
from fin_checkup.format import format_metric, format_money, format_value
from fin_checkup.metrics.basis import THRESHOLD_BASIS_KO
from fin_checkup.metrics.changes import Change, detect_changes
from fin_checkup.metrics.engine import (
    BREAK_EVEN_NOTE,
    METRIC_DEFS,
    MONEY,
    ZERO_TURNOVER_BASE_NOTE,
    Category,
    CheckupResult,
    Metric,
    checkup,
    comparison_base,
)
from fin_checkup.metrics.peers import (
    POSITION_MIN_PEERS,
    PeerPosition,
    PeerScope,
    PeerStat,
    SelfDelta,
    peer_position,
)
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import SEVERITY, Band, Signal

if TYPE_CHECKING:
    # 주석에만 쓴다 — 실행 중 import 하면 service → storage 가 duckdb 를 실어 키 없는 MCP 가 무거워진다
    # (`tests/test_lazy_imports.py`). MCP 머리 문장(`metric_headline`)이 이 모듈을 쓴다.
    from fin_checkup.service import Checkup

#: 요약 줄에 항상 보일 신호. 나머지(측정값·해당없음·데이터없음)는 0이면 감춘다.
PRIMARY_SIGNALS = (Signal.RED, Signal.YELLOW, Signal.GREEN)
SECONDARY_SIGNALS = (Signal.NEUTRAL, Signal.NOT_APPLICABLE, Signal.UNKNOWN)

#: 지표 묶음의 질문 — 엔진 `Category` 순서. 회사 페이지 질문 패널(`site.board.PANELS`)과
#: MCP `groups` 가 함께 쓴다. 질문에 답(예/아니오)·신호 개수·점수를 달지 않는다.
CATEGORY_QUESTIONS: dict[Category, str] = {
    Category.PROFITABILITY: "돈을 버나",
    Category.STABILITY: "빚을 감당하나",
    Category.GROWTH: "크고 있나",
    Category.EARNINGS_QUALITY: "현금이 도나",
    Category.EFFICIENCY: "얼마나 빨리 돌리나",
}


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


def excluded_by_sector(metric: Metric) -> bool:
    """업종 때문에 판정하지 않는 ⊘ 인가. 분모가 0 이라 ⊘ 인 회전율은 업종 탓이 아니다.

    Args:
        metric: 지표.

    Returns:
        업종에 맞지 않아 경계값을 대지 않은 지표면 True.
    """
    return (
        metric.signal is Signal.NOT_APPLICABLE
        and metric.band is None
        and not metric.note.endswith(ZERO_TURNOVER_BASE_NOTE)
    )


def band_text(metric: Metric) -> str:
    """판정 경계값을 한 줄로. 왜 이 색인지 감추지 않는다.

    Args:
        metric: 지표.

    Returns:
        경계값 문장(⊘·경계값 없는 지표는 그 사실).
    """
    if excluded_by_sector(metric):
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
    if excluded_by_sector(metric):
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


def band_marks(metric: Metric, currency: str = "KRW") -> tuple[str, ...]:
    """신호 타일의 경계값 숫자 — ("정상 7%↑", "주의 0%↑"), 주의 구간이 없으면 ("정상 0원↑", "주의 구간 없음").

    화살표 뜻(↑ = 이상, ↓ = 이하)은 회사 페이지 범례 줄이 적는다. 숫자는 `band_phrase` 와 같은 경계다.
    판정한 지표(🟢🟡🔴)에 판정에 쓴 경계가 있을 때만 낸다 — ⚪·⊘·⚫·대체 계정은 빈 튜플.

    Args:
        metric: 지표.
        currency: 금액 통화.

    Returns:
        한두 줄, 낼 것이 없으면 빈 튜플.
    """
    band = metric.band
    if band is None or metric.proxy or metric.signal not in PRIMARY_SIGNALS:
        return ()
    arrow = "↑" if band.higher_is_better else "↓"
    good = f"정상 {_edge(band.good, metric, currency)}{arrow}"
    if band.good == band.warn:
        return (good, "주의 구간 없음")
    return (good, f"주의 {_edge(band.warn, metric, currency)}{arrow}")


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

    작년 값은 올해 보고서의 전기 열이다(`comparison_base`) — 같은 화면의 작년 대비와 같은 작년이어야 한다.
    작년 보고서의 당기 값을 쓰던 때는 재작성·연결 전환이 있던 회사에서 한쪽은 "내려갔다", 다른 쪽은
    "좋아진 쪽" 이라고 했다(디엠에스 2025 영업이익률). 전기 열에는 그 전 해가 없어 성장성만 작년
    보고서에서 가져오고, 연결/개별이 갈렸으면 뺀다.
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
    prior = checkup(comparison_base(latest, prev) or prev, sector=sector)
    if prev.fs_div is latest.fs_div:
        growth = checkup(prev, prev2, sector=sector).by_category(Category.GROWTH)
        others = [m for m in prior.metrics if m.category is not Category.GROWTH]
        prior = replace(prior, metrics=others + growth)
    changes = detect_changes(data.result, prior)
    return RecentChanges(prior_year=prev.bsns_year, latest_year=latest.bsns_year, changes=changes)


#: 기업개황(업종 코드)이 없으면 일반 기준으로 잰다. 말하지 않으면 은행의 부채비율 1,100% 가 그냥 🔴 로 보인다.
UNKNOWN_SECTOR_NOTICE = (
    "업종 정보를 받지 못해 일반 기준으로 판정했습니다. "
    "은행·보험사 같은 금융회사라면 맞지 않는 지표가 있습니다."
)


def sector_notice(data: Checkup) -> str:
    """일반 업종이 아니면, 일부 지표를 ⊘ 로 두는 이유를 한 줄로.

    Args:
        data: 회사 진단 결과.

    Returns:
        안내 문장, 일반 업종이면 빈 문자열. 기업개황을 받지 못해 일반 기준으로 쟀으면 그 사실.
    """
    sector = data.result.sector
    if sector is Sector.GENERAL:
        return "" if data.company is not None else UNKNOWN_SECTOR_NOTICE
    return (
        f"이 회사는 {ro(sector.label)} 분류돼, 업종에 맞지 않는 지표는 ⊘으로 표시하고 판정하지 않습니다. "
        "각 지표의 '대신 볼 것'을 참고하세요."
    )


def year_notice(requested: int | None, shown: int) -> str:
    """보려던 사업연도와 보여 주는 사업연도가 다를 때의 안내.

    Args:
        requested: 보려던 사업연도. None 이면 가장 최근 것을 달라는 뜻이라 안내가 없다.
        shown: 실제로 보여 주는 사업연도.

    Returns:
        안내 문장, 같으면 빈 문자열.
    """
    if requested is None or requested == shown:
        return ""
    return f"{requested} 사업연도 재무제표를 찾지 못해 {shown} 사업연도 값을 보여 줍니다."


# ── 머리 문장 (viz 레인 R3 · DA 틀 T0~T8) ─────────────────────────────
#
# 그림 위 굵은 한 줄과 그 아래 부제를 데이터에서 만든다 — 손으로 쓴 숫자 문장("2024 중앙값 63.5%")은 낡는다.
# 사이트(R2)가 지금 쓰고, MCP `diagnose_company` 의 `headline`(R8)이 같은 함수를 쓴다.
# 문법(`viz/da.md` §3):
# - 주어는 지표다. 회사를 평가하는 문장("○○는 수익성이 좋다")을 만들지 않는다.
# - ⚫·⊘ 가 먼저다. 그때는 경계값·작년·업종과 견주지 않는다.
# - 순위 말(상위·하위·N위·top-N)을 쓰지 않는다. 업종 안 자리는 "가운데 50%보다 위 / 안 / 아래" 로만.
# - 방향은 높다·낮다·늘었다·줄었다. 좋다·나쁘다·추천·전망은 없다. % 지표의 차이는 %p.
# - 경계값의 출처는 `metrics/basis.py` 의 문장 하나. 계산식·경계값은 늘 함께 낸다.

#: 머리 문장 틀 이름(`viz/da.md` §3 표). 테스트·JSON 이 어느 틀이 골라졌는지 본다.
T_MISSING, T_NOT_APPLICABLE, T_JUDGED, T_ZONE, T_NEUTRAL = "T0", "T1", "T2", "T3", "T7"
T_DELTA, T_PEER, T_MARKET = "T4", "T5", "T6"


@dataclass(frozen=True)
class Headline:
    """지표 하나의 머리 문장 — 굵은 한 줄(`lead`)과 부제(`details`), 늘 같이 보여 줄 계산식·경계값·근거."""

    #: 머리 문장을 고른 틀(T0·T1·T2·T3·T7).
    template: str
    lead: str
    #: 부제 — 작년(T4)·업종(T5)·시장(T6) 문장, 맞는 것만 그 순서로.
    details: tuple[str, ...] = ()
    #: 부제마다 어느 틀인지(`details` 와 같은 길이).
    detail_templates: tuple[str, ...] = ()
    formula: str = ""
    #: 경계값 한 줄(`band_text`) — ⚪·⊘ 도 그 사실을 적는다.
    threshold: str = ""
    #: 경계값이 어디서 왔는지(`metrics.basis`). 판정한 경계가 없으면 빈 문자열.
    basis: str = ""

    @property
    def sentences(self) -> tuple[str, ...]:
        """머리 문장 다음 부제.

        Returns:
            (lead, *details).
        """
        return (self.lead, *self.details)

    def to_json(self) -> dict[str, object]:
        """MCP·정적 JSON 에 실을 모양.

        Returns:
            틀·문장·계산식·경계값·근거.
        """
        return {
            "template": self.template,
            "lead": self.lead,
            "details": list(self.details),
            "formula": self.formula,
            "threshold": self.threshold,
            "basis": self.basis,
        }


def _subject(text: str) -> str:
    """'영업이익률' → '영업이익률이', 'ROA' → 'ROA가'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        이/가 를 붙인 문자열.
    """
    return text + ("이" if has_final_consonant(text) else "가")


def _with(text: str) -> str:
    """'7%' → '7%와', '100원' → '100원과'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        와/과 를 붙인 문자열.
    """
    return text + ("과" if has_final_consonant(text) else "와")


def _quoted_ro(reason: str) -> str:
    """"'적자 지속'으로" — 따옴표 밖에 으로/로 를 붙인다.

    Args:
        reason: 사유 낱말.

    Returns:
        따옴표로 감싸고 조사를 붙인 문자열.
    """
    return f"'{reason}'{ro(reason)[len(reason):]}"


def short_label(metric: Metric) -> str:
    """문장 주어로 쓸 지표 이름 — 괄호 덧말을 뗀다('ROE (자기자본이익률)' → 'ROE').

    Args:
        metric: 지표.

    Returns:
        짧은 이름.
    """
    return metric.label.split(" (")[0]


def _amount(value: float, metric: Metric, currency: str) -> str:
    """값 글자 — 값 칸과 같은 정밀도(`format_value`).

    Args:
        value: 값.
        metric: 지표(단위).
        currency: 금액 통화.

    Returns:
        값 글자.
    """
    if metric.unit == MONEY:
        return format_money(value, currency)
    return format_value(value, metric.unit, currency, metric.band)


def _edge(value: float, metric: Metric, currency: str) -> str:
    """경계값 글자 — 짧게('7%', '0.5%', '1배', '0원').

    Args:
        value: 경계값.
        metric: 지표(단위).
        currency: 금액 통화.

    Returns:
        경계값 글자.
    """
    if metric.unit == MONEY:
        return format_money(value, currency)
    return f"{value:,.2f}".rstrip("0").rstrip(".") + metric.unit


def _gap(diff: float, metric: Metric, currency: str) -> str:
    """두 값의 차이 — % 지표는 %p(118% → 142% 는 '24% 늘었다' 가 아니다), 배·회는 같은 단위, 금액은 조·억.

    Args:
        diff: 차이(절댓값).
        metric: 지표(단위).
        currency: 금액 통화.

    Returns:
        차이 글자.
    """
    if metric.unit == MONEY:
        return format_money(diff, currency)
    unit = "%p" if metric.unit == "%" else metric.unit
    return f"{diff:,.2f}{unit}"


def _sector_of(metric: Metric, sector: Sector) -> Sector:
    """⊘ 의 업종 — 넘겨받은 업종이 일반이면 엔진 메모("<업종>에는 적용하지 않는다 — …")에서 읽는다.

    Args:
        metric: ⊘ 지표.
        sector: 넘겨받은 업종.

    Returns:
        업종.
    """
    if sector is not Sector.GENERAL:
        return sector
    return next((s for s in Sector if metric.note.startswith(f"{s.label}에는")), sector)


def threshold_basis(metric: Metric) -> str:
    """이 지표 경계값의 출처 문장 — `metrics.basis.THRESHOLD_BASIS_KO`.

    업종 경계를 따로 쓰면(금융업 ROA 등) 그 사실을 덧붙인다.

    선의 출처이지 이 회사의 백분위가 아니다. 판정한 경계가 없으면(⚪·⊘·대체 계정) 빈 문자열.

    Args:
        metric: 지표.

    Returns:
        근거 문장.
    """
    band = metric.band
    if band is None or metric.proxy or metric.signal in (Signal.NEUTRAL, Signal.NOT_APPLICABLE):
        return ""
    default = next((d.band for d in METRIC_DEFS if d.key == metric.key), None)
    if default is not None and band != default:
        return f"{THRESHOLD_BASIS_KO} 이 업종에는 따로 정한 경계({band_phrase(band, metric.unit)})를 씁니다."
    return THRESHOLD_BASIS_KO


def _zone_sentence(metric: Metric, currency: str) -> str | None:
    """T3 — 값이 경계값의 어느 쪽에 얼마나 떨어졌는지. 엔진 규칙이 색을 정했으면(경계값과 다른 색) None.

    Args:
        metric: 값과 경계값이 있는 지표.
        currency: 금액 통화.

    Returns:
        문장, 경계값으로 설명할 수 없으면 None.
    """
    band, value = metric.band, metric.value
    assert band is not None and value is not None
    if band.evaluate(value) is not metric.signal:
        return None
    name, val = short_label(metric), _amount(value, metric, currency)
    good, warn = _edge(band.good, metric, currency), _edge(band.warn, metric, currency)
    hib = band.higher_is_better
    if metric.signal is Signal.GREEN:
        gap = abs(round(value, 2) - round(band.good, 2))
        if metric.unit != "%":
            # 금액은 차이가 군더더기, 배·회는 "3배보다 89.82배 높다" 가 곱셈으로 읽힌다 — 경계 쪽만 말한다.
            return f"{name} {topic(val)} 정상 경계 {good} {'이상' if hib else '이하'}입니다."
        if gap == 0:
            return f"{name} {topic(val)} 정상 경계 {_with(good)} 같습니다."
        side = "높" if hib else "낮"
        return f"{name} {topic(val)} 정상 경계 {good}보다 {_gap(gap, metric, currency)} {side}습니다."
    if metric.signal is Signal.YELLOW:
        span = f"{warn} 이상 {good} 미만" if hib else f"{good} 초과 {warn} 이하"
        return f"{name} {topic(val)} 주의 구간({span})입니다."
    return f"{name} {topic(val)} 위험 경계 {warn} {'아래' if hib else '위'}입니다."


def _delta_sentence(delta: SelfDelta, metric: Metric, currency: str) -> str:
    """T4 — 작년 값에서 올해 값으로. 평가(좋아짐·나빠짐) 없이 움직인 크기와 방향만.

    배·회 지표는 차이 숫자를 쓰지 않는다 — "0.39배 높아졌다" 는 '0.39배가 됐다' 로 읽힌다
    (`SelfDelta.change_text` 와 같은 원칙). % 지표는 %p, 금액은 조·억.

    Args:
        delta: 작년의 자기 자신.
        metric: 올해 지표(단위).
        currency: 금액 통화.

    Returns:
        문장.
    """
    before, after = _amount(delta.previous, metric, currency), _amount(delta.current, metric, currency)
    if delta.unchanged:
        return f"작년과 같은 {before}입니다."
    up = delta.current > delta.previous
    if metric.unit == MONEY:
        diff = format_money(abs(delta.current - delta.previous), currency)
        return f"작년 {before}에서 {ro(after)} {diff} {'늘었' if up else '줄었'}습니다."
    if metric.unit != "%":
        return f"작년 {before}에서 {ro(after)} {'높아졌' if up else '낮아졌'}습니다."
    diff = _gap(abs(round(delta.current, 2) - round(delta.previous, 2)), metric, currency)
    return f"작년 {before}에서 {ro(after)} {diff} {'높아졌' if up else '낮아졌'}습니다."


def _signal_change_sentence(previous: Signal | None, current: Signal) -> str:
    """T4 덧말 — 작년과 올해 판정이 다르면 그 사실만("신호는 주의 → 정상으로 바뀌었습니다").

    두 해 모두 판정(🟢🟡🔴)일 때만 말한다. ⚫·⊘·⚪ 였던 해와 견주면 '좋아졌다' 처럼 읽힌다.

    Args:
        previous: 작년 신호(`charts.zone_spark_years` 의 그해 칸). 없으면 None.
        current: 올해 신호.

    Returns:
        문장, 말할 것이 없으면 빈 문자열.
    """
    if previous is None or previous is current:
        return ""
    if previous not in PRIMARY_SIGNALS or current not in PRIMARY_SIGNALS:
        return ""
    return f"신호는 {previous.label} → {ro(current.label)} 바뀌었습니다."


def position_phrase(position: PeerPosition) -> str:
    """업종 안 자리를 문장으로 — "가운데 50%보다 위" · "가운데 50% 안" · "가운데 50%보다 아래". 순위가 아니다.

    Args:
        position: `metrics.peers.peer_position` 의 결과.

    Returns:
        자리 말.
    """
    return {
        PeerPosition.ABOVE: "가운데 50%보다 위",
        PeerPosition.WITHIN: "가운데 50% 안",
        PeerPosition.BELOW: "가운데 50%보다 아래",
    }[position]


def _peer_sentence(peer: PeerStat, metric: Metric, currency: str, group: str) -> str | None:
    """T5 — 같은 업종 가운데 50% 범위와 그에 견준 자리. 자리는 `peer_position`(JSON `peer.position` 과 같다).

    Args:
        peer: 대조군 분포.
        metric: 이 회사 지표.
        currency: 금액 통화.
        group: 업종 이름(비면 "같은 업종").

    Returns:
        문장, 말할 것이 없으면 None.
    """
    if metric.value is None:
        return None
    who = "전체 상장사" if peer.scope is PeerScope.MARKET else (group or "같은 업종")
    if peer.sample_size < POSITION_MIN_PEERS:
        return f"{who} {peer.sample_size}곳뿐이라 그 안의 자리는 말하지 않습니다."
    position = peer_position(metric.value, peer.q1, peer.q3)
    if position is None or peer.q1 is None or peer.q3 is None:
        return f"{who} {peer.sample_size:,}곳의 중앙값은 {peer.median_text}입니다."
    low, high = _amount(peer.q1, metric, currency), _amount(peer.q3, metric, currency)
    return (
        f"{who} {peer.sample_size:,}곳의 가운데 50%는 {low}~{high}이고, "
        f"이 값은 {position_phrase(position)}입니다(중앙값 {peer.median_text})."
    )


def _market_sentence(metric: Metric, market_red: tuple[int, int]) -> str | None:
    """T6 — 🔴 일 때만, 이 지표가 위험 구간인 상장사 수. 분모는 판정된 곳(🟢🟡🔴)이다.

    Args:
        metric: 이 회사 지표.
        market_red: (위험인 곳, 판정된 곳).

    Returns:
        문장, 판정된 곳이 없으면 None.
    """
    red, judged = market_red
    if judged <= 0:
        return None
    return _red_share_sentence(short_label(metric), red, judged)


def _red_share_sentence(name: str, red: int, judged: int) -> str:
    """"영업이익률이 위험 구간인 상장사는 판정된 2,536곳 중 871곳(34.3%)입니다." — 회사 T6·시장 페이지 공용.

    Args:
        name: 지표 짧은 이름.
        red: 🔴 곳 수.
        judged: 판정된(🟢🟡🔴) 곳 수(0 보다 크다).

    Returns:
        문장.
    """
    share = red / judged * 100
    return f"{_subject(name)} 위험 구간인 상장사는 판정된 {judged:,}곳 중 {red:,}곳({share:.1f}%)입니다."


def market_headline(label: str, counts: dict[Signal, int], measured: int) -> str:
    """`/market/` 지표 하나의 머리 문장 — 주어는 지표, 분모는 판정된 회사(🟢🟡🔴). 순위·평가 말 없음.

    Args:
        label: 지표 이름(괄호 덧말은 뗀다).
        counts: 신호 → 회사 수(시장 전체).
        measured: 값이 있어 분포에 든 회사 수.

    Returns:
        문장 하나.
    """
    name = label.split(" (")[0]
    red, yellow, green = (counts.get(s, 0) for s in PRIMARY_SIGNALS)
    judged = red + yellow + green
    if judged and red:
        return _red_share_sentence(name, red, judged)
    if judged:
        parts = [f"{label_} {n:,}곳" for label_, n in (("정상", green), ("주의", yellow)) if n]
        return f"{topic(name)} 판정된 {judged:,}곳 중 {' · '.join(parts)}입니다. 위험 구간인 곳은 없습니다."
    if not measured:
        return f"{topic(name)} 경계값이 없는 측정값이고, 값이 있는 회사가 없습니다."
    return f"{topic(name)} 경계값이 없는 측정값입니다 — 값이 있는 {measured:,}곳의 분포만 보여 줍니다."


def metric_headline(
    metric: Metric,
    *,
    sector: Sector = Sector.GENERAL,
    currency: str = "KRW",
    delta: SelfDelta | None = None,
    peer: PeerStat | None = None,
    peer_group: str = "",
    market_red: tuple[int, int] | None = None,
    previous_signal: Signal | None = None,
) -> Headline:
    """지표 하나의 머리 문장(`viz/da.md` 틀 T0~T7). 위에서부터 먼저 맞는 틀 하나가 굵은 한 줄, 나머지는 부제.

    - T0 ⚫: 값이 없습니다(0이 아닙니다) + 사유. 비교 문장 없음.
    - T1 ⊘: 판정하지 않습니다 + 대신 볼 것(업종 사유) 또는 사유. 비교 문장 없음.
    - T2 값 없이 판정: 숫자 대신 '사유'로 판정. 부제는 T6 만.
    - T7 ⚪(대체 계정 포함): 경계값이 없는 측정값. 부제 T4·T5.
    - T3 구간: 정상 경계보다 %p 높/낮음 · 주의 구간(경계 범위) · 위험 경계 아래/위. 부제 T4·T5·T6(🔴 만).

    Args:
        metric: 지표.
        sector: 회사의 업종 구분(⊘ 문장의 업종·대신 볼 것).
        currency: 금액 통화.
        delta: 작년의 자기 자신(`Checkup.deltas`).
        peer: 대조군 분포(`Checkup.peers`).
        peer_group: 업종 이름(예: "전자부품·컴퓨터·통신장비 제조업"). 비면 "같은 업종".
        market_red: 이 지표의 (🔴 곳 수, 판정된 곳 수) — 시장 전체. 🔴 일 때만 문장이 된다.
        previous_signal: 작년 신호(`charts.zone_spark_years`). 두 해 모두 판정이고 다르면 T4 에 덧붙인다.

    Returns:
        머리 문장.
    """
    name = short_label(metric)
    base = {"formula": metric.formula, "threshold": band_text(metric), "basis": threshold_basis(metric)}
    signal = metric.signal

    if signal is Signal.UNKNOWN:
        lead = f"{topic(name)} 값이 없습니다(0이 아닙니다). 사유: {short_reason(metric)}."
        return Headline(T_MISSING, lead, **base)
    if signal is Signal.NOT_APPLICABLE:
        where = _sector_of(metric, sector)
        caveat = get_explainer(metric.key).caveat_for(where) if where is not Sector.GENERAL else None
        if caveat is not None:
            lead = f"{topic(name)} {where.label}에 판정하지 않습니다. 대신 볼 것: {caveat.instead}."
        else:
            lead = f"{topic(name)} 판정하지 않습니다. 사유: {short_reason(metric)}."
        return Headline(T_NOT_APPLICABLE, lead, **base)

    details: list[tuple[str, str]] = []
    if metric.value is None:
        reason = judged_reason(metric)
        if reason == JUDGED_FALLBACK:
            lead = f"{topic(name)} 숫자 없이 {signal.label} 판정했습니다."
        else:
            lead = f"{topic(name)} 숫자 대신 {_quoted_ro(reason)} {signal.label} 판정했습니다."
        template = T_JUDGED
    elif signal is Signal.NEUTRAL or metric.band is None or metric.proxy:
        val = _amount(metric.value, metric, currency)
        if metric.proxy:
            lead = f"{name} {topic(val)} 대체 계정으로 계산해 판정하지 않은 측정값입니다."
        else:
            lead = f"{name} {topic(val)} 경계값이 없는 측정값입니다."
        template = T_NEUTRAL
    else:
        zone = _zone_sentence(metric, currency)
        if zone is None:
            reason = judged_reason(metric)
            val = _amount(metric.value, metric, currency)
            why = "" if reason == JUDGED_FALLBACK else f" {_quoted_ro(reason)}"
            zone = f"{name} {topic(val)} 경계값과 별도로{why} {signal.label} 판정했습니다."
        lead, template = zone, T_ZONE

    if metric.value is not None and not metric.proxy:
        change = _signal_change_sentence(previous_signal, signal)
        if delta is not None or change:
            moved = _delta_sentence(delta, metric, currency) if delta is not None else ""
            details.append((T_DELTA, " ".join(s for s in (moved, change) if s)))
        if peer is not None:
            sentence = _peer_sentence(peer, metric, currency, peer_group)
            if sentence:
                details.append((T_PEER, sentence))
    if signal is Signal.RED and market_red is not None:
        sentence = _market_sentence(metric, market_red)
        if sentence:
            details.append((T_MARKET, sentence))
    return Headline(
        template,
        lead,
        tuple(text for _, text in details),
        tuple(t for t, _ in details),
        **base,
    )


def company_headline(result: CheckupResult) -> str:
    """T8 — 페이지 맨 위 한 줄. 신호별 개수뿐이다(합계 점수·등급·순위 없음). 순서는 요약 칩과 같다.

    "판정한 14개: 정상 14. 측정값 3개는 경계값이 없습니다." 0 개인 신호는 적지 않는다.

    Args:
        result: 진단 결과.

    Returns:
        문장.
    """
    counts = result.counts
    judged = [(s, counts[s]) for s in PRIMARY_SIGNALS if counts[s]]
    total = sum(n for _, n in judged)
    head = (
        f"판정한 {total}개: " + " · ".join(f"{s.label} {n}" for s, n in judged) + "."
        if total
        else "판정한 지표가 없습니다."
    )
    tail = []
    if counts[Signal.NEUTRAL]:
        tail.append(f"측정값 {counts[Signal.NEUTRAL]}개는 경계값이 없습니다.")
    if counts[Signal.NOT_APPLICABLE]:
        tail.append(f"해당 없음 {counts[Signal.NOT_APPLICABLE]}개는 판정하지 않았습니다.")
    if counts[Signal.UNKNOWN]:
        tail.append(f"데이터 없음 {counts[Signal.UNKNOWN]}개는 값이 없습니다(0이 아닙니다).")
    return " ".join([head, *tail])
