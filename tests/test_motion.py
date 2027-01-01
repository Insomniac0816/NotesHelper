"""Interface animations (task 7.8, ``ui/motion.py`` and ``ui/icon_motion.py``).

Checks the "Done when" list: each animation plays on Full and ends in the right state, and
a key pressed while it runs acts at once on the finished state, with the focus already in
place; Reduced keeps only fades and the glow; Off (and every other test, see conftest)
has no motion; Follow system reads the system setting; Play animations is renamed "Play
animated pictures" with its key unchanged. Also: the animated icons.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRectF, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from notes_helper.core.library import NotebookSort
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import ANIMATIONS, INTERFACE_MOTION, Motion
from notes_helper.db import Repository, connect
from notes_helper.ui import motion
from notes_helper.ui.editor.toolbar import StatusBanner
from notes_helper.ui.icon_motion import (
    BRUSH_MS,
    DROP_MS,
    FORM_MS,
    FRAMES,
    INK_DROPS,
    INK_ROOM,
    TILT_MS,
    InkDrop,
    animate_icons,
    brush_ink,
    frame,
    frame_shapes,
    motion_for,
    player,
    room_px,
)
from notes_helper.ui.icons import NAMES, render, spec_of, svg
from notes_helper.ui.library.notebook_card import LIFT_PX
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.controls import SegmentedControl, ToggleSwitch
from notes_helper.ui.settings.nav import NavCategory, SettingsNav
from notes_helper.ui.settings.store import Wallpaper
from notes_helper.ui.settings.wallpaper import WallpaperLayer
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, SideRail
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon
from screen_fit import needs_window
from test_drag_reorder import CACHE, REFERS, _grab, _point, _row
from test_drag_reorder import _drag_to as _drag_to
from test_drag_reorder import _start as _start_editing
from test_outline_ui import DIRECT, HEADING, MAPPING, _start
from test_reader_screen import WAIT_MS, Setup, _reader
from test_settings_screen import _window

NO_MODS = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


@pytest.fixture
def full() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.finish_all()
    motion.set_override(Motion.OFF)


def _settled(qtbot: QtBot) -> None:
    """Every animation ran to its end, and what they left behind is deleted."""
    qtbot.waitUntil(lambda: not motion.running(), timeout=WAIT_MS)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _overlay(host: QWidget) -> QWidget | None:
    found = [w for w in host.findChildren(QWidget, "motionSlide") if w.isVisible()]
    return found[0] if found else None


def _key(widget: QWidget, key: Qt.Key = Qt.Key.Key_Shift) -> None:
    """A key press: Shift does nothing by itself, so only the finishing shows."""
    QTest.keyClick(widget, key)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


# The level


def test_levels_and_follow_system(monkeypatch: pytest.MonkeyPatch) -> None:
    motion.set_override(None)
    try:
        monkeypatch.setattr(motion, "system_animations_on", lambda: False)
        motion.set_motion(Motion.SYSTEM)
        assert motion.level() is Motion.REDUCED  # Windows' Animation effects off
        monkeypatch.setattr(motion, "system_animations_on", lambda: True)
        motion.set_motion(Motion.SYSTEM)  # read again
        assert motion.level() is Motion.FULL
        assert motion.slides() and motion.fades()
        motion.set_motion(Motion.REDUCED)
        assert not motion.slides() and motion.fades()
        motion.set_motion(Motion.OFF)
        assert not motion.slides() and not motion.fades()
    finally:
        motion.set_motion(Motion.SYSTEM)
        motion.set_override(Motion.OFF)


def test_the_system_setting_reads_as_a_bool() -> None:
    assert isinstance(motion.system_animations_on(), bool)


def test_settings_rename_play_animations_and_add_interface_motion(
    qtbot: QtBot, tmp_path: Path
) -> None:
    assert ANIMATIONS.key == "appearance/animations" and ANIMATIONS.default is True
    assert INTERFACE_MOTION.key == "appearance/motion"
    assert INTERFACE_MOTION.default is Motion.SYSTEM
    app = _window(qtbot, tmp_path)
    screen = app.screen
    toggle = screen.kit.controls[ANIMATIONS.key]
    assert toggle.accessibleName() == "Play animated pictures"
    combo = screen.kit.controls[INTERFACE_MOTION.key]
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "Follow system",
        "Full",
        "Reduced",
        "Off",
    ]
    motion.set_override(None)
    try:
        app.prefs.set(INTERFACE_MOTION, Motion.REDUCED)  # the window applies it
        assert motion.level() is Motion.REDUCED
        app.prefs.set(INTERFACE_MOTION, Motion.FULL)
        assert motion.level() is Motion.FULL
    finally:
        motion.set_motion(Motion.SYSTEM)
        motion.set_override(Motion.OFF)


def test_off_and_tests_have_no_motion(setup: Setup) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    bar = view.verticalScrollBar()
    assert setup.reader.outliner.go_to_section(ids[DIRECT])
    assert not motion.running()
    row = view.row(ids[DIRECT])
    assert row is not None and row.hasFocus()
    assert not row.findChildren(QWidget, "motionGlow")
    view.scroll_to_top()
    heading = view.row(ids[HEADING])
    assert heading is not None
    view.toggle(ids[HEADING])
    assert _overlay(view.viewport()) is None and not motion.running()
    assert bar.value() == 0


# Jumps


def _end_of_jump(setup: Setup, node_id: int) -> int:
    """Where a jump to ``node_id`` lands, done at once (Off), from the top."""
    view = setup.reader.note_view
    view.scroll_to_top()
    assert setup.reader.outliner.go_to_section(node_id)
    end = view.verticalScrollBar().value()
    view.scroll_to_top()
    return end


def test_an_outline_jump_scrolls_smoothly_then_glows(
    qtbot: QtBot, setup: Setup, full: None
) -> None:
    ids = _start(setup)
    motion.set_override(Motion.OFF)
    end = _end_of_jump(setup, ids[DIRECT])
    motion.set_override(Motion.FULL)
    view = setup.reader.note_view
    bar = view.verticalScrollBar()
    assert end > 0 and bar.value() == 0
    assert setup.reader.outliner.go_to_section(ids[DIRECT])
    row = view.row(ids[DIRECT])
    assert row is not None
    assert row.hasFocus()  # at the start, not the end
    assert bar.value() < end  # on its way
    assert row.findChildren(QWidget, "motionGlow")
    _settled(qtbot)
    assert bar.value() == end and row.hasFocus()
    assert not row.findChildren(QWidget, "motionGlow")


def test_a_key_during_a_jump_acts_at_once(setup: Setup, full: None) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    assert setup.reader.outliner.go_to_section(ids[DIRECT])
    row = view.row(ids[DIRECT])
    assert row is not None and motion.running()
    QTest.keyClick(row, Qt.Key.Key_Down)  # the scroll ends first, then Down moves on
    assert not motion.running()
    below = view.neighbour(ids[DIRECT], 1)
    assert below is not None and below.hasFocus()
    top = below.mapTo(view.viewport(), QPoint(0, 0)).y()
    assert 0 <= top < view.viewport().height()


def test_search_enter_jumps_smoothly_and_glows(qtbot: QtBot, setup: Setup, full: None) -> None:
    _start(setup)
    reader = setup.reader
    view = reader.note_view
    motion.set_override(Motion.OFF)
    reader.search.setText("about direct mapping")
    view.scroll_to_top()
    motion.set_override(Motion.FULL)
    reader.finder.next_match()
    index = view.current_match
    assert index is not None
    row = view.row(view.matches[index].node_id)
    assert row is not None and row.findChildren(QWidget, "motionGlow")
    _settled(qtbot)
    top = row.mapTo(view.viewport(), QPoint(0, 0)).y()
    assert 0 <= top < view.viewport().height()


def test_reduced_keeps_the_glow_but_not_the_scroll(setup: Setup) -> None:
    ids = _start(setup)
    end = _end_of_jump(setup, ids[DIRECT])
    motion.set_override(Motion.REDUCED)
    view = setup.reader.note_view
    assert setup.reader.outliner.go_to_section(ids[DIRECT])
    assert view.verticalScrollBar().value() == end  # at once
    row = view.row(ids[DIRECT])
    assert row is not None and row.findChildren(QWidget, "motionGlow")
    view.scroll_to_top()
    view.toggle(ids[HEADING])
    assert _overlay(view.viewport()) is None  # no sliding


# Folding


def test_folding_a_row_slides_and_turns_its_chevron(qtbot: QtBot, setup: Setup, full: None) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    view.scroll_to_top()
    row = view.row(ids[HEADING])
    assert row is not None
    view.toggle(ids[HEADING])
    assert ids[HEADING] in view.collapsed  # at once
    assert _overlay(view.viewport()) is not None
    assert row._turn is not None  # turning
    _settled(qtbot)
    assert _overlay(view.viewport()) is None and row._turn is None
    view.toggle(ids[HEADING])  # and open again
    assert _overlay(view.viewport()) is not None
    _key(row)
    assert _overlay(view.viewport()) is None and row._turn is None
    assert ids[HEADING] not in view.collapsed
    assert all(not view.is_hidden(r.node_id) for r in view.rows())


def test_folding_the_outline_slides_and_turns_its_chevron(
    qtbot: QtBot, setup: Setup, full: None
) -> None:
    ids = _start(setup)
    tree = setup.reader.outline.tree
    item = setup.reader.outline.item(ids[MAPPING])
    assert item is not None and item.isExpanded()
    tree.setFocus()
    tree.setCurrentItem(item)
    host = motion.scroll_viewport(tree)
    assert host is not None
    height = tree.height()
    QTest.keyClick(tree, Qt.Key.Key_Left)  # fold it
    assert not item.isExpanded() and tree.height() < height  # at once
    assert _overlay(host) is not None and tree._turning is not None
    _settled(qtbot)
    assert _overlay(host) is None and tree._turning is None
    QTest.keyClick(tree, Qt.Key.Key_Right)
    assert item.isExpanded() and _overlay(host) is not None
    QTest.keyClick(tree, Qt.Key.Key_Down)  # acts at once: the next entry
    assert _overlay(host) is None and tree.currentItem() is not item


def test_folding_a_settings_category_slides_and_turns_its_chevron(qtbot: QtBot, full: None) -> None:
    nav = SettingsNav(
        [
            NavCategory("appearance", "App", "monitor", "Appearance", ("Theme", "Motion")),
            NavCategory("reader", "Reading", "book", "Reader", ("Layout", "Opening")),
        ]
    )
    qtbot.addWidget(nav)
    nav.resize(260, 700)
    nav.show()
    qtbot.waitExposed(nav)
    key = nav.category_keys()[0]
    button = nav.entries[key].fold_button
    host = nav.list_scroll.viewport()
    QTest.mouseClick(button, LEFT)
    assert not nav.is_open(key)  # at once
    assert _overlay(host) is not None
    assert spec_of(button.icon()) is None  # a frame of the turning chevron
    _settled(qtbot)
    assert _overlay(host) is None
    shown = spec_of(button.icon())
    assert shown is not None and shown[0] == "chevron_right"
    QTest.mouseClick(button, LEFT)
    assert nav.is_open(key)
    _key(nav.button(key))
    assert _overlay(host) is None
    shown = spec_of(button.icon())
    assert shown is not None and shown[0] == "chevron_down"


# Rows coming and going


def test_inserted_rows_grow_in_deleted_ones_shrink_and_undo_grows_back(
    qtbot: QtBot, setup: Setup, full: None
) -> None:
    needs_window(setup.reader, 1500, 800)
    ids, editor = _start_editing(setup)
    view = setup.reader.note_view
    view.scroll_to_top()
    host = view.viewport()
    new = editor.insert([ids[REFERS]], NodeType.LINE)
    assert new is not None and view.row(new) is not None  # there at once
    assert _overlay(host) is not None and _overlay(host)._delta > 0  # type: ignore[union-attr]
    _settled(qtbot)
    assert _overlay(host) is None
    assert editor.remove_lines([new])
    assert view.row(new) is None
    slide = _overlay(host)
    assert slide is not None and slide._delta < 0  # type: ignore[attr-defined]
    _settled(qtbot)
    setup.reader.editing.undo()  # the row comes back: it grows in again
    assert view.row(new) is not None
    slide = _overlay(host)
    assert slide is not None and slide._delta > 0  # type: ignore[attr-defined]
    _key(view)
    assert _overlay(host) is None and view.row(new) is not None


# Dragging


def test_the_drag_gap_slides_open_and_the_dropped_row_settles(
    qtbot: QtBot, setup: Setup, full: None
) -> None:
    # macOS may fit the window to a small screen meanwhile: the page would scroll under the drag.
    setup.reader.setMinimumSize(setup.reader.size())
    ids, _editor = _start_editing(setup)
    view = setup.reader.note_view
    source = _grab(setup, ids[CACHE])
    _drag_to(setup, source, ids[REFERS], 0.1)
    gap = view.drag.drop_gap
    assert gap is not None
    qtbot.waitUntil(lambda: not motion.running(), timeout=WAIT_MS)
    assert gap.height() > 0  # open
    full_height = gap.height()
    _drag_to(setup, source, ids[REFERS], 0.9)  # the gap moves: rows slide
    moved = view.drag.drop_gap
    assert moved is not None and moved is not gap
    assert moved.height() < full_height  # opening
    _settled(qtbot)
    assert moved.height() == full_height and not (isValid(gap) and gap.isVisible())
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, _row(setup, ids[REFERS]), 0.9))
    dropped = _row(setup, ids[CACHE])
    flyers = [w for w in view.viewport().findChildren(QWidget, "motionSettle") if w.isVisible()]
    assert flyers and dropped.graphicsEffect() is not None  # the picture glides in
    _settled(qtbot)
    assert dropped.graphicsEffect() is None and dropped.isVisible()


def test_escape_during_the_gap_animation_cancels_at_once(setup: Setup, full: None) -> None:
    ids, _editor = _start_editing(setup)
    view = setup.reader.note_view
    source = _grab(setup, ids[CACHE])
    _drag_to(setup, source, ids[REFERS], 0.1)
    _drag_to(setup, source, ids[REFERS], 0.9)
    assert motion.running()
    QTest.keyClick(source, Qt.Key.Key_Escape)
    assert not view.drag.dragging and view.drag.drop_gap is None and not motion.running()


# Notices


def test_notices_fade_in_and_out(qtbot: QtBot, full: None) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    banner = StatusBanner()
    layout.addWidget(banner)
    host.show()
    qtbot.waitExposed(host)
    banner.setText("Saved")
    assert banner.isVisible() and banner.graphicsEffect() is not None  # fading in
    _settled(qtbot)
    assert banner.isVisible() and banner.graphicsEffect() is None
    banner.setText("")
    assert banner.text() == "" and banner.isVisible()  # fading out
    _settled(qtbot)
    assert banner.isHidden() and banner.label.text() == ""
    banner.setText("Undo Delete")
    _key(host)  # a key ends the fade at once
    assert banner.isVisible() and banner.graphicsEffect() is None
    motion.set_override(Motion.REDUCED)  # fades stay on Reduced
    banner.setText("")
    assert banner.isVisible() and motion.running()
    _key(host)
    assert banner.isHidden()


# Notebooks screen


@pytest.fixture
def home(qtbot: QtBot, tmp_path: Path) -> Iterator[NotebooksScreen]:
    repo = Repository(connect(tmp_path / "library.db"))
    for name in ("Biology", "Chemistry", "Physics", "Algebra"):
        repo.create_notebook(name)
    screen = NotebooksScreen(repo, tmp_path)
    window = MainWindow(notebooks_screen=screen)
    qtbot.addWidget(window)
    window.resize(1500, 900)
    window.show()
    qtbot.waitExposed(window)
    yield screen


def test_cards_lift_on_hover(qtbot: QtBot, home: NotebooksScreen, full: None) -> None:
    card = home.cards()[0]
    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))  # wherever the pointer is
    _settled(qtbot)
    rest = card.y()
    QApplication.sendEvent(card, QEvent(QEvent.Type.Enter))
    _settled(qtbot)
    assert card.lift_px == LIFT_PX and card.y() == rest - LIFT_PX
    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))
    assert motion.running()
    _key(card)  # a key settles it at once
    assert card.lift_px == 0 and card.y() == rest
    motion.set_override(Motion.REDUCED)
    QApplication.sendEvent(card, QEvent(QEvent.Type.Enter))
    assert card.lift_px == 0 and not motion.running()  # no lifting on Reduced


def test_the_grid_slides_after_a_search_and_a_sort(
    qtbot: QtBot, home: NotebooksScreen, full: None
) -> None:
    def places() -> dict[int, tuple[int, int]]:
        """Each card's place, less any lift (the real pointer may rest on one)."""
        return {c.notebook_id: (c.x(), c.y() + c.lift_px) for c in home.cards()}

    motion.set_override(Motion.OFF)
    home.search.setText("y")  # Biology, Chemistry, Physics
    expected = places()
    home.search.setText("")
    motion.set_override(Motion.FULL)
    home.search.setText("y")
    assert motion.running()  # the cards left slide together
    _settled(qtbot)
    assert places() == expected
    home.search.setText("")
    _settled(qtbot)
    motion.set_override(Motion.OFF)
    before = home.sort
    home.set_sort(NotebookSort.NAME)
    by_name = places()
    home.set_sort(before)
    motion.set_override(Motion.FULL)
    home.set_sort(NotebookSort.NAME)
    assert motion.running()
    _key(home.search)  # ends at once, every card in its place
    assert not motion.running()
    assert places() == by_name


