"""Temporary (task 9.20), never merged. The app's page drawing on a thread, as the reader does it,
while the main thread makes PDFs with the tests' own builder. PROBE_LOCK=1: the builder takes the lock.
argv: seconds"""
import faulthandler, os, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, "tests")
faulthandler.enable()
from notes_helper.importer.render import PageRenderer
from pdf_builder import PageSpec, build_pdf
folder = Path(tempfile.mkdtemp())
def make(name):
    return build_pdf(folder / name, [PageSpec(width=300 + n, height=400).text(f"Slide {n}", 40, 60) for n in range(1, 31)])
first = make("first.pdf"); stop = time.time() + float(sys.argv[1]); drawn = [0]; wrong = [0]; errors = []
def work():
    while time.time() < stop:
        try:
            r = PageRenderer(first)
            for page in range(1, 31, 3):
                r.render(page, 1.0 + drawn[0] % 5 * 0.4); drawn[0] += 1
            r.close()
        except Exception as e:
            errors.append(repr(e))
t = threading.Thread(target=work); t.start(); made = 0
while t.is_alive():
    make("other.pdf"); made += 1
print(f"lock={os.environ.get('PROBE_LOCK', '0')} no crash: {drawn[0]} pages drawn, {made} PDFs made, {len(errors)} errors {errors[:2]}")
