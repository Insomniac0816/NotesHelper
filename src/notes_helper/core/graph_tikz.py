r"""A graph as pgfplots code, and back (task 8.10). No Qt, and no TeX: we read it ourselves.

``to_tikz`` writes a graph so that it also compiles in a real LaTeX document (with
``\usepackage{pgfplots}``). ``from_tikz`` reads the same small subset back:

- ``\begin{tikzpicture}``, ``\begin{axis}[...]`` and their ends; ``\addplot[...] {...};``,
  ``\addplot[...] coordinates {(1,2) (3,4)};``
- axis options: ``xmin xmax ymin ymax domain xlabel ylabel grid declare function``
  ``trig format plots`` and some that only change how LaTeX draws it (``samples``,
  ``restrict y to domain*`` ...)
- plot options: a colour, ``dashed``, ``dotted``, ``domain``, ``only marks``, ``name path``
- a shade (task 9.23): ``\addplot[draw=none, fill=blue] {x^2} \closedcycle;`` for the area
  to the x-axis, ``\addplot[fill=blue] fill between[of=A and B];`` for the one between two
  named plots, each with the number to show in a comment after it: ``% Area``
- a line of best fit (task 9.24): ``\addplot[blue] {1.97*x + 0.15};`` right after its points,
  with the comment ``% best fit, label: equation and r^2`` after it. It is worked out again
  from the points, so what the plot says is only for LaTeX
- a region (task 10.3): a plot and the same plot closed along the bottom or the top of the
  axis, see ``graph_region_tikz``
- a curve of best fit (task 10.4): the same, with ``% best fit: quadratic, label: ...``
- a normal curve: ``normal(x,0,1)``, declared as a function on the axis
- another distribution (task 10.4): what pgfplots draws is worked out, as ``ybar interval``
  with a coordinate for each bar or as a formula with numbers, and the comment after it says
  what it is: ``% distribution: y = binomial(n, p)``. Back in the app that is what counts

Anything else is not dropped silently: ``Problem`` names the line and what is wrong with it.
The lines pgfplots cannot draw, such as ``x^2 + y^2 = 4``, are written as comments
(``% line: x^2 + y^2 = 4 (yellow, dashed)``) and read back, so switching between Lines and
LaTeX never loses one. So is the shade of such a line: ``% shade: A to B (Area)``.

Angles (task 10.8) are in the unit ``trig format plots`` says, ``rad`` or ``deg``. Without it
they are in degrees, as pgfplots has them, if there is a sin or the like; where each of them
has ``deg(...)`` in it, they are in radians. The complex plane (task 10.9) is in
``graph_complex_tikz``. An axis with multiples of pi or degrees on it has
them as ``xtick`` with ``xticklabels``, or as ``xtick distance`` with ``xticklabel``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core import graph_stats
from notes_helper.core.graph import (
    COLOURS,
    MAX_LABEL,
    MAX_LINES,
    SLIDER_HIGH,
    SLIDER_LOW,
    FitCurve,
    FitLabel,
    Graph,
    GraphLine,
    GraphRead,
    Limit,
    LineKind,
    LineStyle,
    Read,
    Shade,
    ShadeValue,
    View,
    fit_of,
    read_graph,
    read_line,
    read_lines,
    value_fault,
)
from notes_helper.core.graph_angles import angle_label, angle_ticks, degrees_apart
from notes_helper.core.graph_chance import Bar, all_bars, chance
from notes_helper.core.graph_complex import POINT, UNIT
from notes_helper.core.graph_complex_tikz import AFTER, ARROWS, EXTRA, IS_PLANE, PLANE, POLAR
from notes_helper.core.graph_complex_tikz import drawn as plane_line
from notes_helper.core.graph_expr import (
    DEGREE,
    INVERSE_TRIG,
    NORMAL,
    TRIG,
    Bin,
    Call,
    Expr,
    ExprError,
    Num,
    Var,
    constant,
    distributions,
    in_degrees,
    names,
    normals,
    number_text,
    parse,
    pgf_function,
    pgf_name,
    rebuilt,
    to_pgf,
    to_text,
)
from notes_helper.core.graph_region import shown
from notes_helper.core.graph_region_tikz import (
    BESIDE,
    CLOSED,
    EDGE,
    FLAGS,
    WORKED_OUT,
    RegionRead,
    edge_text,
    flags,
    merged,
    together,
    values_in,
    written,
)

MAX_LENGTH: Final = 100_000
SAMPLES: Final = 201  # pgfplots takes 25 on its own, which shows as corners
AXIS_PIXELS: Final = 350.0  # of the app's, for as many numbers as fit on an axis of pgfplots
FAR: Final = 10  # how many views past its edges a place is held: see ``_far``
FARTHEST: Final = 9e6  # and never past this: TeX fails from about 1e7

# White is the note's own ink: black on paper.
_TO_TEX: Final = {"blue": "blue", "green": "green", "yellow": "yellow", "red": "red"}
_TO_TEX["white"] = "black"
_FROM_TEX: Final = {tex: colour for colour, tex in _TO_TEX.items()} | {"white": "white"}
_MIXED: Final = re.compile(r"^([a-z]+)!\S+$")  # green!60!black


SHADE_OPACITY: Final = 0.25
BAR_OPACITY: Final = 0.3
CHOSEN_OPACITY: Final = 0.5  # the bars in a part, and
OUTSIDE_OPACITY: Final = 0.07  # the others then
FILL_BETWEEN: Final = r"% needs \usepgfplotslibrary{fillbetween}"
_AXIS_NAME: Final = "x-axis"
_WORDS: Final = {ShadeValue.INTEGRAL: "Integral", ShadeValue.AREA: "Area"}
_NO_LABEL: Final = " (no label)"
_FIT_WORDS: Final = {
    FitLabel.NONE: "none",
    FitLabel.EQUATION: "equation",
    FitLabel.R_SQUARED: "equation and r^2",
}
# Brackets around the square: pgfplots has its own idea of a minus before a power.
_NORMAL_DECLARED: Final = rf"{NORMAL}(\x,\m,\s)=1/(\s*sqrt(2*pi))*exp(-(((\x-\m)/\s)^2)/2);"

_PLOTTED: Final = (LineKind.CURVE, LineKind.BARS)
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
    graph = graph.as_drawn()
    view = graph.view
    declared: list[str] = []
    ranges: list[str] = []
    body: list[str] = []
    named = _path_names(graph, read.lines)
    plotted: set[int] = set()
    filled: set[int] = set()
    if (kept := flags(graph)) is not None:
        body.append(kept)
    if graph.complex:
        body.insert(0, PLANE)
    undeclared = _undeclared(read)
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if said.argand is not None or said.uses() & undeclared:
            colour = _TO_TEX[line.colour]
            plot = None if index in named else plane_line(line, said, graph, colour)
            body.append(plot or _comment(line, named.get(index, "")))
            continue
        plain = all(map(_plain_name, (said.name, *said.uses())))
        if said.kind in _GIVEN and said.tree is not None and plain:
            declared.append(f"{pgf_name(said.name)}={to_pgf(said.tree)};")
            ends = f" % {number_text(line.low)} to {number_text(line.high)}"
            ranges.append(ends if said.kind is LineKind.SLIDER else "")
            continue
        if said.kind is LineKind.EMPTY:
            continue
        if said.kind is LineKind.REGION:
            # One with a shade that waits for it to be a curve again needs a name: a comment.
            region = None if index in named else _region(line, said, graph, read)
            if region is not None:
                filled.add(index)
            body.append(region or _comment(line, named.get(index, "")))
            continue
        name = named.get(index, "")
        if said.kind in _PLOTTED and said.tree is not None and distributions(said.tree):
            plot = _distribution(line, said, graph, read, name)
        else:
            plot = _plot(line, said, view, name)
        if plot is not None:
            plotted.add(index)
        body.append(plot or _comment(line, named.get(index, "")))
        if plot is not None and line.fit is not None and said.kind is LineKind.POINTS:
            body.append(_best_fit(line, said, line.fit))
    if filled and filled == set(shown(graph, read)):
        body += together(graph, read, FAR)
    for index, line in enumerate(graph.lines):
        if line.shade is None or read.lines[index].kind is LineKind.EMPTY:
            continue
        if read.lines[index].distribution is not None:
            body.append(_shade_comment(graph, read.lines, named, index))  # it waits
            continue
        to = line.shade.to
        if index not in plotted or read.lines[index].kind is not LineKind.CURVE:
            body.append(_shade_comment(graph, read.lines, named, index))
        elif to is None:
            drawn_as = _worked_out(read.lines[index], read.values)
            body.append(_shade_to_axis(line, drawn_as, line.shade))
        elif to in plotted and read.lines[to].kind is LineKind.CURVE:
            body.append(_shade_between(line, line.shade, named[index], named[to], read, index))
        else:
            body.append(_shade_comment(graph, read.lines, named, index))
    if any("name path=" in row for row in body):
        body.insert(0, FILL_BETWEEN)
    options = [
        f"  xmin={number_text(view.x_min)}, xmax={number_text(view.x_max)},"
        f" ymin={number_text(view.y_min)}, ymax={number_text(view.y_max)},",
        f"  xlabel={_label(graph.x_label)}, ylabel={_label(graph.y_label)},",
        f"  axis lines=middle,{' grid=major,' if graph.grid else ''}"
        f"{'\n  axis equal image,' if view.equal else ''}",
        f"  domain={_domain(view.x_min, view.x_max)}, samples={SAMPLES},",
        f"  restrict x to domain*={_far(view.x_min, view.x_max)},"
        f" restrict y to domain*={_far(view.y_min, view.y_max)},",
        f"  trig format plots={'deg' if graph.degrees else 'rad'},",
    ]
    for axis, on in (("x", graph.x_angle), ("y", graph.y_angle)):
        if on:
            options.append(_angles_on(axis, view, graph.degrees))
    drawn = [read.lines[i] for i in plotted]
    declaring = [s for s in read.lines if s.kind in _GIVEN and s.argand is None]
    trees = [said.tree for said in (*drawn, *declaring) if said.tree is not None]
    trees += [tree for index in filled for tree in values_in(read.lines[index])]
    if any(map(normals, trees)):
        options.append(f"  declare function={{{_NORMAL_DECLARED}}},")
    for function, ends in zip(declared, ranges, strict=True):
        options.append(f"  declare function={{{function}}},{ends}")
    rows = [r"\begin{tikzpicture}", r"\begin{axis}[", *options, "]", *body]
    return "\n".join([*rows, r"\end{axis}", r"\end{tikzpicture}"])


def _undeclared(read: GraphRead) -> frozenset[str]:
    """The values worked out from complex numbers, which pgfplots has not, such as |w|."""
    given = [said for said in read.lines if said.kind in _GIVEN]
    found = {said.name for said in given if said.argand is not None}
    while more := {said.name for said in given if said.uses() & found} - found:
        found |= more
    return frozenset(found)


def _domain(low: float, high: float) -> str:
    return f"{number_text(low)}:{number_text(high)}"


def _far(low: float, high: float) -> str:
    r"""Where pgfplots holds the places outside the view (task 9.27). It works out where each
    one goes on paper, also those it then clips, and TeX has no length over 16384pt: a curve
    that runs off (``e^x``, ``1/x``) or a point far away stopped at ``\end{axis}`` with
    "Dimension too large". Held this far out, a steep line looks the same in the view."""
    past = FAR * (high - low)
    return _domain(max(low - past, -FARTHEST), min(high + past, FARTHEST))


def _angles_on(axis: str, view: View, degrees: bool) -> str:
    """The numbers of an axis of angles: every 90 degrees, or a list of multiples of pi."""
    low, high = (view.x_min, view.x_max) if axis == "x" else (view.y_min, view.y_max)
    if degrees:
        apart = number_text(degrees_apart(low, high, AXIS_PIXELS))
        label = r"{$\pgfmathprintnumber{\tick}^\circ$}"
        return f"  {axis}tick distance={apart}, {axis}ticklabel={label},"
    places = angle_ticks(low, high, AXIS_PIXELS, degrees=False).numbers
    names = (angle_label(place, degrees=False).replace("\u03c0", r"\pi") for place in places)
    at = ", ".join(number_text(round(place, 6)) for place in places)
    return f"  {axis}tick={{{at}}},\n  {axis}ticklabels={{{', '.join(f'${n}$' for n in names)}}},"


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


def _path_names(graph: Graph, reads: tuple[Read, ...]) -> dict[int, str]:
    """A name for each line a shade has to speak of: A, B, C and so on."""
    wanted: set[int] = set()
    for index, line in enumerate(graph.lines):
        if line.shade is None:
            continue
        if reads[index].distribution is not None:
            wanted.add(index)
        if line.shade.to is not None:
            wanted |= {index, line.shade.to}
        elif line.hidden or _plot(line, reads[index], graph.view) is None:
            wanted.add(index)
    wanted -= {i for i in wanted if reads[i].kind in _GIVEN}
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return {
        index: letters[n % 26] + (str(n // 26) if n >= 26 else "")
        for n, index in enumerate(sorted(wanted))
    }


def _number_note(shade: Shade) -> str:
    return f" % {_WORDS[shade.value]}" if shade.value in _WORDS else ""


def _fill(line: GraphLine) -> str:
    return f"draw=none, fill={_TO_TEX[line.colour]}"


def _shade_to_axis(line: GraphLine, said: Read, shade: Shade) -> str:
    assert said.tree is not None
    ends = f", domain={_ends(said)}" if said.limits else ""
    return (
        f"\\addplot[{_fill(line)},\n  fill opacity={SHADE_OPACITY}{ends}]\n"
        f"  {{{to_pgf(said.tree)}}} \\closedcycle;{_number_note(shade)}"
    )


def _shade_between(
    line: GraphLine, shade: Shade, name: str, other: str, read: GraphRead, index: int
) -> str:
    assert shade.to is not None
    ends = [_two_ends(read.lines[i]) for i in (index, shade.to) if read.lines[i].limits]
    pairs = [pair for pair in ends if pair is not None]
    clip = ""
    if pairs:
        low, high = pairs[0]
        for one, two in pairs[1:]:
            low = low if one == low else f"max({low},{one})"
            high = high if two == high else f"min({high},{two})"
        clip = f",\n  soft clip={{domain={low}:{high}}}"
    return (
        f"\\addplot[{_fill(line)}, fill opacity={SHADE_OPACITY}]\n"
        f"  fill between[of={name} and {other}{clip}];{_number_note(shade)}"
    )


def _shade_comment(graph: Graph, reads: tuple[Read, ...], named: dict[int, str], index: int) -> str:
    """A shade pgfplots cannot draw, or that waits for its line to be a curve again."""

    def name(at: int) -> str:
        return named[at] if at in named else f"value {reads[at].name}"

    shade = graph.lines[index].shade
    assert shade is not None
    to = _AXIS_NAME if shade.to is None else name(shade.to)
    word = f" ({_WORDS[shade.value]})" if shade.value in _WORDS else ""
    return f"% shade: {name(index)} to {to}{word}"


def _plot(line: GraphLine, said: Read, view: View, name: str = "") -> str | None:
    r"""The line as an ``\addplot``; None if pgfplots has no way to draw it. ``name``: of
    its path, for a shade."""
    if line.hidden or not all(_plain_name(name) for name in said.uses()):
        return None
    if said.argand is not None:  # what it says now is not what was typed
        return None
    look = [*([f"name path={name}"] if name else []), *_look(line)]
    if said.kind is LineKind.POINTS:
        if line.fit is not None:  # the style is its line's
            look = [*([f"name path={name}"] if name else []), _TO_TEX[line.colour]]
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


def _region(line: GraphLine, said: Read, graph: Graph, read: GraphRead | None) -> str | None:
    """A region as code; None if pgfplots has no way to fill it."""
    if line.hidden or not all(map(_plain_name, said.uses())):
        return None
    if said.region is not None and any(map(distributions, said.region.parts)):
        return None
    domain = _ends(said) if said.limits else ""
    return written(line, said, _TO_TEX[line.colour], domain, graph, read)


def _best_fit(line: GraphLine, said: Read, label: FitLabel) -> str:
    """The line or curve of best fit after its points; only the comment if there is none."""
    kind = "" if line.fit_curve is FitCurve.LINE else f": {line.fit_curve.value}"
    note = f"  % best fit{kind}, label: {_FIT_WORDS[label]}"
    fit = fit_of(line, said, {})
    if fit is None or not fit.ok:
        return f"{note}, {line.style.value}" if line.style is not LineStyle.SOLID else note
    slope, start = _exact(fit.slope), _exact(fit.start)
    start = f"- {start[1:]}" if start.startswith("-") else f"+ {start}"
    formula = f"{slope}*x {start}"
    if line.fit_curve is FitCurve.EXPONENTIAL:
        formula = f"exp({formula})"
    elif line.fit_curve is FitCurve.QUADRATIC:
        slope = f"- {slope[1:]}" if slope.startswith("-") else f"+ {slope}"
        formula = f"{_exact(fit.square)}*x^2 {slope}*x {start}"
    return rf"\addplot[{', '.join(_look(line))}] {{{formula}}};" + f"\n{note}"


# Distributions: pgfplots knows none, and gets them worked out for the sliders as they are

BAR_WIDTH: Final = 0.8  # of the space each bar has
LEAST_BAR: Final = 1e-6  # of the highest: a bar lower than this is left out


def _heights_formula(name: str, v: float) -> str:
    """The curve of ``tdist(v)`` or ``chi2(v)``, with numbers that TeX can work with: what
    gamma functions come to for a large v is far outside them, the top of the curve is not."""
    if name == graph_stats.T:
        top, power = number_text(graph_stats.t_top(v)), number_text((v + 1) / 2)
        return f"{top}*exp(-{power}*ln(1 + x^2/{number_text(v)}))"
    place, height = graph_stats.chi2_top(v)
    top, power = number_text(height), number_text(abs(v / 2 - 1))
    if v == 2:
        return f"{top}*exp(-x/2)"
    if v < 2:
        return f"{top}*exp(-{power}*ln(x) - x/2)"
    middle = number_text(place)
    return f"{top}*exp({power}*(ln(x/{middle}) - x/{middle} + 1))"


def _worked_out(said: Read, values: Mapping[str, float]) -> Read:
    """A curve with the formula of each distribution in place of its name."""
    if said.tree is None or not distributions(said.tree):
        return said

    def change(part: Expr) -> Expr:
        if isinstance(part, Call) and part.name in graph_stats.CURVES:
            return parse(_heights_formula(part.name, constant(part.args[1], values)), pgf=True)
        return part

    return replace(said, tree=rebuilt(said.tree, change))


def _distribution(
    line: GraphLine, said: Read, graph: Graph, read: GraphRead, name: str
) -> str | None:
    """The plot of a line with a distribution, and the comment that says what it is; None if
    there is nothing to draw, or no way to."""
    if line.hidden or value_fault(said, read.values):
        return None
    note = f"  % distribution{'' if line.number else _NO_LABEL}: {line.text.strip()}"
    if said.kind is LineKind.BARS:
        plots = _bar_plots(line, all_bars(line, said, read.values), graph.view, name)
        return f"{plots}\n{note}" if plots else None  # none: all of them are far away
    drawn = _worked_out(said.whole(), read.values)
    starts = any(one == graph_stats.CHI2 for one, _ in distributions(said.tree or Num(0)))
    if starts and not drawn.limits:  # it has no logarithm at 0, where it starts
        low = max(graph.view.x_min, graph.view.width / 1000)
        high = max(graph.view.x_max, low + graph.view.width)
        drawn = replace(drawn, limits=(Limit((Num(low), Var("x"), Num(high)), ("<", "<")),))
    plot = _plot(line, drawn, graph.view, name)
    if plot is None:
        return None
    part = chance(line, said, read.values)
    if part is not None and not part.reason:
        low = max(part.low, graph.view.x_min, graph.view.width / 1000 if starts else -math.inf)
        high = min(part.high, graph.view.x_max)
        if low < high:
            assert drawn.tree is not None
            plot += (
                f"\n\\addplot[{_fill(line)}, fill opacity={SHADE_OPACITY},"
                f" domain={_domain(low, high)}]\n  {{{to_pgf(drawn.tree)}}} \\closedcycle;"
            )
    return f"{plot}\n{note}"


def _bar_plots(line: GraphLine, bars: Sequence[Bar], view: View, name: str) -> str:
    """All the bars, and over them those in the part. ``name``: of their path."""
    path = f"name path={name}, " if name else ""
    colour = _TO_TEX[line.colour]
    top = max(bar.height for bar in bars)
    low, high = view.x_min - FAR * view.width, view.x_max + FAR * view.width
    seen = [b for b in bars if b.height >= LEAST_BAR * top and low < b.at < high]

    def plot(some: Sequence[Bar], opacity: float, path: str = "") -> str:
        places = [f"({number_text(b.at - 0.5)},{number_text(b.height)})" for b in some]
        # The last place is only where the last bar ends.
        places.append(f"({number_text(some[-1].at + 0.5)},0)")
        rows = [" ".join(places[i : i + 4]) for i in range(0, len(places), 4)]
        return (
            f"\\addplot[{path}{colour}, ybar interval, bar interval width={BAR_WIDTH},\n"
            f"  fill={colour}, fill opacity={opacity}] coordinates\n"
            f"  {{{'\n   '.join(rows)}}};"
        )

    chosen = [bar for bar in seen if bar.chosen]
    parted = any(bar.chosen is not None for bar in bars)
    plots = [plot(seen, OUTSIDE_OPACITY if parted else BAR_OPACITY, path)] if seen else []
    if chosen:
        plots.append(plot(chosen, CHOSEN_OPACITY))
    return "\n".join(plots)


def _exact(value: float) -> str:
    return "0" if abs(value) < 1e-15 else number_text(value)


def _place(x: Expr, y: Expr) -> str | None:
    """``(1,2)``; None for a point worked out from a slider: coordinates are numbers."""
    if names(x) | names(y):
        return None
    return f"({number_text(constant(x))},{number_text(constant(y))})"


def _ends(said: Read) -> str | None:
    """``{0 < x < 3}`` as ``0:3``; None for any other limit."""
    pair = _two_ends(said)
    return None if pair is None else f"{pair[0]}:{pair[1]}"


def _two_ends(said: Read) -> tuple[str, str] | None:
    if len(said.limits) != 1 or len(said.limits[0].parts) != 3:
        return None
    limit = said.limits[0]
    low, middle, high = limit.parts
    if middle != Var("x") or (names(low) | names(high)) & {"x", "y"}:
        return None
    if {sign[0] for sign in limit.signs} == {">"}:
        low, high = high, low
    elif {sign[0] for sign in limit.signs} != {"<"}:
        return None
    return to_pgf(low), to_pgf(high)


def _comment(line: GraphLine, name: str = "") -> str:
    look = [line.colour]
    if line.style is not LineStyle.SOLID:
        look.append(line.style.value)
    if line.hidden:
        look.append("hidden")
    if (line.low, line.high) != (SLIDER_LOW, SLIDER_HIGH):
        look.append(f"{number_text(line.low)} to {number_text(line.high)}")
    if line.fit is not None:
        look.append(f"best fit: {_FIT_WORDS[line.fit]}")
        if line.fit_curve is not FitCurve.LINE:
            look.append(f"curve: {line.fit_curve.value}")
    if not line.number:
        look.append(_NO_LABEL.strip(" ()"))
    if line.polar:
        look.append(POLAR)
    if name:
        look.append(f"path {name}")
    return f"% line: {line.text.strip()} ({', '.join(look)})"


# Reading

_DISTRIBUTION: Final = re.compile(r"^%\s*distribution\s*(\(no label\))?\s*:\s*(.*?)\s*$")
_KEPT: Final = re.compile(r"^%\s*line:\s*(.*?)\s*(?:\(([^()]*)\))?\s*$")
_KEPT_SHADE: Final = re.compile(r"^%\s*shade:\s*(.+?)\s+to\s+(.+?)\s*(?:\((\w+)\))?\s*$")
_BEST_FIT: Final = re.compile(
    r"^%\s*best fit(?::\s*(line|quadratic|exponential))?(?:,\s*label:\s*([^,]*?))?\s*"
    r"(?:,\s*(dashed|dotted|solid))?\s*$"
)
_DECLARED: Final = re.compile(NORMAL + r"\s*\(\s*(\\\w+)\s*,\s*(\\\w+)\s*,\s*(\\\w+)\s*\)\s*=(.*)")
_BETWEEN: Final = re.compile(r"fill\s+between\b")
_OF: Final = re.compile(r"(.+?)\s+and\s+(.+)")
_WORD_AFTER: Final = re.compile(r"[ \t]*%\s*(\w+)\s*$")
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
        "restrict x to domain",
        "restrict x to domain*",
        "restrict y to domain",
        "restrict y to domain*",
        "enlargelimits",
        "clip",
        "xtick",
        "ytick",
        "xtick distance",
        "ytick distance",
        "ticks",
        "tick align",
        "xlabel style",
        "ylabel style",
        "every axis plot",
        "line cap",
        "bar interval width",
        "bar interval shift",
        "samples at",
    }
)
# Labels that make an axis one of angles: $-3\pi/2$ or \frac{\pi}{2}, and 90^\circ.
_PI_LABEL: Final = re.compile(
    r"\$?\s*-?\s*(?:\\[td]?frac\s*\{[\d.]*\s*(?:\\pi)?\}\s*\{\d+\}|[\d.]*\s*(?:\\pi)?(?:/\d+)?)\s*\$?"
)
_TICK_LABELS: Final = ("xticklabel", "yticklabel", "xticklabels", "yticklabels")
_TRIG_KEY: Final = re.compile(r"\btrig format plots\s*=\s*(\w+)")
_TRIG_NAMES: Final = "|".join(map(pgf_function, sorted({*TRIG, *INVERSE_TRIG})))
_TRIG_CALL: Final = re.compile(rf"(\brad\s*\(\s*)?(?<![\\A-Za-z])({_TRIG_NAMES})\s*\(")
_OTHER_COLOURS: Final = ("cyan", "magenta", "orange", "purple", "violet", "brown", "gray", "pink")
_USE_COLOURS: Final = "Use blue, green, yellow, red or black."
_NOT_DRAWN: Final = {
    "addplot3": r"is not supported: \addplot3 draws in 3D.",
    "node": r"is not supported: \node puts text on the plane.",
    "draw": r"is not supported: \draw. Use \addplot.",
    "fill": r"is not supported: \fill. Use \addplot with \closedcycle or fill between.",
    "legend": r"is not supported: \legend. Colours tell the lines apart.",
    "addlegendentry": r"is not supported: \addlegendentry. Colours tell the lines apart.",
    "foreach": r"is not supported: \foreach. Write each line out.",
    "pgfplotsset": r"is not supported: \pgfplotsset.",
}


class _UnsupportedError(Exception):
    """The message of a ``Problem``: "is not supported: ..." or "is not right: ..."."""


@dataclass(frozen=True)
class _ShadeRead:
    """A shade as the code has it, at ``at``. ``who`` and ``to``: the name of a path, or
    ``value a``; ``to`` is None for the x-axis. ``plot``: what ``\\closedcycle`` is after,
    in place of a name. ``colour``: of its fill, "" for none given."""

    at: int
    who: str
    to: str | None
    value: ShadeValue
    colour: str = ""
    plot: str | None = None


def _value_of(word: str | None) -> ShadeValue:
    known = {name.lower(): value for value, name in _WORDS.items()}
    return known.get((word or "").lower(), ShadeValue.NONE)


def _label_of(words: str | None) -> FitLabel:
    known = {name: label for label, name in _FIT_WORDS.items()}
    return known.get(" ".join((words or "").split()), FitLabel.R_SQUARED)


def _has_angles(key: str, value: str) -> bool:
    """Whether the labels of an axis are angles."""
    value = value[1:-1] if value.startswith("{") and value.endswith("}") else value
    if not key.endswith("s"):
        return r"\circ" in value or r"\pi" in value
    labels = [one.strip() for one in value.split(",")]
    if r"\circ" in value:
        return True
    # Very close by, the multiples of pi give way to plain numbers, which we write as $0.1$.
    written = all(one.startswith("$") for one in labels) or r"\pi" in value
    return written and all(map(_PI_LABEL.fullmatch, labels))


def _in_degrees(source: str) -> bool:
    """Whether the graph in ``source`` has its angles in degrees: see the module notes."""
    source = re.sub(r"(?<!\\)%.*", "", source)
    if key := _TRIG_KEY.search(source):
        return key[1] != "rad"
    for call in _TRIG_CALL.finditer(source):
        depth, end = 1, call.end()
        while end < len(source) and depth:
            depth += (source[end] == "(") - (source[end] == ")")
            end += 1
        if not call[1] and not re.search(r"\bdeg\s*\(", source[call.end() : end]):
            return True
    return False


class _Reader:
    def __init__(self, source: str) -> None:
        self.source = source
        self.complex = bool(IS_PLANE.search(source))  # the graph is the complex plane
        self.at = 0
        self.problems: list[Problem] = []
        self.kept: list[int] = []
        self.comments: set[int] = set()  # where the lines kept as comments start
        self.lines: list[tuple[int, GraphLine]] = []  # with where each starts
        self.paths: dict[str, int] = {}  # the names of lines, with where each starts
        self.shades: list[_ShadeRead] = []
        self.regions: list[RegionRead] = []
        self.bars: list[int] = []  # where plots with bars start, until a comment names them
        self.worked_out: dict[int, str] = {}  # what plots of distributions said themselves
        self.unwanted = self.corners = False
        self.options: dict[str, tuple[int, str]] = {}
        self.ranges: list[tuple[int, float, float]] = []
        self.degrees = _in_degrees(source)  # the graph's angles, and
        self.plots_in_degrees = True  # pgfplots' own
        if key := _TRIG_KEY.search(re.sub(r"(?<!\\)%.*", "", source)):
            self.plots_in_degrees = key[1] != "rad"
        self.angles: set[str] = set()  # the axes with angles on them
        self.begun: list[str] = []
        self.had_axis = False

    def said(self, text: str) -> Read:
        """What a line of the graph says by itself."""
        return read_line(text, plane=self.complex)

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
        if "axis" not in self.begun:
            return
        if said := FLAGS.match(comment):
            self.unwanted = self.unwanted or "not wanted" in said[1]
            self.corners = self.corners or "corners" in said[1]
            return
        if shade := _KEPT_SHADE.match(comment):
            to = None if shade[2] == _AXIS_NAME else shade[2]
            self.shades.append(_ShadeRead(self.at, shade[1], to, _value_of(shade[3])))
            return
        if best := _BEST_FIT.match(comment):
            curve = FitCurve(best[1]) if best[1] else FitCurve.LINE
            self._read_best_fit(_label_of(best[2]), curve, best[3])
            return
        if named := _DISTRIBUTION.match(comment):
            self._read_distribution(named[2], named[1] is None)
            return
        match = _KEPT.match(comment)
        if match is None:
            return
        text, look = match[1], match[2] or ""
        line = GraphLine(text)
        known, name = False, ""
        for part in (p.strip() for p in look.split(",")):
            if part in COLOURS:
                line, known = replace(line, colour=part), True
            elif part in set(LineStyle):
                line, known = replace(line, style=LineStyle(part)), True
            elif part == "hidden":
                line, known = replace(line, hidden=True), True
            elif ends := _RANGE.fullmatch(part):
                line = replace(line, low=float(ends[1]), high=float(ends[2]))
            elif part.startswith("best fit"):
                line = replace(line, fit=_label_of(part.partition(":")[2]))
            elif part.startswith("curve: ") and part[7:] in set(FitCurve):
                line = replace(line, fit_curve=FitCurve(part[7:]))
            elif part == "no label":
                line = replace(line, number=False)
            elif part == POLAR:
                line = replace(line, polar=True)
            elif part.startswith("path "):
                name = part.removeprefix("path ").strip()
        if look and not known:  # the brackets are the line's own: (1, 2)
            line = replace(line, text=f"{text} ({look})".strip())
        if line.text:
            if self.said(line.text).drawn() and not line.hidden:
                self.kept.append(self.number(self.at))
            self.comments.add(self.at)
            if name:
                self.paths[name] = self.at
            self.lines.append((self.at, line))

    def _read_distribution(self, text: str, number: bool) -> None:
        """The plots before this comment are this distribution: what they say was worked out
        from it, and only their look counts."""
        tree = self.said(text).tree
        if tree is None or not distributions(tree):
            self.problem(self.at, "is not right: it names a distribution, as tdist(5)")
            return
        while self.shades and self.shades[-1].plot is not None:
            if self.lines and self.shades[-1].at < self.lines[-1][0]:
                break
            self.shades.pop()  # its part
        look: tuple[int, GraphLine] | None = None
        while self.lines and self.lines[-1][0] in self.bars:
            look = self.lines.pop()
            self.bars.remove(look[0])
        plain = self.lines and self.lines[-1][0] not in (*self.comments, *self.worked_out)
        if look is None and plain and self.said(self.lines[-1][1].text).kind is LineKind.CURVE:
            look = self.lines.pop()
            self.worked_out[look[0]] = look[1].text
        if look is None:
            self.problem(self.at, "is not right: a distribution comes right after its plot")
            return
        at, line = look
        self.lines.append((at, replace(line, text=text, number=number)))

    def _read_best_fit(self, label: FitLabel, curve: FitCurve, style: str | None) -> None:
        """The plot before this comment is the line of best fit of the points before it."""
        kinds = [self.said(line.text).kind for _, line in self.lines[-2:]]
        if not kinds or LineKind.POINTS not in (kinds[-1], kinds[0]):
            self.problem(self.at, "is not right: a best fit comes right after its points")
            return
        look = LineStyle(style) if style else None
        if kinds[-1] is not LineKind.POINTS:  # worked out from the points, not from here
            at, plot = self.lines.pop()
            self.paths = {name: place for name, place in self.paths.items() if place != at}
            look = look or plot.style
        at, points = self.lines[-1]
        look = look or points.style
        self.lines[-1] = at, replace(points, fit=label, fit_curve=curve, style=look)

    def check(self, graph: Graph) -> None:
        """Names without a value: seen only once everything is read."""
        read = read_graph(graph)
        for (at, _), line, said in zip(self.lines, graph.lines, read.lines, strict=False):
            if said.kind is not LineKind.ERROR:
                continue
            if at in self.comments:  # not drawn by the app either
                self.kept = [n for n in self.kept if n != self.number(at)]
                continue
            there = {*read.values, *((UNIT, POINT) if self.complex else ())}
            there |= {self.said(one.text).name for _, one in self.lines} if self.complex else set()
            missing = sorted(self.said(line.text).uses() - there)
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
        elif name == "draw" and (edge := EDGE.match(self.source, self.at)):
            self._upright(match.start(), edge)
        elif name == "fill" and (beside := BESIDE.match(self.source, self.at)):
            self._beside(match.start(), beside)
        elif name in ("usepackage", "documentclass", "centering", "usepgfplotslibrary"):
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
            elif key in _TICK_LABELS:
                if not _has_angles(key, value):
                    self.problem(at, f"is not supported: {key}, but for multiples of pi or degrees")
                    continue
                self.angles.add(key[0])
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
            if part.startswith(NORMAL):
                self._declare_normal(at, part)
                continue
            name, equals, number = (p.strip() for p in part.partition("="))
            if not equals or not re.fullmatch(r"[A-Za-z]\w*", name):
                self.problem(at, "is not supported: only numbers, such as a=2;, can be declared")
                continue
            try:
                tree = parse(number, pgf=True)
                text = f"{_app_name(name)} = {to_text(self._in_app(tree))}"
            except ExprError as error:
                self.problem(at, f"is not right: {error}")
                continue
            line = GraphLine(text)
            if ends is not None and float(ends[1]) < float(ends[2]):
                line = replace(line, low=float(ends[1]), high=float(ends[2]))
            self.lines.append((at, line))

    def _declare_normal(self, at: int, part: str) -> None:
        """The app has this function already: only the same formula may have its name."""

        def plain(text: str) -> str:
            match = _DECLARED.fullmatch(" ".join(text.split()).rstrip("; "))
            if match is None:
                return ""
            said = match[4].replace(" ", "")
            for name, place in zip(match.groups()[:3], ("1", "2", "3"), strict=True):
                said = re.sub(rf"{re.escape(name)}(?!\w)", f"#{place}", said)
            return said

        if plain(part) != plain(_NORMAL_DECLARED):
            self.problem(at, f"is not supported: another formula with the name {NORMAL}")

    def _look(self, options: str, at: int) -> tuple[GraphLine, str]:
        """The colour and the style in the options of a ``\\draw`` or a ``\\fill``, and the
        colour it fills with."""
        look, fill = GraphLine(colour=""), ""
        for place, key, value in _options(options, at):
            said = value if key in ("color", "draw") and value != "none" else key
            if said in _FROM_TEX:
                look = replace(look, colour=_FROM_TEX[said])
            elif key in ("dashed", "dotted", "solid"):
                look = replace(look, style=LineStyle(key))
            elif key == "fill":
                fill = self._fill_colour(place, value)
            elif key not in _IGNORED and key not in ("draw", "fill opacity", "opacity"):
                self.problem(place, f"is not supported: {key[:40]}")
        return look, fill or look.colour

    def _x(self, text: str) -> str:
        """The line ``x = 3`` at a place of the axis."""
        try:
            tree = self._in_app(parse(text.strip("{} "), pgf=True))
        except ExprError as error:
            raise _UnsupportedError(f"is not right: {error}") from None
        if names(tree) & {"x", "y"}:
            raise _UnsupportedError("is not supported: x or y in a place on the axis")
        return edge_text(tree)

    def _upright(self, start: int, edge: re.Match[str]) -> None:
        """A line as high as the axis: the edge of ``x >= 2``."""
        if "axis" not in self.begun:
            raise _UnsupportedError(r"is not right: \draw goes inside \begin{axis}")
        text = self._x(edge[2])
        if self._x(edge[3]) != text:
            raise _UnsupportedError("is not supported: a line between two places")
        look, _ = self._look(edge[1], edge.start(1))
        self.lines.append((start, replace(look, text=text)))
        self.at = edge.end()

    def _beside(self, start: int, fill: re.Match[str]) -> None:
        """What is filled beside one such line, or between two."""
        if "axis" not in self.begun:
            raise _UnsupportedError(r"is not right: \fill goes inside \begin{axis}")
        edges = [self._x(fill[2]), *([self._x(fill[4])] if fill[4] else [])]
        _, colour = self._look(fill[1], fill.start(1))
        self.regions.append(RegionRead(start, tuple(edges), int(fill[3] or 0), colour))
        self.at = fill.end()

    def _addplot(self, start: int) -> None:
        if "axis" not in self.begun:
            raise _UnsupportedError(r"is not right: \addplot goes inside \begin{axis}")
        if again := WORKED_OUT.match(self.source, start):  # from the regions, not from here
            self.at = again.end()
            return
        if self.complex and (again := EXTRA.match(self.source, start)):
            self.at = again.end()
            return
        if self.source.startswith("+", self.at):
            self.at += 1
        self._spaces()
        look = GraphLine(colour="", text="")
        marks, bars, arrow, domain = False, False, False, None
        name, fill, drawn = "", None, True
        seen_opacity: int | None = None
        if self.source.startswith("[", self.at):
            options_at = self.at + 1
            for at, key, value in _options(self.group("[", "]"), options_at):
                said = value if key in ("color", "draw") else key
                mixed = _MIXED.match(said)
                colour = mixed[1] if mixed else said
                if key == "draw" and value == "none":
                    drawn = False
                elif key == "fill":
                    fill = self._fill_colour(at, value)
                elif key in ("fill opacity", "opacity"):
                    seen_opacity = at if key == "opacity" else seen_opacity
                elif key == "name path":
                    name = value
                elif colour in _FROM_TEX:
                    look = replace(look, colour=_FROM_TEX[colour])
                elif key in ("dashed", "dotted", "solid"):
                    look = replace(look, style=LineStyle(key))
                elif key == "only marks":
                    marks = True
                elif key == "ybar interval":
                    bars = True
                elif key in ARROWS and self.complex:
                    arrow = True
                elif key == "mark":
                    marks = marks or value != "none"
                elif key == "domain":
                    domain = value
                elif key in ("color", "draw") or colour in _OTHER_COLOURS:
                    self.problem(at, f"is not supported: {said[:40]}. {_USE_COLOURS}")
                elif key not in _IGNORED:
                    self.problem(at, f"is not supported: {key[:40]}")
        self._spaces()
        if between := _BETWEEN.match(self.source, self.at):
            self.at = between.end()
            self._between(start, look.colour if fill is None else fill)
            return
        if self.complex and fill is None and self._in_plane(start, look, arrow, marks):
            return
        if seen_opacity is not None and fill is None:
            self.problem(seen_opacity, "is not supported: opacity")
        if self.source.startswith("coordinates", self.at):
            self.at += len("coordinates")
            self._spaces()
            text = "" if bars else self._coordinates(marks)
            if bars:
                self.group("{", "}")
                self.bars.append(start)
        elif self.source.startswith("{", self.at):
            text = self._expression(self.group("{", "}"), domain)
        elif self.source.startswith("(", self.at):
            raise _UnsupportedError("is not supported: a curve given by two expressions")
        else:
            word = self.source[self.at : self._line_end(self.at)].split() or ["nothing"]
            raise _UnsupportedError(rf"is not supported: \addplot with {word[0][:40]}")
        self.skip()
        if (region := CLOSED.match(self.source, self.at)) is not None:
            self.at = region.end()
            if fill is None:
                raise _UnsupportedError("is not right: a region needs a colour, such as fill=blue")
            if not self.source.startswith(";", self.at):
                raise _UnsupportedError("is not right: it needs a ; at the end")
            self.at += 1
            self.regions.append(RegionRead(start, (text,), int(region[1]), fill))
            return
        closed = self.source.startswith(r"\closedcycle", self.at)
        if closed:
            self.at += len(r"\closedcycle")
            self._spaces()
            if fill is None:
                raise _UnsupportedError("is not right: a shade needs a colour, such as fill=blue")
        elif fill is not None and not bars:
            raise _UnsupportedError(r"is not supported: fill without \closedcycle at the end")
        elif not drawn:
            raise _UnsupportedError("is not supported: draw=none without a fill")
        if not closed or drawn:
            self.lines.append((start, replace(look, text=text)))
            if name:
                self.paths[name] = start
        if self.source.startswith(";", self.at):
            self.at += 1
            if closed:
                value = self._value_after()
                shade = _ShadeRead(start, "", None, value, fill or "", text)
                self.shades.append(shade)
        elif self.source.startswith("node", self.at):
            raise _UnsupportedError("is not supported: node puts text on the plane.")
        else:
            raise _UnsupportedError("is not right: it needs a ; at the end")

    def _in_plane(self, start: int, look: GraphLine, arrow: bool, marks: bool) -> bool:
        """A plot of the complex plane: an arrow, a curve given by two expressions, or the
        roots of a number. What it is, is in the comment after it. False for another plot."""
        curve = self.source.startswith("(", self.at)
        if not (arrow or curve or marks):
            return False
        begin = self.at
        while self.at < len(self.source) and self.source[self.at] != ";":
            if self.source[self.at] == "{":
                self.group("{", "}")
            elif self.source[self.at] == "%":
                self.at = self._line_end(self.at)
            else:
                self.at += 1
        plot = self.source[begin : self.at]
        self.at += 1
        after = AFTER.match(self.source, self.at)
        text = after[1] if after else ""
        roots = self.said(text).kind is LineKind.EQUATION and POINT in text
        if not (arrow or curve or roots):  # points like any other
            self.at = begin
            return False
        if self.at > len(self.source):
            raise _UnsupportedError("is not right: it needs a ; at the end")
        if not text and arrow:
            text = self._tip(plot)
        elif not text:
            raise _UnsupportedError(
                "is not right: this curve needs a comment after it that says what it is,"
                " such as % |z| = 2"
            )
        polar = after is not None and after[2] is not None
        self.at = after.end() if after else self.at
        self.lines.append((start, replace(look, text=text, polar=polar)))
        return True

    def _tip(self, plot: str) -> str:
        """The number an arrow without a comment goes to."""
        places = re.search(r"\{([^{}]*)\}", plot)
        pairs = re.findall(r"\(([^(),]*),([^(),]*)\)", places[1]) if places else []
        try:
            if len(pairs) != 2 or any(constant(parse(one, pgf=True)) for one in pairs[0]):
                raise ExprError("")
            across, up = (constant(parse(one, pgf=True)) for one in pairs[1])
        except ExprError:
            raise _UnsupportedError(
                "is not right: an arrow goes from 0, as coordinates {(0,0) (3,4)}"
            ) from None
        sign = "-" if up < 0 else "+"
        return f"{number_text(across)} {sign} {number_text(abs(up))}i"

    def _fill_colour(self, at: int, value: str) -> str:
        mixed = _MIXED.match(value)
        colour = mixed[1] if mixed else value
        if colour not in _FROM_TEX:
            self.problem(at, f"is not supported: fill={value[:40]}. {_USE_COLOURS}")
            return ""
        return _FROM_TEX[colour]

    def _value_after(self) -> ShadeValue:
        """The number a shade shows, from the comment after its ``;``."""
        end = self._line_end(self.at)
        match = _WORD_AFTER.match(self.source[self.at : end])
        return _value_of(match[1]) if match else ShadeValue.NONE

    def _between(self, start: int, colour: str) -> None:
        self._spaces()
        if not self.source.startswith("[", self.at):
            raise _UnsupportedError("is not right: write fill between[of=A and B]")
        at = self.at + 1
        of: re.Match[str] | None = None
        for place, key, value in _options(self.group("[", "]"), at):
            if key == "of":
                of = _OF.fullmatch(value.strip("{} "))
            elif key != "soft clip":
                self.problem(place, f"is not supported: {key[:40]}")
        if of is None:
            raise _UnsupportedError("is not right: write fill between[of=A and B]")
        self.skip()
        if not self.source.startswith(";", self.at):
            raise _UnsupportedError("is not right: it needs a ; at the end")
        self.at += 1
        value = self._value_after()
        self.shades.append(_ShadeRead(start, of[1].strip(), of[2].strip(), value, colour))

    def _shaded(self, lines: list[tuple[int, GraphLine]]) -> list[GraphLine]:
        """``lines``, in their order, with the shades the code gives them."""
        done = [line for _, line in lines]
        reads = [self.said(line.text) for line in done]
        drawn_as = [self.said(self.worked_out.get(at, line.text)) for at, line in lines]
        places = {at: index for index, (at, _) in enumerate(lines)}

        def named(name: str) -> int:
            if name.startswith("value "):
                letter = name.removeprefix("value ").strip()
                for index, said in enumerate(reads):
                    if said.kind in _GIVEN and said.name == letter:
                        return index
            if (at := self.paths.get(name)) is None:
                raise _UnsupportedError(
                    f"is not right: no plot is named {name[:20]}. Add name path={name[:20]}"
                )
            return places[at]

        def of_plot(shade: _ShadeRead) -> int:
            assert shade.plot is not None
            wanted = self.said(shade.plot)
            same = [i for i, said in enumerate(drawn_as) if said == wanted and not done[i].hidden]
            free = [i for i in same if done[i].shade is None]
            alike = [i for i in free if done[i].colour in (shade.colour, "")]
            if not same:
                raise _UnsupportedError(
                    "is not right: it shades a curve that is not here. Leave out draw=none,"
                    " or give the curve its own \\addplot"
                )
            return (alike or free or same)[0]

        for shade in self.shades:
            try:
                who = named(shade.who) if shade.plot is None else of_plot(shade)
                to = None if shade.to is None else named(shade.to)
                its_own = done[who].colour == shade.colour or not shade.colour
                if to is not None and not its_own and done[to].colour == shade.colour:
                    who, to = to, who  # it is the other line's shade
                if to == who:
                    raise _UnsupportedError("is not right: a shade needs two different plots")
                if done[who].shade is not None:
                    raise _UnsupportedError("is not supported: two shades for one line")
                if not done[who].colour:
                    done[who] = replace(done[who], colour=shade.colour)
                elif shade.colour and done[who].colour != shade.colour:
                    tex = _TO_TEX[done[who].colour]
                    raise _UnsupportedError(
                        f"is not supported: a shade in another colour than its line. Use fill={tex}"
                    )
            except _UnsupportedError as wrong:
                self.problem(shade.at, str(wrong))
                continue
            done[who] = replace(done[who], shade=Shade(to, shade.value))
        return done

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
                trees = [self._in_app(parse(n, pgf=True)) for n in numbers]
                values = [constant(in_degrees(t) if self.degrees else t) for t in trees]
            except ExprError as error:
                raise _UnsupportedError(f"is not right: {error}") from None
            points.append(f"({', '.join(number_text(v) for v in values)})")
        return ", ".join(points)

    def _expression(self, inside: str, domain: str | None) -> str:
        try:
            tree = self._in_app(parse(" ".join(inside.split()), pgf=True))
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
            low, high = (self._in_app(parse(p, pgf=True)) for p in parts)
            letters = names(low) | names(high)
            if letters and "x" not in letters and "y" not in letters:
                return low, high  # a slider's: which end is less can change
            return (low, high) if constant(low) < constant(high) else None
        except ExprError:
            return None

    def _in_app(self, tree: Expr) -> Expr:
        """``tree`` with its angles in the unit of the graph, whatever pgfplots has them in,
        and names and logarithms as the app has them."""
        half_turn = Num(180)
        turned = self.plots_in_degrees and not self.degrees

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
            if part.name in TRIG and turned:
                if isinstance(inner, Bin) and inner == _to_degrees(inner.left):
                    return Call(part.name, (inner.left,))
                return Call(part.name, (Bin("/", Bin("*", inner, Var("pi")), half_turn),))
            if part.name in INVERSE_TRIG and turned:
                return _to_degrees(part)
            if part.name == "deg":
                return _to_degrees(inner)
            if part.name == "rad":
                if isinstance(inner, Bin) and inner == _to_degrees(inner.left):
                    return inner.left
                if not self.degrees and not names(inner):
                    return Call(DEGREE, (inner,))
                return Bin("/", Bin("*", inner, Var("pi")), half_turn)
            return part

        return _app_names(rebuilt(tree, change))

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
        for at in self.bars:
            self.problem(
                at, "is not right: a comment such as % distribution: y = poisson(4) goes after bars"
            )
        self.lines = [item for item in self.lines if item[0] not in self.bars]
        self.lines.sort(key=lambda item: item[0])
        self.lines = merged(self.lines, self.regions, self.unwanted, self.problem)
        lines = self._shaded(self.lines)
        if "domain" in self.options:
            at, value = self.options["domain"]
            ends = self._domain(value)
            if ends is None:
                self.problem(at, "is not right: write the domain as domain=0:4")
            elif any(names(end) for end in ends):
                self.problem(at, "is not supported: letters in the domain of the axis")
            elif constant(ends[0]) > view.x_min or constant(ends[1]) < view.x_max:
                lines = [_within(line, ends, self.said(line.text)) for line in lines]
        if len(lines) > MAX_LINES:
            self.problem(len(self.source), f"is not supported: more than {MAX_LINES} lines")
        grid = self.options.get("grid", (0, "none"))[1]
        return _coloured(
            Graph(
                tuple(lines),
                view,
                _label_text(self.options.get("xlabel", (0, ""))[1]),
                _label_text(self.options.get("ylabel", (0, ""))[1]),
                grid != "none",
                self.unwanted,
                self.corners,
                self.degrees,
                "x" in self.angles,
                "y" in self.angles,
                self.complex,
            ).arranged(range(min(len(lines), MAX_LINES)))
        )


def _to_degrees(tree: Expr) -> Expr:
    return Bin("*", tree, Bin("/", Num(180), Var("pi")))


def _within(line: GraphLine, ends: tuple[Expr, Expr], said: Read) -> GraphLine:
    """A curve with no domain of its own, in the axis' domain."""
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
    if before is not None and graph.complex and before.complex:
        # What does not show in the complex plane, and would again in x and y.
        graph = replace(graph, x_angle=before.x_angle, y_angle=before.y_angle)
        if graph.view == before.as_drawn().view:
            graph = replace(graph, view=before.view)
    return Code(graph, tuple(problems), tuple(sorted(reader.kept)))


