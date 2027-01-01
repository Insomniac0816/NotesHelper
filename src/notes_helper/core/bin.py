"""The bin (task 10.2): what a deleted note, notebook or concept map is there, for how long it
stays, and what the app says about it. No Qt imports."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final

BIN_DAYS: Final = 30
BIN_DAY_CHOICES: Final = (7, 30, 90, 0)  # the "Delete for good after" setting; 0: never
SOON: Final = 3  # days left: from here on the time is shown as a warning
_MONTHS: Final = (
    *("Jan", "Feb", "Mar", "Apr", "May", "Jun"),
    *("Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
)


class BinKind(StrEnum):
    NOTE = "note"
    BOARD = "concept map"
    NOTEBOOK = "notebook"


@dataclass(frozen=True, slots=True)
class BinItem:
    """Something in the bin. ``id``: of the note (a board is one too), or of the notebook."""

    kind: BinKind
    id: int
    name: str
    deleted_at: datetime
    notebook: str = ""  # the one a note or board was in
    notebook_gone: bool = False  # that notebook is in the bin too
    source_file: str | None = None  # a note's kept original
    notes: int = 0  # what comes back with a notebook; for a note, with the one it was in
    boards: int = 0
    earlier: int = 0  # notes and boards deleted from a notebook before it was


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def contents_text(notes: int, boards: int) -> str:
    """ "6 notes and 1 concept map"; "" for a notebook with nothing in it."""
    parts = [_count(notes, "note")] if notes else []
    parts += [_count(boards, "concept map")] if boards else []
    return " and ".join(parts)


def bin_cutoff(days: int, now: datetime | None = None) -> datetime | None:
    """What was deleted by then has been in the bin for its time; None with "Never"."""
    return (now or datetime.now(UTC)) - timedelta(days=days) if days else None


def days_left(item: BinItem, days: int, now: datetime) -> int | None:
    """By the calendar of the computer, as the day it was deleted is shown; None: for ever."""
    if not days:
        return None
    passed = now.astimezone().date() - item.deleted_at.astimezone().date()
    return max(days - max(passed.days, 0), 0)


def left_text(left: int | None) -> str:
    if left is None:
        return ""
    return f"{_count(left, 'day')} left" if left else "Goes at the next start"


def day_text(then: datetime, now: datetime) -> str:
    """ "today", "yesterday", "28 Dec", or "28 Dec 2026" in another year."""
    day, today = then.astimezone().date(), now.astimezone().date()
    passed = (today - day).days
    if passed <= 0:
        return "today"
    if passed == 1:
        return "yesterday"
    text = f"{day.day} {_MONTHS[day.month - 1]}"
    # Around New Year, the last weeks are clear without one.
    return text if day.year == today.year or passed < 180 else f"{text} {day.year}"


def where_text(item: BinItem, now: datetime) -> str:
    """The line under an item's name: what it is, where it was and when it was deleted."""
    deleted = f"deleted {day_text(item.deleted_at, now)}"
    if item.kind is BinKind.NOTEBOOK:
        inside = contents_text(item.notes, item.boards)
        return f"{'Notebook with ' + inside if inside else 'Empty notebook'}, {deleted}"
    there = f"{item.kind.value.capitalize()} in {item.notebook}"
    there += ", which is in the bin too" if item.notebook_gone else ""
    return f"{there}, {deleted}"


# What the questions say


def _kept_text(days: int) -> str:
    """How "... goes to the bin" goes on."""
    if not days:
        return ", and stays there until you empty it."
    return f". You can get it back for {days} days."


def to_bin_text(name: str, days: int) -> str:
    """Deleting a note or a concept map."""
    where = f"“{name}” goes to the bin on the Notebooks screen"
    return where + _kept_text(days)


def notebook_to_bin_text(name: str, notes: int, boards: int, days: int) -> str:
    inside = contents_text(notes, boards)
    where = f"“{name}”{f' with its {inside}' if inside else ''} goes to the bin"
    return where + _kept_text(days)


def restore_both_text(item: BinItem) -> str:
    """Restoring a note or concept map whose notebook is in the bin too."""
    inside = contents_text(item.notes, item.boards)
    back = (
        f"Both come back, with the {inside} {item.notebook} had." if inside else ("Both come back.")
    )
    return f"“{item.name}” belongs to {item.notebook}, which is in the bin. {back}"


def restored_text(item: BinItem) -> str:
    if item.kind is BinKind.NOTEBOOK:
        return f"“{item.name}” is back."
    if item.notebook_gone:
        return f"“{item.name}” is back, and so is {item.notebook}."
    return f"“{item.name}” is back in {item.notebook}."


def for_good_text(item: BinItem) -> str:
    what = f"“{item.name}”"
    if item.kind is BinKind.NOTEBOOK:
        inside = contents_text(item.notes, item.boards)
        what += f" and its {inside}" if inside else ""
        text = f"{what} will be deleted."
        if item.earlier:
            text += f" So will {_count(item.earlier, 'item')} deleted from it before."
        return f"{text} This cannot be undone."
    if item.source_file is not None:
        pdf = item.source_file.lower().endswith(".pdf")
        what += f" and its copy of the {'PDF' if pdf else 'original file'}"
    return f"{what} will be deleted. This cannot be undone."


def empty_text(items: Iterable[BinItem]) -> str:
    """Emptying the bin: "3 notes, 1 notebook and 1 concept map will be deleted for good. ..."."""
    counts = Counter(item.kind for item in items)
    order = (BinKind.NOTE, BinKind.NOTEBOOK, BinKind.BOARD)
    parts = [_count(counts[kind], kind.value) for kind in order if counts[kind]]
    what = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    return f"{what} will be deleted for good. This cannot be undone."
