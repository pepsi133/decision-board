---
type: plugin
proposed_by: pepsi133
created: 2026-12-18
---

# Decision board: open a card from the page address

## Status

Not started. The card rules, the `sync` notes and the `[[card-id]]` links are built (see `references/cards.md`). The `sync` notes stay warnings: no config key turns them into refusals.

## Idea

A `#card-id` at the end of the page address opens that card on load, so the operator can share a link to one card.

## Open question

The page runs in a frame of the artifact viewer. The hash of the outer address may not reach the frame. Test this on the real platform before you build it.
