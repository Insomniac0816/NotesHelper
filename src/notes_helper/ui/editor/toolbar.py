"""The edit toolbar (task 4.2), as in ``docs/design/General Notes — Edit mode.png``.

Left to right: the selected count, Undo and Redo, the block type and size dropdowns, the
text colour popover (five colours and Default), Indent, Outdent and Move under... (task
4.4, not in the mockup: it opens the parent picker), the Insert popover
(Heading, Block, Image) and the Delete popover (Remove Line, Drop Block), then Cancel,
Save and "?" (task 5.3: the editing guide), all on one row that never wraps. A status
message (a recovered draft, a picture that could not be read) shows in a full-width banner
under that row, with a close button to dismiss it; the banner is hidden while there is no
message, so the toolbar stays one row tall. A one-time tip (task 5.3) shows the same way,
in its own banner.

The toolbar only says what was chosen, through its signals; the reader applies it to the
selection. Every control but Undo, Redo, Cancel and Save is disabled while nothing is
selected. Its buttons never take the focus, so the text being edited keeps it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QPoint, QSize, Qt, Signal, SignalInstance
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import toolbar as choices
from notes_helper.core.model import NodeType, Style
from notes_helper.ui.help.tips import TipBanner
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

SWATCH: Final = 30


def selected_text(count: int) -> str:
    return f"{count:,} selected"


def _icon_button(name: str, tip: str, *, colour: str | None = None) -> QToolButton:
    """``colour`` is the icon's theme token ("text" by default)."""
    button = QToolButton()
    button.setProperty("role", "iconSmall")
    set_icon(button, name, colour or "text")
    button.setIconSize(QSize(18, 18))
    button.setFixedSize(36, 36)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return button


def _divider() -> QFrame:
    line = QFrame()
    line.setObjectName("toolbarDivider")
    line.setFixedSize(1, 22)
    return line


