"""The notebook's name in the reader's header, the field that renames it, and the reading time."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import (
    QPoint,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolTip,
    QWidget,
)

from notes_helper.core.reading import EMPTY_STATS, ReadingStats

RENAME_NOTEBOOK_TIP: Final = "Double-click to rename the notebook"
RENAME_BLOCKED_TIP: Final = "Press \u2713 first to rename the notebook"
READING_TIP: Final = "Reading time for this note"
TITLE_MIN_WIDTH: Final = 80
TITLE_PAD: Final = 8  # left and right of the notebook's name


class ReadingPill(QLabel):
    """ "~25 min read". Hovering or focusing it shows the counts behind the estimate."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("readingPill")
        self.setProperty("role", "count")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(32)  # QSS drops the rounding if the radius passes half the height
        self._stats = EMPTY_STATS
        self.set_stats(EMPTY_STATS)

    @property
    def stats(self) -> ReadingStats:
        return self._stats

    def set_stats(self, stats: ReadingStats) -> None:
        self._stats = stats
        self.setText(stats.label)
        self.setToolTip(f"{READING_TIP}\n{stats.detail}")
        self.setAccessibleName(f"{READING_TIP} {stats.label}")
        self.setAccessibleDescription(stats.detail)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() + 4)), self.toolTip(), self)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        QToolTip.hideText()


class TitleField(QLineEdit):
    """The notebook name while renaming it in the header: plain text on one line. Enter
    or leaving the field commits it (``committed``); Escape puts back the name it had.
    Enter, Escape and leaving all end the rename (``finished``)."""

    committed = Signal(str)
    finished = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = ""

    def set_title(self, title: str) -> None:
        self._title = title
        self.setText(title)
        self.setCursorPosition(0)

    def revert(self) -> None:
        self.setText(self._title)

    def commit(self) -> None:
        if self.text() != self._title:
            self.committed.emit(self.text())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            self.finished.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.revert()
            self.finished.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.commit()
        self.finished.emit()


class ElidedTitle(QLabel):
    """A title that shortens with "…" when the header is narrow, instead of widening the
    window. The full title is in its tooltip and accessible name. ``TITLE_PAD`` at both sides
    of the text is what ``sizeHint`` asks for and ``_elide`` keeps free."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self._hint = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        # Said here, as Qt otherwise adds an indent of its own to a label with a border,
        # which nothing counted: the last letter was cut (task 8.28).
        self.setIndent(TITLE_PAD)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    @property
    def full_text(self) -> str:
        return self._full

    def set_title(self, title: str) -> None:
        self._full = title
        self.setAccessibleName(title)
        self.updateGeometry()
        self._elide()

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        margins = self.contentsMargins()
        width = self._text_width() + 2 * TITLE_PAD + margins.left() + margins.right()
        return QSize(width, hint.height())

    def _text_width(self) -> int:
        """The full title's width. ``sizeHint`` and ``_elide`` must both measure it this way:
        at a scale such as 125% it is rounded, and ``elidedText`` compares the exact width,
        so a title given all it asked for was shortened (task 8.28)."""
        return self.fontMetrics().horizontalAdvance(self._full)

    def minimumSizeHint(self) -> QSize:
        return QSize(TITLE_MIN_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        room = max(self.contentsRect().width() - 2 * TITLE_PAD, 10)
        shown = self._full
        if self._text_width() > room:
            shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, room)
        if shown != self.text():
            self.setText(shown)
        lines = [self._full if shown != self._full else "", self._hint]
        self.setToolTip("\n".join(line for line in lines if line))

    def set_hint(self, hint: str) -> None:
        """A line for the tooltip, under the full title when it is shortened."""
        self._hint = hint
        self._elide()


class NotebookTitle(ElidedTitle):
    """The notebook name in the reader's header. Double-click it, or press Enter or F2 on
    it, to rename the notebook (``rename_requested``) while ``renamable``."""

    rename_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "readerTitle")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # for the :hover style
        self.set_renamable(True)

    @property
    def renamable(self) -> bool:
        return bool(self.property("renamable"))

    def set_renamable(self, renamable: bool) -> None:
        self.set_hint(RENAME_NOTEBOOK_TIP if renamable else RENAME_BLOCKED_TIP)
        if self.property("renamable") == renamable:
            return
        self.setProperty("renamable", renamable)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_title(self, title: str) -> None:
        super().set_title(title)
        self.setAccessibleName(f"Notebook {title}")
        self.setAccessibleDescription(RENAME_NOTEBOOK_TIP)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.renamable:
            self.rename_requested.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if plain and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            if self.renamable:
                self.rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)
