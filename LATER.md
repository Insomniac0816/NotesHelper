# Later
Features not yet in a version, grouped by priority (v1.2's are tasks 7.1-7.15 in `TASKS.md`).
Within a group, items are in suggested build order.

## High priority

**Cleanup v2** (do first). Work through
[`docs/maintenance/CLEANUP_v2.md`](docs/maintenance/CLEANUP_v2.md) as v1 was done in task 7.1:
P2 items first, P3 only where it touches code changed anyway. Students see no difference
unless an item says so; ask before any behaviour change it lists as needing a decision. Mark
each item done in `CLEANUP_v2.md`. Done when lint, mypy and the full test suite pass on an idle
machine.

**PDF pane extras: crop tool** (after 5.8). A crop mode in the original PDF pane: drag a
rectangle on a page (or with the keyboard: arrow keys move and resize it, Enter confirms, Esc
leaves crop mode), then pick what to do with it. Until then, 5.8's "Open in PDF viewer".
(Continuous scrolling was added to 5.8.)
1. **Insert as cropped image** (no new dependency). Render just that box with pypdfium2 at 2x
   to 3x zoom into a PNG, so diagrams, schematics and formulas stay sharp, and insert it
   through the 6.5 picture paste path (`PastedPictures` in `core/toolbar.py`) with
   `source_page` set. One undo step.
2. **Extract text in box** (no new dependency). Keep the characters whose pypdfium2 boxes
   (`PdfTextPage`) fall inside the rectangle and insert them as lines with `source_page` set.
   Works on tables, side-by-side columns and callouts, where normal text selection runs
   across both columns. Apply the import rules: skip invisible text and text covered by an
   image drawn on top.
3. **Text from a picture** (scanned pages, or a box with no text layer): needs OCR, so it
   waits for the **OCR** item below. Until then, a box with no text offers only option 1
   and says why.

Edge cases (each one gets a test):
- **No text in the box** (empty area, or only a picture): check before offering the actions.
  Disable "Extract text" with a tooltip saying the box has no selectable text (after OCR:
  offer option 3 instead). Never insert an empty line.
- **Only hidden text** (invisible, or under an image on top): treat as no text, same message.
- **Box cuts through characters or words:** keep a character when most of its box (its
  centre) is inside, so the result does not depend on a pixel either way.
- **Mixed text and picture:** extract only the text; the student can crop again as an image.
- **Tiny box** (a click or a few pixels): ignore it and stay in crop mode, nothing inserted.
- **Box off the page or across two pages** (continuous scroll): clip to the page where the
  drag started.
- **Huge image** (whole page at 3x): cap the pixel size so the PNG stays reasonable.
- **Rotated page:** map the box through the page rotation before reading characters.
- **Reading order:** follow the PDF's text order (top to bottom within a column). For a box
  spanning two columns, decide when planning whether to keep that order or sort by position.
- **No PDF** (blank note) or original missing: the crop tool is not offered.
- **Not in edit mode:** inserting enters edit mode first (or the action is disabled; decide
  when planning), and focus ends on the inserted row.

**Bookmarks.** Mark rows to come back to (an exam topic, a part not understood) and jump back
from one list. Open questions, with suggested answers in brackets (drafted for v1.2, then
deferred):
- What gets bookmarked: [any row (node), not a PDF page]. PDF pages too?
- Scope of the list: [per notebook, grouped by note], or per note, or across all notebooks.
- Where the list lives: [a Bookmarks section in the reader's sidebar under the notes], or a
  popover from the header.
- Added while reading, outside edit mode? [Yes: not note content, so no Save; stored at once,
  with its own undo step.] Or only in edit mode with Save and Cancel.
- Storage: [a numbered migration adding a `bookmarks` table (node id, created time), which keeps
  bookmarks out of version history], or a column on the node.
- A bookmarked row deleted, undone or restored from version history: [the bookmark goes with
  the row and comes back with undo; a version restore keeps bookmarks whose rows still exist].
Bookmark from the row ⋮ menu, a button and a shortcut; a small marker on bookmarked rows; the
list jumps to the row (unfolding and un-hoisting as search does) with the focus on it. Not
exported, not searched. Update `docs/data-format.md`.

**OCR** for scanned PDFs and the crop tool's option 3 (new dependency: ask first). Fully
offline on CPU, English and Chinese, no PyTorch in the PyInstaller build. Candidates:
RapidOCR (`rapidocr_onnxruntime`, Apache-2.0) or Tesseract (Apache-2.0, but an external
binary to bundle). Check licences (the engine, its models and every
dependency it pulls in; no AGPL or GPL), installer size, speed and English and Chinese accuracy
before choosing, and write the comparison in `docs/`.
- Scanned import: pages with no text layer (or only a full-page picture) are rendered and run
  through OCR in the import worker, with progress and Cancel, then the usual cleaning and tree
  building; mixed PDFs OCR only the pages that need it. Decide how to show that recognised text
  is less certain (a notice, or low-confidence lines flagged). Changes the CLAUDE.md scanned-PDF
  rule. Needs a scanned fixture (English and Chinese pages).

**PPTX/DOCX import** (new dependencies: ask first). Candidates `python-pptx` and `python-docx`
(both MIT; check what they pull in); read the files directly for real structure, never convert
through LibreOffice (an app for students to install).
- Slide titles become chapters or headings, bullets lines at their levels; Word heading styles
  become headings, lists lines; tables become 6.9 tables; pictures image nodes with alt text as
  the caption. Speaker notes: skip or import as flagged lines (decide when planning).
- `source_page` is the slide number for PPTX; Word has no fixed pages (NULL or section number,
  decide when planning). Keep the original file with the note.
- No PDF pane for these notes: hide the view buttons or say why; "Open in PDF viewer" becomes
  "Open original". Every place that assumes `source_pdf` is a PDF (pane, view sync, crop tool,
  backup, export) needs checking; a numbered migration if the schema changes.
- Slide-master footers and slide numbers are flagged, not dropped silently. Old `.ppt`/`.doc`
  get a "save as .pptx/.docx first" message. Multi-file import (7.11) accepts both.
- Needs a PPTX and a DOCX fixture with expected output.

**Live linked scrolling in Split** (after 6.12). A "Link" toggle in the PDF pane's toolbar
(theme-token icon, a key too): while on, turning the pane's page scrolls the note to that
page's first row, and scrolling the note turns the pane to the top row's page, using 6.12's
rules for pages with no rows, collapsed parents and focus mode. Guard against feedback loops
(a move caused by the link must not move the other side back), and pause following while the
student is typing in edit mode or dragging rows, so the note never jumps under the cursor.
Off by default; its state kept in the view settings with the mode. Details to plan later.

**Fonts per language** (after 6.11). Let students choose how each language in their notes
looks from Settings, without touching code. Under 6.11's note font, a short list "Font for
other languages": each entry is a writing system (Chinese, Japanese, Korean, Arabic,
Cyrillic, ...) and a font, with Add and Remove (default: empty, the system's choice). Rows
then get `setFamilies([note_font, *language_fonts])`, so each character draws in the font for
its language, even within one sentence. Qt already falls back per character on its own
(Chinese in Segoe UI shows in Microsoft YaHei on Windows), so this is about *which* font, not
about text showing at all. For each language, list only fonts that hold it (`QFontDatabase`
writing systems), and skip a font that is not installed, as 6.11's `resolve_family` does.
Show a sample line in each language so the choice is visible before saving. Put it in
`settings.ini` and the 5.4 backup. No font per selection: two fonts for one language inside a
note is rare, and it would clutter the Format menu and not survive Markdown export.

**Font per notebook** (after fonts per language). An optional font for a whole
notebook, set from its ⋮ menu (empty: use the Settings font). Per notebook, not per note: a
notebook is a subject, and a Mandarin course wants the same font in every chapter. Needs a
numbered migration (a nullable column on `notebooks`), an entry in `docs/data-format.md`, and
a fallback when the font is not installed on this computer (a restored backup on another
machine). Markdown export drops it.

**Cover initials for numbered names:** `initials()` in `core/library.py` takes the first letters
of the first two words, so "Programming II" gives "PI", the same as "Physics I". Skip a
trailing Roman numeral or number ("Programming II" gives "PR", like a one-word name), and keep
other words as now.

**Credit-line watermarks imported as lines.** A student's PDF had a repeated credit line
in its text that came through as ordinary lines in the note, not flagged as a watermark. The
wording is not the cause: `_find_repeated_text` in `importer/clean.py` removes margin repeats
before it checks `credit_patterns` (a match only changes the reason from header or footer to
watermark), so the line failed the repeat test itself. Possible causes: not wholly inside the
top or bottom 12% band (`margin_band_share`), moving more than 12 pt between pages
(`position_slack_pt`), on fewer than 3 pages or half the pages, text that differs per page (a
date or version), or split into lines differently on each page. First get the PDF, add it to
`fixtures/` with expected output, and dump each line's text, box, band and page count to see
which check fails; then fix that check without breaking the "never by position alone" rule.

**Links between notes and backlinks.** `[[…]]` stored as an inline mark holding the target
node id, so the link text follows the target's title. A collapsible backlinks list shows where
a heading is referenced; a link whose target is deleted shows as broken. Markdown export writes
the link as plain text (Markdown cannot hold node ids). Update `docs/data-format.md`.

**Notes side by side or in tabs.** When notes are side by side, turn off the split view of note
and original PDF. Details to plan later.

**Callouts.** A student boxes a definition, warning or exam tip without turning it into a block:
a block is structure, a callout is emphasis.
- A style on the node (beside `pill` in `Style`), not a new node type. "Callout" in the Format
  dropdown, on any line or block; turning it off gives the same row back.
- With children, the box wraps the whole subtree. No callout inside a callout.
- A few presets, each an icon plus a theme-token colour: Note, Definition, Tip, Important,
  Warning. No free-form border or fill pickers.
- Markdown export writes `> [!TIP]` style callouts (Obsidian and GitHub render them). Check PDF
  export, copy/paste, study mode and version history too.
- Manual only: PDF import does not detect callouts, as coloured boxes on slides often mean nothing.

Planned for 1.2, moved here for now. Each has a full task file in `tasks/later/`: when one
comes back, give it a new task number, move its file back to `tasks/` and add it to
TASKS.md.

**Pin notebook** (`tasks/later/T7.12-pin-notebook.md`). "Pin to top" in the notebook card's
⋮ menu keeps this term's subjects first in the Notebooks grid, whatever the sort; a pin icon
on the card unpins. A migration adds `notebooks.pinned_at`.

**Notebook tags and filter** (`tasks/later/T7.16-notebook-tags.md`, after pin notebook).
Custom coloured tags on notebooks ("Sem 2", "Exam soon"), edited from the card's ⋮ menu and
shown on the card; the funnel button gains "Filter by tag", with chips under the search bar.
A migration adds `tags` and `notebook_tags`. Mockup first.

**Link to PDF page** (`tasks/later/T7.17-link-to-pdf-page.md`). "Link to PDF page…" in a
row's menu sets `source_page` on rows the student wrote or that got the wrong page, so the
page tag and the jump to the PDF work. No migration.

Small groundwork (useful on its own, and for a mobile port later):

**Layering test for `db/`.** `tests/test_layering.py` checks `core/` and `importer/` but not
`db/`. Add `db/`, and check that none of the three imports `notes_helper.ui`. A few minutes.

## Medium priority

**Drawing annotations** with a pen tablet, touch or the mouse (Qt `QTabletEvent` gives
pressure, tilt and the eraser end). Four ways to draw, all wanted, on one shared core, built
in this order:
1. Drawing core: strokes smoothed with width from pressure, drawn strokes cached as an image
   so big drawings stay fast; pen, highlighter, eraser (whole stroke, then part of a stroke)
   and lasso select and move; ink colours are the note colour names, so theme styles
   recolour ink like text; a drawing toolbar. Every stroke or erase is one undo step that
   stores only that change.
2. Ink on the original PDF: in PDF only, Edit becomes drawing on the pages (today it waits),
   like swapping a pencil for a brush. Strokes in page coordinates, so they stay put at any
   zoom, single page or continuous scroll.
3. Drawing node: a new `drawing` node type, a sketch area between rows with a height dragged
   to resize. It moves, indents, deletes, copies and pastes like any row and takes the
   keyboard focus like one. Markdown export writes it as a picture. Changes the CLAUDE.md
   node types.
4. Freehand over the note: ink drawn straight over the rows, each stroke attached to the row
   it starts on, positions relative to that row and scaled to its width. The ink moves with
   its row, hides when the row is folded or hoisted away, and goes (and comes back on undo)
   with it. Known limit: when text rewraps (reader width, text size, font, window), a circle
   around a word may no longer sit on it; attaching ink to characters is not planned.
5. Canvas note: "New canvas" beside New note makes a note that starts as one drawing node,
   growing downward as the student draws.
- Drawing follows edit mode: Save keeps it, Cancel restores the snapshot, Autosave drafts it.
  Version history (6.1) keeps it: a drawing node's strokes go with the node in the version
  JSON; PDF and freehand ink are added to that JSON.
- Storage in SQLite (numbered migration): strokes with their note, the node or PDF page they
  belong to, tool, colour name, width and packed points. Not searched (until handwriting
  recognition, see OCR). Update `docs/data-format.md`.
- Freehand drawing needs an exception to the "every drag has a keyboard equivalent" rule.
- Check pen input on real hardware early (Windows pen drivers vary; palm rejection on
  touchscreens needs a device).
- About the size of task 5.8: split into tasks along the steps above.

**Workshop screen.** A top-level screen that gathers the study tools (flashcard review and
the concept map), separate from the Reader. The only way into flashcard review, so it comes
first among the study tools below; built empty first ("no cards yet, no boards yet"), then
flashcards fill "due today" and the concept map adds boards.
- A Workshop button on the side rail, right below Notebooks (Help and Settings stay at the
  bottom).
- From Home it opens an overview of every notebook: for each, its cards due today and its
  boards; "Review all due" runs one session across all notebooks, most overdue first;
  clicking a notebook opens its Workshop. Getting started is left out, as on the Notebooks
  grid.
- From inside a notebook it opens that notebook's Workshop directly, with a breadcrumb
  ("Workshop > Biology") back to the overview.
- "Back to notes" returns to the note it came from, at the same place; Notebooks on the rail
  goes Home; Settings closes back to the Workshop (task 5.11).
- In edit mode it does not leave the edit: Save or Cancel first, as Next note (6.8) does.
- Concept map boards' backing notes are hidden from the notebook's sidebar and reached only
  from the Workshop; their nodes still show in search.
- A shortcut is optional; not Ctrl/Cmd+W (that means close).

**Flashcards with spaced repetition (FSRS)** (after the Workshop screen). Ctrl/Cmd+Shift+F flags
a node as a card: the parent is the question, its children the answer. Grade each review Missed,
Hard, Good or Easy; keep per-card stability, difficulty and lapses with the `fsrs` library (MIT;
ask before adding). Cards and the review log go in SQLite (numbered migration) and point at the
node id; plan what a card does when its node is deleted, undone or restored from version
history. Drill a notebook, a note or one branch, and jump from a missed card to focus mode on
it. Cards are reviewed in the Workshop screen (above), built first. Update
`docs/data-format.md`. If sync comes back (see "Deferred: sync"), review history must merge
between devices: decide then which of two reviews of one card wins.

**Postpone for flashcards.** In a heavy week, defer the most stable cards first to shrink the
backlog.

**Concept map** (in the Workshop screen; also covers mind maps, so no separate mind map
tool). A board in a notebook where the student lays out ideas and joins them up themselves: drawing
the links is the learning, and a topic in chapter 1 often relates to one in chapter 7.
- Nodes are imported from the notebook by the student: pick chapters, headings or any row
  from any note of the notebook to place on the board. Nothing arrives linked: no lines are
  made for them, and nothing is generated from note links. A placed node points at its
  source (its text follows edits there); clicking it previews its branch or opens it in
  focus mode.
- New nodes can be made on the board too (for a mind map from scratch). Each board is backed
  by its own note, so they are ordinary nodes: searchable, exported, undoable, with Save /
  Cancel and version history.
- Lines: label and arrow each optional. Without both it is a mind map; with them, a concept
  map.
- "Tidy as mind map" lays the board out around a chosen centre node; positions the student
  drags afterwards are kept.
- New data (numbered migration): boards, placed nodes with positions, lines. Plan what a placed
  node shows when its source is deleted, undone or restored from version history. Update
  `docs/data-format.md`.
- Every drag needs a keyboard equivalent (place, move, connect).

**Table optimisation** (after 6.9). A pass over tables as they are, with no new table
features (merged cells, per-cell style and line breaks in cells stay out).
- Responsiveness: measure typing, Tab between cells, inserting rows and columns, and
  scrolling past a large table (say 50 rows by 8 columns) before and after. Cells are painted
  from text layouts (`ui/reader/table_row.py`): lay out again only the cell that changed, not
  the whole table on every key.
- Narrow widths: equal-width columns get too thin in Split or a small window. Decide when
  planning between a minimum column width with sideways scrolling and wider columns for
  longer text.
- UI/UX: check the cell editor, row menu and header row in every theme style, Light and Dark,
  with and without a wallpaper (the cell editor's right-click menu was drawn black until
  6d19943), and that the focus stays in a cell after every table action.
- Tests: a large-table test for the timing, kept fast enough for the normal test run.

**Optimisation** (last in Medium priority: do it after everything above). A final pass over
what is already built, with no new features.
- UI/UX: fix rough edges and inconsistencies across screens, themes, menus, focus and shortcuts.
- Responsiveness: find what makes the student wait (startup, opening and editing large notes,
  search, import) and speed it up, measured before and after.
- Smoothness: remove stutter in scrolling, dragging, resizing and animations.
- Codebase: final cleanup of dead code, duplication, oversized modules and slow or flaky tests.
- Import accuracy: make the parsed note much more accurate. Run the fixtures and any real
  lecture PDFs the student has trouble with, list where the tree is wrong (levels, merged or
  split lines, missed or wrongly removed headers, footers, watermarks and contents pages,
  reading order, tables, bullets), and fix the most common cases first. Keep a score per
  fixture (`min_score` floors) so accuracy only goes up, and add a fixture for each fix.
- Import speed: measure large PDFs before and after; keep import in the worker, with progress.
- Opening long notes: make only the rows near the view, and the rest as the student scrolls
  (a virtual list), so any note opens at once, however long. Task 7.21 took the quick wins,
  but every row is still a widget made and laid out when the note opens, so the time still
  grows with the note: 1.9 s for fixture F's 8,657 rows (`docs/performance.md`). Find,
  selection, drag, edit mode, study mode, focus, scroll position, the outline and the PDF
  sync all assume every row exists: each needs a test with real input, and the numbers
  before and after.

## Deferred: sync
On hold since 2026-12-16, with the mobile app's sync. Every way to sync a phone had a cost not
worth paying yet: on Android, a shared folder needs a second sync app (Syncthing, FolderSync),
and students should never be told to install other apps to sync; built-in sync (Google Drive,
WebDAV) needs registration or logins and a change to the CLAUDE.md "no network calls" rule.
If it comes back, start from sync built into the app with nothing else to install (iCloud folder
on iOS, Google Drive on Android). A rule change should keep the strict promise and name sync
as the only exception (off until set up, only to the student's chosen service, encrypted), not
just say "local first"; README, the guide and Settings > About repeat the promise.

**Sync groundwork** (for syncing with a phone or tablet app later). If it comes back, do it
before the next features that add tables, so those get UUIDs from the start. Every new
feature's edits must also be written to the change log, or they won't sync. Sync sends
changes, never the whole `.db` file. In build order:
1. Migration: a UUID on each notebook, note and node (SQLite row ids clash between devices),
   and fractional sibling positions (keys that sort between neighbours, so an insert changes
   one row and doesn't renumber its siblings).
2. Change log: every command (edit, move, restyle, delete, undo) also writes
   `op_id, device_id, hybrid logical clock timestamp, target_uuid, kind, payload`. Undo writes
   a new reversing change, so it syncs like any edit.
3. Merge engine, tested between two desktop databases in pytest, with no network. Text,
   style and caption: the latest edit wins, per field. Deletes keep a marker (tombstone). Moves
   apply in timestamp order and skip any move under the node's own descendant. Maybe keep the
   losing text of a conflict as a flagged, restorable copy. PDFs and images are stored under a
   hash of their content and copied only when missing. Build it in-house, not with cr-sqlite
   (MIT licence, young; ask first if reconsidered).

**Data format document.** Write `docs/data-format.md` covering the tables and columns (including
the UUIDs), the position format, the backup zip layout and the `settings.ini` keys. Add a test
that fails when a table or column is missing from it. Write it with step 1 of the sync
groundwork (that step changes the schema). Until it exists, features' "Update
`docs/data-format.md`" notes wait for it.

**Test vectors.** Export the tree operations, undo and redo, search, `initials()` and Markdown
export as JSON files in `fixtures/vectors/`, and add a test that fails if they're out of date, so
the mobile app can check it behaves the same. Do this after step 3 of the sync groundwork, so the
vectors use the final ids.

**Sync transports and the mobile app** (after the sync groundwork). The plan as it stood when
deferred: keep the "no network calls, accounts or telemetry" rule; the app itself never opens a
network connection. Sync only reads and writes files; moving them between devices is left to
tools the student already uses.
- Folder transport: each device appends its own `sync/<device_id>/<n>.log` in a folder the
  student picks (iCloud Drive, OneDrive, Dropbox, a USB stick) and only reads the others' files.
  The folder's own client does any transfer, not this app. Optionally encrypt with a key shared
  at pairing (shown as a QR code or a short code typed on the other device; no network).
- Sync file by hand: export a sync file and import it on the other device (AirDrop, Nearby
  Share, USB, e-mail to self), for students with no shared folder.
- No Wi-Fi transport, accounts or servers. Revisit only if the student asks for direct
  device-to-device sync; that would need the CLAUDE.md rule changed first.
- Mobile app (Flutter for iPhone, iPad, and Android phones and tablets; PySide6 has no
  supported iOS build). Version 1 is a companion: read, search, edit, reorder and sync; PDFs
  are imported on the laptop. It uses the documented SQLite schema and the exported theme
  tokens, and follows the same offline rule.
- PDF import on the phone or tablet, checked against `fixtures/`.

Details of transports, pairing and the mobile app to plan later.

**Source links.** Let the student attach a link to text in a note, for a source they found online
(paper, web page, video). Deferred from 1.x because the task list is already long.
- Manual only: select text, Ctrl/Cmd+K, paste a URL. An inline mark stored beside the plain
  content like the 6.4 marks; the URL is data, so the text stays searchable.
- Opens in the student's default browser on click. The app itself never fetches a page: no
  titles, previews or link checks.
- Keep the PDF's own links on import (target kept, text shown as a link); flag nothing as removed.
- Markdown export as `[text](url)`. A distinct link colour as a theme token.
- Store an "added on" date with each link, for dead-link hints later.
- Before building: reword the CLAUDE.md "No network calls" line to "No network calls from the app
  itself; links open in the user's browser; no accounts or telemetry". Any real network feature
  (saving a copy of a page, link-rot checks) needs your explicit OK first.
- Related: "Link to PDF page" covers jumps inside the app.

**Translucent window styles.** Styles where the window itself is see-through or blurred (Mica or
acrylic on Windows, vibrancy on macOS). Split off from task 7.19 (Import themes), which only
flattens colours with an alpha channel onto their background.
- Needs per-platform window code and a new "window opacity" theme token, so 7.6's token model
  changes. Decide then whether it applies to every style or only some.
- Notes must stay readable over any desktop: keep the text surface opaque or enforce a minimum
  opacity, and run the contrast check against the worst case.
- An imported theme file that asks for window transparency is ignored until this exists.
