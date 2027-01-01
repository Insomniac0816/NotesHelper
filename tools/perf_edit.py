"""Time the edit redraw, a large table, opening and closing Settings, a theme change, opening a
long note, and look for widget leaks (tasks 7.1, 7.18, 7.21, 8.12 and 9.17).

Usage::

    uv run python tools/perf_edit.py              # all eight
    uv run python tools/perf_edit.py --table      # the large table only
    uv run python tools/perf_edit.py --theme      # the theme change only
    uv run python tools/perf_edit.py --rounds 50  # a longer leak check

Everything runs in a real ``MainWindow`` on a library in a temporary folder, which is
deleted at the end. Record the numbers in ``docs/performance.md``.

- **Edit redraw**: a note of 100 blocks of 5 lines (601 nodes) and one of 250 blocks
  (1,501 nodes); one Indent, one Move and one undo, each with the page drawn again. The
  median of 5 runs.
- **Typing**: 50 characters typed with real key presses into a line of the 1,501-node
  note in edit mode (cleanup v2 item 3); the median time per character.
- **Table**: a table of 50 rows by 8 columns in a 301-node note: 20 characters typed in a
  cell, 20 Tabs, a new row, a new column and their undo, and scrolling past the table 60 px
  at a time. The median and the slowest of each.
- **Settings, first open**: once with Settings built when it is opened (as before task
  6.15), once after ``prepare_settings`` built it while the app was idle (as the app does).
- **Settings, close**: back to the 1,501-node note being read, with no setting changed and
  with the text size changed. The median of 5 runs.
- **Theme change**: a click on a style in Settings, over a 601-node note, with the interface motion
  off and on (Full). How long until the new look is there, the longest freeze after that, how
  many were over 80 ms, and when every hidden screen has the new look too. The median of 5 runs.
- **Open a long note**: from Home, a note of 1,400 blocks of 5 lines (8,401 nodes, about
  as many as a 134-page lecture PDF gives), until the page is shown. The median of 3 runs.
- **Leaks**: the widgets alive before and after rounds of what a long session does over
  and over: hovering every row, the row menu (Ctrl+Shift+F10), the note's ⋮ menu and the
  outline's menu in the sidebar, the page preview and the Format dropdown, in reading
  and in edit mode.
"""

from __future__ import annotations

import argparse
import shutil
import statistics
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from notes_helper.app import apply_theme
from notes_helper.core.history import Indent, Move
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import Motion
from notes_helper.core.table import Table
from notes_helper.core.theme_styles import StyleName
from notes_helper.db import Repository, connect
from notes_helper.ui import ink, motion, themed
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

RUNS = 5


def settle() -> None:
    """Run the posted events (layout, paint, deferred deletes) until none are left."""
    app = QApplication.instance()
    assert app is not None
    for _ in range(3):
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def timed(run: Callable[[], object]) -> float:
    start = time.perf_counter()
    run()
    settle()
    return time.perf_counter() - start


def big_note(repo: Repository, notebook_id: int, blocks: int) -> tuple[int, list[int]]:
    """A note of one chapter holding ``blocks`` blocks of five lines. Returns its id and
    the block ids."""
    note = repo.create_note(notebook_id, f"{blocks} blocks")
    top = repo.add_node(note.id, NodeType.CHAPTER, note.title, source_page=1)
    ids = []
    for n in range(blocks):
        block = repo.add_node(
            note.id, NodeType.BLOCK, f"Block {n}", parent_id=top.id, source_page=n + 1
        )
        ids.append(block.id)
        for k in range(5):
            text = f"Line {k} of block {n}: some words to read about memory and caches"
            repo.add_node(note.id, NodeType.LINE, text, parent_id=block.id, source_page=n + 1)
    return note.id, ids


def make_window(repo: Repository, folder: Path) -> MainWindow:
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    prefs = AppSettings(settings)
    window = MainWindow(
        ImportScreen(repo, folder / "library.db", folder, prefs=prefs),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
        prefs=prefs,
    )
    window.apply_app_settings()
    window.show()
    settle()
    return window


def reader_of(window: MainWindow) -> ReaderScreen:
    reader = window.reader
    assert reader is not None
    return reader


