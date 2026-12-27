"""A crash that stops the whole app at once leaves a trace in ``errors.log`` (task 9.20): the
real app is crashed in a process of its own, then started again."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from notes_helper.error_log import CRASH_FILE_NAME, ERROR_LOG_NAME, SIZE_LIMIT, ErrorLog

# The app in the folder argv[1]. Once its window is up: "crash" as damaged memory does,
# "handled" for an error the system deals with itself, then a normal end.
_RUN = """
import ctypes, faulthandler, signal, sys
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from notes_helper import app
from notes_helper.ui.main_window import MainWindow

folder, how = Path(sys.argv[1]), sys.argv[2]
if sys.platform == "darwin":
    # Once the trace is written, end at once instead of being stopped by the system: macOS then
    # shows "Python quit unexpectedly", which takes the focus from every test after this one.
    libc = ctypes.CDLL(None)
    libc.signal.argtypes, libc.signal.restype = [ctypes.c_int, ctypes.c_void_p], ctypes.c_void_p
    libc.signal(int(signal.SIGABRT), ctypes.cast(libc._exit, ctypes.c_void_p))
app.library_dir = lambda: folder
app.app_version = lambda: sys.argv[3]
show = MainWindow.showEvent

def break_the_app():
    if how == "crash":
        faulthandler._sigabrt()
    if how == "handled" and sys.platform == "win32":
        try:
            ctypes.string_at(0)  # Windows tells Python, and the app goes on
        except OSError:
            assert (folder / "crash.txt").stat().st_size > 20
    QApplication.quit()

def shown(self, event):
    show(self, event)
    QTimer.singleShot(0, break_the_app)

MainWindow.showEvent = shown
sys.exit(app.run(["test"]))
"""


def _run(folder: Path, how: str, version: str = "1.4.0") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _RUN, str(folder), how, version],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_a_crash_is_in_the_log_after_the_next_start(tmp_path: Path) -> None:
    log, trace = tmp_path / ERROR_LOG_NAME, tmp_path / CRASH_FILE_NAME
    assert _run(tmp_path, "crash").returncode != 0
    assert trace.is_file() and not log.exists()  # nothing could write the log any more
    done = _run(tmp_path, "handled", version="1.4.1")
    assert done.returncode == 0, done.stderr
    text = log.read_text(encoding="utf-8")
    assert text.startswith("--- 20")
    assert text.splitlines()[0].endswith("Notes Helper 1.4.0")  # the version that crashed
    assert "The app stopped (a crash)." in text and "Aborted" in text
    assert "in break_the_app" in text  # where it was
    assert not trace.exists()  # and a normal end leaves nothing, whatever the system reported
    assert _run(tmp_path, "none").returncode == 0
    assert log.read_text(encoding="utf-8") == text


def test_an_app_that_was_only_ended_leaves_no_entry(tmp_path: Path) -> None:
    """The computer went off, or the task manager ended it: a file with no trace in it."""
    (tmp_path / CRASH_FILE_NAME).write_text("1.4.0\n", encoding="utf-8")
    log = ErrorLog(tmp_path / ERROR_LOG_NAME, "1.4.0")
    log.stop_watching()  # nothing to stop yet
    assert _run(tmp_path, "none").returncode == 0
    assert not log.path.exists() and not (tmp_path / CRASH_FILE_NAME).exists()


def test_a_long_trace_keeps_the_log_small(tmp_path: Path) -> None:
    trace = b"1.4.0\n" + b"noise\n" * SIZE_LIMIT + b"Fatal Python error: the end\n"
    (tmp_path / CRASH_FILE_NAME).write_bytes(trace)
    assert _run(tmp_path, "none").returncode == 0
    log = tmp_path / ERROR_LOG_NAME
    assert "the end" in log.read_text(encoding="utf-8")
    assert log.stat().st_size <= SIZE_LIMIT


def test_a_crash_file_that_cannot_be_used_stops_nothing(tmp_path: Path) -> None:
    (tmp_path / CRASH_FILE_NAME).mkdir()
    assert _run(tmp_path, "none").returncode == 0
    assert not (tmp_path / ERROR_LOG_NAME).exists()
