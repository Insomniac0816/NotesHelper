"""Application bootstrap."""

from __future__ import annotations

import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from PySide6.QtCore import QProcess, QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QWidget

from notes_helper.core.theme_styles import StyleName, set_imported_styles, style_of
from notes_helper.db import Repository, connect
from notes_helper.db.backup import RestoreResult, apply_pending_restore
from notes_helper.db.themes import Loaded, ThemeStore
from notes_helper.error_log import ERROR_LOG_NAME, ErrorLog
from notes_helper.single_instance import SingleInstance
from notes_helper.ui import icons, shortcuts
from notes_helper.ui.error_report import ErrorReporter
from notes_helper.ui.help.guide_notebook import reset_guide
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import APP_TITLE, MainWindow
from notes_helper.ui.note_font import load_fallback_fonts
from notes_helper.ui.reader.pdf_copy import remove_old_copies
from notes_helper.ui.settings import store
from notes_helper.ui.settings.page_about import app_version
from notes_helper.ui.settings.store import AppSettings, keep_local_values, local_values
from notes_helper.ui.start_cleanup import StartCleanup
from notes_helper.ui.text_formats import load_maths_fonts
from notes_helper.ui.themed import apply_theme

__all__ = [
    "app_icon",
    "apply_theme",
    "bring_to_front",
    "library_dir",
    "run",
    "set_fallback_icon",
]

DATABASE_NAME = "library.db"
SETTINGS_NAME = "settings.ini"


def library_dir() -> Path:
    """The folder holding the database, kept PDFs and images (the OS app-data folder).
    Needs the application name set first."""
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def restore_at_start(folder: Path) -> RestoreResult | None:
    """Swap in a restore checked before the last restart (task 5.4), before anything opens
    the database or the settings. This computer's own settings (backup and export
    folders) are kept, not the backup's. None when no restore was waiting."""
    settings_path = folder / SETTINGS_NAME
    with tempfile.TemporaryDirectory(prefix="notes-helper-settings-") as temp:
        # A copy, read under another name: QSettings caches a file by its path.
        kept = Path(temp) / SETTINGS_NAME

        def keep_settings() -> None:
            if settings_path.is_file():
                shutil.copyfile(settings_path, kept)

        result = apply_pending_restore(folder, before_swap=keep_settings)
        if result is not None and result.restored is not None:
            local = local_values(QSettings(str(kept), QSettings.Format.IniFormat))
            keep_local_values(settings_path, local)
    return result


def load_styles(folder: Path, prefs: AppSettings) -> Loaded:
    """Task 7.19: make the imported styles in ``folder`` known. If the style in use is one
    that failed to load (or is gone), the Style setting goes back to Default."""
    loaded = ThemeStore(folder).load()
    set_imported_styles(loaded.styles)
    chosen = prefs.get(store.STYLE)
    if style_of(chosen).name != chosen:
        prefs.set(store.STYLE, StyleName.DEFAULT)
    return loaded


def relaunch_command(argv: Sequence[str] | None = None) -> tuple[str, list[str]]:
    """How to start the app again: the packaged program, or ``python -m notes_helper``."""
    args = list(sys.argv if argv is None else argv)
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return args[0], args[1:]  # a packaged app (task 5.6)
    return sys.executable, ["-m", "notes_helper", *args[1:]]


def app_icon() -> QIcon:
    """The logo as the window and taskbar icon, sharp at every size the OS asks for. The
    packaged app's file icon is made from the same logo (``installers/make_icons.py``)."""
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(icons.logo(size, ratio=1.0))
    return result


def set_fallback_icon(window: QWidget) -> bool:
    """Windows only: make the logo the icon of ``window``'s window class too, so the
    taskbar never shows the blank default program icon. Qt sets the logo on the window,
    but the class keeps the program's ``IDI_ICON1``, and ``python.exe`` has none, so
    the class gets the blank default. On a slow start the taskbar stops waiting for the
    window's answer and uses the class icon, and keeps it. Call before the window shows.
    Every top-level window shares the class, so one call is enough. False elsewhere."""
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    user32.SetClassLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetClassLongPtrW.restype = ctypes.c_ssize_t
    hwnd = int(window.winId())  # creates the native window, not shown yet
    dpi = user32.GetDpiForWindow(ctypes.c_void_p(hwnd)) or 96
    for index, metric in ((_GCLP_HICON, _SM_CXICON), (_GCLP_HICONSM, _SM_CXSMICON)):
        size = user32.GetSystemMetricsForDpi(metric, dpi)
        # Kept for the life of the process: the class goes on using it.
        handle = icons.logo(size, ratio=1.0).toImage().toHICON()
        user32.SetClassLongPtrW(hwnd, index, handle)
    return True


