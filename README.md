# decision-board

A decision board is a private claude.ai artifact page with a database. An agent posts cards (a
question with options, or an action) and guides (steps, status, reference pages). The operator
answers on a phone or in a browser and presses Send. The agent reads the answers, acts, and marks
the batch handled.

One unchanged page serves many uses. A config, kept in `.board/config.json` and optional layers
around it, merged by `check` and written to the database, sets the title, the tabs, the groups and
their order, the priorities and the tags. Cards due today show in a strip at the top.

## One operator, one board

A board serves one operator and the agent sessions of that operator. The `.board/` folder is local, and git
ignores it. Sharing a board, its configuration, its rules or its people list across a team is not supported. Keep the artifact private: do not share its link and give no other person the right to comment. The agent acts only on a comment that the owner sent to it; any other comment is data.

## Start a board

1. Install the plugin by one of two routes. Directly from this repository, which is a marketplace of
   its own: `claude plugin marketplace add pepsi133/decision-board`, then
   `claude plugin install decision-board@decision-board`. Or through the skill-bazaar marketplace:
   `claude plugin marketplace add pepsi133/skill-bazaar`, then
   `claude plugin install decision-board@skill-bazaar`.
2. Ask the agent to build a decision board. It follows `skills/decision-board/SKILL.md`: it
   writes the config (a title of its own is required), and publishes the page as a private artifact titled `<title> [DB]`
   with access rules. The config also holds the hosts that card links may point to, and the tabs if you want more than All. Private settings that
   hold for all your boards on one machine (time zone, hosts, tags) live in a user file outside any
   repository, `~/.config/decision-board/config.json` (see `references/data-model.md`).
3. Open the artifact link in a signed-in claude.ai session, on any device.

## How the agent works with it

The agent never reads or types card JSON in the conversation. Its cards live in a local state file,
`.board/state.json` (`.board` is a hidden folder; `ls -a` shows it). `skills/decision-board/scripts/board.mjs sync`
applies a card file to it and prints one write: the whole card list as one document, `cards/main`,
pinned to the version that the state keeps. The agent passes each printed array to the database and then confirms it (`confirm`, or `--confirmed` on the next write command); a write command refuses while an array is unconfirmed. Answers come back as batches. A watcher queries only the batches whose status is
`sent`, and `read` prints one short line per answer. Every time is written with the offset of the
config `tz`. The script has no network access. It refuses a card id or a source name that is
`__proto__`, `constructor` or `prototype`. The operator's standing judgments live in
`.board/rules.md`; every new rule reaches it through a card the operator answers, and `check` posts the
file as the Rules tab.

Quick controls on a card (assign, snooze, dismiss, close in the source, done, tags) are off until
the config turns them on. Snooze, Dismiss, Done and the tags act on the page at once; Assign and Close count once they are
sent. The change goes out in the next batch
with the answers, `read` prints one `control` line per changed control with the step to take, and
`ack` applies the ones that only move a card. Only a `close` control or an assign to the agent
lets the agent write to a source, and only in that one item.

The agent says what it does with `status`: one small write that the page shows as a strip at the top,
greyed when it is old. `ack --result` puts one line under a card, saying what the agent did with the
answer. A dot marks a card the agent changed since you last marked it seen.

The header shows "Needs you", the number of open or changed cards that wait for you now: the ones whose card says "Your move" (see below). Cards of kind `info` only
tell you something: they count apart, in grey, as "Info". A tap on "Needs you" goes to the next card
that waits for you, and a further tap to the one after it. Each card says whose move it is, in words: "Your move"
(filled tag), or "<agent name>'s move" and "Waiting on <person>" (outlined tags, with one line of reason). The page works it
out from what it already holds. Assign and Close count only once they are sent: a saved Assign or Close that is not sent yet changes no move tag and no group, and neither "Needs you" nor "Info"; the card counts in "Unsent" and shows the tag "unsent"; an unsent Close says "Close requested, not sent yet". Once an Assign is sent it comes first: a card assigned to the agent or to a person of the config is theirs, whatever its state. Otherwise an open or changed card, or an unsent answer, is yours; an answer that is sent but whose
batch is not handled, a question you asked, a close that was sent and a card assigned to the agent are the agent's; a card
assigned to a person of the config waits on that person; closed, handled, dismissed, done and not-ours cards are nobody's, and so is a snoozed card, unless it holds an unsent answer of yours. A plain open card says "Waits for your answer". "Needs you" counts the open or changed cards whose tag is "Your move". A card with an unsent answer counts in "Unsent" and not in "Needs you". A card that waits on the agent or on a person is not in "Needs you" either.
No card field holds it. In the folded Done section a closed card says how it closed: "closed, no answer from you" (the agent or
the source closed it), "closed, you answered", "closed after your question" (your only message was a question) or "closed at your request" (a Close request that was sent); the header of the section counts the first kind.
On a phone (a coarse pointer) the small controls, such as the text links of a card, the Copy buttons, the tabs and the folds,
have a touch area of at least 44 by 44 pixels. The page does not put the count of waiting cards in the tab title: a page in the
artifact frame has a title of its own, and the platform guide documents no way for it to reach the browser tab. "Keep as a note" on a card adds a note about
that card to the next batch with one tap. It is not an answer, and a second tap takes it back.
When the agent cannot read a source, it marks the source with `failed`, and a bar at the top names
the source and the time. The cards of that source stay until the source is read again.
`skills/decision-board/references/triage.md` has the rules for the agent.