def _as_typed(graph: Graph, before: Graph) -> Graph:
    """``graph`` with each line's text as it was in ``before``, where it says the same. The
    values, all at the start of the code, go back to their places between the lines."""
    waiting = list(range(len(before.lines)))
    # In the complex plane it takes all of the lines to know which of them are values.
    reads = list(read_graph(before).lines) if before.complex else read_lines(before)
    now_reads = read_graph(graph).lines if graph.complex else ()
    # Each with its index in ``before``, if it was there, and in ``graph``.
    lines: list[tuple[int | None, int]] = []
    values: list[tuple[int | None, int]] = []
    typed = list(graph.lines)
    for now, line in enumerate(graph.lines):
        same = next((i for i in waiting if _same(line, before.lines[i], reads[i], graph)), None)
        if same is not None:
            waiting.remove(same)
            line = replace(line, text=before.lines[same].text)
        said = now_reads[now] if graph.complex else read_line(line.text)
        if same is not None and said.kind is not LineKind.NUMBER:
            line = replace(line, polar=before.lines[same].polar)
        if said.kind is LineKind.REGION and same is not None and not line.hidden:
            # What a region does not use, and would again as a curve or as points.
            line = replace(before.lines[same], colour=line.colour, shade=line.shade, hidden=False)
        given = said.kind in _GIVEN
        if given and same is None:
            same = next((i for i in waiting if _gives(before.lines[i], said.name)), None)
            if same is not None:
                waiting.remove(same)
        if given and same is not None:
            line = replace(line, colour=before.lines[same].colour)
        typed[now] = line
        (values if given else lines).append((same, now))
    for index, now in values:
        at = 0
        if index is not None:
            for place, (other, _) in enumerate(lines, start=1):
                if other is not None and other < index:
                    at = place
        lines.insert(at, (index, now))
    return replace(graph, lines=tuple(typed)).arranged([now for _, now in lines])


