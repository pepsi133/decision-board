# Cards

## Fields

A card file is a JSON list of cards. The script fills `rev`, `created` and
`updated` (and `ack --result` fills `result` and `result_at`, for any card, also one of an earlier batch; `close <id>... --result '<text>'` fills them too, for a card that closes with no batch waiting; a second `close --result` on a closed card replaces the stored result; a text over 200 characters is refused),
and refuses an unknown field.

A change of the question, options, text or links raises `rev`. Three kinds of white space in `title`,
`summary` and `evidence` do not count: CRLF equals LF, white space at the end of a line, and white
space at the two ends of the field. For such a change, `sync` stores the new text and keeps `rev`, a
stored `result` and a closed card. All other white space is content. A space inside a line or an
indent at the start of a line raises `rev`. `options`, `recommendation`, `draft`, `draft_label`,
`links` and `launch` compare exactly, so every character of them counts.

| Field | Value |
|---|---|
| `id` | Required. A short slug, for example `backup-retention`: letters, digits and `_ - . ~ : @ +`, not `.` or `..`, and not starting with `-` or `~`. Never `__proto__`, `constructor` or `prototype`. Keep it when the card changes. To replace a card, close it and post a new id: an id belongs to one finding for good, and the id of a purged card is retired: `sync` refuses it |
| `title` | Required. A question that one option answers, ending in `?`, about 6 to 17 words. A decision card follows the template below |
| `summary`, `evidence` | Text in the format below. A decision card needs both. `evidence` folds away on the page, but the operator opens it to check you |
| `draft` | Only the text the operator pastes elsewhere: a reply, a prompt, a message. Raw text: no preface, no notes, no approval line, no fence. Copy copies it byte for byte. Where it goes, why, and any caveat go in `summary` |
| `draft_label` | Where the draft goes, for example `Reply in the thread`. Plain text; needs `draft` |
| `options` | Required on a decision card: 2 to 8 complete answers. An action or info card may leave it out: the kind supplies the default options, and a card's own `options` win when given |
| `recommendation` | One of the options, word for word |
| `kind` | `decision` (default), `action` (the operator does something outside the board; options "Done", "Done in part, see note", "Later", "Other, see note"), or `info` (one option, "Acknowledge") |
| `priority` | `now`, `soon` (default) or `later`, or an id of the config |
| `source` | One short word per source, the same on every run (a new word is a new source); it chooses the tab. `sync --source <s>` sets it on every card of the file and closes that source's open cards the file lacks; a card that names another source is refused. A file that mixes sources or holds hand-written cards goes in without `--source`, each card naming its own `source`, and closes nothing |
| `blocks` | What waits for the card, for example `the nightly backup`. The card then shows in "Blocked on you" |
| `status` | `open` (default) or `closed` |
| `links` | Optional. Up to 10 `{"label", "url"}`; with config `link_hosts` set, `sync` prints one `note: no link: <n> cards` line for the open cards without one that it adds or changes; cards with `source` `rules` are not counted. A url must parse, use `https:`, carry no user name or password, and have a host of the config `link_hosts` or a subdomain of one. Give the link of the item when it has one |
| `launch` | Optional. Up to 6 launch keys `{"action", "name", "label"}`, only when the operator gave you the names: read `references/launch.md` first |
| `tags` | Tag ids from the config `tags`, each once, matched exactly |
| `first_asked` | `{"date": "YYYY-MM-DD", "who": "<id>"}`: when the question was first put to the operator, and by whom. Required on every open card whose kind is not `info`. A real date in the config `tz`, no later than tomorrow. `who` is optional: at most 40 of the id characters. A card posted again keeps the stored value |
| `due` | Optional. `YYYY-MM-DD`, a day in the config `tz`, for a real deadline (a form, a review, a renewal). Only a date the source states; never infer one. From that day the card also shows in "Due today" until it is closed. Post it again without `due` to remove it |
| `input` | Optional. A marker of the latest source input, such as the item's last update time. When it changes, a card the operator dismissed or marked done comes back as a new question. A card file without it keeps the stored one. `board-refresh` fills it from the map key `input` |
| `source_key` | Optional. The item's raw key in its source, such as `7` or `OPS-7`; only `board-refresh` fills it: never write it in a card file yourself (`sync` refuses it in a file without `--source`). Only a card with it shows the Close control, and `read` names the item by it and its first link, or `link none` |

## Rules for a good card

The operator reads the card on a phone, without your session: it must stand alone.

- One decision or one action per card. Quote the real setting or command in backticks.
- A decision card follows the template in "Write a decision card".
- For a board that the operator opens again and again to see what needs them, read `references/triage.md`.
- Name the account, host or repository. Never use an internal label such as `R17` or "the C0 plan": say the thing in words. Name another card by its title or `[[card-id]]`.
- For a change, write `Before:` (what is in place), `Now:` (what goes wrong), `Suggested:` (the new
  value), and `Why:` and `Risk:` when they help, inside `**What it is:**`. Measurements go into `evidence`.
- Every action for the operator gets a card with `blocks`, even when a guide holds the steps: a
  terminal reply scrolls away.
