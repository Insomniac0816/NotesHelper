"""Small UI faults that must not come back (task 8.28).

Checks: common notebook names show whole at 100%, 125% and 150% scale, and a long one is
shortened only when the header is full; every drop-down has an arrow, in dark and light; an
empty notebook's panel is one colour up to its round corners; Home's header never overlaps;
text fields have round corners; one spelling, one kind of dots, one date style; the search
hint fits; small buttons are at least 24 px; the style sheet names nothing that no widget
has. Colours are read from painted pixels.
"""

from __future__ import annotations

import ast
import itertools
import math
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRect, QSettings
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QToolButton, QWidget
from pytestqt.qtbot import QtBot

import notes_helper
from notes_helper.app import apply_theme
from notes_helper.core.dates import day_text, moment_text
from notes_helper.core.guide import guide_notes
from notes_helper.core.versions import format_time
from notes_helper.db import Repository, connect
from notes_helper.db.export import ExportResult
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.editor.move_picker import MovePickerPopup
from notes_helper.ui.editor.symbol_picker import SymbolPickerPopup
from notes_helper.ui.graph.saved import changed_text
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import SEARCH_MAX, NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import FADE_MS
from notes_helper.ui.reader import header
from notes_helper.ui.reader.export_popup import ExportPopup
from notes_helper.ui.reader.history_panel import HistoryPanel
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.finder import marked_html
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.shortcuts import SHORTCUTS, tip_keys, tip_text
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens, build_qss
from test_reader_screen import _lecture

SRC = Path(notes_helper.__file__).parent
NAMES = (
    "Mathematics", "Physics", "Chemistry", "Biology", "History", "Geography", "Economics",
    "Psychology", "Philosophy", "Statistics", "Computer Science", "Machine Learning",
    "General Notes", "Linear Algebra", "Calculus", "English Literature", "Accounting", "Law",
    "Anatomy", "Art History", "Empty one",
)  # fmt: skip
THEMES = pytest.mark.parametrize("app", [DARK, LIGHT], ids=["dark", "light"], indirect=True)


class App:
    def __init__(self, qtbot: QtBot, folder: Path, theme: ThemeTokens) -> None:
        self.folder, self.theme = folder, theme
        self.repo = Repository(connect(folder / "library.db"))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = store.AppSettings(settings)
        self.home = NotebooksScreen(self.repo, folder, settings=settings)
        self.importer = ImportScreen(self.repo, folder / "library.db", folder, prefs=self.prefs)
        self.window = MainWindow(self.importer, notebooks_screen=self.home, prefs=self.prefs)
        qtbot.addWidget(self.window)
        self.window.resize(1300, 760)
        self.window.show()
        qtbot.waitExposed(self.window)

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    def settings(self) -> SettingsScreen:
        self.window.open_settings()
        page = self.window.current_page()
        assert isinstance(page, SettingsScreen)
        QApplication.processEvents()
        return page

    def wide(self, width: int) -> None:
        self.window.setMinimumWidth(width)
        self.window.resize(width, 760)
        QApplication.processEvents()
        if self.window.width() != width:
            pytest.skip(f"the screen allows a window of {self.window.width()} px, not {width}")


@pytest.fixture
def app(
    qtbot: QtBot, tmp_path: Path, qapp: QApplication, request: pytest.FixtureRequest
) -> Iterator[App]:
    """The app in Dark, or in the theme a test asks for (``THEMES``)."""
    theme: ThemeTokens = getattr(request, "param", DARK)
    apply_theme(qapp, theme)
    made = App(qtbot, tmp_path, theme)
    yield made
    made.window.close()
    qapp.setStyleSheet("")


