"""Clearing, at each start, what nothing in the library uses any more (tasks 5.10 and 9.2).

- ``notes/<id>/`` folders whose note no longer exists: a file was locked as it was deleted
- the ``.importing/`` staging folder of an import that never finished
- files in a note's ``images/`` folder that no node, draft, version or placed row refers to
- the last texts of deleted rows that no board shows any more (task 8.11)

Reading every version takes about a second for a long history, so it happens while the app is
already in use. ``Leftovers`` is made before that: it lists the files there are and holds a view
of the database at that moment. ``remove`` then takes only what was there and unused at that
moment, when no undo history was alive, so an Undo never misses anything.

SQLite gives a new note the id of a deleted one, so a listed path can come into use. So each
delete happens under the database's write lock, after another look that nothing in the library
uses it now and that the file is the one that was listed.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.db.files import FILES_LOCK, IMAGES_DIR, NOTES_DIR, STAGING_DIR, normal_path
from notes_helper.db.repository import Repository

BATCH: Final = 50  # pictures deleted under one lock: the app's own writes wait for it

Stamp = tuple[int, int]
"""A file's size and time of its last change: another file at the same path has another one."""


@dataclass
class _Folder:
    path: Path
    files: dict[Path, Stamp] = field(default_factory=dict)  # those in its folders too
    folders: list[Path] = field(default_factory=list)  # each after the one it is in


class Leftovers:
    """``repo`` needs a connection of its own, unless ``remove`` is called right away. Made on
    one thread, it may be used on another (``connect(any_thread=True)``)."""

    def __init__(self, repo: Repository, library_dir: Path) -> None:
        self._repo = repo
        self._orphans: list[tuple[int, _Folder]] = []  # by the id of the note that is gone
        self._pictures: dict[str, tuple[Path, Stamp]] = {}  # by the path stored for each
        self._staging: _Folder | None = None
        repo.hold_view()
        try:
            self._list(library_dir)
        except BaseException:
            repo.release_view()
            raise

    def _list(self, library_dir: Path) -> None:
        known = self._repo.note_ids()
        for entry in _entries(library_dir / NOTES_DIR):
            if not entry.name.isdigit() or not entry.is_dir():
                continue
            path = Path(entry.path)
            if int(entry.name) not in known:
                self._orphans.append((int(entry.name), _listed(path)))
                continue
            stored = PurePosixPath(NOTES_DIR, entry.name, IMAGES_DIR)
            for file in _entries(path / IMAGES_DIR):
                if file.is_file():
                    self._pictures[str(stored / file.name)] = Path(file.path), _stamp(file.stat())
        staging = library_dir / STAGING_DIR
        if staging.is_dir():
            self._staging = _listed(staging)

    def remove(self, stopped: Callable[[], bool] = lambda: False) -> list[Path]:
        """Delete what was unused when this was made, and return the folders and pictures
        found. A file that is locked stays, to be tried again next time. Once ``stopped()``
        it ends soon, and the next start goes on. Call it once."""
        found: list[Path] = []
        self._repo.stop_when(stopped)
        try:
            for path in self._remove():
                found.append(path)
                if stopped():
                    break
        except sqlite3.OperationalError:
            if not stopped():
                raise
        finally:
            self._repo.release_view()
            self._repo.stop_when(lambda: False)
        return found

    def _remove(self) -> Iterator[Path]:
        repo = self._repo
        rows = repo.unplaced_rows()
        unused: list[str] = []
        if self._pictures:
            used = {normal_path(path) for path in repo.image_paths(without=rows)}
            unused = [stored for stored in self._pictures if stored not in used]
        repo.release_view()  # from here on, the library as it is now

        if rows:
            with repo.write_lock():
                repo.forget_rows(rows & repo.unplaced_rows())  # one may be placed again
        for note_id, folder in self._orphans:
            with repo.write_lock():
                if note_id not in repo.note_ids():
                    _delete(folder)
                    yield folder.path
        if self._staging is not None:
            _delete(self._staging)
            yield self._staging.path
        for start in range(0, len(unused), BATCH):
            with repo.write_lock():
                used = {normal_path(path) for path in repo.image_paths(versions=False)}
                for stored in unused[start : start + BATCH]:
                    path, stamp = self._pictures[stored]
                    if stored not in used and _delete_file(path, stamp):
                        yield path


def _entries(folder: Path) -> list[os.DirEntry[str]]:
    """What is in ``folder``; nothing if it is not there."""
    try:
        with os.scandir(folder) as found:
            return list(found)
    except (FileNotFoundError, NotADirectoryError):
        return []


def _stamp(stat: os.stat_result) -> Stamp:
    return stat.st_size, stat.st_mtime_ns


def _listed(path: Path) -> _Folder:
    result = _Folder(path, folders=[path])
    for folder in result.folders:  # grows as folders are found
        for entry in _entries(folder):
            if entry.is_junction():  # leads out of the library
                continue
            if entry.is_dir(follow_symlinks=False):
                result.folders.append(Path(entry.path))
            else:
                result.files[Path(entry.path)] = _stamp(entry.stat(follow_symlinks=False))
    return result


def _delete(folder: _Folder) -> None:
    """Delete the files listed, then the folders listed that are empty now."""
    for path, stamp in folder.files.items():
        _delete_file(path, stamp)
    with FILES_LOCK:
        for path in reversed(folder.folders):
            with contextlib.suppress(OSError):
                path.rmdir()


def _delete_file(path: Path, stamp: Stamp) -> bool:
    """Delete the file if it is still the one listed. False if it is another one, or gone."""
    with FILES_LOCK:
        try:
            if _stamp(path.lstat()) != stamp:
                return False
            path.unlink()
        except FileNotFoundError:
            return False
        except OSError:  # locked: next time
            pass
    return True
