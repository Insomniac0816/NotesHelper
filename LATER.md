# Later
Features not yet in a version, grouped by priority (v1.3's are tasks 8.1-8.23 in `TASKS.md`).
Within a group, items are in suggested build order.

## High priority
None: v1.3's are tasks 8.1-8.23 in `TASKS.md`.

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

**Graph sketcher** (in the Workshop screen, after the Workshop screen; a graph can also be
inserted into a note). Draw function graphs for notes, two ways in on one shared plotting core:
- Desmos-ish: a list of expressions (`y = x^2`, `y = sin(x)`, `x^2 + y^2 = 4`, points) with a
  live preview, pan and zoom, a colour per line (note colour names, so theme styles recolour
  them), and sliders for named parameters (`a x^2 + b`). Errors show beside the line, not
  as a pop-up.
- LaTeX: type a small pgfplots/TikZ subset (`\begin{axis}`, `\addplot {x^2};`, domain, axis
  labels, limits) that we parse ourselves. No TeX install is needed, and anything outside the
  subset gets a clear "not supported" message rather than being dropped silently. Typing and
  Desmos-ish lines convert to each other where the subset allows.
- Expressions go through our own safe parser, never `eval`. Labels and axis numbers use the
  maths font of 7.23 / 7.24 (`ziamath`, STIX).
- Output is a picture in the note, one undo step to insert, with the expression kept so the
  student can reopen and edit it. Decide first whether it is an image node with its source
  stored beside it (no CLAUDE.md node-type change) or a new node type; the caption is
  searchable, the file never indexed. Markdown export writes it as a picture; PDF export
  draws it sharp.
- Follows edit mode: Save keeps it, Cancel restores the snapshot; version history keeps the
  source. Update `docs/data-format.md` if the schema changes.
- Check whether a plotting library is needed or our own painter is enough (ask before adding
  a dependency; no GPL). Keyboard equivalent for every pan and zoom.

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

**Notemate, next steps** (the first version, task 8.20, is one global GIF/WebP overlay;
states and idle variants, reactions and per-notebook notemates are tasks 8.21-8.23).
- **Sprite sheets** in place of one file per state: needs the student to give the frame grid
  and timing; GIF and WebP cover the same need.
- Maybe: a Liveliness setting (calm, normal, lively) that scales 8.21's variant timing.
- Maybe: one rule for every loop length in place of 8.21's 10 s split (a timer for short
  loops, a growing coin for long ones): at each loop end past the minimum, a chance from
  the loop's length plus a bonus that grows with the time played. Simpler to explain, but
  short loops would switch less evenly. Kept the split on 2026-12-21.
- **Video:** `QtMultimedia` (`QMediaPlayer` + `QVideoWidget`, ffmpeg backend) can play MP4 or
  WebM, but it adds a large module to the PyInstaller folder, has no reliable transparency
  (the notemate becomes a rectangle) and needs a muted, looping, pausing player. Worth it only if
  students ask for it; ask before adding it, as it grows the installer.
- **APNG:** Qt has no APNG plugin; supporting it means a decoder dependency (ask first).
- Maybe: notemate picks from a few bundled originals, so no file is needed.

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
- Related: "Link to PDF page" (task 8.16) covers jumps inside the app.

**Translucent window styles.** Styles where the window itself is see-through or blurred (Mica or
acrylic on Windows, vibrancy on macOS). Split off from task 7.19 (Import themes), which only
flattens colours with an alpha channel onto their background.
- Needs per-platform window code and a new "window opacity" theme token, so 7.6's token model
  changes. Decide then whether it applies to every style or only some.
- Notes must stay readable over any desktop: keep the text surface opaque or enforce a minimum
  opacity, and run the contrast check against the worst case.
- An imported theme file that asks for window transparency is ignored until this exists.
