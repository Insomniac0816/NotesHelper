"""Task 6.15: the v1.1 Settings. The notebook look (a section list beside one scrolling
page), search, the v1.1 preferences and what each changes, the v1.1 shortcuts, the guide
and the changelog. Buttons, lists and the search are driven with real input."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.guide import guide_notes
from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.versions import Retention
from notes_helper.ui import shortcuts
from notes_helper.ui.note_font import installed_families
from notes_helper.ui.settings import store
from notes_helper.ui.settings.changelog import CHANGELOG
from notes_helper.ui.settings.controls import SegmentedControl, ToggleSwitch
from notes_helper.ui.settings.page_kit import CATEGORIES
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import DARK, LIGHT, build_qss
from notes_helper.ui.themed import apply_theme
from test_settings_screen import (  # noqa: F401 (fixtures)
    CTRL_ALT,
    App,
    _open_lecture,
    _press,
    _theme,
    _window,
)

V11_SHORTCUTS = (
    "hoist",
    "step_out",
    "outline",
    "highlight",
    "note_previous",
    "note_next",
    "bold",
    "italic",
    "code",
    "formula",
    "copy_rows",
    "cut_rows",
    "paste_rows",
    "row_menu",
    "insert_chapter",
    "insert_heading",
    "insert_block",
    "insert_line",
    "insert_image",
    "insert_table",
)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _open(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    screen.resize(1440, 900)
    QApplication.processEvents()
    return screen


def _focused() -> QWidget | None:
    return QApplication.focusWidget()


def _click_section(screen: SettingsScreen, key: str, index: int) -> None:
    tree = screen.nav.lists[key]
    item = tree.items()[index]
    screen.nav.list_scroll.ensureWidgetVisible(tree, 0, 40)
    QApplication.processEvents()
    QTest.mouseClick(
        tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualItemRect(item).center()
    )


def _row(screen: SettingsScreen, title: str) -> object:
    return next(r for r in screen.rows() if r.title == title)


# The notebook look


def test_the_list_holds_groups_categories_and_their_sections(app: App) -> None:
    screen = _open(app)
    nav = screen.nav
    assert nav.objectName() == "settingsSidebar" and nav.isVisible()
    assert nav.category_keys() == [c[0] for c in CATEGORIES]
    for key, *_ in CATEGORIES:
        titles = [s.title_label.text() for s in screen.sections(key)]
        assert nav.lists[key].titles() == titles and titles, key
        assert nav.is_open(key)
    reader = nav.lists["reader"].titles()
    assert reader[-4:] == ["Focus mode", "Outline", "Original PDF", "Study mode"]
    assert nav.lists["appearance"].titles() == [
        "Theme",
        "Note text",
        "Notebook cards",
        "Motion",
    ]
    assert "Version history" in nav.lists["storage"].titles()
    assert nav.lists["about"].titles() == [
        "Help",
        "Version and credits",
    ]  # What's new is under Version
    # The list can never be hidden: there is no button that hides it.
    assert not [b for b in nav.findChildren(QWidget) if b.objectName() == "sidebarToggle"]


def test_settings_is_styled_in_every_theme(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    for tokens in (DARK, LIGHT):
        qss = build_qss(tokens)
        for selector in ("QFrame#settingsSidebar", "QTreeWidget#settingsSections"):
            assert selector in qss
        apply_theme(QApplication.instance(), tokens)  # type: ignore[arg-type]
        QApplication.processEvents()
        assert screen.nav.isVisible() and screen.page_scroll.isVisible()
    app.prefs.set(store.THEME, store.Theme.SYSTEM)  # follows the computer: still built
    QApplication.processEvents()
    assert screen.nav.isVisible()


def test_a_folded_category_opens_again_the_next_time(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    fold = screen.nav.entries["wallpaper"].fold_button
    QTest.mouseClick(fold, Qt.MouseButton.LeftButton)
    assert not screen.nav.is_open("wallpaper")
    QTest.mouseClick(screen.close_button, Qt.MouseButton.LeftButton)
    assert app.window.current_page() is not screen
    _open(app)
    assert screen.nav.is_open("wallpaper")


def test_left_and_right_fold_a_category_and_up_down_move(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    button = screen.category_buttons["reader"]
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert screen.in_view == ("reader", None)
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Left)
    assert not screen.nav.is_open("reader") and button.hasFocus()
    QTest.keyClick(button, Qt.Key.Key_Right)
    assert screen.nav.is_open("reader")
    QTest.keyClick(button, Qt.Key.Key_Down)
    below = screen.category_buttons["flashcards"]  # task 8.8
    assert screen.category == "flashcards" and below.hasFocus()


def test_clicking_a_section_scrolls_the_page_to_it(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    sections = screen.nav.lists["reader"].titles()
    index = sections.index("Study mode")
    _click_section(screen, "reader", index)
    assert screen.in_view == ("reader", index)
    target = screen.sections("reader")[index]
    content = screen.page_scroll.widget()
    assert content is not None
    top = target.mapTo(content, QPoint(0, 0)).y()
    bar = screen.page_scroll.verticalScrollBar()
    assert bar.value() == min(max(top - 8, 0), bar.maximum())
    accent = screen.nav.section_colour("reader", index)
    assert accent is not None and accent.name() == DARK.accent
    assert screen.nav.section_colour("reader", 0) is None
    assert screen.nav.entries["reader"].button.isChecked()  # the category's pill
    assert _focused() is screen.nav.lists["reader"]  # the keyboard stays in the list


def test_enter_on_a_section_scrolls_there_too(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    tree = screen.nav.lists["storage"]
    index = tree.titles().index("Version history")
    tree.setFocus()
    tree.setCurrentItem(tree.items()[index])
    QTest.keyClick(tree, Qt.Key.Key_Return)
    assert screen.in_view == ("storage", index)


def test_scrolling_the_page_marks_the_section_in_view(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    section = screen.sections("editor")[1]
    content = screen.page_scroll.widget()
    assert content is not None
    screen.page_scroll.verticalScrollBar().setValue(section.mapTo(content, QPoint(0, 0)).y())
    assert screen.in_view == ("editor", 1)
    assert screen.category_buttons["editor"].isChecked()


# Search


def test_search_finds_a_setting_and_marks_it(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    QTest.mouseClick(screen.search, Qt.MouseButton.LeftButton)
    QTest.keyClicks(screen.search, "typo")
    assert [r.title for r in screen.finder.matches] == ["Accept one typo"]
    row = screen.finder.matches[0]
    assert row.property("match") == "current"
    assert "<span" in row.title_label.text()  # the word is highlighted
    assert screen.search.match_count.text() == "1 of 1"
    assert screen.nav.count("reader") == 1 and screen.nav.count("editor") == 0
    assert screen.in_view is not None and screen.in_view[0] == "reader"
    assert _focused() is screen.search
    QTest.keyClick(screen.search, Qt.Key.Key_Escape)  # clears the search, stays here
    assert screen.search.text() == "" and not screen.finder.matches
    assert row.title_label.text() == "Accept one typo" and row.property("match") == ""
    assert app.window.current_page() is screen
    QTest.keyClick(screen.search, Qt.Key.Key_Escape)  # then leaves Settings
    assert app.window.current_page() is not screen


def test_enter_and_shift_enter_step_through_the_matches(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    screen.search.setFocus()
    QTest.keyClicks(screen.search, "page")
    count = len(screen.finder.matches)
    assert count > 2 and screen.finder.current_match == 0
    QTest.keyClick(screen.search, Qt.Key.Key_Return)
    assert screen.finder.current_match == 1
    assert screen.finder.matches[1].property("match") == "current"
    assert screen.finder.matches[0].property("match") == "yes"
    QTest.keyClick(screen.search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(screen.search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert screen.finder.current_match == count - 1  # wraps round
    assert _focused() is screen.search
    QTest.mouseClick(screen.search.next_button, Qt.MouseButton.LeftButton)
    assert screen.finder.current_match == 0 and _focused() is screen.search


def test_a_section_or_category_name_matches_at_the_start_of_a_word(app: App) -> None:
    screen = _open(app)
    screen.search.setText("study")
    titles = {r.title for r in screen.finder.matches}
    assert {"Blank length", "Accept one typo"} <= titles  # all of Study mode
    screen.search.setText("page")
    places = {screen.kit.place[r][0] for r in screen.finder.matches}
    assert "wallpaper" not in places  # "Homepage" does not count


def test_a_shortcut_is_found_by_its_keys(app: App) -> None:
    screen = _open(app)
    screen.search.setText("ctrl+shift+o")
    assert [r.title for r in screen.finder.matches] == ["Outline"]
    assert screen.nav.count("shortcuts") == 1


def test_the_current_match_opens_its_folded_category(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    screen.nav.set_open("about", False)
    screen.search.setText("Platform")
    assert screen.finder.matches and screen.nav.is_open("about")


def test_a_search_is_gone_when_settings_opens_again(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    screen.search.setText("typo")
    QTest.mouseClick(screen.close_button, Qt.MouseButton.LeftButton)
    _open(app)
    assert screen.search.text() == "" and not screen.finder.matches


# The v1.1 preferences


def _restart(app: App) -> AppSettings:
    app.settings.sync()
    return AppSettings(QSettings(str(app.folder / "settings.ini"), QSettings.Format.IniFormat))


def test_each_v11_preference_is_set_by_its_control_and_kept(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    for setting in (
        store.SHOW_BREADCRUMB,
        store.SYNC_VIEWS,
        store.PDF_DRAG_PAN,
        store.STUDY_TYPOS,
    ):
        switch = screen.kit.controls[setting.key]
        assert isinstance(switch, ToggleSwitch)
        screen.page_scroll.ensureWidgetVisible(switch)
        QTest.mouseClick(switch, Qt.MouseButton.LeftButton)
        assert app.prefs.get(setting) is False, setting.key
    segmented: tuple[tuple[Any, Any], ...] = (
        (store.HOIST_SEARCH, store.HoistSearch.WHOLE),
        (store.BLANK_LENGTH, store.BlankLength.ANSWER),
    )
    for setting, value in segmented:
        control = screen.kit.controls[setting.key]
        assert isinstance(control, SegmentedControl)
        screen.page_scroll.ensureWidgetVisible(control)
        QTest.mouseClick(control.button(value.value), Qt.MouseButton.LeftButton)
        assert app.prefs.get(setting) is value
    family = next(iter(installed_families()))
    combos: tuple[tuple[Any, Any], ...] = (
        (store.OUTLINE_DEPTH, store.OutlineDepth.ONE),
        (store.HISTORY_DAYS, 30),
        (store.HISTORY_MOST, 50),
        (store.NOTE_FONT, family),
    )
    for setting, value in combos:
        combo = screen.kit.controls[setting.key]
        assert isinstance(combo, QComboBox)
        index = combo.findData(value)
        assert index >= 0, setting.key
        combo.activated.emit(index)  # what choosing it in the list does
        assert app.prefs.get(setting) == value
    after = _restart(app)
    assert after.get(store.SHOW_BREADCRUMB) is False
    assert after.get(store.SYNC_VIEWS) is False
    assert after.get(store.PDF_DRAG_PAN) is False
    assert after.get(store.STUDY_TYPOS) is False
    assert after.get(store.HOIST_SEARCH) is store.HoistSearch.WHOLE
    assert after.get(store.BLANK_LENGTH) is store.BlankLength.ANSWER
    assert after.get(store.OUTLINE_DEPTH) is store.OutlineDepth.ONE
    assert (after.get(store.HISTORY_DAYS), after.get(store.HISTORY_MOST)) == (30, 50)
    assert after.get(store.NOTE_FONT) == family


def test_the_font_preview_follows_the_chosen_font(app: App) -> None:
    screen = _open(app)
    assert screen.appearance.font_preview.styleSheet() == ""  # the default font
    family = next(iter(installed_families()))
    app.prefs.set(store.NOTE_FONT, family)
    assert family in screen.appearance.font_preview.styleSheet()
    assert "講義" in screen.appearance.font_preview.text()  # Latin and CJK
    app.prefs.set(store.NOTE_FONT, "No Such Font 123")
    assert screen.appearance.font_preview.styleSheet() == ""  # falls back, as notes do
    combo = screen.kit.controls[store.NOTE_FONT.key]
    assert isinstance(combo, QComboBox) and combo.currentData() == ""


def test_the_path_bar_can_be_hidden(app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.focus_mode.hoist(ids["Capacity"])
    assert reader.hoist_bar.isVisibleTo(reader)
    app.prefs.set(store.SHOW_BREADCRUMB, False)
    assert not reader.hoist_bar.isVisibleTo(reader)
    assert reader.note_view.hoist == ids["Capacity"]  # still focused
    app.prefs.set(store.SHOW_BREADCRUMB, True)
    assert reader.hoist_bar.isVisibleTo(reader)


def test_search_in_focus_mode_looks_in_the_part_or_the_whole_note(app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.focus_mode.hoist(ids["Capacity"])
    reader.search.setText("Registers")  # under Location, outside the focused part
    assert reader.note_view.hoist == ids["Capacity"] and not reader.note_view.matches
    assert "outside" in reader.hoist_bar.outside_label.text()
    reader.search.clear()
    app.prefs.set(store.HOIST_SEARCH, store.HoistSearch.WHOLE)
    reader.search.setText("Bytes")  # inside the part: stays focused
    assert reader.note_view.hoist == ids["Capacity"] and reader.note_view.matches
    reader.search.setText("Registers")
    assert reader.note_view.hoist is None  # left focus mode
    assert [m.node_id for m in reader.note_view.matches] == [ids["Registers are local memory"]]


def test_outline_depth_cuts_the_outline(app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    reader.outliner.set_outline_open(True)
    heading = "1. Key Characteristics of Computer Memory"
    assert reader.outline.texts() == ["Chapter 4 Memory", heading]
    app.prefs.set(store.OUTLINE_DEPTH, store.OutlineDepth.CHAPTERS)
    assert reader.outline.texts() == ["Chapter 4 Memory"]
    # The entry still goes to its whole section.
    assert reader.outliner.go_to_section(ids["Chapter 4 Memory"])
    app.prefs.set(store.OUTLINE_DEPTH, store.OutlineDepth.ONE)
    assert reader.outline.texts() == ["Chapter 4 Memory", heading]


def test_the_note_font_setting_redraws_the_note(app: App) -> None:
    _open_lecture(app)
    family = next(iter(installed_families()))
    app.prefs.set(store.NOTE_FONT, family)
    assert app.reader.note_view.font_family == family


def test_middle_drag_and_same_page_follow_their_settings(app: App) -> None:
    _open_lecture(app)
    reader = app.reader
    assert reader.pdf_pane.area.drag_pan
    app.prefs.set(store.PDF_DRAG_PAN, False)
    assert not reader.pdf_pane.area.drag_pan
    app.prefs.set(store.SYNC_VIEWS, False)
    assert not reader.pdf._can_sync_views()


def test_study_mode_follows_its_settings(app: App) -> None:
    book = app.repo.create_notebook("Study")
    note = app.repo.create_note(book.id, "Cache")
    text = "The cache sits near the CPU"
    hidden = (Mark(4, 9, HIGHLIGHTS[0]), Mark(4, 9, Format.HIDDEN))
    chapter = app.repo.add_node(note.id, NodeType.CHAPTER, "Memory")
    app.repo.add_node(note.id, NodeType.LINE, text, parent_id=chapter.id, marks=hidden)
    app.window.open_notebook(book.id, note.id)
    reader = app.reader
    app.prefs.set(store.STUDY_TYPOS, False)
    app.prefs.set(store.BLANK_LENGTH, store.BlankLength.ANSWER)
    assert reader.study.set_study_mode(True)
    session = reader.note_view.blanks.study
    assert session is not None and not session.typos and session.answer_length
    app.prefs.set(store.STUDY_TYPOS, True)  # while studying: the session follows
    assert session.typos and reader.note_view.blanks.study is session


def test_version_history_settings_reach_the_pruning(app: App) -> None:
    _open_lecture(app)
    assert app.repo.retention == Retention()
    app.prefs.set(store.HISTORY_DAYS, 1)
    app.prefs.set(store.HISTORY_MOST, 20)
    assert app.repo.retention == Retention(recent_days=1, most=20)


def test_a_lower_history_limit_prunes_existing_versions_at_once(app: App) -> None:
    """Cleanup v2 item 1: no need to save each note again; Space used goes down."""
    _open_lecture(app)
    note_id = app.reader.note_id
    assert note_id is not None
    for _ in range(25):
        app.repo.add_version(note_id)
    screen = _open(app)
    before = screen.storage.history_row.description_label.text()
    app.prefs.set(store.HISTORY_MOST, 20)
    assert len(app.repo.list_versions(note_id)) == 20
    assert screen.storage.history_row.description_label.text() != before


# Shortcuts


def test_every_v11_shortcut_is_on_the_card_and_none_clash(app: App) -> None:
    screen = _open(app)
    for name in V11_SHORTCUTS:
        assert name in screen.shortcuts.recorders, name  # recordable
    assert shortcuts.default_clashes() == []
    reader = app.reader
    bound = shortcuts.bound_names(reader)
    for name in ("hoist", "step_out", "outline", "highlight", "insert_chapter", "insert_image"):
        assert name in bound, name


def test_a_recorded_v11_key_rebinds_it(qtbot: QtBot, app: App) -> None:
    _open_lecture(app)
    screen = _open(app)
    recorder = screen.shortcuts.record_shortcut("outline")
    _press(recorder, Qt.Key.Key_L, CTRL_ALT)
    assert app.prefs.custom_shortcuts() == {"outline": "Ctrl+Alt+L"}
    outline = next(
        s for s in app.reader.findChildren(QShortcut) if s.objectName() == "shortcut_outline"
    )
    assert QKeySequence("Ctrl+Alt+L") in list(outline.keys())
    # Another action's keys are refused.
    recorder = screen.shortcuts.record_shortcut("insert_heading")
    _press(
        recorder,
        Qt.Key.Key_H,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    assert (
        "already used" in screen.shortcuts._shortcut_rows["insert_heading"].description_label.text()
    )
    recorder.stop()


# The guide and the changelog


def _guide_text() -> str:
    def texts(nodes: object) -> list[str]:
        return [t for n in nodes for t in (n.content, *texts(n.children))]  # type: ignore[attr-defined]

    notes = guide_notes(lambda name: f"<{name}>", lambda mouse: f"[{mouse}]")
    return "\n".join(t for n in notes for t in (n.title, *texts(n.nodes)))


def test_the_guide_documents_every_v11_feature() -> None:
    text = _guide_text()
    for name in (*V11_SHORTCUTS[:6], "insert_table", "insert_chapter", "insert_line"):
        assert f"<{name}>" in text, name
    for words in (
        "Version history",  # 6.1
        "Focus mode",  # 6.2
        "Outline",  # 6.3
        "<bold>",  # 6.4
        "<copy_rows>",  # 6.5
        "# and a space",  # 6.6
        "sideways",  # 6.7
        "Next and Previous",  # 6.8
        "Tables",  # 6.9
        "back past the save",  # 6.10
        "font",  # 6.11
        "same page",  # 6.12
        "selected block",  # 6.13
        "middle button",  # 6.14
        "Highlight",  # 6.16
        "Study mode",  # 6.17
        "pill",  # the pill toggle
        "fold the heading and hide the heading's own text",  # 6.17's tip
    ):
        assert words in text, words


def test_whats_new_opens_the_changelog_under_version(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    assert [r.version for r in CHANGELOG] == ["1.4.1"]  # older notes are on GitHub releases
    row = screen.about.version_row
    assert row.title == "Version" and not screen.about.changelog_open  # closed at first
    button = screen.about.changelog_button
    screen.page_scroll.ensureWidgetVisible(button)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert screen.about.changelog_open and button.isChecked()
    shown = "\n".join(label.text() for label in screen.about.changelog_texts)
    assert "Version 1.4.1" in shown and "Version 1.3" not in shown
    assert "A bin on the Notebooks screen" in shown and "Geometry diagrams" in shown
    assert "Fixes" in shown and "arrow keys" in shown
    assert all(label.isVisible() for label in screen.about.changelog_texts)
    assert _focused() is button  # the keyboard stays on the button
    QTest.keyClick(button, Qt.Key.Key_Space)  # and it closes from the keyboard
    assert not screen.about.changelog_open and not button.isChecked()


class _PaintSpy(QObject):
    """Where a widget is each time it paints, in the screen's coordinates."""

    def __init__(self, widget: QWidget, screen: QWidget) -> None:
        super().__init__()
        self.places: list[QPoint] = []
        self._screen = screen
        widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Paint and isinstance(watched, QWidget):
            self.places.append(watched.mapTo(self._screen, QPoint(0, 0)))
        return False


