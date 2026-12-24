"""Golden file tests for the Markdown export (task 5.1): each fixture PDF goes through the
real import, is exported, and must match its golden file byte for byte. The export must
also render as intended (checked with markdown-it, see ``markdown_check``), and every
picture it links must have been copied.

The fixtures' golden files live in ``fixtures/expected/markdown/``. Like the expected JSON
files, they hold course text, so they stay on each developer's machine (see .gitignore).
``tests/golden/lecture.md``, from a PDF the tests build themselves, is committed and always
runs.

After a deliberate change to the import or the export, rewrite the golden files and check
the difference by hand before committing:

    uv run pytest tests/test_markdown_fixtures.py --update-golden
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from fixture_loader import FIXTURES_DIR, fixture_names, require_fixture
from import_helpers import LECTURE_TITLE, lecture_pdf
from markdown_check import expected_outline, rendered_outline
from notes_helper.db import Repository, connect
from notes_helper.db.export import export_note
from notes_helper.importer.pipeline import import_file

FIXTURE_GOLDEN_DIR: Final = FIXTURES_DIR / "expected" / "markdown"
LECTURE_GOLDEN: Final = Path(__file__).resolve().parent / "golden" / "lecture.md"


def _export(pdf: Path, tmp_path: Path, name: str) -> str:
    """Import ``pdf`` into a new library, export it, check it renders as intended and
    that its pictures were copied. Returns the Markdown text."""
    library, out = tmp_path / "library", tmp_path / "out"
    repo = Repository(connect())
    outcome = import_file(pdf, repo, "Golden", library)
    result = export_note(repo, outcome.note.id, library, out, name)
    text = result.markdown.read_text(encoding="utf-8")

    assert result.missing == ()
    forest = repo.load_tree(outcome.note.id)
    assert rendered_outline(text) == expected_outline(forest, dict(result.links))
    linked = sorted(set(result.links.values()))
    assert linked == sorted(p.relative_to(out).as_posix() for p in result.images)
    assert all(p.stat().st_size > 0 for p in result.images)
    return text


def _compare(text: str, golden: Path, update: bool) -> None:
    if update:
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_text(text, encoding="utf-8", newline="\n")
        return
    expected = golden.read_text(encoding="utf-8")
    # Compare line lists so a failure shows which lines differ.
    assert text.splitlines() == expected.splitlines(), f"{golden.name} differs"
    assert text == expected


@pytest.mark.parametrize("name", fixture_names())
def test_fixture_exports_match_golden(
    name: str, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    fixture = require_fixture(name)
    if fixture.expected.is_scanned:
        pytest.skip(f"{name} is a scanned PDF: nothing to export")
    golden = FIXTURE_GOLDEN_DIR / f"{name}.md"
    update = bool(request.config.getoption("--update-golden"))
    if not update and not golden.is_file():
        pytest.skip(
            f"No golden file for {name}: run "
            "`uv run pytest tests/test_markdown_fixtures.py --update-golden` "
            f"and check fixtures/expected/markdown/{name}.md by hand"
        )
    _compare(_export(fixture.pdf_path, tmp_path, name), golden, update)


def test_built_lecture_export_matches_golden(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    pdf = lecture_pdf(tmp_path / "pdf")
    text = _export(pdf, tmp_path, "lecture")
    assert text.startswith(f"# {LECTURE_TITLE}\n")
    assert "![](images/lecture-" in text
    _compare(text, LECTURE_GOLDEN, bool(request.config.getoption("--update-golden")))
