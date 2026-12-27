"""One pdfium call at a time (task 9.20): the guard in ``conftest.py`` that fails a test which
breaks the rule does notice it, on any thread."""

from __future__ import annotations

import threading
from pathlib import Path

import pypdfium2 as pdfium

import pdfium_guard
from notes_helper.importer.render import PDFIUM_LOCK
from pdf_builder import PageSpec, build_pdf


def test_a_call_without_the_lock_is_noticed(tmp_path: Path) -> None:
    path = build_pdf(tmp_path / "a.pdf", [PageSpec().text("One", 40, 60)])
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(path)
    assert not pdfium_guard.unlocked
    assert len(document) == 1
    thread = threading.Thread(target=document.get_page_size, args=(0,))
    with PDFIUM_LOCK:  # held, but by this thread, not by the one that calls
        thread.start()
        thread.join()
        document.close()
    calls = pdfium_guard.unlocked[:]
    pdfium_guard.unlocked.clear()  # meant: this test does not fail for them
    assert [call.split(" from ")[0] for call in calls] == [
        "FPDF_GetPageCount",
        "FPDF_GetPageSizeByIndexF",
    ]
    assert "test_pdfium_lock.py" in calls[0]
