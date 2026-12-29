"""Building the node tree from cleaned pages (importer/build.py).

Pages are built by hand (a 960 x 540 slide, top-left origin), so each rule can be checked
on its own. A line is ``0.5 * size`` points wide per character.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

import pytest

from notes_helper.importer.build import BuildResult, DraftNode, build_tree, title_key
from notes_helper.importer.items import (
    BuildConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
)

W, H = 960.0, 540.0
BLACK, RED, GREY, DARK = "#000000", "#c00000", "#5e5a78", "#1f1b3a"
ORANGE, WHITE = "#ffb020", "#ffffff"
CALIBRI_BOLD, ARIAL_BOLD = "Calibri-Bold", "Arial-Bold"


def ln(
    page: int,
    text: str,
    x: float,
    top: float,
    size: float = 20.0,
    *,
    colour: str = BLACK,
    bold: bool = False,
    font: str = "Arial",
    z: int = 10,
) -> Line:
    width = 0.5 * size * len(text)
    return Line(
        page=page,
        text=text,
        box=(x, top, x + width, top + size),
        size=size,
        font=font,
        bold=bold,
        colour=colour,
        opacity=1.0,
        angle=0,
        z=z,
    )


def img(page: int, box: tuple[float, float, float, float], z: int = 0, plain: float = 0.5) -> Image:
    return Image(
        page=page,
        box=box,
        z=z,
        pixel_size=(100, 100),
        digest=f"{box}",
        path=None,
        plain_share=plain,
    )


def doc(*pages: Sequence[Item], removed: Sequence[Removed] = ()) -> ExtractResult:
    return ExtractResult(
        pages=tuple(
            Page(number=i, width=W, height=H, rotation=0, items=tuple(items), scanned=False)
            for i, items in enumerate(pages, start=1)
        ),
        removed=tuple(removed),
    )


def outline(result: BuildResult) -> list[str]:
    """The tree as indented ``type: text @page`` lines."""
    out: list[str] = []

    def walk(node: DraftNode, depth: int) -> None:
        out.append(f"{'  ' * depth}{node.type}: {node.content} @{node.source_page}")
        for child in node.children:
            walk(child, depth + 1)

    for node in result.nodes:
        walk(node, 0)
    return out


def title_page(text: str = "Memory") -> list[Item]:
    return [ln(1, text, 60, 200, 44)]


# --- Paragraphs ------------------------------------------------------------------------


def test_wrapped_lines_join_and_bullets_are_dropped_but_numbering_kept() -> None:
    result = build_tree(
        doc(
            [
                ln(1, "Memory", 60, 40, 40),
                ln(1, "• Short-term memory relies on", 60, 120),
                ln(1, "the prefrontal cortex", 80, 144),
                ln(1, "• Long-term memories last", 60, 175),
                ln(1, "1. Numbered points keep their number", 60, 205),
            ]
        )
    )
    assert outline(result) == [
        "chapter: Memory @1",
        "  line: Short-term memory relies on the prefrontal cortex @1",
        "  line: Long-term memories last @1",
        "  line: 1. Numbered points keep their number @1",
    ]


def test_a_short_line_followed_by_a_longer_one_is_not_a_wrap() -> None:
    result = build_tree(
        doc(
            [
                ln(1, "Storage", 60, 40, 40),
                ln(1, "Tape", 60, 120),
                ln(1, "Optical discs and drives", 60, 144),
            ]
        )
    )
    assert outline(result)[1:] == ["  line: Tape @1", "  line: Optical discs and drives @1"]


def test_titles_broken_by_hand_are_joined() -> None:
    result = build_tree(
        doc(
            [
                ln(1, "Emerging Trends", 60, 170, 52, bold=True),
                ln(1, "in Databases", 60, 230, 52, bold=True),
            ],
            [ln(2, "Body text that is long enough to set the body size.", 60, 100, 14)],
        )
    )
    assert outline(result)[0] == "chapter: Emerging Trends in Databases @1"


def test_a_sentence_that_runs_over_a_page_break_is_one_line() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Location", 60, 40, 26, colour=RED),
                ln(2, "The hippocampus consolidates", 60, 480),
            ],
            [ln(3, "memories over time.", 60, 60), ln(3, "• Sleep helps.", 60, 90)],
        )
    )
    assert outline(result)[1:] == [
        "  block: Location @2",
        "    line: The hippocampus consolidates memories over time. @2",
        "    line: Sleep helps. @3",
    ]


# --- The chapter -----------------------------------------------------------------------


def test_a_chapter_n_title_is_the_chapter_and_text_above_it_goes_under_it() -> None:
    result = build_tree(
        doc(
            [
                ln(1, "CS1234:", 56, 68, 44, bold=True),
                ln(1, "Computer Organization", 56, 115, 44, bold=True),
                ln(1, "Chapter 4", 110, 313, 32),
                ln(1, "Cache Memory", 72, 358, 32),
            ],
            [ln(2, "Body text that is long enough to set the body size.", 60, 100)],
        )
    )
    assert outline(result) == [
        "chapter: Chapter 4 Cache Memory @1",
        "  line: CS1234: Computer Organization @1",
        "  line: Body text that is long enough to set the body size. @2",
    ]


def test_without_a_chapter_name_the_largest_text_on_the_first_page_is_the_chapter() -> None:
    result = build_tree(
        doc(
            [
                ln(1, "COURSE NOTES · 10 TOPICS", 57, 146, 14, bold=True),
                ln(1, "Databases", 57, 170, 52, bold=True),
                ln(1, "From tables to the cloud", 57, 322, 18),
            ]
        )
    )
    assert outline(result) == [
        "chapter: Databases @1",
        "  line: COURSE NOTES · 10 TOPICS @1",
        "  line: From tables to the cloud @1",
    ]


def test_no_text_gives_no_nodes_and_keeps_what_was_removed() -> None:
    earlier = Removed(ln(1, "7", 900, 520, 12), "page_number")
    result = build_tree(doc([img(1, (0, 0, 960, 540))], removed=[earlier]))
    assert result.nodes == ()
    assert result.removed == (earlier,)


# --- Titles, blocks and headings -------------------------------------------------------


def slide(
    page: int, title: str, *parts: tuple[str, list[str]], sub: float = 26, body: float = 22
) -> list[Item]:
    """A slide: a 40 pt title, then dark red bullet subtitles, each with bullets under it."""
    items: list[Item] = [ln(page, title, 56, 42, 40)]
    top = 140.0
    for subtitle, points in parts:
        items.append(ln(page, f"• {subtitle}", 56, top, sub, colour=RED))
        top += sub + 6
        for point in points:
            items.append(ln(page, f"• {point}", 92, top, body))
            top += body + 6
    return items


def test_slide_title_subtitles_and_bullets_make_headings_blocks_and_lines() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(
                2,
                "Key Characteristics",
                ("Location", ["Internal or external"]),
                ("Capacity", ["Bytes or words"]),
            ),
            # Auto-fit set this slide larger: the subtitle is 28 pt here, the body 24 pt.
            slide(
                3,
                "Key Characteristics",
                ("Unit of transfer", ["Bits read at a time"]),
                sub=28,
                body=24,
            ),
        )
    )
    assert outline(result) == [
        "chapter: Memory @1",
        "  heading: Key Characteristics @2",
        "    block: Location @2",
        "      line: Internal or external @2",
        "    block: Capacity @2",
        "      line: Bytes or words @2",
        # The title repeated on the next slide is merged into this one.
        "    block: Unit of transfer @3",
        "      line: Bits read at a time @3",
    ]


def test_a_slide_title_with_only_lines_is_a_heading_like_the_others_in_its_style() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Memory Types", ("Cache", ["Small and fast"])),
            [ln(3, "Memory Speed", 56, 42, 40), ln(3, "• Registers are fastest", 92, 140, 22)],
        )
    )
    assert "  heading: Memory Speed @3" in outline(result)


def test_titles_with_only_lines_under_the_chapter_are_blocks() -> None:
    result = build_tree(doc(title_page(), slide(2, "Location", ("Internal", ["Main memory"]))[1:]))
    assert outline(result) == [
        "chapter: Memory @1",
        "  block: Internal @2",
        "    line: Main memory @2",
    ]


def test_slide_titles_are_one_level_when_their_colour_and_size_change() -> None:
    def titled(page: int, title: str, size: float, colour: str, *rest: Item) -> list[Item]:
        font = "TwCenMT-Condensed"
        return [ln(page, title, 88, 86, size, colour=colour, font=font), *rest]

    result = build_tree(
        doc(
            title_page(),
            titled(
                2,
                "FINDING THE PHONE",
                44,
                "#0d0d0d",
                ln(2, "Imagine a class of 100 students.", 91, 146),
            ),
            titled(
                3,
                "BEST AND WORST CASE",
                36,
                "#00b050",
                ln(3, "Best-case", 505, 138, 32, colour="#1cade4"),
                ln(3, "The first student has the phone.", 92, 180, 18),
            ),
            titled(4, "BIG O", 50, "#7030a0", ln(4, "Big O describes growth.", 96, 150, 18)),
        )
    )
    assert [
        line for line in outline(result) if line.startswith("  ") and not line.startswith("   ")
    ] == [
        "  heading: FINDING THE PHONE @2",
        "  heading: BEST AND WORST CASE @3",
        "  heading: BIG O @4",
    ]


def test_a_coloured_title_at_body_size_holds_the_smaller_lines_after_it() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Key Characteristics", 56, 42, 40),
                ln(2, "• Access method", 56, 144, 28, colour=RED),
                ln(2, "• Sequential access", 92, 173, 24),
                ln(2, "• Direct access", 92, 199, 24),
                ln(2, "Sequential", 92, 307, 24, colour="#aa5107"),
                ln(2, "• Memory is organized into records", 91, 333, 20),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  heading: Key Characteristics @2",
        "    block: Access method @2",
        "      line: Sequential access @2",
        "      line: Direct access @2",
        "      block: Sequential @2",
        "        line: Memory is organized into records @2",
    ]


def test_a_run_of_short_lines_in_one_style_are_lines_not_titles() -> None:
    labels = [("Tables", 568, 122), ("Cloud", 554, 338), ("SQL", 864, 93), ("Security", 871, 396)]
    result = build_tree(
        doc(
            [ln(1, "Databases", 57, 170, 52, bold=True)]
            + [ln(1, t, x, y, 13, bold=True) for t, x, y in labels]
        )
    )
    assert outline(result)[1:] == [f"  line: {t} @1" for t, _, _ in labels]


def test_a_kicker_label_names_the_section_and_card_labels_are_siblings() -> None:
    def kicked(page: int, title: str, body: str) -> list[Item]:
        return [
            ln(
                page,
                "01 · INTRODUCTION",
                51,
                31,
                11,
                bold=True,
                colour="#ffffff",
                font="Calibri-Bold",
            ),
            ln(page, title, 43, 54, 30, bold=True, colour=DARK, font="Arial-Bold"),
            ln(page, body, 43, 101, 15, colour=GREY, font="Calibri"),
        ]

    result = build_tree(
        doc(
            [ln(1, "Databases", 57, 170, 52, bold=True)],
            [
                *kicked(
                    2,
                    "What is a Database?",
                    "An organized collection of data that can be easily accessed and managed",
                ),
                ln(2, "REAL EXAMPLE", 756, 177, 11, bold=True, colour=ORANGE, font=CALIBRI_BOLD),
                ln(
                    2, "Your student portal", 694, 205, 17, bold=True, colour=WHITE, font=ARIAL_BOLD
                ),
                ln(2, "The portal asks the database for your record.", 694, 238, 13.5, colour=GREY),
                ln(2, "WHY IT MATTERS", 43, 461, 12, bold=True, colour=GREY, font=CALIBRI_BOLD),
                ln(2, "Organized", 212, 461, 12, bold=True, colour=DARK, font=CALIBRI_BOLD),
                ln(2, "Fast", 360, 461, 12, bold=True, colour=DARK, font=CALIBRI_BOLD),
            ],
            kicked(
                3,
                "Key Concepts",
                "Four words you will hear in every single database class from now on",
            ),
        )
    )
    assert outline(result) == [
        "chapter: Databases @1",
        "  heading: 01 · INTRODUCTION @2",
        "    block: What is a Database? @2",
        "      line: An organized collection of data that can be easily accessed and managed @2",
        "      block: REAL EXAMPLE @2",
        "        block: Your student portal @2",
        "          line: The portal asks the database for your record. @2",
        "      block: WHY IT MATTERS @2",
        "        line: Organized @2",
        "        line: Fast @2",
        # The kicker repeated on the next slide is merged: its title goes beside the first.
        "    block: Key Concepts @3",
        "      line: Four words you will hear in every single database class from now on @3",
    ]
    assert find(result, "01 · INTRODUCTION").page_range == (2, 3)


def test_numbered_sub_headings_under_a_heading_stay_headings() -> None:
    result = build_tree(
        doc(
            [ln(1, "Databases", 60, 60, 28, bold=True)],
            [
                ln(2, "2. Normalisation", 60, 60, 20, bold=True),
                ln(2, "2.1 First normal form", 60, 100, 16, bold=True),
                ln(2, "Example", 60, 130, 12, bold=True),
                ln(
                    2,
                    "A phone column holding two numbers breaks the first normal form.",
                    60,
                    150,
                    11,
                ),
                ln(2, "2.2 Second normal form", 60, 200, 16, bold=True),
                ln(
                    2,
                    "Every non-key column depends on the whole key, not on part of it.",
                    60,
                    225,
                    11,
                ),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  heading: 2. Normalisation @2",
        "    heading: 2.1 First normal form @2",
        "      block: Example @2",
        "        line: A phone column holding two numbers breaks the first normal form. @2",
        "    heading: 2.2 Second normal form @2",
        "      line: Every non-key column depends on the whole key, not on part of it. @2",
    ]


# --- Lines under lines -----------------------------------------------------------------


def test_an_indented_bullet_is_a_sub_point_of_the_bullet_above() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "• Capacity", 56, 140, 26, colour=RED),
                ln(2, "• Internal capacity is in bytes", 92, 170, 22),
                ln(2, "• Word lengths are 8 and 16 bits", 128, 200, 19),
                ln(2, "• External capacity is in bytes", 92, 230, 22),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  block: Capacity @2",
        "    line: Internal capacity is in bytes @2",
        "      line: Word lengths are 8 and 16 bits @2",
        "    line: External capacity is in bytes @2",
    ]


def test_numbered_points_after_a_colon_are_its_children() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "A table is in 2NF when it is in 1NF and:", 60, 100),
                ln(2, "a) every column depends on the key", 60, 130),
                ln(2, "b) no column depends on part of it", 60, 160),
                ln(2, "This removes repeated data.", 60, 190),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  line: A table is in 2NF when it is in 1NF and: @2",
        "    line: a) every column depends on the key @2",
        "    line: b) no column depends on part of it @2",
        "  line: This removes repeated data. @2",
    ]


def test_a_block_runs_onto_the_next_page_and_each_node_keeps_its_page() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Location", 60, 400, 24, bold=True),
                ln(2, "Internal memory is main memory.", 60, 440),
            ],
            [ln(3, "Registers sit inside the processor.", 60, 60)],
        )
    )
    assert outline(result)[1:] == [
        "  block: Location @2",
        "    line: Internal memory is main memory. @2",
        "    line: Registers sit inside the processor. @3",
    ]
    for node in result.nodes[0].walk():
        assert {item.page for item in node.sources} == {node.source_page}


# --- Repeated slide titles -------------------------------------------------------------


def find(result: BuildResult, text: str) -> DraftNode:
    return next(n for top in result.nodes for n in top.walk() if n.content == text)


def test_a_repeated_slide_title_is_one_node_with_its_page_range_and_both_copies() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Memory Types", ("Cache", ["Small and fast"])),
            slide(3, "Memory Types (cont.)", ("Disk", ["Large and slow"])),
            slide(4, "Memory Types", ("Tape", ["Larger and slower"])),
        )
    )
    assert outline(result) == [
        "chapter: Memory @1",
        "  heading: Memory Types @2",
        "    block: Cache @2",
        "      line: Small and fast @2",
        "    block: Disk @3",
        "      line: Large and slow @3",
        "    block: Tape @4",
        "      line: Larger and slower @4",
    ]
    merged = find(result, "Memory Types")
    assert merged.page_range == (2, 4)
    assert [(line.page, line.text) for line in merged.sources if isinstance(line, Line)] == [
        (2, "Memory Types"),
        (3, "Memory Types (cont.)"),
        (4, "Memory Types"),
    ]
    assert find(result, "Cache").page_range == (2, 2)


@pytest.mark.parametrize(
    "repeat",
    [
        "MEMORY TYPES",
        "Memory Types (cont.)",
        "Memory Types (Cont\u2026)",
        "Memory Types cont'd",
        "Memory Types \u2013 continued",
        "Memory Types, contd.",
        "Memory Types [continued]",
        "Memory Types (2)",
        "Memory Types (1/2)",
        "Memory Types (2 of 3)",
        "Memory Types (Part 2)",
        "Memory Types (cont.) (2)",
    ],
)
def test_titles_that_differ_only_by_a_continued_marker_merge(repeat: str) -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Memory Types", ("Cache", ["Small and fast"])),
            slide(3, repeat, ("Disk", ["Large and slow"])),
        )
    )
    assert [line for line in outline(result) if "heading" in line] == ["  heading: Memory Types @2"]


@pytest.mark.parametrize(
    "other", ["Memory Types Compared", "Memory Typesetting", "Memory (2)", "Discontinued Types"]
)
def test_titles_with_other_words_do_not_merge(other: str) -> None:
    assert title_key(other) != title_key("Memory Types")
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Memory Types", ("Cache", ["Small and fast"])),
            slide(3, other, ("Disk", ["Large and slow"])),
        )
    )
    assert find(result, "Memory Types").page_range == (2, 2)


def test_title_key_ignores_case_punctuation_and_markers_but_keeps_a_lone_marker_empty() -> None:
    assert title_key("Key Characteristics (Cont.)") == "key characteristics"
    assert title_key("01 · INTRODUCTION") == "01 introduction"
    assert title_key("Continued") == ""
    assert title_key("Model 2") == "model 2"  # numbers outside brackets are words


def test_a_different_slide_title_in_between_stops_the_merge() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Cache", ("Levels", ["L1, L2 and L3"])),
            slide(3, "Disk", ("Platters", ["Spinning"])),
            slide(4, "Cache", ("Policies", ["Write back"])),
        )
    )
    assert [line for line in outline(result) if line.startswith("  heading")] == [
        "  heading: Cache @2",
        "  heading: Disk @3",
        "  heading: Cache @4",
    ]


def test_a_title_repeated_on_the_same_page_is_not_merged() -> None:
    items = [
        ln(2, "Cache", 56, 42, 40),
        ln(2, "• Levels", 56, 140, 26, colour=RED),
        ln(2, "• L1, L2 and L3", 92, 172, 22),
        ln(2, "Cache", 56, 260, 40),
        ln(2, "• Policies", 56, 340, 26, colour=RED),
        ln(2, "• Write back", 92, 372, 22),
    ]
    result = build_tree(doc(title_page(), items))
    assert [n.page_range for n in result.nodes[0].children] == [(2, 2), (2, 2)]


def test_after_a_repeat_a_sub_block_goes_beside_the_one_before_it() -> None:
    # As in a slide export: "Access method" holds "Sequential" on one slide and "Direct",
    # in the same style, on the next slide under the repeated slide title.
    def sub(page: int, text: str, top: float) -> Line:
        return ln(page, text, 56, top, 24, bold=True)

    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Key Characteristics", 56, 42, 40),
                ln(2, "• Access method", 56, 140, 26, colour=RED),
                ln(2, "• Sequential access", 92, 172, 22),
                sub(2, "Sequential", 220),
                ln(2, "• Records are read in order", 92, 252, 22),
            ],
            [
                ln(3, "Key Characteristics", 56, 42, 40),
                sub(3, "Direct", 140),
                ln(3, "• Jump near the record, then search", 92, 172, 22),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  heading: Key Characteristics @2",
        "    block: Access method @2",
        "      line: Sequential access @2",
        "      block: Sequential @2",
        "        line: Records are read in order @2",
        "      block: Direct @3",
        "        line: Jump near the record, then search @3",
    ]


def test_a_subtitle_repeated_at_the_top_of_the_slide_is_merged_too() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Key Characteristics", ("Physical type", ["Semiconductor"])),
            slide(3, "Key Characteristics (Cont.)", ("Physical type", ["Magnetic"])),
        )
    )
    assert outline(result)[1:] == [
        "  heading: Key Characteristics @2",
        "    block: Physical type @2",
        "      line: Semiconductor @2",
        "      line: Magnetic @3",
    ]
    assert find(result, "Physical type").page_range == (2, 3)


def test_lines_right_after_a_repeat_go_under_the_merged_title() -> None:
    result = build_tree(
        doc(
            title_page(),
            slide(2, "Memory Types", ("Cache", ["Small and fast"])),
            [ln(3, "Memory Types (cont.)", 56, 42, 40), ln(3, "• Disks are slower", 56, 140, 22)],
        )
    )
    assert outline(result)[1:] == [
        "  heading: Memory Types @2",
        "    block: Cache @2",
        "      line: Small and fast @2",
        "    line: Disks are slower @3",
    ]


def test_the_merge_can_be_turned_off() -> None:
    pages = (
        title_page(),
        slide(2, "Memory Types", ("Cache", ["Small and fast"])),
        slide(3, "Memory Types", ("Disk", ["Large and slow"])),
    )
    result = build_tree(doc(*pages), BuildConfig(merge_repeated_titles=False))
    assert [line for line in outline(result) if "heading" in line] == [
        "  heading: Memory Types @2",
        "  heading: Memory Types @3",
    ]


def test_a_handout_with_numbered_headings_is_unchanged_by_the_merge() -> None:
    pages = (
        [ln(1, "Normalisation", 72, 72, 28, bold=True), ln(1, "Why we split tables.", 72, 120)],
        [
            ln(2, "1. First normal form", 72, 72, 18, bold=True),
            ln(2, "Each cell holds one value.", 72, 100, 11),
            ln(2, "1.1 Atomic values", 72, 130, 14, bold=True),
            ln(2, "No lists in a cell.", 72, 150, 11),
        ],
        [
            ln(3, "1.2 Repeating groups", 72, 72, 14, bold=True),
            ln(3, "Move them to their own table.", 72, 92, 11),
            ln(3, "2. Second normal form", 72, 130, 18, bold=True),
            ln(3, "Every column needs the whole key.", 72, 158, 11),
        ],
    )
    merged = build_tree(doc(*pages))
    unmerged = build_tree(doc(*pages), BuildConfig(merge_repeated_titles=False))
    assert outline(merged) == outline(unmerged)
    assert all(n.last_page is None for n in merged.nodes[0].walk())


# --- Pictures --------------------------------------------------------------------------


def test_pictures_go_before_the_title_below_them_or_after_the_lines_above() -> None:
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "What is a Database?", 43, 54, 30, bold=True),
                ln(
                    2,
                    "An organized collection of data that can be easily accessed and managed",
                    43,
                    101,
                    15,
                ),
                img(2, (54, 147, 298, 362)),
                ln(2, "Without a database", 111, 362, 16, bold=True, colour="#f25c5c"),
                ln(2, "Papers everywhere.", 55, 388, 13),
                img(2, (414, 140, 619, 359)),
                ln(2, "With a database", 464, 362, 16, bold=True, colour="#1fb386"),
                ln(2, "One organized place.", 414, 388, 13),
                img(2, (700, 300, 900, 500)),
            ],
        )
    )
    assert outline(result)[1:] == [
        "  heading: What is a Database? @2",
        "    line: An organized collection of data that can be easily accessed and managed @2",
        "    image:  @2",
        "    block: Without a database @2",
        "      line: Papers everywhere. @2",
        "    image:  @2",
        "    block: With a database @2",
        "      line: One organized place. @2",
        "      image:  @2",
    ]


def image_sources(result: BuildResult) -> list[Item]:
    return [n.sources[0] for n in result.nodes[0].walk() if n.type == "image"]


def card(page: int, x: float, top: float, z: int) -> list[Item]:
    """A card's title and its text, drawn on top of whatever is at ``z``."""
    return [
        ln(page, "Relational", x + 140, top + 24, 17, bold=True, z=z + 1),
        ln(page, "Rows and columns.", x + 140, top + 56, 12.5, z=z + 2),
    ]


