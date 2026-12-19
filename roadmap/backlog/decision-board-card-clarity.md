---
type: plugin
proposed_by: pepsi133
created: 2026-12-18
---

# Decision board: cards that stand alone, what is not built

## Status

The stand-alone rule, the decision card template, the brief for a card-writing agent, the `sync` notes and the `[[card-id]]` links are built (see `references/cards.md`). This entry holds only what is left out.

## Not built

- **A `#card-id` hash on load.** The page would open the card of the hash, so the operator could share a link. An artifact page runs in a frame, so the hash may not reach it. Test this in a real session first.
- **`strict_cards`.** A config key that turns the `sync` notes into refusals. The notes only warn. Decide after some runs show how often a real card trips one.
- **A link marker with a custom text**, such as `[text](card:card-id)`. The link shows the title of the card.
- **A check of the options**, one question per card, and a named host or file. These stay with the agent.
- **Notes for cards from `refresh.mjs map`.** A card with `source_key` is skipped on purpose.

## Open questions

- Is 80 words the right floor? It comes from a set of good cards that start at about 100 words.
- Should the label note also cover the title of a guide?
