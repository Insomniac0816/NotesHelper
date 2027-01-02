# Performance (task 5.5)

How long a big note takes to import and to read, and what was done about it.

## How the numbers are taken

`uv run python tools/perf_import.py` builds a 200-page PDF, imports it into a fresh library
in a temporary folder, opens the note in the reader, scrolls it top to bottom and enters edit
mode, and prints the time of each step. It has two test files:

- **Lecture mix**: 200 pages of the developer's own lecture PDFs in `fixtures/` (not in git),
  one after the other. Slide exports and handouts, many pages with large pictures: 357
  pictures, about 460 MB of pixels once decoded. This is the hard case.
- **Synthetic** (`--synthetic`): the 200-slide lecture of `tests/pdf_builder.py`
  (`lecture_pages()`): a title, six bullets, a footer and a logo on every slide, and a
  picture on every second one. Anyone can run it, as it needs no fixture.

`tests/test_performance.py` imports the synthetic lecture on every test run and fails if the
import takes a minute or more, or the reader is far from smooth (see its limits).

Machine: Windows 11, AMD Ryzen 7 7435HS (8 cores, 16 threads), 44 GB RAM. Times are in
seconds unless marked; one run each, so allow about ±10%.

## Results

| Step                                   | Lecture mix, before | Lecture mix, after | Synthetic, before | Synthetic, after |
|----------------------------------------|--------------------:|-------------------:|------------------:|-----------------:|
| Import: reading (extract)              | 12.46               | **4.88**           | 1.97              | 1.70             |
| Import: cleaning                       | 0.02                | 0.02               | 0.02              | 0.02             |
| Import: building the tree              | 0.04                | 0.04               | 0.02              | 0.02             |
| Import: saving                         | 1.60                | 1.49               | 0.99              | 0.35             |
| **Import, total**                      | **14.34**           | **6.52**           | 3.04              | 2.13             |
| Load the tree from SQLite              | 0.02                | 0.01               | 0.01              | 0.02             |
| Reader: open the note                  | 1.60                | 1.67               | 0.58              | 0.61             |
| Reader: one scroll step (400 px)       | 12.5 ms             | 10.7 ms            | 4.5 ms            | 2.9 ms           |
| Edit mode: enter                       | 0.61                | 0.66               | 0.47              | 0.23             |
| Edit mode: redraw after an edit        | 0.53                | 0.60               | 0.44              | 0.21             |

The lecture mix gives 1,786 nodes, with 747 items left out (watermarks, headers, page
numbers, decorative pictures); the synthetic lecture gives 1,401 nodes and 600 items left out.
The saving and edit-mode differences on the synthetic file are run-to-run noise: nothing
there changed.

Both "Done when" targets are met: the import is far under a minute, and a scroll step
takes 3 to 11 ms, under the 16 ms of one frame at 60 Hz.

## What was slow, and the fix

**Reading** was the slowest stage by far: 87% of the import on the lecture mix. Profiling
showed about 10 of its 12.5 s went to saving pictures as PNG files, all on the import's one
thread: zlib compression (5.9 s), PDFium's rendered decode (1.7 s), reordering BGR to RGB
(1.3 s) and copying rows (1 s).

- Pictures are now compressed at zlib level 1 instead of 6 (`importer/png.py`,
  `COMPRESS_LEVEL`). On the lecture mix this takes 2.5 s instead of 5.9 s, and the pictures
  take 59.6 MB on disk instead of 53.6 MB (+11%).
- Only the decode still runs on the import thread, as PDFium must run one call at a time
  (`PDFIUM_LOCK`). Reordering the colours, compressing and writing the file happen on up to
  four background threads (`importer/image_files.py`, `ImageWriter`), while the next pages
  are read. zlib lets other threads run while it compresses. At most eight pictures wait
  at once, so memory stays bounded, and `extract()` returns only once every file is
  written. A cancel or a failed write still leaves no file behind.
- Rows are no longer copied one by one when PDFium did not pad them, and the PNG encoder
  joins row views instead of copying each row twice.
