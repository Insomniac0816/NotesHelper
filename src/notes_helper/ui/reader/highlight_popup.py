"""What shows over the note while text is selected in it, as in
``docs/design/Reader — Highlight while reading.svg`` (task 9.28).

- ``HighlightIcon``: small, just above the end of the selection, once a drag is let go.
- ``HighlightBar``: opened by the icon: the five colours, No highlight, Keep highlighting, Copy.
- ``HighlightPill``: at the bottom of the note while Keep highlighting is on, with Stop.

``ReadingMarker`` shows and hides them and says what was chosen; the reader stores it. A press
anywhere else takes the selection away, and the icon with it (not a press on the note's scroll
bar, nor a right click). From the keyboard, Tab goes from the note to the icon; Enter opens the
bar, the arrow keys or Tab go along it, and Escape goes back to the note.

They are children of the note view, painted in the theme's colours, and take no room in it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from notes_helper.core import design_scale
from notes_helper.core.marks import Format
from notes_helper.core.toolbar import HIGHLIGHT_COLOURS
from notes_helper.ui.icons import icon
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

NO_HIGHLIGHT_TEXT: Final = "No highlight"
COPY_TEXT: Final = "Copy"
KEEP_TEXT: Final = "Keep highlighting"
ICON_TEXT: Final = "Highlight or copy the selected text"
STOP_TEXT: Final = "Stop highlighting"
ONLY_COPY_TEXT: Final = "Text in a table can be copied, not highlighted"

SHADOW: Final = 4  # room around each for its shadow
ICON_SIZE: Final = 30
ICON_GAP: Final = 4  # from the text to the icon above it
BAR_GAP: Final = 5  # from the icon to the bar
BAR_HEIGHT: Final = 42
BUTTON: Final = 30
BAR_LEFTS: Final = (8, 38, 68, 98, 128, 158, 202, 234)  # each button's, in the bar
BAR_WIDTH: Final = 273
DIVIDER_X: Final = 194
PILL_HEIGHT: Final = 44
STOP_HEIGHT: Final = 30
PILL_BOTTOM: Final = 18  # from the bottom of the note
PEN_SIZE: Final = 24
PEN_TIP: Final = QPoint(5, 19)  # in the pen's icon

_COLOUR_NAMES: Final = dict(HIGHLIGHT_COLOURS)


def _paint_panel(painter: QPainter, body: QRectF, radius: float, fill: str, edge: str) -> None:
    """A rounded panel with a soft shadow under it."""
    painter.setPen(Qt.PenStyle.NoPen)
    for grow, alpha in ((4, 15), (2, 23), (0, 31)):
        painter.setBrush(QColor(0, 0, 0, alpha))
        shade = body.adjusted(-grow, 1 - grow, grow, grow)
        painter.drawRoundedRect(shade, radius + grow, radius + grow)
    painter.setPen(QPen(QColor(edge), 1.0))
    painter.setBrush(QColor(fill))
    painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


def _draw_icon(painter: QPainter, name: str, colour: str, centre: QPointF, size: int) -> None:
    pixmap = icon(name, colour, size).pixmap(size, size)
    painter.drawPixmap(QPointF(centre.x() - size / 2, centre.y() - size / 2), pixmap)


class _Button(QAbstractButton):
    """Painted here; the keyboard's Enter presses it, as Space does."""

    def __init__(self, label: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # a click leaves the keyboard on the note
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.set_label(label)

    def set_label(self, label: str) -> None:
        self.setToolTip(label)
        self.setAccessibleName(label)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    @property
    def marked(self) -> bool:
        """The pointer or the keyboard is on it."""
        return self.isEnabled() and (self.underMouse() or self.hasFocus())


class HighlightIcon(_Button):
    """``by_key``: opened from the keyboard, so the keyboard goes on into the bar."""

    opened = Signal(bool)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(ICON_TEXT, parent)
        self.setObjectName("highlightIcon")
        self.setFixedSize(ICON_SIZE + 2 * SHADOW, ICON_SIZE + 2 * SHADOW)
        self.is_open = False
        self.clicked.connect(lambda: self.opened.emit(self.hasFocus()))
        self.hide()

    def set_open(self, on: bool) -> None:
        self.is_open = on
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        fill = tokens.accent_soft if self.is_open else tokens.surface_raised
        edge = tokens.accent if self.is_open or self.marked else tokens.border
        _paint_panel(painter, body, ICON_SIZE / 2 - 0.5, fill, edge)
        _draw_icon(painter, "highlight", tokens.text, body.center(), 18)
        painter.end()


class _BarButton(_Button):
    """A colour (``colour``), No highlight (neither) or a tool (``icon_name``)."""

    def __init__(
        self, label: str, bar: HighlightBar, *, colour: Format | None = None, icon_name: str = ""
    ) -> None:
        super().__init__(label, bar)
        self._bar, self._colour, self._icon = bar, colour, icon_name
        self.setFixedSize(BUTTON, BUTTON)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Left: -1}.get(Qt.Key(event.key()))
        if step is not None:
            self._bar.step(step)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusNextPrevChild(self, next: bool) -> bool:
        self._bar.step(1 if next else -1)
        return True

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.35)
        area = QRectF(self.rect())
        if self.marked:
            painter.setPen(QPen(QColor(tokens.text), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            corner = design_scale.SMALL
            painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), corner, corner)
        if self._icon:
            _draw_icon(painter, self._icon, tokens.text, area.center(), 20)
        elif self._colour is not None:
            painter.setPen(QPen(QColor(tokens.border), 1.0))
            painter.setBrush(QColor(getattr(tokens, self._colour.value)))
            corner = design_scale.TINY
            painter.drawRoundedRect(area.adjusted(5.5, 5.5, -5.5, -5.5), corner, corner)
        else:  # a hollow square with a slash: none, and not one more colour
            box = area.adjusted(6, 6, -6, -6)
            painter.setPen(QPen(QColor(tokens.text_muted), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, design_scale.TINY, design_scale.TINY)
            painter.setPen(QPen(QColor(tokens.danger), 1.8))
            painter.drawLine(box.bottomLeft() + QPointF(2, -2), box.topRight() + QPointF(-2, 2))
        painter.end()


class HighlightBar(QWidget):
    colour_chosen = Signal(object)  # Format, or None for No highlight
    keep_chosen = Signal()
    copy_chosen = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("highlightBar")
        self.setAccessibleName("Highlight")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFixedSize(BAR_WIDTH + 2 * SHADOW, BAR_HEIGHT + 2 * SHADOW)
        self.swatches: dict[Format | None, _BarButton] = {}
        for colour, name in HIGHLIGHT_COLOURS:
            self.swatches[colour] = _BarButton(name, self, colour=colour)
        self.swatches[None] = _BarButton(NO_HIGHLIGHT_TEXT, self)
        for each, swatch in self.swatches.items():
            swatch.clicked.connect(lambda _=False, c=each: self.colour_chosen.emit(c))
        self.keep_button = _BarButton(KEEP_TEXT, self, icon_name="highlight")
        self.keep_button.clicked.connect(self.keep_chosen)
        self.copy_button = _BarButton(COPY_TEXT, self, icon_name="duplicate")
        self.copy_button.clicked.connect(self.copy_chosen)
        self.buttons = [*self.swatches.values(), self.keep_button, self.copy_button]
        for left, button in zip(BAR_LEFTS, self.buttons, strict=True):
            button.move(SHADOW + left, SHADOW + (BAR_HEIGHT - BUTTON) // 2)
        self.hide()

    def set_up(self, colour: Format, *, can_highlight: bool) -> None:
        """``colour``: the one Keep highlighting goes on in. Without ``can_highlight`` (only
        table text is selected) there is only Copy, and the others say why."""
        for each, swatch in self.swatches.items():
            name = NO_HIGHLIGHT_TEXT if each is None else _COLOUR_NAMES[each]
            swatch.set_label(name if can_highlight else ONLY_COPY_TEXT)
            swatch.setEnabled(can_highlight)
        keep = f"{KEEP_TEXT} in {_COLOUR_NAMES[colour].lower()}: each drag highlights"
        self.keep_button.set_label(keep if can_highlight else ONLY_COPY_TEXT)
        self.keep_button.setEnabled(can_highlight)
        self.copy_button.set_label(f"{COPY_TEXT} ({tip_keys('copy_rows')})")

    def focus_first(self) -> None:
        first = next(b for b in self.buttons if b.isEnabled())
        first.setFocus(Qt.FocusReason.TabFocusReason)

    def step(self, by: int) -> None:
        """The keyboard to the next button, from the last to the first."""
        usable = [b for b in self.buttons if b.isEnabled()]
        at = next((i for i, b in enumerate(usable) if b.hasFocus()), -1)
        usable[(at + by) % len(usable)].setFocus(Qt.FocusReason.TabFocusReason)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()  # between the buttons: not a press on the note under it

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        _paint_panel(painter, body, design_scale.MEDIUM, tokens.surface, tokens.border)
        line = QRectF(body.left() + DIVIDER_X, body.top() + 11, 1, 20)
        painter.fillRect(line, QColor(tokens.border))
        painter.end()


class HighlightPill(QWidget):
    """ "Highlighting is on", with the colour, a Stop button and its key. In a narrow note the
    key is left out."""

    WORDS: Final = "Highlighting is on"
    HINT: Final = "or press Esc"

    def __init__(self, over: QWidget) -> None:
        super().__init__(over)
        self.setObjectName("highlightPill")
        self.setAccessibleName(f"{self.WORDS}. {STOP_TEXT} {self.HINT}.")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._over = over
        self._colour = Format.HIGHLIGHT_YELLOW
        font = QFont(self.font())
        font.setPixelSize(design_scale.BODY)
        self.setFont(font)
        self.stop_button = _StopButton(self)
        metrics = QFontMetrics(font)
        stop_x = 40 + metrics.horizontalAdvance(self.WORDS) + 14
        self.stop_button.move(SHADOW + stop_x, SHADOW + (PILL_HEIGHT - STOP_HEIGHT) // 2)
        self._hint_x = stop_x + self.stop_button.width() + 10
        self._short = self._hint_x - 10 + 8 + 2 * SHADOW
        self._full = self._hint_x + metrics.horizontalAdvance(self.HINT) + 18 + 2 * SHADOW
        self.setFixedSize(self._full, PILL_HEIGHT + 2 * SHADOW)
        over.installEventFilter(self)
        self.hide()

    def show_colour(self, colour: Format) -> None:
        self._colour = colour
        self._place()
        self.show()
        self.raise_()
        self.update()

    def _place(self) -> None:
        area = self._over.rect()
        self.setFixedWidth(self._full if self._full <= area.width() else self._short)
        self.move(
            area.center().x() - self.width() // 2,
            area.bottom() - self.height() + SHADOW - PILL_BOTTOM,
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._over and event.type() is QEvent.Type.Resize:
            self._place()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        _paint_panel(painter, body, PILL_HEIGHT / 2 - 0.5, tokens.surface_raised, tokens.accent)
        painter.setPen(QPen(QColor(tokens.text_muted), 1.0))
        painter.setBrush(QColor(getattr(tokens, self._colour.value)))
        mark = QRectF(body.left() + 16, body.center().y() - 8, 16, 16)
        painter.drawRoundedRect(mark, design_scale.TINY, design_scale.TINY)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor(tokens.text))
        painter.drawText(body.adjusted(40, 0, 0, 0), middle, self.WORDS)
        if self.width() < self._full:
            painter.end()
            return
        painter.setPen(QColor(tokens.text_muted))
        painter.drawText(body.adjusted(self._hint_x, 0, 0, 0), middle, self.HINT)
        painter.end()


class _StopButton(_Button):
    """Filled, with its word: the way out of Keep highlighting must not be looked for."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(STOP_TEXT, parent)
        self.setText("Stop")
        font = QFont(self.font())
        font.setPixelSize(design_scale.BODY)
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.setFixedSize(QFontMetrics(font).horizontalAdvance(self.text()) + 32, STOP_HEIGHT)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent))
        painter.drawRoundedRect(area, STOP_HEIGHT / 2, STOP_HEIGHT / 2)
        if self.marked:
            painter.setPen(QPen(QColor(tokens.on_accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            radius = STOP_HEIGHT / 2 - 2.5
            painter.drawRoundedRect(area.adjusted(2.5, 2.5, -2.5, -2.5), radius, radius)
        painter.setPen(QColor(tokens.on_accent))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.text())
        painter.end()


class ReadingMarker(QObject):
    """The icon, the bar and the pill of one note view. ``colour`` gives the last colour used,
    ``can_highlight`` whether the selection has anything to highlight."""

    chosen = Signal(object)  # highlight the selection in this Format, or None: no highlight
    copy_asked = Signal()

    def __init__(
        self,
        view: NoteView,
        colour: Callable[[], Format],
        can_highlight: Callable[[], bool],
    ) -> None:
        super().__init__(view)
        self._view, self._select = view, view.text_select
        self._colour, self._can_highlight = colour, can_highlight
        self._watching = False  # for a press elsewhere, while the icon shows
        self._under = False  # the icon is under the text: no room above
        self.keeping = False  # Keep highlighting is on
        self.icon = HighlightIcon(view.viewport())
        self.bar = HighlightBar(view.viewport())
        self.pill = HighlightPill(view)
        self.icon.opened.connect(self._toggle_bar)
        self.bar.colour_chosen.connect(self.chosen)
        self.bar.keep_chosen.connect(self._start_keeping)
        self.bar.copy_chosen.connect(self._copy)
        self.pill.stop_button.clicked.connect(self.stop_keeping)
        self._select.selected.connect(self._on_selected)
        self._select.cleared.connect(self.hide)
        self._select.moved.connect(self._place)
        view.tab_to_selection = self.take_focus
        view.stop_marking = self.stop_keeping
        theme_signal().changed.connect(self._restyle)

    # The icon and the bar

    @Slot()
    def _on_selected(self) -> None:
        if self.keeping:
            self.chosen.emit(self._colour())
            return
        self.icon.show()
        self._place()
        self._watch(True)

    @Slot()
    def _place(self) -> None:
        """Above the end of the selection; out of sight while that is out of view."""
        if not self._select.active or self.keeping:
            return
        end = self._select.end_rect()
        self.icon.setVisible(end is not None)
        if end is None:
            self._close_bar()
            return
        self.icon.move(self._icon_place(end))
        self.icon.raise_()
        if not self.bar.isHidden():
            self._place_bar()

    def _icon_place(self, end: QRect) -> QPoint:
        """Just above the end of the text, which then stays readable, and so do the words after
        it. Under it where the icon and the bar have no room above."""
        port = self._view.viewport().rect()
        size = self.icon.size()
        x = end.left() - size.width() // 2
        y = end.top() - ICON_GAP - ICON_SIZE - SHADOW
        self._under = y + SHADOW < BAR_GAP + BAR_HEIGHT
        if self._under:
            y = end.bottom() + 1 + ICON_GAP - SHADOW
        return QPoint(
            min(max(x, 0), max(port.width() - size.width(), 0)),
            min(max(y, 0), max(port.height() - size.height(), 0)),
        )

    def _place_bar(self) -> None:
        """On the side of the icon away from the text."""
        port, at, size = self._view.viewport().rect(), self.icon.geometry(), self.bar.size()
        x = min(max(at.right() + 1 - size.width(), 0), max(port.width() - size.width(), 0))
        above = at.top() + 2 * SHADOW - BAR_GAP - size.height()
        under = at.bottom() + 1 - 2 * SHADOW + BAR_GAP
        y = under if self._under else above
        self.bar.move(x, max(y, 0))
        self.bar.raise_()

    @Slot(bool)
    def _toggle_bar(self, by_key: bool) -> None:
        if not self.bar.isHidden():
            self._close_bar()
            return
        self.bar.set_up(self._colour(), can_highlight=self._can_highlight())
        self.icon.set_open(True)
        self._place_bar()
        self.bar.show()
        if by_key:
            self.bar.focus_first()

    def _close_bar(self) -> None:
        self._give_focus_back()
        self.icon.set_open(False)
        self.bar.hide()

    @Slot()
    def hide(self) -> None:
        """The selection went: so does everything about it."""
        self._watch(False)
        self._close_bar()
        self.icon.hide()

    @Slot()
    def _copy(self) -> None:
        self._close_bar()  # the selection stays, to be highlighted too
        self.copy_asked.emit()

    # The keyboard

    def take_focus(self) -> bool:
        """Tab from the note: to the bar if it is open, else to the icon."""
        if self._has_focus() or self.icon.isHidden():
            return False
        if self.bar.isHidden():
            self.icon.setFocus(Qt.FocusReason.TabFocusReason)
        else:
            self.bar.focus_first()
        return True

    def _has_focus(self) -> bool:
        focused = QApplication.focusWidget()
        return focused is not None and (focused is self.icon or self.bar.isAncestorOf(focused))

    def _give_focus_back(self) -> None:
        """Before the one with the keyboard hides: Qt would send it to the next widget."""
        if self._has_focus():
            self._view.focus_last_row()

    # Keep highlighting

    @Slot()
    def _start_keeping(self) -> None:
        """What is selected is highlighted now, and every drag after it as it is let go."""
        self.keeping = True
        self._select.pen = self._pen()
        self.pill.show_colour(self._colour())
        self.chosen.emit(self._colour())
        self._select.under_pointer_again()

    @Slot()
    def stop_keeping(self) -> bool:
        """False if it was not on."""
        if not self.keeping:
            return False
        self.keeping = False
        self._select.pen = None
        self.pill.hide()
        self._select.under_pointer_again()
        return True

    def _pen(self) -> QCursor:
        look = icon("highlight", current_tokens().text, PEN_SIZE)
        pixmap = look.pixmap(QSize(PEN_SIZE, PEN_SIZE), self._view.devicePixelRatioF())
        return QCursor(pixmap, PEN_TIP.x(), PEN_TIP.y())

    @Slot()
    def _restyle(self) -> None:
        for widget in (self.icon, self.bar, self.pill):
            widget.update()
        if self.keeping:
            self._select.pen = self._pen()

    # A press elsewhere takes the selection away

    def _watch(self, on: bool) -> None:
        app = QApplication.instance()
        if on == self._watching or app is None:
            return
        self._watching = on
        if on:
            app.installEventFilter(self)
        else:
            app.removeEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
            and isinstance(watched, QWidget)
            and not self._keeps_selection(watched)
        ):
            self._select.clear()
        return False

    def _keeps_selection(self, pressed: QWidget) -> bool:
        own = (self.icon, self.bar, self._view.verticalScrollBar())
        return any(pressed is w or w.isAncestorOf(pressed) for w in own)
