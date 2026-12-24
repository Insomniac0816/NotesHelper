# UI and UX review v1 (2026-12-23)

Review of the app's screens and flows at commit `e1aca83` (after task 8.10), with a proposal for
what to change. Nothing in the code was changed. **Every task below is a proposal: no code until
its plan is approved.**

## Verdict

**About 7 out of 10.** Behaviour inside a single screen is unusually careful. The weak points are
the joins between screens, and a reader header that has collected too many buttons.

## How it was reviewed

- The real window, drawn off screen on Windows at 125% scale, with a throwaway library: six fixture
  lectures (B to G; A is a scan and was refused with the right message).
- Dark and Light, mostly at 1536 × 816 (a maximised window on the 1536 px test screen), and down to
  the smallest size the app allows (960 × 600).
- **Not reviewed:** pop-up menus as drawn, study mode, drag and drop, wallpapers, macOS.

## What works well

- **Nothing disappears silently.** Import review shows the outline, the original page and what was
  left out side by side, each item with its reason.
- **Split view** puts the note and the original PDF beside each other. It is the app's best screen.
- **Readable colours.** Main and muted text has a contrast of at least 4.7:1 on every surface of the
  default style, dark and light.
- **Wording.** Messages say what happened and what to do next.
- **Graph sketcher.** The clearest layout in the app: one panel, examples, an obvious first step.

## Findings

The priority scale is the one in [`CLEANUP_v2.md`](CLEANUP_v2.md): P1 fix soon, P2 worth doing,
P3 optional.

| # | Priority | Finding | Evidence | Now in |
|---|---|---|---|---|
| 1 | P1 | Notes cannot be searched together, and Ctrl+F does nothing | Home says "No notebooks match" for a word the database finds 160 times. `Repository.search` is written and tested, but no screen calls it | 8.23 |
| 2 | P1 | An import ends on a blank import form, not on the new note | `MainWindow._on_saved` shows the import screen, which has no "Open note" button | 8.24 |
| 3 | P1 | Leaving a review throws restored items away without asking | Restored 5 items, pressed Back: all lost, no question (`ReviewScreen.go_back`) | Dropped (was 8.25) |
| 4 | P2 | The left-out list is too long to read | Fixture B gives 714 rows, about 90 screens of scrolling | `LATER.md` (was 8.26) |
| 5 | P2 | The reader header is overloaded | 12 buttons, 11 of them icons with no label. The brightest, "+", adds a note, even while rows are being edited | 8.27 |
| 6 | P1 | Headers overlap in narrow windows | Reader below about 1130 px (1200 in edit mode), Home below about 1020 px. The app allows 960 | 8.27 (reader), 8.28 (Home) |
| 7 | P2 | Words break at ligatures in LaTeX PDFs ("dif" / "ferent") | First screen of fixtures F and G. Already in `docs/known-import-issues.md` | `LATER.md`, High |
| 8 | P2 | Home shows little about each notebook | Large blank covers, a bare date, no note count. Eight notebooks do not fit on one screen | `LATER.md`, High |
| 9 | P2 | Long notes freeze the window while they open | Fixture F (5,728 rows): 2.5 s, three runs | Already in `LATER.md` (Optimisation) |
| 10 | P3 | Small visual faults | See the next table | 8.28, 8.30 (edit bar) |
| 11 | P3 | Lines are long by default | About 140 characters a line at Reader width: Wide, the default | `LATER.md`, Optimisation |
| 12 | P3 | No shared scale for shapes and text | `qss.py` uses 18 corner radii and 14 font sizes | `LATER.md`, Optimisation |

### Small visual faults (finding 10)

| Fault | Cause |
|---|---|
| "Mathematics" shows as "Mathemati…" with free space beside it (4 of 20 common subject names) | `ElidedTitle` leaves no spare room for rounding between `sizeHint` and `_elide` |
| Dropdowns have no arrow, so they look like text fields | `QComboBox::drop-down` is styled, with no `::down-arrow` |
| An empty notebook shows a square dark slab inside its rounded panel | The style sheet names `#readerEmpty`; the widget is `readerEmptyState` |
| The edit bar takes two rows on a 1536 px screen | It needs a window about 1556 px wide. Its tests size the reader alone to 1500 px, without the 60 px side rail |
| "Color" and "colour" are both used, on the same Settings page | Older texts were never changed |

## Proposal

Start with findings 1, 2 and 3: students meet them most, and each is contained. Then the rest of
8.26 to 8.28. Each needs a decision first; the recommended answer is in bold.

### 8.23 Search all notes

The search box on Home also lists matching text from every note, grouped by note, under the
notebooks whose names match. Choosing a result opens the note at that row. Ctrl+Shift+F gets there
from anywhere, and Ctrl+F puts the cursor in the note's own find box.

- **Decide:** where results show. **On Home, in the box students already try**, or in a pop-up over
  any screen. A mockup comes first either way.
- **Cost:** medium. The database search exists; the results list and opening at a row are new.
- **Limit:** it finds saved text. An unsaved draft is not searched.

### 8.24 Import ends on the new note

After Save note, the new note opens.

- **Decide:** open it at once, or show an "Open note" button. **At once**: it is what the student
  came for. After several PDFs, the summary stays, with an "Open notebook" button.
- **Cost:** small.

### 8.25 Ask before leaving a changed review (dropped)

Dropped by the user on 2026-12-23. Few students go through the left-out list in detail, and the
crop tool (8.2) can bring back visible text and pictures from the original PDF. Instead, 8.18 adds a
setting to skip the review, with a message on saving that says how many items were left out.

### 8.26 to 8.28

- **8.26** groups the left-out list by reason ("Footer, 206"), closed at first, with Restore all.
  Moved to `LATER.md` on 2026-12-24.
- **8.27** thins out the reader header and makes it fit at 960 px. It starts from a mockup, as it
  may move buttons placed in tasks 4.6, 5.8 and 6.2.
- **8.28** fixes the faults in the second table, and Home's header.

### 8.29 and 8.30, added the same day

Agreed with the user after this review:

- **8.29** saves on leaving a note, and drops Cancel, the bar's Save and the Autosave setting. Undo and
  version history are the ways back.
- **8.30** makes the edit bar one row in every view, with a "⋯" button for tools that do not fit. It
  replaces the two-row fault in the second table.

8.29 comes first, then 8.30, then 8.27: each changes what the next one draws.

## How vibe-coded it feels: 4 out of 10

10 is fully vibe-coded. This is a judgement, not a measurement: it looks like a 6 and behaves
like a 2.

- **Feels vibe-coded:** the familiar dark, blue-accent, everything-rounded look; no shared scale for
  shapes (finding 12); features added one task at a time, each with its own button (finding 5).
  Appearance, Wallpaper and Notemate hold 29 of the 71 settings that are not shortcuts, while
  search across notes was written and never connected.
- **Does not:** undo, drafts, restorable imports, theming and error messages show real thought about
  what can go wrong.

To lower it, remove and unify before adding more.
