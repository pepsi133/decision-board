---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: unused code on the page

## Problem

Two parts of `skills/decision-board/assets/board.html` are never reached by the page:

- The `assign` entry of the Undo anchors (`UNDO_AT` and `undoAnchor`). The Assign select calls
  `setControl` with no undo, and `setControl` returns early for an assign, so `undoAt` is never
  `"assign"`. The same holds for the `close` entry. `tests/render-test.js` pins these entries.
- The `openCount` helper. Only `tests/model-test.js`, `tests/controls-test.js` and `tests/move-test.js`
  call it.

## Proposed approach

- Remove the dead entries and the helper, and change the tests that pin them.
- Keep `needCount` and `infoCount`, which the page uses.
