"""Switching the theme while the app runs (task 5.2).

``apply_theme()`` styles the whole app from a set of tokens: it rebuilds the style sheet,
draws every themed icon again in the new colours and fires ``theme_signal().changed`` for
widgets that keep colours of their own (cached text layouts, icons whose colour depends
on a state).

An icon set with ``set_icon()`` remembers its name and colour token, so it follows the
theme by itself. ``tokens_for()`` turns the Theme setting into tokens; "system" follows the
operating system's light or dark mode. Task 7.6 adds the style, its accent and True black,
which pick the tokens within the light or dark version.

A switch styles what is on screen first and the rest while the app is idle (task 8.33):
see ``theme_container()``.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from functools import lru_cache
from typing import Final

from PySide6.QtCore import QChildEvent, QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPalette, QWindow
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLineEdit,
    QToolTip,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.core import design_scale
from notes_helper.core.theme_styles import AccentName, StyleName, resolve
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import DARK, ThemeTokens, build_qss, current_tokens
from notes_helper.ui.theme import set_current_tokens as _set_tokens

ICON_PROPERTY: Final = "themedIcon"


class _ThemeSignal(QObject):
    changed = Signal()


_signal: _ThemeSignal | None = None


def theme_signal() -> _ThemeSignal:
    """``changed`` fires after the app has been styled with another theme."""
    global _signal
    if _signal is None:
        _signal = _ThemeSignal()
    return _signal


def system_is_light() -> bool:
    app = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Light


def is_light(choice: str) -> bool:
    """Whether a Theme setting value ("light", "dark" or "system") means the light version
    now."""
    if choice == "light":
        return True
    return choice == "system" and system_is_light()


def tokens_for(
    choice: str,
    style: str = StyleName.DEFAULT,
    accent: AccentName = AccentName.OWN,
    *,
    true_black: bool = False,
) -> ThemeTokens:
    """The tokens for a Theme setting value ("light", "dark" or "system") in ``style`` with
    ``accent``; ``true_black`` blackens the dark version only."""
    return resolve(style, accent, light=is_light(choice), true_black=true_black)


# Where the theme's style sheet goes (task 7.6, to switch styles quickly). Changing the
# application's sheet re-polishes every widget through a new style object: with the app
# built (about 2,000 widgets) that took seconds, four to five times longer than the same
# sheet on each window. So the application gets the theme's sheet only while that is cheap
# (few widgets: at startup, before the window is built, and in tests), which windows made
# later inherit; once there are more, a switch puts the sheet on each window instead,
# where it wins over the application's older one. Tooltips have no parent window: they
# always take their colours from the tooltip palette, set on every switch.
CHEAP_WIDGETS: Final = 400  # up to this many widgets, the application's sheet is changed
TOOLTIP_RULE: Final = f"""
QToolTip {{
    background-color: palette(tool-tip-base);
    color: palette(tool-tip-text);
    border: 1px solid palette(mid);
    border-radius: {design_scale.SMALL}px;
    padding: 5px 8px;
}}
"""
THEMED_PROPERTY: Final = "themedSheet"  # set on a window whose sheet apply_theme gave it
CONTAINER_PROPERTY: Final = "themeContainer"  # see theme_container()
GLASS_PROPERTY: Final = "wallpaper"  # True on a screen with a wallpaper behind it
# Set on the application once it has the Fusion style; ``style().name()`` cannot tell, as a
# style sheet wraps the style.
FUSION_PROPERTY: Final = "fusionStyle"
# Widgets that macOS gives a font of its own (13 px for a label, 10 for a tool button), which
# wins over the application's. On Windows they have the application's; lists and menus have
# the system's (12 px) on both.
MAC_FONT_CLASSES: Final = (
    "QLabel",
    "QPushButton",
    "QToolButton",
    "QCheckBox",
    "QRadioButton",
    "QComboMenuItem",
    "QComboLineEdit",
)


def app_sheet(tokens: ThemeTokens) -> str:
    """The application's style sheet for ``tokens``."""
    return build_qss(tokens) + TOOLTIP_RULE


def _set_mac_fonts(app: QApplication) -> None:
    """Give those widgets the application's font. (PySide's hints say bytes: it takes str.)"""
    font = app.font()
    for name in MAC_FONT_CLASSES:
        if app.font(name) != font:  # type: ignore[call-overload]
            app.setFont(font, name)  # type: ignore[arg-type]


