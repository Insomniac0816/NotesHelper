"""The app's copies of the notemate's pictures (tasks 8.20, 8.21), in ``notemate/`` in
the library.

Choosing a picture copies it there, so the original may move or be deleted. The folder
keeps every file a set of pictures uses: ``prune`` deletes the rest (one removed from a
set, the notemate removed, or a Reset to defaults). A still is scaled down to
``MAX_SIDE``; an animated GIF or WebP is kept as it is
(``ui.library.cover_gallery.store_picture``).
"""

from __future__ import annotations

import contextlib
import hashlib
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
FILE_FILTER: Final = "Pictures (*.gif *.webp *.png *.jpg *.jpeg);;All files (*)"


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
            raise NotemateFileError(problem_text(source.name, reason)) from error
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
