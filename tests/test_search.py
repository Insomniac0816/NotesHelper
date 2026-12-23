"""In-note search (core/search.py), task 3.3."""

from __future__ import annotations

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.search import (
    Match,
    count_text,
    find_in_text,
    find_matches,
    fold,
    match_at_or_after,
    match_before,
    normalise_query,
    reading_order,
    short_count_text,
    step,
)


def _node(node_id: int, kind: NodeType, text: str, *children: TreeNode) -> TreeNode:
    image = "notes/1/images/cache.png" if kind is NodeType.IMAGE else None
    node = Node(node_id, 1, None, 0, kind, text, Style(), None, image)
    return TreeNode(node, list(children))


def _forest() -> list[TreeNode]:
    return [
        _node(
            1,
            NodeType.CHAPTER,
            "Memory",
            _node(
                2,
                NodeType.BLOCK,
                "Cache memory",
                _node(3, NodeType.LINE, "A cache is small; the CACHE is fast"),
                _node(4, NodeType.IMAGE, "Cache levels"),
            ),
            _node(5, NodeType.LINE, "Main memory"),
        ),
        _node(6, NodeType.CHAPTER, "Disks and cache"),
    ]


def test_blank_query_finds_nothing() -> None:
    assert normalise_query("  \t ") == ""
    assert find_matches(_forest(), "") == []
    assert find_matches(_forest(), "   ") == []
    assert find_in_text("anything", " ") == []


def test_query_is_trimmed_but_inner_spaces_count() -> None:
    assert find_in_text("main memory", "  main memory ") == [(0, 11)]
    assert find_in_text("main  memory", "main memory") == []


def test_matching_ignores_case() -> None:
    assert find_in_text("A cache is small; the CACHE is fast", "Cache") == [(2, 5), (22, 5)]


def test_formulas_with_scripts_are_found_inside_words() -> None:
    assert find_in_text("2H₂ + O₂ → 2H₂O", "H₂O") == [(12, 3)]
    assert find_in_text("Mg²⁺(aq)", "mg²⁺") == [(0, 4)]


def test_matches_do_not_overlap() -> None:
    assert find_in_text("aaaa", "aa") == [(0, 2), (2, 2)]


def test_fold_keeps_indices_for_characters_that_grow() -> None:
    text = "İstanbul STRASSE"
    assert len(fold(text)) == len(text)
    assert find_in_text(text, "strasse") == [(9, 7)]
    assert find_in_text(text, "stanbul") == [(1, 7)]


def test_matches_come_in_reading_order_with_captions() -> None:
    matches = find_matches(_forest(), "cache")
    assert matches == [
        Match(2, 0, 5),
        Match(3, 2, 5),
        Match(3, 22, 5),
        Match(4, 0, 5),  # an image's caption is searched
        Match(6, 10, 5),
    ]
    assert matches[0].end == 5


def test_image_path_is_never_searched() -> None:
    assert find_matches(_forest(), "png") == []
    assert find_matches(_forest(), "images") == []


def test_reading_order_is_depth_first() -> None:
    assert reading_order(_forest()) == {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5}


def test_first_match_from_a_place_wraps_to_the_start() -> None:
    forest = _forest()
    matches, order = find_matches(forest, "cache"), reading_order(forest)
    assert match_at_or_after(matches, order, 1) == 0
    assert match_at_or_after(matches, order, 3) == 1
    assert match_at_or_after(matches, order, 3, 3) == 2
    assert match_at_or_after(matches, order, 3, 22) == 2
    assert match_at_or_after(matches, order, 5) == 4
    assert match_at_or_after(matches, order, 6, 11) == 0  # past the last: wraps
    assert match_at_or_after([], order, 1) is None


def test_last_match_before_a_place_wraps_to_the_end() -> None:
    forest = _forest()
    matches, order = find_matches(forest, "cache"), reading_order(forest)
    assert match_before(matches, order, 5) == 3
    assert match_before(matches, order, 3, 22) == 1
    assert match_before(matches, order, 2) == 4  # before the first: wraps
    assert match_before([], order, 1) is None


def test_unknown_node_counts_as_before_everything() -> None:
    matches, order = find_matches(_forest(), "cache"), reading_order(_forest())
    assert match_at_or_after(matches, order, 99) == 0


def test_step_wraps_both_ways() -> None:
    assert step(0, 3, forward=True) == 1
    assert step(2, 3, forward=True) == 0
    assert step(0, 3, forward=False) == 2


def test_count_text() -> None:
    assert count_text(0, None) == "No matches"
    assert count_text(1, None) == "1 match"
    assert count_text(1200, None) == "1,200 matches"
    assert count_text(12, 2) == "3 of 12"


def test_short_count_text() -> None:
    assert short_count_text(0, None) == "0"
    assert short_count_text(1200, None) == "1,200"
    assert short_count_text(12, 2) == "3/12"
