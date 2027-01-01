"""Backups in the app (task 5.4): Settings > Storage, automatic backups in the worker,
and a restore through a restart."""

from __future__ import annotations

import threading
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

import notes_helper.ui.settings.backup as backup_module
from notes_helper.app import SETTINGS_NAME, relaunch_command, restore_at_start
from notes_helper.db import Repository, connect
from notes_helper.db.backup import (
    DATABASE,
    STAGING,
    Manifest,
    RestoreResult,
    Schedule,
    backups_in,
    create_backup,
    restore_pending,
    run_automatic_backup,
)
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import RESTORED_TITLE, MainWindow
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.settings import store
from notes_helper.ui.settings.backup import BackupManager, Job
from notes_helper.ui.settings.page_backup import BACKUP_FOLDER_MISSING, NEVER_TEXT, NO_FOLDER_TEXT
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme.tokens import DARK
from notes_helper.ui.themed import apply_theme

WAIT_MS = 15_000


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@dataclass
class App:
    repo: Repository
    folder: Path
    prefs: AppSettings
    window: MainWindow

    @property
    def settings(self) -> SettingsScreen:
        screen = self.window.settings_screen
        assert screen is not None
        return screen

    @property
    def backups(self) -> BackupManager:
        assert self.window.backups is not None
        return self.window.backups


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


def _window(qtbot: QtBot, folder: Path) -> App:
    folder.mkdir(parents=True, exist_ok=True)
    db_path = folder / DATABASE
    conn = connect(db_path)
    repo = Repository(conn)
    settings = QSettings(str(folder / SETTINGS_NAME), QSettings.Format.IniFormat)
    prefs = AppSettings(settings)
    window = MainWindow(
        ImportScreen(repo, db_path, folder, prefs=prefs),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
        prefs=prefs,
    )
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    return App(repo, folder, prefs, window)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    made = _window(qtbot, tmp_path / "lib")
    made.repo.create_notebook("Physics")
    yield made
    made.backups.shutdown()


def _wait(qtbot: QtBot, manager: BackupManager) -> tuple[str, bool, str]:
    with qtbot.waitSignal(manager.finished, timeout=WAIT_MS) as blocker:
        pass
    assert blocker.args is not None
    job, ok, message = blocker.args
    return str(job), bool(ok), str(message)


def _popups(app: App) -> list[PopupOverlay]:
    return [p for p in app.window.findChildren(PopupOverlay) if not p._closing]


# Settings > Storage


def test_the_storage_page_offers_backup_and_restore(app: App) -> None:
    screen = app.settings
    titles = [row.title_label.text() for row in screen.rows("storage")]
    for title in ("Back up now", "Restore from a backup", "Back up", "Folder", "Keep"):
        assert title in titles
    assert screen.storage.backup.schedule_control.value == Schedule.OFF  # off by default
    assert screen.storage.backup.backup_folder_row.description_label.text() == NO_FOLDER_TEXT
    assert screen.storage.backup.last_backup_row.description_label.text() == NEVER_TEXT
    assert not screen.storage.backup.keep_row.isEnabled()  # nothing to keep while off


