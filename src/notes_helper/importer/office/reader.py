"""Opens a .pptx or .docx and reads it with the right reader (task 8.5). Must not import Qt."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from notes_helper.importer.office.docx import read_document
from notes_helper.importer.office.outline import Outline
from notes_helper.importer.office.package import OfficeError, Package
from notes_helper.importer.office.pptx import read_slides


def read_outline(
    path: Path,
    image_dir: Path,
    *,
    progress: Callable[[int, int], None],
    check: Callable[[], None],
) -> Outline:
    """Read the file, and copy its pictures to ``image_dir``. ``progress`` is told after each
    slide; both it and ``check`` may raise to stop. Which reader depends on what is inside, not
    on the name. Raises ``OfficeError`` if it is protected, damaged or something else."""
    with Package(path) as package:
        main = package.main_part()
        root = package.xml(main)
        if root is not None and root.tag == "p:presentation":
            return read_slides(package, main, root, image_dir, path.stem, progress)
        if root is not None and root.tag == "w:document":
            return read_document(package, main, root, image_dir, path.stem, check)
        raise OfficeError("damaged")
