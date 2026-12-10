// How a card closed, and whose move a card is. Run: node move-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const { load, ok } = require("./_page.js");
const P = load();
const item = (id, x) => P.coerce("item", Object.assign({ id, title: "Q " + id, options: ["Yes", "No"], status: "open" }, x));
const response = (id, x) => Object.assign(P.coerce("response", Object.assign({ choice: "", sent: false }, x || {})), { itemId: id });
function board(list, responses, batches) {
  P.items.clear(); P.resp.clear(); P.notes.clear(); P.batches.clear();
  list.forEach((it) => P.items.set(it.id, it));
  Object.entries(responses || {}).forEach(([id, r]) => P.resp.set(id, response(id, r)));
  Object.entries(batches || {}).forEach(([id, status]) => P.batches.set(id, { id, status }));
}
const ON = { assign: true, snooze: true, dismiss: true, close: true, done: true, tags: true };
function setup() { P.applyConfig({ tz: "UTC", controls: ON, agent: "Coordinator", people: [{ id: "jane", label: "Jane" }] }); P.setCtlDay("2026-11-13"); }
const ctl = (x) => ({ controls: Object.assign({ rev: 1 }, x) });
const sentCtl = (x) => ({ controls: Object.assign({ rev: 1 }, x), controls_sent: Object.assign({ rev: 1 }, x) });

ok("a closed card says in words whether you answered it: no answer, an answer, or a close at your request", () => {
  setup();
  board([item("a", { status: "closed" }), item("b", { status: "closed" }), item("c", { status: "closed" }), item("d", { status: "closed" }), item("e", { status: "closed" }), item("o"),
    item("f", { status: "closed" }), item("g", { status: "closed" }), item("h", { status: "closed" })], {
    f: ctl({ close: true }),
    g: { note: "why?", sent: true },
    h: Object.assign({ note: "why?", sent: true }, { controls_sent: { rev: 1, close: true } }),
    b: { choice: "Yes", sent: true },
    c: { choice: "Yes", sent: false },
    d: Object.assign(ctl({ close: true }), { controls_sent: { rev: 1, close: true } }),
    e: Object.assign({ choice: "No", sent: true }, ctl({ done: true })),
  });
  const how = (id) => P.closedHow(P.items.get(id));
  assert.equal(how("a"), "closed, no answer from you");
  assert.equal(how("b"), "closed, you answered");
  assert.equal(how("c"), "closed, no answer from you", "a draft that was never sent is no answer");
  assert.equal(how("d"), "closed at your request");
  assert.equal(how("o"), "", "an open card is not closed");
  assert.equal(how("f"), "closed, no answer from you", "a Close that was saved and never sent is no request that reached the agent");
  assert.equal(how("g"), "closed after your question", "a question of yours is no answer: its own words");
  assert.equal(how("h"), "closed at your request", "a sent Close comes first");
  assert.equal(P.noAnswerCount([P.items.get("g"), P.items.get("a")]), 1, "a closed question is not counted as no answer");
  assert.equal(P.doneReason(P.items.get("a")), "closed, no answer from you");
  assert.equal(P.stateLabel(P.items.get("b")), "closed, you answered");
  assert.equal(P.doneReason(P.items.get("e")), "done", "a control of yours comes first");
  assert.equal(P.stateOf(P.items.get("a")), "closed", "the state itself is unchanged: every group and count still sees a closed card");
});
ok("noAnswerCount counts the cards that closed with no answer from you, not those that a control of yours moved to Done", () => {
  setup();
  board([item("a", { status: "closed" }), item("b", { status: "closed" }), item("c", { status: "closed" }), item("d", { status: "closed" }), item("o")],
    { b: { choice: "Yes", sent: true }, c: ctl({ dismiss: true }) });
  assert.equal(P.noAnswerCount(Array.from(P.items.values())), 2);
  assert.equal(P.noAnswerCount([]), 0);
});
ok("moveOf: your move on an open card, a changed card and an unsent answer, each with a short reason line", () => {
  setup();
  board([item("o"), item("ch", { rev: 2 }), item("u"), item("i", { kind: "info", options: undefined })], { ch: { choice: "Yes", sent: true, rev: 1 }, u: { choice: "Yes" } });
  const mv = (id) => P.moveOf(P.items.get(id));
  assert.deepEqual(JSON.parse(JSON.stringify(mv("o"))), { who: "you", name: "", why: "Waits for your answer" });
  assert.deepEqual([mv("ch").who, mv("ch").why], ["you", "The card changed after your answer"]);
  assert.deepEqual([mv("u").who, mv("u").why], ["you", "Your answer is saved but not sent"]);
  assert.deepEqual([mv("i").who, mv("i").why], ["info", "Nothing to decide"]);
});
ok("moveOf: the agent's move after a sent answer until its batch is handled, after a question, a close request and Assign to the agent", () => {
  setup();
  board([item("s1"), item("s2"), item("s3"), item("q"), item("cl", { source_key: "7" }), item("ag")],
    { s1: { choice: "Yes", sent: true, batch: "b1" }, s2: { choice: "Yes", sent: true, batch: "b2" }, s3: { choice: "Yes", sent: true },
      q: { note: "why?", sent: true }, cl: Object.assign(ctl({ close: true }), { controls_sent: { rev: 1, close: true } }), ag: sentCtl({ assign: "agent" }) }, { b1: "sent", b2: "handled" });
  const mv = (id) => P.moveOf(P.items.get(id));
  assert.deepEqual([mv("s1").who, mv("s2").who, mv("s3").who], ["agent", "", "agent"], "a handled batch ends the agent's move; an unknown batch still waits");
  assert.equal(mv("q").why, "You asked a question; the agent answers");
  assert.equal(mv("cl").who, "agent");
  assert.deepEqual([mv("ag").who, mv("ag").why], ["agent", "Assigned to the agent"]);
});
ok("moveOf: a person of the config is a third party; closed, dismissed, done, snoozed and not ours are nobody's move", () => {
  setup();
  board([item("j"), item("c", { status: "closed" }), item("d"), item("n"), item("z"), item("x")],
    { j: sentCtl({ assign: "jane" }), d: ctl({ dismiss: true }), n: ctl({ done: true }), z: ctl({ snooze: "2026-11-20" }), x: sentCtl({ assign: "other" }) });
  const mv = (id) => P.moveOf(P.items.get(id));
  assert.deepEqual([mv("j").who, mv("j").name, mv("j").why], ["other", "Jane", "Assigned to Jane"]);
  assert.deepEqual(["c", "d", "n", "z", "x"].map((id) => mv(id).who), ["", "", "", "", ""]);
  board([item("m")], { m: ctl({ assign: "me" }) });
  assert.equal(mv("m").who, "you", "Assign to me stays your move");
});
ok("moveOf is derived: the schema of a card and a response gained no field for it", () => {
  assert.equal(Object.keys(P.SCHEMA.item).includes("move"), false);
  assert.equal(Object.keys(P.SCHEMA.response).some((k) => /move|who/.test(k)), false);
});