class Painted:
    """A window as painted, read by a widget's own points."""

    def __init__(self, window: QWidget) -> None:
        QApplication.processEvents()
        self._window = window
        image = window.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
        self._ratio = image.devicePixelRatio()
        self._pixels = (
            np.frombuffer(image.constBits(), dtype=np.uint32)
            .reshape(image.height(), image.bytesPerLine() // 4)
            .copy()
        )  # rows of 0xffRRGGBB

    def at(self, widget: QWidget, x: float, y: float) -> str:
        """The colour in the middle of ``widget``'s pixel (``x``, ``y``)."""
        corner = widget.mapTo(self._window, QPoint(0, 0))
        column = int((corner.x() + x + 0.5) * self._ratio)
        row = int((corner.y() + y + 0.5) * self._ratio)
        return f"#{int(self._pixels[row, column]) & 0xFFFFFF:06x}"

    def colours(self, widget: QWidget, area: QRect) -> set[str]:
        """Every colour wholly inside ``area`` of ``widget``."""
        corner = widget.mapTo(self._window, area.topLeft())
        left, top = (math.ceil(n * self._ratio) for n in (corner.x(), corner.y()))
        right = math.floor((corner.x() + area.width()) * self._ratio)
        bottom = math.floor((corner.y() + area.height()) * self._ratio)
        found = np.unique(self._pixels[top:bottom, left:right])
        return {f"#{int(value) & 0xFFFFFF:06x}" for value in found}


# The notebook's name in the header

_TITLES = """
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication
from notes_helper.app import apply_theme
from notes_helper.ui.reader.notebook_title import NotebookTitle
from notes_helper.ui.theme import DARK
app = QApplication([])
apply_theme(app, DARK)
title = NotebookTitle()
title.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)  # laid out, but not seen
title.show()
for name in sys.argv[1:]:
    title.set_title(name)
    title.resize(1, 1)
    title.resize(title.sizeHint())
    app.processEvents()
    room = title.contentsRect().width() - title.indent()
    if title.text() != name or QFontMetricsF(title.font()).horizontalAdvance(name) > room:
        print(name, "shows as", ascii(title.text()), "in", room)
"""


@pytest.mark.parametrize("scale", ["1", "1.25", "1.5"])
def test_common_names_show_whole_at_every_scale(qapp: QApplication, scale: str) -> None:
    # A process of its own: Qt reads the scale once, at the start. No window is seen.
    base = qapp.primaryScreen().devicePixelRatio()
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}  # the real fonts
    env |= {"QT_SCALE_FACTOR": str(float(scale) / base), "PYTHONPATH": str(SRC.parent)}
    done = subprocess.run(
        [sys.executable, "-c", _TITLES, *NAMES], env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout == ""


def _open_lecture(app: App) -> ReaderScreen:
    ids = _lecture(app.repo, book := app.repo.create_notebook("Mathematics").id)
    app.window.open_notebook(book, ids["note"])
    return app.reader


def test_the_header_gives_the_name_its_room(app: App) -> None:
    title = _open_lecture(app).title_label
    for name in NAMES:
        title.set_title(name)
        QApplication.processEvents()
        assert title.text() == name
        assert title.fontMetrics().horizontalAdvance(name) < title.width()


@pytest.mark.parametrize("width", [960, 1280, 1440, 1536])
def test_a_long_name_is_shortened_only_when_the_header_is_full(app: App, width: int) -> None:
    reader = _open_lecture(app)
    app.wide(width)
    title, search = reader.title_label, reader.search
    for name in ("Introduction to Computer Science", "Computer Organisation and Design " * 4):
        title.set_title(name)
        QApplication.processEvents()
        shown = reader.header.widgets()
        after = shown[shown.index(search) + 1]
        blank = after.x() - (search.x() + search.width()) - header.SPACE
        assert blank >= 0
        assert title.text() == name or blank == 0, (title.text(), blank)
        if title.width() > header.NAME_MAX:  # only what the search box leaves over
            assert search.width() == header.SEARCH_MAX


def test_a_long_name_shows_whole_and_renaming_moves_nothing(app: App) -> None:
    reader = _open_lecture(app)
    app.wide(1536)
    reader.note_list.rename_notebook("Introduction to Computer Science")
    QApplication.processEvents()
    assert reader.title_label.text() == "Introduction to Computer Science"
    name, search = reader.title_label.geometry(), reader.search.geometry()
    assert reader.note_list.start_notebook_rename()
    QApplication.processEvents()
    field = reader.name_edit.geometry()
    assert (field.x(), field.width()) == (name.x(), name.width())
    assert reader.search.geometry() == search


@THEMES
def test_selected_text_in_a_field_can_be_read(app: App) -> None:
    reader = _open_lecture(app)
    assert reader.note_list.start_notebook_rename() and reader.name_edit.hasSelectedText()
    field = reader.name_edit
    colours = Painted(app.window).colours(field, field.rect().adjusted(0, 0, 0, -4))
    # All of the name is selected, so its letters are the only text there.
    assert {app.theme.accent_soft, app.theme.text} <= colours


# Drop-downs


@THEMES
def test_every_drop_down_has_an_arrow(app: App) -> None:
    theme = app.theme
    app.window.open_getting_started()  # the import pop-up has a list only from here
    screens: list[QWidget] = [app.importer, app.settings()]
    boxes = [box for screen in screens for box in screen.findChildren(QComboBox)]
    assert len(boxes) > 5
    for box in boxes:
        assert isinstance(box, Dropdown), box.accessibleName()
    combo = app.importer.notebook_combo
    app.window.leave_settings()
    app.reader.import_action.trigger()
    QTest.qWait(FADE_MS + 100)
    assert app.importer.is_open and combo.isVisible()
    painted = Painted(app.window)
    colours = painted.colours(combo, combo.arrow_rect())
    assert theme.surface in colours
    background = QColor(theme.surface).lightness()
    arrow = max(abs(QColor(c).lightness() - background) for c in colours)
    assert arrow > 60  # drawn, and easy to see
    left = combo.arrow_rect().translated(-24, 0)
    assert painted.colours(combo, left) == {theme.surface}


# An empty notebook


@THEMES
def test_an_empty_notebook_is_one_panel(app: App) -> None:
    theme = app.theme
    app.window.open_notebook(app.repo.create_notebook("Physics").id)
    assert app.reader.is_empty()
    panel = app.window.findChild(QWidget, "readerPanel")
    assert panel is not None
    zone = app.reader.drop_zone
    top = zone.mapTo(panel, QPoint(0, 0))
    w, h = panel.width(), panel.height()
    painted = Painted(app.window)
    round_ = 26  # past the 24 px corners
    around = (
        QRect(round_, 1, w - 2 * round_, top.y() - 3),  # above the drop zone
        QRect(1, round_, top.x() - 3, h - 2 * round_),  # left of it
        QRect(w - 20, round_, 18, h - 2 * round_),  # the right edge
        QRect(round_, h - 20, w - 2 * round_, 18),  # the bottom edge
    )
    for area in around:
        assert painted.colours(panel, area) == {theme.surface}, area
    for x, y in itertools.product((1, w - 2), (1, h - 2)):
        assert painted.at(panel, x, y) == theme.window_bg  # still round
    for x, y in itertools.product((9, w - 10), (9, h - 10)):
        assert painted.at(panel, x, y) == theme.surface  # and filled up to the curve


# Home's header


def test_homes_header_never_overlaps(app: App) -> None:
    home = app.home
    app.repo.create_notebook("Physics")
    home.reload()
    home.count_pill.setText("128 notebooks")
    row = [home.count_pill, home.search, home.sort_button, home.appearance_button, home.new_button]
    for width in range(960, 1101, 20):
        app.wide(width)
        for left, right in itertools.pairwise(row):
            assert left.geometry().right() < right.geometry().left(), width
        assert home.new_button.geometry().right() <= home.width()
        assert home.search.width() >= home.search.minimumWidth()
    app.wide(1300)
    assert home.search.width() == SEARCH_MAX  # as wide as before where there is room


# One spelling


def _texts() -> Iterator[tuple[str, int, str]]:
    """Every text in the source that is not a docstring: file, line, text."""
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        blocks = (ast.Module, ast.ClassDef, ast.FunctionDef)
        docs = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, blocks) and node.body and isinstance(node.body[0], ast.Expr)
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or id(node) in docs:
                continue
            if isinstance(node.value, str):
                yield path.relative_to(SRC).as_posix(), node.lineno, node.value


