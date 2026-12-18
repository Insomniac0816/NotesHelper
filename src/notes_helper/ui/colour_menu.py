"""The colour pop-up (task 7.9, ``docs/design/Pop-ups — Dialog, tooltip, menu, combo
box.svg``): a row of round swatches, then Custom… and Style's own, in a small pop-up
window styled like the menus.

Used by the panel colour chips of Settings > Customise and by a notebook card's Colour.
A swatch that would be hard to read on is greyed out, with the reason as its tooltip.
Left and Right move along the swatches; Up, Down, Tab and Shift+Tab move through every
item; Enter or Space picks; Escape or a click outside closes. ``picked(colour)``,
``custom_requested()`` and ``cleared()`` fire once the pop-up has closed, from the event
loop, after ``closed()``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.customise import Swatch
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

# Asks for a colour: (the colour to start from, the picker's title) -> #rrggbb or None.
AskColour = Callable[[str, str], str | None]

DOT: Final = 26  # a swatch's diameter
DOT_BOX: Final = DOT + 10  # with room for the ring around the chosen or focused one
CUSTOM: Final = "custom"
OWN: Final = "own"


def ask_colour(initial: str, title: str) -> str | None:
    """Custom…: Qt's colour picker, over the app's window and styled like the app (the
    system's own picker is not used); None when cancelled."""
    dialog = QColorDialog(QColor(initial), QApplication.activeWindow())
    dialog.setWindowTitle(title)
    dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
    try:
        if dialog.exec() != QColorDialog.DialogCode.Accepted:
            return None
        colour = dialog.currentColor()
        return colour.name() if colour.isValid() else None
    finally:
        dialog.deleteLater()


class ColourDot(QAbstractButton):
    """One colour as a round swatch: a ring when chosen (solid) or focused (dashed),
    faded with a slash when disabled."""

    def __init__(self, colour: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colour = colour
        self.label = label
        self.setObjectName("colourDot")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(DOT_BOX, DOT_BOX)
        self.setToolTip(label)
        self.setAccessibleName(label)

    def set_reason(self, reason: str | None) -> None:
        """Grey the swatch out with ``reason`` as its tooltip, or offer it (None)."""
        self.setEnabled(reason is None)
        self.setToolTip(self.label if reason is None else f"{self.label}: {reason}")
        self.setAccessibleDescription(reason or "")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QRectF(self.rect()).center()
        radius = DOT / 2 - 2
        if self.isChecked() or self.hasFocus():
            style = Qt.PenStyle.SolidLine if self.isChecked() else Qt.PenStyle.DashLine
            painter.setPen(QPen(QColor(tokens.text), 2, style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, radius + 4, radius + 4)
        painter.setOpacity(1.0 if self.isEnabled() else 0.35)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(self.colour))
        painter.drawEllipse(centre, radius, radius)
        if not self.isEnabled():
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(tokens.text_muted), 2))
            reach = radius * 0.7
            painter.drawLine(
                QPointF(centre.x() - reach, centre.y() + reach),
                QPointF(centre.x() + reach, centre.y() - reach),
            )
        painter.end()


