# `src/fin_checkup/config.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

프로세스 전체가 공유하는 설정 객체(`Settings`)와 그 전역 인스턴스(`settings`)를 정의한다. 값의 출처는
환경변수 → 작업 폴더 `.env` → 사용자 설정 파일(`~/.config/fin-checkup/.env`, `FIN_CHECKUP_CONFIG_DIR`)
순이다. 하는 일은 "값을 읽어 타입을 맞춘다" 까지다.

일부러 하지 않는 것:

- 키를 검증하지 않는다. `has_api_key` 는 빈 문자열인지만 본다 — 실제 유효성은 `cli setup`(onboarding)이 DART 로 확인한다.
- 키를 쓰지 않는다. 파일에 쓰는 일은 `onboarding.update_env_file` 이 한다.
- `.env` 를 셸로 source 하지 않는다. CLAUDE.md 의 함정(따옴표 없는 공백이 든 `SEC_USER_AGENT`)은 pydantic-settings 의
  dotenv 파서가 읽기 때문에 이 모듈에서는 문제가 되지 않는다.

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `class Settings(BaseSettings)` | `config.py:9` | 설정 스키마. `model_config` 는 `env_file=".env"`, `utf-8`, `extra="ignore"` (`config.py:18-20`). |
| `Settings.__init__(**values)` | `config.py:22-27` | `_env_file` 를 주지 않으면 `onboarding.env_files()` 로 채운다. 지연 import 로 순환 참조를 피한다. 부작용: 파일 시스템 읽기(존재하지 않는 파일은 pydantic-settings 가 건너뛴다). 예외: 타입이 안 맞는 값이 있으면 `pydantic.ValidationError`. |
| `dart_api_key: str = ""` | `config.py:29` | OpenDART 인증키. |
| `dart_base_url` | `config.py:30` | 기본 `https://opendart.fss.or.kr/api`. |
| `dart_min_delay: float = 0.3` | `config.py:32` | 호출 사이 최소 대기(초). `DartClient._get_once` 가 성공 응답 뒤에 잔다. |
| `dart_timeout: float = 30.0` | `config.py:33` | httpx 타임아웃(초). |
| `dart_daily_quota: int = 20_000` | `config.py:36` | 일별 호출 허용량의 자체 기준선. `cli budget`, `cli disclosures` 가 쓴다. |
| `fin_checkup_db_path: Path` | `config.py:38` | 기본 `data/fin_checkup.duckdb` — **상대경로**. |
| `corp_code_ttl_days: int = 7` | `config.py:40` | corp_code·SEC 티커 매핑 갱신 주기(일). |
| `miss_ttl_days: int = 30`, `miss_ttl_season_days: int = 3` | `config.py:42-43` | 빈 응답 기록을 믿는 기간(평시/사업보고서 시즌). `CheckupService.miss_ttl` 이 쓴다. |
| `telegram_bot_token: str = ""` | `config.py:46` | 알림용. |
| `sec_user_agent: str = ""`, `sec_base_url` | `config.py:49-50` | SEC EDGAR. |
| `fin_checkup_font_regular/bold: str = ""` | `config.py:54-55` | 카드 PNG 글꼴 경로. |
| `has_api_key` / `has_telegram` / `has_sec_user_agent` | `config.py:57-67` | 앞뒤 공백을 뗀 값이 비어 있지 않은지. 부작용 없음. |
| `settings` | `config.py:70` | 모듈 import 시점에 만들어지는 전역 인스턴스. |

환경변수 이름은 필드 이름의 대문자형이다(`DART_API_KEY`, `FIN_CHECKUP_DB_PATH` …; pydantic-settings 기본은 대소문자 무시).

## 3. 데이터 흐름 명세

```mermaid
flowchart LR
  ENV[환경변수] --> S[Settings()]
  LOCAL[작업 폴더 .env] --> S
  USER["사용자 설정 파일<br/>onboarding.user_env_file()"] --> S
  S --> G["settings (전역, import 시 1회)"]
  G --> CLI[cli.py]
  G --> SVC[service.py 기본값]
  G --> DART[dart/client.py 기본값]
  G --> SEC[sec/client.py 기본값]
  G --> API[api/app.py]
  G --> APP[app.py · alerts/worker.py · site/images/fonts.py]
```

- 파일 우선순위: `onboarding.env_files()` 는 `(user_env_file(), Path(".env"))` 를 돌려준다(`onboarding.py:182-184`).
  pydantic-settings 는 뒤 파일이 앞 파일을 덮으므로 작업 폴더 `.env` 가 사용자 설정을 이긴다. 환경변수는 둘 다를 이긴다.
- `Settings(_env_file=None, ...)` 처럼 직접 주면 파일을 읽지 않는다 — 테스트 픽스처(`tests/conftest.py:15`)가 이 길로 키를 주입한다.
- 전역 `settings` 를 import 하는 모듈은 8곳이다(Grep: `service.py`, `app.py`, `cli.py`, `site/images/fonts.py`,
  `api/app.py`, `sec/client.py`, `alerts/worker.py`, `dart/client.py`). 클라이언트·서비스는 `settings` 인자를 받으면 그것을,
  없으면 전역을 쓴다(`dart/client.py:134`, `sec/client.py:53`, `service.py:64`).
- 단위: 지연·타임아웃은 초, TTL 은 일, 허용량은 건수.

## 4. 제어 흐름과 예외 경로

