"""Lines drawn as pills: the automatic rule, the student's override (stored in ``style``,
kept in versions), the row menu and toolbar toggles, and Markdown export staying plain."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import toolbar
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.pill import PILL_MAX_CHARS, auto_pill, shows_as_pill
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.row_look import RowKind
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

TITLE = "Chapter 4 Memory"
CHIP = "CS1234:"
LINE = "Refers to whether memory is internal or external"


def _node(id_: int, type_: NodeType, content: str = "x", style: Style | None = None) -> Node:
    return Node(
        id=id_,
        note_id=1,
        parent_id=None,
        position=0,
        type=type_,
        content=content,
        style=style or Style(),
        source_page=None,
        image_path=None,
    )


# Style


def test_style_keeps_the_pill_override_in_json() -> None:
    assert Style().to_json() == "{}"
    for pill in (True, False):
        style = Style(colour="red", pill=pill)
        assert Style.from_json(style.to_json()) == style
    assert Style.from_json('{"size": "large"}').pill is None
    with pytest.raises(ValueError):
        Style.from_json('{"pill": "yes"}')


# The automatic rule


def test_a_short_line_under_the_chapter_before_any_heading_is_a_pill() -> None:
    chapter = _node(1, NodeType.CHAPTER)
    line = _node(2, NodeType.LINE, "CS1234")
    assert auto_pill(line, chapter, [])
    assert auto_pill(line, chapter, [_node(3, NodeType.LINE)])  # after another kicker line


def test_no_pill_after_a_heading_or_block_when_long_or_elsewhere() -> None:
    chapter, heading = _node(1, NodeType.CHAPTER), _node(3, NodeType.HEADING)
    line = _node(2, NodeType.LINE, "CS1234")
    for before in (NodeType.HEADING, NodeType.BLOCK, NodeType.IMAGE):
        assert not auto_pill(line, chapter, [_node(4, before)])
    assert auto_pill(_node(2, NodeType.LINE, "a" * PILL_MAX_CHARS), chapter, [])
    assert not auto_pill(_node(2, NodeType.LINE, "a" * (PILL_MAX_CHARS + 1)), chapter, [])
    assert not auto_pill(line, heading, [])
    assert not auto_pill(line, None, [])
    assert not auto_pill(_node(2, NodeType.BLOCK, "CS1234"), chapter, [])


def test_the_override_wins_over_the_rule_for_lines_only() -> None:
    chapter, heading = _node(1, NodeType.CHAPTER), _node(3, NodeType.HEADING)
    forced = _node(2, NodeType.LINE, "long " * 40, Style(pill=True))
    assert shows_as_pill(forced, heading, [])
    plain = _node(2, NodeType.LINE, "CS1234", Style(pill=False))
    assert not shows_as_pill(plain, chapter, [])
    assert not shows_as_pill(_node(2, NodeType.BLOCK, style=Style(pill=True)), chapter, [])


# Commands


def test_set_pill_changes_lines_only_and_skips_no_ops(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    ids = _lecture(repo, repo.create_notebook("N").id)
    tree = Tree.from_forest(repo.load_tree(ids["note"]))
    chosen = [ids[CHIP], ids["Location"], ids[LINE]]
    commands = toolbar.set_pill(tree, chosen, True)
    assert len(commands) == 2  # the block is left alone
    for command in commands:
        tree = command.apply(tree)
    assert tree[ids[CHIP]].style.pill is True and tree[ids[LINE]].style.pill is True
    assert tree[ids["Location"]].style.pill is None
    assert toolbar.set_pill(tree, chosen, True) == []


# Storage and versions


def test_the_override_is_stored_and_kept_in_versions(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    ids = _lecture(repo, repo.create_notebook("N").id)
    repo.update_node(ids[LINE], style=Style(pill=True))
    repo.update_node(ids[CHIP], style=Style(pill=False))
    stored = Tree.from_forest(repo.load_tree(ids["note"]))
    assert stored[ids[LINE]].style.pill is True and stored[ids[CHIP]].style.pill is False
    version = repo.add_version(ids["note"])
    kept = repo.version_tree(version.id)
    assert kept[ids[LINE]].style.pill is True and kept[ids[CHIP]].style.pill is False


# Export


def test_markdown_export_ignores_the_pill_look(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    ids = _lecture(repo, repo.create_notebook("N").id)
    before = to_markdown(repo.load_tree(ids["note"]))
    repo.update_node(ids[LINE], style=Style(pill=True))
    repo.update_node(ids[CHIP], style=Style(pill=False))
    assert to_markdown(repo.load_tree(ids["note"])) == before


# Reader and edit mode


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _start(setup: Setup) -> dict[str, int]:
    ids = _lecture(setup.repo, setup.repo.create_notebook("General Notes").id)
    _open(setup, ids)
    return ids


def _kind(setup: Setup, node_id: int) -> RowKind:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    return row.kind


def test_a_line_moved_after_the_heading_is_plain_text(setup: Setup) -> None:
    ids = _start(setup)
    assert _kind(setup, ids[CHIP]) is RowKind.CHIP
    tree = Tree.from_forest(setup.repo.load_tree(ids["note"]))
    heading = tree[ids["1. Key Characteristics of Computer Memory"]]
    setup.repo.update_node(ids[CHIP], position=heading.position + 1)
    _open(setup, ids)
    assert _kind(setup, ids[CHIP]) is RowKind.LINE


def _focused_row_id(setup: Setup) -> int | None:
    """The node whose row holds the keyboard focus (or whose text is being typed in)."""
    view = setup.reader.note_view
    widget = QApplication.focusWidget()
    if widget is not None and widget is view.editor and view.editing_row is not None:
        return view.editing_row.node_id
    while widget is not None and widget is not view:
        if widget in view.rows():
            return widget.node_id
        widget = widget.parentWidget()
    return None


def _click(setup: Setup, node_id: int) -> None:
    """Click the row's text, as the student does: it is selected and typed in."""
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    centre = row.outline_rect().center()
    point = QPoint(round(centre.x()), round(centre.y()))
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)


