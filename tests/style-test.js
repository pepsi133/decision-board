// Stylesheet and markup facts that no browser test checks here. Run: node style-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, ok } = require("./_page.js");
const page = fs.readFileSync(pageFile, "utf8");
const css = page.slice(page.indexOf("<style"), page.indexOf("</style>")).replace(/\/\*[\s\S]*?\*\//g, "");
// The rules of the stylesheet in source order: {sel, body, at}.
const rules = [];
css.replace(/([^{}]+)\{([^{}]*)\}/g, (m, sel, body, at) => { rules.push({ sel: sel.trim(), body, at }); return m; });

ok("the Your move tag keeps its fill: no later rule sets a background on a selector that matches .tag.move.you", () => {
  const i = rules.findIndex((r) => r.sel === ".tag.move.you");
  assert.ok(i >= 0, "the rule of the Your move tag exists");
  assert.match(rules[i].body, /background:\s*var\(--accent\)/);
  assert.match(rules[i].body, /color:\s*var\(--accent-fg\)/);
  // A selector can override it when it names .tag with the classes move and you (or only some of them) and gets the same or a
  // higher specificity than .tag.move.you (3 classes) by coming later. The check is on the text of the selectors: simple and honest.
  const hits = [];
  rules.slice(i + 1).forEach((r) => {
    if (!/background/.test(r.body)) return;
    r.sel.split(",").map((s) => s.trim()).forEach((s) => {
      if (/\.tag\.move\.(agent|other|info)\b/.test(s)) return;      // the outlined tags are another class: they never match a "you" tag
      const classes = (s.match(/\.[\w-]+/g) || []);
      const mentionsTag = classes.includes(".tag") || classes.includes(".move") || classes.includes(".you");
      const lastCompound = s.split(/[\s>+~]+/).pop();
      if (mentionsTag && classes.length >= 3 || /^\.tag\b/.test(lastCompound) && classes.length <= 3 && !classes.some((c) => ["agent", ".agent", ".other", ".info"].includes(c))) hits.push(s);
    });
  });
  assert.deepEqual(hits, [], "a later rule overrides the fill of the Your move tag: " + hits.join(" | "));
  // The outlined variants must not be able to match a Your move tag.
  const outlined = rules.find((r) => /\.tag\.move\.agent/.test(r.sel));
  assert.ok(outlined && !/\.you/.test(outlined.sel), "the outlined rule does not name .you");
});

ok("the Send button wraps the agent name in a bdi that is cut with an ellipsis", () => {
  assert.match(page, /h\("bdi", \{ class: "agentname", text: cfg\.agent \}\)/, "the label builds the name inside a bdi");
  const r = rules.find((x) => x.sel === "#send .agentname");
  assert.ok(r, "a rule for the name in the button");
  ["max-width:", "overflow: hidden", "text-overflow: ellipsis", "white-space: nowrap", "display: inline-block"].forEach((p) => assert.ok(r.body.includes(p), p));
});
