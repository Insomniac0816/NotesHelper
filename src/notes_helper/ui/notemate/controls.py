"""The notemate's controls on the Settings screen (task 8.20,
``docs/design/Settings — Notemate.svg``): a preview that plays the picture, and the
Placement picker, a small screen with a button in each corner (no centre: there it would
cover the text). The arrow keys move between the corners and pick one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QToolButton, QWidget

from notes_helper.core.notemate import CORNER_NAMES, Corner
from notes_helper.ui.animation import PlaybackGate
from notes_helper.ui.notemate.player import FramePlayer
from notes_helper.ui.notemate.view import may_play
from notes_helper.ui.theme import current_tokens

PREVIEW_SIZE: Final = QSize(76, 76)
CUSTOM_TEXT: Final = "Custom"
_GRID: Final = {
    Corner.TOP_LEFT: (0, 0),
    Corner.TOP_RIGHT: (0, 1),
    Corner.BOTTOM_LEFT: (1, 0),
    Corner.BOTTOM_RIGHT: (1, 1),
}
_MOVES: Final = {
    Qt.Key.Key_Left: (0, -1),
    Qt.Key.Key_Right: (0, 1),
    Qt.Key.Key_Up: (-1, 0),
    Qt.Key.Key_Down: (1, 0),
}


class NotematePreview(QWidget):
    """The chosen picture, fitted into a small box, playing as on the notebook screen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notematePreview")
        self.setFixedSize(PREVIEW_SIZE)
        self._path: Path | None = None
        self._player: FramePlayer | None = None
        self._gate: PlaybackGate | None = None
        self.setAccessibleName("No notemate")

    @property
    def player(self) -> FramePlayer | None:
        return self._player

    def set_path(self, path: Path | None) -> bool:
        """Show ``path`` (None: an empty box). False if it cannot be read."""
        if path == self._path and (self._player is not None or path is None):
            return True
        self._path = path
        if self._gate is not None:
            self._gate.deleteLater()
            self._gate = None
        if self._player is not None:
            self._player.close()
            self._player.deleteLater()
            self._player = None
        ok = True
        if path is not None:
            player = FramePlayer(path, self)
            ok = player.ok
            if ok:
                size = player.picture_size.scaled(
                    self.size() - QSize(8, 8), Qt.AspectRatioMode.KeepAspectRatio
                )
                player.set_target(size, self.devicePixelRatioF())
                player.changed.connect(self.update)
                self._player = player
                self._gate = PlaybackGate(self, player, may_play)
                if not may_play():
                    player.show_first_frame()
                self._gate.refresh()
            else:
                player.deleteLater()
        self.setAccessibleName("Notemate preview" if self._player else "No notemate")
        self.update()
        return ok

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.border))
        painter.setBrush(QColor(tokens.surface_sunken))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        if self._player is not None:
            frame = self._player.pixmap()
            if not frame.isNull():
                shown = frame.deviceIndependentSize().toSize()
                x = (self.width() - shown.width()) // 2
                y = (self.height() - shown.height()) // 2
                painter.drawPixmap(x, y, shown.width(), shown.height(), frame)
        painter.end()


class CornerPicker(QWidget):
    """Four corner buttons in a small screen, and the name of the one in use ("Custom"
    when the notemate was dragged elsewhere). ``picked(Corner)`` fires on a pick."""

    picked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("cornerPicker")
        self.label = QLabel(CUSTOM_TEXT)
        self.label.setObjectName("cornerName")
        self.label.setProperty("role", "muted")
        self.screen_box = QWidget()
        self.screen_box.setObjectName("cornerScreen")
        self.screen_box.setFixedSize(118, 64)
        grid = QGridLayout(self.screen_box)
        grid.setContentsMargins(6, 6, 6, 6)
        grid.setHorizontalSpacing(62)
        grid.setVerticalSpacing(20)
        self.buttons: dict[Corner, QToolButton] = {}
        for corner, (row, column) in _GRID.items():
            button = QToolButton()
            button.setObjectName("cornerButton")
            button.setCheckable(True)
            button.setFixedSize(22, 16)
            button.setAccessibleName(CORNER_NAMES[corner])
            button.setToolTip(CORNER_NAMES[corner])
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda _=False, c=corner: self._pick(c))
            button.installEventFilter(self)
            grid.addWidget(button, row, column)
            self.buttons[corner] = button
        self._corner: Corner | None = None
        row_layout = QHBoxLayout(self)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(14)
        row_layout.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)
        row_layout.addWidget(self.screen_box)
        self.setFocusProxy(self.buttons[Corner.BOTTOM_RIGHT])

    @property
    def corner(self) -> Corner | None:
        return self._corner

    def set_corner(self, corner: Corner | None) -> None:
        """Show ``corner`` in use (None: Custom) without firing ``picked``."""
        self._corner = corner
        for each, button in self.buttons.items():
            button.setChecked(each is corner)
        self.label.setText(CORNER_NAMES[corner] if corner is not None else CUSTOM_TEXT)
        self.setFocusProxy(self.buttons[corner or Corner.BOTTOM_RIGHT])

    def _pick(self, corner: Corner) -> None:
        self.set_corner(corner)
        self.buttons[corner].setFocus(Qt.FocusReason.OtherFocusReason)
        self.picked.emit(corner)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """The arrow keys on a corner pick the corner that way (a button would move the
        focus to the next widget instead)."""
        if event.type() != QEvent.Type.KeyPress or not isinstance(event, QKeyEvent):
            return False
        step = _MOVES.get(Qt.Key(event.key()))
        focused = next((c for c, b in self.buttons.items() if b is watched), None)
        if step is None or focused is None or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            return False
        row, column = _GRID[focused]
        row = min(max(row + step[0], 0), 1)
        column = min(max(column + step[1], 0), 1)
        target = next(c for c, spot in _GRID.items() if spot == (row, column))
        self._pick(target)
        return True