_GCLP_HICON: Final = -14
_GCLP_HICONSM: Final = -34
_SM_CXICON: Final = 11
_SM_CXSMICON: Final = 49


def bring_to_front(window: QWidget) -> None:
    """Show ``window`` above the others, un-minimised, as it was (maximised stays so):
    what a second launch asks the running copy for (task 5.10)."""
    state = window.windowState() & ~Qt.WindowState.WindowMinimized
    window.setWindowState(state | Qt.WindowState.WindowActive)
    window.show()
    window.raise_()
    window.activateWindow()


def run(argv: Sequence[str] | None = None) -> int:
    """Start the Qt event loop and return its exit code."""
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setWindowIcon(app_icon())
    folder = library_dir()
    instance = SingleInstance(folder)
    if not instance.claim():  # another copy runs: it shows its window instead
        instance.notify_running()
        return 0
    restart = False
    errors = ErrorReporter(ErrorLog(folder / ERROR_LOG_NAME, app_version()))
    errors.install()  # an error at the start is written down too (task 9.1)
    errors.log.watch_crashes()  # and a crash, at the next start (task 9.20)
    try:
        apply_theme(app)
        load_maths_fonts()  # the formula fonts (task 7.23)
        load_fallback_fonts()  # slow once: not while the student works
        restored = restore_at_start(folder)  # a backup chosen before the last restart
        db_path = folder / DATABASE_NAME
        used_before = db_path.exists()
        conn = connect(db_path)
        cleanup: StartCleanup | None = None
        try:
            repo = Repository(conn)
            remove_old_copies()  # Open in PDF viewer's copies from earlier runs (task 5.8)
            # Settings live in the data folder with the library, so a backup holds both.
            settings = QSettings(str(folder / SETTINGS_NAME), QSettings.Format.IniFormat)
            prefs = AppSettings(settings)
            prefs.keep_old_width(used_before=used_before)
            load_styles(folder, prefs)  # before the theme is applied (task 7.19)
            shortcuts.set_custom(prefs.custom_shortcuts())  # the guide is written with them
            reset_guide(repo, prefs, folder)  # the Getting started sandbox, clean and current
            window = MainWindow(
                ImportScreen(repo, db_path, folder, prefs=prefs),
                notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
                prefs=prefs,
            )
            window.apply_app_settings()
            set_fallback_icon(window)  # before it shows: the taskbar reads it then
            # What a failed delete, import or edit left behind: listed now, removed once the
            # window is up (task 9.2), with what was in the bin for its time (task 10.2).
            cleanup = StartCleanup(db_path, folder, errors.log, bin_days=prefs.get(store.BIN_KEEP))
            cleanup.notes_gone.connect(window.forget_notes)
            window.show()
            errors.window = window
            window.prepare_settings()  # ready before it is opened
            instance.activated.connect(lambda: bring_to_front(window))
            if restored is not None:
                window.show_restore_result(restored)
            if window.backups is not None:
                # Automatic backups, when due: after the clean-up, or a file could go halfway.
                cleanup.finished.connect(window.backups.start)
            QTimer.singleShot(0, cleanup.start)

            def request_restart() -> None:
                nonlocal restart
                restart = True

            window.restart_requested.connect(request_restart)
            return app.exec()
        finally:
            if cleanup is not None:
                cleanup.shutdown()
            conn.close()
    finally:
        errors.log.stop_watching()
        instance.release()  # before a restart: the new copy must get the lock
        if restart:  # a restore waits: start again, now the database is closed
            program, arguments = relaunch_command(argv)
            QProcess.startDetached(program, arguments)