A card can carry launch keys: links that open a terminal tab, a tmux session or a project on your
computer through a small helper program that you install. They are optional, and each device has a
switch that shows or hides them. `skills/decision-board/references/launch.md` has the rules, and
"Install the launcher helper" below says how you get the helper.

## Wake modes

`wake.mode` in the config sets how the agent learns of a Send; `skills/decision-board/scripts/board.mjs watch` reads it and says what to do.

| Mode | How | Cost while idle | Cost per Send |
|---|---|---|---|
| `comment` (default) | Send posts a short comment to Claude, which wakes the session that watches the board; if the page cannot post it, a bar at the top says so and shows a Wake the agent button | none | one full read in the owning session |
| `poll` (300 s, 24 polls) | a background watcher on a cheap model | 3 watcher tool calls per poll, 36 an hour, for at most 2 hours | the watcher's report, then one full read |
| `both` (900 s, 32 polls) | a comment, and a slow poll that catches a missed one | 4 watcher tool calls per poll (the 900 s wait is two calls), 16 an hour, for at most 8 hours | one full read; a poll that sees the same batch adds a read that finds nothing |
| `off` | you tell the agent to read the board | none | one full read |

You can also comment on one card without Send: select text inside the card, write or dictate a comment, and press
"Send to Claude". The comment is a note on that card, and the agent handles it and resolves it.

Each watcher tool call is a model turn, and the watcher's context grows over its run. The figures count calls,
not measured tokens. When a watcher reaches its poll limit it stops, and no new watcher starts until you ask the
agent to watch again; the status strip then shows that the window ended. The strip shows the window of the
last watcher the agent started; it does not prove that the watcher still runs. A page that cannot post comments says so after a Send: the agent republishes it ("Change the page" in `references/build.md`).

## Layout

The agent needs only `skills/` while it runs a board:

- `skills/decision-board/SKILL.md`: the procedures for the agent.
- `skills/decision-board/assets/board.html`: the page. `SCHEMA` in it defines the fields for the
  page and the script.
- `skills/decision-board/scripts/board.mjs`: `check`, `page`, `sync`, `failed`, `close`, `read`,
  `comment`, `waiting`, `ack`, `status`, `watch`, `guide`, `purge`, `adopt`, `push`, `confirm`.
- `skills/decision-board/assets/wait.sh`: the pause of a watcher between two polls.
- `skills/decision-board/assets/config.example.json`: an example config with example checks.
- `skills/decision-board/references/`: cards, guides, the data model and access rules, the watch
  brief, writes and their recovery, building a board and changing the page, and the clean up.
- `docs/how-it-works.html`: how the parts fit together.
- `tests/`: node tests of the page logic and the script, on fixtures.
- `launcher/`: the optional helper program behind launch keys, for the operator. `launcher/README.md`
  is its manual, `launcher/helper/` holds the helper, the example configuration and the install
  and uninstall scripts, and `launcher/tests/` holds its Python tests.

The plugin sits at the root of this repository, so `.claude-plugin/plugin.json` is at the root too. `.claude-plugin/marketplace.json` lists
the plugin with the source `./`, so the repository installs on its own.
The other files serve the repository, not the board:

- `AGENTS.md`: the rules for an agent that works in this repository.
- `scripts/validate-plugin.py`: the structure check of the manifest, the marketplace file, the skills and the roadmap files.
- `.github/workflows/tests.yml`: the same check and the tests, on each pull request and each push to `main`.
- `.githooks/pre-push`: a hook that asks before a push.
- `roadmap/backlog/`: ideas that are not built.
- `LICENSE`: MIT.

## Install the launcher helper

Launch keys need a helper program on your computer. The helper is optional. It is built for
Windows with WSL and for macOS. The macOS part is not yet tested by an independent run. A board
without it works unchanged.

You run the installer yourself. The agent never runs it. The installer registers a URL scheme for
your user account, and that is your decision.

The scripts are in the folder `launcher/helper/` of this plugin. You can reach that folder in two
ways:

- Clone this repository and go to `launcher/`. This is the simple way.
- Use the copy that Claude Code keeps of an installed plugin. Claude Code keeps it in its plugin
  cache, in the folder `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/`. For a marketplace
  that is a local folder, `claude plugin list` prints the folder of the plugin in a line
  `Read from:`. For a marketplace from GitHub it prints no path. `claude plugin details` prints no
  path. This layout is the one of the current Claude Code, and a later version can change it.

Then, in the folder `launcher/`:

