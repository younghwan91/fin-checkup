"""배포판(wheel·sdist)의 모양 — PyPI 에 올릴 수 있는 메타데이터, 범위가 정해진 sdist, 상대 링크 없는 긴 설명.

wheel 은 처음부터 깨끗했지만 sdist 는 범위가 없어 로컬 빌드가 `graphify-out/`(전역 gitignore 로만 빠지는
40MB)까지 담았다. 긴 설명이 될 README 는 상대 링크 23개가 PyPI 에서 깨진다. 이 파일이 그 모양을 고정한다.
`Private :: Do Not Upload` 는 아직 남긴다 — 오너가 PyPI 게시를 설정한 뒤 게시 워크플로 PR 에서 뺀다.

빌드는 `uv build --no-sources` 를 한 번 돌린다(hatchling 을 받는다 — 네트워크나 uv 캐시가 필요).
"""

from __future__ import annotations

import email
import email.policy
import importlib.util
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
PROJECT = PYPROJECT["project"]
SDIST_ALLOWED = {
    "src",
    "pyproject.toml",
    "PKG-INFO",
    "README.md",
    "README.en.md",
    "README.pypi.md",
    "LICENSE",
    "CHANGELOG.md",
    ".gitignore",  # hatchling 이 늘 넣는다
}
SDIST_MAX_BYTES = 2_000_000


def _load_generator():
    spec = importlib.util.spec_from_file_location("pypi_readme", ROOT / "scripts" / "pypi_readme.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


pypi_readme = _load_generator()


@pytest.fixture(scope="module")
def dist(tmp_path_factory) -> dict[str, Path]:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv 가 없다 — CI 의 package 잡이 같은 검사를 돌린다")
    out = tmp_path_factory.mktemp("dist")
    subprocess.run(
        [uv, "build", "--no-sources", "--out-dir", str(out), str(ROOT)],
        check=True,
        capture_output=True,
    )
    (wheel,) = out.glob("*.whl")
    (sdist,) = out.glob("*.tar.gz")
    return {"wheel": wheel, "sdist": sdist}


@pytest.fixture(scope="module")
def metadata(dist) -> email.message.EmailMessage:
    with zipfile.ZipFile(dist["wheel"]) as zf:
        (name,) = [n for n in zf.namelist() if n.endswith(".dist-info/METADATA")]
        raw = zf.read(name).decode("utf-8")
    return email.message_from_string(raw, policy=email.policy.compat32)


def test_wheel_contains_only_the_package(dist):
    with zipfile.ZipFile(dist["wheel"]) as zf:
        names = zf.namelist()
        entry_points = next(zf.read(n) for n in names if n.endswith(".dist-info/entry_points.txt")).decode()
    outside = [n for n in names if not re.match(r"^(fin_checkup/|fin_checkup-[^/]+\.dist-info/)", n)]
    assert outside == []
    for must in ("fin_checkup/mcp/server.py", "fin_checkup/cli.py"):
        assert must in names
    assert any(n.startswith("fin_checkup/site/templates/") for n in names), "템플릿이 빠졌다"
    assert any(n.startswith("fin_checkup/site/static/") for n in names), "정적 파일이 빠졌다"
    assert not any(n.endswith((".pyc", ".duckdb")) or "/.env" in n for n in names)
    # 이미 깔린 설정(플러그인·Cursor·VS Code·Gemini)이 이 두 이름을 부른다 — 영구히 유지한다.
    assert "fin-checkup-mcp = fin_checkup.mcp.server:main" in entry_points
    assert "fin-checkup = fin_checkup.cli:main" in entry_points


def test_sdist_is_an_allowlist(dist):
    with tarfile.open(dist["sdist"]) as tf:
        members = [m for m in tf.getmembers() if m.isfile()]
    top = {m.name.split("/", 2)[1] for m in members}
    assert top <= SDIST_ALLOWED, f"sdist 허용 목록 밖: {sorted(top - SDIST_ALLOWED)}"
    assert all(m.name.split("/")[1] != "src" or "/src/fin_checkup/" in m.name for m in members)
    size = dist["sdist"].stat().st_size
    assert size < SDIST_MAX_BYTES, f"sdist {size:,}바이트 — graphify-out·tests·docs 가 다시 들어왔나"


def test_metadata_is_ready_for_pypi(metadata):
    assert metadata["License-Expression"] == "MIT"
    assert "LICENSE" in metadata.get_all("License-File", [])
    urls = {u.split(",", 1)[0].strip() for u in metadata.get_all("Project-URL", [])}
    assert {"Homepage", "Repository", "Documentation", "Issues", "Changelog"} <= urls
    assert "mcp" in metadata.get_all("Provides-Extra", [])
    assert metadata["Description-Content-Type"] == "text/markdown"
    assert metadata["Keywords"]
    classifiers = metadata.get_all("Classifier", [])
    # 측정 도구다 — "Topic :: Office/Business :: Financial :: Investment" 는 쓰지 않는다.
    assert not any(c.endswith(":: Investment") for c in classifiers)
    assert "Topic :: Office/Business :: Financial :: Accounting" in classifiers


def test_upload_guard_stays_until_pypi_publishing_is_set_up():
    """업로드는 되돌릴 수 없다. 오너가 pypi.org 에서 pending publisher 를 등록하고 게시 워크플로가 들어오는
    PR(backend/REPORT.md §2.2 P2)에서 이 분류자와 이 테스트를 함께 뺀다."""
    assert "Private :: Do Not Upload" in PROJECT["classifiers"]


def test_long_description_has_no_relative_links(metadata):
    body = metadata.get_payload()
    assert body.strip(), "긴 설명이 비었다"
    assert pypi_readme.relative_links(body) == []
    assert "<picture>" not in body


def test_pypi_readme_is_in_sync():
    have = (ROOT / "README.pypi.md").read_text(encoding="utf-8")
    assert have == pypi_readme.build(), (
        "README.pypi.md 가 README.md·버전과 어긋난다 — `uv run python scripts/pypi_readme.py` 로 다시 만든다"
    )


def test_pypi_readme_rewrites_relative_paths_to_the_version_tag():
    text = '[a](docs/x.md#y) ![b](docs/i.png) <img src="./docs/c.gif"> [c](https://e.x/) [d](#top)'
    out = pypi_readme.render(text, "9.9.9")
    blob = "https://github.com/younghwan91/fin-checkup/blob/v9.9.9/"
    raw = "https://raw.githubusercontent.com/younghwan91/fin-checkup/v9.9.9/"
    assert f"]({blob}docs/x.md#y)" in out
    assert f"]({raw}docs/i.png)" in out
    assert f'src="{raw}docs/c.gif"' in out
    assert "](https://e.x/)" in out and "](#top)" in out
    pic = '<picture><source srcset="d.png"><img src="l.png" alt="x"></picture>'
    one = raw.replace("9.9.9", "1.0.0")
    assert pypi_readme.render(pic, "1.0.0").endswith(f'<img src="{one}l.png" alt="x">')


def test_classifier_pythons_match_ci_matrix():
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    matrix = set(ci["jobs"]["test"]["strategy"]["matrix"]["python-version"])
    declared = {
        c.rsplit(" :: ", 1)[1]
        for c in PROJECT["classifiers"]
        if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c)
    }
    assert declared == matrix
    assert PROJECT["requires-python"] == f">={min(matrix, key=lambda v: tuple(map(int, v.split('.'))))}"


