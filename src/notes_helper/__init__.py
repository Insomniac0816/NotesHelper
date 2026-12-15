"""Notes Helper: offline notebook app for lecture PDFs."""

import sys


def main() -> None:
    """Console-script entry point, and the packaged app's (task 5.6)."""
    from notes_helper.bundle_check import check_bundle, report_path

    report = report_path(sys.argv)
    if report is not None:  # the build scripts' check of a packaged app: no window
        raise SystemExit(check_bundle(report))
    from notes_helper.app import run  # imported lazily so the package imports without Qt

    raise SystemExit(run())
