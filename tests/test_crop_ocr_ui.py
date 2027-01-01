"""The crop tool's "Text from picture" (task 8.4), with real mouse and key input: the box is
read on a worker, goes into the note as one undo step, and can be stopped."""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.crop import TEXT_LABEL
from notes_helper.core.model import NodeType
from notes_helper.db.files import note_dir
from notes_helper.importer.scan import crop_text
from notes_helper.ui.reader import pdf_pane
from notes_helper.ui.reader.pdf_crop import NOTHING_READ_TEXT, READING_TEXT
from notes_helper.ui.reader.pdf_pages import Load
from notes_helper.ui.reader.pdf_place import PdfMode
from test_crop_ui import (
    CTRL,
    LEFT,
    SHIFT,
    _drag,
    _editor,
    _focused_row_id,
    _key,
    _menu,
    _pane,
    _saved_ids,
)
from test_reader_screen import WAIT_MS, Setup, _lecture, _open
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

SCAN = Path(__file__).parent / "data" / "scan-en-zh.pdf"
WIDTH, HEIGHT = 720.0, 540.0
TEXT_BOX = (45.0, 110.0, 520.0, 250.0)  # a title and three points under it
EMPTY_BOX = (480.0, 300.0, 700.0, 440.0)
READ = [
    "How a river begins",
    "• Rain and melted snow collect in small streams",
    "• The highest point of a river is its source",
    "• Streams that join a river are its tributaries",
]

Scan = tuple[Setup, dict[str, int]]


@pytest.fixture
def scan(setup: Setup, qtbot: QtBot) -> Iterator[Scan]:
    """The lecture with a scanned PDF kept for it, open in Split, reading."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    folder = note_dir(setup.folder, ids["note"])
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SCAN, folder / "source.pdf")
    setup.repo.update_note(ids["note"], source_file=f"notes/{ids['note']}/source.pdf")
    _open(setup, ids)
    reader = setup.reader
    qtbot.waitUntil(lambda: reader.pdf.pdf_pages.load is Load.READY, timeout=WAIT_MS)
    assert reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    qtbot.waitUntil(lambda: reader.pdf_pane.canvas.slot(1) is not None, timeout=WAIT_MS)
    yield setup, ids
    reader.pdf_pane.shutdown()


class Gate:
    """``crop_text`` that waits until it is let go or stopped, and records its thread."""

    def __init__(self) -> None:
        self.waiting = threading.Event()
        self.release = threading.Event()
        self.stopped = False
        self.thread_id: int | None = None

    def __call__(
        self, path: Path, page: int, box: tuple[float, ...], *, check: Callable[[], None]
    ) -> list[str]:
        self.thread_id = threading.get_ident()
        self.waiting.set()
        deadline = time.monotonic() + WAIT_MS / 1000
        while not self.release.is_set() and time.monotonic() < deadline:
            try:
                check()
            except Exception:
                self.stopped = True
                raise
            time.sleep(0.01)
        return ["Read line"]


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> Gate:
    gate = Gate()
    monkeypatch.setattr(pdf_pane, "crop_text", gate)
    return gate


def _pick_text_from_picture(
    qtbot: QtBot, setup: Setup, box: tuple[float, float, float, float]
) -> None:
    """Crop mode on, ``box`` drawn with the mouse, and the menu's second action by key."""
    pane = _pane(setup)
    if not pane.crop_mode:
        QTest.mouseClick(pane.crop_button, LEFT)
    slot = pane.canvas.slot(1)
    assert slot is not None
    x, y = slot.width() / WIDTH, slot.height() / HEIGHT
    _drag(
        pane,
        QPoint(round(slot.left() + box[0] * x), round(slot.top() + box[1] * y)),
        QPoint(round(slot.left() + box[2] * x), round(slot.top() + box[3] * y)),
    )
    menu = _menu(qtbot, pane)
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Return)


def _contents(setup: Setup) -> list[str]:
    return [node.content for node in _editor(setup).tree.walk()]


