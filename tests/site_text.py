"""화면 HTML 을 글자 기준으로 비교할 때 — CSS 신호 모양(.fc-mark)을 원래 이모지로 되돌린다.

사이트 화면은 신호를 이모지 대신 모양(`_signal.html`, `render.signal_marks`)으로 그린다. 문장 데이터
(`explain`·`groups`)는 이모지를 그대로 가지고 있으니, 그 문장이 페이지에 실렸는지 보려면 되돌려 견준다.
"""

from __future__ import annotations

import re

from fin_checkup.metrics.signals import Signal

_EMOJI = {s.value: s.emoji for s in Signal}
_MARK = r'<span class="fc-mark mark-(\w+)" aria-hidden="true"></span>'


def unmark(text: str) -> str:
    text = re.sub(
        _MARK + r'<span class="fc-visually-hidden">[^<]*</span>', lambda m: _EMOJI[m.group(1)], text
    )
    return re.sub(_MARK, lambda m: _EMOJI[m.group(1)] + " ", text)


#: 해요체 어미 — 독자용 글(지표 해설 `/m/`·읽는 법 `/learn/`·회사 페이지·'왜 이 색' 문장·공유 카드)은
#: 합니다체로 쓴다.
#: 허용 하나: 권유형 '…세요.'(확인해 주세요·함께 보세요) — 합니다체 안내문에서도 그대로 쓰는 꼴이라
#: '(?<!세)요[.!]' 로 뺀다. 묻는 제목('왜 보나요', '무엇을 뜻하나요')은 문장 끝 마침표가 없어 걸리지 않는다.
HAEYO = re.compile(r"(?<!세)요[.!]|예요|에요|해요|어요|아요|여요|워요|와요|줘요|봐요|돼요|져요|려요|래요")
#: 권유형도 허용하지 않는 판 — 권유 문장이 없는 글(공유 카드 원천)에 쓴다.
HAEYO_STRICT = re.compile(HAEYO.pattern.replace("(?<!세)요[.!]", "요[.!]"))


def haeyo_endings(text: str, *, allow_please: bool = True) -> list[str]:
    """text 안의 해요체 어미와 앞 글자 몇 개(어디인지 보이게).

    Args:
        text: 검사할 글(HTML 이면 태그를 걷어 낸 뒤).
        allow_please: 권유형 '…세요.' 를 허용하는가. 권유 문장이 없는 글이면 False 로 엄하게 본다.

    Returns:
        찾은 자리마다 '…앞 글자 + 어미' 문자열. 없으면 빈 목록.
    """
    pattern = HAEYO if allow_please else HAEYO_STRICT
    return [text[max(0, m.start() - 12) : m.end()] for m in pattern.finditer(text)]