def test_whats_new_opens_without_a_flash(qtbot: QtBot, app: App) -> None:
    screen = _open(app)
    panel, page = screen.about.version_row.details, screen.page_scroll.widget()
    assert panel is not None and page is not None
    heights = [-1]

    def settled() -> bool:  # the page just opened: its rows still find their heights
        heights.append(page.height())
        return heights[-1] == heights[-2]

    qtbot.wait(50)
    qtbot.waitUntil(settled)
    screen.show_category("about")
    spy = _PaintSpy(panel, screen)
    QTest.mouseClick(screen.about.changelog_button, Qt.MouseButton.LeftButton)
    qtbot.wait(50)
    final = panel.mapTo(screen, QPoint(0, 0))
    assert spy.places, "the panel was never painted"
    assert all(place == final for place in spy.places)  # never drawn anywhere else first


def test_the_changelog_is_found_by_the_search_and_opens(app: App) -> None:
    screen = _open(app)
    screen.search.setText("Poisson")  # only in the changelog
    assert [r.title for r in screen.finder.matches] == ["Version"]
    assert screen.about.changelog_open
    screen.search.clear()
    screen.about.set_changelog_open(False)
    screen.search.setText("no tracking")  # in the row itself: the panel stays shut
    assert [r.title for r in screen.finder.matches] == ["Version"]
    assert not screen.about.changelog_open