# Wallpaper


def test_the_wallpaper_crossfades(qtbot: QtBot, tmp_path: Path, full: None) -> None:
    screen = QWidget()
    qtbot.addWidget(screen)
    screen.resize(400, 300)
    screen.show()
    qtbot.waitExposed(screen)
    layer = WallpaperLayer(screen)
    pictures = []
    for name, colour in (("a.png", "#336699"), ("b.png", "#993366")):
        image = QImage(64, 48, QImage.Format.Format_RGB32)
        image.fill(QColor(colour))
        path = tmp_path / name
        image.save(str(path))
        pictures.append(path)
    layer.set_wallpaper(pictures[0], Wallpaper(pictures[0].name, opacity=100))
    assert not layer.fading  # nothing to fade from
    layer.set_wallpaper(pictures[1], Wallpaper(pictures[1].name, opacity=100))
    assert layer.fading
    _settled(qtbot)
    assert not layer.fading
    layer.set_wallpaper(pictures[0], Wallpaper(pictures[0].name, opacity=100))
    assert layer.fading
    _key(screen)
    assert not layer.fading
    motion.set_override(Motion.REDUCED)  # a fade: kept on Reduced
    layer.set_wallpaper(pictures[1], Wallpaper(pictures[1].name, opacity=100))
    assert layer.fading


