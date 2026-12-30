# UI review v3 (2026-12-30)

How the app looks at commit `4f896fd` (after task 9.13), with a check for how much it looks like a
generic, AI-made app. It was written before any code changed. The user approved the proposal the same day;
"What was done" at the end says what came of it. How the app feels to use is in
[`UX_REVIEW_v1.md`](UX_REVIEW_v1.md), and speed is in [`CLEANUP_v4.md`](CLEANUP_v4.md). The previous
review is [`UI_REVIEW_v2.md`](UI_REVIEW_v2.md).

## Verdict

The look is consistent, and it holds up in Light, Dark and Sakura. Two pop-ups are really broken: Keyboard
shortcuts at every size, and Customise in small windows. The rest is small.

**Does it look AI-made? Partly.** The wording and the features do not. The shapes do: nearly everything is a
rounded box or a pill, and Settings explains itself too much. See "The AI look" below.

## How it was reviewed

- The real window, drawn off screen at 125% scale in Windows' own font, with a throwaway library.
- 47 or more screens and pop-ups in each of four looks: Default Dark and Default Light at 1536 × 816,
  Default Dark at 960 × 600, and Sakura Light at 1200 × 720.
- Text contrast was worked out for all 8 styles, in Light and Dark: normal and muted text on the four main
  backgrounds is always 4.5:1 or better.
- **Not reviewed:** a real screen, 100% or 150% scale, macOS, wallpapers, the notemate, imported or
  customised styles, and animations. The other six styles were checked for contrast only.

## Findings

P1 fix soon, P2 worth doing, P3 optional.

| # | Priority | Finding | Evidence |
|---|---|---|---|
| 1 | **P1** | Keyboard shortcuts pop-up: the last key of nearly every Editing shortcut is cut off ("Ctrl +") | Every size and style. The columns need 874 px and get 842, and the sideways scroll bar is turned off (`ui/help/shortcuts_popup.py`) |
| 2 | **P1** | Customise pop-up: the six panel rows are squashed over each other in small windows | It needs 697 px of height and does not scroll. At 960 × 600 it gets 568: the colour chips overlap and "Reset" cannot be read |
| 3 | P2 | Clicking a heading while reading draws a separate blue frame round every box under it | Clicking the title of a test note outlined the whole page, in many pieces with gaps between them |
| 4 | P2 | Tags pop-up looks unfinished | The "⋯" buttons are Qt's plain squares (the same fault as v2's item 11), the list is a square, mostly empty slab, and an unticked box cannot be seen in Dark |
| 5 | P3 | The Card box button is a square among round buttons in small windows | At 960 px, where it shows only its icon. Its `iconOnly` rule in `qss.py` sets no corner of its own |
| 6 | P3 | In the diagram pop-up, the hint covers the drawing | At 960 px, over point B and "4 cm" |
| 7 | P3 | In the graph sketcher, the round buttons cover axis labels | At 960 px |
| 8 | P3 | The board's tool buttons are a little too narrow for their icons | 1 px at 1536, 3 px at 1200 and 960 |
| 9 | P3 | "✎ Edit" sits left of the middle of its button | Every size: the button keeps the width of its longest text |
| 10 | P3 | Two things can hardly be seen | "Copy to my notebooks" on the practice banner, and the "<1 min read" label of an empty notebook |
| 11 | P3 | Pop-ups do not match each other | The ✕ has two shapes and sizes, and the import pop-up has an empty strip under its button |
| 12 | P3 | The hint in the Home search bar is cut off | "Search notebooks an…" at 960 px |
| 13 | P3 | Mixed wording | "New Notebook" beside "New note" and "New board"; "Organize" and "licenses" in an app that writes "colour" and "customise" |

The search bar in Settings also differs from the one in a note. That is already in task 9.18.

## The AI look

### What looks generic

| # | What | Where | Suggestion |
|---|---|---|---|
| A | A box in a box in a box | Everywhere: 171 lines in `qss.py` set a corner radius. In a note, blocks sit on cards, on a panel, on the window | Give plain blocks no box of their own. Keep boxes for callouts, tables and pictures, so that a box means something |
| B | Everything is a pill, so nothing stands out | Reader header: up to nine rounded buttons in a row, all the same grey | Drop the grey fill from icon buttons until the mouse is on them. Keep a fill for Edit only |
| C | Settings says things twice | "APP / Appearance / Theme / Theme" is four titles for one switch. "About" has a group named "About" | Drop the small capitals above the titles, and any group title that repeats its only or first row |
| D | An icon and a grey sentence on every setting | All of Settings. Every shortcut has the same keyboard icon | No icons on the rows. Keep a sentence only where the name is not clear by itself |
| E | Filler text | About: "Organize notebooks, notes, and figures." and "A study workspace built for desktop." | Remove both. "Works offline: no accounts, no tracking." is a real fact, so it stays |
| F | Counts in pills beside titles | "8 notebooks", "~2 min read" | Plain muted text, without the pill |
| G | The notebook's name twice | "Maths" in the header, "MATHS" in the sidebar | Say "Notes" in the sidebar |
| H | Pale blue on dark navy, the most common look of such apps | Default Dark, which is what a new student sees first | Leave it. It is the approved design, and the other styles have their own character |
| I | Callouts with a coloured left edge, an icon and a tint | Notes | Leave them. Students know this from other note apps, and the colours have a meaning |

### What does not

- No gradients, purple, glass effects, emoji or marketing talk.
- The messages are concrete: "The folder can't be moved: a database in a cloud-synced folder can be
  corrupted."
- Real features of its own: Split with the original PDF, the graph sketcher, geometry diagrams, maths fonts.
- Styles with a character of their own (Sakura, Grimoire, Citrus), and an own logo.

### If only three are done

C with D, then E, then A. Settings is where the app looks most generated, and A changes the page that
students look at the most.

## Proposal

1. **In task 9.17:** findings 1 to 13. They are faults or small corrections, not a new look.
2. **In 9.17 too, as text only:** E.
3. **A new task before 9.18:** A, B, C, D, F and G, with a mockup to approve first, as in 9.16. They change
   the look, and 9.18 writes the guide and 9.19 takes the screenshots, so they should come before both.
4. **Leave as they are:** H and I.

## What was done

- **In 9.17:** findings 1 to 10, 12 and 13, and E of the AI look.
- **11, in part:** the ✕ of the shortcuts pop-up now matches the other pop-ups (round, 40 px). The import
  pop-up keeps its 48 px ✕, chosen in 9.29 as it is easy to hit. Its empty strip is the room for the progress
  text, so that the Import button never moves.
- **Seen while fixing 2:** the round handles of the opacity sliders were cut off at the top and bottom.
- **A, B, C, D, F and G** were done in task 9.30, as approved from before and after pictures. H and I stay as
  they are.