class Popover(QFrame):
    """A small titled pop-up under a toolbar button, with a close button: Insert,
    Delete and Text color in the mockups. Choosing anything closes it."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("popover")
        self.setAccessibleName(title)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(6)
        top = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("popoverTitle")
        self.close_button = _icon_button("close", "Close")
        self.close_button.clicked.connect(self.close)
        top.addWidget(label, 1)
        top.addWidget(self.close_button)
        layout.addLayout(top)
        self.body = layout

    def add_item(self, text: str, slot: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("popoverItem")
        button.clicked.connect(self.close)
        button.clicked.connect(slot)
        self.body.addWidget(button)
        return button

    def show_under(self, anchor: QWidget) -> None:
        self.adjustSize()
        self.move(anchor.mapToGlobal(QPoint(0, anchor.height() + 6)))
        self.show()

    def buttons(self) -> list[QAbstractButton]:
        return [b for b in self.findChildren(QAbstractButton) if b is not self.close_button]


class StatusBanner(QFrame):
    """A full-width message under the toolbar's controls, with a dismiss button. Hidden
    while its text is empty: ``setText("")`` and ``clear`` hide it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("editStatusBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 4, 6)
        layout.setSpacing(8)
        self.label = QLabel()
        self.label.setObjectName("editStatus")
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.dismiss_button = _icon_button("close", "Dismiss")
        self.dismiss_button.setFixedSize(28, 28)
        self.dismiss_button.clicked.connect(self.clear)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.dismiss_button, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def text(self) -> str:
        return self.label.text()

    def setText(self, text: str) -> None:  # noqa: N802 (QLabel's name, kept for callers)
        self.label.setText(text)
        self.setAccessibleDescription(text)
        self.setVisible(bool(text))

    def clear(self) -> None:
        self.setText("")


class EditToolbar(QFrame):
    undo_clicked = Signal()
    redo_clicked = Signal()
    type_chosen = Signal(object)  # NodeType
    size_chosen = Signal(object)  # str | None
    colour_chosen = Signal(object)  # str | None
    indent_clicked = Signal()
    outdent_clicked = Signal()
    move_under_clicked = Signal()
    insert_chosen = Signal(object)  # NodeType
    remove_line_clicked = Signal()
    drop_block_clicked = Signal()
    cancel_clicked = Signal()
    save_clicked = Signal()
    help_clicked = Signal()

    def __init__(
        self,
        undo_tip: str,
        redo_tip: str,
        save_tip: str,
        move_under_tip: str = "Move under...",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("editBar")
        tokens = current_tokens()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 10, 8)
        outer.setSpacing(6)
        layout = QHBoxLayout()  # the controls, on one row
        layout.setSpacing(8)
        outer.addLayout(layout)

        self.count_label = QLabel(selected_text(0))
        self.count_label.setObjectName("selectedCount")
        self.undo_button = _icon_button("undo", undo_tip)
        self.undo_button.clicked.connect(self.undo_clicked)
        self.redo_button = _icon_button("redo", redo_tip)
        self.redo_button.clicked.connect(self.redo_clicked)

        self.type_button = self._dropdown("Normal Block", "Block type")
        type_menu = QMenu(self.type_button)
        for node_type, label in choices.BLOCK_TYPES:
            type_menu.addAction(label, self._emitter(self.type_chosen, node_type))
        self.type_button.setMenu(type_menu)

        self.size_button = self._dropdown("Size", "Text size")
        size_menu = QMenu(self.size_button)
        for size, label in choices.SIZES:
            size_menu.addAction(label, self._emitter(self.size_chosen, size))
        self.size_button.setMenu(size_menu)

        self.colour_button = _icon_button("palette", "Text color")
        self.colour_button.setFixedWidth(48)
        self.colour_popover = Popover("Text color", self)
        swatches = QHBoxLayout()
        swatches.setSpacing(10)
        self.swatches: dict[str | None, QToolButton] = {}
        for colour, label in choices.COLOURS:
            value = getattr(tokens, f"note_{colour}")
            swatches.addWidget(self._swatch(colour, label, value, round_=True))
        swatches.addWidget(self._swatch(None, "Default", tokens.accent, round_=False))
        self.colour_popover.body.addLayout(swatches)
        self.colour_button.clicked.connect(
            lambda: self.colour_popover.show_under(self.colour_button)
        )

        self.indent_button = _icon_button("indent", "Indent")
        self.indent_button.clicked.connect(self.indent_clicked)
        self.outdent_button = _icon_button("outdent", "Outdent")
        self.outdent_button.clicked.connect(self.outdent_clicked)
        self.move_under_button = _icon_button("move_under", move_under_tip)
        self.move_under_button.clicked.connect(self.move_under_clicked)

        self.insert_button = self._dropdown("+ Insert", "Insert")
        self.insert_popover = Popover("Insert", self)
        for node_type, label in choices.INSERT_TYPES:
            self.insert_popover.add_item(f"+ {label}", self._emitter(self.insert_chosen, node_type))
        self.insert_button.clicked.connect(
            lambda: self.insert_popover.show_under(self.insert_button)
        )

        self.delete_button = _icon_button("delete", "Delete", colour="danger")
        self.delete_popover = Popover("Delete", self)
        self.delete_popover.add_item("Remove Line", self.remove_line_clicked.emit)
        self.delete_popover.add_item("Drop Block", self.drop_block_clicked.emit)
        self.delete_button.clicked.connect(
            lambda: self.delete_popover.show_under(self.delete_button)
        )

        self.status = StatusBanner(self)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("cancelEdit")
        self.cancel_button.setToolTip("Discard the changes made since editing started")
        self.cancel_button.clicked.connect(self.cancel_clicked)
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("saveEdit")
        self.save_button.setProperty("role", "primary")
        self.save_button.setToolTip(save_tip)
        self.save_button.clicked.connect(self.save_clicked)
        self.help_button = _icon_button("help", "Editing guide")
        self.help_button.setObjectName("editHelp")
        self.help_button.setCheckable(True)  # checked while the guide is open
        self.help_button.clicked.connect(self.help_clicked)
        self.tip_banner = TipBanner(self)

        for widget in (
            self.count_label,
            _divider(),
            self.undo_button,
            self.redo_button,
            _divider(),
            self.type_button,
            _divider(),
            self.size_button,
            self.colour_button,
            self.indent_button,
            self.outdent_button,
            self.move_under_button,
            _divider(),
            self.insert_button,
            self.delete_button,
        ):
            layout.addWidget(widget)
        layout.addStretch(1)
        layout.addWidget(self.cancel_button)
        layout.addWidget(self.save_button)
        layout.addWidget(self.help_button)
        outer.addWidget(self.status)
        outer.addWidget(self.tip_banner)
        self.set_selection([])

    @staticmethod
    def _emitter(signal: SignalInstance, value: object) -> Callable[[], None]:
        return lambda: signal.emit(value)

    def _dropdown(self, text: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("toolbarDropdown")
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _swatch(self, colour: str | None, label: str, value: str, *, round_: bool) -> QToolButton:
        button = QToolButton()
        button.setObjectName("swatch")
        button.setProperty("shape", "round" if round_ else "square")
        button.setFixedSize(SWATCH + (12 if not round_ else 0), SWATCH)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setStyleSheet(f"QToolButton#swatch {{ background-color: {value}; }}")
        button.clicked.connect(self.colour_popover.close)
        button.clicked.connect(self._emitter(self.colour_chosen, colour))
        self.swatches[colour] = button
        return button

    @property
    def selection_controls(self) -> list[QAbstractButton]:
        """The controls that act on the selection."""
        return [
            self.type_button,
            self.size_button,
            self.colour_button,
            self.indent_button,
            self.outdent_button,
            self.move_under_button,
            self.insert_button,
            self.delete_button,
        ]

    def set_selection(self, nodes: list[tuple[NodeType, Style]]) -> None:
        """Show the selection: its count, and the type of what is selected when all of
        it has one. Controls that act on it are disabled while it is empty."""
        self.count_label.setText(selected_text(len(nodes)))
        for control in self.selection_controls:
            control.setEnabled(bool(nodes))
        text_types = {t for t, _ in nodes if t is not NodeType.IMAGE}
        self.type_button.setEnabled(bool(text_types))
        labels = dict(choices.BLOCK_TYPES)
        only = next(iter(text_types)) if len(text_types) == 1 else None
        self.type_button.setText(labels.get(only, "Block type") if only else "Block type")
        if not nodes:
            self.colour_popover.close()
            self.insert_popover.close()
            self.delete_popover.close()

    def set_history(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)
