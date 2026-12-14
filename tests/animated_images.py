"""Animated GIF and WebP files built by hand for tests (Qt can only write still images)."""

from __future__ import annotations

import struct
from collections.abc import Sequence

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage


def animated_gif(width: int, height: int, colours: Sequence[str], delay_cs: int = 10) -> bytes:
    """A looping GIF with one solid frame per colour (``#rrggbb``)."""
    palette = [QColor(c) for c in colours]
    size = 2
    while size < max(len(palette), 2):
        size *= 2
    table = b"".join(bytes((c.red(), c.green(), c.blue())) for c in palette)
    table += b"\0" * 3 * (size - len(palette))
    bits = size.bit_length() - 2  # global colour table size field
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", width, height, 0x80 | bits, 0, 0)
    out += table
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    for index in range(len(palette)):
        out += b"\x21\xf9\x04\x00" + struct.pack("<H", delay_cs) + b"\x00\x00"
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0)
        out += _lzw_solid(index, width * height, max(bits + 1, 2))
    out += b"\x3b"
    return bytes(out)


def _lzw_solid(index: int, pixels: int, min_code: int) -> bytes:
    """Image data for ``pixels`` pixels of colour ``index``, written without compression:
    a clear code before every pixel keeps the code width fixed."""
    clear, end = 1 << min_code, (1 << min_code) + 1
    width = min_code + 1
    codes = [code for _ in range(pixels) for code in (clear, index)] + [end]
    value = bit = 0
    data = bytearray()
    for code in codes:
        value |= code << bit
        bit += width
        while bit >= 8:
            data.append(value & 0xFF)
            value >>= 8
            bit -= 8
    if bit:
        data.append(value & 0xFF)
    out = bytearray([min_code])
    for start in range(0, len(data), 255):
        chunk = data[start : start + 255]
        out += bytes([len(chunk)]) + chunk
    return bytes(out + b"\x00")


def animated_webp(width: int, height: int, colours: Sequence[str], duration_ms: int = 100) -> bytes:
    """A looping animated WebP with one solid frame per colour: Qt's still WebP frames
    wrapped in the animation container."""
    frames = b""
    for colour in colours:
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor(colour))
        bitstream = _still_webp_chunk(image)
        header = (
            _u24(0) + _u24(0) + _u24(width - 1) + _u24(height - 1) + _u24(duration_ms) + b"\x00"
        )
        frames += _chunk(b"ANMF", header + bitstream)
    vp8x = _chunk(b"VP8X", bytes([0x02, 0, 0, 0]) + _u24(width - 1) + _u24(height - 1))
    anim = _chunk(b"ANIM", b"\0\0\0\0" + struct.pack("<H", 0))
    body = b"WEBP" + vp8x + anim + frames
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _still_webp_chunk(image: QImage) -> bytes:
    """The image chunk (``VP8 `` or ``VP8L``, with its header) of a still WebP."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "WEBP", 100)  # type: ignore[call-overload]
    buffer.close()
    raw = bytes(data.data())
    assert raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    offset = 12
    while offset < len(raw):
        tag = raw[offset : offset + 4]
        (size,) = struct.unpack("<I", raw[offset + 4 : offset + 8])
        end = offset + 8 + size + (size & 1)
        if tag in (b"VP8 ", b"VP8L"):
            return raw[offset:end]
        offset = end
    raise AssertionError("Qt wrote a WebP with no image chunk")


def _chunk(tag: bytes, payload: bytes) -> bytes:
    pad = b"\0" if len(payload) & 1 else b""
    return tag + struct.pack("<I", len(payload)) + payload + pad


def _u24(value: int) -> bytes:
    return struct.pack("<I", value)[:3]