- 파일이 없으면 조용히 건너뛴다(오류 아님) — 키 없는 상태가 정상 경로다(`cmd_checkup` 은 키가 없으면 공개 사이트로 간다, `cli.py:122-123`).
- 타입이 맞지 않는 값(예: `DART_TIMEOUT=abc`)은 `Settings()` 에서 `ValidationError` 다. 전역 인스턴스가 import 시점에
  만들어지므로(`config.py:70`) 이 예외는 `fin_checkup.config` 를 import 하는 모든 진입점에서 트레이스백으로 나온다.
- 모르는 키는 `extra="ignore"` 로 버린다.

## 5. 불변식과 가정

- 상대경로 `data/fin_checkup.duckdb` 와 `.env` 는 **현재 디렉터리 기준**이다. 실데이터로 돌릴 땐 저장소 루트에서 실행해야 한다(CLAUDE.md 환경 함정).
- 전역 `settings` 는 import 시점의 cwd·환경으로 한 번만 만들어진다. 이후 `FIN_CHECKUP_CONFIG_DIR` 을 바꿔도 전역은 그대로다 —
  "파일 목록은 만들 때마다 다시 계산" (`config.py:13-14`)은 **새 인스턴스**에 대한 말이다.
- 인증키 값은 이 모듈 어디에서도 출력·로그되지 않는다(`__repr__` 재정의는 없다 — pydantic 기본 repr 은 필드 값을 그대로 찍는다. 아래 소견 참고).

## 6. 리뷰 소견

**[Low] 설정 파일에 잘못된 값이 하나 있으면 `fin-checkup setup` 도 못 돈다** — `config.py:70`, `cli.py:30`.
`cli.py` 는 맨 위에서 전역 `settings` 를 import 하므로, 예컨대 사용자 설정 파일에 `DART_MIN_DELAY=0.3초` 같은 값이 들어가면
설정을 고치는 도구인 `setup` 까지 `ValidationError` 트레이스백으로 죽는다. 제안: `cli.main` 에서 `ValidationError` 를 잡아
"어느 파일의 어느 키가 잘못됐는지"(`onboarding.env_files()` 경로)를 알려 주거나, `cmd_setup --check` 만이라도 전역 설정 없이
돌게 지연 import 로 바꾼다.

**[Low] `extra="ignore"` 가 오타를 삼킨다** — `config.py:19`. `DART_APIKEY` 처럼 잘못 적은 키는 아무 경고 없이 무시되고
`has_api_key` 가 False 가 되어 키 없는 경로(공개 사이트)로 조용히 간다. `onboarding` 의 `--check` 에 "알려진 키가 아닌 항목"
경고를 하나 두면 원인을 찾기 쉽다. (다른 도구와 `.env` 를 공유하는 사용 형태라 `forbid` 로 바꾸는 것은 권하지 않는다.)

**[Low] `has_*` 는 strip 한 값을 보지만, 실제로 보내는 값은 strip 하지 않는다** — `config.py:58-67`, `dart/client.py:177`,
`sec/client.py:60`. 환경변수로 `DART_API_KEY="xxxx "` 처럼 끝 공백이 들어오면 `has_api_key` 는 True 인데 DART 에는 공백 붙은
키가 가서 010(미등록 키)으로 실패한다. 필드에 `field_validator(..., mode="before")` 로 strip 을 걸면 양쪽이 일치한다.

**[Low] 기본 repr 이 비밀값을 찍는다** — `config.py:29,46`. `print(settings)`·디버거·예외 로컬 덤프에 `dart_api_key`,
`telegram_bot_token` 이 그대로 나온다. 현재 코드에서 `Settings` 를 출력하는 곳은 찾지 못했다(Grep). 그래도 `SecretStr` 로 바꾸거나
`Field(repr=False)` 를 달아 두면 실수 한 번에 약관 제19조 위반이 되는 길이 닫힌다. `SecretStr` 은 호출부 수정이 필요하므로
`repr=False` 가 변경 폭이 가장 작다.

잘 된 점

- 파일 우선순위를 `onboarding.env_files()` 한 곳에 모아 `setup` 이 쓰는 위치와 읽는 위치가 어긋나지 않는다.
- `Settings(_env_file=None, ...)` 탈출구 덕에 테스트가 사용자의 실제 키를 읽지 않는다(`tests/conftest.py:7` 이 `FIN_CHECKUP_CONFIG_DIR` 도 막아 둔다).
- 일별 허용량을 "우리 쪽 기준선" 으로 명시해(`config.py:34-35`) 실제 한도와 혼동하지 않게 했다.

## 7. 테스트 현황

- 직접 import: `tests/conftest.py`(`test_settings` 픽스처, `conftest.py:15`), `test_client.py`, `test_service.py`, `test_cli.py`,
  `test_setup.py` 등 28개 파일.
- 우선순위: `test_setup.py:124-129`(`test_settings_read_the_user_config_file_and_the_working_dir_env_wins`)가 사용자 설정
  파일을 읽고 작업 폴더 `.env` 가 그것을 덮는지 단언한다. `test_setup.py:132-143` 은 `default_env_target`/`key_source` 가 맞는
  파일·환경변수를 가리키는지 본다. `test_mcp_setup.py:173-176` 도 같은 경로를 쓴다.
- 빈 곳: 잘못된 타입 값이 있을 때 CLI 가 어떻게 끝나는지, 끝 공백 키 처리, 환경변수가 두 파일을 모두 이기는지는 테스트가 없다.