def test_a_badge_and_a_plain_card_panel_are_flagged_and_other_pictures_kept() -> None:
    panel = img(2, (30, 130, 330, 320), z=1, plain=1.0)  # blank, behind a card
    illustration = img(2, (600, 80, 870, 380), z=2)
    badge = img(2, (800, 95, 960, 145), z=3)  # a pill, partly over the illustration
    earlier = Removed(ln(2, "2", 900, 520, 12), "page_number")
    result = build_tree(
        doc(
            title_page(),
            [
                panel,
                *card(2, 30, 130, z=1),
                illustration,
                badge,
                ln(2, "SQL", 860, 113, 13, bold=True, z=6),
            ],
            removed=[earlier],
        )
    )
    assert [(r.item, r.reason) for r in result.removed] == [
        (earlier.item, "page_number"),
        (panel, "decorative_image"),
        (badge, "decorative_image"),
    ]
    assert image_sources(result) == [illustration]


def test_a_card_on_a_picture_that_is_not_plain_keeps_the_picture() -> None:
    drawn = img(2, (30, 130, 330, 320), z=1, plain=0.9)  # boxes and lines in the picture
    result = build_tree(doc(title_page(), [drawn, *card(2, 30, 130, z=1)]))
    assert image_sources(result) == [drawn]


