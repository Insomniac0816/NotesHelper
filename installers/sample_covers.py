"""Write an animated GIF and an animated WebP to try as covers in an installed app (task 5.6).

    uv run python installers/sample_covers.py build/sample-covers

Each cycles through six colours, twice a second, so it is plain to see whether it plays.
Copy the folder to the test machine and pick the files as notebook covers there.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from animated_images import animated_gif, animated_webp

COLOURS = ("#e4572e", "#f3a712", "#a8c686", "#29335c", "#669bbc", "#c45ab3")
WIDTH, HEIGHT = 320, 200


def write_samples(folder: Path) -> list[Path]:
    """Needs a ``QGuiApplication`` (Qt encodes the WebP frames)."""
    folder.mkdir(parents=True, exist_ok=True)
    gif = folder / "animated-cover.gif"
    webp = folder / "animated-cover.webp"
    gif.write_bytes(animated_gif(WIDTH, HEIGHT, COLOURS, delay_cs=50))
    webp.write_bytes(animated_webp(WIDTH, HEIGHT, COLOURS, duration_ms=500))
    return [gif, webp]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python installers/sample_covers.py OUTPUT_FOLDER", file=sys.stderr)
        return 2
    app = QGuiApplication.instance() or QGuiApplication([argv[0], "-platform", "offscreen"])
    for path in write_samples(Path(argv[1])):
        print(f"wrote {path}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
