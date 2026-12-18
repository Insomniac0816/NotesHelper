"""Greek letters, maths operators, arrows and other symbols the student can type (task 7.22).
Must not import Qt.

Each symbol is one Unicode character, the same one a PDF import gives, so search finds
typed and imported symbols alike and Markdown export keeps them. The symbol picker shows
``SYMBOLS`` by group and filters them by name (``search``); typing a LaTeX name such as
``\\sigma`` followed by a space or punctuation turns it into its symbol (``typed_name``).
The LaTeX names are LaTeX's own (and ``unicode-math``'s for the few plain LaTeX lacks), so
students who know LaTeX need nothing new: ``\\epsilon`` is ϵ and ``\\varepsilon`` is ε, as
in LaTeX. Fractions, limits and matrices are task 7.24's.
"""

# The table is Greek letters and look-alike symbols on purpose.
# ruff: noqa: RUF001, RUF002

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Group(StrEnum):
    GREEK = "Greek"
    OPERATORS = "Operators"
    ARROWS = "Arrows"
    SETS = "Sets and logic"
    OTHER = "Other"


@dataclass(frozen=True)
class Symbol:
    char: str  # one code point
    name: str  # what the picker shows and searches, e.g. "sigma"
    latex: tuple[str, ...]  # LaTeX names without the backslash; the first is shown
    group: Group

    @property
    def tip(self) -> str:
        """The name, and the LaTeX name to type, e.g. "sigma  \\sigma"."""
        return f"{self.name}  \\{self.latex[0]}" if self.latex else self.name


def _s(group: Group, rows: Iterable[tuple[str, str, str]]) -> list[Symbol]:
    """Symbols from (character, name, LaTeX names separated by spaces) rows."""
    return [Symbol(char, name, tuple(latex.split()), group) for char, name, latex in rows]