def test_a_plain_panel_behind_lines_in_one_style_is_kept() -> None:
    box = img(2, (130, 260, 225, 350), z=1, plain=1.0)  # a diagram box with its label
    result = build_tree(
        doc(
            title_page(),
            [
                box,
                ln(2, "Level 1", 148, 272, 18, colour="#ffffff", z=2),
                ln(2, "Cache", 151, 316, 18, colour="#ffffff", z=3),
            ],
        )
    )
    assert image_sources(result) == [box]


def test_a_diagram_with_labels_on_top_stays_an_image() -> None:
    outer = img(2, (301, 235, 437, 351), z=1)  # one shape drawn as two pictures
    inner = img(2, (328, 273, 410, 319), z=2)
    photo = img(2, (500, 150, 900, 450), z=3)  # large, with one label on it
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Single Cache", 56, 40, 40),
                outer,
                inner,
                ln(2, "Cache", 344, 286, 18, colour="#ffffff", z=4),
                photo,
                ln(2, "Main Memory", 650, 290, 18, z=5),
            ],
        )
    )
    assert [r for r in result.removed if r.reason == "decorative_image"] == []
    assert image_sources(result) == [outer, inner, photo]


def test_an_equation_picture_keeps_its_text_as_the_caption_where_it_was_read() -> None:
    equation = dataclasses.replace(img(2, (300, 150, 500, 200), z=5), caption="lim x→2 x² = 4")
    result = build_tree(
        doc(
            title_page(),
            [
                ln(2, "Limits", 56, 40, 40),
                ln(2, "One has", 56, 110),
                equation,
                ln(2, "by the product rule.", 56, 230),
            ],
        )
    )
    block = result.nodes[0].children[0]
    assert [(n.type, n.content) for n in block.children] == [
        ("line", "One has"),
        ("image", "lim x→2 x² = 4"),
        ("line", "by the product rule."),
    ]


