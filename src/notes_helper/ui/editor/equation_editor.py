"""The equation editor (task 7.24): LaTeX source in, a display equation out.

It opens under a row of the note (``NodeRow.set_panel``): under the equation row it
changes, or under the row a new equation will follow. A monospace source box sits above a
live preview, drawn as the row will draw it, or, for LaTeX the app cannot draw, what is
wrong. The source can be confirmed either way: the row then shows it as code, never empty
and never losing the text.

Keys in the source box: Enter inserts or updates (``accepted``), Shift+Enter adds a line,
Esc cancels (``cancelled``). Ctrl/Cmd+Z undoes typing in the box itself, not the note.
The symbol picker's key (7.22) still reaches the window, and its symbols go in at the
cursor (``insert_symbol``). Everything else the box keeps, so no note shortcut fires
while typing LaTeX.
"""

from __future__ import annotations

import math
from typing import Final

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPaintEvent, QTextOption
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.equation import EMPTY, Drawn, render
from notes_helper.ui.icons import icon
from notes_helper.ui.shortcuts import matches, tip_keys
from notes_helper.ui.text_formats import code_family
from notes_helper.ui.theme import current_tokens

PREVIEW_MS: Final = 150  # the preview follows typing after this pause
PREVIEW_MIN_HEIGHT: Final = 36
PREVIEW_MAX_HEIGHT: Final = 240  # a taller equation is scaled down to fit
SOURCE_MAX_LINES: Final = 8  # the source box grows to this many lines, then scrolls
PAD: Final = 8


def hint_text(*, new: bool) -> str:
    action = "insert" if new else "update"
    return f"Enter to {action} \u00b7 Shift+Enter for a new line \u00b7 Esc to cancel"


