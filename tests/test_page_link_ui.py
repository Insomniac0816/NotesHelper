"""Link to PDF page in the app (task 8.16), with real keys and clicks: the row's menu and the
text menu while typing, the pop-up and its range error, change and unlink, several rows,
Save, Cancel, undo and a restart. The focus is checked after every action (CLAUDE.md)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.graph import Graph, GraphLine
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.editor.page_link import PageLinkPopup
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.page_preview import PagePreviewPopup
from notes_helper.ui.reader.pdf_pages import Load
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.theme import DARK
from pdf_builder import PageSpec, build_pdf

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
Key = Qt.Key
PAGES = 8
WAIT_MS = 5000

BLOCK, TYPED, OWN, FOUR = "Location", "Typed by hand", "Another of mine", "From page four"
TABLE, GRAPH = "table", "graph"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None, f"active window: {QApplication.activeWindow()}"
    return widget


def press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(focused(), key, mods)


def type_in(text: str) -> None:
    QTest.keyClicks(focused(), text)


class App:
    """A note with a block from page 3 holding rows with and without a page, in a window
    behind a "Home" button standing in for the side rail."""

    def __init__(self, qtbot: QtBot, folder: Path, *, pdf: bool = True) -> None:
        self.qtbot, self.folder = qtbot, folder
        self.repo = Repository(connect(folder / "library.db"))
        self.settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.book = self.repo.create_notebook("General Notes").id
        self.note = self.repo.create_note(self.book, "Memory").id
        self.ids: dict[str, int] = {}
        self.add(NodeType.CHAPTER, "Memory", page=1)
        self.add(NodeType.BLOCK, BLOCK, page=3)
        for text, page in ((TYPED, None), (OWN, None), (FOUR, 4)):
            self.add(NodeType.LINE, text, parent=BLOCK, page=page)
        table = self.repo.add_node(self.note, NodeType.TABLE, Table.new().to_json())
        self.ids[TABLE] = table.id
        source = Graph((GraphLine("y = x^2"),)).to_json()
        self.ids[GRAPH] = self.repo.add_node(self.note, NodeType.IMAGE, "", graph=source).id
        self.pdf = note_dir(folder, self.note) / "source.pdf"
        if pdf:
            self.pdf.parent.mkdir(parents=True, exist_ok=True)
            pages = [PageSpec(300, 400).text(f"Slide {n}", 40, 60) for n in range(1, PAGES + 1)]
            build_pdf(self.pdf, pages)
            self.repo.update_note(self.note, source_file=f"notes/{self.note}/source.pdf")
        self.open_window()

    def add(
        self, kind: NodeType, text: str, *, parent: str | None = None, page: int | None = None
    ) -> None:
        parent_id = self.ids[parent] if parent else None
        node = self.repo.add_node(self.note, kind, text, parent_id=parent_id, source_page=page)
        self.ids[text] = node.id

    def open_window(self) -> None:
        self.widget = QWidget()
        row = QHBoxLayout(self.widget)
        row.addWidget(QPushButton("Home"))
        self.reader = ReaderScreen(self.repo, self.folder, settings=self.settings)
        row.addWidget(self.reader, 1)
        self.qtbot.addWidget(self.widget)
        self.widget.resize(1500, 800)
        self.widget.show()
        self.qtbot.waitExposed(self.widget)
        self.widget.activateWindow()
        # Not ``isActiveWindow``: Windows says so before Qt has heard of it, and a menu opened
        # in between leaves no window active once it closes.
        self.qtbot.waitUntil(lambda: QApplication.activeWindow() is self.widget)
        assert self.reader.show_notebook(self.book, self.note)

    def edit(self) -> App:
        """Edit mode, the PDF open."""
        self.qtbot.waitUntil(lambda: self.reader.pdf.pdf_pages.load is Load.READY, timeout=WAIT_MS)
        assert self.reader.enter_edit_mode()
        return self

    @property
    def editor(self) -> NoteEditor:
        assert self.reader.editor is not None
        return self.reader.editor

    def row(self, name: str) -> NodeRow:
        row = self.reader.note_view.row(self.ids[name])
        assert row is not None
        return row

    def page(self, name: str) -> int | None:
        return self.editor.tree[self.ids[name]].source_page

    def stored(self, name: str) -> int | None:
        node = self.repo.get_node(self.ids[name])
        assert node is not None
        return node.source_page

    def click(self, name: str, mods: Qt.KeyboardModifier = NONE) -> None:
        row = self.row(name)
        QTest.mouseClick(row, LEFT, mods, row.editor_rect().center().toPoint())

    # Menus

    def menu(self, open_menu: Callable[[], None], choose: str | None = None) -> dict[str, str]:
        """Open a menu, then pick the action called ``choose`` with Enter, or close the menu
        with Escape. Its actions' texts by name."""
        seen: list[dict[str, str]] = []
        waiting = [True]

        def act(tries: int = 50) -> None:
            if not waiting[0]:
                return  # left from a menu that never came: this one is another test's
            popup = QApplication.activePopupWidget()
            if not isinstance(popup, QMenu):
                if tries:
                    QTimer.singleShot(20, lambda: act(tries - 1))
                return
            seen.append({a.objectName(): a.text() for a in popup.actions() if a.objectName()})
            wanted = next((a for a in popup.actions() if a.objectName() == choose), None)
            if wanted is None:
                QTest.keyClick(popup, Key.Key_Escape)
                return
            popup.setActiveAction(wanted)
            QTest.keyClick(popup, Key.Key_Return)

        QTimer.singleShot(0, act)
        try:
            open_menu()
        finally:
            waiting[0] = False
        assert len(seen) == 1 and (choose is None or choose in seen[0])
        return seen[0]

    def right_click(self, widget: QWidget, point: QPoint) -> None:
        """The press moves the focus as Qt does, then the menu is asked for."""
        QTest.mouseClick(widget, RIGHT, NONE, point)
        reason = QContextMenuEvent.Reason.Mouse
        QApplication.sendEvent(widget, QContextMenuEvent(reason, point, widget.mapToGlobal(point)))

    def on_row(self, name: str) -> Callable[[], None]:
        """A right-click on the row, near its top, scrolled into view."""
        self.reader.note_view.reveal(self.ids[name])
        row = self.row(name)
        area = row.outline_rect().toRect()
        return lambda: self.right_click(row, QPoint(area.center().x(), area.top() + 10))

    def on_text(self) -> None:
        """A right-click in the text being typed."""
        editor = self.reader.note_view.editor
        assert editor is not None and editor.hasFocus()
        self.right_click(editor.viewport(), QPoint(4, 4))

    @staticmethod
    def with_key() -> None:
        press(Key.Key_F10, CTRL | SHIFT)

    # The pop-up

    def popup(self) -> PageLinkPopup:
        """The pop-up, open a moment after its menu closed, the keyboard in its field."""
        self.qtbot.waitUntil(lambda: bool(self.widget.findChildren(PopupOverlay)))
        popup = self.widget.findChildren(PopupOverlay)[-1].popup
        assert isinstance(popup, PageLinkPopup)
        assert focused() is popup.field
        return popup

    def closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.widget.findChildren(PopupOverlay))

    def link(self, open_menu: Callable[[], None], page: int) -> None:
        self.menu(open_menu, "linkPage")
        self.popup()
        type_in(str(page))
        press(Key.Key_Return)
        self.closed()

    # The focus

    def assert_on_row(self, name: str) -> None:
        widget = focused()
        assert isinstance(widget, NodeRow) and widget is self.row(name)

    def assert_typing(self, name: str, position: int | None = None) -> None:
        view = self.reader.note_view
        assert view.editor is not None and focused() is view.editor
        assert view.editing_row is self.row(name)
        assert position is None or view.editor.position == position


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return App(qtbot, tmp_path).edit()


