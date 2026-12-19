// Card links [[card-id]] in a summary or evidence. Run: node cardlink-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, load, ok } = require("./_page.js");
const P = load();
P.items.set("backup-job", { id: "backup-job", title: "Keep <b>14</b> days & more?" });
P.items.set("blank", { id: "blank", title: "  " });
const look = (id) => P.cardTitle(id);
const fmt = (s) => P.fmtText(s, look);

ok("a known id becomes a span (role button) with the title of that card, escaped", () => {
  assert.equal(fmt("See [[backup-job]] first."), '<p>See <span class="cardlink" role="button" tabindex="0" data-card="backup-job">Keep &lt;b&gt;14&lt;/b&gt; days &amp; more?</span> first.</p>');
});
ok("an unknown id, or a card with a blank title, is the plain id", () => {
  assert.equal(fmt("See [[nope]] and [[blank]]."), "<p>See nope and blank.</p>");
});
ok("a link works in a bullet, a numbered step, a heading and bold text", () => {
  const o = fmt("- [[backup-job]]\n1. **[[backup-job]]**\n### [[backup-job]]");
  assert.equal((o.match(/class="cardlink"/g) || []).length, 3);
});
ok("a marker in backticks or in a fence stays as typed", () => {
  const o = fmt("Run `[[backup-job]]` now\n```\n[[backup-job]]\n```");
  assert.ok(o.includes("<code>[[backup-job]]</code>") && o.includes("<pre>[[backup-job]]</pre>"), o);
  assert.ok(!o.includes("cardlink"));
});
ok("a bad id is not a link, and HTML in an id never reaches the page", () => {
  const o = fmt('[[a"><img src=x onerror=1>]] [[a b]] [[]] [[ok" onclick="x]]');
  assert.ok(!o.includes("<img") && !o.includes("cardlink") && !o.includes("onclick=\""), o);
  assert.ok(o.includes("[[a b]]") && o.includes("[[]]"));
});
ok("without a lookup the marker stays text (guide sections, any other caller)", () => {
  assert.equal(P.fmtText("See [[backup-job]]"), "<p>See [[backup-job]]</p>");
  assert.equal(P.fmtText("See [[backup-job]]", null), "<p>See [[backup-job]]</p>");
});
ok("linkedTitles lists the titles that a card shows, so a new title writes the text again", () => {
  const it = { summary: "[[backup-job]] and [[nope]]", evidence: "- [[backup-job]]" };
  assert.deepEqual(Array.from(P.linkedTitles(it)), ["Keep <b>14</b> days & more?", "", "Keep <b>14</b> days & more?"]);
  assert.deepEqual(Array.from(P.linkedTitles({})), []);
});
ok("the page wires the tap by delegation to goToCard, and the cards pass the lookup", () => {
  const page = fs.readFileSync(pageFile, "utf8");
  assert.ok(/closest\("\.cardlink"\)[\s\S]{0,120}goToCard\(b\.getAttribute\("data-card"\)\)/.test(page));
  assert.ok(page.includes("fmtText(it.summary, cardTitle)") && page.includes("fmtText(it.evidence, cardTitle)"));
  assert.ok(/keydown[\s\S]{0,400}e\.key !== " "[\s\S]{0,200}preventDefault\(\); goToCard/.test(page), "Enter and Space open the card");
  assert.ok(/\.rich \.cardlink \{ padding: 12px 2px; margin: -12px 0; \}/.test(page.slice(page.indexOf("@media (pointer: coarse)"))), "a phone keeps a tap area on the inline span");
});
