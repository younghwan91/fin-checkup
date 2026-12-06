# `src/fin_checkup/auth.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

계정 식별자와 API 키를 만들고 다루는 순수 함수 모음이다. DB·네트워크에 닿지 않는다. 저장은 `storage/db.py` 의
`accounts`·`api_keys` 가, HTTP 인증 흐름은 `api/app.py` 가 맡는다.

일부러 맡지 않는 것(모듈 docstring, `auth.py:1-9`):

- **비밀번호를 받지 않는다.** 저장·재설정·유출 대응을 떠안지 않기 위해서다.
- **이메일 소유를 검증하지 않는다.** 이것은 의도된 절충이다(CLAUDE.md "일부러 남긴 것"). 그 대가로 같은 이메일로 다시
  가입하면 409 를 받고, 키를 잃으면 운영자가 `cli account issue-key` 로 새 키를 준다.
- API 키 원문은 저장하지 않는다. 해시만 남기고, 발급 순간에 한 번만 보여 준다.

## 2. 공개 인터페이스

| 이름 | 위치 | 시그니처·동작 | 예외·부수효과 |
|---|---|---|---|
| `KEY_PREFIX = "fck_"` | `auth.py:21` | 키 앞에 붙는 식별자다. 로그나 커밋에 섞였을 때 눈에 띄게 한다. | |
| `KEY_ENTROPY_BYTES = 32` | `auth.py:23` | `token_urlsafe(32)` 는 base64url 43자이고 256비트 엔트로피다. | |
| `EMAIL_RE` | `auth.py:25` | `^[^@\s]+@[^@\s]+\.[^@\s]+$`. 느슨한 형식 검사다. | |
| `InvalidEmail(ValueError)` | `auth.py:28-29` | | |
| `Account` (frozen dataclass) | `auth.py:32-36` | `user_id, email, created_at` | 운영 코드에서 쓰는 곳이 없다(Grep `Account(` 결과 없음). |
| `IssuedKey` (frozen dataclass) | `auth.py:39-51` | `user_id, plaintext, key_hash, prefix`, `masked` 프로퍼티(`prefix…끝4자`) | `masked` 도 운영 코드에서 쓰지 않는다. |
| `normalize_email(email) -> str` | `auth.py:54-58` | 앞뒤 공백을 없애고 소문자로 바꾼 뒤 정규식으로 검사한다. | 형식이 아니면 `InvalidEmail`. 메시지에 입력 원문(`{email!r}`)이 들어간다. |
| `user_id_for(email) -> str` | `auth.py:61-67` | `sha256(normalize_email(email))` hex 의 앞 32자(128비트)다. | `normalize_email` 의 예외가 그대로 올라온다. |
| `generate_key(user_id) -> IssuedKey` | `auth.py:70-78` | `fck_` + `token_urlsafe(32)` 다. `prefix` 는 앞 10자(`fck_` + 6자)다. | CSPRNG 를 쓴다(`secrets`). |
| `hash_key(plaintext) -> str` | `auth.py:81-88` | 솔트 없는 sha256 hex 다. | |
| `verify_key(plaintext, expected_hash) -> bool` | `auth.py:91-93` | `hmac.compare_digest` 로 비교한다. | 운영 코드에서 쓰지 않는다. 인증은 해시로 DB 를 조회해 한다. |
| `looks_like_key(value) -> bool` | `auth.py:96-97` | `fck_` 로 시작하고 길이가 24자를 넘는지 본다. | 운영 코드에서 쓰지 않는다. `onboarding.looks_like_key`(DART 키 형식)와 **이름이 같다**. |

## 3. 데이터 흐름 명세

호출부(Grep `from fin_checkup.auth`):

- `api/app.py:30`: `generate_key`, `hash_key`, `normalize_email`, `user_id_for`
- `cli.py:29`: `generate_key`, `normalize_email`, `user_id_for`(`cmd_account_issue_key`, `cli.py:359-376`)
- 테스트: `tests/test_auth.py`, `tests/test_api.py`, `tests/test_cli.py`, `tests/test_storage.py`

```mermaid
sequenceDiagram
  participant U as 사용자
  participant API as api/app.py
  participant A as auth.py
  participant DB as Cache(accounts, api_keys)
  U->>API: POST /accounts {email}
  API->>A: normalize_email → user_id_for
  API->>DB: create_account(user_id, email) (이미 있으면 409)
  API->>A: generate_key(user_id)
  API->>DB: save_api_key(key_hash, user_id, prefix)
  API-->>U: {user_id, api_key(원문, 한 번만)}
  U->>API: GET /me (X-API-Key 또는 Bearer)
  API->>A: hash_key(token)
  API->>DB: resolve_api_key(hash) → user_id (+ last_used_at 갱신)
```

DB 에 남는 것은 `accounts(user_id, email 정규화본, created_at)` 와 `api_keys(key_hash, user_id, prefix, …)` 다. 이메일 원문은
`accounts.email` 에 평문으로 남는다. user_id 해시는 로그·URL 에 이메일이 드러나지 않게 하려는 것이고, DB 에서 이메일을 감추려는
것은 아니다.

## 4. 제어 흐름과 예외 경로

