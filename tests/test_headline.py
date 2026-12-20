"""머리 문장(viz 레인 R3, `viz/da.md` 틀 T0~T8) — 주어는 지표, ⚫·⊘ 먼저, 순위 말 없음, 차이는 %p.

사이트(R2)와 MCP(R8)가 같은 함수를 쓴다. 문장마다 실제 값으로 기대 문장을 적는다 — 손으로 쓴 숫자가
낡는 것을 막으려고 만든 생성기라, 틀이 바뀌면 여기서 바로 보여야 한다.
"""

from __future__ import annotations

import pytest

from fin_checkup.explain import banned
from fin_checkup.metrics.basis import THRESHOLD_BASIS_KO
from fin_checkup.metrics.engine import MONEY, Category, Metric, checkup
from fin_checkup.metrics.peers import PeerScope, SelfDelta, peer_stats
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Band, Signal
from fin_checkup.models import Financials, FsDiv, ReportCode
from fin_checkup.presentation import (
    Headline,
    band_marks,
    company_headline,
    metric_headline,
    position_phrase,
    short_label,
    threshold_basis,
)

MARGIN = Band(good=7, warn=0)
DEBT = Band(good=100, warn=200, higher_is_better=False)
ZERO = Band(good=0, warn=0)


def metric(
    key: str = "operating_margin",
    value: float | None = 13.07,
    signal: Signal = Signal.GREEN,
    *,
    band: Band | None = MARGIN,
    unit: str = "%",
    label: str = "영업이익률",
    note: str = "",
    proxy: bool = False,
) -> Metric:
    return Metric(
        key=key, label=label, category=Category.PROFITABILITY, value=value, unit=unit, signal=signal,
        description="", formula="영업이익 ÷ 매출액 × 100", note=note, band=band, proxy=proxy,
    )


def engine_metric(key: str, sector: Sector = Sector.GENERAL, **kwargs) -> Metric:
    base = dict(corp_code="1", bsns_year=2025, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS)
    m = checkup(Financials(**{**base, **kwargs}), sector=sector).by_key(key)
    assert m is not None
    return m


def delta(m: Metric, previous: float) -> SelfDelta:
    assert m.value is not None
    return SelfDelta(m.key, previous=previous, current=m.value,
                     higher_is_better=m.band.higher_is_better if m.band else None, unit=m.unit)


def peers(m: Metric, values: list[float], scope: PeerScope = PeerScope.INDUSTRY):
    return peer_stats(m, values, scope=scope)


# ── T3 구간 ──────────────────────────────────────────────────────────


def test_green_says_how_far_above_the_good_line_in_percent_points():
    h = metric_headline(metric())
    assert h.template == "T3"
    assert h.lead == "영업이익률 13.07%는 정상 경계 7%보다 6.07%p 높습니다."


def test_green_lower_is_better_says_lower():
    h = metric_headline(metric("debt_ratio", 29.94, band=DEBT, label="부채비율"))
    assert h.lead == "부채비율 29.94%는 정상 경계 100%보다 70.06%p 낮습니다."


def test_green_exactly_on_the_line():
    assert metric_headline(metric(value=7.0)).lead == "영업이익률 7.00%는 정상 경계 7%와 같습니다."


def test_yellow_names_the_caution_range():
    h = metric_headline(metric(value=2.54, signal=Signal.YELLOW))
    assert h.lead == "영업이익률 2.54%는 주의 구간(0% 이상 7% 미만)입니다."
    debt = metric("debt_ratio", 150.0, Signal.YELLOW, band=DEBT, label="부채비율")
    assert metric_headline(debt).lead == "부채비율 150.00%는 주의 구간(100% 초과 200% 이하)입니다."


def test_red_says_which_side_of_the_risk_line():
    assert metric_headline(metric(value=-75.23, signal=Signal.RED)).lead == (
        "영업이익률 -75.23%는 위험 경계 0% 아래입니다."
    )
    debt = metric("debt_ratio", 250.0, Signal.RED, band=DEBT, label="부채비율")
    assert metric_headline(debt).lead == "부채비율 250.00%는 위험 경계 200% 위입니다."


