# Cleanup audit v3 (2026-12-24)

Review of the codebase at commit `9021152` (release 1.3.0), looking for bugs, redundancy, tech
debt and performance. **Nothing in the code was changed. Every fix below is a proposal.** The
previous review is [`CLEANUP_v2.md`](CLEANUP_v2.md).

v1.3 added about 32,000 lines to `src`, so the audit went to what is new: storage, flashcards,
concept maps, PowerPoint and Word import, OCR, and saving on leaving.

| Priority | Meaning |
|---|---|
| **P1** | Fix soon: students can hit it, or it loses or hides data. |
| **P2** | Worth doing: wrong or slow in a case that can happen, or it needs a decision. |
| **P3** | Optional: do it only while working in that area anyway. |

"Proved" means a script outside the repository made it happen. "Read" means found in the code
only.

## Summary

| # | Priority | Kind | Issue in short | Evidence |
|---|---|---|---|---|
| 1 | **P1** | Data loss | A picture kept on a concept map is deleted with the note it came from | Proved |
| 2 | P2 | Bug | After an Undo that fails in a review, the next grade goes to the wrong card | Proved |
| 3 | P2 | Bug | The end of a review counts cards made in Getting started as due | Proved |
| 4 | P2 | Bug | Other failed writes (restoring a version, for one) say nothing | Proved for one |
| 5 | P2 | Decision | The installed app keeps no record of an unexpected error | Read |
| 6 | P2 | Performance | Start-up time grows with the version history: about 1 s at 131 MB | Measured |
| 7 | P2 | Performance | A notebook's Flashcards page counts every card again for each note | Measured |
| 8 | P3 | Performance | Save gets slower with history: 279 to 653 ms on an 8,401-row note | Measured |
| 9 | P3 | Bug risk | A backup lists the files before it copies the database | Read |
| 10 | P3 | Carried over | v2 items 4, 5, 7 and 8 are still open | Read |
| 11 | P3 | Dead code | Two small leftovers | Read |

**Now tasks of v1.4 (2026-12-24):** items 1 to 5 and 9 are task 9.1, 6 and 7 are task 9.2, and 8, 10 and
11 are for the final clean-up, 9.17. The two decisions, on items 5 and 6, are made (see there). No code
until each task's plan is approved.

