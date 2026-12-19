"""What the reader remembers between runs: view state kept in settings, never in the
database. The note last open is kept per notebook. Collapsed nodes and the scroll
position are kept per note, and so are the PDF
pane's page and zoom (task 5.8); the PDF view mode and the split's divider are for the app.

Without a ``QSettings`` (tests, or a window built without one) values live in memory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QSettings, QStandardPaths

from notes_helper.core.outline import decode_ids, encode_ids
from notes_helper.core.settings_defs import (  # task 7.4: kept with the settings
    DEFAULT_TEXT_SIZE as DEFAULT_TEXT_SIZE,
)
from notes_helper.core.settings_defs import DRAG_HANDLES_SETTING as DRAG_HANDLES_SETTING
from notes_helper.core.settings_defs import MAX_TEXT_SIZE as MAX_TEXT_SIZE
from notes_helper.core.settings_defs import MIN_TEXT_SIZE as MIN_TEXT_SIZE
from notes_helper.core.settings_defs import SELECT_BLOCKS_SETTING as SELECT_BLOCKS_SETTING
from notes_helper.core.settings_defs import TEXT_SIZE_SETTING as TEXT_SIZE_SETTING
from notes_helper.ui.reader.pdf_place import (
    HALF_AND_HALF,
    PdfMode,
    PdfPlace,
    ScrollMode,
    clamp_share,
)

SIDEBAR_SETTING: Final = "reader/sidebar_open"
OUTLINE_SETTING: Final = "reader/outline_open"  # task 6.3: the outline is on
EXPORT_FOLDER_SETTING: Final = "export/folder"  # the last folder a note was exported to
EXPORT_FORMAT_SETTING: Final = "export/format"  # task 7.13: "markdown" or "pdf", as last used
PDF_MODE_SETTING: Final = "reader/pdf_mode"  # task 5.8: Notes only, Split or PDF only
SPLIT_SETTING: Final = "reader/pdf_split"  # the note's share of Split's width
PDF_SCROLL_SETTING: Final = "reader/pdf_scroll"  # one page at a time, or Continuous


def collapsed_key(note_id: int) -> str:
    return f"reader/collapsed/{note_id}"


def scroll_key(note_id: int) -> str:
    return f"reader/scroll/{note_id}"


def hoist_key(note_id: int) -> str:
    return f"reader/hoist/{note_id}"


def pdf_place_key(note_id: int) -> str:
    return f"reader/pdf_place/{note_id}"


def last_note_key(notebook_id: int) -> str:
    return f"reader/last_note/{notebook_id}"


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    if isinstance(value, int):
        return value != 0
    return default


class ReaderState:
    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings
        self._memory: dict[str, object] = {}

    def _get(self, key: str) -> object:
        if self._settings is None:
            return self._memory.get(key)
        return self._settings.value(key)

    def _set(self, key: str, value: object) -> None:
        if self._settings is None:
            self._memory[key] = value
        else:
            self._settings.setValue(key, value)

    def _remove(self, key: str) -> None:
        if self._settings is None:
            self._memory.pop(key, None)
        else:
            self._settings.remove(key)

    # Reading layout

    def text_size(self) -> int:
        """The reader's body text size in pixels; headings and titles scale from it."""
        value = self._get(TEXT_SIZE_SETTING)
        try:
            size = int(str(value)) if value is not None else DEFAULT_TEXT_SIZE
        except ValueError:
            size = DEFAULT_TEXT_SIZE
        return min(max(size, MIN_TEXT_SIZE), MAX_TEXT_SIZE)

    def sidebar_open(self) -> bool:
        return _as_bool(self._get(SIDEBAR_SETTING), True)

    def set_sidebar_open(self, open_: bool) -> None:
        self._set(SIDEBAR_SETTING, open_)

    def outline_open(self) -> bool:
        """The open note's outline folds out in the sidebar (task 6.3); off until turned on."""
        return _as_bool(self._get(OUTLINE_SETTING), False)

    def set_outline_open(self, open_: bool) -> None:
        self._set(OUTLINE_SETTING, open_)

    def drag_handles(self) -> bool:
        """Edit mode shows a drag handle beside each node (on unless turned off)."""
        return _as_bool(self._get(DRAG_HANDLES_SETTING), True)

    def select_blocks(self) -> bool:
        """A node's whole block, its children included, is tinted when selected in edit
        mode and framed when focused while reading, rather than its own row alone (on
        unless turned off)."""
        return _as_bool(self._get(SELECT_BLOCKS_SETTING), True)

    # The original PDF (task 5.8)

    def pdf_mode(self) -> PdfMode:
        value = self._get(PDF_MODE_SETTING)
        try:
            return PdfMode(str(value)) if value is not None else PdfMode.NOTES
        except ValueError:
            return PdfMode.NOTES

    def set_pdf_mode(self, mode: PdfMode) -> None:
        self._set(PDF_MODE_SETTING, mode.value)

    def pdf_scroll_mode(self) -> ScrollMode:
        value = self._get(PDF_SCROLL_SETTING)
        try:
            return ScrollMode(str(value)) if value is not None else ScrollMode.SINGLE
        except ValueError:
            return ScrollMode.SINGLE

    def set_pdf_scroll_mode(self, mode: ScrollMode) -> None:
        self._set(PDF_SCROLL_SETTING, mode.value)

    def split_share(self) -> float:
        """The note's share of the width in Split (the divider's place)."""
        value = self._get(SPLIT_SETTING)
        try:
            return clamp_share(float(str(value))) if value is not None else HALF_AND_HALF
        except ValueError:
            return HALF_AND_HALF

    def set_split_share(self, share: float) -> None:
        self._set(SPLIT_SETTING, f"{clamp_share(share):.4f}")

    def pdf_place(self, note_id: int) -> PdfPlace:
        """Where the PDF pane was left in the note's PDF: page and zoom."""
        return PdfPlace.decode(self._get(pdf_place_key(note_id))) or PdfPlace()

    def has_pdf_place(self, note_id: int) -> bool:
        return PdfPlace.decode(self._get(pdf_place_key(note_id))) is not None

    def set_pdf_place(self, note_id: int, place: PdfPlace) -> None:
        self._set(pdf_place_key(note_id), place.encode())

    # Per notebook

    def last_note(self, notebook_id: int) -> int | None:
        """The note the notebook was last left on, or None."""
        value = self._get(last_note_key(notebook_id))
        try:
            return int(value) if isinstance(value, str | int) and value != "" else None
        except ValueError:
            return None

    def set_last_note(self, notebook_id: int, note_id: int) -> None:
        self._set(last_note_key(notebook_id), str(note_id))

    # Per note

    def collapsed(self, note_id: int) -> set[int]:
        return decode_ids(self._get(collapsed_key(note_id)))

    def set_collapsed(self, note_id: int, ids: set[int]) -> None:
        if ids:
            self._set(collapsed_key(note_id), encode_ids(ids))
        else:
            self._remove(collapsed_key(note_id))

    def scroll(self, note_id: int) -> tuple[int, int] | None:
        """Where the note was left: the node at the top of the page, and how far past
        its top the page was scrolled (pixels)."""
        value = self._get(scroll_key(note_id))
        if not isinstance(value, str):
            return None
        node, _, offset = value.partition(":")
        try:
            return int(node), max(int(offset or 0), 0)
        except ValueError:
            return None

    def set_scroll(self, note_id: int, node_id: int, offset: int) -> None:
        self._set(scroll_key(note_id), f"{node_id}:{max(offset, 0)}")

    def clear_scroll(self, note_id: int) -> None:
        self._remove(scroll_key(note_id))

    def hoist(self, note_id: int) -> int | None:
        """The node the note was left hoisted on (task 6.2), or None."""
        value = self._get(hoist_key(note_id))
        try:
            return int(value) if isinstance(value, str | int) and value != "" else None
        except ValueError:
            return None

    def set_hoist(self, note_id: int, node_id: int | None) -> None:
        if node_id is None:
            self._remove(hoist_key(note_id))
        else:
            self._set(hoist_key(note_id), str(node_id))

    def forget_note(self, note_id: int) -> None:
        """Drop everything kept for a deleted note."""
        self._remove(collapsed_key(note_id))
        self._remove(scroll_key(note_id))
        self._remove(hoist_key(note_id))
        self._remove(pdf_place_key(note_id))

    # Export

    def export_folder(self) -> Path:
        """Where the next Markdown export goes: the last folder used, if it is still there,
        else the Documents folder."""
        value = self._get(EXPORT_FOLDER_SETTING)
        if isinstance(value, str) and value and Path(value).is_dir():
            return Path(value)
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        return Path(documents) if documents else Path.home()

    def set_export_folder(self, folder: Path) -> None:
        self._set(EXPORT_FOLDER_SETTING, str(folder))

    def export_format(self) -> str:
        """The format the export pop-up starts on: the one used last, else Markdown."""
        value = self._get(EXPORT_FORMAT_SETTING)
        return value if value in ("markdown", "pdf") else "markdown"

    def set_export_format(self, value: str) -> None:
        self._set(EXPORT_FORMAT_SETTING, value)