# Animated icons


def test_every_icon_has_frames_that_end_as_they_began() -> None:
    for name in NAMES:
        if motion_for(name).hold:
            continue  # held at its end while hovered: it ends otherwise
        assert frame_shapes(name, 0.0).count("<g ") == frame_shapes(name, 1.0).count("<g ")
    assert FRAMES >= 18  # one every 16-18 ms over the animation: well above 24 fps


def test_rail_icons_play_on_hover_and_come_back(qtbot: QtBot, full: None) -> None:
    rail = SideRail()
    qtbot.addWidget(rail)
    rail.show()
    qtbot.waitExposed(rail)
    for key in (NOTEBOOKS, SETTINGS):
        button = rail.button(key)
        before = spec_of(button.icon())
        assert before is not None
        QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
        animation = player(button)
        assert animation is not None and animation.playing
        assert spec_of(button.icon()) is None  # a frame
        _settled(qtbot)
        assert spec_of(button.icon()) == before
    help_button = rail.help_button
    QApplication.sendEvent(help_button, QEvent(QEvent.Type.Enter))
    QTest.mouseClick(rail.button(SETTINGS), LEFT)  # a click acts at once
    assert not motion.running() and spec_of(help_button.icon()) is not None


def test_icons_stay_still_on_reduced_and_off(qtbot: QtBot) -> None:
    rail = SideRail()
    qtbot.addWidget(rail)
    rail.show()
    qtbot.waitExposed(rail)
    button = rail.button(SETTINGS)
    for level in (Motion.REDUCED, Motion.OFF):
        motion.set_override(level)
        QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
        assert not motion.running() and spec_of(button.icon()) is not None
    motion.set_override(Motion.OFF)


