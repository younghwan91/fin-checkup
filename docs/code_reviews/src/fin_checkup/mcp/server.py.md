# `src/fin_checkup/mcp/server.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

`fin-checkup-mcp` 콘솔 스크립트의 진입점이다. MCP SDK 의 `MCPServer` 에 다음을 등록한다.

- 도구 8개
- 프롬프트 1개(`diagnose`)
- 리소스 3개(`legend`, `policy`, `metrics`)

전송은 stdio(기본) 또는 streamable-http 다. 도구 본문은 전부 `mcp/core.py` 와 `mcp/guide.py` 에 위임한다. 이 모듈이 하는 일은
다음 네 가지다.

1. 도구 설명에 "측정값이며 투자권유가 아니다"(`NOT_ADVICE`)를 붙인다.
2. pydantic `Field` 로 입력 범위를 검증한다.
3. 도구 입력 오류와 출처 오류를 `ToolError` 로 바꾼다.
4. stdio 를 보호하기 위해 로그를 stderr 로 보낸다.

일부러 맡지 않는 것: 데이터 해석·판정(`core`), 출처 선택(`client.source_from_env`), 설치 안내 본문(`guide`). 인증키를 도구
입력으로 받지 않는다. 키는 사용자가 `fin-checkup setup` 으로 직접 넣는다.

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `NOT_ADVICE` | `server.py:37-40` | 모든 도구 설명 끝에 붙는 한·영 문장이다. |
| `INSTRUCTIONS` | `server.py:42-51` | 서버 instructions 다. 클라이언트가 시스템 맥락에 넣는다. |
| `_READ_ONLY` / `_LOCAL_ONLY` | `server.py:53-54` | `read_only_hint`·`idempotent_hint` 는 참이다. `open_world_hint` 는 출처 접근 여부에 따라 다르다. |
| `build_server(source) -> MCPServer` | `server.py:81-309` | 테스트는 가짜 출처를 넣는다. |
| `drop_unset_key(environ=os.environ)` | `server.py:312-321` | `DART_API_KEY` 가 빈 문자열이거나 `${…}` 자리표시자면 환경에서 지운다. 사용자 설정 파일의 키가 덮이지 않게 하려는 것이다. |
| `main(argv=None)` | `server.py:324-343` | `--transport {stdio,streamable-http}`, `--host 127.0.0.1`, `--port 8000`. |

### 도구

| 도구 | 위치 | 입력 검증 | 위임 | 주석 |
|---|---|---|---|---|
| `search_companies(query, limit=10)` | `server.py:97-113` | `limit` 1~50 | `core.search_companies` | read-only, open-world |
| `diagnose_company(company, year=None)` | `server.py:115-138` | 없음 | `core.diagnose_company` | 〃 |
| `explain_metric(key_or_label)` | `server.py:140-156` | 없음 | `core.explain_metric`(동기) | 〃(실제로는 로컬 데이터만 쓴다) |
| `compare_companies(companies)` | `server.py:158-176` | 목록 길이 2~4 | `core.compare_companies` | 〃 |
| `recent_risk_disclosures(company=None, days=7, limit=30)` | `server.py:178-196` | `days` 1~31, `limit` 1~100 | `core.recent_risk_disclosures` | 〃 |
| `data_status()` | `server.py:198-209` | | `core.data_status` | 〃 |
| `setup_status(check_key=False)` | `server.py:211-229` | | `core.setup_status` | 〃 |
| `setup_guide(client=None, want_key=False)` | `server.py:231-254` | | `guide.setup_guide` | `_LOCAL_ONLY` |

### 프롬프트·리소스

- 프롬프트 `diagnose(company)`(`server.py:256-277`): 진단 순서, ambiguous 처리, ⚫·⊘ 보존, 종합 점수와 매매 권유 금지, 끝에 면책 문구를
  붙이라는 지시문이다. 사용자의 언어로 답하라고도 한다.
- 리소스(`server.py:279-307`): `fin-checkup://legend`(`core.SIGNAL_LEGEND` + DISCLAIMER), `fin-checkup://policy`(`core.POLICY`),
  `fin-checkup://metrics`(`_metrics_resource`: explainers 표 + DISCLAIMER).

## 3. 데이터 흐름 명세

호출부(Grep): 콘솔 스크립트 `fin-checkup-mcp`(pyproject), `tests/test_mcp.py`, `tests/test_mcp_setup.py`, `tests/test_docs_agents.py`,
`tests/test_release.py`.

```mermaid
sequenceDiagram
  participant H as MCP 호스트
  participant M as main
  participant S as MCPServer
  participant C as core
  participant SRC as Source
  H->>M: fin-checkup-mcp (stdio)
  M->>M: logging → stderr(WARNING), drop_unset_key()
  M->>SRC: source_from_env()
  M->>S: build_server(source).run()
  H->>S: tools/call diagnose_company
  S->>C: guarded(core.diagnose_company(source, ...))
  C->>SRC: search_index / company / disclosures
  C-->>S: dict
  S-->>H: 결과 (ToolInputError·SourceError면 ToolError)
```

## 4. 제어 흐름과 예외 경로

- `guarded`(`server.py:91-95`)는 `core.ToolInputError` 와 `SourceError`(NotFound 포함)만 `ToolError(str(exc))` 로 바꾼다. 그 밖의
  예외(`KeyError`, `ValueError` 등)는 SDK 의 일반 오류 처리로 넘어간다. `explain_metric` 은 동기 함수라 같은 변환을 직접 한다.
