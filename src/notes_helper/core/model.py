"""Plain data types for notebooks, notes and the node tree. Must not import Qt."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from notes_helper.core.marks import Marks

COVER_COLOUR_PREFIX: Final = "color:"
_HEX_COLOUR: Final = re.compile(r"#[0-9a-fA-F]{6}")


class NodeType(StrEnum):
    CHAPTER = "chapter"
    HEADING = "heading"
    BLOCK = "block"
    LINE = "line"
    IMAGE = "image"
    TABLE = "table"  # content is JSON cells (core.table); never has children
    EQUATION = "equation"  # content is LaTeX source (core.equation); never has children


# Types that never have children: a table (task 6.9), an equation (task 7.24).
CHILDLESS: Final = frozenset({NodeType.TABLE, NodeType.EQUATION})


@dataclass(frozen=True)
class Style:
    """Text size and colour of a node. None means the default for the node's type.

    Both are names, not raw values (for example size "large", colour "red"), so the
    theme decides what they look like in Dark and Light.

    ``pill`` is for lines only: True draws the line as a pill, False as plain text, and
    None leaves it to the automatic rule (``core.pill.shows_as_pill``).

    ``callout`` is for lines and blocks: the preset of the box around the node and
    everything under it (``core.callout``), or None for no box.

    ``card`` makes the node a flashcard (``core.flashcards``): True, or None if it is not one.
    It is no look, but it belongs to the row and is edited, undone and copied as these are.
    """

    size: str | None = None
    colour: str | None = None
    pill: bool | None = None
    callout: str | None = None
    card: bool | None = None

    def to_json(self) -> str:
        data: dict[str, str | bool] = {
            k: v
            for k, v in (
                ("size", self.size),
                ("colour", self.colour),
                ("pill", self.pill),
                ("callout", self.callout),
                ("card", self.card or None),  # false is stored as no card
            )
            if v is not None
        }
        return json.dumps(data, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Style:
        data = json.loads(text) if text else {}
        if not isinstance(data, dict):
            raise ValueError(f"style must be a JSON object, got {text!r}")
        size, colour, callout = (data.get(k) for k in ("size", "colour", "callout"))
        if not all(value is None or isinstance(value, str) for value in (size, colour, callout)):
            raise ValueError(f"style values must be strings, got {text!r}")
        pill = data.get("pill")
        if not (pill is None or isinstance(pill, bool)):
            raise ValueError(f"style pill must be true or false, got {text!r}")
        card = data.get("card")
        if not (card is None or isinstance(card, bool)):
            raise ValueError(f"style card must be true or false, got {text!r}")
        return cls(size=size, colour=colour, pill=pill, callout=callout, card=card or None)


CENTRE: Final = (0.5, 0.5)
MAX_INITIALS: Final = 3


def normalise_focus(focus: tuple[float, float]) -> tuple[float, float]:
    """A cover focus point kept within the picture (each coordinate 0..1)."""
    x, y = focus
    return (min(max(float(x), 0.0), 1.0), min(max(float(y), 0.0), 1.0))


def normalise_card_colour(colour: str | None) -> str | None:
    """A card colour as stored (task 7.9): ``#rrggbb`` in lower case, or None for none.
    Raises ValueError for anything else."""
    if colour is None or colour == "":
        return None
    if not _HEX_COLOUR.fullmatch(colour):
        raise ValueError(f"card colour must look like #1a2b3c, got {colour!r}")
    return colour.lower()


def normalise_initials(typed: str | None) -> str | None:
    """A notebook's own initials as stored (task 9.6): the first three letters or digits
    typed, in capitals. None if there are none: the initials then come from the name."""
    kept = "".join(c for c in (typed or "") if c.isalnum()).upper()
    return kept[:MAX_INITIALS] or None


def normalise_font(name: str | None) -> str | None:
    """A notebook's own font as stored (task 9.8): its name, or None for the Settings fonts."""
    return (name or "").strip() or None


def normalise_cover(cover: str | None) -> str | None:
    """Check a notebook cover and return the value to store.

    A cover is None (the default initials tile), ``"color:#rrggbb"`` (a plain colour)
    or the file name of a photo in the cover gallery (``CoverImage.file_name``). An empty
    string means the default. Raises ``ValueError`` for a ``color:`` value that is not a
    six-digit hex colour.
    """
    if not cover:
        return None
    if cover.startswith(COVER_COLOUR_PREFIX):
        colour = cover.removeprefix(COVER_COLOUR_PREFIX)
        if not _HEX_COLOUR.fullmatch(colour):
            raise ValueError(f"cover colour must look like color:#1a2b3c, got {cover!r}")
        return COVER_COLOUR_PREFIX + colour.lower()
    return cover


