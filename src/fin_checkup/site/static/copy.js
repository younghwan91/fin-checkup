/* fin-checkup 코드 상자 복사 (/agents/) — 설치 줄·프롬프트·curl 을 클립보드에 쓴다. 클립보드를 못 쓰면
   상자의 글자를 선택해 두고 그렇다고 알린다. 아무것도 서버로 보내지 않는다.
   마크업: .fc-copy-box > pre + button.fc-copy-button[hidden] + .fc-copy-status (templates/agents/index.html). */
(function () {
  "use strict";

  // 끝의 빈 줄·공백을 뗀다 — 터미널에 붙였을 때 Enter 가 한 번 더 눌리지 않게.
  function clean(text) {
    return String(text).replace(/\s+$/, "");
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { clean: clean };
    return;
  }

  function wire(box) {
    var pre = box.querySelector("pre");
    var button = box.querySelector(".fc-copy-button");
    var status = box.querySelector(".fc-copy-status");
    if (!pre || !button || !status) return;
    button.hidden = false;

    function say(text) { status.textContent = text; }

    function select() {
      var range = document.createRange();
      range.selectNodeContents(pre);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      say("글자를 선택해 두었습니다. 복사해서 쓰세요.");
    }

    button.addEventListener("click", function () {
      say("");
      var text = clean(pre.textContent || "");
      if (!navigator.clipboard || !window.isSecureContext) return select();
      navigator.clipboard.writeText(text).then(function () { say("복사했습니다."); }, select);
    });
  }

  var boxes = document.querySelectorAll(".fc-copy-box");
  for (var i = 0; i < boxes.length; i++) wire(boxes[i]);
})();
