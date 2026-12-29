"""The pop-up of Move to day in the Card box (task 9.12): Today, Tomorrow or In a week, a
month to pick a day from, and Spread for a day with too many cards. Every day says how many
cards it already has.

The arrow keys go from day to day, Page Up and Page Down from month to month, Enter picks.
Escape or a click outside closes. ``chosen(date)`` and ``spread_chosen()`` fire once it has
closed, or ``dismissed()`` if nothing was picked, for the page to give the focus back.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Final

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.flashcards import DAY
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

QUICK: Final = (("Today", 0), ("Tomorrow", 1), ("In a week", 7))
WEEKDAYS: Final = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
CELL: Final = QSize(44, 40)
HEAD: Final = 24  # px, the weekdays
ROWS: Final = 6
GAP: Final = 6  # between the pop-up and its button


def month_start(day: date) -> date:
    return day.replace(day=1)


def next_month(day: date, step: int) -> date:
    """The first day of the month ``step`` months on."""
    months = day.year * 12 + day.month - 1 + step
    return date(months // 12, months % 12 + 1, 1)


class MonthGrid(QWidget):
    """A month, Monday first. ``at`` is the day the keys are on."""

    chosen = Signal(object)  # a date
    month_changed = Signal()

    def __init__(self, today: date, last: date, at: date, counts: Mapping[date, int]) -> None:
        super().__init__()
        self.setObjectName("monthGrid")
        self.setFixedSize(CELL.width() * 7, HEAD + CELL.height() * ROWS)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.today, self.last, self.counts = today, last, counts
        self.at = min(max(at, today), last)
        self.month = month_start(self.at)
        self._hovered: date | None = None
        self._say()

    def first_shown(self) -> date:
        return self.month - DAY * self.month.weekday()

    def rect_of(self, day: date) -> QRect:
        n = (day - self.first_shown()).days
        corner = QPoint(n % 7 * CELL.width(), HEAD + n // 7 * CELL.height())
        return QRect(corner, CELL)

    def day_at(self, point: QPoint) -> date | None:
        if point.y() < HEAD or not self.rect().contains(point):
            return None
        n = (point.y() - HEAD) // CELL.height() * 7 + point.x() // CELL.width()
        day = self.first_shown() + DAY * n
        return day if self.today <= day <= self.last else None

    def show_month(self, month: date) -> None:
        """Another month, if a day of it can be picked."""
        if next_month(month, 1) <= self.today or month > self.last:
            return
        self.month = month
        if month_start(self.at) != month:
            self._go(month)
        self.month_changed.emit()
        self.update()

    def _go(self, day: date) -> None:
        self.at = min(max(day, self.today), self.last)
        if month_start(self.at) != self.month:
            self.month = month_start(self.at)
            self.month_changed.emit()
        self._say()
        self.update()

    def _say(self) -> None:
        number = self.counts.get(self.at, 0)
        cards = "1 card" if number == 1 else f"{number} cards"
        self.setAccessibleName(f"{self.at:%A} {self.at.day} {self.at:%B %Y}, {cards}")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        steps = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -7,
            Qt.Key.Key_Down: 7,
        }
        key = Qt.Key(event.key())
        if key in steps:
            self._go(self.at + timedelta(days=steps[key]))
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.show_month(next_month(self.month, -1 if key == Qt.Key.Key_PageUp else 1))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit(self.at)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        day = self.day_at(event.position().toPoint())
        if event.button() is Qt.MouseButton.LeftButton and day is not None:
            self.chosen.emit(day)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        day = self.day_at(event.position().toPoint())
        if day != self._hovered:
            self._hovered = day
            self.update()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = Qt.AlignmentFlag.AlignCenter

        def font(size: int, *, bold: bool = False) -> QFont:
            made = QFont(self.font())
            made.setPixelSize(size)
            made.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            return made

        painter.setPen(QColor(tokens.text_muted))
        painter.setFont(font(design_scale.HINT, bold=True))
        for n, name in enumerate(WEEKDAYS):
            painter.drawText(QRect(n * CELL.width(), 0, CELL.width(), HEAD), centre, name)
        most = max(self.counts.values(), default=0)
        for n in range(7 * ROWS):
            day = self.first_shown() + DAY * n
            cell = self.rect_of(day)
            can = self.today <= day <= self.last
            painter.setOpacity(1.0 if can else 0.4)
            here = day == self.at and self.hasFocus()
            if can and (day in (self.at, self._hovered)):
                painter.setPen(QPen(QColor(tokens.accent), 2) if here else Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tokens.accent_soft))
                corner = design_scale.MEDIUM
                painter.drawRoundedRect(QRectF(cell).adjusted(2, 1, -2, -1), corner, corner)
            inside = day.month == self.month.month
            painter.setPen(QColor(tokens.text if inside else tokens.text_muted))
            painter.setFont(font(design_scale.BODY, bold=day in (self.at, self.today)))
            painter.drawText(cell.adjusted(0, 2, 0, -14), centre, str(day.day))
            number = self.counts.get(day, 0)
            if number and can:
                heavy = number > 1 and number * 2 > most
                painter.setPen(QColor(tokens.accent if heavy else tokens.text_muted))
                painter.setFont(font(design_scale.HINT))
                painter.drawText(cell.adjusted(0, 22, 0, -2), centre, f"{number:,}")
        painter.end()


class DayPicker(QFrame):
    """``at``: the day the keys start on. ``spread``: the text of the Spread button, None
    for none. ``stay``: a line on the cards that keep their place, or empty."""

    chosen = Signal(object)  # a date
    spread_chosen = Signal()
    dismissed = Signal()

    def __init__(
        self,
        title: str,
        today: date,
        last: date,
        at: date,
        counts: Mapping[date, int],
        *,
        spread: str | None = None,
        stay: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("dayPicker")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAccessibleName(title)
        self._today = today
        self._picked: date | None = None
        self._spread = False
        self.title_label = QLabel(title)
        self.title_label.setObjectName("popoverTitle")
        self.stay_label = QLabel(stay)
        self.stay_label.setProperty("role", "muted")
        self.stay_label.setWordWrap(True)
        self.quick: list[NavButton] = []
        quick = QHBoxLayout()
        quick.setSpacing(8)
        for name, days in QUICK:
            button = NavButton(name)
            button.setObjectName("dayPickerButton")
            button.setEnabled(today + DAY * days <= last)
            button.clicked.connect(lambda _=False, n=days: self._choose(self._today + DAY * n))
            self.quick.append(button)
            quick.addWidget(button)
        quick.addStretch(1)
        self.month_label = QLabel()
        self.month_label.setObjectName("dayPickerMonth")
        self.earlier = self._arrow("chevron_left", "Month before", -1)
        self.later = self._arrow("chevron_right", "Month after", 1)
        months = QHBoxLayout()
        months.setSpacing(4)
        months.addWidget(self.month_label, 1)
        months.addWidget(self.earlier)
        months.addWidget(self.later)
        self.grid = MonthGrid(today, last, at, counts)
        self.grid.chosen.connect(self._choose)
        self.grid.month_changed.connect(self._show_month)
        self.spread_button = NavButton(spread or "")
        self.spread_button.setObjectName("dayPickerButton")
        self.spread_button.setToolTip("The days with the fewest cards get the most")
        self.spread_button.clicked.connect(self._choose_spread)
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 14, 16, 14)
        column.setSpacing(8)
        column.addWidget(self.title_label)
        column.addWidget(self.stay_label)
        column.addLayout(quick)
        column.addLayout(months)
        column.addWidget(self.grid, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self.spread_button)
        # Only now: shown before it is in here, a widget is a window of its own for a moment.
        self.stay_label.setVisible(bool(stay))
        self.spread_button.setVisible(spread is not None)
        self._show_month()

    def _arrow(self, icon: str, name: str, step: int) -> PressButton:
        button = PressButton()
        button.setProperty("role", "iconSmall")
        button.setFixedSize(32, 32)
        button.setAccessibleName(name)
        button.setToolTip(name)
        set_icon(button, icon, "text", 18)
        button.clicked.connect(lambda: self.grid.show_month(next_month(self.grid.month, step)))
        return button

    def _show_month(self) -> None:
        month = self.grid.month
        self.month_label.setText(f"{month:%B %Y}")
        self.earlier.setEnabled(month > month_start(self._today))
        self.later.setEnabled(next_month(month, 1) <= self.grid.last)

    def popup_over(self, button: QWidget) -> None:
        """Show above ``button``, or below it if there is no room, always on the screen."""
        self.adjustSize()
        rect = QRect(QPoint(), self.sizeHint())
        corner = button.mapToGlobal(button.rect().topRight())
        rect.moveBottomRight(corner - QPoint(0, GAP))
        screen = QApplication.screenAt(corner)
        if screen is not None:
            room = screen.availableGeometry()
            if rect.top() < room.top():
                rect.moveTop(button.mapToGlobal(button.rect().bottomRight()).y() + GAP)
            rect.moveBottom(min(rect.bottom(), room.bottom()))
            rect.moveTop(max(rect.top(), room.top()))
            rect.moveLeft(max(rect.left(), room.left()))
        self.move(rect.topLeft())
        self.show()
        self.grid.setFocus(Qt.FocusReason.PopupFocusReason)

    def _choose(self, day: date) -> None:
        self._picked = day
        self.close()

    def _choose_spread(self) -> None:
        self._spread = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        picked, self._picked = self._picked, None
        spread, self._spread = self._spread, False
        if picked is not None:
            self.chosen.emit(picked)
        elif spread:
            self.spread_chosen.emit()
        else:
            self.dismissed.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)