# Style sheets, and the names that theme files, LaTeX and stored covers use.
_CODE = re.compile(r"[-\w]*colors?\s*:|\"colors\"|^(math)?colors?$|^\w+Colors$|^colou\?r$")


def test_students_see_colour_only() -> None:
    seen = [
        (file, line, text)
        for file, line, text in _texts()
        if file != "ui/theme/qss.py" and re.search(r"\bcolors?\b", _CODE.sub("", text), re.I)
    ]
    assert seen == []


def test_settings_finds_both_spellings(app: App) -> None:
    screen = app.settings()
    found = {}
    for typed in ("color", "colour", "Colors", "colours"):
        screen.search.setText(typed)
        found[typed] = list(screen.finder.matches)
        assert (
            screen.appearance.style_row in found[typed]
        )  # "Colours for the whole app...", not shown
        assert (
            "<span" in screen.appearance.customise_row.description_label.text()
        )  # marked where it shows
    assert found["color"] == found["colour"] and found["Colors"] == found["colours"]
    assert screen.appearance.customise_row in found["color"]


def test_the_match_is_marked_as_the_app_spells_it() -> None:
    marked = marked_html("Your own colours.", "color", "#111111", "#eeeeee")
    assert marked is not None and ">colour</span>s." in marked
    assert marked_html("Your own colours.", "colt", "#111111", "#eeeeee") is None


# One kind of dots


def test_students_see_one_kind_of_dots() -> None:
    three = [t for t in _texts() if "..." in t[2]]
    assert three == []


def test_the_guide_and_the_shortcuts_name_the_buttons_as_they_are() -> None:
    guide = repr(guide_notes(tip_keys, tip_text))
    assert "..." not in guide
    for button in ("Move under…", "Export…", "Back up…", "Restore…", "Import theme…"):
        assert button in guide, button
    labels = [f"{item.label} {item.description}" for item in SHORTCUTS]
    assert any("Move under…" in label for label in labels)
    assert not any("..." in label for label in labels)


