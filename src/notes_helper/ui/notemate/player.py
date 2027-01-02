"""Plays the notemate's picture at the size it is shown (task 8.20).

Each frame is decoded once, already scaled to the shown size, and kept, so later loops
cost nothing but a paint. The first loop decodes as it plays, so a long GIF starts at
once. A picture too big to keep (over ``CACHE_BUDGET`` bytes at that size) is decoded as
it plays on every loop instead. A new size starts the cache again.

Only a picture's very first frame is decoded on the UI thread. The others are read ahead,
one at a time, by a few threads all players share (``_Stream``): a big picture takes some
10 ms a frame, and Settings plays a whole pack's at once, which froze it (task 9.14). A
frame that is not ready when it is due shows as soon as it is, so a picture may play slower
in its first loop but never holds up the app.

Opening a big picture is slow too (up to 0.1 s, before any frame), so Settings has its
previews opened by ``open_picture``: on a thread of their own, one file at a time, each
with its first frame at the preview's size. Opening thirteen on the UI thread froze the app
for over half a second just after its start, while Settings was being prepared.

``FramePlayer`` is a ``Playable`` (``ui.animation``): a ``PlaybackGate`` runs it only
while it is on screen and the app is in front (on the notebook screen, through the
notemate's ``NotemateSource``). ``loop_ended`` fires each time a loop has played to its
end, and ``loop_ms`` is a loop's length, the sum of the frame delays (task 8.21).
"""

from __future__ import annotations

import weakref
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Final

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QImageReader, QPixmap
from shiboken6 import isValid

from notes_helper.core.notemate_idle import loop_ms

CACHE_BUDGET: Final = 64 * 1024 * 1024  # bytes of decoded frames kept
MIN_DELAY_MS: Final = 20
DEFAULT_DELAY_MS: Final = 100  # for frames that ask for none, as browsers do
DECODERS: Final = 2  # threads for every player together: the rest of the computer stays free

Decoded = tuple[QImage, int]  # a frame, and its delay before the next


def _reader(path: Path, size: QSize | None = None) -> QImageReader:
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    if size is not None and not size.isEmpty():
        reader.setScaledSize(size)
    return reader


def _delay(ms: int) -> int:
    return DEFAULT_DELAY_MS if ms <= 10 else max(ms, MIN_DELAY_MS)


def _device(size: QSize, ratio: float) -> QSize:
    """``size`` logical pixels in device pixels, at least one each way."""
    return QSize(max(1, round(size.width() * ratio)), max(1, round(size.height() * ratio)))


@dataclass(frozen=True)
class Opened:
    """What a picture's file holds: its own size, whether it plays, the length of a loop, and
    its first frame, in device pixels (None: it cannot be read)."""

    picture: QSize
    animated: bool
    loop_ms: int | None
    first: Decoded | None
    ratio: float = 1.0


def _look(path: Path, box: QSize | None = None, ratio: float = 1.0) -> Opened:
    """Open the picture at ``path``, its first frame at its own size, or fitted into ``box``
    logical pixels."""
    probe = _reader(path)
    picture = probe.size()
    animated = probe.supportsAnimation() and probe.imageCount() != 1
    if box is not None and not picture.isEmpty():
        fitted = picture.scaled(box, Qt.AspectRatioMode.KeepAspectRatio)
        probe.setScaledSize(_device(fitted, ratio))
    image = probe.read() if path.is_file() else QImage()
    if image.isNull():
        return Opened(picture, False, None, None, ratio)
    first = image, _delay(probe.nextImageDelay())
    if picture.isEmpty():
        picture = image.size()
    loop: int | None = None
    if animated:  # a one-frame GIF or WebP plays as a still
        animated = probe.canRead()
    if animated:
        try:
            loop = loop_ms(path.read_bytes())
        except OSError:
            loop = None
    return Opened(picture, animated, loop, first, ratio)


class Opening:
    """A picture being opened on a thread (``open_picture``). ``close`` it when it is no longer
    wanted: nothing comes back then, and its file is let go."""

    def __init__(
        self, path: Path, box: QSize, ratio: float, done: Callable[[Opened], None]
    ) -> None:
        self._path = path
        self._box = QSize(box)
        self._ratio = ratio
        self._done = weakref.WeakMethod(done)
        self._lock = Lock()
        self._closed = False

    def look(self) -> Opened | None:  # on a thread
        with self._lock:
            if self._closed or self._done() is None:
                return None
            return _look(self._path, self._box, self._ratio)

    def deliver(self, opened: Opened) -> None:
        done = self._done()
        if done is not None and not self._closed and isValid(getattr(done, "__self__", None)):
            done(opened)

    def close(self) -> None:
        """Waits for the file, if it is being read right now."""
        with self._lock:
            self._closed = True


