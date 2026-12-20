# Cleanup audit v2 (2026-12-20)

Review of the codebase at commit `71cdf57` (after task 7.14), looking for bugs, redundancy,
tech debt and performance. Nothing in the code was changed. The previous review is
[`CLEANUP_v1.md`](CLEANUP_v1.md). Its items 1, 2, 4 and 5 are done (task 7.1), and item 2
step 3 was done as task 7.18.

**Priority scale.** An item is never ranked higher just because removing it would make the
code tidier.

| Priority | Meaning |
|---|---|
| **P1** | Fix soon: students can hit it, or it loses or hides data. |
| **P2** | Worth doing: a visible slowdown, or a behaviour that needs a decision. |
| **P3** | Optional: do it only while working in that area anyway. Students see no difference. |

## Health check

| Check | Result |
|---|---|
| `ruff check` | passes |
| `ruff format --check` | passes (312 files) |
| `mypy` (strict) | passes (257 source files) |
| `pytest` | Full run: 2696 passed, 4 failed, 2 skipped, 4 xfailed (27 min 53 s). All 4 failures are focus or window checks. Run alone, 2 of them pass (`test_pdf_mouse_scroll`, `test_settings_screen`). The 2 PDF-export focus tests in `test_export_screen.py` still failed alone: `QApplication.focusWidget()` was `None`, which means the app window was not active. Rerun on an idle machine after the v1.2 release, all 16 tests in `test_export_screen.py` passed, so these were focus being taken by other windows, not a bug. An earlier run also had 1 focus failure in `test_multi_import.py` that passed when run alone. |
| TODO / FIXME / HACK markers | none |

No P1 items were found. The layers are still kept apart (no Qt in `core/` or `importer/`,
no SQL in `ui/`).

## Follow-up on v1

`CLEANUP_v1.md` gave task 7.18 its **item 2, step 3** (update rows in place instead of
redrawing the page). It did **not** give 7.18 **item 3** (very large UI classes): that one
was left "for the tasks that touch those areas".

| v1 item | Planned in | Status now |
|---|---|---|
| 2, step 3: redraw on every edit | Task 7.18 | **Done.** `NoteView.refresh` and `_plan` (`ui/reader/note_view.py:1255`, `:744`) update rows in place, and `NoteEditor.show` calls `refresh`. Indent, Move and Undo on a 1,501-node note dropped from 748–779 ms to 38–78 ms, and closing Settings with nothing changed from 1,383 ms to 34–44 ms (`docs/performance.md`). 7.18 is ticked in `TASKS.md` along with all 4 of its "Done when" boxes. `tests/test_responsive_edits.py` (17 tests) compares each in-place edit with a full rebuild and checks focus with real input. What's left over is v2 item 2 (closing Settings after a look change). |
| 3: very large UI classes | No task ("when touched") | **Not done.** No class was split out (there is no `SearchController` or `EditModeController`). `ReaderScreen` grew from 207 to 243 methods, and `note_view.py` nearly doubled, partly because of 7.18's `refresh` path. Carried over as v2 item 7, still P3. |

## Summary (sorted by priority)

| # | Priority | Kind | Where | Issue in short | Tests |
|---|---|---|---|---|---|
| 1 | P2 | Bug / decision | `ReaderScreen` prefs → `Repository.retention`, `Repository.prune_versions` | A lower history limit only takes effect when each note is saved again | Partly |
| 2 | P2 | Performance | `ReaderScreen` look change → `NoteView.rebuild` | Closing Settings after a text-size change takes 1.0–1.2 s on a 1,501-node note | No timing test |
| 3 | P2 | Performance (measure first) | `EditSession.push`, `History.push`, `NoteEditor.text_edited` / `_changed` | Each typed character walks the whole tree about 6 times | Correctness only |
| 4 | P3 | Bug risk | `PageImages.__init__`, `page_sizes`, `image` (`ui/page_view.py`) | `except Exception` turns any error, including a code bug, into "PDF can't be shown" | Partly |
| 5 | P3 | Performance | `ReaderScreen._on_search_changed` / `_find` | Search reruns on every keystroke with no delay, up to 4 full passes when hoisted | Correctness only |
| 6 | P3 | Performance | `Repository.save_tree` → `add_version` → `_version_data` | Each Save reads the stored tree twice and saves a full JSON copy | Correctness only |
| 7 | P3 | Tech debt | `ReaderScreen`, `NoteView`, `NodeRow`, `SettingsScreen` | These classes nearly doubled in size since v1 | Covered by UI tests |
| 8 | P3 | Redundancy | `_area`, `_union` (importer), `_round_button` (UI) | Copy-pasted helpers, plus same-named helpers that do different things | Indirectly |
| 9 | P3 | Docs debt | Comments and docs that mention `CLEANUP.md` | They point to the old path now that the file has moved | n/a |

