"""The outline's sections (task 6.3): the pure rules in ``core.sections``."""

from __future__ import annotations

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.sections import (
    Section,
    limit_depth,
    section_at,
    section_ids,
    sections,
)
from notes_helper.core.tree import Tree

C, H, B, L, IMG = NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK, NodeType.LINE, NodeType.IMAGE


def _node(
    id_: int, parent: int | None, position: int, type_: NodeType, text: str, page: int | None = 1
) -> Node:
    return Node(
        id=id_,
        note_id=1,
        parent_id=parent,
        position=position,
        type=type_,
        content=text,
        style=Style(),
        source_page=page,
        image_path=None,
    )


# 1 chapter "Memory"
# ├─ 2 line "CS1234:"
# ├─ 3 heading "Characteristics"
# │  ├─ 4 block "Location"
# │  │  ├─ 5 line "Internal"
# │  │  └─ 6 heading "Under a block" (student-written)
# │  └─ 7 heading "Capacity"
# │     └─ 8 line "Bytes"
# └─ 9 image "Hierarchy"
# 10 chapter "" (empty)
# └─ 11 heading "  Two\n lines "
FOREST: list[TreeNode] = Tree(
    [
        _node(1, None, 0, C, "Memory"),
        _node(2, 1, 0, L, "CS1234:"),
        _node(3, 1, 1, H, "Characteristics", 2),
        _node(4, 3, 0, B, "Location", 3),
        _node(5, 4, 0, L, "Internal", 3),
        _node(6, 4, 1, H, "Under a block", None),
        _node(7, 3, 1, H, "Capacity", 5),
        _node(8, 7, 0, L, "Bytes", 5),
        _node(9, 1, 2, IMG, "Hierarchy"),
        _node(10, None, 1, C, ""),
        _node(11, 10, 0, H, "  Two\n lines "),
    ]
).to_forest()


def _shape(entries: tuple[Section, ...]) -> list[object]:
    return [(s.node_id, _shape(s.children)) if s.children else s.node_id for s in entries]


def test_only_chapters_and_headings_show_nested_as_in_the_note() -> None:
    entries = sections(FOREST)
    # The heading under block 4 moves up under heading 3, the nearest section above it.
    assert _shape(entries) == [(1, [(3, [6, 7])]), (10, [11])]
    assert section_ids(entries) == [1, 3, 6, 7, 10, 11]


def test_entries_carry_type_text_and_page() -> None:
    entries = {s.node_id: s for top in sections(FOREST) for s in top.walk()}
    assert entries[1].type is C and entries[3].type is H
    assert entries[3].text == "Characteristics" and entries[3].page == 2
    assert entries[6].page is None  # written by the student
    assert entries[10].text == "Untitled chapter"
    assert entries[11].text == "Two lines"  # one line, spaces tidied


def test_a_note_with_no_sections_has_no_entries() -> None:
    forest = Tree([_node(1, None, 0, B, "Block"), _node(2, 1, 0, L, "Line")]).to_forest()
    assert sections(forest) == ()
    assert sections([]) == ()


def test_section_at_is_the_last_section_at_or_before_a_node() -> None:
    assert section_at(FOREST, 1) == 1
    assert section_at(FOREST, 2) == 1  # the chapter's kicker line
    assert section_at(FOREST, 5) == 3
    assert section_at(FOREST, 6) == 6
    assert section_at(FOREST, 8) == 7
    assert section_at(FOREST, 9) == 7  # after Capacity in reading order
    assert section_at(FOREST, 11) == 11
    assert section_at(FOREST, 99) is None


def test_section_at_before_any_section_is_none() -> None:
    forest = Tree([_node(1, None, 0, B, "Intro"), _node(2, None, 1, C, "Chapter")]).to_forest()
    assert section_at(forest, 1) is None
    assert section_at(forest, 2) == 2


def test_headings_inside_headings_show_at_any_depth() -> None:
    # 2 > 2.1 > (2.1.1, 2.1.2 > 2.1.2.1), 2.2 > 2.2.1: every level, as nested.
    forest = Tree(
        [
            _node(1, None, 0, C, "2 Databases"),
            _node(2, 1, 0, H, "2.1 Keys"),
            _node(3, 2, 0, H, "2.1.1 Primary"),
            _node(4, 3, 0, L, "Unique per row"),
            _node(5, 2, 1, H, "2.1.2 Foreign"),
            _node(6, 5, 0, H, "2.1.2.1 Cascades"),
            _node(7, 1, 1, H, "2.2 Forms"),
            _node(8, 7, 0, H, "2.2.1 First normal form"),
        ]
    ).to_forest()
    assert _shape(sections(forest)) == [(1, [(2, [3, (5, [6])]), (7, [8])])]


# Outline depth (task 6.15)


def test_outline_depth_lists_chapters_and_that_many_heading_levels() -> None:
    entries = sections(FOREST)
    assert _shape(limit_depth(entries, 0)) == [1, 10]  # chapters only
    assert _shape(limit_depth(entries, 1)) == [(1, [3]), (10, [11])]
    assert _shape(limit_depth(entries, 2)) == _shape(entries)
    assert limit_depth(entries, None) == entries  # all levels


def test_outline_depth_keeps_headings_with_no_chapter_above_them() -> None:
    forest = Tree(
        [_node(1, None, 0, H, "Top"), _node(2, 1, 0, H, "Inner"), _node(3, 2, 0, H, "Deep")]
    ).to_forest()
    assert _shape(limit_depth(sections(forest), 0)) == []
    assert _shape(limit_depth(sections(forest), 2)) == [(1, [2])]
