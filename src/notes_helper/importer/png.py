"""Minimal PNG writer using only the standard library, so no imaging package is needed."""

from __future__ import annotations

import struct
import zlib
from typing import Literal

PngMode = Literal["L", "RGB", "RGBA"]

_CHANNELS: dict[PngMode, int] = {"L": 1, "RGB": 3, "RGBA": 4}
_COLOUR_TYPE: dict[PngMode, int] = {"L": 0, "RGB": 2, "RGBA": 6}


def encode_png(width: int, height: int, mode: PngMode, pixels: bytes) -> bytes:
    """Encode 8-bit ``pixels`` (rows top to bottom, no padding) as a PNG file."""
    row = width * _CHANNELS[mode]
    if width <= 0 or height <= 0 or len(pixels) != row * height:
        raise ValueError(f"expected {row * height} bytes for {width}x{height} {mode}")
    # Filter type 0 (none) before each row.
    raw = b"".join(b"\x00" + pixels[y * row : (y + 1) * row] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, _COLOUR_TYPE[mode], 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def bgr_to_rgb(data: bytes, channels: int, keep_alpha: bool) -> bytes:
    """Reorder PDFium's BGR, BGRx or BGRA pixels to RGB (or RGBA if ``keep_alpha``)."""
    n = len(data) // channels
    out_channels = 4 if keep_alpha else 3
    out = bytearray(n * out_channels)
    out[0::out_channels] = data[2::channels]
    out[1::out_channels] = data[1::channels]
    out[2::out_channels] = data[0::channels]
    if keep_alpha:
        out[3::4] = data[3::channels]
    return bytes(out)
