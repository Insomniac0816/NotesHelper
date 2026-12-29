"""The LaTeX side of the graph sketcher (task 8.10): the graph's pgfplots code, typed with
line numbers, and under it what is not supported or not right, and which lines pgfplots
cannot draw (``core.graph_tikz``).
"""

from __future__ import annotations

import re
from typing import Final

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPlainTextEdit,
    QScrollBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.graph_tikz import MAX_LENGTH, Code, Problem
from notes_helper.ui.graph.painter import code_families
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

CODE_SIZE: Final = design_scale.HINT
STILL_DRAWN: Final = "The rest is still drawn. Change or remove this line to go back to {0}."
KEPT_ONE: Final = "Line {0} is kept as a comment. pgfplots cannot draw it, but the app still does."
KEPT_MANY: Final = (
    "Lines {0} are kept as comments. pgfplots cannot draw them, but the app still does."
)


def kept_text(lines: tuple[int, ...]) -> str:
    if len(lines) == 1:
        return KEPT_ONE.format(lines[0])
    names = [str(n) for n in lines]
    return KEPT_MANY.format(f"{', '.join(names[:-1])} and {names[-1]}")


def problem_text(problems: tuple[Problem, ...]) -> str:
    """The first problem, and how many more there are."""
    text = problems[0].text()
    if not text.endswith("."):
        text += "."
    more = len(problems) - 1
    if more:
        text += f" There {'is 1 more' if more == 1 else f'are {more} more'} below."
    return text


class _Comments(QSyntaxHighlighter):
    """Comments in the muted colour."""

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt's name)
        match = re.search(r"(?<!\\)%", text)
        if match is not None:
            look = QTextCharFormat()
            look.setForeground(QColor(current_tokens().text_muted))
            self.setFormat(match.start(), len(text) - match.start(), look)


class _Numbers(QWidget):
    """The line numbers beside the code."""

    def __init__(self, box: CodeBox) -> None:
        super().__init__(box)
        self._box = box
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._box.paint_numbers(self)


