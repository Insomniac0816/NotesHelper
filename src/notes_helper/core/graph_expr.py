"""Expressions of the graph sketcher (task 8.10): our own parser, never ``eval``. No Qt.

``parse("a sin(2x) + 1")`` gives a small tree (``Num``, ``Var``, ``Neg``, ``Bin``,
``Call``), or raises ``ExprError`` with a message a student can act on. ``compiled()``
turns a tree into a function of x and y built from closures, and ``to_text``, ``to_latex``
and ``to_pgf`` write it back as the student types it, as maths, and as pgfplots reads it.

What is understood:

- ``+ - * / ^``, brackets, ``|x|``, numbers, one-letter names (``a``, ``x_1``), ``pi``, ``e``
- multiplication left out: ``2x``, ``a sin(x)``, ``(x+1)(x-1)``, ``xy``
- functions, with or without brackets: ``sin x``, ``sin 2x``, ``sin^2 x``, ``log_2(x)``
- the normal curve: ``normal(m, s)``, with its mean and its standard deviation
- the distributions of ``graph_stats``: ``binomial(n, p)``, ``poisson(m)``, ``tdist(v)`` and
  ``chi2(v)``. Before a bracket only: ``poisson`` alone is still seven letters, and
  ``letters_apart`` makes them letters there too
- ``30°``: that angle, whatever the unit of the graph
- typed symbols such as ``×``, ``−``, ``²``, ``π``, ``√``, and the full-width brackets and
  signs a Chinese keyboard types

Angles are in radians. ``in_degrees`` gives the tree of a graph in degrees: the functions
``sin°`` and so on, which are written back as ``sin``.

With ``plane=True``, for a graph of the complex plane (task 10.9), ``arg``, ``Re``, ``Im`` and
``conj`` are functions too. ``i`` and ``z`` are letters here like any other:
``core.graph_complex`` gives them their meaning.

With ``pgf=True`` it reads pgfplots' own spelling: whole words as names, ``deg()`` and
``rad()``, and numbers such as ``1e-3``.
"""

# ruff: noqa: RUF001, RUF002

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from notes_helper.core import graph_stats

MAX_LENGTH: Final = 500  # characters in one line
MAX_DEPTH: Final = 60  # brackets inside brackets

NAN: Final = math.nan


class ExprError(ValueError):
    """The text is not an expression. The message says what to change, in plain words."""


# The tree


@dataclass(frozen=True, slots=True)
class Num:
    value: float


@dataclass(frozen=True, slots=True)
class Var:
    name: str


@dataclass(frozen=True, slots=True)
class Neg:
    arg: Expr


@dataclass(frozen=True, slots=True)
class Bin:
    op: str  # + - * / ^
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class Call:
    name: str
    args: tuple[Expr, ...]


type Expr = Num | Var | Neg | Bin | Call

CONSTANTS: Final[Mapping[str, float]] = {"pi": math.pi, "e": math.e}


# Functions


def _exp(value: float) -> float:
    try:
        return math.exp(value)
    except OverflowError:
        return math.inf


def _power(base: float, exponent: float) -> float:
    if base < 0 and not float(exponent).is_integer():
        # The real root of a negative number, such as (-8)^(1/3) = -2.
        near = Fraction(exponent).limit_denominator(99)
        if abs(float(near) - exponent) > 1e-12 or near.denominator % 2 == 0:
            return NAN
        size = _power(-base, exponent)
        return -size if near.numerator % 2 else size
    try:
        return float(base**exponent)
    except OverflowError:
        return -math.inf if base < 0 and exponent % 2 else math.inf


def _normal(x: float, mean: float, deviation: float) -> float:
    """The height of the normal curve; none for a standard deviation of 0 or less."""
    if not deviation > 0:
        return NAN
    away = (x - mean) / deviation
    return math.exp(-away * away / 2) / (deviation * _ROOT_TWO_PI)


def _sign(value: float) -> float:
    return float((value > 0) - (value < 0))


FUNCTIONS: Final[Mapping[str, Callable[[float], float]]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "sec": lambda v: 1 / math.cos(v),
    "csc": lambda v: 1 / math.sin(v),
    "cot": lambda v: 1 / math.tan(v),
    "arcsin": math.asin,
    "arccos": math.acos,
    "arctan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "sqrt": math.sqrt,
    "abs": abs,
    "ln": math.log,
    "log": math.log10,
    "exp": _exp,
    "floor": lambda v: float(math.floor(v)),
    "ceil": lambda v: float(math.ceil(v)),
    "round": lambda v: float(math.floor(v + 0.5)),
    "sign": _sign,
}
DEGREE: Final = "\u00b0"  # 30° is a function too: the angle in radians


