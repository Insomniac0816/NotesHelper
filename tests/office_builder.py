"""Builds small .pptx and .docx files from raw XML, for the cases that are hard to make with
Office's own programs (task 8.5)."""

from __future__ import annotations

import struct
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

OPEN_XML = "http://schemas.openxmlformats.org"
REL = f"{OPEN_XML}/officeDocument/2006/relationships"
NAMESPACES = " ".join(
    f'xmlns:{prefix}="{uri}"'
    for prefix, uri in {
        "a": f"{OPEN_XML}/drawingml/2006/main",
        "p": f"{OPEN_XML}/presentationml/2006/main",
        "w": f"{OPEN_XML}/wordprocessingml/2006/main",
        "r": REL,
        "m": f"{OPEN_XML}/officeDocument/2006/math",
        "wp": f"{OPEN_XML}/drawingml/2006/wordprocessingDrawing",
        "pic": f"{OPEN_XML}/drawingml/2006/picture",
        "c": f"{OPEN_XML}/drawingml/2006/chart",
        "dgm": f"{OPEN_XML}/drawingml/2006/diagram",
        "mc": f"{OPEN_XML}/markup-compatibility/2006",
        "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
        "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
        "v": "urn:schemas-microsoft-com:vml",
        "o": "urn:schemas-microsoft-com:office:office",
    }.items()
)
EMU = 12700


