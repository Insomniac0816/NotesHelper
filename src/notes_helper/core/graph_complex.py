"""The lines of a graph of the complex plane (task 10.9). No Qt.

``graph.read_graph`` hands the lines of such a graph to ``read_plane``. In them ``i`` is the
imaginary unit and ``z`` is ``x + yi``, unless ``z`` has a value of its own. A line comes out as
one of these, in x and y and with plain numbers, so what draws a graph stays in real numbers:

- a line in x and y, a slider or a real value: as it is
- a number, ``w = 3 + 4i``: its ``Argand.value``
- a locus, ``|z - 2| = 3``: an equation in x and y, with its ``Shape`` if it has one
- a region, ``|z| < 2``: a side for each sign, as ``graph_region`` has them
- the roots of a number, ``z^3 = 8``: points, and the circle they are on

``Read.typed`` is the line before that, which is what its row and the LaTeX show. Where a line
can have nothing on the plane it is an error that says why.
"""

from __future__ import annotations

import cmath
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core.graph import (
    Argand,
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    LineStyle,
    Read,
    Relation,
    View,
    no_value,
    paths,
)
from notes_helper.core.graph_expr import (
    ANGLE,
    ARG,
    CONJ,
    DEGREE,
    HYPOT,
    NAMED,
    PAIR_FUNCTIONS,
    PLANE_FUNCTIONS,
    Bin,
    Call,
    Expr,
    ExprError,
    Neg,
    Num,
    Var,
    children,
    compiled,
    function,
    functions,
    names,
    rebuilt,
    spelt,
    to_text,
)
from notes_helper.core.graph_fit import ABOUT, MINUS, Piece, Pieces, short
from notes_helper.core.graph_region import linear
from notes_helper.core.graph_shapes import Arc, Circle, Ray, Shape, Straight, wrapped

MAX_ROOTS: Final = 30
TINY: Final = 1e-14  # of what it came from: what is left of a sum that is 0
SAME: Final = 1e-10
LABEL_LENGTH: Final = 16  # an expression longer than this is named by its value
ZERO: Final = Num(0)
AXES: Final = frozenset({"x", "y"})
POINT: Final = "z"
UNIT: Final = "i"

Z_IS_GIVEN: Final = "z has a value in another line. Call that number w to use z for {}"  # the locus
GIVE_Z: Final = "Give “z” a value first, or write a locus such as |z| = 2"
NO_ORDER: Final = "Complex numbers have no order. Use |z|, Re(z), Im(z) or arg(z)"
NO_LENGTH: Final = "No point is {} it: a modulus is never below 0"
NO_ANGLE: Final = "No point is {} it: an argument is above \u2212π and at most π"
NO_ANGLE_DEGREES: Final = "No point is {} it: an argument is above \u2212180° and at most 180°"
NONE_SHOWN: Final = "No point is on it in the part shown"
NOTHING: Final = "There is no z, x or y in this line, so there is nothing to draw"
NOT_REAL: Final = "Both sides have to be real numbers, such as |z|, Re(z), Im(z) or arg(z)"
WRITE_LOCUS: Final = "Write a locus such as |z| = 2, or roots such as z^3 = 8"
TOO_MANY: Final = f"Roots are drawn up to n = {MAX_ROOTS}"
ONLY_ROOTS: Final = "Only roots such as z^3 = 8 or (z - 1)^3 = 8 are drawn"
ARC_REGION: Final = "The argument of a quotient is drawn with = only"
NO_ARGUMENT: Final = "0 has no argument"


# The value of a number


def _tidy(value: complex, size: float) -> complex:
    """``value`` without a part that is only what rounding left, beside ``size``."""
    least = TINY * size
    return complex(
        *(0.0 if abs(part) <= least else part + 0.0 for part in (value.real, value.imag))
    )


def evaluate(tree: Expr, given: Mapping[str, complex]) -> complex:
    """The value of ``tree``, which has no x or y in it. NaN if it has none."""
    try:
        return _value(tree, given)
    except (ValueError, ZeroDivisionError, OverflowError):
        return complex(math.nan, math.nan)


_LETTERS: Final[Mapping[str, complex]] = {"pi": math.pi, "e": math.e, UNIT: 1j}


def _value(tree: Expr, given: Mapping[str, complex]) -> complex:
    match tree:
        case Num(value):
            return complex(value)
        case Var(name):
            if name in _LETTERS:
                return _LETTERS[name]
            if name not in given:
                raise ExprError(f"{name} has no value")
            return given[name]
        case Neg(arg):
            return _tidy(-_value(arg, given), 0)
        case Bin(op, left_tree, right_tree):
            left, right = _value(left_tree, given), _value(right_tree, given)
            match op:
                case "+":
                    return _tidy(left + right, max(abs(left), abs(right)))
                case "-":
                    return _tidy(left - right, max(abs(left), abs(right)))
                case "*":
                    return _tidy(left * right, abs(left) * abs(right))
                case "/":
                    return _tidy(left / right, abs(left) / abs(right))
                case _:
                    return _power(left, right, left_tree == Var("e"))
        case Call(name, args):
            return _called(name, [_value(arg, given) for arg in args])


def _power(base: complex, by: complex, natural: bool) -> complex:
    if natural:
        found = cmath.exp(by)
    elif by.imag == 0 and by.real.is_integer() and abs(by.real) <= 1e4:
        found = base ** int(by.real)
    elif base == 0:
        found = complex(0 if by.real > 0 else math.nan)
    elif base.imag == by.imag == 0 and base.real > 0:
        found = complex(base.real**by.real)
    else:
        found = cmath.exp(by * cmath.log(base))  # the principal one
    return _tidy(found, abs(found))


