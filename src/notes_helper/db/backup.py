"""Backup and restore of the whole library (task 5.4). No Qt.

A backup is one zip holding:

- ``manifest.json``: the backup format, the database's schema version (its migration
  count), the app's version and when it was made;
- ``library.db``: a consistent copy of the database, taken with SQLite's backup API while
  the app keeps working;
- ``settings.ini``: the student's settings;
- ``notes/`` (each note's kept PDF and pictures), ``covers/`` and ``wallpapers/`` (the
  two galleries), ``themes/`` (imported styles, task 7.19) and ``notemate/`` (the
  notemate's picture, task 8.20).

A backup with imported styles is format 2, and one with a notemate format 3, so an app
from before them, which would not know the folder, says it is from a newer version; one
with neither stays format 1.

A zip from a newer app (a newer format or schema) is refused; an older one is brought up
to date by the migrations when it is opened.

Restoring takes two steps, because the open app holds the database:

1. ``stage_restore()`` unpacks the zip into ``.restore/`` in the data folder and checks
   everything there: safe entry names, the manifest, and a database that passes SQLite's
   integrity check and migrates. Only then does it write ``.restore/READY``. Anything
   wrong raises ``BackupError`` and leaves the library as it was.
2. ``apply_pending_restore()`` runs at the next start, before the database is opened. It
   moves the current data aside into ``.restore-old/``, moves the staged data in, then
   deletes what it moved aside. If anything fails, or the app stops half way (it then
   finishes at the next start), everything moved aside is put back.

Automatic backups are named ``Notes Helper backup YYYY-MM-DD HHMMSS.zip``. ``prune_backups()``
only ever deletes zips with that name, so other files in the folder are safe.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.core.settings_defs import Schedule as Schedule  # task 7.4
from notes_helper.db.connection import BUSY_TIMEOUT_SECONDS, connect
from notes_helper.db.files import (
    COVERS_DIR,
    NOTEMATE_DIR,
    NOTES_DIR,
    THEMES_DIR,
    WALLPAPERS_DIR,
)
from notes_helper.db.migrations import MIGRATIONS, SchemaTooNewError

FORMAT_VERSION: Final = 3  # 2: themes/ (task 7.19), 3: notemate/ (task 8.20)
THEMES_FORMAT: Final = 2  # a backup with imported styles and no notemate
PLAIN_FORMAT: Final = 1  # a backup without imported styles or a notemate
MANIFEST: Final = "manifest.json"
DATABASE: Final = "library.db"
SETTINGS: Final = "settings.ini"
FOLDERS: Final = (NOTES_DIR, COVERS_DIR, WALLPAPERS_DIR, THEMES_DIR, NOTEMATE_DIR)
# Everything a restore replaces, in the data folder. The -wal and -shm files belong to the
# database: an old one left beside a new database would corrupt it.
LIBRARY_ITEMS: Final = (DATABASE, f"{DATABASE}-wal", f"{DATABASE}-shm", SETTINGS, *FOLDERS)
STAGING: Final = ".restore"
MOVED_ASIDE: Final = ".restore-old"
READY: Final = "READY"
ALL_ASIDE: Final = "ALL_ASIDE"  # in .restore-old: every current item was moved aside
PART_SUFFIX: Final = ".part"

BACKUP_PREFIX: Final = "Notes Helper backup "
_NAME_FORMAT: Final = "%Y-%m-%d %H%M%S"
_NAME_PATTERN: Final = re.compile(r"Notes Helper backup (\d{4}-\d{2}-\d{2} \d{6})(?: (\d+))?\.zip")
# Already compressed: stored as they are, which is much faster and no bigger.
_STORED: Final = frozenset(
    {".pdf", ".pptx", ".docx", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip"}
)

NOT_A_BACKUP: Final = "This file is not a Notes Helper backup, or it is damaged."
DAMAGED: Final = "This backup is damaged and can't be restored: {detail}"
TOO_NEW: Final = (
    "This backup was made by a newer version of Notes Helper. Update the app to restore it."
)
NOT_FOUND: Final = "The backup folder can't be found: {folder}"
CANT_WRITE: Final = "The backup could not be written: {detail}"

Progress = Callable[[str, int, int], None]
"""``progress(stage, done, total)``, as the import worker reports it."""


class BackupError(Exception):
    """A backup or restore that cannot go on; the message is for the student."""


class BackupCancelledError(Exception):
    """The backup was cancelled (the app is closing). Nothing was left behind."""


INTERVALS: Final = {Schedule.DAILY: timedelta(days=1), Schedule.WEEKLY: timedelta(days=7)}


@dataclass(frozen=True)
class Manifest:
    format: int
    schema: int  # the database's migration count
    app_version: str
    created_at: str  # ISO 8601, UTC

    def to_json(self) -> str:
        return json.dumps(
            {
                "app": "Notes Helper",
                "format": self.format,
                "schema": self.schema,
                "app_version": self.app_version,
                "created_at": self.created_at,
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> Manifest:
        try:
            data = json.loads(text)
        except ValueError as error:
            raise BackupError(NOT_A_BACKUP) from error
        if not isinstance(data, dict) or data.get("app") != "Notes Helper":
            raise BackupError(NOT_A_BACKUP)
        fmt, schema = data.get("format"), data.get("schema")
        if not isinstance(fmt, int) or not isinstance(schema, int) or fmt < 1 or schema < 1:
            raise BackupError(DAMAGED.format(detail="its description is not readable"))
        return cls(fmt, schema, str(data.get("app_version", "")), str(data.get("created_at", "")))


# Making a backup


def backup_file_name(now: datetime) -> str:
    """The name of a backup made at ``now`` (local time): it sorts by date."""
    return f"{BACKUP_PREFIX}{now.strftime(_NAME_FORMAT)}.zip"


def snapshot_database(db_path: Path, target: Path) -> int:
    """Copy the database at ``db_path`` into ``target``, consistently, while other
    connections keep writing. Returns its schema version."""
    source = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_SECONDS)
    try:
        copy = sqlite3.connect(target)
        try:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")  # one file, no -wal beside it
            row = copy.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        finally:
            copy.close()
    finally:
        source.close()
    return int(row[0] or 0)


def _library_files(library_dir: Path) -> Iterator[tuple[Path, str]]:
    """Every file of the galleries and notes, with its name in the zip."""
    for folder in FOLDERS:
        root = library_dir / folder
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file():
                yield path, path.relative_to(library_dir).as_posix()


def _format_for(names: Iterable[str]) -> int:
    """The oldest format that holds these files: an app that knows no ``notemate/`` or
    ``themes/`` folder must refuse the backup rather than drop them."""
    tops = {name.split("/", 1)[0] for name in names}
    if NOTEMATE_DIR in tops:
        return FORMAT_VERSION
    return THEMES_FORMAT if THEMES_DIR in tops else PLAIN_FORMAT


def create_backup(
    library_dir: Path,
    target: Path,
    *,
    app_version: str = "",
    now: datetime | None = None,
    progress: Progress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Write a backup of the library in ``library_dir`` to ``target`` and return it.

    The zip is written beside ``target`` under a temporary name and renamed when complete,
    so a backup that fails or is cancelled leaves no partial zip behind.
    """
    cancelled = is_cancelled or (lambda: False)
    report = progress or (lambda _stage, _done, _total: None)
    if not target.parent.is_dir():
        raise BackupError(NOT_FOUND.format(folder=target.parent))
    partial = target.with_name(target.name + PART_SUFFIX)
    try:
        with tempfile.TemporaryDirectory(prefix="notes-helper-backup-") as temp:
            db_copy = Path(temp) / DATABASE
            schema = snapshot_database(library_dir / DATABASE, db_copy)
            # After the copy (task 9.1): a note saved in between is in neither, or only its
            # files are, which the next start clears. Before it, the note would lack its PDF.
            files = list(_library_files(library_dir))
            stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            fmt = _format_for(name for _path, name in files)
            manifest = Manifest(fmt, schema, app_version, stamp)
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(MANIFEST, manifest.to_json())
                archive.write(db_copy, DATABASE)
                settings = library_dir / SETTINGS
                if settings.is_file():
                    archive.write(settings, SETTINGS)
                else:
                    archive.writestr(SETTINGS, "")
                for done, (path, name) in enumerate(files):
                    if cancelled():
                        raise BackupCancelledError()
                    report("backup", done, len(files))
                    stored = path.suffix.lower() in _STORED
                    archive.write(
                        path, name, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
                    )
                report("backup", len(files), len(files))
        if cancelled():
            raise BackupCancelledError()
        os.replace(partial, target)
    except BaseException as error:
        partial.unlink(missing_ok=True)
        if isinstance(error, OSError | sqlite3.Error):
            raise BackupError(CANT_WRITE.format(detail=error)) from error
        raise
    return target


