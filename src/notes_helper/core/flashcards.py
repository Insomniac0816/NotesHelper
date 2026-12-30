"""Flashcards with spaced repetition (task 8.8). Must not import Qt.

A row of a note is a card when its style says so (``Style.card``): the row is the question and
what is under it the answer. The flag lives in the note's tree, so undo, drafts, versions and a
copied notebook treat it like the rest of the row. What a card has learnt (``Memory``) is
stored apart, by the row's id, and is kept when the row goes.

- FSRS (the ``fsrs`` library) works out from each grade when a card comes back. Its random
  spread is off, so the date a grade button shows is the date the card gets.
- A card is due from the start of the day its date falls on, in local time. A card never
  reviewed is new, and a notebook gets at most ``Rules.new_a_day`` of those a day. With
  ``Rules.reviews_a_day`` it also gets at most so many learnt ones; the others wait a day.
- ``Session`` is one review or drill. It only decides: the caller stores what ``grade`` and
  ``undo`` return.
- Reschedule (task 8.9) only moves due dates: Postpone puts due cards off, Bring forward makes
  coming ones due today. FSRS counts from the last review, so the next grade allows for the
  longer or shorter wait. The ideas come from WordVault by César Del Solar (aerolith.org),
  adapted to notebooks of notes; none of its code is used. The Card box (``core.card_box``)
  moves cards the student picks.
- A paused card (task 9.12) is left out before anything here sees it: of the cards the
  repository gives, only the Card box asks for the paused ones too.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import IntEnum
from functools import lru_cache
from random import Random
from typing import Final

from fsrs import Card, Rating, Scheduler, State

DAY: Final = timedelta(days=1)
POSTPONE_DAYS: Final = 7  # postponed cards come back within so many days
FORWARD: Final = (("Tomorrow", 1), ("Next 3 days", 3), ("Next 7 days", 7))  # days ahead


class Grade(IntEnum):
    """How well the answer was known; the values are the keys 1 to 4 and FSRS's ratings."""

    MISSED = 1
    HARD = 2
    GOOD = 3
    EASY = 4


class Phase(IntEnum):
    """Where a card is in FSRS; the values are its states."""

    LEARNING = 1  # new, still in its first short steps
    REVIEW = 2
    RELEARNING = 3  # missed, in a short step again


@dataclass(frozen=True)
class Rules:
    """How cards are scheduled: the settings of Settings > Flashcards (task 8.18)."""

    new_a_day: int = 20  # for each notebook
    reviews_a_day: int = 0  # learnt cards, for each notebook; 0 for no limit
    retention: float = 0.9  # how likely a card is still known when it comes back
    longest_days: int = 365  # the longest wait before a card comes back


DEFAULT_RULES: Final = Rules()


@dataclass(frozen=True)
class Memory:
    """What is known of a card reviewed at least once. Times are aware, in UTC."""

    phase: Phase
    step: int | None  # in the short steps; None in review
    stability: float
    difficulty: float
    due: datetime
    last_review: datetime
    first_review: datetime
    lapses: int = 0  # how often it was missed after it had been learnt


@dataclass(frozen=True)
class CardRow:
    """A row that is a card and has an answer. ``memory`` is None while it is new."""

    node_id: int
    note_id: int
    notebook_id: int
    memory: Memory | None = None
    paused: bool = False


@dataclass(frozen=True)
class DueCount:
    """What the Workshop shows for a notebook or a note."""

    cards: int = 0
    due: int = 0  # new ones included
    new: int = 0  # of those due, the ones never reviewed
    next_day: date | None = None  # the next day after today with cards due
    next_count: int = 0


# Scheduling


@lru_cache(maxsize=4)
def _scheduler(retention: float, longest_days: int) -> Scheduler:
    return Scheduler(
        desired_retention=retention, maximum_interval=longest_days, enable_fuzzing=False
    )


