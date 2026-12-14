"""Theme tokens, the QSS built from them, and the theme in use now."""

from notes_helper.ui.theme.qss import build_qss
from notes_helper.ui.theme.tokens import DARK, LIGHT, THEMES, ThemeTokens

_current: ThemeTokens = DARK


def current_tokens() -> ThemeTokens:
    """The theme the app is styled with, for widgets that paint colours themselves."""
    return _current


def set_current_tokens(tokens: ThemeTokens) -> None:
    global _current
    _current = tokens


__all__ = [
    "DARK",
    "LIGHT",
    "THEMES",
    "ThemeTokens",
    "build_qss",
    "current_tokens",
    "set_current_tokens",
]
