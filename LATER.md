# Later
Features not yet in a version, grouped by priority (v1.4's are tasks 9.1-9.26 in `TASKS.md`).
Within a group, items are in suggested build order.

Every High and Medium item was moved to v1.4 on 2026-12-24, except the ones below. An item with a
task file here keeps it in `tasks/later/`: when it comes back, give it a new task number, move its
file to `tasks/`, update its number and its "Depends on", and add it to `TASKS.md`.

## Planned for v1.5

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

## Medium priority

**Notemate, what is left** (Liveliness was task 9.14).
- **Sprite sheets** in place of one file per state: the student gives the frame grid and timing. GIF
  and WebP cover the same need. Moved here from task 9.14 on 2026-12-28.
- Maybe: one rule for every loop length in place of 8.21's 10 s split (a timer for short
  loops, a growing coin for long ones): at each loop end past the minimum, a chance from
  the loop's length plus a bonus that grows with the time played. Simpler to explain, but
  short loops would switch less evenly. Kept the split on 2026-12-21.
- **Video:** `QtMultimedia` (`QMediaPlayer` + `QVideoWidget`, ffmpeg backend) can play MP4 or
  WebM, but it adds a large module to the PyInstaller folder, has no reliable transparency
  (the notemate becomes a rectangle) and needs a muted, looping, pausing player. Worth it only if
  students ask for it; ask before adding it, as it grows the installer.
- **APNG:** Qt has no APNG plugin; supporting it means a decoder dependency (ask first).

**Inequalities in the graph sketcher.** Shade a region such as `y < x`, and where several overlap (linear
programming). Left out of task 9.23, which shades areas for integrals; build on its drawing.

**More statistics in the graph sketcher.** Other distributions (binomial, Poisson, t, chi-squared), and curved
fits (quadratic, exponential). Left out of task 9.24, which has the normal curve and the straight line of best
fit; build on both. The discrete ones (binomial, Poisson) need bars, not a curve: see the charts of 9.21.

**More geometry.** Constructions that follow their points (midpoint, perpendicular, bisector, tangent), measured
lengths and angles, 3D solids, and more of TikZ. Left out of task 9.25, which draws points, lines, circles and
angle marks; build on its named points.

**Split the four largest classes** (clean-up v4, item 11): `reader_screen.py` (5,000 lines), `note_view.py`,
`settings/screen.py` and `node_row.py`. It helps no student by itself and is risky just before a release, so
it is best done first in a version.

**Slow moments left in very long notes** (clean-up v4, item 12). No small, safe fix is known yet.
- Done takes 1.3 s at 8,400 rows and 0.4 s at 1,500: most of it draws the page again.
- Resizing the window with a note open takes 26 to 55 ms for each step.
- A change of theme after reading a long note to its end styles every row made so far (about 2,400 widgets
  after 1,500 rows): one freeze of about a quarter of a second.
- The first letter typed in the search of Settings takes about 0.14 s.

**Names on the reader's header buttons** (UX review v1, item 10). Up to six buttons have only an icon and a
tooltip. The header has no room for their names, so it needs a plan of its own; see first what 9.30 does.

**A shorter Settings** (UX review v1, item 11). It has 112 rows, and 51 more for shortcuts, on one page.
Which ones to hide, join or drop needs a plan, and a student's choices must stay as they are.

**A bin for deleted notes and notebooks** (UX review v1, item 12). Now only a backup brings one back. It
needs a migration, a place to see what is in it, and a rule for when it is emptied, also for its files.

**A second note to read beside the open one.** A read-only pane where the PDF goes in Split: it shows the PDF
or another note, so a student can look at one note while writing another. Only if students ask for it. Task 9.11
(two notes side by side or in tabs) was dropped on 2026-12-30 in its favour.
- Read-only: no edit mode and no view buttons of its own. Edit, Done, undo, search and the view modes stay with
  the open note, so nothing is edited or saved in the wrong one.
- Why not two full notes: every control acts on "the open note", so there would be two sets of them, or one that
  changes with the focus; two editors on the same data can also clash (a renamed heading changes links in others).
- Why not tabs: the sidebar already lists the notebook's notes, and each reopens where it was left.
- To plan: how the note is picked, whether it may come from another notebook, linked scrolling (off for a note),
  full screen, and narrow windows (each pane needs 360 px).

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
