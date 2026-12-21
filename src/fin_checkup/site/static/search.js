/* fin-checkup 검색 — 회사 이름 · 6자리 종목코드 · 초성(ㅅㅅㅈㅈ).
   인덱스(search-index.json)는 처음 입력할 때 한 번 받는다. 링크는 <html data-root> 기준 상대경로라
   GitHub Pages 하위 경로(/fin-checkup/)에서도 그대로 동작한다. 외부 요청·저장·추적 없음.
   결과 순서는 "얼마나 맞았나 → 짧은 이름 → 이름순" 뿐이다. 지표로 줄 세우지 않는다.
   <form data-fc-pick> 는 고르기 모드: 회사 페이지로 가지 않고 그 form 에 "fc-pick" 이벤트
   (detail = {code, name})를 보낸다 — 비교 페이지(compare.js)가 회사를 더할 때 쓴다. */
(function () {
  "use strict";

  // site/hangul.py normalize_name 과 같은 규칙.
  function norm(s) {
    return String(s).replace(/\s+|\(주\)|㈜|주식회사/g, "").toLowerCase();
  }

  // site/hangul.py jamo 와 같은 표 — 자판에서 누르는 낱자로 푼다. 조합 중인 "삼성ㅈ" 도
  // "삼성전자" 의 앞부분이 되게 한다(ㅅㅏㅁㅅㅓㅇㅈ ⊂ ㅅㅏㅁㅅㅓㅇㅈㅓㄴㅈㅏ).
  var CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
  var JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅗㅏ", "ㅗㅐ", "ㅗㅣ", "ㅛ", "ㅜ",
    "ㅜㅓ", "ㅜㅔ", "ㅜㅣ", "ㅠ", "ㅡ", "ㅡㅣ", "ㅣ"];
  var JONG = ["", "ㄱ", "ㄲ", "ㄱㅅ", "ㄴ", "ㄴㅈ", "ㄴㅎ", "ㄷ", "ㄹ", "ㄹㄱ", "ㄹㅁ", "ㄹㅂ", "ㄹㅅ", "ㄹㅌ",
    "ㄹㅍ", "ㄹㅎ", "ㅁ", "ㅂ", "ㅂㅅ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"];
  var COMPOUND = { "ㄳ": "ㄱㅅ", "ㄵ": "ㄴㅈ", "ㄶ": "ㄴㅎ", "ㄺ": "ㄹㄱ", "ㄻ": "ㄹㅁ", "ㄼ": "ㄹㅂ", "ㄽ": "ㄹㅅ",
    "ㄾ": "ㄹㅌ", "ㄿ": "ㄹㅍ", "ㅀ": "ㄹㅎ", "ㅄ": "ㅂㅅ", "ㅘ": "ㅗㅏ", "ㅙ": "ㅗㅐ", "ㅚ": "ㅗㅣ",
    "ㅝ": "ㅜㅓ", "ㅞ": "ㅜㅔ", "ㅟ": "ㅜㅣ", "ㅢ": "ㅡㅣ" };

  function jamo(text) {
    var out = "";
    var starts = [];
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      var code = text.charCodeAt(i);
      starts.push(out.length);
      if (code >= 0xac00 && code <= 0xd7a3) {
        var o = code - 0xac00;
        out += CHO.charAt(Math.floor(o / 588)) + JUNG[Math.floor((o % 588) / 28)] + JONG[o % 28];
      } else {
        out += COMPOUND[ch] || ch;
      }
    }
    return { s: out, starts: starts };
  }

  // 0 앞부분 · 1 이름 안(글자 경계에서 시작) · -1 안 맞음. site/hangul.py jamo_match 와 같다.
  function jamoMatch(j, qj) {
    if (!qj) return -1;
    if (j.s.indexOf(qj) === 0) return 0;
    for (var i = 1; i < j.starts.length; i++) {
      if (j.s.substr(j.starts[i], qj.length) === qj) return 1;
    }
    return -1;
  }

  // 영문 회사명은 영숫자만 남겨 견준다("Samsung Electronics Co.,Ltd" → samsungelectronicscoltd).
  // 낱말 경계마다의 꼬리도 둔다 — "electronics" 로도 찾게. site/hangul.py eng_tails 와 같다.
  function engTails(eng) {
    var words = String(eng || "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
    var tails = [];
    for (var i = 0; i < words.length; i++) tails.push(words.slice(i).join(""));
    return tails;
  }

  // 맞은 정도 [순위, 맞은 별칭·영문명]. 낮을수록 잘 맞았다. 지표·시가총액은 보지 않는다.
  // mcp/core.py _rank 와 같은 규칙이다(tests/test_site_search.py 가 둘을 견준다).
  //   0 이름·종목코드·별칭·영문명이 그대로 같음
  //   1 이름·종목코드의 앞부분(조합 중인 글자 포함)
  //   2 별칭·영문명의 앞부분
  //   3 이름 안(글자 경계) · 영문명의 다른 낱말부터 · 숫자 3자리 이상이 종목코드 안
  //   4 초성 앞부분 · 5 초성 안
  function rank(item, q, qj, qe) {
    var name = item._n || (item._n = norm(item.name));
    var code = String(item.code).toLowerCase();
    var cho = item.chosung || "";
    var aliases = item._a || (item._a = (item.aliases || []).map(norm));
    var tails = item._e || (item._e = engTails(item.eng));
    var i;
    if (name === q || code === q) return [0, ""];
    for (i = 0; i < aliases.length; i++) if (aliases[i] === q) return [0, item.aliases[i]];
    if (qe && tails.length && tails[0] === qe) return [0, item.eng];
    if (name.indexOf(q) === 0 || code.indexOf(q) === 0) return [1, ""];
    var nj = item._j || (item._j = jamo(name));
    var m = jamoMatch(nj, qj);
    if (m === 0) return [1, ""];
    for (i = 0; i < aliases.length; i++) {
      if (aliases[i].indexOf(q) === 0 || jamoMatch(jamo(aliases[i]), qj) === 0) return [2, item.aliases[i]];
    }
    if (qe && tails.length && tails[0].indexOf(qe) === 0) return [2, item.eng];
    if (m === 1 || name.indexOf(q) > 0) return [3, ""];
    for (i = 1; qe && i < tails.length; i++) if (tails[i].indexOf(qe) === 0) return [3, item.eng];
    if (/^\d{3,}$/.test(q) && code.indexOf(q) > 0) return [3, ""];
    if (cho.indexOf(q) === 0) return [4, ""];
    if (cho.indexOf(q) > 0) return [5, ""];
    return [-1, ""];
  }

  // 맞은 회사 전부 {rank, via, item}, "얼마나 맞았나 → 짧은 이름 → 이름순" — mcp/core.py _search 와 같다.
  function matchAll(items, raw) {
    var q = norm(raw || "");
    if (!q) return [];
    var qj = jamo(q).s;
    // 영문으로 친 검색어만 영문명과 견준다(한글이 섞이면 영숫자만 남겨도 뜻이 달라진다).
    var qe = /^[\x00-\x7f]+$/.test(raw) ? engTails(raw)[0] || "" : "";
    var hits = [];
    for (var i = 0; i < items.length; i++) {
      var r = rank(items[i], q, qj, qe);
      if (r[0] >= 0) hits.push({ rank: r[0], via: r[1], item: items[i] });
    }
    hits.sort(function (a, b) {
      if (a.rank !== b.rank) return a.rank - b.rank;
      if (a.item._n.length !== b.item._n.length) return a.item._n.length - b.item._n.length;
      return a.item.name < b.item.name ? -1 : a.item.name > b.item.name ? 1 : 0;
    });
    return hits;
  }

  function search(items, raw, limit) {
    return matchAll(items, raw).slice(0, limit || 10).map(function (h) { return h.item; });
  }

  // Enter 로 바로 갈 회사: 그대로 같은 것이 하나뿐이거나 후보가 하나뿐일 때만. 아니면 null —
  // "삼성"+Enter 가 이름순 첫 회사로 가 버리지 않게 한다. mcp/core.py resolve_company 와 같은 생각.
  function enterPick(hits) {
    if (hits.length === 1) return hits[0].item;
    if (hits.length && hits[0].rank === 0 && hits[1].rank !== 0) return hits[0].item;
    return null;
  }

  // 목록 아래 한 줄. 빈 문자열이면 보이지 않는다.
  function statusText(raw, total, shown) {
    var q = String(raw || "").trim();
    if (!q) return "";
    if (total === 0) {
      return "\u201c" + q + "\u201d 검색 결과가 없습니다. 한국 상장사(코스피·코스닥·코넥스)만 있습니다 — "
        + "종목코드 6자리·초성(ㅅㅅㅈㅈ)·영문 이름으로도 찾을 수 있습니다.";
    }
    if (total > shown) return total + "곳 중 " + shown + "곳만 보입니다. 이름을 더 입력해 보세요.";
    return "";
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { search: search, matchAll: matchAll, enterPick: enterPick, statusText: statusText,
      norm: norm, jamo: jamo };
    return;
  }

  var root = document.documentElement.getAttribute("data-root") || "./";
  var loading = null;

  // 받지 못하면 null — "결과 없음" 과 "목록을 못 받음" 을 다르게 말한다.
  function load() {
    if (!loading) {
      loading = fetch(root + "search-index.json")
        .then(function (r) { return r.json(); })
        .then(function (data) { return data.companies; })
        .catch(function () { loading = null; return null; });
    }
    return loading;
  }

  function hrefOf(item) { return root + "c/" + item.code + "/"; }

  var LIMIT = 10;

  function wire(form) {
    var input = form.querySelector("input[type=search]");
    var list = form.querySelector(".fc-results");
    if (!input || !list) return;
    var panel = form.querySelector(".fc-results-panel");
    var status = form.querySelector(".fc-search-status");
    var more = form.querySelector(".fc-search-more");
    var pickMode = form.hasAttribute("data-fc-pick");
    var hits = [];
    var limit = LIMIT;
    var note = "";
    var active = -1;

    function shown() { return hits.slice(0, limit); }

    function choose(item) {
      if (!pickMode) {
        window.location.href = hrefOf(item);
        return;
      }
      form.dispatchEvent(new CustomEvent("fc-pick", { detail: { code: item.code, name: item.name } }));
      input.value = "";
      hits = [];
      note = "";
      active = -1;
      paint();
    }

    function paint() {
      var rows = shown();
      list.textContent = "";
      rows.forEach(function (hit, i) {
        var item = hit.item;
        var li = document.createElement("li");
        li.id = list.id + "-" + i;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", i === active ? "true" : "false");
        var a = document.createElement("a");
        a.href = hrefOf(item);
        a.tabIndex = -1;
        var name = document.createElement("span");
        name.textContent = item.name;
        if (hit.via) {
          // 왜 이 회사가 나왔는지 — 공시 이름과 다른 별칭·영문명으로 맞았다.
          var via = document.createElement("span");
          via.className = "fc-result-via";
          via.textContent = " (" + hit.via + ")";
          name.appendChild(via);
        }
        var meta = document.createElement("small");
        meta.textContent = item.code + (item.market ? " · " + item.market : "");
        a.appendChild(name);
        a.appendChild(meta);
        li.appendChild(a);
        list.appendChild(li);
      });
      var text = note || statusText(input.value, hits.length, rows.length);
      if (status) status.textContent = text;
      var cut = hits.length > rows.length;
      if (more) {
        more.hidden = !cut;
        more.textContent = hits.length + "곳 모두 보기";
      }
      list.hidden = rows.length === 0;
      var open = rows.length > 0 || !!text;
      if (panel) panel.hidden = !open;
      input.setAttribute("aria-expanded", rows.length > 0 ? "true" : "false");
      if (active >= 0) input.setAttribute("aria-activedescendant", list.id + "-" + active);
      else input.removeAttribute("aria-activedescendant");
    }

    function update() {
      var q = input.value;
      load().then(function (items) {
        if (input.value !== q) return;
        note = items ? "" : (q.trim() ? "검색 목록을 받지 못했습니다. 잠시 뒤 다시 입력해 주세요." : "");
        hits = items ? matchAll(items, q) : [];
        limit = LIMIT;
        // 그대로 맞은 회사가 하나뿐일 때만 미리 고른다 — Enter 가 그 회사로 간다.
        active = enterPick(hits) ? 0 : -1;
        paint();
      });
    }

    input.addEventListener("input", update);
    input.addEventListener("focus", load);
    input.addEventListener("keydown", function (e) {
      var rows = shown();
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!rows.length) return;
        e.preventDefault();
        var step = e.key === "ArrowDown" ? 1 : -1;
        active = active < 0 && step < 0 ? rows.length - 1 : (active + step + rows.length) % rows.length;
        paint();
      } else if (e.key === "Escape") {
        hits = [];
        note = "";
        active = -1;
        paint();
      }
    });
    if (more) {
      more.addEventListener("click", function () {
        limit = hits.length;
        paint();
        input.focus();
      });
    }
    // Enter: 화살표로 고른 결과로. 안 골랐으면 그대로 맞은 회사가 하나뿐일 때만 간다 —
    // 아니면 목록에서 고르라고 말한다("현대차"+Enter 가 현대차증권으로 가던 일).
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var q = input.value;
      load().then(function (items) {
        if (input.value !== q || !items) return;
        var all = matchAll(items, q);
        var chosen = active >= 0 && hits.length ? shown()[active] : null;
        var pick = chosen ? chosen.item : enterPick(all);
        if (pick) {
          choose(pick);
          return;
        }
        hits = all;
        note = all.length ? "정확히 같은 이름이 하나가 아닙니다 — 목록에서 골라 주세요." : "";
        paint();
      });
    });

    list.addEventListener("click", function (e) {
      var li = e.target.closest("li");
      var i = li ? Array.prototype.indexOf.call(list.children, li) : -1;
      var rows = shown();
      if (i < 0 || !rows[i] || !pickMode) return;
      e.preventDefault();
      choose(rows[i].item);
    });
    if (pickMode) return; // 고르기 모드는 ?q= 로 미리 채우지 않는다.

    var initial = new URLSearchParams(window.location.search).get("q");
    if (initial && !input.value) {
      input.value = initial;
      update();
    }
  }

  var forms = document.querySelectorAll("form.fc-search");
  for (var i = 0; i < forms.length; i++) wire(forms[i]);
})();
