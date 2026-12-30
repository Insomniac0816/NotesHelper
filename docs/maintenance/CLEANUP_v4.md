# Cleanup audit v4 (2026-12-30)

First step of task 9.17: a review at commit `4f896fd`, before v1.4 is documented and released.
The previous review is [`CLEANUP_v3.md`](CLEANUP_v3.md). It was written before any code changed; the user
approved it the same day, and "What was done" at the end says what came of each item.

The user asked for one thing above all: Settings must respond quickly, mainly when the theme
changes. So that was measured first.

| Priority | Meaning |
|---|---|
| **P1** | Fix in 9.17: students notice it. |
| **P2** | Worth doing in 9.17: a clear gain for little risk. |
| **P3** | Optional, or better left alone. |

"Tested" means the fix was tried in a script outside the repository. "Measured" means only the
problem was timed. "Read" means found in the code only.

## Summary

| # | Priority | Issue in short | Evidence | Proposal |
|---|---|---|---|---|
| 1 | **P1** | After a theme change the app freezes for moments, for seconds | Tested in part | Fix |
| 2 | P2 | Dragging a row stutters in a very long note | Tested | Fix |
| 3 | P2 | The find box is slow in a very long note | Tested | Fix |
| 4 | P2 | Saving gets slower with a long history (v3 item 8) | Measured | Fix, no migration |
| 5 | P2 | Any change in Settings sets every shortcut again | Measured | Fix |
| 6 | P2 | A timing tool has been broken since 8.29, and nothing noticed | Proved | Fix |
| 7 | P2 | A PDF page that cannot be drawn leaves no trace (v3 item 10) | Read | Fix |
| 8 | P2 | A few tests take most of the time | Measured | Fix |
| 9 | P3 | Two unused pieces of code (v3 item 11) | Read | Remove |
| 10 | P3 | Copied helpers (v3 item 10) | Read | Join two, leave the rest |
| 11 | P3 | Very large classes (v3 item 10) | Read | `LATER.md` |
| 12 | P3 | Other slow moments | Measured | `LATER.md` |

---

## 1. Freezes after a theme change (P1)

- **What happens:** the new look shows quickly, but the app then styles the rest of its 3,000
  widgets piece by piece. A click or scroll waits while a piece is being styled, and some pieces
  are very big. A style, light/dark and an accent all cost the same.

| Settings open, a 1,501-row note behind it | Time |
|---|---:|
| Until the new look is there, without the ink animation | about 0.2 s |
| Styling the rest afterwards | about 2 s |
| Longest freeze in that time | about 0.3 s |

- **Why:** the cost is about 0.4 ms for each widget. The number of style rules hardly matters:
  leaving out about two thirds of them saved only 10 to 20%. The two biggest pieces:
  - **The Editing shortcuts in Settings:** 541 widgets styled as one piece, 0.3 s.
  - **The note screen:** 707 widgets, 0.3 s. Of these, 408 are the Editing guide panel, which is
    built and styled even if the student never opens it.
- **Possible fix:**
  1. Build the Editing guide the first time it is opened.
  2. Style the big Settings sections in groups of rows. They paint nothing themselves, so
     `theme_container` already allows this.
  3. Style what can be seen first, and wait while the student scrolls, types or clicks. A hidden
     screen is styled when idle, or when it is opened.
- **Tested:** steps 1 and 2, with one piece for each row. Runs differ a lot, so compare only
  within a line:

| Computer | Longest freeze, now | Longest freeze, split | All done, now | All done, split |
|---|---:|---:|---:|---:|
| One run at a time | 606 ms | 78 ms | 4.3 s | over 6 s |
| Three at once | 670 ms | 175 ms | 4.9 s | 8.0 s |

- **Watch out:** pieces that small make the whole work about 60% longer, and doing several in one
  go did not help. So the groups must be of a middle size, and step 3 matters.
- **Aim:** no freeze over 80 ms, and all done no later than now. If both cannot be had, the short
  freezes come first, and the report will say so.

## 2. Dragging a row in a very long note (P2)

- **Where:** `drop_spot` (`core/toolbar.py`). On every mouse movement it carries out the whole move
  on a copy of the note, only to see whether anything would change.
- **Measured:** 14 ms for each movement at 1,501 rows, 43 ms at 8,401 (smooth is under 16).
- **Possible fix:** compare the order of the rows under that one parent. **Tested:** the check goes
  from 22 to 4 ms at 8,401 rows, with the same answer in 4,000 random drops.

## 3. The find box in a very long note (P2)

- **Where:** `fold` (`core/search.py`) makes text lower case one letter at a time, for the whole note,
  at every key.
- **Measured:** 22 to 44 ms for each key at 1,501 rows, 175 ms at 8,401.
- **Possible fix:** text with only plain English letters goes in one step; any other text as now.
  **Tested:** one search of 8,401 rows goes from 116 to 36 ms. In focus mode the same search runs up
  to four times (v3 item 10); keep each result instead.

## 4. Saving with a long history (P2)

| Note | 1 version | 30 | 100 (60 for the long note) |
|---|---:|---:|---:|
| 1,501 rows | 48 ms | 70 ms | 109 ms |
| 8,401 rows | 321 ms | 433 ms | 546 ms |

- **Where:** `save_tree` and `prune_versions` (`db/repository.py`) call `list_versions`, which reads
  every version in full to get its title. Neither uses the title.
- **Possible fix:** ask only for the dates and names. v3 thought of a new column; this needs no
  change to the database.