- The pictures now come out after a shorter hold of `PDFIUM_LOCK`, so the original-PDF
  pane (task 5.8) also waits less for its pages during an import.

What is left of reading is spread out: decoding pictures in PDFium, and collecting
characters into lines (about 1.2 s each on the lecture mix).

## Not changed

- **Reader**: opening a 200-page note takes about 1.7 s, and scrolling is smooth. So the
  rows are still all made when the note opens; building them only when they scroll into
  view was not needed.
- **Edit mode**: every change to the tree's shape (Enter, Backspace that joins lines,
  indent, move, delete) redraws every row: about 0.6 s on a 200-page note, which is
  noticeable when typing. A later task could update only the rows that changed, or make
  rows only when visible. That would touch search, selection, drag and focus in
  `ui/reader/note_view.py`. Typing inside a line does not redraw, so it stays instant.
- **Saving** (1.5 s on the lecture mix) inserts the nodes one by one, each in its own
  savepoint. It is fast enough not to matter beside reading.

# Test suite, Settings, edit redraw and leaks (task 7.1)

Same machine as above. Follows `maintenance/CLEANUP_v1.md` (2026-12-16).

## Test suite

`tests/conftest.py` now has an autouse fixture that, after each test, closes and
`deleteLater()`s every top-level widget left, sends the `DeferredDelete` events and runs
`gc.collect()`. Before it, widgets from earlier tests stayed alive (thousands by the middle of
a file), and every test's `apply_theme` restyled all of them, so each test was slower than
the one before. With it, every test starts with no widgets alive.

| Run | Before (commit `d10d36c`) | After |
|---|---:|---:|
| `tests/test_reader_screen.py` (54 tests) | 102.6 s | 29.4 s |
| `tests/test_edit_mode.py` (49 tests) | 146.3 s | 34.2 s |
| Full `uv run pytest` (1,778 tests before, 1,780 after) | 16 min 48 s | 9 min 8 s, 9 min 14 s |

The full "before" run used an export of the commit with the local `fixtures/` PDFs copied
in, so both runs ran the same tests. `maintenance/CLEANUP_v1.md` stopped a full run after 50 minutes at
commit `0c16745`. The suite was much faster by `d10d36c`, but each test still paid for the
tests before it. No test failed because of the fixture: no test depended on a widget left
over from an earlier one. One full run had a focus test fail
(`test_blank_notes.py::test_save_keeps_an_untouched_new_note`); it passed in the other run
and three times on its own. `pytest-xdist` was not needed.

What is left is each test's own setup: about 0.3 to 0.6 s for a reader test, and the
fixture-PDF imports (`test_review.py`, `test_import_pipeline.py`) at up to 13 s each.

## Settings, first open

`uv run python tools/perf_edit.py`, in a real `MainWindow` on an empty library:

| | Time |
|---|---:|
| Built when opened (as `maintenance/CLEANUP_v1.md` measured it: 0.61 s at 6.14) | 1.55 s |
| Built while the app is idle after startup (`prepare_settings`, the app's way since 6.15) | 0.11 s |

`maintenance/CLEANUP_v1.md` item 5 was already done in task 6.15, by its second option: `MainWindow`
builds one Settings category per idle moment after startup and shows the page once where
nobody sees it, so the first open only shows it. Building pages only when shown was not
needed on top of that. Settings is bigger since 6.15, so building it when opened would now
take 1.5 s.

## Edit redraw

The same tool times one Indent, one Move (the last block to the top) and one undo, each
with the page drawn again. Median of 5 runs, after `summary()` was made to run once per
command instead of twice (`NoteEditor.push_all` and `_step`):

| Note | Indent | Move | Undo |
|---|---:|---:|---:|
| 100 blocks of 5 lines (601 nodes) | 307 ms | 311 ms | 312 ms |
| 250 blocks of 5 lines (1,501 nodes) | 781 ms | 770 ms | 767 ms |

This grows with the note and is noticeable on long lectures, so updating rows in place
(`maintenance/CLEANUP_v1.md` item 2, step 3) is task 7.18 in version 1.2. Closing Settings has the same
cost, as it opens the note again (0.3 s at 601 nodes, 0.8 to 1.2 s at 1,501), so 7.18 fixes
it too.

## Leaks in the running app

The tool repeats, 20 times, in reading and in edit mode: hovering 40 rows and their page
tags, the row menu (Ctrl+Shift+F10) and the page preview on 10 rows, the outline's menu
and the note's ⋮ menu in the sidebar, and (in edit mode) the Format dropdown. It counts
`QApplication.allWidgets()` after one warm-up round and after the 20.

- **Before:** one `QMenu` was left behind each time a row menu opened (right-click, Menu
  key, Ctrl+Shift+F10) or an outline entry's menu opened. In 10 rounds that was 100 row
  menus and 10 outline menus.
- **Fixed:** `NoteView` deletes a row menu once it closes (`_exec_row_menu`), and the
  outline deletes its menu when it hides. Tests in `test_hoist_ui.py` and
  `test_outline_ui.py` check this.
- **After:** 797 widgets before and 797 after 20 rounds while reading, 803 and 803 in edit
  mode. The page preview, the ⋮ menus and the Format dropdown did not pile up.

# Responsive edits and closing Settings (task 7.18)

Same machine, Windows display scale 125%. `uv run python tools/perf_edit.py`. "Before" is
commit `4595704` with this task's version of the tool (run from a temporary worktree), so
both use the same steps. Medians of 5; the "after" cells give the range over four runs.

| | Before | After |
|---|---:|---:|
| Indent, 601 nodes | 305 ms | 25 to 63 ms |
| Move, 601 nodes | 307 ms | 24 to 46 ms |
| Undo, 601 nodes | 307 ms | 26 to 55 ms |
| **Indent, 1,501 nodes** | 748 ms | **50 to 78 ms** |
| **Move, 1,501 nodes** | 757 ms | **38 to 73 ms** |
| **Undo, 1,501 nodes** | 779 ms | **47 to 78 ms** |
| **Close Settings, 1,501 nodes, nothing changed** | 1,383 ms | **34 to 44 ms** |
| Close Settings, 1,501 nodes, text size changed | 1,432 ms | 1,040 to 1,240 ms |

Each time includes painting the page afterwards. No widgets were left behind (the leak
check above: 800 and 806 widgets before and after 20 rounds).

## What was slow, and the fix

Profiling one Indent on the 1,501-node note: making 1,501 `NodeRow`s took 0.75 s of every
redraw, `QScrollArea.setWidget` 0.45 s and `takeWidget` 0.12 s (per call, on top of laying
every row out).

- **Rows updated in place.** `NoteEditor.show` now calls `NoteView.refresh` instead of
  `rebuild`. Both start from one layout plan (`_plan`: each node's row kind, indent,
  parent and card), so they cannot place a node differently. `refresh` keeps the row of
  every node still there and gives it its new tree node (`NodeRow.set_place`); only new
  nodes, or a node that needs another class of row (a type change to or from a table or
  picture, a different picture file), get a new row. A layout is filled again only if its
  widgets or their order changed, so moving one block moves one card. Then it sets
  collapse state and badges, what is hidden, changed marks, matches, study blanks and the
  selection, and puts back the scroll position and the focus as `rebuild` does. This
  covers every edit: typing, indent, outdent, moves (one or many), drag and drop, insert,
  split, merge, Remove line, Drop block, type, style and format changes, pills, tables,
  and their undo and redo. `rebuild` is still used to enter or leave edit mode, for
  Cancel, when the hoisted node is gone (focus mode falls back), and when an edit would
  need more than 150 new rows (`REFRESH_MAX_NEW_ROWS`: a long paste, undoing a big Drop
  block), where making the rows costs about the same anyway.
- **A row is laid out again only if it looks different.** A node's `position` changes when
  a sibling above it moves, so comparing whole nodes laid out the title of every later
  block again. `set_place` compares only what a row draws.
- **The page is laid out once.** Showing a widget makes Qt lay out every layout above it
  at once, so each moved row laid out the whole page. `refresh` turns the page's and the
  cards' layouts off while it moves rows, then lays out only the cards that changed and the
  page, once.
- **The top row is found by binary search.** `row_at_top` mapped all 1,501 rows to page
  coordinates for each redraw; it now looks at about 11.
- **The edit-mode outline is a cosmetic pen.** At a 125% display scale, Qt has no fast
  path for a dashed 1 px pen, so each outline cost about 1.6 ms to paint and a page of rows
  about 20 ms, every time edit mode was painted (scrolling too). The idle outline is now
  one device pixel wide, which keeps the fast path: the same at 100%, and a hair thinner
  at 125%.
- **Closing Settings goes back without opening the note again**
  (`ReaderScreen.resume`), unless a setting that lays the page out differently changed
  (`LOOK_KEYS`: text size, note font, reader width, line spacing, page tags). The theme
  and Select whole blocks already apply in place. The note is also opened again when
  Settings was opened from edit mode, since its draft carries on in edit mode. Otherwise the
  reader is as it was left: the same rows, scroll position, sidebar and focus.
- **Study blanks are found once per tree** (`NoteView.study_keys`): the reader asked
  about six times as a note opened. This makes opening a note faster too, which is most of
  the gain in the "text size changed" row.

## Not changed

- Closing Settings after a look setting changed still opens the note again (about 1 s at
  1,501 nodes), and so does closing it after leaving edit mode, which enters edit mode
  again. Both redraw every row.
- Entering and leaving edit mode, and Cancel, still redraw the page (about 0.8 s at 1,501
  nodes): every row's outline and handles change.
- What is left of an edit is spread out: the core's tree operations and change summary,
  the reader's search again and the outline (about 15 ms together), the layout plan and
  placing every row (about 15 ms), and painting the page (about 15 ms).

# Opening a long note (task 7.21)

Same machine as above. Fixture F, a 134-page calculus PDF, imports as a note of 8,657 rows.
Opening it from Home froze the window for 2.7 s (each row is a widget made and laid out
before the page shows); with the profiler on, as first measured, 3.6 to 3.8 s.

## How the numbers are taken

- **Synthetic**: `uv run python tools/perf_edit.py`, "Open a long note": a note of 1,400
  blocks of 5 lines (8,401 nodes) opened from Home in a real `MainWindow`, until the page
  is shown. The median of 3 runs.
- **Fixture F**: the same, on the note imported from fixture F (not in git), with the
  longest gap between ticks of a 10 ms timer as the freeze. Three runs each.

| Open from Home | Before | After |
|---|---:|---:|
| Synthetic, 8,401 nodes | 3.37 s | **2.42 s** |
| Fixture F, 8,657 nodes | 2.72 s | **1.92 s** |
| Text layouts per row | 2 | **1** |

## What was slow, and the fix

- **Every row was laid out twice.** The reader asked for the page's scroll position (to
  keep the PDF pane in step) before it was shown, which made every row at a width the page
  did not have yet; showing it laid them all out again at the real width.
  `NoteView.scroll_position` is now None for a page not made yet: it has no place to keep.