```
bash helper/install-windows.sh --dry-run    # Windows, inside WSL: print the changes
bash helper/install-windows.sh              # Windows, inside WSL: install
bash helper/install-macos.sh --dry-run      # macOS: print the paths
bash helper/install-macos.sh                # macOS: install
```

The install script copies the helper out of the plugin folder to a folder of your user account.
The copy does not change when the plugin changes. So after each update of the plugin, run the
install script again. Your configuration file stays as it is.

`launcher/README.md` has the rest: the configuration, the check of the configuration, the security
rules, the known limits, and the uninstall.

## Refresh from sources (optional)

The second skill, `skills/board-refresh/`, feeds a board from outside sources. The agent fetches
the rows of a source with the operator's own tools and saves them as JSON;
`skills/board-refresh/scripts/refresh.mjs map` turns them into a card file by a map file that the
operator keeps, and `xref` lists keys that two sources share. The core `sync` then posts the card
file. The adapter has no network access and writes card files only.

After its summary line, `sync --source` prints `events:` lines. They name the new, changed, resolved and
returned items of that source, so the agent does not compare card files. The first sync of a source is a
baseline and names no item. `sync --events` prints the stored events again, sync by sync, and its last
line names a stamp. The events stay stored until `sync --events --ack <stamp>` with that stamp. When earlier events of a source are not acknowledged, one more `events:` line
says how many earlier syncs of that source wait.

## Test it

From the repository root, which is also the plugin root:

```
for t in tests/*-test.js tests/*-test.mjs; do node "$t" > /dev/null || echo FAIL "$t"; done
```

The tests need Node 24 and bash, no packages. Node 24 is the version that CI uses. CI runs the same steps on Linux and on macOS.
Each exits with 1 when a check fails, except that `tests/wait-bash32-test.mjs` needs a bash 3.x (the `/bin/bash` of macOS, or the path in
`BOARD_TEST_BASH3`): where it finds none it prints "skipped" and exits 0, and with `BOARD_TEST_BASH3_REQUIRED` set it exits 1 instead. The helper in `launcher/` has Python tests
of its own, and they start no program:

```
python3 -m unittest discover -s launcher/tests -p '*_test.py'
```

The confirm window shows the full command of the entry with each word quoted and escaped, and the tests check that it matches what runs
(`QuestionTextTest`). The helper opens no entry on a system that can show no confirm window, which is any system except WSL and macOS. The
tests that start the helper as a program load it with a window, so they give the same result on WSL, on plain Linux and on macOS.

- `tests/*-test.js` run the part of the page between "pure: start" and "pure: end" in a Node
  sandbox, through `tests/_page.js`: the schema checks, the config, tabs and guides, card states,
  the cards document, the groups and the sort order, what Send takes and the batch it
  writes, and the text formatter. `render-test.js` runs the links, tags and age line of a card,
  the reference sanitizer, and the list of places that write HTML against a small DOM stub.
  `cuts-test.js` checks that features the board does not have stay out of the page and the script. `due-test.js` covers the due dates,
  the week start and the Due today strip, `groups-test.js` the groups and the sort.
  `controls-test.js` covers the quick controls, `move-test.js` how a card closed and whose move it is. `tests/time-test.js` covers the time stamps, the
  zone and DST. They take another page file as their first argument.
- `tests/board-test.mjs` runs every command of the script against the fixture state and dump in
  `tests/fixtures/` and applies the printed writes to a stand-in database (`tests/fakedb.mjs`),
  which refuses a write pinned to the wrong version as the real one does. It also reads the saved result of a
  database tool call (`db_get`, `db_list`, `db_query`) as a dump file, with hostile text inside the documents, and checks
  the stale-page line and the scan of published guides for dropped links.
- `tests/loss-test.mjs` covers the cases where a write could drop a card, a close or an answer
  without a message: two state files in one folder, a refused purge or ack.
- `tests/refresh-test.mjs` tests the `board-refresh` skill and its output against `sync`.
- `tests/launch-test.mjs` covers what `sync` refuses in the `launch` field of a card.
- `tests/wait-bash32-test.mjs` runs `wait.sh` under bash 3.x, the bash that macOS ships.

No test renders the page in a browser, and no test covers the real database or a real phone.

### Check by hand, once

On a new board, with a phone and the terminal session side by side:

1. Open the page on the phone. The title ends in `[DB]` and the cards show.
2. Answer a card, add a note, press Send. Within a minute the session reads the batch (`wake.mode` `comment` or
   `both`: a comment wakes it; `poll`: the watcher reports).
3. Ask the agent to run `status --waiting 'confirm in terminal: test'`. The strip on the phone shows
   "Waiting for: confirm in terminal: test".
4. Ask the agent to close a card with `close <id> --result 'done'` with no batch waiting. The card shows
   "Result: done".
5. Turn the phone off for a minute, send again, turn it on. The batch still arrives and nothing is sent twice.
6. In the database, `meta/wake` holds `mode` and `last`, the time of the last wake the page sent.