# Exact where a student knows the value: the sine of 180 degrees is 0, not 1.2e-16.
_SINES: Final[Mapping[float, float]] = {
    0: 0.0,
    30: 0.5,
    90: 1.0,
    150: 0.5,
    180: 0.0,
    210: -0.5,
    270: -1.0,
    330: -0.5,
}


def _sin_degrees(value: float) -> float:
    turn = math.fmod(value, 360.0)
    turn = turn + 360.0 if turn < 0 else turn
    known = _SINES.get(turn)
    return math.sin(math.radians(turn)) if known is None else known


def _cos_degrees(value: float) -> float:
    return _sin_degrees(math.fmod(value, 360.0) + 90.0)


# What each function that takes or gives an angle is in a graph in degrees (task 10.8).
_IN_DEGREES: Final[Mapping[str, Callable[[float], float]]] = {
    "sin": _sin_degrees,
    "cos": _cos_degrees,
    "tan": lambda v: _sin_degrees(v) / _cos_degrees(v),  # none at 90: it divides by 0
    "sec": lambda v: 1 / _cos_degrees(v),
    "csc": lambda v: 1 / _sin_degrees(v),
    "cot": lambda v: _cos_degrees(v) / _sin_degrees(v),
    "arcsin": lambda v: math.degrees(math.asin(v)),
    "arccos": lambda v: math.degrees(math.acos(v)),
    "arctan": lambda v: math.degrees(math.atan(v)),
    DEGREE: float,
}
_DEGREE_FUNCTIONS: Final = {name + DEGREE: f for name, f in _IN_DEGREES.items()}
HYPOT: Final = "hypot"
ANGLE: Final = "angle"
PAIR_FUNCTIONS: Final[Mapping[str, Callable[[float, float], float]]] = {
    "min": min,
    "max": max,
    "logb": lambda base, v: math.log(v) / math.log(base),  # typed log_2(x)
    # Never typed: what |z| and arg(z) are in x and y. 0 has no argument.
    HYPOT: math.hypot,
    ANGLE: lambda y, x: math.atan2(y + 0.0, x) if x or y else NAN,
}
TRIG: Final = frozenset({"sin", "cos", "tan", "sec", "csc", "cot"})
INVERSE_TRIG: Final = {"arcsin": "sin", "arccos": "cos", "arctan": "tan"}
_INVERSE_OF: Final = {plain: inverse for inverse, plain in INVERSE_TRIG.items()}
_SPELLINGS: Final[Mapping[str, str]] = {
    "asin": "arcsin",
    "acos": "arccos",
    "atan": "arctan",
    "cosec": "csc",
    "sgn": "sign",
    "Arg": "arg",  # a word in the complex plane only
}
_TYPED_PAIRS: Final = ("min", "max")
# The normal curve (task 9.24), typed normal(m, s). Its first argument is always x, so it is a
# curve like any other: pgfplots has it written out, normal(x,m,s).
NORMAL: Final = "normal"
_ROOT_TWO_PI: Final = math.sqrt(2 * math.pi)
# The other distributions (task 10.4) have x as their first argument too.
NAMED: Final = (NORMAL, *graph_stats.DISTRIBUTIONS)
_DISTRIBUTION: Final = re.compile(rf"({'|'.join(graph_stats.DISTRIBUTIONS)})(?=\s*\()")
_EXAMPLES: Final = {
    graph_stats.BINOMIAL: "two values, such as binomial(10, 0.5)",
    graph_stats.POISSON: "one value, such as poisson(4)",
    graph_stats.T: "one value, such as tdist(5)",
    graph_stats.CHI2: "one value, such as chi2(4)",
}
_PGF_ONLY: Final = ("deg", "rad", "log10", "log2")
_WORDS: Final = tuple(
    sorted(
        {*FUNCTIONS, *_TYPED_PAIRS, NORMAL, *_SPELLINGS, *CONSTANTS} - {"Arg"},
        key=lambda word: (-len(word), word),
    )
)

ARG: Final = "arg"
CONJ: Final = "conj"
# The functions of the complex plane, in a graph that is one.
PLANE_FUNCTIONS: Final = (ARG, "Re", "Im", CONJ)
_PLANE_WORDS: Final = tuple(sorted((*_WORDS, *PLANE_FUNCTIONS, "Arg"), key=len, reverse=True))


# Reading

