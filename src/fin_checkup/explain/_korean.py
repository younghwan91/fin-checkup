"""한국어 조사 고르기 — 받침 유무로 은/는, 이라/라, 이면/면.

해설 문장이 지표 이름·숫자를 끼워 넣어 만들어지므로 조사를 코드가 골라야 한다.
'영업이익률는' 같은 문장은 신뢰를 깎는다.
"""

from __future__ import annotations

import re

#: 숫자를 한국어로 읽었을 때 받침이 있는가 (영·일·삼·육·칠·팔 → 있음).
_DIGIT_HAS_FINAL = {
    "0": True,
    "1": True,
    "2": False,
    "3": True,
    "4": False,
    "5": False,
    "6": True,
    "7": True,
    "8": True,
    "9": False,
}
#: 영문자를 한국어로 읽었을 때 받침이 있는가 (엘·엠·엔·알).
_LATIN_HAS_FINAL = set("LMNRlmnr")
#: 단위 기호를 읽었을 때 (퍼센트·달러 등).
_SYMBOL_HAS_FINAL = {"%": False, "$": False}

_TRAILING_PAREN = re.compile(r"\s*\([^()]*\)\s*$")


def has_final_consonant(text: str) -> bool:
    """마지막 글자를 읽었을 때 받침이 있는가. 판단할 수 없으면 False.

    Args:
        text: 검사할 낱말(끝의 괄호 덧말은 무시한다).

    Returns:
        받침이 있으면 True.
    """
    word = _TRAILING_PAREN.sub("", text).rstrip()
    for ch in reversed(word):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28 != 0
        if ch in _DIGIT_HAS_FINAL:
            return _DIGIT_HAS_FINAL[ch]
        if ch.isascii() and ch.isalpha():
            return ch in _LATIN_HAS_FINAL
        if ch in _SYMBOL_HAS_FINAL:
            return _SYMBOL_HAS_FINAL[ch]
    return False


def topic(text: str) -> str:
    """'영업이익률' → '영업이익률은', 'ROE (자기자본이익률)' → 'ROE (자기자본이익률)는'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        text 에 은/는 을 붙인 문자열.
    """
    return text + ("은" if has_final_consonant(text) else "는")


def because(text: str) -> str:
    """'7% 이상' → '7% 이상이라', '100% 이하' → '100% 이하라'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        text 에 이라/라 를 붙인 문자열.
    """
    return text + ("이라" if has_final_consonant(text) else "라")


def if_(text: str) -> str:
    """'7% 이상' → '7% 이상이면', '100% 이하' → '100% 이하면'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        text 에 이면/면 을 붙인 문자열.
    """
    return text + ("이면" if has_final_consonant(text) else "면")


def is_(text: str) -> str:
    """'정상' → '정상이에요', '주의' → '주의예요'.

    Args:
        text: 서술어를 붙일 낱말.

    Returns:
        text 에 이에요/예요 를 붙인 문자열.
    """
    return text + ("이에요" if has_final_consonant(text) else "예요")


def ro(text: str) -> str:
    """'금융업' → '금융업으로', '은행·증권·금융지주' → '은행·증권·금융지주로'. ㄹ 받침은 '로'.

    Args:
        text: 조사를 붙일 낱말.

    Returns:
        text 에 으로/로 를 붙인 문자열.
    """
    word = _TRAILING_PAREN.sub("", text).rstrip()
    last = word[-1:] if word else ""
    rieul = last in "178" or ("가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 8)  # 일·칠·팔, ㄹ 받침
    return text + ("으로" if has_final_consonant(text) and not rieul else "로")


#: 받침 있는 말 뒤 / 없는 말 뒤에 붙는 조사 짝. 긴 것을 먼저 맞춘다('이었' 이 '이' 로 먼저 잡히지 않게).
#: 셋째 칸은 조사 뒤에 한글이 더 이어져도 되는가('였고'·'이었다' 는 되고, '는' 뒤에 한글이 오면 다른 낱말이다).
PARTICLE_PAIRS: tuple[tuple[str, str, bool], ...] = (
    ("이에요", "예요", False),
    ("이었", "였", True),
    ("이라", "라", True),
    ("이면", "면", False),
    ("으로", "로", False),
    ("과", "와", False),
    ("은", "는", False),
    ("이", "가", False),
    ("을", "를", False),
)


def fix_particle(word: str, particle: str) -> str:
    """word 뒤에 이미 붙어 있던 조사를 word 의 받침에 맞는 짝으로 바꾼다. 짝이 없는 조사는 그대로.

    '위험' + '로' → '으로', '주의' + '과' → '와', '정상' + '였' → '이었'. 으로/로 는 ㄹ 받침도 '로'.

    Args:
        word: 조사 앞의 낱말.
        particle: 지금 붙어 있는 조사.

    Returns:
        word 에 맞는 조사.
    """
    for with_final, without_final, _ in PARTICLE_PAIRS:
        if particle in (with_final, without_final):
            if with_final == "으로":
                return ro(word)[len(word):]
            return with_final if has_final_consonant(word) else without_final
    return particle
