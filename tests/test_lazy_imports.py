"""키 없는 MCP 경로는 쓰지 않는 무거운 의존성을 싣지 않는다.

`uvx` 로 처음 띄운 사람의 첫 `diagnose_company` 가 `site.disclosures` → `disclosures` → `alerts.worker` →
`storage.db` 를 타고 duckdb(내려받는 42.7MB 중 25MB)를 실었다. 키 없는 경로는 공개 사이트 JSON 만 읽으므로
DuckDB 캐시·Pillow·Jinja2 가 필요 없다. 새 import 가 이 사슬을 다시 잇지 않게, 깨끗한 서브프로세스에서
키 없는 도구를 전부 불러 본 뒤 `sys.modules` 를 본다(같은 프로세스의 pytest 는 이미 다 실어 놓았다).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "mcp"
HEAVY = ("duckdb", "PIL", "jinja2")

CHILD = textwrap.dedent(
    """
    import asyncio, json, sys
    from pathlib import Path

    import httpx
    import respx

    fixtures = Path(sys.argv[1])
    base = "https://fin.example.test/fin-checkup/"
    routes = {
        "search-index.json": "search-index.json",
        "build.json": "build.json",
        "data/disclosures.json": "disclosures.json",
        "api/c/005930.json": "api_c_005930.json",
        "api/c/105560.json": "api_c_105560.json",
    }

    async def main():
        from fin_checkup.mcp import core
        from fin_checkup.mcp.client import SiteSource
        from fin_checkup.mcp.server import build_server

        with respx.mock(base_url=base, assert_all_called=False) as router:
            for path, name in routes.items():
                data = json.loads((fixtures / name).read_text(encoding="utf-8"))
                router.get(path).mock(return_value=httpx.Response(200, json=data))
            router.get(url__regex=r".*").mock(return_value=httpx.Response(404))
            src = SiteSource(base, cache_dir=None)
            build_server(src)
            try:
                out = await core.diagnose_company(src, "005930")
                assert out["status"] == "ok", out
                await core.search_companies(src, "삼성")
                await core.compare_companies(src, ["005930", "105560"])
                await core.recent_risk_disclosures(src)
                await core.data_status(src)
                core.explain_metric(src, "부채비율")
            finally:
                await src.aclose()

    asyncio.run(main())
    print(json.dumps(sorted(m for m in sys.argv[2:] if m in sys.modules)))
    """
)


def test_keyless_mcp_tools_do_not_load_duckdb_pillow_or_jinja2(tmp_path):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("FIN_CHECKUP_", "DART_", "TELEGRAM_"))
    }
    env["FIN_CHECKUP_CONFIG_DIR"] = str(tmp_path / "config")
    env["FIN_CHECKUP_MCP_CACHE_DIR"] = "off"
    out = subprocess.run(
        [sys.executable, "-c", CHILD, str(FIXTURES), *HEAVY],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,  # 현재 디렉터리의 .env 를 읽지 않게
        env=env,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    loaded = json.loads(out.stdout.strip().splitlines()[-1])
    assert loaded == [], f"키 없는 MCP 경로가 {loaded} 를 실었다 — 지연 import 로 옮긴다"