- **The page being replaced was laid out again.** Opening a note applies the view settings
  (text size, page tags, line spacing) before the new page replaces the old one, and each
  setter laid out every old row again, about 0.8 s on fixture F when another long note was
  open. They now do nothing when the value is unchanged. Marking a tip as seen applied them
  too.
- **Work per character for text with no marks.** `study.blanks` (whether the note has
  anything to study) and `marks.runs` (the inline formats each row draws) went through
  every character of every row; text with no hidden highlight, or no marks at all, now
  returns at once.

## Not changed

What is left is one widget per row: making the 8,657 rows (about 0.5 s), then showing the
page, which styles and lays out each of them (about 1.1 s). Opening still grows with the
note's length. Making only the rows near the view is in the Optimisation pass of
`LATER.md`. Leaving a long note for another also costs about 0.3 s, as its page is taken
down.

# Cleanup v2 (task 8.1)

Same tool, `tools/perf_edit.py`, on the same machine (2026-12-20).

| | Before | After |
|---|---:|---:|
| **Close Settings, 1,501 nodes, text size changed** | 1,040 to 1,240 ms | **75 ms** |
| Close Settings, 1,501 nodes, nothing changed | 34 to 44 ms | 42 ms |
| Typing, 1,501 nodes, edit mode, per character (new case) | | 5.3 to 5.4 ms (slowest 10 ms) |

