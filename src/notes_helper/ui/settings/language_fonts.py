"""Settings > Appearance > Font for other languages (task 9.7): the languages with a font of
their own, one entry each: the language, a list of the installed fonts that hold it, Remove,
and a sample line in the font. The Add button (``add``) sits on the setting's row; its menu
holds the languages not listed yet that this computer has a font for.

Every choice applies at once, as all settings do. The keyboard focus stays in the list: on
the new language's font after Add, and after Remove on the next entry's Remove (else the one
before, else Add).
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.languages import (
    ABOUT,
    Language,
    LanguageFonts,
    read_fonts,
    write_fonts,
)
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.note_font import (
    families_for,
    resolve_family,
    system_family,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

ADD_TEXT: Final = "Add a language…"
REMOVE_TEXT: Final = "Remove"
COMBO_WIDTH: Final = 200  # with the longest name, no wider than the page without the list
MISSING_TEXT: Final = "{font} (not installed)"
SHARED_HINT: Final = (
    "Chinese and Japanese share many characters. A row with kana in it uses the Japanese font "
    "for them; any other row uses the Chinese one."
)


class LanguageEntry(QWidget):
    """One language: its name, font list, Remove button and sample line."""

    def __init__(self, language: Language, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.language = language
        about = ABOUT[language]
        name = QLabel(about.label)
        name.setObjectName("languageName")
        self.combo: QComboBox = Dropdown()
        self.combo.setObjectName("settingCombo")
        self.combo.setAccessibleName(f"Font for {about.label}")
        self.combo.setFixedWidth(COMBO_WIDTH)  # one width for all: the lists line up
        self.combo.setMaxVisibleItems(16)
        for family in families_for(language):
            self.combo.addItem(family, family)
        self.remove = QPushButton(REMOVE_TEXT)
        self.remove.setAccessibleName(f"Remove {about.label}")
        self.sample = QLabel(about.sample)
        self.sample.setObjectName("languageSample")
        self.sample.setAccessibleName(f"{about.label} sample")
        # Under the name, for a language written from the right too.
        self.sample.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute)
        for label in (name, self.sample):
            label.setWordWrap(True)  # a long one never makes a narrow page wider
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.addWidget(name, 0, 0)
        grid.addWidget(self.sample, 1, 0)
        grid.addWidget(self.combo, 0, 1, 2, 1, Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.remove, 0, 2, 2, 1, Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(0, 1)

    def show_font(self, font: str) -> None:
        """Show ``font`` as chosen. One not installed here is named as such, and its sample
        is drawn without it."""
        index = self.combo.findData(font)
        if index < 0:
            installed = resolve_family(font) is not None
            self.combo.addItem(font if installed else MISSING_TEXT.format(font=font), font)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(index)
        family = resolve_family(font)
        # A style sheet, not setFont: the app's style sheet would win over setFont.
        self.sample.setStyleSheet(f"font-family: '{family}';" if family else "")


class LanguageFontList(QWidget):
    def __init__(self, prefs: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._prefs = prefs
        self.entries: list[LanguageEntry] = []
        self.add = QPushButton(ADD_TEXT)
        self.add.setObjectName("addLanguageFont")
        self.add.clicked.connect(self.open_menu)
        self.menu = QMenu(self.add)
        self.hint = QLabel(SHARED_HINT)
        self.hint.setObjectName("languageHint")
        self.hint.setWordWrap(True)
        self.hint.hide()
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)  # the row sets the widget's own
        self._column.setSpacing(14)
        self._column.addWidget(self.hint)

    @property
    def chosen(self) -> LanguageFonts:
        return read_fonts(self._prefs.get(store.LANGUAGE_FONTS))

    def _set(self, fonts: LanguageFonts) -> None:
        self._prefs.set(store.LANGUAGE_FONTS, write_fonts(fonts))

    def entry(self, language: Language) -> LanguageEntry | None:
        return next((e for e in self.entries if e.language is language), None)

    def refresh(self) -> None:
        """Show the stored choice: entries are kept, so the focus is, unless theirs went."""
        chosen = dict(self.chosen)
        for entry in [e for e in self.entries if e.language not in chosen]:
            self.entries.remove(entry)
            self._column.removeWidget(entry)
            entry.hide()
            entry.deleteLater()
        for index, (language, font) in enumerate(chosen.items()):
            shown = self.entry(language)
            if shown is None:
                shown = LanguageEntry(language, self)
                shown.combo.activated.connect(lambda _=0, e=shown: self._pick(e))
                shown.remove.clicked.connect(lambda _=False, e=shown: self.remove(e.language))
                self.entries.insert(index, shown)
                self._column.insertWidget(index, shown)
                shown.show()
            shown.show_font(font)
        self.hint.setVisible({Language.CHINESE, Language.JAPANESE} <= set(chosen))

    # Changing it

    def open_menu(self) -> None:
        """The languages that can be added, under the button."""
        self.menu.clear()
        taken = {language for language, _ in self.chosen}
        for language, about in ABOUT.items():
            if language not in taken and families_for(language):
                action = self.menu.addAction(about.label)
                # After the menu has closed and given the focus back.
                action.triggered.connect(
                    lambda _=False, x=language: QTimer.singleShot(0, lambda: self.add_language(x))
                )
        self.menu.popup(self.add.mapToGlobal(QPoint(0, self.add.height() + 4)))

    def add_language(self, language: Language) -> None:
        """List ``language``, in the font the system draws it in now."""
        chosen = self.chosen
        if language in dict(chosen):
            return
        note_font = resolve_family(self._prefs.get(store.NOTE_FONT))
        family = system_family(language, QFont(note_font) if note_font else self.font())
        if family is None:
            return
        self._set((*chosen, (language, family)))
        entry = self.entry(language)
        if entry is not None:
            entry.combo.setFocus(Qt.FocusReason.OtherFocusReason)

    def _pick(self, entry: LanguageEntry) -> None:
        font = str(entry.combo.currentData())
        self._set(tuple((x, font if x is entry.language else f) for x, f in self.chosen))

    def remove(self, language: Language) -> None:
        index = next((i for i, e in enumerate(self.entries) if e.language is language), None)
        if index is None:
            return
        rest = [e for e in self.entries if e.language is not language]
        target = rest[min(index, len(rest) - 1)].remove if rest else self.add
        target.setFocus(Qt.FocusReason.OtherFocusReason)  # before the button with it goes
        self._set(tuple((x, f) for x, f in self.chosen if x is not language))
