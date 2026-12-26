"""Search all notes in the app (task 8.23), with real keys and clicks: the results on Home,
what opens and where the focus ends, the switch in the funnel's menu, and the two keys."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.core.theme_tokens import THEMES
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui import shortcuts
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.note_results import ResultRow, cut_line
from notes_helper.ui.library.notebooks_screen import (
    SEARCH_BOTH_TEXT,
    SEARCH_TEXT,
    NotebooksScreen,
    no_match_text,
)
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.settings import store
from notes_helper.ui.side_rail import SETTINGS, WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.theme.qss import build_qss
from pdf_builder import PageSpec, build_pdf

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
Key = Qt.Key
WAIT_MS = 5_000


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    shortcuts.set_custom({})
    qapp.setStyleSheet("")


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None, f"active window: {QApplication.activeWindow()}"
    return widget


class App:
    """Physics (two notes, one with a PDF) and Machine Learning, on Home."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        db_path = folder / "library.db"
        self.repo = repo = Repository(connect(db_path))
        self.physics = repo.create_notebook("Physics").id
        first = repo.create_note(self.physics, "Lecture 1")
        repo.add_node(first.id, NodeType.BLOCK, "What this course covers")
        pdf = note_dir(folder, 2) / "source.pdf"
        pdf.parent.mkdir(parents=True)
        build_pdf(pdf, [PageSpec() for _ in range(9)])
        self.lecture = repo.create_note(self.physics, "Lecture 4", "notes/2/source.pdf").id
        chapter = repo.add_node(self.lecture, NodeType.CHAPTER, "Second law")
        self.chapter = chapter.id
        for n in range(40):
            repo.add_node(self.lecture, NodeType.BLOCK, f"Filler {n}", parent_id=chapter.id)
        self.heading = repo.add_node(
            self.lecture, NodeType.HEADING, "Isolated systems", parent_id=chapter.id
        ).id
        self.row = repo.add_node(
            self.lecture,
            NodeType.BLOCK,
            "The entropy of an isolated system never decreases",
            parent_id=self.heading,
            source_page=7,
        ).id
        self.after = repo.add_node(
            self.lecture, NodeType.BLOCK, "Last words", parent_id=chapter.id
        ).id
        self.ml = repo.create_notebook("Machine Learning").id
        self.trees = repo.create_note(self.ml, "Decision trees").id
        self.gain = repo.add_node(
            self.trees, NodeType.BLOCK, "Information gain is the drop in entropy after a split"
        ).id
        self.settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.home = NotebooksScreen(repo, folder, settings=self.settings)
        self.window = MainWindow(ImportScreen(repo, db_path, folder), notebooks_screen=self.home)
        qtbot.addWidget(self.window)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        reader = self.window.reader
        assert reader is not None
        self.reader = reader

    def type_search(self, text: str) -> None:
        """Type in Home's search bar, and wait for the pause that searches the notes."""
        QTest.mouseClick(self.home.search, LEFT)
        self.home.search.selectAll()
        QTest.keyClicks(focused(), text)
        typed = self.home.search.text()
        assert typed == text, f"{typed!r}: real keys pressed, or the focus taken meanwhile"
        self.qtbot.waitUntil(lambda: not self.home._search_timer.isActive(), timeout=WAIT_MS)

    def results(self) -> list[tuple[str, str, list[str]]]:
        """(note, notebook, rows) of each card listed."""
        assert self.home.results.isVisible() == bool(self.home.results.cards)
        return [
            (c.title_label.full_text(), c.notebook_label.text(), [r.text() for r in c.rows])
            for c in self.home.results.cards
        ]

    def result(self, node_id: int) -> ResultRow:
        return next(r for r in self.home.results.rows() if r.row.node_id == node_id)

    def at_row(self, note_id: int, node_id: int, find: str) -> None:
        """The reader shows the note with the focus on the row, in view and its match the
        current one."""
        reader = self.reader
        assert self.window.current_page() is reader and reader.note_id == note_id
        row = focused()
        assert isinstance(row, NodeRow) and row.node_id == node_id
        assert reader.search.text() == find
        current = reader.note_view.current_match
        assert current is not None and reader.note_view.matches[current].node_id == node_id
        self.in_view(row)
        QTest.qWait(80)  # nothing left to run scrolls away or takes the focus
        assert focused() is row
        self.in_view(row)

    def in_view(self, row: NodeRow) -> None:
        view = self.reader.note_view
        top = row.mapTo(view.viewport(), row.rect().topLeft()).y()
        assert row.isVisible() and 0 <= top < view.viewport().height()

    def choose_in_funnel(self, label: str) -> None:
        menu, done = self.home.sort_menu, []

        def pick() -> None:
            if not menu.isVisible():
                QTimer.singleShot(20, pick)
                return
            menu.setActiveAction(next(a for a in menu.actions() if a.text() == label))
            QTest.keyClick(menu, Key.Key_Return)
            done.append(True)

        QTimer.singleShot(0, pick)
        QTest.mouseClick(self.home.sort_button, LEFT)
        self.qtbot.waitUntil(lambda: bool(done) and not menu.isVisible(), timeout=WAIT_MS)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    made = App(qtbot, tmp_path)
    yield made
    for overlay in made.window.findChildren(PopupOverlay):
        overlay.popup.reject()


