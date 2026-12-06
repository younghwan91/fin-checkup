"""`examples/compare_signals.mjs` 가 Python 예제와 같은 규칙으로 같은 표를 내는지 (#66).

같은 로컬 빌드를 두 예제에 주고 출력이 글자 하나까지 같은지 본다 — 지표 순서(순위 없음), 없는 값은
"값 없음"(0 아님), 업종이 달라 경계값이 다르면 둘 다, 끝에 출처와 disclaimer. Python 예제의 규칙이 바뀌면
JS 예제도 따라 바뀌어야 통과한다. node 가 없으면 건너뛴다(GitHub 러너에는 있다).
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from hub_seed import seed_site_cache

from fin_checkup.site.build import build_site
from fin_checkup.storage import Cache

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "examples" / "compare_signals.mjs"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node 가 없다")


def _python_example():
    spec = importlib.util.spec_from_file_location("compare_signals", ROOT / "examples" / "compare_signals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def site(tmp_path) -> Path:
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        out = tmp_path / "out"
        await build_site(cache, out, 2024, built_on=date(2026, 11, 21))
    return out


def _node(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [NODE, str(JS), *args], capture_output=True, text=True, encoding="utf-8", timeout=60
    )


async def test_js_output_matches_the_python_example(site, capsys):
    assert _python_example().main(["005930", "105560", "--base", str(site)]) == 0
    expected = capsys.readouterr().out
    result = _node("005930", "105560", "--base", str(site))
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected


async def test_js_unknown_stock_code_exits_with_a_message(site):
    result = _node("005930", "999999", "--base", str(site))
    assert result.returncode != 0
    assert "999999" in result.stderr and "Error" not in result.stderr  # 스택 트레이스 대신 한 줄 안내


async def test_js_missing_base_folder_exits_with_a_message(tmp_path):
    result = _node("005930", "000660", "--base", str(tmp_path / "nope"))
    assert result.returncode != 0
    assert "파일을 읽지 못했습니다" in result.stderr and "    at " not in result.stderr
