"""`docs/embed.md`·`docs/embed.en.md` 의 붙이는 코드가 회사 페이지가 실제로 내는 코드와 같은지.

문서의 예시는 삼성전자(005930) · 사이트의 현재 사업연도 · Pages 주소다. 배지 경로나 alt 문구가
바뀌면 문서도 따라 바뀌어야 블로거가 복사한 코드가 깨지지 않는다. 시험 빌드는 고정 시드(2024)로
돌므로 연도만은 문서의 값으로 바꿔 대조한다 — 문서 연도가 다른 손글씨 예시와 같은 해인지는
`test_readme.py` 가 본다.
"""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path

import pytest
from hub_seed import seed_site_cache

from fin_checkup.site.build import build_site
from fin_checkup.storage import Cache

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs" / "embed.md", ROOT / "docs" / "embed.en.md"]
SITE_URL = "https://younghwan91.github.io/fin-checkup/"


@pytest.mark.parametrize("doc_path", DOCS, ids=lambda p: p.name)
async def test_embed_doc_snippets_match_the_company_page(tmp_path, doc_path):
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        out = tmp_path / "out"
        await build_site(cache, out, 2024, base_url=SITE_URL, built_on=date(2026, 11, 21))
    page = (out / "c" / "005930" / "index.html").read_text(encoding="utf-8")
    embed = page[page.index('id="embed"') :]
    blocks = re.findall(r'<pre class="fc-code-block"><code>(.*?)</code></pre>', embed)
    snippets = [html.unescape(s) for s in blocks]
    assert len(snippets) == 2  # 마크다운 · HTML

    doc = doc_path.read_text(encoding="utf-8")
    doc_year = re.search(r"삼성전자 (\d{4}) 재무 신호등", doc).group(1)
    for snippet in snippets:
        assert "삼성전자 2024 재무 신호등" in snippet  # 시드 빌드 연도가 alt 에 들어간다
        snippet = snippet.replace("삼성전자 2024 재무 신호등", f"삼성전자 {doc_year} 재무 신호등")
        assert snippet in doc, snippet


@pytest.mark.parametrize("doc_path", DOCS, ids=lambda p: p.name)
def test_every_embed_snippet_in_the_doc_links_back_to_the_company_page(doc_path):
    doc = doc_path.read_text(encoding="utf-8")
    badges = re.findall(r"badge/(\w{6})\.svg", doc)
    assert badges
    for line in doc.splitlines():
        if "badge/" in line and (line.startswith("[![") or line.startswith("<a ")):
            code = re.search(r"badge/(\w{6})\.svg", line).group(1)
            assert f"{SITE_URL}c/{code}/" in line, line


def test_translation_keeps_every_code_block_verbatim():
    # 영어판은 설명만 옮긴다 — 붙이는 코드가 한 글자라도 다르면 블로거가 복사한 배지가 깨진다(#126).
    ko, en = (re.findall(r"```\w*\n(.*?)```", p.read_text(encoding="utf-8"), re.S) for p in DOCS)
    assert ko and ko == en


def test_translation_keeps_the_not_a_score_and_not_advice_lines():
    en = DOCS[1].read_text(encoding="utf-8")
    assert "not a score or a grade" in en and "not an investment opinion" in en


def test_both_languages_link_to_each_other_and_readme_en_points_to_english():
    ko, en = (p.read_text(encoding="utf-8") for p in DOCS)
    assert "(embed.en.md)" in ko.split("\n\n")[1]
    assert "(embed.md)" in en.split("\n\n")[1]
    readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
    assert "docs/embed.en.md" in readme_en and "(docs/embed.md)" not in readme_en
