"""Only the PDF library and Qt text, none of the app: pages drawn and documents closed on a thread
while the main thread draws text. argv: native | switch"""
import sys, threading, time
import pypdfium2 as pdfium, pypdfium2.raw as raw, ctypes
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication
flags = raw.FPDF_NO_NATIVETEXT if sys.argv[1] == "switch" else 0
app = QApplication([])
doc = pdfium.PdfDocument.new()
for n in range(1, 31):
    page = doc.new_page(300 + n, 400)
    o = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(12))
    t = (f"Slide {n} some more words" + "\0").encode("utf-16-le")
    raw.FPDFText_SetText(o, ctypes.cast(ctypes.create_string_buffer(t), ctypes.POINTER(ctypes.c_ushort)))
    raw.FPDFPageObj_Transform(o, 1, 0, 0, 1, 40, 340); raw.FPDFPage_InsertObject(page.raw, o); page.gen_content(); page.close()
doc.save("s.pdf"); doc.close()
stop = time.time() + 40; count = [0]
def work():
    while time.time() < stop:
        d = pdfium.PdfDocument("s.pdf")
        for i in range(0, 30, 3):
            p = d[i]; b = p.render(scale=1 + (count[0] % 7) * 0.37, rev_byteorder=True, prefer_bgrx=True, extra_flags=flags); bytes(b.buffer); b.close(); p.close()
        d.close(); count[0] += 1
t = threading.Thread(target=work); t.start(); k = 0
while t.is_alive():
    k += 1; im = QImage(400, 80, QImage.Format.Format_ARGB32_Premultiplied); im.fill(0); q = QPainter(im)
    f = QFont(["Helvetica", "Arial", "Times", "Menlo"][k % 4]); f.setPixelSize(9 + k % 30); q.setFont(f); q.drawText(QRect(0, 0, 400, 80), Qt.AlignmentFlag.AlignLeft, "Slide words %d" % k); q.end()
print("documents", count[0], "texts", k)
