"""Wallpapers (task 5.2): the student's own picture behind the app, set separately for the
homepage (the Notebooks screen) and the notebook space (the reader and edit mode).

- ``WallpaperGallery`` keeps the app's own copies in ``wallpapers/`` in the data folder, so
  deleting the original does not lose the wallpaper. A still is scaled down to at most
  ``MAX_SIDE`` pixels on the long side; an animated GIF or WebP is kept as it is, up to
  ``MAX_ANIMATED_BYTES``. The same picture uploaded twice is stored once. The gallery is
  kept apart from the cover gallery, and lists its files newest first.
- ``paint_wallpaper()`` fills an area with the theme's background, the picture cropped to
  fill around its focus point at the Opacity setting, and a black Dim layer over the
  picture. Opacity and Dim are painted as layers, never baked into the picture or frames.
- ``WallpaperLayer`` paints a wallpaper behind one screen. While one shows, the screen gets
  the glass style sheet (``build_qss(glass=True)``): its surfaces let a little of the
  picture through and nothing else paints over it. The picture stays put as the content
  scrolls; a still is scaled once per size (``CoverArt``), and an animation plays decoded
  at the fill size, paused while the window is minimised or in the background, or on its
  first frame with Play animated pictures off (``PlaybackGate``).
- ``WallpaperPreview`` is the thumbnail on the Settings screen; ``ChooseWallpaperPopup``
  is the Choose… pop-up, the Change cover pop-up with the wallpaper gallery.
  ``ChooseWallpaperSetPopup`` is the same pop-up with a tick on each picture, for the
  set the Home wallpaper rotates through (task 7.5).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, Slot
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from notes_helper.core import design_scale
from notes_helper.core.model import CENTRE, CoverImage
from notes_helper.db.files import WALLPAPERS_DIR
from notes_helper.ui import motion
from notes_helper.ui.animation import CoverArt, Focus, PlaybackGate, paint_rounded
from notes_helper.ui.library.cover_dialog import PicturePopup, PopupTexts
from notes_helper.ui.library.cover_gallery import (
    CoverImageError,
    is_animated,
    read_picture,
    store_picture,
)
from notes_helper.ui.settings.store import Place, Wallpaper
from notes_helper.ui.theme import ThemeTokens, current_tokens
from notes_helper.ui.themed import GLASS_PROPERTY, is_theme_part, set_glass, theme_signal

MAX_SIDE: Final = 3840
MAX_ANIMATED_BYTES: Final = 50 * 1024 * 1024
VIDEO_MESSAGE: Final = (
    "Videos can't be used as a wallpaper. Choose a photo, or an animated GIF or WebP."
)
PLACE_NAMES: Final = {Place.HOME: "Homepage", Place.NOTEBOOK: "Notebook space"}
THUMBNAIL_SIZE: Final = QSize(176, 110)  # the Settings screen's preview
PREVIEW_WIDTH: Final = 300  # the Choose… pop-up's preview, in the window's shape

WALLPAPER_TEXTS: Final = PopupTexts(
    title="Choose wallpaper",
    none_label="No wallpaper",
    none_tip="Show the plain theme background",
    choose_title="Choose a wallpaper picture",
    remove_title="Remove this wallpaper?",
    remove_message=(
        "It is taken out of the gallery. A place that uses it goes back to no wallpaper."
    ),
    position_name="Wallpaper position",
    position_tip="Drag, or use the arrow keys, to choose the part that stays in view",
)


class WallpaperGallery:
    """Pictures uploaded as wallpapers, in ``wallpapers/``. A file's name starts with the
    hash of what was uploaded, so the same picture is found again."""

    def __init__(self, library_dir: Path, *, max_animated_bytes: int = MAX_ANIMATED_BYTES) -> None:
        self._dir = library_dir / WALLPAPERS_DIR
        self._max_animated = max_animated_bytes

    @property
    def folder(self) -> Path:
        return self._dir

    def path(self, file_name: str) -> Path:
        return self._dir / file_name

    def photos(self) -> list[CoverImage]:
        """Every wallpaper, newest first."""
        if not self._dir.is_dir():
            return []
        files = [f for f in self._dir.iterdir() if f.is_file() and not f.name.startswith(".")]
        files.sort(key=lambda f: (f.stat().st_mtime, f.name), reverse=True)
        return [_image(f) for f in files]

    def find(self, digest: str) -> CoverImage | None:
        if not self._dir.is_dir():
            return None
        found = sorted(self._dir.glob(f"{digest[:24]}.*"))
        return _image(found[0]) if found else None

    def add(self, source: Path) -> CoverImage:
        """Copy ``source`` into the gallery (or find it there already) and return it.
        Raises ``CoverImageError`` if it cannot be a wallpaper; nothing changes then."""
        data = read_picture(source)
        digest = hashlib.sha256(data).hexdigest()
        found = self.find(digest)
        if found is not None:
            return found
        name = store_picture(
            data,
            source,
            self._dir,
            digest,
            max_side=MAX_SIDE,
            max_animated_bytes=self._max_animated,
            video_message=VIDEO_MESSAGE,
        )
        return _image(self.path(name))

    def remove(self, file_name: str) -> None:
        """Delete the app's copy. Places that used it show no wallpaper."""
        self.path(file_name).unlink(missing_ok=True)


