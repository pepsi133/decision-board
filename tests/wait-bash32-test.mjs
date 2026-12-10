// Test of skills/decision-board/assets/wait.sh under bash 3.x, the bash that macOS ships at /bin/bash.
// Run from the plugin root: node tests/wait-bash32-test.mjs. Needs a bash 3.x: /bin/bash on macOS, or the path in
// BOARD_TEST_BASH3, or a bash 3.x first on PATH. Where none is found (a Linux machine) it prints "skipped" and exits 0, unless
// BOARD_TEST_BASH3_REQUIRED is set: then it fails.
// bash 3.2 reads a quote inside ${var//pattern/replacement} differently from bash 5, so wait.sh builds the quoted
// path of its own command from variables, and the line that it prints must be the same on both.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { makeTmp, removeTmp } from "./_tmp.mjs";

const WAIT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..", "skills", "decision-board", "assets", "wait.sh");
const major = (bash) => {
  const r = spawnSync(bash, ["-c", "echo $BASH_VERSINFO"], { encoding: "utf8" });
  return r.status === 0 ? Number(r.stdout.trim()) : NaN;
};
const onPath = (process.env.PATH || "").split(path.delimiter).filter(Boolean).map((d) => path.join(d, "bash"));
const bash = [process.env.BOARD_TEST_BASH3, "/bin/bash", ...onPath].filter((b) => b && fs.existsSync(b)).find((b) => major(b) === 3);
if (!bash) {
  if (process.env.BOARD_TEST_BASH3_REQUIRED) {
    console.error("FAIL: BOARD_TEST_BASH3_REQUIRED is set and no bash 3.x was found");
    process.exit(1);
  }
  console.log("skipped: this test needs bash 3.x (the /bin/bash of macOS, or BOARD_TEST_BASH3), and none was found");
  process.exit(0);
}

const tmp = makeTmp("wait-bash32-");
let n = 0;
function ok(name, fn) { fn(); n++; console.log("ok " + n + " " + name); }
const wait = (script, seconds, cap) => spawnSync(bash, [script, seconds], { encoding: "utf8", env: Object.assign({}, process.env, { BOARD_WAIT_CAP: cap }) });

ok("bash 3.x: a path with a quote, a space and $(...) is printed as one single-quoted word, each quote as '\\''", () => {
  const dir = path.join(tmp, "it's a \$(touch PWNED) dir"), script = path.join(dir, "wait.sh");
  fs.mkdirSync(dir);
  fs.copyFileSync(WAIT, script);
  const r = wait(script, "2", "1");
  const sq = "'" + script.replace(/'/g, "'\\''") + "'";
  assert.deepEqual([r.status, r.stdout], [0, `wait paused: run bash ${sq} 1 again\n`], r.stderr);
  const again = spawnSync(bash, ["-c", "printf '%s\\n' " + r.stdout.replace(/^wait paused: run bash /, "").replace(/ 1 again\n$/, "")], { encoding: "utf8", cwd: tmp });
  assert.equal(again.stdout, script + "\n", "the shell reads the printed word back as the path");
  assert.ok(!fs.existsSync(path.join(tmp, "PWNED")) && !fs.existsSync(path.join(dir, "PWNED")), "nothing ran");
});
ok("bash 3.x: a number with a leading zero is a decimal number, and a wait that is not over the cap ends", () => {
  assert.deepEqual([wait(WAIT, "08", "1").stdout, wait(WAIT, "01", "09").stdout], ["wait paused: run bash '" + WAIT + "' 7 again\n", "wait ended\n"]);
});
ok("bash 3.x: a bad number is refused with status 2", () => {
  for (const [s, cap] of [["x", "1"], ["1234567890", "1"], ["1", "000"]]) assert.equal(wait(WAIT, s, cap).status, 2, s + " " + cap);
});
removeTmp(tmp);
console.log(`${n} tests passed`);