def test_an_icon_that_changes_while_playing_is_left_alone(qtbot: QtBot, full: None) -> None:
    rail = SideRail()
    qtbot.addWidget(rail)
    rail.show()
    qtbot.waitExposed(rail)
    button = rail.button(SETTINGS)
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    rail.set_current(SETTINGS)  # checked: the accent icon
    checked = spec_of(button.icon())
    _settled(qtbot)
    assert spec_of(button.icon()) == checked


def test_toolbars_filter_and_appearance_have_animated_icons(
    setup: Setup, home: NotebooksScreen
) -> None:
    reader: ReaderScreen = setup.reader
    for button in (
        reader.edit_button,
        reader.hoist_button,
        reader.more_button,
        reader.add_button,
        reader.toolbar.undo_button,
        reader.toolbar.delete_button,
        home.sort_button,
        home.appearance_button,
    ):
        assert player(button) is not None, button.accessibleName()
    toolbar = reader.pdf_pane.findChild(QWidget, "pdfToolbar")
    assert toolbar is not None
    pdf_buttons = toolbar.findChildren(QToolButton)
    assert pdf_buttons and all(player(b) is not None for b in pdf_buttons)


def test_the_brush_tilts_and_fills_while_hovered(
    qtbot: QtBot, home: NotebooksScreen, full: None
) -> None:
    button = home.appearance_button
    still = spec_of(button.icon())
    assert still is not None and still[0] == "brush"
    assert "fill-opacity" not in frame_shapes("brush", 0.0)  # at rest: no paint
    assert "fill-opacity" in frame_shapes("brush", 1.0) and "rotate(-10" in frame_shapes(
        "brush", 1.0
    )
    assert motion_for("brush").duration == BRUSH_MS  # the drops' 350 ms
    tilt_done = frame_shapes("brush", TILT_MS / BRUSH_MS)
    assert "rotate(-10.00" in tilt_done and tilt_done == frame_shapes("brush", 1.0)  # ~300 ms
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    animation = player(button)
    assert animation is not None
    _settled(qtbot)
    assert animation.playing and animation.progress == 1.0  # held: tilted and filled
    assert spec_of(button.icon()) is None
    QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
    assert motion.running()  # draining back
    _settled(qtbot)
    assert not animation.playing and spec_of(button.icon()) == still
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))  # left half way: back
    _settled(qtbot)
    assert spec_of(button.icon()) == still


