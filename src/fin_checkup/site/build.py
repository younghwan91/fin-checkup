"""캐시 → 회사별 건강검진 → 등록된 페이지 전부 → 출력 폴더.

**DART 를 부르지 않는다.** 인증키를 비운 설정으로 `CheckupService` 를 만들고
`allow_fetch=False` 로 돌린다 — 캐시에 없는 회사·연도는 페이지가 생기지 않을 뿐이다.
데이터 수집은 `scripts/collect_universe.py` 의 일이다.

출력 폴더는 매번 비우고 다시 쓴다(지난 빌드의 회사가 남지 않게). 실수로 다른 폴더를
지우지 않도록, 비어 있지 않은 폴더는 빌드가 남긴 표식(`MARKER`)이 있을 때만 비운다.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime
from multiprocessing import get_context
from pathlib import Path
from typing import Any

from fin_checkup.clock import kst_now, kst_today
from fin_checkup.config import Settings
from fin_checkup.models import CorpCode
from fin_checkup.quarter import latest_quarters
from fin_checkup.service import Checkup, CheckupService
from fin_checkup.site import incremental
from fin_checkup.site.buildinfo import (
    BUILD_JSON,
    SnapshotInfo,
    build_json,
    data_years,
    dump,
    freshness_warning,
    git_sha,
)
from fin_checkup.site.context import OG_IMAGE_PAGE, CompanyEntry, Site, safe_output_path
from fin_checkup.site.disclosures import DisclosureFeed, as_feed
from fin_checkup.site.images.fonts import INSTALL_HINT, FontSet, resolve_fonts
from fin_checkup.site.incremental import BuildCache
from fin_checkup.site.peer_values import build_peer_index
from fin_checkup.site.registry import Output, load_pages
from fin_checkup.site.render import make_env
from fin_checkup.site.sitemap import crawl_outputs, is_indexable
from fin_checkup.storage import Cache

MARKER = ".fin-checkup-site"
#: 추이·급변에 쓰는 연수. 캐시에 있는 해만큼만 쓰인다.
HISTORY_YEARS = 5
#: `--jobs` 를 쓰는 최소 일감 (일꾼당 회사 수). 프로세스를 띄우는 값(~1초)보다 계산이 짧으면 손해다.
PARALLEL_MIN_PER_JOB = 25

Progress = Callable[[int, int], None]

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BuildReport:
    """빌드 한 번의 결과 — 회사·파일 수, 걸린 시간, 경고."""

    companies: int
    #: 상장사·재무가 있는데 건강검진을 못 만든 회사 (종목코드 형식 이상 포함).
    skipped: int
    files: int
    #: 기준 사업연도 보고서가 아직 없어 직전 연도로 남긴 회사 (`CompanyEntry.pending_year`).
    #: `companies` 에 든다.
    pending: int
    load_seconds: float
    render_seconds: float
    #: 페이지 이름 → (파일 수, 걸린 초). 공유 카드 PNG 처럼 무거운 페이지의 시간을 따로 본다.
    pages: dict[str, tuple[int, float]] = field(default_factory=dict)
    #: PNG 를 못 만든 이유 (글꼴 없음). 만들었거나 --no-images 면 빈 문자열.
    image_warning: str = ""
    #: 빌드는 됐지만 사람이 봐야 할 것 (오래된 사업연도 등 — buildinfo.freshness_warning).
    warnings: list[str] = field(default_factory=list)
    #: `--incremental` 일 때 캐시 재사용 요약. 아니면 빈 문자열.
    cache_summary: str = ""

    @property
    def per_company_ms(self) -> float:
        """회사 하나에 든 평균 시간 (불러오기 + 렌더).

        Returns:
            밀리초. 회사가 없으면 0.0.
        """
        if not self.companies:
            return 0.0
        return (self.load_seconds + self.render_seconds) / self.companies * 1000


def _offline_service(cache: Cache) -> CheckupService:
    """인증키 없는 서비스. 캐시 미스가 DART 호출로 번질 길을 아예 없앤다.

    Args:
        cache: 읽을 캐시.

    Returns:
        인증키를 비운 설정의 건강검진 서비스.
    """
    return CheckupService(cache, settings=Settings(_env_file=None, dart_api_key=""))


def _valid_stock_code(code: str) -> bool:
    """출력 경로에 넣어도 되는 종목코드인가 (6자리 대문자 영숫자).

    Args:
        code: 종목코드.

    Returns:
        형식에 맞으면 True.
    """
    # KRX 단축코드는 6자리 영숫자(신형은 영문 포함). 경로에 들어가므로 엄격히 본다.
    return len(code) == 6 and code.isascii() and code.isalnum() and code.upper() == code


def _checkup_key(fingerprint: str, year: int, corp: CorpCode) -> str:
    """회사 건강검진의 증분 캐시 열쇠 — 코드 판·데이터 지문·연도·회사.

    Args:
        fingerprint: 데이터 지문 (`incremental.data_fingerprint`).
        year: 이력의 마지막 사업연도 (직전 연도로 남기는 회사는 기준연도 - 1).
        corp: 회사.

    Returns:
        열쇠 (SHA-256 16진수).
    """
    return incremental.key(
        "checkup", incremental.code_version(), fingerprint, year, HISTORY_YEARS,
        corp.corp_code, corp.stock_code, corp.corp_name,
    )


#: 건강검진 일감 하나 — (회사, 이력의 마지막 사업연도).
Task = tuple[CorpCode, int]


async def _run_corps(service: CheckupService, corps: list[Task]) -> list[Checkup | None]:
    """회사들의 건강검진을 캐시만으로 차례로 만든다. 종목코드 형식이 이상하면 None.

    Args:
        service: 인증키 없는 건강검진 서비스.
        corps: (회사, 마지막 사업연도)들.

    Returns:
        회사 순서대로 건강검진 결과 (못 만들면 None).
    """
    results: list[Checkup | None] = []
    for corp, end_year in corps:
        data = None
        if _valid_stock_code(corp.stock_code):
            data = await service.run(corp, end_year=end_year, years=HISTORY_YEARS, allow_fetch=False)
        results.append(data)
    return results


def _run_chunk(db_path: str, corps: list[Task]) -> list[Checkup | None]:
    """`--jobs` 일꾼 프로세스. 같은 DB 를 읽기 전용으로 따로 연다 (읽기 전용이면 여럿이 함께 열 수 있다).

    Args:
        db_path: 캐시 DB 경로.
        corps: 이 일꾼이 맡은 (회사, 마지막 사업연도)들.

    Returns:
        회사 순서대로 건강검진 결과 (못 만들면 None).
    """
    with Cache(db_path, read_only=True) as cache:
        return asyncio.run(_run_corps(_offline_service(cache), corps))


def _run_parallel(
    cache: Cache, corps: list[Task], jobs: int, done: Callable[[int], None]
) -> list[Checkup | None]:
    """회사들을 덩어리로 나눠 일꾼 프로세스 여러 개로 계산한다.

    Args:
        cache: 읽기 전용으로 연 캐시 (일꾼이 같은 DB 경로를 따로 연다).
        corps: 계산할 (회사, 마지막 사업연도)들.
        jobs: 일꾼 수.
        done: 덩어리가 끝날 때마다 끝난 회사 수로 부르는 함수.

    Returns:
        `corps` 순서대로 건강검진 결과 (못 만들면 None).

    Raises:
        Exception: 일꾼 프로세스에서 난 예외를 그대로 (`future.result()`).
    """
    # 덩어리를 일꾼 수보다 잘게 — 늦게 끝나는 덩어리 하나가 전체를 붙잡지 않게.
    size = max(1, len(corps) // (jobs * 4))
    chunks = [corps[i : i + size] for i in range(0, len(corps), size)]
    results: list[list[Checkup | None] | None] = [None] * len(chunks)
    with ProcessPoolExecutor(max_workers=jobs, mp_context=get_context("spawn")) as pool:
        futures = {
            pool.submit(_run_chunk, str(cache.db_path), chunk): i for i, chunk in enumerate(chunks)
        }
        for future in as_completed(futures):
            i = futures[future]
            results[i] = future.result()
            done(len(chunks[i]))
    return [data for chunk in results for data in chunk or []]


async def collect_companies(
    cache: Cache,
    year: int,
    limit: int | None = None,
    progress: Progress | None = None,
    jobs: int = 1,
    build_cache: BuildCache | None = None,
) -> tuple[list[CompanyEntry], int]:
    """(페이지를 만들 회사, 건너뛴 수). 캐시만 읽는다.

    기준 사업연도 재무가 없고 직전 사업연도 재무만 있는 상장사(지각 제출, 12월 결산이 아닌 회사)는
    직전 연도로 그리고 `pending_year` 를 단다 — 4/1 기준연도 전환 날 페이지가 사라지지 않게. 그보다
    오래된 해만 있는 회사는 넣지 않는다.

    `build_cache` 가 있으면 열쇠(코드 판·데이터 지문·회사)가 같은 건강검진은 다시 계산하지 않는다.
    `jobs` > 1 이고 DB 를 읽기 전용으로 열었으면 남은 회사를 프로세스 여러 개로 나눠 계산한다.

    Args:
        cache: 읽을 캐시.
        year: 기준 사업연도.
        limit: 앞에서부터 이만큼만 (None 이면 전부).
        progress: (끝난 수, 전체 수) 로 부르는 진행 알림.
        jobs: 일꾼 프로세스 수.
        build_cache: 증분 빌드 캐시. None 이면 쓰지 않는다.

    Returns:
        (페이지를 만들 회사, 건너뛴 수), 종목코드순. 기준·직전 사업연도 재무가 다 없는 회사는 목록에 없다.
    """
    current = cache.list_listed_with_statements(year)
    have = {c.corp_code for c in current}
    behind = [c for c in cache.list_listed_with_statements(year - 1) if c.corp_code not in have]
    tasks: list[Task] = sorted(
        [(c, year) for c in current] + [(c, year - 1) for c in behind], key=lambda t: t[0].stock_code
    )
    if limit is not None:
        tasks = tasks[:limit]

    finished = 0

    def done(n: int) -> None:
        """끝난 회사 수를 늘리고 진행 알림을 부른다.

        Args:
            n: 이번에 끝난 회사 수.
        """
        nonlocal finished
        for _ in range(n):
            finished += 1
            if progress is not None:
                progress(finished, len(tasks))

    results: dict[str, Checkup | None] = {}
    keys: dict[str, str] = {}
    if build_cache is not None:
        fingerprint = incremental.data_fingerprint(cache)
        for corp, end_year in tasks:
            keys[corp.corp_code] = _checkup_key(fingerprint, end_year, corp)
            cached = build_cache.get_object(keys[corp.corp_code])
            if cached is not incremental.MISSING:
                results[corp.corp_code] = cached
                done(1)

    todo = [t for t in tasks if t[0].corp_code not in results]
    if jobs > 1 and cache.read_only and len(todo) >= jobs * PARALLEL_MIN_PER_JOB:
        computed = _run_parallel(cache, todo, jobs, done)
    else:
        if jobs > 1 and todo and not cache.read_only:
            log.info("DB 를 쓰기 모드로 열어 --jobs 를 쓰지 않는다 (다른 프로세스가 열 수 없다)")
        service = _offline_service(cache)
        computed = []
        for task in todo:
            computed += await _run_corps(service, [task])
            done(1)
    for (corp, _), data in zip(todo, computed, strict=True):
        results[corp.corp_code] = data
        if build_cache is not None:
            build_cache.put_object(keys[corp.corp_code], data)

    entries: list[CompanyEntry] = []
    skipped = 0
    for corp, end_year in tasks:
        data = results[corp.corp_code]
        if data is None or data.history[-1].bsns_year != end_year:
            skipped += 1
        else:
            pending = year if end_year != year else None
            entries.append(CompanyEntry(corp=corp, checkup=data, pending_year=pending))
    return entries, skipped


def _prepare_out(out: Path) -> None:
    """출력 폴더를 비우고 표식을 남긴다. 표식 없는 폴더는 지우지 않는다.

    Args:
        out: 출력 폴더.

    Raises:
        FileExistsError: 폴더가 비어 있지 않은데 `MARKER` 가 없을 때.
    """
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).exists():
            raise FileExistsError(
                f"{out} 가 비어 있지 않고 사이트 빌드 폴더 표식({MARKER})이 없다. "
                "다른 폴더를 지우지 않도록 멈춘다 — 빈 폴더나 새 경로를 지정하세요."
            )
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("fin-checkup site build output — 빌드마다 통째로 지워진다.\n", encoding="utf-8")


def _write(out: Path, output: Output) -> None:
    """출력 파일 하나를 쓴다 (문자열은 UTF-8).

    Args:
        out: 출력 폴더.
        output: 쓸 파일.

    Raises:
        ValueError: 경로가 출력 폴더 밖으로 나갈 때 (`safe_output_path`).
    """
    target = out / safe_output_path(output.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(output.content, bytes):
        target.write_bytes(output.content)
    else:
        target.write_text(output.content, encoding="utf-8")


def _image_fonts(images: bool, fonts: FontSet | None) -> tuple[FontSet | None, str]:
    """(PNG 에 쓸 글꼴, 못 만드는 이유). --no-images 면 이유 없이 None.

    Args:
        images: PNG 를 만들지 (`--no-images` 면 False).
        fonts: 넘겨받은 글꼴. None 이면 시스템에서 찾는다.

    Returns:
        (글꼴 또는 None, 못 만드는 이유 또는 빈 문자열).
    """
    if not images:
        return None, ""
    fonts = fonts or resolve_fonts()
    if fonts is None:
        return None, f"공유 카드 PNG 를 건너뛴다(og:image 도 내지 않는다) — {INSTALL_HINT}"
    return fonts, ""


def missing_image_fonts() -> str:
    """공유 카드 PNG 를 못 만드는 이유 (한국어 글꼴 없음). 만들 수 있으면 빈 문자열 (`--require-images`).

    Returns:
        이유 문장 또는 빈 문자열.
    """
    return _image_fonts(True, None)[1]


async def build_site(
    cache: Cache,
    out: Path,
    year: int,
    limit: int | None = None,
    base_url: str = "/",
    built_on: date | None = None,
    progress: Progress | None = None,
    images: bool = True,
    image_workers: int = 1,
    fonts: FontSet | None = None,
    disclosures: DisclosureFeed | dict[str, Any] | None = None,
    built_at: datetime | None = None,
    snapshot: SnapshotInfo | None = None,
    jobs: int = 1,
    incremental_dir: Path | None = None,
    market_history: list[dict[str, Any]] | None = None,
    disclosures_failed: bool = False,
    checked_on: date | None = None,
) -> BuildReport:
    """images=False 거나 한국어 글꼴이 없으면 PNG 페이지(`OG_IMAGE_PAGE`)를 이번 빌드에서 뺀다 — 두부(□)
    그림을 내느니 없는 편이 낫고, 그림이 없으면 og:image 도 내지 않는다.

    Args:
        cache: 읽을 캐시 (DART 는 부르지 않는다).
        out: 출력 폴더. 매번 비우고 다시 쓴다.
        year: 기준 사업연도.
        limit: 회사를 앞에서부터 이만큼만 (None 이면 전부).
        base_url: 사이트 주소 (`--base-url`). 절대주소일 때만 canonical·sitemap 주소를 낸다.
        built_on: 빌드 날짜. None 이면 `kst_today()`.
        progress: (끝난 수, 전체 수) 로 부르는 진행 알림.
        images: 공유 카드 PNG 를 만들지.
        image_workers: PNG 를 나눠 그릴 프로세스 수.
        fonts: PNG 에 쓸 글꼴. None 이면 시스템에서 찾는다.
        disclosures: 최근 위험 공시 (읽은 피드, `read_json` 결과 dict, 또는 None).
        built_at: 빌드 시각. None 이면 `kst_now()`.
        snapshot: 스냅샷 manifest 정보.
        jobs: 건강검진 일꾼 프로세스 수.
        incremental_dir: 증분 빌드 캐시 폴더. None 이면 쓰지 않는다.
        market_history: 지난 배포의 시장 집계 이력 줄들 (`history.live_history`). None 이면 빈 이력에서.
        disclosures_failed: 공시 단계가 실패했나. 첫 화면이 "불러오지 못했다" 고 말한다.
        checked_on: 수집기가 DART 를 마지막으로 확인한 날. 꼬리·build.json 에 싣는다.

    Returns:
        빌드 결과 (회사·파일 수, 걸린 시간, 경고).

    Raises:
        FileExistsError: 출력 폴더가 비어 있지 않은데 빌드 표식이 없을 때.
        DisclosureFormatError: 공시 dict 의 형식이 틀릴 때.
        ValueError: 페이지 출력 경로가 출력 폴더 밖이거나 sitemap URL 이 상한을 넘을 때.
    """
    started = time.perf_counter()
    built_at = built_at or kst_now()
    build_cache = BuildCache(incremental_dir) if incremental_dir is not None else None
    entries, skipped = await collect_companies(cache, year, limit, progress, jobs, build_cache)
    peer_values = build_peer_index(_offline_service(cache), cache, [e.checkup for e in entries])
    loaded = time.perf_counter()

    pages = dict(load_pages())
    image_fonts, image_warning = _image_fonts(images, fonts)
    if image_fonts is None:
        pages.pop(OG_IMAGE_PAGE, None)
    if image_warning:
        log.warning(image_warning)
    site = Site(
        year=year,
        built_on=built_on or kst_today(),
        env=make_env(),
        companies=entries,
        base_url=base_url,
        og_images=OG_IMAGE_PAGE in pages,
        fonts=image_fonts,
        image_workers=image_workers,
        disclosures=as_feed(disclosures),
        disclosures_failed=disclosures_failed and disclosures is None,
        checked_on=checked_on,
        snapshot=snapshot,
        build_cache=build_cache,
        quarters=latest_quarters(cache.key_account_rows([e.corp.corp_code for e in entries])),
        market_history=list(market_history or []),
        peer_values=peer_values,
    )
    _prepare_out(out)
    files = 0
    indexable: list[str] = []
    timings: dict[str, tuple[int, float]] = {}
    for name, builder in sorted(pages.items()):
        page_started, page_files = time.perf_counter(), 0
        for output in builder(site):
            _write(out, output)
            if is_indexable(output):
                indexable.append(output.path)
            page_files += 1
        timings[name] = (page_files, time.perf_counter() - page_started)
        files += page_files
    # sitemap 은 다른 페이지가 전부 나온 뒤에야 만들 수 있다 — 레지스트리 밖, 마지막에.
    for output in crawl_outputs(site, indexable):
        _write(out, output)
        files += 1
    # build.json 은 맨 마지막 — 자기 자신까지 센 개수를 싣는다.
    files += 1
    pending = sum(1 for e in entries if e.pending_year is not None)
    counts = {
        "companies": len(entries),
        "pending": pending,
        "skipped": skipped,
        "pages": pages_written(out),
        "files": files,
    }
    _write(out, Output(BUILD_JSON, dump(build_json(site, built_at, git_sha(), counts))))
    stale = freshness_warning(max(data_years(entries), default=None), site.built_on)
    cache_summary = ""
    if build_cache is not None:
        removed = build_cache.prune()
        cache_summary = f"{build_cache.summary()} · 안 쓴 객체 {removed:,}개 지움"

    return BuildReport(
        companies=len(entries),
        skipped=skipped,
        files=files,
        pending=pending,
        load_seconds=loaded - started,
        render_seconds=time.perf_counter() - loaded,
        pages=timings,
        image_warning=image_warning,
        warnings=[stale] if stale else [],
        cache_summary=cache_summary,
    )


def pages_written(out: Path) -> int:
    """출력 폴더의 HTML 파일 수.

    Args:
        out: 출력 폴더.

    Returns:
        `*.html` 파일 수 (하위 폴더 포함).
    """
    return sum(1 for _ in out.rglob("*.html"))
