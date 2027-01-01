r"""A geometry diagram as TikZ code, and back (task 9.25). No Qt, and no TeX: we read it
ourselves.

``to_tikz`` writes a diagram so that it also compiles in a real LaTeX document; the comment on
top names what that needs. ``from_tikz`` reads the same small part of TikZ:

- ``\coordinate (A) at (0,3);`` and ``\node[above] at (A) {words};``
- ``\draw``, ``\fill``, ``\filldraw`` and ``\path`` with ``--``, ``cycle``, ``circle``, ``arc``,
  ``rectangle`` (which becomes a polygon), and ``node`` on a point or in the middle of a side
- places as ``(A)``, ``(1,2)``, ``(30:2)`` (an angle and a distance), and ``++`` before the last two
- ``\pic[draw, "$\theta$"] {angle=A--C--B};`` and ``{right angle=C--B--A}``
- the note colours, ``dashed``, ``dotted``, ``->``, ``<-``, ``<->`` and a see-through ``fill``

A filled circle measured in points (``circle[radius=2pt]``) is the dot of a point. A second and
third arc on the same angle are ``\pic``s of their own. Marks are nodes along the side:
``node[sloped] {$|$}``, ``{$||$}``, ``{$|||$}``, ``{$>$}`` and ``{$\gg$}``.

A point that is made from others (``core.geometry_rules``) is a place that LaTeX works out too:
``($(A)!0.5!(B)$)``, ``($(A)!(P)!(B)$)`` and the others of ``_calc``, or ``(intersection of A--B
and C--D)``. What LaTeX has no short way to say is a plain place with a comment, which is read
back: ``% bisects A--B--C`` and ``% tangent from P to the circle at O, left``. So is ``% measured``
after a label that is a length or an angle, and ``% hidden:`` before a line that is not drawn now,
as a point in it has no place.

Anything else is not dropped silently: a ``Problem`` names the line and what is wrong. What only
changes how LaTeX draws it (``thick``, ``scale``) is read past, and said in ``Code.remarks``.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from typing import Final

from notes_helper.core import geometry as geo
from notes_helper.core import geometry_rules as rules
from notes_helper.core.geometry import (
    DIRECTIONS,
    Angle,
    Arc,
    Arrow,
    Circle,
    Diagram,
    Edge,
    Fill,
    Line,
    Mark,
    Place,
    Point,
    Polygon,
    Shape,
    Side8,
    Sign,
)
from notes_helper.core.geometry_rules import Made, Rule
from notes_helper.core.graph import LineStyle
from notes_helper.core.graph_tikz import Problem
from notes_helper.core.symbols import BY_CHAR, BY_LATEX

MAX_LENGTH: Final = 20_000
OPACITY: Final = 0.2

# White is the note's own ink: black on paper.
_TO_TEX: Final = {c: "black" if c == "white" else c for c in geo.COLOURS}
_FROM_TEX: Final = {tex: colour for colour, tex in _TO_TEX.items()} | {"white": "white"}
_MIXED: Final = re.compile(r"^([a-z]+)!\S+$")  # green!60!black
_OTHER_COLOURS: Final = frozenset(
    {
        "cyan",
        "magenta",
        "gray",
        "grey",
        "darkgray",
        "lightgray",
        "brown",
        "lime",
        "olive",
        "orange",
        "pink",
        "purple",
        "teal",
        "violet",
    }
)
_USE_COLOURS: Final = "Use blue, green, yellow, red or black"
_WORDS: Final = {s.value: s for s in Side8 if s not in (Side8.AUTO, Side8.CENTRE)}
_ARROWS: Final = {
    "->": Arrow.END,
    "<-": Arrow.START,
    "<->": Arrow.BOTH,
    "-": Arrow.NONE,
    "-latex": Arrow.END,
    "latex-": Arrow.START,
    "latex-latex": Arrow.BOTH,
    "-stealth": Arrow.END,
    "stealth-": Arrow.START,
    "stealth-stealth": Arrow.BOTH,
}
_ARROW_TEX: Final = {Arrow.END: "->", Arrow.START: "<-", Arrow.BOTH: "<->"}
_MARK_TEX: Final = {
    Mark.ONE: "$|$",
    Mark.TWO: "$||$",
    Mark.THREE: "$|||$",
    Mark.PARALLEL: "$>$",
    Mark.PARALLEL_TWO: r"$\gg$",
}
_TURNED: Final = {"$>$": "$<$", r"$\gg$": r"$\ll$"}  # on a side that goes straight down
_MARKS: Final = {
    "|": Mark.ONE,
    "||": Mark.TWO,
    "|||": Mark.THREE,
    ">": Mark.PARALLEL,
    "<": Mark.PARALLEL,
    ">>": Mark.PARALLEL_TWO,
    "<<": Mark.PARALLEL_TWO,
    r"\gg": Mark.PARALLEL_TWO,
    r"\ll": Mark.PARALLEL_TWO,
}
# These only change how LaTeX draws it.
_LATEX_ONLY: Final = re.compile(
    r"(ultra |very )?(thin|thick)|semithick|line width|line cap|line join|rounded corners|scale"
    r"|xscale|yscale|x|y|>|baseline|font|inner sep|outer sep|every node/\.style|transform shape"
    r"|\\(tiny|scriptsize|footnotesize|small|normalsize|large)"
)
_KNOWN_NUMBERS: Final = ("fill opacity", "text opacity", "angle radius", "angle eccentricity")

_NUMBER: Final = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_COMMAND: Final = re.compile(r"\\([A-Za-z]+)\*?")
_NAME: Final = re.compile(r"[^(),:;.{}$\\%\[\]\s]+")
_LENGTH: Final = re.compile(rf"({_NUMBER})\s*(cm|mm|pt)?")
_ANGLE_PIC: Final = re.compile(r"(right\s+)?angle\s*=\s*(.+?)\s*--\s*(.+?)\s*--\s*(.+)")
_DOT_SIZE: Final = "2pt"
_ARC_SIZES: Final = ("6mm", "7mm", "8mm")
_SPECIAL: Final = re.compile(r"[%#&_{}]")
_NOT_READ: Final = {
    "tikzset": r"is not supported: \tikzset. Write the options at each \draw",
    "foreach": r"is not supported: \foreach. Write each of them out",
    "clip": r"is not supported: \clip",
    "shade": r"is not supported: \shade. Use \fill",
    "def": r"is not supported: \def. Write the numbers themselves",
    "pgfmathsetmacro": r"is not supported: \pgfmathsetmacro. Write the numbers themselves",
}

_HIDDEN: Final = "% hidden: "
_MEASURED: Final = " % measured"
_HALF: Final = r"0?\.5"
_AT: Final = r"\(([^()]+)\)"  # a name, with the spaces taken out
_CALC: Final = (  # with calc, and what each is
    (re.compile(rf"{_AT}!{_HALF}!{_AT}"), Made.MIDPOINT),
    (re.compile(rf"{_AT}!{_AT}!{_AT}"), Made.FOOT),
    (re.compile(rf"{_AT}!{_HALF}!{_AT}!0?\.8!(-?)90:{_AT}"), Made.BISECTOR),
    (re.compile(rf"{_AT}([+-]){_HALF}\*{_AT}([+-]){_HALF}\*{_AT}"), Made.PARALLEL),
)
_CROSSING: Final = re.compile(r"intersection of (\S+?) ?-- ?(\S+) and (\S+?) ?-- ?(\S+)")
_BISECTS: Final = re.compile(r"bisects (\S+?)--(\S+?)--(\S+)")
_TOUCHES: Final = re.compile(
    rf"tangent from (\S+) to the circle at (\S+?)(?: of radius ({_NUMBER}))?, (left|right)"
)
_WAS: Final = re.compile(rf"was \(({_NUMBER}),({_NUMBER})\)")
_MEASURE: Final = re.compile(r"[\d.]+\u00b0?")


@dataclass(frozen=True)
class Code:
    """What the code says: the diagram as far as it could be read, what is wrong, and what of
    it only LaTeX uses (``remarks``: ``thick``)."""

    diagram: Diagram
    problems: tuple[Problem, ...] = ()
    remarks: tuple[str, ...] = ()


# Writing


def to_tikz(diagram: Diagram) -> str:
    """``diagram`` as TikZ code."""
    needs, libraries = [r"% needs \usepackage{tikz}"], list[str]()
    if any(isinstance(s, Angle) for s in diagram.shapes):
        libraries += ["angles", "quotes"]
    points = [_coordinate_code(diagram, p) for p in diagram.points]
    if any("$" in line and not line.startswith(_HIDDEN) for line in points):
        libraries.append("calc")
    if libraries:
        needs.append(rf"% needs \usetikzlibrary{{{', '.join(sorted(libraries))}}}")
    lines = [*needs, r"\begin{tikzpicture}", *points]
    places, seen = diagram.places(), {index for index, _ in diagram.seen()}
    for index, shape in enumerate(diagram.shapes):
        code = "\n".join(_shape_code(shape, places)).split("\n")
        lines += code if index in seen else [_HIDDEN + line for line in code]
    sides = geo.auto_sides(diagram)
    for point in diagram.points:
        side = sides[point.name] if point.side is Side8.AUTO else point.side
        code = _point_code(point, side)
        lines += [_HIDDEN + line for line in code] if point.lost else code
    return "\n".join([*lines, r"\end{tikzpicture}"])


def _coordinate_code(diagram: Diagram, point: Point) -> str:
    said = _rule_code(diagram, point.made) if point.made is not None else ("", "")
    line = rf"\coordinate ({point.name}) at {said[0] or _place(point.at)};"
    line += f" % {said[1]}" if said[1] else ""
    if not point.lost:
        return line
    return f"{_HIDDEN}{line}" + (
        f" % was {_place(point.at)}" if said[0] or "bisects" in said[1] else ""
    )


def _rule_code(diagram: Diagram, rule: Rule) -> tuple[str, str]:
    """The place of a made point as LaTeX works it out, or "" and a comment that says it."""
    of = rule.of
    turn = "" if rule.end == 1 else "-"
    there, back = ("+", "-") if rule.end == 1 else ("-", "+")
    match rule.kind:
        case Made.MIDPOINT:
            return f"($({of[0]})!0.5!({of[1]})$)", ""
        case Made.FOOT:
            return f"($({of[1]})!({of[0]})!({of[2]})$)", ""
        case Made.BISECTOR:
            return f"($({of[0]})!0.5!({of[1]})!{rules.ARM}!{turn}90:({of[1]})$)", ""
        case Made.PARALLEL:
            return f"($({of[0]}){there}0.5*({of[2]}){back}0.5*({of[1]})$)", ""
        case Made.MEET:
            return f"(intersection of {of[0]}--{of[1]} and {of[2]}--{of[3]})", ""
        case Made.ANGLE:
            return "", f"bisects {'--'.join(of)}"
        case Made.TANGENT:
            sizes = [
                s.radius for s in diagram.shapes if isinstance(s, Circle) and s.centre == of[1]
            ]
            circle = diagram.shapes[rule.circle]
            size = circle.radius if isinstance(circle, Circle) else 0.0
            which = f" of radius {_figure(size)}" if len(sizes) > 1 else ""
            side = "left" if rule.end == 1 else "right"  # as it is seen from that point
            return "", f"tangent from {of[0]} to the circle at {of[1]}{which}, {side}"


def _figure(value: float) -> str:
    text = f"{value:.{geo.DIGITS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _place(at: Place) -> str:
    return f"({_figure(at[0])},{_figure(at[1])})"


def _options(*said: str) -> str:
    kept = [s for s in said if s]
    return f"[{', '.join(kept)}]" if kept else ""


def _look(shape: Line | Polygon | Circle | Arc, *more: str) -> str:
    colour = "" if shape.colour == "white" else _TO_TEX[shape.colour]
    style = "" if shape.style is LineStyle.SOLID else shape.style.value
    return _options(colour, style, *more)


def _shape_code(shape: Shape, places: dict[str, Place]) -> list[str]:
    match shape:
        case Line():
            return [
                rf"\draw{_look(shape, _ARROW_TEX.get(shape.arrow, ''))} ({shape.a}) --"
                f"{_edge_code(shape.edge, places[shape.a], places[shape.b], None, shape.colour)}"
                f" ({shape.b});{_MEASURED if shape.edge.measured else ''}"
            ]
        case Polygon():
            left = geo.turns_left(places[n] for n in shape.points)
            command, fill = _fill_code(shape.fill)
            path = f"({shape.points[0]})"
            ends = [f"({n})" for n in shape.points[1:]] + ["cycle"]
            comment = ""
            for (a, b), edge, end in zip(shape.sides(), shape.edges, ends, strict=True):
                said = _edge_code(edge, places[a], places[b], left, shape.colour)
                path += f"\n  --{said} {end}" if said or comment else f" -- {end}"
                comment = _MEASURED if edge.measured else ""  # it is the last on its line
                path += comment if end != "cycle" else ""
            return [rf"\{command}{_look(shape, *fill)} {path};{comment}"]
        case Circle():
            command, fill = _fill_code(shape.fill)
            radius = _figure(shape.radius)
            return [rf"\{command}{_look(shape, *fill)} ({shape.centre}) circle[radius={radius}];"]
        case Arc():
            first, last, size = map(_figure, (shape.start, shape.start + shape.sweep, shape.radius))
            return [
                rf"\draw{_look(shape)} ({shape.centre}) ++({first}:{size})"
                f" arc ({first}:{last}:{size});"
            ]
        case Angle():
            return _angle_code(shape, places)


def _fill_code(fill: Fill) -> tuple[str, tuple[str, ...]]:
    # Words in the same path would fade with the fill, so they are told not to.
    seen = (f"fill opacity={OPACITY}", "text opacity=1")
    match fill:
        case Fill.NONE:
            return "draw", ()
        case Fill.SHADE:
            return "filldraw", seen
        case Fill.ONLY:
            return "fill", seen


def _edge_code(edge: Edge, a: Place, b: Place, outside: bool | None, colour: str) -> str:
    black = "" if colour == "white" else "black"
    said = ""
    if edge.label:
        way = geo.label_way(a, b, outside=outside, flip=edge.flip)
        said += f" node{_options(geo.nearest_side(*way).value, black)} {{{_words(edge.label)}}}"
    if edge.mark:
        mark = _MARK_TEX[edge.mark]
        if abs(b[0] - a[0]) < 1e-9 and b[1] < a[1]:
            mark = _TURNED.get(mark, mark)
        said += f" node{_options('sloped', black)} {{{mark}}}"
    return said


def _angle_code(shape: Angle, places: dict[str, Place]) -> list[str]:
    draw = f"draw={_TO_TEX[shape.colour]}"
    measured = _MEASURED if shape.measured else ""
    first, last = geo.ordered(shape, places)
    if shape.sign is Sign.RIGHT:
        path = f"{{right angle={first}--{shape.vertex}--{last}}}"
        return [rf"\pic{_options(draw, 'angle radius=3mm', *_pic_words(shape))} {path};{measured}"]
    path = f"{{angle={first}--{shape.vertex}--{last}}}"
    sizes = _ARC_SIZES[: shape.sign.arcs]
    fill = (f"fill={_TO_TEX[shape.colour]}", f"fill opacity={OPACITY}") if shape.fill else ()
    outer = _options(draw, *fill, f"angle radius={sizes[-1]}", *_pic_words(shape))
    inner = [rf"\pic{_options(draw, f'angle radius={size}')} {path};" for size in sizes[:-1]]
    return [rf"\pic{outer} {path};{measured}", *inner]


def _pic_words(shape: Angle) -> tuple[str, ...]:
    if not shape.label:
        return ()
    words = _words(shape.label)
    if re.search(r'[,=\]\["]', words):  # braces keep them from ending the option
        words = f"{{{words}}}"
    far = 2.4 if shape.sign is Sign.RIGHT else 1.5
    return f'"{words}"', f"angle eccentricity={far}", "text opacity=1"


def _point_code(point: Point, side: Side8) -> list[str]:
    words = _words(point.label)
    where = "" if side is Side8.CENTRE else side.value
    if point.dot:
        colour = "" if point.colour == "white" else _TO_TEX[point.colour]
        black = "black" if colour else ""
        node = f" node{_options(where, black)} {{{words}}}" if words else ""
        return [rf"\fill{_options(colour)} ({point.name}) circle[radius={_DOT_SIZE}]{node};"]
    colour = "" if point.colour == "white" else _TO_TEX[point.colour]
    return [rf"\node{_options(where, colour)} at ({point.name}) {{{words}}};"] if words else []


# Words: a letter is maths, a symbol by its LaTeX name, the rest as it is

_LETTER: Final = re.compile(r"([^\W\d_])('*)")


def _words(text: str) -> str:
    text = " ".join(text.split())
    if "$" in text:
        parts = text.split("$")  # words, a formula, words ...
        if len(parts) % 2 and not any(_breaks(p) for p in parts[1::2]):
            return "".join(
                f"${''.join(map(_in_maths, p))}$" if i % 2 else _plain(p)
                for i, p in enumerate(parts)
            )
        return _plain(text.replace("$", "\0")).replace("\0", r"\$")
    if match := _LETTER.fullmatch(text):
        return f"${_in_maths(match[1]).strip()}{match[2]}$"
    return _plain(text)


def _breaks(maths: str) -> bool:
    """Whether a formula would not compile, whatever is in it: then it is only words."""
    return re.search(r"(?<!\\)[%&#]", maths) is not None or not _balanced(maths)


def _balanced(text: str) -> bool:
    depth = 0
    for char in text:
        depth += (char == "{") - (char == "}")
        if depth < 0:
            return False
    return depth == 0


def _in_maths(char: str) -> str:
    if char == "°":
        return r"^\circ "
    symbol = BY_CHAR.get(char)
    return rf"\{symbol.latex[0]} " if symbol is not None and not char.isascii() else char


def _plain(text: str) -> str:
    said = ""
    for char in text:
        symbol = BY_CHAR.get(char)
        if char == "°":
            said += r"$^\circ$"
        elif char == "\\":
            said += r"\textbackslash{}"
        elif char in "^~":
            said += rf"\{char}{{}}"
        elif _SPECIAL.match(char):
            said += rf"\{char}"
        elif symbol is not None and not char.isascii():
            said += rf"$\{symbol.latex[0]}$"
        else:
            said += char
    return said


def _from_words(text: str) -> str:
    """``_words`` back: what the student would type for it."""
    text = " ".join(text.split())
    if match := re.fullmatch(r"\$\s*(\\?[A-Za-z]+)\s*('*)\s*\$", text):
        word = match[1]
        if len(word) == 1:
            return word + match[2]
        if word.startswith("\\") and word[1:] in BY_LATEX:
            return BY_LATEX[word[1:]].char + match[2]
    text = re.sub(r"\$\s*\^\s*(?:\\circ|\{\s*\\circ\s*\})\s*\$", "°", text)
    if match := re.fullmatch(r"\$\s*([\d.]+)\s*\^\s*(?:\\circ|\{\s*\\circ\s*\})\s*\$", text):
        return f"{match[1]}°"

    def symbol(found: re.Match[str]) -> str:
        known = BY_LATEX.get(found[1])
        return known.char if known is not None else found[0]

    text = re.sub(r"\$\\([A-Za-z]+)\$", symbol, text)
    parts = re.split(r"((?<!\\)\$[^$]*\$)", text)  # maths stays as typed
    return geo.clean("".join(p if i % 2 else _from_plain(p) for i, p in enumerate(parts)))


def _from_plain(text: str) -> str:
    text = text.replace(r"\textbackslash{}", "\0")
    text = re.sub(r"\\([%#&_{}$])", r"\1", re.sub(r"\\([\^~])\{\}", r"\1", text))
    return text.replace("\0", "\\")


# Reading


class _UnsupportedError(Exception):
    """What is wrong with what is being read."""


@dataclass
class _Look:
    """The options of a path, a node or a pic."""

    colour: str | None = None
    fill: str | None = None
    draws: bool = False  # it says ``draw``
    style: LineStyle = LineStyle.SOLID
    arrow: Arrow = Arrow.NONE
    side: Side8 | None = None
    auto: bool = False  # TikZ's own place for a label: left of the way the side goes
    swap: bool = False
    sloped: bool = False
    midway: bool = False
    words: str | None = None  # "..." on a pic
    words_at: int = 0
    given: dict[str, str] = field(default_factory=dict)


@dataclass
class _Note:
    """A ``node`` on a path."""

    at: int
    look: _Look
    words: str


@dataclass
class _Part:
    """One unbroken run of a path: its points, and the notes on each side."""

    points: list[str] = field(default_factory=list)
    notes: list[list[_Note]] = field(default_factory=list)  # one list for each side
    closed: bool = False


class _Reader:
    def __init__(self, source: str, places: dict[str, Place] | None = None) -> None:
        self.source = re.sub(  # what is hidden is read too, in the same places
            rf"(?m)^([ \t]*){_HIDDEN}", lambda m: m[1] + " " * len(_HIDDEN), source
        )
        self.known = places or {}  # where tangents touch, if that was worked out before
        self.tangents: dict[str, tuple[str, str, float | None, int]] = {}
        self.at = 0
        self.problems: list[Problem] = []
        self.remarks: list[str] = []
        self.points: dict[str, Point] = {}
        self.unnamed: set[str] = set()  # made for a place that was only given by numbers
        self.shapes: list[Shape] = []
        self.begun = False
        self.ended = False
        self.current: str | Place | None = None
        self.arcs: dict[tuple[str, str, str, bool], int] = {}  # which shape an angle is

    # Places in the code

    def number(self, at: int) -> int:
        return self.source.count("\n", 0, at) + 1

    def problem(self, at: int, message: str) -> None:
        self.problems.append(Problem(self.number(at), message))

    def _line_end(self, at: int) -> int:
        end = self.source.find("\n", at)
        return len(self.source) if end < 0 else end

    def skip(self) -> None:
        while self.at < len(self.source):
            if self.source[self.at].isspace():
                self.at += 1
            elif self.source[self.at] == "%":
                self.at = self._line_end(self.at)
            else:
                return

    def take(self, text: str) -> bool:
        """Past ``text``, if it comes next."""
        self.skip()
        if not self.source.startswith(text, self.at):
            return False
        after = self.at + len(text)
        if text[-1].isalpha() and after < len(self.source) and self.source[after].isalpha():
            return False  # another word, that only starts so
        self.at = after
        return True

    def group(self, opening: str, closing: str) -> str:
        """What is between ``opening`` (here) and the ``closing`` that belongs to it."""
        self.skip()
        start, depth, curly = self.at, 0, 0
        while self.at < len(self.source):
            char = self.source[self.at]
            if char == "\\":
                self.at += 2
                continue
            if char == "%":
                self.at = self._line_end(self.at)
                continue
            if char == opening and not curly:
                depth += 1
            elif char == closing and not curly:
                depth -= 1
                if depth == 0:
                    self.at += 1
                    return self.source[start + 1 : self.at - 1]
            elif opening != "{":
                curly += (char == "{") - (char == "}")
            self.at += 1
        self.at = start + 1
        raise _UnsupportedError(f"is not right: the {opening} is never closed with {closing}")

    # The code

    def read(self) -> None:
        while True:
            self.skip()
            if self.at >= len(self.source):
                break
            start = self.at
            before = dict(self.points), list(self.shapes), set(self.unnamed)
            try:
                self.command()
            except _UnsupportedError as wrong:
                self.problem(start, str(wrong))
                self.points, self.shapes, self.unnamed = before  # nothing of it is half read
                self._recover(start)
        if not self.begun:
            self.problem(0, r"is not right: start with \begin{tikzpicture}")
        elif not self.ended:
            self.problem(len(self.source), r"is not right: \end{tikzpicture} is missing")

    def _recover(self, start: int) -> None:
        """Go on after what could not be read: its ``;``, or the end of its line if the next
        command comes first."""
        stop = self.source.find(";", start)
        following = re.compile(r"\n\s*\\").search(self.source, start)
        if stop >= 0 and (following is None or stop < following.start()):
            self.at = stop + 1
        else:
            self.at = max(self._line_end(start), start + 1)

    def command(self) -> None:
        match = _COMMAND.match(self.source, self.at)
        if match is None:
            if self.take(";"):
                return
            word = self.source[self.at : self._line_end(self.at)].split()[0]
            raise _UnsupportedError(f"is not supported: {word[:40]}")
        name = match[1]
        self.at = match.end()
        if name in ("begin", "end"):
            self._environment(name)
        elif name in ("usepackage", "documentclass", "usetikzlibrary"):
            if self.take("["):
                self.at -= 1
                self.group("[", "]")
            self.group("{", "}")
        elif name == "centering":
            return
        elif name in _NOT_READ:
            raise _UnsupportedError(_NOT_READ[name])
        elif name not in ("coordinate", "node", "draw", "fill", "filldraw", "path", "pic"):
            raise _UnsupportedError(rf"is not supported: \{name}")
        elif not self.begun or self.ended:
            raise _UnsupportedError(rf"is not right: \{name} goes inside \begin{{tikzpicture}}")
        elif name == "coordinate":
            self._coordinate()
        elif name == "node":
            self._node()
        elif name == "pic":
            self._pic(self._look())
            self._end()
        else:
            self._path(name)

    def _end(self) -> None:
        if not self.take(";"):
            self.skip()
            rest = self.source[self.at : self._line_end(self.at)].strip()
            if rest and not rest.startswith("\\"):
                raise _UnsupportedError(f"is not supported: {rest.split(';')[0][:40]}")
            raise _UnsupportedError("is not right: a ; is missing at the end")

    def _environment(self, kind: str) -> None:
        name = self.group("{", "}").strip()
        if name in ("document", "center", "figure"):
            if self.take("["):
                self.at -= 1
                self.group("[", "]")
            return
        if name != "tikzpicture":
            raise _UnsupportedError(rf"is not supported: \{kind}{{{name[:40]}}}")
        if kind == "end":
            if not self.begun or self.ended:
                raise _UnsupportedError(r"is not right: nothing to end with \end{tikzpicture}")
            self.ended = True
            return
        if self.begun:
            raise _UnsupportedError("is not supported: a second picture. A diagram has one")
        self.begun = True
        self._look()

    # Options

    def _look(self) -> _Look:
        """The options in square brackets here, if there are any."""
        look = _Look()
        while self.take("["):
            self.at -= 1
            start = self.at + 1
            for at, key, value in _split_options(self.group("[", "]"), start):
                self._option(look, at, key, value)
        return look

    def _option(self, look: _Look, at: int, key: str, value: str) -> None:
        said = value if key in ("color", "draw", "fill", "text") and value else key
        mixed = _MIXED.match(said)
        colour = mixed[1] if mixed else said
        if (
            key in ("draw", "fill", "color", "text")
            or colour in _FROM_TEX
            or colour in _OTHER_COLOURS
        ):
            self._colour_option(look, at, key, value, colour)
        elif key in ("dashed", "dotted", "solid"):
            look.style = LineStyle(key)
        elif key in _ARROWS:
            look.arrow = _ARROWS[key]
        elif key in _WORDS:
            look.side = _WORDS[key]
            if value:
                self._remark(f"{key}={value}")
        elif key in ("above of", "below of", "left of", "right of", "anchor"):
            self.problem(at, f"is not supported: {key}. Use above, below, left or right")
        elif key in ("auto", "swap", "sloped", "midway"):
            setattr(look, key, True)
            if key == "auto" and value == "right":
                look.swap = True
        elif key == "pos" and value in ("0.5", ".5"):
            look.midway = True
        elif key in _KNOWN_NUMBERS:
            look.given[key] = value
        elif key.startswith('"'):
            whole = f"{key}={value}" if value else key
            text, closed, rest = whole[1:].rpartition('"')
            if not closed or rest.strip():
                self.problem(at, "is not supported: words after the quotation marks of a label")
            look.words, look.words_at = _unwrapped(text), at
        elif key == "pic text":
            look.words, look.words_at = _unwrapped(value), at
        elif _LATEX_ONLY.fullmatch(key):
            self._remark(f"{key}={value}" if value else key)
        else:
            self.problem(at, f"is not supported: {key[:40]}")

    def _colour_option(self, look: _Look, at: int, key: str, value: str, colour: str) -> None:
        if colour in ("draw", "fill", "text"):  # with no colour of its own
            look.draws = look.draws or colour == "draw"
            look.fill = look.fill or ("" if colour == "fill" else None)
        elif colour == "none":
            return
        elif colour not in _FROM_TEX:
            self.problem(at, f"is not supported: {colour[:40]}. {_USE_COLOURS}")
        elif key == "fill":
            look.fill = _FROM_TEX[colour]
        elif key != "text":  # the words of a label are always in the note's ink
            look.colour = _FROM_TEX[colour]
            look.draws = look.draws or key == "draw"
        if "!" in value or "!" in key:
            self._remark(value or key)

    def _remark(self, said: str) -> None:
        if said not in self.remarks:
            self.remarks.append(said)

    # Points

    def _name(self) -> str:
        name = self.group("(", ")").strip()
        if _NAME.fullmatch(name) is None or not geo.is_name(name):
            raise _UnsupportedError(f"is not right: ({name[:40]}) is not a name for a point")
        return name

    def _starts_place(self) -> bool:
        self.skip()
        return self.source.startswith(("(", "+"), self.at)

    def _length(self, text: str) -> float:
        match = _LENGTH.fullmatch(text.strip())
        if match is None:
            raise _UnsupportedError(f"is not supported: {text.strip()[:40]}. Write a number")
        value = float(match[1]) * {"mm": 0.1, "pt": 0.03515}.get(match[2] or "", 1.0)
        if abs(value) > geo.MAX_PLACE:
            raise _UnsupportedError(f"is not right: {text.strip()[:40]} is too far away")
        return value

    def _place(self) -> str | Place:
        """The place in round brackets here: a point's name, or where it is. One that is made
        from others is a point too, a hidden one."""
        place = self._where()
        if not isinstance(place, Rule):
            return place
        same = next((n for n, p in self.points.items() if place.is_same(p.made)), None)
        if same is not None:
            return same
        name = geo.free_text_name(Diagram(tuple(self.points.values())), stem="P")
        self._add(self._made(name, place))
        return name

    def _made(self, name: str, rule: Rule) -> Point:
        """The point that ``rule`` makes. One that has no place says where it was."""
        was = _WAS.search(self._rest_of_line())
        at = [self.points[n].at for n in rule.of]
        found = rules.place(rule, at) if was is None else (float(was[1]), float(was[2]))
        place = found if isinstance(found, tuple) else at[0]
        return Point(name, *place, dot=False, made=rule)

    def _rest_of_line(self) -> str:
        return self.source[self.at : self._line_end(self.at)]

    def _comment(self) -> str:
        """What stands after a % on the rest of this line."""
        rest = self._rest_of_line().strip()
        return rest[1:].strip() if rest.startswith("%") else ""

    def _rule(self, text: str) -> Rule | None:
        """The rule of a place such as ``$(A)!0.5!(B)$``; None for a plain place."""
        crossing = _CROSSING.fullmatch(" ".join(text.split()))
        if crossing is not None:
            return self._sound(Rule(Made.MEET, crossing.groups()))
        if not text.startswith("$"):
            return None
        inside = "".join(text.strip("$").split())
        for pattern, kind in _CALC:
            match = pattern.fullmatch(inside)
            if match is None:
                continue
            said = match.groups()
            if kind is Made.MIDPOINT:
                return self._sound(Rule(kind, said))
            if kind is Made.FOOT:
                return self._sound(Rule(kind, (said[1], said[0], said[2])))
            if kind is Made.BISECTOR and said[1] == said[3]:
                return self._sound(Rule(kind, said[:2], -1 if said[2] else 1))
            if kind is Made.PARALLEL and said[1] != said[3]:
                return self._sound(
                    Rule(kind, (said[0], said[4], said[2]), 1 if said[1] == "+" else -1)
                )
        raise _UnsupportedError(
            "is not supported: a place that is worked out, ($…$). Only ($(A)!0.5!(B)$), "
            "($(A)!(P)!(B)$) and what the app writes"
        )

    def _sound(self, rule: Rule) -> Rule:
        for name in rule.of:
            if name not in self.points:
                raise _UnsupportedError(f"uses the point ({name[:40]}), which is not there yet")
        if not rule.is_sound():
            raise _UnsupportedError("is not right: a place made from others needs different points")
        return rule

    def _where(self) -> str | Place | Rule:
        steps = 0
        while self.source.startswith("+", self.at):
            steps += 1
            self.at += 1
        if steps not in (0, 2):
            raise _UnsupportedError("is not supported: a single +. Use ++ or a name")
        text = self.group("(", ")").strip()
        rule = self._rule(text)
        if rule is not None:
            if steps:
                raise _UnsupportedError("is not supported: ++ before a place that is worked out")
            return rule
        if ":" in text:
            turn, _, far = text.partition(":")
            try:
                degrees = float(turn)
            except ValueError:
                raise _UnsupportedError(f"is not right: ({text[:40]})") from None
            found = geo.on_circle((0.0, 0.0), self._length(far), degrees)
        elif "," in text:
            across, _, up = text.partition(",")
            found = self._length(across), self._length(up)
        else:
            if text not in self.points:
                raise _UnsupportedError(f"uses the point ({text[:40]}), which is not there yet")
            if steps:
                raise _UnsupportedError("is not supported: ++ before a name")
            return text
        if steps:
            if self.current is None:
                raise _UnsupportedError("is not right: ++ needs a place before it")
            start = self._at(self.current)
            found = start[0] + found[0], start[1] + found[1]
        return geo.tidy(found[0]), geo.tidy(found[1])

    def _at(self, place: str | Place) -> Place:
        return self.points[place].at if isinstance(place, str) else place

    def _point(self, place: str | Place) -> str:
        """The point at ``place``; a hidden one is made for a place that has none."""
        if isinstance(place, str):
            return place
        for name, point in self.points.items():
            if math.dist(point.at, place) < 2e-3:
                return name
        name = geo.free_text_name(Diagram(tuple(self.points.values())), stem="P")
        self._add(Point(name, *place, dot=False))
        self.unnamed.add(name)
        return name

    def _add(self, point: Point) -> None:
        if len(self.points) >= geo.MAX_POINTS and point.name not in self.points:
            raise _UnsupportedError(f"is too much: a diagram has up to {geo.MAX_POINTS} points")
        self.points[point.name] = point

    def _shape(self, shape: Shape) -> None:
        if len(self.shapes) >= geo.MAX_SHAPES:
            raise _UnsupportedError(f"is too much: a diagram has up to {geo.MAX_SHAPES} shapes")
        self.shapes.append(shape)

    def _new_name(self, name: str) -> None:
        if name in self.points:
            raise _UnsupportedError(f"is not right: there is a point ({name}) already")

    def _coordinate(self) -> None:
        self._look()
        name = self._name()
        self._new_name(name)
        if not self.take("at"):
            raise _UnsupportedError(rf"is not right: write \coordinate ({name}) at (1,2);")
        self.skip()
        self.current = None
        place = self._where()
        self._end()
        if isinstance(place, Rule):
            self._add(self._made(name, place))
            return
        at = self._at(place)
        rule = self._said_rule(name)
        if rule is not None:
            self._add(self._made(name, rule))
        else:
            self._add(Point(name, *self.known.get(name, at), dot=False))

    def _said_rule(self, name: str) -> Rule | None:
        """The rule in the comment after a plain place. A tangent has one once its circle was
        read (``diagram``). Any other comment is only that."""
        comment = self._comment()
        bisects, touches = _BISECTS.match(comment), _TOUCHES.match(comment)
        if bisects is not None and self.points.keys() >= set(bisects.groups()):
            rule = Rule(Made.ANGLE, bisects.groups())
            return rule if rule.is_sound() else None
        if touches is not None and self.points.keys() >= set(touches.groups()[:2]):
            size = float(touches[3]) if touches[3] else None
            self.tangents[name] = touches[1], touches[2], size, 1 if touches[4] == "left" else -1
        return None

    def _node(self) -> None:
        look = self._look()
        name = self._name() if self._starts_place() else ""
        look_after = self._look()
        if not self.take("at"):
            raise _UnsupportedError(r"is not right: write \node at (1,2) {words};")
        self.skip()
        self.current = None
        place = self._where() if name else self._place()
        words = _from_words(self.group("{", "}"))
        self._end()
        look.side = look.side or look_after.side
        if name:
            self._new_name(name)
            if isinstance(place, Rule):
                self._add(self._made(name, place))
            else:
                self._add(Point(name, *self._at(place), dot=False))
            place = name
        elif not isinstance(place, str):
            assert not isinstance(place, Rule)  # _place made it a point
            name = geo.free_text_name(Diagram(tuple(self.points.values())))
            self._add(Point(name, *place, dot=False))
            place = name
        self._put_words(place, look, words)

    def _put_words(self, name: str, look: _Look, words: str) -> None:
        """Words beside a point. A point has one label, so a second one gets a point of its
        own in the same place."""
        point = self.points[name]
        if point.label and words:
            name = geo.free_text_name(Diagram(tuple(self.points.values())))
            point = Point(name, *point.at, dot=False)
        colour = point.colour if point.dot else look.colour or point.colour
        side = look.side or Side8.CENTRE
        self._add(replace(point, label=words, side=side, colour=colour))

    # Paths

    def _path(self, command: str) -> None:
        look = self._look()
        self.current = None
        parts: list[_Part] = []
        whole: list[Shape] = []  # circles and arcs
        waiting: list[_Note] | None = None  # the notes of the side being drawn
        joining = False
        while not self.take(";"):
            if self._starts_place():
                place = self._place()
                if not joining:
                    parts.append(_Part([]))
                    self.current = place
                    if not self._next_is_shape():
                        parts[-1].points.append(self._point(place))
                else:
                    self._join(parts, self._point(place), waiting)
                    self.current = place
                joining, waiting = False, None
            elif self.take("--"):
                if self.current is None or joining:
                    raise _UnsupportedError("is not right: -- needs a place before it")
                if not parts[-1].points:
                    parts.append(_Part([self._point(self.current)]))
                joining, waiting = True, []
            elif self.take("cycle"):
                if not joining or len(parts[-1].points) < 2:
                    raise _UnsupportedError("is not right: cycle needs two points before it")
                parts[-1].notes.append(waiting or [])
                parts[-1].closed = True
                self.current = parts[-1].points[0]
                joining, waiting = False, None
            elif self.take("rectangle"):
                self._rectangle(parts)
            elif self.take("circle"):
                self._circle(command, look, whole)
            elif self.take("arc"):
                whole.append(self._arc(look))
            elif self.take("node"):
                self._path_node(parts, waiting, joining)
            elif self.take("pic"):
                self._pic(self._look())
            else:
                self._unknown()
        if joining:
            raise _UnsupportedError("is not right: -- needs a place after it")
        self._draw(command, look, parts, whole)

    def _join(self, parts: list[_Part], name: str, notes: list[_Note] | None) -> None:
        if name == parts[-1].points[-1]:
            raise _UnsupportedError("is not right: a line from a point to itself")
        parts[-1].points.append(name)
        parts[-1].notes.append(notes or [])

    def _unknown(self) -> None:
        self.skip()
        rest = self.source[self.at : self._line_end(self.at)]
        if not rest or rest.startswith("\\"):
            raise _UnsupportedError("is not right: a ; is missing at the end")
        if rest.startswith(".."):
            raise _UnsupportedError("has a curve (..), which is not supported. Use -- or arc")
        if rest.startswith(("|-", "-|")):
            raise _UnsupportedError(f"is not supported: {rest[:2]}. Use -- with a point between")
        raise _UnsupportedError(f"is not supported: {rest.split(';')[0].split()[0][:40]}")

    def _next_is_shape(self) -> bool:
        """After a place: a shape that is not drawn from it as a point."""
        self.skip()
        word = re.compile(r"(circle|arc|\+\+)(?![A-Za-z])").match(self.source, self.at)
        return word is not None

    def _rectangle(self, parts: list[_Part]) -> None:
        if self.current is None:
            raise _UnsupportedError("is not right: rectangle needs a place before it")
        self.skip()
        first = self.current
        second = self._place()
        (ax, ay), (bx, by) = self._at(first), self._at(second)
        if abs(ax - bx) < 1e-6 or abs(ay - by) < 1e-6:
            raise _UnsupportedError("is not right: the rectangle is flat")
        if parts and len(parts[-1].points) == 1:
            parts.pop()
        corners = [self._point(p) for p in (first, (bx, ay), second, (ax, by))]
        parts.append(_Part(corners, [[], [], [], []], closed=True))
        self.current = second

    def _circle(self, command: str, look: _Look, whole: list[Shape]) -> None:
        if self.current is None:
            raise _UnsupportedError("is not right: circle needs its centre before it")
        self.skip()
        if self.source.startswith("[", self.at):
            size = ""
            for _, key, value in _split_options(self.group("[", "]"), self.at):
                if key != "radius":
                    raise _UnsupportedError(f"is not supported: {key[:40]} of a circle")
                size = value
        else:
            size = self.group("(", ")").strip()
        if not size:
            raise _UnsupportedError("is not right: write circle[radius=2]")
        name = self._point(self.current)
        self.current = name
        if size.endswith("pt"):
            self._length(size)
            if command not in ("fill", "filldraw"):
                raise _UnsupportedError(r"is not supported: a dot that is not filled. Use \fill")
            colour = look.colour or look.fill or "white"
            self.points[name] = replace(self.points[name], dot=True, colour=colour)
            return
        radius = geo.tidy(self._length(size))
        if radius < geo.MIN_RADIUS:
            raise _UnsupportedError("is not right: the circle is too small")
        whole.append(Circle(name, radius, Fill.NONE, look.style, look.colour or "white"))

    def _arc(self, look: _Look) -> Arc:
        if self.current is None:
            raise _UnsupportedError("is not right: arc needs the place it starts at")
        self.skip()
        if self.source.startswith("[", self.at):
            given = {key: value for _, key, value in _split_options(self.group("[", "]"), 0)}
            start, size = given.get("start angle"), given.get("radius")
            end, more = given.get("end angle"), given.get("delta angle")
            if start is not None and end is None and more is not None:
                end = str(self._length(start) + self._length(more))
        else:
            values: list[str | None] = [*self.group("(", ")").split(":"), None, None]
            start, end, size = values[:3]
        if start is None or end is None or size is None:
            raise _UnsupportedError("is not right: write arc (30:120:2)")
        first, last, radius = self._length(start), self._length(end), self._length(size)
        if radius < geo.MIN_RADIUS or abs(first - last) < 1e-6 or abs(first - last) > 360:
            raise _UnsupportedError("is not right: the arc has no length, or goes round twice")
        x, y = self._at(self.current)
        back = geo.on_circle((0.0, 0.0), radius, first)
        centre = self._point((geo.tidy(x - back[0]), geo.tidy(y - back[1])))
        ends = geo.on_circle(self.points[centre].at, radius, last)
        self.current = geo.tidy(ends[0]), geo.tidy(ends[1])
        low, high = min(first, last), max(first, last)
        turns = math.floor(low / 360) * 360
        return Arc(
            centre,
            geo.tidy(radius),
            geo.tidy(low - turns),
            geo.tidy(high - turns),
            look.style,
            look.colour or "white",
        )

    def _path_node(self, parts: list[_Part], waiting: list[_Note] | None, joining: bool) -> None:
        at = self.at
        look = self._look()
        words = self.group("{", "}")
        note = _Note(at, look, words)
        if joining and waiting is not None:
            waiting.append(note)
        elif (look.midway or look.sloped or look.auto) and parts and parts[-1].notes:
            parts[-1].notes[-1].append(note)
        elif self.current is not None:
            name = self._point(self.current)
            self.current = name
            self._put_words(name, look, _from_words(words))
        else:
            raise _UnsupportedError("is not right: node needs a place before it")

    def _draw(self, command: str, look: _Look, parts: list[_Part], whole: list[Shape]) -> None:
        """Make the shapes of a path."""
        if command == "path":
            return
        filled = command in ("fill", "filldraw") or look.fill is not None
        edged = command in ("draw", "filldraw") or look.draws
        if filled and (whole or any(len(p.points) > 1 for p in parts)):
            opacity = look.given.get("fill opacity", "1")
            if opacity not in (str(OPACITY), ".2"):
                self._remark(f"fill opacity={opacity}")
        fill = Fill.NONE if not filled else Fill.SHADE if edged else Fill.ONLY
        colour = look.colour or look.fill or None
        if fill is Fill.SHADE and look.fill and look.colour and look.fill != look.colour:
            raise _UnsupportedError("is not supported: a fill in another colour than its edge")
        for shape in whole:
            if isinstance(shape, Circle):
                shape = replace(shape, fill=fill, colour=colour or "white")
            elif filled:
                raise _UnsupportedError("is not supported: an arc that is filled")
            self._merge(shape)
        lines = [p for p in parts if len(p.points) > 1]
        for index, part in enumerate(lines):
            if len(part.points) > 2 and (part.closed or fill is Fill.ONLY):
                notes = part.notes if part.closed else [*part.notes, []]
                shape = Polygon(tuple(part.points), (), fill, look.style, colour or "white")
                if not geo.is_sound(shape, self.points):
                    raise _UnsupportedError("is not right: the shape folds onto itself")
                places = {n: p.at for n, p in self.points.items()}
                left = geo.turns_left(places[n] for n in part.points)
                sides = zip(shape.sides(), notes, strict=True)
                edges = tuple(self._edge(places[a], places[b], n, left) for (a, b), n in sides)
                self._merge(replace(shape, edges=edges))
            elif filled:
                raise _UnsupportedError("is not right: close the shape with -- cycle to fill it")
            else:
                last = index == len(lines) - 1
                self._lines(part, look, arrows=last)

    def _lines(self, part: _Part, look: _Look, *, arrows: bool) -> None:
        """A path that stays open: a line for each of its sides, an arrow only at its ends."""
        count = len(part.points) - 1
        for i in range(count):
            a, b = part.points[i], part.points[i + 1]
            start = look.arrow in (Arrow.START, Arrow.BOTH) and i == 0 and arrows
            end = look.arrow in (Arrow.END, Arrow.BOTH) and i == count - 1 and arrows
            arrow = Arrow.BOTH if start and end else Arrow.START if start else Arrow.NONE
            arrow = Arrow.END if end and not start else arrow
            edge = self._edge(self.points[a].at, self.points[b].at, part.notes[i], None)
            self._shape(Line(a, b, edge, arrow, look.style, look.colour or "white"))

    def _edge(self, a: Place, b: Place, notes: list[_Note], left: bool | None) -> Edge:
        edge = Edge()
        for note in notes:
            mark = _MARKS.get(re.sub(r"[\s$]|\\!", "", note.words).replace(r"\mid", "|"))
            if note.look.sloped and mark is not None:
                edge = replace(edge, mark=mark)
                continue
            if edge.label:
                self.problem(note.at, "is not supported: a second label on one side")
                continue
            usual = geo.label_way(a, b, outside=left, flip=False)
            way = usual
            if note.look.side is not None:
                way = tuple(map(float, DIRECTIONS[note.look.side]))  # type: ignore[assignment]
            elif note.look.auto:
                turned = -1.0 if note.look.swap else 1.0
                way = turned * (a[1] - b[1]), turned * (b[0] - a[0])
            flip = way[0] * usual[0] + way[1] * usual[1] < -1e-9
            label = _from_words(note.words)
            edge = replace(edge, label=label, flip=flip, measured=self._measured(note.at, label))
        return edge

    def _measured(self, at: int, label: str) -> bool:
        """Whether ``% measured`` is said of the ``label`` at ``at``, the last one before it on
        its line. A label that is no number is the student's own."""
        line = self.source[at : self._line_end(at)]
        said = re.search(r"(?<!\\)%\s*measured\b", line)
        if said is None or _MEASURE.fullmatch(label) is None:
            return False
        return re.search(r"\bnode\b|\\pic\b", line[: said.start()]) is None

    def _merge(self, shape: Shape) -> None:
        """A shape that is filled first and drawn after, or the other way round, is one."""
        for index, other in enumerate(self.shapes):
            if not isinstance(shape, Polygon | Circle) or type(other) is not type(shape):
                continue
            assert isinstance(other, Polygon | Circle)
            if {shape.fill, other.fill} != {Fill.NONE, Fill.ONLY} or shape.colour != other.colour:
                continue
            edged = shape if shape.fill is Fill.NONE else other
            if isinstance(shape, Polygon) and isinstance(other, Polygon):
                same = shape.points == other.points
            else:
                same = _ring(shape) == _ring(other)
            if same:
                self.shapes[index] = replace(edged, fill=Fill.SHADE)
                return
        self._shape(shape)

    # Angles

    def _pic(self, look: _Look) -> None:
        match = _ANGLE_PIC.fullmatch(" ".join(self.group("{", "}").split()))
        if match is None:
            raise _UnsupportedError(
                r"is not supported: only {angle=A--B--C} and {right angle=A--B--C}"
            )
        a, vertex, b = (n.strip().strip("()") for n in match.groups()[1:])
        for name in (a, vertex, b):
            if name not in self.points:
                raise _UnsupportedError(f"uses the point ({name[:40]}), which is not there yet")
        places = {n: p.at for n, p in self.points.items()}
        flat = places[vertex] in (places[a], places[b])
        if flat and any(self.points[n].made for n in (a, vertex, b)):
            flat = False  # made so, and hidden until there is a corner again
        if len({a, vertex, b}) < 3 or flat:
            raise _UnsupportedError("is not right: an angle needs three points")
        large = geo.is_large(a, vertex, b, places)
        words = _from_words(look.words) if look.words else ""
        made = geo.angle(
            a,
            vertex,
            b,
            label=words,
            sign=Sign.RIGHT if match[1] else Sign.ONE,
            large=large,
            fill=look.fill is not None or bool(match[1]),  # a square is never filled
            colour=look.colour or look.fill or "white",
            measured=self._measured(look.words_at, words),
        )
        key = made.a, made.vertex, made.b, large
        index = self.arcs.get(key)
        other = self.shapes[index] if index is not None and index < len(self.shapes) else None
        if (
            index is not None
            and isinstance(other, Angle)
            and (other.a, other.vertex, other.b, other.large) == key
            and Sign.RIGHT not in (other.sign, made.sign)
            and other.sign is not Sign.THREE
            and not (other.label and made.label)
        ):  # one more arc on the same angle
            self.shapes[index] = replace(
                other,
                sign=Sign(str(other.sign.arcs + 1)),
                label=other.label or made.label,
                fill=other.fill or made.fill,
                measured=other.measured or made.measured,
            )
            return
        self.arcs[key] = len(self.shapes)
        self._shape(made)

    # What it all is

    def diagram(self) -> Diagram:
        points = dict(self.points)
        for name, (start, centre, radius, end) in self.tangents.items():
            if name in points and (circle := self._circle_at(centre, radius)) is not None:
                rule = Rule(Made.TANGENT, (start, centre), end, circle)
                points[name] = replace(points[name], made=rule if rule.is_sound() else None)
        made = Diagram(tuple(points.values()), tuple(self.shapes))
        sides = geo.auto_sides(made)
        placed = tuple(
            replace(p, side=Side8.AUTO) if not p.label or p.side is sides[p.name] else p
            for p in made.points
        )
        return replace(made, points=placed)

    def _circle_at(self, centre: str, radius: float | None) -> int | None:
        """Which shape is the circle at ``centre``, the one nearest to ``radius`` of several."""
        found = [
            (abs(shape.radius - radius) if radius is not None else 0.0, index)
            for index, shape in enumerate(self.shapes)
            if isinstance(shape, Circle) and shape.centre == centre
        ]
        return min(found)[1] if found else None


