"""코드 릴리스 가드 — Claude Desktop 확장(.mcpb) 매니페스트 · MCP Registry server.json · 릴리스 워크플로.

태그를 밀면 되돌릴 수 없는 것들이 나간다(공개 Release 파일, 레지스트리 항목 — 같은 버전은 다시 올릴 수 없다).
그래서 태그 전에 여기서 막는다: 버전이 어긋나거나(pyproject 0.2.0 인데 매니페스트 0.1.0),
공개 스키마에 안 맞거나, 설명에 권유 문구가 섞이거나, 번들에 `.env`·캐시가 섞이거나,
data-* 스냅샷이 코드 릴리스 자리(Latest)를 가져가는 것.
스키마는 공개본을 받아 `tests/fixtures/schemas/` 에 둔다(네트워크 없이 돈다) — 받은 곳은 `$schema`·파일 이름.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

from fin_checkup import __version__
from fin_checkup.explain.banned import find_outside_allowed

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = Path(__file__).parent / "fixtures" / "schemas"
WORKFLOWS = ROOT / ".github" / "workflows"

_spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
sys.modules["release"] = release  # dataclass 가 모듈을 sys.modules 에서 찾는다
_spec.loader.exec_module(release)

MANIFEST = json.loads(release.MANIFEST.read_text(encoding="utf-8"))
SERVER = json.loads(release.SERVER_JSON.read_text(encoding="utf-8"))
NAME = "io.github.younghwan91/fin-checkup"


# ── 버전 ────────────────────────────────────────────────────────────


def test_every_version_source_agrees():
    assert release.check_tag(None) == []
    assert set(release.versions().values()) == {__version__}


def test_tag_must_match_pyproject():
    assert release.check_tag(f"v{__version__}") == []
    assert release.check_tag("v9.9.9") and release.check_tag(__version__)  # 'v' 빠진 태그도 거부
    assert release.main(["check-tag", "v9.9.9"]) == 1


def test_release_workflow_checks_the_tag_before_building():
    steps = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))["jobs"]["release"][
        "steps"
    ]
    runs = [s.get("run") or "" for s in steps]
    check = next(i for i, r in enumerate(runs) if "release.py check-tag" in r)
    pack = next(i for i, r in enumerate(runs) if "mcpb" in r and " pack " in r)
    publish = next(i for i, r in enumerate(runs) if "mcp-publisher publish" in r)
    upload = next(i for i, r in enumerate(runs) if "gh release upload" in r)
    assert check < pack < upload < publish
    assert '"$TAG"' in runs[check]


# ── .mcpb 매니페스트 ────────────────────────────────────────────────


def test_manifest_validates_against_the_published_schema():
    schema = json.loads(
        (SCHEMAS / f"mcpb-manifest-v{MANIFEST['manifest_version']}.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(MANIFEST, schema)
    assert MANIFEST["$schema"].endswith(f"mcpb-manifest-v{MANIFEST['manifest_version']}.schema.json")


def test_manifest_runs_under_uv_with_the_locked_mcp_extra():
    server = MANIFEST["server"]
    assert server["type"] == "uv"
    cfg = server["mcp_config"]
    assert cfg["command"] == "uv"
    args = cfg["args"]
    assert args[:3] == ["run", "--directory", "${__dirname}"]
    assert "--frozen" in args and args[args.index("--extra") + 1] == "mcp"
    assert args[-1] == server["entry_point"] == "server/main.py"
    assert (ROOT / "mcpb" / server["entry_point"]).is_file()


def test_dart_key_is_optional_sensitive_and_passed_only_as_env():
    opt = MANIFEST["user_config"]["dart_api_key"]
    assert opt["type"] == "string" and opt["sensitive"] is True and opt["required"] is False
    # 기본값이 없으면 호스트가 '${user_config.dart_api_key}' 글자 그대로 넘긴다 — 빈 값으로 둔다.
    assert opt["default"] == ""
    assert MANIFEST["server"]["mcp_config"]["env"] == {"DART_API_KEY": "${user_config.dart_api_key}"}
    assert "user_config" not in " ".join(MANIFEST["server"]["mcp_config"]["args"])


def test_manifest_tools_match_the_server():
    from test_mcp import TOOLS

    assert {t["name"] for t in MANIFEST["tools"]} == TOOLS
    assert [p["name"] for p in MANIFEST["prompts"]] == ["diagnose"]


def test_manifest_icons_come_from_the_brand_folder():
    assert release.BUNDLE_FILES[MANIFEST["icon"]] == ROOT / "docs" / "brand" / "logo-mark-512.png"
    for icon in MANIFEST["icons"]:
        assert release.BUNDLE_FILES[icon["src"]].parent == ROOT / "docs" / "brand"
        assert icon["size"] == "512x512"


def test_manifest_text_has_no_advice_wording_and_carries_the_disclaimer():
    from fin_checkup.disclaimer import DISCLAIMER

    texts = [
        MANIFEST["display_name"],
        MANIFEST["description"],
        MANIFEST["long_description"],
        *[t["description"] for t in MANIFEST["tools"]],
        *[p["description"] + p["text"] for p in MANIFEST["prompts"]],
        *[o["title"] + o["description"] for o in MANIFEST["user_config"].values()],
    ]
    for text in texts:
        assert find_outside_allowed(text) == [], text
    assert DISCLAIMER in MANIFEST["long_description"]
    assert "투자권유·추천이 아닙니다." in MANIFEST["description"]


# ── 번들 내용 ───────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def staged(tmp_path_factory):
    dest = tmp_path_factory.mktemp("mcpb") / "bundle"
    return dest, release.stage(dest)


def test_bundle_holds_only_the_allowlist(staged):
    dest, files = staged
    top = {f.split("/")[0] for f in files}
    assert top == {
        "manifest.json",
        "server",
        "icon.png",
        "icon-dark.png",
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "README.pypi.md",
        "LICENSE",
        "src",
    }
    assert all(not f.startswith("src/") or f.startswith("src/fin_checkup/") for f in files)
    assert "src/fin_checkup/mcp/server.py" in files
    for f in files:
        assert "__pycache__" not in f and not f.endswith((".pyc", ".duckdb")), f
        assert not re.search(r"(^|/)\.env", f), f
    # 번들의 pyproject·lock 은 저장소 것 그대로 — --frozen 이 잠근 의존성을 깐다.
    assert (dest / "pyproject.toml").read_bytes() == (ROOT / "pyproject.toml").read_bytes()
    assert (dest / "uv.lock").read_bytes() == (ROOT / "uv.lock").read_bytes()


def test_bundle_command_substitutes_like_the_host(staged):
    dest, _ = staged
    command, args, env = release.bundle_command(dest)
    assert command == "uv" and str(dest) in args and env == {"DART_API_KEY": ""}
    _, _, env = release.bundle_command(dest, {"dart_api_key": "abc"})
    assert env == {"DART_API_KEY": "abc"}


def test_bundle_has_no_secret_values(staged, monkeypatch):
    """번들에 키 값이 들어가면 공개 Release 로 나간다 — 설정된 키(있다면)가 어느 파일에도 없어야 한다."""
    dest, files = staged
    from fin_checkup.config import Settings

    key = Settings().dart_api_key.strip()
    if not key:
        pytest.skip("설정된 DART 키가 없다 (CI) — 허용목록 검사로 충분")
    for f in files:
        assert key.encode() not in (dest / f).read_bytes(), f


# ── server.json (공식 MCP Registry) ─────────────────────────────────


def test_server_json_validates_against_the_published_schema():
    date = re.search(r"/schemas/([\d-]+)/server\.schema\.json$", SERVER["$schema"]).group(1)
    schema = json.loads((SCHEMAS / f"server-{date}.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(SERVER, schema)
    jsonschema.validate(release.server_json_for("a" * 64), schema)


def test_server_json_follows_official_registry_rules():
    assert SERVER["name"] == NAME  # GitHub OIDC 가 확인하는 이름공간
    assert 1 <= len(SERVER["description"]) <= 100
    assert find_outside_allowed(SERVER["description"]) == []
    assert not re.search(r"\b(buy|sell|recommend\w*|top)\b", SERVER["description"], re.I)
    (pkg,) = SERVER["packages"]
    assert pkg["registryType"] == "mcpb" and pkg["transport"] == {"type": "stdio"}
    assert pkg["identifier"] == (f"{release.REPO_URL}/releases/download/v{__version__}/{release.BUNDLE_NAME}")
    assert "mcp" in pkg["identifier"]  # 레지스트리 요구: URL 에 'mcp'
    # 저장소엔 자리만 — 실제 해시는 워크플로가 만든 번들에서 채운다(손으로 적은 해시가 번들과 어긋나지 않게).
    assert pkg["fileSha256"] == release.SHA_PLACEHOLDER
    env = {e["name"]: e for e in pkg["environmentVariables"]}
    assert env["DART_API_KEY"]["isSecret"] is True and env["DART_API_KEY"]["isRequired"] is False


def test_server_json_patch_fills_the_hash_and_refuses_placeholders(tmp_path):
    sha = "ab" * 32
    out = tmp_path / "server.json"
    assert release.main(["server-json", "--sha256", sha, "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["packages"][0]["fileSha256"] == sha
    for bad in (release.SHA_PLACEHOLDER, "XYZ", "AB" * 32):
        with pytest.raises(ValueError):
            release.server_json_for(bad)


def test_release_notes_come_from_the_changelog_section(tmp_path, monkeypatch):
    log = tmp_path / "CHANGELOG.md"
    log.write_text("# Changelog\n\n## [0.2.0] — x\n\n- 둘\n\n## [0.1.0] — y\n\n- 하나\n", encoding="utf-8")
    monkeypatch.setattr(release, "CHANGELOG", log)
    assert release.release_notes("v0.1.0") == "- 하나\n"
    assert release.release_notes("v0.2.0") == "- 둘\n"
    assert "fin-checkup.mcpb" in release.release_notes("v0.3.0")


# ── MCP 서버가 빈 키를 '없음' 으로 ──────────────────────────────────


@pytest.mark.parametrize("value", ["", "  ", "${user_config.dart_api_key}"])
def test_blank_or_unsubstituted_key_from_the_host_falls_back_to_the_config_file(value, tmp_path, monkeypatch):
    from fin_checkup.config import Settings
    from fin_checkup.mcp.server import drop_unset_key

    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / ".env").write_text("DART_API_KEY=from-file-key\n", encoding="utf-8")
    monkeypatch.setenv("FIN_CHECKUP_CONFIG_DIR", str(cfg))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DART_API_KEY", value)
    drop_unset_key()
    assert "DART_API_KEY" not in os.environ
    assert Settings().dart_api_key == "from-file-key"


def test_a_real_key_from_the_host_is_kept(monkeypatch):
    from fin_checkup.mcp.server import drop_unset_key

    monkeypatch.setenv("DART_API_KEY", "real-key")
    drop_unset_key()
    assert os.environ["DART_API_KEY"] == "real-key"


# ── data-* 스냅샷이 코드 릴리스와 섞이지 않게 ───────────────────────


def _release_create_lines() -> list[tuple[str, str]]:
    found = []
    for path in [*WORKFLOWS.glob("*.yml"), *(ROOT / "scripts").glob("*.sh")]:
        text = path.read_text(encoding="utf-8")
        # 줄 끝 '\' 로 이어 쓴 명령을 한 줄로.
        joined = re.sub(r"\\\n\s*", " ", text)
        for line in joined.splitlines():
            if re.search(r"\bgh release create\b", line):
                found.append((path.name, line))
    return found


def test_every_data_release_is_created_without_taking_latest():
    lines = _release_create_lines()
    data = [(name, line) for name, line in lines if name != "release.yml"]
    assert data, "data-* 를 만드는 gh release create 를 못 찾았다"
    for name, line in data:
        assert "--latest=false" in line, f"{name}: {line.strip()}"
    # 코드 릴리스만 Latest 를 가져간다 — 초안으로 만들고 번들을 붙인 뒤 공개하며 가져간다.
    code = [line for name, line in lines if name == "release.yml"]
    assert code and all("--draft" in line and "--latest=false" not in line for line in code)
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert re.search(r"gh release edit \S+ --draft=false --latest\b", text)


def test_data_snapshot_publish_hands_latest_back_to_the_code_release():
    script = (ROOT / "scripts" / "publish_snapshot.sh").read_text(encoding="utf-8")
    assert 'startswith("v")' in script and "gh release edit" in script and "--latest" in script


def test_data_pipelines_only_pick_data_releases():
    fetch = (ROOT / "scripts" / "fetch_snapshot.sh").read_text(encoding="utf-8")
    assert 'select(.tagName | startswith("data-"))' in fetch
    collect = (WORKFLOWS / "collect.yml").read_text(encoding="utf-8")
    prune = collect[collect.index("gh release list") : collect.index("gh release delete")]
    assert 'startswith("data-")' in prune  # 정리 단계가 v* 를 지우지 않는다
    pages = yaml.safe_load((WORKFLOWS / "pages.yml").read_text(encoding="utf-8"))
    assert "startsWith(github.event.release.tag_name, 'data-')" in pages["jobs"]["build"]["if"]


def test_release_workflow_runs_only_on_version_tags_with_oidc():
    wf = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    assert on == {"push": {"tags": ["v*"]}}
    assert wf["permissions"] == {"contents": "write", "id-token": "write"}
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "mcp-publisher login github-oidc" in text and "cosign verify-blob" in text
    assert re.search(r"MCP_PUBLISHER_VERSION: v\d+\.\d+\.\d+", text)
    assert re.search(r'MCPB_VERSION: "\d+\.\d+\.\d+"', text)


def test_ci_builds_and_runs_the_bundle_with_the_same_mcpb_version():
    """태그 때 처음 번들을 만들면 깨진 걸 되돌릴 수 없다 — PR 마다 같은 명령으로 만들어 띄워 본다."""
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]["mcpb"]
    rel = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    assert ci["env"]["MCPB_VERSION"] == rel["env"]["MCPB_VERSION"]
    runs = " ".join(s.get("run") or "" for s in ci["steps"])
    for needle in ("release.py check-tag", "release.py stage", " validate ", " pack ", "release.py smoke"):
        assert needle in runs, needle


def test_ci_runs_the_release_steps_in_the_same_environment():
    """v0.1.0: release.yml 은 --extra mcp --extra dev 로 깔고 tests/test_release.py 를 돌렸는데,
    yaml 은 다른 extra 를 타고만 들어와 있어 태그 때 처음 ImportError 로 멈췄다.
    CI 의 mcpb 잡이 같은 설치·같은 테스트를 PR 마다 돌린다."""

    def by_name(steps: list[dict]) -> dict[str, str]:
        return {s["name"]: s.get("run") or "" for s in steps if "name" in s}

    def load(name: str) -> dict:
        return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))

    ci = by_name(load("ci.yml")["jobs"]["mcpb"]["steps"])
    rel = by_name(load("release.yml")["jobs"]["release"]["steps"])
    for name in ("의존성 설치 (lock 고정)", "릴리스 가드 테스트", "번들 실행 확인 (stdio)"):
        assert ci[name].strip() == rel[name].replace('"$BUNDLE"', "fin-checkup.mcpb").strip(), name


def test_test_only_imports_are_declared_in_the_dev_extra():
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    dev = project["optional-dependencies"]["dev"]
    names = {re.split(r"[<>=\[ ]", d, maxsplit=1)[0].lower() for d in dev}
    assert {"pyyaml", "jsonschema", "pytest", "respx"} <= names


# ── 문서 ────────────────────────────────────────────────────────────

LATEST_BUNDLE = f"{release.REPO_URL}/releases/latest/download/{release.BUNDLE_NAME}"


def test_changelog_has_the_current_version_and_it_becomes_the_release_notes():
    notes = release.release_notes(f"v{__version__}")
    assert "fin-checkup.mcpb" in notes and NAME in notes
    # 절 안의 번들 링크는 그 버전 것 (버전을 올리며 옛 링크를 남기지 않게).
    assert set(re.findall(r"/releases/download/(v[^/]+)/", notes)) <= {f"v{__version__}"}
    assert find_outside_allowed(release.CHANGELOG.read_text(encoding="utf-8")) == []


def test_docs_and_readmes_link_the_latest_bundle():
    agents = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
    assert "### Claude Desktop 원클릭 (.mcpb)" in agents and LATEST_BUNDLE in agents
    for readme in ("README.md", "README.en.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        assert LATEST_BUNDLE in text and "docs/agents.md#claude-desktop-원클릭-mcpb" in text, readme


# ── 목록 설명·버전 단일화 ───────────────────────────────────────────

#: 목록(레지스트리·확장 갤러리·마켓플레이스)에서 누를 이유. 키 없이 돈다는 말이 번들에만 있었다.
KEYLESS = re.compile(r"no API key|keyless|키 없이|키 불필요", re.I)


def _listing_descriptions() -> dict[str, str]:
    def load(rel: str) -> dict:
        return json.loads((ROOT / rel).read_text(encoding="utf-8"))

    market = load(".claude-plugin/marketplace.json")
    server = load("server.json")
    return {
        "server.json description": server["description"],
        "server.json title": server["title"],
        "gemini-extension.json": load("gemini-extension.json")["description"],
        "plugin.json": load("plugins/fin-checkup/.claude-plugin/plugin.json")["description"],
        "marketplace.json": market["description"],
        "marketplace.json plugins[0]": market["plugins"][0]["description"],
    }


def test_listing_descriptions_say_no_api_key_is_needed():
    missing = [where for where, text in _listing_descriptions().items() if not KEYLESS.search(text)]
    assert missing == []


def test_version_is_single_sourced():
    """버전 문자열은 `fin_checkup.__version__` 한 곳에서 — API 문서·MCP UA 가 0.1 에 멈춰 있었다."""
    from fin_checkup.mcp.client import USER_AGENT

    # API 앱 버전은 fastapi 가 있는 tests/test_api.py 에서 본다(mcpb 작업은 mcp 엑스트라만 설치한다).
    assert USER_AGENT.startswith(f"fin-checkup-mcp/{__version__} ")

    # 코드에 버전을 손으로 다시 적지 않는다(`__init__.py` 만 예외).
    # 설치 메타데이터(`importlib.metadata.version`)도 세 번째 출처라 쓰지 않는다 — 없으면 "0" 으로 떨어졌다.
    literal = re.compile(r"""(?<!<\?xml )version\s*=\s*["']\d|fin-checkup[\w-]*/\d|PackageNotFoundError""")
    offenders = [
        f"{p.relative_to(ROOT)}:{n}"
        for p in sorted((ROOT / "src" / "fin_checkup").rglob("*.py"))
        if p.name != "__init__.py" or p.parent.name != "fin_checkup"
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if literal.search(line)
    ]
    assert offenders == []


