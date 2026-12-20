"""휴대폰 지표 카드 — 계산식·경계값은 늘 보이고, 동종업계 분포 그림은 숫자 요약 아래 한 번 눌러 펼친다.

라이브 사이트를 390px 로 보니 카드 하나가 거의 한 화면(780px 안팎)이라 지표 17개가 10화면을 넘었다.
높이의 절반이 분포 그림과 범례였다. 그림은 페이지에 그대로 두되(<details>) 요약 한 줄만 먼저 보인다.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
from hub_seed import SAMSUNG
from test_site_sector import seed_group

from fin_checkup.site.build import build_site
from fin_checkup.site.guard import check_site
from fin_checkup.storage import Cache

#: 휴대폰 화면 높이(390×844)보다 한참 작아야 카드 여러 장이 한 화면에 걸친다.
MAX_CARD_HEIGHT = 600


@pytest.fixture
async def out(tmp_path):
    with Cache(tmp_path / "s.duckdb") as cache:
        seed_group(cache)  # 같은 업종 회사가 있어야 분포 그림이 그려진다
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


def cards(out) -> list[str]:
    text = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    return re.findall(r'<li class="fc-metric .*?</li>\n    (?=<li class="fc-metric|</ul>)', text, re.S)


def test_peer_figure_is_shown_directly_with_numeric_summary(out):
    with_strip = [c for c in cards(out) if "fc-peer" in c]
    assert with_strip, "시드에 분포 그림이 있는 카드가 없다"
    for card in with_strip:
        fig = re.search(r'<figure class="fc-peer">(.*?)</figure>', card, re.S)
        assert fig, "분포 그림은 <figure class=\"fc-peer\"> 안에 바로 보여 준다"
        for needed in ("분포", "가운데 50%", "중앙값", "이 회사"):
            assert needed in fig.group(1), needed
        assert "<svg" in fig.group(1)


def test_formula_and_band_are_never_folded(out):
    for card in cards(out):
        assert "<dt>계산식</dt>" in card
        before_dl = card[: card.index('<dl class="fc-basis-list">')]
        assert "<details" not in before_dl, "계산식·경계값이 접힌 영역 안에 있다"


def test_folded_cards_pass_the_site_guard(out):
    assert check_site(out) == []


def test_browser_phone_cards_stay_short_and_show_peer_chart(out):
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(base + f"c/{SAMSUNG.stock_code}/")
        heights = page.locator("li.fc-metric").evaluate_all(
            "els => els.map(e => e.getBoundingClientRect().height)"
        )
        assert heights and max(heights) < MAX_CARD_HEIGHT, heights
        card = page.locator("li.fc-metric:has(figure.fc-peer)").first
        svg = card.locator("figure.fc-peer svg")
        assert svg.is_visible()
        assert card.locator("dl.fc-basis-list").is_visible()


def test_last_year_row_separates_change_from_evaluation(out):
    """"작년 118.70% ↑ 악화" 는 화살표(값이 올랐다)와 낱말(나빠졌다)이 반대로 읽혔다.

    카드에는 값의 움직임(27.93% → 29.94% · 2.01%p 높아짐)과 평가(…나빠진 쪽)를 줄을 나눠 적는다.
    """
    rows = [
        re.search(r'<dt>작년 대비</dt><dd class="fc-delta">(.*?)</dd>', c, re.S)
        for c in cards(out)
    ]
    rows = [r.group(1) for r in rows if r]
    assert rows, "시드에 작년 대비가 있는 카드가 없다"
    for row in rows:
        for contradicting in ("↑", "↓", "개선", "악화"):
            assert contradicting not in row, row
        if "작년과 같음" not in row:
            assert re.search(r"→ .*?(높아짐|낮아짐|늘어남|줄어듦)", row), row
    assert any('<span class="fc-delta-eval">' in r and "쪽" in r for r in rows), "평가 줄이 없다"


# ── 넓은 화면: 카드 줄 맞춤 ──────────────────────────────────────
# 두 열로 놓인 카드는 이름·값 / 설명 / 계산식 / 경계값 / 작년 대비 / 분포 / 링크 / 비고 줄이 서로 어긋났다
# (설명이 두 줄인 카드 옆의 한 줄 카드는 계산식이 한 줄 위에서 시작). 같은 줄에 놓인 카드는 같은 높이에서
# 같은 항목이 시작하게 CSS subgrid 로 맞춘다. 휴대폰(한 열)은 그대로 쌓는다 — 페이지가 길어지지 않게.


def test_card_grid_rows_are_placed_in_the_stylesheet():
    """CI 에는 Chromium 이 없다 — 브라우저 테스트가 건너뛰어도 규칙이 지워지면 여기서 잡는다."""
    import fin_checkup.site

    css = (Path(fin_checkup.site.__file__).parent / "static" / "site.css").read_text(encoding="utf-8")
    block = css[css.index("@supports (grid-template-rows: subgrid)") :]
    assert block.index("@media (min-width: 40rem)") < block.index(".fc-metric-grid"), "넓은 화면에서만"
    assert "grid-template-rows: subgrid" in block[block.index(".fc-metric-grid") :]
    parts = (".fc-metric-head", ".fc-desc", ".fc-basis-list", ".fc-peer", ".fc-metric-links", ".fc-note")
    for selector in parts:
        assert f".fc-metric-grid {selector}" in block, selector


def test_company_metric_list_opts_into_the_card_grid(out):
    text = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    assert '<ul class="fc-metrics fc-metric-grid">' in text


def test_browser_desktop_cards_in_a_row_line_up(out):
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(base + f"c/{SAMSUNG.stock_code}/")
        rows = page.locator("ul.fc-metric-grid").evaluate_all(
            """lists => lists.flatMap(ul => {
                const cards = [...ul.children];
                const top = (el, sel) => {
                    const n = el.querySelector(sel);
                    return n ? Math.round(n.getBoundingClientRect().top) : null;
                };
                const out = [];
                for (let i = 0; i + 1 < cards.length; i += 2) {
                    out.push(['.fc-desc', 'dl.fc-basis-list dt', '.fc-metric-links'].map(
                        s => [top(cards[i], s), top(cards[i + 1], s)]));
                }
                return out;
            })"""
        )
        assert rows, "두 열로 놓인 카드가 없다"
        for row in rows:
            for left, right in row:
                if left is not None and right is not None:
                    assert left == right, row


def test_browser_phone_cards_stay_one_column(out):
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(base + f"c/{SAMSUNG.stock_code}/")
        lefts = page.locator("ul.fc-metric-grid > li").evaluate_all(
            "els => els.map(e => Math.round(e.getBoundingClientRect().left))"
        )
        assert len(set(lefts)) == 1, lefts


def test_browser_definition_popover_appears_only_on_hover_or_focus(out):
    """지표 이름의 뜻 풀이(?)는 올렸을 때만 뜬다.

    2026-11-28 CSS 수정에서 규칙이 깨져 `.fc-def-pop { display: block }` 만 남았다. 그 뒤로 모든 카드에
    풀이 상자가 늘 떠서 '왜 이 색' 문장과 설명을 가렸고, 390px 에서는 화면 밖(오른쪽 410px)까지 튀어나가
    페이지가 옆으로 밀렸다(2026-12-07 라이브 사이트에서 발견).
    """
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(base + f"c/{SAMSUNG.stock_code}/")
        pops = page.locator(".fc-def-pop")
        assert pops.count() > 0
        shown = pops.evaluate_all("els => els.map(e => getComputedStyle(e).display)")
        assert shown == ["none"] * pops.count()
        width = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        assert width[0] <= width[1], f"휴대폰에서 페이지가 옆으로 밀린다: {width}"

        labels = page.locator(".fc-metric-label")
        for i in range(labels.count()):
            label = labels.nth(i)
            label.scroll_into_view_if_needed()
            label.hover()
            pop = label.locator(".fc-def-pop")
            assert pop.evaluate("e => getComputedStyle(e).display") == "block"
            right = pop.evaluate("e => e.getBoundingClientRect().right")
            assert right <= width[1], f"뜻 풀이가 화면 밖으로 나간다: {i}번째 카드 {right}"


# ── 카드 중복 정리 · 🔴 가 흔한지 드문지 (2026-12-14 분석 보고 4·5) ──────────


def each_card(out) -> list[str]:
    """지표 카드 하나씩 — 묶음의 마지막 카드도 (`cards` 는 묶음 끝 카드를 다음 묶음 첫 카드와 붙인다)."""
    text = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    metrics = re.search(r'<section class="fc-section" id="metrics".*?</section>', text, re.S).group(0)
    return ['<li class="fc-metric ' + c for c in metrics.split('<li class="fc-metric ')[1:]]


def test_card_has_no_last_year_bar_chart(out):
    """작년/올해 막대는 바로 위 글 "10.88% → 13.07%" 를 되풀이했다."""
    text = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    assert "fc-ch-delta" not in text


def test_same_value_has_one_precision_on_a_card(out):
    """카드 머리 13.07% 와 분포 띠 13.1% — 같은 값은 같은 모양으로."""
    checked = 0
    for card in each_card(out):
        head = re.search(r'<span class="fc-metric-value[^"]*">([^<]+)</span>', card).group(1)
        fig = re.search(r'<figure class="fc-peer">(.*?)</figure>', card, re.S)
        if not fig:
            continue
        assert f"파란 점: 이 회사 {head}" in fig.group(1), (head, fig.group(1)[-300:])
        assert re.search(rf'class="fc-ch-mine-label"[^>]*>{re.escape(head)}</text>', fig.group(1)), head
        checked += 1
    assert checked


def market_red_shares(out) -> dict[str, tuple[str, str]]:
    """시장 전체 분포 페이지의 지표별 위험 (비율, 곳 수)."""
    text = (out / "market" / "index.html").read_text(encoding="utf-8")
    shares = {}
    for chunk in text.split('<li class="fc-metric" id="d-')[1:]:
        key, block = chunk.split('"', 1)
        red = re.search(r'<li class="sig-red">.*?위험 ([\d.]+)% <small>\(([\d,]+)곳\)</small>', block, re.S)
        if red:
            shares[key] = red.groups()
    return shares


def test_red_cards_say_how_common_red_is_with_the_market_page_numbers(out):
    market = market_red_shares(out)
    total = len(list((out / "c").glob("*/index.html")))
    seen = 0
    for card in each_card(out):
        key = re.search(r'id="m-(\w+)"', card).group(1)
        share = re.search(r'<p class="fc-red-share">(.*?)</p>', card, re.S)
        if 'class="fc-metric sig-red"' not in card:
            assert share is None, key
            continue
        assert share, key
        percent, count = market[key]
        assert f"상장사 {total:,}곳 중 {count}곳({percent}%)" in share.group(1), share.group(1)
        seen += 1
    assert seen, "시드에 위험 카드가 없다"


def test_summary_red_rows_carry_the_same_share(out):
    text = (out / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    market = market_red_shares(out)
    row = r'<tr class="fc-sum-top sig-red" data-key="(\w+)">.*?<tr class="fc-sum-sub">(.*?)</tr>'
    rows = re.findall(row, text, re.S)
    assert rows
    for key, sub in rows:
        assert f"상장사의 {market[key][0]}%가 위험" in sub, key
