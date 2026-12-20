"""`<head>` 메타 — 페이지별 제목·설명, canonical, Open Graph·트위터 카드, lang, theme-color.

절대주소(canonical·og:url·og:image)는 `--base-url` 이 절대주소일 때만 낸다. 기본값 `/` 로 만든
canonical 은 GitHub Pages 하위 경로(`/fin-checkup/`)에서 틀린 주소가 된다.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date

import pytest
from hub_seed import html_pages, seed_site_cache
from PIL import Image

from fin_checkup.site import build
from fin_checkup.site.build import build_site
from fin_checkup.site.context import OG_IMAGE_PAGE, page_url
from fin_checkup.site.images.fonts import resolve_fonts
from fin_checkup.site.seo import check_seo
from fin_checkup.storage import Cache

BASE = "https://example.github.io/fin-checkup/"


async def _build(tmp_path, base_url: str = BASE, name: str = "out", images: bool = False):
    with Cache(tmp_path / f"{name}.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp_path / name
        await build_site(
            cache, target, 2024, base_url=base_url, built_on=date(2026, 11, 21), images=images
        )
    return target


@pytest.fixture
async def out(tmp_path):
    return await _build(tmp_path)


def read(out, path: str) -> str:
    return (out / path).read_text(encoding="utf-8")


def meta(text: str, attr: str, name: str) -> str | None:
    m = re.search(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', text)
    return html.unescape(m.group(1)) if m else None


def head(text: str) -> str:
    return text.split("</head>", 1)[0]


def json_ld(text: str) -> dict:
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', head(text), re.DOTALL)
    assert len(blocks) == 1, blocks
    return json.loads(blocks[0])


@pytest.mark.parametrize(
    ("path", "url"),
    [("index.html", ""), ("c/005930/index.html", "c/005930/"), ("feeds/x.xml", "feeds/x.xml")],
)
def test_page_url_drops_index_html(path, url):
    assert page_url(path) == url


async def test_company_title_and_description_state_the_year_and_metric_count(out):
    text = read(out, "c/005930/index.html")
    title = html.unescape(re.search(r"<title>([^<]*)</title>", text).group(1))
    # 사람들이 치는 말("삼성전자 재무제표", "삼성전자 부채비율")이 앞에 온다.
    # 검색 결과는 제목을 60자 남짓에서 자른다.
    assert title == "삼성전자 재무제표 신호등 — 부채비율·영업이익률·ROE 등 17개 지표 (2024)"
    assert len(title) <= 60
    desc = meta(text, "name", "description")
    assert desc is not None and "삼성전자" in desc and "005930" in desc and "계산식과 경계값" in desc
    assert "부채비율·영업이익률·ROE" in desc
    # 신호 개수는 기호가 아니라 글자로 — 검색 결과 스니펫에 이모지만 남지 않게.
    assert "위험" in desc or "주의" in desc or "정상" in desc


async def test_every_page_has_its_own_title_and_description(out):
    seen_titles: set[str] = set()
    for path in html_pages(out):
        text = read(out, str(path.relative_to(out)))
        title = re.search(r"<title>([^<]*)</title>", text).group(1)
        assert title not in seen_titles, f"{path}: 제목이 다른 페이지와 같다"
        seen_titles.add(title)
        desc = meta(text, "name", "description")
        assert desc and len(desc) >= 20, f"{path}: 설명이 없다"
        assert meta(text, "property", "og:title") == html.unescape(title), path
        assert meta(text, "property", "og:description") == desc, path
        assert meta(text, "name", "twitter:title") == html.unescape(title), path
        assert meta(text, "name", "twitter:description") == desc, path


async def test_canonical_and_og_url_are_absolute_with_a_base_url(out):
    text = read(out, "c/005930/index.html")
    assert f'<link rel="canonical" href="{BASE}c/005930/">' in text
    assert meta(text, "property", "og:url") == f"{BASE}c/005930/"
    assert f'<link rel="canonical" href="{BASE}">' in read(out, "index.html")
    assert f'<link rel="canonical" href="{BASE}learn/">' in read(out, "learn/index.html")


async def test_no_canonical_without_an_absolute_base_url(tmp_path):
    out = await _build(tmp_path, base_url="/", name="rel")
    for path in html_pages(out):
        text = path.read_text(encoding="utf-8")
        assert 'rel="canonical"' not in text, path
        assert 'property="og:url"' not in text and 'property="og:image"' not in text, path
        assert "application/ld+json" not in text, f"{path}: 상대 주소의 JSON-LD 는 틀린 정보다"


async def test_common_tags_lang_theme_color_site_name_and_card(out):
    for path in ("index.html", "c/005930/index.html", "learn/index.html"):
        text = read(out, path)
        assert '<html lang="ko"' in text
        assert meta(text, "property", "og:site_name") == "fin-checkup"
        assert meta(text, "property", "og:locale") == "ko_KR"
        assert meta(text, "property", "og:type") == "website"
        assert 'name="theme-color"' in head(text)
        assert meta(text, "name", "twitter:card") == "summary", "이미지가 없으면 큰 카드를 쓰지 않는다"


async def test_no_og_image_without_pngs(tmp_path):
    out = await _build(tmp_path, name="noimg", images=False)
    assert 'property="og:image"' not in read(out, "c/005930/index.html")
    assert not (out / "og").exists()


@pytest.mark.skipif(resolve_fonts() is None, reason="한국어 글꼴 없음 (CI 는 fonts-noto-cjk 를 깐다)")
async def test_og_image_points_at_a_png_that_was_built(tmp_path):
    out = await _build(tmp_path, name="img", images=True)
    text = read(out, "c/005930/index.html")
    assert meta(text, "property", "og:image") == f"{BASE}og/005930.png"
    assert meta(text, "name", "twitter:card") == "summary_large_image"
    assert meta(text, "name", "twitter:image") == f"{BASE}og/005930.png"
    assert json_ld(text)["primaryImageOfPage"] == f"{BASE}og/005930.png"
    assert check_seo(out) == []
    with Image.open(out / "og/005930.png") as png:
        assert png.size == (1200, 630)
    # 회사가 아닌 페이지는 회사 카드가 아니라 사이트 카드(시장 전체 분포)를 쓴다.
    assert meta(read(out, "index.html"), "property", "og:image") == f"{BASE}og/market.png"


async def test_without_a_korean_font_the_build_skips_pngs_and_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "resolve_fonts", lambda: None)
    with Cache(tmp_path / "nofont.duckdb") as cache:
        seed_site_cache(cache)
        report = await build_site(cache, tmp_path / "nofont", 2024, base_url=BASE, images=True)
    assert "fonts-noto-cjk" in report.image_warning
    assert OG_IMAGE_PAGE not in report.pages
    assert not (tmp_path / "nofont" / "og").exists()
    assert 'property="og:image"' not in read(tmp_path / "nofont", "c/005930/index.html")


async def test_company_name_in_meta_is_escaped(tmp_path):
    from fin_checkup.models import CorpCode

    with Cache(tmp_path / "x.duckdb") as cache:
        seed_site_cache(cache)
        cache.save_corp_codes(
            [CorpCode(corp_code="00126380", corp_name='삼성"><script>x</script>', stock_code="005930")]
        )
        target = tmp_path / "esc"
        await build_site(cache, target, 2024, base_url=BASE, built_on=date(2026, 11, 21))
    text = (target / "c" / "005930" / "index.html").read_text(encoding="utf-8")
    assert "<script>x</script>" not in text
    assert '"><script>' not in head(text)


async def test_company_json_ld_names_the_company_and_the_path_to_it(out):
    data = json_ld(read(out, "c/005930/index.html"))
    assert data["@context"] == "https://schema.org" and data["@type"] == "WebPage"
    assert data["url"] == data["@id"] == f"{BASE}c/005930/"
    assert data["inLanguage"] == "ko-KR"
    assert data["isPartOf"]["url"] == BASE
    assert data["about"] == {"@type": "Corporation", "name": "삼성전자", "tickerSymbol": "KRX:005930"}
    assert data["dateModified"] == "2026-11-21"
    crumbs = data["breadcrumb"]["itemListElement"]
    assert [c["position"] for c in crumbs] == list(range(1, len(crumbs) + 1))
    assert crumbs[0]["item"] == BASE and crumbs[-1] == {
        "@type": "ListItem", "position": len(crumbs), "name": "삼성전자", "item": f"{BASE}c/005930/"
    }
    # 판단으로 읽히는 schema.org 속성(평점·리뷰)은 넣지 않는다 — docs/REGULATORY.md.
    assert not {"aggregateRating", "review"} & data.keys()


async def test_every_indexable_page_has_json_ld_and_404_has_none(out):
    for path in html_pages(out):
        rel = str(path.relative_to(out))
        text = read(out, rel)
        if rel == "404.html":
            assert "application/ld+json" not in text
            continue
        assert json_ld(text)["url"] == meta(text, "property", "og:url"), rel


async def test_json_ld_cannot_be_closed_by_a_company_name(tmp_path):
    from fin_checkup.models import CorpCode

    with Cache(tmp_path / "ld.duckdb") as cache:
        seed_site_cache(cache)
        cache.save_corp_codes(
            [CorpCode(corp_code="00126380", corp_name="삼성</script><b>&", stock_code="005930")]
        )
        target = tmp_path / "ld"
        await build_site(cache, target, 2024, base_url=BASE, built_on=date(2026, 11, 21))
    data = json_ld(read(target, "c/005930/index.html"))
    assert data["about"]["name"] == "삼성</script><b>&"


async def test_seo_guard_passes_a_clean_build(out):
    assert check_seo(out) == []


async def test_seo_guard_passes_a_relative_build(tmp_path):
    assert check_seo(await _build(tmp_path, base_url="/", name="rel2")) == []


async def test_seo_guard_catches_missing_meta_json_ld_and_sitemap_entries(out):
    page = out / "c" / "005930" / "index.html"
    text = page.read_text(encoding="utf-8")
    text = re.sub(r'<meta name="description" content="[^"]*">', "", text)
    text = re.sub(r'<script type="application/ld\+json">.*?</script>', "", text, flags=re.DOTALL)
    page.write_text(text, encoding="utf-8")
    sitemap = out / "sitemap.xml"
    sitemap.write_text(
        sitemap.read_text(encoding="utf-8").replace(f"<loc>{BASE}c/105560/</loc>", ""), encoding="utf-8"
    )
    found = {(v.path, v.detail) for v in check_seo(out)}
    assert ("c/005930/index.html", '<meta name="description"> 가 없다') in found
    assert ("c/005930/index.html", "JSON-LD 가 0개 (정확히 하나)") in found
    assert ("c/105560/index.html", "sitemap.xml 에 없다") in found


async def test_seo_guard_needs_sitemap_and_robots(out):
    (out / "sitemap.xml").unlink()
    (out / "robots.txt").unlink()
    details = [v.detail for v in check_seo(out)]
    assert "robots.txt 가 없다" in details and "sitemap.xml 가 없다" in details


async def test_seo_guard_catches_duplicate_titles(out):
    other = out / "c" / "105560" / "index.html"
    mine = re.search(r"<title>[^<]*</title>", read(out, "c/005930/index.html")).group(0)
    replaced = re.sub(r"<title>[^<]*</title>", mine, read(out, "c/105560/index.html"))
    other.write_text(replaced, encoding="utf-8")
    assert any("제목이 다른 페이지" in v.detail for v in check_seo(out))


def test_pages_workflow_runs_the_seo_guard():
    """배포 워크플로가 `site check` 를 돌려야 이 가드가 배포를 막는다 (check_seo 는 cli site check 안)."""
    from pathlib import Path

    workflow = (Path(__file__).parents[1] / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "fin_checkup.cli site check site-out" in workflow


REPO_URL = "https://github.com/younghwan91/fin-checkup"
REPO_FACT = "이 사이트의 계산 코드는 모두 공개돼 있습니다(MIT)"
STAR_PHRASE = "쓸 만했다면 ⭐ 로 표시해 둘 수 있습니다"
# ⭐ 를 말해도 되는 페이지 — 회사 숫자가 없는 곳만. 빨간불을 본 직후의 부탁이 되지 않게
# 회사·섹터·지표·시장·비교 페이지에는 두지 않는다 (DESIGN.md R1, docs/REGULATORY.md).
STAR_PAGES = frozenset({"index.html", "learn/index.html", "agents/index.html"})
# 스타 요청으로 읽히는 말. "스타일·스타트" 는 아니다.
STAR_ASK = re.compile(r"⭐|★|(?<![가-힣])스타(?![일트])|\bstar(?:s|red|ring)?\b", re.IGNORECASE)


def visible_text(text: str) -> str:
    """태그·속성을 뺀 본문 글자 + 사람이 읽는 속성(aria-label·title·alt)."""
    attrs = " ".join(re.findall(r'\b(?:aria-label|title|alt)="([^"]*)"', text))
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.DOTALL)
    return html.unescape(re.sub(r"<[^>]+>", " ", body) + " " + attrs)


async def test_every_page_links_the_repo_for_stars(out):
    """레포로 가는 길(머리글 아이콘 + 꼬리글 사실 문장)은 전 페이지에, ⭐ 구절은 허용 목록에만."""
    pages = [p.relative_to(out).as_posix() for p in html_pages(out)]
    assert STAR_PAGES <= set(pages)
    for path in pages:
        text = read(out, path)
        assert f'class="fc-star" href="{REPO_URL}"' in text, path
        assert 'aria-label="GitHub 소스 코드 보기 (MIT)"' in text, path
        assert 'title="GitHub 소스 코드 보기 (MIT)"' in text, path
        note = re.search(r'<p class="fc-star-note">(.*?)</p>', text, re.DOTALL)
        assert note, path
        assert REPO_FACT in note.group(1), path
        assert f'href="{REPO_URL}/issues/new/choose"' in note.group(1), path
        words = visible_text(text)
        if path in STAR_PAGES:
            assert STAR_PHRASE in words, path
            assert len(STAR_ASK.findall(words)) == 1, path
        else:
            assert not STAR_ASK.search(words), f"{path}: {STAR_ASK.search(words).group(0)!r}"


async def test_repo_links_send_only_the_origin(out):
    """페이지 전체는 no-referrer, 레포 링크만 출처 도메인을 넘긴다 (DESIGN.md T6, docs/PRIVACY.md).

    origin 은 `https://<사이트>/` 까지만 — 어느 회사 페이지에서 왔는지는 넘어가지 않는다.
    """
    anchor = re.compile(r"<a\b[^>]*>")
    for p in html_pages(out):
        path = p.relative_to(out).as_posix()
        text = read(out, path)
        assert '<meta name="referrer" content="no-referrer">' in text, path
        for tag in anchor.findall(text):
            to_repo = re.search(rf'href="{re.escape(REPO_URL)}(?:[/?#][^"]*)?"', tag)
            has_origin = 'referrerpolicy="origin"' in tag
            assert bool(to_repo) == has_origin, f"{path}: {tag}"


async def test_static_json_has_no_star_request(out):
    """정적 API·빌드 정보(JSON)는 기계가 읽는 응답이다 — 스타 요청 문구를 싣지 않는다."""
    files = sorted(out.rglob("*.json"))
    assert files
    for f in files:
        assert not STAR_ASK.search(f.read_text(encoding="utf-8")), f.relative_to(out).as_posix()


def test_runtime_answers_have_no_star_request():
    """MCP 도구 결과·서버 안내, API 응답, 알림 문구, 면책·표시 지침에 스타 요청이 없다.

    도구 결과를 받은 에이전트가 사용자에게 스타를 부탁하게 되면 안 된다 — 레포 주소는 출처 링크로만.
    """
    from pathlib import Path

    src = Path(__file__).parents[1] / "src/fin_checkup"
    files = [
        *sorted((src / "mcp").rglob("*.py")),
        *sorted((src / "api").rglob("*.py")),
        *sorted((src / "alerts").rglob("*.py")),
        src / "disclaimer.py",
        src / "presentation.py",
        src / "service.py",
    ]
    assert len(files) > 6
    for f in files:
        hit = STAR_ASK.search(f.read_text(encoding="utf-8"))
        assert not hit, f"{f.relative_to(src)}: {hit.group(0)!r}"
