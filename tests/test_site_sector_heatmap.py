"""섹터 히트맵 — 단색 순차 색(밝기 단조·칸 글자 대비), 분모는 판정된 회사, 작은 표본은 빗금 + n.

2026-12-14 분석: 파랑·노랑·빨강 칸이 '🟡 주의' 신호처럼 읽혔고(밝기도 뒤죽박죽 .81 .53 .79 .50),
분모에 ⊘·⚫ 회사가 들어가 비율이 낮아 보였으며, 5곳짜리 섹터가 "100%" 로 큰 섹터와 같은 무게로 보였다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_site_a11y import _luminance, contrast

from fin_checkup.metrics.engine import METRIC_DEFS
from fin_checkup.metrics.signals import SIGNAL_ORDER, Signal
from fin_checkup.site import charts
from fin_checkup.site.charts import SMALL_SAMPLE, SectorHeatCell, SectorHeatRow, sector_heatmap_svg
from fin_checkup.site.groups import Distribution, SignalShare
from fin_checkup.site.pages.sector import heat_cell

CSS_PATH = Path(__file__).resolve().parents[1] / "src" / "fin_checkup" / "site" / "static" / "site.css"
CSS = CSS_PATH.read_text(encoding="utf-8")
STEPS = [f"hm-{i}" for i in range(5)]


def _blocks() -> dict[str, dict[str, str]]:
    """테마 토큰 네 벌 — 기본(밝은), 미디어 쿼리 어두운, 버튼 밝은, 버튼 어두운."""
    light = CSS.split("@media (prefers-color-scheme: dark)", 1)[0]
    media_dark = CSS.split("@media (prefers-color-scheme: dark)", 1)[1].split("\n}\n", 1)[0]
    btn_light = CSS.split(':root[data-theme="light"] {', 1)[1].split("\n}\n", 1)[0]
    btn_dark = CSS.split(':root[data-theme="dark"] {', 1)[1].split("\n}\n", 1)[0]

    def tokens(block: str) -> dict[str, str]:
        return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))

    base = tokens(light)
    return {
        "light": base,
        "dark": {**base, **tokens(media_dark)},
        "button-light": {**base, **tokens(btn_light)},
        "button-dark": {**base, **tokens(btn_dark)},
    }


THEMES = _blocks()


@pytest.mark.parametrize(("theme", "darkening"), [("light", True), ("dark", False)])
def test_heatmap_steps_change_brightness_in_one_direction(theme, darkening):
    """순차 척도 — 위험 비중이 클수록 밝은 테마에선 어둡게, 어두운 테마에선 밝게.

    단계가 뒤섞이면 읽을 수 없다.
    """
    lum = [_luminance(THEMES[theme][s]) for s in STEPS]
    ordered = sorted(lum, reverse=darkening)
    assert lum == ordered and len(set(lum)) == len(lum), f"{theme}: {[round(v, 3) for v in lum]}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_heatmap_cell_text_contrast_is_at_least_4_5(theme):
    colors = THEMES[theme]
    pairs = [("ink", s) for s in STEPS[:4]] + [("hm-4-ink", "hm-4")]
    for fg, bg in pairs:
        ratio = contrast(colors[fg], colors[bg])
        assert ratio >= 4.5, f"{theme}: --{fg} on --{bg} = {ratio:.2f}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_heatmap_steps_are_not_green_or_yellow(theme):
    """한 가지 색(위험색)의 농도 — 🟢·🟡 색이 섞이면 35% 칸이 '주의' 판정처럼 읽힌다."""
    colors = THEMES[theme]
    other = {colors[f"{p}-{s}"] for p in ("sig", "tint") for s in ("green", "yellow")}
    assert not other & {colors[s] for s in STEPS}


@pytest.mark.parametrize(("pair"), [("light", "button-light"), ("dark", "button-dark")])
def test_theme_button_copies_carry_the_same_heatmap_steps(pair):
    a, b = (THEMES[t] for t in pair)
    for token in [*STEPS, "hm-4-ink"]:
        assert a[token] == b[token], token


def _dist(counts: dict[Signal, int], not_applicable: int = 0) -> Distribution:
    total = sum(counts.values())
    return Distribution(
        spec=METRIC_DEFS[0],
        count=0,
        total=total,
        missing=counts.get(Signal.UNKNOWN, 0),
        judged_without_value=0,
        not_applicable=not_applicable,
        other_currency=0,
        median=None,
        q1=None,
        q3=None,
        signals=tuple(SignalShare(s, counts.get(s, 0), 0.0) for s in SIGNAL_ORDER),
    )


def test_heat_cell_counts_only_judged_companies():
    cell = heat_cell(
        _dist(
            {Signal.GREEN: 6, Signal.YELLOW: 4, Signal.RED: 5, Signal.NOT_APPLICABLE: 3, Signal.UNKNOWN: 7},
            3,
        )
    )
    assert (cell.red, cell.judged, cell.not_applicable) == (5, 15, False)


def test_heat_cell_marks_a_metric_no_one_could_be_judged_on():
    assert heat_cell(_dist({Signal.NOT_APPLICABLE: 6}, 6)).not_applicable
    assert not heat_cell(_dist({Signal.UNKNOWN: 6})).not_applicable


def _svg(*cells: SectorHeatCell) -> str:
    return str(sector_heatmap_svg([SectorHeatRow("26", "전자부품", 40, cells)]))


def test_rate_is_red_over_judged_and_shaded_by_step():
    svg = _svg(SectorHeatCell("부채비율", "debt_ratio", red=7, judged=20))
    assert 'class="fc-hm-cell fc-hm-rate-3"' in svg and ">35%<" in svg
    assert "판정된 20곳 중 7곳" in svg


def test_small_samples_are_hatched_with_counts_not_a_percentage():
    svg = _svg(SectorHeatCell("부채비율", "debt_ratio", red=5, judged=SMALL_SAMPLE - 5))
    assert "fc-hm-small" in svg and 'fill="url(#fc-hm-hatch)"' in svg
    assert ">5/5<" in svg and "100%" not in svg


def test_empty_cells_say_not_applicable_or_no_data():
    svg = _svg(
        SectorHeatCell("부채비율", "debt_ratio", red=0, judged=0, not_applicable=True),
        SectorHeatCell("유동비율", "current_ratio", red=0, judged=0),
    )
    assert "fc-hm-na" in svg and ">⊘<" in svg
    assert "fc-hm-none" in svg and ">없음<" in svg


def _rem(selector: str) -> float:
    match = re.search(re.escape(selector) + r" \{ min-width: ([\d.]+)rem; \}", CSS)
    assert match, selector
    return float(match.group(1)) * 16


def _viewbox_width(svg: str) -> float:
    return float(re.search(r'viewBox="0 0 ([\d.]+) ', svg).group(1))


def test_css_min_width_keeps_the_charts_at_one_to_one():
    """그림을 줄이지 않는 것은 CSS min-width = viewBox 폭이라서다 — 그림 폭이 바뀌면 같이 바꾼다."""
    banded = [d for d in METRIC_DEFS if d.band is not None or d.sector_bands]
    cells = tuple(SectorHeatCell(d.label, d.key, red=1, judged=20) for d in banded)
    sector = str(sector_heatmap_svg([SectorHeatRow("26", "전자부품", 40, cells)]))
    assert _rem(".fc-ch-sector-hm") == _viewbox_width(sector)
    overview = str(charts.signal_overview_svg([("debt_ratio", "부채비율", [("green", "정상", 1)])], "t"))
    assert _rem(".fc-ch-overview") == _viewbox_width(overview)
