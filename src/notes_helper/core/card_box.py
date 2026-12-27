"""The Card box (task 9.12): every flashcard in one list, and the days they come back. Must
not import Qt.

``BoxCard`` is a card with what the list shows and searches. ``filtered`` and ``arranged``
pick and sort them, ``bars`` puts them on the coming days or weeks, by notebook. The learnt
cards of one day come from ``core.flashcards.days_ahead``, so the graph shows what the
Workshop will really give, also with a limit of reviews a day.

Two ways to give cards another date: ``move_to`` one day, and ``spread`` over a week. Both
leave what the cards have learnt as it is, like Reschedule. A new card has no date, and one
still in its short first steps comes back within minutes, so neither can be moved.

The graph of the coming days is an idea of WordVault by César Del Solar (aerolith.org); none
of its code is used.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Final

from notes_helper.core.flashcards import (
    DAY,
    DEFAULT_RULES,
    CardRow,
    Memory,
    Moved,
    Phase,
    Rules,
    due_cards,
    local_day,
    noon,
    recall,
    share_out,
    span_text,
)

DAYS: Final = 30  # bars, a day each
WEEKS: Final = 12  # bars, a week each
WEEK: Final = 7
SPREAD_DAYS: Final = 7


class Sort(StrEnum):
    DUE = "due"
    STABILITY = "stability"
    MISSED = "missed"


class Show(StrEnum):
    ALL = "all"
    DUE = "due"
    NEW = "new"
    PAUSED = "paused"


def fold(text: str) -> str:
    """``text`` in lower case, without its accents."""
    if text.isascii():
        return text.lower()
    parts = unicodedata.normalize("NFD", text)
    return "".join(c for c in parts if not unicodedata.combining(c)).lower()


@dataclass(frozen=True)
class BoxCard:
    card: CardRow
    text: str  # the row, in one line
    note: str  # its note's title
    folded: str = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "folded", fold(f"{self.text}\n{self.note}"))

    @property
    def node_id(self) -> int:
        return self.card.node_id

    @property
    def memory(self) -> Memory | None:
        return self.card.memory


def box_cards(cards: Iterable[CardRow], texts: Mapping[int, tuple[str, str]]) -> list[BoxCard]:
    """The cards with their texts (``Repository.card_texts``)."""
    return [BoxCard(c, *texts[c.node_id]) for c in cards if c.node_id in texts]


# The list


def due_now(cards: Sequence[CardRow], now: datetime, rules: Rules = DEFAULT_RULES) -> set[int]:
    """The cards a review would give now, by node id: what Show > Due lists. Pass every card
    of the notebooks concerned."""
    return {c.node_id for c in due_cards([c for c in cards if not c.paused], now, rules)}


def filtered(
    cards: Iterable[BoxCard],
    *,
    query: str = "",
    show: Show = Show.ALL,
    due: Collection[int] = (),
    only: Collection[int] | None = None,
) -> list[BoxCard]:
    """The cards with every word of ``query`` in their text or their note's title, in any
    order. ``due``: ``due_now``, for Show.DUE. ``only``: these cards, by node id."""
    words = fold(query).split()
    return [
        c
        for c in cards
        if (only is None or c.node_id in only)
        and (
            show is Show.ALL
            or (show is Show.DUE and c.node_id in due)
            or (show is Show.NEW and c.memory is None and not c.card.paused)
            or (show is Show.PAUSED and c.card.paused)
        )
        and all(word in c.folded for word in words)
    ]


def starts_down(sort: Sort) -> bool:
    """Whether a list first sorted by ``sort`` has the highest on top: the cards missed most,
    but the ones due first and the ones known least."""
    return sort is Sort.MISSED


def arranged(cards: Sequence[BoxCard], sort: Sort, *, down: bool) -> list[BoxCard]:
    """The cards sorted, the highest first if ``down``. New ones are always last, and equal
    ones stay in the order given (that of their notes)."""

    def key(memory: Memory) -> float:
        if sort is Sort.DUE:
            return memory.due.timestamp()
        return memory.stability if sort is Sort.STABILITY else memory.lapses

    known = [(key(c.memory), c) for c in cards if c.memory is not None]
    known.sort(key=lambda pair: pair[0], reverse=down)  # equal ones keep their order
    return [c for _, c in known] + [c for c in cards if c.memory is None]


def due_text(card: CardRow, today: date) -> str:
    """ "3 days late", "Today", "Tomorrow", "5 Jan", "New" or "Paused"."""
    if card.paused:
        return "Paused"
    if card.memory is None:
        return "New"
    days = (local_day(card.memory.due) - today).days
    if days < 0:
        return "1 day late" if days == -1 else f"{-days} days late"
    if days == 0:
        return "Today"
    return "Tomorrow" if days == 1 else short_day(today + DAY * days, today)


def short_day(day: date, today: date) -> str:
    """ "5 Jan", with its year when it is far off."""
    return span_text(day, day, today - DAY * 2)  # never "tomorrow"


def stability_text(memory: Memory | None) -> str:
    """For how long the card is likely to be remembered: "16 days", "5 months"."""
    if memory is None:
        return "-"
    days = memory.stability
    if days < 1:
        return "< 1 day"
    if days < 60:
        return "1 day" if round(days) == 1 else f"{round(days)} days"
    if days < 730:
        return f"{round(days / 30.44)} months"
    return f"{round(days / 365.25)} years"


# The graph


@dataclass(frozen=True)
class Bar:
    """One day, or a week from ``first`` on: its cards, by node id, and how many of them each
    notebook has."""

    first: date
    days: int
    cards: tuple[int, ...]
    books: Mapping[int, int]

    @property
    def total(self) -> int:
        return len(self.cards)


def bars(
    ahead: Sequence[Sequence[CardRow]],
    today: date,
    *,
    weeks: bool = False,
    note_id: int | None = None,
) -> list[Bar]:
    """The bars of ``ahead`` (``days_ahead`` for at least ``WEEKS`` weeks), of one note only
    if ``note_id`` is given."""
    size, number = (WEEK, WEEKS) if weeks else (1, DAYS)
    found = []
    for n in range(number):
        cards = [
            card
            for day in ahead[n * size : (n + 1) * size]
            for card in day
            if note_id in (None, card.note_id)
        ]
        books = Counter(card.notebook_id for card in cards)
        ids = tuple(card.node_id for card in cards)
        found.append(Bar(today + DAY * n * size, size, ids, books))
    return found


def bar_name(bar: Bar, today: date) -> str:
    """ "Today", "Tue 5 Jan", or for a week "This week", "2 to 8 Jan"."""
    if bar.days > 1:
        if bar.first == today:
            return "This week"
        return span_text(bar.first, bar.first + DAY * (bar.days - 1), today)
    return "Today" if bar.first == today else f"{bar.first:%a} {short_day(bar.first, today)}"


def summary_text(found: Sequence[Bar], new: int, today: date) -> str:
    """ "82 cards  ·  most on 5 Jan (16)  ·  3 new cards wait for a review"."""
    total = sum(bar.total for bar in found)
    parts = ["1 card" if total == 1 else f"{total:,} cards"]
    most = max(found, key=lambda bar: bar.total, default=None)
    if most is not None and most.total > 1 and most.total < total:
        if most.first == today:
            when = "this week" if most.days > 1 else "today"
        elif most.days > 1:
            when = f"in {span_text(most.first, most.first + DAY * (most.days - 1), today)}"
        else:
            when = f"on {short_day(most.first, today)}"
        parts.append(f"most {when} ({most.total:,})")
    if new:
        parts.append(f"{new:,} new {'card waits' if new == 1 else 'cards wait'} for a review")
    return "  ·  ".join(parts)


# Another date


def movable(cards: Iterable[CardRow]) -> list[CardRow]:
    """The cards that can be given another date: the learnt ones that are not paused."""
    return [
        c for c in cards if c.memory is not None and c.memory.phase is Phase.REVIEW and not c.paused
    ]


def move_to(cards: Iterable[CardRow], day: date, now: datetime) -> list[Moved]:
    """The cards due on ``day``, or now if that is today. The ones that come that day
    already are left out, and so are the ones that cannot be moved."""
    today = local_day(now)
    if day < today:
        raise ValueError(f"{day} is over")
    when = now.astimezone(UTC).replace(microsecond=0) if day == today else noon(day)
    return [
        Moved(c.node_id, c.memory.due, when)
        for c in movable(cards)
        if c.memory is not None and local_day(c.memory.due) != day
    ]


def spread_start(cards: Iterable[CardRow], now: datetime) -> date | None:
    """The day ``spread`` starts on: that of the first card, but not before today. None if no
    card can be moved."""
    days = [local_day(c.memory.due) for c in movable(cards) if c.memory is not None]
    return max(min(days), local_day(now)) if days else None


def spread(
    cards: Iterable[CardRow],
    now: datetime,
    rules: Rules = DEFAULT_RULES,
    *,
    among: Iterable[CardRow],
) -> list[Moved]:
    """The cards over ``SPREAD_DAYS`` days from ``spread_start`` on, the days with the fewest
    cards of ``among`` (every card there is) first. The ones least likely to be remembered by
    then come back first. A card that keeps its day is left out."""
    chosen = movable(cards)
    first = spread_start(chosen, now)
    if first is None:
        return []
    then = now + timedelta(days=(first - local_day(now)).days + SPREAD_DAYS)
    order = [
        (recall(c.memory, then, rules), c.memory.stability, c)
        for c in chosen
        if c.memory is not None
    ]
    order.sort(key=lambda item: item[:2], reverse=True)
    today, soon = local_day(now), now.astimezone(UTC).replace(microsecond=0)
    others = [c for c in among if not c.paused]
    return [
        Moved(m.node_id, m.before, soon) if local_day(m.after) == today else m
        for m in share_out([c for _, _, c in order], first, SPREAD_DAYS, others)
        if local_day(m.after) != local_day(m.before)
    ]


def _cards(number: int) -> str:
    return "1 card" if number == 1 else f"{number:,} cards"


def moved_text(moved: Sequence[Moved], day: date, today: date) -> str:
    """ "16 cards moved to 5 Jan"."""
    name = "today" if day == today else span_text(day, day, today)
    return f"{_cards(len(moved))} moved to {name}"


def spread_text(number: int, first: date, today: date) -> str:
    """ "16 cards spread, 5 to 11 Jan": the days it was over, whichever got a card."""
    last = first + DAY * (SPREAD_DAYS - 1)
    return f"{_cards(number)} spread, {span_text(first, last, today)}"


def paused_text(number: int, paused: bool) -> str:
    return f"{_cards(number)} {'paused' if paused else 'resumed'}"


def new_again_text(number: int) -> str:
    return "1 card is new again" if number == 1 else f"{number:,} cards are new again"
