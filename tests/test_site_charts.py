"""회사 페이지 인라인 SVG — 구조(접근성), 빈 해 처리(0 으로 메우지 않음), 이스케이프."""

from __future__ import annotations

import dataclasses
import hashlib
import xml.etree.ElementTree as ET
from datetime import date

import pytest
from hub_seed import KB, SAMSUNG, seed_site_cache

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.metrics.engine import Category, Metric
from fin_checkup.metrics.peers import PeerScope, PeerStat, peer_stats
from fin_checkup.metrics.signals import Band, Signal
from fin_checkup.site.build import build_site, collect_companies
from fin_checkup.site.charts import (
    Gap,
    badge_label,
    badge_svg,
    dist_strip_svg,
    trend_series,
)
from fin_checkup.storage import Cache

SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "charts.duckdb") as c:
        seed_site_cache(c)
        yield c


@pytest.fixture
async def checkups(cache):
    entries, _ = await collect_companies(cache, 2024)
    return {e.stock_code: e.checkup for e in entries}


def parse(svg: str) -> ET.Element:
    """잘 짜인 XML 이어야 한다 — 이스케이프가 새면 여기서 깨진다."""
    return ET.fromstring(str(svg))


# ── 추이 데이터 ───────────────────────────────────────────────────


async def test_trend_keeps_five_year_slots_and_marks_uncollected_years(checkups):
    revenue = next(s for s in trend_series(checkups[SAMSUNG.stock_code]) if s.key == "revenue")
    assert [p.year for p in revenue.points] == [2020, 2021, 2022, 2023, 2024]
    assert [p.gap for p in revenue.points[:2]] == [Gap.NO_YEAR, Gap.NO_YEAR]
    assert all(p.value is None and p.text == "⚫ 데이터 없음" for p in revenue.points[:2])
    assert [p.value for p in revenue.points[2:]] == [1100.0, 1200.0, 900.0]


async def test_missing_account_is_a_gap_not_zero(checkups):
    data = checkups[SAMSUNG.stock_code]
    history = list(data.history)
    history[-2] = history[-2].model_copy(update={"revenue": None})
    data = dataclasses.replace(data, history=history)

    revenue = next(s for s in trend_series(data) if s.key == "revenue")
    assert revenue.points[3].gap is Gap.NO_ACCOUNT and revenue.points[3].value is None
    margin = next(s for s in trend_series(data) if s.key == "operating_margin")
    assert margin.points[3].gap is Gap.NO_ACCOUNT, "매출이 없으면 영업이익률도 0 이 아니라 ⚫"


async def test_ratio_that_is_not_applicable_for_the_sector_is_not_drawn(checkups):
    keys = {s.key for s in trend_series(checkups[KB.stock_code])}
    assert "debt_ratio" not in keys and "current_ratio" not in keys
    assert {"revenue", "operating_income", "net_income", "operating_cash_flow"} <= keys
    assert "debt_ratio" in {s.key for s in trend_series(checkups[SAMSUNG.stock_code])}


# ── SVG ───────────────────────────────────────────────────────────


# ── 페이지 ─────────────────────────────────────────────────────────


async def test_company_page_has_trend_section_with_table_fallback(cache, tmp_path):
    """금액 5년 띠(옆 칸) + 값 표. 비율 그림은 각 지표 상세의 5년 선(⊘ 는 안 그린다)으로 옮겼다."""
    out = tmp_path / "out"
    await build_site(cache, out, 2024, built_on=date(2026, 11, 21))
    html = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    assert 'id="trend"' in html and "재무제표 금액 5년" in html
    assert html.count('<svg class="fc-amt-svg"') == 5  # 매출·영업이익·순이익·자산·부채
    assert "<details" in html and "표로 보기" in html
    assert "데이터 없음" in html
    assert 'class="fc-ch fc-ch-trend"' not in html
    kb = (out / "c" / KB.stock_code / "index.html").read_text(encoding="utf-8")
    assert kb.count('<svg class="fc-amt-svg"') == 5
    assert kb.count('class="fc-ch fc-ru fc-ru-spark5"') < html.count('class="fc-ch fc-ru fc-ru-spark5"')


# ── 동종업계 분포 ─────────────────────────────────────────────────


MARGIN_BAND = Band(good=7, warn=0)


def metric(key="operating_margin", value=12.0, signal=Signal.GREEN, band=MARGIN_BAND, unit="%"):
    return Metric(
        key=key,
        label="영업이익률",
        category=Category.PROFITABILITY,
        value=value,
        unit=unit,
        signal=signal,
        description="",
        formula="영업이익 ÷ 매출액 × 100",
        band=band,
    )


