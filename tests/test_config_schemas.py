"""설정 클래스(`McpSettings`·`Settings`)와 MCP 결과 조각의 모양(`mcp.schemas`).

- MCP 환경변수는 `McpSettings.from_env` 한 곳에서, 부를 때마다 읽는다(import 때 고정하지 않는다).
- `local` 모드 DB 위치가 작업 폴더 `.env`·사용자 설정 파일의 `FIN_CHECKUP_DB_PATH` 를 따른다(전에는 무시했다).
- 키 없는 `checkup` 이 `FIN_CHECKUP_MCP_CACHE_DIR=off` 를 지킨다(전에는 작업 폴더에 'off' 폴더를 만들었다).
- TypedDict 선언의 키·순서가 실제 도구 결과와 같다 — 직렬화는 바뀌지 않았고, 선언이 어긋나면 여기서 잡는다.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest
import respx

from fin_checkup.cli import main
from fin_checkup.config import Settings, settings
from fin_checkup.fiscal import MISS_TTL_DAYS, MISS_TTL_SEASON_DAYS, miss_ttl_days
from fin_checkup.mcp import core
from fin_checkup.mcp.client import LocalSource, SiteSource, source_from_env
from fin_checkup.mcp.schemas import (
    CompanyBrief,
    DeltaView,
    DisclosureView,
    GroupView,
    HeadlineView,
    MetricView,
    PeerView,
    SearchHit,
    SignalView,
)
from fin_checkup.mcp.settings import DEFAULT_BASE_URL, DEFAULT_TTL_SECONDS, McpSettings

FIXTURES = Path(__file__).parent / "fixtures" / "mcp"
BASE = "https://fin.example.test/fin-checkup/"
ROUTES = {
    "search-index.json": "search-index.json",
    "build.json": "build.json",
    "data/disclosures.json": "disclosures.json",
    "api/c/005930.json": "api_c_005930.json",
    "api/c/105560.json": "api_c_105560.json",
}


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def site():
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        for path, name in ROUTES.items():
            router.get(path, name=path).mock(return_value=httpx.Response(200, json=fixture(name)))
        router.get(url__regex=r".*").mock(return_value=httpx.Response(404))
        yield router


# ── McpSettings ───────────────────────────────────────────────────


def test_mcp_settings_defaults_match_the_documented_ones():
    s = McpSettings.from_env({})
    assert s == McpSettings()
    assert s.source == "" and s.db_path == ""
    assert s.base_url == DEFAULT_BASE_URL == "https://younghwan91.github.io/fin-checkup/"
    assert s.ttl == DEFAULT_TTL_SECONDS == 600.0
    assert not s.disk_cache_off
    assert s.site_cache_dir == s.cache_root() == Path.home() / ".cache" / "fin-checkup-mcp"


def test_mcp_settings_read_every_variable_and_treat_empty_as_unset(tmp_path):
    s = McpSettings.from_env(
        {
            "FIN_CHECKUP_MCP_SOURCE": " Local ",
            "FIN_CHECKUP_MCP_BASE_URL": "https://mirror.example.test/",
            "FIN_CHECKUP_MCP_CACHE_DIR": str(tmp_path / "c"),
            "FIN_CHECKUP_MCP_TTL": "60",
            "FIN_CHECKUP_DB_PATH": "/x/main.duckdb",
            "XDG_CACHE_HOME": str(tmp_path / "xdg"),
        }
    )
    assert s.source == "local" and s.base_url == "https://mirror.example.test/"
    assert s.ttl == 60.0 and s.db_path == "/x/main.duckdb"
    assert s.site_cache_dir == tmp_path / "c"
    empty = McpSettings.from_env(dict.fromkeys(("FIN_CHECKUP_MCP_BASE_URL", "FIN_CHECKUP_MCP_TTL"), ""))
    assert empty.base_url == DEFAULT_BASE_URL and empty.ttl == DEFAULT_TTL_SECONDS


def test_cache_dir_off_keeps_a_root_for_the_personal_dart_cache(tmp_path):
    s = McpSettings.from_env({"FIN_CHECKUP_MCP_CACHE_DIR": " OFF ", "XDG_CACHE_HOME": str(tmp_path)})
    assert s.disk_cache_off and s.site_cache_dir is None
    assert s.cache_root() == tmp_path / "fin-checkup-mcp"


def test_mcp_settings_are_read_at_call_time(monkeypatch):
    monkeypatch.setenv("FIN_CHECKUP_MCP_BASE_URL", "https://later.example.test/")
    assert McpSettings.from_env().base_url == "https://later.example.test/"
    monkeypatch.delenv("FIN_CHECKUP_MCP_BASE_URL")
    assert McpSettings.from_env().base_url == DEFAULT_BASE_URL


# ── FIN_CHECKUP_DB_PATH (local 모드) ───────────────────────────────


def test_local_mode_db_path_follows_the_dotenv_file_like_the_cli(tmp_path, monkeypatch):
    """CLI 는 `.env` 의 FIN_CHECKUP_DB_PATH 를 읽는데 MCP local 모드는 무시하고 data/ 를 열었다."""
    db = tmp_path / "from-dotenv.duckdb"
    (tmp_path / ".env").write_text(f'FIN_CHECKUP_DB_PATH="{db}"\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FIN_CHECKUP_DB_PATH", raising=False)
    src = source_from_env({"FIN_CHECKUP_MCP_SOURCE": "local"})
    assert isinstance(src, LocalSource) and src.db_path == db


def test_local_mode_db_path_precedence(tmp_path, monkeypatch):
    explicit = Settings(_env_file=None, fin_checkup_db_path=tmp_path / "settings.duckdb")
    src = source_from_env({"FIN_CHECKUP_MCP_SOURCE": "local"}, settings=explicit)
    assert isinstance(src, LocalSource) and src.db_path == tmp_path / "settings.duckdb"
    # 환경변수가 설정 파일보다 앞선다.
    monkeypatch.setenv("FIN_CHECKUP_MCP_SOURCE", "local")
    monkeypatch.setenv("FIN_CHECKUP_DB_PATH", str(tmp_path / "env.duckdb"))
    src = source_from_env(settings=explicit)
    assert isinstance(src, LocalSource) and src.db_path == tmp_path / "env.duckdb"


def test_live_mode_keeps_its_own_cache_and_not_the_cli_db(tmp_path):
    key = Settings(_env_file=None, dart_api_key="k" * 40, fin_checkup_db_path=tmp_path / "cli.duckdb")
    src = source_from_env({"FIN_CHECKUP_MCP_CACHE_DIR": str(tmp_path)}, settings=key)
    assert src.mode == "site+dart" and Path(src.db_path) == tmp_path / "dart.duckdb"


# ── 키 없는 checkup 의 디스크 캐시 ────────────────────────────────


def test_keyless_checkup_honours_cache_dir_off(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "dart_api_key", "")
    monkeypatch.setattr(settings, "fin_checkup_db_path", tmp_path / "cache.duckdb")
    monkeypatch.setenv("FIN_CHECKUP_MCP_BASE_URL", BASE)
    monkeypatch.setenv("FIN_CHECKUP_MCP_CACHE_DIR", "off")
    monkeypatch.chdir(tmp_path)
    with respx.mock(assert_all_called=False) as router:
        for path, name in ROUTES.items():
            router.get(BASE + path).mock(return_value=httpx.Response(200, json=fixture(name)))
        router.get(url__startswith=BASE).mock(return_value=httpx.Response(404))
        assert main(["checkup", "005930"]) == 0
    assert not (tmp_path / "off").exists()


# ── Settings ─────────────────────────────────────────────────────


def test_settings_miss_ttl_defaults_come_from_fiscal():
    """`Settings` 와 `fiscal.miss_ttl_days()` 의 기본값이 같은 상수다 (전에는 30·3 을 두 곳에 적었다)."""
    assert Settings.model_fields["miss_ttl_days"].default == MISS_TTL_DAYS == 30
    assert Settings.model_fields["miss_ttl_season_days"].default == MISS_TTL_SEASON_DAYS == 3
    assert miss_ttl_days(date(2026, 6, 1)) == MISS_TTL_DAYS
    assert miss_ttl_days(date(2026, 4, 10)) == MISS_TTL_SEASON_DAYS


# ── MCP 결과 조각의 모양 ──────────────────────────────────────────


def keys(cls) -> list[str]:
    return list(cls.__annotations__)


async def test_typed_dicts_match_the_payloads_key_for_key(site):
    src = SiteSource(BASE, cache_dir=None)
    try:
        found = await core.search_companies(src, "삼성")
        assert found["results"]
        for row in found["results"]:
            assert list(row) == keys(SearchHit)

        out = await core.diagnose_company(src, "005930")
        assert out["status"] == "ok" and out["metrics"]
        for m in out["metrics"]:
            assert list(m) == keys(MetricView), m["key"]
            assert list(m["signal"]) == keys(SignalView)
            if m["peer"] is not None:
                assert list(m["peer"]) == keys(PeerView)
            if m["delta"] is not None:
                assert list(m["delta"]) == keys(DeltaView)
            assert list(m["headline"]) == keys(HeadlineView)
        for g in out["groups"]:
            assert list(g) == keys(GroupView)
        assert any(m["peer"] for m in out["metrics"]) and any(m["delta"] for m in out["metrics"])
        assert out["recent_risk_disclosures"]
        for item in out["recent_risk_disclosures"]:
            assert list(item) == keys(DisclosureView)

        recent = await core.recent_risk_disclosures(src, "삼성전자")
        assert list(recent["company"]) == keys(CompanyBrief)
        for item in recent["items"]:
            assert list(item) == keys(DisclosureView)
    finally:
        await src.aclose()