def test_only_the_section_in_view_is_highlighted(qtbot: QtBot, app: App) -> None:
    screen = _open(app)

    def highlighted() -> list[tuple[str, str]]:
        return [
            (key, tree.itemFromIndex(index).text(0))
            for key, tree in screen.nav.lists.items()
            for index in tree.selectedIndexes()
        ]

    for key, title in (
        ("editor", "Keyboard"),
        ("shortcuts", "Original PDF"),
        ("import", "Cleanup"),
        ("storage", "Version history"),
    ):
        _click_section(screen, key, screen.nav.lists[key].titles().index(title))
        assert highlighted() == [(key, title)], key  # one section, one cell
    tree = screen.nav.lists["storage"]
    assert [i.column() for i in tree.selectedIndexes()] == [0]
    QTest.mouseClick(screen.category_buttons["reader"], Qt.MouseButton.LeftButton)
    assert highlighted() == []  # a category, not a section, is in view
    # Scrolling the page moves the highlight too.
    section = screen.sections("editor")[1]
    content = screen.page_scroll.widget()
    assert content is not None
    screen.page_scroll.verticalScrollBar().setValue(section.mapTo(content, QPoint(0, 0)).y())
    assert highlighted() == [("editor", screen.nav.lists["editor"].titles()[1])]