def stat(scope=PeerScope.INDUSTRY, n=34, **kw):
    values = dict(median=4.0, p10=-3.0, q1=1.0, q3=8.0, p90=15.0) | kw
    return PeerStat("operating_margin", sample_size=n, scope=scope, unit="%", percentile=91.0, **values)


def test_peer_quartiles_are_computed_with_the_median():
    values = [float(v) for v in range(1, 21)]  # 1..20
    s = peer_stats(metric(value=10.0), values)
    assert s.median == 10.5
    assert s.q1 == pytest.approx(5.75) and s.q3 == pytest.approx(15.25)
    assert s.p10 == pytest.approx(2.9) and s.p90 == pytest.approx(18.1)


# 경계값 표시: 그린 범위 밖의 경계값은 끝에 "경계 200% →", 가까이 붙은 두 경계값은 한 이름표로.
# 예전엔 두 번째 경계값 글자를 소리 없이 뺐다 — 실데이터 FY2025 에서 유동비율 띠 2,487개 중 2,010개,
# 이자보상배율 2,344개 중 2,256개가 경계값 하나를 잃었다.

DEBT_BAND = Band(good=100, warn=200, higher_is_better=False)


def strip_texts(svg, cls):
    return [t.text for t in parse(svg).iter(f"{SVG}text") if t.get("class") == cls]


def edge_lines(svg):
    return [float(ln.get("x1")) for ln in parse(svg).iter(f"{SVG}line") if ln.get("class") == "fc-ch-edge"]


def strip(label="영업이익률", band=MARGIN_BAND, unit="%", **kw):
    """시장·업종 분포 카드 그림 — 경계값 이름표 규칙(`_edge_labels`)을 본다."""
    values = dict(count=34, median=4.0, p10=-3.0, q1=1.0, q3=8.0, p90=15.0) | kw
    return dist_strip_svg(label=label, band=band, unit=unit, chart_id="p", **values)


def test_thresholds_left_of_the_range_are_named_at_the_left_edge():
    """모두가 40~60% 인 업종 — 0%·7% 를 억지로 넣으면 분포가 한쪽에 짜부라진다. 끝에 이름만."""
    svg = strip(median=50.0, p10=40.0, q1=45.0, q3=55.0, p90=60.0)
    assert strip_texts(svg, "fc-ch-off") == ["← 경계 0%·7%"]
    assert strip_texts(svg, "fc-ch-tick") == [] and edge_lines(svg) == []
    off = next(t for t in parse(svg).iter(f"{SVG}text") if t.get("class") == "fc-ch-off")
    assert off.get("text-anchor") == "start"


def test_thresholds_right_of_the_range_are_named_at_the_right_edge():
    svg = strip("부채비율", DEBT_BAND, median=20.0, p10=5.0, q1=12.0, q3=30.0, p90=40.0)
    assert strip_texts(svg, "fc-ch-off") == ["경계 100%·200% →"]
    off = next(t for t in parse(svg).iter(f"{SVG}text") if t.get("class") == "fc-ch-off")
    assert off.get("text-anchor") == "end"


def test_close_thresholds_share_one_label_instead_of_dropping_one():
    """이자보상배율 1배·3배 — 분포가 -10~100배면 두 선이 몇 px 차이. 둘 다 그리고 이름표는 하나로."""
    band = Band(good=3, warn=1)
    svg = strip("이자보상배율", band, "배", median=1.5, p10=-10.0, q1=-2.0, q3=12.0, p90=100.0)
    assert len(edge_lines(svg)) == 2
    assert strip_texts(svg, "fc-ch-tick") == ["1배·3배"]


# ── 임베드 배지 ───────────────────────────────────────────────────


COUNTS = {Signal.GREEN: 9, Signal.YELLOW: 4, Signal.RED: 2, Signal.NOT_APPLICABLE: 1, Signal.UNKNOWN: 1}


def test_badge_shows_signal_counts_and_fiscal_year_not_a_score():
    svg = badge_svg(COUNTS, 2025, company="기아")
    root = parse(svg)
    assert badge_label(COUNTS, 2025) == "fin-checkup | 🟢9 🟡4 🔴2 ⊘1 ⚫1 · 2025"
    assert "🟢9 🟡4 🔴2 ⊘1 ⚫1 · 2025" in root.find(f"{SVG}title").text
    visible = [t.text for t in root.iter(f"{SVG}text")]
    assert visible == ["fin-checkup", "정상 9", "주의 4", "위험 2", "1", "1", "· DART 2025"]
    lowered = svg.lower()
    for score in ("점수:", "점)", "/100", "score", "등급", "grade", "평균", "종합"):
        assert score not in lowered, f"배지에 종합 점수처럼 읽히는 '{score}'"
    assert "점수 아님" in root.find(f"{SVG}desc").text


