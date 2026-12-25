"""신호 자·작년→올해 덤벨·5년 선 (viz 레인 R1) — 그림이 선(⚫≠0, ⊘ 분포 밖, 순위 없음)을 지키는지.

근거: `viz/ui.md` S1·S2, `viz/ds.md` E1(최소 표본)·E2(지표별 축·"N곳 밖")·E6(덤벨)·E9(같은 폭).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from hub_seed import KB, SAMSUNG, seed_site_cache

from fin_checkup.metrics.engine import MONEY, Category, Metric
from fin_checkup.metrics.peers import PeerPosition, PeerScope, SelfDelta, peer_stats
from fin_checkup.metrics.signals import Band, Signal
from fin_checkup.site.build import collect_companies
from fin_checkup.site.charts import (
    RULER_BOX_MIN,
    RULER_W,
    SparkYear,
    _ru_mark,
    _ruler_axis,
    _ruler_peers,
    dumbbell_svg,
    signal_ruler_svg,
    spark5_svg,
    zone_spark_years,
)
from fin_checkup.storage import Cache

SVG = "{http://www.w3.org/2000/svg}"
MARGIN_BAND = Band(good=7, warn=0)
DEBT_BAND = Band(good=100, warn=200, higher_is_better=False)
#: 순위로 읽히는 말(`tests/test_peer_position.RANK` 보다 넓게 — 그림 글자에는 한 번도 나오면 안 된다).
RANKING = ("상위", "하위", "위권", "1위", "순위", "최상위", "최하위", "등수", "TOP", "top ")


def metric(
    key: str = "operating_margin",
    value: float | None = 13.07,
    signal: Signal = Signal.GREEN,
    *,
    band: Band | None = MARGIN_BAND,
    unit: str = "%",
    label: str = "영업이익률",
    note: str = "",
    proxy: bool = False,
) -> Metric:
    return Metric(
        key=key, label=label, category=Category.PROFITABILITY, value=value, unit=unit, signal=signal,
        description="", formula="영업이익 ÷ 매출액 × 100", note=note, band=band, proxy=proxy,
    )


def parse(svg: object) -> ET.Element:
    """잘 짜인 XML 이어야 한다."""
    return ET.fromstring(str(svg))


def by_class(root: ET.Element, cls: str) -> list[ET.Element]:
    return [e for e in root.iter() if cls in (e.get("class") or "").split()]


def texts(root: ET.Element) -> list[str]:
    return [t.text or "" for t in root.iter(f"{SVG}text")]


def all_text(root: ET.Element) -> str:
    return " ".join(e.text or "" for e in root.iter())


def spread(n: int, lo: float = -10.0, hi: float = 10.0) -> list[float]:
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def stat_for(m: Metric, values: list[float]):
    return peer_stats(m, values)


def delta(m: Metric, previous: float) -> SelfDelta:
    assert m.value is not None
    hib = m.band.higher_is_better if m.band else None
    return SelfDelta(m.key, previous=previous, current=m.value, higher_is_better=hib, unit=m.unit)


def mark_x(root: ET.Element) -> float:
    (mark,) = by_class(root, "fc-ru-mark")
    if mark.tag == f"{SVG}circle":
        return float(mark.get("cx"))
    if mark.tag == f"{SVG}polygon":
        return float(mark.get("points").split()[0].split(",")[0])
    return float(mark.get("x")) + float(mark.get("width")) / 2


# ── 신호 자: 모양·구간·글자 대안 ──────────────────────────────────────


def test_ruler_is_accessible_and_states_the_values_in_text():
    m = metric()
    values = spread(40)
    ruler = signal_ruler_svg(m, chart_id="r<1>", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert root.get("role") == "img" and root.get("aria-labelledby") == "r<1>-t r<1>-d"
    title = root.find(f"{SVG}title").text
    desc = root.find(f"{SVG}desc").text
    assert title == "영업이익률 13.07% — 정상"
    assert "정상 7% 이상 · 주의 0% 이상" in desc, "경계값은 늘 글로도"
    assert "이 회사 13.07% — 정상" in desc
    assert "같은 업종 40곳의 가운데 50%는" in desc and "중앙값" in desc


def test_higher_is_better_zones_run_red_to_green_with_labelled_thresholds():
    root = parse(signal_ruler_svg(metric(), chart_id="r").svg)
    zones = [e.get("class").split()[-1] for e in by_class(root, "fc-ru-zone")]
    assert zones == ["sig-red", "sig-yellow", "sig-green"]
    ticks = [t.text for t in root.iter(f"{SVG}text") if t.get("class") == "fc-ch-tick"]
    assert ticks == ["0%", "7%"], "경계값은 engine 의 Band 그대로"


def test_lower_is_better_zones_run_green_to_red():
    m = metric("debt_ratio", 29.94, band=DEBT_BAND, label="부채비율")
    root = parse(signal_ruler_svg(m, chart_id="r").svg)
    zones = [e.get("class").split()[-1] for e in by_class(root, "fc-ru-zone")]
    assert zones == ["sig-green", "sig-yellow", "sig-red"]


@pytest.mark.parametrize(
    ("value", "signal", "tag"),
    [(13.07, Signal.GREEN, "circle"), (2.5, Signal.YELLOW, "polygon"), (-75.23, Signal.RED, "rect")],
)
def test_company_value_is_its_signal_shape(value, signal, tag):
    root = parse(signal_ruler_svg(metric(value=value, signal=signal), chart_id="r").svg)
    (mark,) = by_class(root, "fc-ru-mark")
    assert mark.tag == f"{SVG}{tag}" and f"sig-{signal.value}" in mark.get("class")


def test_negative_value_sits_left_of_the_zero_threshold():
    root = parse(signal_ruler_svg(metric(value=-75.23, signal=Signal.RED), chart_id="r").svg)
    red = by_class(root, "fc-ru-zone")[0]
    x = mark_x(root)
    assert float(red.get("x")) <= x <= float(red.get("x")) + float(red.get("width"))
    assert "이 회사 -75.23%" in texts(root)


def test_neutral_metric_has_a_grey_track_no_zones_and_a_bar_mark():
    m = metric("asset_turnover", 0.62, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율")
    root = parse(signal_ruler_svg(m, chart_id="r").svg)
    assert not by_class(root, "fc-ru-zone") and by_class(root, "fc-ru-track")
    (mark,) = by_class(root, "fc-ru-mark")
    assert "sig-neutral" in mark.get("class") and float(mark.get("width")) > float(mark.get("height"))
    assert "절대 기준 없음" in root.find(f"{SVG}desc").text


def test_proxy_metric_is_not_drawn_as_judged_even_with_a_band():
    m = metric("interest_coverage", 4.0, Signal.NEUTRAL, band=Band(good=3, warn=1), unit="배", proxy=True)
    root = parse(signal_ruler_svg(m, chart_id="r", peer_values=spread(40)).svg)
    assert not by_class(root, "fc-ru-zone"), "대체 계정 값은 판정하지 않았다 — 구간 띠 위에 놓지 않는다"
    assert not by_class(root, "fc-ru-dot"), "분모가 다른 값을 업종과 견주지 않는다"


# ── ⊘·⚫·값 없이 판정 ─────────────────────────────────────────────────


def test_not_applicable_never_gets_a_ruler_dumbbell_or_spark():
    m = metric("debt_ratio", 1211.73, Signal.NOT_APPLICABLE, band=None, label="부채비율")
    assert signal_ruler_svg(m, chart_id="r", peer_values=spread(40)) is None
    assert dumbbell_svg(m, delta(m, 1100.0), chart_id="d") is None
    points = [SparkYear(2020 + i, Signal.NOT_APPLICABLE, None, "해당 없음") for i in range(5)]
    assert spark5_svg(m, points, chart_id="s") is None


def test_missing_value_draws_no_point_anywhere_and_says_it_is_not_zero():
    m = metric(value=None, signal=Signal.UNKNOWN, note="공시에서 필요한 계정을 찾지 못했다.")
    values = spread(40)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert not by_class(root, "fc-ru-mark"), "⚫ 는 점이 없다"
    assert not by_class(root, "fc-ru-zone") and by_class(root, "fc-ru-track-none")
    assert "이 회사: 데이터 없음 (0이 아님)" in texts(root)
    assert by_class(root, "fc-ru-dot"), "업종 분포는 그린다 — 이 회사만 점이 없다"
    assert ruler.position is None
    assert dumbbell_svg(m, None, chart_id="d") is None


def test_mark_helper_refuses_missing_and_not_applicable():
    for signal in (Signal.UNKNOWN, Signal.NOT_APPLICABLE):
        with pytest.raises(ValueError):
            _ru_mark(signal, 10, 10, 5)


def test_judged_without_value_keeps_the_zones_but_has_no_point():
    m = metric("operating_income_growth", None, Signal.RED, band=Band(good=10, warn=0),
               label="영업이익 증가율", note="적자가 이어지고 손실 폭이 커졌다.")
    root = parse(signal_ruler_svg(m, chart_id="r").svg)
    assert by_class(root, "fc-ru-zone") and not by_class(root, "fc-ru-mark")
    assert "이 회사: 값 없이 위험 판정 (적자 지속)" in texts(root)


# ── 표본 크기 (DS E1) ────────────────────────────────────────────────


def test_fewer_than_five_peers_are_not_drawn():
    m = metric()
    ruler = signal_ruler_svg(m, chart_id="r", peer_values=[1.0, 2.0, 3.0, 4.0])
    root = parse(ruler.svg)
    assert not by_class(root, "fc-ru-dot") and not by_class(root, "fc-ru-box")
    assert ruler.peer_count == 0 and ruler.position is None


@pytest.mark.parametrize("n", [5, 7, 9])
def test_five_to_nine_peers_draw_dots_only_and_no_position(n):
    m = metric()
    values = spread(n, -5, 5)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert len(by_class(root, "fc-ru-dot")) == n, "점 하나 = 1곳"
    assert not by_class(root, "fc-ru-box") and not by_class(root, "fc-ru-median")
    assert ruler.position is None and ruler.peer_count == n
    text = all_text(root)
    assert "가운데 50% 위" not in text and "가운데 50% 안" not in text and "가운데 50% 아래" not in text
    assert f"같은 업종 {n}곳 · 점 하나 = 1곳" in texts(root)


def test_five_to_nine_peers_without_values_draw_nothing_but_say_why():
    m = metric()
    values = spread(7, -5, 5)
    root = parse(signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values)).svg)
    assert not by_class(root, "fc-ru-dot") and not by_class(root, "fc-ru-box")
    assert "같은 업종 7곳 — 곳 수가 적어 분포를 그리지 않습니다" in texts(root)


def test_ten_to_twenty_nine_peers_draw_every_dot_plus_the_middle_half():
    m = metric()
    values = spread(RULER_BOX_MIN, -5, 5)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert len(by_class(root, "fc-ru-dot")) == RULER_BOX_MIN
    assert by_class(root, "fc-ru-box") and by_class(root, "fc-ru-median")
    assert ruler.position is PeerPosition.ABOVE
    assert "이 회사 값은 가운데 50% 위" in root.find(f"{SVG}desc").text


def test_thirty_or_more_peers_draw_twenty_quantile_dots():
    m = metric(value=1.0, signal=Signal.YELLOW)
    values = spread(294, -3, 3)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert len(by_class(root, "fc-ru-dot")) == 20
    assert any("294곳 · 점 하나 = 5%" in t for t in texts(root))
    assert ruler.position is PeerPosition.WITHIN


def test_position_uses_the_peer_stat_quartiles_like_the_json():
    """자리는 JSON `peer.position` 과 같은 사분위(`PeerStat.q1·q3`)·같은 함수(`peer_position`)로."""
    m = metric(value=4.5)
    values = spread(20, 0, 10)
    s = stat_for(m, values)
    ruler = signal_ruler_svg(m, chart_id="r", stat=s, peer_values=values)
    assert ruler.position is s.position


def test_market_scope_is_named_as_all_listed_companies():
    m = metric()
    values = spread(40)
    s = peer_stats(m, values, scope=PeerScope.MARKET)
    root = parse(signal_ruler_svg(m, chart_id="r", stat=s, peer_values=values).svg)
    assert any(t.startswith("전체 상장사 40곳") for t in texts(root))


# ── 축 (DS E2) ──────────────────────────────────────────────────────


def test_peers_outside_the_axis_are_counted_not_dropped():
    m = metric(value=3.0, signal=Signal.YELLOW)
    values = [*spread(1000, -2, 2), -900.0, -850.0, -800.0, 700.0, 750.0]
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    left, right = ruler.outside
    assert (left, right) == (3, 2), "먼 꼬리를 말없이 지우지 않고 센다"
    assert f"← {left:,}곳 밖" in texts(root) and f"{right:,}곳 밖 →" in texts(root)
    assert f"왼쪽 {left:,}곳, 오른쪽 {right:,}곳" in root.find(f"{SVG}desc").text


def zone_share(root: ET.Element, signal: Signal = Signal.YELLOW) -> float:
    """그 구간 띠가 트랙 폭에서 차지하는 몫."""
    (zone,) = [z for z in by_class(root, "fc-ru-zone") if f"sig-{signal.value}" in z.get("class").split()]
    return (float(zone.get("width")) + 2) / (RULER_W - 28)


def skewed_margins() -> list[float]:
    """실데이터 모양 — 업종 300곳, 몸통은 -4%~14%, 음수 쪽으로 -600% 까지 긴 꼬리(KSIC 26 영업이익률)."""
    tail = [-600 + 590 * i / 59 for i in range(60)]
    return [*tail, *spread(240, -4, 14)]


def test_skewed_peers_do_not_squeeze_the_threshold_zone():
    """업종 영업이익률이 음수로 길게 뻗어도 0%~7% 구간이 몇 px 로 눌리지 않는다(R1 뒤 실데이터)."""
    m = metric()
    values = skewed_margins()
    s, d = stat_for(m, values), delta(m, 10.88)
    ruler = signal_ruler_svg(m, chart_id="r", stat=s, peer_values=values, delta=d)
    root = parse(ruler.svg)
    assert zone_share(root) >= 0.25, "경계 0%~7% 가 그림 폭의 4분의 1 이상"
    left, right = ruler.outside
    assert (left, right) == (60, 0), "꼬리는 '← N곳 밖' 으로 센다"
    assert f"← {left:,}곳 밖" in texts(root)
    (box,) = by_class(root, "fc-ru-box")
    x0, w = float(box.get("x")), float(box.get("width"))
    assert 14 <= x0 and x0 + w <= RULER_W - 14, "가운데 50% 는 축 안에 다 들어간다"
    assert not by_class(root, "fc-ru-arrow"), "이 회사 값은 축 안"
    bell = parse(dumbbell_svg(m, d, chart_id="d", stat=s, peer_values=values))
    assert zone_share(bell) == pytest.approx(zone_share(root), abs=0.01), "자와 덤벨은 한 축"
    assert mark_x(bell) == pytest.approx(mark_x(root))


def test_thresholds_are_always_on_the_axis_even_when_peers_sit_far_away():
    m = metric(value=30.0)
    values = spread(40, 20, 40)
    root = parse(signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values).svg)
    assert len(by_class(root, "fc-ch-edge")) == 2, "경계 0%·7% 선 둘 다"
    assert len(by_class(root, "fc-ru-zone")) == 3


def test_lower_is_better_skew_keeps_the_zone_too():
    """부채비율처럼 오른쪽 꼬리가 길어도(로그축) 경계 100%~200% 구간이 보인다."""
    m = metric("debt_ratio", 80.0, band=DEBT_BAND, label="부채비율")
    values = [*spread(240, 30, 250), *(300 * 1.08**i for i in range(60))]
    root = parse(signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values).svg)
    assert zone_share(root) >= 0.15
    assert by_class(root, "fc-ru-out")


def test_no_outside_label_when_nothing_is_outside():
    m = metric(value=3.0, signal=Signal.YELLOW)
    values = spread(20, -3, 3)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    assert ruler.outside == (0, 0)
    assert not any("곳 밖" in t for t in texts(parse(ruler.svg)))


def test_far_company_value_is_pinned_to_the_edge_with_an_arrow():
    m = metric(
        "operating_cash_flow", 85.3e12, band=Band(good=0, warn=0), unit=MONEY, label="영업활동현금흐름"
    )
    values = spread(60, -5e9, 5e9)
    ruler = signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values)
    root = parse(ruler.svg)
    assert by_class(root, "fc-ru-arrow")
    assert "이 회사 85.3조원 (축 밖)" in texts(root)
    assert mark_x(root) == pytest.approx(326.0)
    box = by_class(root, "fc-ru-box")[0]
    assert float(box.get("width")) > 30, "분포가 한 점으로 짜부라지지 않는다"


def test_log_axis_spaces_ratios_by_multiples():
    """부채비율은 로그축 — 10%→100% 와 100%→1000% 가 같은 폭이다(DS M3)."""
    m = metric("debt_ratio", 1000.0, Signal.RED, band=DEBT_BAND, label="부채비율")
    peers = [10.0, 30.0, 100.0, 300.0, 1000.0] * 2
    axis = _ruler_axis(m, _ruler_peers(m, None, peers), 10.0, "KRW")
    assert axis.x(100.0) - axis.x(10.0) == pytest.approx(axis.x(1000.0) - axis.x(100.0), abs=0.2)
    assert not axis.side(10.0) and not axis.side(1000.0)


def test_log_axis_falls_back_when_a_value_is_not_positive():
    m = metric("current_ratio", 0.0, Signal.RED, band=Band(good=150, warn=100), label="유동비율")
    root = parse(signal_ruler_svg(m, chart_id="r", peer_values=[0.0, 50.0, 120.0, 160.0, 400.0]).svg)
    assert by_class(root, "fc-ru-mark")


def test_text_and_ids_are_escaped():
    m = metric(label="A<B & C>")
    root = parse(signal_ruler_svg(m, chart_id='x"y').svg)
    assert root.find(f"{SVG}title").text.startswith("A<B & C>")


# ── 덤벨 (DS E6) ─────────────────────────────────────────────────────


def test_dumbbell_draws_hollow_last_year_and_this_years_shape():
    m = metric()
    root = parse(dumbbell_svg(m, delta(m, 10.88), chart_id="d"))
    assert len(by_class(root, "fc-ru-prev")) == 1 and len(by_class(root, "fc-ru-mark")) == 1
    assert by_class(root, "fc-ru-link") and len(by_class(root, "fc-ru-zone")) == 3
    assert "작년 10.88%" in texts(root) and "올해 13.07%" in texts(root)
    desc = root.find(f"{SVG}desc").text
    assert "작년 10.88% → 올해 13.07% (2.19%p 높아짐" in desc


def test_dumbbell_needs_both_years():
    m = metric()
    assert dumbbell_svg(m, None, chart_id="d") is None
    assert dumbbell_svg(metric(value=None, signal=Signal.RED), None, chart_id="d") is None


def test_dumbbell_and_ruler_share_one_axis_when_given_the_same_inputs():
    m = metric()
    values = spread(40)
    s, d = stat_for(m, values), delta(m, -3.0)
    ruler = parse(signal_ruler_svg(m, chart_id="r", stat=s, peer_values=values, delta=d).svg)
    bell = parse(dumbbell_svg(m, d, chart_id="d", stat=s, peer_values=values))
    assert mark_x(ruler) == pytest.approx(mark_x(bell))


def test_dumbbell_pins_a_far_last_year_with_an_arrow():
    m = metric(value=5.0, signal=Signal.YELLOW)
    values = spread(40, 0, 10)
    root = parse(dumbbell_svg(m, delta(m, -900.0), chart_id="d", peer_values=values))
    assert by_class(root, "fc-ru-arrow") and "작년 -900.00% (축 밖)" in texts(root)


def test_neutral_dumbbell_has_no_zones():
    m = metric("asset_turnover", 0.62, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율")
    root = parse(dumbbell_svg(m, delta(m, 0.70), chart_id="d"))
    assert not by_class(root, "fc-ru-zone") and by_class(root, "fc-ru-track")
    assert "0.08회 낮아짐" in root.find(f"{SVG}desc").text


# ── 5년 선 ───────────────────────────────────────────────────────────


def years(*cells: tuple[Signal | None, float | None, str]) -> list[SparkYear]:
    return [SparkYear(2021 + i, s, v, t) for i, (s, v, t) in enumerate(cells)]


def test_spark_marks_each_year_with_its_signal_and_labels_the_years():
    pts = years(
        (Signal.GREEN, 18.47, "18.47%"), (Signal.GREEN, 14.35, "14.35%"), (Signal.YELLOW, 2.54, "2.54%"),
        (Signal.GREEN, 10.88, "10.88%"), (Signal.GREEN, 13.07, "13.07%"),
    )
    root = parse(spark5_svg(metric(), pts, chart_id="s"))
    marks = by_class(root, "fc-ru-mark")
    shapes = [m.get("class").split()[-1] for m in marks]
    assert shapes == ["sig-green", "sig-green", "sig-yellow", "sig-green", "sig-green"]
    assert [t.text for t in by_class(root, "fc-ru-year")] == ["2021", "2022", "2023", "2024", "2025"]
    assert len(by_class(root, "fc-ru-line")) == 1 and by_class(root, "fc-ru-zone")
    desc = root.find(f"{SVG}desc").text
    assert "2023 주의 2.54%" in desc and "2025 정상 13.07%" in desc


def test_spark_breaks_the_line_at_uncollected_and_missing_years_and_says_so():
    pts = years(
        (None, None, "미수집"), (Signal.GREEN, 9.0, "9.00%"), (Signal.UNKNOWN, None, "데이터 없음"),
        (Signal.RED, -3.0, "-3.00%"), (Signal.GREEN, 8.0, "8.00%"),
    )
    root = parse(spark5_svg(metric(), pts, chart_id="s"))
    assert len(by_class(root, "fc-ru-mark")) == 3, "값 없는 해는 모양이 없다 (0 으로 내리지 않는다)"
    lines = by_class(root, "fc-ru-line")
    assert len(lines) == 1 and len(lines[0].get("points").split()) == 2, "빈 해를 건너 잇지 않는다"
    gaps = [t.text for t in by_class(root, "fc-ru-gap")]
    assert gaps == ["미수집", "데이터 없음"]


def test_spark_with_judged_year_writes_the_reason_not_a_point():
    pts = years(
        (Signal.GREEN, 20.0, "20.00%"), (Signal.RED, None, "적자 지속"), (Signal.GREEN, 15.0, "15.00%"),
        (Signal.GREEN, 12.0, "12.00%"), (Signal.GREEN, 11.0, "11.00%"),
    )
    m = metric("operating_income_growth", 11.0, band=Band(good=10, warn=0), label="영업이익 증가율")
    root = parse(spark5_svg(m, pts, chart_id="s"))
    assert "적자 지속" in [t.text for t in by_class(root, "fc-ru-gap")]
    assert "2022 위험 (적자 지속, 값 없이 판정)" in root.find(f"{SVG}desc").text


def test_spark_pins_a_far_year_instead_of_flattening_the_rest():
    pts = years(
        (Signal.GREEN, 8.0, "8.00%"), (Signal.RED, -623.0, "-623.00%"), (Signal.YELLOW, 3.0, "3.00%"),
        (Signal.GREEN, 9.0, "9.00%"), (Signal.GREEN, 10.0, "10.00%"),
    )
    root = parse(spark5_svg(metric(value=10.0), pts, chart_id="s"))
    assert by_class(root, "fc-ru-arrow")
    ys = [float(m.get("cy")) for m in by_class(root, "fc-ru-mark") if m.tag == f"{SVG}circle"]
    assert max(ys) - min(ys) > 5, "남은 해가 한 줄로 눌리지 않는다"


def test_neutral_spark_has_no_zones_and_bar_marks():
    m = metric("asset_turnover", 0.62, Signal.NEUTRAL, band=None, unit="회", label="총자산회전율")
    pts = years(*[(Signal.NEUTRAL, 0.5 + i / 10, f"{0.5 + i / 10:.2f}회") for i in range(5)])
    root = parse(spark5_svg(m, pts, chart_id="s"))
    assert not by_class(root, "fc-ru-zone")
    assert all("sig-neutral" in e.get("class") for e in by_class(root, "fc-ru-mark"))


def test_spark_for_a_missing_metric_still_shows_the_other_years():
    m = metric(value=None, signal=Signal.UNKNOWN)
    known = [(Signal.GREEN, 8.0 + i, f"{8.0 + i:.2f}%") for i in range(4)]
    pts = years(*known, (Signal.UNKNOWN, None, "데이터 없음"))
    root = parse(spark5_svg(m, pts, chart_id="s"))
    assert len(by_class(root, "fc-ru-mark")) == 4
    assert "데이터 없음" in [t.text for t in by_class(root, "fc-ru-gap")]


def test_spark_all_years_missing_draws_no_line_and_no_point():
    m = metric(value=None, signal=Signal.UNKNOWN)
    pts = years(*[(None, None, "미수집")] * 5)
    root = parse(spark5_svg(m, pts, chart_id="s"))
    assert not by_class(root, "fc-ru-mark") and not by_class(root, "fc-ru-line")
    assert spark5_svg(m, [], chart_id="s") is None


# ── 실제 진단 결과로 ─────────────────────────────────────────────────


@pytest.fixture
async def checkups(tmp_path):
    with Cache(tmp_path / "rulers.duckdb") as cache:
        seed_site_cache(cache)
        entries, _ = await collect_companies(cache, 2024)
    return {e.stock_code: e.checkup for e in entries}


async def test_zone_spark_years_marks_uncollected_years_and_matches_the_engine(checkups):
    data = checkups[SAMSUNG.stock_code]
    sparks = zone_spark_years(data)
    margin = sparks["operating_margin"]
    assert [p.year for p in margin] == [2020, 2021, 2022, 2023, 2024]
    assert [p.text for p in margin[:2]] == ["미수집", "미수집"] and margin[0].signal is None
    latest = data.result.by_key("operating_margin")
    assert margin[-1].value == pytest.approx(latest.value) and margin[-1].signal is latest.signal
    assert set(sparks) >= {m.key for m in data.result.metrics}


async def test_every_seeded_metric_draws_or_refuses_by_the_rules(checkups):
    """시드 회사의 지표 전부: ⊘ 는 None, 나머지는 잘 짜인 SVG, ⚫ 는 점 없음, 순위 말 없음."""
    for code in (SAMSUNG.stock_code, KB.stock_code):
        data = checkups[code]
        sparks = zone_spark_years(data)
        for m in data.result.metrics:
            cid = f"{code}-{m.key}"
            peer, last = data.peers.get(m.key), data.deltas.get(m.key)
            ruler = signal_ruler_svg(m, chart_id=cid, stat=peer, delta=last)
            bell = dumbbell_svg(m, data.deltas.get(m.key), chart_id=cid + "-d")
            spark = spark5_svg(m, sparks[m.key], chart_id=cid + "-s")
            if m.signal is Signal.NOT_APPLICABLE:
                assert ruler is None and bell is None and spark is None, m.key
                continue
            for svg in (ruler.svg, bell, spark):
                if svg is None:
                    continue
                root = parse(svg)
                assert root.find(f"{SVG}title") is not None and root.find(f"{SVG}desc").text
                text = all_text(root)
                assert not [w for w in RANKING if w in text], (m.key, text)
            if m.signal is Signal.UNKNOWN:
                assert not by_class(parse(ruler.svg), "fc-ru-mark"), m.key


def test_zone_name_steps_aside_instead_of_sitting_under_the_mark():
    m = metric("debt_ratio", 29.94, band=DEBT_BAND, label="부채비율")
    values = [10 * 1.03**i for i in range(150)]
    root = parse(signal_ruler_svg(m, chart_id="r", stat=stat_for(m, values), peer_values=values).svg)
    x = mark_x(root)
    for label in by_class(root, "fc-ru-zone-label"):
        assert abs(float(label.get("x")) - x) > 15, label.text


def test_ruler_writes_the_peer_median_like_the_sentence_beside_it():
    """중앙값 0.997186배가 그림 설명엔 0.997배, 같은 화면의 문장엔 1.00배로 나갔다."""
    m = metric("interest_coverage", 5.0, band=Band(good=3, warn=1), unit="배", label="이자보상배율")
    values = [0.5] * 6 + [0.997186] + [4.0] * 6
    stat = stat_for(m, values)
    desc = parse(signal_ruler_svg(m, chart_id="r", stat=stat, peer_values=values).svg).find(f"{SVG}desc").text
    assert stat.median_text == "1.00배" and "중앙값 1.00배" in desc
