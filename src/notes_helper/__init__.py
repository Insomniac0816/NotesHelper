"""Notes Helper: offline notebook app for lecture PDFs."""


def main() -> None:
    """Console-script entry point."""
    from notes_helper.app import run  # imported lazily so the package imports without Qt

    raise SystemExit(run())
