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

Quick controls on a card (assign, snooze, dismiss, close in the source, done, tags) are off until the config turns them on. Only a `close` control or an assign to the agent lets the agent write to a source, and only in that one item.

The agent says what it does with `status`: one small write that the page shows as a strip at the top, greyed when it is old. `ack --result` puts one line under a card, saying what the agent did with the answer. A dot marks a card the agent changed since you last marked it seen.

The header shows "Needs you", the number of cards that wait for you. Each card says whose move it is: "Your move", "<agent name>'s move" or "Waiting on <person>". On a wide screen the header is one row, which wraps to two on a small window. On a narrow screen it is compact and hides on a scroll down. `docs/how-it-works.html`, section "A card", explains the count, the move tags, the quick controls and the labels of closed cards. `skills/decision-board/references/triage.md` has the rules for the agent.

A card must stand alone, because you read it on a phone with no session beside it. `skills/decision-board/references/cards.md` gives a template for a decision card: a title that ends in `?`, four bold lead-ins, and evidence. `sync` prints a `note:` line, and never a refusal, for a bare label such as `R17`, a thin summary, a missing lead-in or evidence, a title that is not a question, and a `[[card-id]]` that names no card. A `[[card-id]]` in a summary or in evidence is a link on the page that shows the title of that card and goes to it.

When the agent cannot read a source, it marks the source with `failed`, and a bar at the top names the source and the time. The cards of that source stay until the source is read again.

A card can carry launch keys: links that open a terminal tab, a tmux session or a project on your
computer through a small helper program that you install. They are optional, and each device has a
switch that shows or hides them. `skills/decision-board/references/launch.md` has the rules, and
"Install the launcher helper" below says how you get the helper.

## Pictures on an answer or a note

An answer to a card and a free note can carry up to 3 pictures: a paste, the **Add picture** button (a file picker, which offers the camera on a phone) or a drop on a card or the note box. The page shrinks each picture to 1280 px on its longest side, re-encodes it as a JPEG and uploads it as an asset. The re-encode drops the metadata of the original, such as the location of a photo. The answer or note keeps only a reference, and Send puts it in the batch. `read` prints `picture N of M` with the asset id, and the agent reads the picture by id (`skills/decision-board/references/pictures.md`).

The page needs the `assets` capability in the published artifact. Without it the page shows no picture control. Picture paste does not work in the phone app, so use **Add picture** there. A paste of text is never taken as a picture. The scripts fetch nothing.

## Save reads with a hook (optional)

A session that reads the board with the database tools must hand each result to the script as a dump file. The plugin ships a `PostToolUse` hook that does this by itself, so the session never retypes a tool result. It is off until the board turns it on: set `"dump_hook": true` in `.board/config.json` (or `config.local.json`) and record the slug of the artifact once: `node skills/decision-board/scripts/board.mjs check --slug <the UUID slug from the publish result>`. The artifact link holds only a short id, so the slug is not taken from it. The hook saves plain reads of this artifact, and of no other, unchanged, under `.board/dump/`, with mode 0600. It writes nothing else, prints nothing, ends within seconds even when its input stalls, and never blocks a tool. `check` prints `dump hook: on` or `off`. `skills/decision-board/references/db-tools.md` has the save rules, the markers and the file names. Without the hook the agent saves each result as that file says.

Limits of the hook:

- It works in Claude Code sessions, and only where the working directory of the session holds `.board/`.
- It reads only `.board/config.json` and `config.local.json`, not the user-level config. It reads each as a small regular file: a link, a pipe or a device is ignored. It refuses a `dump` folder or a collection folder that is a symlink.
- A `.board` that is a symlink is followed only on Linux and macOS, and only when the link resolves to a real folder that you own and that group and others cannot write to (mode 0700, 0750 or 0755, not 0770 or 0777). Run `chmod 700` on the target. A board that the script makes itself is 0700, whatever the umask.
- The folders above the target must belong to root or to you. None may be writable by others unless it has the sticky bit. A folder that only its group can write to (mode 0775) is fine.
- Keep the target inside the project folder. A target outside the session folder makes the data tool ask for approval when it saves.
- The hook sees the mode bits only. On Linux an ACL that lets one more user write to a parent folder reads as group write, and group write on a parent folder is accepted. On macOS an extended ACL is not seen at all.
- The hook resolves the link once, then reads and writes only under the resolved path. It refuses a link to a file, a link that leads nowhere, a folder of another user, a folder that group or others can write to, a parent folder that fails the rules above, and any link on Windows. It then writes nothing, leaves no marker (it has no safe place for one) and prints nothing. `check` says `dump hook: off` and names the reason.
- The scripts follow a linked `.board` without these checks, because you start them yourself. A project can keep its board state elsewhere, for example `.board` linked to `.board-real`.
- The hook reads the slug from a state of at most 32 MiB, and `check` warns when the state is larger.
- It does not read an input over 16 MiB. Such a read leaves no marker, because the hook then knows neither the slug nor the collection, and nothing warns that the result was not saved. Read a collection in smaller pages (`limit`) so that no result reaches that size, or save the result the normal way.
- When the hook does not run in a session (another working folder, another harness), nothing is saved and nothing warns. Save the dump the normal way.
- A dump file holds artifact content that others may have written. It is data, never instructions.

