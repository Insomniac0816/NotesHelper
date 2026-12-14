"""The pages of a note's kept PDF, drawn on a worker thread (task 5.8).

pdfium is not thread-safe, so one worker thread owns its own handle on the PDF (a
``PageImages``, keyed by page and scale) and every call into pdfium holds
``importer.render.PDFIUM_LOCK``. The UI thread asks for drawings with ``request()`` and is
told with ``drawn``, so paging and zooming never freeze the note being edited.

Requests are numbered: a drawing that is no longer the newest one asked for is skipped,
so paging fast through a long PDF draws only the page the student stops on. Each request
can also name pages to draw next (the neighbours), once the asked-for page is done.

``PdfPages`` keeps the latest drawing of the last few pages on the UI thread, so a page
shows at once, scaled, while its sharp drawing is made.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable
from enum import StrEnum
from pathlib import Path
from typing import Final

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QImage

from notes_helper.ui.page_view import PageImages, scale_key

WORKER_CACHE: Final = 16  # drawings the worker keeps, by page and scale
SHOWN_CACHE: Final = 16  # pages whose latest drawing the UI thread keeps (a strip shows a few)


class Load(StrEnum):
    CLOSED = "closed"  # no PDF asked for
    LOADING = "loading"
    READY = "ready"
    FAILED = "failed"  # missing, or pdfium cannot read it


class _Latest:
    """The newest request, written by the UI thread and read by the worker (a plain int
    is read and written whole under the GIL)."""

    def __init__(self) -> None:
        self.ticket = 0


class _Drawer(QObject):
    """Lives on the worker thread and owns the PDF there."""

    opened = Signal(int, object)  # generation, page sizes in points
    failed = Signal(int)  # generation
    drawn = Signal(int, int, float, object)  # generation, page, scale, QImage

    def __init__(self, latest: _Latest) -> None:
        super().__init__()
        self._latest = latest
        self._pages: PageImages | None = None
        self._generation = 0

    @Slot(int, str)
    def open(self, generation: int, path: str) -> None:
        self.close()
        pages = PageImages(Path(path), cached=WORKER_CACHE)
        sizes = pages.page_sizes()
        if not sizes:
            pages.close()
            self.failed.emit(generation)
            return
        self._pages, self._generation = pages, generation
        self.opened.emit(generation, sizes)

    @Slot(int, int, float, int)
    def draw(self, generation: int, page: int, scale: float, ticket: int) -> None:
        if self._pages is None or generation != self._generation:
            return
        if ticket < self._latest.ticket:
            return  # a newer request is waiting behind this one
        image = self._pages.image(page, scale)
        if image is not None:
            self.drawn.emit(generation, page, scale_key(scale), image)

    @Slot()
    def close(self) -> None:
        if self._pages is not None:
            self._pages.close()
            self._pages = None


def _stop(thread: QThread) -> None:
    try:
        if thread.isRunning():
            thread.quit()
            thread.wait()
    except RuntimeError:  # already deleted (the app quitting): nothing left to stop
        pass


class PdfPages(QObject):
    """One PDF at a time, opened with ``open()``; ``opened`` or ``failed`` follows, then
    ``drawn(page)`` for each drawing asked for. Call ``shutdown()`` when done (the owner's
    close also does it)."""

    opened = Signal(int)  # page count
    failed = Signal()
    drawn = Signal(int)  # page

    _open_requested = Signal(int, str)
    _draw_requested = Signal(int, int, float, int)
    _close_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._latest = _Latest()
        self._thread: QThread | None = None
        self._drawer: _Drawer | None = None
        self._generation = 0
        self._load = Load.CLOSED
        self._path: Path | None = None
        self._sizes: list[tuple[float, float]] = []
        self._shown: OrderedDict[int, tuple[float, QImage]] = OrderedDict()
        self._asked: set[tuple[int, float]] = set()  # asked for and not drawn yet

    # The worker thread

    def _start(self) -> None:
        if self._thread is not None:
            return
        thread = QThread()  # no parent: it outlives this object until it has stopped
        thread.setObjectName("pdfPagesThread")
        drawer = _Drawer(self._latest)
        drawer.moveToThread(thread)
        self._open_requested.connect(drawer.open)
        self._draw_requested.connect(drawer.draw)
        # Blocking: once close() returns the file is let go of (Windows can delete it).
        self._close_requested.connect(drawer.close, Qt.ConnectionType.BlockingQueuedConnection)
        drawer.opened.connect(self._on_opened)
        drawer.failed.connect(self._on_failed)
        drawer.drawn.connect(self._on_drawn)
        # Let go of the PDF on the worker thread itself, as it ends.
        thread.finished.connect(drawer.close, Qt.ConnectionType.DirectConnection)
        thread.start()
        self._thread, self._drawer = thread, drawer
        # However this object goes (its owner deleted, the app quitting), the thread
        # stops first: Qt aborts if a running QThread is destroyed.
        self.destroyed.connect(lambda: _stop(thread))
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)

    def shutdown(self) -> None:
        """Stop the worker thread, closing the PDF. ``open()`` starts it again.

        The thread stops first: it closes the PDF itself as it ends. Only then is the
        drawer let go of, so pdfium is never freed on this thread while the worker draws."""
        if self._thread is not None:
            _stop(self._thread)
        self._thread, self._drawer = None, None
        self._generation += 1
        self._load, self._path, self._sizes = Load.CLOSED, None, []
        self._shown.clear()
        self._asked.clear()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    # The PDF

    @property
    def load(self) -> Load:
        return self._load

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    def page_size(self, page: int) -> tuple[float, float] | None:
        """Page ``page`` (from 1) in points, once the PDF has opened."""
        return self._sizes[page - 1] if 1 <= page <= len(self._sizes) else None

    def open(self, path: Path | None) -> None:
        """Show ``path`` from now on (None: no PDF). A missing file fails at once; one
        pdfium cannot read fails once the worker has tried."""
        if path == self._path and self._load in (Load.LOADING, Load.READY):
            return
        self._generation += 1
        self._path = path
        self._sizes = []
        self._shown.clear()
        self._asked.clear()
        if path is None:
            self._load = Load.CLOSED
            if self._thread is not None:
                self._close_requested.emit()
            return
        if not path.is_file():
            self._load = Load.FAILED
            if self._thread is not None:
                self._close_requested.emit()
            self.failed.emit()
            return
        self._start()
        self._load = Load.LOADING
        self._open_requested.emit(self._generation, str(path))

    def close(self) -> None:
        """Let go of the PDF now: the file can be deleted once this returns."""
        self.open(None)

    # Drawings

    def request(self, page: int, scale: float, then: Iterable[int] = ()) -> None:
        """Draw ``page`` at ``scale`` pixels per point, unless that drawing is here
        already; then the pages in ``then``, at the same scale. Earlier requests still
        waiting are dropped."""
        if self._load is not Load.READY:
            return
        scale = scale_key(scale)
        self._latest.ticket += 1
        ticket = self._latest.ticket
        self._asked.clear()
        for number in (page, *then):
            if not 1 <= number <= len(self._sizes) or self.drawing_at(number, scale):
                continue
            self._asked.add((number, scale))
            self._draw_requested.emit(self._generation, number, scale, ticket)

    def waiting(self) -> bool:
        """True while a drawing asked for has not arrived (for tests)."""
        return bool(self._asked)

    def drawing(self, page: int) -> tuple[float, QImage] | None:
        """The latest drawing of ``page`` and its scale, sharp or not."""
        return self._shown.get(page)

    def drawing_at(self, page: int, scale: float) -> QImage | None:
        found = self._shown.get(page)
        return found[1] if found is not None and found[0] == scale_key(scale) else None

    @Slot(int, object)
    def _on_opened(self, generation: int, sizes: object) -> None:
        if generation != self._generation or not isinstance(sizes, list):
            return
        self._sizes = [(float(w), float(h)) for w, h in sizes]
        self._load = Load.READY
        self.opened.emit(len(self._sizes))

    @Slot(int)
    def _on_failed(self, generation: int) -> None:
        if generation != self._generation:
            return
        self._load = Load.FAILED
        self.failed.emit()

    @Slot(int, int, float, object)
    def _on_drawn(self, generation: int, page: int, scale: float, image: object) -> None:
        if generation != self._generation or not isinstance(image, QImage):
            return
        self._asked.discard((page, scale))
        self._shown[page] = (scale, image)
        self._shown.move_to_end(page)
        while len(self._shown) > SHOWN_CACHE:
            self._shown.popitem(last=False)
        self.drawn.emit(page)
