"""The edit bar on one row (task 8.30), in the main window with its side rail.

Checks: one row at every width, in Notes only and Split, sidebar open and closed; no tool
overlaps or is cut off; Undo, Redo, Block type and Format never change place, and the others
only when a tool before them leaves; "⋯" shows whenever a tool is hidden, and lists it; Insert
and Delete show in Split at 1536 px; at 960 px every tool can be reached by mouse and by
keyboard, through "⋯", with the focus back on the note; Size, Text colour and Move under have
their other ways in; the count of selected rows.
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format
from notes_helper.core.model import NodeType, Style
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.move_picker import MovePickerPopup
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.editor.tool_row import SPACE
from notes_helper.ui.editor.toolbar import EditToolbar
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import CONFIRM_DELETE, AppSettings
from notes_helper.ui.theme import DARK
from pdf_builder import PageSpec, build_pdf
from test_reader_screen import _lecture

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
WIDTHS = (960, 1280, 1366, 1536, 1920)
CACHE = "Cache is another form of internal memory"
REFERS = "Refers to whether memory is internal or external"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot = qtbot
        library = folder / "library"
        self.repo = Repository(connect(folder / "library.db"))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue(CONFIRM_DELETE.key, False)
        prefs = AppSettings(settings)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        note = self.ids["note"]
        (library / "notes" / str(note)).mkdir(parents=True)
        build_pdf(
            library / "notes" / str(note) / "source.pdf",
            [PageSpec(width=300, height=400).text(f"Slide {n}", 40, 60) for n in range(1, 7)],
        )
        self.repo.update_note(note, source_file=f"notes/{note}/source.pdf")
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", library, prefs=prefs),
            notebooks_screen=NotebooksScreen(self.repo, library, settings=settings),
            prefs=prefs,
        )
        qtbot.addWidget(self.window)
        self.window.resize(1500, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.window.open_notebook(book.id, note)
        reader = self.window.reader
        assert reader is not None
        self.reader: ReaderScreen = reader
        self.bar: EditToolbar = reader.toolbar
        assert reader.enter_edit_mode()

    @property
    def editor(self) -> NoteEditor:
        editor = self.reader.editor
        assert editor is not None
        return editor

    def type_in(self, text: str) -> int:
        assert self.reader.note_view.edit(self.ids[text])
        return self.ids[text]

    def layout(self, width: int, mode: PdfMode, *, sidebar: bool = True) -> None:
        """The window ``width`` px wide, whatever the screen's size, the PDF at half."""
        self.window.setMinimumWidth(width)
        self.window.resize(width, 800)
        self.reader.sidebar.setVisible(sidebar)
        self.reader.pdf.set_pdf_mode(mode)
        self.reader.pdf.set_split_share(0.5)
        QApplication.processEvents()
        QApplication.processEvents()
        if self.window.width() != width:
            pytest.skip(f"the screen allows a window of {self.window.width()} px, not {width}")

    def shown(self) -> list[QToolButton]:
        return [tool for tool in self.bar.row.tools() if tool.isVisible()]

    def narrow(self) -> None:
        """Split at 960 px with the sidebar opened by hand (the app closes it there, task
        9.3): only Undo and Redo fit."""
        self.layout(960, PdfMode.SPLIT)
        assert not self.reader.sidebar.is_open
        QTest.mouseClick(self.reader.sidebar.toggle_button, LEFT)
        QApplication.processEvents()
        assert self.shown() == [self.bar.undo_button, self.bar.redo_button]

    def assert_focus_on_note(self) -> None:
        self.qtbot.waitUntil(lambda: QApplication.activePopupWidget() is None)
        view, focused = self.reader.note_view, self.window.focusWidget()
        assert focused is not None and (focused is view or view.isAncestorOf(focused))


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    made = App(qtbot, tmp_path)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()
    qapp.setStyleSheet("")


def _x(app: App, tool: QWidget) -> int:
    return tool.mapTo(app.bar, QPoint(0, 0)).x()