class CodeBox(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphCode")
        font = QFont()
        font.setFamilies(code_families())
        font.setPixelSize(CODE_SIZE)
        self.setFont(font)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._wrong: frozenset[int] = frozenset()
        self._numbers = _Numbers(self)
        self._comments = _Comments(self.document())
        self.blockCountChanged.connect(self._make_room)
        self.updateRequest.connect(self._scroll_numbers)
        theme_signal().changed.connect(self._restyle)
        self._make_room()

    @Slot()
    def _restyle(self) -> None:
        self._comments.rehighlight()
        self.mark_wrong(self._wrong)

    def _room(self) -> int:
        digits = max(len(str(self.blockCount())), 2)
        return round(QFontMetricsF(self.font()).horizontalAdvance("9") * digits) + 26

    @Slot()
    def _make_room(self) -> None:
        self.setViewportMargins(self._room(), 0, 0, 0)

    @Slot(QRect, int)
    def _scroll_numbers(self, rect: QRect, dy: int) -> None:
        if dy:
            self._numbers.scroll(0, dy)
        else:
            self._numbers.update(0, rect.y(), self._numbers.width(), rect.height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        area = self.contentsRect()
        self._numbers.setGeometry(area.left(), area.top(), self._room() - 4, area.height())

    def paint_numbers(self, numbers: _Numbers) -> None:
        tokens = current_tokens()
        painter = QPainter(numbers)
        painter.setFont(self.font())
        top_margin = self.viewport().y() - numbers.y()
        block = self.firstVisibleBlock()
        while block.isValid():
            shown = self.blockBoundingGeometry(block).translated(self.contentOffset())
            if shown.top() > numbers.height():
                break
            wrong = block.blockNumber() + 1 in self._wrong
            row = QRectF(0, shown.top() + top_margin, numbers.width() - 6, shown.height())
            if wrong:
                painter.fillRect(QRectF(2, row.top(), 3, row.height()), QColor(tokens.danger))
            painter.setPen(QColor(tokens.danger if wrong else tokens.text_muted))
            painter.drawText(
                row,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                str(block.blockNumber() + 1),
            )
            block = block.next()

    def mark_wrong(self, lines: frozenset[int]) -> None:
        """Tint the lines with something wrong in them (counted from 1)."""
        self._wrong = lines
        marks: list[QTextEdit.ExtraSelection] = []
        for number in sorted(lines):
            block = self.document().findBlockByNumber(number - 1)
            if not block.isValid():
                continue
            mark = QTextEdit.ExtraSelection()
            look = QTextCharFormat()
            look.setBackground(QColor(current_tokens().surface_raised))
            look.setProperty(QTextFormat.Property.FullWidthSelection, True)
            mark.format = look
            mark.cursor = QTextCursor(block)
            marks.append(mark)
        self.setExtraSelections(marks)
        self._numbers.update()

    def go_to_line(self, number: int) -> None:
        block = self.document().findBlockByNumber(number - 1)
        if block.isValid():
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            self.setTextCursor(cursor)
            self.ensureCursorVisible()

    def put(self, text: str, *, join: bool = False) -> None:
        """Change the code to ``text`` where it differs, as one undo step (``join``: part
        of the one before), the cursor staying in its line."""
        old = self.toPlainText()
        if text == old:
            return
        start = 0
        shorter = min(len(old), len(text))
        while start < shorter and old[start] == text[start]:
            start += 1
        end = 0
        while end < shorter - start and old[-1 - end] == text[-1 - end]:
            end += 1
        cursor = QTextCursor(self.document())
        if join:
            cursor.joinPreviousEditBlock()
        else:
            cursor.beginEditBlock()
        cursor.setPosition(_units(old[:start]))
        cursor.setPosition(_units(old[: len(old) - end]), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text[start : len(text) - end])
        cursor.endEditBlock()


def _units(text: str) -> int:
    """How many characters Qt counts in ``text`` (two for one beyond the BMP)."""
    return len(text) + sum(ord(c) > 0xFFFF for c in text)


class _Message(QWidget):
    """An icon and what it says, over one or two lines of text."""

    def __init__(self, name: str, token: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphClear")
        self._icon, self._token = name, token
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(24, 22)
        self.text_label = QLabel()
        self.text_label.setObjectName("graphProblem" if token == "danger" else "graphNote")
        self.more_label = QLabel()
        self.more_label.setObjectName("graphNote")
        layout = QGridLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(2)
        layout.setColumnStretch(1, 1)
        layout.addWidget(self.icon_label, 0, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.text_label, 0, 1)
        layout.addWidget(self.more_label, 1, 1)
        for label in (self.text_label, self.more_label):
            label.setWordWrap(True)
        theme_signal().changed.connect(self._draw)
        self._draw()

    @Slot()
    def _draw(self) -> None:
        colour = str(getattr(current_tokens(), self._token))
        self.icon_label.setPixmap(
            icon(self._icon, colour, 20).pixmap(QSize(20, 20), self.devicePixelRatio())
        )

    def show_text(self, text: str, more: str = "") -> None:
        self.text_label.setText(text)
        self.more_label.setText(more)
        self.more_label.setVisible(bool(more))
        self.setVisible(bool(text))


class LatexPanel(QWidget):
    """The code and its messages. ``edited(text)`` fires when the student changes it. ``of``:
    what it is the LaTeX of. ``back``: the other side of the switch."""

    edited = Signal(str)
    history_changed = Signal()

    def __init__(
        self, parent: QWidget | None = None, *, of: str = "graph", back: str = "Lines"
    ) -> None:
        super().__init__(parent)
        self._back = back
        self.box = CodeBox()
        self.box.setAccessibleName(f"LaTeX of the {of}")
        self.problem = _Message("warning", "danger")
        self.note = _Message("info", "text_muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.box, 1)
        layout.addWidget(self.problem)
        layout.addWidget(self.note)
        self._quiet = False
        self._said = ""  # the code as last told
        self.box.textChanged.connect(self._on_text)
        document = self.box.document()
        document.undoAvailable.connect(lambda _on: self.history_changed.emit())
        document.redoAvailable.connect(lambda _on: self.history_changed.emit())
        self.show_code(None)

    @property
    def text(self) -> str:
        return self.box.toPlainText()

    @property
    def can_undo(self) -> bool:
        return self.box.document().isUndoAvailable()

    @property
    def can_redo(self) -> bool:
        return self.box.document().isRedoAvailable()

    def start(self, text: str) -> None:
        """Show ``text``, with no undo history of its own."""
        self._quiet = True
        self.box.setPlainText(text)
        self._quiet = False
        self._said = self.text
        bar: QScrollBar = self.box.verticalScrollBar()
        bar.setValue(0)

    def put(self, text: str, *, join: bool = False) -> None:
        """Change the code for something done elsewhere: the plane moved, the axes set."""
        self._quiet = True
        self.box.put(text, join=join)
        self._quiet = False
        self._said = self.text

    @Slot()
    def _on_text(self) -> None:
        text = self.box.toPlainText()
        if self._quiet or text == self._said:
            return  # a change of colours is no edit, though Qt reports one
        self._said = text
        if len(text) > 2 * MAX_LENGTH:  # a whole document pasted: not read at all
            text = text[: 2 * MAX_LENGTH]
        self.edited.emit(text)

    def show_code(self, code: Code | None) -> None:
        """What is wrong in the code, and what it keeps as comments."""
        kept = code.kept if code is not None else ()
        self.say(code.problems if code is not None else (), kept_text(kept) if kept else "")

    def say(self, problems: tuple[Problem, ...], note: str = "") -> None:
        """What is wrong, and what else there is to know."""
        self.box.mark_wrong(frozenset(p.line for p in problems))
        self.problem.show_text(
            problem_text(problems) if problems else "",
            STILL_DRAWN.format(self._back) if problems else "",
        )
        self.note.show_text(note)
