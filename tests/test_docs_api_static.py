"""`docs/api-static.md` 와 영어판 `docs/api-static.en.md` 가 같은 스키마를 말하는지 (#50).

번역본은 설명만 옮긴다. 표의 필드 이름·경로·값(백틱 안)은 원문과 같아야 해외 개발자가 영어판만 보고도
실제 JSON 과 맞는 코드를 짠다. 원문에 필드가 늘면 영어판도 따라 늘어야 이 테스트가 통과한다.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KO = ROOT / "docs" / "api-static.md"
EN = ROOT / "docs" / "api-static.en.md"


def _sections(text: str) -> list[list[str]]:
    """`## ` 제목마다 백틱 안 파일 경로 — 괄호 안 설명은 번역되지만 경로는 두 언어에서 같아야 한다."""
    return [re.findall(r"`([^`]+)`", line) for line in text.splitlines() if line.startswith("## ")]


def _table_fields(text: str) -> list[set[str]]:
    """표마다 첫 칸의 백틱 이름들 (필드 이름)."""
    tables: list[set[str]] = []
    current: set[str] | None = None
    for line in text.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            first = line.split("|")[1]
            names = set(re.findall(r"`([^`]+)`", first))
            if current is None:
                current = set()  # 머리줄
            else:
                current |= names
        elif current is not None:
            tables.append(current)
            current = None
    if current is not None:
        tables.append(current)
    return tables


def _backticks(text: str) -> set[str]:
    return set(re.findall(r"`([^`]+)`", text))


def test_english_doc_has_the_same_sections_and_table_fields():
    ko, en = KO.read_text(encoding="utf-8"), EN.read_text(encoding="utf-8")
    assert _sections(ko) == _sections(en)
    assert _table_fields(ko) == _table_fields(en)


def test_english_doc_keeps_every_identifier_path_and_value():
    # 원문의 백틱 안 값(필드·경로·열거값·파일 이름)은 영어판에도 그대로 있어야 한다.
    # 한글이 든 백틱(예: 표시 문자열 `1.2조원`)도 실제 JSON 값이라 그대로 둔다.
    ko, en = KO.read_text(encoding="utf-8"), EN.read_text(encoding="utf-8")
    assert _backticks(ko) - _backticks(en) == set()


def test_english_doc_keeps_the_disclaimer_paragraph():
    en = EN.read_text(encoding="utf-8")
    assert "not investment advice" in en and "`disclaimer`" in en


def test_both_languages_link_to_each_other_and_readme_en_points_to_english():
    ko, en = KO.read_text(encoding="utf-8"), EN.read_text(encoding="utf-8")
    assert "(api-static.en.md)" in ko.split("\n\n")[1]
    assert "(api-static.md)" in en.split("\n\n")[1]
    readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
    assert "docs/api-static.en.md" in readme_en and "(docs/api-static.md)" not in readme_en