# Settings controls


def _shown(qtbot: QtBot, widget: QWidget) -> QWidget:
    host = QWidget()
    qtbot.addWidget(host)
    QVBoxLayout(host).addWidget(widget)
    host.show()
    qtbot.waitExposed(host)
    return host


def test_the_switch_knob_slides(qtbot: QtBot, full: None) -> None:
    switch = ToggleSwitch("Autosave")
    host = _shown(qtbot, switch)
    QTest.mouseClick(switch, LEFT)
    assert switch.isChecked()  # at once
    assert switch.position < 1.0  # the knob on its way
    _settled(qtbot)
    assert switch.position == 1.0
    QTest.mouseClick(switch, LEFT)
    assert not switch.isChecked() and switch.position > 0.0
    QTest.keyClick(switch, Qt.Key.Key_Space)  # acts at once: on again
    assert switch.isChecked()
    _settled(qtbot)
    assert switch.position == 1.0
    motion.set_override(Motion.REDUCED)  # a slide: none on Reduced
    QTest.mouseClick(switch, LEFT)
    assert switch.position == 0.0 and not motion.running()
    host.close()


def test_the_segment_pill_slides(qtbot: QtBot, full: None) -> None:
    # The app's style: in the Mac's own, a click does not give a button the keyboard.
    QApplication.setStyle("Fusion")
    control = SegmentedControl(
        [("light", "Light"), ("dark", "Dark"), ("system", "System")], "Theme"
    )
    control.set_value("light")
    host = _shown(qtbot, control)
    light, dark, system = (control.button(v) for v in ("light", "dark", "system"))
    assert control.pill_rect() == QRectF(light.geometry())
    QTest.mouseClick(system, LEFT)
    assert control.value == "system"  # at once
    assert control.pill_rect() == QRectF(light.geometry())  # starts where it was
    _settled(qtbot)
    assert control.pill_rect() == QRectF(system.geometry())
    QTest.mouseClick(dark, LEFT)
    assert motion.running()
    QTest.keyClick(dark, Qt.Key.Key_Left)  # acts at once: Light
    assert control.value == "light"
    _settled(qtbot)
    assert control.pill_rect() == QRectF(light.geometry())
    motion.set_override(Motion.REDUCED)
    QTest.mouseClick(dark, LEFT)
    assert control.pill_rect() == QRectF(dark.geometry()) and not motion.running()
    host.close()


