"""Temporary (task 9.20): is What's new still drawn twice once the page has settled?"""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

import test_settings_v11 as s
from test_settings_v11 import app as app


@pytest.mark.parametrize("wait", [0, 50, 300, 1000])
def test_settled(qtbot, app, wait):
    screen = s._open(app)
    screen.show_category("about")
    if wait:
        qtbot.wait(wait)
    panel, page = screen.version_row.details, screen.page_scroll.widget()
    for turn in range(3):  # open, close, open again
        spy, before = s._PaintSpy(panel, screen), page.height()
        QTest.mouseClick(screen.changelog_button, Qt.MouseButton.LeftButton)
        clicked = page.height()
        qtbot.wait(200)
        final = panel.mapTo(screen, QPoint(0, 0))
        print("MEASURE wait", wait, "turn", turn, "height", before, clicked, page.height(),
              "painted at", sorted({p.y() for p in spy.places}), "final", final.y(), flush=True)
        panel.removeEventFilter(spy)
