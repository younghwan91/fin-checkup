"""사이트 메뉴 4개와 이동 경로(빵부스러기) — viz 레인 R6 (`radical/REPORT.md` §4 IA).

메뉴는 회사 찾기 · 읽는 법 · 시장 · AI·API 넷뿐이다. 나란히 보기·관심종목은 메뉴에서 빠져 회사 페이지
버튼(`company/_actions.html`)과 꼬리글 링크로 간다. 주소는 하나도 바꾸지 않는다 — 어느 메뉴 아래인지만 정한다.

    회사 찾기  /         ├ c/<code>/ · compare/ · watch/
    읽는 법    learn/    ├ learn/<글>/ · m/ · m/<key>/
    시장       market/   ├ s/ · s/<code>/
    AI·API     agents/

이동 경로는 메뉴 맨 위 페이지가 아닌 곳(깊은 페이지)에만 단다. 마지막 칸(이 페이지 이름)은 고정 글이면 여기
표에서, 회사·지표·업종처럼 데이터에서 오는 이름이면 템플릿이 `{% set crumb = … %}` 로 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MenuItem:
    """메뉴 한 칸."""

    key: str
    label: str
    #: 사이트 안 경로 (`url()` 에 넘긴다). 빈 문자열은 홈.
    path: str


#: 메뉴 4개 — 순서 그대로 그린다.
MENU: tuple[MenuItem, ...] = (
    MenuItem("find", "회사 찾기", ""),
    MenuItem("learn", "읽는 법", "learn/"),
    MenuItem("market", "시장", "market/"),
    MenuItem("agents", "AI·API", "agents/"),
)
_BY_KEY = {m.key: m for m in MENU}

#: 첫 폴더 → 메뉴. 여기 없는 폴더(404 등)는 어느 메뉴도 강조하지 않는다.
_SECTION = {
    "c": "find",
    "compare": "find",
    "watch": "find",
    "learn": "learn",
    "m": "learn",
    "market": "market",
    "s": "market",
    "agents": "agents",
}

#: 중간 칸 — 메뉴와 깊은 페이지 사이의 목록 페이지.
_MIDDLE = {"m": ("지표", "m/"), "s": ("업종", "s/")}

#: 이름이 고정인 깊은 페이지의 마지막 칸 (출력 경로 → 이름, 그 페이지 h1 과 같다).
FIXED_NAMES = {
    "compare/index.html": "나란히 보기",
    "watch/index.html": "관심종목",
    "m/index.html": "지표",
    "s/index.html": "업종",
    "learn/first-read/index.html": "재무제표 처음 읽기",
    "learn/redflags/index.html": "위험 신호 해설",
    "learn/disclosures/index.html": "위험 공시 유형 해설",
    "learn/glossary/index.html": "용어집",
    "learn/sectors/index.html": "업종별 읽는 법",
}


@dataclass(frozen=True)
class Crumb:
    """이동 경로 한 칸. `path` 가 None 이면 지금 페이지(링크 없음)."""

    label: str
    path: str | None


def section(page_path: str) -> str | None:
    """이 페이지가 속한 메뉴 key.

    Args:
        page_path: 출력 폴더 기준 경로 (`c/005930/index.html`).

    Returns:
        메뉴 key. 홈은 "find", 어느 메뉴에도 속하지 않으면 None.
    """
    if page_path == "index.html":
        return "find"
    return _SECTION.get(page_path.split("/", 1)[0])


def is_menu_top(page_path: str) -> bool:
    """메뉴 맨 위 페이지인가 (홈·learn/·market/·agents/).

    Args:
        page_path: 출력 경로.

    Returns:
        메뉴 칸이 가리키는 바로 그 페이지면 True.
    """
    return any(page_path == m.path + "index.html" for m in MENU)


def crumbs(page_path: str, here: str = "") -> tuple[Crumb, ...]:
    """깊은 페이지의 이동 경로 — 메뉴 › (목록) › 이 페이지.

    Args:
        page_path: 출력 경로.
        here: 이 페이지 이름 (회사·지표·업종 이름). 비면 `FIXED_NAMES` 에서 찾는다.

    Returns:
        칸 목록. 메뉴 맨 위 페이지, 메뉴 밖 페이지(404), 이름을 모르는 페이지는 빈 튜플.
    """
    key = section(page_path)
    if key is None or is_menu_top(page_path):
        return ()
    name = here or FIXED_NAMES.get(page_path, "")
    if not name:
        return ()
    menu = _BY_KEY[key]
    trail = [Crumb(menu.label, menu.path)]
    folder = page_path.split("/", 1)[0]
    middle = _MIDDLE.get(folder)
    if middle is not None and page_path != middle[1] + "index.html":
        trail.append(Crumb(*middle))
    trail.append(Crumb(name, None))
    return tuple(trail)
