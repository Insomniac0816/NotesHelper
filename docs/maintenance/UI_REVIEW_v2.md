# UI and UX review v2 (2026-12-24)

Review of the app's screens at commit `9021152` (release 1.3.0), with a proposal for what to
change. Nothing in the code was changed. **Every fix below is a proposal: no code until its plan is
approved.** The previous review is [`UI_REVIEW_v1.md`](UI_REVIEW_v1.md).

## Verdict

At normal window sizes 1.3.0 is in good shape, and the Workshop looks like part of the same app. The
real faults are in **small windows**: the app allows 960 px, but three screens need more and cut
off their right side. The rest is small.

## How it was reviewed

- The real window from a copy of the release, drawn off screen at 125% scale in Windows' own font,
  with a throwaway library: five fixture lectures, the two Office samples, a few flashcards and a
  concept map.
- 80 pictures: Home, import, reader, Workshop and Settings at 1536 × 816 in Dark and (not Settings)
  Light, and at 960 × 600 in Dark. Also search results, three menus and three pop-ups or panels.
- Widths were measured in steps of 20 px, by finding buttons that reach past what is shown.
- **Not reviewed:** a real screen, 100% or 150% scale, macOS, other styles, wallpapers, the
  notemate, drag and drop, the import review, and animations.

## Findings

P1 fix soon, P2 worth doing, P3 optional.

| # | Priority | Finding | Evidence |
|---|---|---|---|
| 1 | **P1** | Settings is cut off in small windows, with no way to scroll sideways | Below about 1000 px (1020 with a long user name). At 960, 38 to 54 px are missing: "System" in the Theme switch and the ends of other controls |
| 2 | **P1** | Split cuts off the PDF side in small windows | Below about 1080 px with the sidebar open. At 960, 58 px are missing |
| 3 | P2 | Version history is cut off in small windows | Below about 1060 px with the sidebar open. At 960 its close button is out of sight |
| 4 | P2 | Search results can be rows that say only the word searched for | "cache": 4 of the 5 rows shown are just "Cache". "database" and "atom" gave useful rows |
| 5 | P3 | The notebook's name in search results has square corners | Every other label like it is round. Its corner radius is 13 px, more than half its height |
| 6 | P3 | A Study button that is off can hardly be read | Contrast 1.8:1 in Dark and 1.5:1 in Light |
| 7 | P3 | "Graph sketcher" shows as "Grap…tcher" when it is the open tool | At 960 px |
| 8 | P3 | The import form looks unfinished beside the rest | Smaller text and buttons, in the top left of an empty window |
| 9 | P3 | On Home, the scroll bar touches the last column of cards | At 1536 px, Dark and Light |
| 10 | P3 | The "8 notebooks" label is far taller than the app's other labels | Home, every size |
| 11 | P3 | The ⋮ on the style cards does not match the one on notebook cards (noticed by the user) | Same icon, but the button has no style of its own, so Qt draws its plain one: a square with a thin border, right under the tick (`StyleTile`, `ui/settings/appearance.py:138`) |

## Proposal

**Now tasks of v1.4 (2026-12-24):** 1 to 7 and 9 to 11 are task 9.3, and 8 is part of 9.16. The fixes in
[`CLEANUP_v3.md`](CLEANUP_v3.md) are tasks 9.1, 9.2 and 9.17.

- **1:** let the data folder's path wrap or shorten in the middle, and let the style cards go to one
  column. Those two set the width; everything else fits.
- **2 and 3:** close the sidebar by itself when the window is too narrow for what is open, and open
  it again when there is room. **Decided by the user (2026-12-24)**, over a larger smallest window:
  1080 px does not fit half of a 1920 px screen.
- **4:** show the heading above a very short row. **Decided by the user (2026-12-24)**, over putting
  fuller rows first.
- **5, 6, 7, 9, 10 and 11** are a line or two each. For 11, use the notebook card's button style
  (`cardMenu`). For 6, Study stays greyed out, as decided in 6.17,
  only readable.
- **8** can wait for 9.16: since 8.32 most imports start inside a notebook.

A test that opens each screen at 960 px and fails if a button is cut off would have caught 1 to 3,
and is worth adding with them.

## Findings of v1, now

| v1 | State in 1.3.0 |
|---|---|
| 1 search in all notes, 5 reader header | Done, seen working |
| 2 import ends on the new note | Done (8.24). Not tried again here |
| 3 question on leaving a review | Dropped by the user |
| 4 long left-out list | In `LATER.md`; the review is now off by default |
| 6 headers overlap in narrow windows | Fixed: both headers fit at 960. What is under them does not always (1 to 3 above) |
| 7 words break at ligatures | Still there, on the first screen of the Chemistry lecture. `LATER.md`, High |
| 8 Home says little about a notebook | Still there: eight notebooks do not fit on one screen. `LATER.md`, High |
| 9 long notes open slowly | Not measured again. `LATER.md` |
| 10 small visual faults | Seen fixed: dropdown arrows, the edit bar in one row, an empty notebook's panel |
| 11 long lines, 12 no shared scale | Still there. `LATER.md` |

Of these, 7 and 8 are what a new student meets first. They are now tasks 9.4 and 9.6.