def review(
    memory: Memory | None, grade: Grade, now: datetime, rules: Rules = DEFAULT_RULES
) -> Memory:
    """The card after ``grade`` at ``now``; ``memory`` is None for a new card. Also right
    for a card that is not due yet: FSRS allows for a review being early."""
    now = now.astimezone(UTC).replace(microsecond=0)  # as it is stored
    if memory is None:
        before = Card(card_id=0, due=now)
    else:
        before = Card(
            card_id=0,
            state=State(memory.phase),
            step=memory.step,
            stability=memory.stability,
            difficulty=memory.difficulty,
            due=memory.due,
            last_review=memory.last_review,
        )
    after, _ = _scheduler(rules.retention, rules.longest_days).review_card(
        before, Rating(grade), now
    )
    assert after.stability is not None and after.difficulty is not None
    lapsed = memory is not None and memory.phase is Phase.REVIEW and grade is Grade.MISSED
    return Memory(
        phase=Phase(after.state),
        step=after.step,
        stability=after.stability,
        difficulty=after.difficulty,
        due=after.due,
        last_review=now,
        first_review=now if memory is None else memory.first_review,
        lapses=(0 if memory is None else memory.lapses) + lapsed,
    )


def outcomes(
    memory: Memory | None, now: datetime, rules: Rules = DEFAULT_RULES
) -> dict[Grade, Memory]:
    """What each grade would do to the card now, for the dates on the grade buttons."""
    return {grade: review(memory, grade, now, rules) for grade in Grade}


def wait_text(due: datetime, now: datetime) -> str:
    """How long until ``due``, short: "10 min", "9 days", "3 months"."""
    wait = due - now
    if wait < DAY:
        minutes = max(round(wait.total_seconds() / 60), 1)
        return f"{minutes} min" if minutes < 60 else f"{round(minutes / 60)} h"
    days = round(wait / DAY)
    if days < 30:
        return _several(days, "day")
    if days < 365:
        return _several(min(max(round(days / 30.44), 1), 11), "month")
    return _several(round(days / 365.25), "year")


def day_text(day: date, today: date) -> str:
    """A day to come, short: "tomorrow", "27 Dec", "3 Jan 2028" in another year."""
    if day == today + DAY:
        return "tomorrow"
    text = f"{day.day} {day:%b}"
    return (
        text
        if day.year == today.year or day - today < timedelta(days=180)
        else (f"{text} {day.year}")
    )


def _several(number: int, unit: str) -> str:
    return f"{number} {unit}{'' if number == 1 else 's'}"


# What is due


def local_day(moment: datetime) -> date:
    return moment.astimezone().date()


def _is_due(memory: Memory, today: date) -> bool:
    return local_day(memory.due) <= today


def _by_date(card: CardRow) -> datetime:
    assert card.memory is not None
    return card.memory.due


def _new_today(
    cards: Iterable[CardRow], today: date, rules: Rules
) -> tuple[list[CardRow], dict[int, int]]:
    """The new cards that are due today, in the order given, and how many more each notebook
    has. Cards first reviewed today have used up part of their notebook's number."""
    room: dict[int, int] = {}
    new: list[CardRow] = []
    for card in cards:
        room.setdefault(card.notebook_id, rules.new_a_day)
        if card.memory is None:
            new.append(card)
        elif local_day(card.memory.first_review) == today:
            room[card.notebook_id] -= 1
    chosen: list[CardRow] = []
    waiting: dict[int, int] = {}
    for card in new:
        if room[card.notebook_id] > 0:
            room[card.notebook_id] -= 1
            chosen.append(card)
        else:
            waiting[card.notebook_id] = waiting.get(card.notebook_id, 0) + 1
    return chosen, waiting


def _known_today(
    cards: Iterable[CardRow], today: date, rules: Rules
) -> tuple[list[CardRow], list[CardRow]]:
    """The learnt cards due today, the most overdue first, and the ones that wait because
    their notebook has had its number. A card already graded today never waits, so a missed
    one still comes back; it used up a place, unless it was new today."""
    room: dict[int, int] = {}
    due: list[CardRow] = []
    for card in cards:
        if card.memory is None:
            continue
        if local_day(card.memory.last_review) == today != local_day(card.memory.first_review):
            room[card.notebook_id] = room.get(card.notebook_id, rules.reviews_a_day) - 1
        if _is_due(card.memory, today):
            due.append(card)
    due.sort(key=_by_date)
    if not rules.reviews_a_day:
        return due, []
    chosen: list[CardRow] = []
    waiting: list[CardRow] = []
    for card in due:
        assert card.memory is not None
        if local_day(card.memory.last_review) == today:
            chosen.append(card)
            continue
        left = room.get(card.notebook_id, rules.reviews_a_day)
        room[card.notebook_id] = left - 1
        (chosen if left > 0 else waiting).append(card)
    return chosen, waiting