## Health check

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` | pass (452 files) |
| `mypy` (strict) | passes (378 source files) |
| `pytest` | All 3,973 tests ran, a process per test file, off screen. 98 failed there and passed on screen. 18 were skipped off screen; the 10 about fonts passed on screen. The other 8 do not apply, or need real PPTX or DOCX samples that `fixtures/` does not have. |
| Qt in `core/`, `importer/` or `db/`; SQL in `ui/` | none |
| TODO / FIXME / HACK markers; network calls | none |

---

## 1. A picture kept on a concept map is deleted with its note (P1, data loss)

- **Where:** `Board.kept_own` (`core/board.py`) keeps the row's `image_path`, which is in the old
  note's folder. `delete_note` and `delete_notebook` (`db/files.py`) delete that whole folder.
- **To see it:** place a picture row on a board, delete the row in its note, choose **Keep as my
  own card**, then delete the note. The card is still there, but its picture file is gone.
- **Also:** a placed picture whose whole note is deleted loses its file in the same way, although
  the board is meant to keep showing what the row last was.
- **Why it matters:** the student asked to keep it. Only a backup brings the file back.
- **Possible fix:** copy the picture into the board's own folder (`notes/<board id>/images/`) when
  it is kept, and before a note is deleted, for the pictures boards still show. `delete_notebook`
  must then also delete its boards' folders, which today wait for the next start.
- **Tests:** none for this case.

## 2. After an Undo that fails, the next grade goes to the wrong card (P2, bug)

- **Where:** `ReviewPage.undo` (`ui/workshop/review_page.py:572`). `grade` handles a failed write;
  `undo` does not.
- **What happens:** the session steps back first, then the write fails (a full disk, a locked
  database). The page still shows card Two while the session is on card One. In the proof, showing
  Two's answer and pressing Missed stored **Missed for One**, and nothing said so.
- **Possible fix:** write first, or put the session back if the write fails, with the message
  `grade` uses.
- **Tests:** `test_flashcards_review.py` covers a failed grade, not a failed undo.

## 3. Getting started's cards are counted at the end of a review (P2, bug)

- **Where:** `ReviewPage._what_next` (`review_page.py:648`) asks for the cards of every notebook.
  `WorkshopScreen._read_cards` leaves Getting started out; this does not.
- **What happens:** the guide tells the student to try making a card. After that, a finished
  "Review all due" says "2 still due today" while the Review button is greyed out. It lasts until
  the sandbox is made again.
- **Possible fix:** leave the sandbox out with the `without` option of `Repository.list_cards`. It was
  made for this and has a test, but the app never uses it.
- **Tests:** none with a card in the sandbox.

## 4. Other failed writes say nothing (P2, bug)

- **Where:** `ReaderScreen.restore_version` (`reader_screen.py:3528`), proved: the button seems to
  do nothing. A board's restore does show a message. From reading, the same goes for the reader's
  timed draft, saved graphs, tags, and creating, renaming and bookmarking a notebook.
- **Why it matters:** no data is lost, as each write is one transaction, but the student is not
  told. It needs a full disk or a locked file, so it is rare.
- **Possible fix:** restore first, with the note's existing banner. For the rest, one shared
  message is enough (see item 5).

## 5. No record of an unexpected error (P2, needs a decision)

- **Where:** nothing in `src` sets `sys.excepthook` or writes a log, and the installed app has no
  console. An error in a button's code is lost.
- **Why it matters:** "Report a problem" cannot ask for anything useful, and items 2 and 4 would be
  invisible in a report.
- **Possible fix:** a small `errors.log` in the data folder (time, version, traceback; limited in
  size), and one message, "Something went wrong". It stays on the computer, so the "no telemetry"
  promise holds. A traceback can hold file names, so the student should be told before sharing it.
- **Decided by the user (2026-12-24):** yes, keep the log. Built in task 9.1.

## 6. Start-up grows with the version history (P2, performance)

- **Where:** `remove_leftovers` (`db/files.py`) runs before the window shows (`app.py:161`). It
  reads every stored version twice: `forget_unplaced_rows` and `image_paths`.

| Library: 40 notes of 601 rows | Boards' rows | Pictures | Together |
|---|---:|---:|---:|
| 5 versions each (26 MB of history) | 50 ms | 151 ms | about 0.2 s |
| 25 versions each (131 MB) | 253 ms | 748 ms | about 1.0 s |

- **Why now:** since 8.29, leaving a changed note saves it, so versions add up faster. Every version
  of the last 7 days is kept, with no limit on their number by default.
- **Possible fix:** run it after the window shows, before anything can be edited, or only once a
  day. Reading only the versions of boards makes the first part nearly free.
- **Decided by the user (2026-12-24):** versions stay unlimited by default. So the fix is to move the
  clean-up to after the window shows, not to keep less.

## 7. A notebook's Flashcards page repeats its count for each note (P2, performance)

- **Where:** `CardsPage.show_cards` (`ui/workshop/cards_page.py:247`) calls `count_due` for each
  note, and each call goes through all the notebook's cards.

| Cards in one notebook | Counting for the page |
|---|---:|
| 1,000 in 20 notes | 200 ms |
| 6,000 in 70 notes | 4.2 s |

- **Why it matters:** the window freezes each time the page shows, also after a review and after
  Reschedule. The first row is an ordinary term; the second is extreme.
- **Possible fix:** work out today's cards once and count them by note.
- **Tests:** the numbers are well tested, so a rewrite is safe. There is no timing test.

## 8. Save gets slower with history (P3, performance)

| Note | 1 version | about 30 | about 100 |
|---|---:|---:|---:|
| 601 rows | 21 ms | 26 ms | 45 ms |
| 1,501 rows | 51 ms | 64 ms | 105 ms |
| 8,401 rows | 279 ms | 409 ms | 653 ms |

`list_versions` reads each version's title out of its full JSON, and Save calls it twice. This
answers v2 item 6, which had never been measured. Ordinary notes are fine. If it is ever worth
doing, keep the title in a column of its own (a migration).

## 9. A backup lists the files before copying the database (P3, bug risk)

`create_backup` (`db/backup.py:207`) lists the files, then copies the database. A note saved by an
import in between would be in the backup without its PDF. The gap is a moment, so it is unlikely.
Listing the files after the copy closes it, and is a one-line move.

## 10. Still open from v2 (P3)

| v2 item | Now |
|---|---|
| 4: `PageImages` hides every error | Unchanged (`ui/page_view.py:63`, `:80`, `:94`). Item 5 would help here. |
| 5: search runs up to four passes for each key | Unchanged (`reader_screen.py:1643`). Never reported as slow. |
| 7: very large classes | Grew again, see below. `ReaderScreen` has 265 methods. |
| 8: copied helpers | A few more: `_area` is now in 3 importer files, `_union` and `_span` are the same, `_is_pill` is in both `note_view.py` and `pdf_export.py`, and `_button` in `plane.py` and `canvas.py`. |

| File | 1.2.0 | 1.3.0 |
|---|---:|---:|
| `ui/reader/reader_screen.py` | 3,438 | 4,234 |
| `ui/reader/note_view.py` | 3,112 | 3,487 |
| `ui/settings/screen.py` | 2,195 | 2,804 |
| `ui/reader/node_row.py` | 1,723 | 1,882 |
| `ui/reader/pdf_pane.py` | 1,106 | 1,392 |

Of the copies, `_is_pill` is the one worth joining: if only one changes, a pill in the note and in
its PDF export would differ. Students see no difference from the rest.

## 11. Leftovers (P3)

Used nowhere, tests included: `BoardPage.is_new` (`board_page.py:269`) and `text_rect`
(`card_art.py:233`).

---

## Checked and found fine

- **Storage:** every change of several steps is one transaction. Row ids are never reused, so cards
  and boards cannot attach to the wrong row.
- **Broad exception handlers:** each one cleans up and raises again, or tells the student. The
  exception is `PageImages` (item 10).
- **PowerPoint and Word files:** passwords, damage, very large parts and XML entities are refused
  with a message. Hidden slides are imported on purpose (`pptx.py`).
- **OCR and crop** run in a worker, and Cancel is checked between batches of lines.
- **Closing with an unsaved note or board** asks first.
- **Third-party notices** cover every library that ships.

## Not covered

- About 81,000 lines cannot all be read closely. Read in full or nearly so: `db/repository.py`, the
  board and review pages, the flashcard rules, and the PPTX reader. The rest was scanned by script
  or read in part, above all the canvas, the graph sketcher, the notemate and Settings.
- macOS, and how screens look, which is for the UI review.
- Timings are single runs (Save: the median of 3) on made-up libraries on this computer.
