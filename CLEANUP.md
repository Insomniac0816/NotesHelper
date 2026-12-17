# Cleanup and optimisation review (2026-12-16)

This is a review of the codebase at commit `0c16745` (after task 6.14). Nothing was changed.
It looks for anything worth cleaning up or speeding up, in order of value.

**Status (task 7.1, 2026-12-18):** items 1, 2, 4 and 5 are done (see "Suggested order" at the
end, and the measured numbers in `docs/performance.md`). Item 2, step 3 is now task 7.18,
and item 3 waits for the tasks that touch those areas.

## Health check

| Check | Result |
|---|---|
| `ruff check` | passes |
| `ruff format --check` | passes (229 files) |
| `mypy` (strict) | passes (188 files) |
| `pytest` | 1574 tests. The full run was stopped after about 50 minutes without finishing. Sample files all passed (see below) |
| TODO / FIXME / HACK markers | none |

The code itself is in good shape: it is typed, lint-clean, the layers are kept apart (no SQL
in `ui/`, no Qt in `core/` or `importer/`), and its docstrings say why as well as what. **No
broad cleanup is needed.** There are two targeted problems worth fixing, plus a few optional
items.

## 1. The test suite is very slow because UI tests keep widgets alive (high value)

Timings per file:

| File | Tests | Time |
|---|---|---|
| `test_tree.py` | 89 | 0.5 s |
| `test_build.py` | 48 | 0.2 s |
| `test_reader_screen.py` | 54 | 82 s |
| `test_edit_mode.py` | 49 | 130 s |

UI tests take 1.5–2.7 s each, and about half of that is fixture setup. Building the same
`ReaderScreen` (theme, database, constructor, show) in a plain script takes **0.3 s**, so the
app is not the slow part: the test session is.

**Cause, measured.** A probe fixture counted `QApplication.allWidgets()` before each test in
`test_reader_screen.py`:

```
widgets_before=0      0.38 s
widgets_before=1263   0.69 s
widgets_before=4081   0.73 s
widgets_before=6937   1.21 s
widgets_before=438    0.06 s   (a garbage collection happened to run)
widgets_before=4854   1.31 s
widgets_before=10084  1.43 s
```

Widgets from earlier tests stay alive: `qtbot.addWidget` closes them but does not delete
them, and the `DeferredDelete` events are never processed. Each test's
`apply_theme` → `QApplication.setStyleSheet` then restyles every widget still alive, so the
cost of each test grows with the number of tests that ran before it in the same process.
That is why the whole suite is so much slower than its parts.

**Suggested fix (test-only, small).** Add an autouse fixture to `tests/conftest.py` that runs
after each test. It should close and `deleteLater()` the remaining top-level widgets, send the
`DeferredDelete` events (`QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)`)
and call `gc.collect()`. Measure the time before and after the change. The expected result is
that every UI test runs at its first-test speed of about 0.4 s or less, which would take the
full run from more than 50 minutes to a few minutes. A test that depends on a widget leaking
from an earlier test will start to fail, which is worth knowing about anyway.

**Optional:** `pytest-xdist` would run test files in parallel. That is a new dev dependency,
so it needs your approval first. Do the fixture above first; it may be enough on its own.

## 2. Every structural edit and every undo redraws the whole page (medium value)

In `ui/editor/note_editor.py`, `push_all` and `_step` (undo and redo) call `show()`, which
calls `NoteView.rebuild` → `set_note`. That deletes every row widget and builds the page
again. Around it, `rebuild` saves and restores the scroll position, selection, current row
and focus. In addition:

- `session.summary()` (a full tree diff, `core/history.py:697`) runs twice per command: once
  in `show()` and again in `_changed()`.
- `Repository.save_tree` already only writes what changed, so the database is not a problem.

For normal notes this costs little: the "139-section note opens and scrolls quickly" test
passes. It grows with note size, though, and it is also why focus has to be put back by hand
after every action (`_focus_spot` / `_restore_focus`).

**Suggested steps, cheapest first:**
1. Compute `summary()` once per command and pass it to both places. This is trivial and has
   no risk.
2. Time one Indent or Move, and one undo, on a large note (for example 500+ nodes) to see
   whether the redraw is noticeable before doing anything bigger.
3. Only if it is: update rows in place for the common commands (edit text, indent, move one
   node) and keep the full rebuild as the fallback. This is a real piece of work and touches
   focus behaviour that the tests check closely, so it should be planned as its own task.

## 3. Very large UI classes (optional, cleanup)

