r"""A graph as pgfplots code, and back (task 8.10). No Qt, and no TeX: we read it ourselves.

``to_tikz`` writes a graph so that it also compiles in a real LaTeX document (with
``\usepackage{pgfplots}``). ``from_tikz`` reads the same small subset back:

- ``\begin{tikzpicture}``, ``\begin{axis}[...]`` and their ends; ``\addplot[...] {...};``,
  ``\addplot[...] coordinates {(1,2) (3,4)};``
- axis options: ``xmin xmax ymin ymax domain xlabel ylabel grid declare function``
  ``trig format plots`` and some that only change how LaTeX draws it (``samples`` ...)
- plot options: a colour, ``dashed``, ``dotted``, ``domain``, ``only marks``

Anything else is not dropped silently: ``Problem`` names the line and what is wrong with it.
The lines pgfplots cannot draw, such as ``x^2 + y^2 = 4``, are written as comments
(``% line: x^2 + y^2 = 4 (yellow, dashed)``) and read back, so switching between Lines and
LaTeX never loses one. Angles are in radians in the app; pgfplots has them in degrees
unless the axis says ``trig format plots=rad``, and both are read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core.graph import (
    COLOURS,
    MAX_LABEL,
    MAX_LINES,
    SLIDER_HIGH,
    SLIDER_LOW,
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    Read,
    View,
    read_graph,
    read_line,
)
from notes_helper.core.graph_expr import (
    INVERSE_TRIG,
    TRIG,
    Bin,
    Call,
    Expr,
    ExprError,
    Num,
    Var,
    constant,
    names,
    number_text,
    parse,
    pgf_name,
    rebuilt,
    to_pgf,
    to_text,
)

MAX_LENGTH: Final = 20_000
SAMPLES: Final = 201  # pgfplots takes 25 on its own, which shows as corners

# White is the note's own ink: black on paper.
_TO_TEX: Final = {"blue": "blue", "green": "green", "yellow": "yellow", "red": "red"}
_TO_TEX["white"] = "black"
_FROM_TEX: Final = {tex: colour for colour, tex in _TO_TEX.items()} | {"white": "white"}
_MIXED: Final = re.compile(r"^([a-z]+)!\S+$")  # green!60!black


_GIVEN: Final = (LineKind.SLIDER, LineKind.VALUE)  # lines that give a letter its value


@dataclass(frozen=True)
class Problem:
    """Something in the code that is not supported or not right, at ``line`` (from 1)."""

    line: int
    message: str

    def text(self) -> str:
        return f"Line {self.line} {self.message}"


@dataclass(frozen=True)
class Code:
    """What the code says: the graph as far as it could be read, what is wrong, and the
    lines kept as comments (``kept``: their numbers)."""

    graph: Graph
    problems: tuple[Problem, ...] = ()
    kept: tuple[int, ...] = ()


# Writing


def to_tikz(graph: Graph) -> str:
    """``graph`` as pgfplots code."""
    read = read_graph(graph)
    view = graph.view
    declared: list[str] = []
    ranges: list[str] = []
    body: list[str] = []
    for line, said in zip(graph.lines, read.lines, strict=True):
        plain = all(map(_plain_name, (said.name, *said.uses())))
        if said.kind in _GIVEN and said.tree is not None and plain:
            declared.append(f"{pgf_name(said.name)}={to_pgf(said.tree)};")
            ends = f" % {number_text(line.low)} to {number_text(line.high)}"
            ranges.append(ends if said.kind is LineKind.SLIDER else "")
            continue
        if said.kind is LineKind.EMPTY:
            continue
        body.append(_plot(line, said, view) or _comment(line))
    options = [
        f"  xmin={number_text(view.x_min)}, xmax={number_text(view.x_max)},"
        f" ymin={number_text(view.y_min)}, ymax={number_text(view.y_max)},",
        f"  xlabel={_label(graph.x_label)}, ylabel={_label(graph.y_label)},",
        f"  axis lines=middle,{' grid=major,' if graph.grid else ''}"
        f"{'\n  axis equal image,' if view.equal else ''}",
        f"  domain={_domain(view.x_min, view.x_max)}, samples={SAMPLES},",
        "  trig format plots=rad,",
    ]
    for function, ends in zip(declared, ranges, strict=True):
        options.append(f"  declare function={{{function}}},{ends}")
    rows = [r"\begin{tikzpicture}", r"\begin{axis}[", *options, "]", *body]
    return "\n".join([*rows, r"\end{axis}", r"\end{tikzpicture}"])


def _domain(low: float, high: float) -> str:
    return f"{number_text(low)}:{number_text(high)}"


def _plain_name(name: str) -> bool:
    return name.isascii()


_SPECIAL: Final = re.compile(r"[%#&_{}]")


def _label(text: str) -> str:
    text = " ".join(text.split())
    if len(text) == 1 and text.isalpha():
        return f"${text}$"
    if "$" in text and "%" not in text and text.count("{") == text.count("}"):
        return f"{{{text}}}"  # maths as typed
    return f"{{{_SPECIAL.sub(lambda m: chr(92) + m[0], text)}}}"


def _look(line: GraphLine) -> list[str]:
    look = [_TO_TEX[line.colour]]
    if line.style is not LineStyle.SOLID:
        look.append(line.style.value)
    return look


def _plot(line: GraphLine, said: Read, view: View) -> str | None:
    r"""The line as an ``\addplot``; None if pgfplots has no way to draw it."""
    if line.hidden or not all(_plain_name(name) for name in said.uses()):
        return None
    look = _look(line)
    if said.kind is LineKind.POINTS:
        places = [_place(x, y) for x, y in said.points]
        if any(place is None for place in places):
            return None
        return (
            rf"\addplot[{', '.join([*look, 'only marks'])}] coordinates "
            f"{{{' '.join(place for place in places if place)}}};"
        )
    if said.kind is not LineKind.CURVE or said.tree is None:
        return None
    if said.limits:
        ends = _ends(said)
        if ends is None:
            return None
        look.append(f"domain={ends}")
    return rf"\addplot[{', '.join(look)}] {{{to_pgf(said.tree)}}};"


def _place(x: Expr, y: Expr) -> str | None:
    """``(1,2)``; None for a point worked out from a slider: coordinates are numbers."""
    if names(x) | names(y):
        return None
    return f"({number_text(constant(x))},{number_text(constant(y))})"


def _ends(said: Read) -> str | None:
    """``{0 < x < 3}`` as ``0:3``; None for any other limit."""
    if len(said.limits) != 1 or len(said.limits[0].parts) != 3:
        return None
    limit = said.limits[0]
    low, middle, high = limit.parts
    if middle != Var("x") or names(low) | names(high):
        return None
    if {sign[0] for sign in limit.signs} == {">"}:
        low, high = high, low
    elif {sign[0] for sign in limit.signs} != {"<"}:
        return None
    return f"{to_pgf(low)}:{to_pgf(high)}"


def _comment(line: GraphLine) -> str:
    look = [line.colour]
    if line.style is not LineStyle.SOLID:
        look.append(line.style.value)
    if line.hidden:
        look.append("hidden")
    if (line.low, line.high) != (SLIDER_LOW, SLIDER_HIGH):
        look.append(f"{number_text(line.low)} to {number_text(line.high)}")
    return f"% line: {line.text.strip()} ({', '.join(look)})"


# Reading

_KEPT: Final = re.compile(r"^%\s*line:\s*(.*?)\s*(?:\(([^()]*)\))?\s*$")
_RANGE: Final = re.compile(r"(-?[\d.]+)\s+to\s+(-?[\d.]+)")
_COMMAND: Final = re.compile(r"\\([A-Za-z]+)(\d?)")
_NUMBER_OPTIONS: Final = ("xmin", "xmax", "ymin", "ymax")
# Options that only change how LaTeX draws the same graph.
_IGNORED: Final = frozenset(
    {
        "samples",
        "axis lines",
        "axis x line",
        "axis y line",
        "axis equal",
        "axis equal image",
        "width",
        "height",
        "scale",
        "smooth",
        "thick",
        "very thick",
        "ultra thick",
        "semithick",
        "thin",
        "very thin",
        "ultra thin",
        "line width",
        "no marks",
        "no markers",
        "mark size",
        "unbounded coords",
        "enlargelimits",
        "clip",
        "xtick",
        "ytick",
        "ticks",
        "tick align",
        "xlabel style",
        "ylabel style",
        "every axis plot",
        "line cap",
        "samples at",
    }
)
_OTHER_COLOURS: Final = ("cyan", "magenta", "orange", "purple", "violet", "brown", "gray", "pink")
_USE_COLOURS: Final = "Use blue, green, yellow, red or black."
_NOT_DRAWN: Final = {
    "addplot3": r"is not supported: \addplot3 draws in 3D.",
    "node": r"is not supported: \node puts text on the plane.",
    "draw": r"is not supported: \draw. Use \addplot.",
    "fill": r"is not supported: \fill. Areas are not drawn.",
    "legend": r"is not supported: \legend. Colours tell the lines apart.",
    "addlegendentry": r"is not supported: \addlegendentry. Colours tell the lines apart.",
    "foreach": r"is not supported: \foreach. Write each line out.",
    "pgfplotsset": r"is not supported: \pgfplotsset.",
}


class _UnsupportedError(Exception):
    """The message of a ``Problem``: "is not supported: ..." or "is not right: ..."."""


class _Reader:
    def __init__(self, source: str) -> None:
        self.source = source
        self.at = 0
        self.problems: list[Problem] = []
        self.kept: list[int] = []
        self.comments: set[int] = set()  # where the lines kept as comments start
        self.lines: list[tuple[int, GraphLine]] = []  # with where each starts
        self.options: dict[str, tuple[int, str]] = {}
        self.ranges: list[tuple[int, float, float]] = []
        self.degrees = True
        self.begun: list[str] = []
        self.had_axis = False

    # Places

    def number(self, at: int) -> int:
        return self.source.count("\n", 0, at) + 1

    def problem(self, at: int, message: str) -> None:
        self.problems.append(Problem(self.number(at), message))

    def skip(self) -> None:
        """Past spaces and comments, taking in the ``% line:`` ones."""
        while self.at < len(self.source):
            char = self.source[self.at]
            if char.isspace():
                self.at += 1
            elif char == "%":
                end = self._line_end(self.at)
                self._read_comment(self.source[self.at : end])
                self.at = end
            else:
                return

    def _line_end(self, at: int) -> int:
        end = self.source.find("\n", at)
        return len(self.source) if end < 0 else end

    def _read_comment(self, comment: str) -> None:
        match = _KEPT.match(comment)
        if match is None or "axis" not in self.begun:
            return
        text, look = match[1], match[2] or ""
        line = GraphLine(text)
        known = False
        for part in (p.strip() for p in look.split(",")):
            if part in COLOURS:
                line, known = replace(line, colour=part), True
            elif part in set(LineStyle):
                line, known = replace(line, style=LineStyle(part)), True
            elif part == "hidden":
                line, known = replace(line, hidden=True), True
            elif ends := _RANGE.fullmatch(part):
                line = replace(line, low=float(ends[1]), high=float(ends[2]))
        if look and not known:  # the brackets are the line's own: (1, 2)
            line = replace(line, text=f"{text} ({look})".strip())
        if line.text:
            if read_line(line.text).drawn() and not line.hidden:
                self.kept.append(self.number(self.at))
            self.comments.add(self.at)
            self.lines.append((self.at, line))

    def check(self, graph: Graph) -> None:
        """Names without a value: seen only once everything is read."""
        read = read_graph(graph)
        for (at, _), line, said in zip(self.lines, graph.lines, read.lines, strict=False):
            if said.kind is not LineKind.ERROR:
                continue
            if at in self.comments:  # not drawn by the app either
                self.kept = [n for n in self.kept if n != self.number(at)]
                continue
            missing = sorted(read_line(line.text).uses() - read.values.keys())
            if missing:
                name = pgf_name(missing[0])
                wanted = f"declare function={{{name}=1;}}"
                self.problem(at, f"uses {name}, which has no value. Add {wanted} to the axis")
            else:
                self.problem(at, f"is not right: {said.error}")

    def group(self, opening: str, closing: str) -> str:
        """What is between ``opening`` (here) and the ``closing`` that belongs to it."""
        start = self.at
        depth = 0
        while self.at < len(self.source):
            char = self.source[self.at]
            if char == "\\":
                self.at += 2
                continue
            if char == "%":
                self.at = self._line_end(self.at)
                continue
            if char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    self.at += 1
                    return self.source[start + 1 : self.at - 1]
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
            try:
                self.command()
            except _UnsupportedError as wrong:
                self.problem(start, str(wrong))
                self._recover(start)
        if self.begun:
            self.problem(len(self.source), rf"is not right: \end{{{self.begun[-1]}}} is missing")
        elif not self.had_axis:
            self.problem(0, r"is not right: start with \begin{tikzpicture} and \begin{axis}")

    def _recover(self, start: int) -> None:
        """Go on after what could not be read: its ``;`` or the end of its line."""
        end = self._line_end(start)
        stop = self.source.find(";", start, end)
        self.at = max(self.at, stop + 1 if stop >= 0 else end)

    def command(self) -> None:
        match = _COMMAND.match(self.source, self.at)
        if match is None:
            word = self.source[self.at : self._line_end(self.at)].split()[0]
            if word == ";":
                self.at += 1
                return
            raise _UnsupportedError(f"is not supported: {word[:40]}")
        name = match[1] + match[2]
        self.at = match.end()
        if name in ("begin", "end"):
            self._environment(name)
        elif name == "addplot":
            self._addplot(match.start())
        elif name in ("usepackage", "documentclass", "pgfplotsset", "centering"):
            raise _UnsupportedError(rf"is not supported: \{name}. Only the picture goes here.")
        else:
            raise _UnsupportedError(_NOT_DRAWN.get(name, rf"is not supported: \{name}"))

    def _environment(self, kind: str) -> None:
        self._spaces()
        if not self.source.startswith("{", self.at):
            raise _UnsupportedError(rf"is not right: \{kind} needs a name in curly brackets")
        name = self.group("{", "}").strip()
        if name not in ("tikzpicture", "axis"):
            raise _UnsupportedError(rf"is not supported: \{kind}{{{name[:40]}}}")
        if kind == "end":
            if not self.begun or self.begun[-1] != name:
                raise _UnsupportedError(rf"is not right: nothing to end with \end{{{name}}}")
            self.begun.pop()
            return
        if name == "axis" and self.had_axis:
            raise _UnsupportedError("is not supported: a second axis. A graph has one.")
        if name in self.begun:
            raise _UnsupportedError(rf"is not right: \begin{{{name}}} is there already")
        self.begun.append(name)
        self._spaces()
        has_options = self.source.startswith("[", self.at)
        start = self.at
        options = self.group("[", "]") if has_options else ""
        if name == "axis":
            self.had_axis = True
            self._axis(options, start + 1)
        elif options.strip():
            for at, key, _value in _options(options, start + 1):
                if key not in _IGNORED:
                    self.problem(at, f"is not supported: {key[:40]}")

    def _spaces(self) -> None:
        while self.at < len(self.source) and self.source[self.at].isspace():
            self.at += 1

    def _axis(self, options: str, start: int) -> None:
        for at, key, value in _options(options, start):
            if key in (*_NUMBER_OPTIONS, "domain", "xlabel", "ylabel"):
                self.options[key] = (at, value)
            elif key == "trig format plots":
                if value not in ("rad", "deg"):
                    self.problem(at, "is not right: trig format plots is rad or deg")
                self.degrees = value != "rad"
            elif key == "grid":
                if value not in ("major", "both", "none", "minor", ""):
                    self.problem(at, "is not right: grid is major, both or none")
                self.options[key] = (at, value)
            elif key == "declare function":
                self._declare(at, value)
            elif key == "title":
                self.problem(at, "is not supported: title. Use the caption in the note.")
            elif key not in _IGNORED:
                self.problem(at, f"is not supported: {key[:40]}")

    def _declare(self, at: int, value: str) -> None:
        end = self._line_end(self.source.find(value, at) + len(value) if value else at)
        note = self.source[self.source.rfind("\n", 0, end) + 1 : end].rpartition("%")
        ends = _RANGE.search(note[2]) if note[1] else None
        if value.startswith("{") and value.endswith("}"):
            value = value[1:-1]
        for part in filter(None, (p.strip() for p in value.split(";"))):
            name, equals, number = (p.strip() for p in part.partition("="))
            if not equals or not re.fullmatch(r"[A-Za-z]\w*", name):
                self.problem(at, "is not supported: only numbers, such as a=2;, can be declared")
                continue
            try:
                tree = parse(number, pgf=True)
                text = f"{_app_name(name)} = {to_text(_app_names(tree))}"
            except ExprError as error:
                self.problem(at, f"is not right: {error}")
                continue
            line = GraphLine(text)
            if ends is not None and float(ends[1]) < float(ends[2]):
                line = replace(line, low=float(ends[1]), high=float(ends[2]))
            self.lines.append((at, line))

    def _addplot(self, start: int) -> None:
        if "axis" not in self.begun:
            raise _UnsupportedError(r"is not right: \addplot goes inside \begin{axis}")
        if self.source.startswith("+", self.at):
            self.at += 1
        self._spaces()
        look = GraphLine(colour="", text="")
        marks, domain = False, None
        if self.source.startswith("[", self.at):
            options_at = self.at + 1
            for at, key, value in _options(self.group("[", "]"), options_at):
                name = value if key in ("color", "draw") else key
                mixed = _MIXED.match(name)
                colour = mixed[1] if mixed else name
                if colour in _FROM_TEX:
                    look = replace(look, colour=_FROM_TEX[colour])
                elif key in ("dashed", "dotted", "solid"):
                    look = replace(look, style=LineStyle(key))
                elif key == "only marks":
                    marks = True
                elif key == "mark":
                    marks = marks or value != "none"
                elif key == "domain":
                    domain = value
                elif key in ("color", "draw") or colour in _OTHER_COLOURS:
                    self.problem(at, f"is not supported: {name[:40]}. {_USE_COLOURS}")
                elif key not in _IGNORED:
                    self.problem(at, f"is not supported: {key[:40]}")
        self._spaces()
        if self.source.startswith("coordinates", self.at):
            self.at += len("coordinates")
            self._spaces()
            text = self._coordinates(marks)
        elif self.source.startswith("{", self.at):
            text = self._expression(self.group("{", "}"), domain)
        elif self.source.startswith("(", self.at):
            raise _UnsupportedError("is not supported: a curve given by two expressions")
        else:
            word = self.source[self.at : self._line_end(self.at)].split() or ["nothing"]
            raise _UnsupportedError(rf"is not supported: \addplot with {word[0][:40]}")
        self.lines.append((start, replace(look, text=text)))
        self.skip()
        if self.source.startswith(";", self.at):
            self.at += 1
        elif self.source.startswith("node", self.at):
            raise _UnsupportedError("is not supported: node puts text on the plane.")
        else:
            raise _UnsupportedError("is not right: it needs a ; at the end")

    def _coordinates(self, marks: bool) -> str:
        if not self.source.startswith("{", self.at):
            raise _UnsupportedError("is not right: coordinates go in curly brackets")
        inside = self.group("{", "}")
        if not marks:
            raise _UnsupportedError("is not supported: points joined by lines. Add only marks.")
        places = re.findall(r"\(([^()]*)\)", inside)
        if not places or re.sub(r"\([^()]*\)", "", inside).strip():
            raise _UnsupportedError("is not right: write coordinates as (1,2) (3,4)")
        points: list[str] = []
        for place in places:
            numbers = place.split(",")
            if len(numbers) != 2:
                raise _UnsupportedError("is not right: a point needs two numbers, such as (1,2)")
            try:
                values = [constant(parse(n, pgf=True)) for n in numbers]
            except ExprError as error:
                raise _UnsupportedError(f"is not right: {error}") from None
            points.append(f"({', '.join(number_text(v) for v in values)})")
        return ", ".join(points)

    def _expression(self, inside: str, domain: str | None) -> str:
        try:
            tree = _app_names(self._radians(parse(" ".join(inside.split()), pgf=True)))
        except ExprError as error:
            raise _UnsupportedError(f"is not right: {error}") from None
        if "y" in names(tree):
            raise _UnsupportedError("is not supported: y in a curve. Only x can be used.")
        text = f"y = {to_text(tree)}"
        if domain is None:
            return text
        ends = self._domain(domain)
        if ends is None:
            raise _UnsupportedError("is not right: write the domain as domain=0:4")
        return f"{text} {{{to_text(ends[0])} < x < {to_text(ends[1])}}}"

    def _domain(self, text: str) -> tuple[Expr, Expr] | None:
        parts = text.strip("{} ").split(":")
        if len(parts) != 2:
            return None
        try:
            low, high = (parse(p, pgf=True) for p in parts)
            return (low, high) if constant(low) < constant(high) else None
        except ExprError:
            return None

    def _radians(self, tree: Expr) -> Expr:
        """``tree`` with its angles in radians, whatever the axis has them in, and
        logarithms as the app has them."""
        half_turn = Num(180)

        def change(part: Expr) -> Expr:
            match part:
                case Bin("/", Call("ln", (arg,)), Call("ln", (Num() as base,))):
                    return Call("logb", (base, arg))
            if not isinstance(part, Call):
                return part
            if part.name == "log10":
                return Call("log", part.args)
            if part.name == "log2":
                return Call("logb", (Num(2), *part.args))
            inner = part.args[0]
            if part.name in TRIG and self.degrees:
                if isinstance(inner, Bin) and inner == _to_degrees(inner.left):
                    return Call(part.name, (inner.left,))
                return Call(part.name, (Bin("/", Bin("*", inner, Var("pi")), half_turn),))
            if part.name in INVERSE_TRIG and self.degrees:
                return _to_degrees(part)
            if part.name == "deg":
                return _to_degrees(inner)
            if part.name == "rad":
                return Bin("/", Bin("*", inner, Var("pi")), half_turn)
            return part

        return rebuilt(tree, change)

    # The graph

    def graph(self) -> Graph:
        numbers: dict[str, float] = {}
        for key in _NUMBER_OPTIONS:
            if key not in self.options:
                continue
            at, value = self.options[key]
            try:
                numbers[key] = constant(parse(value.strip("{} "), pgf=True))
            except ExprError:
                self.problem(at, f"is not right: {key} needs a number")
        start = View()
        view = View(
            numbers.get("xmin", start.x_min),
            numbers.get("xmax", start.x_max),
            numbers.get("ymin", start.y_min),
            numbers.get("ymax", start.y_max),
        )
        if not view.usable():
            key = "xmin" if view.x_min >= view.x_max else "ymin"
            at = self.options.get(key, self.options.get(f"{key[0]}max", (0, "")))[0]
            self.problem(at, f"is not right: {key} must be less than {key[0]}max")
            view = start
        self.lines.sort(key=lambda item: item[0])
        lines = [line for _, line in self.lines]
        if "domain" in self.options:
            at, value = self.options["domain"]
            ends = self._domain(value)
            if ends is None:
                self.problem(at, "is not right: write the domain as domain=0:4")
            elif constant(ends[0]) > view.x_min or constant(ends[1]) < view.x_max:
                lines = [_within(line, ends) for line in lines]
        if len(lines) > MAX_LINES:
            self.problem(len(self.source), f"is not supported: more than {MAX_LINES} lines")
        grid = self.options.get("grid", (0, "none"))[1]
        return _coloured(
            Graph(
                tuple(lines[:MAX_LINES]),
                view,
                _label_text(self.options.get("xlabel", (0, ""))[1]),
                _label_text(self.options.get("ylabel", (0, ""))[1]),
                grid != "none",
            )
        )


def _to_degrees(tree: Expr) -> Expr:
    return Bin("*", tree, Bin("/", Num(180), Var("pi")))


def _within(line: GraphLine, ends: tuple[Expr, Expr]) -> GraphLine:
    """A curve with no domain of its own, in the axis' domain."""
    said = read_line(line.text)
    if said.kind is not LineKind.CURVE or said.limits:
        return line
    return replace(line, text=f"{line.text} {{{to_text(ends[0])} < x < {to_text(ends[1])}}}")


