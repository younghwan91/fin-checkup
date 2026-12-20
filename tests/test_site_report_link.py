"""회사 페이지의 "숫자가 이상한가요?" 링크가 그 회사·사업연도를 미리 채운 제보 양식을 여는지.

사이트에서 저장소의 제보 양식으로 가는 길이 없으면 틀린 숫자를 본 사람이 알릴 방법이 없다. GitHub 은
`?template=data.yml&<칸 id>=값` 으로 양식 칸을 채우므로, 양식의 칸 id(`code`·`year`)가 바뀌면 링크는
살아 있어도 미리 채우기가 조용히 끊긴다 — 그래서 링크의 매개변수를 양식 파일과 묶는다.
"""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml
from hub_seed import seed_site_cache

from fin_checkup.site.build import build_site
from fin_checkup.storage import Cache

ROOT = Path(__file__).resolve().parents[1]
ISSUE_NEW = "https://github.com/younghwan91/fin-checkup/issues/new"


async def test_every_company_page_links_a_prefilled_data_report(tmp_path):
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        out = tmp_path / "out"
        await build_site(cache, out, 2024, built_on=date(2026, 11, 21))

    form = yaml.safe_load((ROOT / ".github" / "ISSUE_TEMPLATE" / "data.yml").read_text(encoding="utf-8"))
    field_ids = {item.get("id") for item in form["body"]}

    pages = sorted((out / "c").glob("*/index.html"))
    assert pages
    for page in pages:
        code = page.parent.name
        text = page.read_text(encoding="utf-8")
        # 꼬리말의 일반 '문제 알리기'(issues/new/choose)는 모든 페이지에 있다 — 채운 양식은 그와 따로 하나.
        links = [html.unescape(h) for h in re.findall(r'href="([^"]*issues/new\?[^"]*)"', text)]
        assert len(links) == 1, (code, links)
        url = urlsplit(links[0])
        assert f"{url.scheme}://{url.netloc}{url.path}" == ISSUE_NEW
        query = parse_qs(url.query)
        assert query.pop("template") == ["data.yml"]
        assert query == {"code": [code], "year": ["2024"]}, (code, query)
        assert set(query) <= field_ids
        assert "숫자가 이상한가요?" in text