# Linking


def test_a_typed_row_is_linked_with_the_mouse_and_its_tag_opens_the_page(app: App) -> None:
    seen = app.menu(app.on_row(TYPED), "linkPage")
    assert seen["linkPage"] == "Link to PDF page…" and "unlinkPage" not in seen
    popup = app.popup()
    assert [label.text() for label in popup.findChildren(QLabel)][:3] == [
        "Link to PDF page", "Page", f"of {PAGES}",
    ]  # fmt: skip
    popup.field.selectAll()
    type_in("6")
    QTest.mouseClick(popup.confirm_button, LEFT)
    app.closed()
    assert app.page(TYPED) == 6
    app.assert_on_row(TYPED)
    assert app.reader.tools.selected_ids() == (app.ids[TYPED],)

    row = app.row(TYPED)
    assert row.page_tag() == "p. 6" and row.tag_visible()  # it has the focus
    QTest.mouseClick(row, LEFT, NONE, row.tag_rect().center().toPoint())
    preview = app.widget.findChildren(PopupOverlay)[-1].popup
    assert isinstance(preview, PagePreviewPopup) and preview.page == 6
    press(Key.Key_Escape)
    app.closed()

    assert app.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    row = app.row(TYPED)
    QTest.mouseClick(row, LEFT, NONE, row.tag_rect().center().toPoint())
    assert app.reader.pdf_pane.page == 6


