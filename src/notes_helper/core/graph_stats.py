"""The distributions of a statistics course for the graph sketcher (task 10.4). No Qt.

``binomial(n, p)`` and ``poisson(m)`` have a value at each whole number (``mass``);
``tdist(v)`` and ``chi2(v)`` have a height at each x (``density``). ``between`` is the
probability of a part. All of it is worked out through logarithms with ``math`` alone, so a
large n does not overflow, and each side of a curve from its own end, so a small tail is as
right as a large one. ``fault`` says what is wrong with their values.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Final

BINOMIAL: Final = "binomial"
POISSON: Final = "poisson"
T: Final = "tdist"
CHI2: Final = "chi2"
BARS: Final = (BINOMIAL, POISSON)
CURVES: Final = (T, CHI2)
DISTRIBUTIONS: Final = (*BARS, *CURVES)
LARGEST: Final = 1000  # n, the mean and the degrees of freedom

_WHOLE: Final = 1e-9  # a slider's 3.0000000000000004 is 3
_EPS: Final = 1e-16
_TINY: Final = 1e-300
_TURNS: Final = 10_000
_ROOT_TWO: Final = math.sqrt(2)


def whole(value: float) -> bool:
    return math.isfinite(value) and abs(value - round(value)) <= _WHOLE


def fault(name: str, values: Sequence[float]) -> tuple[int, str] | None:
    """Which of ``values`` cannot be, and what it must be; None: they are all right."""
    first = values[0]
    if name == BINOMIAL:
        if not (whole(first) and 1 <= round(first) <= LARGEST):
            return 0, f"must be a whole number from 1 to {LARGEST}"
        return None if 0 <= values[1] <= 1 else (1, "must be from 0 to 1")
    if not first > 0:
        return 0, "must be above 0"
    return None if first <= LARGEST else (0, f"can be {LARGEST} at most")


# Bars


def last(name: str, values: Sequence[float]) -> int:
    """The last whole number with a bar; for Poisson, past which every bar is 0 to a float."""
    if name == BINOMIAL:
        return round(values[0])
    return math.ceil(values[0] + 40 * math.sqrt(values[0]) + 200)


@lru_cache(maxsize=32)
def masses(name: str, values: tuple[float, ...]) -> tuple[float, ...]:
    """The height of each bar, from 0 to the ``last``."""
    top = last(name, values)
    if name == POISSON:
        mean = values[0]
        log_mean = math.log(mean)
        return tuple(math.exp(k * log_mean - mean - math.lgamma(k + 1)) for k in range(top + 1))
    p = values[1]
    if p in (0, 1):
        return tuple(float(k == top * p) for k in range(top + 1))
    yes, no, ways = math.log(p), math.log1p(-p), math.lgamma(top + 1)
    return tuple(
        math.exp(ways - math.lgamma(k + 1) - math.lgamma(top - k + 1) + k * yes + (top - k) * no)
        for k in range(top + 1)
    )


def _mass(name: str, values: tuple[float, ...]) -> Callable[[float], float]:
    bars = masses(name, values)

    def height(x: float) -> float:
        if not whole(x):
            return math.nan
        k = round(x)
        return bars[k] if 0 <= k < len(bars) else 0.0

    return height


# Curves


def t_top(v: float) -> float:
    """The height of the t curve at 0."""
    return math.exp(math.lgamma((v + 1) / 2) - math.lgamma(v / 2)) / math.sqrt(v * math.pi)


def chi2_top(v: float) -> tuple[float, float]:
    """Where the chi-squared curve is highest, and how high; for v up to 2, which has no
    such place, 0 and what the rest of its formula is multiplied by."""
    half = v / 2
    if v <= 2:
        return 0.0, math.exp(-half * math.log(2) - math.lgamma(half))
    place = v - 2
    log = (half - 1) * math.log(place) - place / 2 - half * math.log(2) - math.lgamma(half)
    return place, math.exp(log)


def _t(v: float) -> Callable[[float], float]:
    top, power = t_top(v), (v + 1) / 2
    return lambda x: top * math.exp(-power * math.log1p(x * x / v))


def _chi2(v: float) -> Callable[[float], float]:
    place, top = chi2_top(v)
    power = v / 2 - 1

    def height(x: float) -> float:
        if x < 0 or (x == 0 and v < 2):
            return math.nan  # it starts at 0, and below 2 it has no height there
        if x == 0:
            return top if v == 2 else 0.0
        if v <= 2:
            return top * math.exp(power * math.log(x) - x / 2)
        return top * math.exp(power * (math.log(x / place) - x / place + 1))

    return height


def height(name: str, values: Sequence[float]) -> Callable[[float], float]:
    """The height of a distribution at x; NaN everywhere if its ``values`` cannot be."""
    if fault(name, values) is not None:
        return lambda _x: math.nan
    if name in BARS:
        return _mass(name, tuple(values))
    return _t(values[0]) if name == T else _chi2(values[0])


def spread(name: str, values: Sequence[float]) -> tuple[float, float]:
    """The middle of a curve and how far it spreads, to know where to look at it."""
    v = values[0]
    return (0.0, 1.0) if name == T else (v, math.sqrt(2 * v))


# Areas


def _beta(a: float, b: float, x: float) -> float:
    """The regularised incomplete beta function, by its continued fraction (Lentz)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    if x > (a + 1) / (a + b + 2):
        return 1 - _beta(b, a, 1 - x)
    front = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front += a * math.log(x) + b * math.log1p(-x)
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > _TINY else _TINY)
    total = d
    for m in range(1, _TURNS):
        for part in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d, c = 1 + part * d, 1 + part / c
            d = 1 / (d if abs(d) > _TINY else _TINY)
            c = c if abs(c) > _TINY else _TINY
            total *= d * c
        if abs(d * c - 1) < _EPS * 10:
            break
    return math.exp(front) * total / a