## Status of every cleanup item (task 8.1, 2026-12-20)

| # | Status |
|---|---|
| 1 | **Done, the user's decision: prune at once.** Changing either Version history setting prunes every note (`Repository.prune_all_versions`, one transaction), and Space used updates. Tests: `test_versions.py::test_pruning_every_note_applies_a_lower_limit_at_once`, `test_settings_v11.py::test_a_lower_history_limit_prunes_existing_versions_at_once`. |
| 2 | **Done.** `ReaderScreen.resume` keeps the rows after a look change (they already follow it) and only scrolls back to the saved place: 1,040–1,240 ms → 75 ms (`docs/performance.md`). `test_responsive_edits.py` checks the rows are kept, the size changed, the place and the focus. |
| 3 | **Measured, left as is.** `tools/perf_edit.py` now types 50 characters: 5.3–5.4 ms per key at 1,501 nodes (slowest 10 ms), so the tree passes were not changed. |
| 4 | **Not needed now (P3).** Still there (`ui/page_view.py:63`, `:84`, `:98`). Students see the same thing either way: a bad PDF and a code bug both end as "can't be shown". It only matters for diagnosing a future pypdfium2 upgrade, so narrow the catch in the task that upgrades pypdfium2 or next changes `page_view.py`. |
| 5 | **Not needed now (P3).** Still there (`_find`, `reader_screen.py:1508`–`:1518`). Never seen as lag: the 200-page open and scroll test passes, and the search box has never been reported as slow. Do it together with splitting out a search controller (item 7). |
| 6 | **Not needed now (P3).** Still there (`save_tree` and `_version_data`, `db/repository.py:469`, `:665`). Full snapshots are by design (6.1), pruning limits how many build up (item 1 now applies at once), and Save has never been measured as slow. |
| 7 | **Not needed now (P3).** Still there (3,446 / 3,112 / 2,199 / 1,723 / 1,106 lines). Students see no difference, and the UI tests cover these classes. Splitting without a task that needs it would be churn with risk; split a piece when a v1.3 task changes it. |
| 8 | **Not needed now (P3).** Still there (`_area` ×2, `_union` ×2, `_round_button` ×2). No run-time effect, and these helpers have not changed in v1.2. Move the box helpers into `importer/geometry.py` the next time importer geometry changes (for example task 8.10). |
| v1 1, 2, 4, 5 | **Done** in task 7.1 (`CLEANUP_v1.md`). |
| v1 2, step 3 | **Done** in task 7.18. |
| v1 3 | **Not done**, carried over as item 7 above. |
| 9 | **Done** for `docs/performance.md`, `note_editor.py` and `conftest.py`. Finished tasks' files left as historical records. |

---

## 1. A lower history limit only takes effect on the next save (P2, bug or decision)

- **Where:** `ReaderScreen._apply_prefs` (`ui/reader/reader_screen.py:1115`) sets
  `self._repo.retention`. `Repository.prune_versions` (`db/repository.py:636`) is only
  called from `Repository.add_version`, which runs on every Save.
- **Issue:** Suppose a student lowers "Keep every version for" or the per-note cap in
  Settings → Storage. Nothing gets pruned until each note is saved again. A note that is
  never edited again keeps all its old versions for good.
- **What it affects:** the database size, and the history count and size that Settings
  shows (`SettingsScreen._show_history_size`, which calls `Repository.history_size`). These
  do not go down after the change, so the setting looks broken. The Version history list of
  a note that hasn't been saved since also still shows the old versions.
- **Possible fix:** when the retention setting changes, prune every note once (one
  transaction, cheap), then refresh the history size. If keeping versions until the next save
  is what you want, write that down and leave the code as it is. The 6.15 decisions don't say
  either way, so this needs your call.
- **Tests:** `test_versions.py::test_saving_prunes_with_the_retention_set_on_the_repository`
  checks pruning on Save. `test_settings_v11.py` (around line 415) checks that the setting
  reaches `repo.retention`. **No test checks what happens to existing versions when the
  setting changes.**

## 2. Closing Settings after a look change is slow on long notes (P2, performance)

