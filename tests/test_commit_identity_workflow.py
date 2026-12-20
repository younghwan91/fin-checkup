"""커밋 신원 가드(commit-identity.yml) — 포크 PR 로 병합된 외부 기여 커밋은 어느 이벤트에서든 통과한다.

git flow 에서 포크 PR 은 develop 에 squash 로 들어가고, 그 커밋은 release/x.y.z → main PR 범위에 다시
나온다. 가드가 push 이벤트에서만 "포크 PR 병합 커밋" 을 봐 주던 탓에 v0.3.0 릴리스 PR 이 #198(외부 기여)
커밋에 막혔다. 이 레포 브랜치에서 만든 허용 목록 밖 커밋은 여전히 막혀야 한다.

워크플로의 검사 스크립트를 그대로 꺼내 `${{ … }}` 만 채우고, 임시 git 저장소와 가짜 `gh` 로 돌린다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "commit-identity.yml"
OWNER = "48156556+younghwan91@users.noreply.github.com"
OUTSIDER = "163200059+someone@users.noreply.github.com"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="bash·git 필요"
)


def _step() -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return next(s for s in doc["jobs"]["check-identity"]["steps"] if "run" in s)


def _git(repo: Path, *args: str, email: str = OWNER) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": email,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    out = subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True)
    return out.stdout.strip()


def _run_guard(tmp_path: Path, *, event: str, outsider_from_fork: bool) -> subprocess.CompletedProcess[str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "outside contribution", email=OUTSIDER)
    outsider_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "chore(release): x")
    head = _git(repo, "rev-parse", "HEAD")

    # 가짜 gh: `gh api repos/<r>/commits/<sha>/pulls --jq …` 에 "포크 PR 로 병합된 PR 수" 를 답한다.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fork_sha = outsider_sha if outsider_from_fork else "none"
    gh = bin_dir / "gh"
    gh.write_text(
        f'#!/usr/bin/env bash\ncase "$2" in *"/commits/{fork_sha}/pulls") echo 1 ;; *) echo 0 ;; esac\n'
    )
    gh.chmod(0o755)

    step = _step()
    values = {
        "github.event_name": event,
        "github.event.pull_request.base.sha": base,
        "github.event.pull_request.head.sha": head,
        "github.ref_type": "branch",
        "github.event.repository.default_branch": "main",
        "github.event.before": base,
        "github.sha": head,
    }
    script = re.sub(r"\$\{\{\s*([^}]+?)\s*\}\}", lambda m: values[m.group(1)], step["run"])
    path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    env = {**os.environ, "PATH": path, "GIT_CONFIG_GLOBAL": os.devnull}
    env.update({k: v for k, v in step["env"].items() if "${{" not in str(v)})
    env.update({"REPO": "owner/repo", "FORK_PR": "false", "GH_TOKEN": "x"})
    return subprocess.run(["bash", "-c", script], cwd=repo, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("event", ["pull_request", "push"])
def test_fork_merged_commit_passes_in_same_repo_pr_and_push(tmp_path: Path, event: str) -> None:
    result = _run_guard(tmp_path, event=event, outsider_from_fork=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "외부 기여(포크 PR 병합)" in result.stdout


@pytest.mark.parametrize("event", ["pull_request", "push"])
def test_outside_email_made_on_this_repo_still_fails(tmp_path: Path, event: str) -> None:
    result = _run_guard(tmp_path, event=event, outsider_from_fork=False)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "허용되지 않은 이메일" in result.stdout