def _image(path: Path) -> CoverImage:
    added = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
    return CoverImage(path.name, path.stem, added)


def paint_wallpaper(
    painter: QPainter,
    area: QRectF,
    art: CoverArt | None,
    wallpaper: Wallpaper,
    tokens: ThemeTokens,
) -> None:
    """The theme's background, then the picture at ``opacity`` with ``dim`` black over
    it, both as layers. At 0% Opacity only the background shows."""
    painter.fillRect(area, QColor(tokens.window_bg))
    if art is None or wallpaper.opacity <= 0:
        return
    painter.save()
    painter.setOpacity(wallpaper.opacity / 100)
    art.paint(painter, area, wallpaper.focus)
    if wallpaper.dim > 0:
        painter.fillRect(area, QColor(0, 0, 0, round(255 * wallpaper.dim / 100)))
    painter.restore()


def _art_for(path: Path | None, owner: QObject) -> CoverArt | None:
    if path is None or not path.is_file():
        return None
    return CoverArt(path, is_animated(path.name), owner)


class WallpaperLayer(QObject):
    """Paints a wallpaper behind ``widget`` (a screen) and gives it the glass style
    sheet while one shows. ``set_wallpaper(None, ...)`` puts the screen back as it was.
    One picture changing to another on screen crossfades (task 7.8: the slideshow)."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self._widget = widget
        self._path: Path | None = None
        self._art: CoverArt | None = None
        self._gate: PlaybackGate | None = None
        self._wallpaper = Wallpaper()
        self._old: tuple[CoverArt, Wallpaper] | None = None  # fading out, over the new one
        self._old_opacity = 0.0
        widget.installEventFilter(self)
        theme_signal().changed.connect(self._on_theme)
        widget.setProperty(GLASS_PROPERTY, False)

    @property
    def art(self) -> CoverArt | None:
        return self._art

    @property
    def gate(self) -> PlaybackGate | None:
        return self._gate

    @property
    def wallpaper(self) -> Wallpaper:
        return self._wallpaper

    @property
    def showing(self) -> bool:
        return self._art is not None

    @property
    def fading(self) -> bool:
        """True while the picture before crossfades into this one."""
        return self._old is not None

    def set_wallpaper(self, path: Path | None, wallpaper: Wallpaper) -> None:
        """Show ``path`` (None, or a missing file: no wallpaper) with ``wallpaper``'s
        focus point, Opacity and Dim. From one picture to another on screen, the old one
        fades out over the new (Interface motion Full or Reduced)."""
        motion.finish(self._widget, "wallpaper")
        old_wallpaper = self._wallpaper
        self._wallpaper = wallpaper
        if path != self._path or (self._art is None) != (path is None or not path.is_file()):
            self._path = path
            if self._gate is not None:
                self._gate.deleteLater()
                self._gate = None
            old = self._art
            if old is not None:
                old.set_running(False)
            self._art = _art_for(path, self)
            fades = self._art is not None and old is not None
            if old is not None and not (fades and self._crossfade(old, old_wallpaper)):
                old.deleteLater()
            if self._art is not None:
                self._art.changed.connect(self._widget.update)
                if self._art.animated:
                    self._gate = PlaybackGate(self._widget, self._art)
                    self._gate.refresh()
            self._restyle()
        self._widget.update()

    def _crossfade(self, old: CoverArt, old_wallpaper: Wallpaper) -> bool:
        """Fade ``old`` out over the new picture; False if it should just go."""
        if not motion.fades() or not self._widget.isVisible():
            return False
        self._old = (old, old_wallpaper)
        self._old_opacity = 1.0

        def step(t: float) -> None:
            self._old_opacity = 1.0 - t
            self._widget.update()

        def done() -> None:
            if self._old is not None:
                self._old[0].deleteLater()
            self._old = None
            self._widget.update()

        motion.tween(self._widget, motion.LONG_MS, step, done, key="wallpaper", name="wallpaper")
        return True

    def _restyle(self) -> None:
        set_glass(self._widget, self._art is not None)

    @Slot()
    def _on_theme(self) -> None:
        if self._art is not None and not is_theme_part(self._widget):
            self._restyle()  # a part of the window gets its sheet from the switch itself

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._widget and event.type() == QEvent.Type.Paint and self._art:
            assert isinstance(event, QPaintEvent)
            painter = QPainter(self._widget)
            painter.setClipRegion(event.region())
            area = QRectF(self._widget.rect())
            paint_wallpaper(painter, area, self._art, self._wallpaper, current_tokens())
            if self._old is not None:
                painter.setOpacity(self._old_opacity)
                paint_wallpaper(painter, area, *self._old, current_tokens())
            painter.end()
        return False


class WallpaperPreview(QWidget):
    """A small rounded thumbnail of a place's wallpaper, with its Opacity and Dim; it
    plays an animated one."""

    def __init__(self, size: QSize | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("wallpaperPreview")
        self.setFixedSize(size or THUMBNAIL_SIZE)
        self._path: Path | None = None
        self._art: CoverArt | None = None
        self._gate: PlaybackGate | None = None
        self._wallpaper = Wallpaper()

    @property
    def art(self) -> CoverArt | None:
        return self._art

    @property
    def wallpaper(self) -> Wallpaper:
        return self._wallpaper

    def set_wallpaper(self, path: Path | None, wallpaper: Wallpaper) -> None:
        self._wallpaper = wallpaper
        if path != self._path:
            self._path = path
            if self._gate is not None:
                self._gate.deleteLater()
                self._gate = None
            if self._art is not None:
                self._art.set_running(False)
                self._art.deleteLater()
            self._art = _art_for(path, self)
            if self._art is not None:
                self._art.changed.connect(self.update)
                if self._art.animated:
                    self._gate = PlaybackGate(self, self._art)
                    self._gate.refresh()
        self.setAccessibleName("Wallpaper preview" if self._art else "No wallpaper")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        area = self.rect()

        def draw() -> None:
            paint_wallpaper(painter, QRectF(area), self._art, self._wallpaper, tokens)
            # A card of the theme's surface, as the content sits over the picture.
            card = QRectF(area).adjusted(18, 22, -18, -22)
            colour = QColor(tokens.surface)
            colour.setAlphaF(0.9 if self._art is not None else 1.0)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            painter.drawRoundedRect(card, design_scale.SMALL, design_scale.SMALL)
            painter.setBrush(QColor(tokens.text_muted))
            for row, share in enumerate((0.6, 0.8, 0.45)):
                line = QRectF(card.left() + 10, card.top() + 12 + row * 14, 0, 5)
                line.setWidth((card.width() - 20) * share)
                painter.drawRoundedRect(line, design_scale.pill(5), design_scale.pill(5))

        corner = design_scale.MEDIUM
        paint_rounded(painter, area, corner, draw)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.border))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(area).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner)


def window_shape(window: QSize, width: int = PREVIEW_WIDTH) -> QSize:
    """A preview ``width`` wide in the window's shape."""
    if window.isEmpty():
        return QSize(width, round(width * 10 / 16))
    return QSize(width, max(round(width * window.height() / window.width()), 60))


