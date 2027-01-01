"""Settings > Storage, without its backups (``page_backup``)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtGui import (
    QDesktopServices,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QPushButton,
    QVBoxLayout,
)

from notes_helper.core.bin import BIN_DAY_CHOICES
from notes_helper.core.versions import MOST_CHOICES, RECENT_DAY_CHOICES
from notes_helper.db.repository import Repository
from notes_helper.ui.settings import store
from notes_helper.ui.settings.backup import BackupManager
from notes_helper.ui.settings.page_backup import NO_FOLDER_TEXT, BackupPart
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps
from notes_helper.ui.themed import (
    set_icon,
)

BIN_PLACE: Final = ("storage", 2)  # its category, and which section of it
DATA_FOLDER_WORDS: Final = "where are my notes location move library files disk"
DATA_FOLDER_TEXT: Final = (
    "The files here are the app's own copies of your lectures and pictures. Changing or "
    "deleting them can break notes; your original files are never touched. The folder "
    "can't be moved: a database in a cloud-synced folder can be corrupted."
)
FOLDER_MISSING_TEXT: Final = "Folder missing — using the last folder used"
CHOOSE_EXPORT_TITLE: Final = "Choose the export folder"
HISTORY_KEPT_TEXT: Final = "The versions of every note, together."


def history_text(count: int, size: int) -> str:
    """The Space used row: "12 versions, 340 KB. The versions of every note, together."."""
    if count == 0:
        return f"No versions yet. {HISTORY_KEPT_TEXT}"
    amount = f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} MB"
    if size < 1024:
        amount = f"{size} bytes"
    noun = "version" if count == 1 else "versions"
    return f"{count} {noun}, {amount}. {HISTORY_KEPT_TEXT}"


class StoragePage(Page):
    """The data folder, the version history's limits and the export folder; then the backups."""

    def __init__(
        self,
        kit: PageKit,
        library_dir: Path,
        repo: Repository | None,
        backups: BackupManager | None,
    ) -> None:
        super().__init__(kit)
        self._library_dir = library_dir
        self._repo = repo
        self.backup = BackupPart(kit, backups)
        # How many versions there are and their size: read once each time Settings opens, not at
        # every change, as it goes through the whole history (task 9.17).
        self.history: tuple[int, int] | None = None

    def build(self, layout: QVBoxLayout) -> Steps:
        data = self.kit.section(layout, "Data folder")
        self.open_folder_button = QPushButton("Open folder")
        self.open_folder_button.setObjectName("openFolder")
        set_icon(self.open_folder_button, "open_external", "text", 18)
        self.open_folder_button.clicked.connect(self.open_data_folder)
        self.data_folder_row = self.kit.row(
            data, str(self._library_dir), DATA_FOLDER_TEXT, self.open_folder_button
        )
        self.kit.other_words[self.data_folder_row] = DATA_FOLDER_WORDS
        self.data_folder_row.title_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        yield
        history = self.kit.section(layout, "Version history")
        day_names = {1: "1 day", 7: "7 days", 30: "30 days"}
        self.kit.row(
            history,
            "Keep every version for",
            "Then one a day for a month, then one a week. Named versions are always kept.",
            self.kit.combo(
                store.HISTORY_DAYS,
                [(d, day_names.get(d, f"{d} days")) for d in RECENT_DAY_CHOICES],
                "Keep every version for",
            ),
        )
        self.kit.row(
            history,
            "Most versions per note",
            "Past this, a note's oldest versions go first. Named versions don't count.",
            self.kit.combo(
                store.HISTORY_MOST,
                [*((n, f"{n} versions") for n in MOST_CHOICES), (0, "No limit")],
                "Most versions per note",
            ),
        )
        self.history_row = self.kit.row(history, "Space used", HISTORY_KEPT_TEXT)
        self.kit.refreshers.append(self._show_history_size)
        yield
        bin_ = self.kit.section(layout, "Bin")
        self.kit.row(
            bin_,
            "Delete for good after",
            control=self.kit.combo(
                store.BIN_KEEP,
                [(days, f"{days} days" if days else "Never") for days in BIN_DAY_CHOICES],
                "Delete for good after",
            ),
            found_by="Deleted notes, notebooks and concept maps stay in the bin until then.",
        )
        yield
        export = self.kit.section(layout, "Export", titled=False)
        self.kit.row(
            export,
            "Export folder",
            control=self.kit.combo(
                store.EXPORT_FOLDER,
                [
                    (store.ExportFolder.LAST, "The last folder used"),
                    (store.ExportFolder.FIXED, "Always this folder"),
                ],
                "Export folder",
                self._pick_export_mode,
            ),
            found_by="Where Markdown exports are saved first.",
        )
        self.export_choose_button = QPushButton("Choose…")
        self.export_choose_button.setAccessibleName(CHOOSE_EXPORT_TITLE)
        self.export_choose_button.clicked.connect(self.choose_export_folder)
        self.export_folder_row = self.kit.row(
            export, "Folder", NO_FOLDER_TEXT, self.export_choose_button
        )
        self.kit.refreshers.append(self._show_export_folder)
        yield
        yield from self.backup.build(layout)

    def _show_history_size(self) -> None:
        """How much the notes' version history (task 6.1) takes in the library."""
        if self.history is None:
            self.history = self._repo.history_size() if self._repo is not None else (0, 0)
        count, size = self.history
        self.history_row.description_label.setText(history_text(count, size))

    def _show_export_folder(self) -> None:
        """The Folder row: the chosen folder's path, "None chosen", or a warning if the
        folder is gone (exports then fall back to the last folder used)."""
        fixed = self.prefs.get(store.EXPORT_FIXED_FOLDER)
        always = self.prefs.get(store.EXPORT_FOLDER) is store.ExportFolder.FIXED
        missing = bool(fixed) and not Path(fixed).is_dir()
        label = self.export_folder_row.description_label
        label.setText(f"{fixed}\n{FOLDER_MISSING_TEXT}" if missing else fixed or NO_FOLDER_TEXT)
        label.setProperty("warning", missing and always)
        label.style().unpolish(label)
        label.style().polish(label)
        self.export_folder_row.setEnabled(always)

    @property
    def export_folder_missing(self) -> bool:
        """True while the Folder row shows the missing-folder warning."""
        return self.export_folder_row.description_label.property("warning") is True

    def _pick_export_mode(self, mode: store.ExportFolder) -> None:
        """ "Always this folder" with no folder chosen opens the folder picker first;
        cancelling it leaves the setting on "The last folder used"."""
        mode = store.ExportFolder(mode)  # the drop-down gives back plain text
        unset = not self.prefs.get(store.EXPORT_FIXED_FOLDER)
        if mode is store.ExportFolder.FIXED and unset and not self.choose_export_folder():
            self.kit.combo_refreshers[store.EXPORT_FOLDER.key]()  # back to what is set
            return
        self.prefs.set(store.EXPORT_FOLDER, mode)

    @Slot()
    def choose_export_folder(self) -> bool:
        """Ask for the export folder; False if the picker was cancelled."""
        start = self.prefs.get(store.EXPORT_FIXED_FOLDER)
        folder = self._ask_folder(start if start and Path(start).is_dir() else str(Path.home()))
        if folder:
            self.prefs.set(store.EXPORT_FIXED_FOLDER, folder)
        return bool(folder)

    def _ask_folder(self, start: str) -> str:
        return QFileDialog.getExistingDirectory(self.screen, CHOOSE_EXPORT_TITLE, start)

    @Slot()
    def open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._library_dir)))
