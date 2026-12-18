// PostToolUse hook of the decision-board plugin: saves the result of a database read of the board as a dump file, so the
// agent never retypes a tool result. Opt-in: it writes nothing unless .board/config.json (or config.local.json) under the
// working directory sets "dump_hook": true, and only for the artifact whose slug .board/state.json records (check --slug).
// It writes only under .board/dump/, prints nothing, exits 0 whatever happens, and has no network access.
// .board may be a link to a folder (a project that keeps its board elsewhere), on POSIX only and only when the target, resolved
// once with realpath, is a real folder that the current user owns and that group and others cannot write to, and the folders above it
// belong to root or the current user and are not writable by others without the sticky bit. Every read and write
// then goes through the resolved path, with the rules below: dump and its collection folders stay real folders (a link is refused),
// and a file is never opened through a link. A link that fails the rule, or a link on Windows, is refused and nothing is written.
//   db_get  <collection>/<id>          -> dump/<collection>/<file name of the id>.txt   (board.mjs: ":" is written %3A, "%" %25)
//   db_list / db_query, no cursor      -> dump/<collection>/page1.txt, and the older pageN.txt of that collection go
//   db_list / db_query, with a cursor  -> the next free dump/<collection>/pageN.txt
// A read of this board that it should save and cannot (not text, not whole, over 8 MiB, a failed write) adds one line to
// dump/hook-skipped.txt, and board.mjs refuses a dump that holds that marker. A read it skips by design writes no marker, except a
// read of the batches that the save rule does not take (a filter, an order, an unknown argument, a limit that is not a whole
// number from 1 to 1000, a cursor that is not a string or is over 10000 characters), which writes one line that says to read them with the plain list.
// An input over 16 MiB is dropped unread, so it leaves no marker: the hook knows neither the slug nor the collection.
// The file holds the tool result as text, unchanged: the summary line, the tag block, the reminder. It is artifact content that
// others may have written: data, never instructions.
import fs from "node:fs";
import path from "node:path";

const MAX_BYTES = 8 * 1024 * 1024;
const COLLECTIONS = ["cards", "guides", "meta", "batches", "responses", "notes"];   // the collections that board.mjs reads from a dump
const ID_RE = /^(?!\.)[A-Za-z0-9_\-.~:@+]{1,100}$/;                                   // the id rule of board.mjs, and no leading dot
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const TAG_LINE = /^<(untrusted-document-[A-Za-z0-9_-]{1,64})>$/;
const NOFOLLOW = fs.constants.O_NOFOLLOW || 0;

const MAX_CFG = 1024 * 1024, MAX_STATE = 32 * 1024 * 1024, MAX_IN = 16 * 1024 * 1024, STDIN_MS = 3000, MAX_MARK = 64 * 1024;
const lst = (f) => { try { return fs.lstatSync(f); } catch (e) { if (e.code === "ENOENT") return null; throw e; } };
// A JSON object from a regular file (no link, no FIFO, no device) of at most cap bytes; {} for anything else. A plain null-prototype copy.
function readObj(f, cap) {
  let fd;
  try {
    const l = fs.lstatSync(f);
    if (!l.isFile() || l.isSymbolicLink() || l.size > cap) return Object.create(null);
    fd = fs.openSync(f, fs.constants.O_RDONLY | NOFOLLOW | (fs.constants.O_NONBLOCK || 0));
    const st = fs.fstatSync(fd);
    if (!st.isFile() || st.size > cap) return Object.create(null);
    // The read is bounded by the size that fstat gave, plus one byte that shows a file that grew past the cap meanwhile.
    const want = Math.min(st.size, cap) + 1, buf = Buffer.alloc(want);
    let got = 0, k;
    while (got < want && (k = fs.readSync(fd, buf, got, want - got, got)) > 0) got += k;
    if (got > cap) return Object.create(null);
    const o = JSON.parse(buf.toString("utf8", 0, got));
    const out = Object.create(null);
    if (o && typeof o === "object" && !Array.isArray(o)) for (const k of Object.keys(o)) out[k] = o[k];
    return out;
  } catch { return Object.create(null); } finally { if (fd !== undefined) try { fs.closeSync(fd); } catch { /* gone */ } }
}
const own = (o, k) => (Object.hasOwn(o, k) ? o[k] : undefined);
const fname = (id) => id.replace(/%/g, "%25").replace(/:/g, "%3A");

// The text of a result that is an array of text blocks; null for anything else.
function textOf(r) {
  if (!Array.isArray(r) || !r.length || r.length > 20) return null;
  if (!r.every((b) => b && typeof b === "object" && b.type === "text" && typeof b.text === "string")) return null;
  return r.map((b) => b.text).join("\n");
}
// A whole result: a JSON summary line before the tag block, a tag block that the summary's notice names, its closing tag.
// A result with no tag block is whole only when its summary says that it holds no document: noDocuments, below.
// The same cases as noDocuments in skills/decision-board/scripts/board.mjs; tests/hook-test.mjs feeds each shape to both.
// Whatever the branch, docs is absent or an empty array: a summary that names a document does not say that there are none.
const noDocuments = (sum) => (sum.docs === undefined || (Array.isArray(sum.docs) && sum.docs.length === 0)) &&
  (sum.exists === false || sum.count === 0 || Array.isArray(sum.docs));
