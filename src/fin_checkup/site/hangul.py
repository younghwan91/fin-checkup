"""한글 검색 보조 — 회사명 정규화와 초성 추출 (빌드 때 미리 계산해 검색 인덱스에 넣는다).

`ㅅㅅㅈㅈ` 로 삼성전자를 찾게 하려면 회사마다 초성 문자열이 있어야 한다. 브라우저에서 매번
분해하는 대신 빌드 때 한 번 만들어 두고, JS(`static/search.js`)는 부분 문자열만 비교한다.
JS 의 `norm()` 은 `normalize_name` 과 같은 규칙이어야 한다.
"""

from __future__ import annotations

import re

#: 키보드로 치는 호환 자모(U+3131~). 첫소리 자모(U+1100~)로 만들면 입력과 안 맞는다.
CHOSUNG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_SYLLABLE_FIRST, _SYLLABLE_LAST = 0xAC00, 0xD7A3
#: 초성 하나가 묶는 음절 수 (중성 21 × 종성 28).
_PER_INITIAL = 21 * 28
_JAMO_FIRST, _JAMO_LAST = 0x3131, 0x314E

_NOISE = re.compile(r"\s+|\(주\)|㈜|주식회사")


def normalize_name(name: str) -> str:
    """검색용 이름: 소문자, 공백·`(주)`·`주식회사` 제거.

    Args:
        name: 회사명.

    Returns:
        정규화한 검색용 이름.
    """
    return _NOISE.sub("", name).lower()


