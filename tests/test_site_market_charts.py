"""시장 분포 그림 (viz R5 · PLAN V4) — 히스토그램(값 축)·판정 막대·100칸(개수 축)이 선을 지키는지.

근거: `viz/ds.md` E2(축·"N곳 밖")·E9(그려진 공간에서 같은 폭), `viz/ui.md` S4(100칸), `viz/de.md` G1·G2.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

from fin_checkup.metrics import engine
from fin_checkup.metrics.engine import CheckupResult, Metric
from fin_checkup.metrics.signals import Band, Signal
from fin_checkup.presentation import market_headline
from fin_checkup.site.charts import (
    HIST_BINS,
    histogram,
    histogram_svg,
    share_bar_svg,
    waffle_svg,
)
from fin_checkup.site.groups import distribution

SVG = "{http://www.w3.org/2000/svg}"
MARGIN = Band(good=7, warn=0)
DEBT = Band(good=100, warn=200, higher_is_better=False)
RANKING = ("상위", "하위", "위권", "1위", "순위", "최상위", "최하위", "등수", "TOP", "top ")


def points(values, signal=Signal.GREEN):
    return [(float(v), signal) for v in values]


def texts(svg) -> str:
    return " ".join(e.text or "" for e in ET.fromstring(str(svg)).iter())


def test_bins_are_equal_width_in_drawn_space_on_a_log_axis():
    """부채비율은 로그축 — 구간 경계의 비가 일정하다(DS E9). 원값으로 나누면 0 근처가 부풀어 보인다."""
    values = [10 * 1.05**i for i in range(200)]
    h = histogram("debt_ratio", "%", points(values), DEBT)
    assert h.scale.kind == "log"
    edges = h.edges
    ratios = [b / a for a, b in zip(edges, edges[1:], strict=False)]
    assert max(ratios) == pytest.approx(min(ratios), rel=1e-6)
    assert len(edges) == HIST_BINS + 1


def test_symlog_bins_are_equal_width_after_the_transform():
    values = [*range(-500, 0, 5), *range(0, 2000, 10)]
    h = histogram("operating_income_growth", "%", points(values), Band(good=0, warn=-30))
    assert h.scale.kind == "symlog"
    ts = [h.scale.t(e) for e in h.edges]
    widths = [b - a for a, b in zip(ts, ts[1:], strict=False)]
    assert max(widths) == pytest.approx(min(widths), rel=1e-6)


def test_long_tail_is_counted_outside_not_dropped_and_thresholds_stay_on_the_axis():
    """영업이익률 꼬리(−600%) — 축은 몸통에 맞추고 꼬리는 '← N곳' 으로 센다. 경계 0%·7% 는 늘 축 안."""
    body = [-4 + 18 * i / 239 for i in range(240)]
    tail = [-600 + 590 * i / 59 for i in range(60)]
    pts = points(body) + points(tail, Signal.RED)
    h = histogram("operating_margin", "%", pts, MARGIN)
    assert h.n == len(pts), "모든 회사가 한 번씩 — 구간 또는 축 밖"
    assert sum(h.under.values()) >= 50 and h.under[Signal.RED] == sum(h.under.values())
    lo, hi = h.edges[0], h.edges[-1]
    assert lo < 0 and hi > 7
    zone = (h.scale.t(7) - h.scale.t(0)) / (h.hi - h.lo)
    assert zone >= 0.15, "0%~7% 구간이 그림 폭의 일부로 보인다"
    svg = histogram_svg(h, label="영업이익률", band=MARGIN, chart_id="t")
    text = texts(svg)
    assert f"← {sum(h.under.values()):,}곳 ·" in text
    assert not [w for w in RANKING if w in text]


def test_thresholds_are_pulled_onto_the_axis_when_every_value_sits_far():
    h = histogram("operating_margin", "%", points(range(50, 90)), MARGIN)
    assert h.edges[0] < 0, "경계값 0% 를 담고, 끝에 붙지 않게 조금 비운다"
    svg = ET.fromstring(str(histogram_svg(h, label="영업이익률", band=MARGIN, chart_id="t")))
    edges = [e for e in svg.iter(f"{SVG}line") if e.get("class") == "fc-ch-edge"]
    assert len(edges) == 2


def test_bars_are_stacked_by_the_signal_each_company_actually_got():
    pts = points(range(10, 40)) + points(range(10, 40), Signal.RED)
    h = histogram("operating_margin", "%", pts, MARGIN)
    root = ET.fromstring(str(histogram_svg(h, label="영업이익률", band=MARGIN, chart_id="t")))
    classes = [p.get("class") for p in root.iter(f"{SVG}path")]
    assert classes == ["fc-hb sig-red", "fc-hb sig-green"], "아래부터 위험·주의·정상·측정값"
    assert root.find(f"{SVG}title").text == "영업이익률 — 상장사 60곳의 값 분포"
    assert "막대 높이 = 회사 수" in root.find(f"{SVG}desc").text


def test_neutral_metric_has_no_zones():
    h = histogram("asset_turnover", "회", points([0.1 * i for i in range(1, 60)], Signal.NEUTRAL), None)
    root = ET.fromstring(str(histogram_svg(h, label="총자산회전율", band=None, chart_id="t")))
    assert not [r for r in root.iter(f"{SVG}rect") if "fc-ru-zone" in (r.get("class") or "")]
    assert "받은 신호(측정값), 경계값 없음" in root.find(f"{SVG}desc").text


def test_too_few_companies_draw_nothing():
    assert histogram("operating_margin", "%", points([1, 2, 3, 4]), MARGIN) is None


def _entry(metric: Metric):
    result = CheckupResult(corp_code="x", bsns_year=2024, metrics=[metric], currency="KRW")
    return SimpleNamespace(checkup=SimpleNamespace(result=result))


def test_missing_is_never_on_the_distribution_even_with_a_computed_value():
    """엔진이 값을 낸 뒤 ⚫ 로 덮은 것(자본잠식 ROE)은 분포·구간 어디에도 없다 — ⚫ 는 0 도 값도 아니다."""
    spec = next(d for d in engine.METRIC_DEFS if d.key == "roe")

    def metric(value, signal):
        return Metric(
            key=spec.key, label=spec.label, category=spec.category, value=value, unit=spec.unit,
            signal=signal, description="", formula=spec.formula,
        )

    entries = [_entry(metric(-35.0, Signal.UNKNOWN))]
    entries += [_entry(metric(float(v), Signal.GREEN)) for v in range(9)]
    d = distribution(spec, entries)
    assert (d.count, d.missing) == (9, 1)
    assert all(s is not Signal.UNKNOWN for _, s in d.points) and -35.0 not in [v for v, _ in d.points]
    h = histogram(spec.key, spec.unit, d.points, spec.band)
    assert Signal.UNKNOWN not in h.counts and h.n == d.count


def test_share_bar_is_red_yellow_green_out_of_judged_only():
    counts = {Signal.GREEN: 726, Signal.YELLOW: 939, Signal.RED: 871}
    counts |= {Signal.NOT_APPLICABLE: 34, Signal.UNKNOWN: 72}
    root = ET.fromstring(str(share_bar_svg(counts, chart_id="s")))
    segs = [r.get("class").split()[-1] for r in root.iter(f"{SVG}rect")]
    assert segs == ["sig-red", "sig-yellow", "sig-green"], "순서 고정, 크기로 정렬하지 않는다"
    assert root.find(f"{SVG}title").text == "판정된 2,536곳의 신호"
    assert root.find(f"{SVG}desc").text == "위험 871곳 · 주의 939곳 · 정상 726곳."
    assert share_bar_svg({Signal.NEUTRAL: 900}, chart_id="s") is None, "⚪ 뿐이면 판정 막대가 없다"


def test_waffle_is_one_hundred_cells_of_judged_companies():
    root = ET.fromstring(str(waffle_svg(871, 2536, chart_id="w")))
    paths = {p.get("class"): p.get("d").count("z") for p in root.iter(f"{SVG}path")}
    assert paths == {"fc-wf sig-red": 34, "fc-wf rest": 66}
    assert root.find(f"{SVG}title").text == "판정된 2,536곳을 100칸으로: 위험 34칸"


@pytest.mark.parametrize(("red", "judged"), [(4, 2536), (0, 2536), (3, 40)])
def test_waffle_is_skipped_when_a_cell_would_mean_nothing(red, judged):
    """1칸이 안 되는 위험, 판정된 곳이 100곳 미만(한 칸이 1곳도 안 됨)이면 그림 없이 문장으로만."""
    assert waffle_svg(red, judged, chart_id="w") is None


def test_market_headline_uses_judged_and_never_ranks():
    counts = {Signal.GREEN: 726, Signal.YELLOW: 939, Signal.RED: 871, Signal.NOT_APPLICABLE: 34}
    line = market_headline("영업이익률", counts, 2536)
    assert line == "영업이익률이 위험 구간인 상장사는 판정된 2,536곳 중 871곳(34.3%)입니다."
    calm = market_headline("ROE (자기자본이익률)", {Signal.GREEN: 8}, 8)
    assert calm == "ROE는 판정된 8곳 중 정상 8곳입니다. 위험 구간인 곳은 없습니다."
    neutral = market_headline("총자산회전율", {Signal.NEUTRAL: 2515}, 2515)
    assert "경계값이 없는 측정값" in neutral and "2,515곳" in neutral
    for text in (line, calm, neutral):
        assert not [w for w in RANKING if w in text]