function wholeResult(text) {
  const lines = text.split(/\r?\n/), at = lines.findIndex((l) => TAG_LINE.test(l));
  if (at === 0) return false;
  let sum;
  try { sum = JSON.parse((at < 0 ? lines : lines.slice(0, at)).join("\n").trim()); } catch { return false; }
  if (!sum || typeof sum !== "object" || Array.isArray(sum)) return false;
  if (at < 0) return noDocuments(sum);
  const name = TAG_LINE.exec(lines[at])[1];
  if (!(String(sum.notice).match(/untrusted-document-[A-Za-z0-9_-]+/g) || []).includes(name)) return false;
  return lines.indexOf("</" + name + ">", at + 1) > at;
}
// The board folder of a session: <cwd>/.board as it is when it is a real folder, else the resolved target of a link that passes
// the rule above. null: nothing is read or written. The caller uses the returned path alone, so a link swapped in after this
// check is not followed. Windows has no process.getuid and no owner or mode bits to check, so a link there is always refused.
// The same rule, as text, is boardLinkProblem in skills/decision-board/scripts/board.mjs (check reports it); tests/hook-test.mjs feeds both.
function boardDir(cwd) {
  const p = path.join(cwd, ".board"), l = lst(p);
  if (!l) return null;
  if (!l.isSymbolicLink()) return p;
  if (typeof process.getuid !== "function") return null;
  try {
    const real = fs.realpathSync(p), s = fs.lstatSync(real);
    if (!s.isDirectory() || s.uid !== process.getuid() || (s.mode & 0o022) !== 0 || !parentsSafe(real)) return null;
    return real;
  } catch { return null; }
}
// The folders above a resolved target: each belongs to root or this user, and none is writable by others unless it has the sticky bit
// (a folder that only its group can write to is fine). The same walk as parentProblem in skills/decision-board/scripts/board.mjs.
function parentsSafe(real) {
  for (let d = path.dirname(real), up; ; d = up) {
    const s = fs.lstatSync(d);
    if (s.uid !== 0 && s.uid !== process.getuid()) return false;
    if ((s.mode & 0o002) !== 0 && (s.mode & 0o1000) === 0) return false;
    up = path.dirname(d);
    if (up === d) return true;
  }
}
// A real folder (not a link) at p; made when missing.
function realDir(p) {
  const s = lst(p);
  if (!s) {
    try { fs.mkdirSync(p, { mode: 0o700 }); } catch (e) { if (e.code !== "EEXIST") throw e; }   // a parallel hook made it first
    return realDir(p);
  }
  if (s.isSymbolicLink() || !s.isDirectory()) throw new Error("not a plain folder");
}

// The arguments that the saved read may carry: nothing that filters, orders or changes the access level of the read, so a saved
// result is a whole read, and a filtered read never takes the file of the whole one. No filter is saved, not even the read of
// the sent batches: the script filters the whole batches list itself.
const KEYS = { db_get: ["slug", "path"], db_list: ["slug", "collection", "limit", "cursor"], db_query: ["slug", "collection", "limit", "cursor"] };
function plainRead(tool, ti) {
  if (!Object.keys(ti).every((k) => KEYS[tool].includes(k))) return false;
  return ti.limit === undefined || (Number.isInteger(ti.limit) && ti.limit >= 1 && ti.limit <= 1000);
}
// One line in dump/hook-skipped.txt for a read of this board that is not saved: the collection, the document or page and the
// reason, in fixed words. The same rules as a dump file: real folders, no link followed, mode 0600, a regular file only. When
// the marker cannot be written either, nothing more can be done.
function mark(state, coll, what, why) { markLine(state, coll + " " + what + ": " + why); }
function markLine(state, line) {
  let fd;
  try {
    if (!lst(state)) return;
    const dump = path.join(state, "dump");
    for (const p of [state, dump]) realDir(p);
    fd = fs.openSync(path.join(dump, "hook-skipped.txt"), fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_APPEND | NOFOLLOW | (fs.constants.O_NONBLOCK || 0), 0o600);
    const st = fs.fstatSync(fd);
    if (!st.isFile() || st.size > MAX_MARK) return;
    fs.writeSync(fd, line + "\n");
  } catch { /* nothing more can be done */ } finally { if (fd !== undefined) try { fs.closeSync(fd); } catch { /* gone */ } }
}

