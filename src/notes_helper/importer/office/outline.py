"""What the readers find in a PowerPoint or Word file, and the note tree made of it (task 8.5).

A reader lists the file's titles, paragraphs, pictures and tables in order (``Outline``), each
with its level, and which of them are not content (``Removed``: a footer, a slide number). As the
levels are in the file, nothing is guessed from sizes and places as ``build.py`` must for a PDF:

- Titles nest by their level under the one chapter. A title holding other titles is a heading,
  and so are its siblings of that level; the rest are blocks.
- A list item goes under the nearest item before it with a lower level, in the same text box or
  run of paragraphs. A list after a plain line that ends in ":" goes under that line.
- Pictures, charts and tables go under the title they come after, in their place among its lines.
- A slide title that repeats the one before ("Memory (cont.)") is merged into it.

``OutlineReview`` is ``review.Review`` for these files: restoring an item puts it back in its
place. It has no pages, as the app cannot draw a slide. Must not import Qt.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final, Literal

from notes_helper.core.marks import Marks
from notes_helper.core.model import NodeType
from notes_helper.importer.build import DraftNode, title_key
from notes_helper.importer.items import Box, Image, Item, Line, Page, Removed

NO_BOX: Final[Box] = (0.0, 0.0, 0.0, 0.0)  # Word files say nothing about places
_ENDS_WITH_COLON: Final = (":", "\uff1a")

Kind = Literal["title", "text", "picture", "table", "chart"]


def text_item(page: int, text: str, box: Box = NO_BOX, size: float = 0.0, angle: int = 0) -> Line:
    """A paragraph (or a table, as its text) as the importer's other steps know lines."""
    return Line(
        page=page,
        text=text,
        box=box,
        size=size,
        font="",
        bold=False,
        colour="#000000",
        opacity=1.0,
        angle=angle,
        z=0,
    )


@dataclass(eq=False)
class Entry:
    """One thing in the file, in its place. ``item`` is what is flagged and restored."""

    kind: Kind
    item: Item
    marks: Marks = ()
    level: int = 0  # a title's depth (1 is the highest), or a list item's (from 0)
    listed: bool = False  # a list item: its level counts
    first: bool = False  # starts a new text box: nothing before it is its parent
    note: bool = False  # a footnote: under the line before it, which stays the parent
    table: str = ""  # a table's content (``core.table``)
    graph: str = ""  # a chart (``core.chart``), and what is written under it
    caption: str = ""

    @property
    def text(self) -> str:
        return self.item.text if isinstance(self.item, Line) else self.item.caption


@dataclass
class Outline:
    name: str  # the chapter's text when the file has no title: the file's name
    slides: int  # 0 for a Word file, which has no fixed pages
    entries: list[Entry] = field(default_factory=list)
    removed: list[Removed] = field(default_factory=list)
    chapter: Entry | None = None  # not in ``entries``
    merge_repeats: bool = False  # slides: a title repeated on the next slide is one title


@dataclass
class _Open:
    node: DraftNode
    level: int
    listed: bool = False


def build_outline(outline: Outline, left_out: set[int]) -> tuple[DraftNode, ...]:
    """The tree without the entries whose item (by ``id()``) is in ``left_out``; nothing if
    there is no content at all."""
    entries = [e for e in outline.entries if id(e.item) not in left_out]
    if not entries and outline.chapter is None:
        return ()
    top = outline.chapter
    chapter = DraftNode(
        type=NodeType.CHAPTER,
        content=top.text if top is not None else outline.name,
        source_page=top.item.page if top is not None else 1,
        sources=(top.item,) if top is not None else (),
        marks=top.marks if top is not None else (),
    )
    titles = [_Open(chapter, 0)]
    lines: list[_Open] = []  # the open list items, or one plain line, of the last title
    levels: dict[int, int] = {}  # each title's level, by id() of its node
    for entry in entries:
        if entry.first:
            lines.clear()
        if entry.kind == "title":
            lines.clear()
            if outline.merge_repeats and _merged(titles, entry):
                continue
            while titles[-1].level >= entry.level:
                titles.pop()
            node = _node(entry)
            levels[id(node)] = entry.level
            titles[-1].node.children.append(node)
            titles.append(_Open(node, entry.level))
        elif entry.kind == "text":
            node = _node(entry)
            if not entry.note:
                _close(lines, entry)
            (lines or titles)[-1].node.children.append(node)
            if not entry.note:
                lines.append(_Open(node, entry.level, entry.listed))
        else:  # a picture of a SmartArt diagram goes under its text
            under = lines or titles if entry.listed else titles
            under[-1].node.children.append(_node(entry))
    _name_headings(chapter, levels)
    return (chapter,)


