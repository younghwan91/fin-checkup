"""시장 집계 이력 `/api/market/history.json` — 지표마다 신호별 회사 수와 중앙값을, 바뀐 날만 한 줄씩.

사이트는 매일 다시 만들어지지만 시장 전체 집계를 남기지 않는다(Pages 아티팩트 1일, data-* 릴리스 7개).
그래서 "공시 시즌 동안 🔴 비율이 어떻게 바뀌었나" 를 나중에 보일 방법이 없다. 라이브 사이트의 지난 파일을
받아 오늘 줄을 붙여 다시 싣는다 — IndexNow(`page-digests.json`)가 지난 배포의 지문을 쓰는 방식과 같다.

- 라이브에 파일이 없으면(404 — 처음 한 번) 빈 이력에서 시작한다. 404 가 아닌 실패(네트워크·시간 초과·깨진
  JSON)는 빌드를 멈춘다 — 빈 이력으로 덮어쓰면 그동안의 기록이 사라진다(`HistoryFetchError`).
- 줄의 숫자는 `/market/` 을 그리는 바로 그 `Distribution` 에서 옮긴다(`history_row`). 두 번 계산하지 않는다.
  ⚫ 는 `unknown` 칸에 세고 0 이나 값이 되지 않는다. 중앙값은 값이 있는 회사만으로, 표본이 모자라면 null.
- 직전 줄과 `signals`·`median` 이 같으면 붙이지 않는다(데이터는 대개 그대로다).
- `site check --history-baseline`(Pages 에선 `python -m fin_checkup.site.history check`)이 새 이력이
  라이브보다 줄었으면 막는다(`check_history_shrink`). 일부러 지웠다면 Pages 수동 실행의 `allow_shrink` 로
  넘긴다.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.metrics.signals import SIGNAL_ORDER
from fin_checkup.site.guard import Violation

if TYPE_CHECKING:
    from fin_checkup.site.context import Site
    from fin_checkup.site.groups import Distribution

#: 사이트 안 경로.
HISTORY_PATH = "api/market/history.json"
#: 필드를 빼거나 뜻을 바꿀 때만 올린다 (더하는 건 그대로).
SCHEMA_VERSION = 1
TIMEOUT = 30
#: 한 줄의 신호 칸 — `Signal` 값 그대로(`api/c/*.json` 의 `signal.key` 와 같은 낱말).
SIGNAL_KEYS = tuple(s.value for s in SIGNAL_ORDER)

Opener = Callable[..., Any]


class HistoryFetchError(RuntimeError):
    """라이브 이력을 404 가 아닌 이유로 받지 못했다 — 빌드를 멈춘다(빈 이력으로 덮어쓰지 않게)."""


def _rows(doc: Any) -> list[dict[str, Any]]:
    """받은 문서의 `rows`. 모양이 틀리면 ValueError.

    Args:
        doc: JSON 으로 읽은 값.

    Returns:
        줄 목록.

    Raises:
        ValueError: 객체가 아니거나 `rows` 가 객체의 목록이 아닐 때.
    """
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("rows 가 객체의 목록이 아니다")
    return rows


def live_history(base_url: str, opener: Opener | None = None) -> list[dict[str, Any]]:
    """라이브 사이트의 시장 집계 이력. 404 면 빈 목록.

    Args:
        base_url: 사이트 절대주소.
        opener: `urlopen` 과 같은 모양의 함수 (테스트용). None 이면 `urllib.request.urlopen`.

    Returns:
        지난 배포의 줄 목록 (오래된 것부터).

    Raises:
        HistoryFetchError: 404 가 아닌 HTTP 오류·연결 실패·시간 초과·깨진 JSON.
    """
    url = base_url.rstrip("/") + "/" + HISTORY_PATH
    opener = opener or urllib.request.urlopen
    try:
        with opener(url, timeout=TIMEOUT) as response:
            return _rows(json.loads(response.read().decode("utf-8")))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return []
        raise HistoryFetchError(f"라이브 {HISTORY_PATH} HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
        raise HistoryFetchError(f"라이브 {HISTORY_PATH} 를 읽지 못했다 ({reason})") from exc


def _median(value: float | None) -> float | None:
    """중앙값을 JSON 에 — 소수 여섯째 자리. 없으면 null (0 으로 채우지 않는다).

    Args:
        value: `Distribution.median`.

    Returns:
        반올림한 값 또는 None.
    """
    if value is None or not math.isfinite(value):
        return None
    return round(value, 6)


def history_row(site: Site, dists: Sequence[Distribution], git_sha: str | None) -> dict[str, Any]:
    """오늘 줄 — `/market/` 을 그린 분포에서 그대로 옮긴다.

    Args:
        site: 빌드 중인 사이트.
        dists: `/market/` 의 지표별 분포 (`metric_blocks` 의 `dist`).
        git_sha: 빌드한 코드의 커밋 (숫자가 뛴 원인이 데이터인지 계산식인지 가리려고).

    Returns:
        `built_on`·`fiscal_year`·`snapshot`·`git_sha`·`companies`·`signals`·`median`.
    """
    return {
        "built_on": site.built_on.isoformat(),
        "fiscal_year": site.year,
        "snapshot": site.snapshot.built_on if site.snapshot else None,
        "git_sha": git_sha,
        "companies": len(site.current_companies),
        "signals": {d.key: {s.signal.value: s.count for s in d.signals} for d in dists},
        "median": {d.key: _median(d.median) for d in dists},
    }


def append_row(rows: Sequence[dict[str, Any]], row: dict[str, Any]) -> list[dict[str, Any]]:
    """직전 줄과 `signals`·`median` 이 다를 때만 붙인다.

    Args:
        rows: 지난 줄들.
        row: 오늘 줄.

    Returns:
        새 줄 목록 (원래 목록은 바꾸지 않는다).
    """
    out = list(rows)
    if out and out[-1].get("signals") == row["signals"] and out[-1].get("median") == row["median"]:
        return out
    out.append(row)
    return out


def dump(rows: Sequence[dict[str, Any]]) -> str:
    """파일 본문 — 머리 몇 줄 + 한 줄에 하나씩 (diff 로 읽기 좋게, 들여쓰기 없이 작게).

    Args:
        rows: 줄 목록.

    Returns:
        JSON 텍스트.
    """
    head = {"schema_version": SCHEMA_VERSION, "disclaimer": DISCLAIMER}
    lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows]
    body = ",\n".join(lines)
    prefix = json.dumps(head, ensure_ascii=False)[:-1]
    return f'{prefix}, "rows": [\n{body}\n]}}\n' if lines else f'{prefix}, "rows": []}}\n'


def _row_count(path: Path) -> int | None:
    """이력 파일의 줄 수. 없거나 읽지 못하면 None.

    Args:
        path: history.json 경로.

    Returns:
        줄 수 또는 None.
    """
    try:
        return len(_rows(json.loads(path.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return None


def check_history_shrink(out: Path, baseline: Path) -> list[Violation]:
    """새 이력의 줄이 라이브(`baseline`)보다 적으면 위반 — 이력은 붙이기만 한다.

    직전 이력이 없거나 읽지 못하면(첫 배포·404) 비교하지 않는다. 일부러 줄였다면 이 검사를 빼고 돌린다
    (Pages 수동 실행의 `allow_shrink`).

    Args:
        out: 빌드 출력 폴더.
        baseline: 지난 배포의 history.json.

    Returns:
        `history` 위반 목록 (많아야 하나).
    """
    before = _row_count(baseline)
    if not before:
        return []
    now = _row_count(out / HISTORY_PATH)
    if now is None:
        return [Violation(HISTORY_PATH, "history", "시장 집계 이력을 읽지 못했다")]
    if now >= before:
        return []
    return [
        Violation(
            HISTORY_PATH,
            "history",
            f"시장 집계 이력이 {now:,}줄로 지난 배포 {before:,}줄보다 적다 — 라이브 이력을 받지 못하고"
            " 새로 시작했는지 확인. 줄인 게 맞으면 수동 실행에서 allow_shrink",
        )
    ]


def main(argv: list[str] | None = None) -> int:
    """`python -m fin_checkup.site.history check <출력 폴더> <지난 history.json>` — 이력 줄 수만 본다.

    `site check --history-baseline` 과 같은 검사지만 사이트 전체 가드를 다시 돌리지 않는다(Pages 단계용).

    Args:
        argv: 명령줄 인자 (None 이면 sys.argv).

    Returns:
        종료 코드. 위반이 있으면 1.
    """
    import argparse

    parser = argparse.ArgumentParser(prog="python -m fin_checkup.site.history")
    sub = parser.add_subparsers(dest="action", required=True)
    p_check = sub.add_parser("check", help="새 이력이 지난 배포보다 줄었으면 종료 코드 1")
    p_check.add_argument("out_dir", help="site build 의 출력 폴더")
    p_check.add_argument("baseline", help="지난 배포의 api/market/history.json")
    args = parser.parse_args(argv)
    violations = check_history_shrink(Path(args.out_dir), Path(args.baseline))
    for violation in violations:
        print(violation)
    if not violations:
        print(f"시장 집계 이력: {_row_count(Path(args.out_dir) / HISTORY_PATH) or 0:,}줄, 줄지 않았다")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