def edit_redraw(repo: Repository, folder: Path, notebook_id: int, blocks: int) -> None:
    note_id, ids = big_note(repo, notebook_id, blocks)
    window = make_window(repo, folder)
    window.open_notebook(notebook_id, note_id)
    settle()
    reader = reader_of(window)
    assert reader.enter_edit_mode()
    settle()
    editor = reader.editor
    assert editor is not None
    nodes = len(list(editor.tree.walk()))
    indent, move, undo = [], [], []
    for _ in range(RUNS):
        indent.append(timed(lambda: editor.push(Indent(ids[1]))))
        undo.append(timed(editor.undo))
        move.append(timed(lambda: editor.push(Move(ids[-1], editor.tree[ids[0]].parent_id, 0))))
        undo.append(timed(editor.undo))
    print(
        f"Edit redraw, {nodes} nodes: Indent {statistics.median(indent) * 1000:.0f} ms, "
        f"Move {statistics.median(move) * 1000:.0f} ms, "
        f"undo {statistics.median(undo) * 1000:.0f} ms"
    )
    reader.leave_edit_mode()
    window.close()
    window.deleteLater()
    settle()


def typing(repo: Repository, folder: Path, notebook_id: int, blocks: int) -> None:
    """Type 50 characters into a line, one real key press at a time, and time each."""
    note_id, ids = big_note(repo, notebook_id, blocks)
    window = make_window(repo, folder)
    window.open_notebook(notebook_id, note_id)
    settle()
    reader = reader_of(window)
    assert reader.enter_edit_mode()
    settle()
    view = reader.note_view
    row = view.row(ids[1])
    assert row is not None and reader.editor is not None
    nodes = len(list(reader.editor.tree.walk()))
    rect = row.editor_rect()
    view.edit_row(row, QPointF(rect.left() + 1, rect.center().y()))
    settle()
    field = view.editor
    assert field is not None
    keys = [timed(partial(QTest.keyClicks, field, c)) for c in "abcdefghij" * 5]
    print(
        f"Typing, {nodes} nodes: {statistics.median(keys) * 1000:.1f} ms per character "
        f"(slowest {max(keys) * 1000:.1f} ms)"
    )
    reader.leave_edit_mode()
    window.close()
    window.deleteLater()
    settle()