# The results


def test_a_word_only_in_a_note_is_found_with_its_note_and_notebook(app: App) -> None:
    app.type_search("entropy")
    assert app.home.cards() == [] and not app.home.no_match_row.isVisible()
    assert sorted(app.results()) == [
        (
            "Decision trees",
            "Machine Learning",
            ["Information gain is the drop in entropy after a split"],
        ),
        ("Lecture 4", "Physics", ["The entropy of an isolated system never decreases"]),
    ]
    assert app.home.results.count_pill.text() == "2 rows in 2 notes"
    assert not app.home.results.end_label.isVisible()
    row = app.result(app.row)
    shown, places = row.shown_text()
    assert [shown[a : a + n] for a, n in places] == ["entropy"]
    assert "Lecture 4" in row.accessibleName() and "page 7" in row.accessibleName()


def test_a_very_short_row_shows_the_heading_above_it(app: App) -> None:
    app.type_search("words")
    [card] = app.home.results.cards
    [row] = card.rows
    assert row.shown_text()[0] == "Last words" and row.shown_heading() == "  ·  Second law"
    assert "under Second law" in row.accessibleName()
    app.repo.update_node(app.chapter, content="Second law of thermodynamics " * 20)
    app.type_search("word")
    [row] = app.home.results.cards[0].rows
    assert row.shown_heading().endswith("…")  # cut where the page number starts
    app.type_search("entropy")
    assert all(not r.shown_heading() for c in app.home.results.cards for r in c.rows)


def test_a_matching_notebook_stays_first(app: App) -> None:
    app.repo.add_node(app.trees, NodeType.BLOCK, "Physics uses it too")
    app.type_search("physics")
    [card] = app.home.cards()
    assert card.notebook_id == app.physics
    assert [r[0] for r in app.results()] == ["Decision trees"]

    def above() -> bool:
        top = app.home.results.mapTo(app.home, app.home.results.rect().topLeft()).y()
        return bool(card.mapTo(app.home, card.rect().bottomLeft()).y() < top)

    app.qtbot.waitUntil(above, timeout=WAIT_MS)  # once the page has laid itself out


def test_the_notes_wait_for_a_pause_and_two_characters(app: App) -> None:
    QTest.mouseClick(app.home.search, LEFT)
    QTest.keyClicks(focused(), "z")
    assert app.home.no_match_row.isVisible()  # one letter: names only, said at once
    assert app.home.empty_label.text() == no_match_text("z")
    app.home.search.clear()
    QTest.keyClicks(focused(), "zebra")
    assert app.home._search_timer.isActive()
    assert not app.home.no_match_row.isVisible()  # not claimed before the notes are searched
    app.qtbot.waitUntil(app.home.no_match_row.isVisible, timeout=WAIT_MS)
    assert app.home.empty_label.text() == ("Nothing in your notebooks or notes matches “zebra”.")
    QTest.keyClick(focused(), Key.Key_Escape)
    assert app.home.search.text() == "" and focused() is app.home.search
    assert len(app.home.cards()) == 2 and app.results() == []


