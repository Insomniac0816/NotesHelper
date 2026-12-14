"""Switching the theme while the app runs (task 5.2).

``apply_theme()`` styles the whole app from a set of tokens: it rebuilds the style sheet,
draws every themed icon again in the new colours and fires ``theme_signal().changed`` for
widgets that keep colours of their own (cached text layouts, icons whose colour depends
on a state).

An icon set with ``set_icon()`` remembers its name and colour token, so it follows the
theme by itself. ``tokens_for()`` turns the Theme setting into tokens; "system" follows the
operating system's light or dark mode.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens, build_qss, current_tokens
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


def tokens_for(choice: str) -> ThemeTokens:
    """The tokens for a Theme setting value: "light", "dark" or "system"."""
    if choice == "light":
        return LIGHT
    if choice == "system":
        return LIGHT if system_is_light() else DARK
    return DARK


def apply_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    """Style the whole application from ``tokens``, now or while it runs."""
    changed = current_tokens() is not tokens
    _set_tokens(tokens)  # for widgets that paint colours themselves
    app.setStyle("Fusion")  # same base look on macOS and Windows; QSS sits on top
    app.setStyleSheet(build_qss(tokens))
    refresh_icons()
    if changed:
        theme_signal().changed.emit()
    for widget in app.allWidgets():
        widget.update()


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
