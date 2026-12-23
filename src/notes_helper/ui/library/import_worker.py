"""Run the steps of a PDF import off the UI thread and report them with signals.

Reading the PDF (``read_pdf``) and saving the reviewed draft (``save_draft``) are each one
``Task``; with no review, ``import_task`` does both in one. ``WorkerRunner`` runs one task
at a time on its own thread. Backups (task 5.4) run on it too, with their own errors
(``Errors``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from notes_helper.db import Repository, connect
from notes_helper.importer.pipeline import (
    ImportCancelledError,
    ImportDraft,
    ImportOutcome,
    ImportProgress,
    PdfImportError,
    read_pdf,
    save_draft,
)

UNEXPECTED_MESSAGE = "Something went wrong while importing this PDF: {error}"


@dataclass(frozen=True)
class Errors:
    """How a worker reports what its task raised: ``expected`` errors carry a message for
    the student; ``cancelled`` ones mean it stopped when asked; anything else is reported
    with ``unexpected`` (which has an ``{error}`` field)."""

    expected: tuple[type[BaseException], ...] = (PdfImportError,)
    cancelled: tuple[type[BaseException], ...] = (ImportCancelledError,)
    unexpected: str = UNEXPECTED_MESSAGE


IMPORT_ERRORS = Errors()

Task = Callable[[ImportProgress, Callable[[], bool]], object]
"""``task(progress, is_cancelled)``: runs on the worker thread and returns the result."""


@dataclass(frozen=True)
class PendingImport:
    """A PDF read into a draft, waiting for the student's review."""

    draft: ImportDraft
    notebook: int | str  # an existing notebook's id, or the name of a new one
    notebook_name: str
    # In a batch (task 7.11): this is file ``position`` of the ``count`` read for review.
    position: int = 1
    count: int = 1

    @property
    def in_batch(self) -> bool:
        return self.count > 1


class ReadFunction(Protocol):
    def __call__(
        self,
        pdf_path: Path,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        keep: Collection[str] = (),
    ) -> ImportDraft: ...