@pytest.mark.parametrize("sidebar", [True, False])
@pytest.mark.parametrize("mode", [PdfMode.NOTES, PdfMode.SPLIT])
def test_one_row_and_no_tool_jumps_overlaps_or_is_cut_off(
    app: App, mode: PdfMode, sidebar: bool
) -> None:
    app.bar.tip_banner.hide()  # the one-time tip has a banner of its own under the row
    bar = app.bar
    first = {bar.size_button, bar.colour_button, bar.move_under_button}
    steady = {bar.undo_button, bar.redo_button, bar.type_button, bar.format_button}
    places: dict[tuple[QToolButton, int], int] = {}
    heights = set()
    for width in WIDTHS:
        app.layout(width, mode, sidebar=sidebar)
        shown = app.shown()
        gone = set(bar.row.tools()) - set(shown)
        # These three leave first, together; then Highlight; then the others, from the right.
        assert not gone or first <= gone
        assert gone in (set(), first) or bar.highlight_button in gone
        order = [t for t in bar.row.tools() if t not in first | {bar.highlight_button}]
        if gone - first:
            assert shown == order[: len(shown)]
        assert app.bar.undo_button in shown and app.bar.redo_button in shown
        drawn = [*shown, *([app.bar.more_button] if app.bar.more_button.isVisible() else [])]
        middles = {t.geometry().center().y() for t in drawn}
        assert max(middles) - min(middles) <= 1  # one row
        for left, right in itertools.pairwise(drawn):
            assert left.geometry().right() + SPACE < right.geometry().left() + 1
        assert app.bar.width() <= app.reader.note_panel.width()
        assert drawn[-1].geometry().right() < app.bar.row.width()  # not cut off
        for tool in drawn:
            assert tool.width() >= min(tool.minimumWidth(), tool.sizeHint().width())
        for tool in shown:
            key = (tool, 0 if tool in steady else min(len(gone), 4))
            assert places.setdefault(key, _x(app, tool)) == _x(app, tool)
        heights.add(app.bar.height())
        assert bar.more_button.isVisible() == bool(gone)  # no tool goes without a sign
    assert len(heights) == 1


def test_split_at_1536_px_keeps_insert_and_delete_and_lists_the_rest(app: App) -> None:
    app.layout(1536, PdfMode.SPLIT)
    bar = app.bar
    if sys.platform == "darwin" and len(app.shown()) < 8:
        pytest.skip("macOS's system font is wider: more tools may go into the list")
    assert app.shown() == [
        bar.undo_button,
        bar.redo_button,
        bar.type_button,
        bar.format_button,
        bar.indent_button,
        bar.outdent_button,
        bar.insert_button,
        bar.delete_button,
    ]
    app.type_in(CACHE)
    QTest.mouseClick(bar.more_button, LEFT)
    app.qtbot.waitUntil(bar.more_menu.isVisible)
    listed = [a.text().split("\t")[0] for a in bar.more_menu.actions() if a.text()]
    assert listed == ["Size", "Text colour", "Highlight", "Move under…"]
    QTest.keyClick(bar.more_menu, Qt.Key.Key_Escape)
    app.assert_focus_on_note()
    app.layout(1536, PdfMode.NOTES)
    assert app.shown() == bar.row.tools() and len(app.shown()) == 12
    assert app.shown()[-1] is bar.delete_button and not bar.more_button.isVisible()


def test_the_block_type_never_moves_the_tools_after_it(app: App) -> None:
    app.layout(1536, PdfMode.NOTES)
    seen = set()
    for text in ("Chapter 4 Memory", "Capacity", CACHE):
        app.type_in(text)
        QApplication.processEvents()
        button = app.bar.type_button
        width = button.fontMetrics().horizontalAdvance(button.text())
        assert width <= button.width() - 24  # inside its padding
        seen.add((button.text(), _x(app, app.bar.format_button)))
    assert len({text for text, _ in seen}) == 3 and len({x for _, x in seen}) == 1


# Every tool at 960 px: (path through the lists, what it did)

PATHS = [
    ("Undo",),
    ("Redo",),
    ("Block type", "Heading"),
    ("Format", "Bold"),
    ("Format", "Size", "Huge"),
    ("Format", "Text colour", "Red"),
    ("Highlight", "Green"),
    ("Indent",),
    ("Outdent",),
    ("Insert", "Block"),
    ("Delete", "Remove Line"),
    ("Size", "Large"),
    ("Text colour", "Blue"),
    ("Move under…",),
]


