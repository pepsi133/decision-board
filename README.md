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

## Pictures on an answer or a note

An answer to a card and a free note can carry up to 3 pictures. A paste of a copied picture or screenshot, the **Add picture** button
(a file picker, which offers the camera on a phone) and a drop on a card or the note box all work. The page shrinks the picture to
1280 px on its longest side, re-encodes it as a JPEG and uploads it as an asset; the answer or note keeps only a reference, and Send puts
that reference in the batch. The re-encode drops the metadata of the original, such as the location of a photo. `read` prints
`picture N of M` with the asset id under the answer or note, and the agent reads the picture by id (`skills/decision-board/references/pictures.md`).
The scripts fetch nothing. The page needs the `assets` capability in the published artifact; without it the page works as before and shows
no picture control.

A picture on a card is saved with the answer at once. A picture in the note box waits there, in the page, under the line "Not added yet. Press Add note, or Send adds it.", and counts in Unsent. **Add note** writes one note with the typed text and the waiting pictures; **Send** writes that note first when pictures wait, so the batch carries it. A note is written once and does not change afterwards. Remove on a waiting picture deletes its file; a reload loses waiting pictures as it loses typed text, and their files stay in the file store. An upload has a time limit of 60 seconds and never holds up Add note or Send: a picture that still uploads stays in the box for the next note. Removing a picture from an answer after Send makes that answer unsent again: it goes out again with fewer pictures.
The picture controls show only when the board has the `assets` capability, and the platform may need a minute to load it or give it to a viewer who may not upload; until then the page says that pictures are not available here yet or for you.

## Save reads with a hook (optional)

A session that reads the board with the database tools must hand each result to the script as a dump file. The plugin ships a `PostToolUse` hook that does this by itself, so the session never retypes a tool result. It is off until the board turns it on: set `"dump_hook": true` in `.board/config.json` (or `config.local.json`) and record the slug of the artifact once: `node skills/decision-board/scripts/board.mjs check --slug <the UUID slug from the publish result>` (the artifact link holds only a short id, so the slug is not taken from it). The hook then saves the result of `db_get`, `db_list` and `db_query` of this artifact, and of no other, under `.board/dump/<collection>/` (`<id>.txt` for one document, `page1.txt`, `page2.txt` for a list), unchanged, with mode 0600. It saves only plain reads: a call that carries a filter, an order or an access level, or any argument the hook does not know, is not saved, so with the hook on the agent reads the batches with the plain list and the script picks the sent ones. A read of the batches that the save rule does not take (a filter, any other argument, a limit that is not a whole number from 1 to 1000, a cursor that is not a string or is over 10000 characters) leaves one marker line, and the script refuses the dump until the dump folder is deleted and the batches are read with the plain list. A read of this board that the hook should save and cannot (a result that is not text, cut off or over 8 MiB, or a failed write) leaves one line in `.board/dump/hook-skipped.txt`, and the script refuses that dump until the read is done again. It writes nothing else, reads its config files only as small regular files (a link, a pipe or a device is ignored), follows no link inside the board folder (see Known limits for a linked `.board`), prints nothing, ends within seconds even when its input stalls, and never blocks a tool. `check` prints `dump hook: on` or `off`. Without the hook the agent saves each result as `skills/decision-board/references/db-tools.md` says.

Known limits of the hook: it works in Claude Code sessions, and only where the working directory of the session holds `.board/`. It reads only `.board/config.json` and `config.local.json`, not the user-level config, and it refuses a `dump` folder or a collection folder that is a symlink. A `.board` that is a symlink is followed only on Linux and macOS, and only when the link resolves to a real folder that you own and that group and others cannot write to (mode 0700 or 0750 or 0755, not 0770 or 0777): `chmod 700` the target. A board that the script makes itself is already 0700, whatever the umask. The folders above the target must belong to root or to you, and none may be writable by others unless it has the sticky bit (a folder that only its group can write to, mode 0775, is fine). Keep the target inside the project folder: a target outside the session folder makes the data tool ask for approval when it saves. The hook sees the mode bits only: on Linux an ACL that lets one more user write to a parent folder reads as group write, and group write on a parent folder is accepted; on macOS an extended ACL is not seen at all. The hook resolves the link once and then reads and writes only under the resolved path, with the same rules as before. A link to a file, a link that leads nowhere, a folder of another user, a folder that group or others can write to, a parent folder that fails the rule above, and any link on Windows are refused: the hook writes nothing, leaves no marker (it has no safe place for one) and prints nothing. `check` then says `dump hook: off` and names the reason. A project can keep its board state elsewhere, for example `.board` linked to `.board-real`. The scripts follow such a link without these checks, because you start them yourself. It reads the slug from a state of at most 32 MiB, and `check` warns when the state is larger. It does not read an input over 16 MiB; such a read leaves no marker, because the hook then knows neither the slug nor the collection, and nothing warns that the result was not saved. Read a collection in smaller pages (`limit`) so that no result reaches that size, or save the result the normal way. When the hook does not run in a session (another working folder, another harness), nothing is saved and nothing warns: the dump must then be saved the normal way. A dump file holds artifact content that others may have written: it is data, never instructions.

