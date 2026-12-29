"""Reading scanned pages (task 8.4): the engine, the scan step with a made-up reader, and the
whole import of a real scan."""

from __future__ import annotations

import re
import socket
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import onnxruntime
import pytest

from import_helpers import files_in, scanned_pdf
from notes_helper.db import Repository, connect
from notes_helper.importer import ocr
from notes_helper.importer import scan as scan_module
from notes_helper.importer.cjk import has_cjk
from notes_helper.importer.extract import extract
from notes_helper.importer.items import SCANNED_MESSAGE, ExtractResult, ScannedPdfError
from notes_helper.importer.ocr import OcrText
from notes_helper.importer.pipeline import (
    ImportCancelledError,
    PdfImportError,
    import_file,
    read_file,
)
from notes_helper.importer.scan import crop_text, read_scanned_pages
from pdf_builder import PageSpec, build_pdf, open_pdf

if TYPE_CHECKING:
    from notes_helper.importer.ocr import Pixels

SCAN = Path(__file__).parent / "data" / "scan-en-zh.pdf"
ROOT = Path(__file__).parents[1]


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / "library.db"))


def text_at(
    text: str,
    x: float,
    y: float,
    size: float = 30,
    *,
    score: float = 0.99,
    stroke: float = 0.07,
    tilt: float = 0.0,
) -> OcrText:
    """A line read at (x, y): its left end and middle, in pixels."""
    width = size * (len(text) if has_cjk(text) else 0.5 * len(text))
    return OcrText(text, score, (x + width / 2, y), width, 1.4 * size, tilt, size, stroke)


class Fake:
    """Reads the texts given for each picture in turn, and counts the pictures."""

    def __init__(self, *pages: list[OcrText]) -> None:
        self.pages = pages
        self.calls = 0

    def __call__(self, picture: Pixels, check: Callable[[], None] = lambda: None) -> list[OcrText]:
        check()
        self.calls += 1
        return self.pages[(self.calls - 1) % len(self.pages)]


def _mixed(folder: Path) -> Path:
    """Pages 1 and 3 have text; page 2 is a scan (page 1 of the made-up scan)."""
    path = build_pdf(
        folder / "text.pdf",
        [PageSpec(720, 540).text(f"Typed page {n}", 50, 60, 24) for n in (1, 3)],
    )
    with open_pdf(path) as typed, open_pdf(SCAN) as scan:
        typed.import_pages(scan, [0], index=1)
        typed.save(folder / "mixed.pdf")
    return folder / "mixed.pdf"


# The engine


def test_onnx_runtime_stays_at_the_version_without_an_uploader() -> None:
    """Later macOS builds of ONNX Runtime can send telemetry. Notes Helper makes no network
    calls: check a new version for an uploader before changing this (docs/ocr-comparison.md)."""
    assert version("onnxruntime") == "1.23.2"
    assert '"onnxruntime==1.23.2"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_the_engine_turns_trace_events_off(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(onnxruntime, "disable_telemetry_events", lambda: calls.append("off"))
    ocr.OcrEngine()
    assert calls == ["off"]


def test_a_blank_or_tiny_picture_has_no_text() -> None:
    assert ocr.read_picture(np.full((200, 300, 3), 255, np.uint8)) == []
    assert ocr.read_picture(np.zeros((1, 1, 3), np.uint8)) == []


def test_reading_stops_when_the_check_raises() -> None:
    with pytest.raises(ImportCancelledError):
        ocr.read_picture(np.full((200, 300, 3), 255, np.uint8), _cancel)


def _cancel() -> None:
    raise ImportCancelledError()


def test_a_scan_is_read_with_no_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the import opened a connection")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(ocr, "_engine", None)  # load the models here, not in a test before
    assert read_file(SCAN, tmp_path / "library").pages == 4


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_onnx_runtime_has_no_way_to_the_network() -> None:
    """Its libraries do not load any of the Windows ones that open connections."""
    folder = Path(onnxruntime.__file__).parent / "capi"
    libraries = [*folder.glob("*.dll"), *folder.glob("*.pyd")]
    assert libraries
    for library in libraries:
        data = library.read_bytes().lower()
        for name in (b"ws2_32.dll", b"winhttp.dll", b"wininet.dll", b"urlmon.dll", b"wsock32.dll"):
            assert name not in data, (library.name, name)


