// 두 회사의 신호등을 나란히 — fin-checkup 정적 JSON API 사용 예 (JavaScript).
//
//     node examples/compare_signals.mjs 005930 000660
//     node examples/compare_signals.mjs 005930 000660 --base ./site-out   # 로컬 빌드 폴더
//
// Node 18+ 내장 fetch 만 쓴다(설치할 것 없음). compare_signals.py 와 같은 표를 낸다 — 같은 입력이면
// 출력이 글자 하나까지 같다(tests/test_examples_js.py). 값은 측정 결과다 — 투자권유·자문이 아니며,
// 다시 보여 줄 땐 파일에 든 `disclaimer` 를 함께 보여 준다. 스키마: docs/api-static.md

import { readFile } from "node:fs/promises";
import path from "node:path";

const SITE = "https://younghwan91.github.io/fin-checkup/";
// 정적 파일이라 키·호출 제한은 없지만, 누가 부르는지 알 수 있게 이름을 붙인다.
const USER_AGENT = "fin-checkup-example/1";

/** 스택 트레이스 대신 한 줄 안내를 남기고 끝낸다. */
function fail(message) {
  process.stderr.write(message + "\n");
  process.exit(1);
}

/** base 가 http(s) 주소면 내려받고, 아니면 로컬 빌드 폴더에서 읽는다. */
async function fetchJson(base, file) {
  if (/^https?:\/\//.test(base)) {
    const url = base.replace(/\/+$/, "") + "/" + file;
    try {
      const response = await fetch(url, {
        headers: { "User-Agent": USER_AGENT },
        signal: AbortSignal.timeout(30_000),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } catch (err) {
      fail(`${url}: 데이터를 받지 못했습니다 (${err.message}).`);
    }
  }
  const target = path.join(base, file);
  try {
    return JSON.parse(await readFile(target, "utf-8"));
  } catch (err) {
    fail(`${target}: 파일을 읽지 못했습니다 (${err.message}).`);
  }
}

async function loadCompany(base, stockCode) {
  const index = await fetchJson(base, "api/index.json");
  const entry = index.companies.find((c) => c.stock_code === stockCode);
  if (!entry) fail(`${stockCode}: 사이트에 없는 종목코드입니다 (api/index.json).`);
  return fetchJson(base, entry.json);
}

/** Python 의 f"{x:,.Nf}" 와 같게 — 천 단위 쉼표, 소수 N자리, 반올림은 짝수 쪽(Node 20+). */
function fixed(value, digits) {
  return value.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    roundingMode: "halfEven",
  });
}

function formatValue(metric, currency) {
  const value = metric.value;
  if (value === null) return "값 없음"; // 없는 값은 null — 0 으로 읽지 않는다.
  const unit = metric.unit;
  if (unit === "money") {
    if (currency === "KRW") return `${fixed(value / 1e8, 0)}억원`;
    return `${fixed(value, 0)} ${currency}`;
  }
  if (unit === "%") return `${fixed(value, 1)}%`;
  return `${fixed(value, 2)}${unit}`;
}

function cell(metric, currency) {
  if (!metric) return "-";
  const { emoji, label } = metric.signal;
  return `${emoji} ${label} ${formatValue(metric, currency)}`;
}

