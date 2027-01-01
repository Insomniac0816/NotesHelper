"""The line or curve of best fit through the points of a graph (tasks 9.24 and 10.4). No Qt.

``best_fit`` works it out by least squares, with r², or says why there is none: too few
points, or all of them at one x. An exponential is the line through the logarithms of y, as
most calculators have it, and its r² is that line's. ``equation`` and ``r_squared`` say it in
short numbers: ``=`` for an exact one, ``≈`` for one that had to be rounded. They come as
pieces, each with whether it is a letter of maths, so a painter can set those in italics.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import lru_cache
from typing import Final, NamedTuple

from notes_helper.core.graph_expr import number_text


class Piece(NamedTuple):
    text: str
    italic: bool = False
    raised: bool = False  # a power


type Pieces = tuple[Piece, ...]

MINUS: Final = "\u2212"
ABOUT: Final = "\u2248"
SQUARED: Final = "\u00b2"
NOISE: Final = 1e-12  # of the numbers it came from: what is left of a sum that is 0
PLAIN: Final = (1e-4, 1e6)  # what stands before e^x is a number between these

TOO_LARGE: Final = "its numbers are too large"


class FitCurve(StrEnum):
    LINE = "line"
    QUADRATIC = "quadratic"
    EXPONENTIAL = "exponential"


NO_FIT: Final = {  # what a line's row says before the reason
    FitCurve.LINE: "No line of best fit",
    FitCurve.QUADRATIC: "No quadratic",
    FitCurve.EXPONENTIAL: "No exponential curve",
}


@dataclass(frozen=True)
class BestFit:
    """``y = square x^2 + slope x + start``, or for an exponential ``y = e^(slope x + start)``;
    or ``reason``: why there is none. ``r2`` is None where it has no meaning: every y is the
    same."""

    slope: float = math.nan
    start: float = math.nan
    r2: float | None = None
    reason: str = ""
    size: float = 0.0  # what ``start`` was worked out from, against which it is rounded
    curve: FitCurve = FitCurve.LINE
    square: float = 0.0
    slope_size: float = 0.0  # as ``size``, for the slope of a quadratic

    @property
    def ok(self) -> bool:
        return not self.reason

    def at(self, x: float) -> float:
        if self.curve is FitCurve.EXPONENTIAL:
            try:
                return math.exp(self.slope * x + self.start)
            except OverflowError:
                return math.inf
        return (self.square * x + self.slope) * x + self.start


@lru_cache(maxsize=64)
def best_fit(points: Sequence[tuple[float, float]], curve: FitCurve = FitCurve.LINE) -> BestFit:
    """The ``curve`` through ``points`` (a tuple) with the least squares of what is left up
    and down."""
    if curve is FitCurve.QUADRATIC:
        return _quadratic(points)
    if curve is FitCurve.EXPONENTIAL:
        if any(y <= 0 for _, y in points):
            return BestFit(reason="every y must be above 0", curve=curve)
        return replace(_line([(x, math.log(y)) for x, y in points]), curve=curve)
    return _line(points)


def _line(points: Sequence[tuple[float, float]]) -> BestFit:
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
        return BestFit(reason=TOO_LARGE)
    if abs(start) < NOISE * size:
        start = 0.0
    return BestFit(slope, start, 1.0 if r2 > 1 - NOISE else r2, size=size)


def _quadratic(points: Sequence[tuple[float, float]]) -> BestFit:
    curve = FitCurve.QUADRATIC
    if len({x for x, _ in points}) < 3:
        return BestFit(reason="it needs three or more points with different x", curve=curve)
    count = len(points)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    wide, tall = max(xs) - min(xs), max(ys) - min(ys)
    x_mean, y_mean = math.fsum(x / count for x in xs), math.fsum(y / count for y in ys)
    if tall == 0:
        return BestFit(0.0, ys[0], None, size=abs(ys[0]), curve=curve)
    across = [(x - x_mean) / wide for x in xs]
    up = [(y - y_mean) / tall for y in ys]
    # A line and a bend that have nothing in common over these points, so each is worked out
    # by itself: with x and x^2 numbers such as years would leave few right digits.
    xx = math.fsum(a * a for a in across)
    lean, lift = math.fsum(a * a * a for a in across) / xx, xx / count
    bends = [a * a - lean * a - lift for a in across]
    bb = math.fsum(b * b for b in bends)
    yy = math.fsum(v * v for v in up)
    if bb < NOISE * NOISE:
        return BestFit(reason="two of the three x are too close together", curve=curve)
    along = math.fsum(a * v for a, v in zip(across, up, strict=True)) / xx
    bend = math.fsum(b * v for b, v in zip(bends, up, strict=True)) / bb
    if abs(bend) < NOISE * 100:
        bend = 0.0
    r2 = (along * along * xx + bend * bend * bb) / yy
    square = bend * tall / wide / wide
    tilt = (along - bend * lean) * tall / wide  # its slope at the mean of x
    slope = tilt - 2 * square * x_mean
    start = y_mean - bend * lift * tall - tilt * x_mean + square * x_mean * x_mean
    slope_size = max(tall / wide, abs(2 * square * x_mean))
    size = max(abs(y_mean), tall, abs(tilt * x_mean), abs(square * x_mean * x_mean))
    if not all(map(math.isfinite, (square, slope, start, r2, size))):
        return BestFit(reason=TOO_LARGE, curve=curve)
    slope = 0.0 if abs(slope) < NOISE * slope_size else slope
    start = 0.0 if abs(start) < NOISE * size else start
    r2 = 1.0 if r2 > 1 - NOISE else r2
    return BestFit(slope, start, r2, "", size, curve, square, slope_size)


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


def _before(number: str) -> str:
    """A number before a letter: 1x is x."""
    return {"1": "", "-1": MINUS}.get(number, _signed(number))


def _added(number: str) -> str:
    return f" {MINUS if number[0] == '-' else '+'} {number.lstrip('-')}"


def equation(fit: BestFit) -> Pieces:
    """``y ≈ 1.97x + 0.1464``, ``y = 2x² + 3x + 1`` or ``y ≈ 2.075e^(0.3953x)``."""
    if fit.curve is FitCurve.EXPONENTIAL:
        return _exponential(fit)
    square, exact_square = short(fit.square, abs(fit.square))
    slope, exact_slope = short(fit.slope, max(abs(fit.slope), fit.slope_size))
    start, exact_start = short(fit.start, fit.size)
    sign = "=" if exact_square and exact_slope and exact_start else ABOUT
    pieces = [Piece("y", True), Piece(f" {sign} ")]
    if square != "0":
        pieces += [Piece(_before(square)), Piece("x", True), Piece(SQUARED)]
    if slope != "0":
        number = _before(slope)
        if square != "0":
            number = _added(slope) if slope not in ("1", "-1") else _added(slope)[:-1]
        pieces += [Piece(number), Piece("x", True)]
    if start != "0" or len(pieces) == 2:
        pieces.append(Piece(_added(start) if len(pieces) > 2 else _signed(start)))
    return _joined(pieces)


def _exponential(fit: BestFit) -> Pieces:
    slope, exact = short(fit.slope, abs(fit.slope))
    first = fit.at(0)
    lead = [Piece("y", True)]
    if slope == "0":
        number, exact_first = short(first, first)
        return _joined([*lead, Piece(f" {'=' if exact_first else ABOUT} {number}")])
    power = [Piece(_before(slope), raised=True), Piece("x", True, True)]
    if PLAIN[0] <= first < PLAIN[1]:
        number, exact_first = short(first, first)
        sign = "=" if exact and exact_first else ABOUT
        return _joined([*lead, Piece(f" {sign} {_before(number)}"), Piece("e", True), *power])
    # Far from 0, as years are, what stands before would have a row of zeros.
    start, exact_start = short(fit.start, fit.size)
    sign = "=" if exact and exact_start else ABOUT
    rest = Piece(_added(start), raised=True)
    return _joined([*lead, Piece(f" {sign} "), Piece("e", True), *power, rest])


def _joined(pieces: Sequence[Piece]) -> Pieces:
    """``pieces`` without empty ones, and with those of one look as one."""
    done: list[Piece] = []
    for piece in pieces:
        if done and done[-1][1:] == piece[1:]:
            done[-1] = Piece(done[-1].text + piece.text, *piece[1:])
        elif piece.text:
            done.append(piece)
    return tuple(done)


def r_squared(fit: BestFit) -> Pieces:
    """``r² ≈ 0.9944``; nothing where it has no meaning. It never becomes 1 by rounding."""
    if fit.r2 is None:
        return ()
    number, exact = short(fit.r2, 1.0)
    if number == "1" and fit.r2 != 1:
        number, exact = "0.9999", False
    if number == "0" and fit.r2 != 0:
        number, exact = number_text(float(f"{fit.r2:.1g}")), False
    return Piece("r", True), Piece(f"{SQUARED} {'=' if exact else ABOUT} {number}")


def text(pieces: Pieces) -> str:
    """In one line: a power in brackets, ``2e^(0.5x)``."""
    said, raised = "", False
    for piece in pieces:
        if piece.raised != raised:
            said, raised = said + ("^(" if piece.raised else ")"), piece.raised
        said += piece.text
    return said + (")" if raised else "")


__all__ = [
    "NO_FIT",
    "BestFit",
    "FitCurve",
    "Piece",
    "Pieces",
    "best_fit",
    "equation",
    "r_squared",
    "short",
    "text",
]
