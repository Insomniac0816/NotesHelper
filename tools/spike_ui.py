"""UI spike (task 0.4): one editor card block in Qt Widgets. Throwaway, not production code.

Recreates part of ``docs/design/General Notes — Edit mode.png``: a chapter title, a heading
and rounded dark cards with a coloured title and several lines. Every line is editable in
place and has a drag handle that reorders lines inside its card. Alt+Up / Alt+Down is the
keyboard equivalent of dragging.

Usage::

    uv run python tools/spike_ui.py                       # interactive window
    uv run python tools/spike_ui.py --screenshot out.png  # render once, save, quit
"""

from __future__ import annotations

import argparse
import math
import sys
from string import Template
from typing import override

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.theme import DARK, ThemeTokens, build_qss

MIME = "application/x-notes-helper-spike-line"

CARDS: list[tuple[str, list[str]]] = [
    (
        "Location",
        [
            "Refers to whether memory is internal and external to the computer",
            "Internal memory is often equated with main memory",
            "Processor requires its own local memory, in the form of registers",
            "Cache is another form of internal memory",
            "External memory consists of peripheral storage devices that are accessible to "
            "the processor via I/O controllers",
        ],
    ),
    (
        "Capacity",
        [
            "Internal memory capacity is typically expressed in terms of bytes "
            "(1 byte = 8 bits) or words",
            "Common word lengths are 8, 16, and 32 bits",
            "External memory capacity is typically expressed in terms of bytes",
        ],
    ),
    (
        "Unit of transfer",
        [
            "For internal memory, the unit of transfer is equal to the number of electrical "
            "lines into and out of the memory module, governed by data bus width",
            "For main memory (RAM), this is the number of bits read out of or written into "
            "memory at a time",
            "For external memory, data are often transferred in much larger units than a "
            "word, and these are referred to as blocks",
        ],
    ),
]

# Spike-only rules layered on top of the app QSS. Colours still come from theme tokens.
_SPIKE_QSS = Template(
    """
QScrollArea, QWidget#page { background-color: $window_bg; }
QFrame#panel { background-color: $surface; border-radius: 20px; }
QFrame#card { background-color: $surface_sunken; border-radius: 14px; }
QFrame#dropIndicator { background-color: $accent; border-radius: 1px; }
QTextEdit {
    background-color: transparent;
    color: $text;
    border: 1px dashed $border;
    border-radius: 6px;
    padding: 2px 8px;
    selection-background-color: $accent_soft;
}
QTextEdit:focus { border: 1px solid $accent; }
QTextEdit:disabled { color: $border; }
QTextEdit[role="cardTitle"] { color: $accent; font-weight: 600; }
QTextEdit[role="heading"] { font-weight: 600; }
QTextEdit[role="chapter"] { font-weight: 600; }
"""
)


class DragHandle(QWidget):
    """Six painted dots. Pressing and moving starts a drag of the owning row."""

    def __init__(self, row: LineRow, colour: str, draggable: bool = True) -> None:
        super().__init__(row)
        self._row = row
        self._colour = QColor(colour)
        self._draggable = draggable
        self._press: QPoint | None = None
        self.setFixedWidth(22)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        if draggable:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.setToolTip("Drag to reorder (or Alt+Up / Alt+Down)")

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._colour)
        cx, cy = self.width() / 2, self.height() / 2
        for dx in (-2.5, 2.5):
            for dy in (-5.0, 0.0, 5.0):
                painter.drawEllipse(QPointF(cx + dx, cy + dy), 1.4, 1.4)
        painter.end()

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._draggable and event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is None:
            return
        distance = (event.position().toPoint() - self._press).manhattanLength()
        if distance < QApplication.startDragDistance():
            return
        self._press = None
        self._row.start_drag()

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press = None


