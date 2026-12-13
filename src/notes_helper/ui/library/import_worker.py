"""Run a PDF import off the UI thread and report it with signals."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, Signal, Slot

from notes_helper.db import Repository, connect
from notes_helper.importer.pipeline import (
    ImportCancelledError,
    ImportOutcome,
    ImportProgress,
    PdfImportError,
    import_pdf,
)

UNEXPECTED_MESSAGE = "Something went wrong while importing this PDF: {error}"


class ImportFunction(Protocol):
    def __call__(
        self,
        pdf_path: Path,
        repo: Repository,
        notebook: int | str,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ImportOutcome: ...


@dataclass(frozen=True)
class ImportJob:
    pdf_path: Path
    notebook: int | str  # an existing notebook's id, or the name of a new one
    db_path: Path
    library_dir: Path


class ImportWorker(QObject):
    """Imports one PDF when ``run()`` is called on its thread.

    It opens its own database connection there. Exactly one of ``succeeded``, ``failed``
    or ``cancelled`` is emitted, then ``done``.
    """

    progressed = Signal(str, int, int)  # stage, done, total (see pipeline.Stage)
    succeeded = Signal(object)  # ImportOutcome
    failed = Signal(str)  # a message for the student
    cancelled = Signal()
    done = Signal()

    def __init__(self, job: ImportJob, import_fn: ImportFunction = import_pdf) -> None:
        super().__init__()
        self._job = job
        self._import = import_fn
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Ask the import to stop. Safe to call from any thread; it stops at the next page
        or node, and rolls back what it did."""
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    @Slot()
    def run(self) -> None:
        try:
            conn = connect(self._job.db_path)
            try:
                outcome = self._import(
                    self._job.pdf_path,
                    Repository(conn),
                    self._job.notebook,
                    self._job.library_dir,
                    progress=self.progressed.emit,
                    is_cancelled=self._cancel.is_set,
                )
            finally:
                conn.close()
        except ImportCancelledError:
            self.cancelled.emit()
        except PdfImportError as error:
            self.failed.emit(str(error))
        except Exception as error:  # report it rather than end the thread silently
            self.failed.emit(UNEXPECTED_MESSAGE.format(error=error))
        else:
            self.succeeded.emit(outcome)
        finally:
            self.done.emit()
