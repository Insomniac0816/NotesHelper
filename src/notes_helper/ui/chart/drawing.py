"""Draws what an image node's ``graph`` holds: a graph, a chart or a geometry diagram
(``core.drawing``)."""

from __future__ import annotations

import math

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize, QSizeF
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from notes_helper.core.chart import Chart
from notes_helper.core.drawing import Drawing, read_drawing
from notes_helper.core.geometry import Diagram
from notes_helper.ui.chart.painter import NOTE_WIDTH, chart_size, paint_chart
from notes_helper.ui.diagram.painter import diagram_size, paint_diagram
from notes_helper.ui.graph.painter import (
    PICTURE_SCALE,
    GraphLook,
    graph_png,
    note_size,
    paint_graph,
)


def drawing_size(drawing: Drawing, room: float) -> QSizeF:
    """Its size in a note, ``room`` px wide at most."""
    if isinstance(drawing, Diagram):
        return diagram_size(drawing, room)
    return chart_size(room) if isinstance(drawing, Chart) else note_size(drawing, room)


def paint_drawing(
    painter: QPainter,
    rect: QRectF,
    drawing: Drawing,
    look: GraphLook,
    font: QFont | None = None,
) -> None:
    """``font``: for the text of a chart; the others have the maths font."""
    if isinstance(drawing, Chart):
        paint_chart(painter, rect, drawing, look, font=font)
    elif isinstance(drawing, Diagram):
        paint_diagram(painter, rect, drawing, look)
    else:
        paint_graph(painter, rect, drawing, look)


def drawing_png(source: str, look: GraphLook) -> bytes:
    """A stored graph, chart or diagram as a PNG, for Markdown export."""
    drawing = read_drawing(source)
    if not isinstance(drawing, Chart | Diagram):
        return graph_png(source, look)
    size = drawing_size(drawing, NOTE_WIDTH)
    pixels = QSize(
        math.ceil(size.width() * PICTURE_SCALE), math.ceil(size.height() * PICTURE_SCALE)
    )
    image = QImage(pixels, QImage.Format.Format_RGB32)
    image.fill(QColor(look.ground))
    painter = QPainter(image)
    painter.scale(PICTURE_SCALE, PICTURE_SCALE)
    rect = QRectF(0, 0, size.width(), size.height())
    if isinstance(drawing, Diagram):
        paint_diagram(painter, rect, drawing, look, radius=0, border=False)
    else:
        paint_chart(painter, rect, drawing, look, radius=0, border=False)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # PySide accepts only a str format here, though its stubs say bytes.
    image.save(buffer, "PNG")  # type: ignore[call-overload]
    return bytes(buffer.data().data())
