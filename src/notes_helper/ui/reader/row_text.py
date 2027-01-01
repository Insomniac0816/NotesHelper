"""The text of a row (``node_row``): laying it out, and what is where in it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QTextCharFormat,
    QTextLayout,
    QTextLine,
    QTextOption,
)

from notes_helper.core.marks import link_marks
from notes_helper.core.study import blanks
from notes_helper.ui.text_formats import from_qt, to_qt
from notes_helper.ui.theme import current_tokens

if TYPE_CHECKING:
    from notes_helper.ui.reader.node_row import NodeRow


def lay_out(
    text: str,
    font: QFont,
    formats: list[QTextLayout.FormatRange],
    width: float,
    leading: int,
) -> tuple[QTextLayout, float]:
    """``text`` laid out ``width`` wide, with ``leading`` between its lines, and its height."""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    if formats:
        layout.setFormats(formats)
    y = 0.0
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        # As QTextDocument (the inline editor) does: the font's own line gap counts,
        # else lines mixing scripts (CJK with Latin punctuation) grow taller on editing.
        line.setLeadingIncluded(True)
        line.setLineWidth(max(width, 10.0))
        # Half the leading above the line, in whole pixels: the inline editor can only
        # match whole pixels (QTextDocument rounds its margins).
        line.setPosition(QPointF(0, y + leading // 2))
        y += line.height() + leading
    layout.endLayout()
    if y == 0:  # empty text: still one line high
        y = QFontMetricsF(font).height() + leading
    return layout, y


def cursor_x(line: object, position: int) -> float:
    """``QTextLine.cursorToX``: PySide6 returns the x alone or with the position."""
    result = line.cursorToX(position)  # type: ignore[attr-defined]
    return float(result[0] if isinstance(result, tuple) else result)


def index_in(layout: QTextLayout, point: QPointF, text: str) -> int:
    """The place in ``text``, laid out in ``layout`` (perhaps with a badge after it), nearest
    to ``point``: in the first or last line if it is above or below them all."""
    count = layout.lineCount()
    if not count:
        return 0
    at = next((i for i in range(count - 1) if point.y() < layout.lineAt(i + 1).y()), count - 1)
    line = layout.lineAt(at)
    found = line.xToCursor(point.x(), QTextLine.CursorPosition.CursorBetweenCharacters)
    return min(from_qt(text, int(found)), len(text))


def caret_in(layout: QTextLayout, text: str, index: int) -> QRectF:
    at = to_qt(text, index)
    line = layout.lineForTextPosition(max(at - 1, 0))  # not the start of the next line
    if not line.isValid():
        return QRectF()
    return QRectF(min(cursor_x(line, at), line.width()), line.y(), 0.0, line.height())


def on_line(layout: QTextLayout, point: QPointF) -> bool:
    lines = (layout.lineAt(i) for i in range(layout.lineCount()))
    return any(line.naturalTextRect().contains(point) for line in lines)


def selected_range(text: str, start: int, end: int) -> QTextLayout.FormatRange:
    """``[start, end)`` of ``text`` in the look of selected text."""
    tokens = current_tokens()
    span = QTextLayout.FormatRange()
    span.start = to_qt(text, start)
    span.length = to_qt(text, end) - span.start
    look = QTextCharFormat()
    look.setBackground(QColor(tokens.accent))
    look.setForeground(QColor(tokens.on_accent))
    span.format = look
    return span


def highlight_ranges(row: NodeRow) -> list[QTextLayout.FormatRange]:
    """The search matches as selections drawn over the laid-out text."""
    tokens = current_tokens()
    size = len(row.text)
    ranges = []
    for index, (start, length) in enumerate(row.highlights):
        length = min(length, size - start)
        start = row.text_place(start)  # study mode moves text after a blank
        if start < 0 or length <= 0:
            continue
        look = QTextCharFormat()
        if index == row.current_highlight:
            look.setBackground(QColor(tokens.match_current_bg))
            look.setForeground(QColor(tokens.on_match_current))
        else:
            look.setBackground(QColor(tokens.match_bg))
        span = QTextLayout.FormatRange()
        span.start, span.length, span.format = start, length, look
        ranges.append(span)
    if row.text_part is not None and row.study is None:
        ranges.append(selected_range(row.text, *row.text_part))
    return ranges


def link_in(row: NodeRow, layout: QTextLayout, inner: QPointF) -> int | None:
    """The link of ``row`` under ``inner`` (a place in ``layout``, its text): the id of the row it
    leads to. None in a covered blank."""
    text = row.shown_text
    covered = blanks(row.text, row.marks) if row.study is not None else []
    for start, end, target in link_marks(row.marks):
        if any(blank.start < end and start < blank.end for blank in covered):
            continue
        first, last = to_qt(text, row.text_place(start)), to_qt(text, row.text_place(end))
        for index in range(layout.lineCount()):
            line = layout.lineAt(index)
            a = max(first, line.textStart())
            b = min(last, line.textStart() + line.textLength())
            if a < b and line.y() <= inner.y() < line.y() + line.height():
                x1, x2 = sorted((cursor_x(line, a), cursor_x(line, b)))
                if x1 <= inner.x() < x2:
                    return target
    return None