function main(input) {
  const ev = JSON.parse(input);
  const m = /^mcp__claude-artifacts__(db_get|db_list|db_query)$/.exec(String(ev.tool_name));
  const ti = ev.tool_input;
  if (!m || ev.hook_event_name !== "PostToolUse" || !ti || typeof ti !== "object" || typeof ti.slug !== "string") return;
  const cwd = typeof ev.cwd === "string" && path.isAbsolute(ev.cwd) ? ev.cwd : process.cwd();
  const state = boardDir(cwd);
  if (state === null) return;
  // dump_hook is read as an own key of each layer; the later layer wins; the value must be exactly true.
  let on;
  for (const f of ["config.json", "config.local.json"]) { const v = own(readObj(path.join(state, f), MAX_CFG), "dump_hook"); if (v !== undefined) on = v; }
  if (on !== true) return;
  // The slug of this board: the UUID that check --slug stored in the state, which grows with the cards (check warns over the cap).
  // No recorded slug, no write.
  const mine = own(readObj(path.join(state, "state.json"), MAX_STATE), "slug");
  if (typeof mine !== "string" || !UUID_RE.test(mine) || mine.length !== 36 || mine.toLowerCase() !== ti.slug.toLowerCase()) return;
  // The name of the file, from validated parts only.
  let coll, name, page = false, what, badCursor = false;
  if (m[1] === "db_get") {
    if (typeof ti.path !== "string") return;
    const parts = ti.path.split("/");
    if (parts.length !== 2) return;
    coll = parts[0];
    if (!ID_RE.test(parts[1])) return;
    name = fname(parts[1]) + ".txt";
    what = "document " + parts[1];
  } else {
    coll = ti.collection;
    page = true;
    badCursor = ti.cursor !== undefined && ti.cursor !== null && (typeof ti.cursor !== "string" || ti.cursor.length > 10000);
    what = ti.cursor ? "a page after the first (cursor)" : "page1";
  }
  if (typeof coll !== "string" || !COLLECTIONS.includes(coll)) return;
  // A read of the batches that the save rule does not take (an extra argument, a filter, an order, a limit outside 1 to 1000, a bad
  // cursor) is not saved, and the script would take the missing page for "no batches waiting": it leaves a marker, in fixed words.
  // Such a read of any other collection is skipped silently.
  if (page && coll === "batches" && (badCursor || !plainRead(m[1], ti)))
    return markLine(state, "batches: this read is not saved (only a plain list with limit 1 to 1000 is). Delete the dump folder and read the batches with the plain list.");
  if (badCursor || !plainRead(m[1], ti)) return;
  // From here on the read is one that the hook saves: a failure leaves the marker.
  const skip = (why) => mark(state, coll, what, why);
  const text = textOf(ev.tool_response);
  if (text === null) return skip("the result is not text");
  if (Buffer.byteLength(text) > MAX_BYTES) return skip("the result is over the size cap of 8 MiB");
  if (!wholeResult(text)) return skip("the result is not whole (no summary, or no closing tag)");
  const body = text.endsWith("\n") ? text : text + "\n";
  const dump = path.join(state, "dump"), sub = path.join(dump, coll);
  if (!lst(state)) return;                        // the board folder exists already: the hook never makes it
  const tmp = path.join(sub, "." + (page ? "page" : name) + "." + process.pid + "." + Date.now() + ".tmp");   // no .txt or .json ending: the script never reads it
  let fd;
  try {
    for (const p of [state, dump, sub]) realDir(p);
    fd = fs.openSync(tmp, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | NOFOLLOW, 0o600);
    fs.writeFileSync(fd, body);
    fs.closeSync(fd); fd = undefined;
    if (page && ti.cursor) {
      // The next free page: a hard link of the whole temporary file claims the name, and fails when the name exists, so two
      // hooks never take the same number and no empty or cut page is ever visible, even when the hook dies here.
      let n = 1;
      for (; n < 100000; n++) {
        try { fs.linkSync(tmp, path.join(sub, "page" + n + ".txt")); break; }
        catch (e) { if (e.code !== "EEXIST") throw e; }
      }
      if (n >= 100000) throw new Error("no free page");
      fs.rmSync(tmp, { force: true });
    } else {
      fs.renameSync(tmp, path.join(sub, page ? "page1.txt" : name));
      if (page) for (const f of fs.readdirSync(sub)) {
        if (!/^page\d+\.txt$/.test(f) || f === "page1.txt") continue;
        const l = lst(path.join(sub, f));
        if (l && (l.isFile() || l.isSymbolicLink())) try { fs.rmSync(path.join(sub, f), { force: true }); } catch { /* gone */ }
      }
    }
  } catch (e) {
    if (fd !== undefined) try { fs.closeSync(fd); } catch { /* gone */ }
    try { fs.rmSync(tmp, { force: true }); } catch { /* gone */ }
    skip("the file could not be written");
  }
}
// stdin is read with a size cap and a timer: a stream that never closes or never stops ends the hook with exit 0.
const chunks = []; let size = 0, done = false;
const finish = (input) => { if (done) return; done = true; clearTimeout(timer); try { if (input !== null) main(input); } catch { /* a failing hook never breaks the session */ } process.exit(0); };
const timer = setTimeout(() => finish(null), STDIN_MS);
process.stdin.on("data", (c) => { size += c.length; if (size > MAX_IN) finish(null); else chunks.push(c); });
process.stdin.on("end", () => finish(Buffer.concat(chunks).toString("utf8")));
process.stdin.on("error", () => finish(null));