def chosung(text: str) -> str:
    """한글 음절은 초성으로, 영숫자·자모는 그대로, 나머지(기호)는 버린다.

    Args:
        text: 초성을 뽑을 문자열.

    Returns:
        초성·영숫자·자모만 남긴 문자열.
    """
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if _SYLLABLE_FIRST <= code <= _SYLLABLE_LAST:
            out.append(CHOSUNG[(code - _SYLLABLE_FIRST) // _PER_INITIAL])
        elif (ch.isascii() and ch.isalnum()) or _JAMO_FIRST <= code <= _JAMO_LAST:
            out.append(ch)
    return "".join(out)


# ── 조합 중인 글자 맞추기 ───────────────────────────────────────
# 두벌식으로 "삼성전자" 를 치면 입력칸은 "삼서" · "삼성ㅈ" · "삼성저" 를 거친다. 글자 단위로 견주면
# 이 상태들에서 목록이 사라진다. 자판에서 누르는 낱자로 풀어 견주면 "삼성ㅈ"(ㅅㅏㅁㅅㅓㅇㅈ)도
# "삼성전자"(ㅅㅏㅁㅅㅓㅇㅈㅓㄴㅈㅏ)의 앞부분이다. 겹모음·겹받침도 누르는 순서대로 푼다(ㅘ → ㅗㅏ).
# JS(`static/search.js` 의 jamo)와 같은 표다.

_JUNG = (
    "ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅗㅏ", "ㅗㅐ", "ㅗㅣ", "ㅛ", "ㅜ",
    "ㅜㅓ", "ㅜㅔ", "ㅜㅣ", "ㅠ", "ㅡ", "ㅡㅣ", "ㅣ",
)  # fmt: skip
_JONG = (
    "", "ㄱ", "ㄲ", "ㄱㅅ", "ㄴ", "ㄴㅈ", "ㄴㅎ", "ㄷ", "ㄹ", "ㄹㄱ", "ㄹㅁ", "ㄹㅂ", "ㄹㅅ", "ㄹㅌ",
    "ㄹㅍ", "ㄹㅎ", "ㅁ", "ㅂ", "ㅂㅅ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ",
)  # fmt: skip
#: 낱자로 쳐 넣은 겹자모(호환 자모) → 누르는 순서.
_COMPOUND = {
    "ㄳ": "ㄱㅅ", "ㄵ": "ㄴㅈ", "ㄶ": "ㄴㅎ", "ㄺ": "ㄹㄱ", "ㄻ": "ㄹㅁ", "ㄼ": "ㄹㅂ", "ㄽ": "ㄹㅅ",
    "ㄾ": "ㄹㅌ", "ㄿ": "ㄹㅍ", "ㅀ": "ㄹㅎ", "ㅄ": "ㅂㅅ", "ㅘ": "ㅗㅏ", "ㅙ": "ㅗㅐ", "ㅚ": "ㅗㅣ",
    "ㅝ": "ㅜㅓ", "ㅞ": "ㅜㅔ", "ㅟ": "ㅜㅣ", "ㅢ": "ㅡㅣ",
}  # fmt: skip


def jamo(text: str) -> tuple[str, list[int]]:
    """글자를 자판에서 누르는 낱자 순서로 푼다.

    Args:
        text: 정규화한 이름이나 검색어.

    Returns:
        (낱자 문자열, 원래 글자마다 그 글자가 시작하는 위치). 한글이 아닌 글자는 그대로 둔다.
    """
    out: list[str] = []
    starts: list[int] = []
    size = 0
    for ch in text:
        starts.append(size)
        code = ord(ch)
        if _SYLLABLE_FIRST <= code <= _SYLLABLE_LAST:
            offset = code - _SYLLABLE_FIRST
            part = (
                CHOSUNG[offset // _PER_INITIAL]
                + _JUNG[(offset % _PER_INITIAL) // 28]
                + _JONG[offset % 28]
            )
        else:
            part = _COMPOUND.get(ch, ch)
        out.append(part)
        size += len(part)
    return "".join(out), starts


def jamo_match(name: str, query: str) -> int:
    """검색어를 낱자로 풀어 이름 안에서 찾는다 — 글자 경계에서 시작하는 것만.

    Args:
        name: 정규화한 이름.
        query: 정규화한 검색어.

    Returns:
        0 이름 앞부분 · 1 이름 안(글자 경계에서 시작) · -1 안 맞음.
    """
    q, _ = jamo(query)
    if not q:
        return -1
    s, starts = jamo(name)
    if s.startswith(q):
        return 0
    return 1 if any(s.startswith(q, i) for i in starts[1:]) else -1


# ── 로마자 약어의 한글 읽기 ─────────────────────────────────────
# "엘지전자" 로 LG전자를, "케이비금융" 으로 KB금융을 찾게 한다. 대문자 두~네 글자 덩어리만 —
# NAVER·POSCO 처럼 낱말로 읽는 이름은 기계적으로 읽을 수 없어 별칭 표(`site/aliases.py`)에 둔다.

_LETTER = {
    "A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이", "F": "에프", "G": "지", "H": "에이치",
    "I": "아이", "J": "제이", "K": "케이", "L": "엘", "M": "엠", "N": "엔", "O": "오", "P": "피",
    "Q": "큐", "R": "알", "S": "에스", "T": "티", "U": "유", "V": "브이", "W": "더블유", "X": "엑스",
    "Y": "와이", "Z": "지",
}  # fmt: skip
_ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z]{2,4}(?![A-Za-z])")


def reading(name: str) -> str:
    """이름 속 로마자 약어를 한글로 읽은 이름. 읽을 약어가 없으면 빈 문자열.

    Args:
        name: 회사명(정규화 전).

    Returns:
        약어를 한글 읽기로 바꾼 이름(예: LG전자 → 엘지전자). 바뀐 것이 없으면 "".
    """
    read = _ACRONYM.sub(lambda m: "".join(_LETTER[c] for c in m.group()), name)
    return read if read != name else ""


# ── 영문 회사명 ─────────────────────────────────────────────────

_NOT_ALNUM = re.compile(r"[^a-z0-9]+")


def eng_tails(eng: str) -> list[str]:
    """영문 회사명을 영숫자만 남겨, 낱말마다 그 낱말부터의 꼬리로.

    "Samsung Electronics Co.,Ltd" → ["samsungelectronicscoltd", "electronicscoltd", "coltd", "ltd"].
    첫 꼬리는 이름 전체, 나머지는 "electronics" 처럼 뒷낱말로 찾을 때 쓴다. JS(`search.js` engTails)와 같다.

    Args:
        eng: 영문 회사명(또는 영문 검색어).

    Returns:
        꼬리 목록. 영숫자가 없으면 빈 목록.
    """
    words = [w for w in _NOT_ALNUM.split(eng.lower()) if w]
    return ["".join(words[i:]) for i in range(len(words))]
