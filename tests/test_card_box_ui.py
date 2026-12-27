"""Task 9.12: the Card box in the Workshop. Real clicks and keys, and where the focus ends
up."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from time import perf_counter

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QContextMenuEvent, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.card_box import Show, Sort
from notes_helper.core.flashcards import Grade, Memory, Phase, local_day
from notes_helper.core.model import NodeType, Style
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.ui.side_rail import SETTINGS
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import apply_theme
from notes_helper.ui.workshop.box_page import (
    NO_DATE_TIP,
    PAUSE_TEXT,
    RESUME_TEXT,
    BoxPage,
)
from notes_helper.ui.workshop.day_picker import DayPicker
from notes_helper.ui.workshop.screen import BOX_TEXT, NOT_STORED_TEXT
from test_flashcards_review import CTRL, LEFT, App, app, click, focused

__all__ = ["app"]  # the fixture
Key = Qt.Key


def due_in(app: App, node_id: int, days: int, stability: float = 20, missed: int = 0) -> None:
    then = app.now - timedelta(days=9)
    due = app.now + timedelta(days=days)
    memory = Memory(Phase.REVIEW, None, stability, 5.0, due, then, then, missed)
    app.repo.record_review(node_id, Grade.GOOD, memory)


def library(app: App) -> dict[str, int]:
    """Two notebooks: Biology with a late, a coming (in 12 days, twice) and a new card, and
    Maths with one coming in 12 days and one tomorrow."""
    _, (a, b, c, d) = app.cards("Biology", "Cells", "Late one", "Coming", "Coming too", "Fresh")
    _, (e, f) = app.cards("Maths", "Sets", "Union", "Subset")
    for node_id, days, stability, missed in (
        (a, -2, 5, 3),
        (b, 12, 30, 0),
        (c, 12, 9, 1),
        (e, 12, 80, 0),
        (f, 1, 2, 2),
    ):
        due_in(app, node_id, days, stability, missed)
    return {"late": a, "coming": b, "too": c, "fresh": d, "union": e, "subset": f}


def open_box(app: App) -> BoxPage:
    if app.window.current_page() is not app.shop:
        app.open_workshop()
    click(app.shop.box_button)
    return box(app)


def box(app: App) -> BoxPage:
    page = app.shop.box_page
    assert page is not None and page.isVisible()
    return page


def texts(page: BoxPage) -> list[str]:
    return [c.text for c in page.list.cards]


def chosen(page: BoxPage) -> list[str]:
    return [c.text for c in page.list.chosen()]


def totals(page: BoxPage) -> dict[int, int]:
    return {n: bar.total for n, bar in enumerate(page.graph.bars) if bar.total}


def click_row(page: BoxPage, n: int, mods: Qt.KeyboardModifier | None = None) -> None:
    spot = page.list.visualRect(page.list.model_.index(n, 0)).center()
    QTest.mouseClick(page.list.viewport(), LEFT, mods or Qt.KeyboardModifier.NoModifier, spot)


def click_bar(page: BoxPage, n: int) -> None:
    QTest.mouseClick(page.graph, LEFT, pos=page.graph.slot(n).center().toPoint())


def day_of(app: App, node_id: int) -> date:
    memory = app.repo.card_memory(node_id)
    assert memory is not None
    return local_day(memory.due)


def picker(page: BoxPage) -> DayPicker:
    assert page.picker is not None and page.picker.isVisible()
    return page.picker


def test_it_opens_on_the_card_due_first(app: App) -> None:
    library(app)
    page = open_box(app)
    assert focused() is page.list
    assert texts(page) == ["Late one", "Subset", "Union", "Coming", "Coming too", "Fresh"] or (
        texts(page) == ["Late one", "Subset", "Coming", "Coming too", "Union", "Fresh"]
    )
    assert chosen(page) == ["Late one"]
    assert totals(page) == {0: 1, 1: 1, 12: 3}
    assert {s.name for s in page.graph.series} == {"Biology", "Maths"}
    assert page.count_label.full_text() == "1 of 6 cards selected"
    assert not app.shop.review_button.isVisible() and not app.shop.drill_button.isVisible()


def test_from_a_notebook_it_shows_that_notebook_and_escape_goes_back(app: App) -> None:
    library(app)
    app.open_workshop()
    app.shop.show_notebook(app.books["Maths"])
    page = open_box(app)
    assert texts(page) == ["Subset", "Union"]
    assert totals(page) == {1: 1, 12: 1}
    app.key(Key.Key_Escape)
    assert app.shop.notebook_id == app.books["Maths"]
    assert app.shop.pages.currentWidget() is app.shop.cards_page
    assert focused() is app.shop.box_button


def test_the_tab_and_the_crumb_lead_out_of_it(app: App) -> None:
    library(app)
    open_box(app)
    click(app.shop.tool_buttons[WorkshopTool.FLASHCARDS])
    assert not app.shop.box_open and app.shop.review_button.isVisible()
    open_box(app)
    click(app.shop.crumb_button)
    assert not app.shop.box_open
    assert app.shop.pages.currentWidget() is app.shop.rows_area


def test_no_cards_no_button(app: App) -> None:
    app.repo.create_notebook("Empty")
    app.open_workshop()
    assert not app.shop.box_button.isVisible()


def test_filters_change_the_graph_and_search_only_the_list(app: App) -> None:
    library(app)
    page = open_box(app)
    page.book_filter.setFocus()
    maths = page.book_filter.findData(app.books["Maths"])
    colour = next(s.colour for s in page.graph.series if s.name == "Maths")
    page.book_filter.setCurrentIndex(maths)
    assert texts(page) == ["Subset", "Union"] and totals(page) == {1: 1, 12: 1}
    assert [s.colour for s in page.graph.series] == [colour]  # it keeps its colour
    page.book_filter.setCurrentIndex(0)
    click(page.search)
    QTest.keyClicks(page.search, "coming")
    assert texts(page) == ["Coming", "Coming too"]
    assert totals(page) == {0: 1, 1: 1, 12: 3}
    QTest.keyClicks(page.search, "zzz")
    assert page.clear_button.isVisible()
    click(page.clear_button)
    assert len(texts(page)) == 6 and focused() is page.list
    page.show_filter.setCurrentIndex(page.show_filter.findData(Show.NEW))
    assert texts(page) == ["Fresh"]


def test_the_columns_sort_and_turn_round(app: App) -> None:
    library(app)
    page = open_box(app)
    click(page.header.buttons[Sort.MISSED])
    assert texts(page)[:3] == ["Late one", "Subset", "Coming too"]
    assert chosen(page) == ["Late one"]
    page.header.buttons[Sort.STABILITY].setFocus()
    app.key(Key.Key_Return)
    assert texts(page)[:2] == ["Subset", "Late one"] and texts(page)[-1] == "Fresh"
    app.key(Key.Key_Return)
    assert texts(page)[0] == "Union" and texts(page)[-1] == "Fresh"


def test_a_bar_lists_its_cards_and_a_whole_day_moves_with_undo(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    click_bar(page, 12)
    day = {"Coming", "Coming too", "Union"}
    assert set(texts(page)) == set(chosen(page)) == day
    assert page.day_button.isVisible() and page.day_button.text().strip() == "5 Jan"
    click(page.move_button)
    pop = picker(page)
    assert focused() is pop.grid
    assert pop.grid.at == local_day(app.now) + timedelta(days=12)
    QTest.keyClick(pop.grid, Key.Key_Right)
    QTest.keyClick(pop.grid, Key.Key_Return)
    after = local_day(app.now) + timedelta(days=13)
    assert {day_of(app, ids[n]) for n in ("coming", "too", "union")} == {after}
    assert totals(page) == {0: 1, 1: 1, 13: 3}
    assert app.shop.reschedule_label.text() == "3 cards moved to 6 Jan"
    assert set(chosen(page)) == day and len(texts(page)) == 6  # the day is let go
    assert focused() is page.list
    app.key(Key.Key_Z, CTRL)
    assert totals(page) == {0: 1, 1: 1, 12: 3}
    assert focused() is page.list


def test_a_bar_with_the_keyboard(app: App) -> None:
    library(app)
    page = open_box(app)
    page.graph.setFocus()
    for _ in range(12):
        app.key(Key.Key_Right)
    assert page.graph.readout.isVisible()
    assert page.graph.readout.title == "Tue 5 Jan  ·  3 cards"
    assert {(name, n) for name, n, _ in page.graph.readout.lines} == {("Biology", 2), ("Maths", 1)}
    app.key(Key.Key_Return)
    assert len(texts(page)) == 3 and focused() is page.graph
    assert not page.graph.readout.isVisible()
    app.key(Key.Key_Left)
    assert page.graph.readout.isVisible()
    app.key(Key.Key_Right)
    app.key(Key.Key_Escape)
    assert len(texts(page)) == 6 and app.shop.box_open
    app.key(Key.Key_Home)
    app.key(Key.Key_Right)
    app.key(Key.Key_Right)
    app.key(Key.Key_Return)  # a day with no cards
    assert len(texts(page)) == 6


def test_the_details_of_a_day_go_when_the_mouse_leaves(app: App) -> None:
    library(app)
    page = open_box(app)
    graph = page.graph
    QTest.mouseMove(graph, graph.slot(12).center().toPoint())
    QTest.qWait(20)
    assert graph.readout.isVisible()
    click_bar(page, 12)
    QTest.mouseMove(page.search)
    QApplication.sendEvent(graph, QEvent(QEvent.Type.Leave))  # off screen Qt may not send it
    assert focused() is graph and graph.chosen == 12
    assert not graph.readout.isVisible()  # the day stays picked, its details do not cover
    page.graph_switch.button("weeks").setFocus()
    app.key(Key.Key_Tab)
    assert focused() is graph and graph.readout.isVisible()


def test_the_chip_lets_the_day_go(app: App) -> None:
    library(app)
    page = open_box(app)
    click_bar(page, 0)
    assert texts(page) == ["Late one"]
    click(page.day_button)
    assert len(texts(page)) == 6
    assert not page.day_button.isVisible() and focused() is page.list


def test_one_card_moves_with_the_mouse(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    click_row(page, texts(page).index("Union"))
    click(page.move_button)
    pop = picker(page)
    assert not pop.spread_button.isVisible()  # one card has nothing to spread
    click(pop.quick[1])
    assert day_of(app, ids["union"]) == local_day(app.now) + timedelta(days=1)
    assert chosen(page) == ["Union"] and focused() is page.list
    click(page.move_button)
    pop = picker(page)
    day = local_day(app.now) + timedelta(days=5)
    if day.month != pop.grid.month.month:
        click(pop.later)
    QTest.mouseClick(pop.grid, LEFT, pos=pop.grid.rect_of(day).center())
    assert day_of(app, ids["union"]) == day


def test_a_day_is_spread(app: App) -> None:
    library(app)
    page = open_box(app)
    click_bar(page, 12)
    click(page.move_button)
    pop = picker(page)
    assert pop.spread_button.text() == "Spread over 7 days from 5 Jan"
    click(pop.spread_button)
    assert totals(page) == {0: 1, 1: 1, 12: 1, 13: 1, 14: 1}
    assert app.shop.reschedule_label.text() == "3 cards spread, 5 to 11 Jan"
    click(app.shop.reschedule_undo)
    assert totals(page) == {0: 1, 1: 1, 12: 3}
    assert focused() is page.list


def test_the_picker_closes_with_escape_and_the_focus_is_back(app: App, qtbot: QtBot) -> None:
    library(app)
    page = open_box(app)
    page.move_button.setFocus()
    app.key(Key.Key_Return)
    QTest.keyClick(picker(page).grid, Key.Key_Escape)
    qtbot.waitUntil(lambda: page.picker is None)
    assert app.shop.box_open
    qtbot.waitUntil(lambda: QApplication.focusWidget() is page.move_button)


def test_a_new_card_has_no_day_to_move(app: App) -> None:
    library(app)
    page = open_box(app)
    click_row(page, 5)
    assert chosen(page) == ["Fresh"]
    assert not page.move_button.isEnabled() and page.move_button.toolTip() == NO_DATE_TIP
    assert not page.new_button.isEnabled()
    app.key(Key.Key_A, CTRL)
    assert len(chosen(page)) == 6 and page.move_button.isEnabled()
    assert not page.open_button.isVisible()
    click(page.move_button)
    assert picker(page).title_label.text() == "Move 5 cards to"
    assert picker(page).stay_label.isVisible()


def test_pause_and_resume(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    assert page.pause_button.text() == PAUSE_TEXT
    click(page.pause_button)
    assert ids["late"] not in {c.node_id for c in app.repo.list_cards()}
    assert totals(page) == {1: 1, 12: 3}
    assert chosen(page) == ["Late one"] and focused() is page.list
    assert page.pause_button.text() == RESUME_TEXT and not page.move_button.isEnabled()
    app.key(Key.Key_Z, CTRL)
    assert totals(page) == {0: 1, 1: 1, 12: 3}
    app.key(Key.Key_Z, CTRL)  # nothing left to take back
    assert app.shop.box_open


def test_a_notebook_with_only_paused_cards_can_be_resumed(app: App) -> None:
    _, ids = app.cards("Biology", "Cells", "One", "Two")
    app.repo.pause_cards(ids, True)
    app.open_workshop()
    row = app.shop.rows[0]
    assert row.status_label.text() == "2 cards paused"
    app.shop.show_notebook(app.books["Biology"])
    assert app.shop.box_button.isVisible()
    assert "2 paused" in app.shop.cards_page.summary_label.text()
    page = open_box(app)
    app.key(Key.Key_A, CTRL)
    click(page.pause_button)
    assert len(app.repo.list_cards()) == 2


def test_start_again_as_new_and_back(app: App) -> None:
    ids = library(app)
    before = app.repo.card_memory(ids["late"])
    page = open_box(app)
    click(page.new_button)
    assert app.repo.card_memory(ids["late"]) is None
    assert chosen(page) == ["Late one"] and focused() is page.list
    click(app.shop.reschedule_undo)
    assert app.repo.card_memory(ids["late"]) == before


def test_a_mix_is_taken_back_in_order(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    before = app.repo.card_memory(ids["late"])
    click(page.move_button)
    click(picker(page).quick[2])
    moved = app.repo.card_memory(ids["late"])
    click(page.pause_button)
    app.key(Key.Key_Z, CTRL)
    assert app.repo.card_memory(ids["late"]) == moved
    app.key(Key.Key_Z, CTRL)
    assert app.repo.card_memory(ids["late"]) == before


def test_the_menu_of_a_card(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, QPoint(), QPoint())
    QApplication.sendEvent(page.list, event)
    assert page.menu.isVisible()
    assert [a.text() for a in page.menu.actions()] == [
        "Open in note",
        "Move to day…",
        "Pause",
        "Start again as new",
    ]
    pause = page.menu.actions()[2]
    QTest.mouseClick(page.menu, LEFT, pos=page.menu.actionGeometry(pause).center())
    assert ids["late"] not in {c.node_id for c in app.repo.list_cards()}
    assert focused() is page.list


@pytest.mark.parametrize("mouse", [False, True])
def test_a_card_opens_in_its_note_and_back(app: App, mouse: bool) -> None:
    ids = library(app)
    page = open_box(app)
    page.book_filter.setCurrentIndex(page.book_filter.findData(app.books["Maths"]))
    n = texts(page).index("Union")
    click_row(page, n)
    if mouse:
        spot = page.list.visualRect(page.list.model_.index(n, 0)).center()
        QTest.mouseDClick(page.list.viewport(), LEFT, pos=spot)
    else:
        app.key(Key.Key_Return)
    assert app.window.current_page() is app.reader
    row = app.reader.note_view.current_row
    assert row is not None and row.node_id == ids["union"]
    assert app.reader.box_notice.isVisible()
    click(app.reader.box_button)
    page = box(app)
    assert texts(page) == ["Subset", "Union"] and chosen(page) == ["Union"]
    assert focused() is page.list
    app.key(Key.Key_Return)
    app.window.open_notebook(app.books["Biology"])
    assert not app.reader.box_notice.isVisible()


def test_settings_returns_to_it(app: App) -> None:
    library(app)
    page = open_box(app)
    rail = app.window.side_rail
    assert rail is not None
    click_row(page, 1)
    click(rail.button(SETTINGS))
    click(rail.button(SETTINGS))
    assert chosen(box(app)) == ["Subset"]


def test_reschedule_moves_what_the_box_shows(app: App) -> None:
    ids = library(app)
    page = open_box(app)
    page.book_filter.setCurrentIndex(page.book_filter.findData(app.books["Maths"]))
    app.shop.bring_forward(1)
    assert day_of(app, ids["subset"]) == local_day(app.now)
    assert totals(page) == {0: 1, 12: 1}
    assert day_of(app, ids["coming"]) != local_day(app.now)


def test_a_failed_write_says_so(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    library(app)
    page = open_box(app)

    def full(*_: object) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(app.repo, "pause_cards", full)
    click(page.pause_button)
    assert app.shop.reschedule_label.text() == NOT_STORED_TEXT
    assert page.pause_button.text() == PAUSE_TEXT


@pytest.mark.parametrize("size", [(960, 600), (1280, 800)])
def test_everything_fits(app: App, qapp: QApplication, size: tuple[int, int]) -> None:
    before = qapp.font(), qapp.styleSheet()
    try:
        qapp.setFont(QFont("Segoe UI", 9))
        apply_theme(qapp, DARK)
        library(app)
        app.window.resize(*size)
        app.open_workshop()
        app.shop.show_notebook(app.books["Biology"])
        button = app.shop.box_button
        assert button.text() == ("" if size[0] < 1000 else BOX_TEXT)
        assert BOX_TEXT in button.toolTip() or button.text()
        page = open_box(app)
        click_bar(page, 12)
        QTest.qWait(20)
        assert app.window.width() == size[0]
        assert app.window.height() <= size[1]  # lower where the screen is (a Mac on GitHub)
        parts: list[QWidget] = [page.search, page.book_filter, page.note_filter]
        parts += [page.show_filter, page.day_button, page.move_button, page.new_button]
        for part in parts:
            right = part.mapTo(page, QPoint(part.width(), part.height()))
            assert right.x() <= page.width() and right.y() <= page.height()
            assert part.width() >= part.minimumSizeHint().width() or part in parts[:4]
        assert page.list.height() >= 2 * 40
    finally:
        qapp.setFont(before[0])
        qapp.setStyleSheet(before[1])


def test_more_than_seven_notebooks_share_grey(app: App) -> None:
    for n in range(10):
        _, (node_id,) = app.cards(f"Book {n}", "Note", f"Question {n}")
        due_in(app, node_id, 1)
    page = open_box(app)
    assert len(page.graph.series) == 8
    assert page.graph.series[-1].name == "3 other notebooks"
    assert page.graph.series[-1].colour is None
    QTest.mouseMove(page.graph, page.graph.slot(1).center().toPoint())
    page.graph._hover(1)
    assert page.graph.readout.lines[-1][1] == 3
    assert page.rect().contains(page.graph.readout.geometry().topLeft())


def test_six_thousand_cards_open_without_a_freeze(app: App) -> None:
    """The time is only a wide limit here: ``tools/perf_start.py`` measures it."""
    note = app.repo.create_note(app.repo.create_notebook("Big").id, "Many").id
    app.books["Big"] = 1
    with app.repo.transaction():
        for n in range(6000):
            row = app.repo.add_node(note, NodeType.BLOCK, f"Question {n}", style=Style(card=True))
            app.repo.add_node(note, NodeType.LINE, "Answer", parent_id=row.id)
            if n % 3:
                due_in(app, row.id, n % 60, stability=n % 90 + 1)
    app.open_workshop()
    start = perf_counter()
    click(app.shop.box_button)
    QApplication.processEvents()
    opened = perf_counter() - start
    page = box(app)
    assert len(page.list.cards) == 6000
    start = perf_counter()
    app.key(Key.Key_A, CTRL)
    QTest.keyClicks(page.search, "59")
    searched = perf_counter() - start
    print(f"opened {opened * 1000:.0f} ms, select all and two letters {searched * 1000:.0f} ms")
    assert opened < 2 and searched < 2