def test_text_from_picture_goes_into_the_note_as_one_undo_step(qtbot: QtBot, scan: Scan) -> None:
    setup, ids = scan
    reader, pane = setup.reader, _pane(setup)
    before = _saved_ids(setup, ids["note"])
    _pick_text_from_picture(qtbot, setup, TEXT_BOX)
    assert pane.crop_note.isVisible() and pane.crop_note.text() == READING_TEXT
    # Edit mode started for it, once the real models have read it (slow on a build machine).
    qtbot.waitUntil(reader.is_editing, timeout=6 * WAIT_MS)
    editor = _editor(setup)
    new = [node for node in editor.tree.walk() if node.id not in before]
    assert [node.content for node in new] == READ
    assert {(node.type, node.source_page) for node in new} == {(NodeType.LINE, 1)}
    assert editor.session.history.undo_label == TEXT_LABEL
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new[0].id)
    assert not pane.crop_mode and not pane.crop_note.isVisible()
    _key(Qt.Key.Key_Z, CTRL)
    assert not set(READ) & set(_contents(setup))
    assert _focused_row_id(setup) is not None  # the focus stays on the note


def test_a_box_with_no_text_says_so_and_stays(qtbot: QtBot, scan: Scan) -> None:
    setup, _ids = scan
    pane = _pane(setup)
    _pick_text_from_picture(qtbot, setup, EMPTY_BOX)
    qtbot.waitUntil(lambda: pane.crop_note.text() == NOTHING_READ_TEXT, timeout=WAIT_MS)
    assert pane.crop_mode and pane.crop_overlay.box is not None and pane.crop_note.isVisible()
    assert not setup.reader.is_editing()
    assert QApplication.focusWidget() is pane.area
    _key(Qt.Key.Key_R, CTRL | SHIFT)  # leaving crop mode takes the message away
    assert not pane.crop_mode and not pane.crop_note.isVisible()


def test_the_window_works_while_the_box_is_read_and_esc_stops_it(
    qtbot: QtBot, scan: Scan, gate: Gate
) -> None:
    setup, _ids = scan
    pane = _pane(setup)
    _pick_text_from_picture(qtbot, setup, TEXT_BOX)
    qtbot.waitUntil(gate.waiting.is_set, timeout=WAIT_MS)
    assert gate.thread_id != threading.get_ident()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is pane.area)
    _key(Qt.Key.Key_Escape)
    if pane.crop_mode:  # the first Esc can drop the box, the second leaves
        _key(Qt.Key.Key_Escape)
    assert not pane.crop_mode and not pane.crop_note.isVisible()
    qtbot.waitUntil(lambda: gate.stopped, timeout=WAIT_MS)
    qtbot.wait(50)
    assert not setup.reader.is_editing()


def test_a_new_box_replaces_the_one_being_read(qtbot: QtBot, scan: Scan, gate: Gate) -> None:
    setup, _ids = scan
    _pick_text_from_picture(qtbot, setup, TEXT_BOX)
    qtbot.waitUntil(gate.waiting.is_set, timeout=WAIT_MS)
    gate.waiting.clear()
    _pick_text_from_picture(qtbot, setup, EMPTY_BOX)
    qtbot.waitUntil(gate.waiting.is_set, timeout=WAIT_MS)
    assert gate.stopped
    gate.release.set()
    qtbot.waitUntil(setup.reader.is_editing, timeout=WAIT_MS)
    assert _contents(setup).count("Read line") == 1  # once: only the second box


def test_leaving_the_note_stops_the_reading(qtbot: QtBot, scan: Scan, gate: Gate) -> None:
    setup, _ids = scan
    _pick_text_from_picture(qtbot, setup, TEXT_BOX)
    qtbot.waitUntil(gate.waiting.is_set, timeout=WAIT_MS)
    setup.reader.hide()
    assert gate.stopped  # the PDF can be deleted once the reader has gone


def test_what_the_box_reads_is_what_the_scan_says() -> None:
    assert crop_text(SCAN, 1, TEXT_BOX)[0] == READ[0]
