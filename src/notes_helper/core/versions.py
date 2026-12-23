"""Version history (task 6.1): which versions of a note to keep. Must not import Qt.

A version is a full copy of a note (its title and every node) stored as JSON, taken at
import, each time an edit is saved and at each restore; drafts are not versions. The one
taken at import, and the one kept before the first edit of a note that had none, are named
(task 8.29), so there is always the original to go back to. Pruning keeps

- every version from the last ``RECENT_DAYS`` days;
- then the newest version of each day, up to ``DAILY_DAYS`` days old;
- then the newest version of each week (ISO weeks, Monday to Sunday);
- and every named version, whatever its age. Named versions do not stand in for a day or
  a week: the pattern above holds for the unnamed ones on their own.

Days and weeks are counted in UTC, as the times are stored.

Settings (task 6.15) change two things, held in ``Retention``: how many days every version
is kept (1, 7 or 30; the daily part still reaches ``DAILY_DAYS``), and an optional cap on
a note's unnamed versions: past it the oldest kept ones go. Named versions never count
toward the cap and are never pruned.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

RECENT_DAYS: Final = 7
DAILY_DAYS: Final = 30
RECENT_DAY_CHOICES: Final = (1, 7, 30)  # the "Keep every version for" setting
IMPORTED_NAME: Final = "Imported note"  # the version an import starts with (task 8.29)
BEFORE_EDIT_NAME: Final = "Before first edit"  # a note with no version, as it was
MOST_CHOICES: Final = (20, 50, 100)  # the "Most versions per note" setting; 0: no limit
TIME_FORMAT: Final = "%Y-%m-%dT%H:%M:%SZ"  # how ``created_at`` is stored


def parse_time(stamp: str) -> datetime:
    """A stored ``created_at`` as an aware UTC datetime."""
    return datetime.strptime(stamp, TIME_FORMAT).replace(tzinfo=UTC)


def format_time(moment: datetime) -> str:
    """An aware datetime as a stored ``created_at``."""
    return moment.astimezone(UTC).strftime(TIME_FORMAT)


@dataclass(frozen=True)
class NoteVersion:
    """One version of a note, without its nodes (see ``Repository.version_tree``)."""

    id: int
    note_id: int
    created_at: str  # UTC, ``TIME_FORMAT``
    name: str | None
    title: str  # the note's title in this version
    # A restore: the version it copied back, by its time and its name then (if any).
    restored_from_at: str | None = None
    restored_from_name: str | None = None

    @property
    def created(self) -> datetime:
        return parse_time(self.created_at)

    @property
    def restored_from(self) -> datetime | None:
        """When the version this one restored was taken; None if not a restore."""
        return None if self.restored_from_at is None else parse_time(self.restored_from_at)


@dataclass(frozen=True)
class Retention:
    """What pruning keeps: every version for ``recent_days`` days, and at most ``most``
    unnamed versions of a note (0: no limit)."""

    recent_days: int = RECENT_DAYS
    most: int = 0


def versions_to_keep(
    versions: Iterable[NoteVersion], now: datetime, retention: Retention | None = None
) -> set[int]:
    """The ids of the versions pruning keeps, as of ``now`` (aware)."""
    rules = retention or Retention()
    recent = timedelta(days=max(rules.recent_days, 0))
    daily = max(timedelta(days=DAILY_DAYS), recent)
    keep: set[int] = set()
    unnamed: list[int] = []  # kept, newest first
    buckets: set[tuple[object, ...]] = set()
    # Newest first, so the first version met in a day or week is the one kept.
    for version in sorted(versions, key=lambda v: (v.created_at, v.id), reverse=True):
        created = version.created
        age = now - created
        if version.name:
            keep.add(version.id)
            continue
        if age < recent:
            keep.add(version.id)
            unnamed.append(version.id)
            continue
        if age < daily:
            bucket: tuple[object, ...] = ("day", created.date())
        else:
            year, week, _ = created.isocalendar()
            bucket = ("week", year, week)
        if bucket not in buckets:
            buckets.add(bucket)
            keep.add(version.id)
            unnamed.append(version.id)
    if rules.most > 0:
        keep -= set(unnamed[rules.most :])
    return keep
