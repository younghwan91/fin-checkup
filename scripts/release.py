"""코드 릴리스(`v*` 태그) 도우미 — Claude Desktop 확장 번들(.mcpb)과 MCP Registry 항목(server.json).

`.github/workflows/release.yml` 이 태그마다 이 순서로 부른다:

    release.py check-tag v0.1.0          # 태그 = pyproject = manifest = server.json = 플러그인 = Gemini 확장
    release.py stage _mcpb               # 번들에 넣을 파일만 골라 담는다
    npx -y @anthropic-ai/mcpb@<버전> validate _mcpb/manifest.json, pack _mcpb fin-checkup.mcpb
    release.py smoke fin-checkup.mcpb    # 푼 번들을 manifest 의 명령 그대로 띄워 도구 목록 확인
    release.py server-json --sha256 SHA  # 레지스트리에 올릴 server.json 에 해시를 채운다
    release.py notes v0.1.0              # CHANGELOG.md 의 그 버전 절 (릴리스 설명)

릴리스 열차(사람·Claude 세션이 오너 자격으로 돌린다 — Actions 봇이 민 태그는 release.yml 을 띄우지 않는다):

    release.py status --fail-if-older-than 7d  # develop 에 쌓인 것·가장 오래 기다린 '보이는 변경'·제안 버전
    release.py bump 0.3.0                      # 버전 6곳 + server.json 링크 + uv.lock + CHANGELOG 절
    release.py cut 0.3.0 --dry-run             # release PR → 태그 → 사이트 → main 을 develop 으로

`.github/workflows/release-due.yml` 이 매일 `status --fail-if-older-than 7d` 를 돌린다.

(`release.py` 는 `uv run python scripts/release.py`.)
로컬에서 실제 사이트로 확인하려면 `smoke fin-checkup.mcpb --diagnose 삼성전자`.

번들에는 허용목록 파일만 들어간다(`.env`·`data/`·캐시가 섞이지 않게) — DART 인증키는 번들이 아니라
Claude Desktop 의 확장 설정(user_config, 민감 값으로 저장)에서 환경변수 DART_API_KEY 로 넘어온다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "mcpb" / "manifest.json"
SERVER_JSON = ROOT / "server.json"
PLUGIN_JSON = ROOT / "plugins" / "fin-checkup" / ".claude-plugin" / "plugin.json"
#: Gemini CLI 확장 — 갤러리·`gemini extensions` 가 보여 주는 버전이라 릴리스 태그와 같아야 한다.
GEMINI_EXTENSION = ROOT / "gemini-extension.json"
CHANGELOG = ROOT / "CHANGELOG.md"
BUNDLE_NAME = "fin-checkup.mcpb"
REPO_URL = "https://github.com/younghwan91/fin-checkup"
#: 저장소의 server.json 에는 해시 자리만 둔다 — 실제 값은 릴리스 워크플로가 만든 번들에서 계산해 채운다.
SHA_PLACEHOLDER = "0" * 64

#: 번들 안 경로 → 저장소 경로. 디렉터리는 통째로(캐시 파일 빼고).
BUNDLE_FILES: dict[str, Path] = {
    "manifest.json": MANIFEST,
    "server/main.py": ROOT / "mcpb" / "server" / "main.py",
    "icon.png": ROOT / "docs" / "brand" / "logo-mark-512.png",
    "icon-dark.png": ROOT / "docs" / "brand" / "logo-mark-dark-512.png",
    # uv 가 의존성을 잠근 그대로 깐다(--frozen). hatchling 은 readme 파일이 있어야 빌드된다.
    "pyproject.toml": ROOT / "pyproject.toml",
    "uv.lock": ROOT / "uv.lock",
    "README.md": ROOT / "README.md",
    # pyproject 의 readme(PyPI 긴 설명, scripts/pypi_readme.py 가 만든다) — 없으면 번들 빌드가 멈춘다.
    "README.pypi.md": ROOT / "README.pypi.md",
    "LICENSE": ROOT / "LICENSE",
    "src/fin_checkup": ROOT / "src" / "fin_checkup",
}
_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".env", ".env.*", "*.duckdb", "*.duckdb.wal")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


#: 버전을 적는 파일 — 저장소 뿌리에서의 경로. `bump` 가 함께 바꾸고 `check-tag` 가 함께 본다.
VERSION_FILES = {
    "pyproject.toml": "pyproject.toml",
    "fin_checkup.__version__": "src/fin_checkup/__init__.py",
    "mcpb/manifest.json": "mcpb/manifest.json",
    "server.json": "server.json",
    "plugins/fin-checkup/.claude-plugin/plugin.json": "plugins/fin-checkup/.claude-plugin/plugin.json",
    "gemini-extension.json": "gemini-extension.json",
}
_INIT_VERSION = re.compile(r'^__version__ = "([^"]+)"', re.M)


def project_version(root: Path = ROOT) -> str:
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def versions(root: Path = ROOT) -> dict[str, str]:
    """버전을 적는 곳 전부. 하나라도 다르면 릴리스하지 않는다."""
    init = _INIT_VERSION.search((root / VERSION_FILES["fin_checkup.__version__"]).read_text(encoding="utf-8"))
    server = _json(root / "server.json")
    found = {
        "pyproject.toml": project_version(root),
        "fin_checkup.__version__": init.group(1) if init else "",
        "mcpb/manifest.json": _json(root / VERSION_FILES["mcpb/manifest.json"])["version"],
        "server.json": server["version"],
        "plugins/fin-checkup/.claude-plugin/plugin.json": _json(
            root / VERSION_FILES["plugins/fin-checkup/.claude-plugin/plugin.json"]
        )["version"],
        "gemini-extension.json": _json(root / VERSION_FILES["gemini-extension.json"])["version"],
    }
    for i, pkg in enumerate(server["packages"]):
        found[f"server.json packages[{i}].version"] = pkg.get("version", "")
        m = re.search(r"/releases/download/v([^/]+)/", pkg["identifier"])
        found[f"server.json packages[{i}].identifier"] = m.group(1) if m else pkg["identifier"]
    return found


def check_tag(tag: str | None, root: Path = ROOT) -> list[str]:
    """문제 목록(없으면 빈 목록). tag 가 None 이면 버전끼리만 맞춰 본다."""
    found = versions(root)
    want = project_version(root)
    problems = [f"{where}: {v} (pyproject {want})" for where, v in found.items() if v != want]
    if tag is not None and tag != f"v{want}":
        problems.append(f"태그 {tag} 가 pyproject 버전 v{want} 와 다르다")
    return problems


def stage(dest: Path) -> list[str]:
    """번들 내용을 dest 에 담고 담은 파일 목록(번들 안 경로)을 돌려준다."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for inside, src in BUNDLE_FILES.items():
        target = dest / inside
        target.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, target, ignore=_SKIP)
        else:
            shutil.copy2(src, target)
    return sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())