def table(repo: Repository, folder: Path, notebook_id: int, rows: int, columns: int) -> None:
    """A large table among other rows (task 8.12): typing in a cell, Tab, a new row, a new
    column, their undo, and scrolling past it."""
    note_id, ids = big_note(repo, notebook_id, 50)
    cells = tuple(
        tuple(f"r{r}c{c}" + " word" * ((r + c) % 6) for c in range(columns)) for r in range(rows)
    )
    node = repo.add_node(note_id, NodeType.TABLE, Table(cells).to_json(), parent_id=ids[25])
    window = make_window(repo, folder)
    window.open_notebook(notebook_id, note_id)
    settle()
    reader = reader_of(window)
    view = reader.note_view
    row = view.row(node.id)
    assert row is not None
    bar = view.verticalScrollBar()
    top = view.row_y(row) - view.viewport().height()
    scroll = []
    for y in range(top, top + row.height() + view.viewport().height(), 60):
        bar.setValue(y)
        scroll.append(timed(view.viewport().repaint))
    assert reader.enter_edit_mode()
    settle()
    editor = reader.editor
    assert editor is not None and view.edit_cell(node.id, rows // 2, columns // 2)
    settle()

    def box() -> QWidget:  # another one after each Tab
        assert view.editor is not None
        return view.editor

    def press(key: Qt.Key) -> float:
        return timed(lambda: QTest.keyClick(box(), key))

    keys = [timed(partial(QTest.keyClicks, box(), c)) for c in "abcdefghij" * 2]
    tabs = [press(Qt.Key.Key_Tab) for _ in range(20)]
    new_row, new_column, undo = [], [], []
    for _ in range(RUNS):
        new_row.append(timed(lambda: editor.insert_table_row(node.id, 5, (5, 0))))
        undo.append(timed(editor.undo))
        new_column.append(timed(lambda: editor.insert_table_column(node.id, 2, (5, 2))))
        undo.append(timed(editor.undo))
    parts = {
        "typing": keys,
        "Tab": tabs,
        "insert row": new_row,
        "insert column": new_column,
        "undo": undo,
        "scroll step": scroll,
    }
    print(
        f"Table, {rows} by {columns}: "
        + ", ".join(
            f"{name} {statistics.median(times) * 1000:.1f} ms (slowest {max(times) * 1000:.1f})"
            for name, times in parts.items()
        )
    )
    window.close()
    window.deleteLater()
    settle()


def prepare_settings(window: MainWindow) -> None:
    """Build Settings while idle, as the app does after it starts, and wait until done."""
    window.prepare_settings(0)
    deadline = time.perf_counter() + 30
    while time.perf_counter() < deadline:
        settle()
        page = window._settings_page
        timer = window._prepare_timer
        if page is not None and page.built and timer is not None and not timer.isActive():
            break


def settings_open(repo: Repository, folder: Path, *, prepared: bool) -> float:
    window = make_window(repo, folder)
    if prepared:
        prepare_settings(window)
    took = timed(window.open_settings)
    window.close()
    window.deleteLater()
    settle()
    return took


def settings_close(repo: Repository, folder: Path, notebook_id: int, blocks: int) -> None:
    """Open Settings from a note being read, then time going back to it: with no setting
    changed, and with the text size changed (and back, each other time)."""
    note_id, _ids = big_note(repo, notebook_id, blocks)
    window = make_window(repo, folder)
    prepare_settings(window)
    window.open_notebook(notebook_id, note_id)
    settle()
    nodes = sum(1 for _ in reader_of(window).note_view.rows())
    prefs = window.prefs
    size = prefs.get(store.TEXT_SIZE)
    plain, changed = [], []
    for run in range(RUNS):
        window.open_settings()
        settle()
        plain.append(timed(window.leave_settings))
        window.open_settings()
        settle()
        prefs.set(store.TEXT_SIZE, size + 2 if run % 2 == 0 else size)
        settle()
        changed.append(timed(window.leave_settings))
    print(
        f"Settings, close, {nodes} nodes: {statistics.median(plain) * 1000:.0f} ms with no "
        f"setting changed, {statistics.median(changed) * 1000:.0f} ms with the text size "
        "changed"
    )
    prefs.set(store.TEXT_SIZE, size)
    window.close()
    window.deleteLater()
    settle()


def theme_change(repo: Repository, folder: Path, notebook_id: int, blocks: int) -> None:
    """Click a style in Settings and time every turn of the event loop until all is styled."""
    note_id, _ids = big_note(repo, notebook_id, blocks)
    window = make_window(repo, folder)
    window.resize(1536, 860)
    window.open_notebook(notebook_id, note_id)
    settle()
    window.open_settings()
    page = window.settings_screen
    assert page is not None
    page.show_category("appearance")
    settle()
    themed.finish_restyle()
    styles = [StyleName.SAKURA, StyleName.CITRUS, StyleName.TERMINAL]
    for level in (Motion.OFF, Motion.FULL):
        motion.set_motion(level)
        shown, longest, over, done = [], [], [], []
        for run in range(RUNS):
            tile = page.appearance.style_picker.tiles[styles[run % len(styles)]]
            page.page_scroll.ensureWidgetVisible(tile)
            settle()
            start = time.perf_counter()
            QTest.mouseClick(tile, Qt.MouseButton.LeftButton)
            QApplication.processEvents()
            shown.append(time.perf_counter() - start)
            turns = [0.0]
            while themed.restyle_waiting() or ink.current(window) is not None:
                turn = time.perf_counter()
                QApplication.processEvents()
                turns.append(time.perf_counter() - turn)
            done.append(time.perf_counter() - start)
            longest.append(max(turns))
            over.append(sum(turn > 0.08 for turn in turns))
        print(
            f"Theme change, motion {level.value}: new look after "
            f"{statistics.median(shown) * 1000:.0f} ms, longest freeze after that "
            f"{statistics.median(longest) * 1000:.0f} ms, over 80 ms: "
            f"{statistics.median(over):.0f}, all done after {statistics.median(done):.2f} s"
        )
    window.close()
    window.deleteLater()
    settle()


def open_long_note(repo: Repository, folder: Path, notebook_id: int, blocks: int) -> None:
    """Open a long note from Home, as the student does, and time it until it is shown."""
    note_id, _ids = big_note(repo, notebook_id, blocks)
    window = make_window(repo, folder)
    took = []
    for _ in range(3):
        window.show_notebooks()
        settle()
        took.append(timed(lambda: window.open_notebook(notebook_id, note_id)))
    nodes = len(reader_of(window).note_view.rows())
    print(f"Open a long note, {nodes} nodes: {statistics.median(took):.2f} s")
    window.close()
    window.deleteLater()
    settle()


def close_popups_soon() -> None:
    """Close the menu or popup about to open (``exec`` blocks until it closes)."""

    def close() -> None:
        popup = QApplication.activePopupWidget()
        if popup is not None:
            popup.close()

    QTimer.singleShot(0, close)


def one_round(reader: ReaderScreen, note_id: int) -> None:
    view = reader.note_view
    rows = [row for row in view.rows() if row.isVisible()][:40]
    for row in rows:  # hover each row, then its page tag at the right
        QTest.mouseMove(row, QPoint(20, row.height() // 2))
        QTest.mouseMove(row, QPoint(row.width() - 30, 8))
        settle()
    for row in rows[:10]:
        view.focus_row(row)
        close_popups_soon()
        view.menus.open_row_menu()
        settle()
        popup = reader.pdf.open_page(row.node_id)
        settle()
        if popup is not None:
            popup.close()
        settle()
    outline_menu = reader.outline.open_menu(rows[0].node_id, QPoint(0, 0))
    settle()
    outline_menu.close()
    settle()
    entry = reader.sidebar.note_entries()[note_id]
    menu = entry.open_menu()
    settle()
    if isinstance(menu, QMenu):
        menu.close()
    settle()
    if reader.is_editing():  # the Format dropdown (its menu is made once and kept)
        close_popups_soon()
        QTest.mouseClick(reader.toolbar.format_button, Qt.MouseButton.LeftButton)
        settle()


def widget_count() -> Counter[str]:
    settle()
    return Counter(type(w).__name__ for w in QApplication.allWidgets())


def leaks(repo: Repository, folder: Path, notebook_id: int, rounds: int) -> None:
    note_id, _ids = big_note(repo, notebook_id, 30)
    window = make_window(repo, folder)
    window.open_notebook(notebook_id, note_id)
    settle()
    reader = reader_of(window)
    for editing in (False, True):
        if editing:
            assert reader.enter_edit_mode()
            settle()
        one_round(reader, note_id)  # everything made once (reused popups, caches)
        before = widget_count()
        start = time.perf_counter()
        for _ in range(rounds):
            one_round(reader, note_id)
        after = widget_count()
        grown = {k: after[k] - before[k] for k in after if after[k] != before[k]}
        mode = "edit mode" if editing else "reading"
        print(
            f"Leaks, {mode}: {sum(before.values())} widgets before, {sum(after.values())} "
            f"after {rounds} rounds ({time.perf_counter() - start:.0f} s); "
            f"changed: {grown or 'none'}"
        )
    window.close()
    window.deleteLater()
    settle()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--table", action="store_true", help="time the large table only")
    parser.add_argument("--theme", action="store_true", help="time the theme change only")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    apply_theme(app)
    folder = Path(tempfile.mkdtemp(prefix="perf-edit-"))
    try:
        repo = Repository(connect(folder / "library.db"))
        book = repo.create_notebook("Perf")
        if args.theme:
            theme_change(repo, folder, book.id, 100)
            return
        table(repo, folder, book.id, 50, 8)
        if args.table:
            return
        cold = settings_open(repo, folder, prepared=False)
        warm = settings_open(repo, folder, prepared=True)
        print(
            f"Settings, first open: {cold * 1000:.0f} ms built on open, "
            f"{warm * 1000:.0f} ms prepared while idle"
        )
        for blocks in (100, 250):
            edit_redraw(repo, folder, book.id, blocks)
        typing(repo, folder, book.id, 250)
        settings_close(repo, folder, book.id, 250)
        theme_change(repo, folder, book.id, 100)
        open_long_note(repo, folder, book.id, 1400)
        leaks(repo, folder, book.id, args.rounds)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