@pytest.mark.parametrize("uncheck_first", [False, True])
def test_the_view_switch_pill_slides(qtbot: QtBot, full: None, uncheck_first: bool) -> None:
    """Notes / Split / PDF only: buttons outside an exclusive group, checked one by one as
    ``set_pdf_mode`` does, in either order."""
    host = QWidget()
    qtbot.addWidget(host)
    row = QHBoxLayout(host)
    buttons = []
    for _ in range(3):
        button = QToolButton()
        button.setCheckable(True)
        button.setFixedSize(40, 40)
        row.addWidget(button)
        buttons.append(button)
    buttons[0].setChecked(True)
    pill = motion.SlidingPill(host, buttons, 20)
    host.show()
    qtbot.waitExposed(host)
    assert pill.rect() == QRectF(buttons[0].geometry())

    def choose(index: int) -> None:
        order = sorted(buttons, key=lambda b: b.isChecked() != uncheck_first)
        for button in order:
            button.setChecked(button is buttons[index])

    choose(2)
    assert motion.running()  # sliding from the first
    _settled(qtbot)
    assert pill.rect() == QRectF(buttons[2].geometry())
    choose(1)
    _key(host)  # a key ends it at once
    assert pill.rect() == QRectF(buttons[1].geometry())
    motion.set_override(Motion.REDUCED)
    choose(0)
    assert pill.rect() == QRectF(buttons[0].geometry()) and not motion.running()
    host.close()


