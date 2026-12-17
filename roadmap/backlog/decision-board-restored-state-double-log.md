---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: a restored state logs a handled-elsewhere batch twice

## Problem

After a state file is restored, `ack` on a batch that the board shows as handled elsewhere writes the
answers of that batch to `.board/decisions.md` a second time. The ledger keeps one entry for the id, so
the duplicate is a log row, not a data loss. The effect is small. The limit is documented in
`references/watch.md`.

## Reproduced

1. Ack a batch and let `read` log it to `decisions.md`.
2. Restore a state file from before that ack.
3. Run `read`. The batch shows as `[handled elsewhere]`.
4. Run `ack` on it, then `read`. `decisions.md` holds the rows of the batch twice.

A test covers these steps and asserts the second log.

## Cause

The ledger and the list of rows that wait for the log both live in `state.json`, the restored file. The
restore forgets both. `decisions.md` is no part of the state and keeps its rows. A row holds a card, an
answer, a note and a date, with no batch id, so the script cannot tell a second ack of the same batch from a
new batch with identical rows. A check of the file for identical rows is no cheap invariant: it drops a real
row when two batches carry the same rows, for example a one-answer batch sent twice on one day.

## Proposed approach

- Put a batch id in each `decisions.md` row, as a column or as a suffix.
- Let the ack of a batch handled elsewhere check that id before it queues the rows.

This is a format change of `decisions.md`, so old rows without an id need a rule: they count as unlogged.
