"""MCP 서버·키 없는 `checkup` 이 읽는 환경변수 — 여기 한 곳에서 타입을 붙여 읽는다.

`FIN_CHECKUP_MCP_SOURCE` · `FIN_CHECKUP_MCP_BASE_URL` · `FIN_CHECKUP_MCP_CACHE_DIR` · `FIN_CHECKUP_MCP_TTL` ·
`FIN_CHECKUP_DB_PATH` · `XDG_CACHE_HOME`. 뜻과 기본값은 `docs/agents.md` 의 설정 표.

`config.Settings` 에 넣지 않고 따로 둔 이유:
- `fin_checkup.config` 는 import 될 때 전역 `Settings()` 를 만들며 작업 폴더 `.env`·사용자 설정 파일을 읽는다. MCP 서버는
  그보다 먼저 `server.drop_unset_key()` 로 '비워 둠' 인 `DART_API_KEY` 를 지워야 한다. 그래서 `mcp.client` 가 import 때
  설정 파일을 읽지 않도록 이 모듈은 fin_checkup 의 다른 모듈을 부르지 않는다.
- 이 값들은 처음부터 프로세스 환경변수에서만 읽었다. `BaseSettings` 로 바꾸면 작업 폴더 `.env` 가 MCP 출처를 바꾸게 된다 —
  동작이 바뀌므로 하지 않는다. 호출자·테스트가 넘긴 사전(`env`)으로도 읽어야 해서 `BaseModel` + `from_env(env)` 로 둔다.
  부를 때마다 읽는다(import 때 고정하지 않는다 — 테스트의 `monkeypatch.setenv` 가 먹게).

예외 하나: `local` 모드의 DB 위치는 환경변수가 없으면 `config.Settings.fin_checkup_db_path`(작업 폴더 `.env`·사용자 설정
파일 포함)를 따른다 — CLI 와 같은 캐시를 가리키게 (`mcp.client.source_from_env`).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict

#: 공개 정적 사이트 — MCP·키 없는 `checkup` 의 기본 출처.
DEFAULT_BASE_URL = "https://younghwan91.github.io/fin-checkup/"
#: 사이트의 `Cache-Control: max-age=600` 과 같은 값.
DEFAULT_TTL_SECONDS = 600.0
#: `FIN_CHECKUP_MCP_CACHE_DIR` 이 이 값이면(대소문자·앞뒤 공백 무시) 디스크 캐시를 끈다 — 메모리만.
CACHE_OFF_VALUES = frozenset({"off", "none", "0"})


class McpSettings(BaseModel):
    """MCP 출처 설정. 빈 문자열 환경변수는 없는 것으로 친다(기본값)."""

    model_config = ConfigDict(frozen=True)

    #: `FIN_CHECKUP_MCP_SOURCE` — 소문자·공백 제거. '' · `site` · `dart` · `local`.
    source: str = ""
    #: `FIN_CHECKUP_MCP_BASE_URL`.
    base_url: str = DEFAULT_BASE_URL
    #: `FIN_CHECKUP_MCP_CACHE_DIR` 원문. 비우면 기본 위치, `off` 면 디스크 캐시를 끈다.
    cache_dir: str = ""
    #: `FIN_CHECKUP_MCP_TTL` (초).
    ttl: float = DEFAULT_TTL_SECONDS
    #: `FIN_CHECKUP_DB_PATH` — 환경변수에 있을 때만. 비면 출처마다 기본값(`mcp.client.source_from_env`).
    db_path: str = ""
    #: `XDG_CACHE_HOME` — 기본 캐시 위치의 바탕.
    xdg_cache_home: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> McpSettings:
        """`env`(기본: 지금의 `os.environ`)에서 읽는다.

        Args:
            env: 읽을 환경변수 사전. None 이면 `os.environ`.

        Returns:
            빈 값은 기본값으로 채운 설정.

        Raises:
            ValueError: `FIN_CHECKUP_MCP_TTL` 이 숫자로 읽히지 않을 때.
        """
        env = os.environ if env is None else env
        raw_ttl = env.get("FIN_CHECKUP_MCP_TTL") or DEFAULT_TTL_SECONDS
        try:
            ttl = float(raw_ttl)
        except ValueError:
            raise ValueError(f"FIN_CHECKUP_MCP_TTL 은 초 단위 숫자여야 합니다: {raw_ttl!r}") from None
        return cls(
            source=(env.get("FIN_CHECKUP_MCP_SOURCE") or "").strip().lower(),
            base_url=env.get("FIN_CHECKUP_MCP_BASE_URL") or DEFAULT_BASE_URL,
            cache_dir=env.get("FIN_CHECKUP_MCP_CACHE_DIR") or "",
            ttl=ttl,
            db_path=env.get("FIN_CHECKUP_DB_PATH") or "",
            xdg_cache_home=env.get("XDG_CACHE_HOME") or "",
        )

    @property
    def disk_cache_off(self) -> bool:
        """디스크 캐시를 껐는가.

        Returns:
            `cache_dir` 가 `CACHE_OFF_VALUES` 중 하나(대소문자·앞뒤 공백 무시)면 True.
        """
        return self.cache_dir.strip().lower() in CACHE_OFF_VALUES

    def cache_root(self) -> Path:
        """디스크 캐시 폴더. 꺼져 있어도 경로는 준다 — 개인 DART 캐시(`dart.duckdb`)는 늘 그 아래에 둔다.

        Returns:
            `cache_dir` 가 있고 꺼져 있지 않으면 그 경로, 아니면 `$XDG_CACHE_HOME`(없으면 ~/.cache)/fin-checkup-mcp.
        """
        if self.cache_dir and not self.disk_cache_off:
            return Path(self.cache_dir).expanduser()
        return Path(self.xdg_cache_home or Path.home() / ".cache") / "fin-checkup-mcp"

    @property
    def site_cache_dir(self) -> Path | None:
        """사이트 JSON 의 디스크 캐시 위치. 꺼져 있으면 None(메모리만).

        Returns:
            `cache_root()` 또는 None.
        """
        return None if self.disk_cache_off else self.cache_root()