- 입력 범위 오류(예: `limit=0`, 회사 5개)는 SDK 가 pydantic 검증으로 거절한다. `core` 에도 같은 검사가 있어 이중으로 막힌다.
- 종료: `server.run()` 이 끝나도 `source.aclose()` 를 부르지 않는다(§6 L2).
- 로깅은 `basicConfig(level=WARNING, stream=stderr)` 다. stdio 에서 stdout 은 통신선이라 그쪽에 찍으면 프로토콜이 깨진다.

## 5. 불변식과 가정

- 모든 도구 설명이 `NOT_ADVICE` 로 끝난다(`tests/test_mcp.py::test_server_lists_its_tools_each_saying_it_is_not_advice`).
- 도구 설명·프롬프트·리소스·출력 어디에도 금지 표현이 없다(`test_no_banned_phrase_in_descriptions_prompts_resources_or_outputs`).
- 모든 도구가 read-only 다. 인증키는 입력·출력 어디에도 없다.
- streamable-http 는 기본으로 `127.0.0.1` 에 묶인다. 인증이 없으므로 외부 바인딩은 운영자 책임이다.

## 6. 리뷰 소견

### [Low] L1. `guarded` 가 잡지 않는 예외는 모델에 쓸모없는 오류로 간다

출처 JSON 의 스키마가 어긋나서 나는 `KeyError` 등(`core.py` 리뷰 L5)은 `ToolError` 로 바뀌지 않는다. SDK 가 내부 오류 문자열을 그대로
노출하는지, 일반 문구로 바꾸는지는 SDK 버전에 따라 다르다(확인하지 않았다). 어느 쪽이든 "출처 형식이 예상과 다르다"는 쓸모 있는
문장은 아니다.
**제안**: `guarded` 에 `except Exception` 을 더해 `logger.exception` 을 남기고, `ToolError("내부 오류로 결과를 만들지 못했습니다. 값을
추정하지 않습니다.")` 로 바꾼다.

### [Low] L2. 종료할 때 출처를 닫지 않는다

`main` 은 `build_server(source_from_env())` 를 만들고 돌리기만 한다(`server.py:339-343`). `SiteSource` 의 httpx 클라이언트,
`LocalSource` 의 DuckDB 연결, `DartLiveSource` 의 캐시가 닫히지 않는다. 프로세스가 끝나면 OS 가 정리하므로 대개 무해하다. 다만
`DartLiveSource` 가 쓰기 모드 DuckDB 를 쓴다면, 깨끗하게 닫지 않을 때 WAL 정리가 다음 실행으로 미뤄질 수 있다(확인하지 않았다).
**제안**: SDK 의 lifespan 훅에서 `await source.aclose()` 를 부르거나, `try/finally` 로 `asyncio.run(source.aclose())` 를 부른다.

### [Low] L3. 지표 개수가 문자열에 박혀 있다

리소스 제목 "지표 17개"(`server.py:68`, `302`)는 `explainers()` 의 실제 길이와 따로 논다. `core.py:644` 와 같은 문제다.
**제안**: `f"지표 {len(explainers())}개"` 로 바꾼다.

### [Low] L4. `explain_metric` 의 open-world 주석이 실제와 다르다

`explain_metric` 은 로컬 해설 데이터만 쓰고 네트워크를 부르지 않는다. 그런데 `_READ_ONLY`(`open_world_hint=True`)로 표시된다
(`server.py:148`). 호스트가 이 힌트로 승인 정책을 정한다면 불필요한 확인을 띄울 수 있다.
**제안**: `_LOCAL_ONLY` 로 바꾼다.

### [Low] L5. `recent_risk_disclosures.days` 상한 31 은 피드 기간과 따로 논다

입력 검증은 1~31 이고, 실제 상한은 피드 기간이다(`core.py:682-683` 이 잘라 낸다). 설명은 "1~수집 기간"이라 적혀 있어 맞다. 다만
피드 기간이 31일을 넘도록 바뀌면 상한도 함께 고쳐야 한다. 함께 고쳐야 한다는 표시가 코드에 없다.

### 잘 된 점

- 규제 선을 서버 instructions, 도구 설명, 리소스(`policy`), 프롬프트, 결과(`presentation_guidance`)의 다섯 겹으로 싣는다. 그리고 그
  전부를 금지 표현 테스트가 훑는다.
- `drop_unset_key` 가 호스트의 "빈 칸"과 치환되지 않은 `${…}` 를 걸러, 사용자 설정 파일의 키가 덮이는 실제 사고를 막는다. 이유가
  docstring 에 있다.
- stdio 에서 로그를 stderr 로 보내는 것을 명시했다.
- `build_server(source)` 로 출처를 주입할 수 있어, 서버 전체를 가짜 출처로 테스트한다(`test_every_tool_is_callable_over_mcp`).
- streamable-http 의 기본 호스트가 루프백이다.

## 7. 테스트 현황

`tests/test_mcp.py`: 도구 목록과 각 설명의 면책, 모든 도구를 MCP 로 호출, 잘못된 입력이 도구 오류로 오는지, 네트워크 실패가 명확한
도구 오류로 오는지, 프롬프트·리소스, 금지 표현, stdio 로 MCP 대화(`test_console_script_speaks_mcp_over_stdio`), 콘솔 스크립트 선언.
`tests/test_mcp_setup.py`: setup 도구. `tests/test_release.py`: `drop_unset_key`(확장 `.mcpb` 의 빈 칸·자리표시자)와 배포 정합성.
`tests/test_docs_agents.py`: 문서 정합성.

빈 곳: `guarded` 밖 예외의 표현(L1), 종료 시 출처 정리(L2), streamable-http 전송 경로.
