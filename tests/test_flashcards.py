"""Flashcards (task 8.8), without storage: what FSRS makes of each grade, what is due, the
counts, and one review or drill from the first card to the last."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from random import Random

import pytest

from notes_helper.core.flashcards import (
    FORWARD,
    POSTPONE_DAYS,
    CardRow,
    Grade,
    Memory,
    Moved,
    Phase,
    Rules,
    Session,
    all_due,
    bring_forward,
    count_by_note,
    count_due,
    drill_cards,
    due_cards,
    forward_choices,
    forward_text,
    local_day,
    mixed,
    outcomes,
    postponable,
    postpone,
    postpone_choices,
    postponed_text,
    recall,
    review,
    wait_text,
)
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree, split

# Noon local time, so a few hours either way stay on the same day in every time zone.
NOW = datetime(2026, 12, 24, 12, 0).astimezone().astimezone(UTC)
MISSED, HARD, GOOD, EASY = Grade


def _memory(due_in: float, *, first_days_ago: float = 30) -> Memory:
    """A learnt card due in ``due_in`` days (negative: overdue)."""
    return Memory(
        Phase.REVIEW,
        None,
        stability=10.0,
        difficulty=5.0,
        due=NOW + timedelta(days=due_in),
        last_review=NOW + timedelta(days=due_in - 10),
        first_review=NOW - timedelta(days=first_days_ago),
    )


def _card(node: int, memory: Memory | None = None, *, note: int = 1, book: int = 1) -> CardRow:
    return CardRow(node, note, book, memory)


def _ids(cards: list[CardRow]) -> list[int]:
    return [card.node_id for card in cards]


# Grades


def test_each_grade_sets_the_next_date_of_a_learnt_card() -> None:
    memory = _memory(0)
    after = outcomes(memory, NOW)
    assert after[MISSED].due == NOW + timedelta(minutes=10)
    assert after[MISSED].phase is Phase.RELEARNING
    waits = [after[g].due - NOW for g in (HARD, GOOD, EASY)]
    assert timedelta(days=1) < waits[0] < waits[1] < waits[2]
    assert all(after[g].phase is Phase.REVIEW for g in (HARD, GOOD, EASY))
    assert after[MISSED].stability < memory.stability < after[GOOD].stability


def test_a_new_card_takes_short_steps_and_easy_skips_them() -> None:
    after = outcomes(None, NOW)
    assert [wait_text(after[g].due, NOW) for g in (MISSED, GOOD)] == ["1 min", "10 min"]
    assert after[GOOD].phase is Phase.LEARNING
    assert after[EASY].phase is Phase.REVIEW and after[EASY].due > NOW + timedelta(days=1)
    assert all(m.first_review == m.last_review == NOW for m in after.values())
    learnt = review(after[GOOD], GOOD, NOW + timedelta(minutes=10))
    assert learnt.phase is Phase.REVIEW and learnt.first_review == NOW


def test_only_missing_a_learnt_card_is_a_lapse() -> None:
    missed_new = review(None, MISSED, NOW)
    assert missed_new.lapses == 0
    missed = review(_memory(0), MISSED, NOW)
    assert missed.lapses == 1
    assert review(missed, MISSED, NOW).lapses == 1  # still the same lapse


def test_the_date_shown_is_the_date_given() -> None:
    memory = _memory(-2)
    shown = outcomes(memory, NOW)
    assert all(review(memory, grade, NOW) == shown[grade] for grade in Grade)


def test_an_early_review_moves_the_date_less_than_one_on_time() -> None:
    memory = _memory(8)  # two days into a wait of ten
    early = review(memory, GOOD, NOW)
    on_time = review(memory, GOOD, memory.due)
    assert early.due > NOW and early.stability < on_time.stability


def test_the_rules_change_the_wait() -> None:
    memory = _memory(0)
    usual = review(memory, GOOD, NOW).due
    assert review(memory, GOOD, NOW, Rules(retention=0.95)).due < usual
    long = replace(memory, stability=5000.0)
    assert review(long, GOOD, NOW).due == NOW + timedelta(days=365)


@pytest.mark.parametrize(
    ("wait", "text"),
    [
        (timedelta(seconds=20), "1 min"),
        (timedelta(minutes=10), "10 min"),
        (timedelta(hours=5), "5 h"),
        (timedelta(days=1), "1 day"),
        (timedelta(days=18), "18 days"),
        (timedelta(days=31), "1 month"),
        (timedelta(days=90), "3 months"),
        (timedelta(days=364), "11 months"),
        (timedelta(days=365), "1 year"),
    ],
)
def test_wait_text(wait: timedelta, text: str) -> None:
    assert wait_text(NOW + wait, NOW) == text


# What is due


def test_the_most_overdue_comes_first_and_new_cards_last() -> None:
    cards = [_card(1), _card(2, _memory(-1)), _card(3, _memory(-9)), _card(4, _memory(3))]
    assert _ids(due_cards(cards, NOW)) == [3, 2, 1]


def test_a_card_is_due_all_day() -> None:
    later_today = _memory(8 / 24)  # 20:00
    tomorrow = _memory(16 / 24)  # 04:00 the next day
    assert _ids(due_cards([_card(1, later_today), _card(2, tomorrow)], NOW)) == [1]


def test_new_cards_have_a_daily_number_for_each_notebook() -> None:
    cards = [_card(n) for n in range(1, 6)] + [_card(n, book=2) for n in range(11, 13)]
    assert _ids(due_cards(cards, NOW, Rules(new_a_day=3))) == [1, 2, 3, 11, 12]
    # One started today has used up a place, one started yesterday has not.
    cards += [_card(6, _memory(4, first_days_ago=0)), _card(7, _memory(4, first_days_ago=1))]
    assert _ids(due_cards(cards, NOW, Rules(new_a_day=3))) == [1, 2, 11, 12]


def test_counts_of_the_notes_add_up_to_the_notebook() -> None:
    cards = [
        _card(1, _memory(-2)),
        _card(2),
        _card(3),
        _card(4, _memory(1)),
        _card(5, note=2),
        _card(6, _memory(0), note=2),
        _card(7, _memory(5), note=2),
    ]
    rules = Rules(new_a_day=2)
    whole = count_due(cards, NOW, rules)
    notes = count_by_note(cards, NOW, rules)
    one, two = notes[1], notes[2]
    assert (whole.cards, whole.due, whole.new) == (7, 4, 2)
    assert (one.cards, one.due, one.new) == (4, 3, 2)
    assert (two.cards, two.due, two.new) == (3, 1, 0)
    tomorrow = local_day(NOW) + timedelta(days=1)
    # Tomorrow: card 4 is due, and card 5 is the new one that did not fit today.
    assert (whole.next_day, whole.next_count) == (tomorrow, 2)
    assert (one.next_day, one.next_count) == (tomorrow, 1)
    assert (two.next_day, two.next_count) == (tomorrow, 1)


def test_counts_with_nothing_due() -> None:
    assert count_due([], NOW).next_day is None
    count = count_due([_card(1, _memory(3)), _card(2, _memory(3)), _card(3, _memory(9))], NOW)
    assert (count.due, count.next_day, count.next_count) == (0, date(2026, 12, 27), 2)


def test_reviews_have_a_daily_number_for_each_notebook() -> None:
    """Task 8.18: the most overdue are kept; the rest wait, and Postpone still sees them."""
    rules = Rules(reviews_a_day=2)
    cards = [_card(n, _memory(-n)) for n in (1, 2, 3)]
    cards += [_card(9, _memory(-1), book=2), _card(10)]
    assert _ids(due_cards(cards, NOW, rules)) == [3, 2, 9, 10]
    assert _ids(all_due(cards, NOW, rules)) == [3, 2, 1, 9, 10]
    assert _ids(due_cards(cards, NOW)) == [3, 2, 1, 9, 10]  # no limit at first
    assert count_due(cards, NOW, rules).due == 4


def test_a_card_graded_today_used_up_a_place_and_still_comes_back() -> None:
    rules = Rules(reviews_a_day=2)
    done = review(_memory(-5), GOOD, NOW)
    missed = review(_memory(-5), MISSED, NOW)
    new_today = review(None, GOOD, NOW)  # in its short steps: no review of a learnt card
    waiting = [_card(3, _memory(-3)), _card(4, _memory(-1))]
    later = NOW + timedelta(minutes=30)
    assert _ids(due_cards([_card(1, done), *waiting], later, rules)) == [3]
    assert _ids(due_cards([_card(1, new_today), *waiting], later, rules)) == [3, 4, 1]
    both = [_card(1, done), _card(2, missed), *waiting]
    assert _ids(due_cards(both, later, rules)) == [2]


def test_cards_over_the_daily_number_are_next_tomorrow() -> None:
    rules = Rules(reviews_a_day=2)
    cards = [_card(n, _memory(-n), note=n) for n in (1, 2, 3, 4, 5)]
    count = count_due(cards, NOW, rules)
    tomorrow = local_day(NOW) + timedelta(days=1)
    assert (count.due, count.next_day, count.next_count) == (2, tomorrow, 2)
    notes = count_by_note(cards, NOW, rules)
    last = notes[1]  # the least overdue: in two days
    assert (last.due, last.next_day) == (0, tomorrow + timedelta(days=1))
    assert len(notes) == 5 and sum(count.due for count in notes.values()) == 2


def test_a_mixed_session_has_the_same_cards_in_another_order() -> None:
    cards = [_card(n) for n in range(20)]
    shuffled = mixed(cards, Random(1))
    assert shuffled != cards and sorted(_ids(shuffled)) == _ids(cards)


def test_a_drill_has_every_card_with_the_due_ones_first() -> None:
    cards = [_card(1, _memory(4)), _card(2, _memory(-1)), _card(3), _card(4, _memory(-5), note=2)]
    due = due_cards(cards, NOW)
    assert _ids(drill_cards(cards, due)) == [4, 2, 3, 1]
    assert _ids(drill_cards(cards[:3], due)) == [2, 3, 1]


# Reschedule (task 8.9)


def _stable(node: int, stability: float, due_in: float = -1) -> CardRow:
    return _card(node, replace(_memory(due_in), stability=stability))


def _moved(cards: list[CardRow], number: int) -> list[CardRow]:
    """``cards`` with their dates after postponing."""
    after = {m.node_id: m.after for m in postpone(cards, number, NOW)}
    return [
        replace(c, memory=replace(c.memory, due=after[c.node_id]))
        if c.memory is not None and c.node_id in after
        else c
        for c in cards
    ]


def test_postpone_takes_the_best_remembered_due_cards_and_the_count_drops() -> None:
    cards = [_stable(1, 5), _stable(2, 80), _stable(3, 20), _stable(4, 40), _stable(5, 300, 9)]
    assert _ids(postponable(cards, NOW)) == [2, 4, 3, 1]  # 5 is not due
    assert {m.node_id for m in postpone(cards, 2, NOW)} == {2, 4}
    assert count_due(cards, NOW).due == 4
    after = _moved(cards, 2)
    assert count_due(after, NOW).due == 2
    assert {c.node_id for c in due_cards(after, NOW)} == {1, 3}


def test_a_stable_card_long_overdue_is_not_put_off_first() -> None:
    late, fresh = _stable(1, 60, due_in=-200), _stable(2, 30, due_in=0)
    assert late.memory is not None and fresh.memory is not None
    then = NOW + timedelta(days=POSTPONE_DAYS)
    assert recall(late.memory, then) < recall(fresh.memory, then)
    assert _ids(postponable([late, fresh], NOW)) == [2, 1]


def test_recall_falls_with_time_and_is_the_wanted_share_on_the_due_date() -> None:
    memory = review(None, EASY, NOW)
    assert recall(memory, NOW) == 1
    assert recall(memory, memory.due) == pytest.approx(0.9, abs=0.01)
    assert recall(memory, memory.due + timedelta(days=30)) < 0.9


def test_new_and_just_missed_cards_are_never_postponed() -> None:
    missed = replace(_memory(0), phase=Phase.RELEARNING, step=0, stability=500.0)
    learning = replace(_memory(0), phase=Phase.LEARNING, step=0, stability=500.0)
    cards = [_card(1), _card(2, missed), _card(3, learning), _stable(4, 1)]
    assert [m.node_id for m in postpone(cards, 9, NOW)] == [4]
    assert postpone(cards[:3], 9, NOW) == [] and postpone(cards, 0, NOW) == []


def test_postponed_cards_fill_the_lightest_days_and_the_best_remembered_wait_longest() -> None:
    today = local_day(NOW)
    due = [_stable(n, stability=n) for n in range(1, 11)]
    waiting = [_stable(100 + n, 1, due_in=1) for n in range(4)]  # tomorrow is full already
    moved = postpone(due, 10, NOW, among=due + waiting)
    days = {m.node_id: (local_day(m.after) - today).days for m in moved}
    counts = [list(days.values()).count(n) for n in range(1, POSTPONE_DAYS + 1)]
    assert counts == [0, 2, 2, 2, 2, 1, 1]
    in_order = [days[n] for n in range(1, 11)]
    assert in_order == sorted(in_order)


def test_a_postponed_card_is_due_on_its_new_day_and_fsrs_counts_the_whole_wait() -> None:
    card = _stable(1, 10, 0)
    (moved,) = postpone([card], 1, NOW)
    assert card.memory is not None and moved.before == card.memory.due
    later = replace(card, memory=replace(card.memory, due=moved.after))
    assert due_cards([later], NOW) == []
    then = moved.after - timedelta(hours=8)  # that morning
    assert due_cards([later], then) == [later]
    assert review(later.memory, GOOD, then) == review(card.memory, GOOD, then)


@pytest.mark.parametrize(
    ("number", "choices"),
    [
        (48, [("A quarter", 12), ("Half", 24), ("All", 48)]),
        (9, [("A quarter", 3), ("Half", 5), ("All", 9)]),
        (3, [("A quarter", 1), ("Half", 2), ("All", 3)]),
        (2, [("Half", 1), ("All", 2)]),
        (1, [("All", 1)]),
        (0, []),
    ],
)
def test_postpone_choices(number: int, choices: list[tuple[str, int]]) -> None:
    assert postpone_choices(number) == choices


def _day_cards(*days: int) -> list[CardRow]:
    return [_card(n, _memory(d)) for n, d in enumerate(days, 1)]


def test_bring_forward_makes_the_days_asked_for_due_today() -> None:
    cards = [*_day_cards(-1, 0, 1, 1, 3, 4, 7, 8), _card(20)]
    assert forward_choices(cards, NOW) == [
        ("Tomorrow", 1, 2),
        ("Next 3 days", 3, 3),
        ("Next 7 days", 7, 5),
    ]
    moved = bring_forward(cards, 3, NOW)
    assert [m.node_id for m in moved] == [3, 4, 5]
    assert forward_text(moved) == "3 cards brought forward to today"
    after = {m.node_id: m.after for m in moved}
    assert [m.before for m in moved] == [c.memory.due for c in cards[2:5] if c.memory is not None]
    now_due = [
        replace(c, memory=replace(c.memory, due=after[c.node_id]))
        for c in cards
        if c.memory is not None and c.node_id in after
    ]
    assert count_due(now_due, NOW).due == 3


def test_a_choice_with_no_more_cards_is_left_out() -> None:
    assert forward_choices(_day_cards(1, 6), NOW) == [("Tomorrow", 1, 1), ("Next 7 days", 7, 2)]
    assert forward_choices(_day_cards(2, 3), NOW) == [("Next 3 days", 3, 2)]
    assert forward_choices([*_day_cards(0, 8), _card(9)], NOW) == []
    assert [days for _, days in FORWARD] == sorted(days for _, days in FORWARD)


def test_postponed_cards_can_all_be_brought_forward_again() -> None:
    cards = _moved(_day_cards(-1, -1, -1), 3)
    assert count_due(cards, NOW).due == 0
    assert len(bring_forward(cards, POSTPONE_DAYS, NOW)) == 3


def test_postponed_text() -> None:
    def text(*days: date) -> str:
        noon = [datetime(d.year, d.month, d.day, 12).astimezone(UTC) for d in days]
        return postponed_text([Moved(1, NOW, n) for n in noon], date(2026, 12, 24))

    assert text(date(2026, 12, 25)) == "1 card postponed, back tomorrow"
    assert text(*[date(2026, 12, 28)] * 2) == "2 cards postponed, back on 28 Dec"
    assert text(date(2026, 12, 30), date(2026, 12, 26)) == "2 cards postponed, back 26 to 30 Dec"
    assert text(date(2026, 12, 30), date(2027, 1, 2)) == "2 cards postponed, back 30 Dec to 2 Jan"


# A session


def test_a_missed_card_comes_back_until_it_is_known() -> None:
    session = Session([_card(1, _memory(0)), _card(2, _memory(0))])
    assert session.counts() and set(session.outcomes(NOW)) == set(Grade)
    result = session.grade(MISSED, NOW)
    assert result.node_id == 1 and result.memory is not None
    assert session.left == 2  # it went to the back
    session.grade(GOOD, NOW)
    assert session.current == _card(1, _memory(0)) and session.memory() == result.memory
    session.grade(MISSED, NOW)
    assert session.left == 1
    session.grade(GOOD, NOW)
    assert session.current is None and session.left == 0
    assert session.first_grades == {1: MISSED, 2: GOOD}
    with pytest.raises(ValueError, match="no card left"):
        session.grade(GOOD, NOW)


def test_practice_moves_no_dates() -> None:
    session = Session([_card(1, _memory(0)), _card(2, _memory(6))], counting={1})
    assert session.grade(GOOD, NOW).memory is not None
    assert not session.counts() and session.outcomes(NOW) == {}
    assert session.grade(MISSED, NOW).memory is None
    assert session.left == 1  # missed: once more, still as practice
    assert not session.counts() and session.memory() == _memory(6)
    assert session.grade(HARD, NOW).memory is None
    assert session.current is None


def test_undo_takes_the_grades_back_one_by_one() -> None:
    session = Session([_card(1), _card(2, _memory(6))], counting={1})
    assert not session.can_undo and session.undo() is None
    session.grade(EASY, NOW)
    session.grade(MISSED, NOW)
    session.grade(GOOD, NOW)
    assert session.current is None
    undone = session.undo()
    assert undone is not None and (undone.node_id, undone.stored) == (2, False)
    assert session.first_grades == {1: EASY, 2: MISSED}  # that was its second grade
    session.undo()
    undone = session.undo()
    assert undone is not None and (undone.node_id, undone.before, undone.stored) == (1, None, True)
    assert session.left == 2 and session.first_grades == {} and session.memory() is None


def test_a_card_that_is_gone_leaves_the_session() -> None:
    session = Session([_card(1), _card(2), _card(3)])
    session.grade(MISSED, NOW)
    session.grade(EASY, NOW)
    session.drop(1)
    session.drop(99)
    assert (session.total, session.left) == (2, 1)
    undone = session.undo()
    assert undone is not None and undone.node_id == 2
    assert session.left == 2 and not session.can_undo


# The flag on the row


def test_the_flag_is_stored_in_the_style_and_only_when_on() -> None:
    assert Style(card=True).to_json() == '{"card": true}'
    assert Style(card=False).to_json() == Style().to_json() == "{}"
    assert Style.from_json('{"card": true}').card is True
    assert Style.from_json('{"card": false}') == Style()
    with pytest.raises(ValueError, match="card"):
        Style.from_json('{"card": 1}')


def test_splitting_a_card_leaves_one_card() -> None:
    row = Node(1, 1, None, 0, NodeType.LINE, "Question", Style(card=True), None, None)
    answer = Node(2, 1, 1, 0, NodeType.LINE, "Answer", Style(), None, None)
    tree = split(Tree([row, answer]), 1, 4, -1)
    assert (tree[1].style.card, tree[-1].style.card) == (True, None)  # it keeps the answer
    alone = split(Tree([row]), 1, 0, -1)
    assert (alone[1].style.card, alone[-1].style.card) == (None, True)  # all the text moved
