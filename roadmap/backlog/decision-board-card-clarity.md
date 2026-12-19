---
type: plugin
proposed_by: pepsi133
created: 2026-12-18
---

# Decision board: cards that stand alone

## Status

Not started. This note scopes the work. Nothing here is built.

## Problem

An agent posted 42 cards in one run. The operator could not answer them on a phone.
The cards used internal labels of the agent's own plan (for example `R17`, `C3`, `D1`, "the C0
proposal"), and the summaries were short. No card had `evidence`.

Measured on that card file:

- 21 of 42 cards hold a bare label of the form letter and digits in the title or summary. 9 hold one in
  the title.
- The median summary is 38 words. Only 1 card has 12 words or fewer. So a word floor alone would have
  caught almost none of them. The labels are the main fault.
- 42 of 42 cards have no `evidence`. The longest title is 90 characters.

The rule that forbids this already exists, but it is far from where an agent starts, and no code checks it.

## What the skill does today

- The rule sits in `references/cards.md`, lines 40 and 44: "it must stand alone" and "an internal label
  such as `R17` means nothing on a phone". `SKILL.md` line 37 sends the agent to that file only "If you
  write a card file yourself", and "once per session". An agent that delegates, or that skips the read,
  never meets the rule. `SKILL.md` itself has no word about card quality.
- `sync` checks structure only (`scripts/board.mjs`, `cardProblems`, line 967): id, title
  present, options count, link form, `first_asked`. It never looks at the words. It warns only about a
  draft that starts with a label (cards.md line 51). The operator can add regex `checks` in the config
  (`references/data-model.md`, "Checks"), but none ship by default, so a new board has no lint.
- Nothing pushes toward long text, and some wording pushes toward short. `title` is "at most about 90
  characters" (cards.md line 19); the hard limit in the page schema is 300. `title` and `blocks` are "plain
  text" (cards.md line 67). `evidence` "folds away" (line 20), so it reads as optional. The example card
  has a 4-line summary.
- No text tells a parent agent what a card-writing subagent needs in its prompt. The only brief in the
  skill is the watcher brief (`references/watch.md`).
- Card to card links: the page can already jump to a card (`goToCard(id)` in `assets/board.html`, line 2355)
  and scroll and flash it. Only two things use it: the "Blocked on you" and "Due today" lists, and a
  guide made with `--item <card id>`. A card text cannot link: cards.md line 67 says the text "takes no
  links". `links` accepts only `https:` hosts from `link_hosts`. The page has no `#hash` handling.

## Proposed approach (all of this is a proposal)

1. **Move the rule into `SKILL.md`.** In "Post, change or close cards", before step 1, add a short
   block: the stand-alone rule, one good card and one bad card side by side, and the line that every
   card is read on a phone with no session. The block applies also when the agent reads `cards.md`.
2. **A brief for a card-writing subagent.** One block in `SKILL.md`, a parent copies it into the prompt
   of any agent that writes cards. It says: read `references/cards.md`; no internal label, say the thing
   in words; name the host, account or file; give `Before:`, `Now:`, `Suggested:`; put numbers and
   commands in `evidence`; one question per card; the options are complete answers; the card must make
   sense to a person who has not seen the plan.
3. **A `sync` warning for bare labels.** A note line (not a refusal) for a card whose title, summary or
   options hold a token of one or two capital letters and digits (such as `R17`, `C3`) that is not in
   backticks and not defined in the same card. Print the count and the first three ids, like the draft
   warning. Keep the pattern short and make `R17` inside backticks pass, since a real config key may look
   like a label.
4. **A `sync` warning for a thin decision card.** A note line for an open `decision` card whose
   `summary` is under a word floor (a start value: 15 words) or missing. Add a second note for
   a decision card with no `evidence`, only when it has no `Before:` line. Warnings, not errors,
   so a short real question still goes in.
5. **Clickable card to card.** It has two parts:
   - A text marker in `summary` and `evidence`, for example `[[card-id]]` or `[text](card:card-id)`,
     that the page renders as a link calling `goToCard`. `sync` warns when the id is not a known card.
   - Optionally a page `#card-id` hash that opens the card on load, so the operator can share a link.
   This changes `assets/board.html`, so every operator must republish the page.

## Constraints

- One unchanged page file with no dependency and no network call (see the page tests).
- Keep `SKILL.md` short: the block is about 15 lines. The skill already costs context on every use.
- A new warning must not stop a refresh that reads a source file (`refresh.mjs map`).

## Open questions

- Is 15 words the right floor? Re-measure on a set of good cards before fixing it.
- Should the label warning apply to `first` words in options too, or only title and summary?
- A marker for card links: `[[id]]` is short to type but may clash with real text. Which one is safer?
- Should the warning become a refusal when a config key (for example `strict_cards`) is set?
- This run's cards were written by a small model that got a delegation prompt. The parent's prompt is not
  part of the skill; the brief in step 2 is how the skill can reach it. How much of the fault was the
  prompt is not measured here.
