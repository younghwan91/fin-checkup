"""CI 워크플로 가드 — 브라우저 테스트가 CI 에서 실제로 돈다.

ci.yml 이 Chromium 을 깔지 않아 `site_browser.chromium()` 을 쓰는 테스트(카드 높이·검색·공유 등)가
CI 에서 전부 건너뛰었다. 초록은 "검사했다" 가 아니라 "건너뛰었다" 였다. 이제 CI 에선 건너뛰면 실패하고,
ci.yml 은 pytest 전에 Chromium 을 깐다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from site_browser import unavailable

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _workflow() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


def _triggers(doc: dict) -> dict:
    # PyYAML 은 `on:` 키를 True 로 읽는다.
    return doc.get("on") or doc.get(True) or {}


def test_test_job_installs_chromium_before_pytest() -> None:
    steps = [s.get("run", "") for s in _workflow()["jobs"]["test"]["steps"]]
    install = next(i for i, run in enumerate(steps) if "playwright install --with-deps chromium" in run)
    pytest_step = next(i for i, run in enumerate(steps) if run.strip().startswith("uv run pytest"))
    assert install < pytest_step


def test_ci_runs_for_develop_too() -> None:
    """필수 검사 뒤의 워크플로는 develop 대상 PR·push 에서도 돌아야 한다 (안 돌면 PR 이 영영 기다린다)."""
    on = _triggers(_workflow())
    for event in ("pull_request", "push"):
        assert event in on, event
        branches = (on[event] or {}).get("branches")
        assert branches is None or "develop" in branches, (event, branches)


def test_browser_unavailable_fails_in_ci(monkeypatch) -> None:
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="건너뛸 수 없다"):
        unavailable("Chromium 없음")


def test_browser_unavailable_skips_locally(monkeypatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(pytest.skip.Exception):
        unavailable("Chromium 없음")


def test_site_font_stack_names_the_korean_font_ci_installs() -> None:
    """CI 는 fonts-noto-cjk(Noto Sans CJK KR)를 깔지만, `playwright install --with-deps` 가 함께 까는
    WenQuanYi Zen Hei(중국어 글꼴)가 fontconfig 의 한글 대체 글꼴로 뽑혔다. 글꼴 목록에 Noto Sans CJK KR 이
    없으면 브라우저 테스트가 한국어 글꼴이 아닌 넓은 대체 글꼴로 재서 카드가 600px 을 넘었다(612~640px).
    Noto CJK 가 깔린 리눅스 방문자도 같은 대체 글꼴을 본다."""
    css = (ROOT / "src" / "fin_checkup" / "site" / "static" / "site.css").read_text(encoding="utf-8")
    body = css[css.index("body {") :]
    stack = body[body.index("font-family:") : body.index(";", body.index("font-family:"))]
    assert '"Noto Sans CJK KR"' in stack
    assert stack.index('"Noto Sans CJK KR"') < stack.index("system-ui")
