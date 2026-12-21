"""`/agents/` 를 개발자 착지 페이지로 — 설치 줄·복사 버튼·본문 레포 링크, 그리고 써 본 사람이 레포로
돌아오는 길.

2026-12-14 실측: `/agents/` 에 설치 줄 0개, 복사 버튼 0/5, 본문 레포 링크 0개, 첫 문단이 "설치는 필요 없어요".
`.mcpb` 를 86번 받았는데 에이전트가 읽는 파일(llms.txt·build.json·정적 JSON·마크다운·MCP 안내) 어디에도
레포 주소가 없었다. 여기서는 그 길이 다시 끊기지 않게 본다 — 단 도구 결과·API 응답에 스타 이야기는
없다(링크만).
"""

from __future__ import annotations

import html as htmllib
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from hub_seed import seed_site_cache

import fin_checkup.site as site_pkg
from fin_checkup.mcp import core
from fin_checkup.mcp.client import Fetched
from fin_checkup.mcp.guide import GEMINI_EXTENSION_INSTALL
from fin_checkup.mcp.server import INSTRUCTIONS
from fin_checkup.onboarding import MCP_COMMAND, REPO_URL
from fin_checkup.site.build import build_site
from fin_checkup.site.pages.agents import PLUGIN_INSTALL
from fin_checkup.storage import Cache

BASE = "https://example.github.io/fin-checkup/"
ROOT = Path(__file__).parents[1]
COPY_JS = Path(site_pkg.__file__).parent / "static" / "copy.js"
#: 도구 결과·API 응답에 넣지 않는 말 (스타 요청은 사람이 읽는 페이지에서만).
STAR = re.compile(r"⭐|★|스타|\bstars?\b", re.IGNORECASE)


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    import asyncio

    tmp = tmp_path_factory.mktemp("agents")
    with Cache(tmp / "s.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp / "out"
        asyncio.run(build_site(cache, target, 2024, base_url=BASE, built_on=date(2026, 11, 21), images=False))
    return target


def page(out) -> str:
    return (out / "agents" / "index.html").read_text(encoding="utf-8")


def main_of(text: str) -> str:
    return text.split('<main id="main"', 1)[1].split("</main>", 1)[0]


def plain(fragment: str) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", "", fragment))


# ── /agents/ ────────────────────────────────────────────────────────


def test_title_and_heading_name_the_api_and_mcp_server(out):
    text = page(out)
    title = re.search(r"<title>(.*?)</title>", text).group(1)
    assert "DART 재무비율 JSON API·MCP 서버" in htmllib.unescape(title)
    h1 = re.search(r"<h1>(.*?)</h1>", text, re.S).group(1)
    assert plain(h1) == "DART 재무비율 JSON API·MCP 서버"


def test_lead_says_site_without_install_agents_in_one_line(out):
    lead = re.search(r'<p class="fc-lead">(.*?)</p>', page(out), re.S).group(1)
    assert plain(lead).startswith("사이트는 설치 없이, 에이전트는 한 줄로")
    assert "설치는 필요 없어요" not in plain(lead)


def test_install_lines_are_on_the_page(out):
    text = plain(main_of(page(out)))
    for line in (*PLUGIN_INSTALL, MCP_COMMAND, GEMINI_EXTENSION_INSTALL):
        assert line in text, line
    assert "fin-checkup.mcpb" in text


def test_plugin_install_lines_match_the_marketplace():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    plugin = market["plugins"][0]["name"]
    assert PLUGIN_INSTALL == (
        "claude plugin marketplace add younghwan91/fin-checkup",
        f"claude plugin install {plugin}@{market['name']}",
    )


def test_every_code_box_has_a_copy_button(out):
    """휴대폰에선 긴 명령이 낱말 중간에서 줄바꿈된다 — 길게 눌러 범위를 잡게 두지 않는다."""
    body = main_of(page(out))
    pres = re.findall(r"<pre\b", body)
    buttons = re.findall(r'</pre>\s*<button type="button" class="fc-button fc-copy-button" hidden>', body)
    assert len(pres) >= 6 and len(buttons) == len(pres)
    assert body.count('class="fc-copy-status" role="status"') == len(pres)
    assert '<script src="../assets/copy.js" defer></script>' in page(out)


def test_body_links_the_repo_front_page(out):
    body = main_of(page(out))
    assert f'href="{REPO_URL}"' in body


def test_closing_line_points_to_github(out):
    text = plain(main_of(page(out)))
    # CS2 의 앞 두 문장. ⭐ 구절은 꼬리글(_star_ask.html) 한 곳만 — 한 페이지에 한 번(test_site_meta).
    assert "에이전트에 붙여 써 보셨나요? 소스와 설치 방법은 GitHub 에 있습니다." in text
    assert text.count("⭐") == 0, "본문에는 ⭐ 를 다시 쓰지 않는다"


def test_copy_script_sends_nothing():
    js = COPY_JS.read_text(encoding="utf-8")
    for banned in ("fetch(", "XMLHttpRequest", "sendBeacon", "localStorage", "document.cookie"):
        assert banned not in js, banned


def test_copy_script_drops_trailing_whitespace():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node 가 없다")
    script = (
        f"const s = require({json.dumps(str(COPY_JS))});"
        "process.stdout.write(JSON.stringify(s.clean('uvx a\\n  \\n')));"
    )
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert json.loads(done.stdout) == "uvx a"


# ── 에이전트가 읽는 파일 · MCP 에 출처로서의 레포 주소 ───────────────


def test_llms_txt_names_the_repo_and_how_to_install(out):
    for name in ("llms.txt", "llms-full.txt"):
        head = (out / name).read_text(encoding="utf-8").split("## ", 1)[0]
        assert REPO_URL in head, name
        assert MCP_COMMAND in head and PLUGIN_INSTALL[1] in head, name


def test_static_json_and_markdown_carry_the_repo(out):
    for rel in ("build.json", "api/index.json", "api/c/005930.json"):
        doc = json.loads((out / rel).read_text(encoding="utf-8"))
        assert doc["source_code"] == REPO_URL, rel
    md = (out / "c" / "005930" / "index.md").read_text(encoding="utf-8")
    assert f"계산 코드(MIT): {REPO_URL}" in md.split("## 출처·면책", 1)[1]


def test_mcp_instructions_carry_the_repo_but_no_star_talk():
    assert REPO_URL in INSTRUCTIONS
    assert not STAR.search(INSTRUCTIONS)


async def test_data_status_names_the_source_code():
    class _Source:
        mode = "site"
        base_url = BASE

        async def build_info(self):
            return Fetched({"built_on": "2026-11-21", "fiscal_year": 2024}, fetched_at=0.0)

    status = await core.data_status(_Source())
    assert status["source_code"] == REPO_URL
    assert not STAR.search(json.dumps(status, ensure_ascii=False))


def test_agent_facing_files_never_ask_for_stars(out):
    agent_files = ("llms.txt", "llms-full.txt", "build.json", "api/index.json", "api/c/005930.json")
    for rel in (*agent_files, "c/005930/index.md"):
        assert not STAR.search((out / rel).read_text(encoding="utf-8")), rel