_OF_COMPLEX: Final = {
    "sin": cmath.sin,
    "cos": cmath.cos,
    "tan": cmath.tan,
    "sinh": cmath.sinh,
    "cosh": cmath.cosh,
    "tanh": cmath.tanh,
    "arcsin": cmath.asin,
    "arccos": cmath.acos,
    "arctan": cmath.atan,
    "exp": cmath.exp,
    "ln": cmath.log,
    "log": cmath.log10,
    "sqrt": cmath.sqrt,
}


def _called(name: str, args: Sequence[complex]) -> complex:
    own, in_degrees = spelt(name), len(name) > 1 and name.endswith(DEGREE)
    value = args[0]
    if name == "abs":
        return complex(abs(value))
    if own == ARG:
        found = argument(value)
        return complex(math.degrees(found) if in_degrees else found)
    if name == "Re":
        return complex(value.real)
    if name == "Im":
        return complex(value.imag)
    if name == CONJ:
        return _tidy(value.conjugate(), 0)
    if name == DEGREE:
        return value * math.pi / 180
    if any(arg.imag for arg in args) and own not in _OF_COMPLEX:
        raise ExprError(f"{own}(\u2026) needs a real number")
    if name in PAIR_FUNCTIONS:
        return complex(PAIR_FUNCTIONS[name](args[0].real, args[1].real))
    if name in NAMED:
        found = compiled(Call(name, tuple(Num(arg.real) for arg in args)))(0.0, 0.0)
        return complex(found)
    if not value.imag:
        try:
            real = function(name)(value.real)
        except (ValueError, ZeroDivisionError):
            real = math.nan
        if real == real:
            return _tidy(complex(real), 1.0 if own in ("sin", "cos") else 0)
    if own not in _OF_COMPLEX:
        return complex(math.nan, math.nan)
    turned = value * math.pi / 180 if in_degrees and own in ("sin", "cos", "tan") else value
    found_here = _OF_COMPLEX[own](turned)
    if in_degrees and own.startswith("arc"):
        found_here *= 180 / math.pi
    return _tidy(found_here, abs(found_here))


def argument(value: complex) -> float:
    """The principal argument in radians, above -pi and at most pi. NaN for 0."""
    return math.atan2(value.imag + 0.0, value.real) if value else math.nan


def _finite(value: complex) -> bool:
    return math.isfinite(value.real) and math.isfinite(value.imag)


# A line in z as one in x and y


@dataclass(frozen=True)
class _Pair:
    """Something that moves with z: its real and its imaginary part, in x and y."""

    re: Expr
    im: Expr = ZERO

    @property
    def plain(self) -> bool:
        return self.im == ZERO


def _add(left: Expr, right: Expr) -> Expr:
    match left, right:
        case Num(a), Num(b):
            return Num(a + b)
        case Num(0), _:
            return right
        case _, Num(0):
            return left
        case _, Neg(arg):
            return Bin("-", left, arg)
        case _, Num(b) if b < 0:
            return Bin("-", left, Num(-b))
    return Bin("+", left, right)


def _minus(tree: Expr) -> Expr:
    match tree:
        case Num(value):
            return Num(-value + 0.0)
        case Neg(arg):
            return arg
    return Neg(tree)


def _times(left: Expr, right: Expr) -> Expr:
    match left, right:
        case Num(a), Num(b):
            return Num(a * b)
        case (Num(0), _) | (_, Num(0)):
            return Num(0)
        case (Num(1), other) | (other, Num(1)):
            return other
        case (Num(-1), other) | (other, Num(-1)):
            return _minus(other)
    return Bin("*", left, right)


def _over(left: Expr, right: Expr) -> Expr:
    if right == Num(1) or left == Num(0):
        return left
    return Bin("/", left, right)


def _product(one: _Pair, two: _Pair) -> _Pair:
    re = _add(_times(one.re, two.re), _minus(_times(one.im, two.im)))
    return _Pair(re, _add(_times(one.re, two.im), _times(one.im, two.re)))


def _length(one: _Pair) -> Expr:
    return Call("abs", (one.re,)) if one.plain else Call(HYPOT, (one.re, one.im))


def _turn(one: _Pair) -> Expr:
    return Call(ANGLE, (one.im, one.re))


def _polar(length: Expr, turn: Expr) -> _Pair:
    return _Pair(_times(length, Call("cos", (turn,))), _times(length, Call("sin", (turn,))))


