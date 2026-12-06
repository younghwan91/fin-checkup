from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

from fin_checkup.fiscal import MISS_TTL_DAYS, MISS_TTL_SEASON_DAYS


class Settings(BaseSettings):
    """환경변수 > 작업 폴더 `.env` > 사용자 설정 파일(`onboarding.user_env_file()`) 순으로 읽는다.

    사용자 설정 파일은 `cli setup` 이 인증키를 넣는 곳이다 — 저장소 없이 `uvx` 로 띄운 MCP 서버처럼
    작업 폴더가 정해지지 않은 프로세스도 같은 키를 읽게. 파일 목록은 만들 때마다 다시 계산한다
    (테스트가 위치를 바꿀 수 있게).
    `Settings(_env_file=None, ...)` 처럼 직접 주면 그것을 쓴다.

    여기 없는 환경변수:
    - MCP 출처(`FIN_CHECKUP_MCP_*`)는 `mcp.settings.McpSettings` — 이 모듈은 import 때 전역 `settings`
      를 만들며 설정 파일을 읽으므로, MCP 서버가 `DART_API_KEY` 를 정리하기 전에 읽지 않게 따로 뒀다.
    - 설정 파일 위치(`FIN_CHECKUP_CONFIG_DIR`·`APPDATA`·`XDG_CONFIG_HOME`)는 `onboarding.user_config_dir` —
      이 클래스가 읽을 파일을 정하는 값이라 이 클래스로 읽을 수 없다(닭과 달걀).
    - `GITHUB_ACTIONS`·`GITHUB_SHA` 는 실행 환경 표시라 그 자리(`cli`·`site.buildinfo`)에서 읽는다.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    def __init__(self, **values: Any) -> None:
        """설정을 읽는다. `_env_file` 을 주지 않으면 `onboarding.env_files()` 의 파일 목록을 쓴다.

        Args:
            **values: pydantic-settings 에 그대로 넘길 필드 값과 `_env_file` 같은 옵션.

        Raises:
            pydantic.ValidationError: 읽은 값이 필드 타입과 맞지 않을 때.
        """
        if "_env_file" not in values:
            from fin_checkup.onboarding import env_files

            values["_env_file"] = env_files()
        super().__init__(**values)

    dart_api_key: str = ""
    dart_base_url: str = "https://opendart.fss.or.kr/api"
    # 약관 제10조 일별 호출 허용량 대응 — 호출 간 최소 대기(초)
    dart_min_delay: float = 0.3
    dart_timeout: float = 30.0
    # 약관 제10조의 일별 호출 허용량. 실제 한도는 DART 홈페이지 공지를 따르며,
    # 여기 값은 우리 쪽에서 스스로 지키기 위한 기준선이다.
    dart_daily_quota: int = 20_000

    fin_checkup_db_path: Path = Path("data/fin_checkup.duckdb")
    # corp_code 매핑 갱신 주기(일)
    corp_code_ttl_days: int = 7
    # 빈 응답(fetch_misses)을 다시 묻지 않고 믿는 기간(일). 평소 / 사업보고서 시즌(3/20~4/30, fiscal.py).
    # 기본값은 fiscal.py 의 상수 하나 — `fiscal.miss_ttl_days()` 의 기본값과 어긋나지 않게.
    miss_ttl_days: int = MISS_TTL_DAYS
    miss_ttl_season_days: int = MISS_TTL_SEASON_DAYS

    # 위험 공시 알림 (Phase 1.5)
    telegram_bot_token: str = ""

    # SEC EDGAR (Phase 2) — SEC는 요청마다 연락처가 담긴 User-Agent를 요구한다.
    sec_user_agent: str = ""
    sec_base_url: str = "https://data.sec.gov"

    # 공유 카드·카드뉴스 PNG 에 쓸 한국어 글꼴(.ttf/.otf/.ttc). 비우면 시스템에서 찾는다
    # (`site/images/fonts.py` 의 후보 목록 → fc-list). 못 찾으면 PNG 를 만들지 않는다 — 두부(□) 대신.
    fin_checkup_font_regular: str = ""
    fin_checkup_font_bold: str = ""

    @property
    def has_api_key(self) -> bool:
        """DART 인증키가 비어 있지 않은지.

        Returns:
            공백을 뺀 `dart_api_key` 가 있으면 True.
        """
        return bool(self.dart_api_key.strip())

    @property
    def has_telegram(self) -> bool:
        """텔레그램 봇 토큰이 비어 있지 않은지.

        Returns:
            공백을 뺀 `telegram_bot_token` 이 있으면 True.
        """
        return bool(self.telegram_bot_token.strip())

    @property
    def has_sec_user_agent(self) -> bool:
        """SEC 가 요구하는 User-Agent(연락처)가 비어 있지 않은지.

        Returns:
            공백을 뺀 `sec_user_agent` 가 있으면 True.
        """
        return bool(self.sec_user_agent.strip())


settings = Settings()