def _prepare(app: App, path: tuple[str, ...]) -> int:
    """Something for ``path`` to act on, with the cursor in it. Its id."""
    node_id = app.type_in(REGISTERS if path == ("Outdent",) else CACHE)
    if path in (("Undo",), ("Redo",)):
        app.bar.size_chosen.emit("huge")
        if path == ("Redo",):
            app.reader.editing.undo()
    return node_id


def _assert_done(app: App, path: tuple[str, ...], node_id: int, before: int) -> None:
    tree = app.editor.tree
    if path == ("Move under…",):
        app.qtbot.waitUntil(lambda: bool(app.window.findChildren(PopupOverlay)))
        overlay = app.window.findChildren(PopupOverlay)[0]
        focused = app.window.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, Qt.Key.Key_Escape)
        app.qtbot.waitUntil(lambda: overlay not in app.window.findChildren(PopupOverlay))
    elif path == ("Delete", "Remove Line"):
        assert node_id not in tree
    elif path == ("Insert", "Block"):
        assert len(tree) == before + 1
    elif path == ("Indent",):
        assert tree[node_id].parent_id == app.ids[LINE]
    elif path == ("Outdent",):
        assert tree[node_id].parent_id == app.ids["Location"]
    elif path == ("Block type", "Heading"):
        assert tree[node_id].type is NodeType.HEADING
    elif path[-1] in ("Bold", "Green"):
        wanted = Format.BOLD if path[-1] == "Bold" else Format.HIGHLIGHT_GREEN
        assert [m.format for m in tree[node_id].marks] == [wanted]
    else:
        assert (
            tree[node_id].style
            == {
                "Undo": Style(),
                "Redo": Style(size="huge"),
                "Huge": Style(size="huge"),
                "Large": Style(size="large"),
                "Red": Style(colour="red"),
                "Blue": Style(colour="blue"),
            }[path[-1]]
        )


def _action(menu: QMenu, text: str) -> int:
    texts = [a.text().split("\t")[0] for a in menu.actions()]
    assert text in texts, texts
    return texts.index(text)


@pytest.mark.parametrize("path", PATHS, ids="-".join)
def test_every_tool_by_mouse_at_960_px(app: App, path: tuple[str, ...]) -> None:
    app.narrow()
    node_id, before = _prepare(app, path), len(app.editor.tree)
    if len(path) == 1 and path[0] in ("Undo", "Redo"):  # still in the bar
        QTest.mouseClick(getattr(app.bar, f"{path[0].lower()}_button"), LEFT)
    else:
        if path[0] in ("Format", "Highlight"):
            app.reader.note_view.editor.selectAll()  # type: ignore[union-attr]
        QTest.mouseClick(app.bar.more_button, LEFT)
        menu = app.bar.more_menu
        for step in path:
            app.qtbot.waitUntil(menu.isVisible)
            action = menu.actions()[_action(menu, step)]
            QTest.mouseClick(menu, LEFT, NONE, menu.actionGeometry(action).center())
            below = action.menu()
            if isinstance(below, QMenu):
                menu = below
    _assert_done(app, path, node_id, before)
    app.assert_focus_on_note()


@pytest.mark.parametrize("path", PATHS, ids="-".join)
def test_every_tool_by_keyboard_at_960_px(app: App, path: tuple[str, ...]) -> None:
    app.narrow()
    node_id, before = _prepare(app, path), len(app.editor.tree)
    if path[0] in ("Format", "Highlight"):
        app.reader.note_view.editor.selectAll()  # type: ignore[union-attr]
    box = app.window.focusWidget()
    assert box is not None
    QTest.keyClick(box, Qt.Key.Key_K, CTRL | SHIFT)
    menu = app.bar.more_menu
    for step in path:
        app.qtbot.waitUntil(menu.isVisible)
        wanted = menu.actions()[_action(menu, step)]
        for _ in range(len(menu.actions()) + 1):
            if menu.activeAction() is wanted:
                break
            QTest.keyClick(menu, Qt.Key.Key_Down)
        assert menu.activeAction() is wanted
        below = wanted.menu()
        QTest.keyClick(menu, Qt.Key.Key_Return)
        if isinstance(below, QMenu):
            menu = below
    _assert_done(app, path, node_id, before)
    app.assert_focus_on_note()