ok("moveOf: a Close that is saved and not sent is still your move; a snoozed card with an unsent answer is your move, a snoozed card is otherwise nobody's", () => {
  setup();
  board([item("cu"), item("sz"), item("su"), item("sx")], { cu: ctl({ close: true }), sz: ctl({ snooze: "2026-11-20" }), su: Object.assign({ choice: "Yes" }, ctl({ snooze: "2026-11-20" })), sx: Object.assign({ choice: "Yes", sent: true }, ctl({ snooze: "2026-11-20" })) });
  const mv = (id) => P.moveOf(P.items.get(id));
  assert.deepEqual([mv("cu").who, mv("cu").why], ["you", "Your close request is saved but not sent"]);
  assert.deepEqual([mv("sz").who, mv("su").who, mv("su").why, mv("sx").who], ["", "you", "Your answer is saved but not sent", "agent"], "a sent answer is the agent's, snoozed or not");
  assert.equal(P.needsYou(P.items.get("su")), false, "a snoozed card is not in Needs you; its unsent answer is in Unsent");
});
ok("the Needs you count equals the number of operator-move tags among the cards it covers, over a full state set", () => {
  setup();
  const sent = (x) => ({ controls_sent: Object.assign({ rev: 1 }, x) });
  board([item("open"), item("chg", { rev: 2 }), item("uns"), item("snt"), item("hnd"), item("clo", { status: "closed" }), item("dis"), item("don"), item("not"), item("snz"), item("agt"),
    item("jan"), item("que"), item("inf", { kind: "info", options: ["Acknowledge"] }), item("act", { kind: "action", options: undefined }), item("cls"), item("clu"), item("me"),
    item("jun"), item("agc", { rev: 2 }), item("inc", { kind: "info", options: ["Acknowledge"], rev: 2 }), item("iag", { kind: "info", options: ["Acknowledge"] })],
    { chg: { choice: "Yes", sent: true, rev: 1 }, uns: { choice: "Yes" }, snt: { choice: "Yes", sent: true, batch: "bs" }, hnd: { choice: "Yes", sent: true, batch: "bh" },
      dis: ctl({ dismiss: true }), don: ctl({ done: true }), not: sentCtl({ assign: "other" }), snz: ctl({ snooze: "2026-11-20" }), agt: sentCtl({ assign: "agent" }), jan: sentCtl({ assign: "jane" }),
      que: { note: "why?", sent: true, batch: "bs" }, cls: Object.assign(ctl({ close: true }), sent({ close: true })), clu: ctl({ close: true }), me: ctl({ assign: "me" }),
      jun: Object.assign({ choice: "Yes" }, sentCtl({ assign: "jane" })), agc: Object.assign({ choice: "Yes", sent: true, rev: 1 }, sentCtl({ assign: "agent" })), iag: sentCtl({ assign: "agent" }) },
    { bs: "sent", bh: "handled" });
  const all = Array.from(P.items.values());
  const covered = all.filter((it) => ["open", "changed"].includes(P.stateOf(it)) && P.cardState(it) === "active" && !P.isInfo(it));
  const yours = covered.filter((it) => P.moveOf(it).who === "you").map((it) => it.id);
  assert.deepEqual(yours.slice().sort(), ["act", "chg", "clu", "me", "open"], "the cards whose tag says Your move");
  assert.equal(P.needCount(), yours.length);
  assert.deepEqual(all.filter((it) => P.needsYou(it)).map((it) => it.id).sort(), yours.slice().sort(), "the same cards, not only the same number");
  for (const id of ["agt", "jan", "cls", "agc"]) assert.equal(P.needsYou(P.items.get(id)), false, id + ": the tag names someone else, so the count leaves it out");
  assert.equal(P.infoCount(), 3, "the Info count is the open info cards, whoever they are assigned to");
  assert.deepEqual([P.stateOf(P.items.get("uns")), P.moveOf(P.items.get("uns")).who, P.needsYou(P.items.get("uns"))], ["unsent", "you", false], "an unsent answer keeps its Your move tag and counts under Unsent, not Needs you");
});

