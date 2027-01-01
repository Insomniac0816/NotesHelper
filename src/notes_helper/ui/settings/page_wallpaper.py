"""Settings > Wallpaper (tasks 5.2 and 7.5)."""

from __future__ import annotations

from functools import partial
from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.overlay import (
    popup_open,
    show_popup,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import (
    PercentField,
    SettingRow,
    SettingsSection,
)
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps
from notes_helper.ui.settings.store import Place, Setting
from notes_helper.ui.settings.wallpaper import (
    PLACE_NAMES,
    ChooseWallpaperPopup,
    ChooseWallpaperSetPopup,
    WallpaperGallery,
    WallpaperPreview,
    set_count_text,
)

SPEED_LABELS: Final = {30: "30 seconds", 60: "1 minute", 300: "5 minutes", 900: "15 minutes"}
ROTATION_TEXT: Final = (
    "Default shows one picture. Cycle shows the next picture of a set each time the "
    "Notebooks screen opens; Slideshow changes it while the screen is open."
)
SPEED_TEXT: Final = "Time before the next picture."


class WallpaperPage(Page):
    """The picture behind Home and behind a notebook, and the rotation of Home's."""

    def __init__(self, kit: PageKit, wallpapers: WallpaperGallery) -> None:
        super().__init__(kit)
        self._wallpapers = wallpapers
        self.previews: dict[Place, WallpaperPreview] = {}
        self.choose_buttons: dict[Place, QPushButton] = {}
        self.home_set_button: QPushButton | None = None
        self.home_set_row: SettingRow | None = None
        self.home_speed_row: SettingRow | None = None
        self.sliders: dict[tuple[Place, str], QSlider] = {}
        self.percent_fields: dict[tuple[Place, str], PercentField] = {}

    def build(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(
            "Your own picture behind the app. Cards, the sidebar and the reading column "
            "keep their surfaces, so text never sits on the bare picture."
        )
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        descriptions = {
            Place.HOME: (
                "Behind the Notebooks screen. Cycle and Slideshow show it while their set "
                "has fewer than two pictures."
            ),
            Place.NOTEBOOK: "Inside a notebook: its notes, the reader and edit mode.",
        }
        for place in Place:
            yield
            section = self.kit.section(layout, PLACE_NAMES[place])
            preview = WallpaperPreview()
            choose = QPushButton("Choose…")
            choose.setObjectName("chooseWallpaper")
            choose.setAccessibleName(f"Choose the {PLACE_NAMES[place].lower()} wallpaper")
            choose.clicked.connect(lambda _=False, p=place: self.choose_wallpaper(p))
            holder = QWidget()
            holder.setObjectName("wallpaperControl")
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(14)
            row.addWidget(preview)
            row.addWidget(choose, 0, Qt.AlignmentFlag.AlignVCenter)
            self.previews[place] = preview
            self.choose_buttons[place] = choose
            self.kit.row(section, "Picture", descriptions[place], holder)
            if place is Place.HOME:
                self._build_rotation(section)
            keys = store.WALLPAPER[place]
            self.kit.row(
                section,
                "Opacity",
                control=self._slider(place, "opacity", keys.opacity, 100),
                found_by="How much of the picture shows. Lower fades it into the background.",
            )
            self.kit.row(
                section,
                "Dimness",
                "Darkens the picture, in Light and Dark.",
                self._slider(place, "dim", keys.dim, store.MAX_DIM),
            )
            self.kit.refreshers.append(partial(self._show_preview, place))

    def _build_rotation(self, section: SettingsSection) -> None:
        """Task 7.5: the Home wallpaper's mode, the set of pictures for Cycle and
        Slideshow, and the Slideshow's speed. The set and speed rows show only when they
        count."""
        self.kit.row(
            section,
            "Rotation",
            ROTATION_TEXT,
            self.kit.segmented(
                store.HOME_ROTATION,
                [
                    (store.Rotation.DEFAULT, "Default"),
                    (store.Rotation.CYCLE, "Cycle"),
                    (store.Rotation.SLIDESHOW, "Slideshow"),
                ],
                "Homepage wallpaper rotation",
            ),
        )
        button = QPushButton("Choose…")
        button.setObjectName("chooseWallpaperSet")
        button.setAccessibleName("Choose the pictures to rotate")
        button.clicked.connect(self.choose_home_set)
        self.home_set_button = button
        self.home_set_row = self.kit.row(section, "Pictures", "", button)
        self.home_speed_row = self.kit.row(
            section,
            "Speed",
            control=self.kit.combo(
                store.HOME_SPEED,
                [(seconds, SPEED_LABELS[seconds]) for seconds in store.SLIDESHOW_SPEEDS],
                "Slideshow speed",
            ),
            found_by=SPEED_TEXT,
        )
        self.kit.refreshers.append(self._show_rotation)

    def _show_rotation(self) -> None:
        mode = self.prefs.get(store.HOME_ROTATION)
        count = len(self._home_pictures())
        if self.home_set_row is not None:
            self.home_set_row.setVisible(mode is not store.Rotation.DEFAULT)
            self.kit.set_description(self.home_set_row, set_count_text(count), warning=count < 2)
        if self.home_speed_row is not None:
            self.home_speed_row.setVisible(mode is store.Rotation.SLIDESHOW)

    def _home_pictures(self) -> tuple[str, ...]:
        """The Home set's pictures still in the gallery."""
        return tuple(n for n in self.prefs.home_set() if self._wallpapers.path(n).is_file())

    def _drop_removed_pictures(self) -> None:
        """A picture taken out of the gallery leaves the Home set too."""
        kept = self._home_pictures()
        if kept != self.prefs.home_set():
            self.prefs.set_home_set(kept)
        self.screen.refresh()

    def choose_home_set(self) -> ChooseWallpaperSetPopup | None:
        """Open the pop-up that ticks the pictures to rotate; Save keeps the set."""
        if popup_open(self.screen):
            return None
        window = (
            self.screen.window().size()
            if self.screen.window() is not self.screen
            else QSize(1280, 800)
        )
        popup = ChooseWallpaperSetPopup(self._wallpapers, self.prefs.home_set(), window)
        popup.accepted.connect(lambda: self.prefs.set_home_set(popup.chosen))
        popup.accepted.connect(self._drop_removed_pictures)
        popup.rejected.connect(self._drop_removed_pictures)
        show_popup(self.screen, popup)
        return popup

    def _slider(self, place: Place, name: str, setting: Setting[int], top: int) -> QWidget:
        title = "Dimness" if name == "dim" else name.capitalize()
        field = PercentField(top, f"{PLACE_NAMES[place]} {title.lower()}")
        field.changed.connect(lambda number: self.prefs.set(setting, number))
        self.kit.refreshers.append(lambda: field.set_value(self.prefs.get(setting)))
        self.sliders[(place, name)] = field.slider
        self.percent_fields[(place, name)] = field
        return field

    def _show_preview(self, place: Place) -> None:
        wallpaper = self.prefs.wallpaper(place)
        path = self._wallpapers.path(wallpaper.file) if wallpaper.file else None
        self.previews[place].set_wallpaper(path, wallpaper)
        self.choose_buttons[place].setText("Change…" if wallpaper.file else "Choose…")

    def choose_wallpaper(self, place: Place) -> ChooseWallpaperPopup | None:
        """Open the Choose… pop-up; Save sets the place's wallpaper."""
        if popup_open(self.screen):
            return None
        window = (
            self.screen.window().size()
            if self.screen.window() is not self.screen
            else QSize(1280, 800)
        )
        popup = ChooseWallpaperPopup(place, self._wallpapers, self.prefs.wallpaper(place), window)
        popup.accepted.connect(
            lambda: self.prefs.set_wallpaper_file(place, popup.picked, popup.focus_point)
        )
        popup.accepted.connect(self._drop_removed_pictures)
        popup.rejected.connect(self._drop_removed_pictures)
        show_popup(self.screen, popup)
        return popup
