<!-- base 는 develop 입니다 (main 은 릴리스만). 처음 기여하는 분의 CI 는 메인테이너가 확인한 뒤에 돌기 시작합니다. PR 제목은 영문 Conventional Commits — 스쿼시 커밋 제목이 됩니다. -->

## 무엇을, 왜

<!-- 무엇이 문제였나(실패 시나리오) → 무엇을 바꿨나. 관련 이슈: #번호 -->

## 확인

- [ ] `uv run pytest -q` 녹색 (`.env` 없이)
- [ ] `uv run ruff check src tests scripts` 녹색
- [ ] 고친 동작에 테스트를 붙였다 (문서만 바꿨으면 해당 없음)
- [ ] 기존 파일을 통째로 재포맷하지 않았다

## 넘지 않는 선 ([docs/REGULATORY.md](https://github.com/younghwan91/fin-checkup/blob/main/docs/REGULATORY.md))

- [ ] 추천·매수/매도·유망·저평가 같은 판단 표현, 순위표·"상위 N" 목록이 없다
- [ ] 판정을 보여 주는 곳에 계산식과 경계값이 함께 있다 (종합 점수·등급 없음)
- [ ] 없는 값은 ⚫ 로 두고 0 으로 채우지 않았다 · ⊘ 에는 "대신 볼 것"이 있다
- [ ] `metrics/engine.py` 의 경계값 숫자를 바꾸지 않았다 (바꿨다면 근거 데이터를 위에 적었다)
- [ ] 새 화면·이미지·알림에 면책 문구와 출처(DART/SEC)가 붙는다
- [ ] DART 인증키나 개인정보가 코드·로그·산출물에 들어가지 않는다
