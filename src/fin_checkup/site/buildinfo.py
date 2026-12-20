"""빌드 메타 `/build.json` · 꼬리의 데이터 기준 줄 · 사업연도 신선도.

`build.json` 은 빌드가 다른 파일을 다 쓴 뒤 마지막에 쓴다(파일 수를 세야 해서) — `build.py`.
싣는 것: 빌드 시각(KST) · 기준 사업연도와 데이터에 있는 사업연도들 · 기대 사업연도
(`fiscal.default_fiscal_year`)와 그보다 오래됐는지 · 스냅샷 manifest 의 날짜 · 마지막 확인 날짜 ·
단계별 결과(`stages`) · git 커밋(앞 12자리) · 개수.

git 커밋은 앞 12자리만 싣는다 — 40자리 16진수는 가드(`guard.py` secret 규칙)가 DART 인증키로 본다.

신선도: 데이터의 가장 최근 사업연도가 `default_fiscal_year(빌드 날짜)` 보다 오래되면 빌드 로그와
`site check` 가 경고한다 (실패는 아니다 — 새 사업연도 수집은 D1, 사람이 판단한다).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fin_checkup.clock import kst_today
from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.fiscal import default_fiscal_year
from fin_checkup.onboarding import REPO_URL
from fin_checkup.snapshot import read_manifest

if TYPE_CHECKING:
    from fin_checkup.site.context import CompanyEntry, Site

BUILD_JSON = "build.json"
#: build.json 형식 판. 필드를 빼거나 뜻을 바꾸면 올린다.
SCHEMA_VERSION = 1
SHA_LENGTH = 12

_SHA = re.compile(r"^[0-9a-f]{7,40}$")


@dataclass(frozen=True)
class SnapshotInfo:
    """`snapshot import` 한 스냅샷의 manifest 중 사이트가 보이는 것."""

    built_on: str
    built_at: str
    bsns_years: tuple[int, ...]

    def as_json(self) -> dict[str, Any]:
        """build.json 의 `snapshot` 필드 값.

        Returns:
            `built_on`·`built_at`·`bsns_years`(리스트) dict.
        """
        return {"built_on": self.built_on, "built_at": self.built_at, "bsns_years": list(self.bsns_years)}


def read_snapshot_info(src_dir: Path | str) -> SnapshotInfo:
    """스냅샷을 푼 폴더(manifest.json 이 있는 곳)에서. 없거나 깨졌으면 `SnapshotError`.

    Args:
        src_dir: manifest.json 이 있는 폴더.

    Returns:
        manifest 중 사이트가 보이는 값.

    Raises:
        SnapshotError: manifest 가 없거나 깨졌을 때 (`read_manifest`).
    """
    manifest = read_manifest(src_dir)
    return SnapshotInfo(
        built_on=str(manifest.get("built_on", "")),
        built_at=str(manifest.get("built_at", "")),
        bsns_years=tuple(int(y) for y in manifest.get("bsns_years") or ()),
    )


def git_sha() -> str | None:
    """빌드한 코드의 커밋 앞 12자리. Actions 는 GITHUB_SHA, 로컬은 git. 모르면 None.

    Returns:
        소문자 16진수 커밋 앞 `SHA_LENGTH` 자리. git 이 없거나 형식이 다르면 None.
    """
    sha = os.environ.get("GITHUB_SHA", "").strip().lower()
    if not sha:
        try:
            done = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
                cwd=Path(__file__).parent,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        sha = done.stdout.strip().lower() if done.returncode == 0 else ""
    return sha[:SHA_LENGTH] if _SHA.match(sha) else None


def data_years(companies: Iterable[CompanyEntry]) -> list[int]:
    """페이지가 생기는 회사들의 계산에 쓰인 사업연도 전부.

    Args:
        companies: 회사들.

    Returns:
        겹치지 않는 사업연도, 오름차순.
    """
    return sorted({f.bsns_year for e in companies for f in e.checkup.history})


def freshness_warning(newest: int | None, today: date) -> str:
    """가장 최근 사업연도가 기대값보다 오래됐으면 경고 문장, 아니면 빈 문자열.

    Args:
        newest: 데이터의 가장 최근 사업연도. 없으면 None.
        today: 기준 날짜.

    Returns:
        경고 문장. 신선하면 빈 문자열.
    """
    expected = default_fiscal_year(today)
    if newest is not None and newest >= expected:
        return ""
    have = f"{newest} 사업연도" if newest is not None else "사업연도 없음"
    return (
        f"데이터의 가장 최근이 {have}인데 {today.isoformat()} 기준 기대값은 {expected} 사업연도다 "
        f"(fiscal.default_fiscal_year). 새 사업연도 수집·스냅샷이 필요할 수 있다."
    )


def build_json(site: Site, built_at: datetime, sha: str | None, counts: dict[str, int]) -> dict[str, Any]:
    """`/build.json` 의 내용을 만든다.

    Args:
        site: 빌드 공유 상태.
        built_at: 빌드 시각.
        sha: 커밋 앞 12자리. 모르면 None.
        counts: 파일 종류별 개수.

    Returns:
        build.json 으로 쓸 dict.
    """
    years = data_years(site.companies)
    feed = site.disclosures
    return {
        "schema_version": SCHEMA_VERSION,
        "disclaimer": DISCLAIMER,
        "built_at": built_at.isoformat(timespec="seconds"),
        "built_on": site.built_on.isoformat(),
        "fiscal_year": site.year,
        "fiscal_years_in_data": years,
        "expected_fiscal_year": default_fiscal_year(site.built_on),
        "fresh": not freshness_warning(max(years, default=None), site.built_on),
        "snapshot": site.snapshot.as_json() if site.snapshot else None,
        "disclosures": None
        if feed is None
        else {"begin": feed.begin.isoformat(), "end": feed.end.isoformat(), "count": len(feed.items)},
        "checked_on": site.checked_on.isoformat() if site.checked_on else None,
        "stages": stages(site),
        "git_sha": sha,
        # 계산 코드의 출처 — 이 빌드를 만든 저장소(`git_sha` 가 가리키는 곳).
        "source_code": REPO_URL,
        "counts": counts,
    }


def stages(site: Site) -> dict[str, str]:
    """build.json 의 `stages` — 빌드가 건너뛰거나 실패한 단계를 숨기지 않는다.

    `disclosures`: ok(공시를 실었다) · failed(가져오기·읽기 실패) · skipped(요청하지 않음 — 키 없음 등).
    `images`: ok(공유 카드 PNG 를 만들었다) · skipped(`--no-images` 또는 글꼴 없음).

    Args:
        site: 빌드 공유 상태.

    Returns:
        단계 이름 → 결과.
    """
    if site.disclosures is not None:
        disclosures = "ok"
    elif site.disclosures_failed:
        disclosures = "failed"
    else:
        disclosures = "skipped"
    return {"disclosures": disclosures, "images": "ok" if site.og_images else "skipped"}


def dump(doc: dict[str, Any]) -> str:
    """build.json 문서를 파일 내용으로.

    Args:
        doc: build.json 내용.

    Returns:
        들여쓴 JSON 문자열 (끝에 줄바꿈).
    """
    return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"


def check_freshness(out: Path, today: date | None = None) -> str:
    """빌드 폴더의 build.json 으로 신선도 경고 (`site check`). build.json 이 없으면 빈 문자열.

    Args:
        out: 빌드 출력 폴더.
        today: 기준 날짜. None 이면 `kst_today()`.

    Returns:
        경고 문장. 신선하거나 build.json 이 없으면 빈 문자열, 읽지 못하면 그 사실을 적은 문장.
    """
    path = out / BUILD_JSON
    if not path.is_file():
        return ""
    try:
        years = json.loads(path.read_text(encoding="utf-8")).get("fiscal_years_in_data") or []
    except (ValueError, AttributeError):
        return f"{BUILD_JSON} 를 읽지 못했다"
    return freshness_warning(max((int(y) for y in years), default=None), today or kst_today())