class SourceBox(QPlainTextEdit):
    """The LaTeX source: monospace, growing with its lines."""

    confirmed = Signal()
    escaped = Signal()
    grown = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("equationSource")
        self.setAccessibleName("Equation source, in LaTeX")
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        font = QFont(self.font())
        font.setFamilies([code_family()])
        self.setFont(font)
        self.setPlaceholderText("\\frac{a}{b}")
        self.document().documentLayout().documentSizeChanged.connect(lambda _: self._grow())
        self._grow()

    def _grow(self) -> None:
        """Tall enough for every line up to ``SOURCE_MAX_LINES``, from the box's real
        margins (frame, style padding, the document's own margin): a pixel short and Qt
        shows a scroll bar beside a single line. Past the limit, it scrolls."""
        wanted = max(1, round(self.document().size().height()))
        lines = min(wanted, SOURCE_MAX_LINES)
        margins = self.contentsMargins()
        viewport = self.viewportMargins()
        chrome = (
            margins.top()
            + margins.bottom()
            + viewport.top()
            + viewport.bottom()
            + 2 * round(self.document().documentMargin())
        )
        height = math.ceil(self.fontMetrics().lineSpacing() * lines) + chrome + 2
        policy = (
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if wanted > SOURCE_MAX_LINES
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        if self.verticalScrollBarPolicy() != policy:
            self.setVerticalScrollBarPolicy(policy)
        if height != self.height():
            self.setFixedHeight(height)
            self.grown.emit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._grow()  # the style's padding and the font set the height

    def event(self, event: QEvent) -> bool:
        # The box keeps every key but the symbol picker's: no note shortcut (Enter for the
        # next match, Ctrl/Cmd+Z for the note's undo) fires while typing LaTeX.
        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            if matches("symbol", event):
                event.ignore()
                return False
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if mods == Qt.KeyboardModifier.ShiftModifier:
                self.textCursor().insertText("\n")
            elif not mods:
                self.confirmed.emit()
            else:
                super().keyPressEvent(event)
            event.accept()
            return
        if key == Qt.Key.Key_Escape and not mods:
            self.escaped.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class EquationPreview(QWidget):
    """The source drawn as the row will draw it, or what is wrong with it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("equationPreview")
        self._drawn = Drawn(problem=EMPTY)
        self._renderer: QSvgRenderer | None = None
        self._font_px = 16
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(PREVIEW_MIN_HEIGHT)

    @property
    def drawn(self) -> Drawn:
        return self._drawn

    @property
    def problem(self) -> str:
        """What the preview says is wrong ("" when it draws)."""
        return "" if self._renderer is not None else self._drawn.problem or EMPTY

    def show_source(self, source: str, size: int, colour: str, font_file: str | None) -> None:
        self._font_px = size
        self._drawn = render(source, float(size), colour, font_file)
        self._renderer = None
        if self._drawn.ok:
            renderer = QSvgRenderer(QByteArray(self._drawn.svg.encode("utf-8")))
            self._renderer = renderer if renderer.isValid() else None
        self.setAccessibleDescription(self.problem or "Preview of the equation")
        self.setFixedHeight(self._wanted_height())
        self.update()

    def _natural(self) -> QSize:
        renderer = self._renderer
        return renderer.viewBoxF().size().toSize() if renderer is not None else QSize()

    def _wanted_height(self) -> int:
        size = self._natural()
        if size.isEmpty():
            lines = 2 if self.problem else 1
            return max(PREVIEW_MIN_HEIGHT, self.fontMetrics().lineSpacing() * lines + PAD)
        return max(PREVIEW_MIN_HEIGHT, min(size.height(), PREVIEW_MAX_HEIGHT) + PAD)

    def equation_rect(self) -> QRectF:
        """Where the equation is drawn: centred, scaled down to fit."""
        size = self._natural()
        if size.isEmpty():
            return QRectF()
        room_w, room_h = max(self.width() - 2 * PAD, 10), max(self.height() - PAD, 10)
        scale = min(1.0, room_w / size.width(), room_h / size.height())
        w, h = size.width() * scale, size.height() * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer = self._renderer
            if renderer is not None:
                renderer.render(painter, self.equation_rect())
                return
            problem = self.problem
            empty = problem == EMPTY
            colour = tokens.text_muted if empty else tokens.danger
            left = PAD
            if not empty:
                size = 16
                pixmap = icon("warning", tokens.danger, size).pixmap(size, size)
                painter.drawPixmap(QPointF(PAD, (self.height() - size) / 2), pixmap)
                left += size + 6
            painter.setPen(QColor(colour))
            area = QRectF(left, 0, self.width() - left - PAD, self.height())
            flags = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(area, int(flags), problem)
        finally:
            painter.end()


class EquationEditor(QFrame):
    """A source box over a live preview. ``start`` fills it; ``accepted`` gives the
    source on Enter, ``cancelled`` follows Esc. ``node_id`` is the equation changed, or
    None for a new one; ``after_id`` the row a new one (or a typed picture) goes after."""

    accepted = Signal(str)
    cancelled = Signal()
    resized = Signal()  # its height changed: the row holding it lays out again

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("equationEditor")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.node_id: int | None = None  # the equation edited; None: a new one
        self.host_id: int | None = None  # the row it opened under
        self.picture: bool = False  # turning an imported picture into an equation
        self._size = 16
        self._colour = "#ffffff"
        self._font_file: str | None = None
        self.source = SourceBox(self)
        self.preview = EquationPreview(self)
        self.hint = QLabel(self)
        self.hint.setObjectName("equationHint")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(PAD, PAD, PAD, PAD - 2)
        layout.setSpacing(6)
        layout.addWidget(self.source)
        layout.addWidget(self.preview)
        layout.addWidget(self.hint)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_MS)
        self._timer.timeout.connect(self.refresh_preview)
        self.source.textChanged.connect(self._timer.start)
        self.source.confirmed.connect(self._confirm)
        self.source.escaped.connect(self.cancelled.emit)
        self.source.grown.connect(self._changed_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def start(
        self,
        source: str,
        *,
        node_id: int | None,
        host_id: int,
        size: int,
        colour: str,
        font_file: str | None,
        picture: bool = False,
    ) -> None:
        """Open on ``source`` (selected, so typing replaces it), the preview drawn at
        ``size`` px in ``colour``."""
        self.node_id, self.host_id, self.picture = node_id, host_id, picture
        self._size, self._colour, self._font_file = size, colour, font_file
        self.hint.setText(hint_text(new=node_id is None) + f" \u00b7 {tip_keys('symbol')} symbols")
        self.source.blockSignals(True)
        try:
            self.source.setPlainText(source)
        finally:
            self.source.blockSignals(False)
        self.source.document().clearUndoRedoStacks()
        self.source.selectAll()
        self.refresh_preview()

    @property
    def text(self) -> str:
        return self.source.toPlainText()

    def set_look(self, size: int, colour: str) -> None:
        """The row's size or the theme changed: draw the preview again."""
        if (size, colour) != (self._size, self._colour):
            self._size, self._colour = size, colour
            self.refresh_preview()

    def refresh_preview(self) -> None:
        self._timer.stop()
        before = self.preview.height()
        self.preview.show_source(self.text, self._size, self._colour, self._font_file)
        if self.preview.height() != before:
            self._changed_height()

    def insert_symbol(self, char: str) -> bool:
        """The symbol picker (task 7.22): ``char`` at the cursor, in place of a selection."""
        self.source.textCursor().insertText(char)
        return True

    def focus_source(self) -> None:
        self.source.setFocus(Qt.FocusReason.OtherFocusReason)

    def _confirm(self) -> None:
        self.refresh_preview()
        self.accepted.emit(self.text)

    def _changed_height(self) -> None:
        self.adjustSize()
        self.resized.emit()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        """Its whole height: the layout's for ``width`` when the layout depends on the
        width, else its size hint (Qt's ``totalHeightForWidth`` is then a meaningless 1,
        and the row would make room for one pixel of editor)."""
        layout = self.layout()
        if layout is None or not layout.hasHeightForWidth():
            return self.sizeHint().height()
        return max(layout.totalHeightForWidth(width), layout.totalMinimumSize().height())
