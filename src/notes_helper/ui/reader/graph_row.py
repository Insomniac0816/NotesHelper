"""A graph (task 8.10), a chart (task 9.21) or a diagram (task 9.25) in a note: an
image node with a ``graph`` instead of a picture file. It is drawn from its source, in the
theme's colours and sharp at any size, with its caption under it like any picture's.

In edit mode a click on the drawing selects the row; Enter or a double-click on it opens the
graph sketcher or the pop-up of the other two (``RowHost.open_graph``). F2 or a click on the caption
edits the caption.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from notes_helper.core.chart import Chart
from notes_helper.core.drawing import Drawing, DrawingKind, description, read_drawing
from notes_helper.core.geometry import Diagram
from notes_helper.core.graph import Graph
from notes_helper.core.model import Node, TreeNode
from notes_helper.ui.chart.drawing import drawing_size, paint_drawing
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.picture_row import ImageRow
from notes_helper.ui.reader.row_host import RowHost
from notes_helper.ui.reader.row_look import IMAGE_GAP, LEADING, TagMode
from notes_helper.ui.theme import current_tokens


class GraphRow(ImageRow):
    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        *,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        self._graph: Drawing = read_drawing(item.node.graph or "")
        self._drawn: QPixmap | None = None
        self._drawn_key: tuple[object, ...] = ()
        super().__init__(
            item,
            host,
            None,
            indent=indent,
            text_size=text_size,
            fonts=fonts,
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )

    @property
    def graph(self) -> Graph:
        """The graph; an empty one if the row is something else."""
        return self._graph if isinstance(self._graph, Graph) else Graph()

    @property
    def chart(self) -> Chart | None:
        """The chart, if the row is one."""
        return self._graph if isinstance(self._graph, Chart) else None

    @property
    def is_chart(self) -> bool:
        return self.chart is not None

    @property
    def diagram(self) -> Diagram | None:
        """The diagram, if the row is one."""
        return self._graph if isinstance(self._graph, Diagram) else None

    @property
    def drawing_kind(self) -> DrawingKind:
        if self.is_chart:
            return DrawingKind.CHART
        return DrawingKind.GRAPH if self.diagram is None else DrawingKind.DIAGRAM

    @property
    def image_found(self) -> bool:
        return True

    @property
    def loaded(self) -> bool:
        return self._drawn is not None

    def _node_changed(self, old: Node) -> None:
        super()._node_changed(old)
        if self.item.node.graph != old.graph:
            self._graph = read_drawing(self.item.node.graph or "")

    def _update_accessible(self) -> None:
        super()._update_accessible()
        said = description(self._graph)
        self.setAccessibleName(f"{self.text}. {said}" if self.text else said)

    # Drawing

    def picture_size(self, width: int) -> QSize:
        return drawing_size(self._graph, self._text_width(width)).toSize()

    def drawing_rect(self) -> QRectF:
        """Where it is drawn (row coordinates)."""
        top, _ = self._padding()
        size = self.picture_size(self.width())
        return QRectF(float(self._text_left()), float(top), size.width(), size.height())

    def _paint_content(self, painter: QPainter) -> None:
        rect = self.drawing_rect()
        painter.drawPixmap(rect.topLeft(), self._picture(rect.size().toSize()))
        if self._shows_caption():
            self._paint_text(painter, rect.bottom() + IMAGE_GAP)

    def _picture(self, size: QSize) -> QPixmap:
        """The drawing, kept until the graph, the size, the font or the theme changes."""
        tokens, ratio = current_tokens(), self.devicePixelRatioF()
        font = self.text_font
        key = (self._graph, size, ratio, tokens, font.families())
        if self._drawn is None or key != self._drawn_key:
            picture = QPixmap(size * ratio)
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(picture)
            paint_drawing(
                painter,
                QRectF(0, 0, size.width(), size.height()),
                self._graph,
                GraphLook.of(tokens),
                font,
            )
            painter.end()
            self._drawn, self._drawn_key = picture, key
        return self._drawn

    # Opening it

    def on_drawing(self, point: QPointF) -> bool:
        """``point`` is not on the caption: a click there selects the row."""
        return point.y() < self.drawing_rect().bottom() + IMAGE_GAP / 2

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        left = event.button() == Qt.MouseButton.LeftButton
        if self._editing and left and self.drawing_rect().contains(event.position()):
            self._host.open_graph(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if self._editing and enter and not mods:
            self._host.open_graph(self)
            event.accept()
            return
        super().keyPressEvent(event)
