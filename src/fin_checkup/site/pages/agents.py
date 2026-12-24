"""`/agents/` — 사람이 읽는 '에이전트에서 쓰기': 설치 한 줄(플러그인·MCP·Gemini, 복사 버튼) · 붙여 넣는
프롬프트 · curl 예 · 에이전트용 파일 · MCP·플러그인 문서. 개발자가 가장 많이 들르는 사이트 페이지라 본문에
레포 첫 화면 링크를 둔다(`tests/test_site_agents_install.py`). 정적 JSON 을 안내하는 페이지라 JSON-LD 에
그 데이터의 `Dataset` 을 싣는다 (`structured.dataset`).

에이전트 쪽 안내 본문은 `/llms.txt`(pages/llms.py)·`/openapi.json`(pages/openapi.py) 이고, 여기는 그 길을
사람에게 알려 준다. 프롬프트는 복사해 다른 서비스에 붙이는 글이라 절대주소를 쓴다
(`--base-url` 이 상대면 공개 주소). 프롬프트마다 계산식·경계값·면책을 함께 달라고 적는다 —
금지 표현은 테스트와 가드가 본다.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from fin_checkup.mcp.guide import GEMINI_EXTENSION_INSTALL
from fin_checkup.metrics.engine import METRIC_DEFS
from fin_checkup.onboarding import MCP_COMMAND
from fin_checkup.site import structured
from fin_checkup.site.buildinfo import data_years
from fin_checkup.site.context import Site
from fin_checkup.site.pages.llms import API_DOC, LLMS, LLMS_FULL, PLUGIN_INSTALL, REPO, example_entries
from fin_checkup.site.pages.openapi import PATH as OPENAPI
from fin_checkup.site.registry import Output, page

#: `--base-url` 이 절대주소가 아닐 때 프롬프트에 쓰는 공개 주소.
PUBLIC_URL = "https://younghwan91.github.io/fin-checkup/"
MCP_DOC = f"{REPO}/blob/main/docs/agents.md"
SKILL_DOC = f"{REPO}/blob/main/docs/agents-skill.md"
#: Claude Desktop 원클릭 설치 파일 (최신 릴리스).
MCPB_URL = f"{REPO}/releases/latest/download/fin-checkup.mcpb"

__all__ = ["PLUGIN_INSTALL", "agents_page", "prompts"]

_SHOW = (
    "지표마다 값·신호·계산식·경계값을 함께 보여 주고, '데이터 없음' 은 0 이 아니라 값을 낼 수 없는 것으로,"
    " '해당 없음' 은 판정하지 않는 지표로 note 의 이유와 함께 적고"
)
_END = "끝에 면책 문구와 회사 페이지 링크를 붙여 줘."


@dataclass(frozen=True)
class Prompt:
    """서비스 하나에 붙여 넣는 프롬프트.

    Attributes:
        service: 서비스 이름(ChatGPT·Claude …).
        how: 붙여 넣는 법 한 줄.
        text: 붙여 넣을 프롬프트 본문.
    """

    service: str
    how: str
    text: str


def prompts(base: str, first: str, second: str) -> list[Prompt]:
    """서비스별 프롬프트 목록을 만든다.

    Args:
        base: `llms.txt` 앞에 붙일 사이트 절대주소(끝에 `/`).
        first: 진단 예시로 넣을 첫 회사 이름.
        second: 비교 예시로 넣을 두 번째 회사 이름.

    Returns:
        ChatGPT·Claude·Perplexity·비교 순서의 프롬프트.
    """
    llms = base + LLMS
    return [
        Prompt(
            "ChatGPT",
            "검색(웹 브라우징)을 켠 채로 붙여 넣으세요.",
            f"{llms} 를 읽고 그 안내대로 {first} 재무를 진단해 줘. {_SHOW}, {_END}",
        ),
        Prompt(
            "Claude",
            "웹 검색·가져오기가 켜진 대화에 붙여 넣으세요. Claude Code 라면 아래 플러그인이 더 편합니다.",
            f"fin-checkup({llms}) 안내를 따라 {first} 재무를 봐 줘. {_SHOW}, {_END}",
        ),
        Prompt(
            "Perplexity",
            "주소를 그대로 넣으면 그 파일을 읽습니다.",
            f"{llms} 와 그 안의 회사 JSON 으로 {first} 재무 측정 결과를 정리해 줘. {_SHOW}, {_END}",
        ),
        Prompt(
            "비교 (어느 서비스든)",
            "두 회사 이상을 나란히 볼 때.",
            f"{llms} 안내대로 {first}와 {second}를 지표별로 나란히 보여 줘. 순위나 우열은 매기지 말고"
            f" {_SHOW}, {_END}",
        ),
    ]


@page("agents")
def agents_page(site: Site) -> Iterator[Output]:
    """`/agents/` 페이지를 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `agents/index.html` 하나.
    """
    base = site.base_url if site.has_absolute_base else PUBLIC_URL
    examples = example_entries(site)
    code = examples[0].stock_code if examples else "005930"
    names = [e.name for e in examples] + ["삼성전자", "SK하이닉스"]
    dataset = structured.dataset(
        page_url=site.absolute_url("agents/"),
        site_url=site.absolute_url(),
        repo_url=REPO,
        years=data_years(site.companies),
        built_on=site.data_date.isoformat(),
        company_count=len(site.current_companies),
        sample_code=code if examples else None,
        variables=[spec.label for spec in METRIC_DEFS],
    )
    yield site.render(
        "agents/index.html",
        "agents/index.html",
        prompts=prompts(base, names[0], names[1] if len(examples) > 1 else names[-1]),
        public_base=base,
        code=code,
        has_example=bool(examples),
        llms=LLMS,
        llms_full=LLMS_FULL,
        openapi=OPENAPI,
        mcp_doc=MCP_DOC,
        skill_doc=SKILL_DOC,
        api_doc=API_DOC,
        repo=REPO,
        plugin_install="\n".join(PLUGIN_INSTALL),
        mcp_command=MCP_COMMAND,
        gemini_install=GEMINI_EXTENSION_INSTALL,
        mcpb_url=MCPB_URL,
        # 절대주소 빌드에서만 JSON-LD 가 나온다(site.json_ld) — 상대 빌드에선 쓰이지 않는다.
        jsonld={"mainEntity": dataset},
    )