# What a keyboard, an input method or a copied formula may type for the plain character.
_TYPED: Final = str.maketrans(
    {
        "−": "-",
        "–": "-",
        "×": "*",
        "·": "*",
        "⋅": "*",
        "÷": "/",
        "（": "(",
        "）": ")",
        "【": "(",
        "】": ")",
        "［": "(",
        "］": ")",
        "｛": "{",
        "｝": "}",
        "，": ",",
        "、": ",",
        "。": ".",
        "．": ".",
        "＝": "=",
        "＋": "+",
        "－": "-",
        "＊": "*",
        "／": "/",
        "＾": "^",
        "…": "^",  # Shift+6 with a Chinese keyboard types two of these
        "＜": "<",
        "《": "<",
        "＞": ">",
        "》": ">",
        "｜": "|",
        "　": " ",
        "\u00a0": " ",
        "[": "(",
        "]": ")",
        "≤": "<=",
        "⩽": "<=",
        "≥": ">=",
        "⩾": ">=",
        "π": " pi ",
        "√": " sqrt ",
        "\u00ba": DEGREE,  # the sign for 1º in Spanish, on some keyboards
        "\u02da": DEGREE,
    }
)
_SUPERSCRIPTS: Final = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SUPERSCRIPT_RUN: Final = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+")


def normalise(text: str) -> str:
    """``text`` with typed symbols, full-width signs and superscripts as plain ones."""
    text = _SUPERSCRIPT_RUN.sub(lambda m: f"^({m[0].translate(_SUPERSCRIPTS)})", text)
    text = text.replace("……", "^").translate(_TYPED)
    # Full-width letters and digits, as an input method can type them.
    return "".join(chr(ord(c) - 0xFEE0) if "\uff10" <= c <= "\uff5a" else c for c in text)


def letters_apart(text: str) -> tuple[str, frozenset[str]]:
    """``text`` with the letters of each distribution's name apart, as they were read before
    there were any, and which letters those are: none if it names no distribution."""
    letters = frozenset(c for m in _DISTRIBUTION.finditer(text) for c in m[1] if c.isalpha())
    return _DISTRIBUTION.sub(lambda m: " ".join(m[1]), text), letters


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # "num", "name", "func", or the sign itself
    text: str
    spaced: bool = False  # a space stands before it


_NUMBER: Final = re.compile(r"\d+(?:\.\d*)?|\.\d+")
_PGF_NUMBER: Final = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_WORD: Final = re.compile(r"[A-Za-z]+")
_PGF_WORD: Final = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_SUBSCRIPT: Final = re.compile(r"_(?:\{([A-Za-z0-9]+)\}|([A-Za-z0-9]+))")
_GREEK: Final = "αβγδθλμφωρστ"
_SIGNS: Final = "+-*/^(),|"


def _split_word(word: str, words: tuple[str, ...]) -> list[str]:
    """A run of letters as names: ``xsin`` is x and sin, ``ab`` is a and b."""
    parts: list[str] = []
    at = 0
    while at < len(word):
        known = next((w for w in words if word.startswith(w, at)), None)
        # "e" alone is a letter like any other, and longer names win over it.
        part = known if known is not None else word[at]
        parts.append(part)
        at += len(part)
    return parts


def _tokens(text: str, pgf: bool, plane: bool = False) -> list[_Token]:
    known_words = _PLANE_WORDS if plane else _WORDS
    tokens: list[_Token] = []
    at, spaced = 0, False
    number, letters = (_PGF_NUMBER, _PGF_WORD) if pgf else (_NUMBER, _WORD)
    while at < len(text):
        char = text[at]
        if char.isspace():
            at, spaced = at + 1, True
            continue
        if match := number.match(text, at):
            if text[match.end() :].startswith("."):
                raise ExprError(f"{match[0]}. is not a number")
            tokens.append(_Token("num", match[0], spaced))
            at = match.end()
        elif match := letters.match(text, at):
            named = None if pgf else _DISTRIBUTION.search(text, at, len(text))
            end = match.end()
            if named is not None and named.start() < end:
                end = named.start()
                if end == at:
                    tokens.append(_Token("func", named[1], spaced))
                    at, spaced = named.end(), False
                    continue
            words = [text[at:end]] if pgf else _split_word(text[at:end], known_words)
            at = end
            for word in words:
                name = _SPELLINGS.get(word, word)
                known = name in FUNCTIONS or name in (*_TYPED_PAIRS, NORMAL)
                known = known or (pgf and name in _PGF_ONLY)
                known = known or (plane and name in PLANE_FUNCTIONS)
                tokens.append(_Token("func" if known else "name", name, spaced))
                spaced = False
            if sub := _SUBSCRIPT.match(text, at):
                last = tokens[-1]
                if last.kind == "name" and last.text not in CONSTANTS:
                    tokens[-1] = _Token("name", f"{last.text}_{sub[1] or sub[2]}", last.spaced)
                    at = sub.end()
                elif last.text == "log":
                    tokens[-1] = _Token("func", f"log_{sub[1] or sub[2]}", last.spaced)
                    at = sub.end()
        elif char in _GREEK:
            tokens.append(_Token("name", char, spaced))
            at += 1
        elif char in _SIGNS or (char == DEGREE and not pgf):
            if text.startswith("**", at):  # Python's power
                tokens.append(_Token("^", "^", spaced))
                at += 1
            else:
                tokens.append(_Token(char, char, spaced))
            at += 1
        elif char == "=":
            raise ExprError("Use only one = in a line")
        elif char in "<>":
            raise ExprError(f"“{char}” goes in curly brackets, such as {{0 < x < 3}}")
        elif char in "{}":
            raise ExprError("Curly brackets go at the end, such as {0 < x < 3}")
        else:
            raise ExprError(f"“{char}” cannot be used here")
        spaced = False
    return tokens


