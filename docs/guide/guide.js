// The beginner's guide: operating system tabs, copy buttons, and a language switch that keeps your place.
// No framework, no tracking. The page works without it: every block then shows with its own title.
(function () {
  var root = document.documentElement;

  function pick(os) {
    root.setAttribute("data-os", os);
    try { localStorage.setItem("homebrain-os", os); } catch (e) {}
    document.querySelectorAll(".os-tabs button").forEach(function (b) {
      b.setAttribute("aria-selected", b.getAttribute("data-os") === os ? "true" : "false");
    });
  }

  document.querySelectorAll(".os-tabs button").forEach(function (b) {
    b.addEventListener("click", function () {
      var top = b.getBoundingClientRect().top;
      pick(b.getAttribute("data-os"));
      window.scrollBy(0, b.getBoundingClientRect().top - top); // the tab you clicked stays under your finger
    });
  });
  pick(root.getAttribute("data-os") || "win");

  document.querySelectorAll(".cmd").forEach(function (box) {
    var button = box.querySelector(".copy");
    var code = box.querySelector("code");
    if (!button || !code) return;
    button.addEventListener("click", function () {
      var done = function () {
        var old = button.textContent;
        button.textContent = button.getAttribute("data-done") || "Copied";
        setTimeout(function () { button.textContent = old; }, 2000);
      };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(code.textContent).then(done);
      } else {
        var range = document.createRange();
        range.selectNodeContents(code);
        var sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        try { document.execCommand("copy"); done(); } catch (e) {}
      }
    });
  });

  // Switching language keeps the section you are reading
  document.querySelectorAll(".langs a").forEach(function (a) {
    a.addEventListener("click", function () {
      if (location.hash) a.href = a.href.split("#")[0] + location.hash;
      try { localStorage.setItem("homebrain-lang", a.getAttribute("hreflang")); } catch (e) {}
    });
  });
})();