def _choose_in_popup(name: str, seen: list[str]) -> None:
    """Once the menu is open, press Down until the action ``name`` is active, then Enter.
    The texts of the menu's actions go into ``seen``."""

    def pick(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):  # not open yet
            if tries:
                QTimer.singleShot(20, lambda: pick(tries - 1))
            return
        actions = [a for a in popup.actions() if not a.isSeparator()]
        seen.extend(a.text() for a in actions)
        for _ in range(len(actions) + 1):
            active = popup.activeAction()
            if active is not None and active.objectName() == name:
                QTest.keyClick(popup, Qt.Key.Key_Return)
                return
            QTest.keyClick(popup, Qt.Key.Key_Down)
        popup.close()
        raise AssertionError(f"no {name} in the menu: {seen}")

    QTimer.singleShot(0, pick)


def _menu_key(setup: Setup, node_id: int, choose: str) -> list[str]:
    """Press the Menu key on the focused row and choose ``choose``; returns the entries."""
    row = setup.reader.note_view.row(node_id)
    assert row is not None and row.hasFocus()
    seen: list[str] = []
    _choose_in_popup(choose, seen)
    point = row.rect().center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, point, row.mapToGlobal(point))
    QApplication.sendEvent(row, event)
    return seen


def test_the_row_menu_toggles_a_pill_and_keeps_the_focus(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    _click(setup, ids[LINE])
    typing = QApplication.focusWidget()
    assert typing is not None
    QTest.keyClick(typing, Qt.Key.Key_Escape)  # stop typing
    assert _focused_row_id(setup) == ids[LINE]

    seen = _menu_key(setup, ids[LINE], "togglePill")
    assert "Show as pill" in seen and "Pill: automatic" not in seen
    assert _kind(setup, ids[LINE]) is RowKind.CHIP
    assert _focused_row_id(setup) == ids[LINE]

    seen = _menu_key(setup, ids[LINE], "autoPill")
    assert "Show as plain text" in seen
    assert _kind(setup, ids[LINE]) is RowKind.LINE
    assert _focused_row_id(setup) == ids[LINE]

    row = setup.reader.note_view.row(ids[LINE])
    assert row is not None
    QTest.keyClick(row, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # one undo step
    assert _kind(setup, ids[LINE]) is RowKind.CHIP
    assert _focused_row_id(setup) == ids[LINE]
    assert reader.save_edits()
    stored = Tree.from_forest(setup.repo.load_tree(ids["note"]))
    assert stored[ids[LINE]].style.pill is True


def test_the_reading_menu_has_no_pill_entry(setup: Setup) -> None:
    ids = _start(setup)
    row = setup.reader.note_view.row(ids[LINE])
    assert row is not None
    assert "togglePill" not in {
        a.objectName() for a in setup.reader.note_view.menus.row_menu(row).actions()
    }


def test_the_toolbar_toggle_turns_a_pill_into_plain_text(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    _click(setup, ids[CHIP])
    assert reader.tools.selected_ids() == (ids[CHIP],)
    for kind in (RowKind.LINE, RowKind.CHIP):
        seen: list[str] = []
        _choose_in_popup("togglePill", seen)
        QTest.mouseClick(reader.toolbar.type_button, Qt.MouseButton.LeftButton)

        # The dropdown opens once the click is handled, then the choice is made in it.
        def toggled(wanted: RowKind = kind) -> bool:
            return _kind(setup, ids[CHIP]) is wanted

        qtbot.waitUntil(toggled)
        assert "Toggle pill" in seen
        assert _kind(setup, ids[CHIP]) is kind
        assert _focused_row_id(setup) == ids[CHIP]  # back on the note, not the toolbar
    editor = reader.editor
    assert editor is not None and editor.tree[ids[CHIP]].style.pill is True


def test_a_block_has_no_pill_entry(setup: Setup) -> None:
    ids = _start(setup)
    assert setup.reader.enter_edit_mode()
    row = setup.reader.note_view.row(ids["Location"])
    assert row is not None
    names = {a.objectName() for a in setup.reader.note_view.menus.row_menu(row).actions()}
    assert "togglePill" not in names
