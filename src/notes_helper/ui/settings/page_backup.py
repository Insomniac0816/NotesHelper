"""The backups in Settings > Storage.

Storage holds backups (task 5.4, ``docs/design/Settings — Backup.svg``): Back up now (to a
zip the student names), Restore (after a warning; the app then restarts to swap it in), and
automatic backups: Off, Daily or Weekly into a chosen folder, keeping the last N. The work
runs in ``BackupManager``'s worker.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Final

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QPushButton,
    QVBoxLayout,
)

from notes_helper.core.dates import moment_text
from notes_helper.db.backup import BackupError, Schedule, backup_file_name, read_manifest
from notes_helper.ui.overlay import (
    ConfirmPopup,
    popup_open,
    show_popup,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.backup import BackupManager, Job, parse_time
from notes_helper.ui.settings.controls import (
    SegmentedControl,
)
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps

NO_FOLDER_TEXT: Final = "None chosen"
BACKUP_NOW_TEXT: Final = (
    "Save everything in one zip: notebooks, notes, pictures, kept originals, covers, wallpapers "
    "and settings."
)
RESTORE_TEXT: Final = "Replace everything in this library with a backup. The app restarts."
RESTORE_TITLE: Final = "Replace your library with this backup?"
RESTORE_MESSAGE: Final = (
    "Everything in the app now (every notebook, note, picture and setting) is replaced by "
    "the backup made {date}. Anything since then is lost. The app restarts to finish."
)
SCHEDULE_TEXT: Final = "Back up the whole library into a folder of your choice."
KEEP_TEXT: Final = "Older automatic backups in the folder are deleted. Other files stay."
NEVER_TEXT: Final = "Never"
BACKING_UP_TEXT: Final = "Backing up…"
CHECKING_TEXT: Final = "Checking the backup…"
SAVED_TEXT: Final = "Saved to {path}"
BACKUP_FOLDER_MISSING: Final = "Folder missing — no backups until it is back"
CHOOSE_BACKUP_FOLDER_TITLE: Final = "Choose the backup folder"
SAVE_BACKUP_TITLE: Final = "Save a backup"
OPEN_BACKUP_TITLE: Final = "Restore from a backup"
ZIP_FILTER: Final = "Backups (*.zip)"
KEEP_COUNTS: Final = (3, 5, 10, 20, 50)


class BackupPart(Page):
    """Back up now, Restore, and the automatic backups."""

    def __init__(self, kit: PageKit, backups: BackupManager | None) -> None:
        super().__init__(kit)
        self._backups = backups

    def build(self, layout: QVBoxLayout) -> Steps:
        backup = self.kit.section(layout, "Backup", titled=False)
        self.backup_now_button = QPushButton("Back up…")
        self.backup_now_button.setObjectName("backupNow")
        self.backup_now_button.clicked.connect(self.back_up_now)
        self.backup_now_row = self.kit.row(
            backup, "Back up now", BACKUP_NOW_TEXT, self.backup_now_button
        )
        self.restore_button = QPushButton("Restore…")
        self.restore_button.setObjectName("restoreBackup")
        self.restore_button.clicked.connect(self.choose_restore)
        self.restore_row = self.kit.row(
            backup, "Restore from a backup", RESTORE_TEXT, self.restore_button
        )
        yield
        automatic = self.kit.section(layout, "Automatic backups")
        self.schedule_control = SegmentedControl(
            [(s.value, s.value.capitalize()) for s in Schedule], "Automatic backups"
        )
        self.schedule_control.changed.connect(self._pick_schedule)
        self.kit.controls[store.BACKUP_SCHEDULE.key] = self.schedule_control
        self.kit.row(automatic, "Back up", control=self.schedule_control, found_by=SCHEDULE_TEXT)
        self.backup_choose_button = QPushButton("Choose…")
        self.backup_choose_button.setAccessibleName(CHOOSE_BACKUP_FOLDER_TITLE)
        self.backup_choose_button.clicked.connect(self.choose_backup_folder)
        self.backup_folder_row = self.kit.row(
            automatic, "Folder", NO_FOLDER_TEXT, self.backup_choose_button
        )
        self.keep_row = self.kit.row(
            automatic,
            "Keep",
            KEEP_TEXT,
            self.kit.combo(
                store.BACKUP_KEEP,
                [(n, f"The last {n}") for n in KEEP_COUNTS],
                "Backups to keep",
            ),
        )
        self.last_backup_row = self.kit.row(automatic, "Last backup", NEVER_TEXT)
        self.kit.refreshers.append(self._show_backups)
        if self._backups is not None:
            self._backups.started.connect(self._on_backup_started)
            self._backups.finished.connect(self._on_backup_finished)

    def _show_backups(self) -> None:
        """The automatic backup rows: the schedule, the folder (or a warning when it is
        gone), and when the last one worked, or why it failed."""
        prefs = self.prefs
        schedule = prefs.get(store.BACKUP_SCHEDULE)
        self.schedule_control.set_value(schedule.value)
        folder = prefs.get(store.BACKUP_FOLDER)
        on = schedule is not Schedule.OFF
        missing = bool(folder) and not Path(folder).is_dir()
        text = f"{folder}\n{BACKUP_FOLDER_MISSING}" if missing and on else folder
        self.kit.set_description(
            self.backup_folder_row, text or NO_FOLDER_TEXT, warning=missing and on
        )
        self.keep_row.setEnabled(on)
        manager = self._backups
        if manager is not None and manager.job is Job.AUTOMATIC:
            self.kit.set_description(self.last_backup_row, BACKING_UP_TEXT)
            return
        last = parse_time(prefs.get(store.LAST_BACKUP))
        when = moment_text(last) if last is not None else NEVER_TEXT
        error = prefs.get(store.BACKUP_ERROR)
        self.kit.set_description(
            self.last_backup_row, f"{when}\n{error}" if error else when, warning=bool(error)
        )

    @property
    def backup_busy(self) -> bool:
        return self._backups is not None and self._backups.busy

    def _show_busy(self) -> None:
        busy = self.backup_busy
        self.backup_now_button.setEnabled(not busy)
        self.restore_button.setEnabled(not busy)

    def _pick_schedule(self, value: str) -> None:
        """Daily or Weekly with no folder chosen opens the folder picker first;
        cancelling it leaves automatic backups off."""
        schedule = Schedule(value)
        unset = not self.prefs.get(store.BACKUP_FOLDER)
        if schedule is not Schedule.OFF and unset and not self.choose_backup_folder():
            self._show_backups()  # back to what is set
            return
        self.prefs.set(store.BACKUP_SCHEDULE, schedule)

    @Slot()
    def choose_backup_folder(self) -> bool:
        """Ask for the backup folder; False if the picker was cancelled."""
        start = self.prefs.get(store.BACKUP_FOLDER)
        folder = self._ask_backup_folder(
            start if start and Path(start).is_dir() else str(Path.home())
        )
        if folder:
            self.prefs.set(store.BACKUP_FOLDER, folder)
        return bool(folder)

    def _ask_backup_folder(self, start: str) -> str:
        return QFileDialog.getExistingDirectory(self.screen, CHOOSE_BACKUP_FOLDER_TITLE, start)

    @Slot()
    def back_up_now(self) -> bool:
        """Ask where to save a backup, then make it in the worker. False if cancelled or
        another backup runs."""
        manager = self._backups
        if manager is None or manager.busy:
            return False
        folder = self.prefs.get(store.BACKUP_FOLDER)
        start = Path(folder) if folder and Path(folder).is_dir() else Path.home()
        chosen = self._ask_save_path(str(start / backup_file_name(datetime.now())))
        if not chosen:
            return False
        target = Path(chosen)
        if target.suffix.lower() != ".zip":
            target = target.with_name(target.name + ".zip")
        return manager.back_up_to(target)

    def _ask_save_path(self, start: str) -> str:
        path, _filter = QFileDialog.getSaveFileName(
            self.screen, SAVE_BACKUP_TITLE, start, ZIP_FILTER
        )
        return path

    @Slot()
    def choose_restore(self) -> ConfirmPopup | None:
        """Ask for a backup zip and, after a warning that names its date, check it in the
        worker. A zip that is not a backup, or is too new, is refused here at once."""
        manager = self._backups
        if manager is None or manager.busy or popup_open(self.screen):
            return None
        chosen = self._ask_backup_file(str(Path.home()))
        if not chosen:
            return None
        path = Path(chosen)
        try:
            manifest = read_manifest(path)
        except BackupError as error:
            self.kit.set_description(self.restore_row, str(error), warning=True)
            return None
        made = parse_time(manifest.created_at.replace("Z", "+00:00"))
        date = f"on {moment_text(made)}" if made else "earlier"
        popup = ConfirmPopup(RESTORE_TITLE, RESTORE_MESSAGE.format(date=date), "Replace")
        popup.setObjectName("restorePopup")
        popup.accepted.connect(lambda: manager.check_restore(path))
        show_popup(self.screen, popup)
        return popup

    def _ask_backup_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(
            self.screen, OPEN_BACKUP_TITLE, start, ZIP_FILTER
        )
        return path

    @Slot(str)
    def _on_backup_started(self, job: str) -> None:
        self._show_busy()
        if job == Job.MANUAL:
            self.kit.set_description(self.backup_now_row, BACKING_UP_TEXT)
        elif job == Job.RESTORE:
            self.kit.set_description(self.restore_row, CHECKING_TEXT)
        else:
            self._show_backups()

    @Slot(str, bool, str)
    def _on_backup_finished(self, job: str, ok: bool, message: str) -> None:
        self._show_busy()
        if job == Job.MANUAL:
            text = SAVED_TEXT.format(path=message) if ok else message or BACKUP_NOW_TEXT
            self.kit.set_description(self.backup_now_row, text, warning=not ok and bool(message))
        elif job == Job.RESTORE:
            if not ok:
                self.kit.set_description(
                    self.restore_row, message or RESTORE_TEXT, warning=bool(message)
                )
        else:
            self._show_backups()
