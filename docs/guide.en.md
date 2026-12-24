# fin-checkup Guide

[한국어](guide.md) | **English**

New here? Start with the [README](../README.en.md).

<!-- toc -->
- [Frequently asked questions](#frequently-asked-questions)
- [For developers](#for-developers)
- [Data license and disclaimer](#data-license-and-disclaimer)
- [Configuration](#configuration)
- [Repository layout](#repository-layout)
<!-- /toc -->

## Frequently asked questions

<details>
<summary>Does this tell me what to buy or sell?</summary>

No. It only shows **measurements** calculated from filed numbers using published formulas. It does not recommend buying or selling anything, and does not produce a composite ranking. The red lines are documented in [`docs/REGULATORY.md`](REGULATORY.md) (Korean).
</details>

<details>
<summary>Where does the data come from and when is it updated?</summary>

Annual business reports from Korea's Financial Supervisory Service electronic disclosure system (DART). It covers KOSPI, KOSDAQ and KONEX companies with figures for the latest fiscal year and trends over the last five fiscal years. The company count, fiscal year and build date are written to [`build.json`](https://younghwan91.github.io/fin-checkup/build.json) (`counts.companies`, `fiscal_year`, `built_on`) on every build. The site is rebuilt daily at 07:00 KST: risk disclosures update daily, and financial statements update when new annual reports are filed. Browsers and AI agents only read this static site.
</details>

<details>
<summary>Who sets the thresholds (🟢/🟡/🔴 boundaries)?</summary>

Only the 🟢 bound of the four profitability ratios (operating margin, net margin, ROE, ROA) is fitted to the market: the top quartile (p75) of listed companies, with 🟡/🔴 split at profit vs. loss (0). Stability ratios such as debt ratio and interest coverage use absolute "can it pay?" bounds and are not fitted to the distribution. Rationale is documented in [`metrics/engine.py`](../src/fin_checkup/metrics/engine.py), and every ratio shows its thresholds inline. Same-sector peer comparison uses the first two digits of the KSIC industry code; if fewer than 5 peers exist in a group, it compares against all listed companies.
</details>

<details>
<summary>A number looks wrong.</summary>

Please open a ["Data issue" issue](https://github.com/younghwan91/fin-checkup/issues/new/choose) with the stock code, metric name, and DART source link. User reviews have caught and fixed several calculation issues such as interest coverage, FCF, and revenue growth.
</details>

## For developers

**CLI** — DART for Korean companies, SEC EDGAR for US listed companies (US companies are CLI-only).

```bash
uv sync --all-extras
uv run python -m fin_checkup.cli checkup 005930 # Korean checkup — reads public site data (latest year) when no key is set
uv run python -m fin_checkup.cli setup          # Save DART API key — never printed to terminal or logs; for other years/companies
uv run python -m fin_checkup.cli sync           # Company list (run once after setting a key)
uv run python -m fin_checkup.cli us AAPL        # US company (requires SEC_USER_AGENT)
uv run python -m fin_checkup.cli --help         # watch · poll · serve · site build …
```

**Static JSON** — identical values to the company pages, with no key or rate limit. Schema details are in [`docs/api-static.en.md`](api-static.en.md), machine-readable spec in [`openapi.json`](https://younghwan91.github.io/fin-checkup/openapi.json), and runnable examples in [`examples/`](../examples/README.md).

```bash
curl -s https://younghwan91.github.io/fin-checkup/api/c/005930.json | jq '.metrics[] | {label, value_text, signal: .signal.emoji}'
```

**Badges** — signal-count SVG badges for blogs and READMEs. Always wrap the badge in a link to its company page ([`docs/embed.en.md`](embed.en.md)). Card-news generation is documented in [`docs/card-news.md`](card-news.md) (Korean).

```markdown
[![fin-checkup 삼성전자 2025 재무 신호등](https://younghwan91.github.io/fin-checkup/badge/005930.svg)](https://younghwan91.github.io/fin-checkup/c/005930/)
```

**Contributing** — tests run without `.env` (`uv run pytest -q`). See [`CONTRIBUTING.md`](../CONTRIBUTING.md) for adding explainers, glossary terms, or sector descriptions.

<details>
<summary>API keys and notification channels</summary>

| Key | Where to get it | Used for |
|---|---|---|
| `DART_API_KEY` | [opendart.fss.or.kr](https://opendart.fss.or.kr) — email only, instant | Fetching Korean filings directly via CLI |
| `SEC_USER_AGENT` | Self-assigned (`fin-checkup you@example.com`) | Fetching US filings via SEC EDGAR |
| `TELEGRAM_BOT_TOKEN` | [@BotFather](https://t.me/BotFather) — free | Telegram bot (live delivery is unverified; RSS/Atom feeds are active) |

Under Article 19 of the OpenDART Terms of Use, API keys must not be shared with third parties. `.env` is gitignored.
Operations docs (Korean): [OPERATIONS](OPERATIONS.md) · [REGULATORY](REGULATORY.md) · [TERMS](TERMS.md) · [PRIVACY](PRIVACY.md)
</details>

## Data license and disclaimer

The retrieved financial data is not owned by fin-checkup. OpenDART's terms contain no clause prohibiting commercial use or redistribution and follow Korea's Public Data Act (though no explicit permission clause is stated). SEC EDGAR is public domain. Because DART API keys are issued personally, never include your own key in a fork or distribution. Additional compliance rules are in [`docs/REGULATORY.md`](REGULATORY.md).

This service is a software tool and does not provide investment recommendations or investment advice. The outputs are measurements computed from filed figures using published financial-ratio formulas. They are not investment advice, and the operator is not responsible for data accuracy or any gains or losses from its use.

## Configuration

Even without keys, `checkup` and the MCP server work using public site data. Set the values below only when running tasks that require keys.
Configuration is loaded in priority order: environment variables → `.env` in the working directory → user config file (`~/.config/fin-checkup/.env`).
`cli setup` writes the DART API key to `.env` in the working directory if that file exists, otherwise to the user config file, and never prints the key to stdout or logs. See [`.env.example`](../.env.example).

| Name | When needed | Description |
|---|---|---|
| `DART_API_KEY` | Direct DART fetches (`sync` · `collect` · `poll` · `bot` · `watch add` · other fiscal years) | Issued free at [OpenDART](https://opendart.fss.or.kr) |
| `SEC_USER_AGENT` | `us` (US companies) | Contact header required by SEC, e.g. `fin-checkup you@example.com` |
| `TELEGRAM_BOT_TOKEN` | `bot` · `poll` delivery | If omitted, `poll` prints to console only |
| `FIN_CHECKUP_DB_PATH` | Optional | DuckDB cache path; defaults to `data/fin_checkup.duckdb` |
| `DART_MIN_DELAY` · `DART_DAILY_QUOTA` | Optional | Delay between DART calls (default 0.3s) and daily quota threshold (default 20,000). Check usage with `cli budget` |
| `FIN_CHECKUP_MCP_SOURCE` | Optional (MCP) | One of `site` (public site only), `dart` (always DART), or `local` (local cache). When unset, reads public site and falls back to DART for missing years if a key is set |
| `FIN_CHECKUP_CONFIG_DIR` | Optional | Overrides the user config directory location |

The full list of environment variables is in [`ARCHITECTURE.md`](../ARCHITECTURE.md#4-외부-연동-명세).

## Repository layout

```text
fin-checkup/
├── src/fin_checkup/
│   ├── cli.py          Terminal commands (checkup · us · sync · collect · poll · serve …)
│   ├── app.py          Streamlit UI
│   ├── service.py      Shared service layer combining cache and DART
│   ├── dart/ · sec/    DART and SEC EDGAR fetching and normalization
│   ├── metrics/        17 metric calculations and traffic-light evaluation (threshold rationale in comments)
│   ├── explain/        Metric, red-flag, and disclosure explainers
│   ├── storage/        DuckDB cache
│   ├── alerts/         Risk-disclosure alerts (Telegram)
│   ├── api/            HTTP API (FastAPI)
│   ├── mcp/            MCP server
│   └── site/           Static site generator (GitHub Pages)
├── tests/              pytest suite — runs without .env
├── scripts/            Snapshot upload/download, release, and analysis tools
├── docs/               Operations, regulatory rules, agent integration, static API docs
├── plugins/fin-checkup/  Claude Code plugin and canonical skill sources
└── mcpb/               Claude Desktop extension bundle
```

Data flow between components and external integrations is documented in [`ARCHITECTURE.md`](../ARCHITECTURE.md).
