"""Task 7.21: opening a note lays out each row's text once, and only the rows of the note
being opened. Before it, a note opened from Home was laid out twice (once at a width the
page did not have yet), and opening a note laid out the rows of the one it replaced."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QTextLayout
from pytestqt.qtbot import QtBot

from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen


@pytest.fixture
def laid_out(monkeypatch: pytest.MonkeyPatch) -> Iterator[Counter[int]]:
    """How many times each row's text was laid out, by node id (not counting a layout the
    row already had at that width)."""
    counts: Counter[int] = Counter()
    original = NodeRow._text_layout

    def counting(self: NodeRow, width: float) -> tuple[QTextLayout, float]:
        cache = self._layout_cache
        if cache is None or cache[0] != round(width):
            counts[self.node_id] += 1
        return original(self, width)

    monkeypatch.setattr(NodeRow, "_text_layout", counting)
    yield counts


def _note(repo: Repository, notebook_id: int, title: str, lines: int) -> tuple[int, set[int]]:
    """A note of a chapter, a block and ``lines`` lines, with a PDF. Returns its id and
    its node ids."""
    note = repo.create_note(notebook_id, title)
    repo.update_note(note.id, source_file=f"notes/{note.id}/source.pdf")
    top = repo.add_node(note.id, NodeType.CHAPTER, title, source_page=1)
    block = repo.add_node(note.id, NodeType.BLOCK, "Limits", parent_id=top.id, source_page=1)
    ids = {top.id, block.id}
    for n in range(lines):
        text = f"Line {n}: the limit of a sum is the sum of the limits, when both exist"
        ids.add(repo.add_node(note.id, NodeType.LINE, text, parent_id=block.id).id)
    return note.id, ids


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / "library.db"))


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path, repo: Repository) -> MainWindow:
    db_path = tmp_path / "library.db"
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(win)
    win.resize(1400, 860)
    win.show()
    qtbot.waitExposed(win)
    return win


def _reader(window: MainWindow) -> ReaderScreen:
    reader = window.reader
    assert reader is not None
    return reader


def test_a_note_opened_from_home_lays_out_each_row_once(
    window: MainWindow, repo: Repository, qtbot: QtBot, laid_out: Counter[int]
) -> None:
    book = repo.create_notebook("Calculus")
    note_id, ids = _note(repo, book.id, "Limits", 40)
    window.open_notebook(book.id, note_id)
    reader = _reader(window)
    qtbot.waitUntil(lambda: reader.note_view.isVisible() and bool(laid_out))
    qtbot.wait(50)  # any second layout would come with the page's real width
    rows = {row.node_id for row in reader.note_view.rows()}
    assert rows == ids
    assert {node_id: laid_out[node_id] for node_id in ids} == dict.fromkeys(ids, 1)


def test_opening_another_note_leaves_the_old_rows_alone(
    window: MainWindow, repo: Repository, qtbot: QtBot, laid_out: Counter[int]
) -> None:
    book = repo.create_notebook("Calculus")
    first, first_ids = _note(repo, book.id, "Limits", 20)
    second, second_ids = _note(repo, book.id, "Derivatives", 20)
    window.open_notebook(book.id, first)
    reader = _reader(window)
    qtbot.waitUntil(lambda: reader.note_view.isVisible() and bool(laid_out))
    qtbot.wait(50)
    before = {node_id: laid_out[node_id] for node_id in first_ids}

    assert reader.show_notebook(book.id, second)
    qtbot.wait(50)
    assert {node_id: laid_out[node_id] for node_id in first_ids} == before
    assert {node_id: laid_out[node_id] for node_id in second_ids} == dict.fromkeys(second_ids, 1)


def test_the_first_note_opened_is_painted(
    window: MainWindow, repo: Repository, qtbot: QtBot
) -> None:
    """After a start of the app the reader is shown for the first time, and Qt holds back its
    painting while it is: the note stayed blank until another one was opened."""
    book = repo.create_notebook("Calculus")
    note_id, _ = _note(repo, book.id, "Limits", 60)
    window.open_notebook(book.id, note_id)
    view = _reader(window).note_view
    qtbot.waitUntil(lambda: any(row.isVisible() for row in view.findChildren(NodeRow)))
    qtbot.wait(100)
    shown = view.viewport().grab().toImage()
    across, down = range(0, shown.width(), 6), range(0, shown.height(), 6)
    colours = Counter(shown.pixel(x, y) for x in across for y in down)
    ground = colours.most_common(1)[0][1]
    assert colours.total() - ground > 200  # words, not only the page
