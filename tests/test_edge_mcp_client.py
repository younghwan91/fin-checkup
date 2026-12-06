"""MCP 데이터 출처 경계값 — 타임아웃·HTTP 오류·JSON 아닌 응답, 예전 사본, 망가진 디스크 캐시, 환경변수.

기대값은 `mcp/client.py` 를 읽고 정했다. HTTP 는 respx 로 막는다(네트워크 없음). 사본이 없으면
SourceError(값을 지어내지 않는다), 있으면 stale 로 표시한 사본, 404 는 늘 NotFound 다.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from fin_checkup.config import Settings
from fin_checkup.mcp.client import (
    LocalSource,
    NotFound,
    SiteSource,
    SourceError,
    source_from_env,
)
from fin_checkup.mcp.settings import McpSettings
from fin_checkup.storage import CacheLocked

BASE = "https://fin.example.test/fin-checkup/"


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


# ── 사본이 없을 때: 지어내지 않는다 ─────────────────────────────────────


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (httpx.ReadTimeout("slow"), "ReadTimeout"),
        (httpx.ConnectTimeout("slow"), "ConnectTimeout"),
        (httpx.Response(500), "HTTP 500"),
        (httpx.Response(200, text="<html>not json</html>"), "JSON 이 아닌 응답"),
    ],
)
async def test_failure_without_a_copy_is_a_source_error_naming_the_cause(reply, reason):
    with respx.mock(base_url=BASE) as router:
        router.get("build.json").mock(side_effect=[reply])
        src = SiteSource(BASE, cache_dir=None)
        with pytest.raises(SourceError) as err:
            await src.build_info()
        await src.aclose()
    assert reason in str(err.value)
    assert not isinstance(err.value, NotFound)
    assert "추정해 채우지 않습니다" in str(err.value)


# ── 사본이 있을 때: stale 로 알리고 쓴다 ────────────────────────────────


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(200, text="oops"), httpx.ReadTimeout("slow")],
)
async def test_failure_after_expiry_serves_the_old_copy_marked_stale(failure):
    clock = Clock()
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(side_effect=[httpx.Response(200, json={"v": 1}), failure])
        src = SiteSource(BASE, cache_dir=None, ttl=10, clock=clock)
        await src.build_info()
        clock.now += 11
        again = await src.build_info()
        await src.aclose()
    assert route.call_count == 2
    assert again.stale is True
    assert again.data == {"v": 1}
    assert again.fetched_at == 1_000_000.0, "예전 사본의 받은 시각을 그대로 알린다"


async def test_not_found_wins_over_an_old_copy():
    clock = Clock()
    with respx.mock(base_url=BASE) as router:
        router.get("build.json").mock(side_effect=[httpx.Response(200, json={"v": 1}), httpx.Response(404)])
        src = SiteSource(BASE, cache_dir=None, ttl=10, clock=clock)
        await src.build_info()
        clock.now += 11
        with pytest.raises(NotFound):
            await src.build_info()
        await src.aclose()


async def test_copy_within_ttl_is_served_without_a_request():
    clock = Clock()
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(return_value=httpx.Response(200, json={"v": 1}))
        src = SiteSource(BASE, cache_dir=None, ttl=10, clock=clock)
        await src.build_info()
        clock.now += 9.999
        cached = await src.build_info()
        await src.aclose()
    assert route.call_count == 1
    assert cached.stale is False and cached.data == {"v": 1}


# ── 디스크 캐시 입출력 실패 ─────────────────────────────────────────────


ELSEWHERE = {"url": "https://elsewhere.test/build.json", "data": {"v": 0}, "fetched_at": 0}


@pytest.mark.parametrize("content", ["{not json", json.dumps(ELSEWHERE)])
async def test_unusable_disk_copy_is_ignored_and_replaced(tmp_path, content):
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(return_value=httpx.Response(200, json={"v": 2}))
        src = SiteSource(BASE, cache_dir=tmp_path)
        url = src.url_for("build.json")
        path = src._disk_path(url)
        path.write_text(content, encoding="utf-8")
        fetched = await src.build_info()
        await src.aclose()
    assert route.call_count == 1
    assert fetched.data == {"v": 2} and fetched.stale is False
    assert json.loads(path.read_text(encoding="utf-8"))["url"] == url


async def test_unwritable_disk_cache_does_not_break_the_lookup(tmp_path):
    not_a_dir = tmp_path / "cache-file"
    not_a_dir.write_text("x", encoding="utf-8")
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(return_value=httpx.Response(200, json={"v": 3}))
        src = SiteSource(BASE, cache_dir=not_a_dir)
        first = await src.build_info()
        second = await src.build_info()
        await src.aclose()
    assert first.data == second.data == {"v": 3}
    assert route.call_count == 1, "메모리 캐시는 그대로 동작한다"
    assert not_a_dir.read_text(encoding="utf-8") == "x"


# ── 주소 · 환경변수 ─────────────────────────────────────────────────────


def test_base_url_gets_a_trailing_slash_and_paths_lose_their_leading_one():
    src = SiteSource("https://x.test/a")
    assert src.base_url == "https://x.test/a/"
    assert src.url_for("/build.json") == "https://x.test/a/build.json"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"FIN_CHECKUP_MCP_CACHE_DIR": "/srv/cache"}, Path("/srv/cache")),
        ({"FIN_CHECKUP_MCP_CACHE_DIR": "~/c"}, Path.home() / "c"),
        ({"XDG_CACHE_HOME": "/xdg"}, Path("/xdg") / "fin-checkup-mcp"),
        ({}, Path.home() / ".cache" / "fin-checkup-mcp"),
    ],
)
def test_cache_root_order(env, expected):
    assert McpSettings.from_env(env).cache_root() == expected


def test_site_mode_reads_ttl_and_disk_switch_from_env():
    src = source_from_env(
        {"FIN_CHECKUP_MCP_SOURCE": "site", "FIN_CHECKUP_MCP_TTL": "5", "FIN_CHECKUP_MCP_CACHE_DIR": "OFF"}
    )
    assert isinstance(src, SiteSource)
    assert src.ttl == 5.0
    assert src.cache_dir is None


def test_source_choice_ignores_case_and_spaces(monkeypatch):
    # 로컬 모드의 DB 위치는 설정 파일(.env·사용자 설정)도 본다(#190) — 개발 PC 의 설정에 흔들리지 않게 비운다.
    monkeypatch.delenv("FIN_CHECKUP_DB_PATH", raising=False)
    settings = Settings(_env_file=None, dart_api_key="")
    src = source_from_env({"FIN_CHECKUP_MCP_SOURCE": "  LOCAL "}, settings=settings)
    assert isinstance(src, LocalSource)
    assert src.db_path == Path("data/fin_checkup.duckdb")


def test_non_numeric_ttl_is_rejected():
    with pytest.raises(ValueError):
        source_from_env({"FIN_CHECKUP_MCP_SOURCE": "site", "FIN_CHECKUP_MCP_TTL": "ten minutes"})


# ── 로컬 DB ─────────────────────────────────────────────────────────────


async def test_local_db_that_cannot_be_opened_is_a_source_error_with_the_cause(tmp_path, monkeypatch):
    db = tmp_path / "busy.duckdb"
    db.write_bytes(b"")

    def busy(*_args, **_kwargs):
        raise CacheLocked("busy")

    monkeypatch.setattr("fin_checkup.storage.Cache", busy)
    src = LocalSource(db)
    with pytest.raises(SourceError) as err:
        await src.build_info()
    await src.aclose()
    assert "(CacheLocked)" in str(err.value)
    assert isinstance(err.value.__cause__, CacheLocked)


async def test_local_mode_has_no_disclosure_feed():
    src = LocalSource("/nonexistent/fin.duckdb")
    with pytest.raises(NotFound):
        await src.disclosures()
    await src.aclose()