class ChooseWallpaperPopup(PicturePopup):
    """The Choose… pop-up for one place. ``picked`` and ``focus_point`` are the
    result once accepted (None: no wallpaper)."""

    def __init__(
        self,
        place: Place,
        gallery: WallpaperGallery,
        wallpaper: Wallpaper,
        window: QSize,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            PLACE_NAMES[place],
            gallery,
            wallpaper.file,
            wallpaper.focus,
            parent,
            texts=WALLPAPER_TEXTS,
            preview_size=window_shape(window),
        )
        self.setObjectName("chooseWallpaperPopup")
        self.place = place


SET_TEXTS: Final = PopupTexts(
    title="Choose pictures to rotate",
    none_label="Untick all",
    none_tip="Take every picture out of the set",
    choose_title="Choose a wallpaper picture",
    remove_title="Remove this wallpaper?",
    remove_message=(
        "It is taken out of the gallery and the set. A place that uses it goes back to "
        "no wallpaper."
    ),
)
FEW_PICTURES_TEXT: Final = (
    "Tick two or more pictures. With fewer, the homepage shows its one picture, as Default does."
)


def set_count_text(count: int) -> str:
    if count < 2:
        return FEW_PICTURES_TEXT
    return f"{count} pictures ticked. The homepage takes turns with them."


