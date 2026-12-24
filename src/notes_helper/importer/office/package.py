"""The zip package behind a .pptx or .docx: its parts, and the links between them.

XML comes back with short names ("a:t", "w:p", "r:embed") in place of namespaces, the same ones
for the usual ("transitional") files and for those saved as "Strict Open XML". Must not import Qt.
"""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal
from urllib.parse import unquote
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

MAX_PART_BYTES: Final = 256 * 1024 * 1024  # a part that unpacks to more is not a lecture
_OLE_HEADER: Final = bytes.fromhex("d0cf11e0a1b11ae1")
_ENCRYPTED: Final = "EncryptedPackage".encode("utf-16-le")

_OPEN_XML: Final = "http://schemas.openxmlformats.org"
_STRICT: Final = "http://purl.oclc.org/ooxml"
_MICROSOFT: Final = "http://schemas.microsoft.com/office"
# Short prefix: the namespace's path in usual files, and in strict ones.
_SHARED: Final = {
    "a": ("drawingml/2006/main", "drawingml/main"),
    "p": ("presentationml/2006/main", "presentationml/main"),
    "w": ("wordprocessingml/2006/main", "wordprocessingml/main"),
    "r": ("officeDocument/2006/relationships", "officeDocument/relationships"),
    "m": ("officeDocument/2006/math", "officeDocument/math"),
    "wp": ("drawingml/2006/wordprocessingDrawing", "drawingml/wordprocessingDrawing"),
    "pic": ("drawingml/2006/picture", "drawingml/picture"),
    "c": ("drawingml/2006/chart", "drawingml/chart"),
    "dgm": ("drawingml/2006/diagram", "drawingml/diagram"),
}
_NAMESPACES: Final = {
    **{f"{_OPEN_XML}/{usual}": prefix for prefix, (usual, _) in _SHARED.items()},
    **{f"{_STRICT}/{strict}": prefix for prefix, (_, strict) in _SHARED.items()},
    f"{_OPEN_XML}/markup-compatibility/2006": "mc",
    f"{_OPEN_XML}/package/2006/relationships": "rel",
    f"{_MICROSOFT}/drawing/2010/main": "a14",
    f"{_MICROSOFT}/drawing/2017/decorative": "adec",
    f"{_MICROSOFT}/word/2010/wordprocessingShape": "wps",
    f"{_MICROSOFT}/word/2010/wordprocessingGroup": "wpg",
    "urn:schemas-microsoft-com:vml": "v",
    "urn:schemas-microsoft-com:office:office": "o",
    "http://www.w3.org/XML/1998/namespace": "xml",
}

Problem = Literal["password", "damaged"]