# Which pages are read


def test_a_mixed_pdf_reads_only_the_pages_that_need_it(tmp_path: Path) -> None:
    pdf = _mixed(tmp_path)
    before = extract(pdf, tmp_path / "a", scans=True)
    reader = Fake([text_at("Read from the picture, with enough letters to be a page", 100, 100)])
    seen: list[tuple[int, int]] = []
    after = read_scanned_pages(
        pdf, before, reader=reader, progress=lambda done, total: seen.append((done, total))
    )
    assert reader.calls == 1 and seen == [(0, 1), (1, 1)]
    assert [page.read for page in after.pages] == [False, True, False]
    assert (after.pages[0], after.pages[2]) == (before.pages[0], before.pages[2])
    assert [line.text for line in after.pages[1].lines] == [
        "Read from the picture, with enough letters to be a page"
    ]


def test_a_pdf_with_text_is_not_read(tmp_path: Path) -> None:
    pdf = build_pdf(tmp_path / "t.pdf", [PageSpec().text("Plain text", 50, 60)])
    found, reader = extract(pdf, tmp_path / "a", scans=True), Fake([])
    assert read_scanned_pages(pdf, found, reader=reader) is found and reader.calls == 0


def test_extract_alone_still_refuses_a_scan(tmp_path: Path) -> None:
    with pytest.raises(ScannedPdfError):
        extract(scanned_pdf(tmp_path), tmp_path / "a")


# From what was read to lines


def _scan(tmp_path: Path, *pages: list[OcrText]) -> ExtractResult:
    spec = [PageSpec().image(0, 0, 600, 800, px=(60, 80), mark=True) for _ in pages]
    pdf = build_pdf(tmp_path / "s.pdf", spec)
    found = extract(pdf, tmp_path / "a", scans=True)
    return read_scanned_pages(pdf, found, reader=Fake(*pages))


BODY = [
    text_at(f"Body line number {n} with a good few letters", 200, 400 + 60 * n) for n in range(4)
]


def test_unsure_and_tiny_text_is_flagged_not_dropped(tmp_path: Path) -> None:
    page = [
        *BODY,
        text_at("smudge", 200, 900, score=0.2),
        text_at("menu in a screenshot", 200, 1000, 10),
    ]
    result = _scan(tmp_path, page)
    assert [line.text for line in result.pages[0].lines] == [t.text for t in BODY]
    flagged = {r.content for r in result.removed if r.reason == "uncertain_text"}
    assert flagged == {"smudge", "menu in a screenshot"}


def test_the_page_picture_is_flagged_and_stays_when_there_is_little_text(tmp_path: Path) -> None:
    result = _scan(tmp_path, BODY, [text_at("A photo", 200, 400)])
    full, photo = result.pages
    assert full.images == () and len(photo.images) == 1
    assert [r.page for r in result.removed if r.reason == "scanned_page"] == [1]


TITLED = [
    text_at("A title that", 200, 200, 60),
    text_at("takes two lines", 200, 290, 60),
    *BODY,
]


def test_the_picture_stays_under_the_title_when_the_pdf_is_not_a_scan(tmp_path: Path) -> None:
    """An infographic slide among typed ones: its text is read, and the picture is kept."""
    pdf = _mixed(tmp_path)
    page = read_scanned_pages(pdf, extract(pdf, tmp_path / "a", scans=True), reader=Fake(TITLED))
    items, lines = page.pages[1].items, page.pages[1].lines
    assert [line.text for line in lines[:2]] == ["A title that", "takes two lines"]
    assert items == (*lines[:2], *page.pages[1].images, *lines[2:])
    assert not [r for r in page.removed if r.reason == "scanned_page"]


def _flagged(result: ExtractResult) -> set[str | None]:
    return {r.content for r in result.removed if r.reason == "uncertain_text"}


