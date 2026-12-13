"""Shared PDFs and checks for the import pipeline and import screen tests."""

from __future__ import annotations

from pathlib import Path

from notes_helper.db import Repository
from pdf_builder import PageSpec, build_pdf

LECTURE_TITLE = "Chapter 4 Memory Systems"
LECTURE_PAGES = 4
LECTURE_NODES = 10  # chapter, 4 blocks with a line each, 1 image
LECTURE_REMOVED = 4  # a page number on each page


def lecture_pdf(folder: Path, name: str = "lecture.pdf") -> Path:
    """Four slides: a chapter title, a titled topic with two points on each, a diagram on
    page 2 and a page number in the corner of each."""
    pages = []
    for n in range(1, LECTURE_PAGES + 1):
        page = PageSpec()
        if n == 1:
            page.text(LECTURE_TITLE, 50, 40, 28)
        page.text(f"Topic {n}", 50, 100, 20)
        page.text(f"First point about topic {n}", 70, 140)
        page.text(f"Second point about topic {n}", 70, 160)
        if n == 2:
            page.image(50, 200, 300, 200, px=(60, 40), mark=True)
        page.text(str(n), 540, 770, 10)
        pages.append(page)
    folder.mkdir(parents=True, exist_ok=True)
    return build_pdf(folder / name, pages)


def scanned_pdf(folder: Path) -> Path:
    """Every page is just a picture."""
    folder.mkdir(parents=True, exist_ok=True)
    pages = [PageSpec().image(0, 0, 600, 800, px=(60, 80), mark=True) for _ in range(2)]
    return build_pdf(folder / "scan.pdf", pages)


def files_in(folder: Path) -> list[Path]:
    """Every file and folder under ``folder``, so a test can check nothing was left."""
    return sorted(folder.rglob("*")) if folder.exists() else []


def is_empty(repo: Repository) -> bool:
    """No notebooks (and so no notes or nodes) in the database."""
    return repo.list_notebooks() == []
