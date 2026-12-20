"""검색 별칭 — 공시 이름과 다르게 부르는 이름으로도 회사를 찾게 하는 작은 고정 표.

DART 의 회사명은 "현대자동차" 인데 사람들은 "현대차" 를 친다. 이 표는 그런 이름을 회사 하나에
묶는다. **순위를 올리는 표가 아니다** — 별칭이 글자 그대로 맞을 때만 그 회사가 앞에 오고, 결과에
어떤 별칭으로 맞았는지 함께 보인다. 지표·시가총액·인기는 보지 않는다.

항목마다 근거(`basis`)를 단다:

- `KRX 종목 약명` — 한국거래소가 시세판에 쓰는 짧은 이름(data.krx.co.kr 종목 기본정보).
- `한글 표기` — 로마자 이름을 한글로 적은 것(NAVER → 네이버). 약어 읽기(LG → 엘지)는 표 없이
  `hangul.reading` 이 기계적으로 만든다.
- `줄임말` — 언론·커뮤니티에서 널리 쓰는 줄임말. 공식 출처가 없는 편집 판단이라 가장 적게 둔다.

`name` 은 표를 만들 때의 DART 회사명이다. 빌드 때 이름이 다르면(사명 변경·코드 재사용) 그 별칭은
붙이지 않는다 — 다른 회사에 옛 별칭이 붙는 일을 막는다.
"""

from __future__ import annotations

from typing import NamedTuple

from fin_checkup.site.hangul import chosung, normalize_name, reading


class Alias(NamedTuple):
    """별칭 한 줄 — 어느 종목의, 표를 만들 때 이름이 무엇이던 회사를, 무슨 근거로."""

    code: str
    name: str
    alias: str
    basis: str


#: 별칭 표. 근거 없는 이름은 넣지 않는다.
ALIASES: tuple[Alias, ...] = (
    Alias("005380", "현대자동차", "현대차", "KRX 종목 약명"),
    Alias("015760", "한국전력공사", "한국전력", "KRX 종목 약명"),
    Alias("000810", "삼성화재해상보험", "삼성화재", "KRX 종목 약명"),
    Alias("030200", "케이티", "KT", "KRX 종목 약명"),
    Alias("035420", "NAVER", "네이버", "한글 표기"),
    Alias("005490", "POSCO홀딩스", "포스코홀딩스", "한글 표기"),
    Alias("005930", "삼성전자", "삼전", "줄임말"),
    Alias("000660", "SK하이닉스", "하닉", "줄임말"),
    Alias("015760", "한국전력공사", "한전", "줄임말"),
    Alias("373220", "LG에너지솔루션", "엘지엔솔", "줄임말"),
    Alias("373220", "LG에너지솔루션", "엔솔", "줄임말"),
    Alias("207940", "삼성바이오로직스", "삼바", "줄임말"),
    Alias("323410", "카카오뱅크", "카뱅", "줄임말"),
)


def aliases_for(stock_code: str, name: str) -> list[str]:
    """회사 하나의 검색 별칭 — 표의 별칭과 로마자 약어 읽기.

    Args:
        stock_code: 종목코드.
        name: 지금의 DART 회사명. 표의 이름과 다르면 표의 별칭은 붙이지 않는다.

    Returns:
        별칭 목록(표 순서, 약어 읽기는 끝에). 중복·이름 자신은 뺀다. 없으면 빈 목록.
    """
    found = [a.alias for a in ALIASES if a.code == stock_code and a.name == name]
    read = reading(name)
    if read:
        found.append(read)
    return [a for i, a in enumerate(found) if a != name and a not in found[:i]]


def search_fields(stock_code: str, name: str, eng: str = "") -> dict[str, str | list[str]]:
    """색인 항목의 찾기용 필드 — 사이트 색인·MCP 개인 캐시 색인이 같은 규칙으로 만든다.

    Args:
        stock_code: 종목코드.
        name: DART 회사명.
        eng: DART 영문 회사명(corpCode.xml 의 corp_eng_name). 모르면 빈 문자열 그대로 — 지어내지 않는다.

    Returns:
        `chosung`(초성)·`aliases`(별칭)·`eng`(영문 회사명) dict.
    """
    return {
        "chosung": chosung(normalize_name(name)),
        "aliases": aliases_for(stock_code, name),
        "eng": eng.strip(),
    }