def test_text_on_something_in_a_photo_is_flagged_with_the_scraps_beside_it(tmp_path: Path) -> None:
    photo = [
        text_at("26 cm notebook", 200, 1200, tilt=6.5),
        text_at("Not", 200, 1150, tilt=6.5),
        text_at("cm", 415, 1210),
    ]
    level = text_at("Step", 200, 1500, tilt=3.9)  # a short level word can measure as leaning
    far = text_at("No", 900, 1700)
    result = _scan(tmp_path, [*BODY, *photo, level, far])
    assert [line.text for line in result.pages[0].lines] == [
        *(text.text for text in BODY), "Step", "No",
    ]  # fmt: skip
    assert _flagged(result) == {text.text for text in photo}


def test_a_page_scanned_askew_keeps_its_text(tmp_path: Path) -> None:
    askew = [replace(text, tilt=6.0) for text in BODY]
    result = _scan(tmp_path, askew)
    assert len(result.pages[0].lines) == len(BODY) and _flagged(result) == set()


def test_a_leaning_photo_does_not_tilt_a_level_page(tmp_path: Path) -> None:
    title = text_at("A LARGE LEVEL TITLE", 200, 200, 100)
    code = [text_at(f"leaning code number {n}", 900, 900 + 40 * n, 20, tilt=6.5) for n in range(9)]
    result = _scan(tmp_path, [title, *code])
    assert [line.text for line in result.pages[0].lines] == [title.text]
    assert _flagged(result) == {text.text for text in code}


def test_near_sizes_are_one_and_thick_strokes_are_bold(tmp_path: Path) -> None:
    title = text_at("A title", 200, 200, 45, stroke=0.1)
    off = text_at("Measured a little small, as happens", 200, 900, 26.5)
    lines = _scan(tmp_path, [title, *BODY, off]).pages[0].lines
    assert [line.bold for line in lines] == [True, False, False, False, False, False]
    assert len({line.size for line in lines[1:]}) == 1 and lines[0].size > lines[1].size


def test_a_label_read_apart_joins_its_text(tmp_path: Path) -> None:
    page = [
        text_at("1.", 200, 400),
        text_at("First point of a list of several", 240, 402),
        *BODY[1:],
    ]
    assert _scan(tmp_path, page).pages[0].lines[0].text == "1. First point of a list of several"


def test_a_footer_misread_on_one_page_gets_the_usual_text(tmp_path: Path) -> None:
    good = text_at("Copyright Someone. All rights reserved.", 200, 2350)
    bad = text_at("Copyright Someone.Al rights reserved.", 200, 2350)
    result = _scan(tmp_path, [*BODY, good], [*BODY, good], [*BODY, good], [*BODY, bad])
    assert {page.lines[-1].text for page in result.pages} == {good.text}


# The whole import


def test_a_scan_imports_with_progress(tmp_path: Path, repo: Repository) -> None:
    seen: list[tuple[str, int, int]] = []
    outcome = import_file(
        SCAN, repo, "Geography", tmp_path / "library", progress=lambda *step: seen.append(step)
    )
    assert [step[1:] for step in seen if step[0] == "recognising"] == [(n, 4) for n in range(5)]
    assert (outcome.read, outcome.pages) == (4, 4)
    assert outcome.removed == 8  # footers and page numbers; the page pictures are not counted
    contents = [t.node.content for top in repo.load_tree(outcome.note.id) for t in top.walk()]
    assert "湖泊的形成" in contents and "How a river begins" in contents
    assert {t.node.source_page for top in repo.load_tree(outcome.note.id) for t in top.walk()} == {
        1, 2, 3, 4,
    }  # fmt: skip


def test_cancel_while_reading_pictures_keeps_nothing(tmp_path: Path, repo: Repository) -> None:
    library, cancelled = tmp_path / "library", False

    def progress(stage: str, done: int, total: int) -> None:
        nonlocal cancelled
        cancelled = cancelled or (stage == "recognising" and done == 1)

    with pytest.raises(ImportCancelledError):
        read_file(SCAN, library, progress=progress, is_cancelled=lambda: cancelled)
    assert files_in(library) == [] and repo.list_notebooks() == []


def test_a_scan_with_no_text_says_so(tmp_path: Path, repo: Repository) -> None:
    with pytest.raises(PdfImportError, match=re.escape(SCANNED_MESSAGE)):
        import_file(scanned_pdf(tmp_path), repo, "Book", tmp_path / "library")