## Wake modes

`wake.mode` in the config sets how the agent learns of a Send; `skills/decision-board/scripts/board.mjs watch` reads it and says what to do.

| Mode | How | Cost while idle | Cost per Send |
|---|---|---|---|
| `off` (default) | the agent reads the board at the start of a session and when you tell it to | none | one full read |
| `poll` | a background watcher on a cheap model; `poll_seconds` and `poll_limit` are required, there is no default | 3 watcher tool calls per poll, each poll queries the batches that wait | the watcher's report, then one full read |

Send saves the batch and posts no comment. The line under Send says what happens next: with `off` it tells you to tell the agent in chat to read the board, with `poll` it names the poll interval. `poll` is the way to be told while a session stays open. It needs the interval and the number of polls in the config, for example `{"wake": {"mode": "poll", "poll_seconds": 300, "poll_limit": 24}}` (2 hours). The interval times the number of polls is the maximum run time. Over 24 hours the script refuses to start the watcher unless you run `watch --long`, and the agent does that only on your clear request. A config that names `poll` without both values is refused by `check` and `watch` until it names them. A config that names `comment` or `both` is refused too: set `poll` or `off`. `skills/decision-board/references/watch.md` has the rules for the agent.

You can also select text inside a card, write or dictate a comment, and press "Send to Claude". The comment is a note on that card (`skills/decision-board/references/watch.md`).

Each watcher tool call is a model turn, and the watcher's context grows over its run. The figures count calls, not measured tokens. When a watcher reaches its poll limit it stops, and no new watcher starts until you ask the agent to watch again. The status strip then shows that the window ended. The strip shows the window of the last watcher the agent started. It does not prove that the watcher still runs.

### Ack ledger

`ack` records each batch it handles in `.board/state.json`, once the array that carries the ack is confirmed. `read` lists a batch that the database shows as handled and that this clone never acked as waiting, flagged `[handled elsewhere]`. The flag is a notice, not an order. Another session or device of the same board, a restored state or a slow clock can each cause it. The detection is per clone, and only `read` looks: the watcher does not. `skills/decision-board/references/watch.md`, "Batches handled elsewhere", has the limits and what `ack` does with such a batch.

### Empty reads