// 터미널에서 두 칸을 차지하는 글자(한글·한자·전각·이모지) — Python unicodedata 의 W·F 범위.
const WIDE = [
  [0x1100, 0x115f], [0x231a, 0x231b], [0x2329, 0x232a], [0x23e9, 0x23ec], [0x23f0, 0x23f0],
  [0x23f3, 0x23f3], [0x25fd, 0x25fe], [0x2614, 0x2615], [0x2648, 0x2653], [0x267f, 0x267f],
  [0x2693, 0x2693], [0x26a1, 0x26a1], [0x26aa, 0x26ab], [0x26bd, 0x26be], [0x26c4, 0x26c5],
  [0x26ce, 0x26ce], [0x26d4, 0x26d4], [0x26ea, 0x26ea], [0x26f2, 0x26f3], [0x26f5, 0x26f5],
  [0x26fa, 0x26fa], [0x26fd, 0x26fd], [0x2705, 0x2705], [0x270a, 0x270b], [0x2728, 0x2728],
  [0x274c, 0x274c], [0x274e, 0x274e], [0x2753, 0x2755], [0x2757, 0x2757], [0x2795, 0x2797],
  [0x27b0, 0x27b0], [0x27bf, 0x27bf], [0x2b1b, 0x2b1c], [0x2b50, 0x2b50], [0x2b55, 0x2b55],
  [0x2e80, 0x303e], [0x3041, 0x33ff], [0x3400, 0x4dbf], [0x4e00, 0x9fff], [0xa000, 0xa4cf],
  [0xa960, 0xa97f], [0xac00, 0xd7a3], [0xf900, 0xfaff], [0xfe10, 0xfe19], [0xfe30, 0xfe6f],
  [0xff00, 0xff60], [0xffe0, 0xffe6], [0x1f004, 0x1f004], [0x1f0cf, 0x1f0cf], [0x1f18e, 0x1f18e],
  [0x1f191, 0x1f19a], [0x1f200, 0x1f2ff], [0x1f300, 0x1f320], [0x1f32d, 0x1f335],
  [0x1f337, 0x1f37c], [0x1f37e, 0x1f393], [0x1f3a0, 0x1f3ca], [0x1f3cf, 0x1f3d3],
  [0x1f3e0, 0x1f3f0], [0x1f3f4, 0x1f3f4], [0x1f3f8, 0x1f43e], [0x1f440, 0x1f440],
  [0x1f442, 0x1f4fc], [0x1f4ff, 0x1f53d], [0x1f54b, 0x1f54e], [0x1f550, 0x1f567],
  [0x1f57a, 0x1f57a], [0x1f595, 0x1f596], [0x1f5a4, 0x1f5a4], [0x1f5fb, 0x1f64f],
  [0x1f680, 0x1f6c5], [0x1f6cc, 0x1f6cc], [0x1f6d0, 0x1f6d2], [0x1f6d5, 0x1f6d7],
  [0x1f6eb, 0x1f6ec], [0x1f6f4, 0x1f6fc], [0x1f7e0, 0x1f7eb], [0x1f90c, 0x1f93a],
  [0x1f93c, 0x1f945], [0x1f947, 0x1f9ff], [0x1fa70, 0x1faff], [0x20000, 0x3fffd],
];

function width(text) {
  let total = 0;
  for (const ch of text) {
    const code = ch.codePointAt(0);
    total += WIDE.some(([lo, hi]) => code >= lo && code <= hi) ? 2 : 1;
  }
  return total;
}

const pad = (text, w) => text + " ".repeat(Math.max(0, w - width(text)));

/** 경계값 한 줄. 업종이 달라 두 회사의 경계값이 다르면 둘 다 적는다(예: 금융업 ROA). */
function thresholds(metric, other, names) {
  if (!other || other.threshold_text === metric.threshold_text) return metric.threshold_text;
  return `${names[0]}: ${metric.threshold_text} / ${names[1]}: ${other.threshold_text}`;
}

/** 지표마다 한 줄: 이름 · A · B · 경계값. 순서는 파일의 지표 순서 그대로(순위를 매기지 않는다). */
function sideBySide(a, b) {
  const names = [a.company.name, b.company.name];
  const bMetrics = new Map(b.metrics.map((m) => [m.key, m]));
  const rows = [["지표", ...names, "경계값"]];
  for (const metric of a.metrics) {
    const other = bMetrics.get(metric.key);
    rows.push([
      metric.label,
      cell(metric, a.currency),
      cell(other, b.currency),
      thresholds(metric, other, names),
    ]);
  }
  const widths = [0, 1, 2].map((i) => Math.max(...rows.map((row) => width(row[i]))));
  const lines = [];
  rows.forEach((row, i) => {
    lines.push(row.slice(0, 3).map((text, n) => pad(text, widths[n])).join("  ") + "  " + row[3]);
    if (i === 0) lines.push("-".repeat(widths.reduce((s, w) => s + w, 0) + 4 + width(row[3]) + 2));
  });
  return lines;
}

function report(a, b) {
  let years = `${a.fiscal_year} 사업연도 · ${a.report.label}`;
  if (b.fiscal_year !== a.fiscal_year) years += ` / ${b.company.name}: ${b.fiscal_year} 사업연도`;
  return [
    years,
    "",
    ...sideBySide(a, b),
    "",
    "⊘ 는 그 업종에서 뜻이 없는 지표, ⚫ 는 공시에서 값을 찾지 못한 지표입니다(0 이 아닙니다).",
    "계산식·대신 볼 것·대조군 분포는 회사 페이지와 JSON 의 formula·note·peer 에 있습니다.",
    "출처: 금융감독원 전자공시시스템(DART)",
    a.disclaimer,
  ].join("\n");
}

function parseArgs(argv) {
  const positional = [];
  let base = SITE;
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--base") base = argv[++i];
    else if (argv[i].startsWith("--base=")) base = argv[i].slice("--base=".length);
    else positional.push(argv[i]);
  }
  if (positional.length !== 2 || !base) {
    fail("사용법: node examples/compare_signals.mjs <종목코드> <종목코드> [--base 사이트주소|빌드폴더]");
  }
  return { first: positional[0], second: positional[1], base };
}

const args = parseArgs(process.argv.slice(2));
const a = await loadCompany(args.base, args.first);
const b = await loadCompany(args.base, args.second);
process.stdout.write(report(a, b) + "\n");