def server_json_for(sha256: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{64}", sha256) or sha256 == SHA_PLACEHOLDER:
        raise ValueError(f"sha256 이 아니다: {sha256!r}")
    data = _json(SERVER_JSON)
    for pkg in data["packages"]:
        if pkg["registryType"] == "mcpb":
            pkg["fileSha256"] = sha256
    return data


def release_notes(tag: str, changelog: Path | None = None) -> str:
    """CHANGELOG.md 의 `## [0.1.0]`·`## 0.1.0`·`## v0.1.0` 절. 없으면 짧은 기본 문장."""
    version = tag.removeprefix("v")
    changelog = changelog or CHANGELOG
    if changelog.is_file():
        text = changelog.read_text(encoding="utf-8")
        head = re.compile(rf"^## \[?v?{re.escape(version)}\]?(\s|$).*$", re.M)
        m = head.search(text)
        if m:
            rest = text[m.end() :]
            nxt = re.search(r"^## ", rest, re.M)
            body = rest[: nxt.start()] if nxt else rest
            return body.strip() + "\n"
    return (
        f"fin-checkup {tag}. Claude Desktop 확장 `{BUNDLE_NAME}` 을 받아 두 번 눌러 설치한다.\n\n"
        "본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. "
        "투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.\n"
    )


def bundle_command(
    bundle_dir: Path, user_config: dict[str, str] | None = None
) -> tuple[str, list[str], dict[str, str]]:
    """manifest 의 mcp_config 를 호스트처럼 풀어 쓴다 (`${__dirname}`·`${user_config.*}` — 기본값 포함)."""
    manifest = _json(bundle_dir / "manifest.json")
    values = {k: str(v.get("default", "")) for k, v in manifest.get("user_config", {}).items()}
    values.update(user_config or {})

    def sub(s: str) -> str:
        s = s.replace("${__dirname}", str(bundle_dir))
        return re.sub(r"\$\{user_config\.([^}]+)\}", lambda m: values.get(m.group(1), m.group(0)), s)

    cfg = manifest["server"]["mcp_config"]
    return (
        sub(cfg["command"]),
        [sub(a) for a in cfg.get("args", [])],
        {k: sub(v) for k, v in cfg.get("env", {}).items()},
    )


async def _smoke(bundle: Path, diagnose: str | None) -> dict[str, Any]:
    from mcp import Client, StdioServerParameters

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "bundle"
        with zipfile.ZipFile(bundle) as zf:
            zf.extractall(root)
        manifest = _json(root / "manifest.json")
        command, args, env = bundle_command(root)
        # 바깥 `uv run` 의 가상환경·설정이 번들 쪽 uv 로 새지 않게 — 호스트가 띄우는 것처럼 깨끗하게.
        base = {
            k: v for k, v in os.environ.items() if not k.startswith(("UV_", "VIRTUAL_ENV", "FIN_CHECKUP_"))
        }
        base.pop("DART_API_KEY", None)
        params = StdioServerParameters(
            command=command, args=args, env={**base, **env, "FIN_CHECKUP_MCP_CACHE_DIR": "off"}
        )
        async with Client(params) as client:
            names = sorted(t.name for t in (await client.list_tools()).tools)
            result: dict[str, Any] = {"tools": names}
            declared = sorted(t["name"] for t in manifest["tools"])
            if names != declared:
                raise SystemExit(f"manifest tools {declared} != 서버 도구 {names}")
            status = await client.call_tool("setup_status", {})
            result["setup_status"] = (
                {
                    k: status.structured_content.get(k)
                    for k in ("fin_checkup_version", "python", "source_mode", "dart_key", "site")
                }
                if status.structured_content
                else status.content[0].text
            )
            if diagnose:
                out = await client.call_tool("diagnose_company", {"company": diagnose})
                if out.is_error:
                    raise SystemExit(f"diagnose_company 실패: {out.content[0].text}")
                sc = out.structured_content
                result["diagnose"] = {
                    "company": sc["company"],
                    "fiscal_year": sc.get("fiscal_year"),
                    "metrics": len(sc["metrics"]),
                    "source": sc.get("source"),
                }
        return result


# ── 릴리스 열차: status · bump · cut ─────────────────────────────────
#
# 규칙(R7): 사용자에게 보이는 변경이 develop 에 들어오면 7일 안에 내보낸다. v0.2.0 뒤 17일·115커밋이
# 밀려 사이트의 GitHub 링크와 .mcpb 수정 25건이 사용자에게 가지 않았다 — status 가 그 나이를 재고,
# release-due.yml 이 기준을 넘기면 빨갛게 된다(오너에게 메일, 공개 이슈는 만들지 않는다).

#: 사용자가 보는 것 — 사이트·MCP 서버·플러그인·확장·README. 이 경로의 변경이 밀리면 사용자는 옛것을 본다.
VISIBLE_PATHS = (
    "src/fin_checkup/site/",
    "src/fin_checkup/mcp/",
    "plugins/",
    "mcpb/",
    "README*",
    "gemini-extension.json",
)
_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_CONVENTIONAL = re.compile(r"^(?P<kind>[a-z]+)(\([^)]*\))?(?P<bang>!)?:")


def _semver(version: str) -> tuple[int, int, int]:
    m = _SEMVER.fullmatch(version)
    if not m:
        raise ValueError(f"X.Y.Z 꼴이 아니다: {version!r}")
    return int(m[1]), int(m[2]), int(m[3])


def parse_age(text: str) -> float:
    """'7d'·'48h' → 일 수."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([dh])", text)
    if not m:
        raise ValueError(f"기간은 7d·48h 꼴: {text!r}")
    n = float(m[1])
    return n if m[2] == "d" else n / 24


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return out.stdout


@dataclass
class Commit:
    sha: str
    when: float
    subject: str

    @property
    def kind(self) -> str:
        m = _CONVENTIONAL.match(self.subject)
        return m["kind"] if m else "other"

    @property
    def breaking(self) -> bool:
        m = _CONVENTIONAL.match(self.subject)
        return bool(m and m["bang"])


def _log(repo: Path, rev_range: str, *paths: str) -> list[Commit]:
    out = _git(repo, "log", "--no-merges", "--format=%H%x09%ct%x09%s", rev_range, "--", *paths)
    commits = []
    for line in out.splitlines():
        sha, when, subject = line.split("\t", 2)
        commits.append(Commit(sha, float(when), subject))
    return commits


@dataclass
class TrainStatus:
    latest_tag: str | None
    main: str
    develop: str
    pending: list[Commit]  # develop 에만 있는 커밋 (main 에 아직 없다 = 사이트·README 에 안 나갔다)
    visible: list[Commit]  # 그중 사용자에게 보이는 경로를 건드린 것 (최신 먼저)
    since_tag: list[Commit]  # 마지막 v* 태그 뒤 develop 의 커밋 — 제안 버전의 근거
    main_in_develop: bool
    now: float = field(default_factory=time.time)

    @property
    def kinds(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for c in self.pending:
            counts[c.kind] = counts.get(c.kind, 0) + 1
        return counts

    @property
    def oldest_visible_days(self) -> float | None:
        if not self.visible:
            return None
        return (self.now - min(c.when for c in self.visible)) / 86400

    @property
    def proposed(self) -> str | None:
        """feat → 마이너, 그 밖 → 패치. `!` 은 1.0 부터 메이저(0.x 에선 마이너)."""
        if not self.since_tag:
            return None
        major, minor, patch = _semver(self.latest_tag.removeprefix("v")) if self.latest_tag else (0, 0, 0)
        if any(c.breaking for c in self.since_tag):
            return f"{major + 1}.0.0" if major >= 1 else f"{major}.{minor + 1}.0"
        if any(c.kind == "feat" for c in self.since_tag):
            return f"{major}.{minor + 1}.0"
        return f"{major}.{minor}.{patch + 1}"


def status(repo: Path = ROOT, main: str = "origin/main", develop: str = "origin/develop") -> TrainStatus:
    tags = _git(repo, "tag", "--list", "v*", "--sort=-v:refname", "--merged", develop).split()
    latest = tags[0] if tags else None
    rng = f"{main}..{develop}"
    ancestor = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", main, develop], capture_output=True
    )
    return TrainStatus(
        latest_tag=latest,
        main=main,
        develop=develop,
        pending=_log(repo, rng),
        visible=_log(repo, rng, *VISIBLE_PATHS),
        since_tag=_log(repo, f"{latest}..{develop}" if latest else develop),
        main_in_develop=ancestor.returncode == 0,
    )


def format_status(s: TrainStatus) -> str:
    """사람이 읽는 요약 — 터미널과 Actions job summary 에 그대로 (마크다운)."""
    kinds = ", ".join(f"{k} {n}" for k, n in sorted(s.kinds.items(), key=lambda kv: -kv[1])) or "없음"
    age = s.oldest_visible_days
    lines = [
        "### 릴리스 열차",
        "",
        f"- 마지막 코드 릴리스: `{s.latest_tag or '없음'}` · 제안 버전: `{s.proposed or '—'}`",
        f"- `{s.develop}` 에만 있는 커밋: {len(s.pending)}개 ({kinds})",
        f"- 사용자에게 보이는 변경: {len(s.visible)}개"
        + (f" · 가장 오래 기다린 것 {age:.1f}일" if age is not None else ""),
        f"- `{s.main}` 이 `{s.develop}` 의 조상: "
        + ("예" if s.main_in_develop else "아니오 — 되돌림 머지가 빠졌다"),
    ]
    if s.visible:
        lines += ["", "보이는 변경 (최신 먼저):", ""]
        lines += [
            f"- `{c.sha[:7]}` {c.subject} ({(s.now - c.when) / 86400:.1f}일)" for c in s.visible[:30]
        ]
    return "\n".join(lines) + "\n"


def _replace(text: str, pattern: str, repl: str, count: int, where: str) -> str:
    new, n = re.subn(pattern, repl, text)
    if n != count:
        raise ValueError(f"{where}: 버전 자리 {count}곳을 기대했는데 {n}곳")
    return new


def _changelog_section(text: str, version: str, today: date) -> str:
    m = re.search(r"^## \[Unreleased\][^\n]*\n", text, re.M)
    if not m:
        raise ValueError("CHANGELOG.md 에 `## [Unreleased]` 절이 없다")
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    body, after = (rest[: nxt.start()], rest[nxt.start() :]) if nxt else (rest, "")
    body = body.strip()
    if not body:
        raise ValueError("CHANGELOG.md 의 [Unreleased] 가 비어 있다 — 릴리스 설명을 먼저 쓴다")
    url = f"{REPO_URL}/releases/download/v{version}/{BUNDLE_NAME}"
    if url not in body:
        body += (
            f"\n- **Claude Desktop 확장** — 릴리스 파일 [`{BUNDLE_NAME}`]({url}) 를 두 번 눌러 설치."
            f" 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 {version} 로 올라간다."
        )
    from fin_checkup.disclaimer import DISCLAIMER

    if DISCLAIMER not in body:
        body += f"\n\n{DISCLAIMER}"
    head = f"## [{version}] — {today.isoformat()}"
    return f"{text[: m.end()]}\n{head}\n\n{body}\n\n{after}"


def _pypi_readme() -> Any:
    """scripts/pypi_readme.py — 테스트가 이 파일을 경로로 불러와도 찾게 sys.path 에 기대지 않는다."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("pypi_readme", Path(__file__).with_name("pypi_readme.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def bump(version: str, root: Path = ROOT, today: date | None = None) -> list[str]:
    """버전 6곳·server.json 링크·uv.lock 의 이 패키지 항목·CHANGELOG 절·README.pypi.md 를 함께 바꾼다.

    바꾼 파일 목록을 돌려준다.

    다 고쳐 본 뒤에 쓴다 — 하나라도 자리가 안 맞으면 아무 파일도 바뀌지 않는다.
    """
    from fin_checkup.clock import kst_today

    old = project_version(root)
    if _semver(version) <= _semver(old):
        raise ValueError(f"새 버전 {version} 이 지금 버전 {old} 보다 커야 한다")
    if set(versions(root).values()) != {old}:
        raise ValueError(f"버전이 이미 어긋나 있다 — 먼저 check-tag 로 본다: {check_tag(None, root)}")
    o, n = re.escape(old), version
    edits = {
        "pyproject.toml": [(rf'(?m)^version = "{o}"$', f'version = "{n}"', 1)],
        "src/fin_checkup/__init__.py": [(rf'(?m)^__version__ = "{o}"$', f'__version__ = "{n}"', 1)],
        "mcpb/manifest.json": [(rf'"version": "{o}"', f'"version": "{n}"', 1)],
        "server.json": [
            (rf'"version": "{o}"', f'"version": "{n}"', 2),
            (rf"/releases/download/v{o}/", f"/releases/download/v{n}/", 1),
        ],
        "plugins/fin-checkup/.claude-plugin/plugin.json": [(rf'"version": "{o}"', f'"version": "{n}"', 1)],
        "gemini-extension.json": [(rf'"version": "{o}"', f'"version": "{n}"', 1)],
        "uv.lock": [
            (rf'(?m)^name = "fin-checkup"\nversion = "{o}"$', f'name = "fin-checkup"\nversion = "{n}"', 1)
        ],
    }
    out: dict[str, str] = {}
    for rel, subs in edits.items():
        text = (root / rel).read_text(encoding="utf-8")
        for pattern, repl, count in subs:
            text = _replace(text, pattern, repl, count, rel)
        out[rel] = text
    log = root / "CHANGELOG.md"
    out["CHANGELOG.md"] = _changelog_section(log.read_text(encoding="utf-8"), n, today or kst_today())
    # PyPI 긴 설명은 README.md 를 그 버전 태그 주소로 바꿔 만든다 — 같이 안 바꾸면 CI 의 동기화 검사가 막는다.
    out["README.pypi.md"] = _pypi_readme().render((root / "README.md").read_text(encoding="utf-8"), n)
    for rel, text in out.items():
        (root / rel).write_text(text, encoding="utf-8")
    problems = check_tag(f"v{n}", root)
    if problems:  # pragma: no cover — 위 자리 수 검사가 먼저 막는다
        raise RuntimeError(f"bump 뒤에도 버전이 어긋난다: {problems}")
    return list(out)


@dataclass
class Step:
    title: str
    argv: list[str]


def cut_plan(version: str) -> list[Step]:
    """릴리스 하나를 내보내는 순서. 사람(오너 자격)이 돌린다 — 봇이 민 태그·PR 은 워크플로를 띄우지 않는다.

    `{merge_sha}` 는 실행 때 release PR 의 머지 커밋으로 채운다.
    """
    v, branch, sync = f"v{version}", f"release/{version}", f"sync/main-{version}"
    me = ["uv", "run", "python", "scripts/release.py"]
    return [
        Step("최신 받기", ["git", "fetch", "origin", "--tags"]),
        Step("develop 에서 릴리스 가지", ["git", "switch", "-c", branch, "origin/develop"]),
        Step("main 을 먼저 담는다 (strict 검사 만족)", ["git", "merge", "--no-edit", "origin/main"]),
        Step("버전 올리기", [*me, "bump", version]),
        Step("uv.lock 이 pyproject 와 맞는지", ["uv", "lock", "--check"]),
        Step("커밋", ["git", "commit", "-am", f"chore(release): {v}"]),
        Step("밀기", ["git", "push", "-u", "origin", branch]),
        Step(
            "main 으로 PR",
            ["gh", "pr", "create", "--base", "main", "--head", branch, "--title", f"release: {v}",
             "--body", f"`{v}` — CHANGELOG.md 의 [{version}] 절."],
        ),
        Step("검사 기다리기 (한 번)", ["gh", "pr", "checks", branch, "--watch", "--fail-fast"]),
        Step("머지 커밋으로 머지", ["gh", "pr", "merge", branch, "--merge", "--delete-branch"]),
        Step("머지 커밋 받기", ["git", "fetch", "origin", "main"]),
        Step("태그 (머지 커밋에)", ["git", "tag", "-a", v, "{merge_sha}", "-m", f"fin-checkup {v}"]),
        Step("태그 밀기 → release.yml (번들·Release·MCP Registry)", ["git", "push", "origin", v]),
        Step("사이트 다시 짓기", ["gh", "workflow", "run", "pages.yml", "--ref", "main"]),
        Step("main 을 develop 으로 되돌릴 가지", ["git", "switch", "-c", sync, "origin/main"]),
        Step("develop 의 새 커밋을 담는다", ["git", "merge", "--no-edit", "origin/develop"]),
        Step("밀기", ["git", "push", "-u", "origin", sync]),
        Step(
            "develop 으로 PR",
            ["gh", "pr", "create", "--base", "develop", "--head", sync,
             "--title", f"chore: merge main ({v}) into develop",
             "--body", "릴리스 머지 커밋을 develop 에 담는다 — 스쿼시하면 다음 릴리스 PR 이 뒤처진다."],
        ),
        Step("검사 기다리기 (한 번)", ["gh", "pr", "checks", sync, "--watch", "--fail-fast"]),
        # 스쿼시가 아니라 머지 커밋 — main 의 머지 커밋이 develop 의 조상이 되어야 status 가 초록이다.
        Step("머지 커밋으로 머지", ["gh", "pr", "merge", sync, "--merge", "--delete-branch"]),
    ]


def wait_for_checks(branch: str, attempts: int = 24, delay: float = 5.0) -> None:
    """필수 검사가 PR 에 등록될 때까지 기다린다.

    PR 을 만든 직후에는 검사가 아직 없고, `gh pr checks --watch` 는 그때 기다리지 않고 1 로 끝난다.
    그러면 `cut` 이 가지와 PR 만 남긴 채 멈춘다.
    """
    for attempt in range(attempts):
        if attempt:
            time.sleep(delay)
        listed = subprocess.run(
            ["gh", "pr", "checks", branch, "--required", "--json", "name", "-q", "length"],
            capture_output=True, text=True, cwd=ROOT,
        ).stdout.strip()
        if listed.isdigit() and int(listed) > 0:
            return
    raise SystemExit(
        f"{branch} PR 에 필수 검사가 등록되지 않았다 — GitHub Actions 상태를 확인한 뒤 남은 단계를 이어서"
    )


def cut(version: str, dry_run: bool) -> int:
    _semver(version)
    if _semver(version) <= _semver(project_version()):
        raise ValueError(f"새 버전 {version} 이 지금 버전 {project_version()} 보다 커야 한다")
    plan = cut_plan(version)
    if dry_run:
        print(f"# cut {version} — 실행하지 않는다 (--dry-run)")
        for i, step in enumerate(plan, 1):
            print(f"{i:2}. {step.title}\n    {shlex.join(step.argv)}")
        return 0
    if _git(ROOT, "status", "--porcelain").strip():
        raise SystemExit("작업 트리가 깨끗하지 않다 — 커밋하거나 치운 뒤 다시")
    merge_sha = ""
    for step in plan:
        argv = [a.replace("{merge_sha}", merge_sha) for a in step.argv]
        print(f"→ {step.title}: {shlex.join(argv)}", flush=True)
        if argv[:3] == ["gh", "pr", "checks"]:
            wait_for_checks(argv[3])
        subprocess.run(argv, check=True, cwd=ROOT)
        if step.argv[:3] == ["gh", "pr", "merge"] and not merge_sha:
            merge_sha = subprocess.run(
                ["gh", "pr", "view", f"release/{version}", "--json", "mergeCommit", "-q", ".mergeCommit.oid"],
                check=True, capture_output=True, text=True, cwd=ROOT,
            ).stdout.strip()
            if not re.fullmatch(r"[0-9a-f]{40}", merge_sha):
                raise SystemExit(f"release PR 의 머지 커밋을 못 읽었다: {merge_sha!r}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="release.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-tag", help="태그와 모든 버전이 같은지")
    p.add_argument("tag", nargs="?")
    p = sub.add_parser("stage", help="번들 파일을 디렉터리에 담는다")
    p.add_argument("dest", type=Path)
    p = sub.add_parser("server-json", help="해시를 채운 server.json 을 쓴다")
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, default=SERVER_JSON)
    p = sub.add_parser("notes", help="릴리스 설명 (CHANGELOG 의 그 버전 절)")
    p.add_argument("tag")
    p = sub.add_parser("smoke", help="번들을 풀어 manifest 명령 그대로 띄우고 MCP 로 불러 본다")
    p.add_argument("bundle", type=Path)
    p.add_argument("--diagnose", metavar="COMPANY", help="실제 사이트로 diagnose_company 까지")
    p = sub.add_parser("status", help="develop 에 쌓인 것·가장 오래 기다린 보이는 변경·제안 버전")
    p.add_argument("--repo", type=Path, default=ROOT)
    p.add_argument("--main", default="origin/main")
    p.add_argument("--develop", default="origin/develop")
    p.add_argument("--fail-if-older-than", metavar="AGE", help="보이는 변경이 이보다 밀렸으면 실패 (7d·48h)")
    p = sub.add_parser("bump", help="버전 6곳·uv.lock·CHANGELOG 절·README.pypi.md 를 함께 올린다")
    p.add_argument("version")
    p = sub.add_parser("cut", help="릴리스 PR → 머지 → 태그 → 사이트 → main 을 develop 으로")
    p.add_argument("version")
    p.add_argument("--dry-run", action="store_true", help="계획만 출력")
    args = parser.parse_args(argv)

    if args.cmd == "check-tag":
        problems = check_tag(args.tag)
        for line in problems:
            print(f"::error::{line}", file=sys.stderr)
        if not problems:
            print(f"버전 일치: v{project_version()}")
        return 1 if problems else 0
    if args.cmd == "stage":
        files = stage(args.dest)
        print(f"{len(files)}개 파일 → {args.dest}")
        return 0
    if args.cmd == "server-json":
        data = server_json_for(args.sha256)
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"fileSha256 = {args.sha256} → {args.out}")
        return 0
    if args.cmd == "notes":
        sys.stdout.write(release_notes(args.tag))
        return 0
    if args.cmd == "status":
        limit = parse_age(args.fail_if_older_than) if args.fail_if_older_than else None
        s = status(args.repo, main=args.main, develop=args.develop)
        sys.stdout.write(format_status(s))
        if limit is None:
            return 0
        problems = []
        age = s.oldest_visible_days
        if age is not None and age > limit:
            problems.append(
                f"사용자에게 보이는 변경이 {age:.1f}일째 릴리스되지 않았다 (기준 {args.fail_if_older_than})"
                f" — `release.py cut {s.proposed}`"
            )
        if not s.main_in_develop:
            problems.append(
                f"{args.main} 이 {args.develop} 의 조상이 아니다 — main 을 develop 으로 머지 커밋으로 넣는다"
            )
        for line in problems:
            print(f"::error::{line}", file=sys.stderr)
        return 1 if problems else 0
    if args.cmd in ("bump", "cut"):
        try:
            if args.cmd == "cut":
                return cut(args.version, args.dry_run)
            changed = bump(args.version)
        except ValueError as e:
            print(f"::error::{e}", file=sys.stderr)
            return 2
        print(f"v{args.version}: {', '.join(changed)} — 이어서 `uv lock --check`")
        return 0
    if args.cmd == "smoke":
        print(json.dumps(asyncio.run(_smoke(args.bundle, args.diagnose)), ensure_ascii=False, indent=2))
        return 0
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
