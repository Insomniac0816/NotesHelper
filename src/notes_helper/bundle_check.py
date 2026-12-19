"""Check that a packaged app has what it needs at run time (task 5.6).

``NotesHelper --check-bundle=REPORT`` runs these checks without opening a window, writes one
line per check to ``REPORT`` and exits 0 when all pass, 1 otherwise. The build scripts run it
on the freshly built app, so a missing library or plugin fails the build, not a student's
first import. A file, not the console: a packaged windowed app has no console to print to.

The checks: pdfium loads and can make a PDF, Qt can read GIF, WebP and SVG pictures (the
``qgif``, ``qwebp`` and ``qsvg`` plugins that animated covers, wallpapers and icons need), the
logo asset is there, the formula fonts and their licence are there (task 7.23), a typed
equation draws (task 7.24: ziamath's own font and latex2mathml's symbol table are data files
PyInstaller would not find by itself), and the version comes from the package metadata, not
the fallback.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

OPTION = "--check-bundle"
REQUIRED_IMAGE_FORMATS = ("gif", "webp", "svg", "png", "jpeg")


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str

    def line(self) -> str:
        return f"{'PASS' if self.ok else 'FAIL'}  {self.name}: {self.detail}"


def _guard(name: str, run: Callable[[], Check]) -> Check:
    try:
        return run()
    except Exception as error:  # a broken bundle can fail in any way: report, don't crash
        return Check(name, False, f"{type(error).__name__}: {error}")


def _pdfium() -> Check:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument.new()
    try:
        document.new_page(200, 100)
        pages = len(document)
    finally:
        document.close()
    return Check("pdfium", pages == 1, f"made a {pages}-page PDF with {pdfium.PDFIUM_INFO}")


def _image_formats() -> Check:
    from PySide6.QtGui import QImageReader, QMovie

    readable = {bytes(f.data()).decode().lower() for f in QImageReader.supportedImageFormats()}
    animated = {bytes(f.data()).decode().lower() for f in QMovie.supportedFormats()}
    missing = [f for f in REQUIRED_IMAGE_FORMATS if f not in readable]
    missing += [f"{f} (animated)" for f in ("gif", "webp") if f not in animated]
    detail = f"missing {', '.join(missing)}" if missing else "gif, webp (animated), svg, png, jpeg"
    return Check("image formats", not missing, detail)


def _logo() -> Check:
    from importlib.resources import files

    text = files("notes_helper.ui").joinpath("assets", "logo.svg").read_text(encoding="utf-8")
    return Check("logo asset", "<svg" in text, f"{len(text)} characters")


def _maths_fonts() -> Check:
    from importlib.resources import files

    from notes_helper.ui.text_formats import MATH_FONT_FILES

    # Read, not loaded: Qt's font database needs a GUI application, and this check has none.
    folder = files("notes_helper.ui").joinpath("assets", "fonts")
    sizes = [len(folder.joinpath(name).read_bytes()) for name in MATH_FONT_FILES]
    heads = [folder.joinpath(name).read_bytes()[:4] for name in MATH_FONT_FILES]
    ok = all(head == b"OTTO" for head in heads) and folder.joinpath("STIX-OFL.txt").is_file()
    return Check(
        "maths fonts",
        ok,
        ", ".join(f"{n} {k // 1024} KB" for n, k in zip(MATH_FONT_FILES, sizes, strict=True)),
    )


def _equations() -> Check:
    from notes_helper.core.equation import render

    drawn = render(r"\frac{a}{\sigma}", 20.0, "#000000")
    return Check("equations", drawn.ok, drawn.problem or f"{len(drawn.svg)} characters of SVG")


def _version() -> Check:
    from importlib.metadata import version

    found = version("notes-helper")  # raises when the metadata was not bundled
    return Check("version", bool(found), found)


def run_checks() -> list[Check]:
    """Every check, in order. Needs a ``QCoreApplication`` for Qt to find its plugins."""
    return [
        _guard("pdfium", _pdfium),
        _guard("image formats", _image_formats),
        _guard("logo asset", _logo),
        _guard("maths fonts", _maths_fonts),
        _guard("equations", _equations),
        _guard("version", _version),
    ]


def report_path(argv: Sequence[str]) -> Path | None:
    """The report file named by ``--check-bundle=REPORT``, or None when not asked."""
    for arg in argv[1:]:
        if arg.startswith(OPTION + "="):
            return Path(arg.split("=", 1)[1])
    return None


def check_bundle(report: Path) -> int:
    """Run the checks, write them to ``report`` and return the exit code."""
    from PySide6.QtCore import QCoreApplication

    # No window: picture plugins load without a GUI platform plugin.
    app = QCoreApplication.instance() or QCoreApplication([sys.argv[0]])
    checks = run_checks()
    del app
    frozen = getattr(sys, "frozen", False)
    lines = [f"Notes Helper bundle check ({'packaged' if frozen else 'from source'})"]
    lines += [check.line() for check in checks]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if all(check.ok for check in checks) else 1