# Automatic backups


def backup_due(schedule: Schedule, last: datetime | None, now: datetime) -> bool:
    """True when an automatic backup should run: on, and never run or run an interval ago.
    A last run in the future (the clock was moved back) counts as due."""
    interval = INTERVALS.get(schedule)
    if interval is None:
        return False
    return last is None or last > now or now - last >= interval


def backups_in(folder: Path) -> list[Path]:
    """The automatic backups in ``folder``, oldest first (by the date in their names)."""
    if not folder.is_dir():
        return []
    found = [
        ((m.group(1), int(m.group(2) or 1)), p)
        for p in folder.iterdir()
        if (m := _NAME_PATTERN.fullmatch(p.name))
    ]
    return [path for _order, path in sorted(found, key=lambda item: item[0])]


def prune_backups(folder: Path, keep: int) -> list[Path]:
    """Delete all but the ``keep`` newest automatic backups in ``folder``; return the
    deleted ones. Files not named like an automatic backup are never touched."""
    found = backups_in(folder)
    old = found[: max(len(found) - max(keep, 1), 0)]
    deleted = []
    for path in old:
        try:
            path.unlink()
        except OSError:
            continue  # locked or gone: try again next time
        deleted.append(path)
    return deleted


def run_automatic_backup(
    library_dir: Path,
    folder: Path,
    keep: int,
    *,
    app_version: str = "",
    now: datetime | None = None,
    progress: Progress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Write a new automatic backup into ``folder``, then keep only the ``keep`` newest."""
    if not folder.is_dir():
        raise BackupError(NOT_FOUND.format(folder=folder))
    moment = now or datetime.now()
    name = backup_file_name(moment)
    target, number = folder / name, 2
    while target.exists():  # two in the same second
        target = folder / f"{name.removesuffix('.zip')} {number}.zip"
        number += 1
    made = create_backup(
        library_dir,
        target,
        app_version=app_version,
        now=moment,
        progress=progress,
        is_cancelled=is_cancelled,
    )
    prune_backups(folder, keep)
    return made


# Restoring


def _safe_name(name: str) -> PurePosixPath:
    """``name`` as a relative path inside the library, or BackupError."""
    path = PurePosixPath(name)
    if not name or "\\" in name or path.is_absolute() or ".." in path.parts or ":" in path.parts[0]:
        raise BackupError(DAMAGED.format(detail=f"it holds an unsafe file name ({name})"))
    top = path.parts[0]
    if top not in {MANIFEST, DATABASE, SETTINGS, *FOLDERS} or (
        top in FOLDERS and len(path.parts) < 2
    ):
        raise BackupError(DAMAGED.format(detail=f"it holds an unexpected file ({name})"))
    return path


def read_manifest(zip_path: Path) -> Manifest:
    """The manifest of the backup at ``zip_path``. Raises BackupError for anything that is
    not a readable backup, or one from a newer app."""
    try:
        with zipfile.ZipFile(zip_path) as archive:
            manifest = Manifest.from_json(archive.read(MANIFEST).decode("utf-8"))
    except KeyError as error:
        raise BackupError(NOT_A_BACKUP) from error
    except (zipfile.BadZipFile, UnicodeDecodeError, EOFError, OSError) as error:
        raise BackupError(NOT_A_BACKUP) from error
    if manifest.format > FORMAT_VERSION or manifest.schema > len(MIGRATIONS):
        raise BackupError(TOO_NEW)
    return manifest


def _check_database(path: Path) -> None:
    """The unpacked database must pass SQLite's integrity check and migrate."""
    try:
        conn = sqlite3.connect(path)
        try:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        finally:
            conn.close()
        if rows != [("ok",)]:
            raise BackupError(DAMAGED.format(detail="its database is corrupt"))
        if not {"notebooks", "notes", "nodes", "schema_migrations"} <= tables:
            raise BackupError(DAMAGED.format(detail="its database is not a Notes Helper library"))
        connect(path).close()  # brings an older schema up to date, here in the staging copy
        conn = sqlite3.connect(path)
        try:
            conn.execute("PRAGMA journal_mode = DELETE")  # no -wal left beside it
        finally:
            conn.close()
    except SchemaTooNewError as error:
        raise BackupError(TOO_NEW) from error
    except sqlite3.Error as error:
        raise BackupError(DAMAGED.format(detail="its database is corrupt")) from error


def stage_restore(
    zip_path: Path,
    library_dir: Path,
    *,
    progress: Progress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Manifest:
    """Unpack and check the backup at ``zip_path`` into ``library_dir/.restore``, ready for
    ``apply_pending_restore()`` at the next start. Raises BackupError (and keeps nothing
    staged) if it is not a backup, is damaged, or comes from a newer app."""
    cancelled = is_cancelled or (lambda: False)
    report = progress or (lambda _stage, _done, _total: None)
    manifest = read_manifest(zip_path)
    staging = library_dir / STAGING
    discard_staged_restore(library_dir)
    try:
        staging.mkdir(parents=True)
        with zipfile.ZipFile(zip_path) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            names = {i.filename for i in infos}
            if DATABASE not in names or SETTINGS not in names:
                raise BackupError(DAMAGED.format(detail="files are missing from it"))
            for done, info in enumerate(infos):
                if cancelled():
                    raise BackupCancelledError()
                report("restore", done, len(infos))
                relative = _safe_name(info.filename)
                if relative.name == MANIFEST and len(relative.parts) == 1:
                    continue
                destination = staging.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, destination.open("wb") as out:
                    shutil.copyfileobj(source, out)  # checks each file's CRC as it reads
            report("restore", len(infos), len(infos))
        _check_database(staging / DATABASE)
        for folder in FOLDERS:
            (staging / folder).mkdir(exist_ok=True)
        (staging / READY).write_text(manifest.to_json(), encoding="utf-8")
    except BaseException as error:
        discard_staged_restore(library_dir)
        if isinstance(error, zipfile.BadZipFile | EOFError | zipfile.LargeZipFile):
            raise BackupError(DAMAGED.format(detail="its files can't be read")) from error
        if isinstance(error, OSError):
            raise BackupError(CANT_WRITE.format(detail=error)) from error
        raise
    return manifest


def restore_pending(library_dir: Path) -> bool:
    """True if a checked restore waits for the next start."""
    return (library_dir / STAGING / READY).is_file()


def discard_staged_restore(library_dir: Path) -> None:
    shutil.rmtree(library_dir / STAGING, ignore_errors=True)


@dataclass(frozen=True)
class RestoreResult:
    """What ``apply_pending_restore()`` did: ``restored`` (with the backup's manifest), or
    an ``error`` for the student, the library then being as it was."""

    restored: Manifest | None = None
    error: str = ""


RESTORE_FAILED: Final = (
    "The backup could not be restored, so your library was left as it was: {detail}"
)
RESTORE_INTERRUPTED: Final = (
    "A restore was interrupted, so your library was put back as it was. Try the restore again."
)


def _move(source: Path, target: Path, attempts: int = 20) -> None:
    """Rename ``source`` to ``target``, retrying for a few seconds while another program
    (an old copy of the app still closing, a virus scanner) holds the file."""
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.25)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _put_back(library_dir: Path) -> None:
    """Undo a swap: everything moved aside goes back. Once all of it was aside
    (``ALL_ASIDE``), what is in the library came from the backup and goes first."""
    aside = library_dir / MOVED_ASIDE
    came_in = (aside / ALL_ASIDE).exists()
    for name in LIBRARY_ITEMS:
        current, old = library_dir / name, aside / name
        if came_in:
            _remove(current)
        if old.exists():
            _move(old, current)
    shutil.rmtree(aside, ignore_errors=True)


def apply_pending_restore(
    library_dir: Path, *, before_swap: Callable[[], None] | None = None
) -> RestoreResult | None:
    """At start, before the database is opened: swap a staged restore in. Returns None
    when there was nothing to do.

    The current data is moved into ``.restore-old`` first. If anything fails, it is put
    back, and the result carries the error. A swap that a crash stopped half way is put
    back too, at the next start. ``before_swap`` runs just before (the app reads the
    settings it keeps from this computer there).
    """
    aside = library_dir / MOVED_ASIDE
    staging = library_dir / STAGING
    if aside.exists():
        if restore_pending(library_dir):  # stopped during the swap: undo it
            _put_back(library_dir)
            discard_staged_restore(library_dir)
            return RestoreResult(error=RESTORE_INTERRUPTED)
        shutil.rmtree(aside, ignore_errors=True)  # stopped after a swap that worked
    if not restore_pending(library_dir):
        if staging.exists():
            discard_staged_restore(library_dir)  # a check that never finished
        return None
    try:
        manifest = Manifest.from_json((staging / READY).read_text(encoding="utf-8"))
    except (OSError, BackupError):
        discard_staged_restore(library_dir)
        return RestoreResult(error=RESTORE_INTERRUPTED)
    if before_swap is not None:
        before_swap()
    try:
        aside.mkdir()
        for name in LIBRARY_ITEMS:
            if (library_dir / name).exists():
                _move(library_dir / name, aside / name)
        (aside / ALL_ASIDE).touch()
        for name in LIBRARY_ITEMS:
            if (staging / name).exists():
                _move(staging / name, library_dir / name)
    except OSError as error:
        try:
            _put_back(library_dir)
        finally:
            discard_staged_restore(library_dir)
        return RestoreResult(error=RESTORE_FAILED.format(detail=error))
    (staging / READY).unlink()  # from here on the restore counts as done
    shutil.rmtree(aside, ignore_errors=True)
    discard_staged_restore(library_dir)
    return RestoreResult(restored=manifest)
