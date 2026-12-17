"""The shuffle bag behind the Home wallpaper's Cycle and Slideshow (task 7.5), without Qt."""

from __future__ import annotations

import itertools
import random

import pytest

from notes_helper.core.shuffle_bag import BagState, draw, dumps, loads

ITEMS = ("a.png", "b.png", "c.png", "d.png")


def _draws(items: tuple[str, ...], count: int, state: BagState, seed: int) -> list[str]:
    rng = random.Random(seed)
    picked: list[str] = []
    for _ in range(count):
        item, state = draw(items, state, rng)
        picked.append(item)
    return picked


@pytest.mark.parametrize("seed", range(20))
def test_every_item_once_before_any_repeats(seed: int) -> None:
    picked = _draws(ITEMS, len(ITEMS) * 5, BagState(), seed)
    for start in range(0, len(picked), len(ITEMS)):
        assert sorted(picked[start : start + len(ITEMS)]) == sorted(ITEMS)


@pytest.mark.parametrize("seed", range(50))
def test_never_the_same_item_twice_in_a_row_across_a_refill(seed: int) -> None:
    for items in (ITEMS[:2], ITEMS):
        picked = _draws(items, 40, BagState(), seed)
        for first, second in itertools.pairwise(picked):
            assert first != second


def test_the_order_is_random() -> None:
    orders = {tuple(_draws(ITEMS, len(ITEMS), BagState(), seed)) for seed in range(30)}
    assert len(orders) > 5


def test_the_state_survives_a_restart_as_text() -> None:
    rng = random.Random(3)
    state = BagState()
    first: list[str] = []
    for _ in range(2):
        item, state = draw(ITEMS, state, rng)
        first.append(item)
    restored = loads(dumps(state))  # the app closes and starts again
    assert restored == state
    rest = _draws(ITEMS, 2, restored, seed=9)
    assert sorted(first + rest) == sorted(ITEMS)  # the round goes on: no early repeat


@pytest.mark.parametrize("text", ["", "not json", "[1, 2]", '{"last": 3, "drawn": []}'])
def test_unreadable_state_is_a_fresh_bag(text: str) -> None:
    assert loads(text) == BagState()


def test_a_removed_item_leaves_the_bag() -> None:
    state = BagState("a.png", ("a.png", "b.png"))
    rest = _draws(("a.png", "c.png", "d.png"), 2, state, seed=1)
    assert sorted(rest) == ["c.png", "d.png"]  # b left the set; a was shown this round
    rng = random.Random(1)
    for _ in range(20):
        item, state = draw(("c.png",), state, rng)
        assert item == "c.png"  # a single item still draws


def test_an_item_added_mid_round_joins_the_round() -> None:
    state = BagState("a.png", ("a.png",))
    rest = _draws((*ITEMS, "e.png"), 4, state, seed=2)
    assert sorted(rest) == ["b.png", "c.png", "d.png", "e.png"]


def test_an_empty_set_cannot_draw() -> None:
    with pytest.raises(ValueError, match="empty"):
        draw((), BagState(), random.Random())
