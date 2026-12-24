"""Gather the licence notices for everything the packaged app bundles (task 5.6).

    uv run --group build python installers/collect_notices.py build/licenses

Writes into the output folder:
- ``THIRD-PARTY-NOTICES.txt``: ``installers/THIRD-PARTY-NOTICES.md``, the summary;
- ``LGPL-3.0.txt`` and ``GPL-3.0.txt`` from ``installers/licenses/`` (Qt and PySide6 are used
  under the LGPL 3.0, which builds on the GPL 3.0; their wheels do not ship the texts);
- ``Python-LICENSE.txt``: the licence of the Python interpreter running this script, the one
  PyInstaller bundles;
- one folder per bundled distribution with the licence files from its metadata (or, for
  ``PACKAGE_NOTICES``, from the package itself), and for Qt
  the SPDX lists of the third-party code inside the Qt libraries.
- for a distribution whose wheel has no licence file (``OWN_NOTICES``), the copy kept in
  ``installers/licenses/<name>/``.

It reads the installed packages, so their notices always match the versions being bundled.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUMMARY = HERE / "THIRD-PARTY-NOTICES.md"
# The official texts from https://www.gnu.org/licenses/, pinned so a wrong or edited file
# (another licence saved under the name, a CRLF conversion) fails the build.
LICENSE_SHA256 = {
    "LGPL-3.0.txt": "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118",
    "GPL-3.0.txt": "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986",
}
LICENSE_TEXTS = tuple(LICENSE_SHA256)

# Distributions whose code ships in the app. PyInstaller ships only its bootloader.
BUNDLED = (
    "pypdfium2",
    "pyside6-essentials",
    "shiboken6",
    "pyyaml",
    "ziamath",
    "ziafont",
    "fsrs",
    "typing-extensions",
    "numpy",
    "pyinstaller",
)
# Distributions that keep their licence files in the package itself, not in the metadata.
PACKAGE_NOTICES = {"onnxruntime": ("LICENSE", "ThirdPartyNotices.txt")}
# Licences of bundled distributions whose wheel carries no licence file, kept in
# ``licenses/<name>/`` and copied as they are (latex2mathml 3.81: MIT, task 7.24).
OWN_NOTICES = ("latex2mathml",)
SKIPPED_FILES = ("LicenseRef-Qt-Commercial.txt",)  # the app uses Qt under the LGPL, not this


def _is_notice(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    if len(parts) < 2 or not parts[0].endswith(".dist-info") or parts[-1] in SKIPPED_FILES:
        return False
    name = parts[-1].upper()
    in_folder = parts[1] in ("licenses", "sboms")
    return in_folder or name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))


def copy_distribution_notices(name: str, folder: Path) -> list[Path]:
    """Copy ``name``'s licence files (PEP 639 ``licenses/``, ``LICENSE*``/``COPYING*``) and
    SBOMs into ``folder/name``, keeping their sub-folders. Raises when none are found."""
    dist = distribution(name)
    copied: list[Path] = []
    for file in dist.files or []:
        if not _is_notice(str(file)):
            continue
        source = Path(str(file.locate()))
        relative = Path(*Path(str(file)).parts[1:])
        target = folder / name / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append(target)
    if not copied:
        raise FileNotFoundError(f"no licence files in the metadata of {name} {dist.version}")
    return copied


def copy_package_notices(name: str, files: tuple[str, ...], folder: Path) -> list[Path]:
    """Copy the licence files ``name`` keeps in its own package folder into ``folder/name``."""
    package = Path(str(distribution(name).locate_file(name)))
    (folder / name).mkdir(parents=True, exist_ok=True)
    return [Path(shutil.copyfile(package / file, folder / name / file)) for file in files]


def python_license() -> Path:
    base = Path(sys.base_prefix)
    major_minor = f"python{sys.version_info.major}.{sys.version_info.minor}"
    for candidate in (base / "LICENSE.txt", base / "lib" / major_minor / "LICENSE.txt"):
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"Python's LICENSE.txt not found under {base}")


def check_license_text(source: Path) -> None:
    """Raise unless ``source`` is the official text named by its file name."""
    url = f"https://www.gnu.org/licenses/{source.name.lower()}"
    if not source.is_file():
        raise FileNotFoundError(f"{source} is missing: save {url} there")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != LICENSE_SHA256[source.name]:
        raise ValueError(f"{source} is not the official text: save {url} there again")


def collect(folder: Path, distributions: tuple[str, ...] = BUNDLED) -> list[Path]:
    """Write every notice into ``folder`` (emptied first) and return the files written."""
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    if not SUMMARY.is_file():
        raise FileNotFoundError(f"{SUMMARY} is missing: restore it from git")
    written = [folder / "THIRD-PARTY-NOTICES.txt"]
    shutil.copyfile(SUMMARY, written[0])
    for text in LICENSE_TEXTS:
        source = HERE / "licenses" / text
        check_license_text(source)
        written.append(folder / text)
        shutil.copyfile(source, written[-1])
    written.append(folder / "Python-LICENSE.txt")
    shutil.copyfile(python_license(), written[-1])
    for name in OWN_NOTICES:
        for source in sorted((HERE / "licenses" / name).iterdir()):
            written.append(folder / name / source.name)
            written[-1].parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, written[-1])
    for name in distributions:
        try:
            written += copy_distribution_notices(name, folder)
        except PackageNotFoundError as error:
            raise FileNotFoundError(f"{name} not installed: uv sync --group build") from error
    for name, files in PACKAGE_NOTICES.items():
        written += copy_package_notices(name, files, folder)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python installers/collect_notices.py OUTPUT_FOLDER", file=sys.stderr)
        return 2
    written = collect(Path(argv[1]))
    print(f"wrote {len(written)} notice files to {argv[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