@dataclass(frozen=True)
class _Plane:
    """What every letter in a line stands for. z moves with the point unless it is given."""

    given: Mapping[str, complex]

    def moves(self, tree: Expr) -> bool:
        """Whether its value depends on the place in the plane."""
        used = names(tree)
        return bool(used & AXES) or (POINT in used and POINT not in self.given)

    def pair(self, tree: Expr) -> _Pair:
        """``tree`` in x and y."""
        if not self.moves(tree):
            value = evaluate(tree, self.given)
            if not _finite(value):
                raise ExprError(f"{to_text(tree)} has no value")
            return _Pair(Num(value.real), Num(value.imag))
        match tree:
            case Var(name):
                return _Pair(Var("x"), Var("y")) if name == POINT else _Pair(tree)
            case Neg(arg):
                one = self.pair(arg)
                return _Pair(_minus(one.re), _minus(one.im))
            case Bin("^", left, right):
                return self._power(left, right)
            case Bin(op, left, right):
                one, two = self.pair(left), self.pair(right)
                if op == "+":
                    return _Pair(_add(one.re, two.re), _add(one.im, two.im))
                if op == "-":
                    return _Pair(_add(one.re, _minus(two.re)), _add(one.im, _minus(two.im)))
                if op == "*":
                    return _product(one, two)
                if two.plain:
                    return _Pair(_over(one.re, two.re), _over(one.im, two.re))
                size = _add(Bin("^", two.re, Num(2)), Bin("^", two.im, Num(2)))
                whole = _product(one, _Pair(two.re, _minus(two.im)))
                return _Pair(_over(whole.re, size), _over(whole.im, size))
            case Call(name, args):
                return self._call(name, [self.pair(arg) for arg in args])
        raise ExprError(WRITE_LOCUS)

    def _power(self, left: Expr, right: Expr) -> _Pair:
        by = self.pair(right)
        if left == Var("e"):
            grown = Call("exp", (by.re,))
            return _Pair(grown) if by.plain else _polar(grown, by.im)
        base = self.pair(left)
        if base.plain and by.plain:
            return _Pair(Bin("^", base.re, by.re))
        if not isinstance(by.re, Num) or not by.plain:
            raise ExprError(f"{to_text(Bin('^', left, right))} is not drawn: its power moves")
        if by.re.value == 2:
            return _product(base, base)
        length = Bin("^", _length(base), by.re)
        return _polar(length, _times(by.re, _turn(base)))

    def _call(self, name: str, args: Sequence[_Pair]) -> _Pair:
        one = args[0]
        if name == "abs":
            return _Pair(_length(one))
        if spelt(name) == ARG:
            return _Pair(_turn(one) if name == ARG else _times(Num(180 / math.pi), _turn(one)))
        if name == "Re":
            return _Pair(one.re)
        if name == "Im":
            return _Pair(one.im)
        if name == CONJ:
            return _Pair(one.re, _minus(one.im))
        if all(arg.plain for arg in args):
            return _Pair(Call(name, tuple(arg.re for arg in args)))
        if name == "exp":
            return _polar(Call("exp", (one.re,)), one.im)
        if name == "sqrt":
            return _polar(Call("sqrt", (_length(one),)), _over(_turn(one), Num(2)))
        if name == "ln":
            return _Pair(Call("ln", (_length(one),)), _turn(one))
        raise ExprError(f"{spelt(name)}(\u2026) is drawn for real numbers only, such as |z|")

    def real(self, tree: Expr, problem: str) -> Expr:
        """``tree`` in x and y, if it is a real number everywhere."""
        pair = self.pair(tree)
        if pair.plain:
            return pair.re
        re, im = compiled(pair.re), compiled(pair.im)
        for x, y in ((0.731, 1.317), (-1.913, 0.457), (-0.839, -2.171), (3.307, -0.613)):
            size, off = abs(re(x, y)), abs(im(x, y))
            if off > SAME * max(size, 1.0):
                raise ExprError(problem)
        return pair.re  # z conj(z), whose imaginary part is always 0

    # The shape of a locus

    def relation(self, left: Expr, sign: str, right: Expr, *, cut: bool = False) -> Relation:
        """``left sign right`` in x and y, and the shape of its edge if it has one."""
        problem = NOT_REAL if sign == "=" else NO_ORDER
        pair = self.real(left, problem), self.real(right, problem)
        found = self._distances(left, sign, right) or self._angles(left, sign, right)
        plain = Relation(pair[0], sign, pair[1], cut=cut)
        if found is not None:
            pair = _sides(found.shape, *pair)
            return replace(found, left=pair[0], sign=sign, right=pair[1], cut=cut)
        line = linear(Bin("-", *pair), {})
        if line is not None and (line[0] or line[1]):
            return replace(plain, shape=Straight(*line))
        return plain

    def _distances(self, left: Expr, sign: str, right: Expr) -> Relation | None:
        """``|z - a| = r`` and ``|z - a| = k|z - b|``, also as a quotient."""
        one, two = self._modulus(left), self._modulus(right)
        if one is None or two is None or not (one[1] or two[1]):
            return None
        where = "on" if sign == "=" else "in"
        for (size, points), (other, others), less in ((one, two, "<"), (two, one, ">")):
            # A modulus on the one side, a number below 0 on the other.
            if points and not others and size > 0 and other < 0 and sign[0] in ("=", less):
                raise ExprError(NO_LENGTH.format(where))
            if points and not others and size > 0 and other == 0:
                if sign == less:
                    raise ExprError(NO_LENGTH.format(where))
                lone = len(points) == 1 and next(iter(points.values())) > 0
                if sign == "=" and lone:
                    centre = next(iter(points))
                    return self._as(Circle(centre, 0.0), (centre,))
        if one[0] <= 0 or two[0] <= 0:
            return None
        times = one[0] / two[0]
        powers = _joined(one[1], {p: -n for p, n in two[1].items()})
        if len(powers) == 1:
            ((centre, power),) = powers.items()
            return self._as(Circle(centre, times ** (-1 / power)), (centre,))
        if len(powers) != 2 or abs(sum(powers.values())) > SAME:
            return None
        (b, _), (a, power) = sorted(powers.items(), key=lambda one: one[1])
        k = times ** (1 / power)
        marks = (a, b)
        if abs(k - 1) <= SAME:
            away = 2 * (b - a)
            rest = (a.real**2 - b.real**2) + (a.imag**2 - b.imag**2)
            return self._as(Straight(away.real, away.imag, rest), marks)
        over = k * k - 1
        centre = (k * k * a - b) / over
        return self._as(Circle(_tidy(centre, abs(a) + abs(b)), k * abs(a - b) / abs(over)), marks)

    @staticmethod
    def _as(shape: Shape, marks: tuple[complex, ...] = ()) -> Relation:
        return Relation(Num(0), "=", Num(0), shape, marks=marks)

    def _modulus(self, tree: Expr) -> tuple[float, dict[complex, float]] | None:
        """``k |z - a|^n |z - b|^m`` as k and the powers of the points."""
        if not self.moves(tree):
            value = evaluate(tree, self.given)
            return (value.real, {}) if value.imag == 0 else None
        match tree:
            case Neg(arg):
                inside = self._modulus(arg)
                return None if inside is None else (-inside[0], inside[1])
            case Bin("*" | "/" as op, left, right):
                one, two = self._modulus(left), self._modulus(right)
                if one is None or two is None or (op == "/" and not two[0]):
                    return None
                way = 1 if op == "*" else -1
                size = one[0] * two[0] if op == "*" else one[0] / two[0]
                return size, _joined(one[1], {p: way * n for p, n in two[1].items()})
            case Bin("^", base, power) if not self.moves(power):
                inside, by = self._modulus(base), evaluate(power, self.given)
                if inside is None or not inside[0] > 0 or by.imag or not by.real:
                    return None
                return inside[0] ** by.real, {p: n * by.real for p, n in inside[1].items()}
            case Call("abs", (arg,)):
                return self._modulus_of(arg)
        return None

    def _modulus_of(self, tree: Expr) -> tuple[float, dict[complex, float]] | None:
        """The same for what is between the bars, itself a complex number."""
        if not self.moves(tree):
            value = evaluate(tree, self.given)
            return (abs(value), {}) if value else None
        match tree:
            case Neg(arg):
                return self._modulus_of(arg)
            case Call("abs" | "conj", (arg,)):
                return self._modulus_of(arg)
            case Bin("*" | "/" as op, left, right):
                one, two = self._modulus_of(left), self._modulus_of(right)
                if one is None or two is None:
                    return None
                way = 1 if op == "*" else -1
                powers = _joined(one[1], {p: way * n for p, n in two[1].items()})
                return one[0] * two[0] ** way, powers
        if isinstance(tree, Bin) and tree.op == "^" and not self.moves(tree.right):
            inside, by = self._modulus_of(tree.left), evaluate(tree.right, self.given)
            if inside is None or by.imag or not by.real:
                return None
            return inside[0] ** by.real, {p: n * by.real for p, n in inside[1].items()}
        whole = self._powers(tree)
        if whole is not None and max(whole, default=0) == 1:
            slope, start = whole[1], whole.get(0, 0j)
            return abs(slope), {_tidy(-start / slope, abs(start / slope)): 1.0}
        mirrored = self._mirrored(tree)
        return None if mirrored is None else (1.0, {mirrored: 1.0})

    def _mirrored(self, tree: Expr) -> complex | None:
        """``conj(z) - a`` is as long as ``z - conj(a)``: that place."""
        match tree:
            case Bin("+" | "-" as op, Call("conj", (Var("z"),)), right) if not self.moves(right):
                value = evaluate(right, self.given)
                return _tidy((value if op == "-" else -value).conjugate(), 0)
        return None

    def _angles(self, left: Expr, sign: str, right: Expr) -> Relation | None:
        """``arg(z - a) = t``, and ``arg((z - a)/(z - b)) = t``."""
        found = self._turns(Bin("-", left, right))
        if found is None or found[1] is None:
            return None
        times, of, rest, in_degrees = found
        assert of is not None
        angle = -rest / times * (math.pi / 180 if in_degrees else 1)
        if times < 0:
            sign = {"<": ">", ">": "<"}.get(sign[0], "=") + sign[1:]
        top, under = (of.left, of.right) if isinstance(of, Bin) and of.op == "/" else (of, Num(1))
        one, two = self._powers(top), self._powers(under)
        if one is None or two is None or max(*one, *two) != 1:
            return None
        moves = max(one) == 1 and max(two) == 1
        if moves and sign != "=":
            raise ExprError(ARC_REGION)
        if abs(abs(angle) - math.pi) < SAME:
            angle = math.copysign(math.pi, angle)
        where = "on" if sign == "=" else "in"
        none = {"=": angle <= -math.pi or angle > math.pi, "<": angle <= -math.pi}
        none[">"] = angle > math.pi or (angle == math.pi and sign == ">")
        if none[sign[0]]:
            raise ExprError((NO_ANGLE_DEGREES if in_degrees else NO_ANGLE).format(where))
        if (sign[0] == "<" and (angle > math.pi or (sign == "<=" and angle == math.pi))) or (
            sign[0] == ">" and angle <= -math.pi
        ):
            return None  # everywhere but at one point
        ahead = one[max(one)] / two[max(two)]
        if not ahead:
            return None
        turned = argument(ahead)
        if moves:
            a, b = -one.get(0, 0j) / one[1], -two.get(0, 0j) / two[1]
            if abs(a - b) <= SAME * max(abs(a), 1):
                return None
            a, b = _tidy(a, 1), _tidy(b, 1)
            return replace(self._as(Arc(a, b, wrapped(angle - turned))), open=(a, b))
        way, start = (1, one) if max(one) == 1 else (-1, two)
        place = _tidy(-start.get(0, 0j) / start[1], 1)
        direction, cut = wrapped(way * (angle - turned)), wrapped(way * (math.pi - turned))
        alone = sign == "=" or abs(angle) == math.pi
        ray = Ray(place, direction, None if alone else cut, sign[0] == ">")
        return replace(self._as(ray), open=(place,))

    def _turns(self, tree: Expr) -> tuple[float, Expr | None, float, bool] | None:
        """``k arg(w) + c`` as k, w and c, and whether it is in degrees."""
        if not self.moves(tree):
            value = evaluate(tree, self.given)
            return None if value.imag else (0.0, None, value.real, False)
        match tree:
            case Call(name, (arg,)) if spelt(name) == ARG:
                return 1.0, arg, 0.0, name != ARG
            case Neg(arg):
                inside = self._turns(arg)
                return None if inside is None else (-inside[0], inside[1], -inside[2], inside[3])
            case Bin("+" | "-" as op, left, right):
                one, two = self._turns(left), self._turns(right)
                if one is None or two is None or (one[1] is not None and two[1] is not None):
                    return None
                way = 1 if op == "+" else -1
                of = one[1] if one[1] is not None else two[1]
                return (
                    one[0] + way * two[0],
                    of,
                    one[2] + way * two[2],
                    one[3] or two[3],
                )
            case Bin("*" | "/" as op, left, right):
                one, two = self._turns(left), self._turns(right)
                if one is None or two is None:
                    return None
                if op == "*" and one[1] is None:
                    one, two = two, one
                if two[1] is not None or not two[2]:
                    return None
                by = two[2] if op == "*" else 1 / two[2]
                return one[0] * by, one[1], one[2] * by, one[3]
        return None

    # Roots

    def _powers(self, tree: Expr) -> dict[int, complex] | None:
        """``_polynomial`` where it is not for roots: too many powers are just none."""
        try:
            return self._polynomial(tree)
        except ExprError:
            return None

    def _polynomial(self, tree: Expr) -> dict[int, complex] | None:
        """``tree`` as powers of z and what each is multiplied by; None if it is no such."""
        if not self.moves(tree):
            value = evaluate(tree, self.given)
            return {0: value} if _finite(value) else None
        match tree:
            case Var(name):
                return {1: 1 + 0j} if name == POINT else None
            case Neg(arg):
                inside = self._polynomial(arg)
                return None if inside is None else {n: -c for n, c in inside.items()}
            case Bin("+" | "-" as op, left, right):
                one, two = self._polynomial(left), self._polynomial(right)
                if one is None or two is None:
                    return None
                way = 1 if op == "+" else -1
                powers = {*one, *two}
                return _trimmed(
                    {
                        n: _tidy(
                            one.get(n, 0j) + way * two.get(n, 0j),
                            max(abs(one.get(n, 0j)), abs(two.get(n, 0j))),
                        )
                        for n in powers
                    }
                )
            case Bin("*", left, right):
                one, two = self._polynomial(left), self._polynomial(right)
                return None if one is None or two is None else _multiplied(one, two)
            case Bin("/", left, right) if not self.moves(right):
                one, by = self._polynomial(left), evaluate(right, self.given)
                if one is None or not by or not _finite(by):
                    return None
                return {n: c / by for n, c in one.items()}
            case Bin("^", left, right) if not self.moves(right):
                one, by = self._polynomial(left), evaluate(right, self.given)
                if one is None or by.imag or not by.real.is_integer() or by.real < 1:
                    return None
                if max(one) * by.real > MAX_ROOTS:
                    raise ExprError(TOO_MANY)
                whole: dict[int, complex] = {0: 1 + 0j}
                for _ in range(int(by.real)):
                    whole = _multiplied(whole, one)
                return whole
        return None

    def roots(self, left: Expr, right: Expr) -> tuple[tuple[complex, ...], Circle] | None:
        """The solutions of ``k (z - a)^n = b`` and the circle they are on. None for what is
        not powers of z; an error for powers that are not of that form."""
        one, two = self._polynomial(left), self._polynomial(right)
        if one is None or two is None:
            return None
        whole = self._polynomial_of(one, two)
        n = max(whole, default=0)
        if n == 0:
            raise ExprError(NOTHING)
        lead = whole[n]
        centre = _tidy(-whole.get(n - 1, 0j) / lead / n, 1) if n > 1 else 0j
        power = {n: lead}
        if centre:
            power = {k: lead * math.comb(n, k) * (-centre) ** (n - k) for k in range(n + 1)}
        size = max(map(abs, {**power, **whole}.values()))
        if any(abs(power.get(k, 0j) - whole.get(k, 0j)) > 1e-9 * size for k in range(1, n + 1)):
            raise ExprError(ONLY_ROOTS)
        wanted = (power.get(0, 0j) if centre else 0j) - whole.get(0, 0j)
        wanted = _tidy(wanted / lead, size / abs(lead) if centre else 0)
        if not wanted:
            return (centre,), Circle(centre, 0.0)
        radius, turn = abs(wanted) ** (1 / n), argument(wanted)
        near = round(radius)
        if near and math.isclose(near**n, abs(wanted), rel_tol=1e-12):
            radius = float(near)
        found = []
        for k in range(n):
            away = cmath.rect(radius, wrapped((turn + 2 * math.pi * k) / n))
            found.append(_tidy(centre + _tidy(away, radius), abs(centre) + radius))
        return tuple(found), Circle(centre, radius)

    @staticmethod
    def _polynomial_of(one: dict[int, complex], two: dict[int, complex]) -> dict[int, complex]:
        pairs = {n: (one.get(n, 0j), two.get(n, 0j)) for n in {*one, *two}}
        return _trimmed({n: _tidy(a - b, max(abs(a), abs(b))) for n, (a, b) in pairs.items()})


