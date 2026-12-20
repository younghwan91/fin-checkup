"""처음 실행하는 사람이 첫 명령에서 막히지 않는다 — 콘솔 인코딩·설정 명령 안내·터미널에서 띄운 MCP 서버.

- Windows 한글 콘솔(cp949)로 출력이 넘어가면 '—'·'🟢' 같은 글자에서 `UnicodeEncodeError` 로 죽었다.
- 오류 안내가 `fin-checkup setup` 을 권했는데 `uvx` 로 실행한 사람의 PATH 에는 그 명령이 없다.
- `fin-checkup-mcp` 를 터미널에서 직접 띄우면 아무 말 없이 입력을 기다렸다.
"""

from __future__ import annotations

import ast
import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fin_checkup import onboarding
from fin_checkup.console import use_utf8_output

SRC = Path(__file__).resolve().parents[1] / "src" / "fin_checkup"


# ── cp949 콘솔 ────────────────────────────────────────────────────


def _run_cp949(*args: str, tmp_path: Path) -> subprocess.CompletedProcess[bytes]:
    env = {
        **os.environ,
        "PYTHONIOENCODING": "cp949",
        "FIN_CHECKUP_CONFIG_DIR": str(tmp_path),
        "FIN_CHECKUP_MCP_CACHE_DIR": "off",
    }
    return subprocess.run(
        [sys.executable, *args], capture_output=True, env=env, cwd=tmp_path, timeout=120, check=False
    )


@pytest.mark.parametrize(
    "args",
    [("-m", "fin_checkup.cli", "setup", "--help"), ("-m", "fin_checkup.mcp.server", "--help")],
    ids=["cli", "mcp"],
)
def test_entry_points_do_not_crash_on_a_cp949_console(args, tmp_path):
    """도움말에 cp949 에 없는 '—' 가 있다. 전에는 첫 명령이 트레이스백으로 끝났다."""
    done = _run_cp949(*args, tmp_path=tmp_path)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert "—" in done.stdout.decode("utf-8")
    assert b"UnicodeEncodeError" not in done.stderr


def test_use_utf8_output_switches_non_utf8_streams_and_keeps_going_on_odd_ones():
    cp949_out = io.TextIOWrapper(io.BytesIO(), encoding="cp949")
    cp949_err = io.TextIOWrapper(io.BytesIO(), encoding="cp949")
    plain = io.StringIO()  # reconfigure 가 없는 대체 스트림(테스트 캡처 등)은 그대로 둔다
    use_utf8_output(cp949_out, cp949_err, plain, None)
    for stream in (cp949_out, cp949_err):
        stream.write("🟢 — 정상\udcff")  # 인코딩할 수 없는 서로게이트도 죽지 않고 바꿔 쓴다
        stream.flush()
        assert stream.buffer.getvalue().decode("utf-8").startswith("🟢 — 정상")
    plain.write("—")


def test_use_utf8_output_leaves_utf8_streams_alone():
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    use_utf8_output(stream)
    assert stream.errors == "strict"


# ── 설정 명령 안내 ────────────────────────────────────────────────


def test_setup_command_falls_back_to_uvx_when_the_command_is_not_on_path(monkeypatch):
    monkeypatch.setattr(onboarding.shutil, "which", lambda name: None)
    assert onboarding.setup_command() == onboarding.SETUP_ANYWHERE
    assert onboarding.setup_command("--check") == f"{onboarding.SETUP_ANYWHERE} --check"
    monkeypatch.setattr(onboarding.shutil, "which", lambda name: f"/usr/local/bin/{name}")
    assert onboarding.setup_command("--check") == "fin-checkup setup --check"


def test_keyless_hint_names_a_command_that_runs_without_the_cli_on_path(monkeypatch):
    from fin_checkup import cli

    monkeypatch.setattr(onboarding.shutil, "which", lambda name: None)
    assert onboarding.SETUP_ANYWHERE in cli.keyless_hint()


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def _functions_by_node(tree: ast.AST) -> dict[int, str]:
    owner: dict[int, str] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            for node in ast.walk(fn):
                owner[id(node)] = fn.name
    return owner


def test_no_message_tells_people_to_run_a_bare_fin_checkup_setup():
    """화면·도구 결과에 나가는 문자열은 PATH 와 상관없이 되는 명령(`uvx --from …`)을 쓴다.

    PATH 를 보고 고르는 곳은 `onboarding.setup_command` 하나뿐이다. 독스트링·주석은 사람이 읽는 설명이라 뺀다.
    """
    allowed = {("onboarding.py", "setup_command")}
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = _docstring_nodes(tree)
        owner = _functions_by_node(tree)
        in_fstring = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                text = "".join(v.value for v in node.values if isinstance(v, ast.Constant))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) in docs or id(node) in in_fstring:
                    continue
                text = node.value
            else:
                continue
            if "fin-checkup setup" in text and "uvx" not in text:
                if (path.name, owner.get(id(node))) not in allowed:
                    offenders.append(f"{path.relative_to(SRC)}:{node.lineno}: {text[:60]!r}")
    assert offenders == []


# ── fin-checkup-mcp 를 터미널에서 ─────────────────────────────────


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


class _FakeServer:
    ran: list[str] = []

    def run(self, transport: str = "stdio", **_: object) -> None:
        self.ran.append(transport)


@pytest.fixture
def fake_server(monkeypatch):
    from fin_checkup.mcp import server

    _FakeServer.ran = []
    monkeypatch.setattr(server, "build_server", lambda source: _FakeServer())
    monkeypatch.setattr(server, "source_from_env", lambda: None)
    return server


def test_mcp_server_started_from_a_terminal_says_what_it_is_on_stderr(fake_server, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", _Tty())
    fake_server.main([])
    captured = capsys.readouterr()
    assert captured.out == ""  # stdout 은 통신선 — 안내도 stderr 로만
    lines = [ln for ln in captured.err.splitlines() if ln.strip()]
    assert len(lines) == 1 and "MCP 클라이언트가 실행하는 서버입니다" in lines[0]
    assert _FakeServer.ran == ["stdio"]  # 안내만 하고 서버는 그대로 뜬다


def test_mcp_server_started_by_a_client_stays_quiet(fake_server, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    fake_server.main([])
    assert capsys.readouterr().err == ""
