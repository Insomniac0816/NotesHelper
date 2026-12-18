"""Pick a theme of a VS Code extension (task 7.19).

Shown by Import theme… when the file picked belongs to an extension with several themes
(``db.themes.theme_choices``): the themes by the names VS Code shows, with Dark or Light.
Up and Down move in the list; Enter (which the list passes on to the pop-up), a
double-click or Import picks; Escape or Cancel closes.
``chosen`` is the theme picked once ``accepted`` fires.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.db.themes import Choice, Choices
from notes_helper.ui.overlay import Popup

TITLE: Final = "Pick a theme"
MESSAGE: Final = (
    "{extension} has {count} themes. Pick the one to import: the names are the ones VS Code "
    "shows. Import again for another."
)


def choice_text(choice: Choice) -> str:
    if choice.light is None:
        return choice.label
    return f"{choice.label}  ·  {'Light' if choice.light else 'Dark'}"


class ThemeChoicePopup(Popup):
    def __init__(self, choices: Choices, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("themeChoicePopup")
        self._choices = choices.themes
        self._chosen: Choice | None = None
        title = QLabel(TITLE)
        title.setProperty("role", "popupTitle")
        name = choices.extension or "This extension"
        message = QLabel(MESSAGE.format(extension=name, count=len(choices.themes)))
        message.setWordWrap(True)
        message.setProperty("role", "muted")
        self.list = QListWidget()
        self.list.setObjectName("themeChoiceList")
        self.list.setAccessibleName("Themes")
        for choice in choices.themes:
            item = QListWidgetItem(choice_text(choice))
            item.setToolTip(choice.file.name)
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _item: self.enter_pressed())
        self.import_button = QPushButton("Import")
        self.import_button.setProperty("role", "primary")
        self.import_button.clicked.connect(self.enter_pressed)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.import_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(message)
        layout.addSpacing(4)
        layout.addWidget(self.list, 1)
        layout.addSpacing(6)
        layout.addLayout(buttons)

    @property
    def chosen(self) -> Choice | None:
        """The theme picked with Enter, a double-click or Import; None until then."""
        return self._chosen

    def enter_pressed(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self._choices):
            self._chosen = self._choices[row]
            self.accept()

    def preferred_size(self, window: QSize) -> QSize:
        rows = min(len(self._choices), 8)
        return QSize(460, self.sizeHint().height() + rows * 4).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.list
