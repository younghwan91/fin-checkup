"""Jinja2 환경 — 자동 이스케이프, 정의 안 된 변수는 오류.

회사명은 DB 에서 온다. 이스케이프를 끄면 이름 하나로 페이지에 스크립트가 들어간다.
템플릿엔 판정 로직을 두지 않는다 — 문장·숫자는 `view.py` 가 `presentation`·`format` 으로
미리 만들어 넘기고, 템플릿은 배치만 한다.

템플릿에서 쓸 수 있는 전역:
- `url(path)` — 현재 페이지 기준 상대 링크 (`url('c/005930/')`, `url('')` 은 홈)
- `DISCLAIMER` — 면책 문구 (`fin_checkup.disclaimer`)
- `MENU` · `nav_section(page_path)` · `nav_crumbs(page_path, 이름)` — 메뉴 4개·강조·이동 경로 (`site/nav.py`)
- `site` · `root` · `page_path` — `Site.render` 가 넣는다

필터:
- `marks` — 문장 속 신호 이모지(🟢 정상 …)를 CSS 모양(`_signal.html` 과 같은 .fc-mark)으로.
  화면에서는 이모지 글꼴에 기대지 않는다(⚪ 가 흑백 "○" 로 나와 '비어 있음' 처럼 보였다).
  글자만 있는 곳(피드·JSON)은 그대로.
"""

from __future__ import annotations

import re

from jinja2 import Environment, PackageLoader, StrictUndefined, pass_context, select_autoescape
from jinja2.runtime import Context
from markupsafe import Markup, escape

from fin_checkup.brand import inline_mark_svg
from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain._korean import PARTICLE_PAIRS, fix_particle
from fin_checkup.metrics.signals import Signal
from fin_checkup.site import nav

_MARK = '<span class="fc-mark mark-{key}" aria-hidden="true"></span>'
#: 이모지 바로 뒤에 붙은 조사. 쓴 사람은 이모지를 어떻게 읽을지 몰라 아무 조사나 붙였다("🟡과 🔴는") —
#: 숨긴 이름(주의·위험)을 끼우면 "주의과 위험는" 이 된다. 이름에 맞는 짝으로 바꾼다.
_PARTICLE = "|".join(
    f"{a}|{b}" if open_end else f"(?:{a}|{b})(?![가-힣])" for a, b, open_end in PARTICLE_PAIRS
)
_GLYPHS = re.compile(
    "(" + "|".join(re.escape(s.emoji) for s in Signal) + f")({_PARTICLE})?"
)
_BY_GLYPH = {s.emoji: s for s in Signal}


@pass_context
def _url(context: Context, path: str = "") -> str:
    """템플릿 전역 `url()` — 현재 페이지 기준 상대 링크.

    Args:
        context: Jinja 렌더 컨텍스트 (`root` 를 읽는다).
        path: 사이트 내 경로. 앞의 `/` 는 무시한다. 빈 문자열이면 홈.

    Returns:
        `root` 를 붙인 상대 링크.
    """
    return context["root"] + path.lstrip("/")


def signal_marks(text: str) -> Markup:
    """이스케이프한 뒤 신호 이모지를 모양 `<span class="fc-mark mark-…">` 로 바꾼다.

    "🟢 정상" 처럼 바로 뒤에 신호 이름이 있으면 모양만, "🔴로 표시" 처럼 없으면 화면 읽기 프로그램용
    이름을 숨겨 붙인다 — 모양은 aria-hidden 이라 이름이 없으면 듣는 사람에게 뜻이 사라진다.
    이모지 바로 뒤의 조사는 그 이름의 받침에 맞춘다("🔴로" → 위험으로, "🟡과" → 주의와).

    Args:
        text: 신호 이모지가 들어 있을 수 있는 문장.

    Returns:
        이스케이프하고 이모지를 모양 마크업으로 바꾼 안전한 HTML.
    """
    escaped = str(escape(text))

    def swap(m: re.Match[str]) -> str:
        """이모지 하나를 모양 마크업으로 바꾼다.

        Args:
            m: 신호 이모지 하나에 맞은 결과.

        Returns:
            모양 `<span>`. 바로 뒤에 신호 이름이 없으면 숨긴 이름을 덧붙인다.
        """
        signal = _BY_GLYPH[m.group(1)]
        mark = _MARK.format(key=signal.value)
        particle = m.group(2) or ""
        rest = escaped[m.end() :]
        if not particle and rest.startswith(" " + signal.label):
            return mark
        hidden = f'<span class="fc-visually-hidden">{signal.label}</span>'
        return mark + hidden + fix_particle(signal.label, particle)

    out = _GLYPHS.sub(swap, escaped)
    # "🟢 정상" 의 공백은 모양이 대신하므로 지운다.
    out = re.sub(r'(aria-hidden="true"></span>) ', r"\1", out)
    return Markup(out)


def math_formula(formula: str) -> Markup:
    """수식 문자열을 오프라인 LaTeX 스타일 분수 마크업으로 바꾼다 (CDN·JS 없음).

    Args:
        formula: 계산식 문자열 (`분자 ÷ 분모 × 배수` 꼴이면 분수로 그린다).

    Returns:
        화면 읽기용 원문을 숨겨 붙인 수식 마크업.
    """
    hidden = f'<span class="fc-visually-hidden">{escape(formula)}</span>'
    if " ÷ " in formula:
        num, rest = formula.split(" ÷ ", 1)
        if num.startswith("(") and num.endswith(")"):
            num = num[1:-1]
        if " × " in rest:
            den, mult = rest.split(" × ", 1)
            body = (
                f'<span class="fc-frac"><span class="fc-num">{escape(num)}</span>'
                f'<span class="fc-den">{escape(den)}</span></span>'
                f'<span class="fc-op">×</span><span class="fc-mult">{escape(mult)}</span>'
            )
        else:
            body = (
                f'<span class="fc-frac"><span class="fc-num">{escape(num)}</span>'
                f'<span class="fc-den">{escape(rest)}</span></span>'
            )
    else:
        body = f'<span class="fc-expr">{escape(formula)}</span>'
    return Markup(f'{hidden}<span class="fc-math" aria-hidden="true">{body}</span>')


def make_env() -> Environment:
    """사이트 템플릿용 Jinja2 환경을 만든다 (자동 이스케이프·StrictUndefined·전역·필터).

    Returns:
        `url`·`DISCLAIMER`·`LOGO`·메뉴(`MENU`·`nav_section`·`nav_crumbs`, `site/nav.py`) 전역과
        `marks`·`math` 필터를 등록한 환경.
    """
    env = Environment(
        loader=PackageLoader("fin_checkup.site", "templates"),
        autoescape=select_autoescape(enabled_extensions=("html", "xml", "svg"), default=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.globals.update(url=_url, DISCLAIMER=DISCLAIMER, LOGO=Markup(inline_mark_svg()))
    env.globals.update(MENU=nav.MENU, nav_section=nav.section, nav_crumbs=nav.crumbs)
    env.filters["marks"] = signal_marks
    env.filters["math"] = math_formula
    return env
