"""Version history (task 6.1): a side panel beside the note, opened from the reader's
header.

It lists the open note's versions newest first, with their date and time (local) and the
name the student gave them, under "Current note". A version made by a restore says which
version it copied back ("Restored from ..."). Choosing a version (click, or the arrow
keys) asks the reader to show it read-only (``version_chosen``); "Current note" goes back
(``current_chosen``). For the version on show, a field names it (``rename_requested``,
on Enter or leaving the field) and Restore copies it back (``restore_requested``).
In edit mode the list cannot be used and Restore is disabled: press ✓ first.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.dates import moment_text
from notes_helper.core.versions import NoteVersion
from notes_helper.ui.themed import set_icon

TITLE: Final = "Version history"
CURRENT_TEXT: Final = "Current note"
NAME_PLACEHOLDER: Final = "Name this version"
RESTORE_TEXT: Final = "Restore this version"
VIEWING_TEXT: Final = "Showing this version read-only. Restore copies it back as a new version."
EDITING_TEXT: Final = "Press \u2713 first to view or restore a version."
EMPTY_TEXT: Final = "No versions yet. Editing the note adds one each time."
PANEL_WIDTH: Final = 320


def when_text(version: NoteVersion) -> str:
    return moment_text(version.created)


def restored_text(version: NoteVersion) -> str | None:
    """A restore's label: "Restored from “Before the exam” (15 Dec 2026, 14:03)", or
    "Restored from 15 Dec 2026, 14:03" for an unnamed version. None if not a restore."""
    source = version.restored_from
    if source is None:
        return None
    when = moment_text(source)
    name = version.restored_from_name
    return f"Restored from “{name}” ({when})" if name else f"Restored from {when}"


def item_text(version: NoteVersion) -> str:
    """The version's row: its name (if any), its date and time, and what it restored."""
    lines = [version.name, when_text(version), restored_text(version)]
    return "\n".join(line for line in lines if line)


class HistoryPanel(QFrame):
    closed = Signal()
    version_chosen = Signal(int)  # version id: show it read-only
    current_chosen = Signal()  # back to the note as it is
    rename_requested = Signal(int, str)  # version id, name ("" clears it)
    restore_requested = Signal(int)  # version id

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        current_text: str = CURRENT_TEXT,
        empty_text: str = EMPTY_TEXT,
    ) -> None:
        """``current_text`` and ``empty_text``: for something other than a note (a board, task
        8.11)."""
        super().__init__(parent)
        self._current_text, self._empty_text = current_text, empty_text
        self.setObjectName("historyPanel")
        self.setProperty("role", "panel")
        self.setFixedWidth(PANEL_WIDTH)
        self._versions: dict[int, NoteVersion] = {}
        self._editing = False

        title = QLabel(TITLE)
        title.setObjectName("helpPanelTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        set_icon(self.close_button, "close", "text", 18)
        self.close_button.setFixedSize(32, 32)
        self.close_button.setToolTip("Close version history")
        self.close_button.setAccessibleName("Close version history")
        self.close_button.clicked.connect(self.closed)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        self.list = QListWidget()
        self.list.setObjectName("historyList")
        self.list.setAccessibleName("Versions, newest first")
        self.list.currentRowChanged.connect(self._on_row)

        self.status = QLabel()
        self.status.setProperty("role", "muted")
        self.status.setWordWrap(True)
        self.name_field = QLineEdit()
        self.name_field.setObjectName("versionName")
        self.name_field.setPlaceholderText(NAME_PLACEHOLDER)
        self.name_field.setAccessibleName("Version name")
        self.name_field.editingFinished.connect(self._on_name)
        self.restore_button = QPushButton(RESTORE_TEXT)
        self.restore_button.setObjectName("restoreVersion")
        self.restore_button.setProperty("role", "primary")
        self.restore_button.clicked.connect(self._on_restore)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 12, 14)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.name_field)
        layout.addWidget(self.restore_button)
        self._show_controls()

    # State

    def versions(self) -> list[NoteVersion]:
        return list(self._versions.values())

    def chosen(self) -> NoteVersion | None:
        """The version on show, or None for the current note."""
        item = self.list.currentItem()
        version_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return self._versions.get(version_id) if version_id is not None else None

    def set_versions(self, versions: list[NoteVersion], chosen: int | None = None) -> None:
        """Fill the list (newest first), "Current note" at the top, and select ``chosen``
        (None: the current note). Emits nothing."""
        self._versions = {v.id: v for v in versions}
        self.list.blockSignals(True)
        self.list.clear()
        current = QListWidgetItem(self._current_text)
        current.setData(Qt.ItemDataRole.UserRole, None)
        self.list.addItem(current)
        row = 0
        for index, version in enumerate(versions, start=1):
            item = QListWidgetItem(item_text(version))
            item.setData(Qt.ItemDataRole.UserRole, version.id)
            self.list.addItem(item)
            if version.id == chosen:
                row = index
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._show_controls()

    def set_editing(self, editing: bool) -> None:
        """In edit mode the list cannot be used and nothing can be restored."""
        self._editing = editing
        self._show_controls()

    def _show_controls(self) -> None:
        version = self.chosen()
        self.list.setEnabled(not self._editing)
        self.name_field.setVisible(version is not None)
        self.restore_button.setVisible(version is not None)
        self.restore_button.setEnabled(version is not None and not self._editing)
        self.name_field.setText(version.name or "" if version is not None else "")
        if self._editing:
            self.status.setText(EDITING_TEXT)
        elif not self._versions:
            self.status.setText(self._empty_text)
        else:
            self.status.setText(VIEWING_TEXT if version is not None else "")
        self.status.setVisible(bool(self.status.text()))

    # Actions

    @Slot(int)
    def _on_row(self, _row: int) -> None:
        version = self.chosen()
        self._show_controls()
        if version is None:
            self.current_chosen.emit()
        else:
            self.version_chosen.emit(version.id)

    @Slot()
    def _on_name(self) -> None:
        version = self.chosen()
        name = self.name_field.text().strip()
        if version is not None and name != (version.name or ""):
            self.rename_requested.emit(version.id, name)

    @Slot()
    def _on_restore(self) -> None:
        version = self.chosen()
        if version is not None and not self._editing:
            self.restore_requested.emit(version.id)

    def update_version(self, version: NoteVersion) -> None:
        """Show a renamed version's new name."""
        self._versions[version.id] = version
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == version.id:
                item.setText(item_text(version))
