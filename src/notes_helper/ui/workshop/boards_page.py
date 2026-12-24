"""The boards of one notebook (task 8.11): a tile for each, the last changed first, with a
small picture of it, its name, and when it changed.

A click or Enter opens a board; the arrows go from tile to tile; the ⋮ menu, F2 and Del
rename, export and delete it. The list only asks: the page of the open board does the work.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QRectF, Qt, Signal, Slot
from PySide6.QtGui import (
    QContextMenuEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.board import Board, BoardInfo, PlacedRow
from notes_helper.core.dates import recent_text
from notes_helper.core.versions import parse_time
from notes_helper.db.repository import Repository
from notes_helper.importer.pipeline import library_path
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.themed import set_icon, theme_signal
from notes_helper.ui.workshop.card_art import CardArts, paint_small

TILE_WIDTH: Final = 300  # at least: the window decides how many fit beside each other
TILE_HEIGHT: Final = 244
PICTURE_HEIGHT: Final = 148
GAP: Final = 18
RENAME, EXPORT, DELETE = "rename", "export", "delete"


def cards_text(count: int) -> str:
    return "1 card" if count == 1 else f"{count} cards"


class _Picture(QFrame):
    """The board, small."""

    def __init__(
        self, board: Board, rows: dict[int, PlacedRow], library_dir: Path, parent: QWidget
    ) -> None:
        super().__init__(parent)
        self.setObjectName("boardPicture")
        self.setFixedHeight(PICTURE_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._board, self._rows = board, rows
        self._arts = CardArts(self.font(), lambda stored: library_path(library_dir, stored))
        theme_signal().changed.connect(self._restyle)

    @Slot()
    def _restyle(self) -> None:
        self._arts.clear()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(18, 16, -18, -16)
        paint_small(painter, rect, self._board, self._rows, self._arts)
        painter.end()


class BoardTile(QFrame):
    opened = Signal(int)
    asked = Signal(int, str)  # the board, and RENAME, EXPORT or DELETE
    stepped = Signal(object, int, int)  # itself, across, down

    def __init__(
        self,
        info: BoardInfo,
        board: Board,
        rows: dict[int, PlacedRow],
        library_dir: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("boardTile")
        self.info = info
        self._pressed = False
        self.setFixedHeight(TILE_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.picture = _Picture(board, rows, library_dir, self)
        self.name_label = ElidedLabel(info.title)
        self.name_label.setProperty("role", "cardTitle")
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        when = recent_text(parse_time(info.changed_at))
        self.status_label = QLabel(f"{cards_text(info.cards)} · {when}")
        self.status_label.setProperty("role", "muted")
        self.menu_button = PressButton()
        self.menu_button.setProperty("role", "cardMenu")
        self.menu_button.setFixedSize(32, 32)
        self.menu_button.setToolTip("More")
        self.menu_button.setAccessibleName(f"More for {info.title}")
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(self.menu_button, "more", "text")
        self.menu_button.clicked.connect(self.open_menu)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(self.name_label)
        names.addWidget(self.status_label)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(8, 0, 4, 0)
        bottom.addLayout(names, 1)
        bottom.addWidget(self.menu_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(10)
        layout.addWidget(self.picture)
        layout.addLayout(bottom)
        self.setAccessibleName(f"{info.title}: {self.status_label.text()}")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed, self._pressed = self._pressed, False
        event.accept()
        if pressed and self.rect().contains(event.position().toPoint()):
            self.opened.emit(self.info.note_id)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        event.accept()
        if event.reason() != QContextMenuEvent.Reason.Keyboard:
            self._menu_at(event.globalPos(), self)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        steps = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        key = Qt.Key(event.key())
        shift = event.modifiers() == Qt.KeyboardModifier.ShiftModifier
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.info.note_id)
        elif key in steps:
            self.stepped.emit(self, *steps[key])
        elif key == Qt.Key.Key_F2:
            self.asked.emit(self.info.note_id, RENAME)
        elif key == Qt.Key.Key_Delete:
            self.asked.emit(self.info.note_id, DELETE)
        elif key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and shift):
            self.open_menu()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    @Slot()
    def open_menu(self) -> MoreMenu:
        button = self.menu_button
        return self._menu_at(button.mapToGlobal(QPoint(0, button.height() + 6)), self)

    def _menu_at(self, point: QPoint, back: QWidget) -> MoreMenu:
        menu = MoreMenu(
            [
                MenuAction(RENAME, "rename", "Rename"),
                MenuAction(EXPORT, "export", "Export as Markdown…"),
                MenuAction(DELETE, "delete", "Delete", danger=True),
            ],
            self,
        )
        menu.closed.connect(lambda: back.setFocus(Qt.FocusReason.PopupFocusReason))
        menu.chosen.connect(lambda key: self.asked.emit(self.info.note_id, key))
        menu.popup_at(point)
        return menu


class BoardsList(QScrollArea):
    """The tiles, as many beside each other as fit."""

    opened = Signal(int)
    asked = Signal(int, str)

    def __init__(self, repo: Repository, library_dir: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("boardsList")
        self._repo, self._library_dir = repo, library_dir
        self.tiles: list[BoardTile] = []
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 24)
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(GAP)
        column.addLayout(self._grid)
        column.addStretch()
        self.setWidget(host)

    def show_boards(self, boards: list[BoardInfo]) -> None:
        for old in self.tiles:
            self._grid.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.tiles = []
        for info in boards:
            board = self._repo.load_board(info.note_id)
            rows = self._repo.placed_rows(board.sources())
            tile = BoardTile(info, board, rows, self._library_dir)
            tile.opened.connect(self.opened)
            tile.asked.connect(self.asked)
            tile.stepped.connect(self._on_step)
            self.tiles.append(tile)
        self._place()
        for tile in self.tiles:
            tile.show()  # now, not once the layout gets to it: one may take the focus next

    @property
    def columns(self) -> int:
        return max((self.viewport().width() + GAP) // (TILE_WIDTH + GAP), 1)

    def _place(self) -> None:
        columns = self.columns
        for index, tile in enumerate(self.tiles):
            self._grid.addWidget(tile, index // columns, index % columns)
        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 0)
        for column in range(columns):  # also where there is no tile: all are as wide
            self._grid.setColumnStretch(column, 1)
            self._grid.setColumnMinimumWidth(column, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place()

    def tile(self, note_id: int | None) -> BoardTile | None:
        return next((t for t in self.tiles if t.info.note_id == note_id), None)

    def focus_tile(self, tile: BoardTile) -> None:
        tile.setFocus(Qt.FocusReason.OtherFocusReason)
        self.ensureWidgetVisible(tile, 0, GAP)

    @Slot(object, int, int)
    def _on_step(self, tile: BoardTile, across: int, down: int) -> None:
        index = self.tiles.index(tile) + across + down * self.columns
        if 0 <= index < len(self.tiles):
            self.focus_tile(self.tiles[index])