def _sides(shape: Shape | None, left: Expr, right: Expr) -> tuple[Expr, Expr]:
    """What is on the two sides of a relation with a shape: for a straight edge something
    straight, so that it can be cut along exactly."""
    if not isinstance(shape, Straight):
        return left, right
    across, up = _times(Num(shape.a), Var("x")), _times(Num(shape.b), Var("y"))
    return _add(across, up), Num(-shape.c + 0.0)


def _joined(one: dict[complex, float], two: dict[complex, float]) -> dict[complex, float]:
    """The powers of two products as one: points that are the same but for rounding are one."""
    whole = dict(one)
    for point, power in two.items():
        near = next((p for p in whole if abs(p - point) <= SAME * max(abs(p), 1)), point)
        whole[near] = whole.get(near, 0.0) + power
    return {p: n for p, n in whole.items() if abs(n) > SAME}


def _trimmed(powers: dict[int, complex]) -> dict[int, complex]:
    """Without the powers that fell away, but never empty."""
    return {n: c for n, c in powers.items() if c} or {0: 0j}


def _multiplied(one: dict[int, complex], two: dict[int, complex]) -> dict[int, complex]:
    if max(one) + max(two) > MAX_ROOTS:
        raise ExprError(TOO_MANY)
    whole: dict[int, complex] = {}
    for n, a in one.items():
        for m, b in two.items():
            whole[n + m] = whole.get(n + m, 0j) + a * b
    return _trimmed(whole)


