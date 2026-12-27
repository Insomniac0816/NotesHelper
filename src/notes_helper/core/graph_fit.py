"""The straight line of best fit through the points of a graph (task 9.24). No Qt.

``best_fit`` works it out by least squares, with r², or says why there is no line: too few
points, or all of them at one x. ``equation`` and ``r_squared`` say it in short numbers:
``=`` for an exact one, ``≈`` for one that had to be rounded. They come as pieces, each
with whether it is a letter of maths, so a painter can set those in italics.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from notes_helper.core.graph_expr import number_text

type Pieces = tuple[tuple[str, bool], ...]  # text, and whether it is in italics

MINUS: Final = "\u2212"
ABOUT: Final = "\u2248"
SQUARED: Final = "\u00b2"
NOISE: Final = 1e-12  # of the numbers it came from: what is left of a sum that is 0


@dataclass(frozen=True)
class BestFit:
    """``y = slope x + start``, or ``reason``: why there is no line. ``r2`` is None where
    it has no meaning: every y is the same."""

    slope: float = math.nan
    start: float = math.nan
    r2: float | None = None
    reason: str = ""
    size: float = 0.0  # what ``start`` was worked out from, against which it is rounded

    @property
    def ok(self) -> bool:
        return not self.reason

    def at(self, x: float) -> float:
        return self.slope * x + self.start


@lru_cache(maxsize=64)
def best_fit(points: Sequence[tuple[float, float]]) -> BestFit:
    """The line through ``points`` (a tuple) with the least squares of what is left up and
    down."""
    count = len(points)
    if count < 2:
        return BestFit(reason="it needs two or more points")
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    wide, tall = max(xs) - min(xs), max(ys) - min(ys)
    if wide == 0:
        return BestFit(
            reason=f"every point is at x\u00a0=\u00a0{_signed(short(xs[0], abs(xs[0]))[0])}"
        )
    x_mean, y_mean = math.fsum(x / count for x in xs), math.fsum(y / count for y in ys)
    if tall == 0:
        return BestFit(0.0, ys[0], None, size=abs(ys[0]))
    # In shares of how far they spread, so numbers of any size can be squared.
    across = [(x - x_mean) / wide for x in xs]
    up = [(y - y_mean) / tall for y in ys]
    xx = math.fsum(a * a for a in across)
    yy = math.fsum(b * b for b in up)
    xy = math.fsum(a * b for a, b in zip(across, up, strict=True))
    share = xy / xx
    r2 = xy * xy / (xx * yy)
    if abs(share) < NOISE:
        share = r2 = 0.0
    slope = share * tall / wide
    start = y_mean - slope * x_mean
    size = max(abs(y_mean), abs(slope * x_mean), tall)
    if not all(map(math.isfinite, (slope, start, r2))):
        return BestFit(reason="its numbers are too large")
    if abs(start) < NOISE * size:
        start = 0.0
    return BestFit(slope, start, 1.0 if r2 > 1 - NOISE else r2, size=size)


# In numbers


def short(value: float, size: float) -> tuple[str, bool]:
    """``value`` in as few digits as say it, and whether that is exact: 4.5, or 7.667 for
    7.66666. ``size``: what it was worked out from, against which a tiny error is measured."""

    if value == 0 or abs(value) <= 1e-9 * size:
        return "0", True
    size = max(size, abs(value))
    exact = round(value, 5 - math.floor(math.log10(size)))  # six digits of the largest
    if abs(value - exact) <= 1e-9 * size:
        return number_text(exact), True
    if abs(value) >= 1000:
        return number_text(round(value)), False
    return number_text(round(value, 3 - math.floor(math.log10(abs(value))))), False


def _signed(number: str) -> str:
    return number.replace("-", MINUS)


def equation(fit: BestFit) -> Pieces:
    """``y ≈ 1.97x + 0.1464``."""
    slope, exact = short(fit.slope, abs(fit.slope))
    start, exact_too = short(fit.start, fit.size)
    sign = "=" if exact and exact_too else ABOUT
    if slope == "0":
        return ("y", True), (f" {sign} {_signed(start)}", False)
    slope = {"1": "", "-1": MINUS}.get(slope, _signed(slope))
    pieces: Pieces = (("y", True), (f" {sign} {slope}", False), ("x", True))
    if start == "0":
        return pieces
    return *pieces, (f" {MINUS if start[0] == '-' else '+'} {start.lstrip('-')}", False)


def r_squared(fit: BestFit) -> Pieces:
    """``r² ≈ 0.9944``; nothing where it has no meaning. It never becomes 1 by rounding."""
    if fit.r2 is None:
        return ()
    number, exact = short(fit.r2, 1.0)
    if number == "1" and fit.r2 != 1:
        number, exact = "0.9999", False
    if number == "0" and fit.r2 != 0:
        number, exact = number_text(float(f"{fit.r2:.1g}")), False
    return ("r", True), (f"{SQUARED} {'=' if exact else ABOUT} {number}", False)


def text(pieces: Pieces) -> str:
    return "".join(piece for piece, _ in pieces)


__all__ = ["BestFit", "Pieces", "best_fit", "equation", "r_squared", "short", "text"]
