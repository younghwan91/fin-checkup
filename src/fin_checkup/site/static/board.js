/* fin-checkup 회사 페이지 보드 — 타일(#m-<key>)을 누르면 그 패널 아래 상세를 연다.
   JS 가 없어도 동작한다: 상세의 id 가 <details> 안에 있어 조각 주소로 오면 브라우저가 연다.
   JS 가 있으면 닫힌 상세 줄을 숨기고(html.js), 연 상세의 타일에 is-open 을 단다(:has 를 못 쓰는 브라우저용).
   아무것도 저장하거나 보내지 않는다. 마크업: templates/company/_board.html · _tile.html · _detail.html. */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");

  function mark() {
    var tiles = document.querySelectorAll(".fc-tile");
    for (var i = 0; i < tiles.length; i++) {
      var d = target(tiles[i].hash);
      tiles[i].classList.toggle("is-open", !!(d && d.open));
    }
  }

  function target(hash) {
    if (!hash || hash.length < 2) return null;
    var el = document.getElementById(decodeURIComponent(hash.slice(1)));
    return el ? el.closest("details") : null;
  }

  function open(hash) {
    var d = target(hash);
    if (!d) return;
    d.open = true;
    var fold = d.parentElement && d.parentElement.closest("details");
    if (fold) fold.open = true;
    d.scrollIntoView({ block: "nearest" });
    mark();
  }

  window.addEventListener("hashchange", function () { open(location.hash); });
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest("a.fc-tile");
    if (a && a.hash === location.hash) { ev.preventDefault(); open(a.hash); }
  });
  document.addEventListener("toggle", mark, true);
  open(location.hash);
  mark();
})();
