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
QLabel[role="title"] {
    font-size: 24px;
    font-weight: 600;
}
QLabel[role="error"] {
    color: $danger;
}
QFrame[role="card"] {
    background-color: $surface;
    border-radius: 24px;
}
QFrame[role="card"] QLabel {
    background-color: transparent;
}
QFrame[role="dropzone"] {
    background-color: $surface_sunken;
    border: 2px dashed $border;
    border-radius: 16px;
}
QComboBox {
    background-color: $surface_sunken;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 6px 12px;
}
QComboBox QAbstractItemView {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    selection-background-color: $accent_soft;
}
QProgressBar {
    background-color: $surface_sunken;
    border: none;
    border-radius: 4px;
    max-height: 8px;
}
QProgressBar::chunk {
    background-color: $accent;
    border-radius: 4px;
}
QPushButton:disabled, QPushButton[role="primary"]:disabled {
    background-color: $surface_raised;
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
QFrame[role="panel"] {
    background-color: $surface;
    border-radius: 16px;
}
QFrame[role="panel"] QLabel, QFrame[role="panel"] QScrollArea,
QFrame[role="panel"] #removedList {
    background-color: transparent;
}
QLabel[role="panelTitle"] {
    font-size: 15px;
    font-weight: 600;
}
QTreeWidget {
    background-color: $surface_sunken;
    color: $text;
    border: none;
    border-radius: 10px;
    padding: 4px;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QTreeWidget::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QHeaderView::section {
    background-color: $surface_sunken;
    color: $text_muted;
    border: none;
    padding: 4px 6px;
}
QFrame[role="removedRow"] {
    background-color: $surface_sunken;
    border: 1px solid $border;
    border-radius: 10px;
}
QFrame[role="removedRow"][restored="true"] {
    border-color: $accent;
}
QPushButton[role="removedItem"] {
    background-color: transparent;
    color: $text;
    text-align: left;
    padding: 2px 4px;
}
QPushButton[role="removedItem"]:focus {
    color: $accent;
}
QWidget#reviewPage {
    background-color: $surface_sunken;
    color: $text_muted;
    qproperty-nodeColour: $accent;
    qproperty-removedColour: $danger;
}
QSplitter::handle {
    background-color: transparent;
    width: 8px;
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
