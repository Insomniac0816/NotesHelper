# Notes Helper

Offline desktop notebook app for students. Import a lecture (PDF, PPTX or DOCX), get a clean, editable
tree of notes, and export it as Markdown.

## Stack
- Python 3.12, PySide6 (Qt Widgets, styled with QSS)
- SQLite through the built-in `sqlite3` module (FTS5 for search)
- PDF extraction: `pypdfium2`, with `pdfplumber` if line or table detail is needed
- PPTX and DOCX: read with `zipfile` and `xml.etree` only (`importer/office/`), no dependency
- OCR for scanned pages: `onnxruntime` with two PP-OCRv6 models in `importer/models/`. Keep it at
  1.23.2: later macOS builds hold a telemetry uploader. See `docs/ocr-comparison.md`
- `uv` for dependencies, `pytest` (+ `pytest-qt`), `ruff`, `mypy`
- Packaging: PyInstaller (one folder, never one file: Qt is LGPL), Inno Setup on Windows, a DMG
  on macOS. See `installers/README.md`
- Targets: macOS and Windows
- No network calls, accounts or telemetry

## Commands
Setup: `uv sync` (installs Python 3.12 deps and dev tools into `.venv`).
Run: `uv run python -m notes_helper`. Test: `uv run pytest`.
Lint: `uv run ruff check` and `uv run ruff format --check` (fix with `uv run ruff format`).
Types: `uv run mypy` (strict; checks `src`, `tests` and `tools`, configured in `pyproject.toml`).
Progress: `uv run python tools/progress.py` (tasks done, next task, mismatches).
Installers: `installers\windows\build.ps1` on Windows, `installers/macos/build.sh` on a Mac
(PyInstaller is in the `build` dependency group; plain `uv sync` removes it again).

## Layout
- `src/notes_helper/core/` node model and tree operations, no Qt imports
- `src/notes_helper/importer/` import pipeline (PDF; `office/` for PPTX and DOCX), no Qt imports
- `src/notes_helper/db/` storage and migrations
- `src/notes_helper/ui/` `library/`, `reader/`, `editor/`, `workshop/`, `settings/`, `theme/`
- `fixtures/` sample PDFs with expected output
- `docs/design/` UI mockups (the source of truth for visuals)

## Data model
Notebook > Note (one per imported lecture, or written from scratch with no file) > Node tree.

Node: `id, note_id, parent_id, position, type, content, style, source_page, image_path`
- `type`: chapter, heading, block, line, image
- `source_page` is NULL for a node not linked to a page, which is how a node the student wrote
  starts, and `source_file` (the kept original: `.pdf`, `.pptx` or `.docx`) is NULL for a blank
  note. For a PPTX `source_page` is the slide's number; for a DOCX it is always NULL
- `style`: text size and colour, `pill`, and `callout` (a box around a line or block and all under it;
  no callout inside a callout)
- Image nodes: `content` is the caption (searchable), `image_path` the file (never indexed)
- A graph is an image node with its source in `graph` (JSON, never indexed) and no
  `image_path`: the app draws it. Saved graphs and the Workshop's plane have their own tables.
- An inequality in a graph is a line of kind `REGION` (`core/graph_region.py`): its sign alone sets
  the edge (dashed for < and >), its `style` and `shade` are kept but unused. `Graph.unwanted` and
  `Graph.corners` hold for the whole graph and are written only when on.
- A graph's angles are in radians, or in degrees if `Graph.degrees` is on; `x_angle` and `y_angle` put
  multiples of π or degrees on an axis (all three are written only when on). A typed number is in the graph's unit,
  and a switch changes those that are angles (`core/graph_angles.py`). Read a line with the graph's unit.
- `Graph.complex` (written only when on) makes a graph the complex plane: `i` is the imaginary unit and
  `z` the point x + yi. `core/graph_complex.py` turns each line into x and y for the drawing that is there
  (`Read.argand` keeps the rest, `Read.typed` the line as typed). Draw with `Graph.as_drawn()`: one unit is as
  long up as across. `GraphLine.polar` shows a number's modulus and argument.
- A distribution alone in its line (`core/graph_stats.py` the numbers, `core/graph_chance.py` the rest)
  is drawn whole: its part (`{x > 2}`) is the one whose probability shows. `normal` is older: its part cuts
  it. Binomial and Poisson are lines of kind `BARS`. A graph that gives a value to every letter of a name such as
  `poisson` keeps those letters multiplied (`read_lines`).
- A chart (bar, line, pie) is kept the same way, in `graph` too: its JSON has a `chart` key, a
  graph's never does. Read either with `core/drawing.py`. It has its own copy of its numbers.
- A geometry diagram is kept there too, with a `geometry` key: named points, and shapes that hold
  the names of their points, so that moving a point moves all joined to it. A made point
  (`core/geometry_rules.py`) keeps its rule (`made`) and the points it comes from, and its place is worked
  out each time: with no place it and its shapes are hidden, and come back. A length or an angle is measured
  only when asked for (`measured`), one label at a time, and never in place of a typed one.
- A table's `content` is JSON: its cells (plain text, with line breaks) and, once a column was
  sized by hand, `widths` as multiples of the text size.
- A concept map board is backed by a note of its own (a row in `boards`), kept out of the sidebar
  and note counts: its own cards are that note's nodes. A placed card points at a row of another
  note (`board_cards.source_id`); `placed_rows` keeps the row's last text once it is deleted, and
  links it again when undo or a restore brings it back. So node ids are never reused.
- A flashcard is a row with `card` in its `style`: the row is the question, the rows under it the
  answer (none: no card for now). FSRS dates and the review log are in tables of their own by node
  id, with no foreign key, so a row that undo or a restore brings back still has its dates.
  `list_cards` leaves out paused cards (`paused_cards`): only the Card box asks for them.
