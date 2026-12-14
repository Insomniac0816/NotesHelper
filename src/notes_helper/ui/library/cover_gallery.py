"""The cover gallery: pictures uploaded as notebook covers, shared by all notebooks.

The app keeps its own copy of each picture in ``covers/`` in the library folder, so moving or
deleting the original does not break a cover. A picture whose file content is already in the
gallery is reused.

- A still picture is scaled down to at most ``MAX_SIDE`` pixels on the long side and saved
  as PNG (if it has transparency) or JPEG.
- An animated GIF or WebP (more than one frame) is kept as it is: Qt cannot write animated
  files. Its copy is named ``<hash>.gif`` or ``<hash>.webp``, so ``is_animated()`` can tell
  from the name alone. Files over ``max_animated_bytes`` are refused.
- A video gets its own message: it cannot be a cover.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QImageReader

from notes_helper.core.model import CoverImage
from notes_helper.db.files import COVERS_DIR
from notes_helper.db.repository import Repository

MAX_SIDE: Final = 1600
MAX_ANIMATED_BYTES: Final = 20 * 1024 * 1024
JPEG_QUALITY: Final = 90
ANIMATED_SUFFIXES: Final = frozenset({".gif", ".webp"})
UNREADABLE_MESSAGE: Final = (
    "This file could not be read as an image. Choose a PNG or JPEG photo, or an animated GIF "
    "or WebP."
)
VIDEO_MESSAGE: Final = (
    "Videos can't be used as a cover. Choose a photo, or an animated GIF or WebP."
)

# File name endings of common video formats, for files whose content does not say.
_VIDEO_SUFFIXES: Final = frozenset(
    {".mp4", ".m4v", ".mov", ".qt", ".webm", ".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg",
     ".3gp", ".3g2", ".ogv", ".ts", ".mts", ".m2ts"}
)  # fmt: skip
# ISO media brands (the ``ftyp`` box) that are still pictures, not videos.
_IMAGE_BRANDS: Final = frozenset({b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1", b"avif"})


def too_big_message(limit_bytes: int) -> str:
    return (
        f"This animated picture is over {limit_bytes // (1024 * 1024)} MB. Choose a smaller "
        "GIF or WebP."
    )


def is_animated(file_name: str) -> bool:
    """True if a gallery copy is animated (only animated pictures are kept as GIF or WebP)."""
    return Path(file_name).suffix.lower() in ANIMATED_SUFFIXES


def looks_like_video(data: bytes, name: str = "") -> bool:
    """True if ``data`` (a file's first bytes are enough) is a video: MP4 or MOV, WebM or
    MKV, AVI, MPEG, FLV or WMV. Falls back to the file name for other formats."""
    head = data[:16]
    if head[4:8] == b"ftyp":
        return head[8:12] not in _IMAGE_BRANDS
    if head[4:8] in (b"moov", b"mdat", b"wide"):  # QuickTime files without ftyp
        return True
    if head.startswith(
        (b"\x1a\x45\xdf\xa3", b"FLV", b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3",
         b"\x30\x26\xb2\x75\x8e\x66\xcf\x11")
    ):  # fmt: skip
        return True
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return True
    return Path(name).suffix.lower() in _VIDEO_SUFFIXES


class CoverImageError(Exception):
    """The file cannot be used as a cover. ``str(error)`` is a message for the student."""


class CoverGallery:
    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        *,
        max_animated_bytes: int = MAX_ANIMATED_BYTES,
    ) -> None:
        self._repo = repo
        self._dir = library_dir / COVERS_DIR
        self._max_animated = max_animated_bytes

    def path(self, file_name: str) -> Path:
        """The full path of a gallery picture."""
        return self._dir / file_name

    def photos(self) -> list[CoverImage]:
        """Every picture, newest first."""
        return self._repo.list_cover_images()

    def add(self, source: Path) -> CoverImage:
        """Copy ``source`` into the gallery (or find it there already) and return it.
        Raises ``CoverImageError`` if it cannot be a cover; nothing changes then.
        """
        data = read_picture(source)
        digest = hashlib.sha256(data).hexdigest()
        found = self._repo.find_cover_image(digest)
        if found is not None and self.path(found.file_name).is_file():
            return found
        file_name = store_picture(
            data,
            source,
            self._dir,
            digest,
            max_side=MAX_SIDE,
            max_animated_bytes=self._max_animated,
            video_message=VIDEO_MESSAGE,
        )
        try:
            if found is not None:
                # Its file had gone missing: the new copy (same content, so same name)
                # replaces it.
                return found
            return self._repo.add_cover_image(file_name, digest)
        except BaseException:
            self.path(file_name).unlink(missing_ok=True)
            raise

    def remove(self, file_name: str) -> None:
        """Take a picture out of the gallery and delete the app's copy. Notebooks that used
        it go back to no cover."""
        self._repo.delete_cover_image(file_name)
        self.path(file_name).unlink(missing_ok=True)


def read_picture(source: Path) -> bytes:
    """The file's bytes, or ``CoverImageError`` if it cannot be read."""
    try:
        return source.read_bytes()
    except OSError as error:
        raise CoverImageError(UNREADABLE_MESSAGE) from error


def store_picture(
    data: bytes,
    source: Path,
    folder: Path,
    digest: str,
    *,
    max_side: int,
    max_animated_bytes: int,
    video_message: str,
) -> str:
    """Write the app's copy of a picture (``data``, read from ``source``) into ``folder``
    and return its file name, ``<hash>.<ext>``. A still is scaled down to at most
    ``max_side`` pixels on the long side and saved as PNG or JPEG; an animated GIF or WebP
    is kept as it is, up to ``max_animated_bytes``. Raises ``CoverImageError`` with a
    message for the student (``video_message`` for a video); nothing is left then."""
    if looks_like_video(data, source.name):
        raise CoverImageError(video_message)
    reader = QImageReader(str(source))
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)  # honour the camera's rotation
    kind = bytes(reader.format().data()).decode("ascii", "replace").lower()
    animated = kind in ("gif", "webp") and reader.supportsAnimation()
    animated = animated and reader.imageCount() != 1  # 0: the reader cannot tell
    image = reader.read()
    if image.isNull():
        raise CoverImageError(UNREADABLE_MESSAGE)
    folder.mkdir(parents=True, exist_ok=True)
    if animated:
        if len(data) > max_animated_bytes:
            raise CoverImageError(too_big_message(max_animated_bytes))
        file_name = f"{digest[:24]}.{kind}"
        target = folder / file_name
        try:
            target.write_bytes(data)
        except OSError as error:
            target.unlink(missing_ok=True)
            raise CoverImageError(UNREADABLE_MESSAGE) from error
        return file_name
    png = image.hasAlphaChannel()
    file_name = f"{digest[:24]}.{'png' if png else 'jpg'}"
    target = folder / file_name
    if not _save(_scaled_down(image, max_side), target, png):
        target.unlink(missing_ok=True)
        raise CoverImageError(UNREADABLE_MESSAGE)
    return file_name


def _scaled_down(image: QImage, max_side: int = MAX_SIDE) -> QImage:
    if max(image.width(), image.height()) <= max_side:
        return image
    return image.scaled(
        max_side,
        max_side,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def _save(image: QImage, target: Path, png: bool) -> bool:
    # PySide6 wants the format as a str; its stubs say bytes.
    if png:
        return bool(image.save(str(target), "PNG"))  # type: ignore[call-overload]
    return bool(image.save(str(target), "JPG", JPEG_QUALITY))  # type: ignore[call-overload]