# Reading the lines together


def _involved(tree: Expr, complex_names: frozenset[str]) -> bool:
    """Whether ``tree`` needs the complex plane to be read at all."""
    return bool(names(tree) & complex_names) or any(
        spelt(name) in PLANE_FUNCTIONS for name in functions(tree)
    )


def _stays_real(tree: Expr, complex_names: frozenset[str]) -> bool:
    """Whether ``tree`` is a real number by the way it is written, as ``|w| + 1`` is."""
    if isinstance(tree, Call) and (tree.name in ("abs", "Re", "Im") or spelt(tree.name) == ARG):
        return True
    if isinstance(tree, Var):
        return tree.name not in complex_names
    return all(_stays_real(part, complex_names) for part in children(tree))


def _error(message: str) -> Read:
    return Read(LineKind.ERROR, error=message)


_GIVING: Final = (LineKind.SLIDER, LineKind.VALUE, LineKind.NUMBER)


def read_plane(reads: Sequence[Read]) -> GraphRead:
    """What the lines of a graph of the complex plane say, each read by itself before."""
    done = list(reads)
    given: dict[str, int] = {}
    valued = {read.name for read in reads if read.name and read.kind in _GIVING}
    sliders = {read.name for read in reads if read.kind is LineKind.SLIDER}
    for index, read in enumerate(reads):
        name, tree = read.name, read.tree
        if not name or tree is None or read.kind not in _GIVING:
            continue
        # r = |z|, where r is a slider: a locus with its sides the other way round.
        point = POINT in names(tree) and POINT not in valued and name != POINT
        if point and name in sliders and read.kind is not LineKind.SLIDER:
            sides = (Var(name), tree)
            done[index] = Read(LineKind.EQUATION, Bin("-", *sides), sides)
            continue
        if name in given:
            done[index] = _error(f"{name} already has a value in another line")
        else:
            given[name] = index
    numbers: dict[str, complex] = {}
    values: dict[str, float] = {}
    complex_names = frozenset({UNIT, POINT})
    waiting = dict(given)
    while waiting:
        ready = [n for n, i in waiting.items() if done[i].uses() - {UNIT} <= numbers.keys()]
        if not ready:
            break
        for name in ready:
            index = waiting.pop(name)
            read = done[index]
            value, problem = _number(read.tree, numbers)
            if value is None:
                done[index] = _error(problem or f"{name} has no value here")
                continue
            numbers[name] = value
            assert read.tree is not None
            real = value.imag == 0 and _stays_real(read.tree, complex_names)
            if name == POINT or not real:
                complex_names |= {name}
                done[index] = Read(LineKind.NUMBER, name=name, argand=Argand(read, value))
                continue
            values[name] = value.real
            if _involved(read.tree, complex_names):
                done[index] = Read(read.kind, Num(value.real), name=name, argand=Argand(read))
    plane = _Plane(numbers)
    for index, read in enumerate(done):
        if read.argand is not None or read.kind in (LineKind.ERROR, LineKind.EMPTY):
            continue
        free = {UNIT} if read.kind in (LineKind.NUMBER, LineKind.VALUE) else {UNIT, POINT}
        missing = sorted(read.uses() - numbers.keys() - free)
        if missing:
            name = missing[0]
            done[index] = (
                _error(GIVE_Z)
                if name == POINT and name not in given
                else no_value(read, name, given, waiting)
            )
        elif read.kind not in (LineKind.SLIDER, LineKind.VALUE):
            try:
                done[index] = _read(read, plane, complex_names, POINT in given)
            except ExprError as error:
                done[index] = _error(str(error))
    return GraphRead(tuple(done), values)