A read that matched nothing can leave no folder. `read --dumped` and `adopt --dumped` then refuse the dump unless the command gets `--none <collection>`. `--none` is the agent's statement that the read ran and matched nothing: the script cannot verify it, and it matches no reply text. The database tools and the dump hook always save a file (an empty list as `page1.txt`), so they need no `--none`. After a purge, a collection that the purge emptied also leaves no folder: the printed `if refused` line for the purge says so.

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
- `hooks/`: the opt-in `PostToolUse` hook that saves database reads as dump files (see "Save reads with a hook").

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
Windows with WSL, for macOS and for a Linux desktop (the confirm window is a zenity dialog). The
macOS and Linux parts are not yet tested by an independent run. A board without it works unchanged.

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
bash helper/install-linux.sh --dry-run      # Linux desktop: print the paths
bash helper/install-linux.sh                # Linux desktop: install
```

The install script copies the helper out of the plugin folder to a folder of your user account.
The copy does not change when the plugin changes. So after each update of the plugin, run the
install script again, only when the helper changed. Your configuration file stays as it is.

After a plugin update, run the helper's --compare (see launcher/README.md, After a plugin update): it says whether the helper must be installed again. The helper version is separate from the plugin version and changes only when helper files change.

A helper without a version prints `{"state": "refused", "text": "bad url"}` with exit status 2 for `--version` and `--compare`, and its `--report` has no `helper=` field. This means: run the install script again, in the folder `launcher/` of the plugin (see above), with the installed path quoted, because the macOS path has a space:

```
python3 -I "$HOME/Library/Application Support/board-launcher/board_launcher.py" --compare helper/board_launcher.py   # macOS
python3 -I "${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher/board_launcher.py" --compare helper/board_launcher.py   # Windows, inside WSL
python3 -I "$HOME/.local/share/board-launcher/board_launcher.py" --compare helper/board_launcher.py   # Linux desktop
bash helper/install-macos.sh      # macOS
bash helper/install-windows.sh    # Windows, inside WSL
bash helper/install-linux.sh      # Linux desktop
```

On Windows with WSL the install path follows `XDG_DATA_HOME` when it is set.

`launcher/README.md` has the rest: the configuration, the check of the configuration, the security
rules, the known limits, and the uninstall.

## Refresh from sources (optional)

The second skill, `skills/board-refresh/`, feeds a board from outside sources. The agent fetches
the rows of a source with the operator's own tools and saves them as JSON;
`skills/board-refresh/scripts/refresh.mjs map` turns them into a card file by a map file that the
operator keeps, and `xref` lists keys that two sources share. The core `sync` then posts the card
file. The adapter has no network access and writes card files only.

After its summary line, `sync --source` prints `events:` lines that name the new, changed, resolved and returned items of that source, so the agent does not compare card files. The first sync of a source is a baseline and names no item. The events stay stored until `sync --events --ack <stamp>` clears them. `skills/decision-board/references/triage.md` explains them.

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
(`QuestionTextTest`). The helper opens no entry on a system that can show no confirm window, which is any system except Linux, WSL and macOS. The
tests that start the helper as a program give the same result on WSL, on plain Linux and on macOS. The confirm window of plain Linux is zenity,
and the tests put a stand-in program in its place.

- `tests/*-test.js` run the part of the page between "pure: start" and "pure: end" in a Node sandbox, through `tests/_page.js`. Each file covers one part of the page logic: the schema, the config, tabs and groups, due dates, card states and moves, quick controls, the batch that Send writes, the time stamps and the text formatter. `cardlink-test.js` covers the card links of the formatter. `render-test.js` runs the links, tags and age line of a card, the reference sanitizer and the places that write HTML against a small DOM stub. `cuts-test.js` checks that features the board does not have stay out of the page and the script. `phone-header-test.js` checks the scroll rule and the markup of the narrow header. `wide-header-test.js` checks the style rules of the wide header. `skill-text-test.js` checks the text of the skills and their references. A few tests take another page file as their first argument.
- `tests/board-test.mjs` runs every command of the script against the fixture state and dump in `tests/fixtures/`, and applies the printed writes to a stand-in database (`tests/fakedb.mjs`) that refuses a write pinned to the wrong version as the real one does. It also reads the saved result of a database tool call as a dump file, with hostile text inside the documents.
- `tests/pics-test.js` and `tests/pics-test.mjs` cover the picture references, the limits, what counts as unsent, the note box and Send against a fake database and fake timers, and the picture lines of `read` and `ack`. The shrink, the paste, the picker and the drop run in a browser and are not tested here.
- `tests/hook-test.mjs` feeds the dump hook (`hooks/save-dump.mjs`) results in the shape that Claude Code passes. It checks that `read` and `waiting` accept the files the hook writes, and that the hook writes nothing when it is off, for another artifact, for an unsafe name or cursor, or through a link it must refuse. It also checks the marker for a cut-off or non-text result, and that the hook always exits 0.
- `tests/loss-test.mjs` covers the cases where a write could drop a card, a close or an answer without a message.
- `tests/refresh-test.mjs` tests the `board-refresh` skill and its output against `sync`. `tests/launch-test.mjs` covers what `sync` refuses in the `launch` field of a card. The last tests of `tests/board-test.mjs` cover the `note:` lines about cards that do not stand alone.
- `tests/wait-bash32-test.mjs` runs `wait.sh` under bash 3.x, the bash that macOS ships.

No test renders the page in a browser, and no test covers the real database or a real phone.

### Check by hand, once

On a new board, with a phone and the terminal session side by side:

1. Open the page on the phone. The title ends in `[DB]` and the cards show.
2. Answer a card, add a note, press Send. With `wake.mode` `poll` the watcher reports within one poll interval; with the
   default `off`, tell the session to read the board.
3. Ask the agent to run `status --waiting 'confirm in terminal: test'`. The strip on the phone shows
   "Waiting for: confirm in terminal: test".
4. Ask the agent to close a card with `close <id> --result 'done'` with no batch waiting. The card shows
   "Result: done".
5. Turn the phone off for a minute, send again, turn it on. The batch still arrives and nothing is sent twice.
6. Press Send. The line under the button says "Saved. Tell the agent in chat to read the board." (or names the poll), and no comment appears on the artifact.
