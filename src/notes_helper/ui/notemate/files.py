"""The app's copies of the notemate's pictures (tasks 8.20-8.22), in ``notemate/`` in
the library.

Choosing a picture copies it there, so the original may move or be deleted. The folder
keeps every file a set of pictures uses: ``prune`` deletes the rest (one removed from a
set, the notemate removed, or a Reset to defaults). A picture from a notemate pack
(task 8.22) comes in as bytes, ``choose_data``. A still is scaled down to
``MAX_SIDE``; an animated GIF or WebP is kept as it is
(``ui.library.cover_gallery.store_picture``).
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Final

from notes_helper.db.files import NOTEMATE_DIR
from notes_helper.ui.library.cover_gallery import (
    UNREADABLE_MESSAGE as COVER_UNREADABLE,
)
from notes_helper.ui.library.cover_gallery import (
    CoverImageError,
    read_picture,
    store_picture,
)

MAX_SIDE: Final = 960  # twice the largest notemate, for sharp high-DPI screens
MAX_ANIMATED_BYTES: Final = 30 * 1024 * 1024
FORMATS_TEXT: Final = "Choose a GIF, WebP, PNG or JPEG."
VIDEO_MESSAGE: Final = f"Videos aren't supported. {FORMATS_TEXT}"
UNREADABLE_MESSAGE: Final = f"It can't be read as a picture. {FORMATS_TEXT}"
FILE_FILTER: Final = (
    "Pictures or a notemate pack (*.gif *.webp *.png *.jpg *.jpeg *.zip);;"
    "Notemate pack (*.zip);;All files (*)"
)


class NotemateFileError(Exception):
    """The file cannot be a notemate. ``str(error)`` is a message for the student."""


def problem_text(name: str, reason: str) -> str:
    """The message shown under Picture: '"clip.mp4" can't be shown. <reason>'."""
    return f'"{name}" can\'t be shown. {reason}'


class NotemateFiles:
    def __init__(self, library_dir: Path) -> None:
        self._dir = library_dir / NOTEMATE_DIR

    @property
    def folder(self) -> Path:
        return self._dir

    def path(self, file_name: str) -> Path:
        return self._dir / file_name

    def files(self) -> list[Path]:
        if not self._dir.is_dir():
            return []
        return sorted(f for f in self._dir.iterdir() if f.is_file())

    def choose(self, source: Path) -> str:
        """Copy ``source`` in and return its file name (the same picture twice: the same
        name). Raises ``NotemateFileError`` if it cannot be a notemate; nothing is left
        then. The other copies stay until ``prune``."""
        try:
            data = read_picture(source)
        except CoverImageError as error:
            raise NotemateFileError(problem_text(source.name, UNREADABLE_MESSAGE)) from error
        return self._store(data, source, source.name)

    def choose_data(self, data: bytes, name: str) -> str:
        """As ``choose``, for a picture read from a pack (task 8.22): ``name`` is the
        archive's name for it, used only in a message. It is checked from a temporary
        file under a name of the app's own, never from a path in the archive."""
        suffix = Path(name.replace("\\", "/")).suffix.casefold()
        if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
            suffix = ""
        with tempfile.TemporaryDirectory(
            prefix="notemate-pack-", ignore_cleanup_errors=True
        ) as folder:
            source = Path(folder) / f"picture{suffix}"
            try:
                source.write_bytes(data)
            except OSError as error:
                raise NotemateFileError(problem_text(name, UNREADABLE_MESSAGE)) from error
            return self._store(data, source, name)

    def _store(self, data: bytes, source: Path, shown: str) -> str:
        try:
            digest = hashlib.sha256(data).hexdigest()
            name = store_picture(
                data,
                source,
                self._dir,
                digest,
                max_side=MAX_SIDE,
                max_animated_bytes=MAX_ANIMATED_BYTES,
                video_message=VIDEO_MESSAGE,
            )
        except CoverImageError as error:
            reason = str(error)
            if reason == COVER_UNREADABLE:
                reason = UNREADABLE_MESSAGE
            raise NotemateFileError(problem_text(shown, reason)) from error
        return name

    def remove(self) -> None:
        """Delete every copy (the notemate is removed)."""
        self.prune(())

    def prune(self, keep: Iterable[str]) -> None:
        """Delete every file in the folder but those in ``keep``. A locked file waits for
        next time."""
        kept = set(keep)
        for file in self.files():
            if file.name not in kept:
                with contextlib.suppress(OSError):
                    file.unlink()
