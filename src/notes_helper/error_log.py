"""The error log (task 9.1): a small text file, ``errors.log`` in the data folder, that keeps
each unexpected error with its time, the app's version and the traceback. No Qt.

A crash that stops the whole app at once (memory damaged inside a library) leaves no Python
error. ``watch_crashes`` has Python write where each thread was into ``crash.txt``, and the next
start moves that into the log (task 9.20).

It stays on the student's computer: nothing sends it, and a backup leaves it out. A traceback
can hold file names, so Settings > About says to look through it before sharing it.
"""

from __future__ import annotations

import contextlib
import faulthandler
import os
import re
import threading
import time
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Final

ERROR_LOG_NAME: Final = "errors.log"
CRASH_FILE_NAME: Final = "crash.txt"  # there while the app runs; gone once it ends normally
SIZE_LIMIT: Final = 256 * 1024  # bytes: past it the oldest errors go
REPEAT_PAUSE: Final = 60.0  # s: an error that comes again at once (drawing) is written once
_ENTRY: Final = re.compile(rb"(?m)^(?=--- \d{4}-\d\d-\d\dT)")


_running: ErrorLog | None = None  # the running app's log
_noted: set[str] = set()


def use_log(log: ErrorLog | None) -> None:
    """Send what ``note_once`` is given to ``log`` from now on."""
    global _running
    _running = log
    _noted.clear()


def note_once(what: str, error: Exception) -> None:
    """Write down an error the app deals with itself, such as a page that cannot be drawn: once
    in a run for each ``what`` (task 9.17). Nothing with no app running (tests, tools)."""
    if _running is None or what in _noted:
        return
    _noted.add(what)
    _running.write(type(error), error, error.__traceback__)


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
        self._crash_file: BinaryIO | None = None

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
            with contextlib.suppress(OSError):  # a full disk or a locked file: the app goes on
                self._append_error(text.encode("utf-8", "replace"), datetime.now(), self._version)

    def watch_crashes(self) -> None:
        """Move what a crash in an earlier run left into the log, then watch this run. Only for
        the one running copy: a second one would take the first one's file."""
        path = self.path.with_name(CRASH_FILE_NAME)
        with contextlib.suppress(OSError):
            if path.is_file():
                version, _, trace = path.read_bytes().partition(b"\n")
                if trace.strip():  # empty: the computer went off, or the app was ended
                    at = datetime.fromtimestamp(path.stat().st_mtime)
                    with self._lock:
                        self._append_error(
                            b"The app stopped (a crash).\n" + trace,
                            at,
                            version.decode("utf-8", "replace").strip(),
                        )
                path.unlink()
            # Kept open: at a crash it is too late to open a file.
            file = path.open("wb", buffering=0)
            file.write(f"{self._version}\n".encode())
            faulthandler.enable(file)
            self._crash_file = file

    def stop_watching(self) -> None:
        """The app ends normally: nothing in the file was a crash. (On Windows it can hold an
        error the system raised and dealt with itself.)"""
        if self._crash_file is None:
            return
        faulthandler.disable()
        self._crash_file.close()
        self._crash_file = None
        with contextlib.suppress(OSError):
            self.path.with_name(CRASH_FILE_NAME).unlink()

    def _append_error(self, body: bytes, at: datetime, version: str) -> None:
        when = at.astimezone().isoformat(timespec="seconds")
        head = f"--- {when}  Notes Helper {version}\n".encode()
        most = self._limit // 4  # one error never fills the file; its end says the most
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
