"""Task 8.9: Reschedule in the Workshop: Postpone and Bring forward. Real
clicks and keys, and where the focus ends up."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from notes_helper.core.flashcards import Grade, Memory
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.ui import shortcuts
from notes_helper.ui.side_rail import SETTINGS, WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import apply_theme
from notes_helper.ui.workshop.screen import (
    FORWARD_HEAD,
    NOT_MOVED_TEXT,
    NOTHING_COMING_TEXT,
    NOTHING_DUE_TEXT,
    NOTHING_LEARNT_TEXT,
    NOTHING_TO_MOVE_TIP,
    POSTPONE_HEAD,
)
from test_flashcards_review import CTRL, LEFT, App, app, click, focused

__all__ = ["app"]  # the fixture
Key = Qt.Key


def learnt(app: App, node_id: int, stability: float) -> Memory:
    """The card is due since yesterday, with ``stability``."""
    app.known(node_id, 9)
    memory = app.repo.card_memory(node_id)
    assert memory is not None
    app.repo.undo_review(node_id, None)
    memory = replace(memory, stability=stability)
    app.repo.record_review(node_id, Grade.EASY, memory)
    return memory


def stored(app: App, node_id: int) -> Memory:
    memory = app.repo.card_memory(node_id)
    assert memory is not None
    return memory


def due(app: App) -> set[int]:
    """The cards whose date has come."""
    return {
        c.node_id for c in app.repo.list_cards() if c.memory is not None and c.memory.due <= app.now
    }


def menu_texts(app: App) -> list[str]:
    menu = app.shop.reschedule_menu
    assert menu.isVisible()
    return [a.text() for a in menu.actions() if a.text() and not a.isSeparator()]


def choose(app: App, name: str) -> None:
    """Click ``name`` in the menu of Reschedule."""
    click(app.shop.reschedule_button)
    menu = app.shop.reschedule_menu
    action = next(a for a in menu.actions() if a.text().startswith(name))
    QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(action).center())
    assert not menu.isVisible()


def test_half_is_postponed_with_the_mouse_and_taken_back(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two", "Three", "Four", "New")
    before = {n: learnt(app, n, s) for n, s in zip(ids, (5, 80, 20, 40), strict=False)}
    app.open_workshop()
    click(app.shop.rows[0])
    assert app.shop.review_button.text() == "Review 5 due"
    click(app.shop.reschedule_button)
    assert app.shop.reschedule_button.property("lit") is True
    assert menu_texts(app) == [
        POSTPONE_HEAD,
        "A quarter (1)",
        "Half (2)",
        "All (4)",
        "1 new card stays due",
        FORWARD_HEAD,
        NOTHING_COMING_TEXT,
    ]
    app.shop.reschedule_menu.close()
    assert app.shop.reschedule_button.property("lit") is False

    choose(app, "Half")
    assert due(app) == {ids[0], ids[2]}  # the least stable ones
    assert app.shop.review_button.text() == "Review 3 due"
    assert app.shop.cards_page.due_count.due == 3
    assert app.shop.cards_page.rows[0].due.label.text() == "3 due"
    assert app.shop.reschedule_label.text() == "2 cards postponed, back 25 to 26 Dec"
    assert focused() is app.shop.reschedule_button
    for node_id, memory in before.items():  # only the dates moved
        now = stored(app, node_id)
        assert replace(now, due=memory.due) == memory
        assert len(app.repo.card_grades(node_id)) == 1

    click(app.shop.reschedule_undo)
    assert {n: stored(app, n) for n in before} == before
    assert app.shop.review_button.text() == "Review 5 due"
    assert not app.shop.reschedule_strip.isVisible()
    assert focused() is app.shop.reschedule_button


def test_with_only_the_keyboard(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    before = [learnt(app, n, 10 * (i + 1)) for i, n in enumerate(ids)]
    app.open_workshop()
    app.key(Key.Key_Return)  # the notebook's row
    assert focused() is app.shop.review_button
    app.key(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert focused() is app.shop.reschedule_button
    app.key(Key.Key_Return)
    menu = app.shop.reschedule_menu
    assert menu.isVisible()
    QTest.keyClick(menu, Key.Key_Escape)
    assert not menu.isVisible() and focused() is app.shop.reschedule_button
    assert due(app) == set(ids)

    app.key(Key.Key_Space)
    chosen = []
    for _ in range(3):  # the arrow keys pass over the lines that are only to read
        QTest.keyClick(menu, Key.Key_Down)
        action = menu.activeAction()
        chosen.append(action.text() if action is not None else "")
    if shortcuts.is_mac():  # a Mac's menu stops at its last line, others start again
        assert chosen == ["Half (1)", "All (2)", "All (2)"]
    else:
        assert chosen == ["Half (1)", "All (2)", "Half (1)"]
        QTest.keyClick(menu, Key.Key_Up)
    QTest.keyClick(menu, Key.Key_Return)
    assert due(app) == set()
    assert app.shop.review_button.text() == NOTHING_DUE_TEXT
    assert focused() is app.shop.reschedule_button  # they can be brought forward again
    app.key(Key.Key_Z, CTRL)
    assert [stored(app, n) for n in ids] == before
    assert focused() is app.shop.reschedule_button


def test_undo_goes_back_one_postpone_at_a_time(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two", "Three", "Four")
    for number, node_id in enumerate(ids):
        learnt(app, node_id, 10 + number)
    app.open_workshop()
    choose(app, "Half")
    choose(app, "Half")
    assert due(app) == {ids[0]}
    app.key(Key.Key_Z, CTRL)
    assert due(app) == set(ids[:2]) and app.shop.reschedule_strip.isVisible()
    app.key(Key.Key_Z, CTRL)
    assert due(app) == set(ids) and not app.shop.reschedule_strip.isVisible()


def test_it_covers_the_notebooks_on_screen(app: App) -> None:
    _, cells = app.cards("Biology", "Cells", "One")
    _, chips = app.cards("Computing", "Chips", "Two")
    learnt(app, cells[0], 10)
    learnt(app, chips[0], 20)
    app.open_workshop()
    click(next(r for r in app.shop.rows if r.notebook_id == app.books["Biology"]))
    choose(app, "All")
    assert due(app) == set(chips)
    click(app.shop.crumb_button)
    assert app.shop.reschedule_strip.isVisible()  # Undo is still there
    choose(app, "All")
    assert due(app) == set()
    assert not app.shop.review_button.isEnabled()
    texts = {r.notebook_id: r.due.label.text() for r in app.shop.rows}
    assert all(text.startswith("Next: 1 ") for text in texts.values())


def test_a_postponed_card_comes_back_on_its_day(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One")
    learnt(app, ids[0], 10)
    app.open_workshop()
    choose(app, "All")
    grades = app.repo.card_grades(ids[0])
    app.now += timedelta(days=1)
    app.open_workshop()
    assert app.shop.rows[0].due.label.text() == "1 due"
    click(app.shop.review_button)
    assert app.question() == "One" and app.repo.card_grades(ids[0]) == grades


def test_with_only_new_cards_the_button_says_why_it_is_grey(app: App) -> None:
    app.cards("Biology", "Cells", "One")
    app.open_workshop()
    button = app.shop.reschedule_button
    assert button.isVisible() and not button.isEnabled()
    assert button.toolTip() == NOTHING_TO_MOVE_TIP
    click(app.shop.tool_buttons[WorkshopTool.CONCEPT_MAPS])
    assert not button.isVisible()


def test_coming_cards_are_brought_forward_when_nothing_is_due(app: App) -> None:
    """A library where every card was learnt today."""
    _, ids = app.cards("Biology", "Cells", "One", "Two", "Three", "Four")
    before = []
    for node_id, days_ago in zip(ids, (7, 7, 5, 0), strict=True):  # Easy comes back after 8
        app.known(node_id, days_ago)
        before.append(stored(app, node_id))
    app.open_workshop()
    click(app.shop.rows[0])
    assert app.shop.review_button.text() == NOTHING_DUE_TEXT
    click(app.shop.reschedule_button)
    assert menu_texts(app) == [
        POSTPONE_HEAD,
        NOTHING_LEARNT_TEXT,
        FORWARD_HEAD,
        "Tomorrow (2)",
        "Next 3 days (3)",
    ]
    app.shop.reschedule_menu.close()
    choose(app, "Tomorrow")
    assert due(app) == set(ids[:2])
    assert app.shop.review_button.text() == "Review 2 due"
    assert app.shop.reschedule_label.text() == "2 cards brought forward to today"
    assert focused() is app.shop.reschedule_button
    for node_id, memory in zip(ids, before, strict=True):  # only the dates moved
        assert replace(stored(app, node_id), due=memory.due) == memory
        assert len(app.repo.card_grades(node_id)) == 1
    app.key(Key.Key_Z, CTRL)
    assert [stored(app, n) for n in ids] == before
    assert app.shop.review_button.text() == NOTHING_DUE_TEXT


def test_a_card_brought_forward_counts_in_its_review(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One")
    app.known(ids[0], 7)
    app.open_workshop()
    choose(app, "Tomorrow")
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_3)
    assert len(app.repo.card_grades(ids[0])) == 2
    assert stored(app, ids[0]).last_review == app.now


def test_undo_takes_back_a_mix_in_order(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    learnt(app, ids[0], 10)
    app.known(ids[1], 7)
    before = [stored(app, n) for n in ids]
    app.open_workshop()
    choose(app, "Tomorrow")
    choose(app, "All (2)")
    assert due(app) == set()
    app.key(Key.Key_Z, CTRL)
    assert due(app) == set(ids)
    assert app.shop.reschedule_label.text() == "1 card brought forward to today"
    app.key(Key.Key_Z, CTRL)
    assert [stored(app, n) for n in ids] == before


def test_no_cards_no_button(app: App) -> None:
    app.repo.create_notebook("Empty")
    app.open_workshop()
    assert not app.shop.reschedule_button.isVisible()


def test_undo_goes_when_a_review_starts_or_the_workshop_is_left(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    for node_id in ids:
        learnt(app, node_id, 10)
    app.open_workshop()
    choose(app, "Half")
    click(app.shop.tool_buttons[WorkshopTool.CONCEPT_MAPS])
    assert not app.shop.reschedule_strip.isVisible()
    app.key(Key.Key_Z, CTRL)  # not of this tool
    assert len(due(app)) == 1
    click(app.shop.tool_buttons[WorkshopTool.FLASHCARDS])
    assert app.shop.reschedule_strip.isVisible()
    click(app.shop.review_button)
    assert not app.shop.reschedule_button.isVisible() and not app.shop.reschedule_strip.isVisible()
    app.key(Key.Key_Escape)
    assert not app.shop.reschedule_strip.isVisible()

    app.key(Key.Key_Escape)
    choose(app, "All")
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(SETTINGS))
    click(rail.button(WORKSHOP))
    assert not app.shop.reschedule_strip.isVisible()


def test_postpone_from_the_end_of_a_review(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    for node_id in ids:
        learnt(app, node_id, 10)
    app.open_workshop()
    click(app.shop.rows[0])
    click(app.shop.review_button)
    app.key(Key.Key_Space)
    app.key(Key.Key_4)
    app.key(Key.Key_Escape)  # one card is left due, and what came of the review shows
    assert app.shop.review_left == 0
    choose(app, "All")
    assert not app.shop.reviewing and app.shop.cards_page.isVisible()
    assert due(app) == set() and focused() is app.shop.reschedule_button


def test_dates_that_cannot_be_stored_say_so(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    _, ids = app.cards("Biology", "Cells", "One")
    memory = learnt(app, ids[0], 10)
    app.open_workshop()

    def full(_: Mapping[int, datetime]) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(app.repo, "move_due", full)
        choose(app, "All")
    assert app.shop.reschedule_label.text() == NOT_MOVED_TEXT
    assert app.shop.reschedule_strip.isVisible() and not app.shop.reschedule_undo.isVisible()
    assert stored(app, ids[0]) == memory and focused() is app.shop.reschedule_button
    choose(app, "All")
    assert due(app) == set() and app.shop.reschedule_undo.isVisible()


@pytest.mark.parametrize("width", [960, 1280])
def test_the_strip_fits_beside_the_switch(app: App, qapp: QApplication, width: int) -> None:
    apply_theme(qapp, DARK)  # its font sizes
    _, ids = app.cards("Biology", "Cells", *[f"Question {n}" for n in range(12)])
    for node_id in ids:
        learnt(app, node_id, 10)
    app.window.resize(width, 800)
    app.open_workshop()
    choose(app, "All")
    QApplication.processEvents()
    shop, strip = app.shop, app.shop.reschedule_strip
    assert app.window.width() == width
    left = strip.mapTo(shop, strip.rect().topLeft()).x()
    assert left > shop.tool_switch.geometry().right()
    assert left + strip.width() <= shop.width() - 40
    full = "12 cards postponed, back 25 to 31 Dec"
    if width == 1280:
        assert shop.reschedule_label.text() == full
    else:
        assert shop.reschedule_label.text() == "12 cards postponed"
        assert shop.reschedule_label.toolTip() == full


def test_the_short_text_of_bring_forward(app: App, qapp: QApplication) -> None:
    apply_theme(qapp, DARK)  # its font sizes
    _, ids = app.cards("Biology", "Cells", *[f"Question {n}" for n in range(12)])
    for node_id in ids:
        app.known(node_id, 7)
    app.window.resize(960, 800)
    app.open_workshop()
    choose(app, "Tomorrow")
    QApplication.processEvents()
    assert app.window.width() == 960
    assert app.shop.reschedule_label.text() == "12 cards now due"
    assert app.shop.reschedule_label.toolTip() == "12 cards brought forward to today"