ok("Assign counts only once sent, like Close: an unsent Assign changes no move, no count, no group; a sent one does", () => {
  setup();
  const ids = ["ag", "jn", "no", "me"], assign = { ag: "agent", jn: "jane", no: "other", me: "me" };
  const unsent = {}, sent = {};
  ids.forEach((id) => { unsent[id] = ctl({ assign: assign[id] }); sent[id] = sentCtl({ assign: assign[id] }); });
  board(ids.map((id) => item(id)), unsent);
  const mv = (id) => P.moveOf(P.items.get(id));
  assert.deepEqual(ids.map((id) => mv(id).who), ["you", "you", "you", "you"], "an unsent Assign leaves the card your move");
  assert.deepEqual(ids.map((id) => mv(id).why), Array(4).fill("Waits for your answer"));
  assert.deepEqual([P.needCount(), P.infoCount(), P.openCount()], [4, 0, 4], "an unsent Assign changes no count");
  assert.deepEqual(ids.map((id) => P.cardState(P.items.get(id))), ["active", "active", "active", "active"], "an unsent Not ours hides nothing");
  assert.deepEqual(ids.map((id) => P.ctlDone(P.items.get(id))), [false, false, false, false]);
  assert.equal(P.ctlNote(P.items.get("no"), "2026-11-13"), "", "an unsent Not ours has no banner");
  assert.equal(P.stateLabel(P.items.get("ag")), "unsent", "it shows as a pending control");
  assert.equal(P.ctlUnsent(P.items.get("ag"), P.resp.get("ag")), true);
  board(ids.map((id) => item(id)), sent);
  assert.deepEqual(ids.map((id) => mv(id).who), ["agent", "other", "", "you"], "a sent Assign moves the card; Me stays yours");
  assert.deepEqual([P.needCount(), P.infoCount()], [1, 0]);
  assert.deepEqual(ids.map((id) => P.cardState(P.items.get(id))), ["active", "active", "hidden", "active"]);
  assert.equal(P.ctlNote(P.items.get("no"), "2026-11-13"), "Not ours: the agent stops tracking it");
  assert.equal(P.doneReason(P.items.get("no")), "not ours");
  // The other direction: a sent Assign that is taken back and not sent yet still holds until the clearing is sent.
  board([item("ag"), item("no")], {
    ag: { controls: { rev: 1, assign: "" }, controls_sent: { rev: 1, assign: "agent" } },
    no: { controls: { rev: 1, assign: "" }, controls_sent: { rev: 1, assign: "other" } } });
  assert.deepEqual([mv("ag").who, mv("no").who, P.cardState(P.items.get("no"))], ["agent", "", "hidden"]);
  assert.equal(P.needCount(), 0);
  board([item("ag"), item("no")], { ag: sentCtl({ assign: "" }), no: sentCtl({ assign: "" }) });
  assert.deepEqual([mv("ag").who, mv("no").who, P.needCount()], ["you", "you", 2], "once the clearing is sent, the card is yours again");
});
