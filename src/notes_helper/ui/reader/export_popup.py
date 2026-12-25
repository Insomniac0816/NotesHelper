"""Export a note (task 5.1): a format, a file name, a folder, and what the format keeps.

Markdown (task 5.1) leaves out colour and size; PDF (task 7.13) keeps the note's look. The
pop-up asks before replacing a file of the same name. The exports are passed in, so the
pop-up does not touch the database: ``export(target)`` writes Markdown at once (see
``notes_helper.db.export``); ``export_pdf(target)`` reads what the PDF needs and returns a
job, which runs on a worker thread (see ``pdf_export``) while the pop-up shows that it is
busy, so a long note never freezes the window.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.db.export import MARKDOWN_SUFFIX, ExportResult, file_stem, markdown_path
from notes_helper.ui.overlay import ConfirmPopup, Popup, show_popup
from notes_helper.ui.reader.pdf_export import PDF_SUFFIX, pdf_path
from notes_helper.ui.settings.controls import SegmentedControl

TITLE: Final = "Export note"
MARKDOWN: Final = "markdown"
PDF: Final = "pdf"
FORMATS: Final = ((MARKDOWN, "Markdown"), (PDF, "PDF"))
DROPPED_TEXT: Final = (
    "Colour and text size are not kept: Markdown has no way to store them. "
    "Pictures are copied to an images folder beside the file."
)
PDF_TEXT: Final = (
    "Colours, text sizes, highlights, tables, pictures and equations are kept, in the "
    "light version of your style. The whole note is exported, folded rows too."
)
EXPORT_TEXT: Final = "Export"
BUSY_TEXT: Final = "Exporting…"
JOB_SWITCH_INTERVAL: Final = 0.001  # s, while a PDF is written: see ``ExportJob.run``
EDITING_TEXT: Final = "Your unsaved changes are not included: this exports the note as last saved."
NO_NAME_TEXT: Final = "Type a file name."
REPLACE_TITLE: Final = "Replace file?"


def replace_message(name: str) -> str:
    return f"“{name}” is already in this folder. Replacing it cannot be undone."


def failed_message(error: Exception) -> str:
    reason = (error.strerror if isinstance(error, OSError) else None) or str(error)
    return f"Could not export: {reason}."


class ExportJob(QThread):
    """Runs an export job off the UI thread: ``done(result)`` or ``failed(error)``, both
    received on the UI thread. Kept in ``_RUNNING`` until it ends, so closing the window
    mid-export never destroys a running thread."""

    done = Signal(object)  # ExportResult
    failed = Signal(object)  # Exception

    def __init__(self, job: Callable[[], ExportResult]) -> None:
        super().__init__()
        self._job = job
        _RUNNING.add(self)
        self.finished.connect(self._forget)

    def _forget(self) -> None:
        # ``finished`` comes just before the thread has quite ended, and Qt aborts if a
        # running QThread is destroyed: wait for the end (at once) before letting go.
        self.wait()
        _RUNNING.discard(self)

    def run(self) -> None:
        # The job is mostly Python, which holds Python's lock in turns of the switch
        # interval (5 ms): the UI thread waited that long each time it ran Python code
        # (a slot, a paint event), and those waits added up to visible stalls.
        switch = sys.getswitchinterval()
        sys.setswitchinterval(JOB_SWITCH_INTERVAL)
        try:
            result = self._job()
        except Exception as error:  # reported in the pop-up, never lost
            self.failed.emit(error)
            return
        finally:
            sys.setswitchinterval(switch)
        self.done.emit(result)


_RUNNING: set[ExportJob] = set()


def exported_message(result: ExportResult) -> str:
    """What the pop-up after a successful export says."""
    parts = [f"Saved as “{result.markdown.name}” in {result.markdown.parent}."]
    pictures = len(result.images)
    if pictures:
        what = "picture was" if pictures == 1 else "pictures were"
        parts.append(f"{pictures} {what} copied to the images folder beside it.")
    missing = len(result.missing)
    if missing:
        what = "picture was" if missing == 1 else "pictures were"
        parts.append(f"{missing} {what} not found: the file says “Picture missing” there.")
    return " ".join(parts)


def _choose_folder(parent: QWidget, start: Path) -> Path | None:
    chosen = QFileDialog.getExistingDirectory(parent, "Choose a folder", str(start))
    return Path(chosen) if chosen else None


class PathLabel(QLabel):
    """A folder path, shortened in the middle when it does not fit; the tooltip has it all."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = ""
        self.setMinimumWidth(0)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    @property
    def path(self) -> str:
        return self._path

    def set_path(self, path: str) -> None:
        self._path = path
        self.setToolTip(path)
        self.setAccessibleName(f"Folder {path}")
        self._elide()

    def sizeHint(self) -> QSize:
        return QSize(240, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = self.fontMetrics()
        self.setText(metrics.elidedText(self._path, Qt.TextElideMode.ElideMiddle, self.width()))


class ExportPopup(Popup):
    """Format, file name, folder and Export. ``exported`` fires with the result once the
    file is written; a failure shows its reason and keeps the pop-up open.
    ``format_changed(name)`` fires when the student picks the other format. Without
    ``export_pdf`` there is no format choice: Markdown only. ``heading`` and ``about``: its
    title, and what Markdown keeps, for something other than a note (a board, task 8.11)."""

    exported = Signal(object)  # ExportResult
    format_changed = Signal(str)

    def __init__(
        self,
        title: str,
        folder: Path,
        export: Callable[[Path], ExportResult],
        *,
        export_pdf: Callable[[Path], Callable[[], ExportResult]] | None = None,
        format_name: str = MARKDOWN,
        editing: bool = False,
        heading: str = TITLE,
        about: str = DROPPED_TEXT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("exportPopup")
        self._export = export
        self._export_pdf = export_pdf
        self._folder = folder
        self._job: ExportJob | None = None
        # Tests replace this to avoid the system folder dialog.
        self.folder_chooser: Callable[[QWidget, Path], Path | None] = _choose_folder

        self._about = about
        title_label = QLabel(heading)
        title_label.setProperty("role", "popupTitle")

        format_label = QLabel("Format")
        format_label.setProperty("role", "muted")
        self.format_choice = SegmentedControl(FORMATS, "Format")
        self.format_choice.set_value(format_name if export_pdf is not None else MARKDOWN)
        if self.format_choice.value is None:
            self.format_choice.set_value(MARKDOWN)
        self.format_choice.changed.connect(self._format_picked)
        if export_pdf is None:  # only ever hidden here: shown with no parent, each is a window
            format_label.hide()
            self.format_choice.hide()
        format_row = QHBoxLayout()
        format_row.addWidget(self.format_choice)
        format_row.addStretch()

        name_label = QLabel("File name")
        name_label.setProperty("role", "muted")
        self.name_edit = QLineEdit(file_stem(title))
        self.name_edit.setProperty("role", "field")
        self.name_edit.setMaxLength(200)
        self.name_edit.setAccessibleName("File name")
        self.name_edit.returnPressed.connect(self.export)
        name_label.setBuddy(self.name_edit)
        self.suffix_label = QLabel(MARKDOWN_SUFFIX)
        self.suffix_label.setProperty("role", "muted")
        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(self.name_edit, 1)
        name_row.addWidget(self.suffix_label)

        folder_label = QLabel("Folder")
        folder_label.setProperty("role", "muted")
        self.folder_label = PathLabel()
        self.folder_label.setObjectName("exportFolder")
        self.choose_button = QPushButton("Choose…")
        self.choose_button.setAccessibleName("Choose a folder")
        self.choose_button.clicked.connect(self.choose_folder)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(self.choose_button)

        self.dropped_label = QLabel(about)
        self.dropped_label.setObjectName("exportDropped")
        self.dropped_label.setWordWrap(True)
        self.dropped_label.setProperty("role", "muted")
        self.editing_label = QLabel(EDITING_TEXT)
        self.editing_label.setWordWrap(True)
        self.editing_label.setProperty("role", "muted")
        if not editing:
            self.editing_label.hide()
        self.error_label = QLabel()
        self.error_label.setObjectName("exportError")
        self.error_label.setWordWrap(True)
        self.error_label.setProperty("role", "error")
        self.error_label.hide()

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.export_button = QPushButton(EXPORT_TEXT)
        self.export_button.setProperty("role", "primary")
        self.export_button.clicked.connect(self.export)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.export_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title_label)
        layout.addSpacing(4)
        layout.addWidget(format_label)
        layout.addLayout(format_row)
        layout.addSpacing(4)
        layout.addWidget(name_label)
        layout.addLayout(name_row)
        layout.addSpacing(4)
        layout.addWidget(folder_label)
        layout.addLayout(folder_row)
        layout.addSpacing(4)
        layout.addWidget(self.dropped_label)
        layout.addWidget(self.editing_label)
        layout.addWidget(self.error_label)
        layout.addSpacing(8)
        layout.addLayout(buttons)
        self.folder_label.set_path(str(folder))
        self._show_format()

    # State

    @property
    def format_name(self) -> str:
        """ "markdown" or "pdf"."""
        return self.format_choice.value or MARKDOWN

    @property
    def busy(self) -> bool:
        """True while a PDF is being written."""
        return self._job is not None

    @property
    def folder(self) -> Path:
        return self._folder

    @property
    def target(self) -> Path:
        """The file Export writes, from the format, the name typed and the folder."""
        name = self.name_edit.text().strip()
        if self.format_name == PDF:
            return pdf_path(self._folder, name)
        return markdown_path(self._folder, name)

    def _show_error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(bool(text))

    def _show_format(self) -> None:
        pdf = self.format_name == PDF
        self.suffix_label.setText(PDF_SUFFIX if pdf else MARKDOWN_SUFFIX)
        self.dropped_label.setText(PDF_TEXT if pdf else self._about)

    def _format_picked(self, value: str) -> None:
        self._show_format()
        self._show_error("")
        self.format_changed.emit(value)

    def _set_busy(self, busy: bool) -> None:
        for widget in (
            self.format_choice,
            self.name_edit,
            self.choose_button,
            self.cancel_button,
            self.export_button,
        ):
            widget.setEnabled(not busy)
        self.export_button.setText(BUSY_TEXT if busy else EXPORT_TEXT)
        if busy:
            self.setFocus(Qt.FocusReason.OtherFocusReason)  # the focused field is disabled
        else:
            self.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    # Actions

    def choose_folder(self) -> None:
        chosen = self.folder_chooser(self, self._folder)
        if chosen is not None:
            self._folder = chosen
            self.folder_label.set_path(str(chosen))
            self._show_error("")

    def export(self) -> ConfirmPopup | None:
        """Export, after asking if a file of that name is there. Returns the question."""
        if self.finished or self.busy:
            return None
        if not self.name_edit.text().strip():
            self._show_error(NO_NAME_TEXT)
            self.name_edit.setFocus()
            return None
        target = self.target
        if not target.exists():
            self._write(target)
            return None
        confirm = ConfirmPopup(REPLACE_TITLE, replace_message(target.name), "Replace")
        confirm.accepted.connect(lambda: self._write(target))
        show_popup(self, confirm)
        return confirm

    def _write(self, target: Path) -> None:
        if self.format_name == PDF and self._export_pdf is not None:
            self._start_pdf(target)
            return
        try:
            result = self._export(target)
        except OSError as error:
            self._show_error(failed_message(error))
            return
        self._done(result)

    def _start_pdf(self, target: Path) -> None:
        if self._export_pdf is None or self.busy:
            return
        try:
            job = self._export_pdf(target)
        except OSError as error:
            self._show_error(failed_message(error))
            return
        self._show_error("")
        self._job = ExportJob(job)
        self._job.done.connect(self._pdf_done)
        self._job.failed.connect(self._pdf_failed)
        self._set_busy(True)
        self._job.start()

    def _pdf_done(self, result: ExportResult) -> None:
        self._end_job()
        self._done(result)

    def _pdf_failed(self, error: Exception) -> None:
        self._end_job()
        self._set_busy(False)
        self._show_error(failed_message(error))

    def _end_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.wait()
            job.deleteLater()

    def _done(self, result: ExportResult) -> None:
        self.accept()
        self.exported.emit(result)

    # Popup

    def reject(self) -> None:
        if self.busy:
            return  # Cancel and Esc wait until the PDF is written
        super().reject()

    def preferred_size(self, window: QSize) -> QSize:
        width = 480
        height = self.heightForWidth(width) if self.hasHeightForWidth() else -1
        return QSize(width, max(height, self.sizeHint().height())).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        self.name_edit.selectAll()
        return self.name_edit

    def enter_pressed(self) -> None:
        self.export()
