"""A typed equation in a note."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QHelpEvent, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QToolTip, QWidget

from notes_helper.core.equation import Drawn, render
from notes_helper.core.marks import Format, highlight_of
from notes_helper.core.model import TreeNode
from notes_helper.ui.icons import icon
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_host import RowHost
from notes_helper.ui.reader.row_look import (
    CODE_PAD,
    EQUATION_PAD,
    LEADING,
    ROW_RADIUS,
    RowKind,
    TagMode,
)
from notes_helper.ui.text_formats import code_family
from notes_helper.ui.theme import current_tokens


class EquationRow(NodeRow):
    """A typed equation (task 7.24), drawn from its LaTeX source like a LaTeX display
    equation: centred, at the row's text size, in the row's text colour, scaled down only
    to fit the width. The drawing is made when the row is painted and kept in memory
    (``core.equation.render``); a highlight is painted behind it.

    LaTeX the app cannot draw shows as its source, in the code look, with a warning mark
    where a chevron would be (an equation has no children); the tooltip says what is
    wrong. Search matches tint the equation, as they would its text.

    In study mode (task 6.17) a hidden highlight covers the whole equation in its colour,
    with the eye at its right end: holding the eye shows the equation, and Reveal all
    shows it for good. It is never typed into, so Tab and the count skip it.

    In edit mode a click selects it; a double-click, Enter or F2 opens the equation editor
    (``RowHost.open_equation``)."""

    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        *,
        font_file: str | None = None,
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
        self._font_file = font_file
        self._drawn_key: tuple[str, int, str] | None = None
        self._drawn = Drawn()
        self._renderer: QSvgRenderer | None = None
        self._covered = False  # study mode: hidden under its highlight colour
        super().__init__(
            item,
            RowKind.EQUATION,
            host,
            indent=indent,
            text_size=text_size,
            fonts=NoteFonts(code_family()),  # the source, shown when it cannot be drawn
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )
        del fonts  # the note fonts are for text: an equation has its own

    # Drawing

    def set_fonts(self, fonts: NoteFonts) -> None:
        """The note fonts do not apply: the source stays in the code font."""

    def drawn(self) -> Drawn:
        """The equation drawn at the row's size and colour (drawn again only when one of
        them or the source changes)."""
        key = (self.text, self._font.pixelSize(), self._text_colour().name())
        if key != self._drawn_key:
            self._drawn_key = key
            self._drawn = render(key[0], float(key[1]), key[2], self._font_file)
            self._renderer = None
            if self._drawn.ok:
                renderer = QSvgRenderer(QByteArray(self._drawn.svg.encode("utf-8")))
                self._renderer = renderer if renderer.isValid() else None
        return self._drawn

    @property
    def readable(self) -> bool:
        """True if the source draws (else it shows as code with a warning mark)."""
        self.drawn()
        return self._renderer is not None

    @property
    def problem(self) -> str:
        """What is wrong with the source, or ""."""
        drawn = self.drawn()
        if drawn.problem:
            return drawn.problem
        return "" if self._renderer is not None else "This LaTeX cannot be drawn."

    def equation_size(self, width: int) -> QSizeF:
        """The drawn equation's size in a row ``width`` wide: its own size, scaled down to
        fit the text width if it is wider."""
        self.drawn()
        renderer = self._renderer
        if renderer is None:
            return QSizeF()
        natural = renderer.viewBoxF().size()
        if natural.width() <= 0 or natural.height() <= 0:
            return QSizeF()
        room = self._text_width(width) - 2 * EQUATION_PAD
        scale = min(1.0, max(room, 10.0) / natural.width())
        return QSizeF(natural.width() * scale, natural.height() * scale)

    def equation_rect(self) -> QRectF:
        """Where the equation is drawn, centred in the text area (row coordinates); for
        source shown as code, the code box."""
        top, _ = self._padding()
        left = float(self._text_left())
        width = self._text_width(self.width())
        if not self.readable:
            _, height = self._text_layout(width - 2 * CODE_PAD)
            return QRectF(left, top, width, height + 2 * CODE_PAD)
        size = self.equation_size(self.width())
        x = left + (width - size.width()) / 2
        return QRectF(x, top + EQUATION_PAD, size.width(), size.height())

    def _content_height(self, width: int) -> float:
        if not self.readable:
            return self._text_height(self._text_width(width) - 2 * CODE_PAD) + 2 * CODE_PAD
        return self.equation_size(width).height() + 2 * EQUATION_PAD

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        rect = self.equation_rect()
        height = min(rect.height(), 24.0) if rect.height() > 0 else 20.0
        return QRectF(0, rect.center().y() - height / 2 if rect.height() > 0 else top, 0, height)

    def _text_origin(self) -> QPointF:
        top, _ = self._padding()
        return QPointF(self._text_left() + CODE_PAD, top + CODE_PAD)

    def editor_rect(self) -> QRectF:
        return self.equation_rect()

    def span_rect(self, start: int, length: int) -> QRectF:
        """A search match: the whole equation (its parts are not text on screen)."""
        return self.equation_rect() if self.readable else super().span_rect(start, length)

    def index_at(self, point: QPointF) -> int:
        """An equation is selected whole: its start or its end, whichever is nearer."""
        return 0 if point.x() < self.equation_rect().center().x() else len(self.text)

    def caret_rect(self, index: int) -> QRectF:
        rect = self.equation_rect()
        return QRectF(rect.right() + EQUATION_PAD, rect.top(), 0.0, rect.height())

    def on_text(self, point: QPointF) -> bool:
        return self.equation_rect().contains(point)

    def _cover_rect(self) -> QRectF:
        return self.equation_rect().adjusted(-EQUATION_PAD, -EQUATION_PAD / 2, 0, EQUATION_PAD / 2)

    def _eye_rect(self) -> QRectF:
        cover = self._cover_rect()
        size = min(max(cover.height() - 8, 14.0), 22.0)
        return QRectF(cover.right() + 4, cover.center().y() - size / 2, size + 4, size)

    def _highlight_colour(self) -> Format | None:
        marks = self.marks
        return highlight_of(frozenset(m.format for m in marks)) if marks else None

    # Study mode

    @property
    def covered(self) -> bool:
        return self._covered

    def set_covered(self, covered: bool) -> None:
        """Study mode: hide the equation under its highlight colour (or show it)."""
        if covered != self._covered:
            self._covered = covered
            self._update_accessible()
            self.update()

    def peek_at(self, point: QPointF) -> int | None:
        on_eye = self._eye_rect().adjusted(-2, -2, 2, 2).contains(point)
        return 0 if self._covered and on_eye else None

    def blank_at(self, point: QPointF) -> int | None:
        return None  # never typed into

    def show_answer(self, blank: int) -> None:
        self.update()  # drawn uncovered while the eye is held

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        peeking = self._input.peeking is not None
        super().mouseReleaseEvent(event)
        if peeking:
            self.update()

    # Painting

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        colour = self._highlight_colour()
        if self._covered and self._input.peeking is None:
            fill = getattr(tokens, colour.value) if colour is not None else tokens.surface_raised
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            cover = self._cover_rect()
            painter.drawRoundedRect(
                cover.united(self._eye_rect()).adjusted(0, 0, 4, 0), ROW_RADIUS, ROW_RADIUS
            )
            eye = self._eye_rect()
            size = round(eye.height())
            pixmap = icon("eye", tokens.text, size).pixmap(size, size)
            painter.drawPixmap(QPointF(eye.left() + 2, eye.top()), pixmap)
            return
        rect = self.equation_rect()
        back = None
        if self._text_part is not None:  # as a selected row: its colours stay readable on it
            back = tokens.accent_soft
        elif self._highlights:
            current = self._current_highlight is not None
            back = tokens.match_current_bg if current else tokens.match_bg
        elif colour is not None:
            back = getattr(tokens, colour.value)
        renderer = self._renderer if self.readable else None
        if renderer is None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(back or tokens.surface_raised))
            painter.drawRoundedRect(rect, ROW_RADIUS, ROW_RADIUS)
            self._paint_selected_ring(painter, rect)
            self._paint_warning(painter)
            self._paint_text(painter, rect.top() + CODE_PAD)
            return
        if back is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(back))
            pad = EQUATION_PAD
            box = rect.adjusted(-pad, -pad / 2, pad, pad / 2)
            painter.drawRoundedRect(box, ROW_RADIUS, ROW_RADIUS)
            self._paint_selected_ring(painter, box)
        renderer.render(painter, rect)

    def _paint_selected_ring(self, painter: QPainter, box: QRectF) -> None:
        if self._text_part is not None:
            painter.setPen(QPen(QColor(current_tokens().accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, ROW_RADIUS, ROW_RADIUS)

    def _paint_text(self, painter: QPainter, top: float) -> None:
        """The source as code: drawn inside the code box, with no search tint of its own
        (the box takes it)."""
        width = self._text_width(self.width()) - 2 * CODE_PAD
        layout, _ = self._text_layout(width)
        painter.setPen(self._text_colour())
        layout.draw(painter, QPointF(self._text_left() + CODE_PAD, top))

    def _paint_warning(self, painter: QPainter) -> None:
        rect = self.chevron_rect()
        size = round(rect.width())
        pixmap = icon("warning", current_tokens().danger, size).pixmap(size, size)
        painter.drawPixmap(rect.topLeft(), pixmap)

    def _update_accessible(self) -> None:
        super()._update_accessible()
        if getattr(self, "_covered", False):
            self.setAccessibleName("Equation, hidden")
        else:
            self.setAccessibleName(f"Equation: {self.text}" if self.text else "Equation")

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            problem = self.problem
            if problem and self.equation_rect().contains(QPointF(event.pos())):
                QToolTip.showText(event.globalPos(), problem, self)
                return True
        return super().event(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._editing and event.button() == Qt.MouseButton.LeftButton:
            self._host.open_equation(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if (
            self._editing
            and not mods
            and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2)
        ):
            self._host.open_equation(self)
            event.accept()
            return
        super().keyPressEvent(event)