class _Parser:
    def __init__(self, tokens: list[_Token], pgf: bool = False) -> None:
        self.tokens = tokens
        self.pgf = pgf
        self.at = 0
        self.depth = 0
        self.bars = 0  # open |...|: the next | closes one

    def peek(self) -> _Token | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def kind(self) -> str:
        token = self.peek()
        return token.kind if token is not None else ""

    def take(self) -> _Token:
        token = self.tokens[self.at]
        self.at += 1
        return token

    def _before(self) -> str:
        return self.tokens[self.at - 1].text if self.at else ""

    # Grammar

    def whole(self) -> Expr:
        tree = self.sum()
        token = self.peek()
        if token is not None:
            if token.kind == ")":
                raise ExprError("There is a closing bracket too many")
            if token.kind == ",":
                raise ExprError("A comma is only for a point, such as (1, 2)")
            raise ExprError(f"“{token.text}” does not fit here")
        return tree

    def sum(self) -> Expr:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExprError("There are too many brackets inside each other")
        tree = self.product()
        while self.kind() in ("+", "-"):
            op = self.take().text
            tree = Bin(op, tree, self.product())
        self.depth -= 1
        return tree

    def product(self) -> Expr:
        negative = self._signs()
        tree = self.power()
        while True:
            if self.kind() in ("*", "/"):
                op = self.take().text
                tree = Bin(op, tree, self.signed())
            elif self._starts_factor():
                tree = Bin("*", tree, self.power())
            else:
                return Neg(tree) if negative else tree

    def _starts_factor(self) -> bool:
        kind = self.kind()
        return kind in ("num", "name", "func", "(") or (kind == "|" and not self.bars)

    def signed(self) -> Expr:
        negative = self._signs()
        tree = self.power()
        return Neg(tree) if negative else tree

    def _signs(self) -> bool:
        """Take the signs before a value: True if they make it negative."""
        signs = 0
        negative = False
        while self.kind() in ("+", "-"):
            signs += 1
            if signs > 2:
                raise ExprError(f"There is a {self._before()} too many")
            negative ^= self.take().text == "-"
        return negative

    def power(self) -> Expr:
        base = self.atom()
        while self.kind() == DEGREE:
            self.take()
            base = Call(DEGREE, (base,))
        if self.kind() == "^":
            self.take()
            return Bin("^", base, self._exponent())
        return base

    def _exponent(self) -> Expr:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExprError("There are too many powers on top of each other")
        tree = self.signed()  # right to left: 2^3^2 is 2^(3^2)
        self.depth -= 1
        return tree

    def atom(self) -> Expr:
        token = self.peek()
        if token is None:
            before = self._before()
            raise ExprError(
                f"Something is missing after {before}" if before else "There is nothing here yet"
            )
        if token.kind == "num":
            self.take()
            return Num(float(token.text))
        if token.kind == "name":
            self.take()
            return Var(token.text)
        if token.kind == "func":
            self.take()
            return self._function(token.text)
        if token.kind == "(":
            self.take()
            if self.kind() == ")":
                raise ExprError("There is nothing between the brackets")
            bars, self.bars = self.bars, 0
            tree = self.sum()
            self.bars = bars
            self._close(")")
            return tree
        if token.kind == "|":
            self.take()
            self.bars += 1
            tree = self.sum()
            self.bars -= 1
            self._close("|")
            return Call("abs", (tree,))
        before = self._before()
        if token.kind == ")" and not before:
            raise ExprError("There is a closing bracket too many")
        if before:
            raise ExprError(f"Something is missing between {before} and {token.text}")
        raise ExprError(f"Something is missing before {token.text}")

    def _close(self, sign: str) -> None:
        if self.kind() == sign:
            self.take()
            return
        if self.kind() == ",":
            raise ExprError("A comma is only for a point, such as (1, 2)")
        name = "a closing bracket" if sign == ")" else "a closing |"
        raise ExprError(f"Add {name} after {self._before()}")

    def _normal_curve(self) -> Expr:
        """``normal(m, s)``, or ``normal(x,m,s)`` in pgfplots."""
        args: list[Expr] = []
        if self.kind() == "(":
            bars, self.bars = self.bars, 0
            while not args or self.kind() == ",":
                self.take()
                args.append(self.sum())
            self.bars = bars
            self._close(")")
        if self.pgf:
            if len(args) != 3 or args[0] != Var("x"):
                raise ExprError(f"{NORMAL} needs x and two values, such as {NORMAL}(x,0,1)")
            return Call(NORMAL, tuple(args))
        if len(args) != 2:
            raise ExprError(f"{NORMAL} needs two values, such as {NORMAL}(0, 1)")
        return Call(NORMAL, (Var("x"), *args))

    def _distribution(self, name: str) -> Expr:
        """``binomial(n, p)`` and the like. Its values are numbers or sliders."""
        bars, self.bars = self.bars, 0
        args: list[Expr] = []
        while not args or self.kind() == ",":
            self.take()
            if not args and self.kind() == ")":
                break
            args.append(self.sum())
        self.bars = bars
        self._close(")")
        if len(args) != (2 if name == graph_stats.BINOMIAL else 1):
            raise ExprError(f"{name} needs {_EXAMPLES[name]}")
        if any(names(arg) & {"x", "y"} for arg in args):
            raise ExprError(f"{name} needs numbers or sliders in its brackets, not x or y")
        return Call(name, (Var("x"), *args))

    def _function(self, name: str) -> Expr:
        if name == NORMAL:
            return self._normal_curve()
        if name in graph_stats.DISTRIBUTIONS:
            return self._distribution(name)
        base: Expr | None = None
        if name.startswith("log_"):
            digits = name[4:]
            base = Num(float(digits)) if digits.isdigit() else Var(digits)
            if isinstance(base, Var) and len(digits) > 1 and digits not in CONSTANTS:
                raise ExprError(f"log_{digits} needs a number, such as log_2(x)")
            name = "log"
        exponent: Expr | None = None
        if self.kind() == "^":  # sin^2 x, sin^-1 x
            self.take()
            exponent = self._function_power()
        if self.kind() == "(":
            args = self._arguments(name)
        elif self._starts_factor():
            if name in PAIR_FUNCTIONS:
                raise ExprError(f"{name} needs two values, such as {name}(x, 1)")
            args = (self._bare_argument(),)
        else:
            raise ExprError(f"{name} needs something after it, such as {name}(x)")
        if exponent == Neg(Num(1)) and name in _INVERSE_OF:
            return Call(_INVERSE_OF[name], args)
        tree: Expr = Call("logb", (base, *args)) if base is not None else Call(name, args)
        return tree if exponent is None else Bin("^", tree, exponent)

    def _function_power(self) -> Expr:
        """The power between a function and its argument: a number, a name or brackets."""
        negative = self.kind() == "-"
        if negative:
            self.take()
        if self.kind() not in ("num", "name", "("):
            raise ExprError(f"Something is missing after {self._before()}")
        tree = self.atom()
        return Neg(tree) if negative else tree

    def _arguments(self, name: str) -> tuple[Expr, ...]:
        self.take()
        if self.kind() == ")":
            raise ExprError(f"{name} needs something in its brackets, such as {name}(x)")
        bars, self.bars = self.bars, 0
        args = [self.sum()]
        while name in PAIR_FUNCTIONS and self.kind() == ",":
            self.take()
            args.append(self.sum())
        self.bars = bars
        self._close(")")
        if name in PAIR_FUNCTIONS and len(args) != 2:
            raise ExprError(f"{name} needs two values, such as {name}(x, 1)")
        return tuple(args)

    def _bare_argument(self) -> Expr:
        """``sin 2x`` takes the 2x; the next function or bracket is a new factor."""
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExprError("There are too many functions inside each other")
        tree = self.power()
        while self.kind() in ("num", "name"):
            tree = Bin("*", tree, self.power())
        self.depth -= 1
        return tree


