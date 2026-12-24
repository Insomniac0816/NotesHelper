# Later
Features not yet in a version, grouped by priority (v1.3's are tasks 8.1-8.30 in `TASKS.md`).
Within a group, items are in suggested build order.

## High priority
Planned for 1.3, moved here on 2026-12-23 to make room for the Workshop tasks, which took over
their numbers (8.7-8.12). Each has a full task file in `tasks/later/`: when one comes back, give
it a new task number, move its file back to `tasks/`, update its number and its "Depends on",
and add it to `TASKS.md`.

**Fonts per language** (`tasks/later/T8.7-fonts-per-language.md`). A list in Settings, under the
note font, of writing systems (Chinese, Arabic, Cyrillic, ...) and the font each one uses, so
mixed-language rows draw each character in its language's font.

**Font per notebook** (`tasks/later/T8.8-font-per-notebook.md`, after fonts per language). An
optional font for a whole notebook, set from its ⋮ menu. A migration adds a nullable column on
`notebooks`.

**Cover initials for numbered names** (`tasks/later/T8.9-cover-initials.md`). "Programming II"
gives "PR", not the same "PI" as "Physics I".

**Credit-line watermarks imported as lines** (`tasks/later/T8.10-credit-line-watermarks.md`). Find
why a student's repeated credit line failed the repeat test, and flag it as a watermark. Needs
their PDF as a fixture first.

**Links between notes and backlinks** (`tasks/later/T8.11-note-links.md`). `[[…]]` links to
another node, following its title, with a list of the places that reference a heading.

**Notes side by side or in tabs** (`tasks/later/T8.12-notes-side-by-side.md`, after live linked
scrolling, 8.6). Two notes open at once; side by side turns off the note/PDF split. Plain Ctrl+1
to 5 are kept free for tabs.

The next two come from the UI review of 2026-12-23 (`docs/maintenance/UI_REVIEW_v1.md`, findings
7 and 8; the rest are tasks 8.23-8.30, or under Medium priority below). They have no task file yet.

**Words broken at ligatures.** In LaTeX PDFs, "fi", "ff" and "ffi" split a word, often over two
rows ("dif" / "ferent"). It shows on the first screen of fixtures F and G, so it is the first thing
those students see. Listed in `docs/known-import-issues.md` (task 7.2). Join the pieces in the
extractor, raise the `min_score` floors of F, G and H, and check that B and E do not change. Taken
out of "Import accuracy" (under Optimisation) to come first.

**Home cards that say more.** A mockup first. A card is mostly a large blank cover, with a date that
does not say what it is for. Show the number of notes (the card already has it) and "Changed 23 Dec",
give notebooks without a cover a plain colour from their initials, and make cards smaller, or add a
compact size, so eight notebooks fit on a 1536 × 816 window. Goes with "Cover initials for numbered
names".

## Medium priority

**Card box** (asked 2026-12-24; a mockup first). A place in the Workshop to look after the flashcards
of every notebook, and to see what is coming.
- A simple graph of the coming days: a bar a day with how many cards come back, for every notebook
  or one. It shows a heavy day before it arrives, and what Reschedule (8.9) did.
  WordVault (https://aerolith.org/wordvault, by César Del Solar; credit him) has a good model: 30 days
  of bars, coloured by deck, and a chart by week. Here the colours would be the notebooks. Its code is
  AGPL: take the idea, not the code.
- Reschedule single cards or one day from there. Postpone and Bring forward (8.9) move them in bulk.
- One list of all cards: search, sort by due date, stability or times missed, filter by notebook
  and note, and open a card in its note.
- Maybe: pause a card without removing it, and start a card again as new.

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
- Drawing follows edit mode: ✓ or leaving the note saves it, undo takes it back, a draft keeps
  it through a crash.
  Version history (6.1) keeps it: a drawing node's strokes go with the node in the version
  JSON; PDF and freehand ink are added to that JSON.
- Storage in SQLite (numbered migration): strokes with their note, the node or PDF page they
  belong to, tool, colour name, width and packed points. Not searched (until handwriting
  recognition, see OCR). Update `docs/data-format.md`.
- Freehand drawing needs an exception to the "every drag has a keyboard equivalent" rule.
- Check pen input on real hardware early (Windows pen drivers vary; palm rejection on
  touchscreens needs a device).
- About the size of task 5.8: split into tasks along the steps above.

**Group left-out items by reason** (`tasks/later/T8.26-group-left-out-items.md`, moved here from 1.3 on
2026-12-24). On the import review screen, one closed group for each reason with its count and Restore
all, in place of one flat list (714 rows for fixture B). That screen is off by default since "Review
before saving" (Settings > Import). When it comes back, follow the steps under High priority.

**Optimisation** (last in Medium priority: do it after everything above). A final pass over
what is already built, with no new features.
- UI/UX: fix rough edges and inconsistencies across screens, themes, menus, focus and shortcuts.
  From the UI review (`docs/maintenance/UI_REVIEW_v1.md`, findings 11 and 12):
  - One scale for corners and text: `qss.py` uses 18 corner radii and 14 font sizes. Pick about
    five of each, as tokens, with a before and after of every screen.
  - Reader width starts as Wide, which gives lines of about 140 characters. Decide whether Narrow
    should be the default for new installs, leaving a student's own choice alone.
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
  grows with the note: 1.9 s for fixture F's 8,657 rows (`docs/performance.md`), and 2.5 s for
  the 5,728 rows it imported as in the UI review of 2026-12-23. The window does not answer
  meanwhile. Find,
  selection, drag, edit mode, study mode, focus, scroll position, the outline and the PDF
  sync all assume every row exists: each needs a test with real input, and the numbers
  before and after.

**Notemate, next steps** (the first version, task 8.20, is one global GIF/WebP overlay;
states and idle variants, and reactions, are tasks 8.21 and 8.22).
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
