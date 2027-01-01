"""Settings > Appearance, with imported styles (task 7.19)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.languages import ABOUT
from notes_helper.core.theme_import import FILE_FILTER as THEME_FILTER
from notes_helper.core.theme_import import ThemeFileError, slug
from notes_helper.core.theme_styles import (
    ACCENTS,
    AccentName,
    StyleName,
    all_styles,
    imported_styles,
    set_imported_styles,
    style_of,
)
from notes_helper.db.themes import ThemeStore, export_to, theme_choices
from notes_helper.ui.note_font import (
    PREVIEW_TEXT,
    NoteFonts,
    fonts_html,
    installed_families,
    resolve_fonts,
)
from notes_helper.ui.overlay import (
    ConfirmPopup,
    MessagePopup,
    NamePopup,
    Popup,
    popup_open,
    show_popup,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.appearance import AccentPicker, StylePicker, name_panel
from notes_helper.ui.settings.controls import (
    SettingsSection,
)
from notes_helper.ui.settings.customise import CustomisePopup, describe
from notes_helper.ui.settings.language_fonts import LanguageFontList
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps
from notes_helper.ui.settings.theme_choice import ThemeChoicePopup
from notes_helper.ui.themed import (
    is_light,
)

TEXT_SIZES: Final = (12, 13, 14, 15, 16, 17, 18, 20, 22, 24)
STYLE_TEXT: Final = (
    "Colours for the whole app. Notes keep their text and highlight colours by name, "
    "so they follow the style."
)
ACCENT_TEXT: Final = "Buttons, selection and titles. The first is the style's own."
# Task 7.19: importing, exporting, renaming and removing styles.
IMPORT_THEME_TITLE: Final = "Import a theme"
IMPORTED_TITLE: Final = "Imported {name}"
IMPORTED_TEXT: Final = "{name} is now your style. Its colours read well as they are."
CANT_IMPORT_TITLE: Final = "Can't import this theme"
EXPORT_STYLE_TITLE: Final = "Export style"
EXPORT_FILTER: Final = "Notes Helper style (*.json)"
EXPORTED_TEXT: Final = "Exported {name} to {path}"
RENAME_STYLE_TITLE: Final = "Rename style"
REMOVE_STYLE_TITLE: Final = "Remove {name}?"
REMOVE_STYLE_MESSAGE: Final = (
    "The style is removed from this app. Notes keep their colours by name, so nothing in "
    "them changes. If it is the style in use, the app goes back to Default."
)
MOTION_TEXT: Final = (
    "Short animations that show what changed. Reduced keeps fades and the glow on the row"
    " you jump to, with no sliding. Follow system uses your computer's animation setting."
)
TRUE_BLACK_TEXT: Final = "A black page for OLED screens, in the dark version of every style."
DEFAULT_FONT_TEXT: Final = "Default"
LANGUAGE_FONTS_TITLE: Final = "Font for other languages"  # task 9.7
LANGUAGE_FONTS_TEXT: Final = (
    "Each language you add is drawn in its own font, even inside one sentence. The others keep "
    "the note font, or the one your computer picks."
)


class AppearancePage(Page):
    """Theme, style, accent and the student's own colours; note text, cards and motion."""

    def __init__(self, kit: PageKit, themes: ThemeStore) -> None:
        super().__init__(kit)
        self._themes = themes  # imported styles (task 7.19)

    def build(self, layout: QVBoxLayout) -> Steps:
        theme = self.kit.section(layout, "Theme", titled=False)
        self.kit.row(
            theme,
            "Theme",
            control=self.kit.segmented(
                store.THEME,
                [
                    (store.Theme.LIGHT, "Light"),
                    (store.Theme.DARK, "Dark"),
                    (store.Theme.SYSTEM, "System"),
                ],
                "Theme",
            ),
            found_by=(
                "Light or dark version of the style. System follows your computer's day and night."
            ),
        )
        yield
        yield from self._build_styles(theme)
        yield
        note_text = self.kit.section(layout, "Note text")
        self.kit.row(
            note_text,
            "Text size",
            control=self.kit.combo(
                store.TEXT_SIZE, [(s, f"{s} px") for s in TEXT_SIZES], "Text size"
            ),
            found_by="Adjust note text without changing the rest of the app.",
        )
        self.kit.row(
            note_text,
            "Note font",
            control=self._font_control(),
            found_by="From the fonts on this computer. Headings keep their size and weight.",
        )
        self._build_language_fonts(note_text)
        yield
        cards = self.kit.section(layout, "Notebook cards")
        self.kit.row(  # task 9.18
            cards,
            "Card size",
            control=self.kit.segmented(
                store.CARD_SIZE,
                [(store.CardSize.COMPACT, "Compact"), (store.CardSize.LARGE, "Large")],
                "Card size",
            ),
            found_by="Compact or large cards on the Notebooks screen: more of a cover picture.",
        )
        yield
        motion = self.kit.section(layout, "Motion")
        self.kit.row(
            motion,
            "Play animated pictures",
            control=self.kit.toggle(store.ANIMATIONS, "Play animated pictures"),
            found_by="Animated covers and wallpapers play. Off shows their first frame.",
        )
        self.kit.row(  # task 7.8
            motion,
            "Interface motion",
            MOTION_TEXT,
            self.kit.combo(
                store.INTERFACE_MOTION,
                [
                    (store.Motion.SYSTEM, "Follow system"),
                    (store.Motion.FULL, "Full"),
                    (store.Motion.REDUCED, "Reduced"),
                    (store.Motion.OFF, "Off"),
                ],
                "Interface motion",
            ),
        )

    def _build_styles(self, theme: SettingsSection) -> Steps:
        """Task 7.6: Style, Accent and True black, under Theme."""
        self.style_picker = StylePicker()
        self.style_picker.picked.connect(
            lambda value: self.kit.set_from(
                self.style_picker.tiles[value],
                store.STYLE,
                store.STYLE.parse(value) or StyleName.DEFAULT,
            )
        )
        self.style_picker.import_requested.connect(self.import_theme)
        self.style_picker.export_requested.connect(self.export_style)
        self.style_picker.rename_requested.connect(self.rename_style)
        self.style_picker.remove_requested.connect(self.remove_style)
        self.style_row = self.kit.row(theme, "Style", found_by=STYLE_TEXT)
        self.style_row.add_details(self.style_picker)
        self.style_row.set_details_open(True)
        self._style_search()
        self.kit.controls[store.STYLE.key] = self.style_picker
        yield
        # Task 7.9: the student's own panel and text colours, in a pop-up of their own.
        self.customise_button = QPushButton("Customise…")
        self.customise_button.setObjectName("customiseButton")
        self.customise_button.setAutoDefault(False)
        self.customise_button.clicked.connect(self.open_customise)
        self.customise_row = self.kit.row(
            theme, "Customise", "Your own colours.", self.customise_button
        )
        self.kit.extra_search[self.customise_row] = (
            "colour panel side rail sidebar page pdf pane home background toolbar text opacity"
        )
        self.kit.refreshers.append(self._show_customise)
        self.accent_picker = AccentPicker()
        self.accent_picker.picked.connect(
            lambda value: self.kit.set_from(
                self.accent_picker.swatches[AccentName(value)], store.ACCENT, AccentName(value)
            )
        )
        self.accent_row = self.kit.row(
            theme, "Accent", control=self.accent_picker, found_by=ACCENT_TEXT
        )
        # Both know the page's width by the style cards: they need about the same room.
        self.style_picker.columns_changed.connect(
            lambda columns: self.accent_picker.set_wrapped(columns == 1)
        )
        self.accent_row.add_details(name_panel(self.accent_picker.name_label))
        self.accent_row.set_details_open(True)
        self.kit.extra_search[self.accent_row] = " ".join(a.label for a in ACCENTS.values())
        self.kit.controls[store.ACCENT.key] = self.accent_picker
        self.true_black_row = self.kit.row(
            theme,
            "True black",
            TRUE_BLACK_TEXT,
            self.kit.toggle(store.TRUE_BLACK, "True black"),
        )
        self.kit.refreshers.append(self._show_style)

    def _show_customise(self) -> None:
        text, warning = describe(self.prefs)
        self.kit.set_description(self.customise_row, text, warning=warning)

    @Slot()
    def open_customise(self) -> CustomisePopup | None:
        """Customise…: the pop-up; Done keeps what the student set."""
        if popup_open(self.screen):
            return None
        popup = CustomisePopup(self.prefs)
        popup.accepted.connect(lambda: self.prefs.set_customisation(popup.choice))
        show_popup(self.screen, popup)
        return popup

    def _style_search(self) -> None:
        self.kit.extra_search[self.style_row] = "import export theme vscode base16 base24 " + (
            " ".join(
                f"{s.label} {s.description} {s.credit.scheme if s.credit else ''}"
                f" {s.source.credit_line() if s.source else ''}"
                for s in all_styles()
            )
        )

    def _styles_changed(self) -> None:
        """The imported styles changed: show them, and let search find them."""
        self.style_picker.set_styles(all_styles())
        self._style_search()
        self._show_style()
        self._show_customise()

    @Slot()
    def import_theme(self) -> Popup | None:
        """Import theme…: pick a file, map it to a style, store it and make it the style
        in use. A file in a VS Code extension leads to the extension's real theme (a list
        to pick from when it has several). Says what was changed to keep it readable, or
        why the file can't be read."""
        if popup_open(self.screen):
            return None
        chosen = self._ask_theme_file(str(Path.home()))
        if not chosen:
            self.style_picker.import_tile.setFocus(Qt.FocusReason.OtherFocusReason)
            return None
        path = Path(chosen)
        choices = theme_choices(path)
        if len(choices.themes) > 1:
            picker = ThemeChoicePopup(choices)
            show_popup(self.screen, picker)

            def picked() -> None:  # after the overlay put the focus back
                if picker.chosen is not None:
                    self._import_path(picker.chosen.file, picker.chosen.label)

            picker.accepted.connect(picked)
            return picker
        if choices.themes:
            return self._import_path(choices.themes[0].file, choices.themes[0].label)
        return self._import_path(path)

    def _import_path(self, path: Path, label: str = "") -> Popup:
        try:
            imported = self._themes.import_file(path, [s.name for s in imported_styles()], label)
        except ThemeFileError as error:
            self.style_picker.import_tile.setFocus(Qt.FocusReason.OtherFocusReason)
            popup: Popup = MessagePopup(CANT_IMPORT_TITLE, str(error))
            popup.setObjectName("themeErrorPopup")
            show_popup(self.screen, popup)
            return popup
        style = imported.style
        set_imported_styles([*imported_styles(), style])
        self._styles_changed()
        self.prefs.set(store.STYLE, style.name)
        self.style_picker.focus_style(style.name)
        lines = imported.report()
        message = "\n".join(lines) if lines else IMPORTED_TEXT.format(name=style.label)
        popup = MessagePopup(IMPORTED_TITLE.format(name=style.label), message)
        popup.setObjectName("themeImportedPopup")
        show_popup(self.screen, popup)
        return popup

    def _ask_theme_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(
            self.screen, IMPORT_THEME_TITLE, start, THEME_FILTER
        )
        return path

    @Slot(str)
    def export_style(self, name: str) -> Path | None:
        """Export…: write the style in the app's own format where the student says."""
        style = style_of(name)
        start = Path.home() / f"{slug(style.label)}.json"
        chosen = self._ask_export_path(str(start))
        self.style_picker.focus_style(style.name)
        if not chosen:
            return None
        try:
            path = export_to(style, Path(chosen))
        except ThemeFileError as error:
            self.kit.set_description(self.style_row, str(error), warning=True)
            return None
        self.kit.set_description(self.style_row, EXPORTED_TEXT.format(name=style.label, path=path))
        return path

    def _ask_export_path(self, start: str) -> str:
        path, _filter = QFileDialog.getSaveFileName(
            self.screen, EXPORT_STYLE_TITLE, start, EXPORT_FILTER
        )
        return path

    @Slot(str)
    def rename_style(self, name: str) -> NamePopup | None:
        """Rename… an imported style."""
        style = style_of(name)
        if popup_open(self.screen) or not style.imported:
            return None
        popup = NamePopup(RENAME_STYLE_TITLE, style.label, "Rename")
        popup.setObjectName("renameStylePopup")

        def rename() -> None:
            if not popup.name:
                return
            try:
                renamed = self._themes.rename(style, popup.name)
            except ThemeFileError as error:
                self.kit.set_description(self.style_row, str(error), warning=True)
                return
            set_imported_styles(renamed if s.name == name else s for s in imported_styles())
            self._styles_changed()
            if self.prefs.get(store.STYLE) == name:
                self.prefs.changed.emit(store.STYLE.key)  # the label shows in other rows
            self.style_picker.focus_style(name)

        show_popup(self.screen, popup)
        # After the overlay's own slot has put the focus back, so it lands on the tile.
        popup.accepted.connect(rename)
        return popup

    @Slot(str)
    def remove_style(self, name: str) -> ConfirmPopup | None:
        """Remove an imported style, after asking; the style in use falls back to Default.
        The focus goes to the tile before it."""
        style = style_of(name)
        if popup_open(self.screen) or not style.imported:
            return None
        popup = ConfirmPopup(REMOVE_STYLE_TITLE.format(name=style.label), REMOVE_STYLE_MESSAGE,
                             "Remove")  # fmt: skip
        popup.setObjectName("removeStylePopup")

        def remove() -> None:
            names = list(self.style_picker.tiles)
            before = names[max(names.index(name) - 1, 0)]
            try:
                self._themes.remove(name)
            except ThemeFileError as error:
                self.kit.set_description(self.style_row, str(error), warning=True)
                return
            set_imported_styles(s for s in imported_styles() if s.name != name)
            if self.prefs.get(store.STYLE) == name:
                self.prefs.set(store.STYLE, StyleName.DEFAULT)
            self._styles_changed()
            self.style_picker.focus_style(before)

        show_popup(self.screen, popup)
        # After the overlay's own slot has put the focus back, so it lands on the tile.
        popup.accepted.connect(remove)
        return popup

    def _show_style(self) -> None:
        light = is_light(self.prefs.get(store.THEME).value)
        style = style_of(self.prefs.get(store.STYLE))
        if [s.name for s in all_styles()] != list(self.style_picker.tiles):
            self.style_picker.set_styles(all_styles())  # loaded after the screen was made
        self.style_picker.set_light(light)
        self.style_picker.set_value(style.name)
        self.accent_picker.set_style(style, light=light)
        self.accent_picker.set_value(self.prefs.get(store.ACCENT))

    def _font_control(self) -> QWidget:
        """The Note font list (task 6.11's setting), with a line in the chosen font that
        mixes Latin and CJK. A font no longer installed shows as Default, as it draws."""
        combo = self.kit.combo(
            store.NOTE_FONT,
            [("", DEFAULT_FONT_TEXT), *((f, f) for f in installed_families())],
            "Note font",
        )
        combo.setMaxVisibleItems(16)
        combo.setMinimumWidth(220)
        self.font_preview = QLabel(PREVIEW_TEXT)
        self.font_preview.setObjectName("fontPreview")
        self.font_preview.setAccessibleName("Font preview")

        def show() -> None:
            fonts = self._note_fonts()
            family = fonts.family
            # A style sheet, not setFont: the app's style sheet would win over setFont.
            sheet = f"font-family: '{family}';" if family else ""
            self.font_preview.setStyleSheet(sheet)
            self.font_preview.setText(fonts_html(PREVIEW_TEXT, fonts))

        self.kit.refreshers.append(show)
        holder = QWidget()
        holder.setObjectName("fontControl")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(combo)
        column.addWidget(self.font_preview)
        return holder

    def _note_fonts(self) -> NoteFonts:
        prefs = self.prefs
        return resolve_fonts(prefs.get(store.NOTE_FONT), prefs.get(store.LANGUAGE_FONTS))

    def _build_language_fonts(self, section: SettingsSection) -> None:
        """Task 9.7: a font for each language the student adds, listed under the row."""
        fonts = LanguageFontList(self.prefs)
        self.language_fonts = fonts
        row = self.kit.row(section, LANGUAGE_FONTS_TITLE, LANGUAGE_FONTS_TEXT, fonts.add)
        row.add_details(fonts)
        self.kit.extra_search[row] = " ".join(about.label for about in ABOUT.values())

        def refresh() -> None:
            fonts.refresh()
            row.set_details_open(bool(fonts.entries))

        self.kit.refreshers.append(refresh)

    def restyle(self) -> None:
        if hasattr(self, "style_picker"):  # System may have switched day and night
            self._show_style()
