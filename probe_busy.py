"""Temporary (task 9.20), never merged. Makes each page drawing last longer inside pdfium, by drawing
it PROBE_BUSY times, so what else is in pdfium at that moment shows sooner."""
import os
import pypdfium2.raw as raw
BUSY = int(os.environ.get("PROBE_BUSY", "1"))
_draw = raw.FPDF_RenderPageBitmap
def draw(*args):
    for _ in range(BUSY):
        _draw(*args)
raw.FPDF_RenderPageBitmap = draw