def test_escape_clears_the_search(app: App) -> None:
    app.type_search("entropy")
    QTest.keyClick(focused(), Key.Key_Escape)
    assert app.home.search.text() == "" and app.results() == []
    assert len(app.home.cards()) == 2


def test_many_rows_are_cut_short_with_the_total(app: App) -> None:
    ids = [app.repo.add_node(app.trees, NodeType.BLOCK, f"energy {n}").id for n in range(12)]
    app.type_search("energy")
    [(_, _, rows)] = app.results()
    assert len(rows) == 6 and rows[-1] == "7 more in this note"
    assert app.home.results.count_pill.text() == "5 of 12"
    assert not app.home.results.end_label.isVisible()  # no note is left out
    last = app.home.results.rows()[-1]
    assert last.row.node_id in ids
    app.home.scroll_area.ensureWidgetVisible(last)
    QTest.mouseClick(last, LEFT)
    app.at_row(app.trees, last.row.node_id, "energy")
    for n in range(12):
        note = app.repo.create_note(app.ml, f"Extra {n}")
        for _ in range(5):
            app.repo.add_node(note.id, NodeType.BLOCK, "energy")
    app.window.show_notebooks()
    app.type_search("energy")
    assert app.home.results.count_pill.text() == "50 of 72"
    assert app.home.results.end_label.isVisible()


def test_getting_started_is_never_found(app: App) -> None:
    app.window.open_getting_started()
    app.window.show_notebooks()
    app.type_search("practice notebook")
    assert app.results() == []
    app.type_search("entropy")
    assert {name for _, name, _ in app.results()} == {"Physics", "Machine Learning"}


def test_a_tag_filter_limits_the_results(app: App) -> None:
    tag = app.repo.create_tag("Sem 2", "tag_blue")
    app.repo.set_notebook_tag(app.physics, tag.id, True)
    app.home.reload()
    app.type_search("entropy")
    assert len(app.results()) == 2
    app.choose_in_funnel("Sem 2")
    assert [note for note, _, _ in app.results()] == ["Lecture 4"]
    app.type_search("information")  # only in the other notebook
    assert app.results() == []
    assert app.home.empty_label.text() == "Nothing with these tags matches “information”."
    QTest.mouseClick(app.home.clear_filters_button, LEFT)
    assert [note for note, _, _ in app.results()] == ["Decision trees"]
    assert app.home.isAncestorOf(focused()) and focused().isVisible()


# Choosing one


def test_a_click_opens_the_note_at_the_row(app: App) -> None:
    app.reader.state.set_collapsed(app.lecture, {app.chapter, app.heading})
    app.type_search("ENTROPY")
    QTest.mouseClick(app.result(app.row), LEFT)
    app.at_row(app.lecture, app.row, "entropy")  # as the row writes it
    assert not app.reader.is_editing()


def test_the_keys_open_the_note_at_the_row(app: App) -> None:
    app.type_search("entropy")
    rows = app.home.results.rows()
    QTest.keyClick(focused(), Key.Key_Down)
    assert focused() is rows[0]
    QTest.keyClick(focused(), Key.Key_Down)
    assert focused() is rows[1]
    QTest.keyClick(focused(), Key.Key_Down)  # the last: stays
    assert focused() is rows[1]
    QTest.keyClick(focused(), Key.Key_Up)
    QTest.keyClick(focused(), Key.Key_Up)  # past the first: back to the bar
    assert focused() is app.home.search
    QTest.keyClick(focused(), Key.Key_Return)  # Enter goes to the results too
    assert focused() is rows[0]
    chosen = rows[0]
    note_id, node_id = chosen.note.note_id, chosen.row.node_id
    QTest.keyClick(focused(), Key.Key_Return)
    app.at_row(note_id, node_id, "entropy")


def test_enter_does_not_wait_for_the_pause(app: App) -> None:
    QTest.mouseClick(app.home.search, LEFT)
    QTest.keyClicks(focused(), "entropy")
    QTest.keyClick(focused(), Key.Key_Return)
    assert isinstance(focused(), ResultRow)