- `normalize_email` 이 `InvalidEmail` 을 던지면 API 는 422 로 바꾸고(`api/app.py:177-180`), CLI 는 메시지를 찍은 뒤 1을
  돌려준다(`cli.py:363-367`). 422 응답 본문에는 사용자가 보낸 이메일이 그대로 들어간다. 요청자 본인에게 돌아가는 것이라 문제는 아니다.
- 나머지 함수는 예외를 던지지 않는다. 타임아웃·재시도가 없다(로컬 계산만 한다).

## 5. 불변식과 가정

- `user_id_for` 는 결정적이다. 같은 이메일(대소문자·앞뒤 공백 무시)은 늘 같은 id 를 받는다. 그래서 DB 의 `accounts`
  PK 충돌이 곧 "이미 가입함"이다.
- 키는 256비트 랜덤이다. 그래서 솔트 없는 sha256 으로도 무차별 대입과 레인보우 테이블이 통하지 않는다. docstring 의 근거
  (`auth.py:84-86`)가 맞다. 솔트를 쓰면 해시로 바로 조회할 수 없게 된다.
- `prefix` 는 원문의 앞 10자다. 그중 랜덤 부분은 6자(36비트)라서 남는 엔트로피가 약 220비트다. 접두사가 새어도 안전하다.
- 해시 조회는 DB 의 `=` 비교라 상수 시간이 아니다. 하지만 공격자가 고를 수 있는 것은 원문이고, 비교되는 것은 그 sha256 이라서
  타이밍으로 얻을 정보가 사실상 없다. `verify_key` 를 쓰지 않아도 괜찮은 이유다.

## 6. 리뷰 소견

### [Low] L1. 쓰이지 않는 공개 API 가 보안 모듈에 남아 있다

`Account`, `IssuedKey.masked`, `verify_key`, `looks_like_key` 는 `tests/test_auth.py` 만 쓴다(Grep 결과 `src/` 사용처 없음).
특히 `looks_like_key` 는 `onboarding.looks_like_key`(`onboarding.py:121`, DART 인증키 형식 검사)와 이름이 같은데 뜻이 다르다.
누가 import 를 잘못 고르면 DART 키 검증이 `fck_` 검사로 바뀌어 조용히 실패한다.
**제안**: 쓸 계획이 없으면 지운다. 남길 거라면 `looks_like_api_key` 로 이름을 바꾼다. `verify_key` 는 "조회는 해시 동등성으로
한다"는 설명과 함께 지우는 편이 혼동을 줄인다.

### [Low] L2. `user_id` 는 이메일을 아는 사람에게 가명이 아니다

솔트 없는 sha256 이라서 이메일 후보를 가진 사람은 user_id 를 거꾸로 맞춰 볼 수 있다. docstring(`auth.py:64-65`)이 말하는 목적,
곧 로그·URL 에 개인정보가 직접 남지 않게 하는 데에는 충분하다. 하지만 "익명화"라고 읽히면 과장이다. `docs/PRIVACY.md` 에 이
한계가 적혀 있는지는 이 리뷰 범위 밖이다.
**제안**: 서버 비밀값(pepper)으로 HMAC 을 쓰면 역추적을 막는다. 다만 그러면 기존 user_id 가 전부 바뀌므로 마이그레이션이
필요하다. 지금 규모라면 docstring 에 한계를 한 줄 적는 것으로 충분하다.

### [Low] L3. 이메일 정규식이 너무 느슨하다

`a@b.c` 를 통과시키고 `"user"@ex.com` 류는 거절한다. 이메일을 검증하지 않는 설계라서 형식 검사의 목적은 오타 방지 정도다.
의도와 맞으니 바꿀 필요는 없다. 다만 길이 상한은 스키마(`AccountCreate.email max_length=254`)에만 있다. CLI 경로
(`cmd_account_issue_key`)에는 상한이 없다.

### 잘 된 점

- 비밀번호를 받지 않는 결정과 그 이유가 코드 바로 위에 있다.
- `secrets.token_urlsafe` 를 쓴다(CSPRNG). 해시만 저장하고 원문은 반환값에만 있다.
- 솔트를 쓰지 않는 이유와, 비밀번호라면 반대로 해야 한다는 것까지 docstring 에 적혀 있다. 다음 사람이 "솔트를 추가하는"
  잘못된 수정을 하지 않게 막는다.

## 7. 테스트 현황

`tests/test_auth.py`(16개)는 이메일 정규화·거절, user_id 의 안정성·대소문자 무시·이메일 비노출, 키 고유성·접두사, 해시≠원문,
`verify_key`, `masked`, `looks_like_key`, 계정 왕복, 키→소유자 해석, 폐기, 원문 미저장, 목록에 접두사만 나오는지,
`last_used_at`, 사용자별 범위를 다룬다. `tests/test_api.py` 는 HTTP 흐름(가입, 중복 409, 쿼리스트링 이메일 거절, 추가 키,
Bearer, 폐기)을 다룬다.

빈 곳: 두 `looks_like_key` 의 혼동을 막는 장치가 없다(L1). 유니코드·IDN 이메일의 정규화 규칙(`lower()` 의 로케일 독립성)을
고정하는 테스트가 없다.
