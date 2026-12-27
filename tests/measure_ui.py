"""Temporary (task 9.20): the sizes behind the Mac failures. Not collected by default."""

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

import test_outline_ui as outline
import test_settings_v11 as settings_tests
import test_small_window as small
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.sidebar import SIDEBAR_WIDTH
from test_outline_ui import _theme as _theme
from test_outline_ui import setup as setup
from test_settings_v11 import app as wide_app  # noqa
from test_small_window import app as small_app

wide_app, small_app = wide_app, small_app


def say(*parts):
    print("MEASURE", *(ascii(p) if isinstance(p, str) and not p.isascii() else p for p in parts), flush=True)


def test_screen(qapp):
    s = qapp.primaryScreen()
    say("screen", s.size(), "available", s.availableGeometry(), "ratio", s.devicePixelRatio())
    say("font", qapp.font().family(), qapp.font().pointSizeF(), "style", qapp.style().name())


def _chain(page: QWidget, room: int):
    """The widgets whose least width does not leave them inside the page."""
    for w in page.findChildren(QWidget):
        if not w.isVisible():
            continue
        x = w.mapTo(page, QPoint(0, 0)).x()
        least = max(w.minimumSizeHint().width(), w.minimumWidth())
        if x + least > room - 24:
            say("  wide", x, least, w.width(), type(w).__name__, w.objectName(), ascii(getattr(w, "text", str)())[:50])


def test_width(small_app, tmp_path: Path):
    small_app.wide(1500)
    screen = small._settings(small_app)
    for count in (0, 1):
        small._add_notemates(small_app, screen, tmp_path, count)
        for width in (1500, 960):
            small_app.wide(width)
            QApplication.processEvents()
            page = screen.page_scroll.widget()
            room = screen.page_scroll.viewport().width()
            say("pictures", count, "asked", width, "window", small_app.window.width(), "screen", screen.width(),
                "page", page.width(), "room", room, "least", page.minimumSizeHint().width(),
                "columns", screen.style_picker.columns)
        _chain(page, room)


def test_columns(wide_app):
    screen = settings_tests._open(wide_app)
    say("settings", screen.width(), "window", wide_app.window.width(), "picker", screen.style_picker.width(),
        "columns", screen.style_picker.columns)


def test_flash(qtbot, wide_app):
    screen = settings_tests._open(wide_app)
    screen.show_category("about")
    panel = screen.version_row.details
    spy = settings_tests._PaintSpy(panel, screen)
    bar = screen.page_scroll.verticalScrollBar()
    say("before", bar.value(), bar.maximum(), screen.page_scroll.widget().height())
    steps = []
    bar.valueChanged.connect(lambda v: steps.append(("scroll", v, len(spy.places))))
    bar.rangeChanged.connect(lambda a, b: steps.append(("range", b, len(spy.places))))
    QTest.mouseClick(screen.changelog_button, Qt.MouseButton.LeftButton)
    say("after click", bar.value(), bar.maximum(), screen.page_scroll.widget().height(), panel.mapTo(screen, QPoint(0, 0)))
    qtbot.wait(300)
    say("places", spy.places, "final", panel.mapTo(screen, QPoint(0, 0)), bar.value(), bar.maximum())
    say("steps", steps)


def test_split(qtbot, setup):
    ids = outline._start(setup)
    reader = setup.reader
    outline._kept_pdf(setup, ids["note"])
    reader.reload_note()
    outline._ready(qtbot, reader)
    say("reader", reader.size(), "window", reader.window().size())
    reader.set_pdf_mode(PdfMode.SPLIT)
    say("split least", reader.splitter.minimumSizeHint().width(), "note", reader.note_panel.minimumSizeHint().width(),
        "pdf", reader.pdf_pane.minimumSizeHint().width(), "sidebar", SIDEBAR_WIDTH, reader.sidebar.is_open)
