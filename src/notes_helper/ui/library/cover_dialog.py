"""The Change cover pop-up (task 3.1): upload a picture, pick one from the gallery, or No cover.

It opens on the shared overlay (``ui.overlay``). Uploading or removing gallery pictures
happens at once; only the notebook's cover waits for Save. Cancel, Escape or a click on the
dimmed area keeps the old cover.

``PicturePopup`` is the pop-up itself, for any gallery: the wallpaper's Choose… pop-up
(task 5.2) is one too, with its own gallery, texts and preview shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, QSizeF, Qt, QUrl, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.model import CENTRE, CoverImage, Notebook
from notes_helper.core.settings_defs import CardSize
from notes_helper.ui.animation import CoverArt, Focus, PlaybackGate, fill_source, paint_rounded
from notes_helper.ui.icons import icon
from notes_helper.ui.library.cover_gallery import CoverGallery, CoverImageError, is_animated
from notes_helper.ui.library.notebook_card import CARD_SHAPES
from notes_helper.ui.overlay import ConfirmPopup, Popup, show_popup
from notes_helper.ui.theme import current_tokens

TILE_SIZE: Final = 128
PREVIEW_WIDTH: Final = 220


def preview_size(size: CardSize) -> QSize:
    """The preview for a card of ``size``: the shape of the cover on it."""
    cover = CARD_SHAPES[size].cover_area
    return QSize(PREVIEW_WIDTH, round(PREVIEW_WIDTH * cover.height() / cover.width()))


PREVIEW_SIZE: Final = preview_size(CardSize.COMPACT)
FOCUS_STEP: Final = 0.05  # an arrow key moves the focus by this share of the picture
FINE_STEP: Final = 0.01  # with Shift
TILE_SPACING: Final = 12
FILE_FILTER: Final = (
    "Images (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.tif *.tiff *.heic);;All files (*)"
)
EMPTY_GALLERY_TEXT: Final = "Pictures you upload appear here, ready for any notebook."


class CoverTile(QAbstractButton):
    """A gallery picture as a square thumbnail. Checked means picked: it gets an accent
    ring and, if animated, plays. Other animated tiles show their first frame and a "GIF"
    badge. The small x button removes the picture (Delete does too).

    With ``ticks`` on (a pop-up that picks several, task 7.5), a picked tile also shows a
    tick in its top left corner."""

    remove_requested = Signal(str)

    def __init__(self, image: CoverImage, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.image = image
        self.ticks = False
        self.setCheckable(True)
        self.setFixedSize(TILE_SIZE, TILE_SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Animated cover" if is_animated(image.file_name) else "Cover")
        self.art = CoverArt(path, is_animated(image.file_name), self)
        self.art.changed.connect(self.update)
        self.gate = PlaybackGate(self, self.art, wants=self.isChecked)
        self.toggled.connect(lambda _checked: self.gate.refresh())
        self.remove_button = QToolButton(self)
        self.remove_button.setObjectName("coverRemove")
        self.remove_button.setIcon(icon("close", current_tokens().text, 14))
        self.remove_button.setFixedSize(24, 24)
        self.remove_button.move(TILE_SIZE - 30, 6)
        self.remove_button.setToolTip("Remove from the gallery")
        self.remove_button.setAccessibleName("Remove from the gallery")
        self.remove_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Delete is the key for it
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self.image.file_name))

    @property
    def file_name(self) -> str:
        return self.image.file_name

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_requested.emit(self.file_name)
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inner = self.rect().adjusted(4, 4, -4, -4)

        def draw() -> None:
            painter.fillRect(inner, QColor(tokens.surface_sunken))
            self.art.paint(painter, QRectF(inner))

        paint_rounded(painter, inner, design_scale.SMALL, draw)
        if self.art.animated and not self.isChecked():
            self._paint_badge(painter, inner)
        ring = None
        if self.isChecked():
            ring = QColor(tokens.accent)
        elif self.hasFocus():
            ring = QColor(tokens.text_muted)
        if ring is not None:
            painter.setPen(QPen(ring, 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            corner = design_scale.MEDIUM
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), corner, corner
            )
        if self.ticks and self.isChecked():
            self._paint_tick(painter, inner)

    def _paint_tick(self, painter: QPainter, inner: QRect) -> None:
        tokens = current_tokens()
        badge = QRect(inner.left() + 6, inner.top() + 6, 24, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent))
        painter.drawEllipse(badge)
        painter.drawPixmap(
            badge.adjusted(4, 4, -4, -4), icon("check", tokens.on_accent, 16).pixmap(16, 16)
        )

    def _paint_badge(self, painter: QPainter, inner: QRect) -> None:
        tokens = current_tokens()
        font = QFont(self.font())
        font.setPixelSize(design_scale.HINT)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        badge = QRect(inner.left() + 6, inner.bottom() - 24, 34, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.surface))
        painter.drawRoundedRect(badge, design_scale.TINY, design_scale.TINY)
        painter.setPen(QColor(tokens.text))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "GIF")


def focus_range(picture: QSizeF, area: QSizeF) -> tuple[tuple[float, float], tuple[float, float]]:
    """The focus values that move the crop, across and down: ``(low, high)`` for each. On an
    axis where the picture does not overflow ``area``, any value shows the same: (0.5, 0.5)."""
    source = fill_source(picture, area)
    if source.isEmpty():
        return ((0.5, 0.5), (0.5, 0.5))

    def axis(shown: float, whole: float) -> tuple[float, float]:
        if shown >= whole - 1e-6:  # all of it shows: the focus makes no difference
            return (0.5, 0.5)
        half = shown / whole / 2
        return (half, 1 - half)

    return (axis(source.width(), picture.width()), axis(source.height(), picture.height()))


def clamp_focus(focus: Focus, picture: QSizeF, area: QSizeF) -> Focus:
    """``focus`` moved into the range where it changes the crop, so dragging past an edge
    and back responds at once. An axis without overflow keeps the centre."""
    (x_low, x_high), (y_low, y_high) = focus_range(picture, area)
    return (min(max(focus[0], x_low), x_high), min(max(focus[1], y_low), y_high))


class CoverPositionView(QWidget):
    """The picked picture as the card will show it, in the card's cover shape.

    Dragging moves the picture with the pointer; the arrow keys show more of that side
    (Shift for finer steps). ``focus_changed`` fires on every move.
    """

    focus_changed = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        size: QSize = PREVIEW_SIZE,
        name: str = "Cover position",
        tip: str = "Drag, or use the arrow keys, to choose the part the card shows",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("coverPosition")
        self.setFixedSize(size)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(tip)
        self._art: CoverArt | None = None
        self._gate: PlaybackGate | None = None
        self._file: str | None = None
        self._focus: Focus = CENTRE
        self._drag_from: tuple[QPointF, Focus] | None = None

    @property
    def file_name(self) -> str | None:
        return self._file

    @property
    def focus_point(self) -> Focus:
        return self._focus

    def set_picture(self, file_name: str | None, path: Path | None, focus: Focus) -> None:
        if file_name != self._file:
            self._file = file_name
            if self._gate is not None:
                self._gate.deleteLater()
                self._gate = None
            if self._art is not None:
                self._art.set_running(False)
                self._art.deleteLater()
                self._art = None
            if file_name is not None and path is not None and path.is_file():
                self._art = CoverArt(path, is_animated(file_name), self)
                self._art.changed.connect(self.update)
                if self._art.animated:
                    self._gate = PlaybackGate(self, self._art)
                    self._gate.refresh()
        self._focus = self._clamped(focus)
        self.update()

    def set_focus_point(self, focus: Focus) -> None:
        clamped = self._clamped(focus)
        if clamped != self._focus:
            self._focus = clamped
            self.update()
            self.focus_changed.emit()

    def _picture(self) -> QSizeF:
        return QSizeF(self._art.picture_size()) if self._art is not None else QSizeF()

    def _clamped(self, focus: Focus) -> Focus:
        return clamp_focus(focus, self._picture(), QSizeF(self.size()))

    def _shown_size(self) -> QSizeF:
        """The picture's size as drawn: scaled to fill the preview."""
        picture = self._picture()
        if picture.isEmpty():
            return QSizeF()
        return picture.scaled(QSizeF(self.size()), Qt.AspectRatioMode.KeepAspectRatioByExpanding)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._art is not None:
            self._drag_from = (event.position(), self._focus)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        shown = self._shown_size()
        if self._drag_from is None or shown.isEmpty():
            super().mouseMoveEvent(event)
            return
        start, focus = self._drag_from
        moved = event.position() - start
        # The picture follows the pointer, so the focus moves the other way.
        self.set_focus_point(
            (focus[0] - moved.x() / shown.width(), focus[1] - moved.y() / shown.height())
        )
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_from = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        fine = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        step = FINE_STEP if fine else FOCUS_STEP
        move = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, -step),
            Qt.Key.Key_Down: (0.0, step),
        }.get(Qt.Key(event.key()))
        if move is None or self._art is None:
            super().keyPressEvent(event)
            return
        self.set_focus_point((self._focus[0] + move[0], self._focus[1] + move[1]))

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        area = self.rect()

        def draw() -> None:
            painter.fillRect(area, QColor(tokens.surface_sunken))
            if self._art is not None:
                self._art.paint(painter, QRectF(area), self._focus)

        paint_rounded(painter, area, design_scale.LARGE, draw)
        if self.hasFocus():
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(tokens.accent), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            corner = design_scale.LARGE - 1
            painter.drawRoundedRect(QRectF(area).adjusted(1.5, 1.5, -1.5, -1.5), corner, corner)