## 5. Any change in Settings sets every shortcut again (P2)

- **Where:** `SettingsScreen._on_setting` refreshes all 67 controls, about 20 ms. Half of it is
  `shortcuts.set_custom`, which goes through every widget in the app.
- **Possible fix:** do nothing there if no shortcut changed. A small gain for every switch.

## 6. A broken timing tool (P2)

`tools/perf_edit.py` calls `cancel_edits`, which went with the Cancel button in task 8.29. mypy checks
`src` and `tests` only. **Possible fix:** repair it, add the theme switch to it, and let mypy check
`tools` too (7 errors today, in two files).

## 7. A page that cannot be drawn leaves no trace (P2)

`PageImages` (`ui/page_view.py`) hides every error in three places. The student sees an empty page, and
`errors.log` says nothing. **Possible fix:** write it to `errors.log`, once for each file. Nothing
changes on screen.

## 8. Slow tests (P2)

- 5,511 tests in 202 files took 9.6 minutes, 12 files at a time. One after another that is far
  longer, which is what the macOS build does. Its limit is now 120 minutes, not 60.
- One sample PDF, `free221`, is behind most of the slowest: one test in `test_review.py` took 219 s, and
  others read the same file again each time.
- **Possible fix:** read each sample once for each test file and share the result, and find out why
  that one test is so slow. No test is dropped or made weaker. The samples are not in git, so this
  helps on this computer, not on GitHub's Macs.

## 9. Unused code (P3)

`BoardPage.is_new` and `text_rect` in `card_art.py`, both known from v3. A script found nothing else:
about 60 more names are used only by tests, and they are how the tests look inside.

## 10. Copied helpers (P3)

A script found 20 groups of the same code. Two are worth joining, as a change to only one would show:
`_is_pill` (the note and its PDF export) and the buttons of the graph, chart and geometry pop-ups, new
in v1.4. The rest are a few lines each and can stay.

## 11. Very large classes (P3)

| File | 1.3.0 | Now |
|---|---:|---:|
| `ui/reader/reader_screen.py` | 4,234 | 5,015 |
| `ui/reader/note_view.py` | 3,487 | 4,413 |
| `ui/settings/screen.py` | 2,804 | 2,867 |
| `ui/reader/node_row.py` | 1,882 | 2,104 |

Splitting them helps no student and risks a lot just before a release. Better as the first task of
v1.5.

## 12. Other slow moments (P3)

- **Done in a very long note:** 1.3 s at 8,401 rows, 0.4 s at 1,501. Most of it draws the page again.
- **Resizing the window with a note open:** 26 to 55 ms for each step.
- **The first letter typed in Settings' search:** about 0.14 s, then 20 to 40 ms.

None of these has a small, safe fix yet.

---

## Checked and found fine

- `ruff check`, `ruff format --check` and `mypy` (strict, 467 files) pass.
- Scrolling: 2 to 5 ms for a normal step in a note, 4 ms in Settings.
- Settings opens in 0.08 s once it is built, and Customise in 0.09 s.
- The new storage code of v1.4 (links, paused cards, pictures of boards, the clean-up at the start)
  was read, and no fault was found.

## Not covered

- **Tests:** 5,424 passed, 77 failed and 10 were skipped, all off screen. Three files (`test_chart_ui`,
  `test_geometry_ui`, `test_graph_app_ui`) also crashed Python there, a known fault of off-screen
  runs. Failures off screen are usual (77 the day before too), but these were not run again on
  the real screen, as that opens windows.
- **Animations** were not timed frame by frame, and nothing was timed on the real screen.
- v1.4 added about 24,700 lines. Only the storage code was read closely.
- macOS.
- Timings are off screen, on made-up notes. The same step took up to twice as long later in the day.

---

## What was done (task 9.17)

The timings are in [`performance.md`](../performance.md).

| # | Outcome |
|---|---|
| 1 | Done. The Editing guide is built when first opened, Settings is styled in groups of rows, the parts nearest to the view go first, and the rest wait 0.25 s after each click, scroll or key |
| 2 | Done, as tested |
| 3 | Done. Plain English text is folded in one step, and focus mode searches at most twice |
| 4 | Done, with no migration: a save reads the versions' dates only. A save still gets slower with a very long history |
| 5 | Done: nothing happens if the shortcuts did not change. A much bigger cost was found here: every change in Settings also read the whole version history, for "Space used". Fixed too |
| 6 | Done. `tools/perf_edit.py` works again and times a change of theme (`--theme`). `mypy` checks `tools` too |
| 7 | Done: the first error of each PDF is in `errors.log` |
| 8 | Done for the two slowest files. Each sample PDF is read once in `test_build_fixtures.py`, and every rebuild during an import review is faster, in the app too |
| 9 | Done |
| 10 | Done for the pill rule and the round and text buttons of the three pop-ups. The rest was left |
| 11, 12 | In `LATER.md` |

**Asked for by the user after the first build, and done:** small freezes just after the app starts. The app
prepares Settings 1.5 s after the window shows, in pieces of up to a third of a second. Now the steps are
small and wait while the student works, and large JPEG covers and wallpapers are read faster. It was in 1.3 too.
About eighty everyday actions were timed next: Keyboard shortcuts and the Editing guide were slow to open, and
are faster now.

**Found on the way, and fixed:** restoring an old version could fail. The restore first saves the note as it
is, if it changed without a version (a flashcard or highlight made while reading). That pruned the history,
sometimes with the very version to restore. It was in 1.3 too.
