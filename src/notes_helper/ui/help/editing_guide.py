"""The editing guide (task 5.3): a side panel beside the note, for the student to come back
to while editing (``docs/design/Help — Editing guide.svg``).

It lists ``core.guide.EDITING_GUIDE`` in its groups: what each action does, its keys from
the shortcut table (recorded keys included), and the matching toolbar button. It never
takes the focus, so the student keeps typing in the note with it open. The close button
hides it (``closed``); the link at the bottom asks for the editing chapter of the Getting
started notebook (``chapter_requested``).

A row with a label (Saving, task 7.14) takes two lines across the whole panel: the bold
label with its keys and button at the right, then the description in muted text below, so
it wraps at full width instead of a word a line beside the keys.

With ``build_now`` off the rows are made by ``build()``, when the guide first opens: they are over
half of the note screen's widgets, and most students never open it (task 9.17).
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.guide import EDITING_GUIDE, GuideRow
from notes_helper.ui.settings.controls import KeyCaps
from notes_helper.ui.shortcuts import shortcut, shown_forms
from notes_helper.ui.themed import set_icon

TITLE: Final = "Editing guide"
CHAPTER_LINK_TEXT: Final = "Open the editing chapter of Getting started"
PANEL_WIDTH: Final = 360


def _clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif item.layout() is not None:
            child = item.layout()
            assert child is not None
            _clear(child)


class EditingGuidePanel(QFrame):
    closed = Signal()  # the close button
    chapter_requested = Signal()  # the link to the editing chapter

    def __init__(self, parent: QWidget | None = None, *, build_now: bool = True) -> None:
        super().__init__(parent)
        self._built = False
        self.setObjectName("editingGuide")
        self.setProperty("role", "panel")
        self.setFixedWidth(PANEL_WIDTH)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.key_caps: dict[str, KeyCaps] = {}  # by shortcut name, as shown
        self.mouse_caps: dict[str, KeyCaps] = {}  # by mouse action, as shown
        self.row_labels: list[QLabel] = []  # each row's description
        self.label_labels: list[QLabel] = []  # the bold labels of two-line rows

        title = QLabel(TITLE)
        title.setObjectName("helpPanelTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        set_icon(self.close_button, "close", "text", 18)
        self.close_button.setFixedSize(32, 32)
        self.close_button.setToolTip("Close the editing guide")
        self.close_button.setAccessibleName("Close the editing guide")
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.clicked.connect(self.closed)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        self._body = QWidget()
        self._body.setObjectName("editingGuideBody")
        self._rows = QVBoxLayout(self._body)
        self._rows.setContentsMargins(0, 0, 16, 0)  # clear of the scroll bar
        self._rows.setSpacing(16)
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("editingGuideScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_area.setWidget(self._body)

        self.chapter_link = QPushButton(CHAPTER_LINK_TEXT)
        self.chapter_link.setObjectName("helpLink")
        self.chapter_link.setFlat(True)
        self.chapter_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chapter_link.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chapter_link.clicked.connect(self.chapter_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 12, 14)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.scroll_area, 1)
        divider = QFrame()
        divider.setObjectName("toolbarDivider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        layout.addWidget(self.chapter_link, 0, Qt.AlignmentFlag.AlignLeft)
        if build_now:
            self.build()

    def build(self) -> None:
        """Make the rows, if they are not there yet."""
        if not self._built:
            self._built = True
            self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Build the rows again: the keys follow the keys the student recorded."""
        if not self._built:
            return
        _clear(self._rows)
        self.key_caps.clear()
        self.mouse_caps.clear()
        self.row_labels.clear()
        self.label_labels.clear()
        for group in EDITING_GUIDE:
            heading = QLabel(group.title.upper())
            heading.setObjectName("helpGroupTitle")
            self._rows.addWidget(heading)
            if any(row.label for row in group.rows):
                self._two_line_rows(group.rows)
                continue
            grid = QGridLayout()
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(10)
            for index, row in enumerate(group.rows):
                label = QLabel(row.text)
                label.setObjectName("helpRowText")
                label.setWordWrap(True)
                self.row_labels.append(label)
                grid.addWidget(label, index, 0)
                grid.addWidget(  # its natural height: wrapped text must not stretch the caps
                    self._how(row),
                    index,
                    1,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
            grid.setColumnStretch(0, 1)
            self._rows.addLayout(grid)
        self._rows.addStretch(1)

    def _two_line_rows(self, rows: tuple[GuideRow, ...]) -> None:
        """Rows as two lines each: label and keys, then the full-width description."""
        column = QVBoxLayout()
        column.setSpacing(12)
        for row in rows:
            box = QWidget()
            box.setObjectName("helpTwoLineRow")
            lines = QVBoxLayout(box)
            lines.setContentsMargins(0, 0, 0, 0)
            lines.setSpacing(3)
            top = QHBoxLayout()
            top.setSpacing(10)
            label = QLabel(row.label)
            label.setObjectName("helpRowLabel")
            self.label_labels.append(label)
            top.addWidget(label, 1)
            # Keys over the button, not side by side: two key forms and a button in one
            # line are wider than the panel (Redo).
            top.addWidget(self._how(row), 0, Qt.AlignmentFlag.AlignTop)
            lines.addLayout(top)
            text = QLabel(row.text)
            text.setObjectName("helpRowDescription")
            text.setWordWrap(True)
            self.row_labels.append(text)
            lines.addWidget(text)
            column.addWidget(box)
        self._rows.addLayout(column)

    def _how(self, row: GuideRow) -> QWidget:
        """The keys, mouse action and toolbar button of a row, stacked at its right."""
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        for name in row.shortcuts:
            caps = KeyCaps(shown_forms(shortcut(name)), small=True)
            caps.setToolTip(shortcut(name).label)
            self.key_caps[name] = caps
            column.addWidget(caps, 0, Qt.AlignmentFlag.AlignRight)
        if row.mouse:
            caps = KeyCaps([row.mouse], small=True)
            self.mouse_caps[row.mouse] = caps
            column.addWidget(caps, 0, Qt.AlignmentFlag.AlignRight)
        if row.button:
            column.addWidget(self._button_chip(row), 0, Qt.AlignmentFlag.AlignRight)
        return box

    def _button_chip(self, row: GuideRow) -> QWidget:
        """The toolbar button that does it: its icon and name, as a label (not a button
        to press: the panel never takes the focus)."""
        chip = QWidget()
        chip.setObjectName("helpButtonChip")
        line = QHBoxLayout(chip)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        if row.icon:
            picture = QToolButton()
            picture.setObjectName("helpButtonIcon")
            set_icon(picture, row.icon, "text_muted", 16)
            picture.setIconSize(QSize(16, 16))
            picture.setFixedSize(20, 20)
            picture.setToolTip(f"The {row.button} button")
            picture.setAccessibleName(f"The {row.button} button")
            picture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            line.addWidget(picture)
        name = QLabel(row.button)
        name.setObjectName("helpButtonName")
        line.addWidget(name)
        return chip