def test_a_typed_row_is_linked_with_the_keyboard_alone(app: App) -> None:
    app.click(TYPED)
    press(Key.Key_Escape)
    app.assert_on_row(TYPED)
    app.link(app.with_key, 5)
    assert app.page(TYPED) == 5
    app.assert_on_row(TYPED)
    press(Key.Key_Z, CTRL)
    assert app.page(TYPED) is None
    app.assert_typing(TYPED, len(TYPED))  # as undo always leaves it
    press(Key.Key_Y, CTRL)
    assert app.page(TYPED) == 5
    app.assert_typing(TYPED, len(TYPED))


def test_linking_while_typing_goes_on_typing_there(app: App) -> None:
    app.click(OWN)
    press(Key.Key_End)
    type_in("!")
    press(Key.Key_Left)
    app.link(app.on_text, 2)
    assert app.page(OWN) == 2
    app.assert_typing(OWN, len(OWN))
    type_in("?")
    assert app.editor.tree[app.ids[OWN]].content == OWN + "?!"
    # The row's own menu while typing (Ctrl/Cmd+Shift+F10) does the same.
    app.link(app.with_key, 3)
    assert app.page(OWN) == 3
    app.assert_typing(OWN, len(OWN) + 1)
    app.menu(app.on_text, "unlinkPage")
    app.qtbot.waitUntil(lambda: app.page(OWN) is None)
    app.assert_typing(OWN, len(OWN) + 1)


def test_the_right_clicked_row_is_the_one_acted_on_not_the_one_typed_in(app: App) -> None:
    app.click(OWN)
    app.assert_typing(OWN)
    app.link(app.on_row(TYPED), 7)
    assert (app.page(TYPED), app.page(OWN)) == (7, None)
    app.assert_on_row(TYPED)

    app.click(OWN)
    app.menu(app.on_row(TYPED), "linkPage")
    app.popup()
    press(Key.Key_Escape)
    app.closed()
    app.assert_on_row(TYPED)  # cancelled: on the row all the same


# The pop-up


def test_it_starts_at_the_rows_page_else_the_panes(app: App) -> None:
    app.reader.pdf_pane.show_page(5)
    app.menu(app.on_row(TYPED), "linkPage")
    popup = app.popup()
    assert popup.field.text() == "5" and popup.field.selectedText() == "5"
    press(Key.Key_Escape)
    app.closed()
    app.menu(app.on_row(FOUR), "linkPage")
    assert app.popup().field.text() == "4"
    press(Key.Key_Return)  # the page it has: nothing to undo
    app.closed()
    assert not app.editor.can_undo
    app.assert_on_row(FOUR)


@pytest.mark.parametrize("wrong", ["0", str(PAGES + 1), "", "two"])
def test_a_wrong_page_says_the_range_and_can_be_typed_again(app: App, wrong: str) -> None:
    app.menu(app.on_row(TYPED), "linkPage")
    popup = app.popup()
    height = popup.height()
    assert not popup.error_label.isVisible()
    press(Key.Key_Delete)
    type_in(wrong)
    press(Key.Key_Return)
    assert popup.error_label.isVisible()
    assert popup.error_label.text() == f"Enter a page from 1 to {PAGES}"
    assert popup.error_label.height() >= popup.error_label.sizeHint().height()
    assert popup.height() == height and not popup.finished
    assert app.page(TYPED) is None
    assert focused() is popup.field

    QTest.mouseClick(popup.confirm_button, LEFT)  # the button checks it too
    assert popup.error_label.isVisible() and focused() is popup.field
    type_in("8")  # the wrong text is selected (or empty): typing replaces it
    assert popup.field.text() == "8" and not popup.error_label.isVisible()
    press(Key.Key_Return)
    app.closed()
    assert app.page(TYPED) == 8
    app.assert_on_row(TYPED)


def test_escape_cancel_and_a_click_outside_change_nothing(app: App) -> None:
    for close in ("escape", "cancel", "outside"):
        app.menu(app.on_row(TYPED), "linkPage")
        popup = app.popup()
        type_in("6")
        if close == "escape":
            press(Key.Key_Escape)
        elif close == "cancel":
            QTest.mouseClick(popup.cancel_button, LEFT)
        else:
            overlay = app.widget.findChildren(PopupOverlay)[-1]
            QTest.mouseClick(overlay, LEFT, NONE, QPoint(5, 5))
        app.closed()
        assert app.page(TYPED) is None and not app.editor.can_undo
        app.assert_on_row(TYPED)


# Change and unlink


def test_a_linked_row_offers_change_and_unlink(app: App) -> None:
    seen = app.menu(app.on_row(FOUR), "linkPage")
    assert seen["linkPage"] == "Change page…" and seen["unlinkPage"] == "Unlink"
    popup = app.popup()
    assert popup.confirm_button.text() == "Change"
    type_in("2")
    press(Key.Key_Return)
    app.closed()
    assert app.page(FOUR) == 2
    app.assert_on_row(FOUR)

    app.menu(app.on_row(FOUR), "unlinkPage")
    app.qtbot.waitUntil(lambda: app.page(FOUR) is None)
    app.assert_on_row(FOUR)
    assert app.row(FOUR).page_tag() == ""
    assert app.menu(app.on_row(FOUR))["linkPage"] == "Link to PDF page…"
    app.assert_on_row(FOUR)