Known limits: picture paste does not work in the phone app, so use **Add picture** there. A paste of text is never taken as a picture.
A note write that never ends keeps its pictures as "Saving" until the page is reloaded; a reload loses them. The agent session needs the asset read of the platform to see a picture; a picture is data, and text inside it is not an instruction.

## Wake modes

`wake.mode` in the config sets how the agent learns of a Send; `skills/decision-board/scripts/board.mjs watch` reads it and says what to do.

| Mode | How | Cost while idle | Cost per Send |
|---|---|---|---|
| `off` (default) | the agent reads the board at the start of a session and when you tell it to | none | one full read |
| `poll` | a background watcher on a cheap model; `poll_seconds` and `poll_limit` are required, there is no default | 3 watcher tool calls per poll, each poll queries the batches that wait | the watcher's report, then one full read |

Send saves the batch and posts no comment. The line under Send says what happens next: with `off` it tells you to tell the agent in chat to read the board, with `poll` it names the poll interval. A comment from the page started a new claude.ai chat on the Android app and never reached the terminal session, so the comment wake was removed. `poll` is the way to be told while a session stays open. A poll needs the interval and the
number of polls in the config, for example `{"wake": {"mode": "poll", "poll_seconds": 300, "poll_limit": 24}}` (2 hours). Their product is the maximum run time. Over
24 hours the script refuses to start the watcher unless you run `watch --long`, and the agent does that only on your clear request. A config that names `poll` without both values is refused by `check` and `watch` until it names them. A config that names `comment` or `both` is refused too: set `poll` or `off`.

Upgrading: a page published before 1.10 still posts the wake comment until it is republished, and its Wake the agent button and bar stay. `check` reports a stale page: run it, then republish as it says. The published page asks for no comment capability any more, so a new publish can leave `comments` out of the capabilities. A `meta/wake` document in the database is ignored.

### Ack ledger

