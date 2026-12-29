"""Read the text in a picture (task 8.4). Must not import Qt.

Two small PP-OCRv6 models run on the CPU with ONNX Runtime, from files inside the app: one
finds the lines of text in a picture, the other reads a line. They read English, Simplified
and Traditional Chinese, printed left to right; vertical text is not supported. Why these,
and how they compare: ``docs/ocr-comparison.md``.

Nothing goes over the network. ONNX Runtime is pinned to 1.23.2 because later macOS packages
hold an uploader for usage events; the trace events its Windows package writes are turned
off here. Both libraries and the models load at the first use, not when the app starts.

The steps around the models are the ones they were trained with (PaddleOCR's), in NumPy:

1. The picture is scaled so its shorter side is at least ``DET_MIN_SIDE`` and its longer side
   at most ``DET_MAX_SIDE``, and the first model gives each pixel a chance of being text.
2. Each connected patch of likely text is a line. It is shrunk text, so its box (turned to
   fit, for a page scanned a little askew) is grown back by ``UNCLIP``.
3. Each line is cut out level, ``LINE_HEIGHT`` pixels tall, and read in batches of lines of
   about the same length.
"""

from __future__ import annotations

import math
import os
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Protocol

from notes_helper.importer.cjk import has_cjk

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

    Pixels = NDArray[np.uint8]  # rows, columns, 3 channels in the order B, G, R
    Floats = NDArray[np.float32]

MODELS_DIR: Final = Path(__file__).resolve().parent / "models"
DETECT_MODEL: Final = "PP-OCRv6_det_small.onnx"
READ_MODEL: Final = "PP-OCRv6_rec_small.onnx"

MAX_THREADS: Final = 8  # and at most half the processor's, so the window stays smooth
PAGE_THREADS: Final = 4  # of them for one picture: more hardly read it faster
DET_MIN_SIDE: Final = 736
DET_MAX_SIDE: Final = 2000
DET_STEP: Final = 32  # the model needs sides that are a multiple of this
PIXEL_CHANCE: Final = 0.3  # a pixel this likely to be text belongs to a line
LINE_CHANCE: Final = 0.5  # a patch less likely than this on average is not text
MIN_PATCH_SIDE: Final = 3  # pixels
UNCLIP: Final = 1.6
MAX_TILT: Final = 6  # degrees either way that a line may lean
TILT_STEPS: Final = (0.5, 0.1)  # tried round the best so far: coarse, then fine
MIN_TILT_WIDTH: Final = 40  # a shorter patch has no lean worth measuring
LINE_HEIGHT: Final = 48
HEIGHT_EM: Final = 1.15  # a line's box, in font sizes, about
MIN_BATCH_WIDTH: Final = 320
MAX_LINE_WIDTH: Final = 3200
BATCH: Final = 6
# How tall the ink of a line is, in font sizes: from the baseline up to capitals or to small
# letters, and down to a "g". Chinese characters fill most of their square.
TALL_EM: Final = 0.68
SMALL_EM: Final = 0.5
BELOW_EM: Final = 0.2
UNKNOWN: Final = "\ufffd"  # what the model reads for a mark that is no character
COMMA_EM: Final = 0.12  # a comma reaches less far down than a "g"
CJK_EM: Final = 0.92
_SMALL_LETTERS: Final = frozenset("acemnorsuvwxz.-\u2013\u2014:~=+<>\u2022\u00b7 ")
_LOW_LETTERS: Final = frozenset("gjpqyQ()[]{}|@$\u00a7")
_DROPPED: Final = frozenset("gpqy,;")  # low letters that do not reach up to capitals


@dataclass(frozen=True)
class OcrText:
    """One line of text read from a picture. Sizes are in the picture's pixels."""

    text: str
    score: float  # how sure the model is, 0 to 1
    centre: tuple[float, float]
    width: float  # along the line
    height: float  # across it
    tilt: float  # degrees clockwise
    size: float  # the font size, worked out from how tall the ink is
    stroke: float  # how thick the strokes are, as a share of the size; 0 if not measured


class Reader(Protocol):
    """Reads the lines of text in a picture, top to bottom. ``check`` is called often while
    it works, and stops it by raising (Cancel)."""

    def __call__(
        self, picture: Pixels, check: Callable[[], None] = ...
    ) -> list[OcrText]: ...  # pragma: no cover


@dataclass(frozen=True)
class _Patch:
    """A line's box: its centre, its sides, and its lean in radians."""

    x: float
    y: float
    width: float
    height: float
    tilt: float


def _nothing() -> None:
    pass


def threads() -> int:
    """How many threads reading may use on this machine, for all pictures together."""
    return max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2))