class Gallery(Protocol):
    """Pictures the student uploaded: covers, or wallpapers."""

    def path(self, file_name: str) -> Path: ...

    def photos(self) -> list[CoverImage]: ...

    def add(self, source: Path) -> CoverImage: ...

    def remove(self, file_name: str) -> None: ...


@dataclass(frozen=True)
class PopupTexts:
    title: str = "Change cover"
    none_label: str = "No cover"
    none_tip: str = "Use the plain cover with the notebook's initials"
    choose_title: str = "Choose a cover picture"
    remove_title: str = "Remove this cover?"
    remove_message: str = (
        "It is taken out of the gallery. Notebooks that use it go back to no cover."
    )
    position_name: str = "Cover position"
    position_tip: str = "Drag, or use the arrow keys, to choose the part the card shows"


class PicturePopup(Popup):
    """Upload a picture, pick one from ``gallery`` or none, and choose its focus point in
    a preview of ``preview_size``. ``picked`` and ``focus`` are the result once accepted."""

    def __init__(
        self,
        subtitle_text: str,
        gallery: Gallery,
        picked: str | None,
        focus: Focus,
        parent: QWidget | None = None,
        *,
        texts: PopupTexts | None = None,
        preview_size: QSize = PREVIEW_SIZE,
    ) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        texts = texts or PopupTexts()
        self._texts = texts
        self._gallery = gallery
        self._picked: str | None = picked
        self._focus: Focus = focus
        self._tiles: list[CoverTile] = []
        self._columns = 1

        title = QLabel(texts.title)
        title.setProperty("role", "popupTitle")
        subtitle = QLabel(subtitle_text)
        subtitle.setProperty("role", "muted")
        subtitle.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle_label = subtitle

        upload_icon = QLabel()
        upload_icon.setPixmap(icon("upload", current_tokens().text_muted, 28).pixmap(28, 28))
        drop_text = QLabel("Drop an image here or choose a file")
        hint = QLabel("PNG or JPEG photos, or an animated GIF or WebP")
        hint.setProperty("role", "muted")
        self.choose_button = QPushButton("Choose image…")
        self.choose_button.setToolTip("Pick a picture file to upload")
        self.choose_button.clicked.connect(self.choose_file)
        zone_texts = QVBoxLayout()
        zone_texts.setSpacing(2)
        zone_texts.addWidget(drop_text)
        zone_texts.addWidget(hint)
        zone = QFrame()
        zone.setProperty("role", "dropzone")
        zone_row = QHBoxLayout(zone)
        zone_row.setContentsMargins(20, 16, 20, 16)
        zone_row.setSpacing(14)
        zone_row.addWidget(upload_icon)
        zone_row.addLayout(zone_texts, 1)
        zone_row.addWidget(self.choose_button)
        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        gallery_title = QLabel("Gallery")
        gallery_title.setProperty("role", "muted")
        self.empty_label = QLabel(EMPTY_GALLERY_TEXT)
        self.empty_label.setProperty("role", "muted")
        self._grid_host = QWidget()
        self._grid_host.setObjectName("coverGrid")
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(TILE_SPACING)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(self._grid_host)
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._refresh_playback)

        self.position_view = CoverPositionView(
            size=preview_size, name=texts.position_name, tip=texts.position_tip
        )
        self.position_view.focus_changed.connect(self._on_focus_changed)
        self.centre_button = QPushButton("Centre")
        self.centre_button.setToolTip("Show the middle of the picture")
        self.centre_button.clicked.connect(lambda: self.position_view.set_focus_point(CENTRE))
        position_title = QLabel("Position")
        position_title.setProperty("role", "muted")
        position_hint = QLabel("Drag the picture, or use the arrow keys.")
        position_hint.setProperty("role", "muted")
        position_hint.setWordWrap(True)
        position_hint.setFixedWidth(preview_size.width())
        self.position_panel = QWidget()
        self.position_panel.setObjectName("positionPanel")
        position = QVBoxLayout(self.position_panel)
        position.setContentsMargins(0, 0, 0, 0)
        position.setSpacing(8)
        position.addWidget(position_title)
        position.addWidget(self.position_view)
        position.addWidget(position_hint)
        position.addWidget(self.centre_button, 0, Qt.AlignmentFlag.AlignLeft)
        position.addStretch()

        self.no_cover_button = QPushButton(texts.none_label)
        self.no_cover_button.setProperty("role", "choice")
        self.no_cover_button.setCheckable(True)
        self.no_cover_button.setToolTip(texts.none_tip)
        self.no_cover_button.clicked.connect(lambda: self.pick(None))
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("Save")
        self.save_button.setProperty("role", "primary")
        self.save_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(self.no_cover_button)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(6)
        layout.addWidget(zone)
        layout.addWidget(self.error_label)
        layout.addSpacing(6)
        gallery_column = QVBoxLayout()
        gallery_column.setSpacing(10)
        gallery_column.addWidget(gallery_title)
        gallery_column.addWidget(self.empty_label)
        gallery_column.addWidget(self.scroll_area, 1)
        middle = QHBoxLayout()
        middle.setSpacing(24)
        middle.addLayout(gallery_column, 1)
        middle.addWidget(self.position_panel)
        layout.addLayout(middle, 1)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        self.reload()

    # Results and state

    @property
    def picked(self) -> str | None:
        """The picked gallery file name (or an old value kept as it was), or None."""
        return self._picked

    @property
    def focus_point(self) -> Focus:
        """The picked picture's focus point; the centre with no picture."""
        return self._focus if self._picture_picked() else CENTRE

    def _picture_picked(self) -> bool:
        return self._picked is not None and self.tile(self._picked) is not None

    @property
    def tiles(self) -> list[CoverTile]:
        return list(self._tiles)

    def tile(self, file_name: str) -> CoverTile | None:
        return next((t for t in self._tiles if t.file_name == file_name), None)

    def pick(self, cover: str | None) -> None:
        """Pick a gallery picture (or None for no cover). A different picture starts with
        its centre in view."""
        if cover != self._picked:
            self._focus = CENTRE
        self._picked = cover
        for tile in self._tiles:
            tile.setChecked(tile.file_name == cover)
        self.no_cover_button.setChecked(cover is None)
        shown = self._picture_picked()
        self.position_panel.setVisible(shown)
        if shown and cover is not None:
            self.position_view.set_picture(cover, self._gallery.path(cover), self._focus)
            self._focus = self.position_view.focus_point
        else:
            self.position_view.set_picture(None, None, CENTRE)

    def tile_clicked(self, file_name: str) -> None:
        """A click, Enter or Space on a gallery tile."""
        self.pick(file_name)

    @Slot()
    def _on_focus_changed(self) -> None:
        self._focus = self.position_view.focus_point

    def reload(self) -> None:
        """Rebuild the gallery grid from the database."""
        for tile in self._tiles:
            self._grid.removeWidget(tile)
            tile.deleteLater()
        self._tiles = []
        for image in self._gallery.photos():
            tile = CoverTile(image, self._gallery.path(image.file_name), self._grid_host)
            tile.clicked.connect(lambda _=False, name=image.file_name: self.tile_clicked(name))
            tile.remove_requested.connect(self.ask_remove)
            self._tiles.append(tile)
        self.empty_label.setVisible(not self._tiles)
        self.scroll_area.setVisible(bool(self._tiles))
        picked = self._picked
        if picked is not None and not picked.startswith("color:") and self.tile(picked) is None:
            self._picked = None  # its picture is gone from the gallery
            self._focus = CENTRE
        self._lay_out_tiles()
        self.pick(self._picked)

    def _lay_out_tiles(self) -> None:
        width = self.scroll_area.viewport().width()
        columns = max(1, (width + TILE_SPACING) // (TILE_SIZE + TILE_SPACING))
        self._columns = columns
        for index, tile in enumerate(self._tiles):
            self._grid.addWidget(tile, index // columns, index % columns)
        self._refresh_playback()

    @Slot()
    def _refresh_playback(self) -> None:
        for tile in self._tiles:
            tile.gate.refresh()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        columns = max(
            1, (self.scroll_area.viewport().width() + TILE_SPACING) // (TILE_SIZE + TILE_SPACING)
        )
        if columns != self._columns:
            for tile in self._tiles:
                self._grid.removeWidget(tile)
            self._lay_out_tiles()

    # Uploading

    @Slot()
    def choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, self._texts.choose_title, "", FILE_FILTER)
        if name:
            self.upload(Path(name))

    def upload(self, path: Path) -> bool:
        """Add ``path`` to the gallery and pick it. On failure, show why and change nothing."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            image = self._gallery.add(path)
        except CoverImageError as error:
            self._show_error(str(error))
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self._show_error("")
        self.reload()
        self.pick(image.file_name)
        tile = self.tile(image.file_name)
        if tile is not None:
            tile.setFocus(Qt.FocusReason.OtherFocusReason)
            self.scroll_area.ensureWidgetVisible(tile)
        return True

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if _local_file(event.mimeData().urls()) is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        path = _local_file(event.mimeData().urls())
        if path is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.upload(path)

    # Removing

    @Slot(str)
    def ask_remove(self, file_name: str) -> None:
        confirm = ConfirmPopup(self._texts.remove_title, self._texts.remove_message, "Remove")
        confirm.accepted.connect(lambda: self.remove(file_name))
        show_popup(self, confirm)

    def remove(self, file_name: str) -> None:
        index = next((i for i, t in enumerate(self._tiles) if t.file_name == file_name), 0)
        self._gallery.remove(file_name)
        if self._picked == file_name:
            self._picked = None
        self.reload()
        if self._tiles:
            self._tiles[min(index, len(self._tiles) - 1)].setFocus()
        else:
            self.no_cover_button.setFocus()

    # Keyboard: arrow keys move through the grid; Enter or Space picks.

    def keyPressEvent(self, event: QKeyEvent) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, CoverTile) and focused in self._tiles:
            index = self._tiles.index(focused)
            step = {
                Qt.Key.Key_Left: -1,
                Qt.Key.Key_Right: 1,
                Qt.Key.Key_Up: -self._columns,
                Qt.Key.Key_Down: self._columns,
            }.get(Qt.Key(event.key()))
            if step is not None:
                target = index + step
                if 0 <= target < len(self._tiles):
                    self._tiles[target].setFocus(Qt.FocusReason.TabFocusReason)
                    self.scroll_area.ensureWidgetVisible(self._tiles[target])
                return
        super().keyPressEvent(event)

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(min(window.width() - 96, 900), min(window.height() - 80, 680))

    def initial_focus(self) -> QWidget:
        picked = self.tile(self._picked) if self._picked else None
        return picked or self.choose_button


class ChangeCoverPopup(PicturePopup):
    """``cover`` is the picked cover once accepted: a gallery file name, or None.
    ``cover_focus`` is the part of it the card shows (see ``Notebook``)."""

    def __init__(
        self,
        notebook: Notebook,
        gallery: CoverGallery,
        parent: QWidget | None = None,
        *,
        size: CardSize = CardSize.COMPACT,
    ) -> None:
        super().__init__(
            notebook.name,
            gallery,
            notebook.cover,
            notebook.cover_focus,
            parent,
            preview_size=preview_size(size),
        )
        self.setObjectName("changeCoverPopup")
        self._notebook = notebook

    @property
    def cover(self) -> str | None:
        """The picked cover: a gallery file name, the notebook's old colour, or None."""
        return self.picked

    @property
    def cover_focus(self) -> Focus:
        """The picked picture's focus point; the centre for a plain cover."""
        return self.focus_point


def _local_file(urls: list[QUrl]) -> Path | None:
    for url in urls:
        if url.isLocalFile():
            return Path(url.toLocalFile())
    return None