- **Closing Settings after a look change** (`CLEANUP_v2.md` item 2): the rows already take
  a new text size, font, spacing, width or page tags in place while Settings is open, so
  `ReaderScreen.resume` no longer opens the note again; it only scrolls back to the saved
  place.
- **Typing** (item 3): about 5 ms per key at 1,501 nodes, well under a frame, so the
  repeated tree passes were left as they are.

# Large tables (task 8.12)

Same machine (2026-12-24), `uv run python tools/perf_edit.py --table`: a table of 50 rows by 8
columns in a 301-node note, in a real `MainWindow`, each time with the page painted again.
"Before" is commit `9c6fd4f`. Medians, over two runs each.

| | Before | After |
|---|---:|---:|
| Typing in a cell, per key | 77 to 78 ms | **16 ms** |
| Tab to the next cell | 61 to 67 ms | **11 to 12 ms** |
| Insert a row | 93 to 101 ms | **31 to 32 ms** |
| Insert a column | 104 to 108 ms | **30 to 31 ms** |
| Undo of either | 100 to 101 ms | **29 to 30 ms** |
| One scroll step (60 px) past the table | 52 ms | **6 to 7 ms** |
| Cells laid out per key | 400 | **1** |

- **A cell is laid out once.** `TableRow` keeps each cell's text layout by its text, font and
  width, so a key lays out one cell, and a new row none but its own.
- **Only the cells in view are painted.** Every paint drew all 400, also those scrolled away.
- **Cell offsets are counted once per table.** Painting asked where each cell starts in the
  table's text, and each answer counted from the first cell: 80,000 steps a paint.
- **A table's JSON is read once.** One key read the same content several times over; the last
  tables read are now kept (`core.table`).

`tests/test_wide_tables_ui.py` fails if a key lays out more than the cell typed in, or if a key,
a Tab or a scroll step takes far longer than this.

# Start and Flashcards page (task 9.2)

Same machine (2026-12-26), `uv run python tools/perf_start.py`, off screen. "Before" is commit
`d51340d`. Items 6 and 7 of `maintenance/CLEANUP_v3.md`.

**Start**, from `app.run`, on libraries of 40 notes of 601 rows. Medians of 3 starts.

| | Before | After |
|---|---:|---:|
| Window shows, 5 versions a note (24 MB of history) | 2,359 ms | **1,995 ms** |
| Window shows, 25 versions a note (122 MB) | 3,807 ms | **2,022 ms** |
| Unused files gone, 5 versions a note | 2,379 ms | 2,326 ms |
| Unused files gone, 25 versions a note | 3,830 ms | 3,463 ms |

- **The clean-up runs in a worker once the window is up** (`db/cleanup.py`,
  `ui/start_cleanup.py`), so a long history no longer holds the window back. Before the window
  shows, it only lists the files there are and holds a view of the database.
- **`Repository.unplaced_rows` reads only the versions of boards**, not those of every note.

**Flashcards page**, `CardsPage.show_cards`. Medians of 5 times before, 3 after.

| Cards in one notebook | Before | After |
|---|---:|---:|
| 1,000 in 20 notes | 354 ms | **46 ms** |
| 6,000 in 70 notes | 6,937 ms | **230 ms** |

- **The cards are counted once** (`core.flashcards.count_by_note`) and the result shared out by
  note, instead of going through all of them for each note. `tests/test_card_counts.py` compares
  the numbers with the old way of counting.

# Card box (task 9.12)

Same machine (2026-12-26), `uv run python tools/perf_start.py --box`, off screen: a library of
6,000 cards (4,000 of them learnt) in 70 notes and 10 notebooks. Medians of 3.

