"""README 가 지키는 것 — 깨진 상대 링크, 금지 표현, 회사 페이지 없이 떠도는 배지.

README 첫 화면은 사이트로 보내는 입구다. 상대 경로가 파일 이동으로 깨지거나, 홍보 문구에 "추천" 같은
말이 섞이거나(`docs/REGULATORY.md`), 배지를 근거(회사 페이지) 없이 붙이면(`docs/embed.md`) 첫 화면이
도구가 하지 않는 말을 대신 하게 된다. 사이트 주소가 실제로 열리는지는 네트워크라 여기서 보지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fin_checkup.explain.banned import find_outside_allowed

ROOT = Path(__file__).resolve().parents[1]
#: README.pypi.md 는 README.md 에서 생성한 PyPI 긴 설명이다 — tests/test_packaging.py 가 본다.
READMES = sorted(p for p in ROOT.glob("README*.md") if p.name != "README.pypi.md")
SITE_URL = "https://younghwan91.github.io/fin-checkup/"

#: `[글](대상)` · `![글](대상)` · `<img src="대상">` · `<a href="대상">`
_LINK = re.compile(r"\]\(([^)\s]+)\)|(?:src|href)=\"([^\"]+)\"")


def _relative_targets(text: str) -> list[str]:
    targets = [a or b for a, b in _LINK.findall(text)]
    return [t for t in targets if not re.match(r"[a-z]+:|#", t)]


def test_there_is_a_readme():
    assert ROOT / "README.md" in READMES


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_relative_links_point_to_existing_files(readme):
    text = readme.read_text(encoding="utf-8")
    missing = [t for t in _relative_targets(text) if not (ROOT / t.split("#")[0]).exists()]
    assert missing == []


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_readme_links_the_live_site_on_the_first_screen(readme):
    first_screen = "\n".join(readme.read_text(encoding="utf-8").splitlines()[:15])
    assert SITE_URL in first_screen
    assert f"{SITE_URL}c/005930/" in first_screen


def test_korean_readme_has_no_banned_phrases():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert find_outside_allowed(text) == []


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_badges_in_readme_link_back_to_the_company_page(readme):
    for line in readme.read_text(encoding="utf-8").splitlines():
        for code in re.findall(r"badge/(\w{6})\.svg", line):
            assert f"]({SITE_URL}c/{code}/)" in line or f'href="{SITE_URL}c/{code}/"' in line, line


def test_readmes_link_to_each_other_at_the_top():
    ko = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:5]
    en = (ROOT / "README.en.md").read_text(encoding="utf-8").splitlines()[:5]
    assert any("(README.en.md)" in line for line in ko)
    assert any("(README.md)" in line for line in en)


def _mcp_command() -> dict:
    import json

    server = json.loads((ROOT / "plugins/fin-checkup/.mcp.json").read_text(encoding="utf-8"))
    return server["mcpServers"]["fin-checkup"]


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_one_click_install_badges_match_the_plugin_command(readme):
    """Cursor·VS Code 원클릭 설치 링크가 플러그인 .mcp.json 과 같은 명령을 넣는다.

    배지 링크는 설정 JSON 을 base64·URL 인코딩으로 품고 있어 눈으로 확인할 수 없다. 설치 명령을
    바꾸면서 배지를 놓치면 버튼을 누른 사람만 옛 명령을 받는다.
    """
    import base64
    import json
    from urllib.parse import parse_qs, unquote, urlparse

    text = readme.read_text(encoding="utf-8")
    expected = _mcp_command()
    cursor = re.search(r"\((https://cursor\.com/en/install-mcp\?[^)\s]+)\)", text)
    vscode = re.search(r"\((https://insiders\.vscode\.dev/redirect\?url=[^)\s]+)\)", text)
    assert cursor and vscode, "원클릭 설치 배지가 없다"
    cfg = json.loads(base64.b64decode(parse_qs(urlparse(cursor.group(1)).query)["config"][0]))
    assert cfg == expected
    inner = unquote(parse_qs(urlparse(vscode.group(1)).query)["url"][0])
    assert inner.startswith("vscode:mcp/install?")
    vs = json.loads(inner.removeprefix("vscode:mcp/install?"))
    assert vs.pop("name") == "fin-checkup"
    assert vs == expected
    flag, spec, script = expected["args"]
    assert f'uvx {flag} "{spec}" {script}' in text


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_readme_stays_concise_links_guide_and_unwraps_demo(readme):
    text = readme.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert len(lines) <= 150
    assert sum(1 for line in lines if line.startswith("## ")) <= 10
    guide = "docs/guide.en.md" if readme.name == "README.en.md" else "docs/guide.md"
    assert f"({guide})" in text
    assert "demo.gif)" not in text
    demo_tag = re.search(r'<img\b[^>]*src="docs/images/demo\.gif"[^>]*>', text)
    assert demo_tag is not None
    assert 'width="' in demo_tag.group(0) and 'alt="' in demo_tag.group(0)


def test_guide_docs_have_no_banned_phrases():
    for name in ("guide.md", "guide.en.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        assert find_outside_allowed(text) == []


# ── 첫 화면 (V1·V2·V3, 2026-12-20) ──────────────────────────────────────────────
# README 는 개발자가 내리는 곳이다. 첫 화면에 "키 없이"·"MCP" 가 없으면 차별점이 32번째 줄에서야 보이고,
# 터미널 명령이 클론을 전제하면 복사한 사람만 실패한다. 손으로 적은 회사 수는 사업연도가 바뀌는 날 틀린다.


def _pitch(text: str) -> str:
    m = re.search(r"^# fin-checkup\s*$.*?^\*\*(.+?)\*\*\s*$", text, re.M | re.S)
    assert m, "제목 아래 굵은 한 줄 소개가 없다"
    return m.group(1)


def _section(text: str, index: int) -> str:
    """`## ` 로 나눈 index 번째 구획 (0 = 첫 `## ` 앞)."""
    return re.split(r"^## ", text, flags=re.M)[index]


def test_first_screen_names_mcp_and_the_dart_key():
    ko = "\n".join((ROOT / "README.md").read_text(encoding="utf-8").splitlines()[:15])
    assert "MCP" in ko and "DART 키" in ko
    assert "DART 키" in _pitch(ko) and "MCP" in _pitch(ko)
    en = "\n".join((ROOT / "README.en.md").read_text(encoding="utf-8").splitlines()[:15])
    assert "MCP" in en and "DART" in en and "API key" in en
    assert "Korean" in _pitch(en)  # 영어 독자에게 어느 나라 회사인지 첫 줄에서


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_quick_start_terminal_path_works_without_a_clone(readme):
    quick = _section(readme.read_text(encoding="utf-8"), 1)
    blocks = "\n".join(re.findall(r"```bash\n(.*?)```", quick, re.S))
    uvx = 'uvx --from "fin-checkup @ git+https://github.com/younghwan91/fin-checkup" fin-checkup checkup '
    assert uvx in blocks
    assert "git clone https://github.com/younghwan91/fin-checkup" in blocks
    assert re.search(r"^uv sync$", blocks, re.M)  # 첫 실행에 웹·API·테스트 의존성(--all-extras)은 필요 없다
    assert "--all-extras" not in quick
    table_rows = [line for line in quick.splitlines() if line.startswith("|")]
    # 복사 버튼은 코드블록에만 생긴다 — 표 칸 안의 명령은 휴대폰에서 넘치고 복사하기 어렵다.
    assert not any("uv sync" in row or "fin-checkup checkup" in row for row in table_rows)


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_quick_start_says_who_starts_where(readme):
    quick = _section(readme.read_text(encoding="utf-8"), 1)
    first_cells = [row.split("|")[1].strip() for row in quick.splitlines() if row.startswith("| ")]
    ko = readme.name == "README.md"
    wanted = ("브라우저", "AI 에이전트", "터미널") if ko else ("Browser", "AI agent", "Terminal")
    assert all(w in first_cells for w in wanted)


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_no_hand_written_company_count(readme):
    text = readme.read_text(encoding="utf-8")
    guide = ROOT / "docs" / ("guide.en.md" if readme.name == "README.en.md" else "guide.md")
    for doc in (text, guide.read_text(encoding="utf-8")):
        assert re.findall(r"\d{1,2},\d{3}\s*(?:곳|개사|companies)", doc) == []
    assert "build.json&query=%24.counts.companies" in text  # 수는 라이브 build.json 을 읽는 배지로
    assert "img.shields.io/github/stars" not in text  # 스타 수 배지는 달지 않는다


def _badge_images(text: str) -> list[str]:
    head = "\n".join(text.splitlines()[:20])
    urls = re.findall(r"\[!\[[^\]]*\]\(([^)\s]+)\)\]", head)
    return sorted(re.sub(r"[&?](?:label|suffix)=[^&]*", "", u) for u in urls)


def test_korean_and_english_readmes_carry_the_same_badges():
    ko, en = ((ROOT / n).read_text(encoding="utf-8") for n in ("README.md", "README.en.md"))
    assert _badge_images(ko) and _badge_images(ko) == _badge_images(en)


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_star_request_appears_once_after_the_quick_start_commands(readme):
    text = readme.read_text(encoding="utf-8")
    assert text.count("⭐") == 1
    assert "⭐" in _section(text, 1) and "⭐" not in _section(text, 0)  # 히어로에는 두지 않는다
    star_line = next(line for line in text.splitlines() if "⭐" in line)
    assert "/issues/new/choose" in star_line  # 틀린 숫자는 스타보다 이슈


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_agent_answer_is_unfolded_with_its_pick_rule_and_a_refusal(readme):
    text = readme.read_text(encoding="utf-8")
    assert "<details>" not in text
    assert "(src/fin_checkup/site/examples.py)" in text  # 색으로 고른 회사로 읽히지 않게 규칙을 밝힌다
    refusal = "그런 판단은 드리지 않습니다" if readme.name == "README.md" else "I don't make that call"
    assert refusal in text


THRESHOLD_DOCS = READMES + [ROOT / "docs" / "guide.md", ROOT / "docs" / "guide.en.md"]


@pytest.mark.parametrize("doc", THRESHOLD_DOCS, ids=lambda p: p.name)
def test_threshold_calibration_claim_is_limited_to_profitability(doc):
    """시장 분포에 맞춘 경계는 수익성 4개 지표뿐이다(`metrics/engine.py` 주석). 안정성은 절대 기준."""
    claim = re.compile(r"(맞췄|맞춘|calibrat|fitted).*(분위|분포|시장|quantile|distribution|market)|"
                       r"(분위|분포|quantile|distribution).*(맞췄|맞춘|calibrat|fitted)", re.I)
    for line in doc.read_text(encoding="utf-8").splitlines():
        if claim.search(line):
            assert "수익성" in line or "profitability" in line, line


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_hand_written_examples_share_one_fiscal_year():
    """README·예제·배지 문서에 손으로 적은 예시 연도가 한 해인지 — 하나만 고치면 나머지가 묵는다."""
    patterns = {
        "README.md": r"(\d{4}) 사업연도 사업보고서",
        "README.en.md": r"FY(\d{4}) annual report",
        "examples/README.md": r"^(\d{4}) 사업연도 · 사업보고서",
        "docs/embed.md": r"삼성전자 (\d{4}) 재무 신호등",
        "docs/embed.en.md": r"삼성전자 (\d{4}) 재무 신호등",
    }
    found = {rel: re.findall(pat, _read(rel), re.M) for rel, pat in patterns.items()}
    assert all(found.values()), found
    assert len({y for ys in found.values() for y in ys}) == 1, found


@pytest.mark.parametrize("readme", READMES, ids=lambda p: p.name)
def test_demo_offers_the_dark_recording(readme):
    """다크 모드 독자에게 밝은 GIF 만 보이지 않게 — `demo-dark.gif` 를 `<picture>` 의 dark source 로."""
    text = readme.read_text(encoding="utf-8")
    picture = re.search(r"<picture>(?:(?!</picture>).)*demo\.gif(?:(?!</picture>).)*</picture>", text, re.S)
    assert picture, "demo.gif 가 <picture> 안에 없다"
    dark = '<source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-dark.gif">'
    assert dark in picture.group(0)
