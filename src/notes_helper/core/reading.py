"""How long a note takes to read, worked out from its node tree. Must not import Qt.

The reader's header pill shows the estimate ("~25 min read") for the open note; hovering or
focusing it shows the counts behind it ("4,120 words · 139 sections · 12 figures").

The whole note counts, collapsed nodes included, so collapsing never changes the estimate.
It is worked out when the note opens and after Save, never stored.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from notes_helper.core.library import count_label
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.table import node_text

# Lecture notes are dense and studied, not skimmed: slower than the ~200-250 words a
# minute usual for prose.
WORDS_PER_MINUTE: Final = 130
# Time to look at one figure (an image node), on top of reading its caption.
SECONDS_PER_IMAGE: Final = 10

# Node types that start a section of the note: the titles a student scans for.
SECTION_TYPES: Final = frozenset({NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK})


def count_words(text: str) -> int:
    """Words in ``text``: runs between spaces holding at least one letter or digit, so a
    lone bullet or dash is not a word."""
    return sum(1 for token in text.split() if any(c.isalnum() for c in token))


@dataclass(frozen=True)
class ReadingStats:
    words: int  # in every text node and every image caption
    sections: int  # chapter, heading and block nodes
    figures: int  # image nodes

    @property
    def seconds(self) -> float:
        return self.words * 60 / WORDS_PER_MINUTE + self.figures * SECONDS_PER_IMAGE

    @property
    def minutes(self) -> int:
        """Whole minutes, rounded up; 0 for under a minute."""
        # Exact integer arithmetic: a float could round 60.000001 s up to 2 minutes.
        numerator = self.words * 60 + self.figures * SECONDS_PER_IMAGE * WORDS_PER_MINUTE
        per_minute = 60 * WORDS_PER_MINUTE
        if numerator < per_minute:
            return 0
        return -(-numerator // per_minute)

    @property
    def label(self) -> str:
        """ "~25 min read", "~8 h 27 min read" from an hour up, or "<1 min read". The "~"
        says it is an estimate."""
        hours, minutes = divmod(self.minutes, 60)
        if hours == 0:
            return "<1 min read" if minutes == 0 else f"~{minutes} min read"
        return f"~{hours:,} h {minutes} min read" if minutes else f"~{hours:,} h read"

    @property
    def detail(self) -> str:
        """ "4,120 words · 139 sections · 12 figures"."""
        return " · ".join(
            (
                count_label(self.words, "word"),
                count_label(self.sections, "section"),
                count_label(self.figures, "figure"),
            )
        )


EMPTY_STATS: Final = ReadingStats(words=0, sections=0, figures=0)


def reading_stats(forest: Iterable[TreeNode]) -> ReadingStats:
    """The counts for a whole note: every node of ``forest``, however deep."""
    words = sections = figures = 0
    for top in forest:
        for item in top.walk():
            node = item.node
            words += count_words(node_text(node))  # a caption, or a table's cells
            if node.type is NodeType.IMAGE:
                figures += 1
            elif node.type in SECTION_TYPES:
                sections += 1
    return ReadingStats(words=words, sections=sections, figures=figures)
