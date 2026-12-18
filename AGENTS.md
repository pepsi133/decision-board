# AGENTS.md: rules for AI agents in this repository

This file follows the AGENTS.md standard. Claude Code, Cursor, OpenCode and other compatible tools
read it.

## What this repository is

This repository holds one Claude Code plugin, `decision-board`. The plugin builds and runs a
decision board: a private claude.ai artifact with a database, where an agent posts cards and the
operator answers. `README.md` describes the tool.

The plugin sits at the repository root. The repository root is the plugin root.

## Layout

```
.claude-plugin/plugin.json   the plugin manifest
.claude-plugin/marketplace.json   the marketplace file, so the repository installs on its own
skills/decision-board/       the main skill: SKILL.md, the page, the script, the references
skills/board-refresh/        the second skill: cards from outside sources
launcher/                    the optional helper program behind launch keys, with its tests
docs/                        how the parts fit together
hooks/                       the opt-in hook that saves database reads as dump files
tests/                       node tests of the page logic and the scripts
scripts/validate-plugin.py   the structure check of the manifest, the marketplace file, the skills and the roadmap files
roadmap/backlog/             ideas that are not built
.github/workflows/tests.yml  the check and the tests in CI
.githooks/pre-push           a hook that asks before a push
```

## Rules for the plugin

1. The manifest `name` stays `decision-board`. The manifest has `name`, `description` and `version`.
2. Each `skills/<name>/SKILL.md` has YAML frontmatter with `name` and `description`. `name` equals
   the folder name, in lowercase kebab-case. `description` names the conditions that start the
   skill, and it has at most 1024 characters.
3. `references/` holds only material that the skill reads while it runs.
4. The core text of a skill assumes no specific tool. Notes for one tool go in a section
   `## Platform execution notes` at the end.
5. The plugin ships functionality and documentation, nothing else: no audit reports, no process
   notes, no work logs, no test records.
6. The scripts and the tests use Node and Python with no packages. Do not add a dependency.

## This repository is public

**Prepare, never publish.** An agent that works here does not run `git push`. It prepares the
change, commits it, and prints the push command for a person to read and paste. It never prints
`--no-verify`. The audit before a push is a maintainer procedure and is not part of this repository.

`.githooks/pre-push` lists the commits that a push would publish and asks `Push? [y/N]`. It is off
until you link it in your clone: `ln -s ../../.githooks/pre-push .git/hooks/pre-push`.

Write every file as if it were public already, because it is. The skills here come from real work,
and private detail can travel here as context. De-identify at the point of writing, not in a later
sweep.

| Write this | Not this |
|---|---|
| RFC 5737 addresses: `192.0.2.10`, `198.51.100.0/24`, `203.0.113.0/24` | An address from a real network |
| Placeholder hosts and users: `user@lab-vm-01`, `/home/user` | A real hostname, login, home path or device serial |
| The technique, and the shape of the finding | The specific target it was found on |
| A fact about the tool, stated without a date | A dated work log, a session note or a decision record |

The public GitHub identity of the maintainer, `pepsi133`, is deliberate and stays.

The check is manual and runs before every push. A `git ls-files` sweep skips untracked files, and
new writing is untracked. Check the file that you are about to add, not only the tracked ones.

## Private material

Private material and temporary files live in `.ai_local/` and `.ai_local/tmp/` at the root of the
clone. They stay untracked through the exclude file of the clone, not through the tracked
`.gitignore`. Find the file with `git rev-parse --git-path info/exclude` and append `.ai_local/` to
it. Do not add `.ai_local` to `.gitignore`.

A node test run writes under `$TMPDIR` when it is set, else under `.ai_local/tmp/`
(`tests/_tmp.mjs`). The Python tests of the launcher use the temp folder of Python: `$TMPDIR` when
it is set, else the system temp folder.

## Network egress policy

**The rule:** nothing in this repository sends data to an endpoint that its author chose. Data may
go to Anthropic through the user's own Claude Code session, and to endpoints that the user
configures or names at use time.

For this plugin:

- `skills/decision-board/scripts/board.mjs` and `skills/board-refresh/scripts/refresh.mjs` have no
  network access. They read and write local files and print the writes. The agent passes the
  writes to the database of the artifact through the user's own session.
- `hooks/save-dump.mjs`, the opt-in hook of the plugin, has no network access. It writes only under `.board/dump/`, only when the config turns it on.
- The launcher helper opens no network connection of its own. It starts only programs that the
  operator lists in a configuration file. An `ssh` entry goes to a host that the operator wrote
  there.
- The page holds no URL and no network client of its own. A reference guide loads only from hosts
  that the operator names in the config (`domains`).
- No telemetry, no analytics, no crash reports, no sync, no call to a service of the author.

The floor that a grep can check: a script or a hook here contains no hardcoded network client and
no hardcoded URL other than a documentation link. No `curl`, `wget` or `nc`, no `ssh` to a fixed
host, no `fetch`, `requests` or `httpx` aimed at a literal address. CI does not assert this floor.
The grep is the floor, the review is the check.

## Files you should not modify

- `LICENSE`: MIT, do not change.
- `name` in `.claude-plugin/plugin.json`: the marketplace entry in skill-bazaar uses this name.
- `.githooks/pre-push`: it must keep asking.

## Commit conventions

- Use conventional commits: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`.
- A scope is optional, for example `fix(launcher): ...`.

## Run the checks

Run all of these from the repository root before you commit. All must pass.

```
python3 scripts/validate-plugin.py
for t in tests/*-test.js tests/*-test.mjs; do echo "Running $t"; node "$t" > /dev/null || echo FAIL "$t"; done
python3 -m unittest discover -s launcher/tests -p '*_test.py'
find . -name '*.sh' -not -path './.ai_local/*' -exec bash -n {} \;
bash -n .githooks/pre-push
```

The tests need Node 24 (the version that CI uses), Python 3 and bash, and no
packages. They start no terminal, no tmux, no PowerShell and no window. No test
renders the page in a browser. `README.md`, section "Test it", says what the test files cover. `claude plugin validate .` is a further check when the
`claude` CLI is present.
