---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: a restored state logs a handled-elsewhere batch twice

## Problem

After a state file is restored, `ack` on a batch that the board shows as handled elsewhere can write the
answers of that batch to `.board/decisions.md` a second time. The ledger keeps one entry for the id, so
the duplicate is a log row, not a data loss. The effect is small.

## Proposed approach

- Reproduce with a test: ack a batch, restore an older state, ack the same batch again.
- Make the log write check the id of the batch, as the ledger does.

## Open questions

- Whether the cause is the ledger or the `unlogged` list of the state. This entry was not reproduced at
  this commit, so read it as a report to verify.
