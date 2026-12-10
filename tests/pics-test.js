// Pictures on an answer or a note: the references, the limits, what counts as unsent, the batch, the paste rule and the
// text of the page code. Run: node pics-test.js [board.html]. Exits 1 on the first failure.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { pageFile, cut, load, ok } = require("./_page.js");
const P = load();
const plain = (x) => JSON.parse(JSON.stringify(x));
const ref = (id, x) => Object.assign({ id, w: 1280, h: 720, bytes: 94000, type: "image/jpeg" }, x || {});
const A = "aaaaaaaa11111111", B = "bbbbbbbb22222222", C = "cccccccc33333333", D = "dddddddd44444444", D4 = D;

ok("a reference holds the asset id, the size in pixels, the size in bytes and the type", () => {
  assert.deepEqual(plain(P.SCHEMA.pic), { id: "s", w: "n", h: "n", bytes: "n", type: "s" });
  assert.deepEqual(plain(P.coerce("response", { pics: [ref(A)] }).pics), [ref(A)]);
  assert.deepEqual(plain(P.coerce("answer", { answer: "Yes", pics: [ref(A)] }).pics), [ref(A)]);
  assert.deepEqual(plain(P.coerce("note", { id: "n", text: "", pics: [ref(A)] }).pics), [ref(A)]);
  assert.deepEqual(plain(P.coerce("bnote", { text: "t", pics: [ref(A)] }).pics), [ref(A)]);
  assert.deepEqual(plain(P.coerce("hist", { choice: "x", pics: [ref(A)] }).pics), [ref(A)]);
});
ok("a document with no pictures keeps its old shape: no pics field", () => {
  for (const k of ["response", "answer", "note", "bnote", "hist"]) assert.equal("pics" in P.coerce(k, {}), false, k);
  assert.equal("pics" in P.coerce("response", { pics: "x" }), false);
  assert.equal("pics" in P.coerce("response", { pics: [ref("../etc/passwd")] }), false);
});
ok("an asset id from the database is untrusted: only a plain id of 8 to 64 letters, digits, _ and - passes", () => {
  const good = [A, "a1b2c3d4-e5f6-4789-8abc-def012345678", "x_y-z_1234", "A".repeat(64)];
  const bad = ["", "short", "a".repeat(65), "../../x/y/zzzz", "a/b/c/d/e/f/g", "https://example.com/x.jpg", "javascript:alert(1)", "a b c d e f g h", "id\nwith-newline", "id.with.dots.xx", "%2e%2e%2f%2e%2e", "<img src=x>", 12345678, null, {}, ["abcdefgh"]];
  good.forEach((id) => assert.equal(P.picIdOk(id), true, id));
  bad.forEach((id) => assert.equal(P.picIdOk(id), false, String(id)));
  assert.deepEqual(plain(P.picList(bad.map((id) => ref(id)))), []);
});
ok("a reference with a wrong type, size or extra shape is dropped; the rest is copied without extra fields", () => {
  const list = [ref(A, { type: "image/png" }), ref(B, { w: 0 }), ref(C, { h: 1281 }), ref(D, { bytes: 1048577 }), ref("eeeeeeee55555555", { bytes: 0 }),
    ref("ffffffff66666666", { w: 1.5 }), ref("gggggggg77777777", { url: "https://example.com/x" }), "x", null, 5];
  const out = P.picList(list);
  assert.deepEqual(plain(out), [ref("gggggggg77777777")]);
  assert.equal("url" in out[0], false, "no field of the database survives that the page did not name");
});
ok("at most 3 pictures, a repeated id once", () => {
  assert.equal(P.SCHEMA.pics.max, 3);
  assert.deepEqual(plain(P.picList([ref(A), ref(A), ref(B), ref(C), ref(D)]).map((x) => x.id)), [A, B, C]);
});
ok("picAdd refuses a fourth picture, a repeat and a bad reference, in words, and keeps the list", () => {
  let r = P.picAdd([], ref(A)); assert.equal(r.ok, true);
  r = P.picAdd(r.list, ref(B)); r = P.picAdd(r.list, ref(C));
  assert.deepEqual(plain(r.list.map((x) => x.id)), [A, B, C]);
  const full = P.picAdd(r.list, ref(D));
  assert.deepEqual([full.ok, full.why], [false, "At most 3 pictures. Remove one to add another."]);
  assert.equal(full.list.length, 3);
  assert.equal(P.picAdd(r.list, ref(A)).why, "That picture is already there.");
  assert.equal(P.picAdd([], ref("../x")).ok, false);
  assert.deepEqual(plain(P.picRemove(r.list, B).map((x) => x.id)), [A, C]);
  assert.equal(P.picSame([ref(A)], [ref(A)]), true);
  assert.equal(P.picSame([ref(A)], [ref(B)]), false);
});
ok("the strict check names a bad picture list", () => {
  assert.deepEqual(plain(P.problems("response", { choice: "", pics: [ref(A)] })), []);
  assert.deepEqual(plain(P.problems("response", { pics: "x" })), ["pics: not a list"]);
  assert.deepEqual(plain(P.problems("response", { pics: [ref(A), ref(B), ref(C), ref(D)] })), ["pics: more than 3 pictures"]);
  assert.deepEqual(plain(P.problems("response", { pics: [ref("../x")] })), ["pics[0]: not a valid picture reference"]);
  assert.deepEqual(plain(P.problems("response", { pics: [{ id: A, w: "1", h: 2, bytes: 3, type: "image/jpeg" }] })), ["pics[0].w: not a whole number from 0"]);
  assert.deepEqual(plain(P.problems("response", { pics: [{ id: A, w: 1, h: 2, bytes: 3, type: "image/jpeg", url: "x" }] })), ["pics[0].url: unknown field"]);
});
ok("the shrink: the longest side is 1280, the shape stays, a small picture is not enlarged", () => {
  assert.deepEqual(plain(P.picFit(4000, 3000)), { w: 1280, h: 960 });
  assert.deepEqual(plain(P.picFit(1080, 2400)), { w: 576, h: 1280 });
  assert.deepEqual(plain(P.picFit(640, 480)), { w: 640, h: 480 });
  assert.deepEqual(plain(P.picFit(5000, 1)), { w: 1280, h: 1 });
  assert.deepEqual(plain(P.SCHEMA.pics.quality), [0.8, 0.65, 0.5]);
  assert.equal(P.SCHEMA.pics.bytes, 1048576);
});
ok("a source is accepted only if a canvas decodes its type; SVG and other types are refused in words", () => {
  for (const t of ["image/jpeg", "image/png", "image/webp", "image/gif"]) assert.equal(P.picSourceProblem(t, 1000), "", t);
  assert.match(P.picSourceProblem("image/svg+xml", 1000), /^SVG is not accepted/);
  assert.match(P.picSourceProblem("application/pdf", 1000), /^This file type is not accepted \(application\/pdf\)/);
  assert.match(P.picSourceProblem("", 1000), /^This file type is not accepted\./);
  assert.equal(P.picSourceProblem("image/png", 0), "The picture is empty.");
  assert.match(P.picSourceProblem("image/png", 41943041), /larger than 40 MB/);
});
ok("a paste is a picture only when it holds an image file and no text", () => {
  const img = { kind: "file", type: "image/png" }, txt = { kind: "string", type: "text/plain" };
  assert.equal(P.pasteImage([img], ""), 0);
  assert.equal(P.pasteImage([txt, img], ""), 1);
  assert.equal(P.pasteImage([txt, img], "a copied table"), -1, "text that comes with an image stays a text paste");
  assert.equal(P.pasteImage([img], "  \n"), 0, "blank text is no text");
  assert.equal(P.pasteImage([txt], ""), -1);
  assert.equal(P.pasteImage([{ kind: "file", type: "application/pdf" }], ""), -1);
  assert.equal(P.pasteImage([], ""), -1);
  assert.equal(P.pasteImage(null, ""), -1);
});
ok("pictures are unsent content: an answer or a note with only pictures goes out", () => {
  P.items.clear(); P.resp.clear(); P.notes.clear();
  P.items.set("q", P.coerce("item", { id: "q", title: "Q", options: ["Yes", "No"], status: "open" }));
  P.resp.set("q", Object.assign(P.coerce("response", { choice: "", note: "", sent: false, pics: [ref(A)] }), { itemId: "q" }));
  P.notes.set("n1", P.coerce("note", { id: "n1", text: "", pics: [ref(B)] }));
  P.notes.set("n2", P.coerce("note", { id: "n2", text: "" }));
  const s = P.sendable();
  assert.deepEqual(plain([s.r.length, s.n.map((x) => x.id)]), [1, ["n1"]], "an empty note still stays out");
  assert.equal(P.hasResp(P.resp.get("q")), true);
  assert.equal(P.hasResp(P.coerce("response", { choice: "", note: "" })), false);
  assert.equal(P.unsentCount(), 2);
  P.resp.set("q", Object.assign(P.coerce("response", { choice: "", note: "", sent: true, pics: [ref(A)] }), { itemId: "q" }));
  assert.equal(P.sendable().r.length, 0, "a sent picture is not sent again");
});
ok("the batch copies the references of each answer and note, and has no pics field where there are none", () => {
  P.items.clear(); P.resp.clear(); P.notes.clear();
  P.items.set("q", P.coerce("item", { id: "q", title: "Q", options: ["Yes"], status: "open" }));
  P.items.set("r", P.coerce("item", { id: "r", title: "R", options: ["Yes"], status: "open" }));
  P.resp.set("q", Object.assign(P.coerce("response", { choice: "Yes", note: "see this", pics: [ref(A), ref(B)] }), { itemId: "q" }));
  P.resp.set("r", Object.assign(P.coerce("response", { choice: "Yes" }), { itemId: "r" }));
  P.notes.set("n1", P.coerce("note", { id: "n1", text: "t", pics: [ref(C)] }));
  P.notes.set("n2", P.coerce("note", { id: "n2", text: "t2" }));
  const b = plain(P.batchDoc("b1", "2026-01-01T00:00:00.000+00:00", P.sendable()));
  assert.deepEqual(b.answers.q, { answer: "Yes", note: "see this", rev: 1, pics: [ref(A), ref(B)] });
  assert.deepEqual(b.answers.r, { answer: "Yes", note: "", rev: 1 });
  assert.deepEqual(b.notes.n1, { text: "t", item: "", pics: [ref(C)] });
  assert.deepEqual(b.notes.n2, { text: "t2", item: "" });
  assert.deepEqual(plain(P.problems("batch", b)), []);
  assert.deepEqual(plain(P.coerce("batch", b).answers.q.pics), [ref(A), ref(B)]);
});
ok("a new answer keeps the pictures of the old one unless the save changes them; history keeps them", () => {
  const prev = Object.assign(P.coerce("response", { choice: "Yes", note: "x", sent: true, batch: "b1", pics: [ref(A)] }), { itemId: "q" });
  const same = plain(P.nextResponse(prev, "q", "No", "x", 1, "2026-01-02T00:00:00.000+00:00"));
  assert.deepEqual(same.pics, [ref(A)]);
  assert.deepEqual(same.history[0].pics, [ref(A)]);
  const less = plain(P.nextResponse(prev, "q", "No", "x", 1, "2026-01-02T00:00:00.000+00:00", []));
  assert.equal("pics" in less, false);
  const more = plain(P.nextResponse(null, "q", "", "", 1, "2026-01-02T00:00:00.000+00:00", [ref(B), ref("../x")]));
  assert.deepEqual(more.pics, [ref(B)]);
  assert.equal("pics" in plain(P.nextResponse(null, "q", "Yes", "", 1, "2026-01-02T00:00:00.000+00:00")), false);
});
ok("the note list says that a note carries pictures", () => {
  assert.equal(P.noteLine({ text: "hello", pics: [ref(A), ref(B)] }, null), "hello [2 pictures]");
  assert.equal(P.noteLine({ text: "", pics: [ref(A)] }, null), "[1 picture]");
  assert.equal(P.noteLine({ text: "plain" }, null), "plain");
});
ok("the page code: no clipboard read, no capture attribute, no network client, no URL; a thumbnail source is never read from the data", () => {
  const src = fs.readFileSync(pageFile, "utf8");
  const block = cut("  // ---- pictures: the page part.", "  function renderNotes() {");
  assert.ok(!/clipboard\.read|capture\s*[:=]|fetch\(|XMLHttpRequest|WebSocket|sendBeacon|https?:\/\//.test(block));
  assert.ok(!/capture=/.test(src.slice(src.indexOf("<body"), src.indexOf("<script"))));
  assert.ok(block.includes("assets.upload(") && (block.match(/\.upload\(/g) || []).length === 1);
  assert.ok(block.includes("function thumbSrc(ref) { return blobUrls.get(ref.id) || (picIdOk(ref.id) ? PIC_PATH + ref.id : \"\"); }"));
  assert.deepEqual(block.match(/\bsrc: [a-zA-Z.]+/g), ["src: src"], "the only img source goes through thumbSrc");
  assert.ok(block.includes('canvas') && block.includes("toBlob(") && block.includes("PICS.type"), "every picture is re-encoded; the original bytes are never uploaded");
  assert.ok(block.includes("assets.upload(s.blob)") && !/upload\(file|upload\(f\b/.test(block));
  assert.ok(src.includes('window.claude.use("assets")'));
  assert.ok(/<input[^>]*type="file"|type: "file"/.test(block) && block.includes('accept: "image/*"'));
});
ok("the Add picture control and the pictures stay out of sight on a board without the assets capability", () => {
  const block = cut("  function picControl(p, n, busy) {", "  // Which card or the note field");
  assert.ok(block.includes("p.row.hidden = !assets && !n;") && block.includes("p.add.hidden = !assets;"));
  assert.ok(block.includes("p.row.hidden = !assets && !boxPics.length;"));
  const code = fs.readFileSync(pageFile, "utf8");
  assert.ok(code.includes("assets = a && typeof a.upload === \"function\" ? a : null"));
  assert.ok(code.includes("Pictures are not available here yet, or not for you."));
});
ok("the skill text: tool names for reading a picture stay under Platform execution notes, and the steps name the reference", () => {
  const dir = require("node:path").join(__dirname, "..", "skills", "decision-board");
  const skill = fs.readFileSync(dir + "/SKILL.md", "utf8"), pics = fs.readFileSync(dir + "/references/pictures.md", "utf8");
  assert.ok(skill.includes("`P7`, read a picture: `references/pictures.md`"));
  const core = pics.slice(0, pics.indexOf("## Platform execution notes"));
  assert.ok(!/read_asset|delete_asset|claude-artifacts|ArtifactData/.test(core), "no tool name in the core text");
  assert.ok(pics.slice(pics.indexOf("## Platform execution notes")).includes("read_asset"));
  assert.ok(!/read_asset/.test(skill.slice(0, skill.indexOf("## Platform execution notes"))));
  const dm = fs.readFileSync(dir + "/references/data-model.md", "utf8");
  assert.ok(dm.includes('"assets": {}') && !/upload": "interact"[^.]*declare/.test(dm));
});
ok("the touch target of Add picture is 44 px", () => {
  const css = fs.readFileSync(pageFile, "utf8");
  assert.match(css, /\.pickpic \{[^}]*min-height: 44px; min-width: 44px;/);
});
ok("a note is written once: no code of the mutable draft note is left, and the note path of main is back", () => {
  const code = fs.readFileSync(pageFile, "utf8");
  for (const name of ["noteQ", "noteHold", "notesMerge", "sendTurn", "draftSave", "draftCheck", "draftSnap", "draftReset", "draftNoteId", "draftCreated",
    "draftSeen", "noteChain", "noteMine", "notesRaw", "noteSet", "noteDel", "notePics", "picListOf"]) assert.ok(!new RegExp("\\b" + name + "\\b").test(code), name);
  assert.ok(code.includes('    if (name === "notes") keepSettle(!isGet);\n    schedule();'), "applySnap takes the notes of a snapshot as they are");
  assert.ok(code.includes('    db.doc("notes/" + nid).set({ id: nid, text: keepText(it), item: id, created: nowStamp(), sent: false, batch: "", kept: true })'), "Keep as a note writes as on main");
  assert.ok(code.includes('        return db.doc("notes/" + x.id).update({ sent: true, batch: bid }).then(function () { var nn = notes.get(x.id); if (nn) { nn.sent = true; nn.batch = bid; } });'), "the mark of a note is main's");
  assert.equal((code.match(/db\.doc\("notes\/" \+ [a-z]+\)\.set\(/g) || []).length, 3, "three writes of a note: Add note, the box note, Keep as a note");
  // Pictures waiting in the note box count in Unsent as the one note that they become.
  assert.ok(code.includes("    var n = unsentCount() + (boxReady().length ? 1 : 0), b = $(\"send\");"));
});

ok("the box keeps no record of note texts on the way: the text-only Add note path and Send's box text are main's", () => {
  const code = fs.readFileSync(pageFile, "utf8");
  for (const name of ["boxWriting", "boxSplit", "boxWritten", "boxSet"]) assert.ok(!new RegExp("\\b" + name + "\\b").test(code), name);
  assert.ok(code.includes('    db.doc("notes/" + id).set(doc).then(function () {\n      $("newnote").value = ""; noteItem = ""; $("notestate").textContent = "Added, goes out with the next batch"; schedule();\n    }, function (e) { $("notestate").textContent = "Not saved: " + errText(e); });'));
  assert.ok(code.includes('      if ($("newnote").value.trim() === t) $("newnote").value = "";'));
  assert.ok(code.includes('saveBox($("newnote").value.trim(), true)'));
});

// ---- the note box and Send, the page code run against a fake database and fake timers.
function boxPage(o) {
  o = o || {};
  const calls = [], msgs = [], deleted = [], revoked = [], fields = { v: "", state: "" }, st = { n: 0, u: 0 }, timers = [];
  const hold = {};                       // hold[kind] = a promise the write of that kind waits for; kind: note, batch, mark, upload
  const uploads = [];                    // the answer of each upload call: { id } by default
  const after = (kind, v) => (hold[kind] ? hold[kind].then(() => v) : Promise.resolve(v));
  const db = { doc: (p) => {
    const [col, id] = p.split("/");
    if (col === "batches") return { set: (d) => { if (hold.batchThrow) throw { code: "invalid", message: "sync" }; calls.push(["batch", id, plain(d)]); return after("batch").then(() => { if (hold.batchFail) throw { code: "store_unavailable", message: "batch" }; }); } };
    return { set: (d) => { calls.push(["set", id, plain(d)]); if (hold.noteThrow) throw { code: "invalid", message: "sync" }; return after("note").then(() => { if (hold.noteFail) throw { code: "store_unavailable", message: "note" }; }); },
      update: (d) => { calls.push(["update", id, plain(d)]); return after("mark"); },
      delete: () => { calls.push(["delete", id]); return Promise.resolve(); } };
  } };
  const extra = cut("  var assets = null, freshIds", "  // Decode, shrink to PICS.side") + cut("  // One picture from the file to an uploaded reference", "  // The row under a note field") +
    cut("  // ---- the note box. A picture pasted", "  // \"Keep as a note\"") + cut("  function sendGroup(s)", "  // ---- wake: Send posts") + cut("  function send() {", "  // ---- reads.");
  const el = (k) => ({ get value() { return fields.v; }, set value(x) { fields.v = x; }, get textContent() { return fields[k] || ""; }, set textContent(x) { fields[k] = x; } });
  const ctx = load({ db, enqueue: (k, fn) => Promise.resolve().then(fn), lastDoc: new Map(), wakeMine: new Map(), wakeSeq: 0, noteItem: "", cards: new Map([["c1", {}]]),
    msgs, deleted, uploads, st, hold, Blob, sending: false,
    setTimeout: (fn, ms) => { timers.push({ fn, ms, on: true }); return timers.length; }, clearTimeout: (i) => { if (timers[i - 1]) timers[i - 1].on = false; },
    URL: { createObjectURL: () => "blob:" + (++st.n), revokeObjectURL: (u) => revoked.push(u) },
    showMsg: (m) => msgs.push(m), schedule: () => { st.sched = (st.sched || 0) + 1; }, render: () => {}, ready: () => true, flushAll: () => Promise.resolve([]),
    wakeAnchor: () => Promise.resolve(null), wakeAgent: () => Promise.resolve("none"), sentOutcome: () => {},
    $: (id) => (id === "newnote" ? el("v") : id === "notestate" ? el("state") : el("x")),
    saveResponse: (id, op) => { const r = Object.assign({}, ctx.resp.get(id) || { choice: "", note: "" }); const l = op(ctx.picsOf(r)); if (l.length) r.pics = l; else delete r.pics; ctx.resp.set(id, ctx.coerce("response", r)); return after("resp"); },
    idStamp: () => "S" + (++st.n), nowStamp: () => "T", rid: () => "r", errText: (e) => String((e && e.message) || e) }, extra);
  require("node:vm").runInContext("shrinkPicture = function () { return (hold.shrink || Promise.resolve()).then(function () { return { blob: new Blob(['x']), w: 10, h: 10 }; }); };" +
    "assets = { upload: function () { var u = uploads[st.u++] || {}; return (u.wait || Promise.resolve()).then(function () { return { id: u.id }; }); }, 'delete': function (id) { deleted.push(id); return Promise.resolve(); } };", ctx);
  // fire(ms): run the timers of that length that are still on, as if that much time went by.
  const fire = (ms) => timers.filter((t) => t.on && t.ms === ms).forEach((t) => { t.on = false; t.fn(); });
  return { ctx, calls, msgs, deleted, revoked, fields, hold, uploads, fire, timers, st };
}
const png = { type: "image/png", size: 100 }, tick = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setImmediate(r)); };
const okA = async (name, fn) => { await fn(); console.log("ok " + name); };
const gate = () => { let open; const p = new Promise((r) => { open = r; }); return { p, open }; };
const sets = (calls) => calls.filter((c) => c[0] === "set");
const batchesOf = (calls) => calls.filter((c) => c[0] === "batch").map((c) => c[2]);
const marksOf = (calls) => calls.filter((c) => c[0] === "update");
const box = (ctx) => plain(ctx.boxPics.map((e) => [e.ref ? e.ref.id : "up", !!e.saving]));
const WAIT = 60000;
(async () => {
  await okA("a picture of the note box waits in page memory and writes no document; it counts in Unsent once it is uploaded", async () => {
    const { ctx, calls, uploads, fields } = boxPage();
    const g = gate(); uploads.push({ id: A, wait: g.p });
    ctx.takePictures([png], { kind: "note" }); await tick();
    assert.deepEqual(box(ctx), [["up", false]], "an uploading thumbnail");
    assert.equal(ctx.boxReady().length, 0, "an upload does not count yet");
    g.open(); await tick();
    assert.deepEqual(box(ctx), [[A, false]]);
    assert.equal(ctx.boxReady().length, 1, "it counts in Unsent (see the render line above)");
    assert.equal(calls.length, 0, "no document");
    assert.equal(fields.v, "");
  });
  await okA("the uploads of the note box run outside any queue, side by side", async () => {
    const { ctx, uploads, st } = boxPage();
    const g = gate(); uploads.push({ id: A, wait: g.p }, { id: B });
    ctx.takePictures([png, png], { kind: "note" }); await tick();
    assert.deepEqual(box(ctx), [["up", false], [B, false]], "the second one is in while the first still uploads");
    g.open(); await tick();
    assert.deepEqual(box(ctx), [[A, false], [B, false]]);
  });
  await okA("Add note writes one note with the text and the waiting pictures, then clears the box; a tap while it is on the way does nothing", async () => {
    const { ctx, calls, uploads, fields, hold, revoked, fire } = boxPage();
    uploads.push({ id: A }, { id: B });
    ctx.takePictures([png, png], { kind: "note" }); await tick();
    const g = gate(); hold.note = g.p;
    fields.v = "look"; ctx.addNote(); ctx.addNote(); ctx.addNote(); ctx.addNote(); ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 1, "five fast taps, one note");
    const d = sets(calls)[0][2];
    assert.deepEqual([d.text, d.sent, d.pics.map((x) => x.id)], ["look", false, [A, B]]);
    assert.deepEqual(box(ctx), [[A, true], [B, true]], "the pictures show as saving");
    g.open(); await tick();
    assert.deepEqual([box(ctx), fields.v, fields.state], [[], "", "Added, goes out with the next batch"]);
    assert.equal(revoked.length, 2, "the blobs of the thumbnails are given back");
    ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 1, "an empty box adds nothing");
    fire(WAIT); await tick();
    assert.equal(fields.state, "Added, goes out with the next batch", "the time limit of a write that ended is off");
  });
  await okA("pictures alone make a note; text typed while the note is on the way stays in the box", async () => {
    const { ctx, calls, uploads, fields, hold } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    const g = gate(); hold.note = g.p;
    ctx.addNote(); await tick();
    fields.v = "typed meanwhile"; g.open(); await tick();
    assert.deepEqual([sets(calls)[0][2].text, sets(calls)[0][2].pics.length], ["", 1]);
    assert.equal(fields.v, "typed meanwhile");
  });
  await okA("a text-only note keeps the code of main: each tap while its write is on the way writes a note", async () => {
    const { ctx, calls, fields, hold } = boxPage();
    const g = gate(); hold.note = g.p;
    fields.v = "five"; for (let i = 0; i < 5; i++) ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 5);
    assert.ok(sets(calls).every((c) => c[2].text === "five" && !("pics" in c[2])));
    g.open(); await tick();
    assert.equal(fields.v, "");
  });
  await okA("Add note with only a picture that still uploads writes nothing and says why", async () => {
    const { ctx, calls, uploads, fields } = boxPage();
    uploads.push({ id: A, wait: new Promise(() => {}) }); ctx.takePictures([png], { kind: "note" }); await tick();
    ctx.addNote(); await tick();
    assert.equal(calls.length, 0);
    assert.equal(fields.state, "A picture is still uploading. Press Add note when it shows.");
  });
  await okA("a failed write of the box note gives the pictures back to the box, also a write that throws at once", async () => {
    for (const k of ["noteFail", "noteThrow"]) {
      const { ctx, calls, uploads, fields, hold } = boxPage();
      uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
      hold[k] = true; fields.v = "t"; ctx.addNote(); await tick();
      assert.deepEqual(box(ctx), [[A, false]], k);
      assert.match(fields.state, /^Not saved: /);
      assert.equal(ctx.boxFlight, null);
      hold[k] = false; ctx.addNote(); await tick();
      assert.equal(sets(calls).length, 2, "the next tap writes again");
    }
  });
  await okA("Send with waiting pictures writes their note first and the batch carries it, also before any snapshot", async () => {
    const { ctx, calls, uploads, fields } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    fields.v = "with the picture";
    ctx.send(); await tick();
    const id = sets(calls)[0][1];
    const b = batchesOf(calls);
    assert.equal(b.length, 1);
    assert.deepEqual(plain(b[0].noteIds), [id]);
    assert.deepEqual(plain(b[0].notes[id]), { text: "with the picture", item: "", pics: [ref(A, { w: 10, h: 10, bytes: 1 })] });
    assert.deepEqual(marksOf(calls).map((c) => c[1]), [id], "the note that the batch holds is marked");
    assert.equal(ctx.freshIds.has(A), false, "a sent picture is not fresh any more");
    assert.deepEqual([box(ctx), fields.v, fields.state], [[], "", ""]);
  });
  await okA("Send with the box note in the snapshot already carries it once", async () => {
    const { ctx, calls, uploads, hold } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    const g = gate(); hold.note = g.p;
    ctx.send(); await tick();
    const d = sets(calls)[0][2]; ctx.notes.set(d.id, ctx.coerce("note", d));   // the snapshot came before the write answered
    g.open(); await tick();
    assert.deepEqual(plain(batchesOf(calls)[0].noteIds), [d.id]);
  });
  await okA("Send with only typed text in the box is the Send of main: the text stays in the box and no note is written", async () => {
    const { ctx, calls, fields } = boxPage();
    ctx.notes.set("n1", ctx.coerce("note", { id: "n1", text: "older note" }));
    fields.v = "typed, not added";
    ctx.send(); await tick();
    assert.equal(sets(calls).length, 0);
    assert.deepEqual(plain(batchesOf(calls)[0].noteIds), ["n1"]);
    assert.equal(fields.v, "typed, not added");
  });
  await okA("Send during an Add note of pictures waits for that note and carries it; it writes no second note", async () => {
    const { ctx, calls, uploads, hold } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    const g = gate(); hold.note = g.p;
    ctx.addNote(); await tick();
    ctx.send(); await tick();
    assert.equal(batchesOf(calls).length, 0, "the Send waits for the note");
    g.open(); await tick();
    assert.equal(sets(calls).length, 1);
    assert.deepEqual(plain(batchesOf(calls)[0].noteIds), [sets(calls)[0][1]]);
  });
  await okA("Send with an upload in flight does not wait for it: the picture stays in the box with its line", async () => {
    const { ctx, calls, uploads } = boxPage();
    const g = gate(); uploads.push({ id: A }, { id: B, wait: g.p });
    ctx.takePictures([png], { kind: "note" }); await tick();
    ctx.takePictures([png], { kind: "note" }); await tick();
    ctx.send(); await tick();
    assert.deepEqual(Object.values(batchesOf(calls)[0].notes).map((n) => n.pics.map((p) => p.id)), [[A]]);
    assert.deepEqual(box(ctx), [["up", false]]);
    g.open(); await tick();
    assert.deepEqual(box(ctx), [[B, false]], "it waits for the next Add note or Send");
    assert.equal(ctx.freshIds.has(B), true);
  });
  await okA("a hung upload blocks neither Add note nor Send", async () => {
    const { ctx, calls, uploads, fields } = boxPage();
    uploads.push({ id: A, wait: new Promise(() => {}) });
    ctx.takePictures([png], { kind: "note" }); await tick();
    fields.v = "text"; ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 1);
    ctx.notes.set(sets(calls)[0][1], ctx.coerce("note", sets(calls)[0][2]));
    ctx.send(); await tick();
    assert.equal(batchesOf(calls).length, 1);
    assert.deepEqual(box(ctx), [["up", false]]);
  });
  await okA("an upload past the time limit is dropped with a message in words; its late file is deleted", async () => {
    const { ctx, uploads, deleted, fire } = boxPage();
    const g = gate(); uploads.push({ id: A, wait: g.p });
    ctx.takePictures([png], { kind: "note" }); await tick();
    fire(WAIT); await tick();
    assert.deepEqual(box(ctx), []);
    assert.equal(ctx.picMsgs.note, "The picture did not upload within 60 seconds, so it was dropped. Add it again.");
    g.open(); await tick();
    assert.deepEqual([deleted, box(ctx)], [[A], []], "the late upload is deleted and does not come back");
  });
  await okA("a picture removed or out of time before its upload starts is never uploaded", async () => {
    for (const how of ["remove", "time"]) {
      const { ctx, uploads, hold, fire, st } = boxPage();
      const g = gate(); hold.shrink = g.p; uploads.push({ id: A });
      ctx.takePictures([png], { kind: "note" }); await tick();
      if (how === "remove") ctx.removeBoxPicture(ctx.boxPics[0]); else fire(WAIT);
      g.open(); await tick();
      assert.deepEqual([st.u, box(ctx)], [0, []], how);
    }
  });
  await okA("an upload within the limit stops its timer", async () => {
    const { ctx, uploads, fire, timers } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    assert.equal(timers.filter((t) => t.on).length, 0, "no timer left");
    fire(WAIT); await tick();
    assert.deepEqual([box(ctx), ctx.picMsgs.note || ""], [[[A, false]], ""]);
  });
  await okA("a card picture has the same limit: its chain goes on, and Send of other items does not wait for it", async () => {
    const { ctx, calls, uploads, deleted, fire } = boxPage();
    ctx.notes.set("n1", ctx.coerce("note", { id: "n1", text: "other" }));
    const g = gate(); uploads.push({ id: A, wait: g.p }, { id: B });
    ctx.takePictures([png], { kind: "card", id: "c1" }); await tick();
    assert.equal(ctx.picBusy["card:c1"], true);
    ctx.send(); await tick();
    assert.equal(batchesOf(calls).length, 1, "Send goes out while the card picture uploads");
    fire(WAIT); await tick();
    assert.match(ctx.picMsgs["card:c1"], /did not upload within 60 seconds/);
    assert.equal(ctx.picBusy["card:c1"], false);
    ctx.takePictures([png], { kind: "card", id: "c1" }); await tick();
    assert.deepEqual(plain(ctx.picsOf(ctx.resp.get("c1")).map((p) => p.id)), [B], "the chain of the card goes on");
    g.open(); await tick();
    assert.deepEqual(deleted, [A]);
  });
  await okA("an id that the page refuses: the uploaded file is deleted and the refusal shows; no assets says why in plain words", async () => {
    const { ctx, msgs, deleted, uploads } = boxPage();
    uploads.push({ id: "../x" }); await ctx.takeBoxPicture(png);
    assert.deepEqual([deleted, box(ctx)], [["../x"], []]);
    assert.match(ctx.picMsgs.note, /does not accept/);
    ctx.assets = null; await ctx.takeBoxPicture(png);
    assert.match(msgs[0], /not available here yet, or not for you/);
    assert.match(msgs[0], /loading them, which can take a minute/);
    assert.match(msgs[0], /not be allowed to upload/);
  });
  await okA("Remove of a waiting picture deletes its file; Remove while it uploads deletes the file when the upload ends", async () => {
    const { ctx, uploads, deleted, revoked } = boxPage();
    const g = gate(); uploads.push({ id: A }, { id: B, wait: g.p });
    ctx.takePictures([png, png], { kind: "note" }); await tick();
    ctx.removeBoxPicture(ctx.boxPics[0]);
    assert.deepEqual([deleted, revoked.length], [[A], 1]);
    ctx.removeBoxPicture(ctx.boxPics[0]);
    assert.deepEqual(box(ctx), []);
    g.open(); await tick();
    assert.deepEqual([deleted, box(ctx)], [[A, B], []]);
  });
  await okA("the note box takes 3 pictures; pictures in a note write on the way do not count", async () => {
    const { ctx, calls, uploads, hold } = boxPage();
    uploads.push({ id: A }, { id: B }, { id: C }, { id: D4 });
    ctx.takePictures([png, png, png, png], { kind: "note" }); await tick();
    assert.equal(ctx.boxPics.length, 3);
    assert.match(ctx.picMsgs.note, /At most 3 pictures/);
    hold.note = new Promise(() => {}); ctx.addNote(); await tick();
    ctx.takePictures([png], { kind: "note" }); await tick();
    assert.deepEqual(box(ctx).map((x) => x[1]), [true, true, true, false]);
  });
  await okA("a hung note write: Add note and Send work again after the time limit; the pictures of that write stay as saving", async () => {
    const { ctx, calls, uploads, hold, fire, fields } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    hold.note = new Promise(() => {});
    ctx.send(); await tick();
    assert.equal(batchesOf(calls).length, 0);
    ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 1, "the tap while the note is on the way does nothing");
    fire(WAIT); await tick();
    assert.match(fields.state, /^Still saving after 60 seconds/);
    assert.equal(ctx.boxFlight, null);
    assert.equal(batchesOf(calls).length, 0, "nothing else to send: no empty batch");
    assert.equal(ctx.sending, false, "Send is free again");
    assert.deepEqual(box(ctx), [[A, true]]);
    hold.note = null; fields.v = "after"; ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 2, "Add note works again");
    assert.equal("pics" in sets(calls)[1][2], false, "the pictures of the hung write are not written twice");
  });
  await okA("a box note write that settles after the time limit redraws the page, whether it succeeds or fails", async () => {
    for (const fail of [false, true]) {
      const { ctx, uploads, hold, fire, fields, st } = boxPage();
      uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
      const g = gate(); hold.note = g.p; fields.v = "t";
      ctx.addNote(); await tick();
      fire(WAIT); await tick();
      assert.equal(ctx.boxFlight, null);
      const before = st.sched;
      hold.noteFail = fail; g.open(); await tick();
      assert.ok(st.sched > before, "schedule() ran when the write settled, fail " + fail);
      assert.deepEqual(box(ctx), fail ? [[A, false]] : [], "fail " + fail);
    }
  });
  await okA("Add note while a box note write is on the way writes nothing and says so in one line; the typed text stays", async () => {
    const { ctx, calls, uploads, hold, fields } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "note" }); await tick();
    const g = gate(); hold.note = g.p; fields.v = "look";
    ctx.addNote(); await tick();
    assert.equal(fields.state, "Saving");
    fields.v = "look and more";
    ctx.addNote(); await tick();
    assert.equal(sets(calls).length, 1, "no second note");
    assert.equal(fields.state, "A note with pictures is still saving. Press Add note again when it shows.");
    assert.equal(fields.v, "look and more", "the typed text stays as it is");
    g.open(); await tick();
    assert.deepEqual([fields.v, fields.state], ["look and more", "Added, goes out with the next batch"], "as on main: the box is cleared only when it holds the written text");
    ctx.addNote(); await tick();
    assert.deepEqual(sets(calls).map((c) => c[2].text), ["look", "look and more"]);
  });
  await okA("Remove of a written note deletes its files only while they are fresh and no batch holds the note", async () => {
    const { ctx, calls, uploads, deleted } = boxPage();
    uploads.push({ id: A }, { id: B }, { id: C });
    ctx.takePictures([png], { kind: "note" }); await tick(); ctx.addNote(); await tick();
    const n1 = sets(calls)[0][2]; ctx.notes.set(n1.id, ctx.coerce("note", n1));
    ctx.removeNote(n1.id); await tick();
    assert.deepEqual(deleted, [A], "this page uploaded it and no batch holds the note");
    ctx.takePictures([png], { kind: "note" }); await tick(); ctx.addNote(); await tick();
    const n2 = sets(calls)[1][2]; ctx.notes.set(n2.id, ctx.coerce("note", n2));
    ctx.batches.set("bx", ctx.coerce("batch", { id: "bx", noteIds: [n2.id] }));   // another device sent it
    ctx.removeNote(n2.id); await tick();
    assert.deepEqual(deleted, [A], "a batch holds it: the file stays");
    ctx.takePictures([png], { kind: "note" }); await tick(); ctx.send(); await tick();
    const n3 = sets(calls)[2][2]; ctx.notes.set(n3.id, ctx.coerce("note", Object.assign({}, n3, { sent: false })));
    ctx.batches.clear(); ctx.removeNote(n3.id); await tick();
    assert.deepEqual(deleted, [A], "a Send of this page carried it: the file stays");
  });
  await okA("a failed batch write makes the pictures fresh again, also a write that throws at once; a picture removed meanwhile loses its file", async () => {
    for (const k of ["batchFail", "batchThrow"]) {
      const { ctx, calls, uploads, deleted, hold } = boxPage();
      uploads.push({ id: A }, { id: C });
      ctx.takePictures([png], { kind: "card", id: "c1" }); await tick();
      ctx.takePictures([png], { kind: "note" }); await tick();
      ctx.items.set("c1", ctx.coerce("item", { id: "c1", title: "c", options: ["Yes"], status: "open" }));
      const g = gate(); hold.batch = g.p; hold[k] = true;
      ctx.send(); await tick();
      if (k === "batchFail") {
        assert.ok(!ctx.freshIds.has(A) && !ctx.freshIds.has(C), "cleared while the batch is on the way");
        ctx.resp.set("c1", ctx.coerce("response", { choice: "" }));   // the card picture was removed meanwhile
      }
      g.open(); await tick();
      assert.ok(ctx.freshIds.has(C), k + ": fresh again");
      if (k === "batchFail") { assert.deepEqual(deleted, [A], "the removed card picture is in no batch: its file goes"); assert.match(ctx.msgs.join(), /Send failed, nothing went out/); }
      else assert.ok(ctx.freshIds.has(A));
      assert.equal(marksOf(calls).length, 0);
    }
  });
  await okA("a thumbnail that goes gives its blob back: a card picture removed on another device", async () => {
    const { ctx, uploads, revoked } = boxPage();
    uploads.push({ id: A }); ctx.takePictures([png], { kind: "card", id: "c1" }); await tick();
    assert.equal(ctx.blobUrls.has(A), true);
    ctx.blobSweep(); assert.equal(revoked.length, 0, "a picture in use keeps its blob");
    ctx.resp.set("c1", ctx.coerce("response", { choice: "" }));
    ctx.blobSweep();
    assert.deepEqual([revoked.length, ctx.blobUrls.has(A)], [1, false]);
    const code = fs.readFileSync(pageFile, "utf8");
    assert.ok(code.includes("    $(\"npic\").hidden = notePic.row.hidden;\n    blobSweep();\n"), "every render of the notes sweeps");
  });
  await okA("the Remove control of a picture tells in words, only for a sent answer, that the answer becomes unsent", async () => {
    const code = fs.readFileSync(pageFile, "utf8");
    assert.ok(code.includes('"aria-label": "Remove " + name.toLowerCase() + (sentAns ? ". The answer becomes unsent and goes out again without it." : "")'));
    assert.ok(code.includes("rr = resp.get(t.id), list = picsOf(rr), busy = !!picBusy[k], sentAns = !!(rr && rr.sent);"));
    assert.ok(code.includes('title: sentAns ? "This answer was sent. Removing the picture makes it unsent: it goes out again, without this picture." : null'));
  });
})().catch((e) => { console.error(e); process.exit(1); });