def _t_above(x: float, v: float) -> float:
    """The area of the t curve past ``x``, which is 0 or more."""
    if math.isinf(x):
        return 0.0
    square = x * x
    if square < v:  # near the middle, where v / (v + x^2) would lose digits
        return 0.5 - _beta(0.5, v / 2, square / (v + square)) / 2
    return _beta(v / 2, 0.5, v / (v + square)) / 2


def _gamma(a: float, x: float) -> tuple[float, float]:
    """The regularised incomplete gamma functions: below ``x``, and past it. The smaller
    one is worked out, and the other from it."""
    if x <= 0:
        return 0.0, 1.0
    if math.isinf(x):
        return 1.0, 0.0
    front = math.exp(a * math.log(x) - x - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        for n in range(1, _TURNS):
            term *= x / (a + n)
            total += term
            if term < total * _EPS:
                break
        return front * total, 1 - front * total
    b = x + 1 - a
    c, d = 1 / _TINY, 1 / b
    total = d
    for n in range(1, _TURNS):
        part = -n * (n - a)
        b += 2
        d, c = part * d + b, b + part / c
        d = 1 / (d if abs(d) > _TINY else _TINY)
        c = c if abs(c) > _TINY else _TINY
        total *= d * c
        if abs(d * c - 1) < _EPS * 10:
            break
    return 1 - front * total, front * total


def _both_sides(low: float, high: float, above: Callable[[float], float]) -> float:
    """The area from ``low`` to ``high`` of a curve that is the same on both sides of 0."""
    if low >= 0:
        return above(low) - above(high)
    if high <= 0:
        return above(-high) - above(-low)
    return 1 - above(-low) - above(high)


def between(name: str, values: Sequence[float], low: float, high: float) -> float:
    """The probability from ``low`` to ``high``, either of which may be endless. For bars
    both are whole numbers, and their own bars count. It is 0 or 1 only where that is so:
    what is too small for a float is the least there is, and a little less than 1."""
    least = -math.inf if name == T else 0
    most = values[0] if name == BINOMIAL else math.inf
    low, high = max(low, least), min(high, most)
    if low > high or (low == high and name in CURVES):
        return 0.0
    if low == least and high == most:
        return 1.0
    found = _between(name, values, low, high)
    if name == BINOMIAL and values[1] in (0, 1):
        return found
    return min(max(found, math.ulp(0.0)), math.nextafter(1.0, 0.0))


def _between(name: str, values: Sequence[float], low: float, high: float) -> float:
    if name in BARS:
        bars = masses(name, tuple(values))
        return math.fsum(bars[int(min(low, len(bars))) : int(min(high, len(bars))) + 1])
    v = values[0]
    if name == T:
        return _both_sides(low, high, lambda x: _t_above(x, v))
    (below, above), (below_high, above_high) = (_gamma(v / 2, x / 2) for x in (low, high))
    return above - above_high if low > v else below_high - below


def normal_between(mean: float, deviation: float, low: float, high: float) -> float:
    """The area of the normal curve from ``low`` to ``high``."""

    def above(x: float) -> float:
        return math.erfc(x / _ROOT_TWO) / 2

    return _both_sides((low - mean) / deviation, (high - mean) / deviation, above)
