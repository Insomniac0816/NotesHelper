"""One running copy of the app (task 5.10).

Two copies would write to the same ``library.db`` and ``settings.ini``, and both would run
the automatic backups. So the first copy holds a ``QLockFile`` in the data folder for as
long as it runs, and listens on a ``QLocalServer``. A later launch finds the lock taken,
asks the first copy to bring its window to the front, and exits.

A lock left by a crash is taken over: ``QLockFile`` sees that the process that wrote it is
gone. Its age never counts (``setStaleLockTime(0)``), since a copy holds it for hours.
If the lock cannot be made at all (a folder that cannot be written), the app runs
without the guard rather than not at all.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import Final

from PySide6.QtCore import QDeadlineTimer, QLockFile, QObject, QThread, Signal, Slot
from PySide6.QtNetwork import QLocalServer, QLocalSocket

LOCK_NAME: Final = "notes-helper.lock"
MESSAGE: Final = b"show\n"
NOTIFY_TIMEOUT_MS: Final = 3000  # the first copy may still be starting
_RETRY_MS: Final = 100


def server_name(folder: Path) -> str:
    """The local server's name for the data folder ``folder``: one per user and folder,
    so two people on one computer, or a test's own folder, never meet."""
    digest = hashlib.sha256(os.path.normcase(str(folder.resolve())).encode()).hexdigest()
    return f"notes-helper-{digest[:16]}"


class SingleInstance(QObject):
    """``claim()`` once at startup. In the copy that claimed it, ``activated`` fires
    each time a later launch asks for the window."""

    activated = Signal()

    def __init__(self, folder: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = QLockFile(str(folder / LOCK_NAME))
        self._lock.setStaleLockTime(0)  # only a crashed owner makes the lock stale
        self._name = server_name(folder)
        self._server: QLocalServer | None = None

    @property
    def name(self) -> str:
        return self._name

    def claim(self) -> bool:
        """True if this is the only copy running: it now holds the lock and answers later
        launches. False if another copy holds it."""
        if not self._lock.tryLock(0):
            return self._lock.error() != QLockFile.LockError.LockFailedError
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self._name)  # a socket file a crash left (macOS)
        server.newConnection.connect(self._on_connection)
        server.listen(self._name)  # if this fails, the lock still keeps copies apart
        self._server = server
        return True

    def notify_running(self, timeout_ms: int = NOTIFY_TIMEOUT_MS) -> bool:
        """From a later launch: ask the copy running to bring its window to the front.
        False if it did not answer within ``timeout_ms``."""
        allow_foreground()
        deadline = QDeadlineTimer(timeout_ms)
        while True:
            socket = QLocalSocket()
            socket.connectToServer(self._name)
            if socket.waitForConnected(min(500, max(deadline.remainingTime(), 1))):
                socket.write(MESSAGE)
                socket.waitForBytesWritten(500)
                socket.disconnectFromServer()
                return True
            if deadline.hasExpired():
                return False
            QThread.msleep(_RETRY_MS)

    def release(self) -> None:
        """Stop answering and let go of the lock (on quitting, before a restart)."""
        if self._server is not None:
            self._server.close()
            self._server = None
        self._lock.unlock()

    @Slot()
    def _on_connection(self) -> None:
        server = self._server
        while server is not None and server.hasPendingConnections():
            socket = server.nextPendingConnection()
            socket.disconnected.connect(socket.deleteLater)
            socket.readyRead.connect(socket.readAll)  # the message says only "show"
        self.activated.emit()


def allow_foreground() -> None:
    """Let the first copy take the foreground. Windows lets only the process the student
    just started do that, and that is this later launch."""
    if sys.platform == "win32":
        import ctypes

        asfw_any = -1  # any process
        ctypes.windll.user32.AllowSetForegroundWindow(asfw_any)
