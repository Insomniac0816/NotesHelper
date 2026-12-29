"""Removing watermarks, headers, footers, page numbers, repeated images and tables of
contents (importer/clean.py).

Most tests build pages by hand (a 720 x 540 slide, top-left origin), so each rule can be
checked on its own. One test runs a synthetic PDF through the extractor first.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import (
    CleanConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
)
from pdf_builder import PageSpec, build_pdf

W, H = 720.0, 540.0
# Distinct slide titles: numbered ones ("Topic 3" on page 3) would follow the page index.
NAMES: tuple[str, ...] = (
    "",
    "Alpha",
    "Bravo",
    "Charlie",
    "Delta",
    "Echo",
    "Foxtrot",
    "Golf",
    "Hotel",
)
NAMES += ("India", "Juliet", "Kilo", "Lima", "Mike")


def line(
    page: int,
    text: str,
    x: float,
    top: float,
    size: float = 20.0,
    *,
    right: float | None = None,
    opacity: float = 1.0,
    angle: int = 0,
) -> Line:
    """A line starting at ``x``, or ending at ``right`` if given (right-aligned)."""
    width = 0.5 * size * len(text)
    x0 = right - width if right is not None else x
    return Line(
        page=page,
        text=text,
        box=(x0, top, x0 + width, top + size),
        size=size,
        font="Arial",
        bold=False,
        colour="#000000",
        opacity=opacity,
        angle=angle,
        z=0,
    )


def image(page: int, box: tuple[float, float, float, float], digest: str = "logo") -> Image:
    return Image(page=page, box=box, z=0, pixel_size=(100, 100), digest=digest, path=None)


def doc(*pages: Sequence[Item], removed: Sequence[Removed] = ()) -> ExtractResult:
    return ExtractResult(
        pages=tuple(
            Page(number=i, width=W, height=H, rotation=0, items=tuple(items), scanned=False)
            for i, items in enumerate(pages, start=1)
        ),
        removed=tuple(removed),
    )


def body(page: int, *texts: str) -> list[Item]:
    """Body lines down the middle of the slide."""
    return [line(page, text, 60, 150 + 40 * i) for i, text in enumerate(texts)]


def kept(result: ExtractResult) -> list[list[str]]:
    return [[i.text if isinstance(i, Line) else "<image>" for i in p.items] for p in result.pages]


def removed(result: ExtractResult) -> list[tuple[int, str, str]]:
    return [(r.page, r.reason, r.content) for r in result.removed]


def footer_deck(pages: int, *, footer_from: int = 1) -> ExtractResult:
    """Slides with a footer, a year and a page number at the bottom."""
    slides = []
    for n in range(1, pages + 1):
        items = [line(n, f"Slide {n} title", 60, 60, 36), *body(n, f"Point on slide {n}")]
        if n >= footer_from:
            items += [
                line(n, "2020", 50, 520, 12),
                line(n, "Data Structures | Faculty Notes", 200, 520, 12),
                line(n, str(n), 0, 505, 30, right=700),
            ]
        slides.append(items)
    return doc(*slides)


# --- Footers, headers and page numbers -------------------------------------------------


def test_footer_year_and_page_numbers_are_removed_with_reasons() -> None:
    result = clean(footer_deck(4))
    assert kept(result) == [[f"Slide {n} title", f"Point on slide {n}"] for n in range(1, 5)]
    for n in range(1, 5):
        assert (n, "page_number", str(n)) in removed(result)
        assert (n, "footer", "2020") in removed(result)
        assert (n, "footer", "Data Structures | Faculty Notes") in removed(result)


def test_footer_missing_on_the_title_slide_is_still_found() -> None:
    result = clean(footer_deck(5, footer_from=2))
    assert all(len(texts) == 2 for texts in kept(result))
    assert [r.page for r in result.removed if r.reason == "page_number"] == [2, 3, 4, 5]


def test_right_aligned_page_numbers_with_more_digits_still_line_up() -> None:
    result = clean(footer_deck(12))
    assert [r.content for r in result.removed if r.reason == "page_number"] == [
        str(n) for n in range(1, 13)
    ]


def test_page_number_that_moved_on_one_page_is_still_a_page_number() -> None:
    deck = [[*body(n, f"Point {n}"), line(n, str(n), 0, 505, 30, right=700)] for n in (1, 2, 3)]
    deck.append([*body(4, "Point 4"), line(4, "4", 0, 512, 30, right=730)])  # lower, off edge
    result = clean(doc(*deck))
    assert [r.page for r in result.removed if r.reason == "page_number"] == [1, 2, 3, 4]


def test_page_x_of_y_counts_as_a_page_number_and_its_header_as_a_header() -> None:
    deck = [
        [
            line(n, "Databases - Handout 3", 60, 20, 10),
            *body(n, f"Paragraph {n}"),
            line(n, f"Page {n} of 4", 600, 520, 10),
        ]
        for n in range(1, 5)
    ]
    result = clean(doc(*deck))
    assert kept(result) == [[f"Paragraph {n}"] for n in range(1, 5)]
    assert (3, "page_number", "Page 3 of 4") in removed(result)
    assert (3, "header", "Databases - Handout 3") in removed(result)


def test_page_numbers_with_an_offset_are_found() -> None:
    # Numbering starts after an unnumbered cover: page 2 shows "1".
    deck = [[*body(n, f"Point {n}"), line(n, str(n - 1), 680, 515, 12)] for n in range(2, 6)]
    result = clean(doc(body(1, "Cover"), *deck))
    assert [(r.page, r.content) for r in result.removed] == [(2, "1"), (3, "2"), (4, "3"), (5, "4")]


def test_numbers_in_the_margin_that_do_not_follow_the_page_are_kept() -> None:
    # Section badges in the corner: "01" on pages 1-2, "02" on pages 3-4.
    deck = [[line(n, f"0{(n + 1) // 2}", 650, 510, 14), *body(n, "Text")] for n in range(1, 5)]
    result = clean(doc(*deck))
    assert result.removed == ()


def test_footer_with_its_page_number_in_the_text_is_one_footer() -> None:
    deck = [
        [*body(n, "Text"), line(n, f"CS101 lecture notes - {n + 2}", 60, 515, 12)]
        for n in range(1, 5)
    ]
    result = clean(doc(*deck))
    assert [(r.page, r.reason) for r in result.removed] == [(n, "footer") for n in range(1, 5)]


def test_different_text_in_the_same_margin_place_is_not_a_footer() -> None:
    # Position alone is never enough: each page has its own note at the bottom.
    deck = [
        [*body(n, "Text"), line(n, f"Source: book chapter {'abcd'[n - 1]}", 60, 515, 12)]
        for n in range(1, 5)
    ]
    assert clean(doc(*deck)).removed == ()


def test_text_repeated_in_the_margin_but_moving_around_is_not_a_footer() -> None:
    deck = [
        [*body(n, "Text"), line(n, "Remember this", 60 + 150 * n, 515, 12)] for n in range(1, 5)
    ]
    assert clean(doc(*deck)).removed == ()


def test_slide_title_repeated_on_purpose_is_kept() -> None:
    # The same title on 5 of 13 slides, in the top band and in one place: too few pages.
    deck = []
    for n in range(1, 14):
        title = "Big O notation" if n in (3, 4, 5, 6, 7) else f"Topic {NAMES[n]}"
        deck.append([line(n, title, 60, 10, 30), *body(n, f"Point {n}")])
    result = clean(doc(*deck))
    assert result.removed == ()


def test_title_repeated_on_most_slides_outside_the_margin_band_is_kept() -> None:
    # Repetition alone is not enough either: a 36 pt title does not fit the margin band.
    deck = [
        [line(n, "Sorting Algorithms", 60, 40, 36), *body(n, f"Point {n}")] for n in range(1, 6)
    ]
    assert clean(doc(*deck)).removed == ()


def test_footer_partly_covered_by_a_picture_is_still_a_footer() -> None:
    result = footer_deck(4)
    page4 = result.pages[3]
    pieces = (line(4, "Data St", 200, 520, 12), line(4, "otes", 362, 520, 12))
    items = [
        *(i for i in page4.items if getattr(i, "text", "") != "Data Structures | Faculty Notes"),
        *pieces,
    ]
    result = doc(*(p.items for p in result.pages[:3]), items)
    cleaned = clean(result)
    assert (4, "footer", "Data St") in removed(cleaned)
    assert (4, "footer", "otes") in removed(cleaned)
    assert kept(cleaned)[3] == ["Slide 4 title", "Point on slide 4"]


# --- Watermarks ------------------------------------------------------------------------


def test_credit_line_in_the_corner_is_a_watermark() -> None:
    deck = [
        [*body(n, "Text"), line(n, "SLIDE BY LECTURER@EXAMPLE.EDU [UPDATE:2025]", 500, 520, 10)]
        for n in range(1, 5)
    ]
    result = clean(doc(*deck))
    assert {r.reason for r in result.removed} == {"watermark"}
    assert len(result.removed) == 4


CREDIT = "SLIDE BY LECTURER@EXAMPLE.EDU [UPDATE:2025]"


def credit_deck(*last: Item, text: str = CREDIT) -> ExtractResult:
    """Four slides with ``text`` in the bottom corner, then a fifth that holds ``last``."""
    deck: list[list[Item]] = [
        [*body(n, f"Text {NAMES[n]}"), line(n, text, 480, 520, 10)] for n in range(1, 5)
    ]
    return doc(*deck, last)


def test_credit_line_moved_sideways_is_a_watermark() -> None:
    result = clean(credit_deck(*body(5, "Last"), line(5, CREDIT, 200, 520, 10)))
    assert kept(result)[4] == ["Last"]
    assert (5, "watermark", CREDIT) in removed(result)


def test_credit_line_moved_onto_a_picture_is_a_watermark_and_the_picture_stays() -> None:
    picture = image(5, (20, 10, 700, 530), "diagram")
    result = clean(credit_deck(picture, line(5, CREDIT, 250, 300, 10)))
    assert kept(result)[4] == ["<image>"]
    assert (5, "watermark", CREDIT) in removed(result)


def test_moved_credit_line_with_a_stray_space_or_another_year_is_a_watermark() -> None:
    for text in (CREDIT.replace("2025]", "202 6 ]"), CREDIT.replace("2025", "2026")):
        result = clean(credit_deck(*body(5, "Last"), line(5, text, 250, 300, 10)))
        assert kept(result)[4] == ["Last"]
        assert (5, "watermark", text) in removed(result)


def test_credit_line_not_repeated_in_the_margin_is_kept() -> None:
    # Once on its own, and on every page but never in one place: neither proves a repeat.
    once = [body(1, "One"), body(2, "Two"), [*body(3, "Three"), line(3, CREDIT, 250, 300, 10)]]
    assert clean(doc(*once)).removed == ()
    wandering = [[*body(n, NAMES[n]), line(n, CREDIT, 60, 250 + 40 * n, 10)] for n in range(1, 5)]
    assert clean(doc(*wandering)).removed == ()


def test_words_of_the_credit_line_in_other_print_or_a_longer_sentence_are_kept() -> None:
    longer = f"Write to {CREDIT}"
    result = clean(
        credit_deck(line(5, CREDIT, 60, 200, 24), line(5, longer, 60, 300, 10)),
    )
    assert kept(result)[4] == [CREDIT, longer]


def test_ordinary_footer_moved_into_the_body_is_kept() -> None:
    text = "Data Structures | Faculty Notes"
    result = clean(credit_deck(line(5, text, 250, 300, 10), text=text))
    assert kept(result)[4] == [text]
    assert [r.reason for r in result.removed] == ["footer"] * 4


def test_see_through_text_repeated_over_the_body_is_a_watermark() -> None:
    deck = [
        [*body(n, "Body text"), line(n, "DRAFT", 200, 200, 90, opacity=0.3)] for n in range(1, 4)
    ]
    result = clean(doc(*deck))
    assert kept(result) == [["Body text"]] * 3
    assert [r.reason for r in result.removed] == ["watermark"] * 3


def test_rotated_text_repeated_with_changing_digits_is_a_watermark() -> None:
    deck = [
        [*body(n, "Body text"), line(n, f"COURSE CS10{n}", 200, 300, 60, angle=45)]
        for n in range(1, 4)
    ]
    result = clean(doc(*deck))
    assert kept(result) == [["Body text"]] * 3


def test_see_through_text_on_one_page_only_is_kept() -> None:
    deck = [
        body(1, "Intro"),
        [*body(2, "Text"), line(2, "Faded hint", 60, 300, opacity=0.4)],
        body(3, "More"),
    ]
    assert clean(doc(*deck)).removed == ()


def test_vertical_slide_titles_are_not_watermarks() -> None:
    # Rotation alone is not enough: each slide has its own vertical title.
    deck = [
        [line(n, f"Vertical title {NAMES[n]}", 20, 100, 30, angle=270), *body(n, "Text")]
        for n in range(1, 4)
    ]
    assert clean(doc(*deck)).removed == ()


def test_watermark_through_the_extractor(tmp_path: Path) -> None:
    pages = [
        PageSpec()
        .text(f"Heading {NAMES[n]}", 50, 40, 24)
        .text("Body text that stays", 50, 120)
        .text("CONFIDENTIAL", 150, 500, 60, rgba=(200, 200, 200, 90), angle=45)
        for n in (1, 2, 3)
    ]
    result = clean(extract(build_pdf(tmp_path / "wm.pdf", pages), None))
    assert kept(result) == [[f"Heading {NAMES[n]}", "Body text that stays"] for n in (1, 2, 3)]
    assert [(r.page, r.reason, r.content) for r in result.removed] == [
        (n, "watermark", "CONFIDENTIAL") for n in (1, 2, 3)
    ]


# --- Repeated images -------------------------------------------------------------------


def test_logo_in_the_same_place_on_every_page_is_removed() -> None:
    logo = (600.0, 10.0, 710.0, 80.0)
    deck = [
        [*body(n, "Text"), image(n, logo), image(n, (100, 250, 400, 450), f"fig{n}")]
        for n in range(1, 5)
    ]
    result = clean(doc(*deck))
    assert [r.reason for r in result.removed] == ["repeated_image"] * 4
    assert kept(result) == [["Text", "<image>"]] * 4


def test_same_picture_in_different_places_is_kept() -> None:
    deck = [[*body(n, "Text"), image(n, (100 * n, 250, 100 * n + 90, 340))] for n in range(1, 5)]
    assert clean(doc(*deck)).removed == ()


def test_different_pictures_in_the_same_place_are_kept() -> None:
    deck = [[*body(n, "Text"), image(n, (100, 250, 400, 450), f"fig{n}")] for n in range(1, 5)]
    assert clean(doc(*deck)).removed == ()


# --- Tables of contents ----------------------------------------------------------------


def test_contents_page_with_dot_leaders_is_one_removed_item() -> None:
    toc = [
        line(1, "Contents", 60, 40, 36),
        line(1, "1. Introduction ........ 2", 60, 120),
        line(1, "2. Normal forms ........ 3", 60, 150),
        line(1, "3. Worked example ...... 3", 60, 180),
    ]
    result = clean(doc(toc, body(2, "Introduction", "Text"), body(3, "Normal forms")))
    assert kept(result)[0] == []
    (item,) = result.removed
    assert (item.page, item.reason, item.content) == (1, "table_of_contents", "Contents")
    assert item.items == tuple(toc)


def test_outline_slide_is_found_by_entries_that_repeat_later_headings() -> None:
    toc: list[Item] = [
        line(1, "Coverage", 60, 60, 54),
        line(1, "1. Searching and Sorting in Arrays", 50, 180, 25),
        line(1, "and Lists", 80, 205, 25),
        line(1, "1. Linear search", 80, 235, 14),
        line(1, "2. Binary search", 80, 255, 14),
        line(1, "2. Hash Tables", 50, 300, 25),
        image(1, (490, 290, 710, 510), "decor"),
    ]
    later: list[list[Item]] = [
        [
            line(2, "Searching and Sorting in", 60, 40, 40),
            line(2, "Arrays and Lists", 60, 85, 40),
            line(2, "• Linear search", 60, 140, 26),
            line(2, "• Binary search", 60, 370, 26),
        ],
        [line(3, "Hash Tables", 60, 40, 40), *body(3, "Small and fast")],
    ]
    result = clean(doc(toc, *later))
    assert kept(result)[0] == []
    (item,) = result.removed
    assert (item.reason, item.content, len(item.parts)) == ("table_of_contents", "Coverage", 6)


def test_page_number_on_a_contents_page_keeps_its_own_reason() -> None:
    deck = [
        [
            line(n, "Agenda" if n == 2 else f"Topic {NAMES[n]}", 60, 40, 32),
            *body(n, *(["Memory", "Cache", "Virtual memory"] if n == 2 else [f"Point {n}"])),
            line(n, str(n), 690, 515, 12),
        ]
        for n in range(1, 6)
    ]
    deck[2].append(line(3, "Memory", 60, 300))
    deck[3].append(line(4, "Cache", 60, 300))
    deck[4].append(line(5, "Virtual memory", 60, 300))
    result = clean(doc(*deck))
    reasons = [(r.page, r.reason) for r in result.removed if r.page == 2]
    assert reasons == [(2, "table_of_contents"), (2, "page_number")]


def test_title_like_outline_over_real_content_is_kept() -> None:
    # "Outline" is a title word, but the lines are not entries of a table.
    page = [
        line(1, "Outline of the algorithm", 60, 40, 32),
        *body(1, "Read the input list", "Compare each pair", "Swap when out of order"),
    ]
    result = clean(doc(page, body(2, "Bubble sort"), body(3, "Selection sort")))
    assert result.removed == ()


def test_small_label_with_a_title_word_is_not_a_contents_title() -> None:
    # A title slide: "10 TOPICS" is a small label above the big title.
    cover = [
        line(1, "STUDY GUIDE · 8 TOPICS", 60, 140, 14),
        line(1, "Modern Networking", 60, 170, 52),
        line(1, "Routing", 560, 120, 13),
        line(1, "Wireless", 560, 330, 13),
        line(1, "Firewalls", 860, 90, 13),
    ]
    later = [body(2, "Routing"), body(3, "Wireless"), body(4, "Firewalls")]
    assert clean(doc(cover, *later)).removed == ()


def test_text_before_the_contents_title_is_kept() -> None:
    page = [
        line(1, "Database Handout", 60, 20, 24),
        line(1, "Contents", 60, 80, 24),
        line(1, "Keys ..... 2", 60, 130),
        line(1, "Joins ..... 3", 60, 160),
        line(1, "Views ..... 4", 60, 190),
    ]
    result = clean(doc(page, body(2, "Keys")))
    assert kept(result)[0] == ["Database Handout"]


# --- Result and config -----------------------------------------------------------------


def test_nothing_to_remove_leaves_the_pages_alone() -> None:
    source = doc(body(1, "One"), body(2, "Two"), body(3, "Three"))
    assert clean(source) == source


def test_extractor_removals_are_kept_and_sorted_by_page() -> None:
    source = footer_deck(3)
    hidden = Removed(line(2, "covered", 60, 300), "hidden_text")
    result = clean(doc(*(p.items for p in source.pages), removed=[hidden]))
    pages = [r.page for r in result.removed]
    assert pages == sorted(pages)
    page2 = [r.reason for r in result.removed if r.page == 2]
    assert page2[0] == "hidden_text"


def test_thresholds_come_from_the_config() -> None:
    source = footer_deck(5, footer_from=2)  # footer on 4 of 5 pages
    strict = CleanConfig(repeat_page_share=1.0)
    assert not any(r.reason == "footer" for r in clean(source, strict).removed)
    assert any(r.reason == "footer" for r in clean(source).removed)


def test_contents_that_go_on_over_the_page_are_removed_whole() -> None:
    first = [line(1, "Contents", 60, 40, 30)]
    first += [line(1, f"{NAMES[i]} ........ {i + 2}", 60, 100 + 30 * i, 12) for i in range(1, 6)]
    second = [line(2, f"{NAMES[i]} ........ {i + 2}", 60, 40 + 30 * i, 12) for i in range(6, 11)]
    text = body(3, "Alpha", "Some text to read")
    result = clean(doc(first, second, text))
    assert kept(result)[:2] == [[], []]
    assert kept(result)[2] == ["Alpha", "Some text to read"]
    # One item for each page, so that each can be restored by itself.
    assert [(r.page, r.reason) for r in result.removed] == [
        (1, "table_of_contents"),
        (2, "table_of_contents"),
    ]


def test_a_page_of_text_after_the_contents_is_kept() -> None:
    first = [line(1, "Contents", 60, 40, 30)]
    first += [line(1, f"{NAMES[i]} ........ {i + 2}", 60, 100 + 30 * i, 12) for i in range(1, 6)]
    second = [line(2, "Alpha", 60, 40, 24), line(2, "All that starts here is text", 60, 90, 12)]
    result = clean(doc(first, second, body(3, "Bravo")))
    assert kept(result)[1] == ["Alpha", "All that starts here is text"]
