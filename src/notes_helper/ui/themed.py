"""Switching the theme while the app runs (task 5.2).

``apply_theme()`` styles the whole app from a set of tokens: it rebuilds the style sheet,
draws every themed icon again in the new colours and fires ``theme_signal().changed`` for
widgets that keep colours of their own (cached text layouts, icons whose colour depends
on a state).

An icon set with ``set_icon()`` remembers its name and colour token, so it follows the
theme by itself. ``tokens_for()`` turns the Theme setting into tokens; "system" follows the
operating system's light or dark mode. Task 7.6 adds the style, its accent and True black,
which pick the tokens within the light or dark version.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QLineEdit,
    QToolTip,
    QWidget,
)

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
    style: StyleName = StyleName.DEFAULT,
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
TOOLTIP_RULE: Final = """
QToolTip {
    background-color: palette(tool-tip-base);
    color: palette(tool-tip-text);
    border: 1px solid palette(mid);
    border-radius: 8px;
    padding: 5px 8px;
}
"""
THEMED_PROPERTY: Final = "themedSheet"  # set on a window whose sheet apply_theme gave it
# Set on the application once it has the Fusion style; ``style().name()`` cannot tell, as a
# style sheet wraps the style.
FUSION_PROPERTY: Final = "fusionStyle"


def app_sheet(tokens: ThemeTokens) -> str:
    """The application's style sheet for ``tokens``."""
    return build_qss(tokens) + TOOLTIP_RULE


def apply_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    """Style the whole application from ``tokens``, now or while it runs. See
    ``CHEAP_WIDGETS`` for where the style sheet goes."""
    changed = current_tokens() != tokens
    _set_tokens(tokens)  # for widgets that paint colours themselves
    if not app.property(FUSION_PROPERTY):  # once: with a style sheet on, setStyle is slow
        app.setStyle("Fusion")  # same base look on macOS and Windows; QSS sits on top
        app.setProperty(FUSION_PROPERTY, True)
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
            if window.property(THEMED_PROPERTY):
                window.setStyleSheet("")
                window.setProperty(THEMED_PROPERTY, False)
    else:
        sheet = build_qss(tokens)
        for window in windows:
            _put_sheet(window, sheet)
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
    if app.styleSheet() != app_sheet(current_tokens()):
        _put_sheet(window, build_qss(current_tokens()))


def _put_sheet(window: QWidget, sheet: str) -> None:
    """Put the theme's ``sheet`` on ``window``, a widget without a parent; its children,
    menus and pop-ups with it as parent take it from there. A window with a style sheet of
    its own is left as it is."""
    if window.parentWidget() is not None:
        return
    themed = bool(window.property(THEMED_PROPERTY))
    if window.styleSheet() and not themed:
        return
    if window.styleSheet() != sheet:
        window.setStyleSheet(sheet)
        window.setProperty(THEMED_PROPERTY, True)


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