def test_badge_is_self_contained_with_disclaimer_and_source():
    svg = badge_svg(COUNTS, 2024)
    desc = parse(svg).find(f"{SVG}desc").text
    assert DISCLAIMER in desc and "DART" in desc
    assert "<script" not in svg and "href" not in svg and "var(" not in svg


def test_badge_hides_empty_secondary_signals_but_keeps_primary_zero():
    labels = badge_label({Signal.GREEN: 17}, 2024)
    assert labels == "fin-checkup | 🟢17 🟡0 🔴0 · 2024"


def test_badge_escapes_company_name():
    svg = badge_svg(COUNTS, 2024, company='<b>"악성" & co</b>')
    assert "<b>" not in svg
    assert '<b>"악성" & co</b>' in parse(svg).find(f"{SVG}title").text


async def test_build_writes_a_badge_per_company_and_an_embed_snippet(cache, tmp_path):
    out = tmp_path / "out"
    await build_site(cache, out, 2024, built_on=date(2026, 11, 21), base_url="https://example.org/fc/")
    badge = (out / "badge" / f"{SAMSUNG.stock_code}.svg").read_text(encoding="utf-8")
    parse(badge)
    assert "· DART 2024" in badge
    html = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    assert 'id="embed"' in html and "블로그에 붙이기" in html
    assert 'src="../../badge/005930.svg"' in html
    md = "[![fin-checkup 삼성전자 2024 재무 신호등](https://example.org/fc/badge/005930.svg)](https://example.org/fc/c/005930/)"
    assert md in html
    assert "&lt;a href=&#34;https://example.org/fc/c/005930/&#34;&gt;" in html or (
        "&lt;a href=&quot;https://example.org/fc/c/005930/&quot;&gt;" in html
    )


def _digest(svg) -> str:
    return hashlib.sha256(str(svg).encode()).hexdigest()[:16]


DIST = dict(count=120, p10=20.0, q1=35.0, median=50.0, q3=70.0, p90=100.0, unit="%", chart_id="d")
DIST_CASES = {
    "bands": (dict(DIST, label="부채비율", band=DEBT_BAND), "29adaed9ccd8a6a6"),
    "given-texts": (
        dict(DIST, label="부채비율", band=DEBT_BAND, q1_text="a", median_text="b", q3_text="c"),
        "d4b1e16ac7ab11a7",
    ),
    "no-band": (dict(DIST, label="회전율", band=None), "3c841f60c57002fa"),
}


@pytest.mark.parametrize(("kw", "digest"), DIST_CASES.values(), ids=DIST_CASES.keys())
def test_dist_strip_svg_is_byte_stable(kw, digest):
    """업종·시장 분포 카드 그림 — 그림을 고치는 커밋만 이 값을 바꾼다."""
    assert _digest(dist_strip_svg(**kw)) == digest


def test_signal_order_is_judged_colours_first_and_shared():
    """범례·MCP 개수·배지가 한 순서를 쓴다 — 나쁜 쪽부터 줄 세우지 않는다."""
    from fin_checkup.mcp.core import SIGNAL_ORDER as mcp_order
    from fin_checkup.metrics.signals import SIGNAL_ORDER
    from fin_checkup.site.charts import BADGE_ORDER
    from fin_checkup.site.groups import SIGNAL_ORDER as site_order

    assert SIGNAL_ORDER == (
        Signal.GREEN, Signal.YELLOW, Signal.RED, Signal.NEUTRAL, Signal.NOT_APPLICABLE, Signal.UNKNOWN,
    )
    assert mcp_order is site_order is BADGE_ORDER is SIGNAL_ORDER


# ── 같은 값은 같은 정밀도 (2026-12-14 분석 보고 4) ──────────────────
# 카드 머리는 13.07%, 분포 띠 이름표·범례는 13.1% 였다 — 한 카드 안에서 같은 값이 두 모양으로 보였다.


def test_market_strip_labels_use_the_body_precision():
    svg = dist_strip_svg(
        label="영업이익률", count=900, p10=-3.0, q1=1.25, median=4.3333, q3=8.5, p90=15.0,
        unit="%", band=MARGIN_BAND, chart_id="d",
    )
    assert "중앙값 4.33%" in str(svg) and "4.3%" not in str(svg).replace("4.33%", "")


# ── 추이 그림의 경계값 점선 (분석 보고 5) ───────────────────────────
# 비율 칸에 경계값 선이 없어 신호가 왜 바뀌었는지 그림에서 보이지 않았다.
