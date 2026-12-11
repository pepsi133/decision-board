---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: an ack ledger shared between clones

## Problem

`ack` records each batch it handles in `.board/state.json`, the ledger of one clone. A batch that the
database shows as handled and that the ledger does not hold is listed by `read` as
`[handled elsewhere]`. A clone that never acked a batch cannot know who did, so two clones of one board
each see the other's work as a notice, and a restored state shows the same notice.

## Proposed approach

- Keep the ledger of handled batch ids in the board database, in a small document next to `meta/`, as well
  as in the state file, so every clone reads one list.
- `ack` adds the id to that document in the same array that marks the batch handled.
- `read` flags a batch as handled elsewhere only when it is in neither ledger.

## Open questions

- Whether the handling session or device should be named in the entry.
- How an old board without the document behaves: the present per-clone rule can stay as the fallback.
