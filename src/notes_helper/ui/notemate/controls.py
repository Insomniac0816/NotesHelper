"""The notemate's controls on the Settings screen (tasks 8.20, 8.21, 8.22,
``docs/design/Settings — Notemate.svg``): a preview that plays a picture; the strip of
Idle pictures, main first, then its variants (one Tab stop: the arrow keys pick a
picture, Delete removes it), and one like it for each reaction (task 8.22), which wraps in
a narrow window, with its hint and buttons under it (``NotemateSet``, task 9.3); and the
Placement picker, a small screen with a button in
each corner (no centre: there it would cover the text). The arrow keys move between the
corners and pick one.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.notemate import CORNER_NAMES, Corner
from notes_helper.ui.animation import PlaybackGate
from notes_helper.ui.notemate.player import FramePlayer, Opened, Opening, open_picture
from notes_helper.ui.notemate.view import may_play
from notes_helper.ui.theme import current_tokens

PREVIEW_SIZE: Final = QSize(76, 76)
TILE_SPACING: Final = 16
SET_SPACING: Final = 18  # between a strip, its hint and its buttons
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
    """The chosen picture, fitted into a small box, playing as on the notebook screen. It is
    opened on a thread, so the box is empty at first; ``unreadable`` fires if it cannot be."""

    unreadable = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notematePreview")
        self.setFixedSize(PREVIEW_SIZE)
        self._path: Path | None = None
        self._opening: Opening | None = None
        self.ok = True  # False once its picture turned out to be unreadable
        self._player: FramePlayer | None = None
        self._gate: PlaybackGate | None = None
        self._selected = False
        self._focused = False
        self.setAccessibleName("No notemate")

    def set_selected(self, selected: bool, focused: bool = False) -> None:
        """Ring it in the accent colour (thicker while its strip has the focus)."""
        if (selected, focused) != (self._selected, self._focused):
            self._selected, self._focused = selected, focused
            self.update()

    @property
    def player(self) -> FramePlayer | None:
        return self._player

    def set_path(self, path: Path | None) -> None:
        """Show ``path``, once it has been opened (None: an empty box)."""
        showing = self._player is not None or self._opening is not None
        if path == self._path and (showing or path is None):
            return
        self._path = path
        self.ok = True
        if self._opening is not None:
            self._opening.close()
            self._opening = None
        if self._gate is not None:
            self._gate.deleteLater()
            self._gate = None
        if self._player is not None:
            self._player.close()
            self._player.deleteLater()
            self._player = None
        if path is not None:
            box = self.size() - QSize(8, 8)
            self._opening = open_picture(path, box, self.devicePixelRatioF(), self._show_opened)
        self.setAccessibleName("No notemate" if path is None else "Notemate preview")
        self.update()

    def _show_opened(self, opened: Opened) -> None:
        """The picture has been opened: show it, and play it if it may."""
        self._opening = None
        if self._path is None:
            return
        if opened.first is None:
            self.ok = False
            self.setAccessibleName("No notemate")
            self.unreadable.emit()
            return
        player = FramePlayer(self._path, self, opened=opened)
        player.changed.connect(self.update)
        self._player = player
        self._gate = PlaybackGate(self, player, may_play)
        if not may_play():
            player.show_first_frame()
        self._gate.refresh()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.border))
        painter.setBrush(QColor(tokens.surface_sunken))
        corner = design_scale.MEDIUM
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)
        if self._selected:
            width = 2.5 if self._focused else 1.5
            painter.setPen(QPen(QColor(tokens.accent), width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            inset = width / 2
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), corner, corner
            )
        if self._player is not None:
            frame = self._player.pixmap()
            if not frame.isNull():
                shown = frame.deviceIndependentSize().toSize()
                x = (self.width() - shown.width()) // 2
                y = (self.height() - shown.height()) // 2
                painter.drawPixmap(x, y, shown.width(), shown.height(), frame)
        painter.end()


CORNER_SIZE: Final = 24  # a corner button: easy to hit (task 8.28)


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
        self.screen_box.setFixedSize(122, 80)
        grid = QGridLayout(self.screen_box)
        grid.setContentsMargins(6, 6, 6, 6)
        grid.setHorizontalSpacing(62)
        grid.setVerticalSpacing(20)
        self.buttons: dict[Corner, QToolButton] = {}
        for corner, (row, column) in _GRID.items():
            button = QToolButton()
            button.setObjectName("cornerButton")
            button.setCheckable(True)
            button.setFixedSize(CORNER_SIZE, CORNER_SIZE)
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


MAIN_NAME: Final = "Main"
SHOWN_TILES: Final = 6  # a bigger set (a pack's): 5 pictures, then "+N more" (task 8.22)


def picture_name(index: int) -> str:
    """A picture's name under its tile: "Main", then "Variant 1", "Variant 2"..."""
    return MAIN_NAME if index == 0 else f"Variant {index}"


