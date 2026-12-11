---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board launcher: a Linux desktop

## Problem

On plain Linux the helper has no confirm window, so no entry opens (see "Platform support" in
`launcher/README.md`). There are no install and uninstall scripts for a Linux desktop, and no handler
registration for the `board-launcher` scheme.

## Proposed approach

- A confirm window through a dialog program that the desktop offers, with no default that opens an
  entry and a timeout that refuses.
- A scheme handler as a `.desktop` file and `xdg-mime`, installed and removed by scripts that the
  operator runs.
- Terminal entries for a terminal program that the operator names, as words in the config.
- Tests like those of the other platforms, run on Linux in CI.

## Open questions

- Which dialog programs to support, and what to do when none is installed.
- How to start a terminal tab on desktops that have no common command for it.