def _number(tree: Expr | None, given: Mapping[str, complex]) -> tuple[complex | None, str]:
    if tree is None:
        return None, ""
    try:
        value = evaluate(tree, given)
    except ExprError as error:
        return None, str(error)
    return (value, "") if _finite(value) else (None, "")


def _read(read: Read, plane: _Plane, complex_names: frozenset[str], z_given: bool) -> Read:
    """A line that is no slider or value, in x and y."""
    if read.kind is LineKind.NUMBER:
        value, problem = _number(read.tree, plane.given)
        if value is None:
            raise ExprError(problem or "This has no value")
        return Read(LineKind.NUMBER, argand=Argand(read, value))
    trees = (*read.trees(), *(read.sides or ()))
    own = (read.tree, *(read.sides or ()), *(read.region.parts if read.region else ()))
    if read.kind is LineKind.EQUATION or read.kind is LineKind.REGION:
        if z_given and any(POINT in names(tree) for tree in trees):
            bare = _Plane({n: v for n, v in plane.given.items() if n != POINT})
            roots = read.sides is not None and bare.roots(*read.sides) is not None
            raise ExprError(Z_IS_GIVEN.format("the roots" if roots else "the locus"))
        if not any(plane.moves(tree) for tree in own if tree is not None):
            raise ExprError(NOTHING)
    if not any(_involved(tree, complex_names) for tree in trees):
        return read
    if z_given and any(POINT in names(part) for one in read.limits for part in one.parts):
        raise ExprError(Z_IS_GIVEN.format("the locus"))
    limits = tuple(
        plane.relation(*pair, cut=True) for limit in read.limits for pair in limit.pairs()
    )
    kept = tuple(relation.limit() for relation in limits)
    match read.kind:
        case LineKind.EQUATION:
            assert read.sides is not None
            left, right = read.sides
            roots_found = plane.roots(left, right)
            if roots_found is not None:
                if kept:
                    raise ExprError("Roots cannot have curly brackets after them")
                places, circle = roots_found
                points: tuple[tuple[Expr, Expr], ...] = tuple(
                    (Num(p.real), Num(p.imag)) for p in places
                )
                argand = Argand(read, circle=circle)
                return Read(LineKind.ROOTS, points=points, argand=argand)
            one = plane.relation(left, "=", right)
            pair = (one.left, one.right)
            argand = Argand(read, relations=(one,))
            return Read(LineKind.EQUATION, Bin("-", *pair), pair, limits=kept, argand=argand)
        case LineKind.REGION:
            assert read.region is not None
            sides = tuple(plane.relation(*pair) for pair in read.region.pairs())
            return Read(LineKind.REGION, argand=Argand(read, relations=(*sides, *limits)))
        case LineKind.POINTS:
            problem = "A point needs real numbers, such as Re(w) and Im(w)"
            points = tuple((plane.real(x, problem), plane.real(y, problem)) for x, y in read.points)
            return Read(LineKind.POINTS, points=points, argand=Argand(read))
    assert read.tree is not None
    tree = plane.real(read.tree, "This has to be a real number, such as |z|, Re(z) or Im(z)")
    up = "y" if read.kind is LineKind.CURVE else "x"
    if up in names(tree):  # y = |z|, where z is x + yi
        turned = (Var(up), tree)
        return Read(LineKind.EQUATION, Bin("-", *turned), turned, limits=kept, argand=Argand(read))
    return replace(read, tree=tree, limits=kept, argand=Argand(read))


