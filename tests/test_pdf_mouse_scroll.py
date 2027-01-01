"""Moving round the PDF page with the mouse (task 6.14): Shift+wheel sideways, middle-click
autoscroll and middle-drag panning, in single-page and continuous views, with real input.
"""

from __future__ import annotations

import itertools

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.ui.reader.pdf_mouse import DEAD_ZONE, autoscroll_step, direction_cursor
from notes_helper.ui.reader.pdf_pane import PdfPane
from notes_helper.ui.reader.pdf_place import MAX_ZOOM, PdfMode, ScrollMode
from notes_helper.ui.settings import store
from test_original_pdf import _kept_pdf, _ready, _sharp
from test_reader_screen import Setup, _lecture, _open
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

MIDDLE = Qt.MouseButton.MiddleButton
LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def pane(setup: Setup, qtbot: QtBot) -> PdfPane:
    """The lecture's PDF in PDF only, one page at a time, zoomed in all the way, so the
    page scrolls both ways; scrolled to the middle and with the focus on the page."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _kept_pdf(setup, ids["note"])
    _open(setup, ids)
    _ready(qtbot, setup.reader)
    setup.reader.pdf.set_pdf_mode(PdfMode.PDF)
    pane = setup.reader.pdf_pane
    pane.set_zoom(MAX_ZOOM)
    _sharp(qtbot, setup.reader)
    _middle(pane)
    pane.focus_page()
    return pane


def _bars(pane: PdfPane) -> tuple[int, int]:
    return pane.area.horizontalScrollBar().value(), pane.area.verticalScrollBar().value()


def _middle(pane: PdfPane) -> None:
    for bar in (pane.area.horizontalScrollBar(), pane.area.verticalScrollBar()):
        assert bar.maximum() > 400  # room to scroll both ways
        bar.setValue(bar.maximum() // 2)


def _centre(pane: PdfPane) -> QPoint:
    return pane.area.viewport().rect().center()


def _wheel(pane: PdfPane, dy: int, mods: Qt.KeyboardModifier = NONE, dx: int = 0) -> None:
    viewport = pane.area.viewport()
    at = QPointF(_centre(pane))
    event = QWheelEvent(
        at,
        QPointF(viewport.mapToGlobal(at)),
        QPoint(0, 0),
        QPoint(dx, dy),
        Qt.MouseButton.NoButton,
        mods,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewport, event)  # where the wheel arrives


def _focused_on_page(pane: PdfPane) -> bool:
    return QApplication.focusWidget() is pane.area


def _drag(pane: PdfPane, by: QPoint, steps: int = 4) -> None:
    """Press the middle button at the centre, move ``by`` in ``steps``, keep holding."""
    viewport = pane.area.viewport()
    start = _centre(pane)
    QTest.mousePress(viewport, MIDDLE, NONE, start)
    for n in range(1, steps + 1):
        QTest.mouseMove(viewport, start + by * n / steps)


def _cursor(widget: QWidget) -> Qt.CursorShape:
    """The cursor shown over ``widget``. (Autoscroll follows the pointer itself, wherever it
    is: in Qt 6 ``QTest.mouseMove`` with no button held moves the real cursor and sends no
    event, so the tests step the autoscroll timer to let it look.)"""
    return widget.cursor().shape()


# Pure parts


def test_autoscroll_stands_still_near_the_anchor_and_speeds_up_with_distance() -> None:
    assert autoscroll_step(0) == 0
    assert autoscroll_step(DEAD_ZONE) == 0 and autoscroll_step(-DEAD_ZONE) == 0
    steps = [autoscroll_step(DEAD_ZONE + d) for d in (5, 40, 120, 300)]
    assert all(a < b for a, b in itertools.pairwise(steps))
    assert steps[1] - steps[0] < steps[2] - steps[1]  # faster than the distance alone
    assert autoscroll_step(-(DEAD_ZONE + 40)) == -steps[1]  # up and left too
    assert autoscroll_step(10_000) == autoscroll_step(20_000)  # capped


def test_the_cursor_shows_the_autoscroll_direction() -> None:
    assert direction_cursor(0, 0) is Qt.CursorShape.SizeAllCursor
    assert direction_cursor(0, 3) is Qt.CursorShape.SizeVerCursor
    assert direction_cursor(-3, 0) is Qt.CursorShape.SizeHorCursor
    assert direction_cursor(3, 3) is Qt.CursorShape.SizeFDiagCursor
    assert direction_cursor(-3, -3) is Qt.CursorShape.SizeFDiagCursor
    assert direction_cursor(3, -3) is Qt.CursorShape.SizeBDiagCursor


# Shift+wheel


def test_shift_wheel_scrolls_sideways_and_the_plain_wheel_down(pane: PdfPane) -> None:
    x, y = _bars(pane)
    _wheel(pane, -120)  # one notch down
    down = _bars(pane)[1] - y
    assert down > 0 and _bars(pane)[0] == x
    pane.area.verticalScrollBar().setValue(y)
    _wheel(pane, -120, SHIFT)
    assert _bars(pane) == (x + down, y)  # sideways, as far as a notch goes down
    _wheel(pane, 120, SHIFT)
    assert _bars(pane) == (x, y)
    _wheel(pane, 0, SHIFT, dx=-120)  # a system that turns Shift+wheel sideways itself
    assert _bars(pane) == (x + down, y)
    _wheel(pane, 0, NONE, dx=120)  # a trackpad's own sideways swipe, as before
    assert _bars(pane)[0] < x + down and _bars(pane)[1] == y
    assert _focused_on_page(pane)


def test_ctrl_wheel_still_zooms(pane: PdfPane) -> None:
    _wheel(pane, -120, Qt.KeyboardModifier.ControlModifier)
    assert pane.zoom < MAX_ZOOM


# Autoscroll


def test_a_quick_middle_click_starts_autoscroll_and_a_click_stops_it(pane: PdfPane) -> None:
    area, viewport = pane.area, pane.area.viewport()
    centre = _centre(pane)
    QTest.mouseClick(viewport, MIDDLE, NONE, centre)
    assert area.autoscrolling
    assert area.anchor.isVisible() and area.anchor_at == centre
    assert area.anchor.geometry().contains(centre)
    assert _focused_on_page(pane)
    start = _bars(pane)

    QTest.mouseMove(viewport, centre + QPoint(0, DEAD_ZONE - 2))  # in the dead zone
    for _ in range(10):
        area._autoscroll.timeout.emit()
    assert _bars(pane) == start
    assert _cursor(viewport) is Qt.CursorShape.SizeAllCursor

    QTest.mouseMove(viewport, centre + QPoint(0, 40))  # below: down, slowly
    for _ in range(10):
        area._autoscroll.timeout.emit()
    assert _cursor(viewport) is Qt.CursorShape.SizeVerCursor
    near = _bars(pane)[1] - start[1]
    assert near > 0 and _bars(pane)[0] == start[0]

    QTest.mouseMove(viewport, centre + QPoint(0, 160))  # farther: faster
    before = _bars(pane)[1]
    for _ in range(5):
        area._autoscroll.timeout.emit()
    assert _bars(pane)[1] - before > near  # more in 5 steps than near went in 10

    QTest.mouseMove(viewport, centre + QPoint(-120, -120))  # up and left: both axes
    x, y = _bars(pane)
    for _ in range(5):
        area._autoscroll.timeout.emit()
    assert _cursor(viewport) is Qt.CursorShape.SizeFDiagCursor
    assert _bars(pane)[0] < x and _bars(pane)[1] < y

    QTest.mouseClick(viewport, LEFT, NONE, centre)
    assert not area.autoscrolling and not area.anchor.isVisible()
    assert _cursor(viewport) is Qt.CursorShape.ArrowCursor
    assert _focused_on_page(pane)


def test_the_timer_drives_autoscroll(qtbot: QtBot, pane: PdfPane) -> None:
    viewport = pane.area.viewport()
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    QTest.mouseMove(viewport, _centre(pane) + QPoint(0, 80))
    y = _bars(pane)[1]
    qtbot.waitUntil(lambda: _bars(pane)[1] > y + 20, timeout=2_000)


def test_a_second_middle_click_or_esc_stops_autoscroll(pane: PdfPane) -> None:
    area, viewport = pane.area, pane.area.viewport()
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    assert area.autoscrolling
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    assert not area.autoscrolling  # stopped, not started again on the release
    assert _focused_on_page(pane)

    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    assert area.autoscrolling
    QTest.keyClick(area, Qt.Key.Key_Escape)
    assert not area.autoscrolling and not area.anchor.isVisible()
    assert _focused_on_page(pane)


def test_autoscroll_stops_when_the_focus_leaves_or_the_pane_hides(
    setup: Setup, pane: PdfPane
) -> None:
    area, viewport = pane.area, pane.area.viewport()
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    pane.page_box.setFocus()
    assert not area.autoscrolling

    pane.focus_page()
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    assert area.autoscrolling
    setup.reader.pdf.set_pdf_mode(PdfMode.NOTES)
    assert not area.autoscrolling and not area.anchor.isVisible()


# Drag to pan


def test_a_middle_drag_pans_one_to_one_and_stops_on_release(pane: PdfPane) -> None:
    area, viewport = pane.area, pane.area.viewport()
    x, y = _bars(pane)
    _drag(pane, QPoint(-60, -40))
    assert area.panning
    assert _bars(pane) == (x + 60, y + 40)  # the page follows the hand
    assert _cursor(viewport) is Qt.CursorShape.ClosedHandCursor
    QTest.mouseRelease(viewport, MIDDLE, NONE, _centre(pane) + QPoint(-60, -40))
    assert not area.panning and not area.autoscrolling  # a drag starts no autoscroll
    assert _cursor(viewport) is Qt.CursorShape.ArrowCursor
    assert _bars(pane) == (x + 60, y + 40)
    QTest.mouseMove(viewport, _centre(pane))
    assert _bars(pane) == (x + 60, y + 40)
    assert _focused_on_page(pane)


def test_with_drag_to_pan_off_a_drag_does_nothing(setup: Setup, pane: PdfPane) -> None:
    setup.reader.prefs.set(store.PDF_DRAG_PAN, False)
    area, viewport = pane.area, pane.area.viewport()
    start = _bars(pane)
    _drag(pane, QPoint(-60, -40))
    assert not area.panning and _bars(pane) == start
    assert _cursor(viewport) is Qt.CursorShape.ArrowCursor
    QTest.mouseRelease(viewport, MIDDLE, NONE, _centre(pane) + QPoint(-60, -40))
    assert not area.autoscrolling and _bars(pane) == start
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))  # a quick click still works
    assert area.autoscrolling
    QTest.mouseClick(viewport, MIDDLE, NONE, _centre(pane))
    setup.reader.prefs.set(store.PDF_DRAG_PAN, True)
    _drag(pane, QPoint(-60, 0))
    assert area.panning


def test_a_small_wobble_is_still_a_click(pane: PdfPane) -> None:
    viewport = pane.area.viewport()
    start = _bars(pane)
    wobble = max(QApplication.startDragDistance() // 2 - 1, 1)
    _drag(pane, QPoint(wobble, 0), steps=1)
    assert _bars(pane) == start
    QTest.mouseRelease(viewport, MIDDLE, NONE, _centre(pane) + QPoint(wobble, 0))
    assert pane.area.autoscrolling


def test_a_single_page_stops_at_its_edge(pane: PdfPane) -> None:
    page = pane.page
    bar = pane.area.verticalScrollBar()
    bar.setValue(bar.maximum() - 20)
    _drag(pane, QPoint(0, -200))
    QTest.mouseRelease(pane.area.viewport(), MIDDLE, NONE, _centre(pane) + QPoint(0, -200))
    assert bar.value() == bar.maximum() and pane.page == page  # no page flip

    QTest.mouseClick(pane.area.viewport(), MIDDLE, NONE, _centre(pane))
    QTest.mouseMove(pane.area.viewport(), _centre(pane) + QPoint(0, 200))
    for _ in range(20):
        pane.area._autoscroll.timeout.emit()
    assert bar.value() == bar.maximum() and pane.page == page


def test_panning_works_in_continuous_view(qtbot: QtBot, setup: Setup, pane: PdfPane) -> None:
    QTest.mouseClick(pane.scroll_button, LEFT)
    assert pane.scroll_mode is ScrollMode.CONTINUOUS
    qtbot.wait(50)
    pane.focus_page()
    bar = pane.area.verticalScrollBar()
    bar.setValue(0)
    _drag(pane, QPoint(0, -120))
    assert bar.value() == 120
    QTest.mouseRelease(pane.area.viewport(), MIDDLE, NONE, _centre(pane) + QPoint(0, -120))
    QTest.mouseClick(pane.area.viewport(), MIDDLE, NONE, _centre(pane))
    QTest.mouseMove(pane.area.viewport(), _centre(pane) + QPoint(0, 200))
    for _ in range(20):
        pane.area._autoscroll.timeout.emit()
    assert bar.value() > 120
    QTest.keyClick(pane.area, Qt.Key.Key_Escape)
    assert _focused_on_page(pane)
