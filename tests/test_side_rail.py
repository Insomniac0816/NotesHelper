"""The left rail (ui/side_rail.py): a narrow strip of icons."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.side_rail import NOTEBOOKS, RAIL_WIDTH, SETTINGS, WORKSHOP, SideRail


def test_rail_is_a_narrow_strip_of_icons(qtbot: QtBot) -> None:
    rail = SideRail()
    qtbot.addWidget(rail)
    rail.resize(200, 700)
    rail.show()
    qtbot.waitExposed(rail)
    assert rail.width() == RAIL_WIDTH == 60
    settings_tip = f"Settings ({tip_keys('settings')})"
    for key, name, tip in (
        (NOTEBOOKS, "Notebooks", "Notebooks"),
        (WORKSHOP, "Workshop", "Workshop"),
        (SETTINGS, "Settings", settings_tip),
    ):
        button = rail.button(key)
        assert button.toolTip() == tip and button.accessibleName() == name
        assert button.text() == ""  # icon only
        assert button.geometry().right() < RAIL_WIDTH
    with qtbot.waitSignal(rail.selected) as picked:
        QTest.mouseClick(rail.button(SETTINGS), Qt.MouseButton.LeftButton)
    assert picked.args == [SETTINGS]


def test_rail_knows_its_current_key(qtbot: QtBot) -> None:
    rail = SideRail()
    qtbot.addWidget(rail)
    assert rail.current() == NOTEBOOKS
    rail.set_current(SETTINGS)
    assert rail.current() == SETTINGS
