"""What happens on an unexpected error (task 9.1): it is written to the error log, and the
student is told "Something went wrong", once for each run of the app."""

from __future__ import annotations

import sys
import threading
from types import TracebackType
from typing import Final

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QWidget

from notes_helper.error_log import ErrorLog, use_log
from notes_helper.ui.overlay import MessagePopup, show_popup

TITLE: Final = "Something went wrong"
TEXT: Final = (
    "The last thing you did may not have worked. The details are in a file on this computer; "
    "nothing was sent. Settings > About says where it is and how to report the problem."
)


class ErrorReporter(QObject):
    """Takes the errors nothing else caught, from any thread, once ``install`` ran. Python
    also calls ``sys.excepthook`` for an error in a slot or an event handler."""

    _happened = Signal()

    def __init__(self, log: ErrorLog, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.log = log
        self.window: QWidget | None = None  # where to say so, once there is one
        self.told = False
        self._before = sys.excepthook
        self._thread_before = threading.excepthook
        # Queued: into the main thread, and never a pop-up in the middle of drawing.
        self._happened.connect(self._tell, Qt.ConnectionType.QueuedConnection)

    def install(self) -> None:
        self._before, self._thread_before = sys.excepthook, threading.excepthook
        use_log(self.log)
        sys.excepthook = self._on_error
        threading.excepthook = self._on_thread_error

    def uninstall(self) -> None:
        use_log(None)
        sys.excepthook, threading.excepthook = self._before, self._thread_before

    def _on_error(
        self, kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        self._note(kind, error, trace)
        self._before(kind, error, trace)  # the console, if there is one

    def _on_thread_error(self, args: threading.ExceptHookArgs) -> None:
        self._note(args.exc_type, args.exc_value, args.exc_traceback)
        self._thread_before(args)

    def _note(
        self,
        kind: type[BaseException],
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        if not issubclass(kind, Exception):  # Ctrl+C in a console
            return
        self.log.write(kind, error, trace)
        self._happened.emit()

    @Slot()
    def _tell(self) -> None:
        window = self.window
        if self.told or window is None or not window.isVisible():
            return
        self.told = True
        show_popup(window, MessagePopup(TITLE, TEXT))
