"""The text box that edits one node in place (task 4.1).

There is one, moved from row to row: it covers the row's text with the same font, width,
wrapping and line spacing, so the text does not shift when editing starts. The keys that
make a tree of nodes type like one document are passed to its host:

- Enter splits the node at the cursor; Shift+Enter breaks the line inside the node;
- Backspace at the very start joins the node onto the one above;
- Up on the first line and Down on the last move into the node above or below;
- pasting several lines makes one node per line;
- Ctrl/Cmd+Z, Shift+Ctrl/Cmd+Z (or Ctrl+Y) and Ctrl/Cmd+S are the note's undo, redo and
  Save, never the text box's own: every edit is a command in the note's history;
- Escape stops editing and leaves the row focused.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final, Protocol

from PySide6.QtCore import QEvent, QMimeData, QPoint, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QImage,
    QKeyEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import QFrame, QTextEdit, QWidget

from notes_helper.core.editing import is_multiline, pasted_lines
from notes_helper.ui.shortcuts import matches
from notes_helper.ui.theme import current_tokens

_NOTE_KEYS: Final = ("undo", "redo", "save")  # the note's, not the text box's
# Room right of the wrap width: the text wraps exactly where the row's does, but a glyph's
# ink or the cursor after a full line may run a little past it and must not be clipped.
RIGHT_SLACK: Final = 4


class EditorHost(Protocol):
    """What the inline editor asks of the note being edited."""

    def text_edited(self, node_id: int, text: str) -> None: ...

    def split_node(self, node_id: int, at: int) -> None: ...

    def merge_back(self, node_id: int) -> None: ...

    def move_vertical(self, node_id: int, step: int, x: int) -> bool: ...

    def paste_lines(self, node_id: int, lines: list[str]) -> None: ...

    def paste_image(self, node_id: int, image: QImage) -> bool: ...

    def undo(self) -> None: ...

    def redo(self) -> None: ...

    def save(self) -> None: ...

    def stop_editing(self) -> None: ...

    def typing_paused(self) -> None: ...


def is_redo(event: QKeyEvent) -> bool:
    """Redo's keys: Shift+Ctrl/Cmd+Z everywhere and Ctrl+Y on Windows and Linux, or the
    keys the student recorded."""
    return matches("redo", event)


def is_move_key(event: QKeyEvent) -> bool:
    """Move up or Move down's keys (Ctrl/Cmd+Shift+Up or Down unless recorded)."""
    return matches("move_up", event) or matches("move_down", event)


