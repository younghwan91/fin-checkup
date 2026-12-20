"""업종 값 목록 — 신호 자(`charts.signal_ruler_svg`)가 대조군 5~29곳을 점으로 찍고 "N곳 밖" 을 세게.

`Checkup.peers` 의 `PeerStat` 은 사분위·중앙값만 갖는다. 점을 찍으려면 값 자체가 필요한데, 회사마다
따로 읽으면 같은 묶음을 2,600번 읽는다. 그래서 빌드 한 번에 (사업연도, 대조군 묶음)마다 한 번 읽고
(`Cache.metric_values_by_corp`), 회사 페이지는 자기 몫만 잘라 받는다(자기 자신을 뺀다).

- 회원은 `CheckupService.industry_peers` — `peer_comparison` 이 `PeerStat` 을 만든 것과 같은 회원이다.
  업종 표본이 모자라 전체 상장사로 넓힌 지표(`PeerScope.MARKET`)는 `Cache.list_with_statements`.
- 값은 미리 계산해 둔 `metric_values` 만 쓴다(`cli backfill`). 잘라 낸 목록의 길이가 `PeerStat.sample_size`
  와 다르면(원본에서 다시 계산한 캐시 등) 그 지표는 넘기지 않는다 — 자는 사분위만 그린다. 두 숫자가
  어긋난 그림("294곳" 인데 점은 280곳)을 내지 않는다.
- 정적 JSON 에는 싣지 않는다 — 회사 이름 없는 점일 뿐이고, 숫자는 `peer` 필드가 이미 낸다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from fin_checkup.metrics.peers import PeerScope
from fin_checkup.service import Checkup, CheckupService
from fin_checkup.storage import Cache

#: 전체 상장사 묶음의 이름.
MARKET_GROUP = "*market*"

GroupKey = tuple[int, str]


@dataclass(frozen=True)
class PeerValueIndex:
    """(사업연도, 묶음) → 지표 → (corp_code, 값) 목록. 회사마다 자기 묶음·자기 자신을 기억한다."""

    groups: dict[GroupKey, dict[str, tuple[tuple[str, float], ...]]] = field(default_factory=dict)
    #: corp_code → 그 회사의 업종 묶음.
    company_group: dict[str, GroupKey] = field(default_factory=dict)

    def for_company(self, data: Checkup) -> dict[str, tuple[float, ...]]:
        """이 회사 지표마다 대조군 값(자기 자신 제외, 오름차순) — `PeerStat` 과 표본 수가 같은 것만.

        Args:
            data: 회사 진단 결과(`peers` 의 범위로 업종·전체 상장사를 고른다).

        Returns:
            지표 key → 정렬된 값. 값을 못 맞춘 지표는 빠진다.
        """
        corp = data.corp.corp_code
        own = self.company_group.get(corp)
        year = data.history[-1].bsns_year if data.history else None
        out: dict[str, tuple[float, ...]] = {}
        for key, stat in data.peers.items():
            group = (year, MARKET_GROUP) if stat.scope is PeerScope.MARKET else own
            if group is None or group[0] is None:
                continue
            pairs = self.groups.get(group, {}).get(key, ())
            values = tuple(sorted(v for c, v in pairs if c != corp))
            if values and len(values) == stat.sample_size:
                out[key] = values
        return out


def build_peer_index(service: CheckupService, cache: Cache, checkups: Iterable[Checkup]) -> PeerValueIndex:
    """빌드에 든 회사들의 대조군 묶음을 한 번씩 읽는다.

    Args:
        service: 대조군 회원을 정하는 서비스(`industry_peers`).
        cache: 값을 읽을 캐시.
        checkups: 사이트에 페이지가 생기는 회사들.

    Returns:
        업종 값 목록.
    """
    members: dict[GroupKey, list[str]] = {}
    company_group: dict[str, GroupKey] = {}
    for data in checkups:
        if not data.history or not data.peers:
            continue
        year = data.history[-1].bsns_year
        scopes = {stat.scope for stat in data.peers.values()}
        if PeerScope.INDUSTRY in scopes and data.company is not None:
            name, codes = service.industry_peers(data.company.industry_code, data.result.sector, year)
            company_group[data.corp.corp_code] = (year, name)
            members.setdefault((year, name), codes)
        if PeerScope.MARKET in scopes and (year, MARKET_GROUP) not in members:
            members[(year, MARKET_GROUP)] = cache.list_with_statements(year)
    groups = {
        key: {metric: tuple(pairs) for metric, pairs in cache.metric_values_by_corp(codes, key[0]).items()}
        for key, codes in members.items()
    }
    return PeerValueIndex(groups=groups, company_group=company_group)