# In words


def number(value: complex, minus: str = MINUS) -> tuple[str, bool]:
    """``3 + 4i``, in as few digits as say it, and whether that is exact."""
    size = abs(value)
    (re, exact), (im, exact_too) = short(value.real, size), short(value.imag, size)
    text = re.replace("-", minus)
    if im != "0":
        bare = im.lstrip("-")
        letter = UNIT if bare == "1" else f"{bare}i"
        if re == "0":
            text = f"{minus if im[0] == '-' else ''}{letter}"
        else:
            text += f" {minus if im[0] == '-' else '+'} {letter}"
    return text, exact and exact_too


def result(read: Read) -> str:
    """``= 3 + i`` or ``≈ -1 + 1.732i``, for the row of a number that has to be worked out;
    "" for one that says it already."""
    argand = read.argand
    if argand is None or argand.value is None or argand.said.tree is None:
        return ""
    text, exact = number(argand.value)
    if _written(argand.said.tree):
        return ""
    return f"{'=' if exact else ABOUT} {text}"


def _written(tree: Expr) -> bool:
    """Whether ``tree`` is a number as it is always written: ``3 - 4i``."""

    def imaginary(part: Expr) -> bool:
        match part:
            case Neg(arg):
                return imaginary(arg)
            case Bin("*", Num(), Var("i")):
                return True
        return part == Var(UNIT)

    def real(part: Expr) -> bool:
        return isinstance(part.arg if isinstance(part, Neg) else part, Num)

    match tree:
        case Bin("+" | "-", left, right):
            return real(left) and imaginary(right)
    return real(tree) or imaginary(tree)


def angle(value: float, degrees: bool) -> tuple[str, bool]:
    """An argument (radians) in the graph's unit, and whether that is exact: ``135°``,
    ``3π/4`` or ``0.9273``."""
    from notes_helper.core.graph_angles import angle_label, as_pi  # which reads lines too

    if degrees:
        text, exact = short(math.degrees(value), 180.0)
        return f"{text.replace('-', MINUS)}{DEGREE}", exact
    if value and as_pi(value) is not None:
        return angle_label(value, degrees=False).replace("-", MINUS), True
    text, exact = short(value, math.pi)
    return text.replace("-", MINUS), exact


_TOKEN: Final = re.compile(
    r"conj\((\w)\)|\^(-?\w+)|([A-Za-z]{2,}|\d+(?:\.\d+)?)|(\w)(?:_(\w+))?|(.)"
)


def in_maths(tree: Expr) -> Pieces:
    """An expression as it is set beside its arrow: letters in italics, powers raised, and a
    bar over a conjugate."""

    def lines(part: Expr) -> Expr:
        if isinstance(part, Call) and part.name == "abs":
            return Var(f"|{to_text(part.args[0])}|")
        return part

    found: list[Piece] = []
    tree = rebuilt(tree, lines)
    for barred, power, upright, letter, below, other in _TOKEN.findall(to_text(tree)):
        if barred:
            found.append(Piece(f"{barred}\u0304", True))
        elif power:
            found.append(Piece(power.replace("-", MINUS), power.isalpha(), True))
        elif letter and letter.isalpha():
            found.append(Piece(letter, True))
            if below:
                found.append(Piece(below.translate(_BELOW) if below.isdigit() else f"_{below}"))
        else:
            found.append(Piece((upright or letter or other).replace("-", MINUS)))
    return tuple(found)


_BELOW: Final = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


# What is drawn


