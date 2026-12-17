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

**Theme presets** (after "Settings and theme out of Qt"). Named styles beyond today's look,
each a family with a light and a dark `ThemeTokens` set (`ui/theme/tokens.py`) that builds the
QSS. Notes store text and highlight colours by name, never hex, so a style recolours existing
notes with no migration.
- Two settings in Settings > Appearance: Theme (Light / Dark / System, as now) picks the
  version, and a new Style picks the family. So System still switches day and night within
  the chosen style.
- Styles, in one list, each with a short description and a small preview (sidebar, page, a
  highlighted line), applied at once:

  | Style | Light | Dark | Source |
  |---|---|---|---|
  | Default | today's Light | today's Dark | ours |
  | Sakura | Rose Pine Dawn | Rose Pine Main | Rose Pine |
  | Kanagawa | Kanagawa Lotus | Kanagawa Wave | Kanagawa |
  | Tokyo Night | Tokyo Night Day | Tokyo Night Night | Tokyo Night |
  | Paper | Flexoki Light | Flexoki Dark | Flexoki |
  | High contrast | ours | ours | ours |

  Open-source schemes, most MIT: check each licence when adopting (some have several
  versions under different licences) and credit each in Settings > About and the installer's
  notices. Each has 16-26 colours for our 30 tokens: map them by role (surfaces, text, accent,
  note colours, highlights, search matches); highlights and matches need judgment. Where a
  family has several dark versions, the table picks one.
- Accent as its own choice for every style: a row of swatches changes only the accent tokens
  (`accent`, `on_accent`, `accent_soft`, the edit bar's tints), tuned by hand for light and
  dark, not computed. Catppuccin's named accents (Rosewater, Pink, Mauve, Teal, ...) are a
  source.
- A test checks contrast for every style, version and accent: text and muted text on every
  surface, text on accent, every note colour on the page, text on every highlight, and search
  matches. A style that fails is not added.
- Picked in Settings > Appearance (Home's brush button opens it, below). Maybe follow the OS
  high-contrast setting by itself.
- A style that no longer exists (removed, or from a newer version's backup) falls back to
  Default. PDF pages stay as drawn; the logo keeps its colours. Wallpapers and UI polish's
  per-panel and per-card colours sit on top of the style; the student picks what reads well.
- Not planned: themes students make themselves (styles, accents and panel colours cover it).
- Export the new settings and styles to `docs/design/tokens.json`.

**Appearance shortcut on Home:** a paint brush icon button (a wide, flat house-painting brush,
not an artist's pointed brush) in the Home / Notebooks header (between Sort and New, tooltip
"Appearance") that opens Settings at Appearance, scrolled to Theme. No popover: Settings
already holds theme, style, accent and wallpaper, and closing it returns to Home (task 5.11),
with the focus back on the brush button. The app has no brush icon yet: draw one in
theme-token colours like the others. Small; any time after 6.15.

**UI polish:** interface animations and small UX improvements across the app; follow
`docs/design/`.
- Animations, short (about 120-250 ms, easing out), only where they show what changed:
  - Jump to a row (outline click, search Enter, Go to selected, 6.12's sync): smooth scroll,
    then a brief glow on the row it lands on.
  - Fold and unfold (rows, the outline, the Settings list): rows slide open or closed, the
    arrow rotates.
  - Insert, delete and undo a row: the row grows in or shrinks away; undo grows it back.
  - Notices (restore result and the like) fade in and out.
  - Notebook cards lift slightly on hover; the grid slides into place after search or sort.
  - Wallpaper slideshow (Home wallpaper rotation) crossfades between pictures.
  - Optional, not needed: sidebar collapse and expand, edit mode on and off (edit bar slides,
    change bars fade in), and Notes / Split / PDF only (panes slide to their widths).
  - Not wanted: screen changes, pop-ups, menus and dialogs stay instant. No colour fades on
    button hover (QSS cannot animate them). PDF page turns stay instant.
  - Dragging (6.7 opens the gap at once): rows slide apart to open it and the dropped row
    settles into place (about 150 ms).
  - Animated icons: decide after 6.15, since many icons belong to settings.
- Rules: never wait on an animation (keys act at once; a new action finishes a running one at
  its end state); the focus moves at the start, not the end (CLAUDE.md focus rule); only rows
  on screen animate, so folding a huge section stays instant; tests run with motion off, plus
  one test per animation that it ends in the right place.
- Two settings: rename Play animations (task 5.2) to "Play animated pictures" (covers and
  wallpapers, unchanged), and add "Interface motion": Follow system (default) / Full /
  Reduced / Off. Reduced keeps fades and the row glow but no sliding or smooth scrolling.
  Follow system reads Windows' Animation effects or macOS's Reduce motion.
- Individual panel customisation (colour, opacity up to a limit) and a colour per notebook
  card.
- Modern look for pop-ups: restyle dialog boxes, tooltips and dropdowns (combo boxes and
  menus) so they match the rest of the app instead of the default Qt look, using theme
  tokens.
- A banner in the Getting started notebook saying it is a practice notebook whose changes are
  cleared when it is left (the Welcome note says so, but is easy to miss).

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

**Notes side by side or in tabs.** When notes are side by side, turn off the split view of note
and original PDF. Details to plan later.

Small groundwork (useful on its own, and for a mobile port later):

**Settings and theme out of Qt.** Move the settings definitions (key, default, valid range) into a
Qt-free module, and export the theme tokens, size and colour names, shortcuts and icon names as
`docs/design/tokens.json`. Do this before theme presets, since presets add more of both.

**Layering test for `db/`.** `tests/test_layering.py` checks `core/` and `importer/` but not
`db/`. Add `db/`, and check that none of the three imports `notes_helper.ui`. A few minutes.

## Low priority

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
