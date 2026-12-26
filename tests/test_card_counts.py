"""The counts of the Flashcards page (task 9.2): from one look at the cards, with the numbers
that counting each note on its own gave until 1.3."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest

from notes_helper.core import flashcards
from notes_helper.core.flashcards import (
    DAY,
    CardRow,
    DueCount,
    Memory,
    Phase,
    Rules,
    count_by_note,
    count_due,
    due_cards,
    local_day,
)
from notes_helper.core.model import Note
from notes_helper.db import Repository, connect
from notes_helper.ui.workshop import cards_page
from notes_helper.ui.workshop.cards_page import CardsPage

NOW = datetime(2026, 12, 24, 12, 0).astimezone().astimezone(UTC)


# As it was in 1.3: the reference


def old_count(
    cards: Sequence[CardRow], now: datetime, rules: Rules, note_id: int | None = None
) -> DueCount:
    today = local_day(now)
    due = due_cards(cards, now, rules)
    if note_id is not None:
        due = [card for card in due if card.note_id == note_id]
    shown = [card for card in cards if note_id is None or card.note_id == note_id]
    later = _old_next_reviews(cards, today, rules, {card.node_id for card in shown})
    if note_id is None:
        waiting = flashcards._new_today(cards, today, rules)[1]
        fresh = sum(min(number, rules.new_a_day) for number in waiting.values())
    else:
        now_new = {card.node_id for card in flashcards._new_today(cards, today, rules)[0]}
        left = [c for c in cards if c.memory is None and c.node_id not in now_new]
        tomorrows = flashcards._new_today(left, today, rules)[0]
        fresh = sum(card.note_id == note_id for card in tomorrows)
    if fresh:
        later[today + DAY] = later.get(today + DAY, 0) + fresh
    next_day = min(later, default=None)
    return DueCount(
        cards=len(shown),
        due=len(due),
        new=sum(card.memory is None for card in due),
        next_day=next_day,
        next_count=later[next_day] if next_day is not None else 0,
    )


def _old_next_reviews(
    cards: Sequence[CardRow], today: date, rules: Rules, shown: Collection[int]
) -> dict[date, int]:
    waiting = flashcards._known_today(cards, today, rules)[1]
    coming = [c for c in cards if c.memory is not None and not flashcards._is_due(c.memory, today)]
    found: dict[date, int] = {}
    for book in {card.notebook_id for card in cards}:
        queue = [c for c in waiting if c.notebook_id == book]
        by_day: dict[date, list[CardRow]] = {}
        mine = (c for c in coming if c.notebook_id == book)
        for card in sorted(mine, key=flashcards._by_date):
            by_day.setdefault(local_day(flashcards._by_date(card)), []).append(card)
        day = today
        while queue or by_day:
            day = day + DAY if queue else min(by_day)
            queue += by_day.pop(day, [])
            most = rules.reviews_a_day or len(queue)
            count = sum(card.node_id in shown for card in queue[:most])
            queue = queue[most:]
            if count:
                found[day] = found.get(day, 0) + count
                break
    return found


def random_cards(rng: Random) -> list[CardRow]:
    """Up to 60 cards in up to 8 notes of up to 3 notebooks: new, overdue, coming, and some
    reviewed today, for the first time or not."""
    books = rng.randint(1, 3)
    notes = sorted(rng.randint(1, 8) for _ in range(rng.randint(0, 60)))
    cards = []
    for n, note in enumerate(notes, start=1):
        memory = None
        if rng.random() < 0.6:
            due = NOW + timedelta(days=rng.randint(-6, 6), hours=rng.randint(-20, 20))
            last = NOW - timedelta(days=rng.choice((0, 0, 1, 5, 20)))
            first = rng.choice((last, last - timedelta(days=30)))
            memory = Memory(Phase.REVIEW, None, 10.0, 5.0, due, last, first)
        cards.append(CardRow(n, note, note % books + 1, memory))
    return cards


@pytest.mark.parametrize("new_a_day", [0, 1, 3, 20])
@pytest.mark.parametrize("reviews_a_day", [0, 1, 2, 10])
def test_the_numbers_are_those_of_counting_each_note(new_a_day: int, reviews_a_day: int) -> None:
    rules = Rules(new_a_day=new_a_day, reviews_a_day=reviews_a_day)
    rng = Random(new_a_day * 100 + reviews_a_day)
    for _ in range(60):
        cards = random_cards(rng)
        assert count_due(cards, NOW, rules) == old_count(cards, NOW, rules)
        assert count_by_note(cards, NOW, rules) == {
            note_id: old_count(cards, NOW, rules, note_id)
            for note_id in {card.note_id for card in cards}
        }


@pytest.fixture
def notes() -> list[Note]:
    repo = Repository(connect())
    book = repo.create_notebook("Physics").id
    return [repo.create_note(book, f"Lecture {n}") for n in range(1, 13)]


def test_the_page_counts_the_cards_once_however_many_notes(
    qapp: object, notes: list[Note], monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = Random(4)
    used = notes[:-1]  # the last has no cards
    cards = [
        CardRow(n, used[n % len(used)].id, 1, None if rng.random() < 0.5 else _due(rng))
        for n in range(1, 80)
    ]
    looks: list[int] = []
    real = flashcards._known_today

    def known_today(*args: object) -> object:
        looks.append(1)
        return real(*args)  # type: ignore[arg-type]

    calls: list[int] = []

    def counted(*args: object) -> object:
        calls.append(1)
        return count_by_note(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(flashcards, "_known_today", known_today)
    monkeypatch.setattr(cards_page, "count_by_note", counted)
    page = CardsPage()
    page.show_cards(used[:2], cards, NOW)
    few = len(looks)
    looks.clear()
    page.show_cards(notes, cards, NOW)
    assert len(looks) == few and calls == [1, 1]  # not once more for each note
    monkeypatch.undo()
    for row, note in zip(page.rows, notes, strict=True):
        count = old_count(cards, NOW, Rules(), note.id)
        expected = cards_page.cards_text(count.cards) if count.cards else cards_page.NO_CARDS_TEXT
        assert row.cards_label.text() == expected
        assert row.drill_button.isHidden() == (count.cards == 0)


def _due(rng: Random) -> Memory:
    due = NOW + timedelta(days=rng.randint(-5, 5))
    last = due - timedelta(days=10)
    return Memory(Phase.REVIEW, None, 10.0, 5.0, due, last, last)
