"""Reading time (core/reading.py) and what the reader shows of a tree (core/outline.py)."""

from __future__ import annotations

from textwrap import dedent

import pytest

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.outline import (
    chapters,
    collapsible_ids,
    decode_ids,
    encode_ids,
    hidden_counts,
    hidden_ids,
    prune_collapsed,
    same_title,
    subtree_size,
    visible_nodes,
)
from notes_helper.core.reading import (
    EMPTY_STATS,
    SECONDS_PER_IMAGE,
    WORDS_PER_MINUTE,
    ReadingStats,
    count_words,
    reading_stats,
)

TYPES = {t.value: t for t in NodeType}


def forest(outline: str) -> tuple[list[TreeNode], dict[str, int]]:
    """Build a forest from an indented outline of ``type: text`` lines (two spaces a
    level). Ids are 1, 2, 3, ... in reading order; ``ids[text]`` gives a node's id."""
    roots: list[TreeNode] = []
    stack: list[tuple[int, TreeNode]] = []
    ids: dict[str, int] = {}
    for number, raw in enumerate(dedent(outline).strip("\n").splitlines(), start=1):
        depth = (len(raw) - len(raw.lstrip(" "))) // 2
        kind, _, text = raw.strip().partition(":")
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1] if stack else None
        node = Node(
            id=number,
            note_id=1,
            parent_id=parent.node.id if parent else None,
            position=len(parent.children) if parent else len(roots),
            type=TYPES[kind],
            content=text.strip(),
            style=Style(),
            source_page=1,
            image_path="a.png" if kind == "image" else None,
        )
        item = TreeNode(node)
        (parent.children if parent else roots).append(item)
        stack.append((depth, item))
        ids[text.strip()] = number
    return roots, ids


NOTE = """
chapter: Chapter 4 Memory
  line: CSNB123 Computer Organization
  heading: Key characteristics
    block: Location
      line: Internal or external
      line: Registers
        line: Inside the processor
    block: Capacity
      line: Bytes or words
      image: Memory hierarchy diagram
  heading: Cache
    line: Small and fast
"""


# Words


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", 0),
        ("   ", 0),
        ("Memory", 1),
        ("Common word lengths are 8, 16, and 32 bits", 9),
        ("\u2022 bullet \u2013 dash", 2),  # a lone bullet or dash is not a word
        ("1 byte = 8 bits", 4),
        ("RAM/ROM", 1),
    ],
)
def test_count_words(text: str, words: int) -> None:
    assert count_words(text) == words


def test_stats_count_every_text_node_and_caption() -> None:
    roots, _ = forest(NOTE)
    stats = reading_stats(roots)
    assert stats.words == 3 + 3 + 2 + 1 + 3 + 1 + 3 + 1 + 3 + 3 + 1 + 3
    assert stats.sections == 5  # 1 chapter, 2 headings, 2 blocks
    assert stats.figures == 1


def test_stats_of_an_empty_note() -> None:
    assert reading_stats([]) == EMPTY_STATS
    assert EMPTY_STATS.label == "<1 min read"
    assert EMPTY_STATS.detail == "0 words · 0 sections · 0 figures"


def test_constants() -> None:
    assert WORDS_PER_MINUTE == 130
    assert SECONDS_PER_IMAGE == 10


@pytest.mark.parametrize(
    ("words", "figures", "label"),
    [
        (0, 0, "<1 min read"),
        (129, 0, "<1 min read"),
        (130, 0, "~1 min read"),  # exactly one minute
        (131, 0, "~2 min read"),  # rounds up
        (0, 5, "<1 min read"),  # 50 s
        (0, 6, "~1 min read"),  # 60 s
        (65, 3, "~1 min read"),  # 30 s + 30 s
        (65, 4, "~2 min read"),  # 30 s + 40 s
        (3250, 0, "~25 min read"),
        (3120, 12, "~26 min read"),  # 24 min + 2 min
        (130 * 1000, 0, "~1,000 min read"),
    ],
)
def test_label_rounds_up_to_whole_minutes(words: int, figures: int, label: str) -> None:
    assert ReadingStats(words=words, sections=0, figures=figures).label == label


