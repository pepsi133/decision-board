---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: a listener session that rings the working session

## Status

Parked. The default wake mode is `off`, and `poll` is the way to be told while a session stays open.

## Problem

A comment that the page posts starts a turn only in a session that uses the built-in artifact tools.
A session that has the database connector (the claude-artifacts MCP server) attached replaces those
tools, records the comment and starts no turn. So the session that works on the board is not woken by
a Send, and the poll watcher costs queries on every poll.

## Proposed approach

- A second, small session on a cheap model, started without the connector, holds the comment watch on
  the board page. It is the listener.
- On a wake the listener passes a fixed bell to the working session, for example a line typed into its
  terminal or a file that the working session reads. The bell carries no comment text, so no text from
  the page reaches a shell or a prompt.
- The working session reads the board when the bell arrives, as it does on "I answered".

## Open questions

- How the bell reaches the working session on each terminal, and how to stop it typing into a pane that
  the operator is using.
- Who restarts the listener when its watch stops, because the agent cannot re-arm a stopped watch alone.
- Whether the cost of a second session is lower than one poll interval of the watcher.