class _Tile(QWidget):
    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self.preview = NotematePreview()
        self.preview.set_path(path)
        self.label = QLabel()
        self.label.setObjectName("notemateTileName")
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.preview)
        column.addWidget(self.label)

    def close_file(self) -> None:
        self.preview.set_path(None)


class _MoreTile(QWidget):
    """The last place of a set too big to show (task 8.22): "+N" in a tile's box and
    "more" under it. Only to show; it cannot be picked."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.box = QLabel()
        self.box.setObjectName("notemateMore")
        self.box.setFixedSize(PREVIEW_SIZE)
        self.box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label = QLabel("more")
        self.label.setObjectName("notemateTileName")
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.box)
        column.addWidget(self.label)

    def set_count(self, count: int) -> None:
        self.box.setText(f"+{count}")
        self.setAccessibleName(f"{count} more pictures")


class NotemateStrip(QWidget):
    """A set's pictures as a row of playing tiles, main first (task 8.21). One Tab stop:
    Left and Right (Home and End) pick a picture, Delete asks to remove it, and a click
    picks the one under it. ``picked(index)`` fires when the picked picture changes;
    ``remove_asked`` on Delete. The pictures come in one by one (``NotematePreview``);
    ``unreadable`` fires for each that cannot be read. A set bigger than ``SHOWN_TILES``
    (Idle, from a pack: task 8.22) shows its first five and "+N more" for the rest, which
    cannot be picked."""

    picked = Signal(int)
    remove_asked = Signal()
    unreadable = Signal()

    def __init__(self, parent: QWidget | None = None, *, name: str = "Idle pictures") -> None:
        super().__init__(parent)
        self.setObjectName("notemateStrip")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(TILE_SPACING)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._columns = SHOWN_TILES
        self.setMinimumWidth(PREVIEW_SIZE.width())  # it wraps: never what widens the page
        self.tiles: list[_Tile] = []
        self._current = -1
        self._total = 0  # the set's size, shown or not
        self.more = _MoreTile(self)
        self.more.hide()

    @property
    def current(self) -> int:
        """The picked picture's index; -1 with none."""
        return self._current

    @property
    def hidden_count(self) -> int:
        """How many of the set "+N more" stands for (0: all are shown)."""
        return self._total - len(self.tiles)

    @property
    def readable(self) -> list[bool]:
        """Whether each shown picture can be read, as far as is known yet."""
        return [tile.preview.ok for tile in self.tiles]

    def set_paths(self, paths: Sequence[Path]) -> None:
        """Show these pictures, in order (a tile already there keeps playing); past
        ``SHOWN_TILES``, the first five and "+N more"."""
        self._total = len(paths)
        if len(paths) > SHOWN_TILES:
            paths = paths[: SHOWN_TILES - 1]
        old = {tile.path: tile for tile in self.tiles}
        tiles = [old.pop(path) if path in old else self._new_tile(path) for path in paths]
        for tile in old.values():
            tile.close_file()
            tile.hide()
            tile.deleteLater()
        for index, tile in enumerate(tiles):
            tile.label.setText(picture_name(index))
            tile.label.setProperty("main", index == 0)
            tile.label.style().unpolish(tile.label)
            tile.label.style().polish(tile.label)
            tile.show()
        if self._total > len(tiles):
            self.more.set_count(self._total - len(tiles))
            self.more.show()
        else:
            self.more.hide()
        for tile in self.tiles:
            self._grid.removeWidget(tile)
        self.tiles = tiles
        self._place()
        self.set_current(min(max(self._current, 0), len(tiles) - 1), emit=False)

    def _new_tile(self, path: Path) -> _Tile:
        tile = _Tile(path, self)
        tile.preview.unreadable.connect(self.unreadable)
        return tile

    def _shown(self) -> list[QWidget]:
        more = [self.more] if self.hidden_count else []
        return [*self.tiles, *more]

    def _place(self) -> None:
        self._grid.removeWidget(self.more)
        for index, tile in enumerate(self._shown()):
            self._grid.addWidget(tile, index // self._columns, index % self._columns)

    def line_width(self) -> int:
        """How wide the strip is with every tile on one line."""
        wide = [max(tile.sizeHint().width(), PREVIEW_SIZE.width()) for tile in self._shown()]
        return sum(wide) + TILE_SPACING * max(len(wide) - 1, 0)

    def wrap_to(self, room: int) -> None:
        """Put as many tiles on a line as ``room`` px holds."""
        wide = max((tile.sizeHint().width() for tile in self._shown()), default=1)
        each = max(wide, PREVIEW_SIZE.width()) + TILE_SPACING
        columns = max((room + TILE_SPACING) // each, 1)
        if room >= self.line_width():
            columns = SHOWN_TILES
        if columns != self._columns:
            self._columns = columns
            self._place()

    def close_files(self) -> None:
        """Every preview lets go of its file."""
        self.set_paths(())

    def set_current(self, index: int, *, emit: bool = True) -> None:
        index = min(max(index, -1), len(self.tiles) - 1)
        changed = index != self._current
        self._current = index
        self._paint_rings()
        name = picture_name(index) if index >= 0 else "No pictures"
        self.setAccessibleDescription(f"{name}, {index + 1} of {self._total}")
        if changed and emit:
            self.picked.emit(index)

    def _paint_rings(self) -> None:
        focused = self.hasFocus()
        for index, tile in enumerate(self.tiles):
            tile.preview.set_selected(index == self._current, focused)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._paint_rings()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._paint_rings()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if event.modifiers() not in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            super().keyPressEvent(event)
            return
        last = len(self.tiles) - 1
        moves = {
            Qt.Key.Key_Left: self._current - 1,
            Qt.Key.Key_Right: self._current + 1,
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: last,
        }
        if key in moves and self.tiles:
            self.set_current(min(max(moves[Qt.Key(key)], 0), last))
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self._current >= 0:
            self.remove_asked.emit()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        at = event.position().toPoint()
        for index, tile in enumerate(self.tiles):
            if tile.geometry().contains(at):
                self.set_current(index)
                break
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()  # not the setting row's: it would give its Add… button the focus


class NotemateSet(QWidget):
    """What is under a state's row: its strip, a hint and the buttons for the picked
    picture. Side by side when they fit, else the hint and the buttons go under the strip,
    and the strip wraps (task 9.3): on one line they made all of Settings too wide."""

    def __init__(self, strip: NotemateStrip, hint: str, buttons: Sequence[QPushButton]) -> None:
        super().__init__()
        self.setObjectName("notemateSet")
        self.strip = strip
        self.hint = QLabel(hint)
        self.hint.setObjectName("notemateHint")
        self.hint.setWordWrap(True)
        self._buttons = list(buttons)
        self._side = QWidget()
        self._side.setObjectName("notemateSide")
        side = QHBoxLayout(self._side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(SET_SPACING)
        side.addWidget(self.hint, 1, Qt.AlignmentFlag.AlignVCenter)
        for button in buttons:
            side.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(SET_SPACING)
        self._box.addWidget(strip)
        self._box.addWidget(self._side, 1)

    @property
    def stacked(self) -> bool:
        """The hint and the buttons are under the strip."""
        return self._box.direction() is QBoxLayout.Direction.TopToBottom

    def fit(self) -> None:
        """Lay it out for its width; also after the strip's pictures changed."""
        room = self.contentsRect().width()
        metrics = self.hint.fontMetrics()
        side = max(metrics.horizontalAdvance(line) for line in self.hint.text().split("\n"))
        side += sum(button.sizeHint().width() + SET_SPACING for button in self._buttons)
        beside = self.strip.line_width() + SET_SPACING + side <= room
        way = QBoxLayout.Direction
        self._box.setDirection(way.LeftToRight if beside else way.TopToBottom)
        self.strip.wrap_to(room)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit()