@dataclass(frozen=True)
class Notebook:
    id: int
    name: str
    cover: str | None  # see normalise_cover(); None means the default cover
    created_at: str  # ISO 8601, UTC
    updated_at: str
    # The cover picture's focus point, 0..1 across and down: the part kept in view when the
    # picture is cropped to fill. The centre by default.
    cover_x: float = 0.5
    cover_y: float = 0.5
    # Task 7.9: the card's own colour, ``#rrggbb``, tinting the card over the style;
    # None for the style's own.
    card_colour: str | None = None
    # Task 8.14: when the student bookmarked it (ISO 8601, UTC); None if not bookmarked.
    pinned_at: str | None = None
    # Task 9.6: the initials the student chose; None to take them from the name.
    initials: str | None = None
    # Task 9.8: the font of its notes, by name, installed here or not; None for the fonts
    # chosen in Settings.
    font: str | None = None

    @property
    def pinned(self) -> bool:
        return self.pinned_at is not None

    @property
    def cover_focus(self) -> tuple[float, float]:
        return (self.cover_x, self.cover_y)

    @property
    def cover_colour(self) -> str | None:
        """The cover colour as ``#rrggbb``, if the cover is a plain colour."""
        if self.cover is None or not self.cover.startswith(COVER_COLOUR_PREFIX):
            return None
        return self.cover.removeprefix(COVER_COLOUR_PREFIX)

    @property
    def cover_image(self) -> str | None:
        """The gallery file name of the cover photo, if the cover is a photo."""
        return None if self.cover is None or self.cover_colour is not None else self.cover


@dataclass(frozen=True)
class Tag:
    """A student's own label for notebooks (task 8.15). ``colour`` names one of
    ``notes_helper.core.tags.TAG_COLOURS``."""

    id: int
    name: str  # unique ignoring case
    colour: str


@dataclass(frozen=True)
class NotebookSummary:
    """What a notebook card shows: the notebook, how many notes and figures it holds,
    and when it or any of its notes last changed."""

    notebook: Notebook
    notes: int
    figures: int  # image nodes in all its notes
    last_changed: str  # ISO 8601, UTC
    tags: tuple[Tag, ...] = ()  # task 8.15, by name ignoring case


@dataclass(frozen=True)
class CoverImage:
    """A photo in the cover gallery, shared by all notebooks."""

    file_name: str  # the app's own copy, in the library folder's ``covers/``
    content_hash: str  # SHA-256 of the uploaded file, so the same photo is kept once
    added_at: str  # ISO 8601, UTC


@dataclass(frozen=True)
class Note:
    id: int
    notebook_id: int
    title: str
    source_file: str | None  # path to the kept original: .pdf, .pptx or .docx
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Node:
    id: int
    note_id: int
    parent_id: int | None
    position: int  # order among siblings, ascending
    type: NodeType
    # The text; for an image, its caption (searchable); a table's JSON cells; an
    # equation's LaTeX source.
    content: str
    style: Style
    # The page of the original PDF (or the slide), from 1. None: not linked to a page, which is
    # how a node the student wrote starts (they can link it themselves, task 8.16).
    source_page: int | None
    image_path: str | None  # image nodes only: the picture file, never searchable
    # Bold, italic, code and formula spans in ``content`` (``core.marks``); always ()
    # for an image, whose caption stays plain text. An equation has only a highlight
    # (and its hidden mark), over the whole source.
    marks: Marks = ()
    # Image nodes only: the source of a graph (task 8.10, ``core.graph``), a chart (task 9.21,
    # ``core.chart``) or a diagram (task 9.25, ``core.geometry``), drawn live instead of
    # a picture file, so ``image_path`` is None; never searchable.
    # ``core.drawing`` tells them apart. None for a picture.
    graph: str | None = None


@dataclass(frozen=True)
class SavedGraph:
    """A graph kept under a name (task 8.10), for the whole app: notes hold copies."""

    id: int
    name: str
    graph: str  # its source (``core.graph``)
    created_at: str  # ISO 8601, UTC
    updated_at: str


@dataclass(frozen=True)
class GraphPlane:
    """The Workshop's graph sketcher as it was left (task 8.10)."""

    graph: str
    saved_id: int | None = None  # the saved graph it was opened from or saved as
    latex: str | None = None  # the LaTeX being typed, while something in it is wrong


@dataclass(frozen=True)
class NoteDraft:
    """A note's autosaved edit session: its title and nodes as they were being edited.
    Nodes added in edit mode have negative ids until the note is saved."""

    note_id: int
    title: str
    nodes: tuple[Node, ...]
    saved_at: str  # ISO 8601, UTC


@dataclass
class TreeNode:
    node: Node
    children: list[TreeNode] = field(default_factory=list)

    def walk(self) -> Iterator[TreeNode]:
        """This node, then its descendants, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()