def _node(entry: Entry) -> DraftNode:
    types = {
        "title": NodeType.BLOCK,
        "text": NodeType.LINE,
        "picture": NodeType.IMAGE,
        "table": NodeType.TABLE,
        "chart": NodeType.IMAGE,
    }
    text = entry.caption if entry.kind == "chart" else entry.table or entry.text
    return DraftNode(
        type=types[entry.kind],
        content=text,
        source_page=entry.item.page,
        image_path=entry.item.path if isinstance(entry.item, Image) else None,
        sources=(entry.item,),
        marks=entry.marks,
        graph=entry.graph or None,
    )


def _close(lines: list[_Open], entry: Entry) -> None:
    """Close the lines that ``entry`` does not go under."""
    if not entry.listed:
        lines.clear()
        return
    while lines and lines[-1].listed and lines[-1].level >= entry.level:
        lines.pop()
    if lines and not lines[-1].listed and not lines[-1].node.content.endswith(_ENDS_WITH_COLON):
        lines.pop()


def _merged(titles: list[_Open], entry: Entry) -> bool:
    """The title repeats the open one of its level: it is merged into that one."""
    key = title_key(entry.text)
    for i in range(len(titles) - 1, 0, -1):
        if titles[i].level != entry.level:
            continue
        node = titles[i].node
        if not key or title_key(node.content) != key:
            return False
        del titles[i + 1 :]
        node.last_page = entry.item.page
        node.sources += (entry.item,)
        return True
    return False


def _name_headings(parent: DraftNode, levels: dict[int, int]) -> None:
    titles = [child for child in parent.children if id(child) in levels]
    holding = {levels[id(t)] for t in titles if any(id(c) in levels for c in t.children)}
    for title in titles:
        if levels[id(title)] in holding:
            title.type = NodeType.HEADING
        _name_headings(title, levels)


class OutlineReview:
    """The tree of a PowerPoint or Word import, and the items left out of it. The same calls as
    ``review.Review``, so the review screen and the save need not know which it is."""

    def __init__(self, outline: Outline) -> None:
        self._outline = outline
        places = {id(entry.item): i for i, entry in enumerate(outline.entries)}
        self._removed = tuple(
            sorted(outline.removed, key=lambda r: (r.page, places.get(id(r.item), -1)))
        )
        self._restored: set[int] = set()  # id() of the restored items
        self._nodes = self._build()

    @property
    def pages(self) -> tuple[Page, ...]:
        return ()  # nothing to draw them on

    @property
    def nodes(self) -> tuple[DraftNode, ...]:
        return self._nodes

    @property
    def removed(self) -> tuple[Removed, ...]:
        return self._removed

    @property
    def left_out(self) -> tuple[Removed, ...]:
        return tuple(r for r in self._removed if id(r.item) not in self._restored)

    def is_restored(self, removed: Removed) -> bool:
        return id(removed.item) in self._restored

    def can_remove_again(self, removed: Removed) -> bool:
        return self.is_restored(removed)

    def restore(self, removed: Removed) -> DraftNode | None:
        """Put ``removed`` back in its place; return the node now holding it."""
        self.restore_all([removed])
        return self.node_for(removed.item)

    def restore_all(self, items: Iterable[Removed]) -> None:
        self._restored |= {id(r.item) for r in items}
        self._nodes = self._build()

    def remove_again(self, removed: Removed) -> None:
        self._restored.discard(id(removed.item))
        self._nodes = self._build()

    def remove_all_again(self, items: Iterable[Removed]) -> None:
        self._restored -= {id(r.item) for r in items}
        self._nodes = self._build()

    def node_for(self, item: Item) -> DraftNode | None:
        for top in self._nodes:
            for node in top.walk():
                if any(source is item for source in node.sources):
                    return node
        return None

    def _build(self) -> tuple[DraftNode, ...]:
        return build_outline(self._outline, {id(i) for r in self.left_out for i in r.items})