def test_detail() -> None:
    stats = ReadingStats(words=4120, sections=139, figures=12)
    assert stats.detail == "4,120 words · 139 sections · 12 figures"
    one = ReadingStats(words=1, sections=1, figures=1)
    assert one.detail == "1 word · 1 section · 1 figure"


def test_collapsing_does_not_change_the_stats() -> None:
    roots, _ = forest(NOTE)
    before = reading_stats(roots)
    hidden = hidden_ids(roots, collapsible_ids(roots))
    assert hidden  # collapsing hides nodes from view ...
    assert reading_stats(roots) == before  # ... but the whole note still counts


# Collapse


def test_subtree_size_and_hidden_counts() -> None:
    roots, ids = forest(NOTE)
    [chapter] = roots
    assert subtree_size(chapter) == 11
    counts = hidden_counts(roots)
    assert counts[ids["Chapter 4 Memory"]] == 11
    assert counts[ids["Location"]] == 3  # its lines and the line under Registers
    assert counts[ids["Registers"]] == 1
    assert ids["Internal or external"] not in counts  # no children: nothing to collapse


def test_hidden_ids_hide_the_whole_subtree() -> None:
    roots, ids = forest(NOTE)
    hidden = hidden_ids(roots, {ids["Key characteristics"]})
    under = {"Location", "Internal or external", "Registers", "Inside the processor"}
    under |= {"Capacity", "Bytes or words", "Memory hierarchy diagram"}
    assert hidden == {ids[name] for name in under}
    assert ids["Key characteristics"] not in hidden  # the collapsed node itself shows


def test_nested_collapse_keeps_inner_state() -> None:
    roots, ids = forest(NOTE)
    collapsed = {ids["Registers"], ids["Key characteristics"]}
    assert ids["Inside the processor"] in hidden_ids(roots, collapsed)
    collapsed.discard(ids["Key characteristics"])  # expand the outer node
    hidden = hidden_ids(roots, collapsed)
    assert hidden == {ids["Inside the processor"]}  # the inner one stays collapsed


def test_visible_nodes_skip_collapsed_subtrees() -> None:
    roots, ids = forest(NOTE)
    shown = [
        (v.item.node.content, v.depth) for v in visible_nodes(roots, {ids["Key characteristics"]})
    ]
    assert shown == [
        ("Chapter 4 Memory", 0),
        ("CSNB123 Computer Organization", 1),
        ("Key characteristics", 1),
        ("Cache", 1),
        ("Small and fast", 2),
    ]


def test_collapse_all_and_prune() -> None:
    roots, ids = forest(NOTE)
    every = collapsible_ids(roots)
    names = {"Chapter 4 Memory", "Key characteristics", "Location", "Registers", "Capacity"}
    assert every == {ids[n] for n in names | {"Cache"}}
    stale = {ids["Location"], ids["Small and fast"], 999}  # a leaf and a deleted node
    assert prune_collapsed(stale, roots) == {ids["Location"]}


def test_chapters_in_reading_order() -> None:
    roots, _ = forest(
        """
        chapter: One
          line: a
        chapter: Two
          heading: h
            chapter: Nested
        """
    )
    assert [c.node.content for c in chapters(roots)] == ["One", "Two", "Nested"]


def test_same_title() -> None:
    assert same_title("Chapter 4  Memory", " chapter 4 memory")
    assert not same_title("Chapter 4", "Chapter 5")


@pytest.mark.parametrize(
    ("stored", "ids"),
    [
        ("3,7,12", {3, 7, 12}),
        ("", set()),
        (None, set()),
        (["3", "7"], {3, 7}),  # how QSettings may read "3,7" back
        ("3, x, 7,,", {3, 7}),
        (5, {5}),
    ],
)
def test_decode_ids(stored: object, ids: set[int]) -> None:
    assert decode_ids(stored) == ids


def test_encode_ids_round_trip() -> None:
    assert encode_ids({12, 3, 7}) == "3,7,12"
    assert decode_ids(encode_ids({1, 2})) == {1, 2}
    assert encode_ids([]) == ""
