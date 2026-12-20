"""PyPI 긴 설명(`README.pypi.md`)을 `README.md` 에서 만든다.

    uv run python scripts/pypi_readme.py           # 다시 쓴다
    uv run python scripts/pypi_readme.py --check   # 다르면 종료 코드 1 (CI·테스트)

PyPI 는 README 의 상대 링크·이미지를 풀지 못한다(`docs/images/demo.gif`, `LICENSE` …가 깨진 링크가 된다).
그래서 상대 경로를 그 버전 태그의 GitHub 주소로 바꾼다 — 링크는 `blob/v<버전>/`, 이미지는
`raw.githubusercontent.com/…/v<버전>/`. `<picture>` 는 `<img>` 하나로 줄인다
(PyPI 는 다크 모드 원본을 고르지 않는다).

빌드 플러그인(hatch-fancy-pypi-readme 등)을 쓰지 않는 까닭: `.mcpb` 번들이 사용자 컴퓨터에서 같은
`pyproject.toml` 로 hatchling 빌드를 한다. 빌드 의존성이 늘면 첫 실행의 실패 지점이 하나 는다.
생성 파일을 체크인하고 `--check` 로 묶는다(`scripts/sync_agent_skills.py` 와 같은 방식).
README.md 나 버전을 바꾸면 이 스크립트를 다시 돌린다.

표준 라이브러리만 쓴다 — 의존성 설치 없이 `python scripts/pypi_readme.py --check` 로 돈다.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "README.md"
TARGET = ROOT / "README.pypi.md"
REPO = "younghwan91/fin-checkup"
#: MCP Registry 가 PyPI 패키지의 소유를 확인하는 표시(server.json 의 name 과 같다). 화면에는 보이지 않는다.
MCP_NAME = "io.github.younghwan91/fin-checkup"
IMAGE_EXT = (".png", ".gif", ".jpg", ".jpeg", ".svg", ".webp")
HEADER = (
    "<!-- 생성 파일: scripts/pypi_readme.py 가 README.md 에서 만든다. 고치려면 README.md 를 고친다. -->\n"
    f"<!-- mcp-name: {MCP_NAME} -->\n"
)

_MD_LINK = re.compile(r"\]\(([^)\s]+)\)")
_HTML_ATTR = re.compile(r'\b(src|href|srcset)="([^"]+)"')
_PICTURE = re.compile(r"<picture>.*?(<img\b[^>]*>).*?</picture>", re.S)


def project_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def is_relative(target: str) -> bool:
    return not re.match(r"^([a-z][a-z0-9+.-]*:|#|//)", target, re.I)


def absolute(target: str, version: str) -> str:
    """상대 경로 → 그 버전 태그의 GitHub 주소. 절대 주소·앵커는 그대로."""
    if not is_relative(target):
        return target
    path = target.removeprefix("./")
    bare = path.split("#", 1)[0].split("?", 1)[0]
    if bare.lower().endswith(IMAGE_EXT):
        return f"https://raw.githubusercontent.com/{REPO}/v{version}/{path}"
    return f"https://github.com/{REPO}/blob/v{version}/{path}"


def render(text: str, version: str) -> str:
    text = _PICTURE.sub(lambda m: m.group(1), text)
    text = _MD_LINK.sub(lambda m: f"]({absolute(m.group(1), version)})", text)
    text = _HTML_ATTR.sub(lambda m: f'{m.group(1)}="{absolute(m.group(2), version)}"', text)
    return HEADER + text


def relative_links(text: str) -> list[str]:
    """남은 상대 링크·이미지 (가드용)."""
    found = [m.group(1) for m in _MD_LINK.finditer(text)]
    found += [m.group(2) for m in _HTML_ATTR.finditer(text)]
    return [t for t in found if is_relative(t)]


def build() -> str:
    return render(SOURCE.read_text(encoding="utf-8"), project_version())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="다시 만든 결과가 체크인된 파일과 같은지만 본다")
    args = parser.parse_args(argv)
    want = build()
    if args.check:
        have = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
        if have != want:
            print(
                "README.pypi.md 가 README.md·pyproject 버전과 어긋난다 — "
                "`uv run python scripts/pypi_readme.py` 로 다시 만들어 함께 커밋한다.",
                file=sys.stderr,
            )
            return 1
        print("README.pypi.md 동기화됨")
        return 0
    TARGET.write_text(want, encoding="utf-8", newline="\n")
    print(f"{TARGET.name} ← {SOURCE.name} (v{project_version()})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
