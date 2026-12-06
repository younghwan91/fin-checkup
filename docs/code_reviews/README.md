# 파일별 심층 리뷰

핵심 소스 파일마다 역할·공개 인터페이스·데이터 흐름·예외 경로·불변식·리뷰 소견·테스트 현황을 적은 참고 문서다.
기준 커밋은 `c28fe7f`(2026-12-07)이고 줄 번호도 그 커밋 기준이다. 코드가 바뀌면 줄 번호가 어긋날 수 있다.
결함 목록과 고칠 순서는 [`AUDIT_MASTER.md`](../../AUDIT_MASTER.md), 전체 구조는 [`ARCHITECTURE.md`](../../ARCHITECTURE.md) 에 있다.
리뷰 뒤에 고친 것: #176 — `alerts/worker.py` 페이지 상한 잘림, `metrics/redflags.py` 연속 집계가 빠진 해를 건너뜀, `collect.py` 연결 재사용.

| 파일 | 리뷰 |
|---|---|
| `src/fin_checkup/alerts/classify.py` | [classify.py](src/fin_checkup/alerts/classify.py.md) |
| `src/fin_checkup/alerts/telegram.py` | [telegram.py](src/fin_checkup/alerts/telegram.py.md) |
| `src/fin_checkup/alerts/worker.py` | [worker.py](src/fin_checkup/alerts/worker.py.md) |
| `src/fin_checkup/api/app.py` | [app.py](src/fin_checkup/api/app.py.md) |
| `src/fin_checkup/api/schemas.py` | [schemas.py](src/fin_checkup/api/schemas.py.md) |
| `src/fin_checkup/auth.py` | [auth.py](src/fin_checkup/auth.py.md) |
| `src/fin_checkup/cli.py` | [cli.py](src/fin_checkup/cli.py.md) |
| `src/fin_checkup/collect.py` | [collect.py](src/fin_checkup/collect.py.md) |
| `src/fin_checkup/config.py` | [config.py](src/fin_checkup/config.py.md) |
| `src/fin_checkup/dart/client.py` | [client.py](src/fin_checkup/dart/client.py.md) |
| `src/fin_checkup/dart/normalize.py` | [normalize.py](src/fin_checkup/dart/normalize.py.md) |
| `src/fin_checkup/dart/retry.py` | [retry.py](src/fin_checkup/dart/retry.py.md) |
| `src/fin_checkup/mcp/client.py` | [client.py](src/fin_checkup/mcp/client.py.md) |
| `src/fin_checkup/mcp/core.py` | [core.py](src/fin_checkup/mcp/core.py.md) |
| `src/fin_checkup/mcp/server.py` | [server.py](src/fin_checkup/mcp/server.py.md) |
| `src/fin_checkup/metrics/engine.py` | [engine.py](src/fin_checkup/metrics/engine.py.md) |
| `src/fin_checkup/metrics/redflags.py` | [redflags.py](src/fin_checkup/metrics/redflags.py.md) |
| `src/fin_checkup/models.py` | [models.py](src/fin_checkup/models.py.md) |
| `src/fin_checkup/sec/client.py` | [client.py](src/fin_checkup/sec/client.py.md) |
| `src/fin_checkup/sec/normalize.py` | [normalize.py](src/fin_checkup/sec/normalize.py.md) |
| `src/fin_checkup/service.py` | [service.py](src/fin_checkup/service.py.md) |
| `src/fin_checkup/site/build.py` | [build.py](src/fin_checkup/site/build.py.md) |
| `src/fin_checkup/storage/db.py` | [db.py](src/fin_checkup/storage/db.py.md) |
