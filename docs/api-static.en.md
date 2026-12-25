# Static JSON

[한국어](api-static.md) | **English**

The site build publishes the same values as the company pages as JSON. They are static files with no server behind them, so there is no API key and no rate limit. Paths are relative to the site root (for a GitHub Pages project site, under `/fin-checkup/`).

The machine-readable spec is [`/openapi.json`](https://younghwan91.github.io/fin-checkup/openapi.json) (OpenAPI 3.1, schemas for every file below — `src/fin_checkup/site/pages/openapi.py`; a test validates the built JSON against that schema). Instructions for AI agents are at [`/llms.txt`](https://younghwan91.github.io/fin-checkup/llms.txt), and for people at [`/agents/`](https://younghwan91.github.io/fin-checkup/agents/).

**These are measurements.** They are not investment advice or recommendations, and every file carries a `disclaimer` — when you show the values to someone, show the disclaimer with them.

For search engines, JSON-LD on the [`/agents/`](https://younghwan91.github.io/fin-checkup/agents/) page announces these files as a schema.org `Dataset` (`mainEntity`) for Google Dataset Search (`site/structured.py` `dataset()`; `site check` verifies the download URLs exist in the build). The license field states the terms of the source data (the OpenDART terms of use) — the data is not MIT-licensed. MIT is the license of the code (`docs/REGULATORY.md`).

Terms used below: **DART** is Korea's electronic disclosure system run by the Financial Supervisory Service; **OpenDART** is its open API. A **사업보고서** (business report) is the annual report a listed company files on DART. **KSIC** is the Korean Standard Industrial Classification. `<종목코드>` in a path is the six-digit Korean stock code, e.g. `005930`.

## `api/index.json`

| Field | Meaning |
|---|---|
| `schema_version` | Schema version. Goes up only when a field is removed or its meaning changes (adding fields keeps it) |
| `disclaimer` · `built_on` · `fiscal_year` | Disclaimer text · build date (KST) · fiscal year of the data |
| `source_code` | Repository of the code that computes the formulas and thresholds (MIT). Same value in `build.json` (added 2026-12) |
| `companies[]` | `stock_code` · `name` · `market` · `json` (path of the company file) · `page` (path of the company page), sorted by stock code |

## `api/c/<종목코드>.json`

| Field | Meaning |
|---|---|
| `schema_version` · `disclaimer` · `built_on` · `fiscal_year` · `source_code` | Same as above |
| `summary_ko` | The results as a plain-Korean paragraph of facts — which report was measured, signal counts, metrics in the 🔴·🟡 bands with their values, ⊘·⚫ metrics, red flags. No evaluation or advice (`explain/summary.py`) |
| `agent_guidance` | How an AI agent should present these values to a person — fixed text (English), the same for every company (`explain/agents.py`) |
| `company` | `name` · `stock_code` · `corp_code` · `market` · `industry_code` (KSIC) · `peer_group` (first two KSIC digits, the unit of industry comparison) · `sector` (`general`·`financial`·`banking`·`real_estate` — `banking` is banks, securities firms and financial holding companies, added 2026-11) · `sector_label` · `page` |
| `report` | `reprt_code` (`11011` = annual business report) · `label` · `fs_div` (`CFS` consolidated / `OFS` separate) |
| `currency` · `years` | Currency of amounts · fiscal years used in the calculation |
| `metrics[]` | The 17 metrics, in engine definition order (below) |
| `pending_notice` | Notice for a company whose base-year annual report is not filed yet, so the previous year's figures are shown. Otherwise `null` (added 2026-12) |
| `restated` | Restated trend cells — trend key (`revenue`·`operating_income`·`net_income`·`operating_cash_flow`·`operating_margin`·`debt_ratio`·`current_ratio`) → year → the same year's value as reported in the following year's report (shaped like `{"2023": 1234.5}`). Only cells that differ by more than 1% from that year's own report (reclassification after a split or merger, etc.). The company page trend plots the value from that year's own report and marks it "재작성" (restated). `{}` when there are none (added 2026-11) |
| `latest_quarter` | Key accounts from the latest quarterly or half-year report filed after the annual report — no rating, no signal. `flows` (revenue, operating income, net income — **the three months of that quarter**, `prior` = the same quarter a year earlier) · `stocks` (total assets, liabilities, equity at quarter end, `prior` = end of the previous fiscal year) · `debt_ratio` · `period_end` · `period_label` · `dart_url`. Values not found are `null` (not 0). `null` when there is no such quarter (added 2026-11) |
| `red_flags[]` | Red flags confirmed from the financial statements: `key` · `label` · `detail` · `reference`. Empty array when there are none |
| `sources[]` | Sources. OpenDART requests are written as `url` + `params` — the API key (`crtfc_key`) is never included |

One item of `metrics[]`:

| Field | Meaning |
|---|---|
| `key` · `label` · `category` | Metric key (`debt_ratio` …) · name · group (profitability, stability …) |
| `value` · `unit` | Value and unit (`%`·`배` (times)·`회` (turns)·`money`). The currency of `money` is `currency`. **A missing value is `null`** — never filled with 0 |
| `value_text` | The same display string as on screen (`66.67%`·`1.2조원`, where 조 = trillion and 억 = 100 million). Never `—`: with no value it names the state — ⚫ `데이터 없음` (no data), ⊘ without a value `판정 안 함` (not judged), or the reason a signal was given without a value (`적자 지속` loss continued, `흑자 전환` turned profitable, `자본잠식` capital impairment, …) |
| `signal` | `key` (`green`·`yellow`·`red`·`neutral`·`not_applicable`·`unknown`) · `emoji` (🟢🟡🔴⚪⊘⚫) · `label` |
| `formula` | Formula |
| `thresholds` | `good` · `warn` · `higher_is_better`. `null` when there is no absolute threshold (⚪) or the metric does not fit the sector (⊘) |
| `threshold_text` | The thresholds in one line (the same sentence as on screen) |
| `note` | For ⊘, what to look at instead; for ⚫, what was missing; otherwise other notes on the rating |
| `peer` | Comparison-group distribution: `scope` (`industry` same industry / `market` all listed companies) · `sample_size` · `median` · `median_text` (display string) · `percentile` (0–100, higher is the better side for that metric — kept for compatibility as a machine number; sentences no longer use it) · `summary` (`동종업계 294개사 중앙값 2.00% · 이 회사는 가운데 50%(0.50% ~ 5.00%) 위`) · `p10`·`q1`·`q3`·`p90` (10th/25th/75th/90th percentiles, the values the company page draws) · `position` (`above`·`within`·`below` — where this company's value sits against the middle 50% (`q1`–`q3`); a place, not good or bad; `null` for ⊘·⚫ and for fewer than 10 companies). `null` when fewer than 5 companies. `p10`–`position` were added in 2026-12 (same schema version) |
| `delta` | Change from last year: `previous` · `current` · `improved` (`null` when unchanged) · `summary`. `null` when there is no last-year value or the metric is ⊘ |
| `previous_signal` | Last year's signal for the same metric (same shape as `signal`) — the verdict on `delta.previous`; without a `delta`, the same as last year's cell in the company page's five-year line. `null` when there are no last-year financials (added 2026-12) |

The rating rules and the reasoning behind the thresholds are in `src/fin_checkup/metrics/engine.py`; the generating code is `src/fin_checkup/site/pages/api.py`.
Examples: [`examples/`](../examples/README.md) — a script that prints two companies side by side, with a step-by-step walkthrough.

## `c/<종목코드>/index.md` (alias `c/<종목코드>.md`)

The same measurements as one Markdown page that agents can read easily (5–8 KB per company): at a glance (`summary_ko`) · metric table (signal · value · last year · peer median · formula · thresholds) · notes (what to look at instead for ⊘, what was missing for ⚫) · red flags · recent risk disclosures · sources and disclaimer. The threshold column abbreviates the bands used for that metric with symbols (`🟢 ≥7% · 🟡 ≥0% · 🔴 <0%`). The company HTML announces this file with `<link rel="alternate" type="text/markdown" href="index.md">`. The site guide for agents is `/llms.txt`.

## `api/market/history.json` (added 2026-12)

Market-wide aggregate history — `schema_version` · `disclaimer` · `rows[]` (oldest first). Each row has `built_on` · `fiscal_year` · `snapshot` (snapshot date, null if none) · `git_sha` (the code of that build, so a jump can be told apart as a data change or a formula change) · `companies` · `signals` (metric → company counts for `green`·`yellow`·`red`·`neutral`·`not_applicable`·`unknown`) · `median` (metric → median over companies that have a value, null when the sample is too small). The numbers are the same distributions that draw `/market/`; companies without a value (⚫) are counted only under `unknown`, never filled with 0. Each build fetches the previous file from the live site and appends a row only when `signals` or `median` changed (append-only, `src/fin_checkup/site/history.py`). It starts in 2026-12; there is no earlier record.

## `api/market/<metric>.json` (added 2026-12)

One metric's market-wide distribution — the same numbers as the histograms on `/market/` and `/m/<metric>/`. `total` (companies) = `n` (companies with a value, on the distribution) + `excluded` (`missing` ⚫ · `judged_without_value` · `not_applicable` ⊘ · `other_currency`). `signals` counts the signal each company got under its own sector's rule (sums to `total`); `judged` is the judged companies (🟢🟡🔴), the denominator for market shares. `quantiles` (p10·q1·median·q3·p90, null when the sample is too small), `bins` (`scale` linear·log·symlog · 31 `edges`, equal width on the drawn axis · `counts` signal → 30 bins · `under`·`over` off-axis counts; bins + off-axis = `n`), `thresholds` (per rating rule: `good`·`warn`·`higher_is_better`). ⚫ and ⊘ are never in a bin. No company names or codes (`src/fin_checkup/site/pages/market.py`).

## `data/disclosures.json` (only when the build is given a disclosures file)

Recent risk disclosures by listed companies collected by `cli disclosures fetch` (classified by title) — format in `src/fin_checkup/disclosures.py` (`format_version` · `bgn_de`·`end_de` · `truncated_types` · `items[]`: `stock_code` · `corp_name` · `report_nm` · `rcept_dt` · `rcept_no` · `category`·`category_label` · `severity` · `is_correction` · `url`). The build includes only items that pass validation, and `url` is the DART original-filing URL rebuilt from the receipt number. It is a list of facts with no interpretation — the company pages and the front page draw "최근 위험 공시" (recent risk disclosures) from the same file (`src/fin_checkup/site/disclosures.py`).