def _gives(line: GraphLine, name: str) -> bool:
    said = read_line(line.text)
    return said.kind in _GIVEN and said.name == name


def _same(new: GraphLine, old: GraphLine, was: Read, graph: Graph) -> bool:
    """Whether ``new``, a line of ``graph``, is ``old``. ``was``: what ``old`` says in its."""
    if new.text == old.text or (graph.complex and new.text.split() == old.text.split()):
        return True
    if was.argand is not None:
        return False
    view = graph.view
    said = read_line(new.text, graph.degrees, graph.complex)
    if said.kind in _GIVEN and was.kind in _GIVEN:
        assert said.tree is not None and was.tree is not None
        # As code: a = 30° is no slider, and in degrees it is written as a = 30.
        return said.name == was.name and to_pgf(said.tree) == to_pgf(was.tree)
    if said.kind is not was.kind or was.kind is LineKind.ERROR:
        return False
    if said.kind is LineKind.REGION:
        plain = Graph(view=view)
        region = _region(replace(new, hidden=False), said, plain, None)
        alike = replace(old, colour=new.colour, hidden=False)
        return region is not None and region == _region(alike, was, plain, None)
    if said.tree is not None and distributions(said.tree):
        return said == was
    one, other = _plot(replace(new, hidden=False), said, view), None
    if one is not None:
        look = replace(old, colour=new.colour, style=new.style, hidden=False, fit=new.fit)
        look = replace(look, fit_curve=new.fit_curve)
        other = _plot(look, was, view)
    return one is not None and one == other


