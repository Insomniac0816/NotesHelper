"""Extracting lines and images from synthetic PDFs (importer/extract.py)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from notes_helper.importer.extract import extract
from notes_helper.importer.items import (
    SCANNED_MESSAGE,
    ExtractConfig,
    Image,
    Line,
    ScannedPdfError,
)
from pdf_builder import LIGATURES, PageSpec, build_ligature_pdf, build_pdf, open_pdf, read_png


def _texts(lines: tuple[Line, ...]) -> list[str]:
    return [line.text for line in lines]


def test_lines_carry_page_position_and_style(tmp_path: Path) -> None:
    pdf = build_pdf(
        tmp_path / "a.pdf",
        [
            PageSpec().text("Memory", 50, 40, 24).text("Chunking helps", 50, 100),
            PageSpec().text("Second page", 50, 40, rgba=(255, 0, 0, 255)),
        ],
    )
    result = extract(pdf, None)
    assert [p.number for p in result.pages] == [1, 2]
    title, body = result.pages[0].lines
    assert (title.text, title.page, title.size, title.font) == ("Memory", 1, 24.0, "Helvetica")
    assert body.size == 12.0
    assert title.box[0] == pytest.approx(50, abs=1)
    assert title.box[1] < body.box[1]  # y grows downwards
    second = result.pages[1].lines[0]
    assert (second.page, second.colour, second.opacity, second.angle) == (2, "#ff0000", 1.0, 0)
    assert result.removed == ()


def test_two_columns_read_down_the_left_column_first(tmp_path: Path) -> None:
    page = PageSpec().text("A title across both columns of the page", 50, 40, 20)
    for i in range(3):
        top = 120 + 20 * i
        page.text(f"Left {i}", 50, top).text(f"Right {i}", 320, top)
    result = extract(build_pdf(tmp_path / "cols.pdf", [page]), None)
    assert _texts(result.lines) == [
        "A title across both columns of the page",
        "Left 0",
        "Left 1",
        "Left 2",
        "Right 0",
        "Right 1",
        "Right 2",
    ]


def test_runs_far_apart_on_one_baseline_are_separate_lines(tmp_path: Path) -> None:
    page = PageSpec().text("2020", 30, 760, 10).text("Course name", 200, 760, 10)
    page.text("7", 560, 760, 10)
    result = extract(build_pdf(tmp_path / "footer.pdf", [page]), None)
    assert _texts(result.lines) == ["2020", "Course name", "7"]


def test_number_set_off_by_a_tab_stays_with_its_text(tmp_path: Path) -> None:
    page = PageSpec()
    for i in range(3):
        page.text(f"{i + 1}.", 50, 100 + 20 * i).text(f"Point {i + 1}", 80, 100 + 20 * i)
    result = extract(build_pdf(tmp_path / "numbers.pdf", [page]), None)
    assert _texts(result.lines) == ["1. Point 1", "2. Point 2", "3. Point 3"]


def test_letter_spaced_text_gets_its_word_spaces_back(tmp_path: Path) -> None:
    page = PageSpec().spaced("HAND BOX", 50, 100, 12, gap=4)
    result = extract(build_pdf(tmp_path / "spaced.pdf", [page]), None)
    assert _texts(result.lines) == ["HAND BOX"]


def test_invisible_text_is_removed_and_flagged(tmp_path: Path) -> None:
    page = PageSpec().text("Seen", 50, 100).text("Not seen", 50, 200, mode=3)
    result = extract(build_pdf(tmp_path / "invisible.pdf", [page]), None)
    assert _texts(result.lines) == ["Seen"]
    assert [(r.content, r.page, r.reason) for r in result.removed] == [
        ("Not seen", 1, "hidden_text")
    ]


def test_text_under_an_image_drawn_on_top_is_removed(tmp_path: Path) -> None:
    page = PageSpec().text("Covered", 50, 100).image(40, 90, 200, 40).text("Visible", 50, 300)
    result = extract(build_pdf(tmp_path / "covered.pdf", [page]), None)
    assert _texts(result.lines) == ["Visible"]
    assert [(r.content, r.reason) for r in result.removed] == [("Covered", "hidden_text")]
    assert len(result.pages[0].images) == 1


def test_text_drawn_over_an_image_is_kept_after_it(tmp_path: Path) -> None:
    page = (
        PageSpec()
        .text("Before", 50, 40)
        .image(40, 90, 300, 100)
        .text("Label on the picture", 60, 120)
        .text("After", 50, 300)
    )
    result = extract(build_pdf(tmp_path / "background.pdf", [page]), None)
    kinds = [it.text if isinstance(it, Line) else "IMAGE" for it in result.pages[0].items]
    assert kinds == ["Before", "IMAGE", "Label on the picture", "After"]
    assert result.removed == ()


def test_images_are_saved_once_per_picture(tmp_path: Path) -> None:
    page = PageSpec().text("Diagram", 50, 40).image(50, 100, 200, 150, px=(30, 20))
    pdf = build_pdf(tmp_path / "images.pdf", [page, page])
    image_dir = tmp_path / "images"
    result = extract(pdf, image_dir)
    first, second = (p.images[0] for p in result.pages)
    assert first.path is not None and first.path == second.path
    assert first.path.parent == image_dir
    assert first.path.read_bytes().startswith(b"\x89PNG")
    assert first.pixel_size == (30, 20)
    assert first.digest == second.digest
    assert list(image_dir.iterdir()) == [first.path]


def test_images_are_not_saved_without_a_folder(tmp_path: Path) -> None:
    page = PageSpec().text("Diagram", 50, 40).image(50, 100, 200, 150)
    result = extract(build_pdf(tmp_path / "x.pdf", [page]), None)
    assert result.pages[0].images[0].path is None


def test_a_flat_picture_is_plain_even_with_a_shadow_round_it(tmp_path: Path) -> None:
    page = (
        PageSpec()
        .image(50, 100, 300, 100, px=(300, 100), frame=12)
        .text("Card title", 80, 120)
        .text("Card text", 80, 150)
    )
    pdf = build_pdf(tmp_path / "panel.pdf", [page])
    assert extract(pdf, None).pages[0].images[0].plain_share == 1.0


def test_a_picture_with_content_in_the_middle_is_not_plain(tmp_path: Path) -> None:
    page = PageSpec().image(50, 100, 300, 200, px=(150, 100), mark=True).text("Label", 60, 110)
    pdf = build_pdf(tmp_path / "diagram.pdf", [page])
    assert extract(pdf, None).pages[0].images[0].plain_share < 0.995


def test_a_picture_without_text_on_top_is_not_measured(tmp_path: Path) -> None:
    page = PageSpec().text("Caption", 50, 40).image(50, 100, 300, 100, px=(300, 100))
    pdf = build_pdf(tmp_path / "photo.pdf", [page])
    assert extract(pdf, None).pages[0].images[0].plain_share == 0.0


@pytest.mark.parametrize(
    ("width", "height", "px"),
    [
        (20, 20, (20, 20)),  # an icon
        (300, 2, (300, 2)),  # a rule
        (100, 100, (2, 2)),  # a solid fill stretched over an area
    ],
)
def test_decorative_images_are_flagged_not_dropped(
    tmp_path: Path, width: float, height: float, px: tuple[int, int]
) -> None:
    page = PageSpec().text("Body", 50, 40).image(50, 100, width, height, px=px)
    result = extract(build_pdf(tmp_path / "deco.pdf", [page]), tmp_path / "img")
    assert result.pages[0].images == ()
    (removed,) = result.removed
    assert removed.reason == "decorative_image"
    assert isinstance(removed.item, Image)
    assert removed.item.path is not None and removed.item.path.exists()


def test_image_under_another_image_is_flagged(tmp_path: Path) -> None:
    page = (
        PageSpec()
        .text("Body", 50, 40)
        .image(60, 110, 100, 80, colour=(0, 0, 255))
        .image(50, 100, 300, 200)
    )
    result = extract(build_pdf(tmp_path / "stack.pdf", [page]), None)
    assert len(result.pages[0].images) == 1
    assert [r.reason for r in result.removed] == ["hidden_image"]


def test_rotated_page_is_reported_as_shown(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "rot.pdf", [PageSpec(rotation=90).text("Sideways", 50, 50)])
    page = extract(pdf, None).pages[0]
    assert (page.width, page.height, page.rotation) == (800, 600, 90)
    (line,) = page.lines
    assert line.angle == 270  # reads top to bottom on screen
    # Unrotated (50, 50) from the top-left is near the right edge once turned clockwise.
    assert line.box[2] == pytest.approx(800 - 50, abs=4)
    assert line.box[1] == pytest.approx(50, abs=1)


@pytest.mark.parametrize("angle", [30, 45, 60, 315])
def test_diagonal_see_through_text_stays_one_line(tmp_path: Path, angle: int) -> None:
    # A typical watermark. Turned glyphs' loose boxes overlap, which once split it into
    # one line per letter.
    page = PageSpec().text("Body", 50, 50)
    page.text("DRAFT COPY", 150, 500, 60, rgba=(150, 150, 150, 90), angle=angle)
    lines = extract(build_pdf(tmp_path / "wm.pdf", [page]), None).lines
    assert [(ln.text, ln.angle) for ln in lines if ln.text != "Body"] == [("DRAFT COPY", angle)]
    assert all(ln.opacity == pytest.approx(90 / 255, abs=0.01) for ln in lines if ln.angle)


def test_progress_is_reported_per_page(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "p.pdf", [PageSpec().text("x", 50, 50) for _ in range(3)])
    calls: list[tuple[int, int]] = []
    extract(pdf, None, progress=lambda done, total: calls.append((done, total)))
    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_config_thresholds_are_used(tmp_path: Path) -> None:
    page = PageSpec().text("Body", 50, 40).image(50, 100, 60, 60)
    pdf = build_pdf(tmp_path / "cfg.pdf", [page])
    assert len(extract(pdf, None).pages[0].images) == 1
    strict = ExtractConfig(min_image_side_pt=100)
    assert extract(pdf, None, strict).pages[0].images == ()


# --- Scanned PDFs ----------------------------------------------------------------------


def test_pdf_without_text_is_scanned(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "scan.pdf", [PageSpec().image(0, 0, 600, 800) for _ in range(2)])
    image_dir = tmp_path / "img"
    with pytest.raises(ScannedPdfError, match="No text was found"):
        extract(pdf, image_dir)
    # Nothing is left behind for a PDF that is not imported.
    assert not image_dir.exists() or list(image_dir.iterdir()) == []
    assert str(ScannedPdfError()) == SCANNED_MESSAGE


def test_blank_pdf_is_scanned(tmp_path: Path) -> None:
    with pytest.raises(ScannedPdfError):
        extract(build_pdf(tmp_path / "blank.pdf", [PageSpec()]), None)


def _picture_over_text(credit: bool = True) -> PageSpec:
    page = PageSpec(height=540, width=960).text("Old text under the picture", 100, 100, 20)
    page.image(60, 40, 840, 460, px=(80, 40))
    if credit:
        page.text("Slide by someone", 700, 515, 10)  # bottom margin, beside the picture
    return page


def test_text_hidden_under_page_pictures_on_every_page_is_scanned(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "hidden.pdf", [_picture_over_text(), _picture_over_text(False)])
    with pytest.raises(ScannedPdfError):
        extract(pdf, None)


def test_mixed_pdf_imports_and_marks_picture_pages(tmp_path: Path) -> None:
    text_page = PageSpec(height=540, width=960).text("A real slide", 100, 100, 20)
    pdf = build_pdf(tmp_path / "mixed.pdf", [text_page, _picture_over_text()])
    result = extract(pdf, None)
    assert [p.scanned for p in result.pages] == [False, True]
    assert [(r.content, r.page) for r in result.removed] == [("Old text under the picture", 2)]
    # The picture page keeps its picture (and the credit line, for task 2.2 to judge).
    assert len(result.pages[1].images) == 1


def test_title_above_a_large_diagram_is_not_a_picture_page(tmp_path: Path) -> None:
    page = PageSpec(height=540, width=960).text("Cache mapping", 60, 70, 32)
    page.image(60, 130, 840, 380)
    result = extract(build_pdf(tmp_path / "diagram.pdf", [page]), None)
    assert not result.pages[0].scanned


def test_page_with_only_a_picture_and_a_footer_is_a_picture_page(tmp_path: Path) -> None:
    pages = [
        PageSpec(height=540, width=960).text("Intro", 60, 70, 32),
        PageSpec(height=540, width=960).image(60, 40, 840, 460).text("Footer", 700, 515, 10),
    ]
    result = extract(build_pdf(tmp_path / "pic.pdf", pages), None)
    assert [p.scanned for p in result.pages] == [False, True]


def test_extract_does_not_import_qt(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "qt.pdf", [PageSpec().text("Hello", 50, 50)])
    code = (
        "import sys; from pathlib import Path\n"
        "from notes_helper.importer.extract import extract\n"
        f"extract(Path({str(pdf)!r}), None)\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in ('PySide6', 'shiboken6', 'PyQt6')]\n"
        "assert not bad, bad\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_text_drawn_twice_for_fake_bold_reads_once(tmp_path: Path) -> None:
    page = PageSpec().text("1.", 50, 100).text("1.", 50, 100).text("Bold point", 80, 100)
    page.text("Bold point", 80, 100)
    result = extract(build_pdf(tmp_path / "fakebold.pdf", [page]), None)
    assert _texts(result.lines) == ["1. Bold point"]


def test_damaged_pdf_raises_and_leaves_no_files(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.7\nnot really a pdf")
    image_dir = tmp_path / "img"
    with pytest.raises(pdfium.PdfiumError):
        extract(bad, image_dir)
    assert not image_dir.exists()


def test_opaque_image_is_saved_as_rgb_at_its_own_size(tmp_path: Path) -> None:
    page = PageSpec().text("Photo", 50, 40).image(50, 100, 200, 150, px=(30, 20))
    result = extract(build_pdf(tmp_path / "rgb.pdf", [page]), tmp_path / "img")
    path = result.pages[0].images[0].path
    assert path is not None
    png = read_png(path)
    assert (png.width, png.height, png.channels) == (30, 20, 3)
    assert png.pixel(15, 10) == (200, 30, 30)


def test_transparent_image_keeps_its_alpha_channel(tmp_path: Path) -> None:
    page = PageSpec().text("Diagram", 50, 40)
    page.image(50, 100, 200, 100, px=(40, 20), colour=(0, 0, 255), transparent_left=True)
    result = extract(build_pdf(tmp_path / "alpha.pdf", [page]), tmp_path / "img")
    path = result.pages[0].images[0].path
    assert path is not None
    png = read_png(path)
    assert png.channels == 4
    assert (png.width, png.height) == pytest.approx((40, 20), abs=1)
    # The transparent half stays transparent instead of turning black.
    assert png.pixel(5, 10)[3] == 0
    assert png.pixel(png.width - 5, 10) == (0, 0, 255, 255)


@pytest.mark.parametrize("width", [30, 33, 40])  # rows padded by PDFium (30, 33) or not (40)
def test_image_rows_come_out_whole_at_any_width(tmp_path: Path, width: int) -> None:
    page = PageSpec().text("Photo", 50, 40).image(50, 100, 200, 150, px=(width, 20), frame=2)
    result = extract(build_pdf(tmp_path / "w.pdf", [page]), tmp_path / "img")
    path = result.pages[0].images[0].path
    assert path is not None
    png = read_png(path)
    assert (png.width, png.height, png.channels) == (width, 20, 3)
    for x, y in [(0, 0), (width - 1, 19), (1, 10), (width - 2, 10)]:  # the frame, every edge
        assert png.pixel(x, y) == (150, 150, 150)
    assert png.pixel(width // 2, 10) == (200, 30, 30)


def _pages_with_pictures(count: int) -> list[PageSpec]:
    return [
        PageSpec()
        .text(f"Slide {i}", 50, 40)
        .image(50, 100, 200, 150, px=(60, 40), colour=(i, 9, 9))
        for i in range(count)
    ]


def test_cancelling_after_pictures_were_handed_over_leaves_no_files(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "pics.pdf", _pages_with_pictures(4))
    image_dir = tmp_path / "img"

    def progress(done: int, total: int) -> None:
        if done == 3:
            raise KeyboardInterrupt  # stands for the import's cancel

    with pytest.raises(KeyboardInterrupt):
        extract(pdf, image_dir, progress=progress)
    assert list(image_dir.iterdir()) == []


def test_a_picture_that_cannot_be_written_fails_the_read_and_leaves_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from notes_helper.importer import image_files

    real = image_files._write
    calls: list[Path] = []

    def write(path: Path, make: Callable[[], bytes]) -> None:
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, make)

    monkeypatch.setattr(image_files, "_write", write)
    pdf = build_pdf(tmp_path / "pics.pdf", _pages_with_pictures(3))
    image_dir = tmp_path / "img"
    with pytest.raises(OSError, match="disk full"):
        extract(pdf, image_dir)
    assert list(image_dir.iterdir()) == []


def test_every_picture_is_written_by_the_time_extract_returns(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "pics.pdf", _pages_with_pictures(12))
    result = extract(pdf, tmp_path / "img")
    paths = [image.path for page in result.pages for image in page.images]
    assert len(set(paths)) == 12
    for i, path in enumerate(paths):
        assert path is not None
        assert read_png(path).pixel(30, 20) == (i, 9, 9)


# --- Display equations and pictures of their own text (task 7.3) --------------------------


def _fraction_page() -> PageSpec:
    return (
        PageSpec()
        .text("A fraction on its own line:", 50, 250)
        .text("y =", 100, 294)
        .text("a+b", 130, 286)
        .text("c", 137, 302)
        .text("Then more text follows here.", 50, 330)
    )


def test_a_display_equation_becomes_a_cropped_picture_with_its_text(tmp_path: Path) -> None:
    image_dir = tmp_path / "images"
    result = extract(build_pdf(tmp_path / "fraction.pdf", [_fraction_page()]), image_dir)
    items = result.pages[0].items
    assert [it.text if isinstance(it, Line) else "IMAGE" for it in items] == [
        "A fraction on its own line:",
        "IMAGE",
        "Then more text follows here.",
    ]
    equation = items[1]
    assert isinstance(equation, Image)
    assert equation.caption == "y = a+b c"
    above, below = items[0].box, items[2].box
    assert above[3] <= equation.box[1] < equation.box[3] <= below[1]  # between, not over
    assert equation.path is not None and equation.path.parent == image_dir
    png = read_png(equation.path)
    assert (png.width, png.height) == equation.pixel_size
    width, height = equation.box[2] - equation.box[0], equation.box[3] - equation.box[1]
    assert abs(png.width - 3 * width) <= 2 and abs(png.height - 3 * height) <= 2  # 3x: sharp
    assert any(
        png.pixel(x, y)[:3] != (255, 255, 255) for x in range(png.width) for y in range(png.height)
    )
    assert result.removed == ()


def test_display_equations_can_be_kept_as_text(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "fraction.pdf", [_fraction_page()])
    result = extract(pdf, None, ExtractConfig(display_equations=False))
    assert result.pages[0].images == ()
    assert "a+b" in _texts(result.lines)


def test_a_display_equation_is_not_saved_without_a_folder(tmp_path: Path) -> None:
    result = extract(build_pdf(tmp_path / "fraction.pdf", [_fraction_page()]), None)
    (equation,) = result.pages[0].images
    assert equation.path is None and equation.caption == "y = a+b c"


def test_a_page_with_only_an_equation_is_not_a_picture_page(tmp_path: Path) -> None:
    page = PageSpec().text("y =", 100, 294).text("a+b", 130, 286).text("c", 137, 302)
    result = extract(build_pdf(tmp_path / "only.pdf", [page]), None)
    assert not result.pages[0].scanned
    assert result.pages[0].images[0].caption == "y = a+b c"


def test_a_text_shadow_hides_nothing_and_is_flagged(tmp_path: Path) -> None:
    # PowerPoint draws each run's shadow as a picture just before the run; it reaches over
    # the end of the run before it.
    page = (
        PageSpec()
        .text("ab", 100, 100, size=20)
        .image(95, 85, 70, 45, px=(40, 30), colour=(200, 200, 200))
        .text("cd", 118, 100, size=20)
    )
    result = extract(build_pdf(tmp_path / "shadow.pdf", [page]), None)
    assert _texts(result.lines) == ["abcd"] or _texts(result.lines) == ["ab cd"]
    assert result.pages[0].images == ()
    assert [r.reason for r in result.removed] == ["decorative_image"]


def test_an_equation_picture_over_its_own_text_keeps_the_text_as_caption(tmp_path: Path) -> None:
    page = (
        PageSpec()
        .text("Energy:", 50, 60)
        .text("E = mc2", 100, 100)
        .image(96, 96, 52, 20, px=(52, 20), mark=True)
        .text("After the picture.", 50, 200)
    )
    result = extract(build_pdf(tmp_path / "own.pdf", [page]), None)
    assert _texts(result.lines) == ["Energy:", "After the picture."]
    (picture,) = result.pages[0].images
    assert picture.caption == "E = mc2"
    assert result.removed == ()


def test_other_covered_text_is_still_flagged(tmp_path: Path) -> None:
    # A large picture over a small line (a screenshot over leftover text) is not a picture
    # of that text.
    page = PageSpec().text("Leftover", 100, 100).image(50, 50, 300, 200).text("After", 50, 400)
    result = extract(build_pdf(tmp_path / "big.pdf", [page]), None)
    assert [(r.content, r.reason) for r in result.removed] == [("Leftover", "hidden_text")]
    assert result.pages[0].images[0].caption == ""


# --- Ligatures (task 9.4) ----------------------------------------------------------------


def _plain(text: str) -> str:
    """``text`` with each ligature glyph written as its letters."""
    for ligature, letters in LIGATURES.items():
        text = text.replace(ligature, letters)
    return text


def test_the_ligature_pdf_gives_the_letters_of_a_glyph_one_box(tmp_path: Path) -> None:
    """The test PDF has what LaTeX's have: without it, the tests below would prove nothing."""
    pdf = build_ligature_pdf(tmp_path / "one.pdf", [("e\ufb03c", 50, 100, 0)])
    with open_pdf(pdf) as document:
        page = document[0]
        textpage = page.get_textpage()
        assert textpage.get_text_range() == "effic"
        boxes = [textpage.get_charbox(i, loose=True) for i in range(5)]
        textpage.close()
        page.close()
    assert boxes[1] == boxes[2] == boxes[3]
    assert boxes[0] != boxes[1] != boxes[4]