# Opening without a wait


def test_settings_is_built_in_the_background_after_start(qtbot: QtBot, app: App) -> None:
    window = app.window
    assert window._settings_page is None  # not built at start
    window.activateWindow()
    focus = QApplication.focusWidget()
    window.prepare_settings(delay_ms=0)

    def done() -> bool:
        page, timer = window._settings_page, window._prepare_timer
        return page is not None and page.built and timer is not None and not timer.isActive()

    qtbot.waitUntil(done, timeout=30_000)  # GitHub's Macs have needed over 5 seconds
    page = window._settings_page
    assert page is not None and page.built and not page.isVisible()  # built, not shown
    assert window.current_page() is not page and window.updatesEnabled()
    assert QApplication.focusWidget() is focus  # the student goes on where they were
    rail = window.side_rail
    assert rail is not None
    QTest.mouseClick(rail.button("settings"), Qt.MouseButton.LeftButton)
    assert window.current_page() is page  # the same screen, not a second one
    assert page.nav.isVisible() and page.rows("about")


def test_opening_settings_during_the_background_build_finishes_it(qtbot: QtBot, app: App) -> None:
    window = app.window
    window.prepare_settings(delay_ms=0)
    qtbot.waitUntil(lambda: window._settings_page is not None)
    page = window._settings_page
    assert page is not None
    window._on_rail("settings")  # before every category is built
    assert page.built and window.current_page() is page
    assert page.nav.category_keys() == [c[0] for c in CATEGORIES]
    qtbot.wait(50)  # the background steps that are left do nothing more
    assert len(window._stack.findChildren(SettingsScreen)) == 1


def test_the_section_list_has_one_cell_per_section_until_a_search(app: App) -> None:
    screen = _open(app)
    trees = screen.nav.lists
    assert all(tree.isColumnHidden(1) for tree in trees.values())  # no empty second cell
    screen.search.setText("folder")
    assert not trees["storage"].isColumnHidden(1)  # its counts show
    assert trees["reader"].isColumnHidden(1)  # nothing found there
    screen.search.clear()
    assert all(tree.isColumnHidden(1) for tree in trees.values())


def test_the_list_scroll_bar_stays_inside_the_panel(app: App) -> None:
    screen = _open(app)
    nav = screen.nav
    bar = nav.list_scroll.verticalScrollBar()
    right = bar.mapTo(nav, bar.rect().topRight()).x()
    assert right < nav.width() - 4  # clear of the panel's edge, like the footer
    reset = screen.reset_button
    assert reset.mapTo(nav, reset.rect().topRight()).x() <= nav.width() - 4
