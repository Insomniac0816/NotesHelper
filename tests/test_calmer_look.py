"""The calmer look (task 9.30): boxes only where they mean something, icon buttons filled only
in use, and Settings saying things once, while its search finds all it found before."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.callout import Callout
from notes_helper.core.model import NodeType
from notes_helper.core.theme_styles import StyleName
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.page_rows import CARD_PAD_Y
from notes_helper.ui.reader.row_look import GUTTER
from notes_helper.ui.settings.page_shortcuts import SHORTCUTS_EXPLAINED
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.theme import build_qss, current_tokens
from notes_helper.ui.themed import apply_theme, tokens_for
from test_formatting_ui import Window, _theme  # noqa: F401 (fixture)
from test_settings_screen import App
from test_settings_v11 import _open, app  # noqa: F401 (fixture)


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


# A: a plain block has no box


def _callout(window: Window, node_id: int, preset: Callout | None) -> None:
    window.editor.set_callout([node_id], preset)
    QApplication.processEvents()


def test_a_block_has_no_box_until_it_is_a_callout(window: Window) -> None:
    view = window.reader.note_view
    block = next(n.id for n in window.editor.tree.walk() if n.type is NodeType.BLOCK)
    row, card = view.row(block), view.card(block)
    assert row is not None and card is not None
    page = card.parentWidget()
    assert page is not None

    def place() -> tuple[int, int]:
        at = row.mapTo(page, QPoint(0, 0))
        return at.x() - card.x(), at.y() - card.y()

    assert not card.boxed and place() == (0, 0)  # in line with the headings
    _callout(window, block, Callout.TIP)
    assert view.card(block) is card and card.boxed and place() == (GUTTER, CARD_PAD_Y)
    window.editor.undo()
    QApplication.processEvents()
    assert not card.boxed and card.callout is None and place() == (0, 0)


# B: icon buttons


def _colour_inside(widget: QWidget, window: QWidget) -> QColor:
    """The colour of a button near its left edge, inside its ring and clear of its icon."""
    image: QImage = window.grab().toImage()
    ratio = image.devicePixelRatio()
    at = widget.mapTo(window, QPoint(6, widget.height() // 2))
    return image.pixelColor(round(at.x() * ratio), round(at.y() * ratio))


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("style", list(StyleName))
def test_a_header_button_is_filled_only_in_use(
    window: Window, qapp: QApplication, style: StyleName, theme: str
) -> None:
    tokens = tokens_for(theme, style)
    apply_theme(qapp, tokens)
    window.reader.leave_edit_mode()
    button = window.reader.more_button
    window.reader.search.setFocus()
    QApplication.processEvents()
    assert _colour_inside(button, window.reader) == QColor(tokens.window_bg)
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QApplication.processEvents()
    assert _colour_inside(button, window.reader) == QColor(tokens.surface_raised)
    edge = window.reader.grab().toImage()
    ratio = edge.devicePixelRatio()
    at = button.mapTo(window.reader, QPoint(1, button.height() // 2))
    ring = edge.pixelColor(round(at.x() * ratio), round(at.y() * ratio))
    assert ring == QColor(tokens.accent)
    # Edit keeps its fill
    assert _colour_inside(window.reader.edit_button, window.reader) == QColor(tokens.surface_raised)


def test_over_a_wallpaper_the_buttons_and_counts_keep_a_fill() -> None:
    plain, glass = (build_qss(current_tokens(), glass=g) for g in (False, True))
    rule = 'QToolButton[role="iconRound"], QFrame#viewModes, QPushButton#studyToggle {'
    assert rule in glass and rule not in plain
    assert 'QLabel[role="count"], QLabel#noteResultsCount {' in glass


def test_the_sidebar_says_notes(window: Window) -> None:
    assert window.reader.sidebar.title_label.text() == "Notes"
    assert window.reader.title_label.text() == "General Notes"


# C and D: Settings


def test_settings_says_nothing_twice(app: App) -> None:  # noqa: F811
    screen = _open(app)
    for key in screen.category_buttons:
        for section in screen.sections(key):
            title, first = section.title_label, section.rows[0].title
            shown = not title.isHidden()
            assert not (shown and first.casefold().startswith(title.text().casefold())), first
            assert section.accessibleName() == title.text()
    names = {label.text() for label in screen.findChildren(QLabel) if label.isVisible()}
    assert not {"APP", "READING", "EDITING", "LIBRARY", "OTHER"} & names


def test_a_setting_is_found_by_the_sentence_it_no_longer_shows(app: App) -> None:  # noqa: F811
    screen = _open(app)
    quiet = [row for row in screen.rows() if row.found_by]
    assert len(quiet) > 60
    for row in quiet:
        assert row.description_label.isHidden(), row.title
        assert screen.finder.is_match(row, row.found_by.casefold()), row.title
    screen.search.setText("room between the lines")
    assert [row.title for row in screen.finder.matches] == ["Line spacing"]
    assert screen.finder.matches[0].property("match") == "current"


def test_a_shortcut_that_needs_words_keeps_them() -> None:
    names = {item.name for item in shortcuts.SHORTCUTS}
    assert names >= SHORTCUTS_EXPLAINED


def test_a_quiet_row_shows_a_problem_and_is_quiet_again(app: App) -> None:  # noqa: F811
    screen = _open(app)
    row = screen.appearance.style_row
    height = row.sizeHint().height()
    screen.kit.set_description(row, "This file can't be read.", warning=True)
    assert row.description_label.isVisible() and row.sizeHint().height() > height
    screen.kit.set_description(row, "")
    QApplication.processEvents()
    assert row.description_label.isHidden() and row.sizeHint().height() == height


def _title_colour(screen: SettingsScreen, title: str) -> QColor:
    label = next(row for row in screen.rows() if row.title == title).title_label
    label.ensurePolished()
    return label.palette().color(label.foregroundRole())


def test_the_names_are_grey_only_on_settings_that_are_off(app: App) -> None:  # noqa: F811
    screen = _open(app)
    tokens = current_tokens()
    assert _title_colour(screen, "Line spacing") == QColor(tokens.text)
    assert not screen.storage.backup.keep_row.isEnabled()  # automatic backups are off
    assert _title_colour(screen, "Keep") == QColor(tokens.text_muted)
