"""검색 인덱스 `/search-index.json` — 찾기용 최소 필드만 (지표 값은 넣지 않는다).

회사는 이름순(코드포인트 순, JS 와 같은 비교)이다. 지표 값을 넣으면 인덱스가 순위표 재료가 된다.
`chosung` 은 빌드 때 미리 계산한 초성 문자열 (`site/hangul.py`). `aliases` 는 공시 이름과 다르게
부르는 이름(`site/aliases.py` 의 근거 있는 표 + 로마자 약어 읽기), 없으면 빈 목록. `eng` 는 DART 의
영문 회사명("Samsung" 으로 삼성전자를 찾게) — 스냅샷에 없으면 빈 문자열.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

from fin_checkup.site.aliases import search_fields
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import Output, page

PATH = "search-index.json"


def index_entry(entry: CompanyEntry) -> dict[str, str | list[str]]:
    """검색 인덱스 항목 하나 — 이름·코드·시장·업종·초성(·별칭).

    Args:
        entry: 회사.

    Returns:
        찾기용 필드만 담은 dict (시장을 모르면 빈 문자열, 별칭이 없으면 빈 목록).
    """
    company = entry.checkup.company
    return {
        "name": entry.name,
        "code": entry.stock_code,
        "market": company.market.value if company and company.market else "",
        "sector": entry.checkup.result.sector.label,
        **search_fields(entry.stock_code, entry.name, entry.corp.corp_eng_name),
    }


@page("search-index")
def search_index(site: Site) -> Iterator[Output]:
    """`/search-index.json` 을 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `search-index.json` 하나 — 회사는 (이름, 코드) 순.
    """
    companies = sorted((index_entry(e) for e in site.companies), key=lambda c: (c["name"], c["code"]))
    payload = {"year": site.year, "built_on": site.built_on.isoformat(), "companies": companies}
    yield Output(PATH, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
