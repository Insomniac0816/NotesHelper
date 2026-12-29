"""Restoring removed items during import review (importer/review.py).

Task 2.6's check: restoring an item puts it back in the right place. That is where it would
have been had it never been removed: on the real fixtures, restoring everything the cleaner
removed gives the same tree as building the uncleaned pages.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import get_args

import pytest

from fixture_loader import FIXTURES_DIR
from notes_helper.core.model import NodeType
from notes_helper.importer import review as review_module
from notes_helper.importer.build import DraftNode, build_tree
from notes_helper.importer.clean import clean
from notes_helper.importer.extract import extract
from notes_helper.importer.items import (
    REASON_ORDER,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
    RemovedReason,
    ScannedPdfError,
    by_reason,
)
from notes_helper.importer.review import Review, restore_pages
from pdf_builder import PageSpec, build_pdf

TOPICS = ("Cache memory", "Main memory", "Virtual memory")
HEADER = "CS101 Computer Systems"
COVERED = "Covered answer"

Shape = tuple[str, str, int, int | None, str | None, tuple["Shape", ...]]


def shape(nodes: Iterable[DraftNode]) -> tuple[Shape, ...]:
    """Everything about a tree that is saved, to compare two trees."""
    return tuple(
        (
            node.type.value,
            node.content,
            node.source_page,
            node.last_page,
            None if node.image_path is None else node.image_path.name,
            shape(node.children),
        )
        for node in nodes
    )


def outline(nodes: Iterable[DraftNode]) -> list[str]:
    """Every node as ``type: text @page``, depth first."""
    return [
        f"{node.type.value}: {node.content} @{node.source_page}"
        for top in nodes
        for node in top.walk()
    ]


def deck(folder: Path) -> Path:
    """Five slides with a header, a logo and a page number on each; a table of contents on
    page 2; text covered by a picture on page 3."""
    pages = []
    for n in range(1, 6):
        page = PageSpec()
        page.text(HEADER, 50, 20, 10)
        page.image(500, 15, 60, 60, mark=True)
        if n == 1:
            page.text("Chapter 4 Memory Systems", 50, 120, 28)
            page.text("Why memory matters", 70, 170)
        elif n == 2:
            page.text("Contents", 50, 120, 20)
            for i, topic in enumerate(TOPICS):
                page.text(f"{topic} ........ {i + 3}", 70, 160 + 20 * i)
        else:
            topic = TOPICS[n - 3]
            page.text(topic, 50, 120, 20)
            page.text(f"First point about {topic.lower()}", 70, 160)
            if n == 3:
                page.text(COVERED, 70, 300)
                page.image(60, 290, 200, 40, mark=True)  # drawn over the text
            page.text(f"Last point about {topic.lower()}", 70, 360)
        page.text(str(n), 540, 770, 10)
        pages.append(page)
    folder.mkdir(parents=True, exist_ok=True)
    return build_pdf(folder / "deck.pdf", pages)


@pytest.fixture(scope="module")
def read(tmp_path_factory: pytest.TempPathFactory) -> tuple[ExtractResult, ExtractResult]:
    folder = tmp_path_factory.mktemp("deck")
    extracted = extract(deck(folder), folder / "images")
    return extracted, clean(extracted)


@pytest.fixture
def review(read: tuple[ExtractResult, ExtractResult]) -> Review:
    return Review(*read)


def find(review: Review, reason: str, page: int) -> Removed:
    return next(r for r in review.removed if r.reason == reason and r.page == page)


def test_the_review_starts_with_the_built_tree_and_what_was_removed(review: Review) -> None:
    assert outline(review.nodes)[:3] == [
        "chapter: Chapter 4 Memory Systems @1",
        "line: Why memory matters @1",
        "block: Cache memory @3",
    ]
    reasons = {(r.reason, r.page) for r in review.removed}
    assert ("table_of_contents", 2) in reasons
    assert ("hidden_text", 3) in reasons
    assert {("header", n) for n in range(1, 6)} <= reasons
    assert review.left_out == review.removed
    assert not any(review.is_restored(r) for r in review.removed)


def test_a_restored_header_goes_back_at_the_top_of_its_page(review: Review) -> None:
    header = find(review, "header", 4)

    node = review.restore(header)

    assert node is not None and node.content == HEADER and node.source_page == 4
    # Read before page 4's title, after everything on page 3. (The builder may now see the
    # line above it as a title, as it would have with no header removed: types can change.)
    texts = [node.content for top in review.nodes for node in top.walk()]
    at = texts.index(HEADER)
    assert texts[at - 1 : at + 2] == ["Last point about cache memory", HEADER, "Main memory"]
    assert review.is_restored(header) and header not in review.left_out
    # Only that one: the headers on the other pages stay out.
    assert texts.count(HEADER) == 1


def test_restored_hidden_text_goes_where_it_is_read_on_the_page(review: Review) -> None:
    covered = find(review, "hidden_text", 3)

    node = review.restore(covered)

    assert node is not None and node.content == COVERED
    cache = next(n for n in review.nodes[0].children if n.content == "Cache memory")
    assert [(c.type, c.content) for c in cache.children] == [
        (NodeType.LINE, "First point about cache memory"),
        (NodeType.IMAGE, ""),
        (NodeType.LINE, COVERED),
        (NodeType.LINE, "Last point about cache memory"),
    ]


def test_a_restored_table_of_contents_comes_back_whole(review: Review) -> None:
    toc = find(review, "table_of_contents", 2)
    assert len(toc.parts) == 3

    node = review.restore(toc)

    assert node is not None and node.content == "Contents" and node.source_page == 2
    restored = {item.text for n in node.walk() for item in n.sources if isinstance(item, Line)}
    assert restored == {"Contents", *(f"{t} ........ {i + 3}" for i, t in enumerate(TOPICS))}


def test_a_restored_logo_becomes_an_image_node_with_its_file(review: Review) -> None:
    logo = find(review, "repeated_image", 1)
    assert isinstance(logo.item, Image) and logo.item.path is not None

    node = review.restore(logo)

    assert node is not None and node.type == NodeType.IMAGE
    assert node.image_path == logo.item.path


def test_remove_again_gives_back_the_first_tree(review: Review) -> None:
    before = shape(review.nodes)
    header, covered = find(review, "header", 4), find(review, "hidden_text", 3)
    review.restore(header)
    review.restore(covered)

    review.remove_again(header)
    assert not review.is_restored(header) and review.is_restored(covered)
    review.remove_again(covered)

    assert shape(review.nodes) == before
    assert review.left_out == review.removed


def test_restoring_twice_changes_nothing_more(review: Review) -> None:
    header = find(review, "header", 2)
    review.restore(header)
    once = shape(review.nodes)
    review.restore(header)
    assert shape(review.nodes) == once
    review.remove_again(find(review, "header", 3))  # never restored: nothing to undo
    assert shape(review.nodes) == once


def test_restore_pages_leaves_other_pages_alone(read: tuple[ExtractResult, ExtractResult]) -> None:
    extracted, cleaned = read
    header = next(r for r in cleaned.removed if r.reason == "header" and r.page == 4)

    pages = restore_pages(extracted, cleaned, [header])

    assert [p is c for p, c in zip(pages, cleaned.pages, strict=True)] == [
        True,
        True,
        True,
        False,
        True,
    ]
    assert pages[3].items[0] is header.item


# --- Groups by reason (task 9.13) ---------------------------------------------------------


def test_every_reason_has_its_place_in_the_order() -> None:
    assert sorted(REASON_ORDER) == sorted(get_args(RemovedReason))


def test_the_groups_hold_every_item_by_page_in_the_agreed_order(review: Review) -> None:
    groups = by_reason(review.removed)

    assert list(groups) == [
        "hidden_text",
        "table_of_contents",
        "header",
        "repeated_image",
        "page_number",
    ]
    assert [r.page for r in groups["header"]] == [1, 2, 3, 4, 5]
    assert all(r.reason == reason for reason, items in groups.items() for r in items)
    grouped = {id(r.item) for items in groups.values() for r in items}
    assert grouped == {id(r.item) for r in review.removed}
    assert by_reason(()) == {}


def test_a_whole_group_goes_back_and_out_again_with_one_rebuild_each(
    review: Review, monkeypatch: pytest.MonkeyPatch
) -> None:
    builds: list[int] = []

    def counted(*args: object, **kwargs: object) -> object:
        builds.append(1)
        return build_tree(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(review_module, "build_tree", counted)
    covered = find(review, "hidden_text", 3)
    review.restore(covered)
    before = shape(review.nodes)
    headers = by_reason(review.removed)["header"]
    builds.clear()

    review.restore_all(headers)
    assert len(builds) == 1
    assert all(review.is_restored(r) and review.can_remove_again(r) for r in headers)
    assert sum(HEADER in line for line in outline(review.nodes)) == len(headers)

    review.remove_all_again(headers)
    assert len(builds) == 2
    assert not any(review.is_restored(r) for r in headers)
    assert review.is_restored(covered)  # another group is left as it was
    assert shape(review.nodes) == before

    review.remove_all_again(headers)  # nothing to undo: nothing built
    assert len(builds) == 2


# --- Pictures the builder flags (badges and panels) -------------------------------------


def _line(text: str, box: tuple[float, float, float, float], size: float, z: int) -> Line:
    return Line(
        page=1,
        text=text,
        box=box,
        size=size,
        font="Arial-Bold" if size > 20 else "Arial",
        bold=size > 20,
        colour="#000000",
        opacity=1.0,
        angle=0,
        z=z,
    )


def test_a_restored_badge_is_kept_as_a_picture() -> None:
    badge = Image(1, (95, 195, 205, 225), z=1, pixel_size=(50, 20), digest="badge", path=None)
    items: tuple[Item, ...] = (
        _line("Chapter 4 Memory Systems", (100, 40, 500, 70), 28, z=0),
        badge,
        _line("NEW", (130, 200, 170, 220), 12, z=2),
        _line("Some text under it", (100, 260, 400, 280), 12, z=3),
    )
    page = Page(1, 960, 540, 0, items, scanned=False)
    result = ExtractResult(pages=(page,), removed=())
    review = Review(result, result)
    (flagged,) = review.removed
    assert flagged.item is badge and flagged.reason == "decorative_image"

    node = review.restore(flagged)

    assert node is not None and node.type == NodeType.IMAGE
    assert list(review.left_out) == []
    review.remove_again(flagged)
    assert review.left_out == (flagged,)


# --- The real fixtures ------------------------------------------------------------------


def _fixture_pdfs() -> list[Path]:
    return sorted(FIXTURES_DIR.glob("*.pdf"))


@pytest.mark.parametrize("fixture", _fixture_pdfs(), ids=lambda p: p.stem)
def test_restoring_everything_cleaned_away_rebuilds_the_uncleaned_tree(
    fixture: Path, tmp_path: Path
) -> None:
    try:
        extracted = extract(fixture, tmp_path)
    except ScannedPdfError:
        pytest.skip("scanned: nothing to review")
    cleaned = clean(extracted)
    review = Review(extracted, cleaned)
    by_cleaner = [r for r in cleaned.removed if r not in extracted.removed]
    if not by_cleaner:
        pytest.skip("the cleaner removed nothing")

    for removed in by_cleaner:
        review.restore(removed)

    logos = [i for r in by_cleaner for i in r.items if isinstance(i, Image)]
    uncleaned = build_tree(extracted, keep=logos)
    assert shape(review.nodes) == shape(uncleaned.nodes)
    for removed in by_cleaner:
        assert review.is_restored(removed)
        for item in removed.items:
            assert review.node_for(item) is not None