def test_times_metric_has_no_gap_number_and_money_metric_has_no_redundant_gap():
    # "3배보다 89.82배 높습니다" 는 곱셈(3 × 89.82)으로 읽힌다 — 배·회 지표는 차이 숫자를 쓰지 않는다.
    icr = metric("interest_coverage", 92.82, band=Band(good=3, warn=1), unit="배", label="이자보상배율")
    assert metric_headline(icr).lead == "이자보상배율 92.82배는 정상 경계 3배 이상입니다."
    low_band = Band(good=1, warn=2, higher_is_better=False)
    low_is_good = metric("x_times", 0.5, band=low_band, unit="회", label="X")
    assert metric_headline(low_is_good).lead == "X 0.50회는 정상 경계 1회 이하입니다."
    ocf = metric("operating_cash_flow", 85.3e12, band=ZERO, unit=MONEY, label="영업활동현금흐름")
    assert metric_headline(ocf).lead == "영업활동현금흐름 85.3조원은 정상 경계 0원 이상입니다."
    out = metric("operating_cash_flow", -2.1e9, Signal.RED, band=ZERO, unit=MONEY, label="영업활동현금흐름")
    assert metric_headline(out).lead == "영업활동현금흐름 -21억원은 위험 경계 0원 아래입니다."


def test_sector_band_is_named_in_the_basis_sentence():
    roa = engine_metric("roa", Sector.BANKING, net_income=73, total_assets=10_000)  # 0.73%
    h = metric_headline(roa, sector=Sector.BANKING)
    assert h.lead == "ROA 0.73%는 주의 구간(0.5% 이상 1% 미만)입니다."
    assert h.basis.startswith(THRESHOLD_BASIS_KO)
    assert "이 업종에는 따로 정한 경계(정상 1.0% 이상 · 주의 0.5% 이상 · 그 미만은 위험)를 씁니다." in h.basis
    assert threshold_basis(engine_metric("roa", net_income=7, total_assets=100)) == THRESHOLD_BASIS_KO


# ── T0·T1·T2: ⚫·⊘ 먼저, 비교 없음 ──────────────────────────────────


def test_missing_value_comes_first_says_not_zero_and_compares_nothing():
    m = engine_metric("fcf", operating_cash_flow=None)
    assert m.signal is Signal.UNKNOWN
    values = [float(v) for v in range(20)]
    h = metric_headline(m, delta=None, peer=peers(metric(), values), market_red=(100, 1000))
    assert h.template == "T0"
    assert h.lead == "잉여현금흐름은 값이 없습니다(0이 아닙니다). 사유: 계정을 찾지 못함."
    assert h.details == ()
    assert h.formula and h.threshold, "계산식·경계값은 ⚫ 에도 늘 함께"


def test_missing_value_reason_follows_the_engine_note():
    m = engine_metric("revenue_growth", revenue=100, operating_income=1, net_income=1)
    assert metric_headline(m).lead == (
        "매출액 증가율은 값이 없습니다(0이 아닙니다). 사유: 견줄 작년 재무 없음."
    )


def test_not_applicable_for_the_sector_points_to_the_alternative_and_hides_the_value():
    m = engine_metric("debt_ratio", Sector.BANKING, total_liabilities=12_117, total_equity=1_000)
    assert m.signal is Signal.NOT_APPLICABLE and m.value is not None
    h = metric_headline(m, sector=Sector.BANKING, peer=peers(metric(), [1.0] * 20), market_red=(1, 2))
    assert h.template == "T1"
    assert h.lead == (
        "부채비율은 은행·증권·금융지주에 판정하지 않습니다. "
        "대신 볼 것: 은행은 BIS 자기자본비율, 보험사는 지급여력비율(K-ICS)."
    )
    assert "1,211" not in h.lead and h.details == () and h.basis == ""


def test_not_applicable_reads_the_sector_from_the_note_when_not_given():
    m = engine_metric("current_ratio", Sector.FINANCIAL, current_assets=10, current_liabilities=5)
    assert metric_headline(m).lead.startswith("유동비율은 금융업에 판정하지 않습니다. 대신 볼 것:")