class OfficeError(Exception):
    """The file cannot be read: it is protected by a password, or damaged (or not such a
    file at all, whatever its name says)."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem)
        self.problem: Problem = problem


@dataclass(frozen=True)
class Link:
    """What a relationship id of a part leads to."""

    kind: str  # the last word of its type: "slideLayout", "image", "header"
    target: str  # the part's name in the package; for an external one, the address as written
    external: bool = False


def _short(name: str) -> str:
    if not name.startswith("{"):
        return name
    namespace, _, local = name[1:].partition("}")
    return f"{_NAMESPACES.get(namespace, '?')}:{local}"


def parse(data: bytes) -> Element:
    """The part's root, with short names. Raises ``OfficeError`` for anything that is not plain
    XML; a document type (which Office never writes) is refused, so no entity can expand."""
    if b"<!DOCTYPE" in data[:4096]:
        raise OfficeError("damaged")
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError, LookupError) as error:
        raise OfficeError("damaged") from error
    for element in root.iter():
        element.tag = _short(element.tag)
        if any(name.startswith("{") for name in element.keys()):  # noqa: SIM118
            attributes = {_short(name): value for name, value in element.items()}
            element.attrib.clear()
            element.attrib.update(attributes)
    return root


class Package:
    """An open .pptx or .docx. Use it as a context manager."""

    def __init__(self, path: Path) -> None:
        """Raises ``OfficeError`` if it is protected or not such a package, ``OSError`` if it
        cannot be opened."""
        try:
            self._zip = zipfile.ZipFile(path)
        except zipfile.BadZipFile as error:
            raise OfficeError(_why_not_a_zip(path)) from error
        self._names = {name.lower(): name for name in self._zip.namelist()}
        self._links: dict[str, dict[str, Link]] = {}

    def __enter__(self) -> Package:
        return self

    def __exit__(self, *_: object) -> None:
        self._zip.close()

    def read(self, part: str) -> bytes | None:
        """The part's data, or None if the package has no such part."""
        name = self._names.get(part.lower())
        if name is None:
            return None
        try:
            if self._zip.getinfo(name).file_size > MAX_PART_BYTES:
                raise OfficeError("damaged")
            return self._zip.read(name)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as error:
            raise OfficeError("damaged") from error
        except RuntimeError as error:  # an encrypted entry
            raise OfficeError("password") from error

    def xml(self, part: str) -> Element | None:
        data = self.read(part)
        return None if data is None else parse(data)

    def links(self, part: str) -> dict[str, Link]:
        """The part's relationships, by id."""
        if part not in self._links:
            self._links[part] = self._read_links(part)
        return self._links[part]

    def linked(self, part: str, kind: str) -> str | None:
        """The first part of this kind that ``part`` links to."""
        return next(
            (k.target for k in self.links(part).values() if k.kind == kind and not k.external),
            None,
        )

    def main_part(self) -> str:
        """The presentation or the document itself."""
        part = self.linked("", "officeDocument")
        if part is None:
            raise OfficeError("damaged")
        return part

    def _read_links(self, part: str) -> dict[str, Link]:
        folder, name = posixpath.split(part)
        root = self.xml(posixpath.join(folder, "_rels", f"{name}.rels"))
        found: dict[str, Link] = {}
        for element in root if root is not None else ():
            external = element.get("TargetMode") == "External"
            target = element.get("Target", "")
            if not external:
                target = unquote(target)
                target = posixpath.normpath(posixpath.join("/", folder, target)).lstrip("/")
            kind = element.get("Type", "").rpartition("/")[2]
            found[element.get("Id", "")] = Link(kind, target, external)
        return found


def _why_not_a_zip(path: Path) -> Problem:
    """Office keeps a file with a password in an old-style container instead of a zip."""
    with path.open("rb") as file:
        if file.read(len(_OLE_HEADER)) != _OLE_HEADER:
            return "damaged"
        return "password" if _ENCRYPTED in file.read(MAX_PART_BYTES) else "damaged"


# --- Small helpers for the readers -----------------------------------------------------


def child(element: Element | None, *path: str) -> Element | None:
    """The first child named ``path[0]``, then its first child named ``path[1]``, and so on."""
    for name in path:
        if element is None:
            return None
        element = next((e for e in element if e.tag == name), None)
    return element


def value(element: Element | None, *path: str, name: str = "w:val") -> str | None:
    """An attribute of the element at ``path``, or None."""
    found = child(element, *path)
    return None if found is None else found.get(name)


def is_on(element: Element | None, *path: str) -> bool:
    """A Word on/off property (``<w:b/>``, ``<w:b w:val="0"/>``) is there and on."""
    found = child(element, *path)
    return found is not None and found.get("w:val", "1") not in ("0", "false", "off")


def number(text: str | None, default: int = 0) -> int:
    try:
        return int(text) if text is not None else default
    except ValueError:
        return default


def chosen(alternate: Element, understood: frozenset[str]) -> Element | None:
    """Which branch of an ``mc:AlternateContent`` to read: the newer one if it holds something
    we know (``understood`` tags), else the fallback made for older programs."""
    first = child(alternate, "mc:Choice")
    if first is not None and any(e.tag in understood for e in first.iter()):
        return first
    return child(alternate, "mc:Fallback")
