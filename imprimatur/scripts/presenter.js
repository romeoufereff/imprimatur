/* imprimatur — presenter view (inlined into index.html by assemble_deck.py, both viewers).
 *
 * N in the deck viewer opens a second window for the presenter: the slide the room sees, at the
 * step it is on (at rest), the next step or slide, the speaker notes of the slide, the time on
 * this slide (against its target when the notes give one), the time since the view opened, the
 * clock, the slide number and "step 2 of 4". Keys pressed in either window drive the deck.
 *
 * Nothing happens until N is pressed: this script only defines window.__imprimaturPresenter,
 * the audience window gains no element, no listener of its own and no request.
 *
 * How the two windows talk. The view is an about:blank window this page opens and writes: it
 * inherits this page's origin (file:// included, where BroadcastChannel and a second document's
 * own scripts would be cut off from the deck), so this script builds it and drives it directly.
 * Its keys call the viewer's own key handler; the viewer calls update() whenever what is on stage
 * changes. The previews are the deck's own slide files (`?step=k` frozen at a settled step,
 * `?static=1` finished) or, in the single-file export, the embedded documents
 * (window.__slideDoc): no network either way.
 *
 * Notes: <script type="application/json" id="deck-notes"> in index.html, written by
 * assemble_deck.py from each slide's notes (scripts/speaker_notes.py — the PPTX export's
 * convention: <aside class="notes">, .speaker-notes, [data-speaker-notes], a "notes:" comment;
 * `data-seconds` on the aside is the slide's rehearsal target).
 *
 * api (from the viewer): { slides: [file…], state() → {current, stage, stages, stepping},
 *                          key(key, shiftKey) }
 */
