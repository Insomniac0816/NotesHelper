"""The graph of the Card box (task 9.12, ``docs/design/Workshop — Card box.svg``): how many
cards come back on each of the next days, or weeks, coloured by notebook.

A bar is picked with a click, or with Left and Right and Enter; ``picked`` has its number, or
-1 when it is let go (again a click or Enter on it, or Escape). The bar under the mouse, or
the one the arrow keys go to, is read out in a small box (``Readout``), as the colours alone
are not enough to tell notebooks apart. It goes when the mouse leaves or the keys pick a bar,
so it never stays over the filters below. The first seven notebooks have a colour each, the
others share grey (``Series``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from notes_helper.core import design_scale
from notes_helper.core.card_box import Bar, bar_name
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

NOTHING_COMES: Final = "Nothing comes back in the next {time}"
LEGEND: Final = 22  # px, the line with the notebooks' names
TOP: Final = 22  # over the highest bar, for its number
BOTTOM: Final = 26  # under the bars, for the dates
LEFT: Final = 40  # for the numbers of the scale
BAR: Final = 22  # px wide at most
GAP: Final = 2  # between two notebooks in a bar
FADED: Final = 0.4  # the other bars, with one picked
STEPS: Final = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000)


@dataclass(frozen=True)
class Series:
    """A notebook, or the ones past the last colour together."""

    name: str
    books: tuple[int, ...]
    colour: int | None  # its place among the chart colours; None: grey

    def qcolour(self) -> QColor:
        tokens = current_tokens()
        return QColor(
            tokens.text_muted if self.colour is None else tokens.chart_colours[self.colour]
        )


def _font(widget: QWidget, size: int, *, bold: bool = False) -> QFont:
    font = QFont(widget.font())
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def swatch(painter: QPainter, x: float, middle: float, colour: QColor) -> None:
    """The square that stands for a notebook."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    corner = design_scale.TINY
    painter.drawRoundedRect(QRectF(x, middle - 5.5, 11, 11), corner, corner)


class Readout(QWidget):
    """What a bar holds, beside it. It lies over the page and lets the mouse through."""

    WIDTH: Final = 232

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("boxReadout")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.title = ""
        self.lines: list[tuple[str, int, QColor]] = []
        self.hide()

    def show_bar(self, title: str, lines: list[tuple[str, int, QColor]]) -> None:
        self.title, self.lines = title, lines
        self.resize(self.WIDTH, 40 + 22 * len(lines))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(tokens.surface_raised))
        corner = design_scale.MEDIUM
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.setPen(QColor(tokens.text))
        painter.setFont(_font(self, design_scale.BODY, bold=True))
        painter.drawText(QRectF(14, 8, self.width() - 28, 24), middle, self.title)
        for n, (name, number, colour) in enumerate(self.lines):
            top = 33 + 22 * n
            swatch(painter, 14, top + 11, colour)
            painter.setPen(QColor(tokens.text))
            painter.setFont(_font(self, design_scale.HINT))
            room = self.width() - 88
            short = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, room)
            painter.drawText(QRectF(32, top, room, 22), middle, short)
            painter.setFont(_font(self, design_scale.HINT, bold=True))
            right = Qt.AlignmentFlag.AlignRight | middle
            painter.drawText(QRectF(self.width() - 64, top, 50, 22), right, f"{number:,}")
        painter.end()


