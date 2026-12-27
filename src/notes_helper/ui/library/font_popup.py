"""The Font pop-up of a notebook (task 9.8): one font for all its notes, from the fonts on
this computer, with a sample line. "Same as Settings" takes it off again. A font chosen on
another computer that is not installed here is named as such and kept."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import Notebook
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.note_font import (
    PREVIEW_TEXT,
    fonts_html,
    installed_families,
    resolve_family,
    resolve_fonts,
)
from notes_helper.ui.overlay import Popup
from notes_helper.ui.settings import store
from notes_helper.ui.settings.language_fonts import MISSING_TEXT
from notes_helper.ui.settings.store import AppSettings

TITLE: Final = "Notebook font"
SAME_TEXT: Final = "Same as Settings"
ABOUT_TEXT: Final = (
    "For every note in “{name}”. Languages this font does not have keep their font from Settings."
)


class NotebookFontPopup(Popup):
    """``font_name`` is the choice once accepted. Enter saves."""

    def __init__(
        self, notebook: Notebook, prefs: AppSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("notebookFontPopup")
        self._prefs = prefs
        title = QLabel(TITLE)
        title.setProperty("role", "popupTitle")
        about = QLabel(ABOUT_TEXT.format(name=notebook.name))
        about.setProperty("role", "muted")
        about.setWordWrap(True)
        self.combo: QComboBox = Dropdown()
        self.combo.setObjectName("settingCombo")
        self.combo.setAccessibleName(TITLE)
        self.combo.setMaxVisibleItems(16)
        # As wide as the pop-up, whatever the longest name is.
        self.combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.combo.addItem(SAME_TEXT, None)
        for family in installed_families():
            self.combo.addItem(family, family)
        self._select(notebook.font)
        self.sample = QLabel()
        self.sample.setObjectName("fontPreview")
        self.sample.setAccessibleName("Font preview")
        self.sample.setWordWrap(True)
        self.confirm_button = QPushButton("Save")
        self.confirm_button.setProperty("role", "primary")
        self.confirm_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addWidget(about)
        layout.addSpacing(2)
        layout.addWidget(self.combo)
        layout.addWidget(self.sample)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        self.combo.currentIndexChanged.connect(self._show_sample)
        self._show_sample()

    @property
    def font_name(self) -> str | None:
        """The font chosen; None for the fonts in Settings."""
        name = self.combo.currentData()
        return None if name is None else str(name)

    def _select(self, font: str | None) -> None:
        if font is None:
            self.combo.setCurrentIndex(0)
            return
        index = self.combo.findData(font)
        if index < 0:
            installed = resolve_family(font) is not None
            self.combo.addItem(font if installed else MISSING_TEXT.format(font=font), font)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(index)

    @Slot()
    def _show_sample(self) -> None:
        """The sample in the fonts the notes would be drawn in."""
        prefs = self._prefs
        fonts = resolve_fonts(
            prefs.get(store.NOTE_FONT), prefs.get(store.LANGUAGE_FONTS), self.font_name
        )
        # A style sheet, not setFont: the app's style sheet would win over setFont.
        self.sample.setStyleSheet(f"font-family: '{fonts.family}';" if fonts.family else "")
        self.sample.setText(fonts_html(PREVIEW_TEXT, fonts))

    def preferred_size(self, window: QSize) -> QSize:
        width = min(440, window.width() - 32)
        return QSize(width, max(self.heightForWidth(width), self.sizeHint().height()))

    def initial_focus(self) -> QWidget:
        return self.combo

    def enter_pressed(self) -> None:
        self.accept()
