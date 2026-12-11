---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: the board as an installed desktop app that starts sessions

## Status

Experiment only. The present launcher (`launcher/`) stays the supported way to start a session from a card.

## Problem

An artifact that declares the desktop capability can be installed as an app in the Claude desktop app.
With full access its page can run commands, so a card could start a session without a separate helper
program. Full access removes the exact-words confirm of the launcher: nothing in the platform asks before
the page runs a command, so any confirm is the page's own design. An allow lasts only until a newer
published version of the artifact loads.

## Proposed approach

- Build a prototype page that runs fixed commands from a list, with its own confirm window, and measure
  what the platform asks and when.
- Compare it with the launcher on the guardrails in `launcher/README.md`: an allowlist the operator owns,
  names only in the request, rate limits and a confirm on every entry.

## Open questions

- Whether the desktop app can hold the same guardrails without a config file that the operator owns.
- Which platforms the desktop app supports, because the launcher covers Windows with WSL and macOS.
