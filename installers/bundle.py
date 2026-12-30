"""What goes into the packaged app, shared by the Windows and macOS PyInstaller specs (task 5.6).

The specs (``windows/notes_helper.spec``, ``macos/notes_helper.spec``) put this folder on
``sys.path`` and import this module. PyInstaller is imported only inside the functions that
need it, so the tests and ``python installers/bundle.py version`` work without it.

Bundled, beyond what PyInstaller finds by following imports:
- pdfium: ``pdfium.dll`` / ``libpdfium.dylib`` in ``pypdfium2_raw/`` (where its bindings load
  it from, next to ``bindings.py``) and the two ``version.json`` files pypdfium2 reads at import.
- Qt picture plugins, named one by one: ``qgif`` and ``qwebp`` (animated covers and
  wallpapers, tasks 3.1 and 5.2), ``qsvg`` (icons), ``qjpeg`` and ``qico``, plus the SVG icon
  engine. PyInstaller's Qt hooks usually collect them; naming them makes it certain.
- The logo (``notes_helper/ui/assets/logo.svg``), read with ``importlib.resources``.
- Typed equations (task 7.24): ziamath's ``fonts/STIXTwoMath-Regular.ttf``, which it loads
  when imported (the app then draws in its own copy from task 7.23), and latex2mathml's
  ``unimathsymbols.txt``, its table of symbols. ziafont's DejaVu Sans is left out: ziafont
  loads it only for plain text set without a font, which the app never draws.
- OCR (task 8.4): the two models and their licence (``notes_helper/importer/models``), and ONNX
  Runtime's and NumPy's libraries, which PyInstaller finds itself.
- The Getting started guide's screenshots (``notes_helper/ui/help/pictures``, task 9.18).
- The ``notes-helper`` package metadata, so Settings > About shows the real version.

Left out: optional pypdfium2 extras (Pillow), packages ONNX Runtime needs only for its own
tools (SymPy, protobuf and others), the dev tools, and Qt parts the app does
not use (Qt Quick, QML, Qt PDF and the PDF picture plugin, the virtual keyboard, the software
OpenGL fallback). The QML helper libraries and the virtual keyboard came in with Qt's hooks but
need Qt Quick and QML, which are left out, so they could never load.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "src"
LAUNCHER = HERE / "launcher.py"
ICON_DIR = ROOT / "build" / "icons"  # written by make_icons.py
LICENSE_DIR = ROOT / "build" / "licenses"  # written by collect_notices.py

APP_NAME = "Notes Helper"
EXE_NAME = "NotesHelper"
BUNDLE_ID = "io.github.insomniac0816.noteshelper"
COPYRIGHT = "Copyright © 2026 Insomniac0816"

# Qt plugins by folder, without the platform's prefix and suffix (qgif.dll, libqgif.dylib).
REQUIRED_QT_PLUGINS: dict[str, tuple[str, ...]] = {
    "imageformats": ("qgif", "qwebp", "qsvg", "qjpeg", "qico"),
    "iconengines": ("qsvgicon",),
}

EXCLUDES = [
    "tkinter",
    "PIL",  # pypdfium2 imports it lazily for features the app does not use
    "tabulate",
    "sympy",  # these: only for ONNX Runtime's tools
    "mpmath",
    "coloredlogs",
    "humanfriendly",
    "google",
    "flatbuffers",
    "onnxruntime.tools",
    "onnxruntime.transformers",
    "onnxruntime.quantization",
    "onnxruntime.datasets",
    "pdfplumber",  # dev only
    "pdfminer",
    "pytest",
    "mypy",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtPdf",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
]

# Files whose names start with these are dropped from the bundle even if a Qt hook collects
# them: Qt6Qml covers Qt6QmlMeta, Qt6QmlModels and Qt6QmlWorkerScript too.
UNWANTED_BINARIES = (
    "qpdf",
    "Qt6Pdf",
    "QtPdf",
    "Qt6Qml",
    "QtQml",
    "Qt6Quick",
    "QtQuick",
    "Qt6VirtualKeyboard",
    "QtVirtualKeyboard",
    "qtvirtualkeyboardplugin",  # the input method plugin that loads it
)
UNWANTED_BINARY_NAMES = ("opengl32sw.dll",)


def app_version() -> str:
    """The version in ``pyproject.toml``: the single source for the app, exe and installer."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def version_numbers() -> tuple[int, int, int, int]:
    """``0.1.0`` as ``(0, 1, 0, 0)``, for the Windows file version."""
    parts = [int(part) for part in app_version().split(".")[:3]]
    parts += [0] * (4 - len(parts))
    return parts[0], parts[1], parts[2], parts[3]