def parse(text: str, *, pgf: bool = False, plane: bool = False) -> Expr:
    """``text`` as a tree; ``plane``: of a graph of the complex plane. Raises ``ExprError``
    when it is not an expression."""
    if len(text) > MAX_LENGTH:
        raise ExprError(f"This line is too long (over {MAX_LENGTH} characters)")
    tokens = _tokens(normalise(text), pgf, plane)
    if not tokens:
        raise ExprError("There is nothing here yet")
    return _Parser(tokens, pgf).whole()


# Using a tree


def children(tree: Expr) -> tuple[Expr, ...]:
    match tree:
        case Neg(arg):
            return (arg,)
        case Bin(_, left, right):
            return (left, right)
        case Call(_, args):
            return args
        case _:
            return ()


def names(tree: Expr) -> frozenset[str]:
    """The names used in ``tree``, without ``pi`` and ``e``."""
    if isinstance(tree, Var):
        return frozenset() if tree.name in CONSTANTS else frozenset({tree.name})
    found: frozenset[str] = frozenset()
    for child in children(tree):
        found |= names(child)
    return found


def rebuilt(tree: Expr, change: Callable[[Expr], Expr]) -> Expr:
    """``tree`` with ``change`` done to every part of it, the innermost first."""
    match tree:
        case Neg(arg):
            tree = Neg(rebuilt(arg, change))
        case Bin(op, left, right):
            tree = Bin(op, rebuilt(left, change), rebuilt(right, change))
        case Call(name, args):
            tree = Call(name, tuple(rebuilt(a, change) for a in args))
        case _:
            pass
    return change(tree)