def test_not_applicable_for_a_loss_is_not_called_a_sector_mismatch():
    m = engine_metric("ocf_to_net_income", net_income=-100, operating_cash_flow=50)
    assert m.signal is Signal.NOT_APPLICABLE
    h = metric_headline(m)
    assert h.lead == "현금흐름 / 순이익은 판정하지 않습니다. 사유: 적자라 비율이 뜻을 잃음."
    assert "업종" not in h.lead


def test_judged_without_a_number_uses_the_reason_as_the_sentence():
    m = engine_metric("operating_income_growth", operating_income=-200, net_income=-200, revenue=100,
                      comparative=Financials(corp_code="1", bsns_year=2024, reprt_code=ReportCode.ANNUAL,
                                             fs_div=FsDiv.CFS, operating_income=-100, net_income=-100,
                                             revenue=100))
    assert m.signal is Signal.RED and m.value is None
    h = metric_headline(m, market_red=(1573, 2617))
    assert h.template == "T2"
    assert h.lead == "영업이익 증가율은 숫자 대신 '적자 지속'으로 위험 판정했습니다."
    assert h.details == ("영업이익 증가율이 위험 구간인 상장사는 판정된 2,617곳 중 1,573곳(60.1%)입니다.",)


# ── T7 ⚪ ────────────────────────────────────────────────────────────


