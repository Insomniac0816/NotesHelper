"""Typed equations (task 7.24): an ``equation`` node's LaTeX source, drawn as a display
equation. Must not import Qt.

An equation node's ``content`` is its LaTeX source (``\\frac{a}{b}``), never a picture:
the picture is drawn from it when shown and kept only in memory (``render``). Search,
copies and Markdown use the source. An equation never has children.

Drawing goes LaTeX -> MathML (latex2mathml) -> SVG (ziamath), in the STIX Two Math font
task 7.23 bundles, in the colour asked for. ``problem`` says what is wrong with a source
the student can still save but that cannot be drawn: braces that do not balance, an
unknown command or environment, a parse error, or nesting too deep to draw in time.
ziamath lays out each row's children twice (once to measure how far brackets stretch), so
its time doubles with every level of nesting: ``layout_cost`` estimates it from the MathML
before drawing, and anything over ``MAX_COST`` (about a second) is refused instead of
freezing the app. Seven levels of ``\\cfrac`` still draw.

ziamath takes half a second to import (it reads its own copy of the font), so it is
imported on the first drawing, never at start-up.

Search (``find_in_source``): an equation is found by its source (``frac``, ``\\int``) and
also by the symbols its LaTeX names stand for, from task 7.22's table: the sigma symbol
finds ``\\sigma``. The match covers the name in the source.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from notes_helper.core.symbols import BY_LATEX

MAX_COST: Final = 8000  # ``layout_cost`` units; one is about 0.1 ms of ziamath's time
CACHE_SIZE: Final = 256  # drawn equations kept in memory (source, size, colour, font)
MARKDOWN_FENCE: Final = "$$"

# MathML elements ziamath lays out as rows: their children are laid out twice.
_ROWS: Final = frozenset({"mrow", "math", "mtd", "none", "merror", "mpadded", "mphantom"})
_NAME: Final = re.compile(r"\\([A-Za-z]+)")
_BEGIN: Final = re.compile(r"\\(begin|end)\s*\{([^}]*)\}")
_ESCAPED_BRACE: Final = re.compile(r"\\[{}\\]")

# What a latex2mathml error means, in the student's words.
_ERRORS: Final[dict[str, str]] = {
    "NumeratorNotFoundError": "A fraction needs a numerator: \\frac{top}{bottom}.",
    "DenominatorNotFoundError": "A fraction needs a denominator: \\frac{top}{bottom}.",
    "ExtraLeftOrMissingRightError": "Each \\left needs a \\right.",
    "MissingSuperScriptOrSubscriptError": "Something is missing after ^ or _.",
    "DoubleSubscriptsError": "Two subscripts in a row: use braces, as in x_{ab}.",
    "DoubleSuperscriptsError": "Two superscripts in a row: use braces, as in x^{ab}.",
    "NoAvailableTokensError": "Something is missing at the end, such as a { } argument.",
    "MissingEndError": "Each \\begin{...} needs a matching \\end{...}.",
    "InvalidAlignmentError": "The column alignment is not valid.",
    "InvalidWidthError": "A width is not valid.",
    "LimitsMustFollowMathOperatorError": "\\limits must follow an operator such as \\sum.",
    "InvalidStyleForGenfracError": "The style of \\genfrac is not valid.",
    "ParseError": "& and \\\\ only work inside an environment such as \\begin{matrix}.",
}
_GENERIC_ERROR: Final = "This LaTeX cannot be read."
TOO_DEEP: Final = "Nested too deeply to draw. Split it into smaller equations."
EMPTY: Final = "Type an equation in LaTeX, such as \\frac{a}{b}."


@dataclass(frozen=True)
class Drawn:
    """A drawn equation: SVG text, or the reason it could not be drawn."""

    svg: str = ""
    problem: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.svg) and not self.problem


def _environments() -> frozenset[str]:
    from latex2mathml.commands import MATRICES

    # ziamath reads "aligned" as "align*" before latex2mathml sees it.
    return frozenset(name.lstrip("\\") for name in MATRICES) | {"aligned"}


def _unbalanced(source: str) -> str:
    """What is wrong with the braces, or ""."""
    depth = 0
    for char in _ESCAPED_BRACE.sub("", source):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                return "There is a } with no { before it."
    return "A { is never closed with }." if depth else ""


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def layout_cost(element: ET.Element) -> int:
    """About how much work ziamath does to lay out ``element``: one per element, with
    every row's children counted twice (see the module notes)."""
    factor = 2 if _tag(element) in _ROWS else 1
    return 1 + factor * sum(layout_cost(child) for child in element)


def _unknown_command(mathml: ET.Element) -> str:
    """A ``\\name`` latex2mathml did not know: it keeps it as text."""
    for element in mathml.iter():
        text = (element.text or "").strip()
        if _tag(element) in ("mi", "mo", "mtext") and _NAME.fullmatch(text):
            return f"Unknown command {text}."
    return ""