def normals(tree: Expr) -> tuple[tuple[Expr, Expr], ...]:
    """The mean and the standard deviation of every normal curve in ``tree``."""
    inside = tuple(pair for child in children(tree) for pair in normals(child))
    if isinstance(tree, Call) and tree.name == NORMAL:
        return ((tree.args[1], tree.args[2]), *inside)
    return inside


def distributions(tree: Expr) -> tuple[tuple[str, tuple[Expr, ...]], ...]:
    """Every distribution in ``tree`` but the normal curve, with its values."""
    inside = tuple(one for child in children(tree) for one in distributions(child))
    if isinstance(tree, Call) and tree.name in graph_stats.DISTRIBUTIONS:
        return ((tree.name, tree.args[1:]), *inside)
    return inside


def in_degrees(tree: Expr) -> Expr:
    """``tree`` in a graph whose angles are in degrees."""

    def change(part: Expr) -> Expr:
        if isinstance(part, Call) and (part.name in _IN_DEGREES or part.name == ARG):
            return Call(part.name + DEGREE, part.args)
        return part

    return rebuilt(tree, change)


def spelt(name: str) -> str:
    """A function's name as typed, whatever unit its angles are in."""
    return name[:-1] if len(name) > 1 and name.endswith(DEGREE) else name


def functions(tree: Expr) -> frozenset[str]:
    """The functions used in ``tree``, as typed."""
    own = frozenset({spelt(tree.name)}) if isinstance(tree, Call) else frozenset()
    return own.union(*map(functions, children(tree)))


type Function = Callable[[float, float], float]


def _closure(tree: Expr, values: Mapping[str, float]) -> Function:
    if not names(tree) & {"x", "y"} - values.keys() and not isinstance(tree, Num | Var):
        # No x or y inside: work it out once.
        fixed = _safe(_build(tree, values))(0.0, 0.0)
        return lambda _x, _y: fixed
    return _build(tree, values)


def _build(tree: Expr, values: Mapping[str, float]) -> Function:
    match tree:
        case Num(value):
            return lambda _x, _y: value
        case Var(name):
            if name in values:
                value = values[name]
            elif name in CONSTANTS:
                value = CONSTANTS[name]
            elif name == "x":
                return lambda x, _y: x
            elif name == "y":
                return lambda _x, y: y
            else:
                raise ExprError(f"{name} has no value")
            return lambda _x, _y: value
        case Neg(arg):
            inner = _closure(arg, values)
            return lambda x, y: -inner(x, y)
        case Bin(op, left_tree, right_tree):
            left, right = _closure(left_tree, values), _closure(right_tree, values)
            match op:
                case "+":
                    return lambda x, y: left(x, y) + right(x, y)
                case "-":
                    return lambda x, y: left(x, y) - right(x, y)
                case "*":
                    return lambda x, y: left(x, y) * right(x, y)
                case "/":
                    return lambda x, y: left(x, y) / right(x, y)
                case _:
                    return lambda x, y: _power(left(x, y), right(x, y))
        case Call(name, args):
            if name in PAIR_FUNCTIONS:
                pair = PAIR_FUNCTIONS[name]
                first, second = (_closure(a, values) for a in args)
                return lambda x, y: pair(first(x, y), second(x, y))
            if name == NORMAL:
                at, mean, deviation = (_closure(a, values) for a in args)
                return lambda x, y: _normal(at(x, y), mean(x, y), deviation(x, y))
            if name in graph_stats.DISTRIBUTIONS:
                height = graph_stats.height(name, [constant(a, values) for a in args[1:]])
                place = _closure(args[0], values)
                return lambda x, y: height(place(x, y))
            single = function(name)
            argument = _closure(args[0], values)
            return lambda x, y: single(argument(x, y))


def function(name: str) -> Callable[[float], float]:
    """What a function of one number does, by its name in a tree."""
    if name == DEGREE:
        return math.radians
    return _DEGREE_FUNCTIONS[name] if name in _DEGREE_FUNCTIONS else FUNCTIONS[name]


def _safe(function: Function) -> Function:
    def value(x: float, y: float) -> float:
        try:
            return function(x, y)
        except (ValueError, ZeroDivisionError, OverflowError):
            return NAN

    return value


