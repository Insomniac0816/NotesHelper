"""The Rename notebook pop-up: the notebook's name and, since task 9.6, its initials."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from notes_helper.core.library import initials
from notes_helper.core.model import MAX_INITIALS, Notebook, normalise_initials
from notes_helper.ui.overlay import NamePopup

WHERE_TEXT: Final = "Shown on a cover with no picture, and in the Workshop."


def hint_text(name: str) -> str:
    """What the Initials field takes, and what it stands for when empty."""
    return (
        f"Up to {MAX_INITIALS} letters or numbers.\nEmpty: taken from the name ({initials(name)})."
    )


class RenameNotebookPopup(NamePopup):
    """Name, then Initials: empty takes them from the name, which the field shows greyed."""

    def __init__(self, notebook: Notebook, parent: QWidget | None = None) -> None:
        super().__init__("Rename notebook", notebook.name, "Rename", parent)
        self._old_name = notebook.name
        label = QLabel("Initials")
        label.setProperty("role", "muted")
        self.initials_edit = QLineEdit(notebook.initials or "")
        self.initials_edit.setObjectName("notebookInitials")
        self.initials_edit.setProperty("role", "field")
        self.initials_edit.setFixedWidth(110)
        self.initials_edit.textEdited.connect(self._keep_initials)
        self.initials_edit.returnPressed.connect(self.accept)
        label.setBuddy(self.initials_edit)
        self.hint_label = QLabel()
        self.hint_label.setProperty("role", "muted")
        where = QLabel(WHERE_TEXT)
        where.setProperty("role", "muted")
        where.setWordWrap(True)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self.initials_edit)
        row.addWidget(self.hint_label, 1)
        layout = self.layout()
        assert isinstance(layout, QVBoxLayout)
        at = layout.indexOf(self.name_edit) + 1
        layout.insertSpacing(at, 4)
        layout.insertWidget(at + 1, label)
        layout.insertLayout(at + 2, row)
        layout.insertWidget(at + 3, where)
        QWidget.setTabOrder(self.name_edit, self.initials_edit)
        QWidget.setTabOrder(self.initials_edit, self.confirm_button)
        QWidget.setTabOrder(self.confirm_button, self.cancel_button)
        self.name_edit.textChanged.connect(self._show_automatic)
        self._show_automatic()

    @property
    def initials(self) -> str | None:
        """The student's own initials; None to take them from the name."""
        return normalise_initials(self.initials_edit.text())

    @Slot()
    def _show_automatic(self) -> None:
        name = self.name or self._old_name  # a blank name changes nothing
        self.initials_edit.setPlaceholderText(initials(name))
        self.hint_label.setText(hint_text(name))

    @Slot(str)
    def _keep_initials(self, typed: str) -> None:
        """Show what will be kept: capitals, no spaces or signs, three at most."""
        kept = normalise_initials(typed) or ""
        if kept == typed:
            return
        before = typed[: self.initials_edit.cursorPosition()]
        self.initials_edit.setText(kept)
        self.initials_edit.setCursorPosition(len(normalise_initials(before) or ""))
