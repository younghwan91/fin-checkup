"""공유 카드·⊘ 대비·SVG 밖 분포 숫자·데이터 기준일 — 검색과 공유에서 비던 자리 (T7, 2026-12-14 측정).

- 첫 화면·`/agents/`·`/learn/`·섹터 페이지에 og:image 가 없어 공유하면 그림 없는 링크가 됐다.
- 공유 카드의 ⊘(해당 없음) 기호가 밝은 바탕에서 2.08:1 — 거의 안 보였다.
- 섹터·시장 페이지의 1사분위·중앙값·3사분위 숫자가 SVG 그림 안에만 있어 본문 글자로는 0곳이었다.
- sitemap lastmod·JSON-LD dateModified 가 매일 빌드 날짜로 바뀌어, 데이터가 그대로인 날에도
  '바뀌었다' 고 했다.
"""

from __future__ import annotations

import asyncio
import html as htmllib
import json
import re
import xml.etree.ElementTree as ET
from datetime import date

import pytest
from hub_seed import seed_site_cache

from fin_checkup.metrics.signals import Signal
from fin_checkup.site.build import build_site
from fin_checkup.site.buildinfo import SnapshotInfo
from fin_checkup.site.context import share_image_for
from fin_checkup.site.images.fonts import resolve_fonts
from fin_checkup.site.images.layout import MARK_COLORS
from fin_checkup.site.seo import check_seo
from fin_checkup.storage import Cache
from fin_checkup.theme import SURFACE, SURFACE_SUNK

BASE = "https://example.github.io/fin-checkup/"
BUILT_ON = date(2026, 11, 21)
SNAPSHOT = SnapshotInfo("2026-11-18", "2026-11-18T03:00:00+09:00", (2024,))
CARD = "og/market.png"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _build(tmp, *, images: bool, snapshot: SnapshotInfo | None = None):
    with Cache(tmp / "s.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp / "out"
        asyncio.run(
            build_site(
                cache, target, 2024, base_url=BASE, built_on=BUILT_ON, images=images, snapshot=snapshot
            )
        )
    return target


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("t7"), images=False, snapshot=SNAPSHOT)


def read(out, rel: str) -> str:
    return (out / rel).read_text(encoding="utf-8")


def meta(text: str, attr: str, name: str) -> str | None:
    m = re.search(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', text)
    return htmllib.unescape(m.group(1)) if m else None


# ── og:image ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "rel", ["index.html", "agents/index.html", "learn/index.html", "s/index.html", "s/26/index.html"]
)
def test_site_pages_map_to_the_site_share_card(rel):
    assert share_image_for(rel) == CARD


def test_company_and_metric_pages_keep_their_own_cards():
    assert share_image_for("c/005930/index.html") == "og/005930.png"
    assert share_image_for("m/roe/index.html") == "og/m/roe.png"
    assert share_image_for("404.html") is None


@pytest.mark.skipif(resolve_fonts() is None, reason="한국어 글꼴 없음 (CI 는 fonts-noto-cjk 를 깐다)")
def test_landing_agents_learn_and_sector_pages_have_an_og_image(tmp_path):
    built = _build(tmp_path, images=True)
    assert (built / CARD).is_file()
    sector = next(p.parent.name for p in (built / "s").glob("*/index.html"))
    pages = ("index.html", "agents/index.html", "learn/index.html", "s/index.html", f"s/{sector}/index.html")
    for rel in pages:
        text = read(built, rel)
        assert meta(text, "property", "og:image") == BASE + CARD, rel
        assert meta(text, "name", "twitter:card") == "summary_large_image", rel
    assert check_seo(built) == []


def test_no_og_image_when_no_pngs_are_built(out):
    assert 'property="og:image"' not in read(out, "index.html")


# ── ⊘ 대비 ───────────────────────────────────────────────────────


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("background", [SURFACE, SURFACE_SUNK])
def test_not_applicable_glyph_on_cards_reads_at_4_5_to_1(background):
    """⊘ 는 가는 선 기호라 글자만큼 대비가 필요하다 — 사이트(.mark-not_applicable)와 같은 색."""
    assert _contrast(MARK_COLORS[Signal.NOT_APPLICABLE], background) >= 4.5


# ── 분포 숫자를 SVG 밖으로 ─────────────────────────────────────────


def _without_svg(text: str) -> str:
    return re.sub(r"<svg\b.*?</svg>", "", text, flags=re.S)


@pytest.fixture(scope="module")
def grouped(tmp_path_factory):
    """섹터 26 에 분포를 낼 만큼 회사가 있는 시드 (`test_site_sector.seed_group`)."""
    from test_site_sector import seed_group

    tmp = tmp_path_factory.mktemp("t7g")
    with Cache(tmp / "g.duckdb") as cache:
        seed_group(cache)
        asyncio.run(build_site(cache, tmp / "out", 2024, built_on=BUILT_ON, images=False))
    return tmp / "out"


@pytest.mark.parametrize("rel", ["market/index.html", "s/26/index.html"])
def test_quartiles_are_in_a_table_outside_the_chart(grouped, rel):
    text = _without_svg(read(grouped, rel))
    table = re.search(r'<table class="fc-dist-table">(.*?)</table>', text, re.S)
    assert table, rel
    body = table.group(1)
    for head in ("지표", "1사분위", "중앙값", "3사분위"):
        assert f"<th scope=\"col\">{head}</th>" in body, head
    rows = re.findall(r'<tr><th scope="row">', body)
    cards = len(re.findall(r'(?:<li class="fc-metric"|<div class="fc-mp-body") id="d-', text))
    assert 0 < len(rows) <= cards
    assert re.search(r"<td>-?[0-9][0-9,.]*", body), "숫자가 본문 글자로 있다"


# ── 데이터 기준일 ─────────────────────────────────────────────────


def test_sitemap_lastmod_is_the_data_date_not_the_build_date(out):
    root = ET.parse(out / "sitemap.xml").getroot()
    assert {el.text for el in root.findall("s:url/s:lastmod", NS)} == {SNAPSHOT.built_on}


def test_json_ld_date_modified_is_the_data_date(out):
    for rel in ("c/005930/index.html", "agents/index.html"):
        blob = re.search(r'<script type="application/ld\+json">(.*?)</script>', read(out, rel), re.S).group(1)
        dumped = json.dumps(json.loads(blob), ensure_ascii=False)
        assert f'"dateModified": "{SNAPSHOT.built_on}"' in dumped, rel


def test_without_a_snapshot_the_data_date_falls_back_to_the_build_date(tmp_path):
    built = _build(tmp_path, images=False)
    root = ET.parse(built / "sitemap.xml").getroot()
    assert {el.text for el in root.findall("s:url/s:lastmod", NS)} == {BUILT_ON.isoformat()}