class LineEdit(QTextEdit):
    """One editable line: wraps, grows to fit its text, never scrolls, Enter adds no newline."""

    def __init__(self, text: str, role: str, point_size: float, row: LineRow) -> None:
        super().__init__(row)
        self._row = row
        self.setProperty("role", role)
        self.setAcceptRichText(False)
        self.setPlainText(text)
        self.setAcceptDrops(False)  # drops go to the card, not into the text
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        font = self.font()
        font.setPointSizeF(point_size)
        self.setFont(font)
        self.document().setDocumentMargin(2)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self._fit()

    def _fit(self, *_: object) -> None:
        margins = self.contentsMargins()
        if self.property("role") == "chapter":  # the mockup's title box hugs its text
            # QFontMetrics under-measures what QTextDocument lays out; ask an unwrapped copy.
            probe = self.document().clone(self)
            probe.setTextWidth(-1)
            text_width = math.ceil(probe.idealWidth())
            probe.deleteLater()
            # +20: the document wraps ~16 px inside the viewport (see docs/spike-ui.md).
            self.setFixedWidth(text_width + margins.left() + margins.right() + 20)
        doc_height = self.document().size().height()
        self.setFixedHeight(int(doc_height) + margins.top() + margins.bottom() + 2)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:  # QSS font-weight lands after __init__
            self._fit()

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        alt = event.modifiers() & Qt.KeyboardModifier.AltModifier
        if alt and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._row.move_by(-1 if key == Qt.Key.Key_Up else 1)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return  # a line node holds one paragraph; Enter belongs to search / new line later
        super().keyPressEvent(event)


