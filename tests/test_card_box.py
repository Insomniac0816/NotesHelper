"""The Card box's rules (task 9.12): the coming days, the list and moving cards. No Qt."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import pytest

from notes_helper.core.card_box import (
    DAYS,
    WEEKS,
    Bar,
    BoxCard,
    Show,
    Sort,
    arranged,
    bar_name,
    bars,
    box_cards,
    due_now,
    due_text,
    filtered,
    movable,
    move_to,
    moved_text,
    new_again_text,
    paused_text,
    short_day,
    spread,
    spread_start,
    spread_text,
    stability_text,
    summary_text,
)
from notes_helper.core.flashcards import (
    DAY,
    CardRow,
    Memory,
    Phase,
    Rules,
    days_ahead,
    local_day,
)

NOW = datetime(2026, 12, 24, 12, 0).astimezone().astimezone(UTC)
TODAY = local_day(NOW)


def card(
    node_id: int,
    days: float | None = None,
    *,
    book: int = 1,
    note: int = 1,
    stability: float = 10,
    missed: int = 0,
    phase: Phase = Phase.REVIEW,
    paused: bool = False,
) -> CardRow:
    """A card due in ``days`` days, or a new one."""
    if days is None:
        return CardRow(node_id, note, book, None, paused)
    then = NOW - timedelta(days=9)
    memory = Memory(phase, None, stability, 5.0, NOW + timedelta(days=days), then, then, missed)
    return CardRow(node_id, note, book, memory, paused)


def boxed(*rows: CardRow, text: str = "") -> list[BoxCard]:
    return [BoxCard(row, text or f"Question {row.node_id}", f"Note {row.note_id}") for row in rows]


def ids(found: Sequence[BoxCard]) -> list[int]:
    return [c.node_id for c in found]


def day(number: int) -> date:
    return TODAY + DAY * number


# The coming days


def test_each_card_is_on_its_day_and_overdue_ones_are_today() -> None:
    cards = [card(1, -3), card(2, 0), card(3, 1, book=2), card(4, 1), card(5, 29), card(6, 30)]
    ahead = days_ahead([*cards, card(7)], NOW, WEEKS * 7)
    found = bars(ahead, TODAY)
    assert len(found) == DAYS
    assert set(found[0].cards) == {1, 2}
    assert dict(found[1].books) == {1: 1, 2: 1}
    assert found[29].cards == (5,)
    assert sum(bar.total for bar in found) == 5  # not the new one, nor the one after 30 days
    weeks = bars(ahead, TODAY, weeks=True)
    assert len(weeks) == WEEKS
    assert set(weeks[0].cards) == {1, 2, 3, 4}
    assert set(weeks[4].cards) == {5, 6}


def test_the_graph_knows_the_limit_on_reviews_a_day() -> None:
    cards = [card(n, 0) for n in range(1, 6)]
    found = bars(days_ahead(cards, NOW, 84, Rules(reviews_a_day=2)), TODAY)
    assert [bar.total for bar in found[:4]] == [2, 2, 1, 0]


def test_the_graph_of_one_note() -> None:
    ahead = days_ahead([card(1, 1, note=1), card(2, 1, note=2)], NOW, 84)
    assert bars(ahead, TODAY, note_id=2)[1].cards == (2,)


def test_the_graph_follows_a_move() -> None:
    cards = [card(1, 12), card(2, 12), card(3, 13)]
    moved = {m.node_id: m.after for m in move_to(cards[:2], day(3), NOW)}
    after = [card(1, (moved[1] - NOW) / DAY), card(2, (moved[2] - NOW) / DAY), cards[2]]
    assert [b.total for b in bars(days_ahead(after, NOW, 84), TODAY)][3] == 2
    assert [b.total for b in bars(days_ahead(after, NOW, 84), TODAY)][12:14] == [0, 1]


def test_names_and_summary() -> None:
    one = [Bar(day(n), 1, tuple(range(c)), {1: c}) for n, c in ((0, 2), (12, 5), (13, 1))]
    assert [bar_name(bar, TODAY) for bar in one] == ["Today", "Tue 5 Jan", "Wed 6 Jan"]
    assert summary_text(one, 1, TODAY) == (
        "8 cards  ·  most on 5 Jan (5)  ·  1 new card waits for a review"
    )
    assert summary_text(one[:1], 0, TODAY) == "2 cards"
    week = [Bar(TODAY, 7, (1,), {1: 1}), Bar(day(7), 7, (2, 3, 4), {1: 3})]
    assert bar_name(week[0], TODAY) == "This week"
    assert summary_text(week, 0, TODAY).startswith("4 cards  ·  most in 31 Dec")


# The list


def test_search_wants_every_word_and_no_accents() -> None:
    cards = [
        *boxed(card(1), text="Où est la mitochondrie ?"),
        *boxed(card(2), text="What is ATP?"),
    ]
    assert ids(filtered(cards, query="OU mito")) == [1]
    assert ids(filtered(cards, query="note 1")) == [1, 2]  # the note's title counts
    assert ids(filtered(cards, query="atp mito")) == []
    assert ids(filtered(cards, query="  ")) == [1, 2]


def test_show_due_new_and_paused() -> None:
    rows = [card(1, -1), card(2, 4), card(3), card(4, -1, paused=True), card(5, paused=True)]
    due = due_now(rows, NOW, Rules())
    cards = boxed(*rows)
    assert ids(filtered(cards, show=Show.DUE, due=due)) == [1, 3]
    assert ids(filtered(cards, show=Show.NEW)) == [3]
    assert ids(filtered(cards, show=Show.PAUSED)) == [4, 5]
    assert ids(filtered(cards, only={2, 3})) == [2, 3]


def test_sorting_keeps_new_cards_last_and_equal_ones_in_order() -> None:
    cards = boxed(
        card(1),
        card(2, 5, stability=3, missed=1),
        card(3, -1, stability=90, missed=4),
        card(4, 2, stability=3, missed=1),
    )
    assert ids(arranged(cards, Sort.DUE, down=False)) == [3, 4, 2, 1]
    assert ids(arranged(cards, Sort.DUE, down=True)) == [2, 4, 3, 1]
    assert ids(arranged(cards, Sort.STABILITY, down=False)) == [2, 4, 3, 1]
    assert ids(arranged(cards, Sort.MISSED, down=True)) == [3, 2, 4, 1]


@pytest.mark.parametrize(
    ("row", "text"),
    [
        (card(1, -3), "3 days late"),
        (card(1, -1), "1 day late"),
        (card(1, 0), "Today"),
        (card(1, 1), "Tomorrow"),
        (card(1, 12), "5 Jan"),
        (card(1), "New"),
        (card(1, 1, paused=True), "Paused"),
    ],
)
def test_when_a_card_is_due(row: CardRow, text: str) -> None:
    assert due_text(row, TODAY) == text


@pytest.mark.parametrize(
    ("days", "text"),
    [(0.4, "< 1 day"), (1.2, "1 day"), (16.4, "16 days"), (152, "5 months"), (1100, "3 years")],
)
def test_how_long_a_card_is_known(days: float, text: str) -> None:
    assert stability_text(card(1, 1, stability=days).memory) == text


def test_a_card_whose_text_is_gone_is_left_out() -> None:
    found = box_cards([card(1), card(2)], {1: ("Question", "Cells")})
    assert [(c.node_id, c.text, c.note) for c in found] == [(1, "Question", "Cells")]


# Another day


def test_moving_leaves_new_missed_and_paused_cards() -> None:
    rows = [card(1, 3), card(2), card(3, 0, phase=Phase.RELEARNING), card(4, 3, paused=True)]
    assert [c.node_id for c in movable(rows)] == [1]
    moved = move_to(rows, day(12), NOW)
    assert [m.node_id for m in moved] == [1]
    assert local_day(moved[0].after) == day(12)
    assert moved[0].before == NOW + timedelta(days=3)


def test_moved_to_today_is_due_now_and_the_same_day_is_no_move() -> None:
    (moved,) = move_to([card(1, 3), card(2, 0)], TODAY, NOW)
    assert moved.node_id == 1
    assert moved.after <= NOW
    with pytest.raises(ValueError, match="over"):
        move_to([card(1, 3)], day(-1), NOW)


def test_spread_fills_the_light_days() -> None:
    heavy = [card(n, 12) for n in range(1, 15)]
    beside = [card(100 + n, 13) for n in range(4)]
    assert spread_start(heavy, NOW) == day(12)
    moved = {m.node_id: m.after for m in spread(heavy, NOW, among=[*heavy, *beside])}
    counts = [0] * 7
    for each in heavy:
        when = moved.get(each.node_id, NOW + timedelta(days=12))
        counts[(local_day(when) - day(12)).days] += 1
    assert sum(counts) == 14
    counts[1] += len(beside)
    assert max(counts) - min(counts) <= 2


def test_spread_starts_today_for_late_cards() -> None:
    late = [card(n, -5) for n in range(1, 8)]
    assert spread_start(late, NOW) == TODAY
    moved = spread(late, NOW, among=late)
    assert {local_day(m.after) for m in moved} == {day(n) for n in range(7)}
    assert all(m.after <= NOW for m in moved if local_day(m.after) == TODAY)
    assert spread_start([card(1)], NOW) is None
    assert spread([card(1)], NOW, among=[]) == []


def test_what_the_strip_says() -> None:
    moved = move_to([card(1, 3), card(2, 3)], day(12), NOW)
    assert moved_text(moved, day(12), TODAY) == "2 cards moved to 5 Jan"
    assert moved_text(moved[:1], TODAY, TODAY) == "1 card moved to today"
    assert spread_text(16, day(12), TODAY) == "16 cards spread, 5 to 11 Jan"
    assert (paused_text(1, True), paused_text(2, False)) == ("1 card paused", "2 cards resumed")
    assert new_again_text(1) == "1 card is new again"
    assert short_day(day(1), TODAY) == "25 Dec"
