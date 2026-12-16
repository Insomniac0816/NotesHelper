# Later (not v1)
Features for after v1, grouped by priority. Within a group, items are in suggested build order.

## High priority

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
  import rule. Until then, task 2.2 (v1.0.0) applies the current rule (removed, flagged, restorable).

**Home wallpaper rotation** (Home / Notebooks screen only; the notebook wallpaper stays one image).
With several images in the wallpaper gallery, a mode setting: Default (one chosen image, as
now), Cycle or Slideshow. For Cycle and Slideshow the student picks which gallery images (and so
how many) are in the set. Cycle shows a new image from the set each time the Home screen opens,
like a shuffle bag: every image once in random order before any repeats. Slideshow changes image
while Home is open; choosing it reveals a speed setting (time before the next image). Respect the
Play animations setting. New keys under `wallpaper/home/` in `ui/settings/store.py`; Reset to
defaults returns to Default. Export the new settings to `docs/design/tokens.json` (see
"Settings and theme out of Qt"). Details to plan later.

**Theme presets:** named colour themes beyond Dark/Light/System (e.g. Sepia, High contrast, a few
accent variants), each a set of theme-token values that builds the QSS. Picked in Settings >
Appearance and in the Home appearance popover (below). Per-panel and per-card colours from UI
polish override the preset. Export the new settings and presets to `docs/design/tokens.json`
(see "Settings and theme out of Qt"). Details to plan later.

**Appearance shortcut on Home:** a brush icon in a corner of the Home / Notebooks screen opening an
appearance popover with theme presets and the wallpaper rotation set (above), so the look can be
changed without going to Settings. Details to plan later.

**UI polish:** animation tweaks and small UX improvements across the app. Details to decide;
follow `docs/design/` and respect the Play animations setting (task 5.2). Allow individual panel
customisation (colour, opacity up to a limit) and a colour per notebook card. A banner in the
Getting started notebook saying it is a practice notebook whose changes are cleared when it is
left (the Welcome note says so, but is easy to miss).

**Copy Getting started to my notebooks.** A button in the Getting started notebook that makes
an ordinary copy of it (as edited) in the Notebooks grid, reusing the notebook copy in
`db/files.py`. The guide itself stays a sandbox, rebuilt clean as now.

**Multi-file import.**

**PDF pane extras: crop tool** (after 5.8). A crop mode in the original PDF pane: drag a
rectangle on a page (with a keyboard or button equivalent), then pick what to do with it.
Until then, 5.8's "Open in PDF viewer". (Continuous scrolling was added to 5.8.)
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

**Bookmarks.** Details to plan later (what gets bookmarked, where the list lives). Update
`docs/data-format.md`.

**OCR** for scanned PDFs and the crop tool's option 3 (new dependency: ask first). Fully
offline on CPU, English and Chinese, no PyTorch in the PyInstaller build. Candidates:
RapidOCR (`rapidocr_onnxruntime`, Apache-2.0) or Tesseract (Apache-2.0, but an external
binary to bundle). Check licences and installer size before choosing.

**PPTX/DOCX import.**

**PDF export.**

**Optimisation according to `CLEANUP.md`.**

## Medium priority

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

**Flashcards with spaced repetition (FSRS).** Ctrl/Cmd+Shift+F flags a node as a card: the
parent is the question, its children the answer. Grade each review Missed, Hard, Good or Easy;
keep per-card stability, difficulty and lapses with the `fsrs` library (MIT; ask before
adding). Cards and the review log go in SQLite (numbered migration) and point at the node id;
plan what a card does when its node is deleted, undone or restored from version history.
Drill a notebook, a note or one branch, and jump from a missed card to focus mode on it. The
review screen is built here. Update `docs/data-format.md`. Review history must merge between
devices: two devices can each review the same card, and the rule for which review wins is decided
in the sync work, not afterwards.

**Links between notes and backlinks.** `[[…]]` stored as an inline mark holding the target
node id, so the link text follows the target's title. A collapsible backlinks list shows where
a heading is referenced; a link whose target is deleted shows as broken. Markdown export writes
the link as plain text (Markdown cannot hold node ids). Update `docs/data-format.md`.

**Drawing annotations** with a pen tablet or the mouse (Qt `QTabletEvent` gives pressure, tilt and
eraser). Details to plan later; options: a `drawing` node type, ink on image nodes, or an ink
layer over PDF pages. Strokes go in SQLite (numbered migration), export as an image. Freehand
drawing needs an exception to the "every drag has a keyboard equivalent" rule. Update
`docs/data-format.md`.

**Notes side by side or in tabs.** When notes are side by side, turn off the split view of note
and original PDF. Details to plan later.

**Sync groundwork** (for syncing with a phone or tablet app later; useful on its own). Do this
before flashcards, links, drawing and bookmarks, so their new tables get UUIDs from the start.
Every new feature's edits must also be written to the change log, or they won't sync. Sync
sends changes, never the whole `.db` file. In build order:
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

Preparing for the mobile port (all small):

**Data format document.** Write `docs/data-format.md` covering the tables and columns (including
the UUIDs), the position format, the backup zip layout and the `settings.ini` keys. Add a test
that fails when a table or column is missing from it. Do this right after step 1 of the sync
groundwork (that step changes the schema), then add a few lines whenever a feature adds a table.

**Test vectors.** Export the tree operations, undo and redo, search, `initials()` and Markdown
export as JSON files in `fixtures/vectors/`, and add a test that fails if they're out of date, so
the mobile app can check it behaves the same. Do this after step 3 of the sync groundwork, so the
vectors use the final ids.

**Settings and theme out of Qt.** Move the settings definitions (key, default, valid range) into a
Qt-free module, and export the theme tokens, size and colour names, shortcuts and icon names as
`docs/design/tokens.json`. Do this before theme presets, since presets add more of both.

**Layering test for `db/`.** `tests/test_layering.py` checks `core/` and `importer/` but not
`db/`. Add `db/`, and check that none of the three imports `notes_helper.ui`. A few minutes.

## Low priority

**Postpone for flashcards.** In a heavy week, defer the most stable cards first to shrink the
backlog.

**Workshop screen.** A top-level screen that gathers the study tools (flashcard review and
others), separate from the Reader. Build it once a second tool needs it.

**Concept map.** A board where chapter and heading nodes are placed and joined by labeled,
directed edges across notes; clicking a node previews its branch or opens it in focus mode.
Try generating it from note links first. Every drag needs a keyboard equivalent.

**Sync transports and the mobile app** (after the sync groundwork). Keep the "no network calls,
accounts or telemetry" rule: the app itself never opens a network connection. Sync only reads and
writes files; moving them between devices is left to tools the student already uses.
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