def test_the_reader_view_switch_has_the_sliding_pill(setup: Setup) -> None:
    reader = setup.reader
    assert reader.mode_pill.pill.parentWidget() is reader.view_modes


def test_ink_drops_fall_from_the_brush_tip_one_after_another() -> None:
    def at(ms: float) -> list[InkDrop]:
        return brush_ink(ms / BRUSH_MS)

    assert at(100) == [] and at(BRUSH_MS) == []  # not yet; all gone, the held frame still
    starts = [start for _, start, _, _, _ in INK_DROPS]
    assert all(40 <= b - a <= 60 for a, b in itertools.pairwise(starts))  # staggered
    assert max(start for start in starts) + DROP_MS <= BRUSH_MS <= 360  # about 350 ms
    main, *trailing = INK_DROPS
    assert main[3] and 3 <= main[2] * 22 / 24 <= 4  # a teardrop 3 to 4 px wide
    for side, _, width, tear, _ in trailing:  # small droplets, off to the sides
        assert not tear and 1.5 <= width * 22 / 24 <= 2 and abs(side) > 2
    # The main drop: full opacity, falling faster and faster, stretching, fading at the end
    life = [d for ms in range(110, 250, 7) for d in at(ms) if d.tear]
    falling = life[len(life) // 3 :]
    steps = [b.top - a.top for a, b in itertools.pairwise(falling)]
    assert all(b > a for a, b in itertools.pairwise(steps))  # gravity
    assert falling[-1].height / falling[-1].width > falling[0].height / falling[0].width
    late = 110 + FORM_MS + 0.8 * (DROP_MS - FORM_MS)
    assert all(d.alpha == 1.0 for ms in range(110, int(late)) for d in at(ms) if d.tear)
    assert any(d.alpha < 1.0 for d in at(late + 10) if d.tear)
    for index in range(FRAMES + 1):  # inside the room it falls into
        for drop in brush_ink(index / FRAMES):
            assert drop.top >= -INK_ROOM and drop.top + drop.height <= 24 + INK_ROOM


def test_the_ink_is_painted_in_the_accent_colour(qtbot: QtBot) -> None:
    accent = current_tokens().accent
    index = round(180 / BRUSH_MS * FRAMES)  # the main drop falling
    picture = frame("brush", "#e8eaed", 96, 1.0, index, True, accent).toImage()
    extra = room_px("brush", 96)
    assert picture.height() == 96 + 2 * extra  # taller, the brush in the middle
    drop = next(d for d in brush_ink(index / FRAMES) if d.tear)
    centre = QPoint(round(drop.x * 4), round(extra + (drop.top + drop.height * 0.7) * 4))
    assert picture.pixelColor(centre).name() == accent and picture.pixelColor(centre).alpha() == 255
    backwards = frame("brush", "#e8eaed", 96, 1.0, index, False, accent).toImage()
    assert backwards.pixelColor(centre).alpha() == 0  # they never rise back


def test_the_brush_icon_grows_room_only_while_it_plays(qtbot: QtBot, full: None) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    button = QToolButton(host)
    set_icon(button, "brush", "text")
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(48, 48)
    animate_icons(button)
    host.show()
    qtbot.waitExposed(host)
    QApplication.sendEvent(button, QEvent(QEvent.Type.Enter))
    assert button.iconSize() == QSize(22, 22 + 2 * room_px("brush", 22))
    _settled(qtbot)
    QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
    _settled(qtbot)
    assert button.iconSize() == QSize(22, 22)
    host.close()


def test_a_slide_keeps_the_wallpaper_still(qtbot: QtBot, full: None, tmp_path: Path) -> None:
    """Only the rows slide: the wallpaper and the panels' backgrounds stay where they are."""
    stripes = QImage(300, 300, QImage.Format.Format_RGB32)
    painter = QPainter(stripes)
    for y in range(0, 300, 20):
        painter.fillRect(0, y, 300, 10, QColor("#c04040"))
        painter.fillRect(0, y + 10, 300, 10, QColor("#4040c0"))
    painter.end()
    stripes.save(str(tmp_path / "wall.png"))
    screen = QWidget()
    qtbot.addWidget(screen)
    screen.resize(300, 300)
    layer = WallpaperLayer(screen)
    layer.set_wallpaper(tmp_path / "wall.png", Wallpaper("wall.png", opacity=100))
    page = QWidget(screen)
    page.setGeometry(0, 0, 300, 300)
    column = QVBoxLayout(page)
    rows = []
    for index in range(5):
        row = QLabel(f"row {index}")
        row.setFixedHeight(30)
        row.setStyleSheet("background: #e0e0e0; color: black")
        column.addWidget(row)
        rows.append(row)
    column.addStretch(1)
    screen.show()
    qtbot.waitExposed(screen)
    still = screen.grab().toImage()
    slide = motion.Slide(page)
    rows[1].hide()
    column.activate()
    top = rows[0].geometry().bottom() + 3
    assert slide.play(top, -36)
    overlay = page.findChild(QWidget, "motionSlide")
    assert overlay is not None
    overlay.setProperty("progress", 0.5)
    overlay.repaint()
    shot = screen.grab().toImage()
    ratio = shot.devicePixelRatio()
    below = rows[4].geometry().bottom() + 40  # under the rows, before and after: wallpaper
    for y in range(below, 300, 4):
        for x in range(4, 300, 25):
            pixel = QPoint(round(x * ratio), round(y * ratio))
            assert shot.pixelColor(pixel) == still.pixelColor(pixel), (x, y)
    _key(page)
    screen.close()


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 2.0])
def test_the_brush_keeps_its_size_while_it_drips(qtbot: QtBot, ratio: float) -> None:
    """The taller picture holds the brush at the size it has at rest, at any screen
    scale (once it was drawn 1/1.25 smaller on a 125% screen)."""
    extra = room_px("brush", 22)
    tall = frame("brush", "#e8eaed", 22, ratio, 0, True, "#a8c7fa")
    assert tall.deviceIndependentSize().toSize() == QSize(22, 22 + 2 * extra)
    rest = render(svg("brush", "#e8eaed"), 22, ratio).toImage()
    middle = tall.toImage().copy(0, round(extra * ratio), rest.width(), rest.height())
    assert middle == rest.convertToFormat(middle.format())


def test_the_ink_fades_out_at_the_bottom_edge() -> None:
    accent = current_tokens().accent
    for index in range(FRAMES + 1):
        picture = frame("brush", "#e8eaed", 22, 1.0, index, True, accent).toImage()
        bottom = picture.height() - 1
        assert all(picture.pixelColor(x, bottom).alpha() < 40 for x in range(picture.width()))