# Text fields


def _assert_round(field: QLineEdit, window: QWidget) -> None:
    painted = Painted(window)
    behind = painted.at(field, -2, field.height() // 2)
    edge = painted.at(field, 0, field.height() // 2)
    assert edge != behind  # the field has a border there
    for x, y in itertools.product((0, field.width() - 1), (0, field.height() - 1)):
        assert painted.at(field, x, y) == behind, (field.objectName(), x, y)


@THEMES
def test_text_fields_have_round_corners(app: App, qtbot: QtBot) -> None:
    book = app.repo.create_notebook("Physics")
    app.home.reload()
    popup = app.home.new_notebook()
    qtbot.waitUntil(popup.isVisible)
    _assert_round(popup.name_edit, popup)
    popup.reject()
    pieces: list[tuple[QWidget, QLineEdit]] = []
    export = ExportPopup("Lecture 1", app.folder, lambda path: ExportResult(path, (), (), {}))
    pieces.append((export, export.name_edit))
    move = MovePickerPopup([], 1)
    pieces.append((move, move.search))
    symbols = SymbolPickerPopup([], app.window.font())
    pieces.append((symbols, symbols.search))
    history = HistoryPanel()
    pieces.append((history, history.name_field))
    for window, field in pieces:
        qtbot.addWidget(window)
        window.resize(480, 420)
        field.show()
        window.show()
        qtbot.waitExposed(window)
        _assert_round(field, window)
        window.hide()
    tags = app.home.edit_tags(book.id)
    assert tags is not None
    qtbot.waitUntil(tags.isVisible)
    _assert_round(tags.field, tags)
    tags.reject()


# Dates


def test_one_date_style() -> None:
    moment = datetime(2026, 12, 3, 16, 14).astimezone()
    assert day_text(moment) == "3 Dec 2026"
    assert moment_text(moment) == "3 Dec 2026, 16:14"
    now = datetime.now(UTC)
    old = now - timedelta(days=40)
    assert changed_text(format_time(old), now=now) == day_text(old)  # a saved graph


def test_the_last_backup_has_the_same_style(app: App) -> None:
    made = datetime(2026, 12, 23, 16, 14).astimezone()
    app.prefs.set(store.LAST_BACKUP, made.isoformat(timespec="seconds"))
    row = app.settings().storage.backup.last_backup_row
    assert row.description_label.text() == "23 Dec 2026, 16:14"


# The reader's search box


def test_the_search_hint_fits(app: App) -> None:
    ids = _lecture(app.repo, book := app.repo.create_notebook("Mathematics").id)
    app.window.open_notebook(book, ids["note"])
    search = app.reader.search
    for width in (1536, 960):
        app.wide(width)
        magnifier = search.findChildren(QToolButton)[0].geometry().right()
        room = search.width() - magnifier - 16  # the padding at the right
        assert search.fontMetrics().horizontalAdvance(search.placeholderText()) <= room, width
    for name in ("next_match", "previous_match"):
        assert tip_keys(name) in search.toolTip()


# Small buttons, and names for a screen reader


def test_small_buttons_are_easy_to_hit(app: App) -> None:
    screen = app.settings()
    folds = [entry.fold_button for entry in screen.nav.entries.values()]
    corners = list(screen.notemate.corner_picker.buttons.values())
    assert folds and len(corners) == 4
    for button in (*folds, *corners):
        assert button.width() >= 24 and button.height() >= 24
    box = screen.notemate.corner_picker.screen_box.rect()
    for one, other in itertools.combinations(corners, 2):
        assert not one.geometry().intersects(other.geometry())
    assert all(box.contains(corner.geometry()) for corner in corners)


def test_fields_say_what_they_are(app: App) -> None:
    assert app.home.search.accessibleName() == "Search notebooks and notes"
    app.home.set_search_notes(False)
    assert app.home.search.accessibleName() == "Search notebooks"
    assert app.importer.notebook_combo.accessibleName() == "Notebook"
    assert app.importer.notebook_name.accessibleName() == "Name of the new notebook"


# The style sheet


def test_the_style_sheet_names_only_what_exists() -> None:
    sheet = build_qss(DARK, glass=True)
    code = "\n".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.py") if p.stem != "qss")
    names = set(re.findall(r"#([A-Za-z]\w+)(?=[^;{}]*\{)", sheet)) - {"qt_scrollarea_viewport"}
    roles = set(re.findall(r'role="(\w+)"', sheet))
    assert len(names) > 50 and len(roles) > 10
    assert [n for n in sorted(names | roles) if f'"{n}"' not in code] == []
