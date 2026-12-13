"""The standard-library PNG writer (importer/png.py)."""

import struct
import zlib

import pytest

from notes_helper.importer.png import bgr_to_rgb, encode_png


def _chunks(data: bytes) -> dict[bytes, bytes]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        chunks[kind] = body
        pos += 12 + length
    return chunks


@pytest.mark.parametrize(
    ("mode", "channels", "colour_type"), [("L", 1, 0), ("RGB", 3, 2), ("RGBA", 4, 6)]
)
def test_encode_png_round_trip(mode: str, channels: int, colour_type: int) -> None:
    width, height = 3, 2
    pixels = bytes(range(width * height * channels))
    chunks = _chunks(encode_png(width, height, mode, pixels))  # type: ignore[arg-type]
    assert struct.unpack(">IIBBBBB", chunks[b"IHDR"]) == (width, height, 8, colour_type, 0, 0, 0)
    raw = zlib.decompress(chunks[b"IDAT"])
    row = width * channels
    assert raw == b"".join(b"\x00" + pixels[y * row : (y + 1) * row] for y in range(height))
    assert chunks[b"IEND"] == b""


def test_encode_png_rejects_wrong_length() -> None:
    with pytest.raises(ValueError, match="expected 18 bytes"):
        encode_png(3, 2, "RGB", b"\x00" * 17)


def test_bgr_to_rgb() -> None:
    assert bgr_to_rgb(bytes([1, 2, 3, 4, 5, 6]), 3, keep_alpha=False) == bytes([3, 2, 1, 6, 5, 4])
    # BGRx: the fourth byte is padding and is dropped.
    assert bgr_to_rgb(bytes([1, 2, 3, 9]), 4, keep_alpha=False) == bytes([3, 2, 1])
    assert bgr_to_rgb(bytes([1, 2, 3, 9]), 4, keep_alpha=True) == bytes([3, 2, 1, 9])