def _coloured(graph: Graph) -> Graph:
    """Lines with no colour of their own get the next ones, as new lines do."""
    done = replace(graph, lines=())
    for line in graph.lines:
        given = line if line.colour else replace(line, colour=done.next_colour())
        done = replace(done, lines=(*done.lines, given))
    return done


def _app_name(name: str) -> str:
    """``a1`` as ``a_1``: a name of the app is one letter, with an index at most."""
    return name if len(name) == 1 or "_" in name else f"{name[0]}_{name[1:]}"


def _app_names(tree: Expr) -> Expr:
    def change(part: Expr) -> Expr:
        if isinstance(part, Var) and part.name != "pi":
            return Var(_app_name(part.name))
        return part

    return rebuilt(tree, change)


def _label_text(value: str) -> str:
    text = value.strip()
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1].strip()
    if re.fullmatch(r"\$\s*\w\s*\$", text):
        text = text.strip("$ ")
    return re.sub(r"\\([%#&_{}])", r"\1", text)[:MAX_LABEL]


def _options(text: str, start: int) -> list[tuple[int, str, str]]:
    """The options ``key=value`` of ``text`` with where each starts in the code."""
    found: list[tuple[int, str, str]] = []
    depth, begin, at = 0, 0, 0
    plain: list[str] = []

    def add() -> None:
        whole = "".join(plain)
        if whole.strip():
            key, _, value = whole.partition("=")
            lead = len(whole) - len(whole.lstrip())
            found.append((start + begin + lead, " ".join(key.split()), value.strip()))

    while at < len(text):
        char = text[at]
        if char == "%":
            end = text.find("\n", at)
            end = len(text) if end < 0 else end
            plain.append(" " * (end - at))
            at = end
            continue
        if char == "\\" and at + 1 < len(text):
            plain.append(text[at : at + 2])
            at += 2
            continue
        depth += (char == "{") - (char == "}")
        if char == "," and depth == 0:
            add()
            plain, begin = [], at + 1
        else:
            plain.append(char)
        at += 1
    add()
    return found