def png(colour: tuple[int, int, int] = (200, 60, 60), size: int = 4) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    rows = b"".join(b"\0" + bytes(colour) * size for _ in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


Links = Mapping[str, tuple[str, str]]  # id: kind, target (from the package's root)


def _links(links: Links) -> str:
    rows = "".join(
        f'<Relationship Id="{name}" Type="{REL}/{kind}" Target="/{target}"/>'
        for name, (kind, target) in links.items()
    )
    space = f"{OPEN_XML}/package/2006/relationships"
    return f'<Relationships xmlns="{space}">{rows}</Relationships>'


def write_package(
    path: Path,
    parts: Mapping[str, str | bytes],
    links: Mapping[str, Links],
    *,
    strict: bool = False,
) -> Path:
    """``parts`` by name; ``links`` by the part they belong to ("" for the package)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
        for name, data in parts.items():
            if isinstance(data, str) and strict:
                data = data.replace(
                    f"{OPEN_XML}/officeDocument/2006/", "http://purl.oclc.org/ooxml/officeDocument/"
                )
                for kind in ("drawingml", "presentationml", "wordprocessingml"):
                    data = data.replace(
                        f"{OPEN_XML}/{kind}/2006/", f"http://purl.oclc.org/ooxml/{kind}/"
                    )
            package.writestr(name, data)
        for part, own in links.items():
            folder, _, name = part.rpartition("/")
            package.writestr(f"{folder}/_rels/{name}.rels".lstrip("/"), _links(own))
    return path


# --- PowerPoint ------------------------------------------------------------------------


def frame(tag: str, box: tuple[float, float, float, float] | None) -> str:
    if box is None:
        return ""
    x, y, width, height = (round(v * EMU) for v in box)
    return f'<{tag}><a:off x="{x}" y="{y}"/><a:ext cx="{width}" cy="{height}"/></{tag}>'


def para(text: str, *, level: int = 0, properties: str = "", size: int = 0, raw: str = "") -> str:
    sized = f'<a:rPr sz="{size * 100}"/>' if size else ""
    run = f"<a:r>{sized}<a:t>{text}</a:t></a:r>"
    return f'<a:p><a:pPr lvl="{level}">{properties}</a:pPr>{run if text else ""}{raw}</a:p>'


def shape(
    *paragraphs: str,
    kind: str = "",
    box: tuple[float, float, float, float] | None = None,
    fill: str = "",
    hidden: bool = False,
) -> str:
    """A shape; ``kind`` makes it a placeholder. ``box`` is x, y, width, height in points."""
    holder = f'<p:ph type="{kind}"/>' if kind else ""
    seen = ' hidden="1"' if hidden else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="1" name="s"{seen}/><p:cNvSpPr/><p:nvPr>{holder}</p:nvPr>'
        f"</p:nvSpPr><p:spPr>{frame('a:xfrm', box)}{fill}</p:spPr>"
        f"<p:txBody><a:bodyPr/>{''.join(paragraphs)}</p:txBody></p:sp>"
    )


def slide_picture(
    link: str, box: tuple[float, float, float, float], alt: str = "", extra: str = ""
) -> str:
    return (
        f'<p:pic><p:nvPicPr><p:cNvPr id="2" name="p" descr="{alt}">{extra}</p:cNvPr><p:cNvPicPr/>'
        f'<p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{link}"/></p:blipFill>'
        f"<p:spPr>{frame('a:xfrm', box)}</p:spPr></p:pic>"
    )


def graphic(uri: str, inside: str, box: tuple[float, float, float, float]) -> str:
    return (
        f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="3" name="g"/></p:nvGraphicFramePr>'
        f'{frame("p:xfrm", box)}<a:graphic><a:graphicData uri="{uri}">{inside}</a:graphicData>'
        "</a:graphic></p:graphicFrame>"
    )


@dataclass
class Slide:
    shapes: Sequence[str]
    links: Links = field(default_factory=dict)
    layout: str = ""  # shapes the slide's layout draws


def make_pptx(
    path: Path,
    slides: Sequence[Slide],
    parts: Mapping[str, str | bytes] | None = None,
    *,
    strict: bool = False,
) -> Path:
    """Slides of 960 by 540 points, each with a layout of its own."""
    ids = "".join(f'<p:sldId id="{256 + i}" r:id="s{i}"/>' for i in range(len(slides)))
    made: dict[str, str | bytes] = {
        "ppt/presentation.xml": f"<p:presentation {NAMESPACES}><p:sldIdLst>{ids}</p:sldIdLst>"
        f'<p:sldSz cx="{960 * EMU}" cy="{540 * EMU}"/></p:presentation>',
        **(parts or {}),
    }
    links: dict[str, Links] = {
        "": {"r": ("officeDocument", "ppt/presentation.xml")},
        "ppt/presentation.xml": {
            f"s{i}": ("slide", f"ppt/slides/slide{i}.xml") for i in range(len(slides))
        },
    }
    for i, slide in enumerate(slides):
        name, layout = f"ppt/slides/slide{i}.xml", f"ppt/slideLayouts/layout{i}.xml"
        for part, tag, inside in (
            (name, "p:sld", "".join(slide.shapes)),
            (layout, "p:sldLayout", slide.layout),
        ):
            made[part] = (
                f"<{tag} {NAMESPACES}><p:cSld><p:spTree>{inside}</p:spTree></p:cSld></{tag}>"
            )
        links[name] = {"layout": ("slideLayout", layout), **slide.links}
        links[layout] = slide.links
    return write_package(path, made, links, strict=strict)


# --- Word ------------------------------------------------------------------------------


def run(text: str, properties: str = "") -> str:
    return f'<w:r><w:rPr>{properties}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def wpara(*inside: str, style: str = "", properties: str = "") -> str:
    named = f'<w:pStyle w:val="{style}"/>' if style else ""
    return f"<w:p><w:pPr>{named}{properties}</w:pPr>{''.join(inside)}</w:p>"


def in_list(list_id: int, level: int = 0) -> str:
    return f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{list_id}"/></w:numPr>'


def word_picture(link: str, alt: str = "", points: int = 200) -> str:
    side = points * EMU
    return (
        f'<w:r><w:drawing><wp:inline><wp:extent cx="{side}" cy="{side}"/><wp:docPr id="1" '
        f'name="p" descr="{alt}"/><a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip '
        f'r:embed="{link}"/></pic:blipFill></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


STYLES = (
    f"<w:styles {NAMESPACES}>"
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/></w:style>'
    + "".join(
        # As a Chinese or German Word writes them: only the name stays in English.
        f'<w:style w:type="paragraph" w:styleId="H{n}"><w:name w:val="heading {n}"/>'
        f'<w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="{n - 1}"/></w:pPr></w:style>'
        for n in (1, 2, 3)
    )
    + '<w:style w:type="paragraph" w:styleId="Titel"><w:name w:val="Title"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Mine"><w:name w:val="My heading"/>'
    '<w:basedOn w:val="H2"/></w:style></w:styles>'
)


def make_docx(
    path: Path,
    body: Sequence[str],
    *,
    styles: str = STYLES,
    parts: Mapping[str, str | bytes] | None = None,
    links: Links | None = None,
    part_links: Mapping[str, Links] | None = None,
    strict: bool = False,
) -> Path:
    made: dict[str, str | bytes] = {
        "word/document.xml": f"<w:document {NAMESPACES}><w:body>{''.join(body)}</w:body>"
        "</w:document>",
        "word/styles.xml": styles,
        **(parts or {}),
    }
    own: dict[str, Links] = {
        "": {"r": ("officeDocument", "word/document.xml")},
        "word/document.xml": {"styles": ("styles", "word/styles.xml"), **(links or {})},
        **(part_links or {}),
    }
    return write_package(path, made, own, strict=strict)
