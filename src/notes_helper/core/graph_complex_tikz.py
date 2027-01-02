r"""The lines of the complex plane (task 10.9) as pgfplots code. No Qt. ``graph_tikz`` puts them
among the other lines, and reads them back.

``% complex plane`` in the axis says the graph is one. What a line says is in the comment
after its plot, and that is what counts when the code is read: the plot itself is worked out,
with the sliders as they are, since pgfplots has no complex numbers::

    \addplot[blue, -stealth] coordinates {(0,0) (3,4)} node[above right] {$w$}; % w = 3 + 4i
    \addplot[green, domain=0:2*pi, samples=181] ({2 + 3*cos(x)}, {3*sin(x)}); % |z - 2| = 3
    \addplot[yellow, only marks] coordinates {(2,0) (-1,1.73) (-1,-1.73)}; % z^3 = 8

A dot, an open end and the circle of some roots are plots of their own, marked with what they
are; they are left out when the code is read. Everything else, regions above all, stays a
``% line:`` comment.
"""

from __future__ import annotations

import math
import re
from typing import Final

from notes_helper.core.graph import (
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    LineStyle,
    Read,
    View,
    nice,
    places_of,
)
from notes_helper.core.graph_angles import angle_label, as_pi
from notes_helper.core.graph_complex import Arrow, arrows
from notes_helper.core.graph_expr import name_latex, number_text
from notes_helper.core.graph_fit import ABOUT, MINUS, Pieces
from notes_helper.core.graph_shapes import Arc, Circle, Ray, Shape, Straight, circle_of

PLANE: Final = "% complex plane"
IS_PLANE: Final = re.compile(r"^[ \t]*%[ \t]*complex plane[ \t]*$", re.MULTILINE)
POLAR: Final = "modulus and argument"
ROUND: Final = 181  # places a whole circle is drawn through
LARGEST: Final = 20  # a circle of more views than this is no circle to TeX
OPEN, POINT, ON = "open end", "marked point", "circle of the roots"
# A plot that only goes with the one before it, and the comment after a plot.
EXTRA: Final = re.compile(
    rf"\\addplot\s*\[[^;%]*;[ \t]*%[ \t]*(?:{OPEN}|{POINT}|{ON})[ \t]*(?=\n|$)"
)
AFTER: Final = re.compile(r"[ \t]*%[ \t]*(.*?)[ \t]*(?:\((" + POLAR + r")\))?[ \t]*(?=\n|$)")
ARROWS: Final = ("-stealth", "->", "-latex", "-Stealth", "-to")


def _number(value: float) -> str:
    return number_text(round(value, 6) + 0.0)


def _place(point: complex) -> str:
    return f"({_number(point.real)},{_number(point.imag)})"


def _sum(start: float, rest: str) -> str:
    """``2 + 3*cos(x)``, without a 0 before it."""
    if not round(start, 6) or rest == "0":
        return rest if not round(start, 6) else _number(start)
    less = rest.startswith("-")
    return f"{_number(start)} {'-' if less else '+'} {rest.removeprefix('-')}"


def _times(value: float, rest: str) -> str:
    number = _number(value)
    return {"0": "0", "1": rest, "-1": f"-{rest}"}.get(number, f"{number}*{rest}")


def _angle(value: float, degrees: bool) -> str:
    """An angle as the code has them: ``pi/4`` or 45."""
    if degrees:
        return _number(math.degrees(value))
    if value and as_pi(value) is not None:
        text = angle_label(value, degrees=False)  # 3π/4
        return re.sub(r"(\d)π", r"\1*π", text).replace("π", "pi")
    return _number(value)


def _curve(look: str, shape: Shape, view: View, degrees: bool) -> str | None:
    """A shape as a plot with one expression for x and one for y; None for one TeX cannot."""
    size = max(view.width, view.height)
    middle = complex((view.x_min + view.x_max) / 2, (view.y_min + view.y_max) / 2)

    def plot(ends: tuple[str, str], x: str, y: str, samples: int) -> str:
        return (
            rf"\addplot[{look}, domain={ends[0]}:{ends[1]}, samples={samples}]"
            f" ({{{x}}}, {{{y}}});"
        )

    def round_(circle: Circle, first: float, last: float) -> str | None:
        if not 0 < circle.radius < LARGEST * size:
            return None
        ends = sorted((first, last))
        x = _sum(circle.centre.real, _times(circle.radius, "cos(x)"))
        y = _sum(circle.centre.imag, _times(circle.radius, "sin(x)"))
        low, high = (_angle(end, degrees) for end in ends)
        return plot((low, high), x, y, ROUND)

    def far(start: complex) -> str:
        """Past the view from ``start``, also after a little panning."""
        return number_text(nice(abs(start - middle) + 3 * size))

    match shape:
        case Circle():
            return round_(shape, 0.0, 2 * math.pi)
        case Arc(start, end, angle):
            if angle == 0:
                return None
            if abs(angle) == math.pi:
                x = _sum(start.real, _times(end.real - start.real, "x"))
                y = _sum(start.imag, _times(end.imag - start.imag, "x"))
                return plot(("0", "1"), x, y, 2)
            circle, first, sweep = circle_of(shape)
            return round_(circle, first, first + sweep)
        case Ray(start, angle):
            turn = _angle(angle, degrees)
            step = complex(math.cos(angle), math.sin(angle))
            x = _sum(start.real, "0" if abs(step.real) < 1e-9 else f"x*cos({turn})")
            y = _sum(start.imag, "0" if abs(step.imag) < 1e-9 else f"x*sin({turn})")
            return plot(("0", far(start)), x, y, 2)
        case Straight(a, b, c):
            length = math.hypot(a, b)
            a, b, c = a / length, b / length, c / length
            # The place on it nearest to the middle of the view, and both ways from there.
            away = a * middle.real + b * middle.imag + c
            foot = complex(middle.real - away * a, middle.imag - away * b)
            if abs(b) < 1e-12:
                x, y = _number(foot.real), "x"
            elif abs(a) < 1e-12:
                x, y = "x", _number(foot.imag)
            else:
                x, y = "x", _sum(-c / b, _times(-a / b, "x"))
            reach = nice(abs(foot) + 3 * size)
            return plot((number_text(-reach), number_text(reach)), x, y, 2)
    return None


