/* fin-checkup 시장 분포 — 지표 칩(#d-<key>)을 누르면 그 지표 패널 하나만 보인다.
   JS 가 없어도 동작한다: 패널은 <details>, 칩은 앵커. 아무것도 저장하거나 보내지 않는다. 마크업: templates/market/index.html. */
(function () {
  "use strict";
  var panels = document.querySelectorAll(".fc-mp"), chips = document.querySelectorAll(".fc-mpick a");
  function show() {
    var t = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    var on = (t && t.closest(".fc-mp")) || document.querySelector(".fc-mp[open]") || panels[0];
    for (var i = 0; i < panels.length; i++) panels[i].hidden = panels[i] !== on;
    on.open = true;
    for (i = 0; i < chips.length; i++) chips[i].setAttribute("aria-current", on.contains(document.getElementById(chips[i].hash.slice(1))));
  }
  if (!panels.length) return;
  document.documentElement.classList.add("fc-mp-js");
  window.addEventListener("hashchange", show);
  show();
})();