def to_mathml(source: str) -> tuple[str, str]:
    """``(mathml, problem)``: the source as display MathML, or "" and what is wrong."""
    if not source.strip():
        return "", EMPTY
    braces = _unbalanced(source)
    if braces:
        return "", braces
    known = _environments()
    for match in _BEGIN.finditer(source):
        name = match.group(2).strip()
        if name not in known:
            return "", f"Unknown environment {{{name}}}."
    from ziamath.tex import tex2mml  # ziamath's fixes on top of latex2mathml

    try:
        mathml = tex2mml(source)
        tree = ET.fromstring(mathml)
    except RecursionError:
        return "", TOO_DEEP
    except Exception as error:  # the parser raises many kinds, AssertionError among them
        return "", _ERRORS.get(type(error).__name__, _GENERIC_ERROR)
    unknown = _unknown_command(tree)
    if unknown:
        return "", unknown
    try:
        cost = layout_cost(tree)
    except RecursionError:
        return "", TOO_DEEP
    if cost > MAX_COST:
        return "", TOO_DEEP
    return mathml, ""


def problem(source: str) -> str:
    """What stops ``source`` from being drawn, or "" if it can be (drawing may still fail:
    ``render`` says so)."""
    return to_mathml(source)[1]


@lru_cache(maxsize=CACHE_SIZE)
def render(source: str, size: float, colour: str, font: str | None = None) -> Drawn:
    """The source drawn as a display equation at font size ``size`` (px), in ``colour``
    (``#rrggbb``), with the math font file ``font`` (None: ziamath's own copy)."""
    mathml, wrong = to_mathml(source)
    if wrong:
        return Drawn(problem=wrong)
    try:
        from ziamath.config import config
        from ziamath.zmath import Math

        # SVG 1.1 (xlink:href, no <symbol>): Qt's SVG support draws no glyph of SVG 2's.
        config.svg2 = False
        tree = ET.fromstring(mathml)
        tree.attrib["mathcolor"] = colour
        svg = Math(tree, size=size, font=font).svg()
    except RecursionError:
        return Drawn(problem=TOO_DEEP)
    except Exception:  # ziamath's own errors: the source still shows, never lost
        return Drawn(problem=_GENERIC_ERROR)
    return Drawn(svg=svg)


# Search


def symbol_text(source: str) -> tuple[str, list[tuple[int, int]]]:
    """The source with each LaTeX name of task 7.22's table turned into its symbol
    (``\\sigma`` -> its symbol), and for each character of the result the ``(start, length)`` in
    the source it came from."""
    out: list[str] = []
    spans: list[tuple[int, int]] = []
    at = 0
    for match in _NAME.finditer(source):
        symbol = BY_LATEX.get(match.group(1))
        if symbol is None:
            continue
        for i in range(at, match.start()):
            out.append(source[i])
            spans.append((i, 1))
        out.append(symbol.char)
        spans.append((match.start(), match.end() - match.start()))
        at = match.end()
    for i in range(at, len(source)):
        out.append(source[i])
        spans.append((i, 1))
    return "".join(out), spans


def find_in_source(
    source: str, query: str, find: Callable[[str, str], list[tuple[int, int]]]
) -> list[tuple[int, int]]:
    """``(start, length)`` in the source of each match of ``query``: in the source as typed,
    and in it with LaTeX names as symbols (a match there covers the names it touches).
    ``find`` is the plain text search. In order, never overlapping."""
    found = list(find(source, query))
    text, spans = symbol_text(source)
    if text != source:
        for start, length in find(text, query):
            first, last = spans[start], spans[start + length - 1]
            found.append((first[0], last[0] + last[1] - first[0]))
    found.sort()
    out: list[tuple[int, int]] = []
    for start, length in found:
        if out and start < out[-1][0] + out[-1][1]:
            continue
        out.append((start, length))
    return out


# Markdown


def markdown_lines(source: str) -> list[str]:
    """The equation as Markdown: ``$$``, the source with no blank line (a blank line would
    end the maths), and ``$$``, each on its own line."""
    body = [line.rstrip() for line in source.splitlines() if line.strip()]
    return [MARKDOWN_FENCE, *body, MARKDOWN_FENCE]


def typed_equation(text: str) -> str | None:
    """Task 7.24: the source when ``text`` is a whole row typed as ``$$...$$``, else None.
    Spaces around it do not count; ``$$$$`` (nothing inside) is not one."""
    stripped = text.strip()
    fence = MARKDOWN_FENCE
    if len(stripped) <= 2 * len(fence) or not (
        stripped.startswith(fence) and stripped.endswith(fence)
    ):
        return None
    inner = stripped[len(fence) : -len(fence)]
    if not inner.strip() or fence in inner:
        return None
    return inner.strip()
