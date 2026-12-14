"""Backups in the running app (task 5.4): ``BackupManager`` runs them, and the restore
check, on a worker thread (``db.backup`` does the work), and starts an automatic backup
when one is due.

An automatic backup is due when the schedule is Daily or Weekly, a folder is chosen, and
the last one that worked is a day or a week old (``db.backup.backup_due``). The manager
looks at start, every hour, and when the schedule or folder changes. Only one job runs at
a time; a due backup waits for the next look while another runs.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Final

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from notes_helper.db.backup import (
    BackupCancelledError,
    BackupError,
    Manifest,
    backup_due,
    create_backup,
    run_automatic_backup,
    stage_restore,
)
from notes_helper.importer.pipeline import ImportProgress
from notes_helper.ui.library.import_worker import Errors, Task, WorkerRunner
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

CHECK_EVERY_MS: Final = 60 * 60 * 1000
FIRST_CHECK_MS: Final = 5 * 1000  # after start, once the window is up
BACKUP_ERRORS: Final = Errors(
    expected=(BackupError,),
    cancelled=(BackupCancelledError,),
    unexpected="Something went wrong with the backup: {error}",
)


class Job(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"
    RESTORE = "restore"  # checking a zip before a restore


def parse_time(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


class BackupManager(QObject):
    """``started(job)`` and ``finished(job, ok, message)`` frame every job. A manual
    backup's message is the zip's path; a failure's is for the student. ``restore_ready``
    follows a restore check that passed: the app must restart to swap it in."""

    started = Signal(str)
    finished = Signal(str, bool, str)
    restore_ready = Signal(object)  # the backup's Manifest

    def __init__(
        self,
        prefs: AppSettings,
        library_dir: Path,
        parent: QObject | None = None,
        *,
        app_version: str = "",
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__(parent)
        self._prefs = prefs
        self._library_dir = library_dir
        self._app_version = app_version
        self._clock = clock
        self._job: Job | None = None
        self._runner = WorkerRunner(self, errors=BACKUP_ERRORS)
        self._runner.succeeded.connect(self._on_succeeded)
        self._runner.failed.connect(self._on_failed)
        self._runner.cancelled.connect(self._on_cancelled)
        self._runner.finished.connect(self._on_runner_finished)
        self._result: tuple[bool, str] | None = None
        self._manifest: Manifest | None = None  # of a restore check that passed
        self.timer = QTimer(self)
        self.timer.setInterval(CHECK_EVERY_MS)
        self.timer.timeout.connect(self.check_due)
        prefs.changed.connect(self._on_setting)

    @property
    def library_dir(self) -> Path:
        return self._library_dir

    @property
    def busy(self) -> bool:
        return self._job is not None

    @property
    def job(self) -> Job | None:
        return self._job

    def start(self, first_check_ms: int = FIRST_CHECK_MS) -> None:
        """Look for a due backup soon, then every hour."""
        self.timer.start()
        QTimer.singleShot(first_check_ms, self, self.check_due)

    def shutdown(self) -> None:
        """Stop a running job (a part-written zip or staged restore is removed) and wait."""
        self.timer.stop()
        self._runner.shutdown()

    # Automatic backups

    def is_due(self) -> bool:
        folder = self._prefs.get(store.BACKUP_FOLDER)
        if not folder:
            return False  # off until the student picks a folder
        last = parse_time(self._prefs.get(store.LAST_BACKUP))
        return backup_due(self._prefs.get(store.BACKUP_SCHEDULE), last, self._clock())

    @Slot()
    def check_due(self) -> bool:
        """Start an automatic backup if one is due and nothing else runs. True if started."""
        if self.busy or not self.is_due():
            return False
        folder = Path(self._prefs.get(store.BACKUP_FOLDER))
        keep = self._prefs.get(store.BACKUP_KEEP)
        library, version, moment = self._library_dir, self._app_version, self._clock()

        def task(_progress: ImportProgress, cancelled: Callable[[], bool]) -> object:
            return run_automatic_backup(
                library,
                folder,
                keep,
                app_version=version,
                now=moment,
                is_cancelled=cancelled,
            )

        self._run(Job.AUTOMATIC, task)
        return True

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in (store.BACKUP_SCHEDULE.key, store.BACKUP_FOLDER.key):
            self.check_due()

    # Manual backup and restore

    def back_up_to(self, target: Path) -> bool:
        """Back up now into the zip at ``target``. False if another job runs."""
        if self.busy:
            return False
        library, version = self._library_dir, self._app_version

        def task(_progress: ImportProgress, cancelled: Callable[[], bool]) -> object:
            return create_backup(library, target, app_version=version, is_cancelled=cancelled)

        self._run(Job.MANUAL, task)
        return True

    def check_restore(self, zip_path: Path) -> bool:
        """Unpack and check the backup at ``zip_path``, ready for a restart to swap it in.
        False if another job runs."""
        if self.busy:
            return False
        library = self._library_dir

        def task(_progress: ImportProgress, cancelled: Callable[[], bool]) -> object:
            return stage_restore(zip_path, library, is_cancelled=cancelled)

        self._run(Job.RESTORE, task)
        return True

    # Running

    def _run(self, job: Job, task: Task) -> None:
        settings = self._prefs.qsettings
        if settings is not None:
            settings.sync()  # settings.ini on disk as it is now, for the zip
        self._job, self._result, self._manifest = job, None, None
        self._runner.start(task)
        self.started.emit(job.value)

    @Slot(object)
    def _on_succeeded(self, result: object) -> None:
        if self._job is Job.AUTOMATIC:
            self._prefs.set(store.LAST_BACKUP, self._clock().isoformat(timespec="seconds"))
            self._prefs.set(store.BACKUP_ERROR, "")
        self._result = (True, str(result) if isinstance(result, Path) else "")
        self._manifest = result if isinstance(result, Manifest) else None

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        if self._job is Job.AUTOMATIC:
            self._prefs.set(store.BACKUP_ERROR, message)
        self._result = (False, message)

    @Slot()
    def _on_cancelled(self) -> None:
        self._result = (False, "")

    @Slot()
    def _on_runner_finished(self) -> None:
        job, result = self._job, self._result or (False, "")
        self._job = None
        if job is None:
            return
        manifest, self._manifest = self._manifest, None
        self.finished.emit(job.value, *result)
        if job is Job.RESTORE and result[0] and manifest is not None:
            self.restore_ready.emit(manifest)
