"""Plain data types for notebooks, notes and the node tree. Must not import Qt."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

COVER_COLOUR_PREFIX: Final = "color:"
_HEX_COLOUR: Final = re.compile(r"#[0-9a-fA-F]{6}")


class NodeType(StrEnum):
    CHAPTER = "chapter"
    HEADING = "heading"
    BLOCK = "block"
    LINE = "line"
    IMAGE = "image"


@dataclass(frozen=True)
class Style:
    """Text size and colour of a node. None means the default for the node's type.

    Both are names, not raw values (for example size "large", colour "red"), so the
    theme decides what they look like in Dark and Light.
    """

    size: str | None = None
    colour: str | None = None

    def to_json(self) -> str:
        data = {k: v for k, v in (("size", self.size), ("colour", self.colour)) if v is not None}
        return json.dumps(data, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Style:
        data = json.loads(text) if text else {}
        if not isinstance(data, dict):
            raise ValueError(f"style must be a JSON object, got {text!r}")
        size, colour = data.get("size"), data.get("colour")
        if not (size is None or isinstance(size, str)) or not (
            colour is None or isinstance(colour, str)
        ):
            raise ValueError(f"style values must be strings, got {text!r}")
        return cls(size=size, colour=colour)


def normalise_cover(cover: str | None) -> str | None:
    """Check a notebook cover and return the value to store.

    A cover is None (the default initials tile), ``"color:#rrggbb"`` (a plain colour)
    or the path to an image. An empty string means the default. Raises ``ValueError``
    for a ``color:`` value that is not a six-digit hex colour.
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

    @property
    def cover_colour(self) -> str | None:
        """The cover colour as ``#rrggbb``, if the cover is a plain colour."""
        if self.cover is None or not self.cover.startswith(COVER_COLOUR_PREFIX):
            return None
        return self.cover.removeprefix(COVER_COLOUR_PREFIX)

    @property
    def cover_image(self) -> str | None:
        """The cover image path, if the cover is an image."""
        return None if self.cover is None or self.cover_colour is not None else self.cover


@dataclass(frozen=True)
class Note:
    id: int
    notebook_id: int
    title: str
    source_pdf: str | None  # path to the kept copy of the original PDF
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Node:
    id: int
    note_id: int
    parent_id: int | None
    position: int  # order among siblings, ascending
    type: NodeType
    content: str  # the text; for an image, its caption (searchable)
    style: Style
    source_page: int | None  # counting from 1; None for nodes the student added
    image_path: str | None  # image nodes only: the picture file, never searchable


@dataclass
class TreeNode:
    node: Node
    children: list[TreeNode] = field(default_factory=list)

    def walk(self) -> Iterator[TreeNode]:
        """This node, then its descendants, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()
