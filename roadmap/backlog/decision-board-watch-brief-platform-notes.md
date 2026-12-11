---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: tool names in the watch brief

## Problem

The watch brief in `skills/decision-board/references/watch.md` names platform tools, `ToolSearch` and
`ArtifactData`, in its text outside the "Platform execution notes" section. AGENTS.md rule 4 says that
the core text of a skill assumes no specific tool and that notes for one tool go in that section.

## Proposed approach

- Write the brief with the numbered calls of `SKILL.md` (as `P4`) in place of tool names, and move the
  tool names to "Platform execution notes".
- Keep `node S watch` printing the brief with every value filled in, and keep the tests of its text.

## Open questions

- Whether the printed brief, which the script fills, may keep the tool names, because a watcher is a
  Claude Code session by definition.