def _ring(shape: Polygon | Circle) -> object:
    return (shape.centre, shape.radius) if isinstance(shape, Circle) else None


def _unwrapped(text: str) -> str:
    text = text.strip()
    return text[1:-1] if text.startswith("{") and text.endswith("}") else text


def _split_options(text: str, start: int) -> list[tuple[int, str, str]]:
    """The options ``key=value`` of ``text`` with where each starts in the code."""
    found: list[tuple[int, str, str]] = []
    depth, begin, at, quoted = 0, 0, 0, False
    plain = ""

    def add() -> None:
        if plain.strip():
            key, _, value = plain.partition("=")
            if plain.strip().startswith('"'):
                key, value = plain, ""
            lead = len(plain) - len(plain.lstrip())
            found.append((start + begin + lead, " ".join(key.split()), value.strip()))

    while at < len(text):
        char = text[at]
        if char == "%":
            end = text.find("\n", at)
            end = len(text) if end < 0 else end
            plain += " " * (end - at)
            at = end
            continue
        if char == "\\" and at + 1 < len(text):
            plain += text[at : at + 2]
            at += 2
            continue
        depth += (char == "{") - (char == "}")
        quoted ^= char == '"' and depth == 0
        if char == "," and depth == 0 and not quoted:
            add()
            plain, begin = "", at + 1
        else:
            plain += char
        at += 1
    add()
    return found


def from_tikz(source: str) -> Code:
    """The diagram in ``source``, as far as it can be read, and what is wrong with the rest."""
    if len(source) > MAX_LENGTH:
        limit = f"{MAX_LENGTH:,}"
        long = f"is not supported: the code is longer than {limit} characters"
        return Code(Diagram(), (Problem(1, long),))
    source = source.replace("\r\n", "\n")
    reader = _Reader(source)
    reader.read()
    if reader.tangents:  # the numbers of a tangent are old once its point was changed in the code
        places = {
            p.name: p.at
            for p in reader.diagram().points
            if p.made is not None and p.name in reader.tangents and not p.lost
        }
        reader = _Reader(source, places)
        reader.read()
    problems = sorted(reader.problems, key=lambda p: p.line)
    return Code(reader.diagram(), tuple(problems), tuple(reader.remarks))
