"""Paste a picture into the selected block (task 6.13), with real keys and clicks.

Checks the "Done when" list: pasting with a block selected (or typed in) puts the picture
inside it, as its last child, in one undo step; with a plain row it goes right after, as
before; the focus ends on the new picture row. Also: a collapsed block opens, and Insert >
Image places the picture the same way.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import Node, NodeType
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.theme import DARK
from test_copy_paste_ui import _edit_note, _focused_row_id, _press, _select
from test_reader_screen import Setup, _lecture, _reader

LOCATION = "Location"
CAPACITY = "Capacity"
CACHE = "Cache is another form of internal memory"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    QApplication.clipboard().clear()
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _note(setup: Setup) -> dict[str, int]:
    book = setup.repo.create_notebook("General Notes")
    return _lecture(setup.repo, book.id)


def _screenshot() -> QImage:
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


def _new_picture(before: Tree, after: Tree) -> Node:
    (picture,) = [n for n in after.walk() if n.id not in before]
    assert picture.type is NodeType.IMAGE and picture.source_page is None
    return picture


def _type_in(setup: Setup, node_id: int) -> None:
    view = setup.reader.note_view
    assert view.edit(node_id)
    assert view.editor is not None and view.editor.hasFocus()


def test_pasting_while_typing_in_a_block_puts_the_picture_inside_it(setup: Setup) -> None:
    ids = _note(setup)
    editor = _edit_note(setup, ids)
    _type_in(setup, ids[LOCATION])
    QApplication.clipboard().setImage(_screenshot())
    before = editor.tree

    _press(Qt.Key.Key_V)
    tree = editor.tree
    picture = _new_picture(before, tree)
    assert picture.parent_id == ids[LOCATION]
    assert tree.children(ids[LOCATION])[-1].id == picture.id  # the last child
    assert setup.reader.tools.selected_ids() == (picture.id,)
    assert _focused_row_id(setup) == picture.id

    _press(Qt.Key.Key_Z)  # one undo step
    assert editor.tree == before
    assert _focused_row_id(setup) is not None


def test_pasting_on_a_collapsed_selected_block_opens_it(setup: Setup) -> None:
    ids = _note(setup)
    editor = _edit_note(setup, ids)
    view = setup.reader.note_view
    _select(setup, ids[CAPACITY])
    view.collapse(ids[CAPACITY])
    assert ids[CAPACITY] in view.collapsed
    QApplication.clipboard().setImage(_screenshot())
    before = editor.tree

    _press(Qt.Key.Key_V)  # a row-level paste: the row is selected, not typed in
    tree = editor.tree
    picture = _new_picture(before, tree)
    assert picture.parent_id == ids[CAPACITY]
    assert tree.children(ids[CAPACITY])[-1].id == picture.id
    assert ids[CAPACITY] not in view.collapsed and not view.is_hidden(picture.id)
    assert _focused_row_id(setup) == picture.id

    _press(Qt.Key.Key_Z)
    assert editor.tree == before


def test_pasting_on_a_plain_line_still_puts_the_picture_after_it(setup: Setup) -> None:
    ids = _note(setup)
    editor = _edit_note(setup, ids)
    _type_in(setup, ids[CACHE])
    QApplication.clipboard().setImage(_screenshot())
    before = editor.tree

    _press(Qt.Key.Key_V)
    picture = _new_picture(before, editor.tree)
    cache = editor.tree[ids[CACHE]]
    assert picture.parent_id == cache.parent_id
    assert picture.position == cache.position + 1
    assert _focused_row_id(setup) == picture.id

    _press(Qt.Key.Key_Z)
    assert editor.tree == before


def test_insert_image_places_the_picture_like_a_paste(
    setup: Setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    ids = _note(setup)
    editor = _edit_note(setup, ids)
    file = tmp_path / "diagram.png"
    assert _screenshot().save(str(file))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(file), ""))
    _select(setup, ids[LOCATION])
    before = editor.tree

    bar = setup.reader.toolbar
    QTest.mouseClick(bar.insert_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(bar.insert_popover.isVisible)
    (image,) = [b for b in bar.insert_popover.buttons() if b.text() == "+ Image"]
    QTest.mouseClick(image, Qt.MouseButton.LeftButton)

    tree = editor.tree
    picture = _new_picture(before, tree)
    assert picture.parent_id == ids[LOCATION]
    assert tree.children(ids[LOCATION])[-1].id == picture.id
    qtbot.waitUntil(lambda: _focused_row_id(setup) == picture.id)

    _press(Qt.Key.Key_Z)
    assert editor.tree == before