class ChooseWallpaperSetPopup(PicturePopup):
    """Tick the gallery pictures the Home wallpaper rotates through. A click, Enter or
    Space on a picture ticks or unticks it; an uploaded picture is ticked. ``chosen`` is
    the result once accepted, in gallery order. A rotating picture shows its centre, so
    there is no position to choose."""

    _chosen: tuple[str, ...] = ()

    def __init__(
        self,
        gallery: WallpaperGallery,
        chosen: tuple[str, ...],
        window: QSize,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "",
            gallery,
            None,
            CENTRE,
            parent,
            texts=SET_TEXTS,
            preview_size=window_shape(window),
        )
        self.setObjectName("chooseWallpaperSetPopup")
        self.subtitle_label.setWordWrap(True)
        self.no_cover_button.clicked.disconnect()
        self.no_cover_button.clicked.connect(self.untick_all)
        self._chosen = tuple(name for name in chosen if self.tile(name) is not None)
        self._show_ticks()

    @property
    def chosen(self) -> tuple[str, ...]:
        return tuple(t.file_name for t in self.tiles if t.file_name in self._chosen)

    def pick(self, cover: str | None) -> None:
        """Tick ``cover`` (an uploaded picture). None changes nothing: the base pop-up
        calls it after rebuilding the grid."""
        if cover is not None and cover not in self._chosen:
            self._chosen = (*self._chosen, cover)
        self._show_ticks()

    def tile_clicked(self, file_name: str) -> None:
        if file_name in self._chosen:
            self._chosen = tuple(name for name in self._chosen if name != file_name)
        else:
            self._chosen = (*self._chosen, file_name)
        self._show_ticks()

    def untick_all(self) -> None:
        self._chosen = ()
        self._show_ticks()

    def remove(self, file_name: str) -> None:
        self._chosen = tuple(name for name in self._chosen if name != file_name)
        super().remove(file_name)

    def _show_ticks(self) -> None:
        self._chosen = tuple(name for name in self._chosen if self.tile(name) is not None)
        for tile in self.tiles:
            tile.ticks = True
            tile.setChecked(tile.file_name in self._chosen)
            tile.update()
        self.no_cover_button.setChecked(not self._chosen)
        self.position_panel.hide()
        self.position_view.set_picture(None, None, CENTRE)
        self.subtitle_label.setText(set_count_text(len(self._chosen)))

    def initial_focus(self) -> QWidget:
        ticked = next((t for t in self.tiles if t.file_name in self._chosen), None)
        return ticked or self.choose_button


__all__ = [
    "ChooseWallpaperPopup",
    "ChooseWallpaperSetPopup",
    "CoverImageError",
    "Focus",
    "WallpaperGallery",
    "WallpaperLayer",
    "WallpaperPreview",
    "paint_wallpaper",
]
