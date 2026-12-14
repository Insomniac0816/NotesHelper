# Tasks

## 0. Setup and risk check
- [x] 0.1 Set up the uv project, PySide6 window, ruff, mypy and pytest. *Check: app opens, tests run.*
- [x] 0.2 Collect 5-10 real lecture PDFs (slide exports, Word exports, watermarked, two-column) in `fixtures/`.
- [x] 0.3 Extraction spike: dump text, font size, position and images with pypdfium2.
      *Check: headings are distinguishable on most fixtures. If not, revisit the library before building UI.*
- [x] 0.4 UI spike: one card block with inline editing and drag to reorder in Qt.
      *Check: it looks close to the mockup.*

## 1. Core data
- [x] 1.1 SQLite schema and migrations for notebooks, notes, nodes.
- [x] 1.2 Tree operations: insert, move, indent, outdent, delete, drop. *Check: tests cover cycles and subtrees.*
- [x] 1.3 Undo / redo command stack.

## 2. PDF import
- [x] 2.1 Extract lines and images with page positions.
- [x] 2.2 Remove watermarks, headers, footers, page numbers. *Check: none left in fixtures, no body text lost.*
- [x] 2.3 Build hierarchy from font size, numbering, bullets and indentation.
- [x] 2.4 Merge headings repeated across slides ("Memory", "Memory (cont.)").
- [x] 2.5 Import screen: pick or drop file, progress, errors.
- [x] 2.6 Review screen: original page beside the tree, restore removed items, confirm.

## 3. Library and reader
- [x] 3.1 Notebooks grid: create, rename, cover, duplicate, delete, search, filter.
- [x] 3.2 Reader with collapsible sidebar (note titles only).
- [x] 3.3 In-note search with next / previous.

## 4. Editor
- [x] 4.1 Edit mode: inline text editing, Save, Cancel, autosave.
- [x] 4.2 Toolbar: block type, size, colour, indent, outdent, insert, delete.
- [x] 4.3 Multi-select (Shift and Ctrl/Cmd click).
- [x] 4.4 "Move under..." to link selected nodes to a parent.
- [x] 4.5 Drag to reorder and re-parent, with a drop indicator.
- [x] 4.6 Blank notes: write a note from scratch, with no PDF.
      *Check: a saved blank note survives a restart; Cancel on an untouched one leaves nothing.*

## 5. Finish v1
- [x] 5.1 Markdown export with images folder.
- [x] 5.2 Settings: appearance, reading layout, editor, import and export defaults, storage, shortcuts.
- [x] 5.3 Help: empty states, tooltips, getting started notebook, editing guide, one-time tips.
- [x] 5.4 Backup and restore, with automatic backups.
- [ ] 5.5 Test with a 200-page PDF; use model/view widgets or lazy loading if slow.
- [ ] 5.6 Installers for macOS and Windows.
- [ ] 5.7 README for users: install, quick start, screenshots, licence.
- [x] 5.8 Original PDF in the app: beside the note (Split) or across the reader (PDF only),
      plus "Open in PDF viewer". *Check: every page can be reached, in reading and edit mode.*
- [x] 5.9 Edit mode polish: the focus stays in the note after toolbar actions, the edit bar stands
      out from the note, and the edit button shows a checkmark while editing.
- [ ] 5.10 Hardening from docs/edge-cases.md: database busy timeout, one running copy,
      delete unused pictures. *Check: two launches give one window; unused pictures go at startup.*
- [ ] 5.11 Leave Settings back to where you were: the rail icon again, Ctrl/Cmd+, , Esc or the
      close button. *Check: a note comes back at the same place; a deleted notebook leads to Notebooks.*

