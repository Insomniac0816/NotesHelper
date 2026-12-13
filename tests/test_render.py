"""Drawing a PDF page for the review screen (importer/render.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from notes_helper.importer.extract import extract
from notes_helper.importer.render import PageRenderer
from pdf_builder import PageSpec, build_pdf


def test_a_page_is_drawn_at_the_scale_asked_in_the_space_of_the_boxes(tmp_path: Path) -> None:
    pdf = build_pdf(
        tmp_path / "two.pdf",
        [
            PageSpec(width=600, height=800).text("Upright", 50, 50, 20),
            PageSpec(width=600, height=800, rotation=90).text("Turned", 50, 50, 20),
        ],
    )
    pages = extract(pdf, None).pages
    renderer = PageRenderer(pdf)
    try:
        assert len(renderer) == 2
        for page in pages:
            drawn = renderer.render(page.number, 0.5)
            # The same width and height as the page the boxes are measured on, so a
            # turned page is drawn turned, as the student sees it.
            assert (drawn.width, drawn.height) == (round(page.width / 2), round(page.height / 2))
            assert drawn.stride >= 4 * drawn.width
            assert len(drawn.data) == drawn.stride * drawn.height
            assert drawn.scale == 0.5
        with pytest.raises(IndexError):
            renderer.render(3, 1.0)
    finally:
        renderer.close()


def test_the_page_is_white_where_nothing_is_drawn(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "blank.pdf", [PageSpec(width=100, height=100)])
    renderer = PageRenderer(pdf)
    try:
        drawn = renderer.render(1, 1.0)
    finally:
        renderer.close()
    assert drawn.data[:3] == b"\xff\xff\xff"
