// The DOM code of the page, against a small DOM stub: the tags, links and first ask of a card,
// the reference sanitizer, and the list of places that write HTML. Run: node render-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, cut, load, ok } = require("./_page.js");

// ---- a DOM stub: elements, text, attributes, and a record of every HTML write
const htmlWrites = [];
class Text { constructor(t) { this.nodeType = 3; this.data = t; this.parentNode = null; } get textContent() { return this.data; } remove() { El.prototype.remove.call(this); } }
const holds = (a, b) => { for (; b; b = b.parentNode) if (b === a) return true; return false; };
class El {
  constructor(tag) { this.localName = tag; this.nodeType = 1; this.childNodes = []; this.attrs = new Map(); this.parentNode = null; }
  get attributes() { return Array.from(this.attrs, ([name, value]) => ({ name, value })); }
  setAttribute(n, v) { this.attrs.set(n.toLowerCase(), String(v)); }
  getAttribute(n) { return this.attrs.has(n) ? this.attrs.get(n) : null; }
  hasAttribute(n) { return this.attrs.has(n); }
  removeAttribute(n) { this.attrs.delete(n.toLowerCase()); }
  set className(v) { this.setAttribute("class", v); }
  get firstChild() { return this.childNodes[0] || null; }
  setCustomValidity(m) { this.validationMessage = String(m); }
  get nextSibling() { const p = this.parentNode; return p ? p.childNodes[p.childNodes.indexOf(this) + 1] || null : null; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.childNodes.push(c); return c; }
  append(...k) { k.forEach((c) => this.appendChild(typeof c === "string" ? new Text(c) : c)); }
  insertBefore(c, ref) { if (c.parentNode) c.remove(); c.parentNode = this; const i = ref ? this.childNodes.indexOf(ref) : -1; if (i < 0) this.childNodes.push(c); else this.childNodes.splice(i, 0, c); return c; }
  remove() { const p = this.parentNode; if (p) { if (holds(this, document.activeElement)) document.activeElement = document.body; p.childNodes.splice(p.childNodes.indexOf(this), 1); this.parentNode = null; } }
  get textContent() { return this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(v) { this.childNodes.forEach((c) => (c.parentNode = null)); this.childNodes = []; if (v !== "") this.appendChild(new Text(String(v))); }
  set innerHTML(v) { htmlWrites.push(v); }
  addEventListener(type, fn) { (this.listeners = this.listeners || {})[type] = fn; }
  focus() { document.activeElement = this; }
  get classList() { const el = this, has = () => (el.getAttribute("class") || "").split(" ").filter(Boolean);
    return { contains: (c) => has().includes(c), toggle: (c, on) => { const l = has().filter((x) => x !== c); if (on === undefined ? !has().includes(c) : on) l.push(c); el.setAttribute("class", l.join(" ")); } }; }
  // "tag.class" selectors only, enough for the page's closest("details.grp").
  closest(sel) { const [tag, cls] = sel.split("."); for (let e = this; e && e.nodeType === 1; e = e.parentNode) if (e.localName === tag && (!cls || e.classList.contains(cls))) return e; return null; }
  get isConnected() { return holds(document.body, this); }
  // The data-* attributes, read only.
  get dataset() { const o = {}; for (const [k, v] of this.attrs) if (k.startsWith("data-")) o[k.slice(5)] = v; return o; }
  querySelector(tag) { return this.querySelectorAll(tag)[0] || null; }
  querySelectorAll(tag) { const out = [], walk = (n) => n.children.forEach((c) => { if (c.localName === tag) out.push(c); walk(c); }); walk(this); return out; }
}
// A tiny HTML parser for the sanitizer cases: tags, quoted attributes, text. Enough for the inputs below, nothing more.
const VOID = new Set(["br", "hr", "img", "input", "meta", "link", "col"]);
function parse(html) {
  const body = new El("body"), stack = [body], re = /<!([^>]*)>|<(\/?)([a-zA-Z][\w:-]*)([^>]*)>|([^<]+)/g;
  let m;
  while ((m = re.exec(html))) {
    const top = stack[stack.length - 1];
    if (m[1] !== undefined) continue;
    if (m[5] !== undefined) { top.appendChild(new Text(m[5])); continue; }
    const tag = m[3].toLowerCase();
    if (tag === "html" || tag === "body") continue;
    if (m[2]) { const i = stack.map((e) => e.localName).lastIndexOf(tag); if (i > 0) stack.length = i; continue; }
    const e = new El(tag), ar = /([^\s=/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g;
    let a;
    while ((a = ar.exec(m[4]))) e.setAttribute(a[1], a[2] ?? a[3] ?? a[4] ?? "");
    top.appendChild(e);
    if (!VOID.has(tag) && !/\/\s*$/.test(m[4])) stack.push(e);
  }
  return { body, createElement: (t) => new El(t) };
}
const document = { createElement: (t) => new El(t), createDocumentFragment: () => new El("#fragment"), adoptNode: (n) => n,
  body: new El("body"), activeElement: null, contains(n) { return holds(this.body, n); },
  createTextNode: (t) => new Text(t), querySelector: () => null, documentElement: { style: { setProperty() {} } }, addEventListener() {} };
document.activeElement = document.body;
const DOMParser = class { parseFromString(s) { return parse(s); } };
const ids = {};
const copied = [];
const P = load({ document, DOMParser,
  navigator: { clipboard: { writeText: (s) => { copied.push(s); return Promise.resolve(); } } },
  setTimeout: () => 0, window: {}, cards: new Map(), launchOn: true,
  buildCard: (it) => { const ta = new El("textarea"), el = new El("article"); el.appendChild(ta); return { el, ta }; },
  updateCard: () => {}, brokenCard: () => new El("article"), $: (id) => ids[id] },
  cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") + cut("  function renderMeta", "  function updateCard") + cut("  // Give focus back to el when a DOM move took it away", "  var blockedKey = null;"));

const find = (n, tag) => n.querySelectorAll(tag);
const card = () => ({ chips: new El("div"), links: new El("div"), launch: new El("div"), asked: new El("div") });

ok("a card renders only the valid links, with the parsed href, the label as text and the host after it", () => {
  P.applyConfig({ tz: "UTC", link_hosts: ["example.com"], tags: [{ id: "cost", label: "Costs <b>money</b>" }] });
  const c = card(), label = "<img src=x onerror=alert(1)>";
  P.renderMeta(c, P.coerce("item", { id: "a", tags: ["cost", "nope"], first_asked: { date: "2026-03-01", who: "infra-agent" },
    links: [{ label: "first", url: "http://example.com/" }, { label, url: "https://Wiki.Example.com/a b" }, { label: "", url: "https://example.com/z" },
      { label: "u", url: "https://u:p@example.com/" }, { label: "js", url: "javascript:alert(1)" }] }), Date.UTC(2026, 2, 3));
  const as = find(c.links, "a");
  assert.deepEqual(as.map((a) => [a.getAttribute("href"), a.textContent, a.getAttribute("target"), a.getAttribute("rel")]),
    [["https://wiki.example.com/a%20b", label, "_blank", "noopener noreferrer"], ["https://example.com/z", "example.com", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(find(c.links, "span").filter((s) => s.getAttribute("class") === "small muted").map((s) => s.textContent), [" wiki.example.com"],
    "the host follows a label that differs from it, and only then");
  assert.equal(c.asked.textContent, "First asked 03-01 (infra-agent), 2 days");
  assert.deepEqual(find(c.chips, "span").map((s) => s.textContent), ["Costs <b>money</b>"]);
  assert.deepEqual(htmlWrites, [], "no HTML is written");
  P.applyConfig({ tz: "UTC" });
});
ok("a card renders its valid launch keys as board-launcher links in a new tab, with the key as the link text", () => {
  P.applyConfig({ tz: "UTC" });
  P.launchSeen.clear();                                           // a new visit: the page showed no card yet
  const c = card(), label = "<img src=x onerror=alert(1)>";
  const it = P.coerce("item", { id: "a", launch: [{ action: "tmux", name: "demo", label }, { action: "term", name: "sample-project" },
    { action: "run", name: "demo" }, { action: "ssh", name: "Host" }, { action: "ssh", name: "a/b" }, { action: "ide", name: "x", label: "  " },
    { action: "agent", name: "p", label: "term/home" }] });
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  const as = find(c.launch, "a");
  assert.deepEqual(as.map((a) => [a.getAttribute("href"), a.textContent, a.getAttribute("target"), a.getAttribute("rel")]),
    [["board-launcher://tmux/demo", "tmux/demo", "_blank", "noopener noreferrer"], ["board-launcher://term/sample-project", "term/sample-project", "_blank", "noopener noreferrer"],
      ["board-launcher://ide/x", "ide/x", "_blank", "noopener noreferrer"], ["board-launcher://agent/p", "agent/p", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(find(c.launch, "span").filter((s) => s.getAttribute("class") === "small muted").map((s) => s.textContent), [" " + label],
    "the link text is the key, a label follows as plain text; a label that reads like another key is not shown");
  assert.equal(c.launch.hidden, false);
  assert.deepEqual(htmlWrites, [], "no HTML is written");
  P.launchOn = false;
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  assert.deepEqual([find(c.launch, "a").length, c.launch.hidden], [0, true], "a device with the switch off shows no key");
  P.launchOn = true;
  P.renderMeta(c, it, Date.UTC(2026, 2, 3));
  assert.equal(find(c.launch, "a").length, 4);
  P.renderMeta(c, P.coerce("item", { id: "a" }), Date.UTC(2026, 2, 3));
  assert.deepEqual([c.launch.childNodes.length, c.launch.hidden], [0, true], "a card without launch keys shows none");
});
ok("a launch key that is new on an open card shows the tag changed and is no link for 2 s; the first render shows no tag", () => {
  P.applyConfig({ tz: "UTC" });
  P.launchSeen.clear();                                           // a new visit: the page showed no card yet
  const T = Date.UTC(2026, 2, 3, 12, 0, 0), timers = [], wasTimeout = P.setTimeout, writes = htmlWrites.length;
  let scheduled = 0;
  P.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
  P.schedule = () => { scheduled++; };
  const item = (launch) => P.coerce("item", { id: "a", launch });
  // One row per key: [text of the link, href, target, aria-disabled, the tag text, the label after the key].
  const rows = (c) => c.launch.children.map((sp) => { const a = find(sp, "a")[0], cls = (k) => find(sp, "span").filter((x) => x.getAttribute("class") === k).map((x) => x.textContent).join("|");
    return [a.textContent, a.getAttribute("href"), a.getAttribute("target"), a.getAttribute("aria-disabled"), cls("tag soon"), cls("small muted")]; });
  const live = (text, key, lab) => [lab ? key : text, "board-launcher://" + key, "_blank", null, "", lab ? " " + text : ""];
  const marked = (text, key, lab) => [lab ? key : text, "board-launcher://" + key, "_blank", null, "changed", lab ? " " + text : ""];
  const inert = (text, key, lab) => [lab ? key : text, null, null, "true", "changed", lab ? " " + text : ""];
  const c = card();
  const first = [{ action: "tmux", name: "demo", label: "Open the session" }, { action: "term", name: "home" }];
  P.renderMeta(c, item(first), T);
  assert.deepEqual(rows(c), [live("Open the session", "tmux/demo", true), live("term/home", "term/home")], "the first render: no tag");
  P.renderMeta(c, item(first), T + 60000);
  P.renderMeta(c, item([{ action: "tmux", name: "demo", label: "Attach" }, { action: "term", name: "home", label: "Home" }]), T + 61000);
  assert.deepEqual([rows(c), timers.length], [[live("Attach", "tmux/demo", true), live("Home", "term/home", true)], 0], "another label on the same key is no new key");
  // The same label on another name, and one more key.
  const second = [{ action: "tmux", name: "other", label: "Attach" }, { action: "term", name: "home", label: "Home" }, { action: "ide", name: "x" }];
  const T2 = T + 120000;
  P.renderMeta(c, item(second), T2);
  assert.deepEqual(rows(c), [inert("Attach", "tmux/other", true), live("Home", "term/home", true), inert("ide/x", "ide/x")], "a new key is no link at first");
  assert.equal(find(c.launch, "a").filter((a) => a.hasAttribute("href")).length, 1, "no href: no click, no Enter, no middle click and no menu entry opens it");
  // Without an href an <a> has no role: the page names it a link that is off, for the time of the wait only.
  const roles = (x) => find(x.launch, "a").map((a) => [a.getAttribute("role"), a.getAttribute("aria-disabled"), a.hasAttribute("href")]);
  assert.deepEqual(roles(c), [["link", "true", false], [null, null, true], ["link", "true", false]]);
  assert.deepEqual(timers.map((t) => t.ms >= 2000 && t.ms <= 2100), [true], "one timer to render again after the 2 s");
  P.renderMeta(c, item(second), T2 + 1999);
  assert.deepEqual([rows(c)[0], timers.length], [inert("Attach", "tmux/other", true), 1], "still no link at 1.999 s, and no second timer");
  timers[0].f();
  assert.equal(scheduled, 1, "the timer only asks for a render");
  P.renderMeta(c, item(second), T2 + 2000);
  assert.deepEqual(rows(c), [marked("Attach", "tmux/other", true), live("Home", "term/home", true), marked("ide/x", "ide/x")], "after 2 s the key is a link again and keeps its tag");
  assert.deepEqual(find(c.launch, "a").map((a) => a.getAttribute("rel")), ["noopener noreferrer", "noopener noreferrer", "noopener noreferrer"]);
  assert.deepEqual(roles(c), [[null, null, true], [null, null, true], [null, null, true]], "a link again: no role and no aria-disabled left");
  // A timer that fires early: the render arms a new one.
  P.renderMeta(c, item(second.concat([{ action: "ssh", name: "lab-vm-01" }])), T2 + 10000);
  assert.equal(timers.length, 2);
  timers[1].f();
  P.renderMeta(c, item(second.concat([{ action: "ssh", name: "lab-vm-01" }])), T2 + 11000);
  assert.deepEqual([rows(c)[3], timers.length], [inert("ssh/lab-vm-01", "ssh/lab-vm-01"), 3]);
  // A key that left and came back is new again. A key that stayed keeps its state.
  P.renderMeta(c, item([{ action: "term", name: "home", label: "Home" }]), T2 + 20000);
  assert.deepEqual(rows(c), [live("Home", "term/home", true)]);
  P.renderMeta(c, item(first), T2 + 30000);
  assert.deepEqual(rows(c), [inert("Open the session", "tmux/demo", true), live("term/home", "term/home")]);
  // The switch of the device is no change of the card: keys that come into view by the switch have no tag.
  P.launchSeen.clear();
  const d = card();
  P.launchOn = false;
  P.renderMeta(d, item(first), T);
  assert.deepEqual([d.launch.hidden, rows(d)], [true, []]);
  P.launchOn = true;
  P.renderMeta(d, item(first), T + 500);
  assert.deepEqual(rows(d), [live("Open the session", "tmux/demo", true), live("term/home", "term/home")]);
  // A key that changed while the switch was off is new when it shows.
  P.launchOn = false;
  P.renderMeta(d, item(second), T + 1000);
  P.launchOn = true;
  P.renderMeta(d, item(second), T + 1500);
  assert.deepEqual(rows(d)[0], inert("Attach", "tmux/other", true), "0.5 s after the change");
  P.renderMeta(d, item(second), T + 3000);
  assert.deepEqual(rows(d)[0], marked("Attach", "tmux/other", true));
  assert.equal(htmlWrites.length, writes, "no HTML is written");
  P.setTimeout = wasTimeout; delete P.schedule;
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes("var LAUNCH_WAIT_MS = 2000;"));
});
ok("a launch key that changes while its card is away from the board is new when the card comes back", () => {
  P.applyConfig({ tz: "UTC" });
  const T = Date.UTC(2026, 2, 3, 12, 0, 0), timers = [], wasTimeout = P.setTimeout;
  P.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
  P.schedule = () => {};
  const item = (id, launch) => P.coerce("item", { id, launch });
  const rows = (c) => c.launch.children.map((sp) => { const a = find(sp, "a")[0]; return [a.textContent, a.getAttribute("href"), find(sp, "span").filter((x) => x.getAttribute("class") === "tag soon").map((x) => x.textContent).join("|")]; });
  const one = [{ action: "tmux", name: "demo", label: "Open the session" }], other = [{ action: "tmux", name: "other", label: "Open the session" }];
  // The card leaves the card list, and the render drops its element. It comes back with another key: a new element.
  P.renderMeta(card(), item("gone", one), T);
  const back = card();
  P.renderMeta(back, item("gone", other), T + 5000);
  assert.deepEqual(rows(back), [["tmux/other", null, "changed"]], "the key under the same label is new: the tag, and no link");
  assert.equal(timers.length, 1, "one timer to render again");
  P.renderMeta(back, item("gone", other), T + 6999);
  assert.deepEqual(rows(back), [["tmux/other", null, "changed"]], "still no link at 1.999 s");
  P.renderMeta(back, item("gone", other), T + 7000);
  assert.deepEqual(rows(back), [["tmux/other", "board-launcher://tmux/other", "changed"]], "a link again after the wait");
  // The wait does not start again when the card leaves and comes back once more within it.
  P.renderMeta(card(), item("gone2", one), T);
  P.renderMeta(card(), item("gone2", other), T + 5000);
  const again = card();
  P.renderMeta(again, item("gone2", other), T + 6000);
  assert.deepEqual(rows(again), [["tmux/other", null, "changed"]], "the same wait goes on in the new element");
  P.renderMeta(again, item("gone2", other), T + 7000);
  assert.equal(rows(again)[0][1], "board-launcher://tmux/other");
  // A card that the page never showed has no tag, also under an id that is a name on Object.prototype.
  for (const id of ["never", "constructor", "__proto__"]) assert.deepEqual(rows((() => { const c = card(); P.renderMeta(c, item(id, one), T); return c; })()), [["tmux/demo", "board-launcher://tmux/demo", ""]], id);
  P.setTimeout = wasTimeout; delete P.schedule;
});
ok("the page writes a launch link only from the scheme of the schema, and wires the device switch", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.equal(src.split("board-launcher").length - 1, 1, "the scheme is written once, in the schema");
  assert.ok(src.includes('<label id="launchsw" class="small muted" hidden><input type="checkbox" id="launchdev">'));
  assert.ok(src.includes('$("launchdev").addEventListener("change"'));
  assert.ok(src.includes('lv === "1" || (lv !== "0" && window.matchMedia("(hover: hover) and (pointer: fine)").matches)'), "no stored choice: on with a mouse, off on a phone");
});
ok("without valid links, tags or a first ask the boxes are empty and hidden", () => {
  P.applyConfig({ tz: "UTC", link_hosts: ["example.com"] });
  const c = card();
  P.renderMeta(c, P.coerce("item", { id: "b", links: [{ label: "x", url: "https://other.invalid/" }], tags: ["cost"], first_asked: { date: "2026-02-30" } }), Date.UTC(2026, 2, 3));
  assert.deepEqual([c.links.childNodes.length, c.links.hidden, c.chips.hidden, c.asked.textContent, c.asked.hidden], [0, true, true, "", true]);
  P.applyConfig({ tz: "UTC" });
});
ok("sanitizeRef: no script, no on* attribute, no javascript: href, no url() of an unlisted host", () => {
  P.applyConfig({ tz: "UTC", domains: ["docs.example.com"], link_hosts: ["docs.example.com"] });
  const out = P.sanitizeRef('<p onclick="alert(1)" class="k">hi<script>alert(1)</script></p><a href="javascript:alert(1)">x</a><a href="https://docs.example.com/a">y</a>' +
    '<svg><rect fill="url(https://evil.invalid/a)" stroke="url(#g)"/><rect fill="url(https://docs.example.com/p.svg)"/></svg>' +
    '<span style="color: red; background-color: url(https://evil.invalid/x)" onmouseover="x()">s</span>');
  const p = find(out, "p")[0], a = find(out, "a"), r = find(out, "rect"), s = find(out, "span")[0];
  assert.deepEqual([p.attributes.map((x) => x.name), p.textContent, find(out, "script").length], [["class"], "hi", 0]);
  assert.deepEqual(a.map((x) => [x.getAttribute("href"), x.getAttribute("target"), x.getAttribute("rel")]),
    [[null, "_blank", "noopener noreferrer"], ["https://docs.example.com/a", "_blank", "noopener noreferrer"]]);
  assert.deepEqual(r.map((x) => [x.getAttribute("fill"), x.getAttribute("stroke")]), [[null, "url(#ref-g)"], ["url(https://docs.example.com/p.svg)", null]]);
  assert.deepEqual([s.getAttribute("style"), s.getAttribute("onmouseover")], ["color: red", null]);
  P.applyConfig({ tz: "UTC" });
});
ok("sanitizeRef: a link of <a> is kept on a link_hosts host or as a # target; any other link loses its href and keeps its text", () => {
  P.applyConfig({ tz: "UTC", link_hosts: ["docs.example.com"] });
  const out = P.sanitizeRef('<a href="https://docs.example.com/a?x=1">ok</a><a href="https://sub.docs.example.com:8443/b">sub</a><a href="https://evil.invalid/">other</a>' +
    '<a href="http://docs.example.com/">plain</a><a href="/rel">rel</a><a href="rel.html">rel2</a><a href="//docs.example.com/x">proto</a><a href="#sec">frag</a>' +
    '<a href="https://u:p@docs.example.com/">cred</a><a href="java\tscript:alert(1)">js</a><a>none</a>');
  const a = find(out, "a");
  assert.deepEqual(a.map((x) => [x.textContent, x.getAttribute("href")]), [["ok", "https://docs.example.com/a?x=1"], ["sub", "https://sub.docs.example.com:8443/b"], ["other", null],
    ["plain", null], ["rel", null], ["rel2", null], ["proto", null], ["frag", "#ref-sec"], ["cred", null], ["js", null], ["none", null]]);
  P.applyConfig({ tz: "UTC" });
  const none = find(P.sanitizeRef('<a href="https://docs.example.com/a">x</a>'), "a")[0];
  assert.equal(none.getAttribute("href"), null, "no link_hosts: no outside link, even when domains lists the host");
  assert.equal(P.guideLinkProblem("#x"), "");
  assert.match(P.guideLinkProblem("https://docs.example.com\\evil"), /backslash/);
  P.applyConfig({ tz: "UTC", link_hosts: ["docs.example.com"] });
  const norm = find(P.sanitizeRef('<a href=" ht\ttps://DOCS.example.com/z ">n</a>'), "a")[0];
  assert.equal(norm.getAttribute("href"), "https://docs.example.com/z", "an accepted link is rewritten to its parsed href");
  P.applyConfig({ tz: "UTC" });
  assert.match(P.guideLinkProblem("/rel"), /not a URL/);
});
ok("HTML reaches the page only at the known places, each through fmtText", () => {
  const src = fs.readFileSync(pageFile, "utf8"), js = src.slice(src.indexOf("<script>"));
  const re = /[\w.$[\]"]+(\.(innerHTML|outerHTML)|\[\s*["'](innerHTML|outerHTML)["']\s*\])\s*=[^;]*|insertAdjacentHTML|document\.write|createContextualFragment|Reflect\.set|setHTML|srcdoc|outerHTML/g, sites = js.match(re);
  assert.deepEqual(sites, ["c.summary.innerHTML = fmtText(it.summary, cardTitle)", "c.evBody.innerHTML = fmtText(it.evidence, cardTitle)", "body.innerHTML = fmtText(s.body)"]);
  // The check sees every other way to write HTML.
  const probe = 'e["innerHTML"] = x; e[\'outerHTML\'] = x; Reflect.set(e, "innerHTML", x); e.setHTML(x); f.srcdoc = x; e.outerHTML = x; e.insertAdjacentHTML("beforeend", x); document.write(x); r.createContextualFragment(x);';
  assert.equal(probe.match(re).length, 9, "a positive control for the pattern");
});
ok("the footer always names the zone", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.match(src, /<footer id="foot" class="page-foot"><span id="zone" class="small muted"><\/span>/, "#zone is the first child of #foot");
  assert.ok(!/<span id="zone"[^>]*hidden/.test(src), "#zone is not hidden");
  assert.ok(/<section id="archived" class="notes" hidden aria-label="Archived guides"><\/section>\s*<footer id="foot"/.test(src), "the footer follows the last notes section");
  const render = src.slice(src.indexOf("  function render() {"), src.indexOf("  // The cards of a list in order."));
  assert.ok(render.includes('$("zone").textContent = zoneNote(cfg.tz);'));
  P.applyConfig({ tz: "Europe/Warsaw" });
  assert.equal(P.zoneNote(P.cfg.tz), "Times in Europe/Warsaw");
  P.applyConfig({ tz: "UTC" });
});
ok("the footer names where the settings live", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<footer id="foot" class="page-foot"><span id="zone" class="small muted"></span><span id="settings" class="small muted" hidden></span><label id="launchsw" class="small muted" hidden><input type="checkbox" id="launchdev"> Show launch keys on this device</label></footer>'));
  assert.ok(src.includes('$("settings").textContent = cfg.settings; $("settings").hidden = !cfg.settings;'));
  const Q = load();
  Q.applyConfig({ tz: "UTC", settings: "Settings: .board/config.json" });
  assert.equal(Q.cfg.settings, "Settings: .board/config.json");
  Q.applyConfig({ tz: "UTC", settings: 5 });
  assert.equal(Q.cfg.settings, "");
  Q.applyConfig({ tz: "UTC" });
  assert.equal(Q.cfg.settings, "");
});
ok("CSS: one [hidden] rule hides every element, whatever its display", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.equal(src.split("[hidden] { display: none !important; }").length - 1, 1);
  assert.ok(!/\.donebox\[hidden\]|\.guide\[hidden\]|\.links\[hidden\]/.test(src));
});
ok("CSS: the children of the agent strip may shrink, so a long summary ends in an ellipsis inside the box", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes(".agentnow summary { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }\n.agentnow > * { min-width: 0; }"));
});
ok("CSS: the Assign select never grows past its row, so a long person label is cut instead of widening the page", () => {
  const src = fs.readFileSync(pageFile, "utf8"), rule = /^\.ctl select \{([^}]*)\}/m.exec(src);
  assert.ok(rule, "the .ctl select rule");
  assert.match(rule[1], /(^|;)\s*max-width: 100%;/);
  assert.match(rule[1], /(^|;)\s*min-width: 0;/);
  assert.match(rule[1], /(^|;)\s*text-overflow: ellipsis;/);
  const row = /^\.ctl \{([^}]*)\}/m.exec(src);
  assert.ok(row, "the .ctl rule");
  assert.match(row[1], /(^|;)\s*min-width: 0;/, "the row may shrink in the card grid, so the select's max-width has a bound");
});
ok("CSS: a refused snooze date shows: the invalid date field has the red border of the now token", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes(".snz input:invalid { border-color: var(--now); }"));
  assert.ok(src.includes(".tag.now { background: var(--now-bg); color: var(--now); }"), "--now is the red of the now priority tag");
});
ok("CSS: the slim row of a snoozed card may shrink, so its title ends in an ellipsis instead of widening the page", () => {
  const src = fs.readFileSync(pageFile, "utf8"), rule = /^\.card\.slim > \.slimrow \{([^}]*)\}/m.exec(src);
  assert.ok(rule, "the .card.slim > .slimrow rule");
  assert.match(rule[1], /(^|;)\s*min-width: 0;/);
});
ok("CSS: a long launch key wraps inside its card and is never cut: no nowrap, no clip and no ellipsis on the key", () => {
  const src = fs.readFileSync(pageFile, "utf8"), css = src.slice(src.indexOf("<style>"), src.indexOf("</style>"));
  const rules = css.split("\n").filter((l) => /\.key\b/.test(l.split("{")[0]));
  assert.ok(rules.length >= 1, "a rule for the key");
  const key = /^\.launch \.key \{([^}]*)\}/m.exec(css);
  assert.ok(key, "the .launch .key rule");
  assert.match(key[1], /(^|;)\s*overflow-wrap: anywhere;/);
  for (const r of rules) assert.ok(!/nowrap|text-overflow|overflow(-x)?:\s*(hidden|clip)|line-clamp/.test(r), r);
  const link = /^\.launch \.link \{([^}]*)\}/m.exec(css);
  assert.ok(link && /min-width: 0;/.test(link[1]) && /max-width: 100%;/.test(link[1]), "the row of a key may shrink to the card");
  assert.ok(/^\.links \{[^}]*flex-wrap: wrap;[^}]*min-width: 0;/m.test(css), "the keys wrap to the next line");
});
ok("CSS: on a coarse pointer the small controls have a 44 by 44 touch area, and the rule comes after every base rule that sets their size", () => {
  const src = fs.readFileSync(pageFile, "utf8"), css = src.slice(src.indexOf("<style>"), src.indexOf("</style>"));
  const at = css.indexOf("@media (pointer: coarse) {");
  assert.ok(at > 0 && css.indexOf("@media (pointer: coarse)", at + 1) < 0, "one coarse-pointer block");
  const block = css.slice(at, css.indexOf("\n}\n", at));
  const rules = Array.from(block.matchAll(/^  ([^{}\n]+) \{([^}]*)\}$/gm), (r) => [r[1].split(",").map((x) => x.trim()), r[2]]);
  const sel = (decl) => rules.filter((r) => decl.test(r[1])).flatMap((r) => r[0]);
  const high = sel(/(^|;)\s*min-height: 44px;/), wide = sel(/(^|;)\s*min-width: 44px;/);
  for (const s of ["#refresh", "#send", "#addnote", ".slimrow .open", ".opt", "#needbox", "button.link", ".rich .pre .copy", ".draft .dcopy", ".tab", ".chip[aria-pressed]", ".ctl select", ".ctl button", ".snz button", ".snz input", "details > summary"]) assert.ok(high.includes(s), "44px high: " + s);
  for (const s of ["button.link", ".rich .pre .copy", ".draft .dcopy", ".chip[aria-pressed]"]) assert.ok(wide.includes(s), "44px wide: " + s);
  assert.ok(!/min-(height|width): (\d|[1-3]\d|4[0-3])px/.test(block), "the block sets nothing under 44px");
  assert.ok(!/(^|\n)\s*(padding|margin)/.test(block.replace(/align-content/g, "")), "no padding or margin: the layout stays as it is");
  for (const base of ["button {", ".opt {", ".slimrow .open {", "button.link {", ".tab {", ".chip[aria-pressed] {", ".draft .dcopy {", ".rich .pre .copy {", ".ctl select, .ctl button", ".bfold > summary {", ".grp > summary {"]) assert.ok(at > css.lastIndexOf("\n" + base), "after the base rule " + base);
  assert.ok(src.includes('<button id="needbox" class="need" type="button"'), "the id is on the button");
});
ok("CSS: the Your move tag has its own class, filled in both themes; a long unbroken label wraps inside the card", () => {
  const src = fs.readFileSync(pageFile, "utf8"), css = src.slice(src.indexOf("<style>"), src.indexOf("</style>"));
  const fill = /^\.tag\.move\.you \{([^}]*)\}/m.exec(css);
  assert.ok(fill && /background: var\(--accent\);/.test(fill[1]) && /color: var\(--accent-fg\);/.test(fill[1]), "the class move you has a fill");
  const dark = css.slice(css.indexOf("prefers-color-scheme: dark"), css.indexOf('[data-theme="dark"]'));
  const dark2 = css.slice(css.indexOf(':root[data-theme="dark"]'));
  for (const [name, scope] of [["light", css.slice(css.indexOf(":root {"), css.indexOf("@media (prefers-color-scheme: dark)"))], ["dark by system", dark], ["dark by setting", dark2.slice(0, dark2.indexOf("}"))]])
    assert.ok(/--accent: #[0-9a-f]{6};/.test(scope) && /--accent-fg: #[0-9a-f]{6};/.test(scope), "the fill colours exist in the " + name + " theme");
  assert.ok(src.includes('c.move.className = "tag move " + (mv.who || "none")') && src.includes('mv.who === "you" ? "Your move"'), "the tag gets the class of whose move it is");
  const mv = /^\.tag\.move \{([^}]*)\}/m.exec(css);
  assert.ok(mv && /overflow-wrap: anywhere;/.test(mv[1]) && /max-width: 100%;/.test(mv[1]), "the move tag wraps an unbroken label");
  const send = /^#send \{([^}]*)\}/m.exec(css);
  assert.ok(send && /overflow-wrap: anywhere;/.test(send[1]) && /max-width: 100%;/.test(send[1]), "the Send button wraps an unbroken agent name");
});
ok("draft: the box shows the field as text, and Copy passes the stored field to the clipboard byte for byte", () => {
  const s = "Hi Sam,\r\n\n  indented\tTab  \n```\nnot a fence\n```\n<b>x</b> — ✓  ", c = {};
  P.buildDraft(c);
  assert.equal(c.draft.hidden, true, "hidden before any render");
  c.it = P.coerce("item", { id: "a", draft: s, draft_label: "Reply <i>here</i>" });
  P.renderDraft(c, c.it);
  assert.equal(c.draft.hidden, false);
  assert.equal(c.dpre.textContent, s);
  assert.equal(c.dlabel.textContent, "Reply <i>here</i>");
  c.dcopy.listeners.click();
  assert.deepEqual(copied, [s]);
  assert.equal(copied[0].length, s.length);
  assert.deepEqual(htmlWrites, []);
  c.it = P.coerce("item", { id: "a", draft: s, source_key: "k-1" });
  P.renderDraft(c, c.it);
  assert.equal(c.dlabel.textContent, "Draft (from a source: check it before you use it)", "a draft of a source item is marked");
  c.dcopy.listeners.click();
  assert.equal(copied[copied.length - 1], s, "the mark does not change what Copy passes");
  P.renderDraft(c, P.coerce("item", { id: "a" }));
  assert.equal(c.draft.hidden, true);
  assert.equal(c.dpre.textContent, "");
});
ok("groups: a card that moves to a later group while its text box has focus keeps the focus", () => {
  ids.groups = new El("div"); document.body.appendChild(ids.groups);
  const x = P.coerce("item", { id: "x" }), G = (a, b) => [{ id: "ga", label: "A", fold: false, cards: a }, { id: "gb", label: "B", fold: false, cards: b }];
  P.renderGroups(G([x], []));
  const ta = P.cards.get("x").ta; ta.focus();
  assert.equal(document.activeElement, ta);
  P.renderGroups(G([], [x]));
  assert.equal(document.activeElement, ta);
  assert.equal(P.cards.get("x").el.parentNode, P.groupEls.get("gb").list);
  assert.equal(P.groupEls.get("ga").el.hidden, true);
  P.renderGroups(G([x], []));
  assert.equal(document.activeElement, ta);
  assert.deepEqual(htmlWrites, []);
});
ok("groups: one focus snapshot for every group list, and one restore at the end", () => {
  const listA = new El("div"), listB = new El("div"), x = P.coerce("item", { id: "y" });
  document.body.appendChild(listA); document.body.appendChild(listB);
  P.placeCards(listA, [x]);
  const ta = P.cards.get("y").ta; ta.focus();
  P.placeCards(listA, [], ta);
  assert.equal(document.activeElement, document.body, "the move out of listA drops focus");
  P.placeCards(listB, [x], ta);
  assert.equal(document.activeElement, ta, "placeCards restores the focus it was given");
  // renderGroups passes its one snapshot to every placeCards call and restores it once more at the end.
  const real = P.placeCards, seen = [];
  P.placeCards = (cont, list, focused) => { seen.push(focused); real(cont, list, focused); document.activeElement = document.body; };
  try {
    const G = (a, b) => [{ id: "ga", label: "A", fold: false, cards: a }, { id: "gb", label: "B", fold: false, cards: b }];
    P.renderGroups(G([x], []));
    ta.focus();
    seen.length = 0;
    P.renderGroups(G([], [x]));
    assert.equal(seen.length, 2);
    assert.ok(seen.every((f) => f === ta), "every group list gets the snapshot taken before the first");
    assert.equal(document.activeElement, ta, "the end of renderGroups restores the focus");
  } finally { P.placeCards = real; }
  listA.remove(); listB.remove();
});
ok("the side list shows only with two or more groups that hold a card, and never on a guide tab", () => {
  ids.side = new El("nav"); ids.board = new El("div");
  const g = (id, n) => ({ id, label: id, fold: false, cards: Array.from({ length: n }, (_, i) => ({ id: id + i })) });
  P.renderSide([g("a", 2), g("b", 0)], false);
  assert.deepEqual([ids.side.hidden, ids.board.classList.contains("has-side")], [true, false]);
  P.renderSide([g("a", 2), g("b", 1)], false);
  assert.deepEqual([ids.side.hidden, ids.board.classList.contains("has-side"), ids.side.children.length], [false, true, 2]);
  P.renderSide([g("a", 2), g("b", 1)], true);
  assert.equal(ids.side.hidden, true);
});
// A second sandbox for render, updateCard, renderDue and goToCard: the other DOM functions of render are stubs.
const qids = {}, shown = { groups: null, view: [] };
const Q = load({ document, DOMParser, navigator: { clipboard: { writeText: () => Promise.resolve() } }, setTimeout: () => 0, window: {},
  cards: new Map(), cardDocs: new Map(), meta: null, launchOn: false, sending: false, dueKey: null, lastDay: "", lastWeek: 0,
  $: (id) => qids[id] || (qids[id] = new El("div")), fmt: () => "", ready: () => false, saveFilter: () => {},
  renderGuide: () => {}, renderTabs: () => {}, renderArchived: () => {}, renderBlocked: () => {}, renderSide: () => {}, setHdrVar: () => {}, renderNotes: () => {}, renderSync: () => {}, boxReady: () => [], renderPics: () => {}, buildPicRow: () => ({ row: new El("div") }),
  renderNow: () => {}, agentStatus: null, seenCards: null, markAllSeen: () => {}, seenOne: () => {}, sentNote: "",
  renderGroups: (g) => { shown.groups = g; }, placeCards: () => {}, bringIntoView: (el) => { shown.view.push(el); }, hdrHold: () => {},
  lingerUntil: new Map(), LINGER_MS: 4000 },
  cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") +
  cut("  function setSave(c, t)", "  function updateCard") + cut("  function updateCard(c, it)", "  // A card that fails to render") +
  cut("  function render() {", "  // Give focus back to el") + cut('  // "Due today": a link per card', "  // Scroll an element to just below"));
