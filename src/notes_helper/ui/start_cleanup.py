"""The clean-up at each start, off the UI thread: unused files (task 9.2), and what has been in
the bin for its time (task 10.2)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from notes_helper.core.bin import bin_cutoff
from notes_helper.db import Repository, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import delete_expired
from notes_helper.error_log import ErrorLog
from notes_helper.importer.pipeline import ImportProgress
from notes_helper.ui.library.import_worker import WorkerRunner


class StartCleanup(QObject):
    """Make it just before the window shows: only what is unused then can go. ``start`` it once
    the window is up; ``finished`` comes at the end, whatever happened. ``shutdown`` before the
    app ends. ``bin_days``: how long the bin keeps things, 0 for ever; ``notes_gone`` has the ids
    of the notes and boards then deleted for good.

    An error only goes to ``log``: the student did nothing, and the next start tries again."""

    finished = Signal()
    notes_gone = Signal(object)  # set[int]

    def __init__(
        self,
        db_path: Path,
        library_dir: Path,
        log: ErrorLog,
        parent: QObject | None = None,
        *,
        bin_days: int = 0,
    ) -> None:
        super().__init__(parent)
        self._log = log
        self._library_dir = library_dir
        self._cutoff = bin_cutoff(bin_days)
        self._runner = WorkerRunner(self)
        self._runner.finished.connect(self.finished)
        self._repo: Repository | None = None
        self._leftovers: Leftovers | None = None
        try:
            self._repo = Repository(connect(db_path, any_thread=True))
            self._leftovers = Leftovers(self._repo, library_dir)
        except Exception:
            self._note_error()

    def start(self) -> None:
        self._runner.start(self._task)

    def shutdown(self) -> None:
        """Stop, and wait for it: what is left goes at the next start."""
        self._runner.shutdown()
        if self._repo is not None:
            self._repo.close()  # already closed, unless it never started

    def _task(self, _progress: ImportProgress, stopped: Callable[[], bool]) -> object:
        try:
            found = self._leftovers.remove(stopped) if self._leftovers is not None else []
            self._empty_bin(stopped)
            return found
        except Exception:
            self._note_error()
            return []
        finally:
            if self._repo is not None:
                self._repo.close()

    def _empty_bin(self, stopped: Callable[[], bool]) -> None:
        if self._repo is None or self._cutoff is None:
            return
        gone = delete_expired(
            self._repo, self._library_dir, self._cutoff, stopped=stopped, failed=self._write_down
        )
        if gone:
            self.notes_gone.emit(gone)

    def _write_down(self, error: Exception) -> None:
        self._log.write(type(error), error, error.__traceback__)

    def _note_error(self) -> None:
        kind, error, trace = sys.exc_info()
        if kind is not None:
            self._log.write(kind, error, trace)
