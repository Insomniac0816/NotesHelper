"""What a row paints around its text (``node_row``): the edit outline, the tints of a selection
and of the current match, a callout's box, and the chevron, drag handle, page tag and card mark."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from notes_helper.core.callout import tone
from notes_helper.core.study import Piece
from notes_helper.ui.callouts import CALLOUT_ICONS, ICON_SIZE, paint_box
from notes_helper.ui.icons import icon
from notes_helper.ui.reader.row_look import (
    CALLOUT_RADIUS,
    CARD_MARK,
    CHANGED_BAR_WIDTH,
    MATCH_BAR_WIDTH,
    ROW_RADIUS,
    CalloutBox,
    Outline,
)
from notes_helper.ui.theme import current_tokens

if TYPE_CHECKING:
    from notes_helper.ui.reader.node_row import NodeRow


def paint_callout(row: NodeRow, painter: QPainter, box: CalloutBox) -> None:
    tokens = current_tokens()
    if box.left is not None:
        paint_box(painter, row.callout_rect(), box.preset, tokens, CALLOUT_RADIUS)
    if row.shows_callout_icon:
        look = icon(CALLOUT_ICONS[box.preset], tone(tokens, box.preset), ICON_SIZE)
        painter.drawPixmap(row.callout_icon_rect().topLeft(), look.pixmap(ICON_SIZE, ICON_SIZE))


def paint_match_tint(row: NodeRow, painter: QPainter) -> None:
    tokens = current_tokens()
    area = row.match_tint_rect()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(tokens.accent_soft))
    painter.drawRoundedRect(area, ROW_RADIUS, ROW_RADIUS)
    bar = QRectF(area.left(), area.top() + 4, MATCH_BAR_WIDTH, max(area.height() - 8, 4))
    painter.setBrush(QColor(tokens.accent))
    painter.drawRoundedRect(bar, MATCH_BAR_WIDTH / 2, MATCH_BAR_WIDTH / 2)


def paint_band(row: NodeRow, painter: QPainter) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(current_tokens().accent_soft))
    painter.drawRoundedRect(row.band_rect(), ROW_RADIUS, ROW_RADIUS)


def paint_selected(row: NodeRow, painter: QPainter) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(current_tokens().accent_soft))
    painter.drawRoundedRect(row.outline_rect(), ROW_RADIUS, ROW_RADIUS)


def paint_outline(row: NodeRow, painter: QPainter) -> None:
    tokens = current_tokens()
    outline = row.outline
    if outline is Outline.TYPING:
        pen = QPen(QColor(tokens.accent), 1.5)
    elif outline is Outline.FOCUS:
        pen = QPen(QColor(tokens.text_muted), 1.25, Qt.PenStyle.DashLine)
        pen.setDashPattern([3.0, 3.0])
    else:
        pen = QPen(QColor(tokens.border), 1.0, Qt.PenStyle.DashLine)
        pen.setDashPattern([3.0, 3.0])
        # One device pixel: at a scaled display (125%) a dashed 1 px pen loses Qt's
        # fast path and costs about 1.6 ms a row, a whole page 20 ms (task 7.18).
        pen.setCosmetic(True)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(
        row.outline_rect().adjusted(0.5, 0.5, -0.5, -0.5), ROW_RADIUS, ROW_RADIUS
    )


def paint_changed(row: NodeRow, painter: QPainter) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(current_tokens().changed_mark))
    radius = CHANGED_BAR_WIDTH / 2
    painter.drawRoundedRect(row.changed_rect(), radius, radius)


def paint_card_mark(row: NodeRow, painter: QPainter) -> None:
    look = icon("cards", current_tokens().accent, CARD_MARK)
    painter.drawPixmap(row.card_rect().topLeft(), look.pixmap(CARD_MARK, CARD_MARK))


def paint_chevron(row: NodeRow, painter: QPainter) -> None:
    rect = row.chevron_rect()
    colour = QColor(current_tokens().text_muted)
    pen = QPen(colour, 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    c = rect.center()
    path = QPainterPath()
    path.moveTo(-2.5, -5)
    path.lineTo(2.5, 0)
    path.lineTo(-2.5, 5)
    painter.save()
    painter.translate(c)
    painter.rotate(row.chevron_angle)
    painter.drawPath(path)
    painter.restore()


def paint_handle(row: NodeRow, painter: QPainter) -> None:
    """Six dots: a grip to drag the node by."""
    rect = row.handle_rect()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(current_tokens().text_muted))
    c = rect.center()
    for dx in (-2.5, 2.5):
        for dy in (-5.0, 0.0, 5.0):
            painter.drawEllipse(QPointF(c.x() + dx, c.y() + dy), 1.2, 1.2)


def paint_tag(row: NodeRow, painter: QPainter) -> None:
    tokens = current_tokens()
    rect = row.tag_rect()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(tokens.surface_raised))
    painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    painter.setPen(QColor(tokens.text_muted))
    painter.setFont(row.tag_font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, row.page_tag())


def paint_peeks(row: NodeRow, painter: QPainter) -> None:
    """Study mode: an eye at the end of each covered block."""
    shown = row.study
    if shown is None:
        return
    colour = current_tokens().text
    for span in shown.spans:
        if span.piece is not Piece.PEEK:
            continue
        rect = row.peek_rect(span.blank)
        size = max(min(round(rect.height()) - 4, 18), 10)
        pixmap = icon("eye", colour, size).pixmap(size, size)
        x = rect.center().x() - size / 2
        y = rect.center().y() - size / 2
        painter.drawPixmap(QPointF(x, y), pixmap)