# Numbered sections, wrapped text and formulas (task 9.15)


def paper(*pages: Sequence[Item]) -> ExtractResult:
    """Pages taller than wide: a document, not slides."""
    result = doc(*pages)
    tall = tuple(dataclasses.replace(p, width=600.0, height=800.0) for p in result.pages)
    return dataclasses.replace(result, pages=tall)


def prose(page: int, top: float, count: int = 3) -> list[Item]:
    """A paragraph of ``count`` full lines."""
    text = "plain words that go on to the very end of the line here"
    return [ln(page, text if i else text.capitalize(), 60, top + 14 * i, 12) for i in range(count)]


def test_numbered_titles_of_a_document_are_its_headings() -> None:
    pages = [
        [
            ln(1, "1. Numbers", 60, 40, 16, bold=True),
            *prose(1, 70),
            ln(1, "1.1. Kinds of numbers", 60, 140, 12, bold=True),
            *prose(1, 170),
        ],
        [ln(2, "2. Functions", 60, 40, 16, bold=True), *prose(2, 70)],
    ]

    def titles(*all_pages: list[Item]) -> list[str]:
        lines = outline(build_tree(paper(*all_pages)))
        return [line for line in lines if "plain words" not in line.lower()]

    course = [ln(1, "Calculus", 60, 10, 26, bold=True), *pages[0]]
    assert titles(course, pages[1]) == [
        "chapter: Calculus @1",
        "  heading: 1. Numbers @1",
        "    heading: 1.1. Kinds of numbers @1",
        "  heading: 2. Functions @2",
    ]
    # With no title over them, the sections are the chapters.
    assert titles(*pages) == [
        "chapter: 1. Numbers @1",
        "  heading: 1.1. Kinds of numbers @1",
        "chapter: 2. Functions @2",
    ]


