---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: a listener session that rings the working session

## Status

Parked. The default wake mode is `off`, and `poll` is the way to be told while a session stays open.

## Problem

Send posts no comment, so no session can listen for one. A session that works on the board learns of a
Send only from a poll watcher, which costs a query on every poll, or when the operator tells it in chat.

## Proposed approach

- A second, small session on a cheap model holds a cheap trigger for the board. It is the listener.
- On a trigger the listener passes a fixed bell to the working session, for example a line typed into its
  terminal or a file that the working session reads. The bell carries no text from the page, so no text
  from the page reaches a shell or a prompt.
- The working session reads the board when the bell arrives, as it does on "I answered".

## Open questions

- What the trigger is, now that the page posts no comment.
- How the bell reaches the working session on each terminal, and how to stop it typing into a pane that
  the operator is using.
- Who restarts the listener when it stops.
- Whether the cost of a second session is lower than one poll interval of the watcher.