_GREEK_LOWER: Final = (
    ("α", "alpha", "alpha"),
    ("β", "beta", "beta"),
    ("γ", "gamma", "gamma"),
    ("δ", "delta", "delta"),
    ("ϵ", "epsilon", "epsilon"),
    ("ε", "epsilon (curly)", "varepsilon"),
    ("ζ", "zeta", "zeta"),
    ("η", "eta", "eta"),
    ("θ", "theta", "theta"),
    ("ϑ", "theta (curly)", "vartheta"),
    ("ι", "iota", "iota"),
    ("κ", "kappa", "kappa"),
    ("λ", "lambda", "lambda"),
    ("μ", "mu", "mu"),
    ("ν", "nu", "nu"),
    ("ξ", "xi", "xi"),
    ("π", "pi", "pi"),
    ("ρ", "rho", "rho"),
    ("σ", "sigma", "sigma"),
    ("ς", "sigma (final)", "varsigma"),
    ("τ", "tau", "tau"),
    ("υ", "upsilon", "upsilon"),
    ("ϕ", "phi", "phi"),
    ("φ", "phi (curly)", "varphi"),
    ("χ", "chi", "chi"),
    ("ψ", "psi", "psi"),
    ("ω", "omega", "omega"),
)
# Only the capitals that differ from Latin letters: LaTeX has no others either.
_GREEK_UPPER: Final = (
    ("Γ", "Gamma", "Gamma"),
    ("Δ", "Delta", "Delta"),
    ("Θ", "Theta", "Theta"),
    ("Λ", "Lambda", "Lambda"),
    ("Ξ", "Xi", "Xi"),
    ("Π", "Pi", "Pi"),
    ("Σ", "Sigma", "Sigma"),
    ("Υ", "Upsilon", "Upsilon"),
    ("Φ", "Phi", "Phi"),
    ("Ψ", "Psi", "Psi"),
    ("Ω", "Omega", "Omega"),
)
_OPERATORS: Final = (
    ("±", "plus-minus", "pm"),
    ("∓", "minus-plus", "mp"),
    ("×", "times", "times"),
    ("÷", "divide", "div"),
    ("⋅", "dot (multiply)", "cdot"),
    ("∘", "ring (compose)", "circ"),
    ("√", "square root", "sqrt surd"),
    ("∛", "cube root", "cuberoot"),
    ("∑", "sum (sigma)", "sum"),
    ("∏", "product", "prod"),
    ("∫", "integral", "int"),
    ("∬", "double integral", "iint"),
    ("∭", "triple integral", "iiint"),
    ("∮", "contour integral", "oint"),
    ("∂", "partial derivative", "partial"),
    ("∇", "nabla (del)", "nabla"),
    ("∞", "infinity", "infty"),
    ("∝", "proportional to", "propto"),
    ("≈", "approximately equal", "approx"),
    ("∼", "similar (tilde)", "sim"),
    ("≃", "asymptotically equal", "simeq"),
    ("≅", "congruent", "cong"),
    ("≡", "identical (equivalent)", "equiv"),
    ("≠", "not equal", "neq ne"),
    ("≤", "less than or equal", "leq le"),
    ("≥", "greater than or equal", "geq ge"),
    ("≪", "much less than", "ll"),
    ("≫", "much greater than", "gg"),
    ("≜", "defined as (delta equal)", "triangleq"),
    ("≔", "colon equals (defined as)", "coloneqq"),
    ("⊥", "perpendicular (bottom)", "perp bot"),
    ("∥", "parallel", "parallel"),
    ("∠", "angle", "angle"),
    ("⊕", "circled plus (xor)", "oplus"),
    ("⊗", "circled times (tensor)", "otimes"),
    ("⊙", "circled dot", "odot"),
    ("⌊", "left floor", "lfloor"),
    ("⌋", "right floor", "rfloor"),
    ("⌈", "left ceiling", "lceil"),
    ("⌉", "right ceiling", "rceil"),
    ("⟨", "left angle bracket", "langle"),
    ("⟩", "right angle bracket", "rangle"),
    ("…", "dots (ellipsis)", "ldots dots"),
    ("⋯", "centred dots", "cdots"),
    ("⋮", "vertical dots", "vdots"),
    ("⋱", "diagonal dots", "ddots"),
)
_ARROWS: Final = (
    ("→", "right arrow (to)", "rightarrow to"),
    ("←", "left arrow", "leftarrow gets"),
    ("↑", "up arrow", "uparrow"),
    ("↓", "down arrow", "downarrow"),
    ("↔", "left right arrow", "leftrightarrow"),
    ("↦", "maps to arrow", "mapsto"),
    ("⟶", "long right arrow", "longrightarrow"),
    ("⟵", "long left arrow", "longleftarrow"),
    ("⇒", "double right arrow", "Rightarrow"),
    ("⇐", "double left arrow", "Leftarrow"),
    ("⇔", "double left right arrow", "Leftrightarrow"),
    ("⇑", "double up arrow", "Uparrow"),
    ("⇓", "double down arrow", "Downarrow"),
    ("⟹", "implies arrow", "implies Longrightarrow"),
    ("⟸", "implied by arrow", "impliedby Longleftarrow"),
    ("⟺", "if and only if arrow", "iff Longleftrightarrow"),
    ("⇌", "equilibrium arrow (harpoons)", "rightleftharpoons"),
    ("⇋", "reverse equilibrium arrow (harpoons)", "leftrightharpoons"),
    ("⇄", "right over left arrows", "rightleftarrows"),
    ("⇀", "right harpoon arrow", "rightharpoonup"),
    ("↗", "north east arrow", "nearrow"),
    ("↘", "south east arrow", "searrow"),
    ("↪", "hook right arrow", "hookrightarrow"),
    ("↺", "anticlockwise arrow", "circlearrowleft"),
    ("↻", "clockwise arrow", "circlearrowright"),
)
_SETS: Final = (
    ("∈", "element of (in)", "in"),
    ("∉", "not element of", "notin"),
    ("∋", "contains as member", "ni"),
    ("⊂", "subset", "subset"),
    ("⊃", "superset", "supset"),
    ("⊆", "subset or equal", "subseteq"),
    ("⊇", "superset or equal", "supseteq"),
    ("∪", "union", "cup"),
    ("∩", "intersection", "cap"),
    ("∖", "set minus", "setminus"),
    ("∅", "empty set", "emptyset varnothing"),
    ("∀", "for all", "forall"),
    ("∃", "there exists", "exists"),
    ("∄", "there does not exist", "nexists"),
    ("¬", "not", "neg lnot"),
    ("∧", "and (wedge)", "wedge land"),
    ("∨", "or (vee)", "vee lor"),
    ("⊤", "top (true)", "top"),
    ("⊢", "proves (turnstile)", "vdash"),
    ("⊨", "models (entails)", "models"),
    ("∴", "therefore", "therefore"),
    ("∵", "because", "because"),
    ("ℕ", "natural numbers", ""),
    ("ℤ", "integers", ""),
    ("ℚ", "rational numbers", ""),
    ("ℝ", "real numbers", ""),
    ("ℂ", "complex numbers", ""),
    ("ℵ", "aleph", "aleph"),
)
_OTHER: Final = (
    ("°", "degree", "degree"),
    ("′", "prime (minutes, derivative)", "prime"),
    ("″", "double prime (seconds)", "dprime"),
    ("ℏ", "h-bar (reduced Planck)", "hbar"),
    ("Å", "angstrom", "AA"),
    ("ℓ", "script l (length)", "ell"),
    ("ℜ", "real part", "Re"),
    ("ℑ", "imaginary part", "Im"),
    ("†", "dagger", "dagger"),
    ("‡", "double dagger", "ddagger"),
    ("∎", "end of proof", "QED"),
    ("‰", "per mille", "permil"),
)