class SaveFunction(Protocol):
    def __call__(
        self,
        draft: ImportDraft,
        repo: Repository,
        notebook: int | str,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ImportOutcome: ...


def read_task(
    pdf_path: Path,
    library_dir: Path,
    read_fn: ReadFunction = read_pdf,
    keep: Collection[str] = (),
) -> Task:
    """Read ``pdf_path`` into an ``ImportDraft``. ``keep``: the removal reasons whose
    items stay in the note (see ``read_pdf``)."""
    kept = frozenset(keep)

    def run(progress: ImportProgress, is_cancelled: Callable[[], bool]) -> object:
        draft = read_fn(
            pdf_path, library_dir, progress=progress, is_cancelled=is_cancelled, keep=kept
        )
        if is_cancelled():  # cancelled just as reading ended: keep nothing
            draft.discard()
            raise ImportCancelledError()
        return draft

    return run


def save_task(
    draft: ImportDraft,
    notebook: int | str,
    db_path: Path,
    library_dir: Path,
    save_fn: SaveFunction = save_draft,
) -> Task:
    """Save ``draft`` into ``notebook``, over a database connection of the worker's own."""

    def run(progress: ImportProgress, is_cancelled: Callable[[], bool]) -> object:
        conn = connect(db_path)
        try:
            return save_fn(
                draft,
                Repository(conn),
                notebook,
                library_dir,
                progress=progress,
                is_cancelled=is_cancelled,
            )
        finally:
            conn.close()

    return run


def import_task(
    pdf_path: Path,
    notebook: int | str,
    db_path: Path,
    library_dir: Path,
    read_fn: ReadFunction = read_pdf,
    save_fn: SaveFunction = save_draft,
    keep: Collection[str] = (),
) -> Task:
    """Read ``pdf_path`` and save it into ``notebook`` with no review between. Whether it
    is saved or not, no draft is left behind."""
    read = read_task(pdf_path, library_dir, read_fn, keep)

    def run(progress: ImportProgress, is_cancelled: Callable[[], bool]) -> object:
        draft = read(progress, is_cancelled)
        assert isinstance(draft, ImportDraft)
        try:
            return save_task(draft, notebook, db_path, library_dir, save_fn)(progress, is_cancelled)
        finally:
            draft.discard()

    return run


class ImportWorker(QObject):
    """Runs one task when ``run()`` is called on its thread. Exactly one of ``succeeded``,
    ``failed`` or ``cancelled`` is emitted, then ``done``."""

    progressed = Signal(str, int, int)  # stage, done, total (see pipeline.Stage)
    succeeded = Signal(object)  # what the task returned
    failed = Signal(str)  # a message for the student
    cancelled = Signal()
    done = Signal()

    def __init__(self, task: Task, errors: Errors = IMPORT_ERRORS) -> None:
        super().__init__()
        self._task = task
        self._errors = errors
        self._cancel = threading.Event()
        self.result: object = None  # what the task returned, once it has

    def cancel(self) -> None:
        """Ask the task to stop. Safe to call from any thread; it stops at the next page
        or node, and rolls back what it did."""
        self._cancel.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    @Slot()
    def run(self) -> None:
        errors = self._errors
        try:
            result = self._task(self.progressed.emit, self._cancel.is_set)
        except errors.cancelled:
            self.cancelled.emit()
        except errors.expected as error:
            self.failed.emit(str(error))
        except Exception as error:  # report it rather than end the thread silently
            self.failed.emit(errors.unexpected.format(error=error))
        else:
            self.result = result
            self.succeeded.emit(result)
        finally:
            self.done.emit()


class WorkerRunner(QObject):
    """Runs one ``Task`` at a time on its own thread and passes its signals on, queued onto
    the UI thread. ``finished`` comes last, once the thread has ended.

    Call ``shutdown()`` before the owner goes away: it cancels the task and waits for the
    thread. A result that was never delivered then (the window closed as the task ended)
    is handed to ``abandon``, so a draft's files can be deleted.
    """

    progressed = Signal(str, int, int)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    finished = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        abandon: Callable[[object], None] | None = None,
        errors: Errors = IMPORT_ERRORS,
    ) -> None:
        super().__init__(parent)
        self._abandon = abandon
        self._errors = errors
        self._thread: QThread | None = None
        self._worker: ImportWorker | None = None
        self._delivered = False

    @property
    def busy(self) -> bool:
        return self._thread is not None

    @property
    def cancel_requested(self) -> bool:
        return self._worker is not None and self._worker.cancel_requested

    def start(self, task: Task) -> None:
        if self.busy:
            raise RuntimeError("A task is already running")
        thread = QThread(self)
        worker = ImportWorker(task, self._errors)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progressed.connect(self.progressed)
        worker.succeeded.connect(self._on_succeeded)
        worker.failed.connect(self.failed)
        worker.cancelled.connect(self.cancelled)
        # Direct: quit() is thread-safe, and shutdown() blocks the UI thread in wait().
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(self._on_thread_finished)
        self._thread, self._worker, self._delivered = thread, worker, False
        thread.start()

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()

    def shutdown(self) -> None:
        """Cancel the task, wait for its thread, and abandon an undelivered result."""
        worker, thread = self._worker, self._thread
        if worker is None or thread is None:
            return
        worker.cancel()
        thread.wait()
        if not self._delivered and worker.result is not None and self._abandon is not None:
            self._abandon(worker.result)
        self._delivered = True  # a queued delivery after this must not use it

    @Slot(object)
    def _on_succeeded(self, result: object) -> None:
        if self._delivered:
            return
        self._delivered = True
        self.succeeded.emit(result)

    @Slot()
    def _on_thread_finished(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        if self._thread is not None:
            self._thread.deleteLater()
        self._thread = self._worker = None
        self.finished.emit()
