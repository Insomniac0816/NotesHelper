"""Write an import's pictures to PNG files on background threads. Must not import Qt.

Turning a picture into a PNG file (reordering its colours, compressing, writing) was most of
the time an import took (task 5.5, ``docs/performance.md``). Only the decode needs PDFium,
which runs one call at a time; the rest is plain Python and ``zlib``, which lets other
threads run while it compresses. So the importer decodes a picture, hands the pixels to an
``ImageWriter`` and goes on with the next page while the file is written.

At most ``max_pending`` pictures wait or are being written at once, so a PDF full of large
pictures does not hold all of their pixels in memory: ``submit()`` waits for a free slot.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Final

MAX_WORKERS: Final = 4


class ImageWriter:
    """Writes files in the background. ``finish()`` waits for them all and raises the first
    error; ``abort()`` drops those not started yet. Call one of them when done; both are
    safe to call again. ``paths`` lists every file asked for, written or not, for cleanup."""

    def __init__(self, workers: int | None = None, max_pending: int | None = None) -> None:
        count = workers or min(MAX_WORKERS, os.cpu_count() or 1)
        self._pool = ThreadPoolExecutor(max_workers=count, thread_name_prefix="import-png")
        self._slots = threading.BoundedSemaphore(max_pending or 2 * count)
        self._futures: list[Future[None]] = []
        self._paths: list[Path] = []
        self._asked: set[Path] = set()
        self._error: BaseException | None = None

    @property
    def paths(self) -> list[Path]:
        return list(self._paths)

    def __contains__(self, path: object) -> bool:
        return path in self._asked

    def submit(self, path: Path, make: Callable[[], bytes]) -> None:
        """Write ``make()`` to ``path`` in the background. Raises at once if an earlier
        file already failed, so a full disk stops the import early."""
        self._raise_error()
        self._asked.add(path)
        self._paths.append(path)
        self._slots.acquire()
        try:
            future = self._pool.submit(_write, path, make)
        except BaseException:
            self._slots.release()
            raise
        future.add_done_callback(self._done)
        self._futures.append(future)

    def finish(self) -> None:
        """Wait until every file is written. Raises the first error, if any."""
        try:
            for future in self._futures:
                future.result()
        finally:
            self._pool.shutdown(wait=True)

    def abort(self) -> None:
        """Drop the files not started and wait for those being written, so none appears
        after this returns (the caller can then delete ``paths``)."""
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _done(self, future: Future[None]) -> None:
        if not future.cancelled() and self._error is None:
            self._error = future.exception()
        self._slots.release()  # after the error is kept, so the next submit sees it

    def _raise_error(self) -> None:
        if self._error is not None:
            raise self._error


def _write(path: Path, make: Callable[[], bytes]) -> None:
    path.write_bytes(make())