class ColourMenu(QFrame):
    """The pop-up. ``reason(colour)`` says why a swatch would be hard to read (None: it
    reads); ``current`` is the colour in use now (None: the style's own)."""

    picked = Signal(str)
    custom_requested = Signal()
    cleared = Signal()
    closed = Signal()

    def __init__(
        self,
        swatches: Sequence[Swatch],
        current: str | None,
        reason: Callable[[str], str | None] = lambda _colour: None,
        own_label: str = "Style's own",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("colourMenu")
        self._choice: tuple[str, str] | None = None  # what to send once closed
        tokens = current_tokens()
        self.dots: list[ColourDot] = []
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for swatch in swatches:
            dot = ColourDot(swatch.colour, swatch.label)
            dot.set_reason(reason(swatch.colour))
            dot.setChecked(current is not None and current.lower() == swatch.colour.lower())
            dot.clicked.connect(lambda _=False, c=swatch.colour: self._choose("pick", c))
            row.addWidget(dot)
            self.dots.append(dot)
        row.addStretch()
        self.name_label = QLabel()
        self.name_label.setObjectName("colourMenuName")
        self.name_label.setProperty("role", "muted")
        line = QFrame()
        line.setProperty("role", "separator")
        self.custom_button = QPushButton(icon("droplet", tokens.text_muted, 18), "Custom…")
        self.custom_button.setProperty("role", "menuItem")
        self.custom_button.clicked.connect(lambda: self._choose(CUSTOM, ""))
        mark = "check" if current is None else "reset"
        self.own_button = QPushButton(
            icon(mark, tokens.accent if current is None else tokens.text_muted, 18), own_label
        )
        self.own_button.setProperty("role", "menuItem")
        self.own_button.clicked.connect(lambda: self._choose(OWN, ""))
        for button in (self.custom_button, self.own_button):
            button.setIconSize(QSize(18, 18))
            button.setAutoDefault(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(4)
        layout.addLayout(row)
        layout.addWidget(self.name_label)
        layout.addSpacing(2)
        layout.addWidget(line)
        layout.addWidget(self.custom_button)
        layout.addWidget(self.own_button)
        self._show_name(next((d for d in self.dots if d.isChecked()), None))

    def items(self) -> list[QAbstractButton]:
        """Every item the keyboard moves through, in order: offered swatches, Custom…,
        Style's own."""
        return [*(d for d in self.dots if d.isEnabled()), self.custom_button, self.own_button]

    def popup_at(self, point: QPoint) -> None:
        """Show with the top-left corner at global ``point``, kept on screen; the chosen
        swatch (else the first one offered) has the focus."""
        self.adjustSize()
        rect = QRect(point, self.sizeHint())
        screen = QApplication.screenAt(point)
        if screen is not None:
            room = screen.availableGeometry()
            rect.moveRight(min(rect.right(), room.right()))
            rect.moveBottom(min(rect.bottom(), room.bottom()))
        self.move(rect.topLeft())
        self.show()
        chosen = next((d for d in self.dots if d.isChecked() and d.isEnabled()), None)
        first = chosen or self.items()[0]
        first.setFocus(Qt.FocusReason.PopupFocusReason)
        self._show_name(first if isinstance(first, ColourDot) else None)

    def _show_name(self, dot: ColourDot | None) -> None:
        self.name_label.setText(dot.label if dot is not None else "")

    def _choose(self, kind: str, colour: str) -> None:
        self._choice = (kind, colour)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        order = self.items()
        focused = QApplication.focusWidget()
        index = order.index(focused) if focused in order else -1
        key = event.key()
        on_dot = isinstance(focused, ColourDot)
        target: QAbstractButton | None = None
        if key == Qt.Key.Key_Right and on_dot:
            target = order[index + 1] if index + 1 < len(order) - 2 else None
        elif key == Qt.Key.Key_Left and on_dot:
            target = order[index - 1] if index > 0 else None
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Tab):
            if on_dot:  # down from the swatches goes to Custom…
                target = self.custom_button if key == Qt.Key.Key_Down else order[index + 1]
            else:
                target = order[(index + 1) % len(order)]
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Backtab):
            target = order[(index - 1) % len(order)]
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and index >= 0:
            order[index].click()
            return
        elif key == Qt.Key.Key_Escape:
            self.close()
            return
        else:
            super().keyPressEvent(event)
            return
        if target is not None:
            target.setFocus(Qt.FocusReason.TabFocusReason)
            self._show_name(target if isinstance(target, ColourDot) else None)

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        # What was picked is sent once the pop-up has fully closed: Custom… opens a dialog
        # of its own, which must not run inside the pop-up's close.
        QTimer.singleShot(0, self._finish)

    def _finish(self) -> None:
        self.deleteLater()
        choice, self._choice = self._choice, None
        self.closed.emit()
        if choice is None:
            return
        kind, colour = choice
        if kind == "pick":
            self.picked.emit(colour)
        elif kind == CUSTOM:
            self.custom_requested.emit()
        else:
            self.cleared.emit()
