"""The field over a covered blank in study mode (task 6.17).

One ``BlankEditor`` serves the whole page: the view moves it onto the row and over the
blank being answered, where it sits exactly on the fixed-width block, drawn on the
block's own colour. Enter checks the answer, Escape reveals it without one, and Tab or
Shift+Tab go to the next or previous covered blank; what was typed stays with its blank
(``BlankHost.blank_typed``) when the student moves on without checking.
"""

from __future__ import annotations

from typing import Protocol

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtWidgets import QLineEdit, QWidget

from notes_helper.core.study import BlankKey
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.theme import current_tokens


class BlankHost(Protocol):
    def blank_typed(self, key: BlankKey, text: str) -> None: ...

    def blank_checked(self, key: BlankKey, text: str) -> None: ...

    def blank_revealed(self, key: BlankKey) -> None: ...

    def blank_tab(self, key: BlankKey, *, forward: bool) -> bool: ...


class BlankEditor(QLineEdit):
    def __init__(self, host: BlankHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("blankEditor")
        self.setAccessibleName("Blank: type the answer, then press Enter")
        self.setFrame(False)
        self.setTextMargins(0, 0, 0, 0)
        self._host = host
        self._key: BlankKey | None = None
        self._blank = 0  # its index in the row's blanks
        self.textEdited.connect(self._on_edited)
        self.hide()

    @property
    def key(self) -> BlankKey | None:
        """The blank being answered, or None while the editor is not in use."""
        return self._key

    def row(self) -> NodeRow | None:
        parent = self.parentWidget()
        return parent if isinstance(parent, NodeRow) and self._key is not None else None

    def start(self, row: NodeRow, blank: int, key: BlankKey, typed: str) -> None:
        """Sit over covered blank ``blank`` of ``row``, holding ``typed``, and take the
        keyboard."""
        old = self.row()
        if old is not None and old is not row:
            old.blank_widget = None
        self._key, self._blank = key, blank
        self.setParent(row)
        row.blank_widget = self
        font = row.text_font
        self.setFont(font)
        families = ", ".join(f"'{family}'" for family in font.families())
        tokens = current_tokens()
        shown = row.study
        cover = shown.cover(blank) if shown is not None else None
        colour = getattr(tokens, cover.colour.value) if cover is not None else tokens.surface
        self.setStyleSheet(
            # The app's QLineEdit rule sets a font size: the row's own wins here.
            f"QLineEdit#blankEditor {{ background: {colour}; color: {tokens.text};"
            f" border: none; border-bottom: 2px solid {tokens.accent}; border-radius: 0;"
            f" padding: 0; font-size: {font.pixelSize()}px; font-weight: {font.weight().value};"
            f" font-family: {families}; }}"
        )
        self.setText(typed)
        self.place()
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def place(self) -> None:
        """Cover the blank's block in the row, as the row is laid out now."""
        row = self.row()
        if row is None:
            return
        rect = row.cover_rect(self._blank)
        if rect.isNull():
            self.hide()
            return
        # The typing area of the block, which holds what was typed plus room for the
        # cursor; a little wider than the text so the field never scrolls it.
        self.setGeometry(rect.toAlignedRect().adjusted(0, 0, 4, 0))

    def finish(self, keep_parent: QWidget) -> None:
        """Stop answering: hide, and leave the row (which may be about to go)."""
        row = self.row()
        if row is not None:
            row.blank_widget = None
        self._key = None
        self.hide()
        self.setParent(keep_parent)

    def _on_edited(self, text: str) -> None:
        if self._key is not None:
            self._host.blank_typed(self._key, text)

    def event(self, event: QEvent) -> bool:
        # Tab and Shift+Tab move between blanks: claim them before focus chaining does.
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()
            mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            tab = key == Qt.Key.Key_Tab and not mods
            backtab = key == Qt.Key.Key_Backtab or (
                key == Qt.Key.Key_Tab and mods == Qt.KeyboardModifier.ShiftModifier
            )
            if (tab or backtab) and self._key is not None:
                self._host.blank_tab(self._key, forward=tab)
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if self._key is not None and not mods:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._host.blank_checked(self._key, self.text())
                event.accept()
                return
            if key == Qt.Key.Key_Escape:
                self._host.blank_revealed(self._key)
                event.accept()
                return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self._key is not None and event.reason() != Qt.FocusReason.PopupFocusReason:
            self.hide()  # the block shows again; what was typed stays with the blank