# Changing the limits alone

_LIMITS: Final = re.compile(r"\b(xmin|xmax|ymin|ymax)(\s*=\s*)([^,\]\n%]+)")
_AXIS_DOMAIN: Final = re.compile(r"(?<!to )\bdomain(\s*=\s*)([^,\]\n%]+)")
_HELD: Final = re.compile(r"\brestrict ([xy]) to domain\*(\s*=\s*)([^,\]\n%]+)")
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

    def held(match: re.Match[str]) -> str:
        was, now = (
            _far(view.x_min, view.x_max) if match[1] == "x" else _far(view.y_min, view.y_max)
            for view in (old, new)
        )
        if match[3].strip() != was:
            return match[0]
        return f"restrict {match[1]} to domain*{match[2]}{now}"

    head = _HELD.sub(held, head)
    missing = ", ".join(f"{key}={values[key]}" for key in _NUMBER_OPTIONS if key not in there)
    if missing:
        place = _AXIS.search(head)
        assert place is not None
        added = f"{missing}, " if place[1] else f"[{missing}]"
        head = head[: place.end()] + added + head[place.end() :]
    for side in "xy":  # the numbers of an axis of angles, if they are as we wrote them
        for degrees in (False, True):
            as_written = _angles_on(side, old, degrees)
            head = head.replace(as_written, _angles_on(side, new, degrees))
    return head + tail