def test_automatic_backups_stay_off_until_a_folder_is_picked(
    qtbot: QtBot, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = app.settings
    monkeypatch.setattr(screen.storage.backup, "_ask_backup_folder", lambda _start: "")
    screen.storage.backup.schedule_control.button(Schedule.DAILY).click()  # picker cancelled
    assert app.prefs.get(store.BACKUP_SCHEDULE) is Schedule.OFF
    assert screen.storage.backup.schedule_control.value == Schedule.OFF
    assert not app.backups.busy

    folder = tmp_path / "backups"
    folder.mkdir()
    monkeypatch.setattr(screen.storage.backup, "_ask_backup_folder", lambda _start: str(folder))
    screen.storage.backup.schedule_control.button(Schedule.WEEKLY).click()
    assert app.prefs.get(store.BACKUP_SCHEDULE) is Schedule.WEEKLY
    assert app.backups.job is Job.AUTOMATIC  # due at once: never backed up
    job, ok, _message = _wait(qtbot, app.backups)
    assert (job, ok) == (Job.AUTOMATIC, True)
    [made] = backups_in(folder)
    assert zipfile.ZipFile(made).testzip() is None
    assert app.prefs.get(store.LAST_BACKUP) and not app.prefs.get(store.BACKUP_ERROR)
    assert screen.storage.backup.last_backup_row.description_label.text() != NEVER_TEXT
    assert screen.storage.backup.keep_row.isEnabled()
    assert str(folder) in screen.storage.backup.backup_folder_row.description_label.text()


def test_an_automatic_backup_runs_when_due_and_keeps_the_last_n(
    qtbot: QtBot, tmp_path: Path
) -> None:
    library = tmp_path / "lib"
    library.mkdir()
    connect(library / DATABASE).close()
    folder = tmp_path / "backups"
    folder.mkdir()
    prefs = AppSettings()
    prefs.set(store.BACKUP_FOLDER, str(folder))
    prefs.set(store.BACKUP_KEEP, 3)
    clock = Clock(datetime(2026, 12, 1, 8, 0))
    manager = BackupManager(prefs, library, clock=clock)
    try:
        assert not manager.check_due()  # off
        prefs.set(store.BACKUP_SCHEDULE, Schedule.DAILY)  # looks again at once
        assert _wait(qtbot, manager)[1]
        for _day in range(5):
            clock.now += timedelta(hours=23)
            assert not manager.check_due()  # not a day yet
            clock.now += timedelta(hours=1)
            assert manager.check_due()
            assert _wait(qtbot, manager)[1]
        names = [p.name for p in backups_in(folder)]
        assert len(names) == 3
        assert names[-1] == "Notes Helper backup 2026-12-06 080000.zip"
        assert prefs.get(store.LAST_BACKUP) == "2026-12-06T08:00:00"
    finally:
        manager.shutdown()


def test_backups_run_off_the_ui_thread(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[threading.Thread] = []
    real = run_automatic_backup

    def spy(*args: object, **kwargs: object) -> Path:
        threads.append(threading.current_thread())
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(backup_module, "run_automatic_backup", spy)
    library = tmp_path / "lib"
    library.mkdir()
    connect(library / DATABASE).close()
    (tmp_path / "backups").mkdir()
    prefs = AppSettings()
    prefs.set(store.BACKUP_FOLDER, str(tmp_path / "backups"))
    manager = BackupManager(prefs, library)
    try:
        prefs.set(store.BACKUP_SCHEDULE, Schedule.WEEKLY)
        assert _wait(qtbot, manager)[1]
    finally:
        manager.shutdown()
    assert threads and threads[0] is not threading.main_thread()


def test_a_failed_automatic_backup_says_why(qtbot: QtBot, app: App, tmp_path: Path) -> None:
    folder = tmp_path / "usb"
    folder.mkdir()
    app.prefs.set(store.BACKUP_FOLDER, str(folder))
    folder.rmdir()  # the drive was unplugged
    app.prefs.set(store.BACKUP_SCHEDULE, Schedule.DAILY)
    job, ok, message = _wait(qtbot, app.backups)
    assert (job, ok) == (Job.AUTOMATIC, False) and "can't be found" in message
    assert app.prefs.get(store.BACKUP_ERROR) == message and not app.prefs.get(store.LAST_BACKUP)
    screen = app.settings
    screen.refresh()
    assert BACKUP_FOLDER_MISSING in screen.storage.backup.backup_folder_row.description_label.text()
    label = screen.storage.backup.last_backup_row.description_label
    assert message in label.text() and label.property("warning") is True


def test_back_up_now_saves_a_zip(
    qtbot: QtBot, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = app.settings
    target = tmp_path / "my backup"  # no .zip: it is added
    asked: list[str] = []

    def ask(start: str) -> str:
        asked.append(start)
        return str(target)

    monkeypatch.setattr(screen.storage.backup, "_ask_save_path", ask)
    assert screen.storage.backup.back_up_now()
    assert asked[0].endswith(".zip") and "Notes Helper backup" in asked[0]
    assert not screen.storage.backup.backup_now_button.isEnabled()  # one job at a time
    job, ok, message = _wait(qtbot, app.backups)
    assert (job, ok) == (Job.MANUAL, True) and message.endswith("my backup.zip")
    assert zipfile.is_zipfile(tmp_path / "my backup.zip")
    assert "Saved to" in screen.storage.backup.backup_now_row.description_label.text()
    assert screen.storage.backup.backup_now_button.isEnabled()
    assert not app.prefs.get(store.LAST_BACKUP)  # a manual backup is not an automatic one


# Restore


def test_a_file_that_is_not_a_backup_is_refused_at_once(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    junk = tmp_path / "notes.zip"
    junk.write_bytes(b"not a zip")
    screen = app.settings
    monkeypatch.setattr(screen.storage.backup, "_ask_backup_file", lambda _start: str(junk))
    assert screen.storage.backup.choose_restore() is None
    label = screen.storage.backup.restore_row.description_label
    assert "not a Notes Helper backup" in label.text() and label.property("warning") is True
    assert not _popups(app) and not restore_pending(app.folder)


def test_a_damaged_backup_is_refused_after_the_check(
    qtbot: QtBot, app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = create_backup(app.folder, tmp_path / "b.zip")
    with zipfile.ZipFile(made, "a") as archive:
        archive.writestr("run.exe", "x")
    screen = app.settings
    monkeypatch.setattr(screen.storage.backup, "_ask_backup_file", lambda _start: str(made))
    popup = screen.storage.backup.choose_restore()
    assert popup is not None
    popup.accept()
    job, ok, message = _wait(qtbot, app.backups)
    assert (job, ok) == (Job.RESTORE, False) and "unexpected file" in message
    assert message in screen.storage.backup.restore_row.description_label.text()
    assert app.window.isVisible() and not restore_pending(app.folder)
    assert not (app.folder / STAGING).exists()


def test_restore_restarts_and_swaps_the_backup_in(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _window(qtbot, tmp_path / "lib")
    app.repo.create_notebook("In the backup")
    app.prefs.set(store.THEME, store.Theme.LIGHT)
    settings = app.prefs.qsettings
    assert settings is not None
    settings.sync()  # as the manager does before each backup
    made = create_backup(app.folder, tmp_path / "b.zip")  # with the backup's own settings
    app.repo.create_notebook("Made later")
    app.prefs.set(store.THEME, store.Theme.DARK)
    here = tmp_path / "here"
    here.mkdir()
    app.prefs.set(store.BACKUP_FOLDER, str(here))  # this computer's: kept

    screen = app.settings
    monkeypatch.setattr(screen.storage.backup, "_ask_backup_file", lambda _start: str(made))
    popup = screen.storage.backup.choose_restore()
    assert popup is not None
    assert "replaced" in popup.message_label.text() and "made on" in popup.message_label.text()
    with qtbot.waitSignal(app.window.restart_requested, timeout=WAIT_MS):
        popup.accept()
    qtbot.waitUntil(lambda: not app.window.isVisible(), timeout=WAIT_MS)
    assert restore_pending(app.folder)
    settings.sync()
    app.repo._conn.close()  # as app.run does when the window closes

    result = restore_at_start(app.folder)  # the next start
    assert result is not None and result.restored is not None
    conn = connect(app.folder / DATABASE)
    try:
        names = [b.name for b in Repository(conn).list_notebooks()]
    finally:
        conn.close()
    assert names == ["In the backup"]
    restored = AppSettings(QSettings(str(app.folder / SETTINGS_NAME), QSettings.Format.IniFormat))
    assert restored.get(store.THEME) is store.Theme.LIGHT  # from the backup
    assert restored.get(store.BACKUP_FOLDER) == str(here)  # kept from this computer
    assert restore_at_start(app.folder) is None  # nothing waits any more


def test_the_restore_result_is_shown_after_the_restart(app: App) -> None:
    popup = app.window.show_restore_result(RestoreResult(error="It went wrong."))
    assert popup is not None and popup.message_label.text() == "It went wrong."
    assert not popup.cancel_button.isVisible()
    popup.accept()


def test_a_restore_that_worked_says_so(app: App) -> None:
    popup = app.window.show_restore_result(RestoreResult(restored=Manifest(1, 6, "", "")))
    assert popup is not None
    texts = [label.text() for label in popup.findChildren(QLabel)]
    assert RESTORED_TITLE in texts
    popup.accept()


def test_relaunch_command_runs_the_package() -> None:
    program, arguments = relaunch_command(["C:/app/__main__.py", "--flag"])
    assert arguments == ["-m", "notes_helper", "--flag"]
    assert Path(program).name.lower().startswith("python")
