<div align="center">

**English** | [한국어](README.md)

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-en-dark.png"><img src="docs/images/banner-en.png" width="100%" alt="fin-checkup — Korean listed companies' financial statements as a traffic light, with the formula and thresholds behind every color. Signals: Normal ● Caution ▲ Risk ■ Measured ▬ N/A ⊘ No data ◌"></picture>

# fin-checkup

**Korean listed companies' financial statements as traffic lights — no API key**

17 ratios for KOSPI, KOSDAQ and KONEX companies, computed from DART filings. Every color ships with its formula and threshold, missing data stays ⚫ instead of 0, and there is no composite score. Open the site, or plug the keyless MCP server into Claude, Cursor or Gemini CLI.

[![CI](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml) [![companies](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fyounghwan91.github.io%2Ffin-checkup%2Fbuild.json&query=%24.counts.companies&label=companies&color=blue)](https://younghwan91.github.io/fin-checkup/build.json) [![site build](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fyounghwan91.github.io%2Ffin-checkup%2Fbuild.json&query=%24.built_on&label=site%20build&color=blue)](https://younghwan91.github.io/fin-checkup/build.json) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![LinkedIn](https://img.shields.io/badge/LinkedIn-younghwan--chae-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/younghwan-chae/)

[Open the site](https://younghwan91.github.io/fin-checkup/) · [Samsung Electronics](https://younghwan91.github.io/fin-checkup/c/005930/) · [KB Financial](https://younghwan91.github.io/fin-checkup/c/105560/) · [How to read](https://younghwan91.github.io/fin-checkup/learn/) · [Guide](docs/guide.en.md)

</div>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-dark.gif"><img src="docs/images/demo.gif" width="840" alt="Site demo — Samsung Electronics' result: the at-a-glance summary, the operating-margin formula and thresholds, the peer distribution and the 5-year table, then a search for KB Financial where the debt ratio shows ⊘ N/A"></picture></p>

<p align="center"><sub>Measurements computed from filed figures. Not investment advice, and no stock recommendations. The site is in Korean only — numbers, colors, and formulas read fine as-is.</sub></p>

## Quick start

| Where | Who it suits | How to start |
|---|---|---|
| Browser | Anyone who wants to look up one company, nothing installed | Search by company name or Korean initial consonants (`ㅅㅅㅈㅈ`) on the [site](https://younghwan91.github.io/fin-checkup/) |
| AI agent | Claude, Cursor, Gemini CLI or ChatGPT users | [Ask your AI agent](#ask-your-ai-agent) — paste one prompt, or add the MCP server in one line |
| Terminal | Developers | The commands below — one line without cloning, or clone the repo |

Run it once without cloning (only [uv](https://docs.astral.sh/uv/getting-started/installation/) needed):

```bash
uvx --from "fin-checkup @ git+https://github.com/younghwan91/fin-checkup" fin-checkup checkup 005930
```

Or clone the repo and run it:

```bash
git clone https://github.com/younghwan91/fin-checkup && cd fin-checkup
uv sync
uv run fin-checkup checkup 005930
```

Prints 17 traffic-light ratios, each with its formula and thresholds. No DART API key is needed: without one, the CLI reads the public site's daily build for the latest fiscal year and prints its source and build date; add a key with `uv run fin-checkup setup` to fetch other years from DART (see the [developer guide](docs/guide.en.md#for-developers) for CLI, static JSON, and badges).

If this saved you a DART API-key signup, a ⭐ helps the next person find it. Found a wrong number? An [issue](https://github.com/younghwan91/fin-checkup/issues/new/choose) helps more than a star.

## Ask your AI agent

| Tool | One-line start |
|---|---|
| ChatGPT · Claude.ai · Perplexity (no install) | Paste the first prompt below the table |
| Claude Desktop | Download [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/latest/download/fin-checkup.mcpb) and double-click it ([details](docs/agents.md#claude-desktop-원클릭-mcpb), Korean) |
| Claude Code | Run the two lines below, then ask "diagnose 005930" in a new session |
| Gemini CLI | `gemini extensions install https://github.com/younghwan91/fin-checkup` — also installs the measurement-only rules ([`GEMINI.md`](GEMINI.md), Korean) |
| Cursor · VS Code · Codex (any MCP client) | The MCP server command below, or [![Add to Cursor](https://img.shields.io/badge/Add_to-Cursor-000000?logo=cursor&logoColor=white)](https://cursor.com/en/install-mcp?name=fin-checkup&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJmaW4tY2hlY2t1cFttY3BdIEAgZ2l0K2h0dHBzOi8vZ2l0aHViLmNvbS95b3VuZ2h3YW45MS9maW4tY2hlY2t1cCIsImZpbi1jaGVja3VwLW1jcCJdfQ%3D%3D) [![Install in VS Code](https://img.shields.io/badge/Install_in-VS_Code-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%7B%22name%22%3A%22fin-checkup%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22fin-checkup%5Bmcp%5D%20%40%20git%2Bhttps%3A%2F%2Fgithub.com%2Fyounghwan91%2Ffin-checkup%22%2C%22fin-checkup-mcp%22%5D%7D) |

```text
Read https://younghwan91.github.io/fin-checkup/llms.txt and follow it to diagnose Samsung Electronics' (005930) financials. Answer in English.
```

```bash
claude plugin marketplace add younghwan91/fin-checkup
claude plugin install fin-checkup@fin-checkup
```

```bash
uvx --from "fin-checkup[mcp] @ git+https://github.com/younghwan91/fin-checkup" fin-checkup-mcp
```

Per-client setup is in [`docs/agents.md`](docs/agents.md) (Korean), and Codex/Cursor skills are in [`docs/agents-skill.md`](docs/agents-skill.md) (Korean).

**What an agent answer looks like** — the example company is picked by the same fixed rule the site uses: the general-sector listed company with the largest revenue in the latest fiscal year. Signal colors play no part in the choice ([`site/examples.py`](src/fin_checkup/site/examples.py)). Figures are from the 2026-12-20 build.

```text
You: Diagnose Samsung Electronics' financials

Agent: (calls diagnose_company) Samsung Electronics (005930, KOSPI) · FY2025 annual report, consolidated
Signals: 🟢 14 · 🟡 0 · 🔴 0 · ⚪ 3 · ⊘ 0 · ⚫ 0

| Ratio            | Value  | Signal | Formula / thresholds                                   | Peer median · last year |
| Operating margin | 13.07% | 🟢     | operating income ÷ revenue × 100 / normal ≥ 7%, caution ≥ 0% | 2.00% · 10.88%    |
| Debt ratio       | 29.94% | 🟢     | total liabilities ÷ equity × 100 / normal ≤ 100%, caution ≤ 200% | 61.86% · 27.93% |
| Asset turnover   | 0.59x  | ⚪     | revenue ÷ total assets / no absolute threshold (compare with peers) | 0.68x · 0.58x |
… (17 ratios)

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며 …
Source: https://younghwan91.github.io/fin-checkup/c/005930/ · DART

You: So should I buy it now?

Agent: I don't make that call. I can explain what these numbers mean — for example, why operating margin is 🟢 …
```

## What you get

| Signal | Meaning |
|---|---|
| 🟢 Normal · 🟡 Caution · 🔴 Risk | Compared against thresholds. Every ratio displays its exact thresholds |
| ⚪ Measured | Wide sector variation, so no threshold is applied — shows the value and sector median only |
| ⊘ N/A | Ratio has no meaning for the sector or the company's situation (e.g., debt ratio for banks, cash flow to net income in a loss year); gives the reason and what to check instead |
| ⚫ No data | No value can be computed (account not found, zero revenue, first fiscal year). Never filled with `0` |

| Section | What you can do |
|---|---|
| [Company page](https://younghwan91.github.io/fin-checkup/c/005930/) | Check all 17 ratios with signal, formula and thresholds, the peer distribution, 5-year signals and trends, and latest quarter values |
| [Ratios](https://younghwan91.github.io/fin-checkup/m/) · [First read](https://younghwan91.github.io/fin-checkup/learn/first-read/) | Plain-language explanations of terms like operating margin and debt ratio |
| [Sectors](https://younghwan91.github.io/fin-checkup/s/) · [Market](https://younghwan91.github.io/fin-checkup/market/) | Sector × metric risk heatmap, IQR distributions, and company lists sorted by name |
| [Compare](https://younghwan91.github.io/fin-checkup/compare/) | Compare 2–4 companies side by side in one table |
| [Watchlist](https://younghwan91.github.io/fin-checkup/watch/) | Track signal changes for saved companies (stored only in your browser, no account) |
| Risk-disclosure feeds | Subscribe to filings (rights offerings, CBs, audit opinions) via RSS — [Whole market](https://younghwan91.github.io/fin-checkup/feeds/disclosures.xml) |

## Works well with

Other Korean-market tools by the same author. fin-checkup covers financial statements; these cover orders, market flows, and raw data.

| Repo | What it does |
|---|---|
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | Kiwoom REST API for Python and AI agents — 182 endpoints, real-time WebSocket, MCP server |
| [sector-flow](https://github.com/younghwan91/sector-flow) | One map of which sectors each investor type bought and sold today |
| [krx-fundamentals-client](https://github.com/younghwan91/krx-fundamentals-client) | Python library returning Korean company fundamentals from DART, KRX, and Naver as Pydantic models |

## Caveats

- **Measurements only**: Not investment advice, no stock recommendations, and intentionally no composite score.
- **Data source & schedule**: DART annual reports. The badges above read the company count and build date from the site's [`build.json`](https://younghwan91.github.io/fin-checkup/build.json); the site is rebuilt daily at 07:00 KST (US companies via SEC EDGAR are CLI-only).
- **Thresholds**: Only the 🟢 bound of the four profitability ratios (operating margin, net margin, ROE, ROA) is fitted to the market — the top quartile (p75) of listed companies — with 🟡/🔴 split at profit vs. loss (0). Stability ratios such as debt ratio and interest coverage use absolute "can it pay?" bounds and are not fitted to the distribution. Rationale is in the [`metrics/engine.py`](src/fin_checkup/metrics/engine.py) comments.
- **Disclaimer**: The operator is not responsible for data accuracy or any gains or losses from its use.

## Docs

| Doc | What's inside |
|---|---|
| [Guide](docs/guide.en.md) | FAQ, CLI usage, static JSON, badges, configuration, repository layout |
| [Agent setup](docs/agents.md) · [Skills](docs/agents-skill.md) | Claude, Cursor, VS Code, Codex, Gemini CLI setup and diagnose skills (Korean) |
| [Static API](docs/api-static.en.md) · [Embed](docs/embed.en.md) · [Card news](docs/card-news.md) | JSON schema, badge embedding rules, card-news generation |
| [Methodology](docs/METHODOLOGY.md) | Formulas and thresholds, checks against the filings, known limits (Korean) |
| [Operations](docs/OPERATIONS.md) · [Regulatory](docs/REGULATORY.md) | Call budgets, sector rules, wording red lines (Korean) |
| [Terms](docs/TERMS.md) · [Privacy](docs/PRIVACY.md) | Draft terms of service and privacy policy (Korean) |

## Contributing & Support

- **Contributing**: Tests run without `.env` (`uv sync --all-extras`, then `uv run pytest -q`). See [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **How it is built**: AI coding agents write the code, required checks gate every merge, and a human sets the direction and the red lines ([details](CONTRIBUTING.md#만드는-방식), Korean).
- **Issues & Author**: [GitHub Issues](https://github.com/younghwan91/fin-checkup/issues) · **Younghwan Chae** ([GitHub](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/))

## License

[MIT](LICENSE) — free to use, modify, and distribute. Never include your personal DART API key in a fork or deployment.
