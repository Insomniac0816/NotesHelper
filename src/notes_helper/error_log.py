"""The error log (task 9.1): a small text file, ``errors.log`` in the data folder, that keeps
each unexpected error with its time, the app's version and the traceback. No Qt.

It stays on the student's computer: nothing sends it, and a backup leaves it out. A traceback
can hold file names, so Settings > About says to look through it before sharing it.
"""

from __future__ import annotations

import contextlib
import os
import re
import threading
import time
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Final

ERROR_LOG_NAME: Final = "errors.log"
SIZE_LIMIT: Final = 256 * 1024  # bytes: past it the oldest errors go
REPEAT_PAUSE: Final = 60.0  # s: an error that comes again at once (drawing) is written once
_ENTRY: Final = re.compile(rb"(?m)^(?=--- \d{4}-\d\d-\d\dT)")


class ErrorLog:
    """Writes errors to ``path``. Any thread may call ``write``, and it never raises for a
    file that cannot be written. ``clock``: the time in seconds (tests pass their own)."""

    def __init__(
        self,
        path: Path,
        version: str,
        *,
        limit: int = SIZE_LIMIT,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.path = path
        self._version, self._limit, self._clock = version, limit, clock
        self._lock = threading.Lock()
        self._last = ""  # the error written last, and when
        self._last_at = 0.0

    def write(
        self,
        kind: type[BaseException],
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        text = "".join(traceback.format_exception(kind, error, trace))
        with self._lock:
            now = self._clock()
            if text == self._last and now - self._last_at < REPEAT_PAUSE:
                return
            self._last, self._last_at = text, now
            when = datetime.now().astimezone().isoformat(timespec="seconds")
            head = f"--- {when}  Notes Helper {self._version}\n".encode()
            body = text.encode("utf-8", "replace")
            most = self._limit // 4  # one error never fills the file; its end says the most
            with contextlib.suppress(OSError):  # a full disk or a locked file: the app goes on
                self._append(head + body[-most:].rstrip() + b"\n\n")

    def _append(self, entry: bytes) -> None:
        size = self.path.stat().st_size if self.path.is_file() else 0
        if size + len(entry) <= self._limit:
            with self.path.open("ab") as file:
                file.write(entry)
            return
        kept: list[bytes] = [entry]  # the newest, up to half the limit
        room = self._limit // 2 - len(entry)
        for old in reversed(_ENTRY.split(self.path.read_bytes())):
            room -= len(old)
            if room < 0:
                break
            kept.append(old)
        partial = self.path.with_name(self.path.name + ".part")
        partial.write_bytes(b"".join(reversed(kept)))
        os.replace(partial, self.path)