def due_cards(
    cards: Sequence[CardRow], now: datetime, rules: Rules = DEFAULT_RULES
) -> list[CardRow]:
    """The cards to review now: the most overdue first, then the new ones in the order given
    (the notes' reading order). Pass every card of the notebooks concerned: the numbers of
    new cards and reviews a day are counted for the whole notebook."""
    today = local_day(now)
    known, _ = _known_today(cards, today, rules)
    new, _ = _new_today(cards, today, rules)
    return known + new


def all_due(cards: Sequence[CardRow], now: datetime, rules: Rules = DEFAULT_RULES) -> list[CardRow]:
    """``due_cards`` with the ones that wait for the number of reviews a day: what Postpone
    works on."""
    return due_cards(cards, now, replace(rules, reviews_a_day=0))


def mixed(cards: Iterable[CardRow], rng: Random) -> list[CardRow]:
    """The cards in a random order, for a session of learnt and new ones mixed."""
    found = list(cards)
    rng.shuffle(found)
    return found


def drill_cards(scope: Sequence[CardRow], due: Collection[CardRow]) -> list[CardRow]:
    """Every card of ``scope`` for a drill: the ones in ``due`` first, in its order, then the
    others in the order given."""
    inside = {card.node_id for card in scope}
    first = [card for card in due if card.node_id in inside]
    done = {card.node_id for card in first}
    return first + [card for card in scope if card.node_id not in done]


def count_due(cards: Sequence[CardRow], now: datetime, rules: Rules = DEFAULT_RULES) -> DueCount:
    """The counts for ``cards``: every card of one or more notebooks."""
    today = local_day(now)
    due = due_cards(cards, now, rules)
    later: dict[date, int] = {}
    done: set[int] = set()  # the notebooks whose next day is found
    for book, day, coming in _days_ahead(cards, today, rules):
        if book not in done:
            done.add(book)
            later[day] = later.get(day, 0) + len(coming)
    waiting = _new_today(cards, today, rules)[1]
    fresh = sum(min(number, rules.new_a_day) for number in waiting.values())
    return _due_count(len(cards), due, later, fresh, today)


def count_by_note(
    cards: Sequence[CardRow], now: datetime, rules: Rules = DEFAULT_RULES
) -> dict[int, DueCount]:
    """The counts of each note that has cards, by its id, from one look at ``cards`` (every
    card of one or more notebooks). The numbers due add up to their notebook's."""
    today = local_day(now)
    numbers = Counter(card.note_id for card in cards)
    due: defaultdict[int, list[CardRow]] = defaultdict(list)
    for card in due_cards(cards, now, rules):
        due[card.note_id].append(card)
    later: dict[int, dict[date, int]] = {}  # a note's next day only
    for _, day, coming in _days_ahead(cards, today, rules):
        for note_id, number in Counter(card.note_id for card in coming).items():
            later.setdefault(note_id, {day: number})
        if len(later) == len(numbers):
            break
    # Which of a note's new cards come tomorrow depends on the notes before it.
    now_new = {card.node_id for card in _new_today(cards, today, rules)[0]}
    left = [c for c in cards if c.memory is None and c.node_id not in now_new]
    fresh = Counter(card.note_id for card in _new_today(left, today, rules)[0])
    return {
        note_id: _due_count(number, due[note_id], later.get(note_id, {}), fresh[note_id], today)
        for note_id, number in numbers.items()
    }


def _due_count(
    cards: int, due: Sequence[CardRow], later: dict[date, int], fresh: int, today: date
) -> DueCount:
    """``later``: learnt cards by the day they come; ``fresh``: tomorrow's new ones."""
    if fresh:
        tomorrow = today + DAY
        later[tomorrow] = later.get(tomorrow, 0) + fresh
    next_day = min(later, default=None)
    return DueCount(
        cards=cards,
        due=len(due),
        new=sum(card.memory is None for card in due),
        next_day=next_day,
        next_count=later[next_day] if next_day is not None else 0,
    )


