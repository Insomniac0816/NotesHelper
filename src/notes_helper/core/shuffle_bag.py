"""A shuffle bag (task 7.5): the Home wallpaper's Cycle and Slideshow draw the next picture
from the student's set with it.

Every item comes once, in random order, before any comes again (one round), and the
item drawn last never comes straight back, not even when a round starts again. An item
taken out of the set leaves the bag; one added mid-round joins the round.

``BagState`` is what is kept between draws, and between runs of the app: the item drawn
last and the items already drawn this round. ``dumps``/``loads`` turn it into text for
the settings file; text that cannot be read counts as a fresh bag.
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BagState:
    last: str = ""  # "" before the first draw
    drawn: tuple[str, ...] = ()  # drawn this round, oldest first


def draw(items: Sequence[str], state: BagState, rng: random.Random) -> tuple[str, BagState]:
    """The next item of ``items`` and the bag's new state. ``items`` must not be empty."""
    if not items:
        raise ValueError("cannot draw from an empty set")
    unique = list(dict.fromkeys(items))
    drawn = tuple(item for item in state.drawn if item in unique)  # removed items leave
    left = [item for item in unique if item not in drawn]
    if not left:  # the round is over: a new one, without the last item first
        drawn = ()
        left = [item for item in unique if item != state.last] or unique
    picked = rng.choice(left)
    return picked, BagState(picked, (*drawn, picked))


def dumps(state: BagState) -> str:
    return json.dumps({"last": state.last, "drawn": list(state.drawn)}, separators=(",", ":"))


def loads(text: str) -> BagState:
    try:
        data = json.loads(text)
    except ValueError:
        return BagState()
    if not isinstance(data, dict):
        return BagState()
    last = data.get("last")
    drawn = data.get("drawn")
    if not isinstance(last, str) or not isinstance(drawn, list):
        return BagState()
    return BagState(last, tuple(item for item in drawn if isinstance(item, str)))