// A card object whose every DOM part is a stub element.
const cardObj = () => new Proxy({}, { get: (o, k) => (k in o || typeof k !== "string" ? o[k] : (o[k] = new El("div"))) });

ok("the device switch for launch keys shows only when a card has a valid launch key, and follows the state of the device", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  Q.items.set("a", Q.coerce("item", { id: "a", title: "T", launch: [{ action: "run", name: "x" }] }));
  Q.render();
  assert.equal(qids.launchsw.hidden, true, "no valid key on the board: no switch");
  Q.items.set("b", Q.coerce("item", { id: "b", title: "T", launch: [{ action: "tmux", name: "demo" }] }));
  Q.launchOn = true;
  Q.render();
  assert.deepEqual([qids.launchsw.hidden, qids.launchdev.checked], [false, true]);
  Q.launchOn = false;
  Q.render();
  assert.deepEqual([qids.launchsw.hidden, qids.launchdev.checked], [false, false], "the switch stays in view when it is off");
  Q.items.clear();
});
ok("the due strip and the card due tag use the day of the config tz, not of UTC", () => {
  Q.applyConfig({ tz: "Europe/Warsaw" });
  Q.items.clear();
  const it = Q.coerce("item", { id: "a", title: "Renew", due: "2026-11-14", priority: "soon" });
  Q.items.set("a", it);
  Q.clockMs = () => Date.UTC(2026, 10, 13, 23, 1); // 00:01 on 11-14 in Warsaw, still 11-13 in UTC
  Q.render();
  assert.equal(Q.lastDay, "2026-11-14");
  assert.equal(qids.settings.hidden, true, "#settings is hidden while the config has no settings line");
  assert.equal(qids.due.hidden, false);
  assert.ok(qids.due.textContent.includes("Due today"), qids.due.textContent);
  const c = cardObj();
  Q.buildControls(c);
  Q.updateCard(c, it);
  assert.deepEqual([c.due.textContent, c.due.hidden, c.due.getAttribute("class")], ["Due today", false, "tag now"]);
  htmlWrites.length = 0;
  Q.applyConfig({ tz: "UTC" });
});
ok("the due strip hides when no card is due", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.renderDue([Q.coerce("item", { id: "a", due: "2026-11-13" })], "2026-11-13");
  assert.equal(qids.due.hidden, false);
  Q.renderDue([], "2026-11-13");
  assert.equal(qids.due.hidden, true);
  assert.equal(qids.due.textContent, "");
});
ok("the header counts the cards that need the operator; the info count is apart and hides at zero; an info card is quieter", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.resp.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<button id="needbox" class="need" type="button" title="Go to the next card that needs you" aria-disabled="true">Needs you <b id="c-need">0</b></button><span id="infobox" class="info" hidden>Info <b id="c-info">0</b></span><span>Unsent <b id="c-unsent">0</b></span>'));
  assert.ok(!src.includes("c-open"), "the header has no open count");
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids.needbox.classList.contains("on"), qids.infobox.hidden], ["0", false, true], "an empty board");
  const dec = Q.coerce("item", { id: "a", title: "T", options: ["Yes", "No"] }), info = Q.coerce("item", { id: "i", title: "News", kind: "info" });
  Q.items.set("a", dec);
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids.needbox.classList.contains("on"), qids.infobox.hidden], ["1", true, true], "a board without info cards shows no info count");
  Q.items.set("i", info);
  Q.items.set("act", Q.coerce("item", { id: "act", title: "Do", kind: "action" }));
  Q.render();
  assert.deepEqual([qids["c-need"].textContent, qids["c-info"].textContent, qids.infobox.hidden, qids["c-unsent"].textContent], ["2", "1", false, "0"]);
  const ci = cardObj(), ca = cardObj();
  Q.buildControls(ci); Q.updateCard(ci, info);
  Q.buildControls(ca); Q.updateCard(ca, Q.items.get("act"));
  assert.deepEqual([ci.kind.textContent, ci.kind.getAttribute("class"), ci.kind.hidden, ci.el.classList.contains("info")], ["Info", "tag", false, true]);
  assert.deepEqual([ca.kind.textContent, ca.kind.getAttribute("class"), ca.el.classList.contains("info")], ["Action", "tag now", false]);
  htmlWrites.length = 0;
  Q.items.clear();
});
ok("the bar of failed sources shows one text line per source and hides when none failed", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.cardDocs.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('<div id="srcfail" class="srcfail" hidden role="status" aria-label="Sources that could not be read"></div>\n  <section id="agentnow"'), "above the agent strip, hidden at first");
  Q.render();
  assert.deepEqual([qids.srcfail.hidden, qids.srcfail.childNodes.length], [true, 0], "a board without a failed source shows no bar");
  const reason = "<img src=x onerror=alert(1)>";
  Q.cardDocs.set("main", Q.coerce("cards", { cards: [], failed: [{ source: "mail", since: "2026-11-13T09:00:00+00:00", reason }, { source: "tracker", since: "", reason: "" }] }));
  htmlWrites.length = 0;
  Q.render();
  assert.equal(qids.srcfail.hidden, false);
  assert.deepEqual(qids.srcfail.children.map((e) => e.textContent),
    ["Source mail could not be read: " + reason + ". Its cards can be out of date.", "Source tracker could not be read. Its cards can be out of date."]);
  assert.deepEqual(htmlWrites, [], "the reason is text, never HTML");
  Q.cardDocs.set("main", Q.coerce("cards", { cards: [] }));
  Q.render();
  assert.deepEqual([qids.srcfail.hidden, qids.srcfail.childNodes.length], [true, 0], "the bar goes when the source is read again");
  Q.cardDocs.clear();
});
ok("Needs you is a button: a tap goes to the next card that needs the operator with a flash, the next tap to the one after, then to the first again", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.resp.clear(); Q.cards.clear();
  Q.clockMs = () => Date.UTC(2026, 10, 13);
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('$("needbox").addEventListener("click", goToNeed);'), "a real button with a click: the keyboard reaches it");
  const flashes = [], was = Q.bringIntoView;
  Q.bringIntoView = (el, flash) => { flashes.push([el, flash]); };
  const put = (id, x) => { Q.items.set(id, Q.coerce("item", Object.assign({ id, title: id, options: ["Yes", "No"] }, x))); const el = new El("article"); document.body.appendChild(el); Q.cards.set(id, { el }); return el; };
  const now = put("n1", { priority: "now" }), later = put("l1", { priority: "later" }), soon = put("s1", { priority: "soon" });
  put("i1", { kind: "info", priority: "now", options: undefined }); put("x1", { status: "closed" });
  Q.needAt = "";
  Q.render();
  assert.deepEqual([qids.needbox.getAttribute("aria-disabled"), qids["c-need"].textContent], ["false", "3"]);
  for (let i = 0; i < 4; i++) Q.goToNeed();
  assert.deepEqual(flashes.map((x) => x[0]), [now, soon, later, now], "the order of the All tab; the info card and the closed card are passed over");
  assert.ok(flashes.every((x) => x[1] === true), "every jump flashes the card");
  // The card of the last jump was answered: the next tap starts at the first card that still needs the operator.
  Q.resp.set("n1", Object.assign(Q.coerce("response", { choice: "Yes", sent: false, rev: 1 }), { itemId: "n1" }));
  flashes.length = 0;
  Q.goToNeed();
  assert.deepEqual(flashes.map((x) => x[0]), [soon]);
  // No card needs the operator: the button is off and a call does nothing.
  for (const id of ["s1", "l1"]) Q.resp.set(id, Object.assign(Q.coerce("response", { choice: "Yes", sent: false, rev: 1 }), { itemId: id }));
  // The button keeps the keyboard focus then: it is marked with aria-disabled, never with disabled.
  flashes.length = 0;
  qids.needbox.focus();
  Q.render(); Q.goToNeed();
  assert.deepEqual([qids.needbox.getAttribute("aria-disabled"), qids["c-need"].textContent, flashes.length], ["true", "0", 0]);
  assert.ok(!qids.needbox.disabled && !qids.needbox.hasAttribute("disabled") && document.activeElement === qids.needbox, "the focus stays on the button");
  assert.ok(!/needbox"\)\.disabled/.test(src) && src.includes('.counts button.need[aria-disabled="true"] {'));
  document.activeElement = document.body;
  Q.bringIntoView = was;
  for (const c of Q.cards.values()) c.el.remove();
  Q.items.clear(); Q.resp.clear(); Q.cards.clear();
});
ok("Keep as a note: every card has the button, also an info card; it shows the kept state from the notes", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear(); Q.notes.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('c.keep = h("button", { class: "link small keep", type: "button", text: "Keep as a note" });'));
  assert.ok(src.includes('c.keep.addEventListener("click", function () { keepNote(c.it.id); });'));
  assert.ok(src.includes('h("div", { class: "foot" }, c.save, h("span", null, c.keep, c.about, c.clear))'), "beside the free note link");
  assert.ok(src.includes('h("span", { text: noteLine(x, about) })'), "the note list writes the line as text");
  for (const kind of ["decision", "action", "info"]) {
    const it = Q.coerce("item", { id: "k-" + kind, title: "T", kind, options: kind === "decision" ? ["Yes", "No"] : undefined });
    const c = cardObj(); Q.buildControls(c); Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed"), c.keep.hidden], ["Keep as a note", "false", undefined], kind);
    Q.notes.set("n0", Q.coerce("note", { id: "n0", text: Q.keepText(it), item: it.id, sent: false }));
    Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed")], ["Keep as a note", "false"], "a note that the operator typed with the same words is not a kept note: " + kind);
    Q.notes.set("n1", Q.coerce("note", { id: "n1", text: Q.keepText(it), item: it.id, sent: false, kept: true }));
    Q.updateCard(c, it);
    assert.deepEqual([c.keep.textContent, c.keep.getAttribute("aria-pressed")], ["Kept as a note. Undo", "true"], kind);
    Q.notes.get("n1").sent = true;
    Q.updateCard(c, it);
    assert.equal(c.keep.textContent, "Keep as a note", "after the note went out the card can be kept again");
    Q.notes.clear();
  }
  htmlWrites.length = 0;
});
ok("a card shows its id in the tag row: plain text with the full id in title, for every kind, never HTML and never a button", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(src.includes('c.cid = h("span", { class: "cid" });'), "a span: the text can be selected, it is no button");
  assert.ok(src.includes('h("div", { class: "tags" }, c.dot, c.pri, c.kind, c.due, c.state, c.move, c.cid),'), "last in the tag row");
  const css = /\n\.cid \{([^}]*)\}/.exec(src)[1];
  for (const s of ["white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis", "max-width: 100%", "user-select: text", "color: var(--muted)"]) assert.ok(css.includes(s), s);
  htmlWrites.length = 0;
  const long = "tracker-" + "a".repeat(92), html = "<img src=x onerror=alert(1)>&amp;";
  for (const [id, kind] of [["backup-retention", "decision"], ["tracker-7", "action"], ["news:1", "info"], [long, "decision"], [html, "decision"]]) {
    const it = Q.coerce("item", { id, title: "T", kind, status: kind === "info" ? "closed" : "open" });
    const c = cardObj(); Q.buildControls(c); Q.updateCard(c, it);
    assert.deepEqual([c.cid.textContent, c.cid.getAttribute("title"), c.cid.hidden], [id, id, undefined], id);
    assert.equal(c.cid.childNodes.length, 1, "one text node");
  }
  assert.ok(htmlWrites.every((w) => !w.includes("onerror")), "the id reaches the page as text only");
  htmlWrites.length = 0;
});
ok("goToCard unfolds the folded group of the card, then scrolls to it", () => {
  Q.applyConfig({ tz: "UTC" });
  Q.items.clear();
  Q.items.set("d", Q.coerce("item", { id: "d", status: "closed" }));
  const el = new El("article"), fold = new El("details");
  fold.className = "grp"; fold.appendChild(el); document.body.appendChild(fold);
  Q.cards.set("d", { el });
  shown.view.length = 0;
  Q.goToCard("d");
  assert.equal(fold.open, true);
  assert.deepEqual(shown.view, [el]);
  fold.remove();
  Q.items.clear(); Q.cards.clear();
});
ok("a closed card names how it closed in words, and a card names whose move it is; the text goes in as text", () => {
  Q.applyConfig({ tz: "UTC", agent: "Coord", people: [{ id: "jane", label: "<b>Jane</b>" }], controls: { assign: true } });
  Q.items.clear(); Q.resp.clear(); Q.batches.clear(); Q.setCtlDay("2026-11-13");
  htmlWrites.length = 0;
  const show = (x, r) => {
    const it = Q.coerce("item", Object.assign({ id: "m", title: "T", options: ["Yes", "No"] }, x));
    Q.items.set("m", it); Q.resp.delete("m"); if (r) Q.resp.set("m", Object.assign(Q.coerce("response", r), { itemId: "m" }));
    const c = cardObj(); Q.buildControls(c); Q.updateCard(c, it);
    return c;
  };
  let c = show({ status: "closed" });
  assert.deepEqual([c.state.textContent, c.move.hidden, c.moveWhy.hidden], ["closed, no answer from you", true, true]);
  assert.ok(!/good/.test(c.state.getAttribute("class")), "no answer: the plain tag");
  c = show({ status: "closed" }, { choice: "Yes", sent: true });
  assert.deepEqual([c.state.textContent, /good/.test(c.state.getAttribute("class"))], ["closed, you answered", true]);
  c = show({});
  assert.deepEqual([c.move.hidden, c.move.textContent, /you/.test(c.move.getAttribute("class")), c.moveWhy.hidden], [false, "Your move", true, false]);
  assert.equal(c.moveWhy.textContent, "Waits for your answer");
  c = show({ status: "closed" }, { note: "why?", sent: true });
  assert.equal(c.state.textContent, "closed after your question");
  c = show({ status: "closed" }, { controls: { rev: 1, close: true } });
  assert.equal(c.state.textContent, "closed, no answer from you", "a Close that was never sent is no request");
  c = show({}, { choice: "Yes", controls: { rev: 1, snooze: "2026-11-20" } });
  assert.deepEqual([c.move.hidden, c.move.textContent], [false, "Your move"], "a snoozed card with an unsent answer");
  c = show({}, { choice: "Yes", sent: true, batch: "b1" });
  assert.deepEqual([c.move.textContent, c.moveWhy.textContent, c.moveWhy.hidden], ["Coord's move", "Your answer is sent; the agent has not handled it yet", false]);
  c = show({}, { controls: { rev: 1, assign: "jane" }, controls_sent: { rev: 1, assign: "jane" } });
  assert.deepEqual([c.move.textContent, c.moveWhy.textContent], ["Waiting on <b>Jane</b>", "Assigned to <b>Jane</b>"]);
  assert.ok(htmlWrites.every((w) => !w.includes("Jane")), "a label with markup is text");
  Q.items.clear(); Q.resp.clear();
});
ok("the Done group says how many of its cards closed with no answer from you", () => {
  ids.groups = new El("div"); document.body.appendChild(ids.groups);
  const a = P.coerce("item", { id: "na1", status: "closed" }), b = P.coerce("item", { id: "na2", status: "closed" });
  P.items.clear(); P.resp.clear(); P.items.set("na1", a); P.items.set("na2", b);
  P.resp.set("na2", Object.assign(P.coerce("response", { choice: "Yes", sent: true }), { itemId: "na2" }));
  P.renderGroups([{ id: "_done", label: "Done", fold: true, cards: [a, b] }, { id: "_other", label: "Open", fold: false, cards: [] }]);
  assert.equal(P.groupEls.get("_done").n.textContent, "2 · 1 closed, no answer from you");
  assert.equal(P.groupEls.get("_other").n.textContent, "0");
  P.items.clear(); P.resp.clear();
});
// The card controls with this sandbox's stub elements. Not covered here: the look (CSS, the fold fade, 44 px
// targets), the phone pickers of the select and date input, the 4 s linger timer (setTimeout is a stub), and the
// writes of saveControls (this sandbox has no database: a tap changes no response).
ok("card controls: a control the config turns off is hidden; the close switch needs a source_key", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  const built = (it) => { const c = cardObj(); c.it = it; c.panelOpen = false; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c); Q.updateCard(c, it); return c; };
  Q.applyConfig({ tz: "UTC" }); Q.setCtlDay("2026-11-13");
  let c = built(Q.coerce("item", { id: "k1", title: "K", source: "tracker", source_key: "7" }));
  assert.deepEqual([c.assign.hidden, c.gut.hidden, c.closeSw.hidden, c.dismissSw.hidden, c.snzBtn.hidden, c.ctl.hidden, c.more.hidden], [true, true, true, true, true, true, true]);
  Q.applyConfig({ tz: "UTC", controls: ON });
  c = built(Q.coerce("item", { id: "k2", title: "K" }));
  assert.deepEqual([c.assign.hidden, c.gut.hidden, c.closeSw.hidden, c.dismissSw.hidden, c.ctl.hidden], [false, false, true, false, false]);
  c = built(Q.coerce("item", { id: "k3", title: "K", source: "tracker", source_key: "7" }));
  assert.equal(c.closeSw.hidden, false);
  assert.equal(c.closeSw.lab.textContent, "Close in tracker");
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a new snooze folds an expanded card again", () => {
  Q.applyConfig({ tz: "UTC", controls: { snooze: true } }); Q.setCtlDay("2026-11-13");
  Q.items.clear();
  const it = Q.coerce("item", { id: "z1", title: "Z" });
  Q.items.set("z1", it);
  const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c);
  for (const tap of [() => c.snzDay.listeners.click(), () => c.snzWeek.listeners.click(),
    () => { c.snzDate.value = "2026-11-20"; Q.clockMs = () => Date.UTC(2026, 10, 13, 12); c.snzDate.listeners.change(); }]) {
    c.expanded = true;
    tap();
    assert.equal(c.expanded, false);
  }
  Q.items.clear(); Q.cards.clear();
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a lingering Undo stands directly after the control that made the change; the banner keeps only the text", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  Q.applyConfig({ tz: "UTC", controls: ON }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "u1", title: "U", source: "tracker", source_key: "7" });
  const c = cardObj(); c.it = it; c.panelOpen = true; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c);
  Q.updateCard(c, it);
  assert.equal(c.undoBtn.hidden, true, "no linger: no Undo");
  assert.deepEqual([c.undoBtn.textContent, c.undoBtn.getAttribute("class")], ["Undo", "undo"]);
  assert.ok(!c.banner.querySelectorAll("button").length, "the banner holds no button");
  const was = Q.lingerOf;
  Q.lingerOf = () => "active";
  const next = (el) => el.parentNode.childNodes[el.parentNode.childNodes.indexOf(el) + 1];
  for (const [at, anchor, row] of [["done", c.gut, c.chead], ["snooze", c.snzBtn, c.ctl], ["dismiss", c.dismissSw, c.dismissRow]]) {
    c.undo = { [at]: false }; c.undoAt = at;
    Q.updateCard(c, it);
    assert.equal(c.undoBtn.hidden, false, at);
    assert.equal(c.undoBtn.parentNode, row, at);
    assert.equal(next(anchor), c.undoBtn, "directly after the control: " + at);
  }
  // The edit panel closed during a Dismiss linger: the Undo stands in the banner beside the text; opened again, back.
  c.undo = { dismiss: false }; c.undoAt = "dismiss";
  c.panelOpen = false; Q.updateCard(c, it);
  assert.deepEqual([c.panel.hidden, c.undoBtn.parentNode === c.banner, c.undoBtn.hidden], [true, true, false]);
  assert.equal(next(c.bannerText), c.undoBtn, "beside the state text");
  c.panelOpen = true; Q.updateCard(c, it);
  assert.deepEqual([c.panel.hidden, c.undoBtn.parentNode === c.dismissRow, next(c.dismissSw) === c.undoBtn], [false, true, true]);
  assert.deepEqual(Q.undoAt({ done: true }), "done");
  assert.deepEqual([Q.undoAt({ snooze: "" }), Q.undoAt({ dismiss: true }), Q.undoAt({ tags_on: [] })], ["snooze", "dismiss", ""]);
  assert.deepEqual([Q.undoAt({ assign: "other" }), Q.undoAt({ close: true })], ["", ""], "an Assign or a Close has no Undo");
  assert.deepEqual(Array.from(Q.UNDO_AT), ["done", "snooze", "dismiss"], "the anchors are the controls that have an Undo");
  Q.lingerOf = was;
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: keyboard focus around Undo: to the restored control, to the Undo after a snooze, to the control when the linger ends", () => {
  const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
  Q.applyConfig({ tz: "UTC", controls: ON }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "f1", title: "F" });
  const c = cardObj(); c.it = it; c.panelOpen = true; c.snzOpen = false; c.expanded = false; c.undo = null; Q.buildControls(c);
  const was = [Q.lingerOf, Q.renderGroups];
  Q.lingerOf = () => "active";
  Q.renderGroups = () => Q.updateCard(c, c.it);           // render() reaches this card
  Q.updateCard(c, it);
  const undoBy = (key, at, ctl) => {
    c.undo = { [at]: false }; c.undoAt = at; Q.updateCard(c, it);
    document.activeElement = c.undoBtn; Q.keyNav = key;
    c.undoBtn.listeners.click();
    return document.activeElement === ctl;
  };
  for (const [at, ctl] of [["done", c.doneBox], ["snooze", c.snzBtn], ["dismiss", c.dismissSw]]) {
    assert.equal(undoBy(true, at, ctl), true, "keyboard Undo focuses the control: " + at);
    assert.equal(undoBy(false, at, ctl), false, "a pointer Undo leaves focus alone: " + at);
  }
  // Undo pressed in the state line (the edit panel hidden): focus falls back to the Edit/Hide toggle.
  c.panelOpen = false;
  assert.equal(undoBy(true, "dismiss", c.more), true, "keyboard Undo in the banner focuses Edit");
  assert.equal(c.panel.hidden, true);
  c.panelOpen = true;
  for (const key of [true, false]) {
    document.activeElement = document.body; Q.keyNav = key; c.undo = null;
    c.snzDay.listeners.click();
    assert.equal(document.activeElement === c.undoBtn, key, "after a snooze choice, by keyboard " + key);
  }
  Q.lingerOf = () => ""; Q.schedule = () => {};
  for (const had of [true, false]) {
    c.undo = { dismiss: false }; c.undoAt = "dismiss";
    document.activeElement = had ? c.undoBtn : document.body;
    Q.lingerEnd(c, "f1");
    assert.equal(document.activeElement === c.dismissSw, had, "linger end with the Undo focused: " + had);
    assert.equal(c.undo, null);
  }
  [Q.lingerOf, Q.renderGroups] = was; delete Q.schedule; Q.keyNav = false; document.activeElement = document.body;
  Q.applyConfig({ tz: "UTC" });
});
ok("card controls: a date typed by keyboard snoozes only when complete and in range; out of range it stays, marked invalid", () => {
  Q.applyConfig({ tz: "UTC", controls: { snooze: true } }); Q.setCtlDay("2026-11-13");
  const it = Q.coerce("item", { id: "t1", title: "T" });
  const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c);
  const calls = [], was = [Q.setControl, Q.clockMs];
  Q.setControl = (cc, patch) => calls.push(patch);
  Q.clockMs = () => Date.UTC(2026, 10, 13, 12);
  const type = (v) => { c.snzOpen = true; c.snzDate.value = v; c.snzDate.listeners.change(); return [c.snzDate.value, c.snzDate.validationMessage !== "", calls.length, c.snzOpen]; };
  // Typing 11/20/2026 passes the years 0002, 0020 and 0202 before 2026.
  // realDate reads a year under 100 as no date (Date.UTC maps it to 19xx): left alone; 0202 is a date out of range.
  for (const [y, bad] of [["0002", false], ["0020", false], ["0202", true]]) assert.deepEqual(type(y + "-11-20"), [y + "-11-20", bad, 0, true], y);
  assert.deepEqual(type(""), ["", false, 0, true], "an incomplete value does nothing");
  for (const d of ["2026-11-13", "2026-11-01", "2027-11-15"]) assert.deepEqual(type(d), [d, true, 0, true], "refused: " + d);
  assert.deepEqual(type("2026-11-20"), ["2026-11-20", false, 1, false], "a complete day in range snoozes once");
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [{ snooze: "2026-11-20" }]);
  [Q.setControl, Q.clockMs] = was;
  Q.applyConfig({ tz: "UTC" });
});
ok("a card shows its result line by textContent, hidden without a result", () => {
  Q.applyConfig({ tz: "UTC" }); Q.setCtlDay("2026-11-13");
  const was = Q.fmt; Q.fmt = (s) => (s ? "T(" + s + ")" : "");
  const built = (it) => { const c = cardObj(); c.it = it; c.undo = null; Q.buildControls(c); Q.updateCard(c, it); return c; };
  const text = "closed <b>it</b>";
  htmlWrites.length = 0;
  let c = built(Q.coerce("item", { id: "r1", title: "R", result: text, result_at: "2026-11-13T10:00:00+00:00" }));
  assert.deepEqual([c.result.textContent, c.result.hidden], ["Result: closed <b>it</b> · T(2026-11-13T10:00:00+00:00)", false]);
  assert.ok(!htmlWrites.some((x) => String(x).includes("closed <b>")), "no HTML write of the result");
  c = built(Q.coerce("item", { id: "r2", title: "R" }));
  assert.deepEqual([c.result.textContent, c.result.hidden], ["", true]);
  assert.equal(c.dot.hidden, true, "a first visit shows no dot");
  Q.fmt = was;
});