class LineRow(QWidget):
    """Handle + editor. Lives either loose in the panel or inside a Card."""

    def __init__(
        self,
        text: str,
        tokens: ThemeTokens,
        role: str = "line",
        point_size: float = 12.5,
        draggable: bool = True,
    ) -> None:
        super().__init__()
        self.card: Card | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.handle = DragHandle(self, tokens.text_muted, draggable)
        self.editor = LineEdit(text, role, point_size, self)
        layout.addWidget(self.handle)
        layout.addWidget(self.editor)
        if role == "chapter":
            layout.addStretch(1)

    def start_drag(self) -> None:
        if self.card is None:
            return
        mime = QMimeData()
        mime.setData(MIME, str(id(self)).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        pixmap = self.grab()
        drag.setPixmap(pixmap)
        logical_height = int(pixmap.height() / pixmap.devicePixelRatio())
        drag.setHotSpot(QPoint(10, logical_height // 2))
        self.setEnabled(False)  # dims the source row while dragging
        drag.exec(Qt.DropAction.MoveAction)
        self.setEnabled(True)
        self.card.hide_indicator()

    def move_by(self, delta: int) -> None:
        if self.card is not None:
            self.card.move_line(self, self.card.line_index(self) + delta)
            self.editor.setFocus()


class Card(QFrame):
    """Rounded dark block: a title row, then lines that can be reordered among themselves."""

    def __init__(self, title: str, lines: list[str], tokens: ThemeTokens) -> None:
        super().__init__()
        self.setObjectName("card")
        self.setAcceptDrops(True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 10, 6)
        self._layout.setSpacing(4)
        self._title = LineRow(title, tokens, role="cardTitle", draggable=False)
        self._layout.addWidget(self._title)
        self.lines: list[LineRow] = []
        for text in lines:
            row = LineRow(text, tokens)
            row.card = self
            self.lines.append(row)
            self._layout.addWidget(row)
        self._indicator = QFrame(self)
        self._indicator.setObjectName("dropIndicator")
        self._indicator.hide()

    # --- reorder --------------------------------------------------------------------------
    def line_index(self, row: LineRow) -> int:
        return self.lines.index(row)

    def texts(self) -> list[str]:
        return [row.editor.toPlainText() for row in self.lines]

    def move_line(self, row: LineRow, target: int) -> None:
        """Move ``row`` so it ends at index ``target`` (clamped) among the card's lines."""
        target = max(0, min(target, len(self.lines) - 1))
        current = self.lines.index(row)
        if target == current:
            return
        self.lines.pop(current)
        self.lines.insert(target, row)
        self._layout.removeWidget(row)
        self._layout.insertWidget(target + 1, row)  # +1: the title row stays first

    def drop_at(self, row: LineRow, y: int) -> None:
        """Finish a drag of ``row`` released at card-local ``y``."""
        gap = self.gap_at(y)
        current = self.lines.index(row)
        self.move_line(row, gap - 1 if gap > current else gap)

    def gap_at(self, y: int) -> int:
        """Gap index 0..len(lines) under ``y``: before line i, or after the last."""
        for i, row in enumerate(self.lines):
            if y < row.geometry().center().y():
                return i
        return len(self.lines)

    # --- drag and drop events -------------------------------------------------------------
    def _source(self, event: QDragEnterEvent | QDragMoveEvent | QDropEvent) -> LineRow | None:
        if not event.mimeData().hasFormat(MIME):
            return None
        wanted = bytes(event.mimeData().data(MIME).data()).decode()
        return next((r for r in self.lines if str(id(r)) == wanted), None)

    def _show_indicator(self, gap: int) -> None:
        spacing = self._layout.spacing()
        if gap < len(self.lines):
            y = self.lines[gap].geometry().top() - spacing // 2 - 1
        else:
            y = self.lines[-1].geometry().bottom() + spacing // 2
        left = self.lines[0].editor.mapTo(self, QPoint(0, 0)).x()
        self._indicator.setGeometry(left, y, self.width() - left - 10, 2)
        self._indicator.show()
        self._indicator.raise_()

    def hide_indicator(self) -> None:
        self._indicator.hide()

    @override
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._source(event) is not None:
            event.acceptProposedAction()

    @override
    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._source(event) is None:
            event.ignore()
            return
        self._show_indicator(self.gap_at(event.position().toPoint().y()))
        event.acceptProposedAction()

    @override
    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.hide_indicator()

    @override
    def dropEvent(self, event: QDropEvent) -> None:
        source = self._source(event)
        self.hide_indicator()
        if source is None:
            return
        self.drop_at(source, event.position().toPoint().y())
        event.acceptProposedAction()


class SpikeWindow(QScrollArea):
    def __init__(self, tokens: ThemeTokens = DARK) -> None:
        super().__init__()
        self.setWindowTitle("UI spike: card block")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 24, 24, 24)

        panel = QFrame()
        panel.setObjectName("panel")
        col = QVBoxLayout(panel)
        col.setContentsMargins(24, 24, 40, 24)
        col.setSpacing(8)
        col.addWidget(LineRow("Chapter4 Memory System", tokens, "chapter", 24))
        col.addWidget(LineRow("CSNB123:", tokens, "heading", 10.5))
        col.addWidget(LineRow("1. Key Characteristics of Computer Memory", tokens, "heading", 15))
        self.cards: list[Card] = []
        for title, lines in CARDS:
            card = Card(title, lines, tokens)
            wrap = QHBoxLayout()
            wrap.setContentsMargins(28, 0, 0, 0)  # cards sit indented under the heading
            wrap.addWidget(card)
            col.addLayout(wrap)
            self.cards.append(card)
        col.addStretch(1)
        outer.addWidget(panel)
        self.setWidget(page)

    @override
    def sizeHint(self) -> QSize:
        return QSize(1160, 860)


def apply_spike_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    app.setStyle("Fusion")
    font = QFont(app.font())
    font.setPointSizeF(12.5)
    app.setFont(font)
    app.setStyleSheet(build_qss(tokens) + _SPIKE_QSS.substitute(tokens.colours()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", help="save a PNG of the window and quit")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    apply_spike_theme(app)
    window = SpikeWindow()
    window.resize(window.sizeHint())
    window.show()
    if args.screenshot:

        def save() -> None:
            window.grab().save(args.screenshot)
            app.quit()

        QTimer.singleShot(300, save)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
