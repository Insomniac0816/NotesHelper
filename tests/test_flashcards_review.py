"""Task 8.8: flashcards in the Workshop: what is due, a review and a drill, and the way to a
card's note and back. Real clicks and keys, and where the focus ends up."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from random import Random

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.flashcards import DueCount, Grade, Rules, review
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.core.toolbar import set_card
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.breadcrumb import SEPARATOR
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import tip_text
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import apply_theme
from notes_helper.ui.workshop.cards_page import DueLabel
from notes_helper.ui.workshop.review_page import ReviewPage
from notes_helper.ui.workshop.screen import WorkshopScreen

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
NOW = datetime(2026, 12, 24, 4, 0, tzinfo=UTC)


@dataclass
class App:
    window: MainWindow
    repo: Repository
    now: datetime = NOW
    books: dict[str, int] = field(default_factory=dict)

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        return self.window.reader

    @property
    def shop(self) -> WorkshopScreen:
        assert self.window.workshop is not None
        return self.window.workshop

    @property
    def review(self) -> ReviewPage:
        return self.shop.review

    def cards(self, book: str, title: str, *questions: str) -> tuple[int, list[int]]:
        """A note in ``book`` with a card for each question: its id and the cards' node ids."""
        if book not in self.books:
            self.books[book] = self.repo.create_notebook(book).id
        note = self.repo.create_note(self.books[book], title)
        top = self.repo.add_node(note.id, NodeType.CHAPTER, title).id
        ids = []
        for text in questions:
            row = self.repo.add_node(note.id, NodeType.BLOCK, text, parent_id=top)
            self.repo.add_node(note.id, NodeType.LINE, f"Answer to {text}", parent_id=row.id)
            ids.append(row.id)
        tree = Tree.from_forest(self.repo.load_tree(note.id))
        for command in set_card(tree, ids, True):
            tree = command.apply(tree)
        self.repo.save_tree(note.id, tree)
        return note.id, ids

    def known(self, node_id: int, days_ago: int, grade: Grade = Grade.EASY) -> None:
        """The card was first graded ``days_ago`` days ago: Easy comes back after 8 days."""
        memory = review(None, grade, self.now - timedelta(days=days_ago))
        self.repo.record_review(node_id, grade, memory)

    def open_workshop(self) -> None:
        rail = self.window.side_rail
        assert rail is not None
        click(rail.button(WORKSHOP))
        assert self.window.current_page() is self.shop

    def question(self) -> str:
        rows = self.review.question_view.rows()
        assert len(rows) == 1 and rows[0].isVisible()
        return rows[0].text

    def answer(self) -> list[str]:
        """The rows of the answer, empty while it is hidden."""
        view = self.review.answer_view
        return [r.text for r in view.rows()] if view.isVisible() else []

    def key(self, key: Qt.Key, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
        QTest.keyClick(focused(), key, mods)


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def focused() -> QWidget:
    focus = QApplication.focusWidget()
    assert focus is not None
    return focus


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(window)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    made = App(window, repo)
    made.shop.clock = lambda: made.now
    yield made
    window.close()


def test_the_rows_say_what_is_due_and_what_comes_next(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two", "Three")
    app.known(ids[0], 9)  # due yesterday
    _, later = app.cards("Physics", "Force", "What is it?")
    app.known(later[0], 7)  # tomorrow
    app.repo.create_notebook("Maths")
    app.open_workshop()
    rows = {r.name_label.full_text(): r for r in app.shop.rows}
    texts = {n: (r.status_label.text(), r.due.label.text()) for n, r in rows.items()}
    assert texts["Biology"] == ("3 cards", "3 due")
    assert texts["Physics"] == ("1 card", "Next: 1 tomorrow")
    assert rows["Maths"].status_label.text() == "No cards yet"
    assert not rows["Maths"].due.isVisible()
    pill = rows["Biology"].due.label
    assert pill.height() < rows["Biology"].height() / 2 + 6
    click(rows["Biology"])
    assert app.shop.cards_page.summary_label.text() == "3 cards  ·  3 due, 2 of them new"
    assert app.shop.review_button.text() == "Review 3 due"
    assert focused() is app.shop.review_button


def test_a_label_that_turns_into_a_pill_gets_the_room_of_one(
    qtbot: QtBot, qapp: QApplication
) -> None:
    apply_theme(qapp, DARK)
    row = QPushButton()
    row.setObjectName("workshopRow")
    due = DueLabel(row)
    qtbot.addWidget(row)
    row.show()
    today = NOW.date()
    later = DueCount(3, 0, next_day=today + timedelta(days=1), next_count=3)

    def padding() -> int:
        text = due.label.fontMetrics().horizontalAdvance(due.label.text())
        return due.label.sizeHint().width() - text

    due.show_count(later, today)
    assert due.label.text() == "Next: 3 tomorrow" and padding() < 5
    due.show_count(DueCount(3, 3), today)
    assert due.label.text() == "3 due" and padding() >= 28
    due.show_count(later, today)
    assert padding() < 5


def test_a_notebook_without_cards_says_how_to_make_one(app: App) -> None:
    app.repo.create_notebook("Maths")
    app.open_workshop()
    assert not app.shop.review_button.isEnabled()
    click(app.shop.rows[0])
    assert app.shop.cards_page.empty.isVisible()
    assert app.shop.cards_page.empty.keys_label.text() == tip_text("Ctrl+Shift+D")
    assert not app.shop.review_button.isEnabled() and not app.shop.drill_button.isVisible()


def test_review_all_due_covers_every_notebook_most_overdue_first(app: App) -> None:
    _, bio = app.cards("Biology", "Cells", "B new", "B old")
    _, phy = app.cards("Physics", "Force", "P older", "P not due")
    app.known(bio[1], 10)
    app.known(phy[0], 20)
    app.known(phy[1], 1)
    app.open_workshop()
    click(app.shop.review_button)
    assert app.shop.name_label.full_text() == "All notebooks"
    assert not app.shop.tool_switch.isVisible() and app.review.bar.isVisible()
    assert app.review.left_label.text() == "3 cards left"
    asked = []
    while app.review.left:
        asked.append(app.question())
        app.key(Key.Key_Space)
        app.key(Key.Key_4)
    assert asked == ["P older", "B old", "B new"]
    assert app.review.path_label.full_text().split() == ["Biology", SEPARATOR, "Cells"]
    assert app.review.end_title.text() == "3 cards reviewed"
    assert focused() is app.review.done_button
    app.key(Key.Key_Return)
    assert app.shop.notebook_id is None and app.shop.rows_area.isVisible()
    assert focused() in app.shop.rows
    assert not app.shop.review_button.isEnabled()


def test_a_review_with_only_the_keyboard(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    app.key(Key.Key_Return)  # the notebook
    app.key(Key.Key_Return)  # Review 2 due
    review_ = app.review
    assert app.question() == "One" and app.answer() == []
    assert focused() is review_.show_button and not review_.open_button.isVisible()
    app.key(Key.Key_3)  # no grade before the answer shows
    assert app.repo.card_memory(ids[0]) is None and app.answer() == []
    app.key(Key.Key_Space)
    assert app.answer() == ["Answer to One"] and focused() is review_.card
    app.key(Key.Key_Space)  # a second press never grades
    app.key(Key.Key_Return)
    assert app.repo.card_memory(ids[0]) is None and app.question() == "One"
    when = review_.grade_buttons[Grade.EASY].when_label.text()
    app.key(Key.Key_4)
    memory = app.repo.card_memory(ids[0])
    assert memory is not None and (memory.due - app.now).days == int(when.split()[0])
    assert app.question() == "Two" and app.answer() == []
    assert focused() is review_.show_button


@pytest.mark.parametrize("grade", list(Grade))
def test_each_grade_button_sets_the_date_it_shows(app: App, grade: Grade) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.known(ids[0], 12)
    expected = review(app.repo.card_memory(ids[0]), grade, app.now)
    app.open_workshop()
    click(app.shop.review_button)
    click(app.review.show_button)
    click(app.review.grade_buttons[grade])
    assert app.repo.card_memory(ids[0]) == expected
    assert [g for _, g in app.repo.card_grades(ids[0])] == [Grade.EASY, grade]
    assert app.question() == "Two" and focused() is app.review.show_button


def test_a_missed_card_comes_back_in_the_same_review(app: App) -> None:
    app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    for key in (Key.Key_1, Key.Key_4):
        app.key(Key.Key_Space)
        app.key(key)
    assert app.question() == "One" and app.review.left_label.text() == "1 to repeat"
    app.key(Key.Key_Space)
    app.key(Key.Key_4)
    assert app.review.left == 0
    counts = {g: label.text() for g, label in app.review.count_labels.items()}
    assert counts == {Grade.MISSED: "1", Grade.HARD: "0", Grade.GOOD: "0", Grade.EASY: "1"}
    assert len(app.review.missed_rows) == 1


def test_undo_takes_a_grade_back(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.known(ids[0], 12)
    before = app.repo.card_memory(ids[0])
    app.open_workshop()
    click(app.shop.review_button)
    assert not app.review.undo_button.isEnabled()
    app.key(Key.Key_Space)
    app.key(Key.Key_1)
    app.key(Key.Key_Z, CTRL)
    assert app.repo.card_memory(ids[0]) == before and len(app.repo.card_grades(ids[0])) == 1
    assert app.question() == "One" and app.answer() == ["Answer to One"]
    assert focused() is app.review.card
    app.key(Key.Key_4)
    click(app.review.undo_button)
    assert app.repo.card_memory(ids[0]) == before and focused() is app.review.card


def test_escape_ends_and_keeps_what_was_graded(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.rows[0])
    app.key(Key.Key_Return)
    app.key(Key.Key_Escape)  # nothing graded: straight back
    assert not app.shop.reviewing and focused() is app.shop.review_button
    app.key(Key.Key_Return)
    app.key(Key.Key_Space)
    app.key(Key.Key_4)
    app.key(Key.Key_Escape)
    assert app.review.end_title.text() == "1 card reviewed"
    assert app.review.end_text.text() == "1 still due today"
    app.key(Key.Key_Escape)
    assert not app.shop.reviewing and app.repo.card_memory(ids[0]) is not None
    assert app.shop.review_button.text() == "Review 1 due" and app.shop.tool_switch.isVisible()


def test_a_drill_starts_at_once_and_moves_only_the_due_dates(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "Due", "Not due")
    app.known(ids[0], 9)
    app.known(ids[1], 1)
    not_due = app.repo.card_memory(ids[1])
    app.open_workshop()
    click(app.shop.rows[0])
    click(app.shop.drill_button)
    assert app.question() == "Due" and not app.review.practice_label.isVisible()
    app.key(Key.Key_Space)
    assert app.review.grade_buttons[Grade.GOOD].when_label.text()
    app.key(Key.Key_3)
    assert app.question() == "Not due" and app.review.practice_label.isVisible()
    app.key(Key.Key_Space)
    assert app.review.note_label.text() == "Not due until 31 Dec. This answer moves no dates."
    assert not app.review.grade_buttons[Grade.GOOD].when_label.isVisible()
    app.key(Key.Key_3)
    assert app.review.left == 0 and app.repo.card_memory(ids[1]) == not_due
    assert len(app.repo.card_grades(ids[1])) == 1 and len(app.repo.card_grades(ids[0])) == 2


def test_the_setting_makes_a_drill_count(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "Not due")
    app.known(ids[0], 1)
    app.shop._prefs.set(store.DRILLS_COUNT, True)
    app.open_workshop()
    click(app.shop.rows[0])
    assert not app.shop.review_button.isEnabled()
    drill = app.shop.cards_page.rows[0].drill_button
    assert focused() is drill
    app.key(Key.Key_Return)
    assert not app.review.practice_label.isVisible()
    app.key(Key.Key_Space)
    app.key(Key.Key_3)
    assert len(app.repo.card_grades(ids[0])) == 2


def test_the_switch_is_in_settings_and_off_at_first(app: App) -> None:
    app.window.open_settings()
    page = app.window.settings_screen
    assert page is not None
    switch = page.kit.controls[store.DRILLS_COUNT.key]
    assert not app.shop._prefs.get(store.DRILLS_COUNT)
    page.show_category("flashcards")
    QTest.mouseClick(switch, LEFT)
    assert app.shop._prefs.get(store.DRILLS_COUNT) is True


def test_new_cards_and_reviews_a_day_limit_what_is_due(app: App) -> None:
    """Task 8.18: picked in Settings with the keyboard, shown the next time the Workshop is."""
    _, new = app.cards("Biology", "Cells", *(f"New {n}" for n in range(8)))
    _, old = app.cards("Biology", "Plants", *(f"Old {n}" for n in range(3)))
    for days, node_id in enumerate(old, 9):
        app.known(node_id, days)
    app.open_workshop()
    assert app.shop.rows[0].due.label.text() == "11 due"
    app.window.open_settings()
    page = app.window.settings_screen
    assert page is not None
    page.show_category("flashcards")
    combo = page.kit.controls[store.NEW_CARDS.key]
    assert isinstance(combo, QComboBox) and combo.currentText() == "20 cards"
    combo.setFocus()
    for _ in range(3):
        QTest.keyClick(combo, Key.Key_Up)
    assert app.shop._prefs.get(store.NEW_CARDS) == 5
    app.open_workshop()
    assert app.shop.rows[0].due.label.text() == "8 due"
    app.shop._prefs.set(store.REVIEWS, 20)
    app.shop._prefs.set(store.NEW_CARDS, 10)
    app.window.open_settings()
    app.open_workshop()
    assert app.shop.rows[0].due.label.text() == "11 due"
    assert len(new) == 8


def test_the_grade_dates_can_be_hidden_and_follow_the_other_rules(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    for node_id in ids:
        app.known(node_id, 200)
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    easy = app.review.grade_buttons[Grade.EASY].when_label
    assert easy.isVisible() and easy.text().endswith(("months", "year", "years"))
    prefs = app.shop._prefs
    prefs.set(store.LONGEST_WAIT, 30)  # in the middle of a review: from the card shown next
    app.window.open_settings()
    app.open_workshop()
    assert easy.text() == "1 month"
    prefs.set(store.GRADE_DATES, False)
    app.window.open_settings()
    app.open_workshop()
    assert app.review.answer_shown and not easy.isVisible()
    first = app.review.session.current if app.review.session is not None else None
    assert first is not None
    app.key(Key.Key_4)
    memory = app.repo.card_memory(first.node_id)
    assert memory is not None and memory.due == app.now + timedelta(days=30)


def test_remembering_better_brings_cards_back_sooner(app: App) -> None:
    app.shop._prefs.set(store.CARD_RETENTION, 95)
    _, ids = app.cards("Biology", "Cells", "One")
    app.known(ids[0], 30)
    before = app.repo.card_memory(ids[0])
    assert before is not None
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_3)
    after = app.repo.card_memory(ids[0])
    assert after is not None and after.due < review(before, Grade.GOOD, app.now).due


def test_the_order_of_a_session_can_be_mixed(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", *(f"Card {n}" for n in range(12)))
    app.shop.rng = Random(1)
    app.open_workshop()
    click(app.shop.review_button)
    assert app.review.session is not None and app.review.session.node_ids == ids
    app.key(Key.Key_Escape)
    app.shop._prefs.set(store.CARD_ORDER, store.CardOrder.MIXED)
    click(app.shop.review_button)
    session = app.review.session
    assert session is not None and session.node_ids != ids and sorted(session.node_ids) == ids


def test_the_flashcard_settings_persist(app: App, tmp_path: Path) -> None:
    prefs = app.shop._prefs
    prefs.set(store.NEW_CARDS, 50)
    prefs.set(store.REVIEWS, 100)
    prefs.set(store.CARD_RETENTION, 85)
    prefs.set(store.LONGEST_WAIT, 90)
    prefs.set(store.GRADE_DATES, False)
    prefs.set(store.CARD_ORDER, store.CardOrder.MIXED)
    again = store.AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    assert store.flashcard_rules(again) == Rules(50, 100, 0.85, 90)
    assert again.get(store.GRADE_DATES) is False
    assert again.get(store.CARD_ORDER) is store.CardOrder.MIXED


def test_a_branch_or_a_note_is_drilled_from_the_note_and_leads_back(app: App) -> None:
    note, ids = app.cards("Biology", "Cells", "One", "Two")
    app.cards("Biology", "Plants", "Three")
    app.window.open_notebook(app.books["Biology"], note)
    app.reader.enter_edit_mode()
    app.reader.note_view.edit(ids[1], 3)
    assert app.reader.note_view.editor is not None
    QTest.keyClicks(app.reader.note_view.editor, "X")
    app.reader.cards.drill_branch(ids[1])  # the open edit is saved first
    assert app.window.current_page() is app.shop and app.question() == "TwoX"
    assert app.review.left == 1 and focused() is app.review.show_button
    app.key(Key.Key_Escape)
    click(app.shop.back_button)
    assert app.window.current_page() is app.reader and app.reader.note_id == note
    row = app.reader.note_view.row(ids[1])
    assert row is not None and row.text == "TwoX" and not app.reader.is_editing()
    app.reader.cards.drill_note()
    assert app.review.left == 2
    app.reader.cards.drill_notebook()
    assert app.review.left == 3


def test_a_drill_with_no_card_left_stays_in_the_note(app: App) -> None:
    note, ids = app.cards("Biology", "Cells", "One")
    app.window.open_notebook(app.books["Biology"], note)
    reader = app.reader
    assert reader.enter_edit_mode()
    reader.note_view.select_nodes([ids[0]])
    assert reader.cards.toggle_card()
    reader.cards.drill_branch(ids[0])
    assert app.window.current_page() is reader and not reader.is_editing()
    row = reader.note_view.row(ids[0])
    assert row is not None and not row.is_card
    assert reader.note_view.isAncestorOf(focused()) or focused() is reader.note_view


def test_a_drill_from_a_note_leaves_the_workshop_on_flashcards(app: App) -> None:
    note, _ = app.cards("Biology", "Cells", "One")
    app.open_workshop()
    app.shop.set_tool(WorkshopTool.CONCEPT_MAPS)
    app.window.open_notebook(app.books["Biology"], note)
    app.reader.cards.drill_note()
    app.key(Key.Key_Escape)
    assert app.shop.tool is WorkshopTool.FLASHCARDS
    assert app.shop.tool_buttons[WorkshopTool.FLASHCARDS].isChecked()
    assert app.shop.cards_page.isVisible()


def test_a_missed_card_opens_in_focus_mode_and_the_review_waits(app: App) -> None:
    note, ids = app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_O)  # not before the answer shows
    assert app.window.current_page() is app.shop
    app.key(Key.Key_Space)
    app.key(Key.Key_O)
    reader = app.reader
    assert app.window.current_page() is reader and reader.note_id == note
    assert reader.note_view.hoist == ids[0]
    row = reader.note_view.row(ids[0])
    assert row is not None and row.hasFocus()
    assert reader.review_notice.isVisible()
    assert reader.review_notice.label.text() == "Review paused, 2 cards left."
    click(reader.review_button)
    assert app.window.current_page() is app.shop and app.question() == "One"
    assert app.answer() == ["Answer to One"] and focused() is app.review.card
    app.key(Key.Key_1)
    app.key(Key.Key_Escape)
    click(app.review.missed_rows[0].open_button)
    assert reader.note_view.hoist == ids[0]
    assert reader.review_notice.label.text() == "Review finished."
    click(reader.review_button)
    assert app.review.end_page.isVisible() and focused() is app.review.done_button


def test_the_way_back_is_also_the_rail_and_the_strip_can_go(app: App) -> None:
    app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    click(app.review.open_button)
    click(app.reader.review_notice.dismiss_button)
    assert app.reader.note_view.isAncestorOf(focused())
    app.open_workshop()
    assert app.question() == "One" and app.answer()
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(NOTEBOOKS))
    app.open_workshop()
    assert app.question() == "One" and app.answer()
    click(rail.button(SETTINGS))
    app.window.leave_settings()
    assert app.question() == "One" and focused() is app.review.card


def test_cards_that_went_while_the_review_waited_are_left_out(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two", "Three")
    app.shop._prefs.set(store.CONFIRM_DELETE, False)
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_O)
    reader = app.reader
    reader.focus_mode.hoist(None)
    assert reader.cards.toggle_card([ids[0]]) and reader.enter_edit_mode()
    assert reader.editor is not None
    reader.note_view.select_nodes([ids[1]])
    assert reader.tools.drop_blocks() is not False
    assert reader.save_edits()
    app.open_workshop()
    assert app.question() == "Three" and app.review.left == 1 and app.answer() == []
    app.repo.delete_notebook(app.books["Biology"])
    app.window.show_notebooks()
    app.open_workshop()
    assert not app.shop.reviewing and app.window.current_page() is app.shop


def test_a_click_on_the_card_leaves_the_keys_working(app: App) -> None:
    app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    handle = app.window.windowHandle()
    for view in (app.review.question_view, app.review.answer_view):
        row = view.rows()[0]
        point = row.mapTo(app.window, QPoint(40, row.height() // 2))
        QTest.mouseClick(handle, LEFT, Qt.KeyboardModifier.NoModifier, point)
        assert focused() is app.review.card
    app.key(Key.Key_4)
    assert app.question() == "Two"


def test_getting_started_can_be_tried_and_is_never_due(app: App) -> None:
    app.window.open_getting_started()
    reader = app.reader
    guide = reader.notebook_id
    assert guide is not None and reader.note_id is not None
    tree = Tree.from_forest(app.repo.load_tree(reader.note_id))
    question = next(n.id for n in tree.walk() if tree.children(n.id))
    assert reader.cards.toggle_card([question])
    reader.cards.drill_branch(question)
    assert app.review.practice_label.isVisible()
    app.key(Key.Key_Space)
    app.key(Key.Key_3)
    assert app.repo.card_memory(question) is None
    click(app.review.done_button)
    assert app.window.current_page() is reader and reader.notebook_id == guide
    click(app.window.side_rail.button(NOTEBOOKS))  # type: ignore[union-attr]
    app.open_workshop()
    assert not app.shop.review_button.isEnabled()


def test_a_grade_that_cannot_be_stored_says_so_and_can_be_given_again(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)

    def full(*_: object) -> None:
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(app.repo, "record_review", full)
        app.key(Key.Key_3)
        assert "disk full" in app.review.note_label.text() and app.question() == "One"
        assert focused() is app.review.card
    app.key(Key.Key_4)
    assert app.repo.card_memory(ids[0]) is not None and app.question() == "Two"


@pytest.mark.parametrize("width", [960, 1280])
def test_nothing_overlaps_in_the_header(app: App, width: int) -> None:
    app.cards("A notebook with quite a long name for a header", "Cells", "One")
    app.window.resize(width, 800)
    app.open_workshop()

    def check() -> None:
        QApplication.processEvents()
        names = ("crumb_button", "name_label", "back_button", "drill_button")
        parts = [getattr(app.shop, n) for n in names]
        parts += [app.shop.reschedule_button, app.shop.review_button]
        parts += [app.review.undo_button, app.review.end_button]
        shown = [w.geometry() for w in parts if w.isVisible()]
        for left, right in pairwise(shown):
            assert left.right() < right.left()
        assert shown[-1].right() <= app.shop.width()

    click(app.shop.rows[0])
    check()
    click(app.shop.review_button)
    check()


def test_after_an_undo_that_fails_the_next_grade_goes_to_the_card_on_screen(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_3)
    before = app.repo.card_memory(ids[0])
    assert before is not None and app.question() == "Two"
    app.repo._conn.execute("PRAGMA query_only = 1")
    click(app.review.undo_button)
    app.repo._conn.execute("PRAGMA query_only = 0")
    assert "readonly" in app.review.note_label.text() and app.review.note_label.isVisible()
    assert app.question() == "Two" and app.review.undo_button.isEnabled()
    assert focused() is app.review.show_button
    app.key(Key.Key_Space)
    app.key(Key.Key_1)
    assert app.repo.card_memory(ids[0]) == before
    assert [g for _, g in app.repo.card_grades(ids[1])] == [Grade.MISSED]


def test_the_end_does_not_count_cards_of_getting_started(app: App) -> None:
    app.window.open_getting_started()
    reader = app.reader
    assert reader.note_id is not None
    tree = Tree.from_forest(app.repo.load_tree(reader.note_id))
    assert reader.cards.toggle_card([next(n.id for n in tree.walk() if tree.children(n.id))])
    app.cards("Biology", "Cells", "One")
    click(app.window.side_rail.button(NOTEBOOKS))  # type: ignore[union-attr]
    app.open_workshop()
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_4)
    assert "still due" not in app.review.end_text.text()
    assert app.review.end_text.text().startswith("Next: 1 card")