class _Stream:
    """One picture file read frame by frame, by the UI thread or a decoder thread, one at a
    time. ``skip`` frames are passed over first (ones already kept)."""

    def __init__(self, player: FramePlayer, path: Path, size: QSize, skip: int = 0) -> None:
        self.player = weakref.ref(player)
        self._path = path
        self._size = QSize(size)
        self._skip = skip
        self._lock = Lock()
        self._reader: QImageReader | None = None
        self._closed = False

    def read(self) -> Decoded | None:
        """The next frame; None at the end of the file, or once closed."""
        with self._lock:
            if self._closed:
                return None
            if self._reader is None:
                self._reader = _reader(self._path, self._size)
            while self._skip:
                self._skip -= 1
                if self._reader.read().isNull():
                    return None
            image = self._reader.read()
            if image.isNull():
                return None
            return image, _delay(self._reader.nextImageDelay())

    def close(self) -> None:
        """Let go of the file, after the frame being read, if any."""
        with self._lock:
            self._closed = True
            self._reader = None


class _Decoder(QObject):
    """The threads that read frames ahead. A frame comes back on the UI thread, to the
    player that asked for it, unless it has moved on to another stream since."""

    _decoded = Signal(object, object)  # a _Stream, its frame or None
    _opened = Signal(object, object)  # an Opening, what it found or None

    def __init__(self) -> None:
        super().__init__()
        self._pool = ThreadPoolExecutor(DECODERS, thread_name_prefix="notemate")
        self._decoded.connect(self._deliver, Qt.ConnectionType.QueuedConnection)
        # Its own thread: a notemate on screen goes on playing meanwhile.
        self._opener = ThreadPoolExecutor(1, thread_name_prefix="notemate-open")
        self._opened.connect(self._deliver_opened, Qt.ConnectionType.QueuedConnection)

    def ask(self, stream: _Stream) -> None:
        self._pool.submit(self._read, stream)

    def _read(self, stream: _Stream) -> None:  # on a decoder thread
        frame: Decoded | None = None
        try:
            frame = stream.read()
        finally:
            self._decoded.emit(stream, frame)  # always: the player waits for an answer

    @Slot(object, object)
    def _deliver(self, stream: _Stream, frame: Decoded | None) -> None:
        player = stream.player()
        if player is not None and isValid(player):
            player.frame_arrived(stream, frame)

    def open(self, opening: Opening) -> None:
        self._opener.submit(self._open, opening)

    def _open(self, opening: Opening) -> None:  # on the opening thread
        opened: Opened | None = Opened(QSize(), False, None, None)
        try:
            opened = opening.look()
        finally:
            self._opened.emit(opening, opened)

    @Slot(object, object)
    def _deliver_opened(self, opening: Opening, opened: Opened | None) -> None:
        if opened is not None:
            opening.deliver(opened)


_shared: _Decoder | None = None


def _decoder() -> _Decoder:
    global _shared
    if _shared is None:
        _shared = _Decoder()
    return _shared


def open_picture(path: Path, box: QSize, ratio: float, done: Callable[[Opened], None]) -> Opening:
    """Open the picture at ``path`` on a thread, its first frame fitted into ``box`` logical
    pixels. ``done``, a method of a ``QObject``, gets it on the UI thread, for
    ``FramePlayer(path, opened=...)``, unless the object has gone by then."""
    opening = Opening(path, box, ratio, done)
    _decoder().open(opening)
    return opening