## Later (not v1)
OCR, PPTX/DOCX import, PDF export.
PDF pane extras (after 5.8): selecting and copying text from the original (pypdfium2 gives
character boxes). Until then, 5.8's "Open in PDF viewer". (Continuous scrolling was added to 5.8.)
Flashcards (parent = question, children = answer; Ctrl/Cmd+Shift+F to flag a node).
Version history, like Google Docs: see a note's past versions and restore one.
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
Hoist into a branch with a breadcrumb bar (check it does not clash with Alt+Up/Down moves).
Branch viewer: an outline of the topics and subtopics (chapter and heading nodes, no body
lines) under each chapter, expandable per level; clicking an entry scrolls the reader to it.
The 3.2 sidebar lists note titles only (not the chapters inside a note), so this is where
chapter jumping lives. Pairs with hoist.
Inline formatting (bold, italic, code, formulas): needs a rich-text `content` format, which
affects search, Markdown export and typing undo.
Tables: one `table` node per table (new node type, numbered migration if the type is
constrained). `content` is a JSON grid of plain-text cells with an optional header row; no
merged cells or per-cell style. Moves, indents and deletes as one unit; no children. Search
indexes the cell text, not the JSON. Exports as a Markdown pipe table. Detecting tables on
PDF import is a separate later step.
UI polish: animation tweaks and small UX improvements across the app. Details to decide;
follow `docs/design/` and respect the Play animations setting (task 5.2).
Equations (calculus, chemistry). No schema change needed; re-importing the kept PDF upgrades old notes.
Needs a calculus and a chemistry fixture first.
- Sub/superscripts: detect smaller, raised or lowered characters and convert them to Unicode
  (₀–₉, ⁰–⁹, ⁺, ⁻, ⁽⁾, ⁿ) so "H₂O" and "SO₄²⁻" survive as plain text. Keep the rest as is.
- Display equations (fractions, integrals with limits, matrices, reaction conditions): detect
  maths regions by maths fonts (Cambria Math, CMMI/CMSY, Symbol), share of maths symbols and
  stacked characters; import as an image node cropped from the page render, extracted text as
  the caption.
- Equation pictures drawn over their own text (spike problem 7, fixture B): keep the picture and
  use the covered text as its caption instead of flagging it removed. This changes the CLAUDE.md
  import rule. Until then, 2.2 applies the current rule (removed, flagged, restorable).
Drawing annotations with a pen tablet or the mouse (Qt `QTabletEvent` gives pressure, tilt and
eraser). Details to plan later; options: a `drawing` node type, ink on image nodes, or an ink
layer over PDF pages. Strokes go in SQLite (numbered migration), export as an image. Freehand
drawing needs an exception to the "every drag has a keyboard equivalent" rule.
Home wallpaper rotation (Home / Notebooks screen only; the notebook wallpaper stays one image).
With several images in the wallpaper gallery, a mode setting: Default (one chosen image, as
now), Cycle or Slideshow. For Cycle and Slideshow the student picks which gallery images (and so
how many) are in the set. Cycle shows a new image from the set each time the Home screen opens,
like a shuffle bag: every image once in random order before any repeats. Slideshow changes image
while Home is open; choosing it reveals a speed setting (time before the next image). Respect the
Play animations setting. New keys under `wallpaper/home/` in `ui/settings/store.py`; Reset to
defaults returns to Default. Details to plan later.
Appearance shortcut on Home: a brush icon in a corner of the Home / Notebooks screen opening an
appearance popover with theme presets and the wallpaper rotation set (above), so the look can be
changed without going to Settings. Details to plan later.
Copy, cut and paste rows: with rows selected, Ctrl/Cmd+C/X/V copies the subtree (type, style,
children) in an app clipboard format plus plain text for other apps; inside a row it stays text
copy. Pasted rows get new ids, go after the current row and are one undo step. `source_page` is
kept only within the same note. Image files are copied into the target note; undo deletes them.
Cut and paste across notes acts as a move between notes. Details to plan later.
`# ` at the start of a node turns it into a heading. No other Markdown triggers: there are no
list or quote types, and imported text really does start with `1.`.
