"""The mouse and the keys on a row (``node_row``): what a press, a move or a key asks of the view.

Each method is given the row, so a row and its input do not hold each other. It says whether it
used the event: if not, the row does what any widget does with it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QCursor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from notes_helper.ui.reader.row_look import PEEK_TIP, SelectMode, handle_tip, select_mode

if TYPE_CHECKING:
    from notes_helper.ui.reader.node_row import NodeRow


class RowInput:
    def __init__(self) -> None:
        self.press_at: QPointF | None = None  # where the drag handle was pressed
        self.dragging = False  # moved past the drag distance since
        self.link_pressed: int | None = None  # the link the button went down on (9.9)
        self.peeking: int | None = None  # study mode: the blank whose eye is held down
        self.wants_edit = False  # double-clicked while reading: the button is still down
        self.focus_before: QWidget | None = None  # the focus as the pointer got to an eye

    def end_drag(self) -> None:
        """Forget the press on the handle."""
        self.press_at, self.dragging = None, False

    def _hit(self, row: NodeRow, point: QPointF) -> str:
        if row.has_children and row.chevron_rect().adjusted(-4, -4, 4, 4).contains(point):
            return "toggle"
        if row.collapsed and row.badge_rect().adjusted(-2, -2, 2, 2).contains(point):
            return "toggle"
        tagged = row.page is not None and row.tag_visible() and row.host.pages_open()
        if tagged and row.tag_rect().contains(point):
            return "page"
        return ""

    def press(self, row: NodeRow, event: QMouseEvent) -> bool:
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        if row.on_handle(event.position()) and not select_mode(event.modifiers()):
            self.press_at = event.position()
            row.setFocus(Qt.FocusReason.MouseFocusReason)
            row.host.grab_row(row)
            event.accept()
            return True
        hit = self._hit(row, event.position())
        mode = select_mode(event.modifiers()) if row.editing else None
        peek = row.peek_at(event.position()) if not hit else None
        if peek is not None:
            # Study mode: the answer shows only while the eye is held down. Revealing
            # for good is Escape in the blank, or Reveal all.
            self.peeking = peek
            row.host.blank_peeked(row, self.focus_before)
            row.show_answer(peek)
            event.accept()
            return True
        blank = row.blank_at(event.position()) if not hit else None
        if blank is not None:
            row.host.blank_clicked(row, blank)
            event.accept()
            return True
        link = row.link_at(event.position()) if not hit else None
        if row.editing:  # a click there is for typing: Ctrl/Cmd+click follows a link
            link = link if mode is SelectMode.TOGGLE else None
        self.link_pressed = link
        if row.editing and link is not None:
            event.accept()
            return True
        if mode is not None and hit != "toggle":
            row.host.select_row(row, mode)
            event.accept()
            return True
        row.setFocus(Qt.FocusReason.MouseFocusReason)
        if hit == "toggle":
            row.host.toggle(row.node_id)
        elif hit == "page":
            row.host.open_page(row.node_id)
        elif row.editing:
            row.host.edit_row(row, event.position())
        else:
            row.host.press_text(event.globalPosition())
        event.accept()
        return True

    def may_edit(self, row: NodeRow, event: QMouseEvent) -> bool:
        """Whether a double-click is one on plain text while reading, where nothing answers it.
        Asked before the press it also is."""
        at = event.position()
        plain = event.button() == Qt.MouseButton.LeftButton and not self._hit(row, at)
        return plain and not row.editing and row.blank_at(at) is None

    def move(self, row: NodeRow, event: QMouseEvent) -> bool:
        if row.host.move_text(event.globalPosition(), event.buttons()):
            event.accept()
            return True
        press = self.press_at
        if press is not None:
            far = (event.position() - press).manhattanLength()
            if self.dragging or far >= QApplication.startDragDistance():
                self.dragging = True
                row.host.drag_row(row, event.globalPosition())
            event.accept()
            return True
        if self.peeking is not None:
            event.accept()  # the eye is held: the answer stays up until it is let go
            return True
        peek = row.peek_at(event.position())
        if peek is not None:
            # Qt moves the focus before a press arrives: note where it is now, so
            # pressing the eye can give it back (to the blank being typed, say).
            self.focus_before = QApplication.focusWidget()
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.setToolTip(PEEK_TIP)
        elif row.on_handle(event.position()):
            row.setCursor(Qt.CursorShape.OpenHandCursor)
            row.setToolTip(handle_tip())
        else:
            over = row.link_at(event.position())
            if row.editing and select_mode(event.modifiers()) is not SelectMode.TOGGLE:
                over = None
            hand = bool(self._hit(row, event.position())) or (
                over is not None and bool(row.host.link_tip(over))
            )
            shape = Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor
            if not hand and row.blank_at(event.position()) is not None:
                shape = Qt.CursorShape.IBeamCursor  # study mode: type in the blank
            text = None if hand else row.host.text_cursor(row.on_text(event.position()))
            row.setCursor(text if text is not None else QCursor(shape))
            row.setToolTip("")
        return False

    def release(self, row: NodeRow, event: QMouseEvent) -> bool:
        if self.peeking is not None and event.button() == Qt.MouseButton.LeftButton:
            self.peeking = None
            QToolTip.hideText()
            event.accept()
            return True
        if self.wants_edit:  # now, as letting go would hide the hint
            self.wants_edit = False
            row.host.edit_wanted()
        if event.button() == Qt.MouseButton.LeftButton:
            pressed, self.link_pressed = self.link_pressed, None
            held = row.host.release_text()
            # A click on a link follows it; a drag that started on one selected its text.
            if pressed is not None and not row.host.text_selected():
                if row.link_at(event.position()) == pressed:
                    row.host.follow_link(row, pressed)
                event.accept()
                return True
            if held:
                event.accept()
                return True
        if self.press_at is None or event.button() != Qt.MouseButton.LeftButton:
            return False
        dragging = self.dragging
        row.end_drag()
        if dragging:
            row.host.drop_row(row, event.globalPosition())
        event.accept()
        return True

    def key(self, row: NodeRow, event: QKeyEvent) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape and self.press_at is not None:
            row.end_drag()
            row.host.cancel_drag()
            event.accept()
            return True
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        plain = not mods
        if (
            row.editing
            and mods == Qt.KeyboardModifier.ShiftModifier
            and key in (Qt.Key.Key_Up, Qt.Key.Key_Down)
        ):
            row.host.extend_focus(row, -1 if key == Qt.Key.Key_Up else 1)
            event.accept()
            return True
        if not plain:
            return False
        if row.editing and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            row.host.edit_row(row, None)
        elif row.editing and key == Qt.Key.Key_Escape:
            if not row.host.escape_row(row):
                event.ignore()
                return True
        elif key == Qt.Key.Key_Space and row.has_children:
            row.host.toggle(row.node_id)
        elif key == Qt.Key.Key_Left:
            if row.has_children and not row.collapsed:
                row.host.toggle(row.node_id)
            else:
                row.host.focus_parent(row)
        elif key == Qt.Key.Key_Right:
            if row.collapsed:
                row.host.toggle(row.node_id)
            elif row.has_children:
                row.host.focus_first_child(row)
        elif (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and row.page is not None
            and row.host.pages_open()
        ):
            row.host.open_page(row.node_id)
        elif key == Qt.Key.Key_Up:
            row.host.move_focus(row, -1)
        elif key == Qt.Key.Key_Down:
            row.host.move_focus(row, 1)
        else:
            return False
        event.accept()
        return True
