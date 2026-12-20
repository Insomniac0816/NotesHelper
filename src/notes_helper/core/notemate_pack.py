"""A notemate pack (task 8.22): one ``.zip`` that fills each state's set of pictures. No Qt.

The pack has one folder per state, ``idle/``, ``typing/``, ``happy/`` and ``sleeping/``
(any case); pictures at the top level count as Idle. A pack made by zipping a folder
(``cats/idle/...``) is read the same, without that one outer folder. In each state, a
file called ``main`` (``main.gif``, ``main.webp``...) is the main picture and the rest are
its variants; with no ``main``, the first in natural name order ("2" before "10") is the
main one. Idle holds up to 40 pictures from a pack, each reaction up to 4
(``core.notemate_idle.max_pictures``).

Safety: the archive is only read, entry by entry, into memory and with a size limit
(``MAX_ENTRY_BYTES``, the same as Add... takes); a pack with more than ``MAX_ENTRIES``
entries, or larger than ``MAX_PACK_BYTES`` in all, is not read at all. No path from the
archive is ever written: the app stores each picture under a name of its own. A folder or
a file the pack does not know is skipped and named (``Skipped``), never dropped silently;
only the clutter a computer adds by itself (``__MACOSX/``, ``.DS_Store``, ``Thumbs.db``) is
left out without a word.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import Final, Self

from notes_helper.core.notemate_idle import State

MAX_ENTRY_BYTES: Final = 30 * 1024 * 1024  # as an animated picture added by itself
MAX_ENTRIES: Final = 128  # a full pack (52 pictures) zipped on a Mac, its copies too
MAX_PACK_BYTES: Final = 512 * 1024 * 1024  # the pictures together, unpacked
PICTURE_SUFFIXES: Final = frozenset({".gif", ".webp", ".png", ".jpg", ".jpeg"})
VIDEO_SUFFIXES: Final = frozenset({".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv"})
MAIN_STEM: Final = "main"
_CLUTTER: Final = frozenset({".ds_store", "thumbs.db", "desktop.ini"})

# Why an entry was skipped (shown after its name).
UNKNOWN_REASON: Final = "not part of a pack."
VIDEO_REASON: Final = "can't be shown. Videos aren't supported."
TOO_BIG_REASON: Final = f"is larger than {MAX_ENTRY_BYTES // (1024 * 1024)} MB."
UNREADABLE_REASON: Final = "can't be read from the pack."
OVER_CAP_REASON: Final = "{state} already has {count} pictures."

NOT_A_PACK_MESSAGE: Final = "It isn't a zip file the app can read."
TOO_MANY_MESSAGE: Final = f"It holds more than {MAX_ENTRIES} files, so it isn't read."
TOO_LARGE_MESSAGE: Final = (
    f"It unpacks to more than {MAX_PACK_BYTES // (1024 * 1024)} MB, so it isn't read."
)
EMPTY_MESSAGE: Final = (
    "It has no pictures. Put them at the top, or in idle/, typing/, happy/ or sleeping/."
)
PACK_ORDER: Final = (State.IDLE, State.TYPING, State.HAPPY, State.SLEEPING)  # as Settings
STATE_NAMES: Final = {
    State.IDLE: "Idle",
    State.TYPING: "Typing",
    State.HAPPY: "Happy",
    State.SLEEPING: "Sleeping",
}


class PackError(Exception):
    """The pack cannot be read at all. ``str(error)`` is the reason, for the student."""


@dataclass(frozen=True)
class Skipped:
    """An entry left out, and why: shown as '"happy/clip.mp4" can't be shown...'."""

    name: str
    reason: str

    def text(self) -> str:
        return f'"{self.name}" {self.reason}'


@dataclass(frozen=True)
class Entry:
    name: str  # the archive's own name for it, as the student will recognise it
    size: int  # unpacked, as the archive says


@dataclass
class PackPlan:
    """Each state's pictures in the pack, main first, and what was skipped as it was
    read. The pictures are only names here: ``NotematePack.read`` gives their bytes."""

    sets: dict[State, list[Entry]] = field(default_factory=dict)
    skipped: list[Skipped] = field(default_factory=list)

    def states(self) -> list[State]:
        """The states the pack has pictures for, in Settings' order."""
        return [state for state in PACK_ORDER if self.sets.get(state)]


def natural_key(name: str) -> tuple[tuple[int, str, int], ...]:
    """Numbers read as numbers ("tap2" before "tap10"), case ignored."""
    parts = re.split(r"(\d+)", name.casefold())
    return tuple(
        (1, "", int(part)) if index % 2 else (0, part, 0) for index, part in enumerate(parts)
    )