def compiled(tree: Expr, values: Mapping[str, float] | None = None) -> Function:
    """``tree`` as a function of x and y, with the sliders' ``values`` filled in. Where it
    has no value (the square root of -1, 1/0) the function gives NaN; it never raises.
    Raises ``ExprError`` here for a name with no value."""
    return _safe(_closure(tree, values or {}))


def constant(tree: Expr, values: Mapping[str, float] | None = None) -> float:
    """The value of ``tree``. NaN if it has none, as when it depends on x or y."""
    if isinstance(tree, Num):
        return tree.value
    if names(tree) & {"x", "y"}:
        return math.nan
    return compiled(tree, values)(0.0, 0.0)


# Writing


def number_text(value: float) -> str:
    """``value`` as short as it reads back the same to 10 digits, never as ``1e-05``."""
    if not math.isfinite(value):
        return "0"
    if value == 0:
        return "0"
    digits = max(0, 10 - 1 - math.floor(math.log10(abs(value))))
    text = f"{value:.{min(digits, 20)}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


_LEVEL: Final = {"+": 1, "-": 1, "*": 2, "/": 2, "^": 4}
_ATOM: Final = 5


def _level(tree: Expr) -> int:
    match tree:
        case Bin(op, _, _):
            return _LEVEL[op]
        case Neg(_):
            return 1
        case Num(value) if value < 0:
            return 1
        case _:
            return _ATOM


def to_text(tree: Expr) -> str:
    """``tree`` as the student types it: ``a sin(2x) + 1``."""

    def wrapped(part: Expr, least: int) -> str:
        text = to_text(part)
        return text if _level(part) >= least else f"({text})"

    match tree:
        case Num(value):
            return number_text(value)
        case Var(name):
            return name
        case Neg(arg):
            return f"-{wrapped(arg, 2)}"
        case Bin("^", left, right):
            if isinstance(left, Call) and spelt(left.name) in TRIG and isinstance(right, Num):
                return f"{spelt(left.name)}^{wrapped(right, _ATOM)}({to_text(left.args[0])})"
            return f"{wrapped(left, _ATOM)}^{wrapped(right, _ATOM)}"
        case Bin("*", left, right):
            return _product_text(wrapped(left, 2), wrapped(right, 3), left)
        case Bin("/", left, right):
            return f"{wrapped(left, 2)}/{wrapped(right, 3)}"
        case Bin(op, left, right):
            return f"{wrapped(left, 1)} {op} {wrapped(right, 2)}"
        case Call("logb", (base, arg)):
            return f"log_{to_text(base)}({to_text(arg)})"
        case Call(name, args) if name in NAMED:
            return f"{name}({', '.join(to_text(a) for a in args[1:])})"
        case Call(name, (arg,)) if spelt(name) == DEGREE:
            return f"{wrapped(arg, _ATOM)}{DEGREE}"
        case Call(name, args):
            return f"{spelt(name)}({', '.join(to_text(a) for a in args)})"


def _product_text(left: str, right: str, left_tree: Expr) -> str:
    if right[0].isdigit() or right[0] == ".":
        return f"{left}*{right}"
    if isinstance(left_tree, Num) or left[-1] == ")" or (right[0] == "(" and left[-1] != "("):
        return f"{left}{right}"
    return f"{left} {right}"


_LATEX_NAMES: Final = {
    "pi": r"\pi",
    "α": r"\alpha",
    "β": r"\beta",
    "γ": r"\gamma",
    "δ": r"\delta",
    "θ": r"\theta",
    "λ": r"\lambda",
    "μ": r"\mu",
    "φ": r"\varphi",
    "ω": r"\omega",
    "ρ": r"\rho",
    "σ": r"\sigma",
    "τ": r"\tau",
}
_LATEX_FUNCTIONS: Final = (*TRIG, *INVERSE_TRIG, "sinh", "cosh", "tanh", "ln", "log", "exp")


def name_latex(name: str) -> str:
    letter, _, below = name.partition("_")
    text = _LATEX_NAMES.get(letter, letter)
    return f"{text}_{{{below}}}" if below else text


def _function_latex(name: str) -> str:
    if name in (*_LATEX_FUNCTIONS, *_TYPED_PAIRS, ARG):
        return rf"\{name}"
    # With a digit in it, as chi2 has, an operator's name is set as letters, in italics.
    return rf"\operatorname{{{name}}}" if name.isalpha() else rf"\mathrm{{{name}}}"


