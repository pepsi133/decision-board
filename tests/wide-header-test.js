// The header of a wide screen: one row, low buttons for a mouse, and no rule that reaches a phone. The checks read the
// style sheet text; none renders a browser. Run: node wide-header-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, ok } = require("./_page.js");
const page = fs.readFileSync(pageFile, "utf8");
const css = page.slice(page.indexOf("<style"), page.indexOf("</style>")).replace(/\/\*[\s\S]*?\*\//g, "");

const WIDE = "@media (min-width: 700.02px) and (min-height: 520.02px), (min-width: 700.02px) and (pointer: fine), (min-width: 700.02px) and (pointer: none) {";
const FINE = "@media (min-width: 700.02px) and (hover: hover) and (pointer: fine) {";
// The text of one @media block, to its closing brace at the start of a line.
function block(head) {
  const i = css.indexOf(head);
  assert.ok(i >= 0, head);
  return css.slice(i + head.length, css.indexOf("\n}", i));
}
const wide = block(WIDE), fine = block(FINE);

ok("the wide queries leave out every screen of the narrow query", () => {
  assert.match(page, /var NARROW = "\(max-width: 700px\), \(max-height: 520px\) and \(pointer: coarse\)";/, "the query that WIDE negates");
  // Narrow is: at most 700 px wide, or low with a coarse pointer. Each wide part is wider, and tall or not coarse.
  for (const q of WIDE.slice(7, -2).split(", ")) {
    assert.ok(q.startsWith("(min-width: 700.02px) and "), q);
    assert.match(q, /\(min-height: 520\.02px\)$|\(pointer: (fine|none)\)$/, q);
  }
  assert.ok(FINE.includes("(min-width: 700.02px)") && FINE.includes("(pointer: fine)"));
});
ok("on a wide screen the two rows dissolve into one bar that may wrap, in a set order", () => {
  assert.match(wide, /header\.bar \.in \{[^}]*display: flex; flex-wrap: wrap;/);
  assert.match(wide, /header\.bar \.r1, header\.bar \.r2 \{ display: contents; \}/);
  const order = ["header\\.bar \\.counts", "#lastbatch", "#sync", "#refreshed", "#refresh", "#send", "#sentnote"];
  order.forEach((s, i) => assert.match(wide, new RegExp(s + " \\{[^}]*order: " + (i + 1) + ";"), s));
});
ok("the Last sent line shrinks with an ellipsis and keeps its full text in the title", () => {
  assert.match(wide, /#lastbatch \{[^}]*min-width: 0;[^}]*text-overflow: ellipsis;/);
  assert.match(page, /\$\("lastbatch"\)\.title = \$\("lastbatch"\)\.textContent;/);
});
ok("the empty sent note takes no row and stays a live region", () => {
  assert.match(wide, /#sentnote:empty \{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset\(50%\);/);
  assert.match(page, /<div id="sentnote" class="small muted" aria-live="polite">/);
});
ok("the low buttons are for a mouse only, and a coarse pointer keeps 44 px", () => {
  assert.match(fine, /header\.bar #refresh, header\.bar #send, header\.bar #needbox \{ min-height: 22px; padding-block: 1px; font-size: 13px; line-height: 1\.2; \}/);
  assert.ok(!/min-height/.test(wide), "the layout rules set no height, so the 44 px rules stay in force");
  const coarse = css.slice(css.lastIndexOf("@media (pointer: coarse)"));
  assert.match(coarse, /#refresh, #send, #addnote, \.slimrow \.open, \.opt \{ min-height: 44px; \}/);
});
ok("the offset of the side list is set after the header texts, and on a resize", () => {
  const r = page.indexOf("renderNotes();\n    setHdrVar();");
  assert.ok(r > page.indexOf('$("sentnote").textContent = sentNote'), "after the sent note is written");
  assert.match(page, /addEventListener\("resize", function \(\) \{ setHdrVar\(\);/);
});
ok("the header of a wide screen stays in place: no wide rule hides it", () => {
  assert.ok(!/transform|visibility|\.hide/.test(wide + fine));
});
