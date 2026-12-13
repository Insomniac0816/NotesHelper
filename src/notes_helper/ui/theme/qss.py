"""Build the application style sheet from theme tokens."""

from __future__ import annotations

from string import Template

from notes_helper.ui.theme.tokens import ThemeTokens

# ``$token`` placeholders are filled from ThemeTokens; no colour literals belong here.
_QSS_TEMPLATE = Template(
    """
QWidget {
    background-color: $window_bg;
    color: $text;
}
QMainWindow, QMainWindow > QWidget {
    background-color: $window_bg;
}
QToolTip {
    background-color: $surface_raised;
    color: $text;
    border: 1px solid $border;
}
QLabel[role="muted"] {
    color: $text_muted;
}
QPushButton {
    background-color: $surface_raised;
    color: $text;
    border: none;
    border-radius: 10px;
    padding: 6px 14px;
}
QPushButton[role="primary"] {
    background-color: $accent;
    color: $on_accent;
}
QPushButton[role="danger"] {
    color: $danger;
}
QLineEdit {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 18px;
    padding: 6px 12px;
    selection-background-color: $accent_soft;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
}
QScrollBar::handle:vertical {
    background: $border;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}
"""
)


def build_qss(tokens: ThemeTokens) -> str:
    """Return the full QSS for ``tokens``. Raises KeyError on an unknown placeholder."""
    return _QSS_TEMPLATE.substitute(tokens.colours())