- A link to a chapter, heading or block of any note is a mark that holds its node id
  (`core/links.py`); the text under it is that row's title, changed with it: in the same undo step in
  its own note, by `save_tree` in others. `node_links` lists the links, `lost_rows` a deleted row's
  new id once it is back.
- The bin: a deleted note, board or notebook keeps its rows and files, with `deleted_at` set (only on
  the notebook, not on its notes). Each query for something the student sees needs `_IN_USE`;
  `note_ids`, for the clean-up, does not. `files.empty_bin` and `delete_expired` delete for good.
- **The node tree in SQLite is the source of truth. Markdown is an export format.**
  Markdown cannot hold colour, size or stable node ids, so never round-trip through it.

## Tree rules
- A node can never move under itself or its descendants.
- Moving, indenting or deleting a parent carries its whole subtree.
- "Remove line" deletes one node and promotes its children. "Drop block" deletes the subtree.
- Every edit is an undoable command. A multi-node move is one undo step.

## Import rules
- Detect watermarks, headers, footers and page numbers by repetition across pages
  plus position, rotation or opacity. Never by position alone.
- Remove a table of contents (including "Outline" or "Agenda" slides): the app has search and
  keeps the original PDF. Detect it by a title such as "Contents" plus lines that end in page
  numbers or repeat later headings. Flag it as one restorable item per page.
- Never discard silently: flag removed items so the student can restore them on the review
  screen. That screen is off by default ("Review before saving", Settings > Import): the new note
  then says how many items were left out, and the crop tool brings them back from the original PDF.
- Keep the original file, and `source_page` on every node (not for a DOCX).
- PPTX and DOCX: the title of a slide or a Word heading style gives the level, never a guess when
  the file says it. Footers, slide numbers, hidden text and speaker notes are flagged; so are charts
  and pictures the app cannot draw (EMF, WMF), which restore as a line with their name.
- Everything about pages (PDF pane, view buttons, crop tool, page links) is only for a note whose
  original is a PDF: ask `ReaderScreen.pdf.pdf_path()`, not `source_file`. Other notes have Open original.
- A table is imported from a PDF only where the page draws its lines (`importer/grids.py`); its text is
  never guessed into columns.
- A page with no text layer is read by OCR (English, Simplified and Traditional Chinese, left to
  right), and the new note says to check it. In a PDF that is all scans the page picture is flagged
  as removed; in a mixed one it stays, under the slide's title. A PDF with no text even in its
  pictures gets a clear message.
- Text covered by an image drawn on top of it, or invisible text, is not what the student
  sees: do not import it; flag it as removed. Unless the picture shows that same text: a
  text's shadow drawn right before it (flag the shadow as decorative; it hides nothing), or
  an equation picture with nothing else in it over its own equation (keep the picture; the
  text becomes its caption). A page left with only a full-page picture counts
  as scanned, and so does the PDF if every page is like that.

## Saving
- Done (✓ in the header, Ctrl/Cmd+S, Ctrl/Cmd+E): save the changes, with a version, and leave
  edit mode. Leaving a note any other way saves it the same way. Nothing changed: nothing saved.
- There is no Cancel: undo (also past a save) and version history are the ways back.
- A draft is written as the student works, for a crash only. A save that fails keeps the note
  in edit mode, with a draft, and says so.
- A flashcard or a highlight made while reading is stored at once, with no version of its own
  (`ReadingMarks.store_reading`). Undo while reading takes back only highlights made there.
- The first version is named ("Imported note", "Before first edit"), so pruning never takes it.

## Errors
- An unexpected error goes to `errors.log` in the data folder (`error_log.py`; limited in size, not in
  backups, never sent) and shows one message for each run. An expected failure of a write
  (`SAVE_ERRORS`) says so itself: the note's or board's banner, else `show_not_saved` (`ui/overlay.py`).

## UI
- Follow `docs/design/`. Dark theme first; all colours are theme tokens used to build the QSS so Light and System work.
- Keep it calm (task 9.30): a box, pill or fill must mean something (a callout, a picture, the main button), an
  icon button is filled only under the mouse or the keyboard, and a setting gets a sentence only if its name is
  not clear (else `found_by`, for the search). Over a wallpaper, buttons and text keep a fill.
- Shortcuts: Enter / Shift+Enter (next / previous match), Ctrl/Cmd+S (save), Ctrl/Cmd+Z (undo),
  Ctrl/Cmd+N (new notebook, on the Notebooks screen).
- Every drag action also has a keyboard or button equivalent.
- Keep the keyboard focus on the note after every action (button, menu, shortcut, delete,
  undo, hoist), above all in edit mode: on the row acted on, else the nearest row still
  shown. Never leave it on nothing, so the student goes on without clicking the page again.
- Only the rows of a note near the view are widgets (`NoteView`, `reader/filler.py`): ask for ids
  (`shown_ids`, `has`) or for one `row`, which makes it. `rows()` makes them all: tests only.
- Test buttons and focus with real input (`QTest.mouseClick`, `QTest.keyClick`) and assert
  where the focus ends up: calling a slot or `button.click()` skips the focus changes.

## How to work
- Never block the UI thread: run PDF import in a worker and report progress with signals.
- Take one task from `TASKS.md` at a time, and tick it only when its check passes. Tick its
  "Done when" boxes in `tasks/T<n>-*.md` too: `tests/test_progress.py` fails if they disagree.
- Unit test all tree operations and import filters.
- Ask before adding a dependency. Avoid AGPL and GPL runtime libraries (including PyMuPDF).
- Database changes go through numbered migrations.
- Never commit on your own. Finish, run lint, types and tests, read their results, report,
  and leave the changes uncommitted: the user checks them by hand and says when to commit.