def from_tikz(source: str, before: Graph | None = None) -> Code:
    """The graph in ``source``, as far as it can be read, and what is wrong with the rest.
    A plot that ``before`` had too keeps the way it was typed there."""
    if len(source) > MAX_LENGTH:
        return Code(before or Graph(), (Problem(1, "is not supported: the code is too long"),))
    reader = _Reader(source.replace("\r\n", "\n"))
    reader.read()
    graph = reader.graph()
    reader.check(graph)
    problems = sorted(reader.problems, key=lambda p: p.line)
    if before is not None:
        graph = _as_typed(graph, before)
    return Code(graph, tuple(problems), tuple(sorted(reader.kept)))


def _as_typed(graph: Graph, before: Graph) -> Graph:
    """``graph`` with each line's text as it was in ``before``, where it says the same. The
    values, all at the start of the code, go back to their places between the lines."""
    waiting = list(range(len(before.lines)))
    lines: list[tuple[int | None, GraphLine]] = []  # with the index in ``before``
    values: list[tuple[int | None, GraphLine]] = []
    for line in graph.lines:
        same = next((i for i in waiting if _same(line, before.lines[i], graph.view)), None)
        if same is not None:
            waiting.remove(same)
            line = replace(line, text=before.lines[same].text)
        said = read_line(line.text)
        given = said.kind in _GIVEN
        if given and same is None:
            same = next((i for i in waiting if _gives(before.lines[i], said.name)), None)
            if same is not None:
                waiting.remove(same)
        if given and same is not None:
            line = replace(line, colour=before.lines[same].colour)
        (values if given else lines).append((same, line))
    for index, line in values:
        at = 0
        if index is not None:
            for place, (other, _) in enumerate(lines, start=1):
                if other is not None and other < index:
                    at = place
        lines.insert(at, (index, line))
    return replace(graph, lines=tuple(line for _, line in lines))