def _name_latex(pieces: Pieces) -> str:
    """What stands beside an arrow as LaTeX maths, with nothing beyond plain LaTeX in it."""
    text = ""
    for piece in pieces:
        part = piece.text.replace(MINUS, "-").replace("   ", r" \quad ")
        part = part.replace("\u2009", "").replace(ABOUT, r"\approx")
        part = part.replace("π", r"\pi ").replace("°", r"^\circ")
        if part.endswith("\u0304"):
            part = rf"\bar{{{part[:-1]}}}"
        elif part.startswith("arg") and not piece.italic:
            part = rf"\arg {part[3:]}"
        elif piece.italic:
            part = name_latex(part)
        elif part.isalpha() and part.isascii() and len(part) > 1:
            part = rf"\mathrm{{{part}}}"
        text += f"^{{{part}}}" if piece.raised else part
    return "".join(_BELOW.get(char, char) for char in text)


_BELOW: Final = {chr(0x2080 + n): f"_{{{n}}}" for n in range(10)}


def _arrow(arrow: Arrow, look: str) -> str:
    place = arrow.value
    text = _name_latex(arrow.name)
    if arrow.polar:
        text += r" \quad " + _name_latex(arrow.polar_row())
    # Away from 0, but a long label back over the plane: pgfplots cuts it off at the edge.
    left = (place.real < 0) != bool(arrow.polar)
    side = f"{'below' if place.imag < 0 else 'above'} {'left' if left else 'right'}"
    node = f" node[{side}, black] {{${text}$}}" if text.isascii() else ""
    if not place:
        return rf"\addplot[{look}, -stealth, only marks] coordinates {{(0,0)}}{node};"
    return rf"\addplot[{look}, -stealth] coordinates {{(0,0) {_place(place)}}}{node};"


def drawn(line: GraphLine, said: Read, graph: Graph, colour: str) -> str | None:
    """A line of the complex plane as code; None if it has to stay a comment. ``graph``: as it
    is drawn."""
    argand = said.argand
    waits = line.shade is not None or line.fit is not None or not line.number
    if argand is None or line.hidden or waits:
        return None
    look = colour if line.style is LineStyle.SOLID else f"{colour}, {line.style.value}"
    note = f" % {' '.join(line.text.split())}"
    if argand.value is not None:
        alone = Graph((line,), degrees=graph.degrees, complex=True)
        (arrow,) = arrows(alone, GraphRead((said,)))
        return f"{_arrow(arrow, look)}{note}{f' ({POLAR})' if line.polar else ''}"
    if line.polar:
        return None
    if said.kind is LineKind.ROOTS and argand.circle is not None:
        places = " ".join(_place(complex(*point)) for point in places_of(said, {}))
        plot = rf"\addplot[{look}, only marks] coordinates {{{places}}};{note}"
        ring = _curve(f"{colour}, thin, dashed", argand.circle, graph.view, graph.degrees)
        return plot if ring is None else f"{plot}\n{ring} % {ON}"
    if said.kind is not LineKind.EQUATION or len(argand.relations) != 1 or said.limits:
        return None
    relation = argand.relations[0]
    if relation.shape is None:
        return None
    plot_of = _curve(look, relation.shape, graph.view, graph.degrees)
    if plot_of is None:
        return None
    rows = [f"{plot_of}{note}"]
    marked = (relation.marks, "*, mark size=1.2pt", POINT), (relation.open, "o", OPEN)
    for points, mark, what in marked:
        if points:
            places = " ".join(map(_place, points))
            rows.append(
                rf"\addplot[{colour}, only marks, mark={mark}] coordinates {{{places}}}; % {what}"
            )
    return "\n".join(rows)