def apply_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    """Style the whole application from ``tokens``, now or while it runs. See
    ``CHEAP_WIDGETS`` for where the style sheet goes."""
    changed = current_tokens() != tokens
    _set_tokens(tokens)  # for widgets that paint colours themselves
    if not app.property(FUSION_PROPERTY):  # once: with a style sheet on, setStyle is slow
        app.setStyle("Fusion")  # same base look on macOS and Windows; QSS sits on top
        app.setProperty(FUSION_PROPERTY, True)
    font = app.font()  # text no rule gives a size (task 9.16): the system's is another one
    if font.pixelSize() != design_scale.BODY:
        font.setPixelSize(design_scale.BODY)
        app.setFont(font)
    tips = QPalette(QToolTip.palette())
    tips.setColor(QPalette.ColorRole.ToolTipBase, QColor(tokens.surface_raised))
    tips.setColor(QPalette.ColorRole.ToolTipText, QColor(tokens.text))
    tips.setColor(QPalette.ColorRole.Mid, QColor(tokens.border))
    QToolTip.setPalette(tips)
    windows = app.topLevelWidgets()
    if len(app.allWidgets()) <= CHEAP_WIDGETS:
        sheet = app_sheet(tokens)
        if app.styleSheet() != sheet:
            app.setStyleSheet(sheet)
        for window in windows:  # they inherit it now
            for widget in (window, *theme_parts(window)):
                if widget.property(GLASS_PROPERTY):
                    _put_sheet(widget, _sheet_for(widget))
                elif widget.property(THEMED_PROPERTY):
                    widget.setStyleSheet("")
                    widget.setProperty(THEMED_PROPERTY, False)
    else:
        for window in windows:
            if window.parentWidget() is None:
                _restyler().restyle(window)
    if sys.platform == "darwin":
        _set_mac_fonts(app)  # after the style sheet: a new one brings the system's back
    refresh_icons()
    if changed:
        theme_signal().changed.emit()
    for widget in app.allWidgets():
        widget.update()


def style_window(window: QWidget) -> None:
    """Give ``window``, made after the theme was applied, the theme's style sheet if it
    cannot inherit it: when the application holds an older theme's sheet (see
    ``CHEAP_WIDGETS``). Nothing while no theme was applied."""
    app = QApplication.instance()
    if not isinstance(app, QApplication) or not app.styleSheet():
        return
    if window.parentWidget() is None and app.styleSheet() != app_sheet(current_tokens()):
        _put_sheet(window, build_qss(current_tokens()))


def _put_sheet(widget: QWidget, sheet: str) -> None:
    """Put the theme's ``sheet`` on ``widget``, a window or a part of one (see
    ``theme_container``); its children, menus and pop-ups with it as parent take it from
    there. A widget with a style sheet of its own is left as it is."""
    old = widget.styleSheet()
    if old == sheet or (old and not widget.property(THEMED_PROPERTY)):
        return
    widget.setProperty(THEMED_PROPERTY, True)
    widget.setStyleSheet(sheet)


# Styling what is on screen first (task 8.33). Qt styles a widget's whole tree again when
# its sheet changes, and the window's is about 2,400 widgets, most of them in Settings
# and out of view: over half a second with the app frozen. So the window's big containers
# are marked with ``theme_container()``. They are see-through and look the same in every
# theme (the window paints the colour behind them), so they never need the new sheet:
# it goes on each part inside them instead, the parts on screen at once and the others
# one by one while the app is idle, or as soon as they come into view.
#
# A click waits while a part is being styled, at about half a millisecond a widget. So a part
# should stay small (``SettingsSection`` splits a long one), the nearest to the view go
# first, and the rest pause while the student clicks, scrolls or types (task 9.17).

PAUSE_MS: Final = 250  # how long work out of view waits after a click, scroll or key
INPUT_EVENTS: Final = frozenset(
    {
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.Wheel,
        QEvent.Type.KeyPress,
    }
)