def test_neutral_says_there_is_no_threshold_and_compares_with_peers_only():
    m = metric("asset_turnover", 0.62, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율")
    h = metric_headline(m, peer=peers(m, [0.1 * i for i in range(1, 21)]))
    assert h.template == "T7"
    assert h.lead == "총자산회전율 0.62회는 경계값이 없는 측정값입니다."
    assert h.detail_templates == ("T5",) and h.basis == ""


def test_proxy_value_is_not_presented_as_judged():
    m = metric("interest_coverage", 4.0, Signal.NEUTRAL, band=Band(good=3, warn=1), unit="배",
               label="이자보상배율", proxy=True)
    h = metric_headline(m, delta=delta(m, 3.0))
    assert h.lead == "이자보상배율 4.00배는 대체 계정으로 계산해 판정하지 않은 측정값입니다."
    assert h.details == () and h.basis == ""


# ── 부제 T4·T5·T6 ───────────────────────────────────────────────────


def test_last_year_sentence_uses_percent_points_and_no_judgement():
    h = metric_headline(metric(), delta=delta(metric(), 10.88))
    assert h.details == ("작년 10.88%에서 13.07%로 2.19%p 높아졌습니다.",)
    assert "좋아" not in h.details[0] and "나빠" not in h.details[0]
    down = metric_headline(metric(value=-75.23, signal=Signal.RED), delta=delta(metric(value=-75.23), -16.61))
    assert down.details == ("작년 -16.61%에서 -75.23%로 58.62%p 낮아졌습니다.",)


def test_last_year_sentence_for_times_metric_has_no_gap_number():
    icr = metric("interest_coverage", 92.82, band=Band(good=3, warn=1), unit="배", label="이자보상배율")
    expected = ("작년 60.50배에서 92.82배로 높아졌습니다.",)
    assert metric_headline(icr, delta=delta(icr, 60.5)).details == expected
    turn = metric("asset_turnover", 0.59, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율")
    expected = ("작년 0.62회에서 0.59회로 낮아졌습니다.",)
    assert metric_headline(turn, delta=delta(turn, 0.62)).details == expected


def test_last_year_signal_change_is_stated_without_judgement():
    m = metric()
    h = metric_headline(m, delta=delta(m, 5.0), previous_signal=Signal.YELLOW)
    assert h.details == ("작년 5.00%에서 13.07%로 8.07%p 높아졌습니다. 신호는 주의 → 정상으로 바뀌었습니다.",)
    assert h.detail_templates == ("T4",)
    same = metric_headline(m, delta=delta(m, 10.88), previous_signal=Signal.GREEN)
    assert same.details == ("작년 10.88%에서 13.07%로 2.19%p 높아졌습니다.",)
    # 작년 값이 없어도 신호가 바뀐 사실은 말한다. ⚫·⊘·⚪ 였던 해와는 견주지 않는다.
    assert metric_headline(m, previous_signal=Signal.RED).details == ("신호는 위험 → 정상으로 바뀌었습니다.",)
    for prev in (Signal.UNKNOWN, Signal.NOT_APPLICABLE, Signal.NEUTRAL, None):
        assert metric_headline(m, previous_signal=prev).details == ()
    for sentence in h.details:
        assert banned.find(sentence) == [], sentence


def test_last_year_sentence_for_money_and_unchanged():
    ocf = metric("operating_cash_flow", 85.3e12, band=ZERO, unit=MONEY, label="영업활동현금흐름")
    assert metric_headline(ocf, delta=delta(ocf, 72.9e12)).details == (
        "작년 72.9조원에서 85.3조원으로 12.4조원 늘었습니다.",
    )
    assert metric_headline(metric(), delta=delta(metric(), 13.07)).details == ("작년과 같은 13.07%입니다.",)


@pytest.mark.parametrize(
    ("value", "phrase"),
    [(13.07, "가운데 50%보다 위"), (5.0, "가운데 50% 안"), (-12.0, "가운데 50%보다 아래")],
)
def test_peer_position_is_only_above_within_or_below_the_middle_half(value, phrase):
    m = metric(value=value, signal=MARGIN.evaluate(value))
    values = [float(v) for v in range(-9, 11)]  # 20곳, q1 -4.25 · q3 5.25
    h = metric_headline(m, peer=peers(m, values), peer_group="전자부품·컴퓨터·통신장비 제조업")
    (sentence,) = [d for d, t in zip(h.details, h.detail_templates, strict=True) if t == "T5"]
    assert sentence == (
        f"전자부품·컴퓨터·통신장비 제조업 20곳의 가운데 50%는 -4.25%~5.25%이고, 이 값은 {phrase}입니다"
        "(중앙값 0.50%)."
    )


def test_peer_position_agrees_with_the_json_position():
    m = metric(value=5.0, signal=Signal.YELLOW)
    stat = peers(m, [float(v) for v in range(-9, 11)])
    h = metric_headline(m, peer=stat)
    assert position_phrase(stat.position) in h.details[0]


@pytest.mark.parametrize("n", [5, 9])
def test_small_peer_group_states_the_count_but_no_position(n):
    m = metric()
    h = metric_headline(m, peer=peers(m, [float(v) for v in range(n)]))
    assert h.details == (f"같은 업종 {n}곳뿐이라 그 안의 자리는 말하지 않습니다.",)
    assert "가운데 50%" not in h.details[0]


def test_market_scope_and_default_group_names():
    m = metric()
    values = [float(v) for v in range(30)]
    market = metric_headline(m, peer=peers(m, values, PeerScope.MARKET))
    assert market.details[0].startswith("전체 상장사 30곳의")
    assert metric_headline(m, peer=peers(m, values)).details[0].startswith("같은 업종 30곳의")


def test_market_share_sentence_only_for_red_with_the_judged_denominator():
    red = metric(value=-75.23, signal=Signal.RED)
    h = metric_headline(red, market_red=(871, 2536))
    assert h.details == ("영업이익률이 위험 구간인 상장사는 판정된 2,536곳 중 871곳(34.3%)입니다.",)
    assert metric_headline(metric(), market_red=(871, 2536)).details == ()
    assert metric_headline(red, market_red=(0, 0)).details == ()


def test_details_come_in_template_order():
    red = metric(value=-75.23, signal=Signal.RED)
    values = [float(v) for v in range(-100, -80)]
    h = metric_headline(red, delta=delta(red, -16.61), peer=peers(red, values), market_red=(871, 2536))
    assert h.detail_templates == ("T4", "T5", "T6")
    assert h.sentences[0] == h.lead and len(h.sentences) == 4


# ── 공통 ────────────────────────────────────────────────────────────


def test_formula_and_threshold_are_always_there_and_json_has_the_same_fields():
    for m in (
        metric(),
        metric(value=None, signal=Signal.UNKNOWN),
        metric("debt_ratio", 1211.73, Signal.NOT_APPLICABLE, band=None, label="부채비율"),
        metric("asset_turnover", 0.62, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율"),
    ):
        h = metric_headline(m)
        assert h.formula and h.threshold, m.signal
        doc = h.to_json()
        assert doc == {
            "template": h.template, "lead": h.lead, "details": list(h.details),
            "formula": h.formula, "threshold": h.threshold, "basis": h.basis,
        }


def test_subject_is_the_metric_with_the_right_particle():
    assert short_label(metric("roe", label="ROE (자기자본이익률)")) == "ROE"
    roe = metric("roe", None, Signal.UNKNOWN, label="ROE (자기자본이익률)")
    assert metric_headline(roe).lead.startswith("ROE는 값이 없습니다")
    fcf = metric("fcf", None, Signal.UNKNOWN, unit=MONEY, label="잉여현금흐름 (FCF)")
    assert metric_headline(fcf).lead.startswith("잉여현금흐름은 값이 없습니다")


def test_company_headline_counts_only():
    m = [
        metric(), metric(signal=Signal.GREEN), metric(value=2.0, signal=Signal.YELLOW),
        metric(value=None, signal=Signal.UNKNOWN), metric(signal=Signal.NEUTRAL, band=None),
        metric(signal=Signal.NOT_APPLICABLE, band=None),
    ]
    from fin_checkup.metrics.engine import CheckupResult

    line = company_headline(CheckupResult("1", 2025, m))
    assert line == (
        "판정한 3개: 주의 1 · 정상 2. 측정값 1개는 경계값이 없습니다. 해당 없음 1개는 판정하지 않았습니다. "
        "데이터 없음 1개는 값이 없습니다(0이 아닙니다)."
    )
    assert company_headline(CheckupResult("1", 2025, [metric(signal=Signal.NOT_APPLICABLE, band=None)])) == (
        "판정한 지표가 없습니다. 해당 없음 1개는 판정하지 않았습니다."
    )


def test_headline_is_a_frozen_value():
    h = metric_headline(metric())
    assert isinstance(h, Headline)
    with pytest.raises(AttributeError):
        h.lead = "x"  # type: ignore[misc]


def test_no_recommendation_words_in_any_template():
    cases = [
        metric_headline(metric(value=v, signal=s), delta=delta(metric(value=v), p), market_red=(5, 10),
                        peer=peers(metric(value=v), [float(i) for i in range(-10, 10)]))
        for v, s, p in ((13.07, Signal.GREEN, 10.0), (2.0, Signal.YELLOW, 5.0), (-5.0, Signal.RED, 1.0))
    ]
    for h in cases:
        for sentence in (*h.sentences, h.basis):
            assert banned.find(sentence) == [], sentence


# ── 타일 경계값 ──────────────────────────────────────────────────────


def test_band_marks_put_the_threshold_numbers_on_the_tile():
    assert band_marks(metric()) == ("정상 7%↑", "주의 0%↑")
    debt = metric("debt_ratio", 29.94, band=DEBT, label="부채비율")
    assert band_marks(debt) == ("정상 100%↓", "주의 200%↓")
    times = metric("x", 1.89, band=Band(good=1, warn=0.5), unit="배")
    assert band_marks(times) == ("정상 1배↑", "주의 0.5배↑")
    ocf = metric("operating_cash_flow", 85.3e12, band=ZERO, unit=MONEY, label="영업활동현금흐름")
    assert band_marks(ocf) == ("정상 0원↑", "주의 구간 없음")


def test_band_marks_only_for_judged_metrics():
    assert band_marks(metric(signal=Signal.NEUTRAL)) == ()
    assert band_marks(metric(value=None, signal=Signal.UNKNOWN)) == ()
    assert band_marks(metric(signal=Signal.NOT_APPLICABLE)) == ()
    assert band_marks(metric(proxy=True)) == ()
    assert band_marks(metric(value=None, signal=Signal.RED)) == ("정상 7%↑", "주의 0%↑")
