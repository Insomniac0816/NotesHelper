"""Shared pytest options, and the clean-up after each test."""

from __future__ import annotations

import gc
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import pdfium_guard
from notes_helper.core.settings_defs import Motion
from notes_helper.core.theme_styles import imported_styles, set_imported_styles
from notes_helper.ui import motion

pdfium_guard.install()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Write the golden files of the Markdown export tests instead of comparing them.",
    )


@pytest.fixture(autouse=True)
def _no_motion() -> Iterator[None]:
    """Tests run with Interface motion off (task 7.8), whatever the computer's setting;
    the animation tests turn it on themselves."""
    motion.set_override(Motion.OFF)
    yield
    motion.finish_all()
    motion.set_override(Motion.OFF)


@pytest.fixture
def tab_reaches_buttons(qapp: QApplication) -> Iterator[None]:
    """Tab goes to buttons too: on a Mac only with "Keyboard navigation" on in its settings."""
    hints = QGuiApplication.styleHints()
    before = hints.tabFocusBehavior()
    hints.setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    yield
    hints.setTabFocusBehavior(before)


@pytest.fixture(autouse=True)
def _no_imported_styles() -> Iterator[None]:
    """Imported styles (task 7.19) are app-wide: none before or after each test."""
    set_imported_styles(())
    yield
    if imported_styles():
        set_imported_styles(())


@pytest.fixture(autouse=True)
def _pdfium_lock_held() -> Iterator[None]:
    """A test fails if anything called pdfium without the lock, on any thread (task 9.20)."""
    pdfium_guard.unlocked.clear()
    yield
    calls = pdfium_guard.unlocked[:]
    assert not calls, f"{len(calls)} pdfium calls without PDFIUM_LOCK, first: {calls[0]}"


@pytest.fixture(autouse=True)
def _delete_leftover_widgets(_pdfium_lock_held: None) -> Iterator[None]:
    """After each test, delete the widgets it left alive (task 7.1).

    ``qtbot.addWidget`` closes a widget but does not delete it, and the deferred deletes
    are never run, so widgets piled up across a test session. Each test's
    ``QApplication.setStyleSheet`` then restyled all of them, and every test was slower
    than the one before (CLEANUP_v1.md item 1)."""
    yield
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