@pytest.mark.parametrize(
    "text",
    [
        "a di\ufb00erent word",
        "the de\ufb01nition",
        "a re\ufb02ection",
        "two coe\ufb03cients",
        "the ba\ufb04ed cat",
        "\ufb01ve in o\ufb03ce sta\ufb00",
    ],
)
def test_a_word_with_a_ligature_stays_whole_on_one_line(tmp_path: Path, text: str) -> None:
    result = extract(build_ligature_pdf(tmp_path / "lig.pdf", [(text, 50, 100, 0)]), None)
    assert _texts(result.lines) == [_plain(text)]


@pytest.mark.parametrize("angle", [30, 45, 90, 135, 180, 270, 315])
def test_a_ligature_stays_whole_in_turned_text(tmp_path: Path, angle: int) -> None:
    run = ("Con\ufb01dential sta\ufb00", 300, 400, angle)
    result = extract(build_ligature_pdf(tmp_path / "turned.pdf", [run]), None)
    assert _texts(result.lines) == ["Confidential staff"]
    assert result.lines[0].angle == angle


def test_separate_words_beside_a_ligature_stay_apart(tmp_path: Path) -> None:
    """Only letters of one glyph are joined: not words with a space, not runs with a gap and no
    space (two columns, or a word gap), and not rows under each other."""
    runs = [
        ("sta\ufb00 inside", 50, 100, 0.0),
        ("o\ufb00", 50, 200, 0.0),  # ends at x 87
        ("ice", 93, 200, 0.0),  # a word gap of 6 pt on the same line, with no space character
        ("cli\ufb00", 50, 300, 0.0),
        ("inland", 350, 300, 0.0),
        ("o\ufb00", 50, 400, 0.0),
        ("ice", 50, 424, 0.0),
    ]
    result = extract(build_ligature_pdf(tmp_path / "apart.pdf", runs), None)
    assert sorted(_texts(result.lines)) == sorted(
        ["staff inside", "off ice", "cliff", "inland", "off", "ice"]
    )


def test_the_letters_of_a_ligature_share_its_box(tmp_path: Path) -> None:
    """Joining them must not move or widen the line."""
    whole = extract(build_ligature_pdf(tmp_path / "a.pdf", [("\ufb03", 50, 100, 0)]), None)
    # One glyph 900/1000 of 20 pt wide.
    box = whole.lines[0].box
    assert box[0] == pytest.approx(50, abs=0.1)
    assert box[2] == pytest.approx(68, abs=0.1)