- **Where:** `ReaderScreen._on_setting` marks `_look_changed` for `LOOK_KEYS`. When Settings
  closes, the note view is built again (`NoteView.rebuild`) instead of updated in place.
- **Issue:** `docs/performance.md` (task 7.18 table) measures 1,040–1,240 ms at 1,501 nodes
  after changing the text size, against 34–44 ms when nothing changed. Task 7.18 made edits
  fast but left this path as a full rebuild.
- **What it affects:** returning to a long note after changing text size, font, line
  spacing, reader width or page tags. Short notes are not affected.
- **Possible fix:** apply font, size and spacing to the existing rows (`NodeRow` restyle or
  relayout) and keep `rebuild` only for changes to row structure. Time it with
  `tools/perf_edit.py` before and after.
- **Tests:** `test_settings_return.py` checks behaviour and focus after returning. **No test
  checks the timing**: `test_performance.py` only covers import and open/scroll.

## 3. Typing walks the whole tree several times per character (P2, measure first)

- **Where:**
  - `EditSession.push` (`core/history.py:750`) runs `command.apply(history.tree)` only to
    check that the note won't be left empty. Then `History.push` (`core/history.py:450`)
    applies the same command again.
  - `History.push` compares `after == before` (`Tree.__eq__`, which compares every node) and
    builds `_Step.between`, which runs two full `diff`s.
  - `NoteEditor.text_edited` → `_show_row` → `_changed` (`ui/editor/note_editor.py:318`,
    `:187`) runs `session.summary()`, another full diff.
  - In focus mode (hoisted), `NoteEditor.push_all` → `_stays_in_branch` applies the commands a
    third time.
- **Issue:** each `Tree` operation copies the node dict (`_Draft`), so every typed character
  costs about 6 O(n) passes. That's fine at a few hundred nodes, but it grows with the note.
  Typing latency has never been measured; only Indent, Move and Undo have.
- **What it affects:** typing responsiveness in very long notes (1,500+ nodes). Pinyin IME
  input goes through the same path.
- **Possible fix:** first add a "type 50 characters" case to `tools/perf_edit.py`. Only if
  that is noticeable: have `EditSession.push` reuse the tree it already computed (pass it to
  `History.push`), and skip `summary()` on a keystroke when the node is already marked as
  changed.
- **Tests:** `test_history.py` and `test_editing.py` check correctness, including the
  typing-merge rules. **There is no timing test.**

## 4. `PageImages` hides every error as "the PDF can't be shown" (P3, bug risk)

- **Where:** `PageImages.__init__`, `page_sizes` and `image` (`ui/page_view.py:63`, `:84`,
  `:98`) all use `except Exception`.
- **Issue:** these are meant for a missing, damaged or locked PDF. But they also swallow
  programming errors (a `TypeError` or `AttributeError` after a pypdfium2 upgrade, for
  example). The original-PDF pane would then just look empty, with nothing logged.
- **What it affects:** the Original PDF pane, the review screen's page previews and the
  page-tag preview. Students see no difference today. The cost is that a future regression
  becomes hard to diagnose.
- **Possible fix:** catch `pdfium.PdfiumError` and `OSError` (the errors a bad file actually
  raises), or keep the broad catch but log the traceback.
- **Tests:** `test_original_pdf.py` covers a missing PDF. **No test checks that an
  unexpected error is not swallowed.**

## 5. In-note search reruns on every keystroke (P3, performance)

- **Where:** `ReaderScreen._on_search_changed` → `_find` (`ui/reader/reader_screen.py:1482`).
- **Issue:** every keystroke runs `find_matches` over the note with no delay. When hoisted
  with the "Whole note" setting, `_find` runs it on the whole forest twice and on the branch
  twice (once in the condition, again for `matches` and `_outside`).
- **What it affects:** typing in the search box on very long notes. Not measured. The open
  and scroll test for a 200-page note passes, so it is probably fine today.
- **Possible fix:** compute each `find_matches` once and reuse the result. Add a short
  delay (about 100 ms) only if a measurement shows lag.
- **Tests:** `test_search.py` and `test_hoist_ui.py` check matches and counts. No timing test.

## 6. Save reads the stored tree twice (P3, performance)

- **Where:** `Repository.save_tree` (`db/repository.py:447`) loads the stored tree to diff
  against. `add_version` → `_version_data` (`:651`) then loads it again and writes the whole
  note as JSON into `note_versions`.
- **Issue:** this is two full reads, plus a full JSON copy of the note on every Save. That
  is by design (each version is a full snapshot), and pruning limits how many build up.