| File | Lines | Methods |
|---|---|---|
| `ui/reader/reader_screen.py` | 2776 | 207 (mostly one `ReaderScreen` class) |
| `ui/reader/note_view.py` | 1716 | 144 |
| `ui/reader/node_row.py` | 1160 | 117 |
| `ui/settings/screen.py` | 1144 | 65 |
| `ui/reader/pdf_pane.py` | 1093 | 83 |

`ReaderScreen` coordinates the header, sidebar, search, edit mode, PDF split, history,
highlights and export. Possible ways to split it without changing behaviour:
- search and matches → a `SearchController`
- edit mode (enter, Save, Cancel, drafts, toolbar state) → an `EditModeController`
- PDF split and pane modes (`_apply_pdf_mode`, `_apply_split_share`, …) → move them next to
  `pdf_pane.py`

This is easier to read and work on, but users see no difference. It is best done just before
the next feature that touches one of these areas, not as a project of its own.

## 4. Small items (optional)

- **144 `# noqa: N802`** comments, all on Qt overrides (`keyPressEvent`, `paintEvent`, …).
  Instead, add the Qt event names to ruff's `lint.pep8-naming.extend-ignore-names` (for
  example `"*Event"`, `"sizeHint"`, `"minimumSizeHint"`) in `pyproject.toml` and delete the
  comments. This is a mechanical change.
- **8 `# type: ignore`** comments. They are worth a quick look to see whether newer PySide6
  stubs still need them; not urgent.
- **Check for leaks in the running app.** The widget pile-up above is a test-harness effect,
  but it is worth a quick check that popups made on demand (the page preview, the row ⋮ menus,
  the format dropdown) are reused or deleted, and not left to pile up during a long session.
  Check: count `QApplication.allWidgets()` before and after a few minutes of hovering and
  opening menus.

## 5. Settings is slow to open the first time (small, visible to users)

This has a different cause from item 1. The test-run widget pile-up does not happen in the
real app. `MainWindow.settings_screen` builds Settings on purpose the first time it is opened,
so startup does not pay for it. Measured in a real `MainWindow` on an empty library:

| | Time |
|---|---|
| First open: build | 0.56 s |
| First open: show and paint | 0.05 s |
| Second open | 0.04 s |

Almost none of it is Python code. Most of the time goes to Qt applying the app stylesheet to
about 1,000 new widgets as they are placed inside the window:
`QStackedWidget.addWidget` takes 0.23 s, `QBoxLayout.addLayout` 0.10 s and
`QScrollArea.setWidget` 0.09 s. Our own code (`controls.py` rows, icon rendering, shortcut
list) adds up to about 0.1 s. The reason is that `SettingsScreen.__init__` builds **all 8
category pages** (`_page`, 0.30 s) even though only one is shown.

**Suggested fixes (pick one):**
- **Build each category page the first time it is shown** (recommended). Only the opening
  page is built, which should cut the first open to roughly a quarter or less. Anything that
  reaches into other pages has to cope with a page that is not built yet: tests,
  `category_buttons` and anything that runs `refresh()` on every page.
- **Build Settings in the background after startup**, one page per idle tick with
  `QTimer.singleShot(0, …)`, so it is ready before the first click. There is no wait for the
  student, but it adds a short amount of work at startup.
- Making the 990-line stylesheet cheaper would speed up every screen. It is a bigger job
  with an unclear gain, so leave it for now.

## Suggested order

1. **Done (7.1).** Test-session cleanup fixture (item 1): biggest gain, test-only, lowest risk.
   `test_reader_screen.py` 102.6 s → 29.4 s, `test_edit_mode.py` 146.3 s → 34.2 s, full run
   16 min 48 s → about 9 min 10 s. No test depended on a leaked widget; `pytest-xdist` was not
   needed.
2. **Done (7.1).** `summary()` computed once (item 2, step 1), in `push_all` and `_step`.
3. **Done already (6.15).** Settings is built one category per idle moment after startup
   (item 5, second option), so the first open takes 0.11 s; built when opened it would now take
   1.55 s. Building pages only when shown was not needed on top of that.
4. **Done (7.1).** `noqa` → ruff config (item 4): all 157 `noqa: N802` comments removed. The
   `# type: ignore` comments were checked: mypy strict reports none of them as unused, so all
   are kept.
5. **Done (7.1).** Edit redraw measured: about 0.31 s for one Indent, Move or undo on a
   601-node note and 0.77 s on a 1,501-node one. That is noticeable, so step 3 is
   task 7.18. Leak check (item 4): row and outline menus piled up, one per opening; fixed, and
   nothing else grew.
6. Split `ReaderScreen` alongside future work (item 3).