def _days_ahead(
    cards: Sequence[CardRow], today: date, rules: Rules
) -> Iterator[tuple[int, date, list[CardRow]]]:
    """For each notebook, the days after today with learnt cards and which ones, once today's
    are done. Cards over the number a day wait for the next."""
    queues: defaultdict[int, list[CardRow]] = defaultdict(list)
    for card in _known_today(cards, today, rules)[1]:
        queues[card.notebook_id].append(card)
    ahead: defaultdict[int, dict[date, list[CardRow]]] = defaultdict(dict)
    coming = [c for c in cards if c.memory is not None and not _is_due(c.memory, today)]
    for card in sorted(coming, key=_by_date):
        ahead[card.notebook_id].setdefault(local_day(_by_date(card)), []).append(card)
    for book in queues.keys() | ahead.keys():
        queue, by_day = queues[book], ahead[book]
        day = today
        while queue or by_day:
            day = day + DAY if queue else min(by_day)
            queue = queue + by_day.pop(day, [])
            most = rules.reviews_a_day or len(queue)
            yield book, day, queue[:most]
            queue = queue[most:]


def days_ahead(
    cards: Sequence[CardRow], now: datetime, days: int, rules: Rules = DEFAULT_RULES
) -> list[list[CardRow]]:
    """The learnt cards that come on each of the next ``days`` days, today (with the overdue
    ones) first, as the Workshop will really give them: a card over the number of reviews a
    day waits for the next. Pass every card of the notebooks concerned."""
    today = local_day(now)
    found: list[list[CardRow]] = [[] for _ in range(days)]
    found[0] += _known_today(cards, today, rules)[0]
    for _, day, coming in _days_ahead(cards, today, rules):
        if (place := (day - today).days) < days:
            found[place] += coming
    return found


# Reschedule (task 8.9)


@dataclass(frozen=True)
class Moved:
    """A card's date before and after it was moved, to store and to take back."""

    node_id: int
    before: datetime
    after: datetime


def recall(memory: Memory, when: datetime, rules: Rules = DEFAULT_RULES) -> float:
    """How likely FSRS thinks the card is still known at ``when``, from 0 to 1."""
    card = Card(
        card_id=0,
        state=State(memory.phase),
        step=memory.step,
        stability=memory.stability,
        difficulty=memory.difficulty,
        due=memory.due,
        last_review=memory.last_review,
    )
    scheduler = _scheduler(rules.retention, rules.longest_days)
    return float(scheduler.get_card_retrievability(card, when.astimezone(UTC)))


def postponable(
    cards: Iterable[CardRow], now: datetime, rules: Rules = DEFAULT_RULES
) -> list[CardRow]:
    """The due cards that can be postponed, first the ones most likely to be known after
    ``POSTPONE_DAYS`` more days (of equals, the most stable). Not the new ones, and not one
    still in its short steps, so not one just missed."""
    today, then = local_day(now), now + DAY * POSTPONE_DAYS
    known = [
        (recall(card.memory, then, rules), card.memory.stability, card)
        for card in cards
        if card.memory is not None
        and card.memory.phase is Phase.REVIEW
        and _is_due(card.memory, today)
    ]
    known.sort(key=lambda item: item[:2], reverse=True)
    return [card for _, _, card in known]


def postpone(
    cards: Sequence[CardRow],
    number: int,
    now: datetime,
    rules: Rules = DEFAULT_RULES,
    *,
    among: Sequence[CardRow] | None = None,
) -> list[Moved]:
    """New dates for the first ``number`` cards of ``postponable``, over the next
    ``POSTPONE_DAYS`` days. The days with the fewest cards are filled first, counting those of
    ``among`` (every card there is; None: ``cards``). The least likely to be known come back
    first."""
    chosen = postponable(cards, now, rules)[: max(number, 0)]
    first = local_day(now) + DAY
    return share_out(chosen, first, POSTPONE_DAYS, cards if among is None else among)