def windows_version_text() -> str:
    """The Windows version resource, in PyInstaller's version-file format."""
    numbers, text = version_numbers(), app_version()
    strings = {
        "CompanyName": "Insomniac0816",
        "FileDescription": APP_NAME,
        "FileVersion": text,
        "InternalName": EXE_NAME,
        "LegalCopyright": COPYRIGHT,
        "OriginalFilename": f"{EXE_NAME}.exe",
        "ProductName": APP_NAME,
        "ProductVersion": text,
    }
    entries = ",\n".join(f"          StringStruct({k!r}, {v!r})" for k, v in strings.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={numbers},
    prodvers={numbers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0),
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
{entries},
      ]),
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"""


def write_windows_version_file(folder: str | Path) -> Path:
    path = Path(folder) / "version_info.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(windows_version_text(), encoding="utf-8")
    return path


def _plugin_file_name(stem: str) -> str:
    if sys.platform.startswith("win"):
        return f"{stem}.dll"
    if sys.platform == "darwin":
        return f"lib{stem}.dylib"
    return f"lib{stem}.so"


def qt_plugin_binaries() -> list[tuple[str, str]]:
    """``(source file, bundle folder)`` for each required Qt plugin, placed where PyInstaller's
    Qt hooks put plugins (the plugin folder's path inside site-packages), so they merge."""
    import PySide6
    from PySide6.QtCore import QLibraryInfo

    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    site = Path(PySide6.__file__).resolve().parent.parent
    found: list[tuple[str, str]] = []
    for folder, stems in REQUIRED_QT_PLUGINS.items():
        for stem in stems:
            source = plugins / folder / _plugin_file_name(stem)
            if not source.is_file():
                raise FileNotFoundError(f"Qt plugin missing from the build environment: {source}")
            target = (plugins / folder).resolve().relative_to(site)
            found.append((str(source), target.as_posix()))
    return found


def ocr_runtime_binaries() -> list[tuple[str, str]]:
    """``msvcp140_1.dll`` beside ONNX Runtime, which needs it, on Windows. PyInstaller finds it
    in the build computer's Windows and leaves it out, but a clean Windows does not have it.
    The copy is the one PySide6 comes with."""
    if sys.platform != "win32":
        return []
    import PySide6

    source = Path(PySide6.__file__).resolve().parent / "msvcp140_1.dll"
    if not source.is_file():
        raise FileNotFoundError(f"C++ runtime missing from the build environment: {source}")
    return [(str(source), "onnxruntime/capi")]


def binaries() -> list[tuple[str, str]]:
    from PyInstaller.utils.hooks import collect_dynamic_libs

    pdfium = collect_dynamic_libs("pypdfium2_raw")  # keeps the pypdfium2_raw/ folder
    if not pdfium:
        raise FileNotFoundError("pdfium library not found in pypdfium2_raw")
    return pdfium + qt_plugin_binaries() + ocr_runtime_binaries()


def datas(include_licenses: bool) -> list[tuple[str, str]]:
    """Data files. ``include_licenses`` puts ``build/licenses`` in the bundle (macOS, where
    the app is one folder); the Windows installer copies it beside the exe instead."""
    from PyInstaller.utils.hooks import collect_data_files, copy_metadata

    found = [(str(SRC / "notes_helper" / "ui" / "assets" / "logo.svg"), "notes_helper/ui/assets")]
    # The formula fonts (task 7.23), with their licence beside them.
    found.append(
        (str(SRC / "notes_helper" / "ui" / "assets" / "fonts"), "notes_helper/ui/assets/fonts")
    )
    # The guide's screenshots (task 9.18).
    pictures = SRC / "notes_helper" / "ui" / "help" / "pictures"
    found.append((str(pictures), "notes_helper/ui/help/pictures"))
    # The OCR models (task 8.4), with their licence beside them.
    models = SRC / "notes_helper" / "importer" / "models"
    found.append((str(models), "notes_helper/importer/models"))
    found += collect_data_files("pypdfium2", includes=["version.json"])
    found += collect_data_files("pypdfium2_raw", includes=["version.json"])
    found += collect_data_files("ziamath", includes=["fonts/*.ttf"])
    found += collect_data_files("latex2mathml", includes=["unimathsymbols.txt"])
    found += copy_metadata("notes-helper")
    if include_licenses:
        if not (LICENSE_DIR / "THIRD-PARTY-NOTICES.txt").is_file():
            raise FileNotFoundError(f"Run installers/collect_notices.py first: {LICENSE_DIR}")
        found.append((str(LICENSE_DIR), "licenses"))
    return found


def icon(name: str) -> str:
    path = ICON_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Run installers/make_icons.py first: {path}")
    return str(path)


def keep_binary(dest_name: str) -> bool:
    """False for the Qt parts the app does not use (see ``UNWANTED_BINARIES``)."""
    name = Path(dest_name).name
    if name in UNWANTED_BINARY_NAMES:
        return False
    parts = [part.removeprefix("lib") for part in Path(dest_name).parts]
    # Any part of the path: macOS keeps Qt in QtPdf.framework/... folders.
    return not any(part.startswith(UNWANTED_BINARIES) for part in parts)


def drop_unwanted[T: tuple[str, ...]](toc: list[T]) -> list[T]:
    """``toc`` (PyInstaller's ``(dest name, source, kind)`` entries) without unused Qt parts."""
    return [entry for entry in toc if keep_binary(entry[0])]


if __name__ == "__main__":  # used by the build scripts: python installers/bundle.py version
    if sys.argv[1:] == ["version"]:
        print(app_version())
    else:
        raise SystemExit("usage: python installers/bundle.py version")