def test_several_rows_are_one_undo_step_and_children_stay(app: App) -> None:
    app.click(BLOCK)
    app.click(TYPED, CTRL)
    app.click(OWN, CTRL)
    picked = tuple(app.ids[name] for name in (BLOCK, TYPED, OWN))
    assert app.reader.tools.selected_ids() == picked
    seen = app.menu(app.on_row(TYPED), "linkPage")  # a mix: link all, or unlink
    assert seen["linkPage"] == "Link to PDF page…" and "unlinkPage" in seen
    popup = app.popup()
    assert popup.findChildren(QLabel)[0].text() == "Link 3 rows to PDF page"
    type_in("7")
    press(Key.Key_Return)
    app.closed()
    assert [app.page(name) for name in (BLOCK, TYPED, OWN, FOUR)] == [7, 7, 7, 4]
    assert app.reader.tools.selected_ids() == picked  # still selected, on the row acted on
    app.assert_on_row(TYPED)
    press(Key.Key_Z, CTRL)
    assert [app.page(name) for name in (BLOCK, TYPED, OWN, FOUR)] == [3, None, None, 4]
    assert not app.editor.can_undo


def test_tables_and_graphs_can_be_linked_too(app: App) -> None:
    app.link(app.on_row(GRAPH), 6)
    assert app.page(GRAPH) == 6
    app.assert_on_row(GRAPH)

    view = app.reader.note_view
    assert view.edit_cell(app.ids[TABLE], 1, 1)
    type_in("ab")
    app.link(app.on_text, 2)  # from the cell being typed in
    assert app.page(TABLE) == 2
    assert view.editor is not None and focused() is view.editor
    type_in("c")
    table = Table.from_json(app.editor.tree[app.ids[TABLE]].content)
    assert table.cell(1, 1) == "abc"


# When it is offered


def test_not_offered_while_reading(qtbot: QtBot, tmp_path: Path) -> None:
    app = App(qtbot, tmp_path)
    qtbot.waitUntil(lambda: app.reader.pdf.pdf_pages.load is Load.READY, timeout=WAIT_MS)
    seen = app.menu(app.on_row(FOUR))
    assert "linkPage" not in seen and "unlinkPage" not in seen


def test_not_offered_in_a_note_with_no_pdf(qtbot: QtBot, tmp_path: Path) -> None:
    app = App(qtbot, tmp_path, pdf=False)
    assert app.reader.enter_edit_mode()
    assert "linkPage" not in app.menu(app.on_row(TYPED))
    app.click(TYPED)
    assert "linkPage" not in app.menu(app.on_text)


def test_not_offered_when_the_pdf_is_missing(qtbot: QtBot, tmp_path: Path) -> None:
    app = App(qtbot, tmp_path).edit()
    app.reader.save_edits()
    app.widget.close()
    app.pdf.unlink()
    app.open_window()
    assert app.reader.enter_edit_mode()
    seen = app.menu(app.on_row(FOUR))
    assert "linkPage" not in seen and "unlinkPage" not in seen


# An edit like any other


def test_the_link_is_marked_and_survives_save_and_a_restart(app: App) -> None:
    app.link(app.on_row(TYPED), 6)
    assert app.reader.note_view.changed_ids == {app.ids[TYPED]}
    press(Key.Key_S, CTRL)
    assert app.reader.editor is None and app.stored(TYPED) == 6
    app.widget.close()
    app.open_window()
    assert app.row(TYPED).page == 6


def test_undo_takes_the_link_back(app: App) -> None:
    app.link(app.on_row(TYPED), 6)
    press(Key.Key_Z, CTRL)
    assert app.reader.save_edits()
    assert app.stored(TYPED) is None and app.row(TYPED).page is None


def test_go_to_selected_works_as_soon_as_the_row_is_linked(app: App) -> None:
    assert app.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    pane = app.reader.pdf_pane
    app.click(TYPED)
    press(Key.Key_Escape)
    assert not pane.go_button.isEnabled()
    app.link(app.with_key, 6)
    assert pane.go_button.isEnabled()
    QTest.mouseClick(pane.go_button, LEFT)
    assert pane.page == 6
    app.menu(app.on_row(TYPED), "unlinkPage")
    app.qtbot.waitUntil(lambda: app.page(TYPED) is None)
    assert not pane.go_button.isEnabled()