(function () {
  "use strict";
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function fmt(sec) {
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
    return (h ? h + ":" + pad(m) : String(m)) + ":" + pad(s);
  }
  var KEYS = ["ArrowRight", "ArrowDown", "PageDown", " ", "Spacebar", "ArrowLeft", "ArrowUp", "PageUp",
              "Backspace", "Home", "End", "Enter", "r", "R", "t", "T", "s", "S"];
  var PAGE = [
    "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"UTF-8\"><title>Presenter view</title><style>",
    "*{box-sizing:border-box;margin:0;padding:0}",
    "html,body{width:100%;height:100%;background:#0F1115;color:#E6E8EC;font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;overflow:hidden}",
    "body{display:flex;flex-direction:column;padding:16px;gap:12px}",
    "#p-top{display:flex;align-items:baseline;gap:22px;font-size:18px;white-space:nowrap}",
    "#p-pos{font-size:22px;font-weight:600}#p-step{color:#9AA0AA}.sp{flex:1}",
    ".t{font-variant-numeric:tabular-nums}.t b{font-weight:600;font-size:26px}.t small{color:#9AA0AA;font-size:13px;margin-right:6px;text-transform:uppercase;letter-spacing:.06em}",
    "#p-slide-time.over b{color:#B4690E}",
    "#p-reset{background:none;border:1px solid #3A4150;color:#E6E8EC;border-radius:6px;padding:4px 10px;font-size:13px;cursor:pointer}",
    "#p-main{flex:1;min-height:0;display:grid;grid-template-columns:62fr 38fr;gap:16px}",
    "#p-left,#p-side{min-height:0;display:flex;flex-direction:column;gap:8px}",
    ".lbl{color:#9AA0AA;font-size:13px;text-transform:uppercase;letter-spacing:.06em}",
    ".box{position:relative;width:100%;aspect-ratio:16/9;background:#171A21;border:1px solid #272B34;flex:none}",
    "#p-current{width:min(100%,calc((100vh - 120px)*16/9))}",
    ".box iframe{position:absolute;inset:0;width:100%;height:100%;border:0;pointer-events:none}",
    "#p-end{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#9AA0AA;font-size:18px}",
    "#p-notes{flex:1;min-height:0;overflow:auto;background:#171A21;border:1px solid #272B34;padding:14px 16px;font-size:22px;line-height:1.45}",
    "#p-notes p+p{margin-top:.6em}#p-notes .none{color:#9AA0AA;font-size:17px}",
    "</style></head><body>",
    "<div id=\"p-top\"><span id=\"p-pos\"></span><span id=\"p-step\"></span><span class=\"sp\"></span>",
    "<span class=\"t\" id=\"p-slide-time\"><small>This slide</small><b></b></span>",
    "<span class=\"t\" id=\"p-elapsed\"><small>Elapsed</small><b></b></span>",
    "<span class=\"t\" id=\"p-clock\"><small>Clock</small><b></b></span>",
    "<button id=\"p-reset\" title=\"Start the timers again\">Reset</button></div>",
    "<div id=\"p-main\"><section id=\"p-left\"><div class=\"lbl\">Now</div>",
    "<div class=\"box\" id=\"p-current\"><iframe id=\"p-current-frame\" title=\"current slide\" tabindex=\"-1\"></iframe></div></section>",
    "<section id=\"p-side\"><div class=\"lbl\" id=\"p-next-label\">Next</div>",
    "<div class=\"box\" id=\"p-next\"><iframe id=\"p-next-frame\" title=\"next\" tabindex=\"-1\"></iframe><div id=\"p-end\">End of deck</div></div>",
    "<div class=\"lbl\">Notes</div><div id=\"p-notes\"></div></section></div>"
  ].join("");   // (no closing body / html tags: the single-file export rewrites the page's own)

  window.__imprimaturPresenter = function (api) {
    var notes = {};
    try { var el = document.getElementById("deck-notes"); if (el) notes = JSON.parse(el.textContent) || {}; } catch (e) { notes = {}; }
    var win = null, ui = null, t0 = 0, slideT0 = 0, onSlide = -1, last = null;

    // a slide document for a preview: `step` k (1-based, frozen at rest) or finished
    function show(frame, file, step) {
      var k = file + "|" + (step || 0);
      if (frame.__shown === k) return;
      frame.__shown = k;
      if (typeof window.__slideDoc === "function") { frame.removeAttribute("src"); frame.srcdoc = window.__slideDoc(file, !step, false, step || 0); }
      else frame.src = new URL(file + (step ? "?step=" + step : "?static=1"), location.href).href;
    }
    function tick() {
      if (!ui || !win || win.closed) return;
      var now = Date.now(), st = notes[api.slides[onSlide]] || {};
      ui.slideTime.querySelector("b").textContent = fmt((now - slideT0) / 1000) + (st.seconds ? " / " + fmt(st.seconds) : "");
      ui.slideTime.className = "t" + (st.seconds && (now - slideT0) / 1000 > st.seconds ? " over" : "");
      ui.elapsed.querySelector("b").textContent = fmt((now - t0) / 1000);
      var d = new Date();
      ui.clock.querySelector("b").textContent = pad(d.getHours()) + ":" + pad(d.getMinutes());
    }
    function update() {
      if (!ui || !win || win.closed) return;
      var s = api.state(), n = s.current, total = api.slides.length, file = api.slides[n];
      var stepped = !!(s.stepping && s.stages > 1), stage = Math.max(0, Math.min(s.stage || 0, (s.stages || 1) - 1));
      if (n !== onSlide) { onSlide = n; slideT0 = Date.now(); }
      ui.pos.textContent = "Slide " + (n + 1) + " / " + total;
      ui.step.textContent = stepped ? "step " + (stage + 1) + " of " + s.stages : "";
      // now: the step the room is on, at rest (the last step is the finished slide)
      show(ui.cur, file, stepped && stage < s.stages - 1 ? stage + 1 : 0);
      // next: the next step of this slide, else the next slide finished
      if (stepped && stage < s.stages - 1) {
        ui.nextLabel.textContent = "Next: step " + (stage + 2) + " of " + s.stages;
        ui.end.style.display = "none"; ui.nxt.style.visibility = "visible";
        show(ui.nxt, file, stage + 2 < s.stages ? stage + 2 : 0);
      } else if (n + 1 < total) {
        ui.nextLabel.textContent = "Next: slide " + (n + 2);
        ui.end.style.display = "none"; ui.nxt.style.visibility = "visible";
        show(ui.nxt, api.slides[n + 1], 0);
      } else {
        ui.nextLabel.textContent = "Next";
        ui.nxt.style.visibility = "hidden"; ui.end.style.display = "flex";
      }
      var key = file + "|" + (stepped ? stage : "-");
      if (key !== last) {
        last = key;
        var paras = (notes[file] && notes[file].notes) || [], doc = win.document;
        ui.notes.textContent = "";
        if (!paras.length) {
          var none = doc.createElement("p"); none.className = "none"; none.textContent = "No speaker notes for this slide.";
          ui.notes.appendChild(none);
        }
        paras.forEach(function (t) { var p = doc.createElement("p"); p.textContent = t; ui.notes.appendChild(p); });
      }
      tick();
    }
    function onKey(e) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "n" || e.key === "N") { e.preventDefault(); return; }
      if (KEYS.indexOf(e.key) >= 0 || /^[0-9]$/.test(e.key)) e.preventDefault();
      api.key(e.key, e.shiftKey);
    }
    function open() {
      if (win && !win.closed && ui) { try { win.focus(); } catch (e) {} update(); return win; }
      win = window.open("", "imprimatur-presenter", "popup=yes,width=1280,height=760");
      if (!win) return null;                 // blocked: the audience window carries on as it was
      var d = win.document;
      d.open(); d.write(PAGE); d.close();
      var $ = function (id) { return d.getElementById(id); };
      ui = { pos: $("p-pos"), step: $("p-step"), slideTime: $("p-slide-time"), elapsed: $("p-elapsed"), clock: $("p-clock"),
             cur: $("p-current-frame"), nxt: $("p-next-frame"), nextLabel: $("p-next-label"), end: $("p-end"), notes: $("p-notes") };
      t0 = Date.now(); slideT0 = t0; onSlide = -1; last = null;
      $("p-reset").addEventListener("click", function () { t0 = slideT0 = Date.now(); tick(); });
      d.addEventListener("keydown", onKey);
      // a preview with a motion runtime forwards its keys to the window that holds it
      win.addEventListener("message", function (e) {
        var m = e.data;
        if (m && m.ns === "imprimatur-motion" && m.type === "key") api.key(m.key, !!m.shiftKey);
      });
      win.setInterval(tick, 250);
      win.__imprimaturPresenter = { update: update };
      update();
      try { win.focus(); } catch (e) {}
      return win;
    }
    return { open: open, update: update, isOpen: function () { return !!(win && !win.closed && ui); } };
  };
})();