def is_clutter(parts: Sequence[str]) -> bool:
    """Files a computer adds to a zip by itself: no one needs to hear about them."""
    return (
        parts[0] == "__MACOSX"
        or parts[-1].casefold() in _CLUTTER
        or any(part.startswith(".") for part in parts)
    )


def safe_parts(name: str) -> tuple[str, ...] | None:
    """The entry's path as parts, or None if it is unsafe: absolute, with a drive, or
    climbing out with "..". Backslashes count as separators (zips made on Windows)."""
    text = name.replace("\\", "/")
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        return None
    parts = tuple(part for part in PurePosixPath(text).parts if part not in ("", "."))
    if not parts or ".." in parts or any(":" in part for part in parts):
        return None
    return parts


def _state_folder(name: str) -> State | None:
    try:
        return State(name.casefold())
    except ValueError:
        return None


def plan_pack(entries: Iterable[tuple[str, int, bool]]) -> PackPlan:
    """Sort the archive's entries (name, unpacked size, is a folder) into states. A
    folder entry says nothing by itself; its files are sorted with the rest."""
    files: list[tuple[str, tuple[str, ...], int]] = []
    plan = PackPlan()
    for name, size, is_dir in entries:
        if is_dir:
            continue
        parts = safe_parts(name)
        if parts is None:
            plan.skipped.append(Skipped(name, UNKNOWN_REASON))
            continue
        if is_clutter(parts):
            continue
        files.append((name, parts, size))
    # A zipped folder: every file is inside one outer folder that is not a state.
    tops = {parts[0] for _name, parts, _size in files}
    if (
        len(tops) == 1
        and all(len(parts) > 1 for _name, parts, _size in files)
        and _state_folder(next(iter(tops))) is None
    ):
        files = [(name, parts[1:], size) for name, parts, size in files]
    found: dict[State, list[Entry]] = {}
    for name, parts, size in files:
        if len(parts) == 1:
            state: State | None = State.IDLE
        elif len(parts) == 2:
            state = _state_folder(parts[0])
        else:
            state = None
        suffix = Path(parts[-1]).suffix.casefold()
        if state is None:
            plan.skipped.append(Skipped(name, UNKNOWN_REASON))
        elif suffix in VIDEO_SUFFIXES:
            plan.skipped.append(Skipped(name, VIDEO_REASON))
        elif suffix not in PICTURE_SUFFIXES:
            plan.skipped.append(Skipped(name, UNKNOWN_REASON))
        elif size > MAX_ENTRY_BYTES:
            plan.skipped.append(Skipped(name, TOO_BIG_REASON))
        else:
            found.setdefault(state, []).append(Entry(name, size))
    for state in PACK_ORDER:
        pictures = found.get(state)
        if not pictures:
            continue

        def order(entry: Entry) -> tuple[bool, tuple[tuple[int, str, int], ...]]:
            leaf = PurePosixPath(entry.name.replace("\\", "/")).name
            return (Path(leaf).stem.casefold() != MAIN_STEM, natural_key(leaf))

        plan.sets[state] = sorted(pictures, key=order)
    return plan


class NotematePack:
    """An open pack: ``plan`` says what is in it; ``read`` gives one picture's bytes.
    Raises ``PackError`` if the file is no zip, or too big to read."""

    def __init__(self, path: Path) -> None:
        try:
            self._zip = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile, ValueError) as error:
            raise PackError(NOT_A_PACK_MESSAGE) from error
        try:
            infos = self._zip.infolist()
            if len(infos) > MAX_ENTRIES:
                raise PackError(TOO_MANY_MESSAGE)
            self.plan = plan_pack((i.filename, i.file_size, i.is_dir()) for i in infos)
            total = sum(e.size for pictures in self.plan.sets.values() for e in pictures)
            if total > MAX_PACK_BYTES:
                raise PackError(TOO_LARGE_MESSAGE)
            if not self.plan.sets:
                raise PackError(EMPTY_MESSAGE)
        except BaseException:
            self._zip.close()
            raise

    def read(self, entry: Entry) -> bytes | None:
        """The entry's bytes, read in memory and never past ``MAX_ENTRY_BYTES``; None if
        it cannot be read (damaged, encrypted, or larger than it said)."""
        try:
            with self._zip.open(entry.name) as stream:
                data = stream.read(MAX_ENTRY_BYTES + 1)
        except (OSError, zipfile.BadZipFile, RuntimeError, ValueError, EOFError):
            return None
        if len(data) > MAX_ENTRY_BYTES:
            return None
        return data

    def close(self) -> None:
        self._zip.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()