def test_down_goes_through_the_cards_to_the_rows(app: App) -> None:
    app.repo.add_node(app.trees, NodeType.BLOCK, "Physics uses it too")
    app.type_search("physics")
    [card] = app.home.cards()
    QTest.keyClick(focused(), Key.Key_Down)
    assert focused() is card
    QTest.keyClick(focused(), Key.Key_Down)
    [row] = app.home.results.rows()
    assert focused() is row
    bar = app.home.scroll_area.viewport()
    app.qtbot.waitUntil(
        lambda: row.mapTo(bar, row.rect().bottomLeft()).y() <= bar.height(), timeout=WAIT_MS
    )
    QTest.keyClick(focused(), Key.Key_Up)
    assert focused() is card


def test_words_in_any_order_put_what_the_row_says_in_the_find_box(app: App) -> None:
    app.type_search("system entropy")  # the row has them the other way round
    QTest.mouseClick(app.result(app.row), LEFT)
    app.at_row(app.lecture, app.row, "entropy")


def test_a_focus_mode_that_hides_the_row_is_left(app: App) -> None:
    other = app.repo.add_node(app.lecture, NodeType.CHAPTER, "Elsewhere").id
    app.window.open_notebook(app.physics, app.lecture)
    assert app.reader.hoist(other)
    app.window.show_notebooks()
    app.type_search("entropy")
    QTest.mouseClick(app.result(app.row), LEFT)
    assert app.reader.note_view.hoist is None
    app.at_row(app.lecture, app.row, "entropy")


def test_from_pdf_only_the_note_shows_beside_its_pdf(app: App) -> None:
    app.window.open_notebook(app.physics, app.lecture)
    assert app.reader.set_pdf_mode(PdfMode.PDF)
    app.window.show_notebooks()
    app.type_search("entropy")
    QTest.mouseClick(app.result(app.row), LEFT)
    assert app.reader.effective_pdf_mode() is PdfMode.SPLIT
    app.at_row(app.lecture, app.row, "entropy")


@pytest.mark.parametrize("deleted", [False, True], ids=["row kept", "row deleted"])
def test_a_note_with_a_draft_opens_in_its_edit(app: App, deleted: bool) -> None:
    """The saved text is what is found; the draft carries on, and a row it deleted gives
    way to the next one down."""
    nodes = [item.node for root in app.repo.load_tree(app.lecture) for item in root.walk()]
    kept = [n for n in nodes if not (deleted and n.id == app.row)]
    kept = [replace(n, content="Changed") if n.id == app.after else n for n in kept]
    app.repo.save_draft(app.lecture, "Lecture 4", Tree(kept))
    app.type_search("entropy")
    QTest.mouseClick(app.result(app.row), LEFT)
    assert app.reader.is_editing()
    if not deleted:
        app.at_row(app.lecture, app.row, "entropy")
        return
    row = focused()
    assert isinstance(row, NodeRow) and row.node_id == app.after
    app.in_view(row)


def test_back_on_home_the_row_has_the_focus_again(app: App) -> None:
    app.type_search("entropy")
    QTest.mouseClick(app.result(app.row), LEFT)
    app.window.show_notebooks()
    assert app.home.search.text() == "entropy"
    assert focused() is app.result(app.row)


def test_a_deleted_note_leaves_the_results(app: App) -> None:
    app.type_search("entropy")
    QTest.mouseClick(app.result(app.row), LEFT)
    app.repo.delete_note(app.lecture)
    app.window.show_notebooks()
    assert [note for note, _, _ in app.results()] == ["Decision trees"]
    assert app.home.isAncestorOf(focused()) and focused().isVisible()


# "Search in notes"


def test_search_in_notes_is_on_and_can_be_turned_off(app: App) -> None:
    home = app.home
    assert home.search_notes and home.search.placeholderText() == SEARCH_BOTH_TEXT
    app.type_search("entropy")
    app.choose_in_funnel("Search in notes")
    assert not home.search_notes and app.results() == []
    assert home.search.placeholderText() == SEARCH_TEXT
    assert home.isAncestorOf(focused()) and focused().isVisible()
    assert home.empty_label.text() == "No notebooks match “entropy”."
    app.settings.sync()
    again = NotebooksScreen(app.repo, app.folder, settings=app.settings)
    app.qtbot.addWidget(again)
    assert not again.search_notes and not again.search_notes_action.isChecked()
    # The way back, beside the message.
    QTest.mouseClick(home.search_notes_button, LEFT)
    assert home.search_notes and home.search_notes_action.isChecked()
    assert len(app.results()) == 2 and focused() is home.results.rows()[0]
    assert not home.no_match_row.isVisible()


