"""Text rules for editing a note in place (task 4.1). Must not import Qt."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree, diff

# Bullet marks a pasted list may carry. "•" counts with or without a space after it;
# "-" and "*" only with one, so "-5 °C" and "*args" stay as they are. Numbering such as
# "1." is real content and is kept.
_BULLET: Final = re.compile(r"^(?:•\s*|[-*]\s+)")
_LINE_BREAKS: Final = re.compile(r"\r\n|[\n\r\u2028\u2029\v\f\x1c\x1d\x1e\x85]")


def pasted_lines(text: str) -> list[str]:
    """The non-empty lines of pasted text, each without a leading bullet mark and the
    spaces around it."""
    lines = []
    for raw in _LINE_BREAKS.split(text):
        line = _BULLET.sub("", raw.strip()).strip()
        if line:
            lines.append(line)
    return lines


# Typing "# " at the start of a node makes it a heading (task 6.6). The only Markdown
# trigger: "1. ", "- " and "> " stay text, as there are no list or quote types.
HEADING_MARK: Final = "# "
_HEADING_MARK_TYPES: Final = frozenset({NodeType.CHAPTER, NodeType.BLOCK, NodeType.LINE})


def heading_mark(content: str, type: NodeType) -> str | None:
    """The text a node of ``type`` keeps when ``content`` starting with "# " turns it into
    a heading, or None if it stays as it is (no mark, already a heading, a picture's
    caption or a table)."""
    if type not in _HEADING_MARK_TYPES or not content.startswith(HEADING_MARK):
        return None
    return content[len(HEADING_MARK) :]


def is_multiline(text: str) -> bool:
    """True if pasting ``text`` should make one node per line: it holds more than one
    non-empty line."""
    return len(pasted_lines(text)) > 1


def one_line(text: str) -> str:
    """``text`` as a single line: line breaks become spaces, runs of spaces one space,
    and the ends trimmed. For the note title."""
    return " ".join(text.split())


@dataclass(frozen=True)
class EditSummary:
    """How an edited tree differs from the saved one, by node id."""

    added: frozenset[int]  # new nodes
    edited: frozenset[int]  # text, formatting, type, style or picture changed, or moved
    removed: frozenset[int]  # saved nodes that are gone

    @property
    def marked(self) -> frozenset[int]:
        """The nodes on the page that differ from the saved note."""
        return self.added | self.edited

    @property
    def empty(self) -> bool:
        return not (self.added or self.edited or self.removed)

    @property
    def text(self) -> str:
        """ "2 edited, 1 added, 3 removed", leaving out what is 0; "no changes"."""
        parts = [
            f"{len(ids):,} {word}"
            for ids, word in (
                (self.edited, "edited"),
                (self.added, "added"),
                (self.removed, "removed"),
            )
            if ids
        ]
        return ", ".join(parts) if parts else "no changes"


def edit_summary(saved: Tree, edited: Tree) -> EditSummary:
    """What changed from ``saved`` to ``edited``. A node that only shifted among its
    siblings (because one was added or removed near it) does not count as edited."""
    added: set[int] = set()
    changed: set[int] = set()
    removed: set[int] = set()
    for node_id, node in diff(saved, edited).items():
        if node is None:
            removed.add(node_id)
        elif node_id not in saved:
            added.add(node_id)
        else:
            old = saved[node_id]
            if (old.content, old.marks, old.type, old.style, old.image_path, old.parent_id) != (
                node.content,
                node.marks,
                node.type,
                node.style,
                node.image_path,
                node.parent_id,
            ):
                changed.add(node_id)
    return EditSummary(frozenset(added), frozenset(changed), frozenset(removed))