def test_mcp_extra_is_capped_below_the_next_major():
    """mcp SDK 는 메이저가 바뀔 때 import 경로가 바뀐 전례가 있다 — 잠금 없이 까는 uvx 사용자가 다음 메이저를
    받으면 서버가 뜨지 않는다. 설치 카나리(canary.yml)가 같은 범위로 매일 확인한다."""
    assert PROJECT["optional-dependencies"]["mcp"] == ["mcp>=2.3.0,<3"]


def test_build_backend_supports_license_expressions():
    """`license = "MIT"` 문자열(PEP 639)은 hatchling 1.27 부터 읽는다."""
    assert PYPROJECT["build-system"]["requires"] == ["hatchling>=1.27"]
    assert PROJECT["license"] == "MIT" and PROJECT["license-files"] == ["LICENSE"]


def test_readme_generator_runs_without_project_dependencies():
    """CI 는 의존성 설치 전에 `--check` 를 돌린다 — 표준 라이브러리만 써야 한다."""
    out = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts" / "pypi_readme.py"), "--check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert out.returncode == 0, out.stderr


def _workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def test_ci_builds_checks_and_installs_without_the_lock():
    steps = _workflow("ci.yml")["jobs"]["package"]["steps"]
    runs = "\n".join(s.get("run") or "" for s in steps)
    for needle in (
        "scripts/pypi_readme.py --check",
        "uv build --no-sources",
        "twine check --strict",
        "uv pip install",
        "scripts/mcp_smoke.py",
    ):
        assert needle in runs, needle
    assert "--frozen" not in runs and "uv sync" not in runs, "잠금 없는 설치를 보는 잡이다"


def test_canary_runs_the_documented_command_daily_on_three_oses():
    wf = _workflow("canary.yml")
    on = wf[True] if True in wf else wf["on"]  # yaml 1.1 은 `on` 을 True 로 읽는다
    assert "schedule" in on and "workflow_dispatch" in on
    job = wf["jobs"]["documented-install"]
    assert set(job["strategy"]["matrix"]["os"]) == {"ubuntu-latest", "windows-latest", "macos-latest"}
    assert job["strategy"]["fail-fast"] is False
    runs = "\n".join(s.get("run") or "" for s in job["steps"])
    # 명령은 손으로 옮기지 않는다 — 플러그인 설정을 그대로 읽는다.
    assert "--config plugins/fin-checkup/.mcp.json" in runs and "--diagnose 005930" in runs
    assert "git+https://" not in runs
    (setup_uv,) = [s for s in job["steps"] if str(s.get("uses", "")).startswith("astral-sh/setup-uv")]
    assert setup_uv["with"]["enable-cache"] is False, "처음 설치하는 사람처럼 빈 캐시로 받는다"


def test_smoke_reads_the_documented_command_and_the_declared_tools():
    spec = importlib.util.spec_from_file_location("mcp_smoke", ROOT / "scripts" / "mcp_smoke.py")
    smoke = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(smoke)
    from fin_checkup.mcp import guide

    plugin = ROOT / "plugins" / "fin-checkup" / ".mcp.json"
    assert smoke.command_from_config(plugin) == ["uvx", *guide.MCP_ARGS]
    assert len(smoke.declared_tools()) == 8
    env = smoke.keyless_env("/x")
    assert not any(k.startswith(("DART_", "UV_", "VIRTUAL_ENV")) for k in env)
    assert env["FIN_CHECKUP_MCP_CACHE_DIR"] == "off"
