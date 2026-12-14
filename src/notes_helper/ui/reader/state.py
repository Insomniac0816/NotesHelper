"""What the reader remembers between runs: view state kept in settings, never in the
database. Collapsed nodes and the scroll position are kept per note.

Without a ``QSettings`` (tests, or a window built without one) values live in memory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QSettings, QStandardPaths

from notes_helper.core.outline import decode_ids, encode_ids

TEXT_SIZE_SETTING: Final = "reader/text_size"  # pixels; set by the Settings screen (5.2)
SIDEBAR_SETTING: Final = "reader/sidebar_open"
DRAG_HANDLES_SETTING: Final = "editor/drag_handles"  # set by the Settings screen (5.2)
SELECT_BLOCKS_SETTING: Final = "editor/select_blocks"  # set by the Settings screen (5.2)
EXPORT_FOLDER_SETTING: Final = "export/folder"  # the last folder a note was exported to
DEFAULT_TEXT_SIZE: Final = 16
MIN_TEXT_SIZE: Final = 11
MAX_TEXT_SIZE: Final = 28


def collapsed_key(note_id: int) -> str:
    return f"reader/collapsed/{note_id}"


def scroll_key(note_id: int) -> str:
    return f"reader/scroll/{note_id}"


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

    def drag_handles(self) -> bool:
        """Edit mode shows a drag handle beside each node (on unless turned off)."""
        return _as_bool(self._get(DRAG_HANDLES_SETTING), True)

    def select_blocks(self) -> bool:
        """A node's whole block, its children included, is tinted when selected in edit
        mode and framed when focused while reading, rather than its own row alone (on
        unless turned off)."""
        return _as_bool(self._get(SELECT_BLOCKS_SETTING), True)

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

    def forget_note(self, note_id: int) -> None:
        """Drop everything kept for a deleted note."""
        self._remove(collapsed_key(note_id))
        self._remove(scroll_key(note_id))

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