# The keys


def test_ctrl_f_in_a_note_goes_to_its_find_box(app: App) -> None:
    app.window.open_notebook(app.physics, app.lecture)
    app.reader.search.setText("law")
    app.reader.note_view.focus_row(app.reader.note_view.rows()[0])
    QTest.keyClick(focused(), Key.Key_F, CTRL)
    assert focused() is app.reader.search
    assert app.reader.search.selectedText() == "law"  # to type over
    QTest.keyClicks(focused(), "filler")
    assert app.reader.search.text() == "filler" and app.reader.note_view.matches


def test_ctrl_f_while_typing_keeps_the_edit(app: App) -> None:
    app.window.open_notebook(app.physics, app.lecture)
    QTest.keyClick(focused(), Key.Key_E, CTRL)
    view = app.reader.note_view
    view.focus_row(view.rows()[1])
    QTest.keyClick(focused(), Key.Key_Return)
    QTest.keyClicks(focused(), "typed ")
    QTest.keyClick(focused(), Key.Key_F, CTRL)
    assert focused() is app.reader.search and app.reader.is_editing()
    assert any("typed" in row.text for row in view.rows())


def test_ctrl_f_in_pdf_only_shows_the_note(app: App) -> None:
    app.window.open_notebook(app.physics, app.lecture)
    app.reader.set_pdf_mode(PdfMode.PDF)
    app.reader.pdf_pane.focus_page()
    QTest.keyClick(focused(), Key.Key_F, CTRL)
    assert app.reader.effective_pdf_mode() is PdfMode.SPLIT
    assert focused() is app.reader.search


def test_ctrl_f_on_home_goes_to_its_search_bar(app: App) -> None:
    app.home.cards()[0].setFocus()
    QTest.keyClick(focused(), Key.Key_F, CTRL)
    assert focused() is app.home.search


@pytest.mark.parametrize("start", ["home", "note", "edit", "settings", "workshop", "import"])
def test_ctrl_shift_f_searches_all_notes_from_any_screen(app: App, start: str) -> None:
    app.home.set_search_notes(False)
    if start in ("note", "edit"):
        app.window.open_notebook(app.physics, app.lecture)
    if start == "edit":
        QTest.keyClick(focused(), Key.Key_E, CTRL)
        view = app.reader.note_view
        view.focus_row(view.rows()[1])
        QTest.keyClick(focused(), Key.Key_Return)
        QTest.keyClicks(focused(), "typed ")
    rail = app.window.side_rail
    assert rail is not None
    if start in ("settings", "workshop"):
        QTest.mouseClick(rail.button(SETTINGS if start == "settings" else WORKSHOP), LEFT)
    if start == "import":
        app.window.show_import(app.physics)
    QTest.keyClick(focused(), Key.Key_F, CTRL | SHIFT)
    assert app.window.current_page() is app.home and focused() is app.home.search
    assert app.home.search_notes  # turned on: it is what was asked for
    if start == "edit":
        assert app.repo.load_draft(app.lecture) is None  # saved on leaving (task 8.29)
        nodes = [t.node for root in app.repo.load_tree(app.lecture) for t in root.walk()]
        assert any("typed" in node.content for node in nodes)
    app.type_search("entropy")
    assert len(app.results()) == 2


@pytest.mark.parametrize("editing", [False, True], ids=["reading", "editing"])
def test_escape_goes_back_to_the_note_the_search_left(app: App, editing: bool) -> None:
    app.window.open_notebook(app.physics, app.lecture)
    view = app.reader.note_view
    if editing:
        QTest.keyClick(focused(), Key.Key_E, CTRL)
        view.focus_row(view.rows()[1])
        QTest.keyClick(focused(), Key.Key_Return)
        QTest.keyClicks(focused(), "typed ")
    else:
        row = view.row(app.row)
        assert row is not None
        view.focus_row(row)
    QTest.keyClick(focused(), Key.Key_F, CTRL | SHIFT)
    app.type_search("entropy")
    QTest.keyClick(focused(), Key.Key_Escape)  # first the search
    assert app.window.current_page() is app.home and app.home.search.text() == ""
    QTest.keyClick(focused(), Key.Key_Escape)  # then back
    assert app.window.current_page() is app.reader and app.reader.note_id == app.lecture
    assert not app.reader.is_editing()  # an edit was saved on leaving (task 8.29)
    assert app.reader.isAncestorOf(focused())
    if editing:
        assert any("typed" in row.text for row in view.rows())
    else:
        back = focused()
        assert isinstance(back, NodeRow) and back.node_id == app.row


