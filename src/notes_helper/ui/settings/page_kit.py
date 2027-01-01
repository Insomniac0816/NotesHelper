"""What the pages of Settings are made with: sections, rows, and controls that write their setting
at once and follow it."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QComboBox,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.settings.controls import (
    SegmentedControl,
    SettingRow,
    SettingsSection,
    ToggleSwitch,
)
from notes_helper.ui.settings.store import AppSettings, Setting

if TYPE_CHECKING:
    from notes_helper.ui.settings.screen import SettingsScreen

# Everyday words a row is found by, though the page does not say them (task 9.17).
OTHER_WORDS: Final = {
    ("appearance", "Theme"): "dark mode light mode night mode",
    ("appearance", "Style"): "colour scheme skin low vision colour blind accessibility",
    ("appearance", "Text size"): "font size bigger text smaller text larger zoom accessibility",
    ("appearance", "Interface motion"): "animations effects reduce motion",
    ("reader", "Open notes at"): "startup start where I stopped",
    ("editor", "Confirm before deleting blocks"): "ask warn",
    ("storage", "Keep every version for"): "auto save undo older",
    ("storage", "Delete for good after"): "trash recycle deleted undelete recover empty",
    ("storage", "Restore from a backup"): "trash bin deleted undelete recover import settings",
    ("storage", "Back up now"): "export settings move to another computer",
    ("about", "Version"): "update privacy offline internet account password",
}

APPEARANCE: Final = "appearance"  # the category the brush on Home opens (task 7.7)

# (key, group, icon, name)
CATEGORIES: Final = (
    (APPEARANCE, "App", "monitor", "Appearance"),
    ("wallpaper", "App", "image", "Wallpaper"),
    ("notemate", "App", "smile", "Notemate"),  # task 8.20
    ("reader", "Reading", "book", "Reader"),
    ("flashcards", "Reading", "cards", "Flashcards"),  # task 8.8
    ("editor", "Editing", "edit", "Editor"),
    ("shortcuts", "Editing", "keyboard", "Shortcuts"),
    ("import", "Library", "upload", "Import"),
    ("storage", "Library", "folder", "Storage"),
    ("about", "Other", "info", "About"),
)


Steps = Iterator[None]


class PageKit:
    """Makes the rows and controls of every page, and keeps what the screen and the search need
    of them: where each row is, what it is found by, and how to show what is set."""

    def __init__(self, screen: SettingsScreen, prefs: AppSettings) -> None:
        self.screen = screen
        self.prefs = prefs
        self.look_source: QWidget | None = None  # the button being picked (task 8.33)
        self.refreshers: list[Callable[[], None]] = []
        self.combo_refreshers: dict[str, Callable[[], None]] = {}
        self.rows: list[SettingRow] = []
        self.controls: dict[str, QWidget] = {}  # by setting key, for tests
        # Where each part of the page is (task 6.15)
        self.building = ""  # the category being built
        self.sections: dict[str, list[SettingsSection]] = {}
        self.place: dict[SettingRow, tuple[str, int]] = {}  # row -> category, section
        self.extra_search: dict[SettingRow, str] = {}  # more words a row is found by
        self.other_words: dict[SettingRow, str] = {}

    def section(self, layout: QVBoxLayout, title: str, *, titled: bool = True) -> SettingsSection:
        """``titled`` False: the title is only in the section list, as on the page it would
        say the same as the first row."""
        section = SettingsSection(title, titled=titled)
        layout.addWidget(section)
        self.sections[self.building].append(section)
        return section

    def row(
        self,
        section: SettingsSection,
        title: str,
        description: str = "",
        control: QWidget | None = None,
        *,
        found_by: str = "",
    ) -> SettingRow:
        """``found_by``: a sentence the row does not show, as its name is clear; the search
        and a screen reader still have it."""
        row = SettingRow(title, description, control, found_by=found_by)
        self.rows.append(row)
        self.place[row] = (self.building, self.sections[self.building].index(section))
        self.other_words[row] = OTHER_WORDS.get((self.building, title), "")
        return section.add(row)

    def toggle(self, setting: Setting[bool], name: str) -> ToggleSwitch:
        switch = ToggleSwitch(name)
        switch.toggled.connect(lambda on: self.prefs.set(setting, on))

        def refresh() -> None:
            switch.blockSignals(True)
            switch.setChecked(self.prefs.get(setting))
            switch.blockSignals(False)
            switch.update()

        self.refreshers.append(refresh)
        self.controls[setting.key] = switch
        return switch

    def set_from[T](self, source: QWidget, setting: Setting[T], value: T) -> None:
        """Set what the student picked with ``source``: a new look spreads from it."""
        self.look_source = source
        try:
            self.prefs.set(setting, value)
        finally:
            self.look_source = None

    def segmented[E: StrEnum](
        self, setting: Setting[E], options: Sequence[tuple[E, str]], name: str
    ) -> SegmentedControl:
        control = SegmentedControl([(v.value, label) for v, label in options], name)
        kind = type(setting.default)
        control.changed.connect(
            lambda value: self.set_from(control.button(value), setting, kind(value))
        )
        self.refreshers.append(lambda: control.set_value(self.prefs.get(setting).value))
        self.controls[setting.key] = control
        return control

    def combo[T](
        self,
        setting: Setting[T],
        options: Sequence[tuple[T, str]],
        name: str,
        pick: Callable[[T], None] | None = None,
    ) -> QComboBox:
        """A drop-down for ``setting``. Picking an option sets it, or calls ``pick`` with
        the option's value, which then decides."""
        combo = Dropdown()
        combo.setObjectName("settingCombo")
        combo.setAccessibleName(name)
        combo.setMinimumWidth(170)
        for value, label in options:
            combo.addItem(label, value)

        def picked(index: int) -> None:
            value = combo.itemData(index)
            if pick is None:
                self.prefs.set(setting, value)
            else:
                pick(value)

        combo.activated.connect(picked)

        def refresh() -> None:
            index = combo.findData(self.prefs.get(setting))
            combo.blockSignals(True)
            combo.setCurrentIndex(max(index, 0))
            combo.blockSignals(False)

        self.refreshers.append(refresh)
        self.combo_refreshers[setting.key] = refresh
        self.controls[setting.key] = combo
        return combo

    def set_description(self, row: SettingRow, text: str, *, warning: bool = False) -> None:
        label = row.description_label
        label.setText(text)
        label.setVisible(bool(text))  # a row whose name is clear has one only for a problem
        label.setProperty("warning", warning)
        label.style().unpolish(label)
        label.style().polish(label)


class Page(QObject):
    """One category of Settings, or a part of one. The screen owns it."""

    def __init__(self, kit: PageKit) -> None:
        super().__init__(kit.screen)
        self.kit = kit
        self.prefs = kit.prefs
        self.screen = kit.screen

    def build(self, layout: QVBoxLayout) -> Steps:
        """Add the category's rows to ``layout``, a few at each step."""
        raise NotImplementedError