// ---- A third sandbox: Send, the agent strip and the seen marking, against a stub database. Each box is a fresh page;
// with load: true it also runs the wiring and the start of the page.
// Not covered here: the real database, a phone, the look of the strip, and the order of async replies of a real network.
function pageBox(o = {}) {
  const els = {}, later = [], writes = [], deletes = [], slow = [], store = Object.assign({}, o.store || {}), opened = [], used = [];
  const docSnap = (p) => { const d = (o.metaDocs || {})[p]; return { exists: !!d, data: () => d }; };
  const colSnap = (c) => ({ docs: ((o.cols || {})[c] || []).map((x) => ({ id: x.id, exists: true, data: () => x.data })) });
  const db = {
    doc: (p) => (opened.push(p), {
      set: (d) => { writes.push([p, JSON.parse(JSON.stringify(d))]); if (o.slowSet && o.slowSet(p)) return new Promise((done) => slow.push(done)); return o.failSet && o.failSet(p) ? Promise.reject({ code: "refused", message: "no" }) : Promise.resolve(); },
      update: (d) => { writes.push([p, d]); return Promise.resolve(); }, delete: () => { deletes.push(p); return Promise.resolve(); },
      get: () => Promise.resolve(docSnap(p)),
      onSnapshot: (fn, err) => { if (o.configFails && p === "meta/config") err({ code: "refused", message: "no" }); else if (!(o.configNever && p === "meta/config")) fn(docSnap(p)); return () => {}; } }),
    collection: (c) => ({ get: () => Promise.resolve(colSnap(c)), onSnapshot: (fn) => { fn(colSnap(c)); return () => {}; } }),
  };
  // The capabilities the page asks for are recorded: the database, and the optional assets. Any other name is a failure of the test.
  const win = o.load ? { addEventListener() {}, claude: { use: (n) => { used.push(n); return n === "db" ? Promise.resolve(db) : Promise.resolve(null); } } } : {};
  const W = load({ document, DOMParser, navigator: { clipboard: { writeText: () => Promise.resolve() } }, window: win,
    setTimeout: (f, ms) => { later.push({ f, ms, cleared: false }); return later.length; }, clearTimeout: (i) => { if (later[i - 1]) later[i - 1].cleared = true; },
    setInterval: () => 0, requestAnimationFrame: () => 0,
    localStorage: { getItem: (k) => (Object.hasOwn(store, k) ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    cards: new Map(), cardDocs: new Map(), meta: null, launchOn: false, sending: false, dueKey: null, lastDay: "", lastWeek: 0,
    $: (id) => els[id] || (els[id] = new El("div")), fmt: (x) => (x ? "T(" + x + ")" : ""), ready: () => true, saveFilter: () => {},
    renderGuide: () => {}, renderTabs: () => {}, renderArchived: () => {}, renderBlocked: () => {}, renderSide: () => {}, setHdrVar: () => {}, renderNotes: () => {}, renderSync: () => {},
    renderGroups: () => {}, placeCards: () => {}, bringIntoView: () => {}, hdrHold: () => {}, copyText: () => {}, lingerUntil: new Map(), LINGER_MS: 4000,
    db: o.load ? null : db,
    agentStatus: null, seenCards: null, nowKey: null, CKEY: "decision-board-cards-seen-v1",
    timers: new Map(), inflight: new Map(), chains: new Map(), lastDoc: new Map(), totalInflight: 0, lastSaved: "", cardSeq: 0, noteItem: "", rid: () => "abcd",
    buildPicRow: () => ({ row: new El("div") }), wirePictures: () => {}, notePic: null },
    cut("  function h(tag, attrs)", "  function fmt(s)") + cut("  function set(s)", "  // ---- cards. Every DOM id") +
    cut("  function setSave(c, t)", "  function updateCard") + cut("  function updateCard(c, it)", "  // A card that fails to render") +
    cut("  function render() {", "  // Give focus back to el") + cut("  // The agent strip:", '  // "Due today": a link per card') +
    cut('  // "Due today": a link per card', "  // Scroll an element to just below") +
    cut("  function saveCardsSeen()", "  function showMsg(t)") + cut("  function showMsg(t)", "  // ---- pure: start") +
    cut("  var raf = 0;", "  // ---- reads.") + (o.load ? "" : cut("  var KIND = { cards:", "  var COLS = [")) + (o.realReady ? cut("  function ready()", "  function render() {") + cut('  // The one write of the page to "guides"', "  function renderNotes()") + cut("  function renderSync()", "  var raf = 0;") + cut("  function applyConfigDoc(d)", "  function applyStatus(d)") : "") + (o.load ? cut("  // ---- reads.", "})();") : ""));
  return { W, els, later, writes, deletes, slow, store, opened, used, db };
}
const settle = async () => { for (let i = 0; i < 40; i++) await new Promise((r) => setImmediate(r)); };
const NOWS = () => new Date().toISOString().slice(0, 19) + "+00:00";
// One unsent answer on card a; the page has loaded.
function answered(x, o) {
  Object.assign(x.W.loaded, { items: true, responses: true, notes: true, config: true });
  x.W.applyConfig(Object.assign({ tz: "UTC" }, o || {}));
  x.W.items.set("a", x.W.coerce("item", { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" }));
  x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
}
const tests = [];
// A snapshot of the notes collection that holds the note documents ds.
const noteSnap = (...ds) => ({ docs: ds.map((d) => ({ id: d.id, exists: true, data: () => d })) });
const aok = (name, fn) => tests.push([name, fn]);
aok("Keep as a note: one tap writes one note about the card and no response; a second tap removes it; nothing is written before the config", async () => {
  const x = pageBox(), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: false });
  W.applyConfig({ tz: "UTC" });
  const title = "<img src=x onerror=alert(1)> Read the report";
  W.items.set("i", W.coerce("item", { id: "i", title, kind: "info", status: "open", rev: 1 }));
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.els.msg.textContent], [0, "The board still loads. Tap again in a moment."], "no stamp without the config tz");
  W.loaded.config = true;
  W.keepNote("nope"); await settle();
  assert.equal(x.writes.length, 0, "no card: no note");
  W.keepNote("i"); W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "a second tap while the write is in flight adds nothing");
  const [p, d] = x.writes[0];
  assert.match(p, /^notes\/n\d{8}T\d{6}\+0000-abcd$/);
  assert.deepEqual(Object.keys(d).sort(), ["batch", "created", "id", "item", "kept", "sent", "text"]);
  assert.deepEqual([d.id, d.text, d.item, d.sent, d.batch, d.kept], [p.slice(6), "Keep as a note: " + title, "i", false, "", true]);
  assert.deepEqual(Array.from(W.problems("note", d)), [], "the note fits the schema");
  assert.ok(!x.writes.some(([q]) => q.startsWith("responses/")) && !W.resp.has("i"), "it is not an answer");
  assert.deepEqual([x.els.msg.textContent, x.els.msg.hidden], ["", true]);
  // The snapshot brings the note in: the next tap removes that note and writes nothing new.
  W.applySnap(W.notes, noteSnap(d), "notes", false);
  assert.equal(W.stateOf(W.items.get("i")), "open");
  assert.equal(W.unsentCount(), 1, "Send takes the note");
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes], [1, [p]]);
  // A refused write says so.
  const y = pageBox({ failSet: (q) => q.startsWith("notes/") });
  Object.assign(y.W.loaded, { items: true, responses: true, notes: true, config: true });
  y.W.applyConfig({ tz: "UTC" });
  y.W.items.set("i", y.W.coerce("item", { id: "i", title: "T" }));
  y.W.keepNote("i"); await settle();
  assert.equal(y.els.msg.textContent, "The note was not saved: refused no");
  y.W.keepNote("i"); await settle();
  assert.equal(y.writes.length, 2, "after a failed write a new tap tries again");
});
aok("Keep as a note: a tap never removes a note that the operator typed, also one that starts with the words of a kept note", async () => {
  const x = pageBox(), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  // The operator types the note about the card: the real addNote writes it.
  W.$("newnote").value = "Keep as a note: T"; W.noteItem = "i";
  W.addNote(); await settle();
  assert.equal(x.writes.length, 1);
  const [tp, typed] = x.writes[0];
  assert.deepEqual([typed.text, typed.item, typed.kept === true], ["Keep as a note: T", "i", false]);
  // A kept note of an older page has the same shape as the typed one: no kept field. The page treats both as typed.
  const old = { id: "n20260101T000000+0000-old1", text: "Keep as a note: T", item: "i", created: "2026-01-01T00:00:00+00:00", sent: false, batch: "" };
  W.applySnap(W.notes, noteSnap(typed, old), "notes", false);
  W.rid = () => "wxyz";
  W.keepNote("i"); await settle();
  assert.deepEqual([x.deletes, x.writes.length], [[], 2], "the tap removes nothing and adds the kept note");
  const [kp, kept] = x.writes[1];
  assert.equal(kept.kept, true);
  W.applySnap(W.notes, noteSnap(typed, old, kept), "notes", false);
  W.keepNote("i"); await settle();
  assert.deepEqual([x.deletes, x.writes.length], [[kp], 2], "the second tap removes the kept note and only that one");
  assert.ok(tp !== kp);
  // Send copies the text and the card of a note into the batch, and nothing else: the batch keeps its shape.
  assert.deepEqual(JSON.parse(JSON.stringify(W.batchDoc("b1", "2026-01-01T00:00:00+00:00", { n: [W.notes.get(kept.id)] }).notes)), { [kept.id]: { text: "Keep as a note: T", item: "i" } });
});
aok("Keep as a note: a tap between the end of a slow write and its snapshot adds no second note", async () => {
  const x = pageBox({ slowSet: (q) => q.startsWith("notes/") }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  W.items.set("j", W.coerce("item", { id: "j", title: "U" }));
  W.keepNote("i"); W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is in flight");
  x.slow.shift()(); await settle();
  // The write is done and the notes do not hold the note yet.
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [1, 0], "no second note, and no delete of a note the page does not hold");
  W.keepNote("j"); await settle();
  assert.equal(x.writes.length, 2, "another card is free");
  // A snapshot without the note, such as a late read, keeps the mark.
  W.applySnap(W.notes, { docs: [] }, "notes", true);
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 2);
  // The snapshot with the note frees the card: the next tap is the undo.
  const [p, d] = x.writes[0];
  W.applySnap(W.notes, noteSnap(d), "notes", false);
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes], [2, [p]]);
  // The snapshot can come before the write ends: the mark goes with it.
  W.applySnap(W.notes, noteSnap(x.writes[1][1]), "notes", false);
  W.keepNote("j"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [2, 2], "the tap is the undo, with the write still open");
});
aok("Keep as a note: a note that is removed before the page saw it frees the button with the next live snapshot after the write", async () => {
  const x = pageBox({ slowSet: (q) => q.startsWith("notes/") }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: true });
  W.applyConfig({ tz: "UTC" });
  W.items.set("i", W.coerce("item", { id: "i", title: "T" }));
  W.keepNote("i"); await settle();
  // A live snapshot without the note while the write is open: the mark stays.
  W.applySnap(W.notes, noteSnap(), "notes", false);
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is still in flight");
  x.slow.shift()(); await settle();
  W.keepNote("i"); await settle();
  assert.equal(x.writes.length, 1, "the write is done and no snapshot came since");
  // Another device removed the note, or sent it, before this page saw it: the live snapshot does not hold it.
  W.applySnap(W.notes, noteSnap(), "notes", false);
  assert.equal(x.later.filter((l) => !l.cleared).length, 0, "no timer runs for this");
  W.rid = () => "wxyz";
  W.keepNote("i"); await settle();
  assert.deepEqual([x.writes.length, x.deletes.length], [2, 0], "the button works again: the tap adds a note");
  assert.equal(x.writes[1][1].kept, true);
});
aok("send: Send saves the batch and posts no comment; the line under Send says to tell the agent in chat, and clears after 30 s", async () => {
  const x = pageBox();
  answered(x);
  x.W.render();
  assert.equal(x.els.sentnote.textContent, "", "no line before a Send");
  x.W.send(); await settle();
  assert.ok(x.writes.some(([p]) => p.startsWith("batches/")), "the batch went out");
  assert.deepEqual(x.writes.filter(([p]) => p.startsWith("meta/")), [], "no meta document is written: the thread of a comment is gone");
  assert.equal(x.opened.includes("meta/wake"), false, "the page does not open meta/wake");
  x.W.render();
  assert.equal(x.els.sentnote.textContent, "Saved. Tell the agent in chat to read the board.");
  const timers = x.later.filter((l) => l.ms === 30000 && !l.cleared);
  assert.equal(timers.length, 1, "one timer clears the line");
  timers[0].f(); x.W.render();
  assert.equal(x.els.sentnote.textContent, "");
});
aok("send: in poll mode the line under Send names the poll, and a second Send restarts the 30 s timer", async () => {
  const x = pageBox();
  answered(x, { wake: { mode: "poll", poll_seconds: 300, poll_limit: 24 } });
  x.W.send(); await settle();
  x.W.render();
  assert.equal(x.els.sentnote.textContent, "Saved. The watcher picks it up within 5 min.");
  x.W.resp.set("a", Object.assign(x.W.coerce("response", { choice: "No", note: "", rev: 1, sent: false, updated: NOWS() }), { itemId: "a" }));
  x.W.send(); await settle();
  const t = x.later.filter((l) => l.ms === 30000);
  assert.deepEqual(t.map((l) => l.cleared), [true, false], "the first timer is cleared, the second runs");
  assert.equal(x.writes.filter(([p]) => p.startsWith("batches/")).length, 2);
});
aok("send: a stored comment or both mode reads as off: the page posts nothing and says to tell the agent", async () => {
  for (const mode of ["comment", "both"]) {
    const x = pageBox();
    answered(x, { wake: { mode, poll_seconds: 900, poll_limit: 32 } });
    assert.equal(x.W.cfg.wake.mode, "off", mode);
    x.W.send(); await settle();
    x.W.render();
    assert.equal(x.els.sentnote.textContent, "Saved. Tell the agent in chat to read the board.", mode);
    assert.deepEqual(x.writes.filter(([p]) => p.startsWith("meta/")), [], mode);
  }
});
aok("send: a Send that fails at the mark stage says so and still says to tell the agent; one that fails at the batch, or sends nothing, shows no line", async () => {
  let x = pageBox({ failSet: (p) => p.startsWith("responses/") });
  answered(x);
  x.W.send(); await settle();
  x.W.render();
  assert.match(x.els.msg.textContent, /^Batch b\S+ went out, but some answers were not marked sent: /);
  assert.equal(x.els.sentnote.textContent, "Saved. Tell the agent in chat to read the board.");
  x = pageBox({ failSet: (p) => p.startsWith("batches/") });
  answered(x);
  x.W.send(); await settle();
  x.W.render();
  assert.match(x.els.msg.textContent, /^Send failed, nothing went out: /);
  assert.equal(x.els.sentnote.textContent, "");
  x = pageBox();
  answered(x);
  x.W.resp.clear();
  x.W.send(); await settle();
  x.W.render();
  assert.deepEqual([x.writes.length, x.els.sentnote.textContent], [0, ""], "nothing to send, nothing said");
});
aok("send: the header holds no wake bar and no Wake button; the line under Send is a live region", async () => {
  const src = fs.readFileSync(pageFile, "utf8");
  assert.ok(!/id="wake|class="wakebar"|\.wakebar|#wake\b|#waketop/.test(src), "no wake markup or style is left");
  assert.match(src, /<div id="sentnote" class="small muted" aria-live="polite"><\/div>/);
  assert.equal(src.match(/<button id="send"/g).length, 1);
});
aok("load: the page starts, reads the board, asks only for the database and the assets and sends nothing", async () => {
  const card = { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" };
  const x = pageBox({ load: true, metaDocs: { "meta/config": { tz: "UTC", wake: { mode: "comment" } } },
    cols: { cards: [{ id: "main", data: { cards: [card] } }], responses: [{ id: "a", data: { choice: "Yes", note: "", rev: 1, sent: false, updated: NOWS() } }] } });
  await settle();
  for (const l of x.later.slice()) if (!l.cleared) l.f();         // every timer the page set while it started fires
  await settle();
  x.W.render();
  assert.deepEqual(x.used.slice().sort(), ["assets", "db"], "no comments capability is asked for");
  assert.equal(x.opened.includes("meta/wake"), false, "meta/wake is not read");
  assert.equal(x.W.cfg.wake.mode, "off", "a stored comment mode reads as off");
  assert.equal(x.W.unsentCount(), 1, "an unsent answer is there to send");
  assert.ok(!x.writes.some(([p]) => p.startsWith("batches/") || p.startsWith("responses/") || p.startsWith("meta/")), JSON.stringify(x.writes));
  assert.equal(x.els.sentnote.textContent, "");
  assert.deepEqual(Object.keys(x.W.seenCards), ["a"], "the first visit set the baseline");
});
aok("seen: the first render sets the baseline, so a first visit shows no dot; a later change shows one", async () => {
  const x = pageBox();
  answered(x);
  assert.equal(x.W.seenCards, null);
  x.W.render();
  assert.deepEqual(JSON.parse(x.store["decision-board-cards-seen-v1"]), { a: "2026-01-01T00:00:00+00:00" });
  assert.equal(x.W.dotCount(), 0);
  x.W.items.set("a", Object.assign({}, x.W.items.get("a"), { updated: "2026-01-02T00:00:00+00:00" }));
  assert.equal(x.W.dotCount(), 1);
  x.W.seenOne("a");
  assert.equal(x.W.dotCount(), 0, "an answer or a control marks that card seen");
  const y = pageBox({ store: { "decision-board-cards-seen-v1": JSON.stringify({ a: "2025-12-01T00:00:00+00:00" }) } });
  answered(y);
  y.W.seenCards = y.W.seenFrom(y.store["decision-board-cards-seen-v1"]);
  y.W.render();
  assert.equal(y.W.dotCount(), 1, "a stored map is no first visit");
});
aok("strip: hidden before the config loads; Mark all seen shows while a dot shows and clears it; the fold stays open over a render", async () => {
  const x = pageBox();
  answered(x);
  x.W.loaded.config = false;
  x.W.renderNow();
  assert.equal(x.els.agentnow.hidden, true);
  x.W.loaded.config = true;
  x.W.seenCards = x.W.seenFrom(JSON.stringify({ a: "2025-12-01T00:00:00+00:00" }));
  x.W.renderNow();
  assert.equal(x.els.agentnow.hidden, false);
  const btn = () => x.els.agentnow.querySelectorAll("button").find((b) => b.textContent === "Mark all seen");
  assert.ok(x.els.agentnow.textContent.includes("No status from the agent yet"));
  assert.ok(btn(), "one dot: the button shows");
  btn().listeners.click();
  assert.equal(x.W.dotCount(), 0);
  x.W.renderNow();
  assert.equal(btn(), undefined, "no dot: no button");
  const d1 = x.els.agentnow.querySelector("details");
  d1.open = true;
  x.W.agentStatus = x.W.coerce("status", { now: "Build", next: ["Mail"], waiting: "", updated: NOWS() });
  x.W.renderNow();
  const d2 = x.els.agentnow.querySelector("details");
  assert.ok(d2 !== d1 && d2.open === true, "rebuilt and still open");
  assert.ok(x.els.agentnow.textContent.includes("Now: Build") && x.els.agentnow.textContent.includes("Mail"));
});
aok("config wait: before meta/config loads, a save, a note, a Send, a control and a guide status write nothing; once it loads they write with the config offset", async () => {
  const x = pageBox({ realReady: true }), W = x.W;
  Object.assign(W.loaded, { items: true, responses: true, notes: true, config: false });
  const it = W.coerce("item", { id: "a", title: "A", options: ["Yes", "No"], status: "open", rev: 1, updated: "2026-01-01T00:00:00+00:00" });
  W.items.set("a", it);
  W.resp.set("a", Object.assign(W.coerce("response", { choice: "Yes", note: "", rev: 1, sent: false, updated: "2026-01-01T00:00:00+00:00" }), { itemId: "a" }));
  W.guides.set("g", W.coerce("guide", { id: "g", title: "G", status: "active" }));
  const c = { it, broken: false, undo: null, fs: { querySelector: () => ({ value: "No" }) }, ta: { value: "typed" }, save: new El("span") };
  W.cards.set("a", c);
  const tryAll = () => { W.saveResponse("a"); W.$("newnote").value = "hello"; W.addNote(); W.send(); W.setControl(c, { done: true }, null); W.setGuideStatus("g", "archived"); };
  W.renderSync();
  assert.equal(W.$("sync").textContent, "Loading", "the sync text says the page still loads");
  tryAll(); await settle();
  assert.deepEqual(x.writes, [], "nothing before the config");
  assert.deepEqual([W.timers.has("a"), W.isPending("a"), W.$("newnote").value, W.$("notestate").textContent], [true, true, "hello", "Saving"], "the answer stays pending, the note stays in its box");
  W.renderSync();
  assert.equal(W.$("sync").textContent, "Loading", "a held answer does not read as Saving");
  assert.deepEqual([W.$("msg").textContent, W.$("msg").hidden], ["The board is still loading. Try again in a moment.", false], "the guide click says why nothing happened");
  W.$("newnote").value = "hello again";                 // typed on while the note waits: the latest text wins
  W.applyConfigDoc({ exists: true, data: () => ({ tz: "Asia/Kolkata", controls: { done: true } }) });
  await settle();
  const n1 = x.writes.filter(([p]) => p.startsWith("notes/"));
  assert.ok(n1.length === 1 && n1[0][1].text === "hello again" && /\+05:30$/.test(n1[0][1].created), "the waiting note is added once the config is in: " + JSON.stringify(x.writes));
  assert.equal(W.$("newnote").value, "");
  for (const l of x.later.slice()) if (!l.cleared && l.ms === 700) l.f();   // the held answer saves itself
  await settle();
  const r1 = x.writes.find(([p]) => p === "responses/a");
  assert.ok(r1 && r1[1].choice === "No" && r1[1].note === "typed" && /\+05:30$/.test(r1[1].updated), JSON.stringify(x.writes));
  x.writes.length = 0;
  tryAll(); await settle();
  const by = (pre) => x.writes.filter(([p]) => p.startsWith(pre));
  assert.ok(by("notes/").length === 1 && /^notes\/n\d{8}T\d{6}\+0530-abcd$/.test(by("notes/")[0][0]) && /\+05:30$/.test(by("notes/")[0][1].created), JSON.stringify(x.writes));
  assert.ok(by("batches/").length === 1 && /\+0530-abcd$/.test(by("batches/")[0][0]) && /\+05:30$/.test(by("batches/")[0][1].created), JSON.stringify(x.writes));
  assert.ok(by("responses/a").some(([, d]) => d.controls && d.controls.done === true && /\+05:30$/.test(d.updated)), JSON.stringify(x.writes));
  assert.ok(by("guides/g").length === 1 && /\+05:30$/.test(by("guides/g")[0][1].updated), JSON.stringify(x.writes));
  assert.equal(W.$("newnote").value, "", "the note was saved and its box cleared");
  // loaded.config is set also when meta/config does not exist, or its read fails.
  for (const o of [{ load: true }, { load: true, configFails: true }]) { const y = pageBox(o); y.W.loaded.config = false; await settle(); assert.equal(y.W.loaded.config, true, JSON.stringify(o)); }
  // meta/config never arrives: after 10 s the sync line says so, though the cards and answers loaded.
  const z = pageBox({ load: true, configNever: true, realReady: true });
  z.W.loaded.config = false;                // the page starts with it false; the sandbox default is true
  await settle();
  assert.equal(z.W.loaded.config, false);
  for (const l of z.later.slice()) if (!l.cleared && l.ms === 10000) l.f();
  assert.equal(z.W.$("sync").textContent, "Cannot reach the database yet");
  z.W.renderSync();                                    // as the retry of a held answer does
  assert.equal(z.W.$("sync").textContent, "Cannot reach the database yet", "the text stays until the data is in");
  z.W.applyConfigDoc(null); z.W.renderSync();
  assert.notEqual(z.W.$("sync").textContent, "Cannot reach the database yet", "the data is in");
  // A note queued before the config, then its box emptied: nothing is added and the note state clears.
  const e = pageBox({ realReady: true });
  Object.assign(e.W.loaded, { items: true, responses: true, notes: true, config: false });
  e.W.$("newnote").value = "x"; e.W.addNote();
  assert.equal(e.W.$("notestate").textContent, "Saving");
  e.W.$("newnote").value = "";
  e.W.applyConfigDoc(null); await settle();
  assert.deepEqual([e.writes, e.W.$("notestate").textContent], [[], ""]);
});
(async () => {
  let k = 0;
  for (const [name, fn] of tests) { await fn(); console.log("ok async " + ++k + " " + name); }
})().catch((e) => { console.error(e); process.exit(1); });
