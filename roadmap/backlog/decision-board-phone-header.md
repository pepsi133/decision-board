---
type: plugin
proposed_by: pepsi133
created: 2026-12-11
---

# Decision board: a smaller page header on a phone

## Status

Not started.

## Problem

On a phone the page header takes about a quarter of the screen, and it stays there while the content
scrolls. `header.bar` is `position: sticky` at the top and holds, in order: the wake bar, the title row
(title, sync state, Refresh), and a row with the counters (Needs you, Info, Unsent), the Last sent and
Refreshed texts, Send and Wake the agent, then a wake state line. Under the app bar it measures about
28 % of the page area on a 1080 by 2340 screen. At the top of the page the status strips (Due today,
Blocked on you) and the rows of filter chips and tabs come next, so the first card starts at about 70 %
of the screen height. A long card or a guide is hard to read in the strip that is left.

The page has no compact mode today. The only media queries are the dark colour scheme, a side column
from 1280px wide, `pointer: coarse` (44px touch targets, which make the header taller on a phone) and
reduced motion. No code reacts to scrolling to change the header. The page does measure the header
height at run time to place scroll targets below it.

A tap on a filter chip or a guide chip takes the page back to the top. The page code has no scroll-to-top call
for it, so the likely cause is the redraw of the list, which changes the height of the document.
This is not confirmed.

## What the operator wants

The header collapses when the operator scrolls down, or it is smaller, so that the content has the screen.

## Proposed approach

Options, which can be combined:

- On narrow screens the header is not sticky, except one thin row with Needs you, Unsent and Send.
- The header collapses on scroll down and comes back on scroll up.
- Last sent, Refreshed, the sync state and the wake state move into a details row that opens on a tap.
- Send stays reachable at all times, because it is the main action.
- Fewer rows of chips: one row that scrolls sideways, or a fold.
- The scroll targets (the Needs you button, a jump to a card) keep using the measured header height, so
  they stay right with a collapsed header.

## Constraints

- One unchanged page file with no dependency and no network call.
- It must work in the phone app webview and in a desktop browser. The side column from 1280px wide uses
  the header height (`--hdr`) for its own sticky offset.
- The 44px touch targets stay on a coarse pointer.
- The page tests do not render a browser, so the layout is checked by hand on a phone and on a desktop.

## Open questions

- Which parts stay visible while the page scrolls: Send and the Unsent count only, or Needs you too?
- Should a tap on a filter chip keep the scroll position?
- Should the chips be one row that scrolls sideways?
- Should a collapsed header come back on any scroll up, or only at the top of the page?