def pictures_at_once() -> int:
    """How many pictures to read side by side, each with ``PAGE_THREADS`` threads: two at most,
    as each takes some 600 MB while it is read, and three or four are no faster."""
    return max(1, threads() // PAGE_THREADS)


class OcrEngine:
    """The two models, loaded when made. Safe to use from several threads."""

    def __init__(self, models: Path = MODELS_DIR, page_threads: int = PAGE_THREADS) -> None:
        import onnxruntime as ort

        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(page_threads, threads())
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False  # give the memory back between pages
        options.log_severity_level = 3

        def load(name: str) -> Any:
            return ort.InferenceSession(
                (models / name).read_bytes(), options, providers=["CPUExecutionProvider"]
            )

        self._detect: Any = load(DETECT_MODEL)
        self._read: Any = load(READ_MODEL)
        characters = self._read.get_modelmeta().custom_metadata_map["character"]
        # Class 0 is "no character"; the last one is the space.
        self._characters: list[str] = ["", *characters.split("\n"), " "]

    def __call__(self, picture: Pixels, check: Callable[[], None] = _nothing) -> list[OcrText]:
        import numpy as np

        if min(picture.shape[:2]) < 1:
            return []
        pixels = picture.astype(np.float32)
        check()
        patches = self._find(pixels)
        lines = [_cut(pixels, patch) for patch in patches]
        order = sorted(range(len(lines)), key=lambda i: lines[i].shape[1])
        read: dict[int, tuple[str, float]] = {}
        ink: dict[int, tuple[float, float]] = {}
        for start in range(0, len(order), BATCH):
            check()
            batch = order[start : start + BATCH]
            found = self._read_lines([lines[i] for i in batch])
            read.update(
                (i, (text.replace(UNKNOWN, "").strip(), score))
                for i, (text, score) in zip(batch, found, strict=True)
            )
        check()
        for i, patch in enumerate(patches):
            size, stroke = _measure(lines[i], read[i][0])
            ink[i] = (size * patch.height / LINE_HEIGHT, stroke)
        return [
            OcrText(
                text=read[i][0],
                score=read[i][1],
                centre=(patch.x, patch.y),
                width=patch.width,
                height=patch.height,
                tilt=math.degrees(patch.tilt),
                size=ink[i][0],
                stroke=ink[i][1],
            )
            for i, patch in enumerate(patches)
            if read[i][0]
        ]

    def _find(self, pixels: Floats) -> list[_Patch]:
        """The boxes of the lines of text, top to bottom."""
        height, width = pixels.shape[:2]
        scale = max(1.0, DET_MIN_SIDE / min(height, width))
        scale = min(scale, DET_MAX_SIDE / max(height, width))
        rows, columns = (
            max(DET_STEP, round(side * scale / DET_STEP) * DET_STEP) for side in (height, width)
        )
        across, down = width / columns, height / rows
        small = _scaled(pixels, rows, columns)
        chances = self._detect.run(None, {"x": _model_input(small)[None]})[0][0, 0]
        likely = chances > PIXEL_CHANCE
        # Close one-pixel gaps between the letters of a line.
        joined = likely.copy()
        joined[1:] |= likely[:-1]
        joined[:, 1:] |= likely[:, :-1]
        joined[1:, 1:] |= likely[:-1, :-1]
        patches = []
        for ys, xs in _connected(joined):
            if float(chances[ys, xs].mean()) < LINE_CHANCE:
                continue
            box = _tight_box(xs, ys)
            if min(box.width, box.height) < MIN_PATCH_SIDE:
                continue
            grow = box.width * box.height * UNCLIP / (box.width + box.height)
            patches.append(
                _Patch(
                    x=box.x * across,
                    y=box.y * down,
                    width=(box.width + grow) * across,
                    height=(box.height + grow) * down,
                    tilt=box.tilt,
                )
            )
        return sorted(patches, key=lambda p: (p.y, p.x))

    def _read_lines(self, lines: list[Floats]) -> Iterator[tuple[str, float]]:
        """The text of each line and how sure the model is of it."""
        import numpy as np

        width = max(MIN_BATCH_WIDTH, *(line.shape[1] for line in lines))
        batch = np.zeros((len(lines), 3, LINE_HEIGHT, width), np.float32)
        for i, line in enumerate(lines):
            batch[i, :, :, : line.shape[1]] = _model_input(line)
        chances = self._read.run(None, {"x": batch})[0]
        classes, best = chances.argmax(axis=2), chances.max(axis=2)
        for found, sure in zip(classes, best, strict=True):
            # A character spans several steps: count it once, and drop the "no character"s.
            keep = found != 0
            keep[1:] &= found[1:] != found[:-1]
            text = "".join(self._characters[c] for c in found[keep])
            yield text, float(sure[keep].mean()) if keep.any() else 0.0


_engine: OcrEngine | None = None
_engine_lock = threading.Lock()


def read_picture(picture: Pixels, check: Callable[[], None] = _nothing) -> list[OcrText]:
    """The lines of text in ``picture`` (a ``Reader``). The first call loads the models."""
    global _engine
    with _engine_lock:  # an import and the crop tool may both be first
        if _engine is None:
            _engine = OcrEngine()
        engine = _engine
    return engine(picture, check)


# --- Pictures as arrays ----------------------------------------------------------------


def _model_input(pixels: Floats) -> Floats:
    """Channels first, 0 to 255 as -1 to 1."""
    return pixels.transpose(2, 0, 1) / 127.5 - 1


def _sample(pixels: Floats, xs: NDArray[np.floating], ys: NDArray[np.floating]) -> Floats:
    """The picture's colours at points between pixels (bilinear); outside it, its edge's."""
    import numpy as np

    height, width = pixels.shape[:2]
    xs, ys = np.clip(xs, 0, width - 1), np.clip(ys, 0, height - 1)
    x0, y0 = xs.astype(np.intp), ys.astype(np.intp)
    x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
    fx = (xs - x0)[..., None].astype(np.float32)
    fy = (ys - y0)[..., None].astype(np.float32)
    top = pixels[y0, x0] * (1 - fx) + pixels[y0, x1] * fx
    bottom = pixels[y1, x0] * (1 - fx) + pixels[y1, x1] * fx
    result: Floats = top * (1 - fy) + bottom * fy
    return result


def _scaled(pixels: Floats, rows: int, columns: int) -> Floats:
    """The picture in another size (bilinear). Down, then across: much faster than
    ``_sample`` for a whole page, with the same result."""
    if (rows, columns) == pixels.shape[:2]:
        return pixels
    above, below, share = _between(pixels.shape[0], rows)
    tall = pixels[above]
    tall += (pixels[below] - tall) * share[:, None, None]
    left, right, share = _between(pixels.shape[1], columns)
    result: Floats = tall[:, left]
    result += (tall[:, right] - result) * share[:, None]
    return result


def _between(old: int, new: int) -> tuple[NDArray[np.intp], NDArray[np.intp], Floats]:
    """For each of ``new`` places along a side ``old`` pixels long: the pixel before it, the
    one after it, and how far it is from the first to the second (0 to 1)."""
    import numpy as np

    places = np.clip((np.arange(new) + 0.5) * old / new - 0.5, 0, old - 1)
    before = places.astype(np.intp)
    return before, np.minimum(before + 1, old - 1), (places - before).astype(np.float32)


def _cut(pixels: Floats, patch: _Patch) -> Floats:
    """The line in ``patch``, level and ``LINE_HEIGHT`` pixels tall."""
    import numpy as np

    width = math.ceil(LINE_HEIGHT * patch.width / patch.height)
    width = max(1, min(MAX_LINE_WIDTH, width))
    fine = max(1, int(patch.height / LINE_HEIGHT))  # big text: average, not skip, pixels
    along = ((np.arange(width * fine) + 0.5) / (width * fine) - 0.5) * patch.width
    across = ((np.arange(LINE_HEIGHT * fine) + 0.5) / (LINE_HEIGHT * fine) - 0.5) * patch.height
    cos, sin = math.cos(patch.tilt), math.sin(patch.tilt)
    xs = patch.x + along[None, :] * cos - across[:, None] * sin - 0.5
    ys = patch.y + along[None, :] * sin + across[:, None] * cos - 0.5
    cut = _sample(pixels, xs, ys)
    if fine > 1:
        cut = cut.reshape(LINE_HEIGHT, fine, width, fine, 3).mean(axis=(1, 3))
    return cut


def _ink_em(text: str) -> float:
    """How tall the ink of ``text`` is, in font sizes."""
    if has_cjk(text):
        return CJK_EM
    tall = any(c not in _SMALL_LETTERS and c not in _DROPPED for c in text)
    below = 0.0
    if any(c in _LOW_LETTERS for c in text):
        below = BELOW_EM
    elif "," in text or ";" in text:
        below = COMMA_EM
    return (TALL_EM if tall else SMALL_EM) + below


def _measure(line: Floats, text: str) -> tuple[float, float]:
    """The font size of a line that was cut out, in the cut's pixels, and its strokes'
    thickness as a share of that. The size falls back on the cut's height (and the thickness
    on 0) when the ink does not stand out, as on a photo."""
    import numpy as np

    grey = line.mean(axis=2)
    low, high = np.percentile(grey, (2, 98))
    fallback = (LINE_HEIGHT / HEIGHT_EM, 0.0)
    if high - low < 40:
        return fallback
    dark = grey < (low + high) / 2
    ink = dark if dark.mean() < 0.5 else ~dark
    rows = ink.sum(axis=1)
    enough = rows >= max(3.0, 0.003 * line.shape[1])  # one "g" in a long line counts
    top = bottom = int(rows.argmax())
    while top > 0 and (enough[top - 1] or (top > 2 and enough[top - 3 : top - 1].any())):
        top -= 1
    last = LINE_HEIGHT - 1
    while bottom < last and (enough[bottom + 1] or enough[bottom + 2 : bottom + 4].any()):
        bottom += 1
    size = (bottom - top + 1) / _ink_em(text)
    if not 0.6 * LINE_HEIGHT <= size * HEIGHT_EM <= 1.5 * LINE_HEIGHT:
        return fallback
    ink = ink[top : bottom + 1]
    edges = int((ink[1:] != ink[:-1]).sum()) + int((ink[:, 1:] != ink[:, :-1]).sum())
    return size, 2 * float(ink.sum()) / max(edges, 1) / size


def _connected(mask: NDArray[np.bool_]) -> Iterator[tuple[NDArray[np.intp], NDArray[np.intp]]]:
    """The rows and columns of the pixels of each connected patch (corners touch too)."""
    import numpy as np

    rows, columns = mask.shape
    padded = np.zeros((rows, columns + 2), np.int8)
    padded[:, 1:-1] = mask
    steps = np.diff(padded, axis=1)
    run_row, run_start = np.nonzero(steps == 1)
    _, run_end = np.nonzero(steps == -1)
    parent = list(range(len(run_row)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # Join each run of pixels to the runs it touches in the row above.
    first = np.searchsorted(run_row, np.arange(rows + 1)).tolist()
    starts, ends = run_start.tolist(), run_end.tolist()
    for row in range(1, rows):
        above, here = first[row - 1], first[row]
        while above < first[row] and here < first[row + 1]:
            if starts[above] <= ends[here] and starts[here] <= ends[above]:
                a, b = root(above), root(here)
                parent[max(a, b)] = min(a, b)
            if ends[above] < ends[here]:
                above += 1
            else:
                here += 1
    patches: dict[int, list[int]] = {}
    for i in range(len(parent)):
        patches.setdefault(root(i), []).append(i)
    for runs in patches.values():
        lengths = [ends[i] - starts[i] for i in runs]
        yield (
            np.repeat(run_row[runs], lengths),
            np.concatenate([np.arange(starts[i], ends[i]) for i in runs]),
        )


def _tight_box(xs: NDArray[np.intp], ys: NDArray[np.intp]) -> _Patch:
    """The smallest box round the pixels, leaning at most ``MAX_TILT`` degrees."""
    import numpy as np

    if int(xs.max()) - int(xs.min()) >= MIN_TILT_WIDTH:
        # The ends of each row of the patch are enough to box it.
        order = np.lexsort((xs, ys))
        xs, ys = xs[order], ys[order]
        new_row = np.flatnonzero(np.diff(ys, prepend=ys[0] - 1))
        ends = np.concatenate([new_row, np.append(new_row[1:], len(ys)) - 1])
        xs, ys = xs[ends], ys[ends]
        angle, reach = 0.0, float(MAX_TILT)
        for step in TILT_STEPS:
            count = round(reach / step)
            tries = [angle + k * step for k in sorted(range(-count, count + 1), key=abs)]
            angle = min(tries, key=lambda a: _box_at(xs, ys, a)[0])
            reach = step
        return _box_at(xs, ys, angle)[1]
    return _box_at(xs, ys, 0.0)[1]


def _box_at(xs: NDArray[np.intp], ys: NDArray[np.intp], angle: float) -> tuple[float, _Patch]:
    """The box round the pixels leaning ``angle`` degrees, after its area."""
    import numpy as np

    tilt = math.radians(angle)
    cos, sin = math.cos(tilt), math.sin(tilt)
    along, across = xs * cos + ys * sin, ys * cos - xs * sin
    a0, a1 = float(np.min(along)), float(np.max(along)) + 1
    c0, c1 = float(np.min(across)), float(np.max(across)) + 1
    a, c = (a0 + a1) / 2, (c0 + c1) / 2
    box = _Patch(a * cos - c * sin, a * sin + c * cos, a1 - a0, c1 - c0, tilt)
    return (a1 - a0) * (c1 - c0), box