class InlineEditor(QTextEdit):
    def __init__(self, host: EditorHost, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineEditor")
        self._host = host
        self._node_id: int | None = None
        self._loading = False
        self._leading = 0
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)  # undo is the note's, not the text box's
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.LineWrapMode.FixedPixelWidth)  # see place()
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setTabChangesFocus(True)
        self.setContentsMargins(0, 0, 0, 0)
        self.viewport().setContentsMargins(0, 0, 0, 0)
        self.document().setDocumentMargin(0)
        self.textChanged.connect(self._on_text_changed)
        self.hide()

    def set_host(self, host: EditorHost) -> None:
        """Report to ``host`` from now on (a new edit session of the page)."""
        self._host = host

    @property
    def node_id(self) -> int | None:
        """The node being edited, or None when the editor is not in use."""
        return self._node_id

    @property
    def text(self) -> str:
        return self.toPlainText()

    @property
    def position(self) -> int:
        return self.textCursor().position()

    def start(self, node_id: int, text: str, font: QFont, colour: QColor, leading: int) -> None:
        """Edit ``text`` of ``node_id``, drawn like the row: ``font``, ``colour`` and
        ``leading`` pixels between lines."""
        self._node_id = node_id
        self._leading = leading
        tokens = current_tokens()
        self.setStyleSheet(
            f"QTextEdit#inlineEditor {{ color: {colour.name()};"
            f" selection-background-color: {tokens.accent_soft};"
            f" selection-color: {tokens.text}; }}"
        )
        self.setFont(font)
        self.document().setDefaultFont(font)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        """Show ``text`` without reporting it as an edit."""
        self._loading = True
        try:
            if text != self.toPlainText():
                self.setPlainText(text)
            cursor = QTextCursor(self.document())
            cursor.select(QTextCursor.SelectionType.Document)
            spacing = QTextBlockFormat()
            spacing.setLineHeight(
                float(self._leading), QTextBlockFormat.LineHeightTypes.LineDistanceHeight.value
            )
            cursor.mergeBlockFormat(spacing)
            # The row puts half the leading (whole pixels) above each line: so does the
            # editor, above the first; the block's line height adds the rest after each.
            root = self.document().rootFrame()
            frame = root.frameFormat()
            frame.setTopMargin(self._leading // 2)
            root.setFrameFormat(frame)
        finally:
            self._loading = False

    def finish(self) -> None:
        """Stop editing: the editor hides and forgets its node."""
        self._node_id = None
        self.setExtraSelections([])
        self.hide()

    def set_cursor(self, position: int) -> None:
        cursor = self.textCursor()
        cursor.setPosition(min(max(position, 0), len(self.toPlainText())))
        self.setTextCursor(cursor)

    def set_cursor_at(self, point: QPoint) -> None:
        """Put the cursor at ``point`` (editor coordinates)."""
        self.setTextCursor(self.cursorForPosition(point))

    def set_cursor_on_line(self, x: int, *, last: bool) -> None:
        """Put the cursor on the first or last line, as near ``x`` as the text allows."""
        y = 1 if not last else max(round(self.document().size().height()) - 2, 1)
        self.setTextCursor(self.cursorForPosition(QPoint(x, y)))

    def cursor_x(self) -> int:
        return self.cursorRect().center().x()

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None) -> None:
        """Show search matches over the text, as the row would."""
        tokens = current_tokens()
        size = len(self.toPlainText())
        selections = []
        for index, (start, length) in enumerate(spans):
            if start < 0 or start >= size or length <= 0:
                continue
            selection = QTextEdit.ExtraSelection()
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(min(start + length, size), QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            if index == current:
                look.setBackground(QColor(tokens.match_current_bg))
                look.setForeground(QColor(tokens.on_match_current))
            else:
                look.setBackground(QColor(tokens.match_bg))
            selection.cursor, selection.format = cursor, look
            selections.append(selection)
        self.setExtraSelections(selections)

    def place(self, rect: QRect) -> None:
        """Cover ``rect``, the row's text area: wrap at its exact width, with
        ``RIGHT_SLACK`` more room so nothing at the right edge is clipped."""
        self.setLineWrapColumnOrWidth(max(rect.width(), 1))
        self.setGeometry(rect.adjusted(0, 0, RIGHT_SLACK, 0))

    def content_height(self) -> int:
        return round(self.document().size().height())

    # Input

    def _on_text_changed(self) -> None:
        if not self._loading and self._node_id is not None:
            self._host.text_edited(self._node_id, self.toPlainText())

    def event(self, event: QEvent) -> bool:
        # Claim the note's own keys before window shortcuts (or the text box) see them.
        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            if any(matches(name, event) for name in _NOTE_KEYS):
                event.accept()
                return True
            if is_move_key(event):
                # Moving the node beats the text box's own use (on macOS, Cmd+Shift+Up
                # selects to the top): the window's shortcut gets it.
                event.ignore()
                return False
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        node_id = self._node_id
        if node_id is None:
            super().keyPressEvent(event)
            return
        host = self._host
        if is_redo(event):
            host.redo()
        elif matches("undo", event):
            host.undo()
        elif matches("save", event):
            host.save()
        elif not self._edit_key(event, node_id):
            super().keyPressEvent(event)
            return
        event.accept()

    def _edit_key(self, event: QKeyEvent, node_id: int) -> bool:
        """Handle a key that edits across nodes. False to let the text box have it."""
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        shift = mods == Qt.KeyboardModifier.ShiftModifier
        cursor = self.textCursor()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (not mods or shift):
            if shift:
                cursor.insertText("\n")  # a line break inside the node
            else:
                if cursor.hasSelection():
                    cursor.removeSelectedText()
                self._host.split_node(node_id, cursor.position())
            return True
        if key == Qt.Key.Key_Backspace and not mods:
            if cursor.hasSelection() or cursor.position() > 0:
                return False
            self._host.merge_back(node_id)
            return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not mods:
            up = key == Qt.Key.Key_Up
            probe = QTextCursor(cursor)
            move = QTextCursor.MoveOperation.Up if up else QTextCursor.MoveOperation.Down
            if probe.movePosition(move):
                return False  # still inside this node
            return self._host.move_vertical(node_id, -1 if up else 1, self.cursor_x())
        if key == Qt.Key.Key_Escape and not mods:
            self._host.stop_editing()
            return True
        return False

    def canInsertFromMimeData(self, source: QMimeData) -> bool:  # noqa: N802 (Qt name)
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:  # noqa: N802 (Qt name)
        """A picture (a screenshot) becomes a picture node after this one; several lines
        make one node each; a single line goes in at the cursor."""
        if source.hasImage() and self._node_id is not None:
            image = source.imageData()
            if isinstance(image, QImage):
                self._host.paste_image(self._node_id, image)
            return
        text = source.text()
        if self._node_id is not None and is_multiline(text):
            self._host.paste_lines(self._node_id, pasted_lines(text))
            return
        self.textCursor().insertText(" ".join(part for part in text.splitlines() if part))

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusOutEvent(event)
        self._host.typing_paused()