def test_a_numbered_list_on_a_slide_is_not_sections() -> None:
    slide = [
        ln(1, "Steps", 60, 30, 36, bold=True),
        ln(1, "1. Plan the work", 60, 120, 20, bold=True),
        ln(1, "2. Do the work", 60, 160, 20, bold=True),
        ln(1, "3. Check the work", 60, 200, 20, bold=True),
    ]
    nodes = [n for top in build_tree(doc(slide)).nodes for n in top.walk()]
    (steps,) = [n for n in nodes if n.content == "Steps"]
    assert [c.content for c in steps.children] == [
        "1. Plan the work",
        "2. Do the work",
        "3. Check the work",
    ]


def test_a_chapter_label_joins_the_title_under_it() -> None:
    page = [ln(1, "Chapter 3", 60, 40, 18), ln(1, "Limits", 60, 66, 26, bold=True), *prose(1, 130)]
    assert build_tree(paper(page)).nodes[0].content == "Chapter 3 Limits"


def test_a_wrapped_hyphen_goes_only_when_the_whole_word_is_elsewhere() -> None:
    def joined(other: str) -> str:
        wrapped = [
            ln(1, "This is a long sentence that is about how a separ-", 60, 40, 12),
            ln(1, "ation of the parts can be told from the whole of it", 60, 54, 12),
        ]
        nodes = build_tree(paper([*wrapped, ln(1, other, 60, 200, 12)])).nodes
        return next(n.content for top in nodes for n in top.walk() if "sentence" in n.content)

    assert "a separation of" in joined("The separation is clean.")
    assert "a separ-ation of" in joined("Nothing else is said.")