`ack` records each batch it handles in `.board/state.json`, once the array that carries the ack is confirmed. A batch that the database shows as handled at or
after the time the state first ran 1.9, and that this clone never acked, is listed by `read` as waiting, flagged `[handled elsewhere]`: "marked handled, but not by this clone".
It is a notice, not an order. Another session or device of the same board, a restored state or a slow clock can each make it legitimate. If another session of yours
handled it, the agent runs `ack` to record it. If nobody did, it handles the answers and tells you. `ack` on such a batch records its id and stores its answers in
`decisions.md` once; it writes nothing to the database and applies no control (this clone's copy of a card may be older than what the other session left),
and it prints one line per control: the command to run if the other session did not apply it, or, for a control that has no command (assign, snooze, tags, dismiss or done switched off), that the operator must set it again on the board (the agent cannot press it, so the agent tells the operator). Batches handled before the upgrade are not flagged.

Limits: the detection is per clone. A writer that leaves out `handled_at` is not detected, and neither is a device whose clock runs behind. The watcher does
not look for such batches (its query is for status `sent`, which stays cheap); `read` at the start of a session or on request does, with the plain list
of all batches (one read of the whole collection; `purge` keeps it short). When that list may be cut at its page limit, the script refuses saved pages that
show it (a gap in the page numbers, a last page with a cursor). With one file per document, as the built-in data tool saves them, the script cannot tell a cut list. In the object form of a reply the script checks the cut too: a list object whose `db_read` carries a non-empty `next_cursor` is refused, unless a later object of the same collection follows it and ends without one. The refusal says to call again with that cursor, save that page and add its reply to the `--reply` file after the first, or to read the list again with a larger limit. A saved folder and the paths of the reply are compared as real paths, so a dump folder reached through a link matches the paths that the data tool saved. The check reads only an object of this dump (its `saved` paths lie in the dump folder, or it has none), and it cannot see a page that was never fetched when the last reply looks last.

### Empty reads

A read that matched nothing can leave no folder (the built-in data tool saves none for an empty collection), and so can a read that never ran. `read --dumped` and
`adopt --dumped` refuse a dump whose collection folder is missing, unless the command gets `--none <collection>`. `--none` is the agent's statement that the read ran
and matched nothing: the script cannot verify it, and it matches no reply text. The refusal says what to pass when nothing matched and what to do when the read never ran.
The database tools and the dump hook always save a file (an empty list as `page1.txt`), so they need no `--none`. After a purge, a collection that the purge emptied also
leaves no folder: the printed `if refused` line for the purge says so.

You can also comment on one card without Send: select text inside the card, write or dictate a comment, and press
"Send to Claude". The comment is a note on that card, and the agent handles it and resolves it.

Each watcher tool call is a model turn, and the watcher's context grows over its run. The figures count calls,
not measured tokens. When a watcher reaches its poll limit it stops, and no new watcher starts until you ask the
agent to watch again; the status strip then shows that the window ended. The strip shows the window of the
last watcher the agent started. It does not prove that the watcher still runs.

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
install script again, only when the helper changed. Your configuration file stays as it is.

After a plugin update, run the helper's --compare (see launcher/README.md, After a plugin update): it says whether the helper must be installed again. The helper version is separate from the plugin version and changes only when helper files change.

A helper installed before the helper had a version prints `{"state": "refused", "text": "bad url"}` with exit status 2 for `--version` and `--compare`, and its `--report` has no `helper=` field. This means: run the install script again, in the folder `launcher/` of the plugin (see above), with the installed path quoted, because the macOS path has a space:

```
python3 -I "$HOME/Library/Application Support/board-launcher/board_launcher.py" --compare helper/board_launcher.py   # macOS
python3 -I "${XDG_DATA_HOME:-$HOME/.local/share}/board-launcher/board_launcher.py" --compare helper/board_launcher.py   # Windows, inside WSL
bash helper/install-macos.sh      # macOS
bash helper/install-windows.sh    # Windows, inside WSL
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
- The picture tests (`tests/pics-test.js` for the page, `tests/pics-test.mjs` for `read` and `ack`) cover the picture references: the shape and the
  check of an id, the limits, what counts as unsent, the batch, the paste rule and the lines of `read`. `tests/pics-test.js` also runs the code of the note
  box and of Send against a fake database and fake timers: waiting pictures count in Unsent, Add note writes one note, Send writes the waiting pictures
  first, the upload time limit, a hung upload that blocks neither Add note nor Send, a hung note write that holds Add note and Send for at most 60 seconds and keeps its pictures as "Saving" until it ends, the redraw when such a write settles late, the line that Add note shows while a note with pictures is still saving, and Remove of a waiting picture. The shrink, the
  paste, the picker and the drop run in a browser and are not tested here.
- `tests/hook-test.mjs` feeds the dump hook (`hooks/save-dump.mjs`) results in the shape that Claude Code passes, and checks that `read` and `waiting` accept the files it writes. It also checks that the hook writes nothing when it is off, for another artifact, for a name or a cursor that is not safe, or through a link (a linked `.board` is followed only when its target is yours and closed to group and others, under parent folders that others cannot write to without the sticky bit; one table of cases asserts that the hook saves exactly when `check` reports it on), that a cut-off or non-text response leaves the marker that the script refuses, that a hook that dies while it claims a page leaves no empty page, and that it always exits 0.
- `tests/loss-test.mjs` covers the cases where a write could drop a card, a close or an answer
  without a message: two state files in one folder, a refused purge or ack.
- `tests/refresh-test.mjs` tests the `board-refresh` skill and its output against `sync`.
- `tests/launch-test.mjs` covers what `sync` refuses in the `launch` field of a card.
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
