"""설치된 MCP 서버를 클라이언트처럼 띄워 본다 — 잠금 없는 설치 스모크(CI)와 설치 카나리(canary.yml).

    python scripts/mcp_smoke.py --config plugins/fin-checkup/.mcp.json [--diagnose 005930]
    python scripts/mcp_smoke.py [--diagnose 005930] -- /tmp/fresh/bin/fin-checkup-mcp

첫 실행이면 클라이언트가 서버를 띄우는 그 자리에서 설치된다 — 사용자의 MCP 클라이언트와 같다(시간 제한 없음).
`--config` 는 문서·플러그인이 사용자에게 주는 설정 그대로(`mcpServers.fin-checkup` 의 command·args)를 쓴다.
`--` 뒤에 명령을 주면 그 명령을 띄운다. 도구 목록이 `mcpb/manifest.json` 에 적힌 도구와 같아야 하고,
`--diagnose` 를 주면 공개 사이트를 읽어 `diagnose_company` 의 status 가 ok 인지까지 본다.

이 패키지를 import 하지 않는다 — 클라이언트 쪽에는 `mcp` 만 있으면 된다
(`uv run --no-project --with "mcp>=2.3.0,<3" python scripts/mcp_smoke.py …`).
서버에는 키 없는 사용자와 같은 환경을 준다: DART 키·`FIN_CHECKUP_*`·바깥 가상환경 변수를 뺀다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "mcpb" / "manifest.json"
SERVER = "fin-checkup"


def declared_tools() -> list[str]:
    return sorted(t["name"] for t in json.loads(MANIFEST.read_text(encoding="utf-8"))["tools"])


def command_from_config(path: Path) -> list[str]:
    server = json.loads(path.read_text(encoding="utf-8"))["mcpServers"][SERVER]
    return [server["command"], *server.get("args", [])]


def keyless_env(config_dir: str) -> dict[str, str]:
    drop = ("UV_", "VIRTUAL_ENV", "FIN_CHECKUP_", "DART_", "TELEGRAM_")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    env["FIN_CHECKUP_CONFIG_DIR"] = config_dir
    env["FIN_CHECKUP_MCP_CACHE_DIR"] = "off"
    return env


async def smoke(command: list[str], diagnose: str | None) -> dict[str, Any]:
    from mcp import Client, StdioServerParameters

    with tempfile.TemporaryDirectory() as tmp:
        env = keyless_env(str(Path(tmp) / "config"))
        exe = shutil.which(command[0]) or command[0]  # Windows 의 uvx.exe 도 찾게
        params = StdioServerParameters(command=exe, args=command[1:], env=env, cwd=tmp)
        async with Client(params) as client:
            names = sorted(t.name for t in (await client.list_tools()).tools)
            want = declared_tools()
            if names != want:
                raise SystemExit(f"도구 목록이 다르다: 서버 {names} / manifest {want}")
            result: dict[str, Any] = {"command": command, "tools": len(names)}
            if diagnose:
                out = await client.call_tool("diagnose_company", {"company": diagnose})
                sc = out.structured_content or {}
                if out.is_error or sc.get("status") != "ok":
                    text = out.content[0].text if out.content else ""
                    raise SystemExit(f"diagnose_company({diagnose!r}) 실패: {sc.get('status')} {text[:500]}")
                result["diagnose"] = {
                    "stock_code": sc["company"]["stock_code"],
                    "fiscal_year": sc.get("fiscal_year"),
                    "metrics": len(sc["metrics"]),
                }
    return result


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, command = argv[:i], argv[i + 1 :]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, help="mcpServers 설정 파일 (plugins/fin-checkup/.mcp.json)")
    parser.add_argument("--diagnose", metavar="COMPANY", help="공개 사이트로 diagnose_company 까지 부른다")
    args = parser.parse_args(argv)
    if bool(args.config) == bool(command):
        parser.error("--config 와 `-- 명령` 중 하나만 준다")
    if args.config:
        command = command_from_config(args.config)
    # Windows 콘솔(cp1252·cp949)에서도 결과의 한글이 죽지 않게.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(asyncio.run(smoke(command, args.diagnose)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