| | Time |
|---|---:|
| Opened, from the click until it is painted | **247 ms** |
| A letter searched | 12 ms |
| Sorted by a column | 17 ms |
| All cards selected | 23 ms |
| Another notebook picked | 26 ms |
| A bar of the graph picked | 7 ms |
| A day of cards paused, stored and read again | 230 ms |

- **One query reads every card with its dates** (`Repository.list_cards`), not one for each card.
- **Only the lines in view are drawn**: a list view with a delegate, not a widget for each card.
- **The search text of a card is made once**, in lower case and without accents, when it is read.

`tests/test_card_box_ui.py` fails if opening it, or selecting and searching, takes over 2 seconds.

# Long notes open faster (task 9.10)

Same machine (2026-12-28), off screen: `tools/perf_open.py` with fixture F and an ordinary
lecture PDF. "Before" is commit `e172f69`. Open is the median of 5 times from Home; the others
are one run each, so allow for some noise.

| | Fixture F, before | after | Ordinary, before | after |
|---|---:|---:|---:|---:|
| Rows in the note | 5,728 | 5,728 | 850 | 850 |
| Rows made when it opens | 5,728 | **35** | 850 | **31** |
| Open | 3,093 ms | **224 ms** | 449 ms | **71 ms** |
| Edit mode on | 3,085 ms | **169 ms** | 364 ms | **126 ms** |
| Edit mode off | 6,169 ms | **335 ms** | 745 ms | **127 ms** |
| Indent | 190 ms | 94 ms | 20 ms | 12 ms |
| Undo | 213 ms | 51 ms | 23 ms | 15 ms |
| Scroll step, median | 1.9 ms | 0.5 ms | 1.4 ms | 0.5 ms |
| Scroll step, slowest | 9 ms | 24 ms | 7 ms | 15 ms |
| Go to the end | 2 ms | 16 ms | 4 ms | 27 ms |
| Go to the middle | 2 ms | 51 ms | 3 ms | 64 ms |

(Fixture F gave 8,657 rows when task 7.21 measured it; the import has changed since.)

- **Only the rows near the view are made** (`NoteView`, `ui/reader/filler.py`), and more as the
  student scrolls. The others keep their room at a guessed height. A guess that is off moves the
  scroll bar, not the text in view.
- **What costs more now**: about one scroll step in ten makes the next rows, and a jump makes
  those around where it lands. Over 300 steps through fixture F, 1 in 20 took over 16 ms, the
  slowest 30 ms. Over a quarter of the profiled time was the first read of each picture's size:
  1 to 3 ms just after the import, 0.1 ms from then on.
- **With a screen reader** (`ui/screen_reader.py`) the note opens as fast, then the other rows are
  made in steps of about 50 ms: 79 of them for fixture F. After that, edits take as long as before.
- `tests/test_rows_near_view.py` fails if opening a note of 1,200 rows makes 150 or more.

# Import accuracy and speed (task 9.15)

Same machine and tool as task 5.5. Scanned pages in the lecture mix are read by OCR since task 8.4, so
its times are not those of the table at the top. Both versions were timed right after each other on a
quiet machine: the times taken when the task began were nearly twice as long for the same code, as the
computer was busy, and are not used here.

Lecture mix (200 pages, 54 of them scanned), in seconds:

| Step                    | Before | After     |
|-------------------------|-------:|----------:|
| Reading                 | 6.41   | 6.10      |
| Recognising             | 68.88  | **53.74** |
| Cleaning and building   | 0.21   | 0.23      |
| Saving                  | 1.43   | 1.55      |
| **Import, total**       | 77.14  | **61.80** |

Reading PDFs with a text layer, the better of two runs, in seconds. "After" includes looking for tables:

| Fixture            | Before | After |
|--------------------|-------:|------:|
| F, 134 pages       | 10.71  | 8.90  |
| G, 75 pages        | 2.27   | 1.80  |
| B, 103 pages       | 1.35   | 1.17  |
| E, 38 pages        | 1.28   | 1.15  |
| H, 7 pages         | 1.18   | 0.97  |