def theme_container(*widgets: QWidget) -> None:
    """Mark widgets that only hold others. Each child that is not a container itself is
    a part, styled on its own, one added later too. A container must sit in another, up
    to the window, and draw nothing of its own; the window paints ``window_bg``."""
    for widget in widgets:
        widget.setProperty(CONTAINER_PROPERTY, True)
        widget.setAutoFillBackground(False)
        widget.installEventFilter(_restyler())


def theme_parts(widget: QWidget) -> Iterator[QWidget]:
    """The parts under the container ``widget``; none if it is not one."""
    if not widget.property(CONTAINER_PROPERTY):
        return
    for child in widget.children():
        if isinstance(child, QWidget):
            if child.property(CONTAINER_PROPERTY):
                yield from theme_parts(child)
            else:
                yield child


def is_theme_part(widget: QWidget) -> bool:
    parent = widget.parentWidget()
    return parent is not None and bool(parent.property(CONTAINER_PROPERTY))


def set_glass(widget: QWidget, on: bool) -> None:
    """Style ``widget``, a screen, for a wallpaper behind it, or as usual again."""
    widget.setProperty(GLASS_PROPERTY, on)
    if on:
        _put_sheet(widget, _sheet_for(widget))
    elif widget.property(THEMED_PROPERTY):
        sheet = _sheet_for(widget)
        if _sheet_above(widget) == sheet:
            widget.setStyleSheet("")
            widget.setProperty(THEMED_PROPERTY, False)
        else:
            _put_sheet(widget, sheet)


def finish_restyle() -> None:
    """Style the parts still waiting for the theme, now."""
    _restyler().finish()


def restyle_waiting() -> int:
    """How many parts still wait for the theme."""
    return len(_restyler()._waiting)


@lru_cache(maxsize=4)
def _sheet(tokens: ThemeTokens, glass: bool) -> str:
    """The theme's sheet, built once for all the parts of a switch."""
    return build_qss(tokens, glass=glass)


def hold_restyle(on: bool) -> None:
    """While ``on``, the parts out of view wait, so they do not hold up an animation."""
    _restyler().hold(on)


def _sheet_for(widget: QWidget) -> str:
    return _sheet(current_tokens(), bool(widget.property(GLASS_PROPERTY)))


def _sheet_above(widget: QWidget) -> str:
    """The theme's sheet ``widget`` takes from its parents or else the application."""
    above = widget.parentWidget()
    while above is not None:
        if above.property(THEMED_PROPERTY):
            return above.styleSheet()
        above = above.parentWidget()
    app = QApplication.instance()
    return app.styleSheet().removesuffix(TOOLTIP_RULE) if isinstance(app, QApplication) else ""


def _is_styled(widget: QWidget) -> bool:
    """Whether ``widget`` shows the current theme already."""
    sheet = widget.styleSheet() if widget.property(THEMED_PROPERTY) else _sheet_above(widget)
    return sheet == _sheet_for(widget)


def _on_screen(widget: QWidget) -> bool:
    """Whether any of ``widget`` is inside every parent, so not scrolled out of view."""
    if not widget.isVisible():
        return False
    area = widget.rect()
    here = widget
    while not here.isWindow():
        parent = here.parentWidget()
        if parent is None:
            break
        area = area.translated(here.pos()).intersected(QRect(QPoint(0, 0), parent.size()))
        if area.isEmpty():
            return False
        here = parent
    return True


def _distance(widget: QWidget) -> tuple[bool, int]:
    """What orders the parts out of view: the open screen's first, by how far they are
    above or below the window, then the hidden screens'."""
    if not isValid(widget) or not widget.isVisible():
        return (True, 0)
    window = widget.window()
    top = widget.mapTo(window, QPoint(0, 0)).y()
    return (False, max(top - window.height(), -(top + widget.height()), 0))


