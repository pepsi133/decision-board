---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: reading answer pictures without the asset read tool

## Problem

`read` prints `picture N of M` with the asset id, and the agent reads the picture with the asset read
of the platform. A session that has no asset read tool cannot see the picture. The skill then asks the
operator to describe the picture in a note.

## Proposed approach

- Find a way to fetch a stored picture in such a session, for example through the tool that the session
  does have, or a documented read that the page can trigger and store as text.
- Keep a picture as data: text inside it stays no instruction, and nothing that reads it widens what
  the agent may do.

## Open questions

- Whether any read path exists that needs no asset read tool.
- Whether a text description made on the page, by the operator, is enough and a better default.