SYMBOLS: Final[tuple[Symbol, ...]] = (
    *_s(Group.GREEK, _GREEK_LOWER),
    *_s(Group.GREEK, _GREEK_UPPER),
    *_s(Group.OPERATORS, _OPERATORS),
    *_s(Group.ARROWS, _ARROWS),
    *_s(Group.SETS, _SETS),
    *_s(Group.OTHER, _OTHER),
)

BY_CHAR: Final = {symbol.char: symbol for symbol in SYMBOLS}
BY_LATEX: Final = {name: symbol for symbol in SYMBOLS for name in symbol.latex}

RECENT_MAX: Final = 12
"""How many recently used symbols the picker keeps."""


def in_group(group: Group) -> tuple[Symbol, ...]:
    return tuple(symbol for symbol in SYMBOLS if symbol.group is group)


def search(query: str) -> tuple[Symbol, ...]:
    """The symbols matching ``query``: every word of it starts a word of the name, or
    starts a LaTeX name (a leading backslash is allowed), or is the character itself.
    Matches whose name or LaTeX name is the whole query come first. Case is ignored,
    except that a query matching a LaTeX name exactly ("Delta") puts that one first."""
    query = query.strip()
    if not query:
        return SYMBOLS
    words = [word.lstrip("\\").lower() for word in query.split()]
    words = [word for word in words if word]
    if not words:
        return SYMBOLS

    def matches(symbol: Symbol) -> bool:
        name_words = _words(symbol.name)
        latex = [name.lower() for name in symbol.latex]
        return all(
            word == symbol.char
            or any(part.startswith(word) for part in name_words)
            or any(name.startswith(word) for name in latex)
            for word in words
        )

    exact = query.lstrip("\\")
    whole = " ".join(words)

    def rank(symbol: Symbol) -> int:
        if exact in symbol.latex:
            return 0
        if whole == symbol.name.lower() or whole in (n.lower() for n in symbol.latex):
            return 1
        return 2

    found = [symbol for symbol in SYMBOLS if matches(symbol)]
    return tuple(sorted(found, key=rank))  # sorted() keeps table order within a rank


def _words(name: str) -> list[str]:
    cleaned = "".join(c if c.isalnum() else " " for c in name.lower())
    return cleaned.split()


def ends_name(char: str) -> bool:
    """True if typing ``char`` after a backslash name turns the name into its symbol: a
    space, or punctuation or a symbol character (a full stop, a bracket, "=", "\\")."""
    if len(char) != 1:
        return False
    return char.isspace() or unicodedata.category(char)[0] in "PS"


@dataclass(frozen=True)
class TypedName:
    start: int  # index of the backslash
    end: int  # index just after the name
    symbol: Symbol


def typed_name(text: str, end: int) -> TypedName | None:
    """The backslash name that ends at ``end`` in ``text`` (where a space or punctuation was
    just typed), if it is a symbol's LaTeX name: ``typed_name("x \\\\sigma ", 8)`` gives σ
    for ``text[2:8]``. None for an unknown name, or a doubled backslash (LaTeX's line
    break)."""
    start = end
    while start > 0 and text[start - 1].isascii() and text[start - 1].isalpha():
        start -= 1
    if start == end or start == 0 or text[start - 1] != "\\":
        return None
    backslash = start - 1
    if backslash > 0 and text[backslash - 1] == "\\":
        return None
    symbol = BY_LATEX.get(text[start:end])
    if symbol is None:
        return None
    return TypedName(backslash, end, symbol)


def with_recent(recent: Sequence[str], char: str) -> tuple[str, ...]:
    """The recent symbols after ``char`` was used: it goes first, each once, at most
    ``RECENT_MAX``."""
    return tuple(dict.fromkeys((char, *recent)))[:RECENT_MAX]


def read_recent(stored: str) -> tuple[str, ...]:
    """The recent symbols kept in the settings file: known symbols only, each once."""
    return tuple(dict.fromkeys(c for c in stored if c in BY_CHAR))[:RECENT_MAX]
