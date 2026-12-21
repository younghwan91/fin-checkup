"""메뉴 4개 · 지금 메뉴 강조 · 깊은 페이지 이동 경로 · 꼬리글의 나란히 보기·관심종목 (viz 레인 R6).

`radical/REPORT.md` §4: 메뉴는 회사 찾기 · 읽는 법 · 시장 · AI·API. 나란히 보기·관심종목은 회사 페이지 버튼과
꼬리글로 옮긴다. §5: 지우는 페이지·주소 없음 — 메뉴에서 빠진 페이지도 모든 페이지에서 한 번에 닿는다.
"""

from __future__ import annotations

import html
import re
from datetime import date

import pytest
from hub_seed import html_pages, seed_site_cache

from fin_checkup.site import nav
from fin_checkup.site.build import build_site
from fin_checkup.storage import Cache

MENU = [("", "회사 찾기"), ("learn/", "읽는 법"), ("market/", "시장"), ("agents/", "AI·API")]


@pytest.fixture(scope="module")
async def out(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("nav")
    with Cache(tmp / "site.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


def read(out, rel: str) -> str:
    return html.unescape((out / rel).read_text(encoding="utf-8"))


def menu(text: str) -> str:
    m = re.search(r'<nav class="fc-nav"[^>]*>(.*?)</nav>', text, re.S)
    assert m, "메뉴가 없다"
    return m.group(1)


def menu_links(text: str, rel: str) -> list[tuple[str, str]]:
    """(사이트 기준 경로, 글자) — 상대 링크를 그 페이지 깊이만큼 되돌린다."""
    depth = rel.count("/")
    prefix = "./" if depth == 0 else "../" * depth
    got = []
    for href, label in re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', menu(text)):
        assert href.startswith(prefix), (rel, href)
        got.append((href[len(prefix):], label))
    return got


def current(text: str) -> list[tuple[str, str]]:
    return re.findall(r'<a [^>]*class="is-current" aria-current="(\w+)"[^>]*>([^<]*)</a>', menu(text))


def trail(text: str) -> list[str]:
    m = re.search(r'<nav class="fc-crumbs" aria-label="현재 위치">(.*?)</nav>', text, re.S)
    if not m:
        return []
    return [re.sub(r"<[^>]+>", "", li) for li in re.findall(r"<li>(.*?)</li>", m.group(1))]


def test_every_page_has_the_same_four_item_menu(out):
    pages = html_pages(out)
    assert len(pages) >= 10
    for path in pages:
        rel = path.relative_to(out).as_posix()
        if rel == "404.html":  # 절대 루트 기준 링크
            continue
        assert menu_links(read(out, rel), rel) == MENU, rel


@pytest.mark.parametrize(
    ("rel", "expected"),
    [
        ("index.html", [("page", "회사 찾기")]),
        ("c/005930/index.html", [("true", "회사 찾기")]),
        ("compare/index.html", [("true", "회사 찾기")]),
        ("watch/index.html", [("true", "회사 찾기")]),
        ("learn/index.html", [("page", "읽는 법")]),
        ("learn/first-read/index.html", [("true", "읽는 법")]),
        ("m/index.html", [("true", "읽는 법")]),
        ("m/operating_margin/index.html", [("true", "읽는 법")]),
        ("market/index.html", [("page", "시장")]),
        ("s/index.html", [("true", "시장")]),
        ("agents/index.html", [("page", "AI·API")]),
        ("404.html", []),
    ],
)
def test_current_menu_item_is_highlighted(out, rel, expected):
    assert current(read(out, rel)) == expected


def test_deep_pages_have_breadcrumbs_and_menu_tops_do_not(out):
    assert trail(read(out, "c/005930/index.html")) == ["회사 찾기", "삼성전자"]
    assert trail(read(out, "compare/index.html")) == ["회사 찾기", "나란히 보기"]
    assert trail(read(out, "watch/index.html")) == ["회사 찾기", "관심종목"]
    assert trail(read(out, "learn/first-read/index.html")) == ["읽는 법", "재무제표 처음 읽기"]
    assert trail(read(out, "m/index.html")) == ["읽는 법", "지표"]
    assert trail(read(out, "m/operating_margin/index.html")) == ["읽는 법", "지표", "영업이익률"]
    assert trail(read(out, "s/index.html")) == ["시장", "업종"]
    for rel in ("index.html", "learn/index.html", "market/index.html", "agents/index.html", "404.html"):
        assert trail(read(out, rel)) == [], rel
    # 마지막 칸은 지금 페이지 — 링크가 아니다.
    text = read(out, "m/operating_margin/index.html")
    assert '<span aria-current="page">영업이익률</span>' in text
    assert '<a href="../../m/">지표</a>' in text and '<a href="../../learn/">읽는 법</a>' in text


def test_every_deep_page_gets_a_full_trail(out):
    """깊은 페이지는 빠짐없이 이동 경로가 있다 — 이름을 넘기지 않은 템플릿이 생기면 여기서 걸린다."""
    for path in html_pages(out):
        rel = path.relative_to(out).as_posix()
        if nav.section(rel) is None or nav.is_menu_top(rel):
            continue
        got = trail(read(out, rel))
        assert len(got) >= 2 and all(got), rel


def test_sector_pages_trail_through_the_sector_list(out):
    groups = sorted(p for p in (out / "s").glob("*/index.html"))
    assert groups, "업종 페이지가 없다"
    got = trail(read(out, groups[0].relative_to(out).as_posix()))
    assert got[:2] == ["시장", "업종"] and len(got) == 3


def test_compare_and_watch_left_the_menu_but_stay_one_tap_away(out):
    for path in html_pages(out):
        rel = path.relative_to(out).as_posix()
        text = read(out, rel)
        assert "compare/" not in menu(text) and "watch/" not in menu(text), rel
        foot = re.search(r'<p class="fc-foot-links">(.*?)</p>', text, re.S)
        assert foot, rel
        assert ">나란히 보기</a>" in foot.group(1) and ">관심종목</a>" in foot.group(1), rel
        assert ">지표 해설</a>" in foot.group(1) and ">업종</a>" in foot.group(1), rel


def test_company_page_keeps_compare_and_watch_buttons(out):
    text = read(out, "c/005930/index.html")
    actions = re.search(r'<div class="fc-actions" id="actions">(.*?)</div>', text, re.S).group(1)
    assert "compare/?add=005930" in actions and "fc-watch-toggle" in actions


def test_crumbs_helper_rules():
    assert nav.crumbs("index.html") == ()
    assert nav.crumbs("c/005930/index.html") == ()  # 이름 없이는 반쪽 경로를 만들지 않는다
    assert [c.label for c in nav.crumbs("s/C26/index.html", "전자부품")] == ["시장", "업종", "전자부품"]
    assert nav.crumbs("s/C26/index.html", "전자부품")[-1].path is None
    assert nav.section("404.html") is None
