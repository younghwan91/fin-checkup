"""`ROADMAP.md` 가 낡은 상태를 사실처럼 말하지 않는지.

옛 로드맵은 병합된 PR(#176)을 "진행 중" 으로, 끝난 수정을 "고치고 있어" 로 두었고, 줄 번호는 리팩터링(#191)
한 번에 전부 밀렸다. 방문자는 그 문서를 열린 결함 목록으로 읽는다. 그래서 형식으로 막는다 — "지금" 에는
PR 번호를 두지 않고(병합되면 "끝난 것" 으로 옮긴다), 같은 항목이 "다음" 과 "끝난 것" 에 함께 있지 않으며,
감사 항목은 하나도 조용히 사라지지 않는다. 실제 PR 상태는 네트워크라 여기서 보지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "ROADMAP.md"
AUDIT = ROOT / "docs" / "audits" / "2026-12-static-audit.md"

_ID = re.compile(r"\b([ABCRSU])-(\d+)(?:~\1?-?(\d+))?")


def _text() -> str:
    return ROADMAP.read_text(encoding="utf-8")


def _section(title: str) -> str:
    text = _text()
    assert f"\n## {title}\n" in text, title
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def _ids(text: str) -> set[str]:
    """`A-1·A-2`, `B-7~B-10`, `R-8~R-11` 을 낱개 ID 로 편다."""
    out: set[str] = set()
    for kind, start, end in _ID.findall(text):
        last = int(end) if end else int(start)
        out.update(f"{kind}-{n}" for n in range(int(start), last + 1))
    return out


def _id_column(section: str) -> str:
    """표의 둘째 칸(ID) 만 모은다 — 내용 칸의 "R-8~R-11 을 찾은 작업" 같은 언급은 빼고."""
    cells = []
    for line in section.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if line.startswith("|") and len(parts) > 3 and not set(parts[2]) <= set("-: "):
            cells.append(parts[2])
    return " ".join(cells)


def test_sections_are_now_next_not_doing_and_done_in_that_order():
    text = _text()
    order = [text.index(f"\n## {t}\n") for t in ("지금", "다음", "하지 않는 것", "끝난 것")]
    assert order == sorted(order)


def test_now_has_no_pr_numbers():
    # 병합된 PR 이 "지금" 에 남는 길을 막는다 — PR 번호는 병합 뒤 "끝난 것" 에만.
    assert not re.search(r"#\d+", _section("지금"))


def test_no_stale_in_progress_wording():
    text = _text()
    for stale in ("진행 중", "고치고 있어", "고치고 있다"):
        assert stale not in text, stale


def test_nothing_is_both_next_and_done():
    upcoming = _ids(_id_column(_section("다음")))
    done = _ids(_id_column(_section("끝난 것")))
    assert upcoming and done
    assert not upcoming & done, sorted(upcoming & done)


def test_every_audit_finding_is_either_next_or_done():
    # 감사 요약 표의 항목(A-1~A-12, B-1~B-20, C-1)이 로드맵에서 조용히 사라지지 않게.
    summary = AUDIT.read_text(encoding="utf-8").split("## 요약", 1)[1].split("\n## ", 1)[0]
    findings = _ids(summary)
    assert {"A-1", "A-12", "B-20", "C-1"} <= findings
    tracked = _ids(_id_column(_section("다음"))) | _ids(_id_column(_section("끝난 것")))
    assert findings <= tracked, sorted(findings - tracked)


def test_done_lists_each_pr_once_newest_first():
    numbers = [int(m) for m in re.findall(r"^\| #(\d+)", _section("끝난 것"), re.M)]
    assert numbers == sorted(numbers, reverse=True)
    assert len(numbers) == len(set(numbers))


def test_locations_use_names_not_line_numbers():
    # `file.py:123` 은 리팩터링 한 번에 전부 틀린다(#191). 파일과 함수 이름으로.
    assert not re.search(r"\.(py|yml|md|html):\d+", _text())