def share_out(
    chosen: Sequence[CardRow], first: date, days: int, among: Iterable[CardRow]
) -> list[Moved]:
    """New dates for the ``chosen`` cards over ``days`` days from ``first`` on: the days with
    the fewest cards of ``among`` are filled first, not counting the chosen ones. The last of
    ``chosen`` come back first."""
    moving = {card.node_id for card in chosen}
    load = {first + DAY * n: 0 for n in range(days)}
    for card in among:
        if card.memory is None or card.node_id in moving:
            continue
        if (day := local_day(card.memory.due)) in load:
            load[day] += 1
    taken: list[date] = []
    for _ in chosen:
        day = min(load, key=lambda d: (load[d], d))
        load[day] += 1
        taken.append(day)
    moved: list[Moved] = []
    for card, day in zip(chosen, sorted(taken, reverse=True), strict=True):
        assert card.memory is not None
        moved.append(Moved(card.node_id, card.memory.due, noon(day)))
    return moved


def noon(day: date) -> datetime:
    """The time a card moved to ``day`` is due: that day in local time, also in summer time."""
    return datetime.combine(day, time(12)).astimezone(UTC)


def postpone_choices(number: int) -> list[tuple[str, int]]:
    """How many of ``number`` cards to postpone: ("A quarter", 3), ("Half", 5), ("All", 9).
    Parts are rounded up, and of choices with the same number only the last is kept."""
    parts = {"A quarter": -(-number // 4), "Half": -(-number // 2), "All": number}
    by_number = {count: name for name, count in parts.items() if count > 0}
    return [(name, count) for count, name in by_number.items()]


def postponed_text(moved: Sequence[Moved], today: date) -> str:
    """ "5 cards postponed, back 26 to 30 Dec", "1 card postponed, back tomorrow"."""
    days = [local_day(m.after) for m in moved]
    back = span_text(min(days), max(days), today)
    if min(days) == max(days) and back != "tomorrow":
        back = f"on {back}"
    return f"{_several(len(moved), 'card')} postponed, back {back}"


def span_text(first: date, last: date, today: date) -> str:
    """ "26 to 30 Dec", "30 Dec to 5 Jan", or one day as ``day_text`` says it."""
    if first == last:
        return day_text(first, today)
    if (first.year, first.month) == (last.year, last.month):
        return f"{first.day} to {last.day} {last:%b}"
    return f"{first.day} {first:%b} to {last.day} {last:%b}"


def _coming(cards: Iterable[CardRow], days: int, now: datetime) -> list[tuple[int, Memory]]:
    """The cards due after today and within ``days`` days, by node id, the soonest first."""
    today = local_day(now)
    found = [
        (card.node_id, card.memory)
        for card in cards
        if card.memory is not None and today < local_day(card.memory.due) <= today + DAY * days
    ]
    return sorted(found, key=lambda pair: pair[1].due)


def bring_forward(cards: Iterable[CardRow], days: int, now: datetime) -> list[Moved]:
    """The cards due within ``days`` days after today, due now."""
    now = now.astimezone(UTC).replace(microsecond=0)  # as it is stored
    return [Moved(node_id, memory.due, now) for node_id, memory in _coming(cards, days, now)]


def forward_choices(cards: Sequence[CardRow], now: datetime) -> list[tuple[str, int, int]]:
    """What can be brought forward: ("Tomorrow", 1, 5) is a name, the days ahead and how many
    cards. A choice with no more cards than the one before it is left out."""
    found: list[tuple[str, int, int]] = []
    for name, days in FORWARD:
        count = len(_coming(cards, days, now))
        if count > (found[-1][2] if found else 0):
            found.append((name, days, count))
    return found


def forward_text(moved: Sequence[Moved]) -> str:
    """ "3 cards brought forward to today"."""
    return f"{_several(len(moved), 'card')} brought forward to today"


# One review


@dataclass(frozen=True)
class Graded:
    """What to store after a grade. ``memory`` is None for practice, which stores nothing."""

    node_id: int
    grade: Grade
    memory: Memory | None


@dataclass(frozen=True)
class Undone:
    """What to put back after ``undo``: the card as it was (``before``, None if it was new).
    ``stored`` is False for practice: nothing was stored."""

    node_id: int
    before: Memory | None
    stored: bool


@dataclass(frozen=True)
class _Before:
    queue: tuple[int, ...]
    node_id: int
    memory: Memory | None
    counted: bool
    first: bool  # it was the card's first grade in this session


class Session:
    """One review or drill, a card at a time.

    A card that counts comes back until it is out of its short steps, so a missed one is not
    left missed. A card drilled for practice (not in ``counting``) comes back while it is
    missed, and its dates never move.
    """

    def __init__(
        self,
        cards: Sequence[CardRow],
        *,
        counting: Collection[int] | None = None,
        rules: Rules = DEFAULT_RULES,
    ) -> None:
        """``counting``: the node ids whose dates the grades move; None for all."""
        self._cards = {card.node_id: card for card in cards}
        self._memory = {card.node_id: card.memory for card in cards}
        self._queue = deque(self._cards)
        self._counting = set(self._cards) if counting is None else set(counting)
        self.rules = rules  # a change counts from the next grade
        self._first: dict[int, Grade] = {}
        self._undo: list[_Before] = []

    @property
    def current(self) -> CardRow | None:
        """The card to show, or None at the end."""
        return self._cards[self._queue[0]] if self._queue else None

    @property
    def left(self) -> int:
        """Cards still to do, the one shown included."""
        return len(self._queue)

    @property
    def total(self) -> int:
        return len(self._cards)

    @property
    def to_repeat(self) -> int:
        """Of the cards left, those answered already that come back."""
        return sum(node_id in self._first for node_id in self._queue)

    @property
    def progress(self) -> float:
        """How far through, from 0 to 1. A first answer counts for half of a card, so each one
        shows, also for a card that comes back."""
        done = len(self._first) + self.total - self.left
        return done / (2 * self.total) if self.total else 0.0

    @property
    def node_ids(self) -> list[int]:
        """Every card of the session, graded or not."""
        return list(self._cards)

    @property
    def first_grades(self) -> dict[int, Grade]:
        """Each card's first grade, by node id, in the order they were given."""
        return dict(self._first)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    def counts(self) -> bool:
        """Whether a grade moves the current card's dates."""
        return bool(self._queue) and self._queue[0] in self._counting

    def memory(self) -> Memory | None:
        """The current card as its grades in this session left it."""
        return self._memory[self._queue[0]] if self._queue else None

    def outcomes(self, now: datetime) -> dict[Grade, Memory]:
        """What each grade would do to the current card; empty for practice."""
        return outcomes(self.memory(), now, self.rules) if self.counts() else {}

    def grade(self, grade: Grade, now: datetime) -> Graded:
        """Grade the current card and go on to the next."""
        if not self._queue:
            raise ValueError("the session has no card left to grade")
        node_id = self._queue[0]
        before, counted = self._memory[node_id], self.counts()
        first = node_id not in self._first
        self._undo.append(_Before(tuple(self._queue), node_id, before, counted, first))
        if first:
            self._first[node_id] = grade
        self._queue.popleft()
        after = review(before, grade, now, self.rules) if counted else None
        if after is not None:
            self._memory[node_id] = after
        again = after.phase is not Phase.REVIEW if after is not None else grade is Grade.MISSED
        if again:
            self._queue.append(node_id)
        return Graded(node_id, grade, after)

    @property
    def last(self) -> Undone | None:
        """What ``undo`` would take back; None if there is nothing."""
        if not self._undo:
            return None
        last = self._undo[-1]
        return Undone(last.node_id, last.memory, last.counted)

    def undo(self) -> Undone | None:
        """Take the last grade back: its card is the current one again. None if there is
        nothing to take back."""
        undone = self.last
        if undone is None:
            return None
        last = self._undo.pop()
        self._queue = deque(last.queue)
        self._memory[last.node_id] = last.memory
        if last.first:
            del self._first[last.node_id]
        return undone

    def drop(self, node_id: int) -> None:
        """The card is gone (its row was deleted or is no card any more, while the review
        waited): leave it out. Its grades cannot be taken back after that."""
        if node_id not in self._cards:
            return
        self._queue = deque(i for i in self._queue if i != node_id)
        self._undo = [
            _Before(
                tuple(i for i in b.queue if i != node_id), b.node_id, b.memory, b.counted, b.first
            )
            for b in self._undo
            if b.node_id != node_id
        ]
        self._first.pop(node_id, None)
        del self._cards[node_id], self._memory[node_id]