- **What it affects:** Save time and database growth on very long notes. Small in practice.
- **Possible fix:** build the version JSON from the `tree` already in memory, after
  remapping the new ids. Only worth doing if Save is ever measured as slow.
- **Tests:** `test_versions.py`, `test_edit_storage.py` and `test_db_repository.py` check
  that versions and saves are correct.

## 7. Very large UI classes grew further (P3, tech debt)

| File | v1 lines (2026-12-16) | Now |
|---|---:|---:|
| `ui/reader/reader_screen.py` | 2,776 | 3,438 |
| `ui/reader/note_view.py` | 1,716 | 3,112 |
| `ui/settings/screen.py` | 1,144 | 2,195 |
| `ui/reader/node_row.py` | 1,160 | 1,723 |
| `ui/reader/pdf_pane.py` | 1,093 | 1,106 |

- **Issue:** v1 item 3 still applies. Its suggested split (search, edit mode and PDF split
  modes as separate controllers) was not done, and these files grew by up to 80% in v1.2.
- **What it affects:** only how easy the code is to work on. Students see no difference.
  This is **not** a must-fix.
- **When:** split out a piece only when a task needs to change it anyway, such as the
  search controller if item 5 is done.
- **Tests:** these classes are covered by the UI tests (`test_reader_screen.py`,
  `test_edit_mode.py`, `test_settings_screen.py`, and others), which would catch a split
  that changes behaviour.

## 8. Duplicated and same-named helpers (P3, redundancy)

- **True duplicates:**
  - `_area` in `importer/build.py:357` and `importer/extract.py:179`.
  - `_union` in `importer/extract.py:200` and `importer/maths.py:553`. The `maths.py` one
    takes indexes, but its body is the same.
  - `_round_button` in `ui/reader/reader_screen.py:587` and `ui/settings/screen.py:276`.
    The only difference is the `colour` parameter.
- **Same name, different meaning (a trap when reading, not a bug):**
  - `_inside`: box in box (`build.py`) vs point in box (`layout.py`).
  - `_near`: same position (`clean.py`) vs touching (`extract.py`).
  - `_overlap`: an area (`build.py`) vs a bool (`scripts.py`).
  - `_words` appears 4 times with 4 meanings.
- **What it affects:** nothing at run time. A fix made to one copy could miss the other.
- **Possible fix:** move the box helpers into a small `importer/geometry.py` the next time
  importer geometry is changed. Leave the same-named helpers alone unless they cause a
  mistake.
- **Tests:** the importer helpers are covered indirectly by `test_extract*.py`,
  `test_build*.py`, `test_maths.py` and the fixture tests. `iconRound` buttons are checked in
  `test_settings_return.py`.

## 9. References to the old `CLEANUP.md` path (P3, docs)

These still say `CLEANUP.md`, which is now `docs/maintenance/CLEANUP_v1.md`:

- `docs/performance.md` (lines 86, 103, 119, 122, 140)
- `src/notes_helper/ui/editor/note_editor.py:244`, `:522` (comments)
- `tests/conftest.py:52` (docstring)
- `tasks/T7.1-cleanup.md`, `tasks/T7.18-responsive-editing.md`, `TASKS.md:20` (finished
  tasks: these are historical records, so leaving them as they are is fine)

`core/settings_defs.py` `CLEANUP` and its use in `ui/settings/store.py` are a settings
constant with the same name, not a reference to this file.

---

## Checked and found fine

- **Broad exception handlers:** every `except BaseException` in `db/`, `importer/`,
  `core/history.py` and `cover_gallery.py` cleans up and re-raises. The `except Exception`
  handlers in `import_worker.py`, `export_popup.py`, `equation.py` and `bundle_check.py`
  report the error to the student or keep the source. Only `PageImages` (item 4) hides errors
  silently.
- **pdfium thread safety:** every pdfium call in `importer/extract.py` and
  `importer/render.py` holds `PDFIUM_LOCK`. The UI only reaches pdfium through
  `PageRenderer`.
- **SQLite and threads:** each worker opens its own connection (`import_worker.py`
  `connect(db_path)`, `backup.py`). There is a busy timeout and WAL, and `Repository`
  transactions nest through savepoints.
- **Theme application:** `apply_theme` only resets the app style sheet when it actually
  changed. Changes made in Customise are throttled through `_theme_timer`.
- **Search across notes** goes through FTS5 with quoted prefix terms, so the student's input
  cannot break the query syntax.