def test_the_key_lists_every_tool_and_the_button_only_the_hidden_ones(app: App) -> None:
    def listed() -> list[str]:
        return [a.text().split("\t")[0] for a in app.bar.more_menu.actions() if a.text()]

    app.type_in(CACHE)
    every = [
        "Undo",
        "Redo",
        "Block type",
        "Format",
        "Size",
        "Text colour",
        "Highlight",
        "Indent",
        "Outdent",
        "Move under…",
        "Insert",
        "Delete",
    ]
    app.layout(1536, PdfMode.NOTES)  # all in the bar: the key works all the same
    app.reader.tools.open_more_tools()
    assert listed() == every
    assert app.bar.more_menu.activeAction().text() == "Block type"  # nothing to undo yet
    QTest.keyClick(app.bar.more_menu, Qt.Key.Key_Escape)
    app.assert_focus_on_note()
    app.narrow()
    QTest.mouseClick(app.bar.more_button, LEFT)
    assert listed() == every[2:]
    QTest.keyClick(app.bar.more_menu, Qt.Key.Key_Escape)
    app.assert_focus_on_note()


def test_the_list_is_disabled_with_nothing_selected(app: App) -> None:
    app.narrow()
    app.bar.open_more()
    actions = [a for a in app.bar.more_menu.actions() if not a.isSeparator()]
    assert actions and not any(a.isEnabled() for a in actions)
    app.bar.more_menu.close()


def test_the_key_does_nothing_while_reading(app: App) -> None:
    assert app.reader.leave_edit_mode()
    app.reader.note_view.setFocus()
    QTest.keyClick(app.reader.note_view, Qt.Key.Key_K, CTRL | SHIFT)
    assert not app.bar.more_menu.isVisible()


# Move under... in the menus of a row


def _choose_in_popup(name: str) -> None:
    def choose() -> None:
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, QMenu)
        action = next(a for a in menu.actions() if a.objectName() == name)
        QTest.mouseClick(menu, LEFT, NONE, menu.actionGeometry(action).center())

    QTimer.singleShot(100, choose)


@pytest.mark.parametrize("typing", [True, False])
def test_move_under_from_the_right_click_menu(app: App, typing: bool) -> None:
    app.narrow()
    view = app.reader.note_view
    node_id = app.ids[CACHE]
    if typing:
        app.type_in(CACHE)  # the text box's own menu
    else:
        app.type_in(REFERS)  # another row is selected: the right-clicked one moves
    row = view.row(node_id)
    assert row is not None
    _choose_in_popup("moveUnder")
    if typing:
        assert view.editor is not None
        view.menus.open_row_menu()
    else:
        view.menus.exec_row_menu(row, row.mapToGlobal(QPoint(40, 10)))
    app.qtbot.waitUntil(lambda: bool(app.window.findChildren(PopupOverlay)))
    popup = app.window.findChildren(PopupOverlay)[0].popup
    assert isinstance(popup, MovePickerPopup)
    popup.search.setText("Capacity")
    focused = app.window.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, Qt.Key.Key_Return)
    app.qtbot.waitUntil(lambda: app.editor.tree[node_id].parent_id == app.ids["Capacity"])
    app.qtbot.waitUntil(lambda: not app.window.findChildren(PopupOverlay))
    app.assert_focus_on_note()


# The count of selected rows


def _ctrl_click(app: App, text: str) -> None:
    row = app.reader.note_view.row(app.ids[text])
    assert isinstance(row, NodeRow)
    QTest.mouseClick(row, LEFT, CTRL, row.outline_rect().center().toPoint())


def test_the_count_floats_over_the_note_from_two_rows_on(app: App) -> None:
    app.layout(1536, PdfMode.NOTES)
    view, count = app.reader.note_view, app.reader.selection_count
    app.type_in(CACHE)
    assert not count.isVisible()
    page, bar = view.geometry(), app.bar.geometry()
    _ctrl_click(app, REFERS)
    assert count.isVisible() and count.text() == "2 selected"
    assert view.geometry() == page and app.bar.geometry() == bar  # nothing moved
    for width in (1536, 960):
        app.layout(width, PdfMode.NOTES)
        assert abs(count.geometry().center().x() - view.rect().center().x()) <= 1
        assert view.rect().contains(count.geometry())
    under = view.childAt(count.geometry().center())
    assert under is not count  # clicks go through to the note
    _ctrl_click(app, REFERS)
    assert not count.isVisible()
    _ctrl_click(app, REFERS)
    assert app.reader.leave_edit_mode()
    assert not count.isVisible()
