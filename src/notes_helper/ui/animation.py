"""Pictures that fill an area (covers now, wallpapers in task 5.2), still or animated.

- ``CoverArt`` paints a picture cropped to fill a rectangle, without stretching, around a
  focus point (the centre by default).
  A still picture is scaled once per size and cached; an animated GIF or WebP plays with
  ``QMovie``, decoded at the shown size (not the full size) and without caching frames.
- ``PlaybackGate`` decides when an animation may run: only while the app is in front, its
  window is not minimised, the widget showing it is on screen and wants to play, and the
  Play animated pictures switch is on. Otherwise it pauses on its current frame; with the switch
  off it shows the first frame. It also runs anything else that plays (a ``Playable``),
  such as the Home wallpaper's slideshow clock (task 7.5), which need not follow the
  switch.
- ``animations_enabled()`` / ``set_animations_enabled()``: the Play animated pictures switch. Task
  5.2 adds the setting that sets it.
"""

from __future__ import annotations

import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QEvent, QObject, QRect, QRectF, QSize, QSizeF, Qt, Signal, Slot
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QImageIOHandler,
    QImageReader,
    QMovie,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from notes_helper.core.model import CENTRE

Focus = tuple[float, float]  # 0..1 across and down a picture


class _AnimationSwitch(QObject):
    changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.enabled = True


_switch: _AnimationSwitch | None = None


def animation_switch() -> _AnimationSwitch:
    """The Play animated pictures switch; ``changed(bool)`` fires when it is turned on or off."""
    global _switch
    if _switch is None:
        _switch = _AnimationSwitch()
    return _switch


def animations_enabled() -> bool:
    return animation_switch().enabled


def set_animations_enabled(enabled: bool) -> None:
    switch = animation_switch()
    if switch.enabled != enabled:
        switch.enabled = enabled
        switch.changed.emit(enabled)


def fill_source(picture: QSizeF, area: QSizeF, focus: Focus = CENTRE) -> QRectF:
    """The part of a ``picture``-sized image that fills ``area`` when scaled up or down
    without stretching: the largest piece with ``area``'s shape, placed so the ``focus``
    point (0..1 across and down the picture) is as near its middle as the edges allow."""
    if picture.isEmpty() or area.isEmpty():
        return QRectF()
    scale = min(picture.width() / area.width(), picture.height() / area.height())
    width, height = area.width() * scale, area.height() * scale
    fx, fy = focus
    left = min(max(fx * picture.width() - width / 2, 0.0), picture.width() - width)
    top = min(max(fy * picture.height() - height / 2, 0.0), picture.height() - height)
    return QRectF(left, top, width, height)


