"""Export a note as Markdown (task 5.1): a file name, a folder, and what Markdown leaves out.

The pop-up asks before replacing a file of the same name. The export itself is passed in
(``export(target)``), so the pop-up does not touch the database; see
``notes_helper.db.export``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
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

TITLE: Final = "Export as Markdown"
DROPPED_TEXT: Final = (
    "Colour and text size are not kept: Markdown has no way to store them. "
    "Pictures are copied to an images folder beside the file."
)
EDITING_TEXT: Final = "Your unsaved changes are not included: this exports the note as last saved."
NO_NAME_TEXT: Final = "Type a file name."
REPLACE_TITLE: Final = "Replace file?"


def replace_message(name: str) -> str:
    return f"“{name}” is already in this folder. Replacing it cannot be undone."


def failed_message(error: OSError) -> str:
    reason = error.strerror or str(error)
    return f"Could not export: {reason}."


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

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(240, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = self.fontMetrics()
        self.setText(metrics.elidedText(self._path, Qt.TextElideMode.ElideMiddle, self.width()))


class ExportPopup(Popup):
    """File name, folder and Export. ``exported`` fires with the result once the file is
    written; a failure shows its reason and keeps the pop-up open."""

    exported = Signal(object)  # ExportResult

    def __init__(
        self,
        title: str,
        folder: Path,
        export: Callable[[Path], ExportResult],
        *,
        editing: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("exportPopup")
        self._export = export
        self._folder = folder
        # Tests replace this to avoid the system folder dialog.
        self.folder_chooser: Callable[[QWidget, Path], Path | None] = _choose_folder

        heading = QLabel(TITLE)
        heading.setProperty("role", "popupTitle")

        name_label = QLabel("File name")
        name_label.setProperty("role", "muted")
        self.name_edit = QLineEdit(file_stem(title))
        self.name_edit.setProperty("role", "field")
        self.name_edit.setMaxLength(200)
        self.name_edit.setAccessibleName("File name")
        self.name_edit.returnPressed.connect(self.export)
        name_label.setBuddy(self.name_edit)
        suffix = QLabel(MARKDOWN_SUFFIX)
        suffix.setProperty("role", "muted")
        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(self.name_edit, 1)
        name_row.addWidget(suffix)

        folder_label = QLabel("Folder")
        folder_label.setProperty("role", "muted")
        self.folder_label = PathLabel()
        self.folder_label.setObjectName("exportFolder")
        self.choose_button = QPushButton("Choose...")
        self.choose_button.setAccessibleName("Choose a folder")
        self.choose_button.clicked.connect(self.choose_folder)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(self.choose_button)

        self.dropped_label = QLabel(DROPPED_TEXT)
        self.dropped_label.setObjectName("exportDropped")
        self.dropped_label.setWordWrap(True)
        self.dropped_label.setProperty("role", "muted")
        self.editing_label = QLabel(EDITING_TEXT)
        self.editing_label.setWordWrap(True)
        self.editing_label.setProperty("role", "muted")
        self.editing_label.setVisible(editing)
        self.error_label = QLabel()
        self.error_label.setObjectName("exportError")
        self.error_label.setWordWrap(True)
        self.error_label.setProperty("role", "error")
        self.error_label.hide()

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.export_button = QPushButton("Export")
        self.export_button.setProperty("role", "primary")
        self.export_button.clicked.connect(self.export)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.export_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(heading)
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

    # State

    @property
    def folder(self) -> Path:
        return self._folder

    @property
    def target(self) -> Path:
        """The file Export writes, from the name typed and the folder."""
        return markdown_path(self._folder, self.name_edit.text().strip())

    def _show_error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(bool(text))

    # Actions

    def choose_folder(self) -> None:
        chosen = self.folder_chooser(self, self._folder)
        if chosen is not None:
            self._folder = chosen
            self.folder_label.set_path(str(chosen))
            self._show_error("")

    def export(self) -> ConfirmPopup | None:
        """Export, after asking if a file of that name is there. Returns the question."""
        if self.finished:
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
        try:
            result = self._export(target)
        except OSError as error:
            self._show_error(failed_message(error))
            return
        self.accept()
        self.exported.emit(result)

    # Popup

    def preferred_size(self, window: QSize) -> QSize:
        width = 480
        height = self.heightForWidth(width) if self.hasHeightForWidth() else -1
        return QSize(width, max(height, self.sizeHint().height())).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        self.name_edit.selectAll()
        return self.name_edit

    def enter_pressed(self) -> None:
        self.export()
