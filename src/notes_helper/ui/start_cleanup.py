"""The clean-up of unused files at each start, off the UI thread (task 9.2)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from notes_helper.db import Repository, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.error_log import ErrorLog
from notes_helper.importer.pipeline import ImportProgress
from notes_helper.ui.library.import_worker import WorkerRunner


class StartCleanup(QObject):
    """Make it just before the window shows: only what is unused then can go. ``start`` it once
    the window is up; ``finished`` comes at the end, whatever happened. ``shutdown`` before the
    app ends.

    An error only goes to ``log``: the student did nothing, and the next start tries again."""

    finished = Signal()

    def __init__(
        self, db_path: Path, library_dir: Path, log: ErrorLog, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._log = log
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
            return self._leftovers.remove(stopped) if self._leftovers is not None else []
        except Exception:
            self._note_error()
            return []
        finally:
            if self._repo is not None:
                self._repo.close()

    def _note_error(self) -> None:
        kind, error, trace = sys.exc_info()
        if kind is not None:
            self._log.write(kind, error, trace)
