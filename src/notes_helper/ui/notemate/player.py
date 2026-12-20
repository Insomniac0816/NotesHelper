"""Plays the notemate's picture at the size it is shown (task 8.20).

Each frame is decoded once, already scaled to the shown size, and kept, so later loops
cost nothing but a paint. The first loop decodes as it plays, so a long GIF starts at
once. A picture too big to keep (over ``CACHE_BUDGET`` bytes at that size) is decoded as
it plays on every loop instead. A new size starts the cache again.

``FramePlayer`` is a ``Playable`` (``ui.animation``): a ``PlaybackGate`` runs it only
while it is on screen and the app is in front (on the notebook screen, through the
notemate's ``NotemateSource``). ``loop_ended`` fires each time a loop has played to its
end, and ``loop_ms`` is a loop's length, the sum of the frame delays (task 8.21).
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QObject, QSize, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QImageReader, QPixmap

from notes_helper.core.notemate_idle import loop_ms

CACHE_BUDGET: Final = 64 * 1024 * 1024  # bytes of decoded frames kept
MIN_DELAY_MS: Final = 20
DEFAULT_DELAY_MS: Final = 100  # for frames that ask for none, as browsers do


def _reader(path: Path, size: QSize | None = None) -> QImageReader:
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    if size is not None and not size.isEmpty():
        reader.setScaledSize(size)
    return reader


def _delay(ms: int) -> int:
    return DEFAULT_DELAY_MS if ms <= 10 else max(ms, MIN_DELAY_MS)


class FramePlayer(QObject):
    """``changed`` fires when the frame to show changes, ``loop_ended`` after the last
    frame of a loop has played (frame 0 shows again)."""

    changed = Signal()
    loop_ended = Signal()

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        probe = _reader(path)
        self._picture = probe.size()
        animated = probe.supportsAnimation() and probe.imageCount() != 1
        first = probe.read() if path.is_file() else QImage()
        self._ok = not first.isNull()
        if self._ok and self._picture.isEmpty():
            self._picture = first.size()
        if animated and self._ok:  # a one-frame GIF or WebP plays as a still
            animated = probe.canRead()
        self._animated = animated and self._ok
        self._loop_ms: int | None = None
        if self._animated:
            try:
                self._loop_ms = loop_ms(path.read_bytes())
            except OSError:
                self._loop_ms = None
        self._target = QSize()
        self._ratio = 1.0
        self._frames: list[tuple[QPixmap, int]] = []  # pixmap, delay before the next
        self._cached_bytes = 0
        self._complete = False  # every frame is in _frames
        self._streaming = False  # over budget: decode every loop
        self._stream: QImageReader | None = None
        self._index = 0
        self._current = QPixmap()
        self._delay = DEFAULT_DELAY_MS
        self._running = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)

    @property
    def ok(self) -> bool:
        """False if the file could not be read as a picture."""
        return self._ok

    @property
    def animated(self) -> bool:
        return self._animated

    @property
    def loop_ms(self) -> int | None:
        """One loop's length in milliseconds; None for a still, or a file it cannot tell."""
        return self._loop_ms

    @property
    def picture_size(self) -> QSize:
        """The picture's own size, in pixels."""
        return QSize(self._picture)

    @property
    def frame_index(self) -> int:
        return self._index

    @property
    def cached_frames(self) -> int:
        return len(self._frames)

    @property
    def complete(self) -> bool:
        return self._complete

    def is_playing(self) -> bool:
        return self._running and self._timer.isActive()

    def pixmap(self) -> QPixmap:
        return self._current

    def set_target(self, size: QSize, ratio: float = 1.0) -> None:
        """Decode at ``size`` logical pixels on a screen of ``ratio`` device pixels each.
        The same size again changes nothing."""
        device = QSize(max(1, round(size.width() * ratio)), max(1, round(size.height() * ratio)))
        if not self._ok or (device == self._target and ratio == self._ratio):
            return
        self._target = device
        self._ratio = ratio
        self._frames.clear()
        self._cached_bytes = 0
        self._complete = False
        self._streaming = False
        self._restart_stream()
        self.changed.emit()
        if self._running:
            self._timer.start(self._delay)

    def close(self) -> None:
        """Stop and let go of the file (Windows will not delete a file that is open)."""
        self._running = False
        self._timer.stop()
        self._stream = None

    # Playable

    def set_running(self, running: bool) -> None:
        """Play or pause, keeping the current frame. No effect on a still."""
        if not self._animated or running == self._running:
            return
        self._running = running
        if running and not self._target.isEmpty():
            self._timer.start(self._delay)
        else:
            self._timer.stop()

    def show_first_frame(self) -> None:
        """Stop on the first frame."""
        self._running = False
        self._timer.stop()
        if self._index == 0 or self._target.isEmpty():
            return
        if self._complete:
            self._index = 0
            self._current, self._delay = self._frames[0]
        else:
            self._restart_stream()
        self.changed.emit()

    # Decoding

    def _restart_stream(self) -> None:
        """Back to frame 0, read anew; frames past the first not yet all kept are let go
        (they are kept again in order as the loop plays)."""
        self._stream = _reader(self._path, self._target)
        frame = self._read()
        if frame is None:  # cannot happen for a file read before, unless it changed
            self._ok = False
            self._current = QPixmap()
            return
        if not self._frames:
            self._keep(frame)
        else:
            del self._frames[1:]
            self._cached_bytes = self._bytes(self._frames[0][0])
        self._index = 0
        self._current, self._delay = frame

    def _read(self) -> tuple[QPixmap, int] | None:
        stream = self._stream
        if stream is None:
            return None
        image = stream.read()
        if image.isNull():
            return None
        image.setDevicePixelRatio(self._ratio)
        return QPixmap.fromImage(image), _delay(stream.nextImageDelay())

    @staticmethod
    def _bytes(pixmap: QPixmap) -> int:
        return pixmap.width() * pixmap.height() * 4

    def _keep(self, frame: tuple[QPixmap, int]) -> None:
        if self._streaming:
            return
        size = self._bytes(frame[0])
        if self._cached_bytes + size > CACHE_BUDGET and self._frames:
            self._streaming = True  # too big to keep: decode as it plays from now on
            del self._frames[1:]
            self._cached_bytes = self._bytes(self._frames[0][0])
            return
        self._frames.append(frame)
        self._cached_bytes += size

    @Slot()
    def _advance(self) -> None:
        if not self._running:
            return
        looped = False
        if self._complete:
            self._index = (self._index + 1) % len(self._frames)
            self._current, self._delay = self._frames[self._index]
            looped = self._index == 0
        else:
            frame = self._read()
            if frame is None:  # the end of a loop
                if not self._streaming and len(self._frames) == 1:
                    self._animated = self._running = False  # one frame after all: a still
                    self._stream = None
                    self._complete = True
                    return
                if not self._streaming:
                    self._complete = True
                    self._stream = None
                    self._index = 0
                    self._current, self._delay = self._frames[0]
                else:
                    self._restart_stream()
                looped = True
            else:
                self._index += 1
                if self._index == len(self._frames):
                    self._keep(frame)
                self._current, self._delay = frame
        self.changed.emit()
        self._timer.start(self._delay)
        if looped:
            self.loop_ended.emit()  # last: a listener may stop it or play another picture