def test_two_equations_under_each_other_stay_two_lines() -> None:
    page = [ln(1, "f(x) = x + 2", 60, 40, 12), ln(1, "g(x) = x + 3", 60, 54, 12), *prose(1, 120)]
    texts = [n.content for top in build_tree(paper(page)).nodes for n in top.walk()]
    assert any(t.endswith("f(x) = x + 2") for t in texts)
    assert "g(x) = x + 3" in texts


def test_pieces_of_a_formula_are_not_titles() -> None:
    page = [
        *prose(1, 40),
        ln(1, "lim", 100, 110, 16),
        ln(1, "x\u21920", 100, 128, 9),
        *prose(1, 160),
    ]
    nodes = [n for top in build_tree(paper(page)).nodes[0:] for n in top.walk()]
    assert all(n.type not in ("heading", "block") for n in nodes if n.content.startswith("lim"))


def test_a_table_is_a_node_under_its_title() -> None:
    cells = '{"header": true, "rows": [["Name", "Count"], ["Apple", "3"]]}'
    table = dataclasses.replace(ln(1, "Name Count Apple 3", 60, 150), table=cells)
    slide = [ln(1, "Fruit", 60, 30, 36, bold=True), ln(1, "A list", 60, 100), table]
    nodes = [n for top in build_tree(doc(slide)).nodes for n in top.walk()]
    (found,) = [n for n in nodes if n.type == "table"]
    assert found.content == cells
    (title,) = [n for n in nodes if n.content == "Fruit"]
    assert found in title.children


def test_the_last_text_of_a_slide_is_no_title_of_the_next() -> None:
    first = [
        ln(1, "Step one", 60, 30, 36, bold=True),
        ln(1, "Some text to read here", 60, 120, 20),
        ln(1, "Size = 24", 60, 300, 28),
    ]
    second = [ln(2, "Step two", 60, 30, 36, bold=True), ln(2, "More text to read", 60, 120, 20)]
    nodes = [n for top in build_tree(doc(first, second)).nodes for n in top.walk()]
    (last,) = [n for n in nodes if n.content == "Size = 24"]
    assert (last.type, last.children) == ("line", [])
