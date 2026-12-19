// The header of a narrow screen: the scroll decision, the text-field test and the markup facts. No browser runs here.
// Run: node phone-header-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, load, ok } = require("./_page.js");
const page = fs.readFileSync(pageFile, "utf8");
const P = load();
const run = (ys, st, top) => { st = st || { last: 0, hidden: false }; return ys.map((y) => { P.hdrStep(st, y, top); return st.hidden; }); };

ok("after a smooth scroll the check waits while the offset changes, and corrects only a stopped scroll", () => {
  assert.equal(P.scrollSettle(100, 160, 20, 70, 0, 23), "wait", "still moving, element not yet in place");
  assert.equal(P.scrollSettle(100, 160, 70, 70, 0, 23), "wait", "moving, even when it passes the right place");
  assert.equal(P.scrollSettle(300, 300, 20, 70, 5, 23), "fix", "stopped short: correct");
  assert.equal(P.scrollSettle(300, 300, 130, 70, 5, 23), "fix", "stopped past it: correct");
  assert.equal(P.scrollSettle(300, 300, 70, 70, 5, 23), "ok", "stopped in place: leave it");
  assert.equal(P.scrollSettle(300, 300, 108, 70, 0, 23), "ok", "within the margin below");
  assert.equal(P.scrollSettle(100, 160, 20, 70, 23, 23), "fix", "tries ran out while moving: correct at last");
  assert.equal(P.scrollSettle(100, 160, 70, 70, 23, 23), "ok", "tries ran out, in place");
  assert.equal(P.scrollSettle(100, 160, 120, 70, 3, 23, 20), "abort", "the distance grew: the viewer scrolled away");
  assert.equal(P.scrollSettle(100, 160, 40, 70, 3, 23, 50), "wait", "the distance shrank: the scroll goes on");
});
ok("a scroll down hides the header, but not at or above its height", () => {
  assert.deepEqual(run([0, 10, 30, 48]), [false, false, false, false], "without a measured height the limit is 48");
  assert.deepEqual(run([0, 20, 40, 60, 80]), [false, false, false, true, true]);
  assert.deepEqual(run([0, 20, 40, 60, 62, 64, 80], null, 63), [false, false, false, false, false, false, true], "the measured height of the header is the limit");
});
ok("a scroll up of a few pixels shows the header from anywhere: deep, at the bottom, in small steps", () => {
  assert.deepEqual(run([2000, 1996], { last: 2000, hidden: true }), [true, false], "4px up from deep");
  assert.deepEqual(run([9000, 8995], { last: 9000, hidden: true }), [true, false], "5px up from the bottom");
  assert.deepEqual(run([1000, 999, 998, 997, 996], { last: 1000, hidden: true }), [true, true, true, true, false], "1px steps add up to 4");
  assert.deepEqual(run([500, 400, 300, 64], { last: 500, hidden: true }, 63), [true, false, false, false], "a long way up shows it at the first step and ends shown");
  assert.deepEqual(run([60], { last: 5000, hidden: true }, 63), [false], "a jump to the top (the keyboard closes and the page is cut) shows it");
});
ok("any scroll up shows the header again, not only at the top", () => {
  assert.deepEqual(run([0, 100, 200, 300, 295, 296, 350]), [false, true, true, true, false, false, true], "5px up shows it, 1px down is under the threshold");
});
ok("a move under the threshold changes nothing and is not counted, a slow drag adds up", () => {
  const st = { last: 0, hidden: false };
  assert.deepEqual(run([100, 200], st), [true, true]);
  assert.deepEqual(run([199, 201, 200, 202, 201], st), [true, true, true, true, true], "jitter of 1 to 2px leaves it hidden");
  assert.deepEqual(run([199, 198, 197, 196], { last: 200, hidden: true }), [true, true, true, false], "1px steps count from the last decision: -3 changes nothing, -4 shows it");
  assert.deepEqual(run([201, 202, 203, 204], { last: 200, hidden: false }), [false, false, false, true], "a slow drag down hides at +4, below the header height");
});
ok("at the top the header is always shown and the position is kept", () => {
  const st = { last: 500, hidden: true };
  P.hdrStep(st, 0);
  assert.equal(st.hidden, false);
  assert.equal(st.last, 0);
  P.hdrStep(st, -30);
  assert.equal(st.last, 0, "an overscroll bounce does not store a negative position");
  P.hdrStep(st, 8);
  assert.equal(st.hidden, false, "at or under the top limit");
});
ok("a text field is a textarea or an input of a text kind", () => {
  assert.ok(P.isTextField("TEXTAREA", ""));
  assert.ok(P.isTextField("textarea", undefined));
  ["text", "search", "email", "url", "tel", "number", "password", undefined, ""].forEach((t) => assert.ok(P.isTextField("input", t), String(t)));
  ["checkbox", "radio", "button", "submit", "range", "file"].forEach((t) => assert.ok(!P.isTextField("input", t), t));
  assert.ok(!P.isTextField("select", "text") && !P.isTextField("button", "text") && !P.isTextField("div", "") && !P.isTextField(null, null));
});