What changed:

- **Two scanned pages are read side by side**, with four threads each, not one with eight: the model
  gains little from more than four. Pages are still drawn one at a time (PDFium's lock), results are
  taken in page order, and a cancel stops both.
- **One text object's font, size, angle and colour are read once**, not for every character.

Not done: three or four pages at once. It was no faster, and each page takes some 600 MB while it is
read (peak 0.9 GB for one at a time, 1.5 GB for two, 2.7 GB for four).

# Clean-up and smoothness (task 9.17)

Same machine as above, all off screen. "Before" is commit `4f896fd`; the two versions were timed in turn, two
runs each unless noted, and the runs agreed to within about 10%.

**A change of theme**, in Settings, with a note of 601 rows open behind it
(`uv run python tools/perf_edit.py --theme`):

| | Before | After |
|---|---:|---:|
| New look on screen, motion off | 238-246 ms | 226-228 ms |
| Longest freeze after that | 296-304 ms | **82-86 ms** |
| Freezes over 80 ms | 4 | 1 |
| Everything styled, motion off | 2.1-2.2 s | 2.0-2.1 s |

**Settings with a long history** (400 versions, 120 MB; one run):

| | Before | After |
|---|---:|---:|
| One switch, slider step or other change | 100 ms | **11 ms** |
| Opening Settings again | 119 ms | **28 ms** |

**The first seconds after the start.** Two sample libraries: a small one, and a full one with 12 notebooks with
photo covers, 4K wallpapers, a notemate and 58 MB of history. The app was left alone for 6 or 9 s; a moment
counts as a freeze from 30 ms. Two runs each, except the first drawing after the change (one run):

| | Before | After |
|---|---:|---:|
| Longest freeze while Settings is prepared, small library | 343-384 ms | **55-61 ms** |
| The same, full library | 327-339 ms | **56-58 ms** |
| All freezes together, small library | 1,109 ms | 207-217 ms |
| First drawing of Home, full library | 263-296 ms | 175 ms |
| First opening of Settings, once prepared (one run before, two after) | 70 ms | 105-109 ms |

**Notes:**

| | Before | After |
|---|---:|---:|
| Where a dragged row may drop, each mouse move, 8,401 rows (one run) | 5.4 ms | 2.2 ms |
| Preparing the text for a search, 8,401 rows | 44-49 ms | 3-4 ms |
| Saving 1,501 rows with 1 / 30 / 100 versions | 55-58 / 78-80 / 108-115 ms | 46-53 / 44-55 / 53-58 ms |
| Saving 8,401 rows with 1 / 30 / 60 versions | 337-374 / 415-423 / 517-526 ms | 306-321 / 300-327 / 307-308 ms |
| One Restore on the review screen, 134 pages | 468-477 ms | 304-308 ms |

**Everyday actions.** About eighty were timed one by one on a small library with real lectures. The longest
moment without an answer was under 170 ms for all but three:

| | Before | After |
|---|---:|---:|
| Opening Keyboard shortcuts | 332-364 ms | **107-131 ms** |
| Opening the Editing guide from outside a notebook (one run) | 321 ms | 230 ms |
| Opening a notebook, 1,211 or 809 rows (median of 12) | 81 ms | 71 ms |
| A change of style with Settings open | 219 ms | not changed |

What changed:

- **The keys of a shortcut are painted in one widget**, not a label for each key and each "+".
- **The header of a note measures each button once** each time it is placed.
- **Settings' long sections are styled in groups of up to 90 widgets**, and the Editing guide is built when it is
  first opened. The parts out of view wait 0.25 s after each click, scroll or key.
- **Settings is prepared in about 200 small steps after the start**, not one category at a time, and laid out
  one category at a time. No step starts within 0.25 s of a click, scroll or key. The price is a slightly
  slower first opening of Settings.
- **A large JPEG is first read at the size it is shown.** Other pictures, such as PNG, gain nothing from it.
- **"Space used" read every saved version at each change in Settings.** Now it is read when Settings opens or
  the history setting changes, and SQLite gives the size of a text without loading it.
- **A save reads the dates of the versions, not their titles**, which are inside their data.
- **Marks are tidied only where there are any**, which was half of the time to build an imported note's tree.

Slow tests: `test_build_fixtures.py` went from 359 to 41 s and `test_review.py` from 352 to about 100 s, as each
sample PDF is read once in a file. The whole suite, 12 files at a time, took 334 s.

Still slow, in `LATER.md`: Done and resizing in very long notes, and a change of theme after a long note was
read to its end.

**The freeze just after the start** (2027-01-02). A library with 31 notemate pictures of 367 MB, off screen, its
pictures read from the disk, old and new code in turn, two runs each:

| | Before | After |
|---|---:|---:|
| Longest freeze while Settings is prepared | 668 and 1,057 ms | **56 and 52 ms** |

- Settings opened its 13 previews in one go on the UI thread: up to 0.1 s for each file, then its first frame decoded
  twice. Now one thread of their own opens them one by one, each first frame once, at the size of the preview.
- The sample library above had one small notemate, so its numbers did not show this.

With that fixed, the same library with the real Windows fonts, in a window kept off the screen, two runs each:

| | Before | After |
|---|---:|---:|
| Longest freeze while Settings is prepared | 258 and 339 ms | **73 and 74 ms** |
| The window shows after | 1.7 s | 2.05 s |
| Settings is ready, after the window shows | 5.6-5.9 s | 4.9-5.1 s (2.8 s with no rests) |

- On the real screen it was the same: 279 and 342 ms before, 72 and 72 ms after; the window shows after 1.6 and 2.0 s.
- The font preview in Settings mixes Chinese, Japanese and Korean, and the first such text makes Windows look for its
  fonts, which takes about 0.3 s, once. Off screen Qt has fonts of its own, so runs there do not show it. Now it is done
  before the window shows. On a thread it took as long, and text in a font not used before waited for it.
- The steps that prepare Settings came one right after another, and were felt as one freeze. Each is now followed by a
  rest twice as long as it took.
- Its controls were all filled in twice, the second time in one step of about 50 ms. Now once.

## Inequalities in a graph

Same machine (2027-01-02), off screen, in Dark: a plane of 1172 x 652 px painted while it is moved,
so nothing is kept from the picture before. Medians of 10.

| | Time |
|---|---:|
| Three regions with straight edges | 14 ms |
| Six regions with straight edges | 22 ms |
| Three regions with curves | 23 ms |
| One circle (as an equation: 19 ms) | 20 ms |
| Three circles (as equations: 41 ms) | 53 ms |
| A slider step with three regions, one of them a circle | 22-24 ms |
| To find what to say when regions do not overlap | 7-10 ms |

- **Each side is worked out once on one grid** and kept, for the edge, the fill and the overlap.
- **Regions are compared a row of the grid at a time**, as whole numbers, not place by place. Three
  circles took 83 ms before.

## Distributions in a graph

Same machine (2027-01-02), off screen, in Dark: a plane of 1172 x 652 px painted while it is moved or
a slider is. Medians of 10.

| | Time |
|---|---:|
| One curve, sin(x), to compare | 10 ms |
| binomial(10, 0.5) with a part | 7 ms |
| binomial(1000, 0.3) with a part, all of it in view | 17 ms |
| A slider step of binomial(1000, p) or poisson(m) near 900 | 17-20 ms |
| A slider step of tdist(v) with a part | 19 ms |
| Four distributions with about 1000 bars each | 54 ms |
| A quadratic through 200 points | 21 ms |

- **The limit is 1000**, for n, a mean and degrees of freedom. All the bars of 1000 are worked out in
  under 1 ms and none of them overflows: they come from logarithms (`lgamma`).
- **Bars less than 8 px apart are one outline**, not a box each.
- **Room for a label is looked for on a grid of 8 px squares** that the curves go through. With every
  point of every curve, eight distributions took 1 s.