# Text from picture


def test_crop_text_reads_the_box_only() -> None:
    lines = crop_text(SCAN, 3, (40, 110, 500, 255))
    assert lines[0] == "湖泊的形成" and len(lines) == 4
    assert "冰川融化后留下的洼地会积水成湖" in lines[1]


def test_crop_text_finds_nothing_in_an_empty_box() -> None:
    assert crop_text(SCAN, 1, (500, 300, 700, 400)) == []


# Pages read side by side (task 9.15)


def _scans(folder: Path, count: int) -> Path:
    path = build_pdf(folder / "one.pdf", [PageSpec(720, 540).text("Typed", 50, 60, 24)])
    with open_pdf(path) as typed, open_pdf(SCAN) as scan:
        for _ in range(count):
            typed.import_pages(scan, [0])
        typed.save(folder / "scans.pdf")
    return folder / "scans.pdf"


class Slow:
    """Reads "Page 1", "Page 2"... by the order the pictures come in; the later, the faster."""

    def __init__(self, fail_at: int = 0) -> None:
        self.lock = threading.Lock()
        self.threads: set[str] = set()
        self.calls = self.stopped = self.at_once = self.most = 0
        self.fail_at = fail_at

    def __call__(self, picture: Pixels, check: Callable[[], None] = lambda: None) -> list[OcrText]:
        with self.lock:
            self.calls += 1
            number = self.calls
            self.threads.add(threading.current_thread().name)
            self.at_once += 1
            self.most = max(self.most, self.at_once)
        try:
            if number == self.fail_at:
                raise ValueError("broken")
            for _ in range(20 if number % 2 else 2):
                time.sleep(0.01)
                check()
        except CancelledError:
            self.stopped += 1
            raise
        finally:
            with self.lock:
                self.at_once -= 1
        return [text_at(f"Page {number} with enough letters to be read as text", 100, 100)]


def _side_by_side(monkeypatch: pytest.MonkeyPatch, reader: Slow) -> None:
    """``reader`` in the place of the app's own, two pages at once on any machine."""
    monkeypatch.setattr(scan_module, "read_picture", reader)
    monkeypatch.setattr(scan_module, "pictures_at_once", lambda: 2)


def test_pages_read_side_by_side_keep_their_order(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reader = Slow()
    _side_by_side(monkeypatch, reader)
    pdf = _scans(tmp_path, 5)
    seen: list[tuple[int, int]] = []
    after = read_scanned_pages(
        pdf,
        extract(pdf, tmp_path / "a", scans=True),
        reader=reader,
        progress=lambda done, total: seen.append((done, total)),
    )
    first = [page.lines[0].text.split(" with")[0] for page in after.pages if page.lines]
    assert [text for text in first if text.startswith("Page")] == [f"Page {n}" for n in range(1, 6)]
    assert seen == [(n, 5) for n in range(6)]
    assert reader.most == 2


def test_a_cancel_stops_the_pages_being_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reader = Slow()
    _side_by_side(monkeypatch, reader)
    pdf = _scans(tmp_path, 5)
    extracted = extract(pdf, tmp_path / "a", scans=True)
    checked: set[str] = set()

    def check() -> None:
        checked.add(threading.current_thread().name)
        if reader.calls >= 2:
            raise ImportCancelledError()

    with pytest.raises(ImportCancelledError):
        read_scanned_pages(pdf, extracted, reader=reader, check=check)
    assert reader.calls <= 3
    assert reader.at_once == 0  # none goes on behind the student's back
    assert checked == {threading.current_thread().name}


def test_an_error_on_one_page_ends_the_import(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reader = Slow(fail_at=2)
    _side_by_side(monkeypatch, reader)
    pdf = _scans(tmp_path, 4)
    with pytest.raises(ValueError, match="broken"):
        read_scanned_pages(pdf, extract(pdf, tmp_path / "a", scans=True), reader=reader)
    assert reader.at_once == 0


def test_two_pictures_at_most_are_read_at_once() -> None:
    assert 1 <= ocr.pictures_at_once() <= 2