class DaysGraph(QWidget):
    picked = Signal(int)

    def __init__(self, readout_on: QWidget) -> None:
        """``readout_on``: the page the readout lies on, as it may be higher than the graph."""
        super().__init__()
        self.setObjectName("daysGraph")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Cards that come back in the coming days")
        self.bars: list[Bar] = []
        self.series: list[Series] = []
        self.today = date.min
        self.chosen: int | None = None  # the bar picked
        self.at: int | None = None  # where the arrow keys are
        self.hovered: int | None = None
        self._by_keys = False  # the keys are going from bar to bar: the one they are on is read out
        self.page = readout_on
        self.readout = Readout(readout_on)
        theme_signal().changed.connect(self.update)

    def sizeHint(self) -> QSize:
        return QSize(600, 150)

    def show_bars(
        self, bars: list[Bar], series: list[Series], today: date, chosen: int | None = None
    ) -> None:
        self.bars, self.series, self.today, self.chosen = bars, series, today, chosen
        if self.at is not None and self.at >= len(bars):
            self.at = None
        self.hovered = None
        self._read_out()
        self.update()

    # Where things are

    def _plot(self) -> QRectF:
        top = TOP + (LEGEND if len(self.series) > 1 else 0)
        return QRectF(LEFT, top, self.width() - LEFT, max(self.height() - top - BOTTOM, 1))

    def slot(self, n: int) -> QRectF:
        """The strip of bar ``n``, from its number down to its date."""
        plot = self._plot()
        wide = plot.width() / max(len(self.bars), 1)
        return QRectF(
            plot.left() + wide * n, plot.top() - TOP + 2, wide, self.height() - 2
        ).intersected(QRectF(self.rect()))

    def bar_at(self, x: float) -> int | None:
        plot = self._plot()
        if not self.bars or not self._any() or x < plot.left():
            return None
        n = int((x - plot.left()) / (plot.width() / len(self.bars)))
        return n if n < len(self.bars) else None

    def _any(self) -> bool:
        return any(bar.total for bar in self.bars)

    # The mouse and the keys

    def pick(self, n: int | None) -> None:
        """Pick bar ``n``, or let it go if it is picked already. A day with no card cannot
        be picked."""
        if n is not None and (n == self.chosen or not self.bars[n].total):
            if n != self.chosen:
                return
            n = None
        if n == self.chosen:
            return
        self.chosen = n
        self.update()
        self.picked.emit(-1 if n is None else n)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            n = self.bar_at(event.position().x())
            self._by_keys = False
            if n is not None:
                self.at = n
                self.pick(n)
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._hover(self.bar_at(event.position().x()))

    def leaveEvent(self, event: QEvent) -> None:
        self._hover(None)
        super().leaveEvent(event)

    def _hover(self, n: int | None) -> None:
        if n != self.hovered:
            self.hovered, self._by_keys = n, False
            hand = n is not None and self.bars[n].total > 0
            shape = Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor
            self.setCursor(shape)
            self._read_out()
            self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key, last = event.key(), len(self.bars) - 1
        if self._any() and self.at is not None:
            to = {
                Qt.Key.Key_Left: max(self.at - 1, 0),
                Qt.Key.Key_Right: min(self.at + 1, last),
                Qt.Key.Key_Home: 0,
                Qt.Key.Key_End: last,
            }.get(Qt.Key(key))
            if to is not None:
                self.at, self.hovered, self._by_keys = to, None, True
                self._read_out()
                self.update()
                event.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self._stop_reading()
                self.pick(self.at)
                event.accept()
                return
        if key == Qt.Key.Key_Escape and self.chosen is not None:
            self._stop_reading()
            self.pick(None)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if self.at is None:
            self.at = self.chosen or 0
        tabs = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        self._by_keys = event.reason() in tabs
        self._read_out()
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._stop_reading()
        self.update()

    def _stop_reading(self) -> None:
        self._by_keys = False
        self._read_out()

    def _read_out(self) -> None:
        """The readout beside the bar under the mouse, or else the one the keys went to."""
        n = self.hovered if self.hovered is not None else self.at if self._by_keys else None
        if n is None or not self._any() or not self.isVisible():
            self.readout.hide()
            return
        bar = self.bars[n]
        counts = [(s, sum(bar.books.get(b, 0) for b in s.books)) for s in self.series]
        cards = "1 card" if bar.total == 1 else f"{bar.total:,} cards"
        title = f"{bar_name(bar, self.today)}  ·  {cards if bar.total else 'no cards'}"
        self.readout.show_bar(title, [(s.name, c, s.qcolour()) for s, c in counts if c])
        said = ", ".join(f"{s.name} {c}" for s, c in counts if c)
        self.setAccessibleDescription(f"{title}. {said}" if said else title)
        page = self.page
        slot = self.slot(n)
        spot = self.mapTo(page, QPointF(slot.right() + 8, slot.top())).toPoint()
        if spot.x() + self.readout.width() > page.width():
            left = self.mapTo(page, QPointF(slot.left() - 8, slot.top())).toPoint()
            spot.setX(max(left.x() - self.readout.width(), 0))
        self.readout.move(spot)
        self.readout.show()
        self.readout.raise_()

    # Drawing

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._any():
            weeks = bool(self.bars) and self.bars[0].days > 1
            painter.setPen(QColor(tokens.text_muted))
            painter.setFont(_font(self, design_scale.BODY))
            time = f"{len(self.bars)} {'weeks' if weeks else 'days'}"
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, NOTHING_COMES.format(time=time)
            )
            painter.end()
            return
        if len(self.series) > 1:
            self._paint_legend(painter)
        plot, highest = self._plot(), max(bar.total for bar in self.bars)
        self._paint_scale(painter, plot, highest)
        first_most = next(n for n, bar in enumerate(self.bars) if bar.total == highest)
        shown = self.at if self.hasFocus() else None
        dates_every = self._dates_every(plot.width() / len(self.bars))
        for n, bar in enumerate(self.bars):
            slot = self.slot(n)
            if n in (self.chosen, shown):
                painter.setPen(QPen(QColor(tokens.accent), 2) if n == shown else Qt.PenStyle.NoPen)
                lit = n == self.chosen
                painter.setBrush(QColor(tokens.accent_soft) if lit else Qt.BrushStyle.NoBrush)
                corner = design_scale.SMALL
                painter.drawRoundedRect(slot.adjusted(1.5, 1, -1.5, -1), corner, corner)
            painter.setOpacity(1.0 if self.chosen in (None, n) else FADED)
            top = self._paint_bar(painter, slot, plot, bar, highest)
            painter.setOpacity(1.0)
            if bar.total and n in (0, first_most, self.chosen):
                painter.setPen(QColor(tokens.text))
                painter.setFont(_font(self, design_scale.HINT, bold=True))
                over = QRectF(slot.center().x() - 40, top - 19, 80, 17)
                painter.drawText(over, Qt.AlignmentFlag.AlignCenter, f"{bar.total:,}")
            text = self._date(n, dates_every)
            if text:
                strong = n in (0, self.chosen)
                colour = tokens.accent if n == self.chosen else tokens.text_muted
                painter.setPen(QColor(tokens.text if n == 0 and n != self.chosen else colour))
                painter.setFont(_font(self, design_scale.HINT, bold=strong))
                under = QRectF(slot.center().x() - 50, plot.bottom() + 5, 100, 17)
                painter.drawText(under, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()

    def _paint_legend(self, painter: QPainter) -> None:
        painter.setFont(_font(self, design_scale.HINT))
        metrics = painter.fontMetrics()
        spare = 35  # the square, and the room after a name
        wide = [metrics.horizontalAdvance(s.name) + 2 for s in self.series]
        room = self.width() - spare * len(self.series)
        most = max(wide)
        while sum(min(w, most) for w in wide) > room and most > 24:
            most -= 4  # the longest names give way first
        x = 0.0
        for series, width in zip(self.series, wide, strict=True):
            swatch(painter, x, LEGEND / 2 - 2, series.qcolour())
            painter.setPen(QColor(current_tokens().text_muted))
            width = min(width, most)
            name = metrics.elidedText(series.name, Qt.TextElideMode.ElideRight, width)
            box = QRectF(x + 17, 0, width + 2, LEGEND - 4)
            painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, name)
            x += width + spare

    def _paint_scale(self, painter: QPainter, plot: QRectF, highest: int) -> None:
        tokens = current_tokens()
        lines = 3 if plot.height() >= 60 else 2
        step = next((s for s in STEPS if s * (lines + 1) > highest), STEPS[-1])
        painter.setFont(_font(self, design_scale.HINT))
        for value in range(0, highest + 1, step):
            y = round(plot.bottom() - plot.height() * value / highest) + 0.5
            painter.setOpacity(1.0 if value == 0 else 0.55)
            painter.setPen(QPen(QColor(tokens.border), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setOpacity(1.0)
            painter.setPen(QColor(tokens.text_muted))
            right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(QRectF(0, y - 9, plot.left() - 8, 18), right, f"{value:,}")

    def _paint_bar(
        self, painter: QPainter, slot: QRectF, plot: QRectF, bar: Bar, highest: int
    ) -> float:
        """The bar, the first notebook at the bottom. Returns where its top is."""
        wide = min(BAR, slot.width() - 8)
        left, foot = slot.center().x() - wide / 2, plot.bottom()
        parts = [
            (number, series.qcolour())
            for series in self.series
            if (number := sum(bar.books.get(book, 0) for book in series.books))
        ]
        painter.setPen(Qt.PenStyle.NoPen)
        for n, (number, colour) in enumerate(parts):
            high = plot.height() * number / highest
            top = foot - high
            under = foot - (min(GAP, high / 2) if n else 0)
            painter.setBrush(colour)
            if n < len(parts) - 1:
                painter.drawRect(QRectF(left, top, wide, under - top))
            else:  # the top one has round corners
                painter.drawPath(_round_top(QRectF(left, top, wide, under - top)))
            foot = top
        return foot

    def _dates_every(self, wide: float) -> int:
        """Every how many bars a date fits."""
        weeks = self.bars[0].days > 1
        room = (
            QFontMetrics(_font(self, design_scale.HINT)).horizontalAdvance("28 Mar") + 6
            if weeks
            else 26
        )
        return max(1, -(-room // max(int(wide), 1)))

    def _date(self, n: int, every: int) -> str:
        day = self.bars[n].first
        if n == 0:
            return "This week" if self.bars[0].days > 1 else "Today"
        if self.bars[n].days > 1:
            return "" if n % every else f"{day.day} {day:%b}"
        if day.day == 1 and n > 1:
            return f"{day.day} {day:%b}"
        beside_first = every > 1 and any(
            0 <= m < len(self.bars) and m > 1 and self.bars[m].first.day == 1
            for m in (n - 1, n + 1)
        )
        return "" if n % every or beside_first else str(day.day)


def _round_top(area: QRectF) -> QPainterPath:
    corner = min(4.0, area.height(), area.width() / 2)
    path = QPainterPath(area.bottomLeft())
    path.lineTo(area.left(), area.top() + corner)
    path.quadTo(area.topLeft(), QPointF(area.left() + corner, area.top()))
    path.lineTo(area.right() - corner, area.top())
    path.quadTo(area.topRight(), QPointF(area.right(), area.top() + corner))
    path.lineTo(area.bottomRight())
    path.closeSubpath()
    return path


def series_of(books: Sequence[tuple[int, str]], colours: int) -> list[Series]:
    """The notebooks as they are drawn: the first ``colours`` of them by themselves, the
    others together, unless there is only one more."""
    alone = [Series(name, (book,), n) for n, (book, name) in enumerate(books[:colours])]
    rest = books[colours:]
    if not rest:
        return alone
    name = rest[0][1] if len(rest) == 1 else f"{len(rest)} other notebooks"
    return [*alone, Series(name, tuple(book for book, _ in rest), None)]