class FramePlayer(QObject):
    """``changed`` fires when the frame to show changes, ``loop_ended`` after the last
    frame of a loop has played (frame 0 shows again). With ``opened`` (``open_picture``) it
    reads nothing here, and has the size the first frame was decoded at."""

    changed = Signal()
    loop_ended = Signal()

    def __init__(
        self, path: Path, parent: QObject | None = None, *, opened: Opened | None = None
    ) -> None:
        super().__init__(parent)
        self._path = path
        found = _look(path) if opened is None else opened
        self._picture = QSize(found.picture)
        self._ok = found.first is not None
        self._animated = found.animated
        self._loop_ms = found.loop_ms
        self._target = QSize()
        self._ratio = 1.0
        self._frames: list[tuple[QPixmap, int]] = []  # pixmap, delay before the next
        self._cached_bytes = 0
        self._complete = False  # every frame is in _frames
        self._streaming = False  # over budget: decode every loop
        self._stream: _Stream | None = None
        self._asked = False  # a decoder thread is reading the next frame
        self._ready: tuple[Decoded | None] | None = None  # it has come (None: the end)
        self._due = False  # it is time for the next frame, which has not come yet
        self._index = 0
        self._current = QPixmap()
        self._delay = DEFAULT_DELAY_MS
        self._running = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)
        if opened is not None and opened.first is not None:
            self._target = opened.first[0].size()
            self._ratio = opened.ratio
            self._keep(self._frame(opened.first))
            self._restart_stream()  # its file is opened again only once it plays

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
        return self._running and (self._timer.isActive() or self._due)

    def pixmap(self) -> QPixmap:
        return self._current

    def set_target(self, size: QSize, ratio: float = 1.0) -> None:
        """Decode at ``size`` logical pixels on a screen of ``ratio`` device pixels each.
        The same size again changes nothing."""
        device = _device(size, ratio)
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
            self._read_ahead()

    def close(self) -> None:
        """Stop and let go of the file (Windows will not delete a file that is open)."""
        self._running = False
        self._timer.stop()
        self._drop_stream()

    # Playable

    def set_running(self, running: bool) -> None:
        """Play or pause, keeping the current frame. No effect on a still."""
        if not self._animated or running == self._running:
            return
        self._running = running
        self._due = False
        if running and not self._target.isEmpty():
            self._timer.start(self._delay)
            self._read_ahead()
        else:
            self._timer.stop()

    def show_first_frame(self) -> None:
        """Stop on the first frame."""
        self._running = False
        self._due = False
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

    def _drop_stream(self) -> None:
        if self._stream is not None:
            self._stream.close()
        self._stream = None
        self._asked = False
        self._ready = None
        self._due = False

    def _restart_stream(self) -> None:
        """Back to frame 0; frames past the first not yet all kept are let go (they are
        kept again in order as the loop plays). Frame 0 is read here only if it is not
        kept yet."""
        self._drop_stream()
        self._stream = _Stream(self, self._path, self._target, skip=min(len(self._frames), 1))
        if self._frames:
            del self._frames[1:]
            self._cached_bytes = self._bytes(self._frames[0][0])
        else:
            first = self._stream.read()
            if first is None:  # cannot happen for a file read before, unless it changed
                self._ok = False
                self._current = QPixmap()
                return
            self._keep(self._frame(first))
        self._index = 0
        self._current, self._delay = self._frames[0]

    def _frame(self, decoded: Decoded) -> tuple[QPixmap, int]:
        image, delay = decoded
        image.setDevicePixelRatio(self._ratio)
        return QPixmap.fromImage(image), delay

    def _read_ahead(self) -> None:
        """Have the next frame read, unless it is kept, has come or is being read."""
        if self._stream is None or self._complete or self._asked or self._ready is not None:
            return
        self._asked = True
        _decoder().ask(self._stream)

    def frame_arrived(self, stream: _Stream, frame: Decoded | None) -> None:
        """The frame asked for (None: the loop's end); shown now if it is already due."""
        if stream is not self._stream:  # from before a new size, or the start again
            return
        self._asked = False
        self._ready = (frame,)
        if self._due:
            self._due = False
            self._advance()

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
        elif self._ready is None:  # not decoded yet: it shows when it comes
            self._due = True
            self._read_ahead()
            return
        else:
            decoded = self._ready[0]
            self._ready = None
            if decoded is None:  # the end of a loop
                if not self._streaming and len(self._frames) == 1:
                    self._animated = self._running = False  # one frame after all: a still
                    self._drop_stream()
                    self._complete = True
                    return
                if not self._streaming:
                    self._complete = True
                    self._drop_stream()
                    self._index = 0
                    self._current, self._delay = self._frames[0]
                else:
                    self._restart_stream()
                looped = True
            else:
                frame = self._frame(decoded)
                self._index += 1
                if self._index == len(self._frames):
                    self._keep(frame)
                self._current, self._delay = frame
        self.changed.emit()
        self._timer.start(self._delay)
        self._read_ahead()
        if looped:
            self.loop_ended.emit()  # last: a listener may stop it or play another picture