# ── 릴리스 열차: status · bump · cut (R7 — v0.2.0 뒤 17일·115커밋 밀림의 재발 방지) ──

import subprocess  # noqa: E402
import time  # noqa: E402
from datetime import date  # noqa: E402

VERSION_FILES = [
    "pyproject.toml",
    "src/fin_checkup/__init__.py",
    "mcpb/manifest.json",
    "server.json",
    "plugins/fin-checkup/.claude-plugin/plugin.json",
    "gemini-extension.json",
    "CHANGELOG.md",
    "uv.lock",
    "README.pypi.md",
]


@pytest.fixture
def version_copy(tmp_path):
    for rel in [*VERSION_FILES, "README.md"]:  # README.md 는 README.pypi.md 의 원본
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes((ROOT / rel).read_bytes())
    return tmp_path


def test_bump_moves_every_version_source_together(version_copy):
    unreleased = "- 새 기능 하나\n"
    log = version_copy / "CHANGELOG.md"
    text = log.read_text(encoding="utf-8").replace("## [Unreleased]\n", f"## [Unreleased]\n\n{unreleased}", 1)
    log.write_text(text, encoding="utf-8")

    changed = release.bump("9.8.7", root=version_copy, today=date(2026, 12, 21))

    assert set(release.versions(version_copy).values()) == {"9.8.7"}
    assert release.check_tag("v9.8.7", root=version_copy) == []
    assert set(changed) == set(VERSION_FILES)
    # 이 저장소의 패키지 항목만 바뀐다 — 의존성의 버전은 그대로.
    lock = (version_copy / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "fin-checkup"\nversion = "9.8.7"' in lock
    assert lock.count('"9.8.7"') == 1
    # PyPI 긴 설명의 링크도 새 태그를 가리킨다 — 안 바꾸면 동기화 검사가 릴리스 PR 을 막는다.
    pypi = (version_copy / "README.pypi.md").read_text(encoding="utf-8")
    assert "/blob/v9.8.7/" in pypi and f"/v{__version__}/" not in pypi
    # CHANGELOG: Unreleased 의 내용이 새 절로 옮겨 가고, 빈 Unreleased 가 위에 남는다.
    text = log.read_text(encoding="utf-8")
    assert text.index("## [Unreleased]") < text.index("## [9.8.7] — 2026-12-21") < text.index(unreleased)
    notes = release.release_notes("v9.8.7", changelog=log)
    assert unreleased in notes and NAME in notes
    assert f"/releases/download/v9.8.7/{release.BUNDLE_NAME}" in notes
    assert find_outside_allowed(notes) == []


def test_bump_refuses_bad_or_non_increasing_versions(version_copy):
    for bad in ("v1.0.0", "1.0", "0.0.1", __version__, "1.0.0rc1"):
        with pytest.raises(ValueError):
            release.bump(bad, root=version_copy)
    assert set(release.versions(version_copy).values()) == {__version__}  # 아무것도 안 바뀌었다


def _git(repo: Path, *args: str, when: float | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    if when is not None:
        stamp = f"@{int(when)} +0000"
        env |= {"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    out = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env)
    return out.stdout


def _commit(repo: Path, path: str, subject: str, days_ago: float) -> None:
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f.read_text() + subject + "\n" if f.exists() else subject + "\n")
    _git(repo, "add", path)
    _git(repo, "commit", "-q", "--no-verify", "-m", subject, when=time.time() - days_ago * 86400)


@pytest.fixture
def train(tmp_path):
    """main 에 v0.1.0 태그, develop 에 그 뒤 커밋 셋 — 사용자에게 보이는 변경은 9일 전·2일 전."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "src/fin_checkup/service.py", "chore: start", 30)
    _git(repo, "tag", "v0.1.0")
    _git(repo, "switch", "-q", "-c", "develop")
    _commit(repo, "src/fin_checkup/service.py", "fix(service): inner change", 10)
    _commit(repo, "src/fin_checkup/site/page.py", "feat(site): visible change", 9)
    _commit(repo, "README.md", "docs(readme): visible too", 2)
    return repo


def test_status_reports_the_unreleased_train(train):
    s = release.status(train, main="main", develop="develop")
    assert s.latest_tag == "v0.1.0"
    assert s.kinds == {"fix": 1, "feat": 1, "docs": 1}
    assert s.proposed == "0.2.0"  # feat → 마이너
    assert s.main_in_develop is True
    assert 8.9 < s.oldest_visible_days < 9.1
    assert [c.subject for c in s.visible] == ["docs(readme): visible too", "feat(site): visible change"]
    text = release.format_status(s)
    assert "v0.1.0" in text and "0.2.0" in text and "feat(site): visible change" in text


def test_status_fails_only_when_a_visible_change_waits_too_long(train, capsys):
    args = ["status", "--repo", str(train), "--main", "main", "--develop", "develop"]
    assert release.main([*args, "--fail-if-older-than", "7d"]) == 1
    assert "::error::" in capsys.readouterr().err
    assert release.main([*args, "--fail-if-older-than", "10d"]) == 0
    assert release.main([*args, "--fail-if-older-than", "240h"]) == 0
    assert release.main(args) == 0  # 기준을 안 주면 보고만


def test_status_proposes_a_patch_without_features_and_nothing_when_empty(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "a.py", "chore: start", 5)
    _git(repo, "tag", "v1.4.2")
    _git(repo, "switch", "-q", "-c", "develop")
    assert release.status(repo, main="main", develop="develop").proposed is None
    _commit(repo, "src/fin_checkup/mcp/x.py", "fix(mcp): y", 1)
    s = release.status(repo, main="main", develop="develop")
    assert s.proposed == "1.4.3" and s.oldest_visible_days < 1.1
    _commit(repo, "a.py", "refactor!: drop z", 0)
    assert release.status(repo, main="main", develop="develop").proposed == "2.0.0"


def test_status_flags_main_that_develop_does_not_contain(train, capsys):
    """되돌림 PR 을 스쿼시로 하면 main 의 머지 커밋이 develop 에 없다 — 다음 릴리스 PR 이 뒤처진다."""
    _git(train, "switch", "-q", "main")
    _commit(train, "x.txt", "fix: hotfix only on main", 1)
    _git(train, "switch", "-q", "develop")
    s = release.status(train, main="main", develop="develop")
    assert s.main_in_develop is False
    args = ["status", "--repo", str(train), "--main", "main", "--develop", "develop"]
    args += ["--fail-if-older-than", "30d"]
    assert release.main(args) == 1
    assert "develop" in capsys.readouterr().err


def test_parse_age():
    assert release.parse_age("7d") == 7
    assert release.parse_age("48h") == 2
    for bad in ("7", "d", "-1d", "7w"):
        with pytest.raises(ValueError):
            release.parse_age(bad)


def test_cut_dry_run_prints_the_plan_and_runs_nothing(monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError(f"dry-run 이 명령을 실행했다: {a}")

    monkeypatch.setattr(release.subprocess, "run", boom)
    # 지금 버전에서 한 단계 위 — 상수로 박으면 그 버전이 릴리스되는 날 테스트가 깨진다(0.3.0, 2026-12-20).
    major, minor, _ = (int(x) for x in __version__.split("."))
    nxt = f"{major}.{minor + 1}.0"
    assert release.main(["cut", nxt, "--dry-run"]) == 0
    out = capsys.readouterr().out
    order = [
        f"git switch -c release/{nxt} origin/develop",
        "git merge --no-edit origin/main",  # strict: 베이스 최신을 처음부터 담는다
        f"release.py bump {nxt}",
        f"git push -u origin release/{nxt}",
        f"gh pr create --base main --head release/{nxt}",
        f"gh pr checks release/{nxt} --watch",
        f"gh pr merge release/{nxt} --merge",
        f"git tag -a v{nxt}",
        f"git push origin v{nxt}",  # 사람 자격으로 민 태그라야 release.yml 이 뜬다
        "gh workflow run pages.yml --ref main",
        f"gh pr create --base develop --head sync/main-{nxt}",
        f"gh pr merge sync/main-{nxt} --merge",
    ]
    pos = [out.index(step) for step in order]
    assert pos == sorted(pos)
    assert "--squash" not in out  # 되돌림을 스쿼시하면 조상 관계가 끊긴다
    assert "gh release" not in out  # 릴리스 자체는 release.yml 이 만든다


def test_cut_waits_until_the_required_checks_are_registered(monkeypatch):
    """PR 직후엔 검사가 없다 — 바로 --watch 하면 gh 가 1 로 끝나 릴리스가 반쯤 된 채 멈춘다."""
    from types import SimpleNamespace

    answers = iter(["", "0", "5"])
    calls = []

    def run(argv, **_kwargs):
        calls.append(argv)
        return SimpleNamespace(stdout=next(answers))

    monkeypatch.setattr(release.subprocess, "run", run)
    release.wait_for_checks("release/9.9.9", delay=0)
    assert len(calls) == 3 and all("--required" in c for c in calls)

    monkeypatch.setattr(release.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=""))
    with pytest.raises(SystemExit, match="필수 검사"):
        release.wait_for_checks("release/9.9.9", attempts=2, delay=0)


def test_cut_refuses_bad_versions(capsys):
    assert release.main(["cut", "v0.3.0", "--dry-run"]) == 2
    assert release.main(["cut", __version__, "--dry-run"]) == 2


def test_release_due_workflow_only_reads_and_never_opens_issues():
    path = WORKFLOWS / "release-due.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    assert "workflow_dispatch" in on and on["schedule"][0]["cron"]
    assert wf["permissions"] == {"contents": "read"}
    (job,) = wf["jobs"].values()
    assert "permissions" not in job
    checkout = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout"))
    assert checkout["with"]["fetch-depth"] == 0  # 태그·develop 이 다 있어야 잰다
    runs = " ".join(s.get("run") or "" for s in job["steps"])
    assert "release.py status" in runs and "--fail-if-older-than 7d" in runs
    assert "GITHUB_STEP_SUMMARY" in runs
    text = path.read_text(encoding="utf-8")
    assert "gh issue" not in text and "issues:" not in text  # 공개 이슈는 방문자에게 소음이다


def test_release_is_drafted_then_filled_then_published():
    """불변 릴리스를 켜면 공개된 릴리스에는 파일을 더할 수 없다 — 초안에 번들을 올린 뒤 공개한다."""
    wf = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["release"]["steps"]
    run = next(s["run"] for s in steps if "gh release create" in (s.get("run") or ""))
    lines = [ln.strip() for ln in run.splitlines()]
    create = next(i for i, ln in enumerate(lines) if "gh release create" in ln)
    upload = next(i for i, ln in enumerate(lines) if "gh release upload" in ln)
    publish = next(i for i, ln in enumerate(lines) if "gh release edit" in ln)
    assert create < upload < publish
    assert "--draft" in lines[create] and "--latest" not in lines[create]
    assert "--draft=false" in lines[publish] and "--latest" in lines[publish]
