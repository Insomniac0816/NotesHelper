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