def _gives(line: GraphLine, name: str) -> bool:
    said = read_line(line.text)
    return said.kind in _GIVEN and said.name == name


def _same(new: GraphLine, old: GraphLine, view: View) -> bool:
    if new.text == old.text:
        return True
    said, was = read_line(new.text), read_line(old.text)
    if said.kind is not was.kind or was.kind is LineKind.ERROR:
        return False
    if said.kind in _GIVEN:
        return said.name == was.name and said.tree == was.tree
    one, other = _plot(replace(new, hidden=False), said, view), None
    if one is not None:
        look = replace(old, colour=new.colour, style=new.style, hidden=False)
        other = _plot(look, was, view)
    return one is not None and one == other


# Changing the limits alone

_LIMITS: Final = re.compile(r"\b(xmin|xmax|ymin|ymax)(\s*=\s*)([^,\]\n%]+)")
_AXIS_DOMAIN: Final = re.compile(r"\bdomain(\s*=\s*)([^,\]\n%]+)")
_AXIS: Final = re.compile(r"\\begin\s*\{axis\}\s*(\[)?")


def with_view(source: str, old: View, new: View) -> str:
    """``source`` with the limits of ``new`` in it, for a pan or a zoom while the code
    shows: only the numbers change, the rest stays as typed."""
    axis = _AXIS.search(source)
    if axis is None:
        return source
    end = source.find(r"\addplot", axis.end())
    head, tail = (source[:end], source[end:]) if end >= 0 else (source, "")
    values = {
        "xmin": number_text(new.x_min),
        "xmax": number_text(new.x_max),
        "ymin": number_text(new.y_min),
        "ymax": number_text(new.y_max),
    }
    there: set[str] = set()

    def limit(match: re.Match[str]) -> str:
        there.add(match[1])
        return f"{match[1]}{match[2]}{values[match[1]]}"

    head = _LIMITS.sub(limit, head)

    def domain(match: re.Match[str]) -> str:
        if match[2].strip() != _domain(old.x_min, old.x_max):
            return match[0]
        return f"domain{match[1]}{_domain(new.x_min, new.x_max)}"

    head = _AXIS_DOMAIN.sub(domain, head)
    missing = ", ".join(f"{key}={values[key]}" for key in _NUMBER_OPTIONS if key not in there)
    if missing:
        place = _AXIS.search(head)
        assert place is not None
        added = f"{missing}, " if place[1] else f"[{missing}]"
        head = head[: place.end()] + added + head[place.end() :]
    return head + tail
