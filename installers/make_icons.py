"""Make the app's file icons from the logo (task 5.6): ``NotesHelper.ico`` for Windows and
``NotesHelper.icns`` for macOS, both PNG-based, written without Pillow or ``iconutil``.

    uv run python installers/make_icons.py build/icons

The logo is ``src/notes_helper/ui/assets/logo.svg`` (from ``docs/design/Logo.svg``), the
same picture the window and Settings show. On macOS it is drawn at Apple's icon size, 824 of
1024 pixels with a clear margin, so it matches other apps in the Dock; on Windows it fills the
icon.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "src" / "notes_helper" / "ui" / "assets" / "logo.svg"

ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
# icns entry types holding PNG data, with their pixel size.
ICNS_TYPES: tuple[tuple[bytes, int], ...] = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"ic11", 32),  # 16 @2x
    (b"ic12", 64),  # 32 @2x
    (b"ic07", 128),
    (b"ic13", 256),  # 128 @2x
    (b"ic08", 256),
    (b"ic14", 512),  # 256 @2x
    (b"ic09", 512),
    (b"ic10", 1024),  # 512 @2x
)
MACOS_SCALE = 824 / 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def render_png(svg: bytes, size: int, scale: float = 1.0) -> bytes:
    """The SVG drawn centred on a transparent ``size`` square at ``scale`` of its width."""
    renderer = QSvgRenderer(QByteArray(svg))
    if not renderer.isValid():
        raise ValueError("not a valid SVG")
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    side = size * scale
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    renderer.render(painter, QRectF((size - side) / 2, (size - side) / 2, side, side))
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("could not encode PNG")
    buffer.close()
    return bytes(data.data())


def ico_bytes(pngs: dict[int, bytes]) -> bytes:
    """A Windows .ico holding one PNG per size (supported since Windows Vista)."""
    sizes = sorted(pngs)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = len(header) + 16 * len(sizes)
    entries, images = b"", b""
    for size in sizes:
        data = pngs[size]
        side = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        images += data
        offset += len(data)
    return header + entries + images


def icns_bytes(pngs: dict[int, bytes]) -> bytes:
    """A macOS .icns with an entry for each type in ``ICNS_TYPES``."""
    body = b""
    for kind, size in ICNS_TYPES:
        data = pngs[size]
        body += kind + struct.pack(">I", 8 + len(data)) + data
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


def make_icons(folder: Path, svg: bytes | None = None) -> tuple[Path, Path]:
    """Write ``NotesHelper.ico`` and ``NotesHelper.icns`` into ``folder``. Needs a
    ``QGuiApplication``."""
    svg = LOGO.read_bytes() if svg is None else svg
    folder.mkdir(parents=True, exist_ok=True)
    windows = {size: render_png(svg, size) for size in ICO_SIZES}
    mac_sizes = {size for _, size in ICNS_TYPES}
    mac = {size: render_png(svg, size, MACOS_SCALE) for size in mac_sizes}
    ico, icns = folder / "NotesHelper.ico", folder / "NotesHelper.icns"
    ico.write_bytes(ico_bytes(windows))
    icns.write_bytes(icns_bytes(mac))
    (folder / "NotesHelper-1024.png").write_bytes(mac[1024])  # for a DMG or web page
    return ico, icns


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python installers/make_icons.py OUTPUT_FOLDER", file=sys.stderr)
        return 2
    app = QGuiApplication.instance() or QGuiApplication([argv[0], "-platform", "offscreen"])
    ico, icns = make_icons(Path(argv[1]))
    del app
    print(f"wrote {ico} and {icns}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