@dataclass(frozen=True)
class Arrow:
    """A number of line ``index``: an arrow from 0 to ``value``, with its ``name`` beside it.
    ``polar``: its modulus and its argument, if they are asked for; 0 has only the first."""

    index: int
    colour: str
    style: LineStyle
    value: complex
    name: Pieces
    polar: tuple[Pieces, ...] = ()

    def polar_row(self) -> Pieces:
        """``|z| = 5   arg z ≈ 0.9273``."""
        first, *more = self.polar
        return (*first, *(piece for one in more for piece in (Piece("   "), *one)))


@dataclass(frozen=True)
class Marks:
    """What is at the lines of line ``index``: ``dots`` at the places a locus is measured
    from, ``rings`` at ends that are not on it, and the ``circle`` roots are on."""

    index: int
    colour: str
    dots: tuple[complex, ...] = ()
    rings: tuple[complex, ...] = ()
    circle: Circle | None = None


def _name(read: Read, value: complex) -> Pieces:
    if read.name:
        return in_maths(Var(read.name))
    assert read.argand is not None and read.argand.said.tree is not None
    tree = read.argand.said.tree
    if len(to_text(tree)) <= LABEL_LENGTH:
        return in_maths(tree)
    text, exact = number(value)
    lead = "" if exact else f"{ABOUT} "
    return (Piece(lead + text.removesuffix(UNIT)), *((Piece(UNIT, True),) * text.endswith(UNIT)))


def polar(name: Pieces, value: complex, degrees: bool) -> tuple[Pieces, ...]:
    """``|z| = 5`` and ``arg z ≈ 0.9273``; for 0 only its modulus."""
    length, exact = short(abs(value), abs(value))
    modulus = (Piece("|"), *name, Piece(f"| {'=' if exact else ABOUT} {length}"))
    if not value:
        return (modulus,)
    text, exact = angle(argument(value), degrees)
    alone = len(name) == 1
    start = Piece("arg" + ("\u2009" if alone else "("))
    return modulus, (
        start,
        *name,
        Piece(f"{'' if alone else ')'} {'=' if exact else ABOUT} {text}"),
    )


def arrows(graph: Graph, read: GraphRead) -> tuple[Arrow, ...]:
    """The numbers to draw, in order."""
    found: list[Arrow] = []
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if line.hidden or said.argand is None or said.argand.value is None:
            continue
        value = said.argand.value
        name = _name(said, value)
        label = polar(name, value, graph.degrees) if line.polar else ()
        found.append(Arrow(index, line.colour, line.style, value, name, label))
    return tuple(found)


def marks(graph: Graph, read: GraphRead) -> tuple[Marks, ...]:
    """The dots, the rings and the circles of roots to draw, in order."""
    found: list[Marks] = []
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if line.hidden or said.argand is None:
            continue
        argand = said.argand
        here = tuple(p for one in argand.relations if not one.cut for p in one.open)
        rings = tuple(dict.fromkeys(here))
        dots: tuple[complex, ...] = ()
        if said.kind is LineKind.EQUATION:
            dots = tuple(p for one in argand.relations for p in one.marks)
        if dots or rings or argand.circle is not None:
            found.append(Marks(index, line.colour, dots, rings, argand.circle))
    return tuple(found)


def note(line: GraphLine, read: Read, view: View, width: float, height: float) -> str:
    """What there is to say under a line of the complex plane; "" for nothing."""
    argand = read.argand
    if argand is None or line.hidden:
        return ""
    if argand.value is not None:
        return "" if argand.value else NO_ARGUMENT
    if argand.circle is not None:
        return _roots_in_words(len(read.points), argand.circle)
    if read.kind is not LineKind.EQUATION or not argand.relations:
        return ""
    shape = argand.relations[0].shape
    if isinstance(shape, Circle) and not shape.radius:
        text, exact = number(shape.centre)
        return f"Only the point {'' if exact else ABOUT + ' '}{text} is on it"
    if shape is None and not paths(read, (), view, width, height):
        return NONE_SHOWN
    return ""


def in_words(line: GraphLine, read: Read, degrees: bool) -> str:
    """The line for a screen reader: ``z + w = 3 + i``, ``the locus |z - 2| = 3``."""
    text, argand = line.text.strip(), read.argand
    if argand is None:
        return text
    if read.kind is LineKind.ROOTS:
        return f"the roots of {text}"
    if argand.relations:
        return f"the locus {text}"
    if argand.value is not None:
        text += f" {_aloud(worked_out)}" if (worked_out := result(read)) else ""
        if line.polar:
            length, exact = short(abs(argand.value), abs(argand.value))
            text += f", modulus {'' if exact else 'about '}{length}"
            if argand.value:
                turn, exact = angle(argument(argand.value), degrees)
                text += f" and argument {'' if exact else 'about '}{_aloud(turn)}"
    return text


def _aloud(text: str) -> str:
    return text.replace(f"{ABOUT} ", "= about ").replace(MINUS, "-")


def _roots_in_words(count: int, circle: Circle) -> str:
    """``5 roots, each with modulus 2``."""
    length, exact = short(circle.radius, circle.radius)
    about = "" if exact else f"{ABOUT} "
    if not circle.radius:
        return f"One root: {number(circle.centre)[0]}"
    if circle.centre:
        where, exact = number(circle.centre)
        far = f"{about}{length} from {'' if exact else ABOUT + ' '}{where}"
        return f"1 root, {far}" if count == 1 else f"{count} roots, each {far}"
    each = "1 root," if count == 1 else f"{count} roots, each"
    return f"{each} with modulus {about}{length}"


__all__ = [
    "MAX_ROOTS",
    "POINT",
    "UNIT",
    "Arrow",
    "Marks",
    "argument",
    "arrows",
    "evaluate",
    "in_maths",
    "in_words",
    "marks",
    "note",
    "number",
    "read_plane",
    "result",
]
