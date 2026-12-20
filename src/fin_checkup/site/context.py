"""빌드 한 번이 공유하는 것 — 데이터 기준 연도, 회사 목록, 템플릿 렌더.

링크는 전부 **상대경로**다. 페이지 깊이만큼 `../` 를 붙인 `root` 를 템플릿에 넘기고,
템플릿은 `url('c/005930/')` 로 링크를 만든다. 그래서 GitHub Pages 프로젝트 사이트
(`/fin-checkup/`)든 도메인 루트든 로컬 `python -m http.server` 든 같은 산출물이 동작한다.

`base_url` 은 절대주소가 꼭 필요한 곳(canonical·sitemap·OG)만 쓴다 — `site.absolute_url(path)`.
기본값 `/` 처럼 절대주소가 아니면 canonical·og:url·og:image 를 아예 내지 않는다
(`/c/005930/` 은 Pages 하위 경로 `/fin-checkup/` 에서 틀린 주소다) — `site.canonical_url()` 이 None.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from posixpath import normpath
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from jinja2 import Environment

from fin_checkup.models import CorpCode
from fin_checkup.service import Checkup
from fin_checkup.site.registry import Output
from fin_checkup.site.season import SeasonView, season_view

if TYPE_CHECKING:
    from fin_checkup.quarter import LatestQuarter
    from fin_checkup.site.buildinfo import SnapshotInfo
    from fin_checkup.site.disclosures import DisclosureFeed
    from fin_checkup.site.incremental import BuildCache
    from fin_checkup.site.peer_values import PeerValueIndex


@dataclass(frozen=True)
class CompanyEntry:
    """사이트에 페이지가 생기는 회사 하나."""

    corp: CorpCode
    checkup: Checkup
    #: 기준 사업연도의 사업보고서가 아직 캐시에 없어 직전 사업연도로 그린 페이지면 그 기준 사업연도.
    #: 지각 제출·12월 결산이 아닌 회사가 4/1 전환 뒤 사라지지 않게 (`build.collect_companies`).
    #: 기준연도 집계(시장·업종 분포)에는 들지 않는다 — `Site.current_companies`.
    pending_year: int | None = None

    @property
    def stock_code(self) -> str:
        """종목코드.

        Returns:
            `corp.stock_code`.
        """
        return self.corp.stock_code

    @property
    def name(self) -> str:
        """회사명.

        Returns:
            `corp.corp_name`.
        """
        return self.corp.corp_name

    @property
    def pending_notice(self) -> str:
        """직전 연도로 남긴 페이지의 안내 한 줄 — 회사 페이지·마크다운·JSON 이 같은 문장을 쓴다.

        Returns:
            "<기준연도> 사업보고서 제출 전 — <직전 연도> 사업연도 기준". 기준연도 숫자면 빈 문자열.
        """
        if self.pending_year is None:
            return ""
        shown = self.checkup.history[-1].bsns_year
        return f"{self.pending_year} 사업보고서 제출 전 — {shown} 사업연도 기준"

    @property
    def path(self) -> str:
        """회사 페이지의 사이트 내 경로(디렉터리). 링크는 `url(entry.path)`.

        Returns:
            `c/<종목코드>/`.
        """
        return f"c/{self.stock_code}/"


#: 공유 카드 이미지(`og/<종목코드>.png`)를 만드는 페이지 이름. 이 이름의 `@page` 가 등록돼 있을 때만
#: 회사 페이지가 og:image 를 낸다 — 파일이 없는 주소를 카드로 내보내지 않게.
OG_IMAGE_PAGE = "og-image"
#: 사이트 공유 카드 — 시장 전체 분포 카드(`images/market.py` 가 그린다). 회사·지표가 아닌 사이트 페이지
#: (첫 화면·`/agents/`·`/learn/`·섹터)가 공유될 때 쓴다.
SITE_CARD = "og/market.png"
COMPANY_PAGE = re.compile(r"^c/([0-9A-Z]{6})/index\.html$")
METRIC_PAGE = re.compile(r"^m/([a-z_]+)/index\.html$")
_SECTOR_PAGE = re.compile(r"^s/(?:[0-9A-Za-z_-]+/)?index\.html$")
_SITE_CARD_PAGES = frozenset({"index.html", "agents/index.html", "learn/index.html", "market/index.html"})


def share_image_for(rel: str) -> str | None:
    """그 페이지의 공유 카드 PNG 경로. 페이지(`Site.render`)와 SEO 가드(`seo.check_seo`)가 같은 표를 본다.

    회사 `og/<코드>.png`, 지표 해설 `og/m/<지표>.png`, 시장 전체·첫 화면·`/agents/`·`/learn/`·섹터는
    사이트 카드(`SITE_CARD`). 나머지(404·비교·관심종목 …)는 None.

    Args:
        rel: 출력 폴더 기준 POSIX 경로.

    Returns:
        공유 카드 PNG 의 사이트 내 경로, 또는 None.
    """
    if m := COMPANY_PAGE.match(rel):
        return f"og/{m.group(1)}.png"
    if m := METRIC_PAGE.match(rel):
        return f"og/m/{m.group(1)}.png"
    if rel in _SITE_CARD_PAGES or _SECTOR_PAGE.match(rel):
        return SITE_CARD
    return None


def page_url(output_path: str) -> str:
    """출력 경로 → 사이트 내 주소. `c/005930/index.html` → `c/005930/`, `index.html` → ``.

    Args:
        output_path: 출력 폴더 기준 상대경로.

    Returns:
        사이트 내 주소. `index.html` 은 디렉터리 주소로, 나머지는 그대로.
    """
    if output_path == "index.html":
        return ""
    if output_path.endswith("/index.html"):
        return output_path[: -len("index.html")]
    return output_path


def root_for(output_path: str) -> str:
    """출력 경로에서 사이트 루트로 가는 상대경로. `c/005930/index.html` → `../../`.

    Args:
        output_path: 출력 폴더 기준 상대경로.

    Returns:
        깊이만큼의 `../`. 루트의 파일이면 `./`.
    """
    depth = output_path.count("/")
    return "./" if depth == 0 else "../" * depth


def safe_output_path(path: str) -> str:
    """출력 폴더 밖으로 나가는 경로를 거부한다. 종목코드는 DB 에서 오는 값이다.

    Args:
        path: 출력 폴더 기준 POSIX 상대경로.

    Returns:
        정규화한 경로.

    Raises:
        ValueError: 빈 경로·절대경로·역슬래시·`..`·정규화하면 달라지는 경로일 때.
    """
    normalized = normpath(path)
    if (
        not path
        or path.startswith("/")
        or "\\" in path
        or normalized.startswith("..")
        or normalized != path.rstrip("/")
    ):
        raise ValueError(f"허용하지 않는 출력 경로: {path!r}")
    return normalized


@dataclass
class Site:
    """빌드 한 번의 공유 상태 — 기준 사업연도·빌드 날짜·회사 목록·템플릿 환경과 링크·렌더 도우미."""

    year: int
    built_on: date
    env: Environment
    companies: list[CompanyEntry] = field(default_factory=list)
    #: 절대주소용. 끝은 항상 '/'. 예: https://younghwan91.github.io/fin-checkup/
    base_url: str = "/"
    #: 공유 카드 이미지가 이번 빌드에 생기는지. build 가 `OG_IMAGE_PAGE` 가 등록돼 있고
    #: PNG 를 만들 수 있을 때(--images, 한국어 글꼴 있음)만 켠다.
    og_images: bool = False
    #: PNG 에 쓸 한국어 글꼴 (`images.fonts.FontSet`). None 이면 PNG 를 만들지 않는다.
    fonts: Any = None
    #: PNG 를 나눠 그릴 프로세스 수.
    image_workers: int = 1
    #: `cli disclosures fetch` 가 쓴 최근 위험 공시 (`site/disclosures.py` 가 검증). 없으면 None —
    #: 회사 페이지·첫 화면 공시 섹션은 생기지 않고, 피드는 공시 없이 만든다.
    disclosures: DisclosureFeed | None = None
    #: 공시 단계가 실패했나 (`site build --disclosures-failed` 또는 공시 JSON 을 못 읽음). 그러면 첫 화면이
    #: 공시 섹션을 빼는 대신 "불러오지 못했다" 고 말하고, build.json 의 `stages.disclosures` 가 failed 다.
    disclosures_failed: bool = False
    #: 수집기가 DART 를 마지막으로 확인한 날 (`site build --checked-on`). 새 데이터가 없으면 스냅샷은
    #: 그대로라 스냅샷 날짜만 보면 묵은 것처럼 읽힌다. 꼬리의 데이터 기준 줄과 build.json 에 싣는다.
    checked_on: date | None = None
    #: 스냅샷 manifest (`site build --snapshot`). 꼬리의 데이터 기준 줄에 날짜를 적는다.
    snapshot: SnapshotInfo | None = None
    #: 증분 빌드 캐시 (`site build --incremental`). 비싼 산출물(공유 카드 PNG)이 내용 열쇠로 재사용한다.
    build_cache: BuildCache | None = None
    #: 회사별 가장 최근 분기 주요계정 (`quarter.latest_quarters`, corp_code 열쇠).
    #: 없는 회사는 그 섹션이 생기지 않는다.
    quarters: dict[str, LatestQuarter] = field(default_factory=dict)
    #: 지난 배포의 시장 집계 이력 줄들 (`site/history.py`). `/market/` 이 오늘 줄을 붙여 다시 싣는다.
    market_history: list[dict[str, Any]] = field(default_factory=list)
    #: 대조군 값 목록 (`site/peer_values.py`) — 회사 페이지 신호 자의 점. 빌드가 캐시에서 한 번 읽는다.
    #: None 이면 자는 `PeerStat` 의 사분위만 그린다.
    peer_values: PeerValueIndex | None = None

    def __post_init__(self) -> None:
        """`base_url` 끝에 '/' 가 없으면 붙인다."""
        if not self.base_url.endswith("/"):
            self.base_url += "/"

    @cached_property
    def season(self) -> SeasonView:
        """데이터 기준일·다가오는 정기 공시 기한 (`templates/_season.html`).

        Returns:
            공시 시즌 안내 값.
        """
        return season_view(self.year, self.built_on)

    @cached_property
    def current_companies(self) -> list[CompanyEntry]:
        """기준 사업연도 숫자로 그린 회사 — "<기준연도> 사업연도" 라고 적는 집계(시장·업종 분포)의 모집단.

        직전 연도로 남긴 페이지(`CompanyEntry.pending_year`)를 섞으면 두 해의 숫자가 한 분포에 들어간다.

        Returns:
            `pending_year` 가 None 인 회사, `companies` 순서 그대로.
        """
        return [e for e in self.companies if e.pending_year is None]

    @cached_property
    def data_date(self) -> date:
        """데이터 기준일 — 스냅샷을 만든 날(`snapshot.built_on`), 스냅샷이 없으면 빌드 날짜.

        sitemap `lastmod`·JSON-LD `dateModified` 가 쓴다. 매일 다시 빌드해도 데이터가 그대로면 날짜도
        그대로여야
        검색 엔진이 '바뀌었다' 는 말을 믿는다.

        Returns:
            날짜. 스냅샷 날짜를 읽지 못하면 빌드 날짜.
        """
        if self.snapshot is not None:
            try:
                return min(date.fromisoformat(self.snapshot.built_on), self.built_on)
            except ValueError:
                pass
        return self.built_on

    @cached_property
    def company_paths(self) -> frozenset[str]:
        """이번 빌드에 페이지가 생기는 회사 경로(`c/005930/`). 링크를 걸어도 되는지 볼 때.

        Returns:
            회사 페이지 경로 집합.
        """
        return frozenset(e.path for e in self.companies)

    def absolute_url(self, path: str = "") -> str:
        """사이트 내 경로를 `base_url` 기준 주소로.

        Args:
            path: 사이트 내 경로. 앞의 `/` 는 무시한다.

        Returns:
            `base_url` + 경로. `base_url` 이 절대주소가 아니면 절대주소가 아니다.
        """
        return self.base_url + path.lstrip("/")

    @property
    def root_path(self) -> str:
        """사이트 루트의 경로 부분 — `https://x.github.io/fin-checkup/` → `/fin-checkup/`.

        상대 링크가 안 통하는 페이지(어느 깊이의 주소로든 서빙되는 `404.html`)만 쓴다.

        Returns:
            '/' 로 끝나는 경로 부분.
        """
        path = urlsplit(self.base_url).path or "/"
        return path if path.endswith("/") else path + "/"

    @property
    def has_absolute_base(self) -> bool:
        """`base_url` 이 http(s) 절대주소인가.

        Returns:
            절대주소면 True.
        """
        return self.base_url.startswith(("https://", "http://"))

    def canonical_url(self, output_path: str) -> str | None:
        """그 페이지의 절대주소. base_url 이 절대주소가 아니면 None (태그를 내지 않는다).

        Args:
            output_path: 출력 폴더 기준 상대경로.

        Returns:
            절대주소. 절대 base 가 없거나 `404.html` 이면 None.
        """
        # 404.html 은 없는 주소 어디서든 서빙된다 — 그 페이지의 '정식 주소' 는 없다.
        if not self.has_absolute_base or output_path == "404.html":
            return None
        return self.absolute_url(page_url(output_path))

    def og_image_url(self, stock_code: str) -> str | None:
        """회사 공유 카드 이미지의 절대주소. 이미지가 안 생기는 빌드면 None.

        Args:
            stock_code: 종목코드.

        Returns:
            `og/<종목코드>.png` 의 절대주소, 또는 None.
        """
        return self.image_url(f"og/{stock_code}.png")

    def image_url(self, path: str) -> str | None:
        """`OG_IMAGE_PAGE` 가 만드는 공유 카드(`og/…png`)의 절대주소. 이미지가 안 생기는 빌드면 None.

        Args:
            path: 사이트 내 이미지 경로.

        Returns:
            절대주소. 공유 카드를 만들지 않거나 절대 base 가 없으면 None.
        """
        if not (self.og_images and self.has_absolute_base):
            return None
        return self.absolute_url(path)

    def json_ld(
        self, output_path: str, title: str, description: str, extra: dict[str, Any] | None = None
    ) -> str:
        """그 페이지의 JSON-LD `<script>` (`site/structured.py`). 절대주소가 없으면(404 포함) 빈 문자열.

        Args:
            output_path: 출력 폴더 기준 상대경로.
            title: 페이지 제목.
            description: 페이지 설명.
            extra: `WebPage` 에 덧붙일 속성.

        Returns:
            `<script type="application/ld+json">` 마크업, 또는 빈 문자열.

        Raises:
            ValueError: `extra` 가 기본 속성을 덮어쓰려 할 때 (`structured.web_page`).
        """
        url = self.canonical_url(output_path)
        if url is None:
            return ""
        from fin_checkup.site import structured

        data = structured.web_page(url, self.absolute_url(), title, description, extra)
        return structured.script_tag(data)

    def render(self, template: str, output_path: str, **context: Any) -> Output:
        """템플릿 하나를 출력 경로에 렌더한다. root·site 는 자동으로 들어간다.

        `root=` 를 넘기면 상대경로 대신 그 값을 링크 기준으로 쓴다 (`404.html` 의 `site.root_path`).

        Args:
            template: 템플릿 이름 (`templates/` 기준).
            output_path: 출력 폴더 기준 상대경로.
            **context: 템플릿에 넘길 값.

        Returns:
            렌더한 HTML 을 담은 출력 파일.

        Raises:
            ValueError: 출력 경로가 출력 폴더 밖으로 나갈 때 (`safe_output_path`).
            jinja2.UndefinedError: 템플릿이 넘기지 않은 값을 쓸 때 (StrictUndefined).
        """
        path = safe_output_path(output_path)
        root = context.pop("root", None) or root_for(path)
        # 공유 카드: 넘기지 않았으면 표(share_image_for)대로 — 이미지가 안 생기는 빌드면 None(태그 없음).
        if "og_image" not in context:
            card = share_image_for(path)
            context["og_image"] = self.image_url(card) if card else None
        html = self.env.get_template(template).render(
            site=self, root=root, page_path=path, **context
        )
        return Output(path, html)