const css = page.slice(page.indexOf("<style"), page.indexOf("</style>"));
ok("the Filters button sits in front of the tabs, in one fold element, and starts closed", () => {
  const m = page.match(/<div id="tabfold" class="tabfold">\s*<button id="filtbtn"[^>]*>[\s\S]*?<\/button>\s*<div id="tabs"[^>]*><\/div>\s*<\/div>/);
  assert.ok(m, "the fold holds the button and the tabs, in this order");
  assert.match(m[0], /type="button"/);
  assert.match(m[0], /aria-expanded="false"/);
  assert.match(m[0], /aria-controls="tabs"/);
  assert.match(m[0], /id="filtn"[^>]*hidden/, "the count of filters starts hidden");
});
ok("the fold shows the tabs only on a narrow screen when it is closed, and the button only there", () => {
  assert.match(css, /\.hdet, \.filtbtn \{ display: none; \}/, "wide screens hide the button and the details toggle");
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /\.tabfold:not\(\.open\) \.tabs \{ display: none; \}/);
  assert.match(narrow, /\.filtbtn \{ display: flex;/);
  assert.match(narrow, /\.hdet \{ display: inline-block;/);
});
ok("the media query of the style sheet is the text of NARROW in the script", () => {
  const n = page.match(/var NARROW = "([^"]+)";/);
  assert.ok(n, "NARROW is defined");
  assert.ok(css.includes("@media " + n[1] + " {"), "the style sheet uses the same query");
});
ok("the header slides away with a class, keeps its box, and does not animate for reduced motion", () => {
  assert.match(css, /header\.bar\.hide \{ transform: translateY\(-100%\); visibility: hidden;/);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\) \{ header\.bar, header\.bar\.hide \{ transition: none; \} \}/);
  assert.match(css, /header\.bar \{ transition: transform 0\.2s ease/);
});
ok("the Filters button keeps the 44 pixel touch target; the buttons of the header are 24 pixels on a narrow screen and 44 on a wide coarse one", () => {
  const coarse = css.slice(css.lastIndexOf("@media (pointer: coarse)"));
  assert.match(coarse, /#needbox, #filtbtn,/, "the Filters button is in the 44px rule");
  assert.ok(!/#hdet/.test(coarse), "the details button is only on a narrow screen and is not in the 44px rule");
  assert.match(coarse, /#refresh, #send, #addnote, \.slimrow \.open, \.opt \{ min-height: 44px; \}/, "a tablet keeps 44px");
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"), css.lastIndexOf("@media (pointer: coarse)"));
  const m = narrow.match(/header\.bar #hdet, header\.bar #refresh, header\.bar #send, header\.bar #needbox \{([^}]*)\}/);
  assert.ok(m, "one rule for the four buttons of the header, with ids as strong as the 44px rule plus a class");
  assert.match(m[1], /min-height: 24px;/);
  assert.match(m[1], /padding-block: 2px;/);
});
ok("the scroll listener is passive, on the capture phase of the document, and decides at once", () => {
  assert.match(page, /document\.addEventListener\("scroll", onHdrScroll, \{ passive: true, capture: true \}\);/);
  const f = page.slice(page.indexOf("function onHdrScroll"), page.indexOf('document.addEventListener("scroll", onHdrScroll'));
  assert.ok(!/requestAnimationFrame|setTimeout/.test(f), "no frame callback that a hidden webview could hold back for ever");
  assert.match(f, /hdrStep\(hdrSt, y, hdrTop\(\)\);/, "the header height is the limit");
  assert.match(f, /t\.contains\(hd\)\) y = t\.scrollTop/, "a scrolling box around the page counts too");
});
ok("a page jump holds the header only against hiding: a scroll up in that second still shows it", () => {
  const f = page.slice(page.indexOf("function onHdrScroll"), page.indexOf('document.addEventListener("scroll", onHdrScroll'));
  assert.match(f, /var was = hdrSt\.hidden;\s*hdrStep\(hdrSt, y, hdrTop\(\)\);\s*if \(!was && clockMs\(\) < hdrUntil\) hdrSt\.hidden = false;/);
});
ok("a text field with focus keeps no state: it hides the header once, below the header height, and a later scroll up wins", () => {
  const a = page.indexOf('document.addEventListener("focusin"');
  const f = page.slice(a, page.indexOf('window.addEventListener("resize"', a));
  assert.match(f, /if \(y <= hdrTop\(\)\) return;/, "at the top the header stays");
  assert.match(f, /hdrSt\.hidden = true; setHdr\(true\);/);
  assert.ok(!page.includes('"focusout"'), "nothing waits for a blur: Android does not blur a field when the keyboard closes");
  assert.ok(!/\btyping\b\s*(=|&&|\|\|)/.test(page.slice(page.indexOf("function onHdrScroll") - 600, a + 800)), "no typing state");
  assert.ok(!page.includes("hdrTick"), "no throttle flag that can stay set");
  const s = page.slice(page.indexOf("function onHdrScroll"), a);
  assert.ok(!/activeElement|isTextField/.test(s), "the scroll decision does not look at the focus");
});
ok("the details button holds the header, and a resize to a wide screen clears the held height of main", () => {
  const i = page.indexOf('$("hdet").addEventListener("click"');
  const h = page.slice(i, i + 400);
  assert.match(h, /hd\.classList\.toggle\("det", on\);\s*hdrHold\(\);/);
  assert.match(page, /if \(!narrow\(\)\) \{ hdrSt\.hidden = false; setHdr\(false\); document\.querySelector\("main"\)\.style\.minHeight = ""; \}/);
});
ok("the scroll targets show the header and use the measured header height", () => {
  const b = page.slice(page.indexOf("function bringIntoView"), page.indexOf("function bringIntoView") + 900);
  assert.match(b, /hd\.getBoundingClientRect\(\)\.height/);
  assert.match(b, /hdrHold\(\);/);
});
ok("a long title is cut with an ellipsis and cannot widen the page: the grid column of the header may shrink", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /header\.bar \.in \{[^}]*grid-template-columns: minmax\(0, 1fr\);/);
  assert.match(narrow, /header\.bar h1 \{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; \}/);
});
ok("the save state does not wrap, and the counts are tight enough to share a row with Send", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /#sync \{ white-space: nowrap; \}/);
  assert.match(narrow, /header\.bar \.counts \{ gap: 6px; font-size: 13px; \}/);
});
ok("the note after a Send is a normal line under the counts while it is set, and a clipped live region while it is empty", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /#sentnote:empty \{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset\(50%\);/, "clipped, not display: none, so the live region still speaks");
  assert.match(narrow, /#sentnote:not\(:empty\) \{ margin-top: 2px; \}/);
  assert.ok(!/hdet::after/.test(css), "no dot on the button: the note itself is visible");
  assert.match(page, /<div id="sentnote" class="small muted" aria-live="polite">/);
  assert.match(page, /if \(\$\("sentnote"\)\.textContent !== sentNote\) \{ \$\("sentnote"\)\.textContent = sentNote; hdrHold\(\); \}/);
  assert.match(page, /var SENT_NOTE_MS = 30000,/, "the note still clears after 30 seconds");
});
ok("on a narrow screen the save state shows only the time", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /#sync \.svw \{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset\(50%\);/, "clipped, so a screen reader still hears Saved");
  assert.match(page, /h\("span", \{ class: "svw", text: "Saved " \}\), lastSaved/);
});
ok("the details lines open below the counts row, so Send stays beside the counts", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  assert.match(narrow, /header\.bar\.det #lastbatch, header\.bar\.det #refreshed \{ display: block; flex: 1 1 100%; order: 1; \}/);
});
ok("a phone turned sideways puts the two rows side by side, and the details panel goes back to stacked rows", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"));
  const side = narrow.slice(narrow.indexOf("@media (min-width: 720px) and (max-height: 520px) {"));
  assert.ok(side.length < narrow.length, "the sideways clause exists inside the narrow query");
  assert.match(side, /header\.bar \.in \{ grid-template-columns: minmax\(0, 1fr\) auto; grid-template-areas: "r1 r2" "note note"; column-gap: 12px; row-gap: 0;/);
  assert.match(side, /header\.bar\.det \.in \{ grid-template-columns: minmax\(0, 1fr\); grid-template-areas: "r1" "r2" "note"; row-gap: 2px; \}/);
});
ok("the details button names what it controls", () => {
  assert.match(page, /<button id="hdet"[^>]*aria-expanded="false"[^>]*aria-controls="lastbatch refreshed"/);
  for (const id of ["lastbatch", "refreshed"]) assert.ok(page.includes('id="' + id + '"'), id + " exists");
});
ok("a tab tap goes through the named function pickTab, and the fold sets its minimum height after the scroll", () => {
  assert.match(page, /onclick: function \(\) \{ pickTab\(key\); \}/);
  assert.match(page, /function pickTab\(key\) \{/);
  const c = page.slice(page.indexOf("function closeFilters"), page.indexOf("// ---- guides."));
  assert.ok(c.indexOf("window.scrollTo(") > 0 && c.indexOf("m.style.minHeight =") > c.indexOf("window.scrollTo("), "minHeight is set after the scrollTo");
  assert.equal(c.split("m.style.minHeight =").length - 1, 1, "and only once");
});
ok("Escape in the fold closes it and puts the focus on the Filters button", () => {
  const k = page.match(/document\.addEventListener\("keydown", function \(e\) \{\s*if \(e\.key !== "Escape"[^\n]*\n\s*closeFilters\(true\);\s*\}\);/);
  assert.ok(k, "the Escape handler calls closeFilters(true)");
  assert.match(k[0], /\$\("tabfold"\)\.contains\(document\.activeElement\)/, "only when the focus is inside the fold");
});
ok("on a narrow screen the picture and note buttons are 22 px, the option rows 29 px, and the note box puts its two buttons on one line", () => {
  const narrow = css.slice(css.indexOf("@media (max-width: 700px)"), css.lastIndexOf("@media (pointer: coarse)"));
  const m = narrow.match(/\.picrow \.pickpic, \.notes #addnote \{([^}]*)\}/);
  assert.ok(m, "one rule for the two buttons, stronger than the base and the 44px rules");
  assert.match(m[1], /min-height: 22px;/);
  assert.match(narrow, /\.card \.opt \{ min-height: 29px;/);
  assert.match(narrow, /\.notes:has\(#npic:not\(\[hidden\]\)\) > #npic, [^{]*> #npic > \.picrow \{ display: contents; \}/, "the picture row dissolves into the box");
  const coarse = css.slice(css.lastIndexOf("@media (pointer: coarse)"));
  assert.match(coarse, /#refresh, #send, #addnote, \.slimrow \.open, \.opt \{ min-height: 44px; \}/, "a tablet keeps 44px");
});
