"""휴대폰 폭(320·360·390px) 배치 — 문서 폭, 그림 글자 크기, 비교 표 열, 요약표 최신 연도 위치, 머리글 높이.

Chromium 으로 실제 배치를 잰다(`site_browser` — 브라우저가 없으면 건너뛴다). 2026-12-14 UI 점검에서
360px 회사 페이지가 퍼가기 배지 때문에 옆으로 13px 밀렸고, 섹터·시장 그림이 314px 로 줄어 글자가
4.9·6.5px 이었고, 비교 표는 한 번에 한 회사만 보였다.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from test_site_sector import seed_group

from fin_checkup.site.build import build_site
from fin_checkup.storage import Cache

WIDTHS = (320, 360, 390)

#: 페이지 종류마다 하나씩 — 문서 폭이 화면 폭을 넘으면 페이지 전체가 옆으로 밀린다.
PAGES = (
    "",
    "s/",
    "s/26/",
    "market/",
    "c/005930/",
    "c/105560/",
    "compare/?c=005930,105560",
    "m/",
    "m/debt_ratio/",
    "learn/",
    "watch/",
    "agents/",
    "404.html",
)


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("mobile")
    with Cache(tmp / "site.duckdb") as cache:
        seed_group(cache)
        target = tmp / "out"
        asyncio.run(build_site(cache, target, 2024, built_on=date(2026, 11, 21)))
    return target


@pytest.fixture(scope="module")
def browse(out):
    """(화면 폭, 경로) → 연 페이지. 브라우저 하나를 모듈 안에서 같이 쓴다."""
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        contexts = {w: browser.new_context(viewport={"width": w, "height": 800}) for w in WIDTHS}

        def open_page(width: int, path: str):
            page = contexts[width].new_page()
            page.goto(base + path)
            page.wait_for_load_state("networkidle")
            return page

        yield open_page
        for ctx in contexts.values():
            ctx.close()


def _existing(out, path: str) -> bool:
    target = path.split("?", 1)[0]
    return (out / target).is_file() or (out / target / "index.html").is_file()


@pytest.mark.parametrize("width", WIDTHS)
def test_no_page_is_wider_than_the_screen(out, browse, width):
    wide = {}
    for path in PAGES:
        assert _existing(out, path), path
        page = browse(width, path)
        doc = page.evaluate("document.documentElement.scrollWidth")
        if doc > width:
            wide[path] = doc
        page.close()
    assert wide == {}, f"{width}px 화면보다 넓은 문서: {wide}"


#: 축소하지 않고 옆으로 미는 그림 — 화면에서의 글자 크기(px)는 CSS 글자 크기 × 화면 폭 / viewBox 폭.
SCALED_TEXT = """svg => {
  const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
  const sizes = [...svg.querySelectorAll('text')].map(t => parseFloat(getComputedStyle(t).fontSize) * scale);
  const taps = [...svg.querySelectorAll('a')].map(a => a.getBoundingClientRect().height);
  const box = svg.parentElement;
  return {font: Math.min(...sizes), tap: Math.min(...taps),
          scrolls: getComputedStyle(box).overflowX === 'auto'};
}"""


@pytest.mark.parametrize(
    ("path", "selector"),
    [("s/", "svg.fc-ch-sector-hm"), ("s/26/", "svg.fc-ch-overview")],
)
def test_sector_and_market_charts_scroll_instead_of_shrinking(browse, path, selector):
    page = browse(390, path)
    got = page.locator(selector).evaluate(SCALED_TEXT)
    page.close()
    assert got["font"] >= 10, f"{path}: 그림 글자 {got['font']:.1f}px"
    assert got["tap"] >= 24, f"{path}: 줄 링크 높이 {got['tap']:.0f}px"
    assert got["scrolls"], f"{path}: 그림을 감싼 상자가 옆으로 밀리지 않는다"


@pytest.mark.parametrize("path", ["market/", "m/operating_margin/"])
def test_market_histogram_keeps_eleven_pixel_text_on_a_phone(browse, path):
    """시장 히스토그램(R5)은 옆으로 밀지 않고 카드 폭에 맞춘다 — 390px 화면에서도 그림 글자가 11px 그대로."""
    page = browse(390, path)
    got = page.locator("svg.fc-hist").first.evaluate(SCALED_TEXT)
    page.close()
    assert got["font"] >= 10.95, f"{path}: 그림 글자 {got['font']:.1f}px"


@pytest.mark.parametrize("width", WIDTHS)
def test_compare_shows_both_companies_side_by_side(browse, width):
    page = browse(width, "compare/?c=005930,105560")
    page.locator("thead .fc-compare-company").nth(1).wait_for()
    got = page.evaluate(
        """() => {
      const box = document.querySelector('.fc-compare-page .fc-table-scroll').getBoundingClientRect();
      const row = document.querySelector('tr[data-key="debt_ratio"]');
      const cells = [...row.querySelectorAll('td.fc-compare-value')].map(td => td.getBoundingClientRect());
      const caption = row.querySelector('th').getBoundingClientRect();
      const hint = document.querySelector('.fc-scroll-hint');
      return {box: [box.left, box.right], cells: cells.map(r => [r.left, r.right, r.top]),
              caption: [caption.top, caption.bottom], hint: hint ? !hint.hidden : null,
              subheads: getComputedStyle(document.querySelector('.fc-compare-subheads')).display};
    }"""
    )
    page.close()
    left, right = got["box"]
    assert len(got["cells"]) == 2
    for cell_left, cell_right, _top in got["cells"]:
        assert left - 1 <= cell_left and cell_right <= right + 1, f"{width}px: 회사 칸이 잘린다 {got}"
    assert all(top >= got["caption"][1] - 1 for *_, top in got["cells"]), "지표 이름은 줄 위 캡션"
    assert got["hint"] is False, "두 곳이 다 보이면 '옆으로 밀기' 안내는 숨긴다"
    assert got["subheads"] == "none", "좁은 화면에선 열 머리(신호·값·경계값 / 대조군 중앙값) 줄을 숨긴다"


def test_compare_says_when_more_companies_are_off_screen(browse):
    page = browse(320, "compare/?c=005930,105560,028300")
    page.locator("thead .fc-compare-company").nth(2).wait_for()
    hint = page.locator(".fc-scroll-hint")
    assert hint.is_visible()
    assert "옆으로" in hint.text_content()
    page.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_board_tiles_fit_the_phone_without_sideways_scrolling(browse, width):
    # 회사 페이지 첫 화면은 질문 패널의 타일 칸이다(company/_board.html). 휴대폰에서 타일의 값·경계값·이름이
    # 옆으로 밀지 않아도 화면 안에 있어야 하고, 페이지 전체도 가로로 넘치지 않는다.
    page = browse(width, "c/005930/")
    got = page.evaluate(
        """() => {
      const r = (el) => { const b = el.getBoundingClientRect(); return [b.left, b.right]; };
      return {vw: document.documentElement.clientWidth, sw: document.documentElement.scrollWidth,
              tiles: [...document.querySelectorAll('.fc-tile')].map(r),
              parts: [...document.querySelectorAll('.fc-t-val, .fc-t-th, .fc-t-nm')].map(r)};
    }"""
    )
    page.close()
    vw = got["vw"]
    assert got["sw"] <= vw, f"가로로 넘친다 ({width}px): {got['sw']} > {vw}"
    assert len(got["tiles"]) >= 10
    for left, right in got["tiles"] + got["parts"]:
        assert -1 <= left and right <= vw + 1, f"타일이 첫 화면 밖 ({width}px): {left}~{right}"


@pytest.mark.parametrize("width", (360, 390))
@pytest.mark.parametrize("path", ["", "c/005930/", "market/", "compare/"])
def test_mobile_header_is_at_most_110px(browse, width, path):
    page = browse(width, path)
    got = page.evaluate(
        """() => {
      const nav = [...document.querySelectorAll('.fc-nav a')].map(a => a.getBoundingClientRect().top);
      return {h: document.querySelector('.fc-header').getBoundingClientRect().height,
              navRows: new Set(nav.map(Math.round)).size};
    }"""
    )
    page.close()
    assert got["h"] <= 110, f"{width}px {path or '/'}: 머리글 {got['h']:.0f}px"
    assert got["navRows"] == 1, "메뉴는 한 줄 (넘치면 옆으로 민다)"


def test_compare_add_box_has_no_empty_icon_indent(browse):
    page = browse(390, "compare/")
    got = page.evaluate(
        """() => {
      const form = document.querySelector('form.fc-compare-add');
      return {icon: !!form.querySelector('.fc-search-icon'),
              pad: parseFloat(getComputedStyle(form.querySelector('input')).paddingLeft)};
    }"""
    )
    page.close()
    assert got["icon"] or got["pad"] < 20, f"아이콘 없는 입력창에 아이콘 자리 여백 {got['pad']}px"