class _Restyler(QObject):
    """Gives the parts of a window the theme's sheet: see ``theme_container``."""

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._waiting: list[QWidget] = []
        self._held = False
        self._watched: QWindow | None = None  # the window whose input pauses the work
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)

    def restyle(self, window: QWidget) -> None:
        parts = list(theme_parts(window))
        fresh = not any(part.property(THEMED_PROPERTY) for part in parts)
        if not parts or (fresh and not window.isVisible()):  # not shown yet: all at once
            _put_sheet(window, build_qss(current_tokens()))
        for part in parts:
            if _is_styled(part):
                self._forget(part)
            elif part not in self._waiting:
                self._waiting.append(part)
                part.installEventFilter(self)
        if window.isVisible():
            self._style_on_screen()
        else:  # only its own parts: another window's may wait
            for part in parts:
                self._style(part)
        if self._waiting:
            self._waiting.sort(key=_distance)
            if window.isVisible():  # not a hidden one: the student works in this one
                self._watch(window.windowHandle())
            self._go_on()

    def hold(self, on: bool) -> None:
        self._held = on
        self._go_on()

    def _go_on(self) -> None:
        if self._held:
            self._timer.stop()
        elif self._waiting:
            self._timer.start(0)  # when the event queue is empty
        else:
            self._watch(None)

    def _watch(self, window: QWindow | None) -> None:
        """Look at the input of ``window``, only while parts wait: it slows every event."""
        if window is self._watched:
            return
        if self._watched is not None and isValid(self._watched):
            self._watched.removeEventFilter(self)
        self._watched = window
        if window is not None:
            window.installEventFilter(self)

    def finish(self) -> None:
        while self._waiting:
            self._style(self._waiting[0])

    def _forget(self, part: QWidget) -> None:
        if part in self._waiting:
            self._waiting.remove(part)
            if isValid(part):
                part.removeEventFilter(self)

    def _style(self, part: QWidget) -> None:
        self._forget(part)
        if isValid(part) and not _is_styled(part):
            _put_sheet(part, _sheet_for(part))

    def _style_on_screen(self) -> None:
        for part in list(self._waiting):
            if not isValid(part) or _on_screen(part):
                self._style(part)

    @Slot()
    def _next(self) -> None:
        if self._waiting:
            self._style(self._waiting[0])
        self._go_on()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if watched is self._watched:
            if self._waiting and not self._held and kind in INPUT_EVENTS:
                self._timer.start(PAUSE_MS)
        elif kind == QEvent.Type.ChildPolished:  # added to a container after a switch
            child = event.child() if isinstance(event, QChildEvent) else None
            if (
                isinstance(child, QWidget)
                and is_theme_part(child)
                and _sheet_above(child)  # a theme was applied
                and not _is_styled(child)
            ):
                self._style(child)
        elif self._waiting and kind in (QEvent.Type.Show, QEvent.Type.Move, QEvent.Type.Resize):
            self._style_on_screen()  # a screen opened, or the page scrolled
        return False


_the_restyler: _Restyler | None = None


def _restyler() -> _Restyler:
    global _the_restyler
    if _the_restyler is None or not isValid(_the_restyler):
        app = QApplication.instance()
        assert app is not None
        _the_restyler = _Restyler(app)
    return _the_restyler


def set_icon(target: QAbstractButton | QAction, name: str, token: str, size: int = 20) -> None:
    """Give ``target`` icon ``name`` in the colour of theme token ``token`` (such as
    "text"); it is drawn again whenever the theme changes."""
    target.setProperty(ICON_PROPERTY, f"{name}|{token}|{size}")
    _draw(target)


def _draw(target: QObject) -> None:
    spec = target.property(ICON_PROPERTY)
    if not isinstance(spec, str) or spec.count("|") != 2:
        return
    name, token, size = spec.split("|")
    colour = current_tokens().colours().get(token)
    if colour is None or not isinstance(target, QAbstractButton | QAction):
        return
    target.setIcon(icon(name, colour, int(size)))


def refresh_icons(root: QWidget | None = None) -> None:
    """Draw every themed icon again (under ``root``, or in the whole app)."""
    widgets = [root, *root.findChildren(QWidget)] if root is not None else QApplication.allWidgets()
    for widget in widgets:
        _draw(widget)
        for action in widget.actions():
            _draw(action)


CLEAR_ACTION: Final = "_q_qlineeditclearaction"  # Qt's name for a field's clear button


def search_field_icons(field: QLineEdit, tip: str) -> None:
    """A search field's magnifier, in the accent colour, and tooltips on it and on the
    clear button (task 5.3: every icon-only button has one). Call after
    ``setClearButtonEnabled(True)``."""
    magnifier = field.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
    set_icon(magnifier, "search", "accent")
    magnifier.setToolTip(tip)
    clear = field.findChild(QAction, CLEAR_ACTION)
    if clear is not None:
        clear.setToolTip("Clear the search")