def test_escape_stays_on_home_when_no_note_was_left(app: App) -> None:
    QTest.keyClick(focused(), Key.Key_F, CTRL | SHIFT)  # pressed on Home
    QTest.keyClick(focused(), Key.Key_Escape)
    assert app.window.current_page() is app.home and focused() is app.home.search
    app.window.open_notebook(app.physics, app.lecture)
    QTest.keyClick(focused(), Key.Key_F, CTRL | SHIFT)
    app.window.open_notebook(app.ml)  # somewhere else since: that note is forgotten
    app.window.show_notebooks()
    app.home.focus_search()
    QTest.keyClick(focused(), Key.Key_Escape)
    assert app.window.current_page() is app.home


def test_the_keys_do_nothing_under_a_pop_up(app: App) -> None:
    popup = app.home.new_notebook()
    QTest.keyClick(popup.name_edit, Key.Key_F, CTRL)
    assert focused() is popup.name_edit
    QTest.keyClick(popup.name_edit, Key.Key_F, CTRL | SHIFT)
    assert focused() is popup.name_edit


def test_the_keys_can_be_recorded_and_clash_with_nothing(app: App) -> None:
    assert shortcuts.default_clashes() == []
    for name in ("find", "search_notes"):
        assert shortcuts.can_record(name)
        assert shortcuts.check_keys(name, shortcuts.keys(name)[0]) is None
        assert shortcuts.shortcut(name).group is shortcuts.Group.SEARCH
    app.window.prefs.set_custom_shortcut("search_notes", "Ctrl+Alt+J")
    app.window.open_notebook(app.physics, app.lecture)
    QTest.keyClick(focused(), Key.Key_F, CTRL | SHIFT)
    assert app.window.current_page() is app.reader
    QTest.keyClick(focused(), Key.Key_J, CTRL | Qt.KeyboardModifier.AltModifier)
    assert app.window.current_page() is app.home


# Drawing


def test_a_long_row_is_cut_with_its_word_in_view(app: App) -> None:
    metrics = app.home.fontMetrics()
    text = "some words before " * 30 + "entropy" + " and some after" * 30
    start = text.index("entropy")
    shown, [(at, length)] = cut_line(text, ((start, 7),), metrics, 500)
    assert shown[at : at + length] == "entropy"
    assert shown.startswith("…") and shown.endswith("…")
    assert metrics.horizontalAdvance(shown) <= 500
    whole, places = cut_line("two\nlines", ((4, 5),), metrics, 500)
    assert whole == "two lines" and places == [(4, 5)]


def test_a_long_note_title_is_cut_beside_its_notebook(app: App) -> None:
    title = "A very long lecture title that goes on " * 12
    note = app.repo.create_note(app.ml, title.strip())
    app.repo.add_node(note.id, NodeType.BLOCK, "zygote")
    app.type_search("zygote")
    [card] = app.home.results.cards
    assert card.title_label.text().endswith("…") and card.title_label.toolTip() == title.strip()
    label = card.notebook_label
    assert label.isVisible() and label.geometry().right() <= card.width()
    assert card.title_label.geometry().right() < label.geometry().left()
    assert app.home.results.width() <= app.home.scroll_area.viewport().width()


def test_the_heading_is_backed_only_over_a_wallpaper() -> None:
    for tokens in THEMES.values():
        rule = "QPushButton#chipsClearFilters, QLabel#noteResultsHeading"
        assert rule in build_qss(tokens, glass=True) and rule not in build_qss(tokens)


def test_themes_repaint_the_rows(app: App) -> None:
    app.type_search("entropy")
    row = app.result(app.row)
    dark = row.grab().toImage()
    app.window.prefs.set(store.THEME, store.Theme.LIGHT)
    assert row.grab().toImage() != dark
