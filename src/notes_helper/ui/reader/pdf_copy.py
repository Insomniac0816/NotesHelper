"""Open in PDF viewer (task 5.8) and Open original (task 8.5): a read-only copy of a note's
kept PDF, PowerPoint or Word file in a temporary folder, named after the note, for the program
the system opens it with. Annotating or saving there
never changes the library copy. No Qt here: the reader opens the copy.

Old copies are deleted at startup (``remove_old_copies``); one still open in a viewer
cannot be deleted on Windows and is left for the next start.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Final

COPIES_FOLDER: Final = "notes-helper-pdf-copies"
DEFAULT_NAME: Final = "Original"
MAX_NAME: Final = 100
_UNSAFE: Final = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_RESERVED: Final = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10))}
)
_READ_ONLY: Final = stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH


def copies_folder() -> Path:
    """Where the copies go: a folder of the user's temporary folder."""
    return Path(tempfile.gettempdir()) / COPIES_FOLDER


def safe_file_name(title: str) -> str:
    """``title`` as a file name that works on Windows and macOS: no reserved characters
    or names, no trailing dot or space, at most ``MAX_NAME`` characters."""
    name = _UNSAFE.sub("_", title).strip()
    name = " ".join(name.split())[:MAX_NAME].rstrip(". ")
    if not name:
        return DEFAULT_NAME
    if name.split(".")[0].upper() in _RESERVED:
        name = f"_{name}"
    return name


def _writable(path: Path) -> None:
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def _remove(path: Path) -> bool:
    """Delete a copy (read-only, so made writable first). False if it is in use."""
    try:
        _writable(path)
        path.unlink()
    except OSError:
        with contextlib.suppress(OSError):
            os.chmod(path, _READ_ONLY)
        return False
    return True


def make_copy(source: Path, title: str, folder: Path | None = None) -> Path:
    """Copy ``source`` to ``folder`` as ``<title>.pdf`` (made safe; or its own ending) and
    mark it read-only. An older copy of that name is replaced, unless a viewer still has it
    open: then the copy is ``<title> (2).pdf``, and so on. Raises ``OSError`` if the copy fails."""
    folder = copies_folder() if folder is None else folder
    folder.mkdir(parents=True, exist_ok=True)
    name = safe_file_name(title)
    ending = source.suffix.lower()
    target = folder / f"{name}{ending}"
    number = 2
    while target.exists() and not _remove(target):
        target = folder / f"{name} ({number}){ending}"
        number += 1
    shutil.copyfile(source, target)
    os.chmod(target, _READ_ONLY)
    return target


def remove_old_copies(folder: Path | None = None) -> int:
    """Delete the copies left from earlier runs, ignoring any still open. Returns how
    many were deleted."""
    folder = copies_folder() if folder is None else folder
    if not folder.is_dir():
        return 0
    return sum(1 for path in folder.iterdir() if path.is_file() and _remove(path))