def to_latex(tree: Expr) -> str:
    """``tree`` as LaTeX maths, to typeset a line of the list."""

    def wrapped(part: Expr, least: int) -> str:
        text = to_latex(part)
        # A fraction holds itself together, as brackets would.
        level = _ATOM - 1 if isinstance(part, Bin) and part.op == "/" else _level(part)
        return text if level >= least else rf"\left({text}\right)"

    match tree:
        case Num(value):
            return number_text(value)
        case Var(name):
            return name_latex(name)
        case Neg(arg):
            return f"-{wrapped(arg, 2)}"
        case Bin("^", left, right):
            if isinstance(left, Call) and spelt(left.name) in TRIG:
                power, angle = to_latex(right), to_latex(left.args[0])
                return rf"{_function_latex(spelt(left.name))}^{{{power}}}\left({angle}\right)"
            return f"{{{wrapped(left, _ATOM)}}}^{{{to_latex(right)}}}"
        case Bin("*", left, right):
            second = wrapped(right, 3)
            joint = r" \cdot " if _starts_with_digit(right) else r"\,"
            named = isinstance(right, Call) and right.name in NAMED  # 40 normal, not 40normal
            if isinstance(left, Num) and joint == r"\," and not named:
                joint = " "
            return f"{wrapped(left, 2)}{joint}{second}"
        case Bin("/", left, right):
            return rf"\frac{{{to_latex(left)}}}{{{to_latex(right)}}}"
        case Bin(op, left, right):
            return f"{wrapped(left, 1)} {op} {wrapped(right, 2)}"
        case Call("sqrt", (arg,)):
            return rf"\sqrt{{{to_latex(arg)}}}"
        case Call("abs", (arg,)):
            return rf"\left|{to_latex(arg)}\right|"
        case Call(name, (Var() as arg,)) if name == CONJ:
            return rf"\bar{{{to_latex(arg)}}}"
        case Call("logb", (base, arg)):
            return rf"\log_{{{to_latex(base)}}}\left({to_latex(arg)}\right)"
        case Call(name, args) if name in NAMED:
            inside = ", ".join(to_latex(a) for a in args[1:])
            return rf"{_function_latex(name)}\left({inside}\right)"
        case Call(name, (arg,)) if spelt(name) == DEGREE:
            return rf"{{{wrapped(arg, _ATOM)}}}^{{\circ}}"
        case Call(name, args):
            inside = ", ".join(to_latex(a) for a in args)
            return rf"{_function_latex(spelt(name))}\left({inside}\right)"


def _starts_with_digit(tree: Expr) -> bool:
    match tree:
        case Num(_):
            return True
        case Bin("/", _, _):
            return True  # 2 · ½, not 2½
        case Bin(_, left, _):
            return _starts_with_digit(left)
        case Call(name, (arg,)) if spelt(name) == DEGREE:
            return _starts_with_digit(arg)
        case _:
            return False


_PGF_NAMES: Final = {"arcsin": "asin", "arccos": "acos", "arctan": "atan", "csc": "cosec"}


def pgf_name(name: str) -> str:
    """A slider's name in pgfplots, which has no subscripts: ``a_1`` is ``a1``."""
    return name.replace("_", "")


def pgf_function(name: str) -> str:
    """A function's name in pgfplots."""
    return _PGF_NAMES.get(name, name)


def _logs_apart(tree: Expr) -> Expr:
    """``log_2(x)`` as ln(x) / ln(2): pgfplots has no logarithm with a base."""
    if isinstance(tree, Call) and tree.name == "logb":
        base, arg = tree.args
        return Bin("/", Call("ln", (arg,)), Call("ln", (base,)))
    return tree


def to_pgf(tree: Expr) -> str:
    """``tree`` as pgfplots reads it, angles in its own unit: ``a*sin(2*x) + 1``."""
    return _pgf(rebuilt(tree, _logs_apart))


def _pgf(tree: Expr) -> str:
    def wrapped(part: Expr, least: int) -> str:
        text = _pgf(part)
        return text if _level(part) >= least else f"({text})"

    match tree:
        case Num(value):
            return number_text(value)
        case Var(name):
            return pgf_name(name)
        case Neg(arg):
            return f"-{wrapped(arg, _ATOM)}"  # -(x^2): never read as (-x)^2
        case Bin("^", left, right):
            return f"{wrapped(left, _ATOM)}^{wrapped(right, _ATOM)}"
        case Bin("*" | "/" as op, left, right):
            return f"{wrapped(left, 2)}{op}{wrapped(right, 3)}"
        case Bin(op, left, right):
            return f"{wrapped(left, 1)} {op} {wrapped(right, 2)}"
        case Call("log", (arg,)):
            return f"log10({_pgf(arg)})"
        case Call(name, (arg,)) if name == DEGREE:
            return f"rad({_pgf(arg)})"
        case Call(name, (arg,)) if spelt(name) == DEGREE:
            return wrapped(arg, _ATOM)  # in degrees already
        case Call(name, args):
            name = spelt(name)
            return f"{pgf_function(name)}({','.join(_pgf(a) for a in args)})"