- Safety mechanisms that are the operator's own to manage stay off the cards as choices.
- When a "done" needs a check, check it yourself, then add --close <id> --result <id> '<what you checked>' to the ack of that batch.
- A text to paste goes in `draft`, never in a fenced block. `sync` warns when a draft starts with a label such as `DRAFT` or `Note:`.

## Write a decision card

- `title`: a question that ends in `?`.
- `summary`: four bold lead-ins, each its own paragraph, in this order. About 100 to 250 words.
  1. `**What it is:**` The thing and its state, as if the reader never saw it. Gloss a term in parentheses at first use. A product name such as `S3` goes in backticks.
  2. `**Why you are asked:**` What waits or stays open without an answer. Name another card by its title or `[[card-id]]`, never by a bare id or a plan label.
  3. `**The options:**` One bullet per option: what it changes, what it costs or needs first.
  4. `**Recommended:**` One option word for word, and one reason.
- `evidence`: 2 to 5 bullets. What you tested, what you did not test, and the file or command in backticks.
- `options`: 2 to 5 complete answers. `Other, see note` as the last one is a good default.
- Write each assumption out, so the operator can correct it.

`sync` prints one `note:` line per kind, with the count and the first three ids, for an open card that it adds or changes. It never refuses. It skips cards that carry `source_key` and cards with source `rules`. A card of kind `action` or `info` gets only the first and last note.

- A bare label (one or two capital letters and one to three digits, such as `R17`) in the title, summary or an option. A label in backticks, or glossed as `R17 (the retry limit)`, passes.
- A summary under 80 words, without the four lead-ins, or with them out of order.
- No `evidence`.
- A title that does not end in `?`.
- A `[[card-id]]` that names no card on the board.

Not checked, so check it yourself: one question per card, options that are complete answers, a named host, account or file.

### Brief for a card-writing agent

When another agent writes the cards, copy this block into its prompt:

```
You write cards for a decision board. The operator reads each card on a phone, with no session beside it.
1. Read references/cards.md of the decision-board skill first.
2. Each card stands alone. Use no internal label (R17, C3, "the plan"). Say the thing in words.
3. Name the host, account, repository or file. Gloss a term in parentheses at first use.
4. A decision card has a title that ends in ?, a summary with the four bold lead-ins, and evidence in 2 to 5 bullets.
5. One question per card. The options are complete answers. Write each assumption out.
6. Name another card by its title or [[card-id]].
7. Fix every note that sync prints.
```

## Text format

`summary`, `evidence` and text guide sections take these markers; all HTML is escaped.

| Marker | Result |
|---|---|
| A blank line | A new paragraph |
| `- ` at the start of a line | A bullet |
| `1. ` at the start of a line | A numbered step; a list starts at the number of its first line |
| A line of three backticks, then the closing line | A preformatted block with a "Copy" button, for a command or a short sample. Keep its lines under about 40 characters |
| `### ` at the start of a line | A small heading |
| `**text**`, `` `text` `` | Bold, inline code |
| `Before:`, `Now:`, `Suggested:`, `Why:`, `Risk:`, `Your answer:` at the start of a line | The label in bold |
| `[[card-id]]` in `summary` or `evidence`, not in backticks or a fence | A link that shows the title of that card and goes to it. An id that the page does not know shows as plain text |

Links go in `links`. The text takes no links except a card link, and no tables or images. `title` and `blocks` are plain text.

## Example

```json
[{"id": "backup-retention", "source": "infra", "blocks": "the nightly backup",
  "title": "Keep nightly backups for 14 days instead of 7?",
  "summary": "**What it is:** The nightly backup job on `lab-vm-01` keeps copies on a 200 GB volume (a disk used only for backups).\nBefore: `retention_days = 7` in `backup.toml`\nNow: the volume is 82 % full, and the job failed once when a large dump arrived\nSuggested: `retention_days = 14` and a second volume of 200 GB\n\n**Why you are asked:** The nightly backup waits for your answer. Without it the volume fills again and the job fails again. The card [[backup-volume-quota]] asks about the same volume.\n\n**The options:**\n- Keep 14 days, add the volume: the window doubles and the failures stop. It adds a monthly cost and needs a mount on `lab-vm-01` first.\n- Keep 7 days: no cost and no change. The job can fail again when the volume fills.\n- Other, see note: write what you prefer.\n\n**Recommended:** Keep 14 days, add the volume. It ends the failures, and the cost is small.",
  "evidence": "- Tested: `df -h /backup` shows 82 % used.\n- Tested: the log of the account `backup-runner` shows one failure, on day 9.\n- Not tested: the price of the second volume. The monthly cost is an estimate.\n- Source: `/var/log/backup/nightly.log` on `lab-vm-01`.",
  "options": ["Keep 14 days, add the volume", "Keep 7 days", "Other, see note"],
  "recommendation": "Keep 14 days, add the volume",
  "links": [{"label": "Backup job log", "url": "https://wiki.example.com/backup/nightly"}],
  "tags": ["cost"],
  "first_asked": {"date": "2026-01-15", "who": "infra-agent"}}]
```
