# Later (not v1)
Features for after v1, grouped by priority. Within a group, items are in suggested build order.

## High priority

**Version history**, like Google Docs: see a note's past versions and restore one.
- A version is a full copy of the note (title and node tree, with ids, style and
  `source_page`), taken at each Save, plus one at import. Autosave drafts are not versions.
  Store it in a new `note_versions` table (numbered migration) as JSON, never as Markdown.
- History panel from the reader header: versions listed newest first with date and time;
  the student can name a version. Clicking one shows it read-only in the reader.
- Restore copies that version back as a new version, so nothing is lost and a restore can
  itself be restored. Not allowed while in edit mode.
- Versions are not searched or exported. Deleting a note deletes its versions; duplicating
  a note starts a fresh history; backups (5.4) include them.
- Keep image files that any version still uses.
- Keep every version from the last 7 days, then one a day for a month, then one a week.
  Named versions are always kept. Show history size under Settings > Storage.
- Later still: highlight what changed between two versions.

**Hoist** into a branch with a breadcrumb bar (check it does not clash with Alt+Up/Down moves).

**Branch viewer:** an outline of the topics and subtopics (chapter and heading nodes, no body
lines) under each chapter, expandable per level; clicking an entry scrolls the reader to it.
The 3.2 sidebar lists note titles only (not the chapters inside a note), so this is where
chapter jumping lives. Pairs with hoist.

**Inline formatting** (bold, italic, code, formulas): needs a rich-text `content` format, which
affects search, Markdown export and typing undo. Decide the format before copy/paste and tables,
which both depend on it.

**Copy, cut and paste rows:** with rows selected, Ctrl/Cmd+C/X/V copies the subtree (type, style,
children) in an app clipboard format plus plain text for other apps; inside a row it stays text
copy. Pasted rows get new ids, go after the current row and are one undo step. `source_page` is
kept only within the same note. Image files are copied into the target note; undo deletes them.
Cut and paste across notes acts as a move between notes. Details to plan later.

**Quality of life:** keyboard shortcuts to insert a heading, a normal block, or any new node type
(such as table). `# ` at the start of a node also turns it into a heading. No other Markdown
triggers: there are no list or quote types, and imported text really does start with `1.`.

**Drag-and-drop responsiveness:** treat each row's top and bottom halves as continuous drop
targets (no tiny gap-only hitboxes) and draw a clear, full-width accent drop line with a leading
dot whose left offset previews the target indent level as the cursor moves sideways. Add a subtle
ghost of the dragged row and auto-scroll at the viewport edges. Also covers the items left open
in 4.5 (change bar after a reorder, macOS keys).

**Next note:** at the end of a note, a quick way to move to the next note. In PDF-only view,
show a similar button on the top toolbar.

**Tables:** one `table` node per table (new node type, numbered migration if the type is
constrained). `content` is a JSON grid of plain-text cells with an optional header row; no
merged cells or per-cell style. Moves, indents and deletes as one unit; no children. Search
indexes the cell text, not the JSON. Exports as a Markdown pipe table. Detecting tables on
PDF import is a separate later step.

## Medium priority

**Equations** (calculus, chemistry). No schema change needed; re-importing the kept PDF upgrades
old notes. Needs a calculus and a chemistry fixture first.
- Sub/superscripts: detect smaller, raised or lowered characters and convert them to Unicode
  (₀–₉, ⁰–⁹, ⁺, ⁻, ⁽⁾, ⁿ) so "H₂O" and "SO₄²⁻" survive as plain text. Keep the rest as is.
- Display equations (fractions, integrals with limits, matrices, reaction conditions): detect
  maths regions by maths fonts (Cambria Math, CMMI/CMSY, Symbol), share of maths symbols and
  stacked characters; import as an image node cropped from the page render, extracted text as
  the caption.
- Equation pictures drawn over their own text (spike problem 7, fixture B): keep the picture and
  use the covered text as its caption instead of flagging it removed. This changes the CLAUDE.md
  import rule. Until then, 2.2 applies the current rule (removed, flagged, restorable).

**Home wallpaper rotation** (Home / Notebooks screen only; the notebook wallpaper stays one image).
With several images in the wallpaper gallery, a mode setting: Default (one chosen image, as
now), Cycle or Slideshow. For Cycle and Slideshow the student picks which gallery images (and so
how many) are in the set. Cycle shows a new image from the set each time the Home screen opens,
like a shuffle bag: every image once in random order before any repeats. Slideshow changes image
while Home is open; choosing it reveals a speed setting (time before the next image). Respect the
Play animations setting. New keys under `wallpaper/home/` in `ui/settings/store.py`; Reset to
defaults returns to Default. Details to plan later.

**Appearance shortcut on Home:** a brush icon in a corner of the Home / Notebooks screen opening an
appearance popover with theme presets and the wallpaper rotation set (above), so the look can be
changed without going to Settings. Details to plan later.

**UI polish:** animation tweaks and small UX improvements across the app. Details to decide;
follow `docs/design/` and respect the Play animations setting (task 5.2). Allow individual panel
customisation (colour, opacity up to a limit) and a colour per notebook card.

**Multi-file import.**

**PDF pane extras** (after 5.8): selecting and copying text from the original (pypdfium2 gives
character boxes). Until then, 5.8's "Open in PDF viewer". (Continuous scrolling was added to 5.8.)

**Bookmarks.** Details to plan later (what gets bookmarked, where the list lives).

**OCR** for scanned PDFs (new dependency: ask first).

**PPTX/DOCX import.**

**PDF export.**

## Low priority

**Cover initials for numbered names:** `initials()` in `core/library.py` takes the first letters
of the first two words, so "Programming II" gives "PI", the same as "Physics I". Skip a
trailing Roman numeral or number ("Programming II" gives "PR", like a one-word name), and keep
other words as now.

**Flashcards** (parent = question, children = answer; Ctrl/Cmd+Shift+F to flag a node).

**Drawing annotations** with a pen tablet or the mouse (Qt `QTabletEvent` gives pressure, tilt and
eraser). Details to plan later; options: a `drawing` node type, ink on image nodes, or an ink
layer over PDF pages. Strokes go in SQLite (numbered migration), export as an image. Freehand
drawing needs an exception to the "every drag has a keyboard equivalent" rule.

**Notes side by side or in tabs.** When notes are side by side, turn off the split view of note
and original PDF. Details to plan later.