class CoverArt(QObject):
    """A picture file ready to paint cropped to fill. ``changed`` fires when an animation
    moves to its next frame, so the widget showing it repaints."""

    changed = Signal()

    def __init__(self, path: Path, animated: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._animated = animated
        self._image: QImage | None = None  # still pictures, loaded on first paint
        self._scaled: tuple[QSize, Focus, QPixmap] | None = None
        self._movie: QMovie | None = None
        self._frame_size = QSize()  # an animation's own size
        self._running = False
        if animated:
            reader = QImageReader(str(path))
            reader.setDecideFormatFromContent(True)
            self._frame_size = reader.size()
            movie = QMovie(str(path), parent=self)
            movie.setCacheMode(QMovie.CacheMode.CacheNone)
            movie.frameChanged.connect(self._on_frame)
            movie.jumpToFrame(0)
            if self._frame_size.isEmpty():
                self._frame_size = movie.currentImage().size()
            self._movie = movie

    @property
    def animated(self) -> bool:
        return self._animated

    @property
    def movie(self) -> QMovie | None:
        return self._movie

    def is_playing(self) -> bool:
        return self._movie is not None and self._movie.state() == QMovie.MovieState.Running

    def set_running(self, running: bool) -> None:
        """Play or pause an animation, keeping its current frame. No effect on a still."""
        movie = self._movie
        if movie is None or running == self._running:
            return
        self._running = running
        if running:
            if movie.state() == QMovie.MovieState.Paused:
                movie.setPaused(False)
            elif movie.state() == QMovie.MovieState.NotRunning:
                movie.start()
        elif movie.state() == QMovie.MovieState.Running:
            movie.setPaused(True)

    def show_first_frame(self) -> None:
        """Stop an animation on its first frame."""
        movie = self._movie
        if movie is None:
            return
        self._running = False
        if movie.state() == QMovie.MovieState.NotRunning and movie.currentFrameNumber() == 0:
            return
        movie.stop()
        movie.jumpToFrame(0)
        self.changed.emit()

    def picture_size(self) -> QSize:
        """The picture's own size in pixels (empty if it cannot be read)."""
        if self._movie is not None:
            return QSize(self._frame_size)
        return self._still().size()

    def paint(self, painter: QPainter, area: QRectF, focus: Focus = CENTRE) -> bool:
        """Draw the picture cropped to fill ``area`` around ``focus``. False if it could not
        be read."""
        if area.isEmpty():
            return True
        ratio = painter.device().devicePixelRatioF() if painter.device() else 1.0
        device = QSize(round(area.width() * ratio), round(area.height() * ratio))
        if self._movie is not None:
            return self._paint_frame(painter, area, device, focus)
        return self._paint_still(painter, area, device, focus)

    def _reader(self) -> QImageReader:
        reader = QImageReader(str(self._path))
        reader.setDecideFormatFromContent(True)
        reader.setAutoTransform(True)
        return reader

    def _still(self) -> QImage:
        if self._image is None:
            self._image = self._reader().read()
        return self._image

    def _first_look(self, device: QSize) -> QImage:
        """The picture for its first paint. A JPEG much larger than ``device`` is read at the
        size that fills it, two to three times as fast (task 9.17): the first screen shows
        many covers at once. Another size or focus later reads the whole picture."""
        reader = self._reader()
        size = reader.size()
        if self._image is None and self._scaled is None and reader.format() == b"jpeg":
            turned = bool(
                reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90
            )
            wanted = device.transposed() if turned else device
            fill = size.scaled(wanted, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            if fill.width() < size.width():
                reader.setScaledSize(fill)
                return reader.read()
        return self._still()

    def _paint_still(self, painter: QPainter, area: QRectF, device: QSize, focus: Focus) -> bool:
        if self._scaled is None or self._scaled[:2] != (device, focus):
            image = self._first_look(device)
            if image.isNull():
                return False
            source = fill_source(QSizeF(image.size()), QSizeF(device), focus).toAlignedRect()
            piece = image.copy(source).scaled(
                device,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled = (device, focus, QPixmap.fromImage(piece))
        pixmap = self._scaled[2]
        painter.drawPixmap(area, pixmap, QRectF(pixmap.rect()))
        return True

    def _paint_frame(self, painter: QPainter, area: QRectF, device: QSize, focus: Focus) -> bool:
        movie = self._movie
        assert movie is not None
        if self._frame_size.isEmpty():
            return False
        # Decode at the size that fills ``device``, then show the part around ``focus``.
        fill = self._frame_size.scaled(device, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        if movie.scaledSize() != fill:
            movie.setScaledSize(fill)
            if movie.state() != QMovie.MovieState.Running:
                movie.jumpToFrame(movie.currentFrameNumber())  # redecode at the new size
        frame = movie.currentPixmap()
        if frame.isNull():
            return False
        source = fill_source(QSizeF(frame.size()), QSizeF(device), focus)
        painter.drawPixmap(area, frame, source)
        return True

    @Slot(int)
    def _on_frame(self, _number: int) -> None:
        self.changed.emit()


def app_in_front() -> bool:
    """True while the app is the active one (not in the background)."""
    app = QGuiApplication.instance()
    assert isinstance(app, QGuiApplication)
    return app.applicationState() == Qt.ApplicationState.ApplicationActive


class Playable(Protocol):
    """What a ``PlaybackGate`` runs: a ``CoverArt``, or a clock."""

    @property
    def animated(self) -> bool: ...

    def set_running(self, running: bool) -> None: ...

    def show_first_frame(self) -> None: ...


class PlaybackGate(QObject):
    """Runs a ``CoverArt`` animation (or another ``Playable``) only while ``widget`` is on
    screen and may play.

    Call ``refresh()`` when the widget may have scrolled out of view or back; showing,
    hiding, minimising, the app going to the background and the Play animated pictures switch are
    watched here. With ``follows_switch`` False the switch makes no difference.
    """

    def __init__(
        self,
        widget: QWidget,
        art: Playable,
        wants: Callable[[], bool] = lambda: True,
        *,
        follows_switch: bool = True,
    ) -> None:
        super().__init__(widget)
        self._widget = widget
        self._art = art
        self._wants = wants
        self._follows_switch = follows_switch
        # Weak: the app-wide signals below keep the gate alive after its window is gone.
        self._window: weakref.ref[QWidget] | None = None
        widget.installEventFilter(self)
        app = QGuiApplication.instance()
        assert isinstance(app, QGuiApplication)
        app.applicationStateChanged.connect(self.refresh)
        animation_switch().changed.connect(self._on_switch)

    def should_play(self) -> bool:
        widget = self._widget
        window = widget.window()
        return (
            self._art.animated
            and (animations_enabled() or not self._follows_switch)
            and self._wants()
            and app_in_front()
            and widget.isVisible()
            and not window.isMinimized()
            and not widget.visibleRegion().isEmpty()
        )

    @Slot()
    def refresh(self) -> None:
        self._watch_window()
        if self._follows_switch and not animations_enabled():
            self._art.show_first_frame()
            return
        self._art.set_running(self.should_play())

    @Slot(bool)
    def _on_switch(self, _enabled: bool) -> None:
        self.refresh()

    def _watch_window(self) -> None:
        window = self._widget.window()
        old = self._window() if self._window is not None else None
        if window is old or window is self._widget:
            return
        if old is not None and isValid(old):
            old.removeEventFilter(self)
        self._window = weakref.ref(window)
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.WindowStateChange,
            QEvent.Type.ParentChange,
        ) or (watched is self._widget and kind == QEvent.Type.Resize):
            self.refresh()
        return False


def paint_rounded(painter: QPainter, area: QRect, radius: float, draw: Callable[[], None]) -> None:
    """Run ``draw`` clipped to ``area`` with rounded corners."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(area), radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setClipPath(path)
    draw()
    painter.restore()
