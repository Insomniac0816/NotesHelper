"""Full screen for a note and for the Workshop's graph sketcher (task 9.26), as in
``docs/design/Reader and Workshop — Full screen.svg``.

``FullScreen`` belongs to the window: it hides the side rail, asks the page on show to hide
what is around the note or the graph (``FullPage.set_full_screen``), and makes the window
fill the screen. ``leave`` puts all of it back: the window maximised or not, and the keyboard
where it was, unless the student moved it meanwhile. The window's own state leads, so the
green button on macOS does the same as the key (``window_state_changed``). A window that
filled the screen already (the green button on Home) stays so when the page's full screen
ends.

Another screen ends it (``page_changed``), and coming back does not start it again. Escape
does its usual job first: only what nothing else took reaches ``escape``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtWidgets import QStackedWidget, QToolButton, QWidget
from shiboken6 import isValid

from notes_helper.ui.shortcuts import set_tip
from notes_helper.ui.themed import set_icon

NAME: Final = "full_screen"  # the shortcut's, and the icon's
ENTER_TEXT: Final = "Full screen"
LEAVE_TEXT: Final = "Leave full screen"


def show_state(button: QToolButton, on: bool) -> None:
    """The one button that enters full screen and leaves it."""
    text = LEAVE_TEXT if on else ENTER_TEXT
    set_icon(button, icon_name(on), "text")
    set_tip(button, NAME, f"{text} ({{keys}})")
    button.setAccessibleName(text)


def icon_name(on: bool) -> str:
    return "full_screen_exit" if on else "full_screen"


class FullPage(Protocol):
    """A screen that can fill the display."""

    def can_fill_screen(self) -> bool:
        """Whether it shows a note, or the graph sketcher, now."""

    def set_full_screen(self, on: bool) -> None:
        """Hide what is around the note or the graph, or show it again."""

    def stays_shown(self, widget: QWidget) -> bool:
        """Whether ``widget``, which has the keyboard, still shows in full screen."""

    def take_focus(self) -> None:
        """The keyboard to the note or the graph."""

    def close_one(self) -> bool:
        """Escape, with the keyboard on something that has no use for it: close or clear
        what is open on the page. False if there is nothing."""


@dataclass(frozen=True)
class _Before:
    """What to put back."""

    page: FullPage
    states: Qt.WindowState
    focus: QWidget | None
    landed: QWidget | None  # where the keyboard went as full screen began


class FullScreen(QObject):
    def __init__(
        self, window: QWidget, rail: QWidget, stack: QStackedWidget, pages: Sequence[FullPage]
    ) -> None:
        """``pages``: the pages of ``stack`` that can fill the display."""
        super().__init__(window)
        self._rail = rail
        self._stack = stack
        self._pages = tuple(pages)
        self._before: _Before | None = None

    @property
    def _window(self) -> QWidget:
        window = self.parent()  # not kept: this must not keep the window alive
        assert isinstance(window, QWidget)
        return window

    def _page(self) -> FullPage | None:
        """The page on show, None if it has no full screen."""
        current: object = self._stack.currentWidget()
        return next((page for page in self._pages if page is current), None)

    @property
    def on(self) -> bool:
        return self._before is not None

    def allowed(self) -> bool:
        page = self._page()
        return page is not None and page.can_fill_screen()

    @Slot()
    def toggle(self) -> None:
        if self.on:
            self.leave()
        else:
            self.enter()

    def enter(self) -> None:
        window = self._window
        self._start(window.windowState())
        if self.on and not window.isFullScreen():
            # With the other states kept: a maximised window is maximised again after.
            window.setWindowState(window.windowState() | Qt.WindowState.WindowFullScreen)

    def _start(self, states: Qt.WindowState) -> None:
        page = self._page()
        if self.on or page is None or not page.can_fill_screen():
            return
        focus = self._window.focusWidget()
        if focus is None or not page.stays_shown(focus):
            page.take_focus()  # first: hiding what has the focus would send it anywhere
        self._before = _Before(page, states, focus, self._window.focusWidget())
        self._rail.hide()
        page.set_full_screen(True)

    @Slot()
    def leave(self, *, focus: bool = True) -> None:
        """``focus`` False: the keyboard is on its way to another screen."""
        before = self._before
        if before is None:
            return
        self._drop(focus=focus)
        window, full = self._window, Qt.WindowState.WindowFullScreen
        if window.isFullScreen() and not before.states & full:
            maximised = before.states & Qt.WindowState.WindowMaximized
            window.setWindowState((window.windowState() & ~full) | maximised)

    def _drop(self, *, focus: bool) -> None:
        before, self._before = self._before, None
        if before is None:
            return
        self._rail.show()
        before.page.set_full_screen(False)
        if not focus:
            return
        now, old = self._window.focusWidget(), before.focus
        moved = old is not before.landed and now is before.landed
        if moved and old is not None and isValid(old) and old.isVisible():
            old.setFocus(Qt.FocusReason.OtherFocusReason)
        elif now is None or not now.isVisible():
            before.page.take_focus()

    def window_state_changed(self) -> None:
        """The window's state changed, perhaps by the system: the green button on macOS."""
        window = self._window
        if window.isMinimized():
            return
        if not window.isFullScreen():
            self._drop(focus=True)
        elif not self.on:
            self._start(window.windowState() & ~Qt.WindowState.WindowFullScreen)

    @Slot()
    def page_changed(self) -> None:
        """Another screen, or another tool of the Workshop, shows now."""
        before = self._before
        if before is not None and (
            self._page() is not before.page or not before.page.can_fill_screen()
        ):
            self.leave(focus=False)

    def escape(self) -> bool:
        """Escape that nothing took. False if full screen is not on."""
        before = self._before
        if before is None:
            return False
        if not before.page.close_one():
            self.leave()
        return True
