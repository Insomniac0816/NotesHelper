"""Task 5.6: what the installer build relies on, checked without running PyInstaller.

The packaged app itself is checked by ``--check-bundle`` in the build scripts and by hand
(``installers/README.md``).
"""

import importlib.util
import struct
import sys
from importlib.metadata import version
from pathlib import Path
from types import ModuleType

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

import notes_helper
from notes_helper.app import app_icon
from notes_helper.bundle_check import check_bundle, report_path, run_checks

ROOT = Path(__file__).resolve().parents[1]
INSTALLERS = ROOT / "installers"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, INSTALLERS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bundle = _load("bundle")
make_icons = _load("make_icons")
collect_notices = _load("collect_notices")


# The bundle check


def test_bundle_checks_pass_from_source(qapp: QApplication) -> None:
    checks = run_checks()
    assert [c.name for c in checks] == [
        "pdfium",
        "image formats",
        "logo asset",
        "maths fonts",
        "equations",
        "ocr",
        "version",
    ]
    assert all(c.ok for c in checks), [c.line() for c in checks]


def test_report_path_reads_the_option() -> None:
    assert report_path(["app", "--check-bundle=C:/a b/report.txt"]) == Path("C:/a b/report.txt")
    assert report_path(["app"]) is None
    assert report_path(["--check-bundle=x"]) is None  # argv[0] is the program


def test_check_bundle_writes_a_report(qapp: QApplication, tmp_path: Path) -> None:
    report = tmp_path / "report.txt"
    assert check_bundle(report) == 0
    lines = report.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "Notes Helper bundle check (from source)"
    assert len(lines) == 8 and all(line.startswith("PASS") for line in lines[1:])


def test_main_runs_the_check_without_starting_the_app(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.txt"
    monkeypatch.setattr(sys, "argv", ["NotesHelper", f"--check-bundle={report}"])
    with pytest.raises(SystemExit) as stop:
        notes_helper.main()
    assert stop.value.code == 0
    assert report.is_file()


def test_a_failing_check_fails_the_report(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import notes_helper.bundle_check as module

    def broken() -> module.Check:
        raise OSError("pdfium.dll not found")

    monkeypatch.setattr(module, "_pdfium", broken)
    report = tmp_path / "report.txt"
    assert check_bundle(report) == 1
    assert "FAIL  pdfium: OSError: pdfium.dll not found" in report.read_text(encoding="utf-8")


# The window icon


def test_app_icon_has_every_size(qapp: QApplication) -> None:
    sizes = {size.width() for size in app_icon().availableSizes()}
    assert {16, 32, 48, 256} <= sizes


# Version and bundle contents


def test_version_comes_from_pyproject() -> None:
    assert bundle.app_version() == version("notes-helper")
    assert bundle.version_numbers()[:3] == tuple(int(p) for p in version("notes-helper").split("."))


def test_windows_version_resource_names_the_app() -> None:
    text = bundle.windows_version_text()
    numbers = bundle.version_numbers()
    assert f"filevers={numbers}" in text
    assert "StringStruct('OriginalFilename', 'NotesHelper.exe')" in text
    assert f"StringStruct('ProductVersion', '{bundle.app_version()}')" in text


def test_required_qt_plugins_are_in_the_build_environment() -> None:
    found = bundle.qt_plugin_binaries()
    names = {Path(source).name.lower() for source, _ in found}
    for stem in ("qgif", "qwebp", "qsvg"):
        assert any(name.startswith((stem, f"lib{stem}")) for name in names)
    # placed where PyInstaller's Qt hooks put plugins, inside the PySide6 folder
    for _, dest in found:
        assert dest.startswith("PySide6/") and dest.endswith(("imageformats", "iconengines"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_runtime_ocr_needs_is_bundled_beside_it() -> None:
    """Task 8.4: without it OCR works on the build computer and fails on a clean Windows."""
    [(source, dest)] = bundle.ocr_runtime_binaries()
    assert Path(source).is_file() and Path(source).name.lower() == "msvcp140_1.dll"
    assert dest == "onnxruntime/capi"


@pytest.mark.parametrize(
    ("dest", "kept"),
    [
        ("PySide6/plugins/imageformats/qgif.dll", True),
        ("PySide6/plugins/imageformats/qwebp.dll", True),
        ("PySide6/Qt6Gui.dll", True),
        ("pypdfium2_raw/pdfium.dll", True),
        ("PySide6/plugins/imageformats/qpdf.dll", False),
        ("PySide6/Qt6Pdf.dll", False),
        ("PySide6/Qt6Quick.dll", False),
        ("PySide6/opengl32sw.dll", False),
        ("PySide6/Qt/plugins/imageformats/libqgif.dylib", True),
        ("PySide6/Qt/plugins/imageformats/libqpdf.dylib", False),
        ("PySide6/Qt/lib/QtPdf.framework/Versions/A/QtPdf", False),
        ("PySide6/Qt/lib/QtGui.framework/Versions/A/QtGui", True),
        # QML helpers and the virtual keyboard need QML and Qt Quick, which are left out
        ("PySide6/Qt6QmlMeta.dll", False),
        ("PySide6/Qt6QmlModels.dll", False),
        ("PySide6/Qt6QmlWorkerScript.dll", False),
        ("PySide6/Qt6VirtualKeyboard.dll", False),
        ("PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll", False),
        ("PySide6/Qt/lib/QtQmlModels.framework/Versions/A/QtQmlModels", False),
        ("PySide6/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.dylib", False),
        # kept: the rest of Qt the app uses
        ("PySide6/Qt6Widgets.dll", True),
        ("PySide6/Qt6Network.dll", True),  # one running copy (task 5.10)
        ("PySide6/Qt6Svg.dll", True),
        ("PySide6/plugins/platforms/qwindows.dll", True),
        ("PySide6/Qt/plugins/platforms/libqcocoa.dylib", True),
    ],
)
def test_unused_qt_parts_are_dropped(dest: str, kept: bool) -> None:
    assert bundle.keep_binary(dest) is kept
    assert bundle.drop_unwanted([(dest, "src", "BINARY")]) == (
        [(dest, "src", "BINARY")] if kept else []
    )


def test_specs_use_the_shared_bundle_module() -> None:
    for platform in ("windows", "macos"):
        spec = (INSTALLERS / platform / "notes_helper.spec").read_text(encoding="utf-8")
        for needed in (
            "bundle.binaries()",
            "bundle.datas(",
            "bundle.EXCLUDES",
            "bundle.drop_unwanted(a.binaries)",
            "console=False",
            "upx=False",
        ):
            assert needed in spec, (platform, needed)


def test_the_logo_asset_exists() -> None:
    assert make_icons.LOGO.is_file()
    assert make_icons.LOGO == bundle.SRC / "notes_helper" / "ui" / "assets" / "logo.svg"


# Icons


def _png_size(data: bytes) -> tuple[int, int]:
    assert data.startswith(make_icons.PNG_SIGNATURE)
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_ico_holds_one_png_per_size(qapp: QApplication, tmp_path: Path) -> None:
    ico, _ = make_icons.make_icons(tmp_path)
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind, count) == (0, 1, len(make_icons.ICO_SIZES))
    sizes = []
    for i in range(count):
        width, _h, _c, _r, planes, bits, length, offset = struct.unpack(
            "<BBBBHHII", data[6 + 16 * i : 22 + 16 * i]
        )
        assert (planes, bits) == (1, 32)
        size = width or 256
        assert _png_size(data[offset : offset + length]) == (size, size)
        sizes.append(size)
    assert tuple(sizes) == make_icons.ICO_SIZES


def test_icns_holds_every_type(qapp: QApplication, tmp_path: Path) -> None:
    _, icns = make_icons.make_icons(tmp_path)
    data = icns.read_bytes()
    assert data[:4] == b"icns"
    assert struct.unpack(">I", data[4:8])[0] == len(data)
    at, found = 8, []
    while at < len(data):
        kind, length = data[at : at + 4], struct.unpack(">I", data[at + 4 : at + 8])[0]
        found.append((kind, _png_size(data[at + 8 : at + length])[0]))
        at += length
    assert tuple(found) == make_icons.ICNS_TYPES


def test_macos_icon_has_a_clear_margin(qapp: QApplication) -> None:
    image = QImage.fromData(make_icons.render_png(make_icons.LOGO.read_bytes(), 1024, 824 / 1024))
    assert image.pixelColor(50, 512).alpha() == 0  # left margin is transparent
    assert image.pixelColor(512, 512).alpha() == 255  # the tile fills the middle


def test_render_rejects_a_bad_svg(qapp: QApplication) -> None:
    with pytest.raises(ValueError):
        make_icons.render_png(b"not svg", 16)


# Licence notices


def test_collect_notices_gathers_the_bundled_licences(tmp_path: Path) -> None:
    missing = [
        t for t in collect_notices.LICENSE_TEXTS if not (INSTALLERS / "licenses" / t).is_file()
    ]
    if missing:
        pytest.skip(f"download {missing} into installers/licenses (see installers/README.md)")
    # PyInstaller is only installed with --group build; its notice is checked by the build.
    written = collect_notices.collect(tmp_path / "licenses", ("pypdfium2", "pyside6-essentials"))
    folder = tmp_path / "licenses"
    names = {p.relative_to(folder).as_posix() for p in written}
    assert {"THIRD-PARTY-NOTICES.txt", "LGPL-3.0.txt", "GPL-3.0.txt", "Python-LICENSE.txt"} <= names
    assert any(n.startswith("pypdfium2/licenses/") and n.endswith("pdfium.txt") for n in names)
    assert any(n.startswith("pyside6-essentials/sboms/") for n in names)
    assert not any("Qt-Commercial" in n for n in names)


def test_notice_files_are_recognised() -> None:
    assert collect_notices._is_notice("x-1.0.dist-info/licenses/BUILD_LICENSES/zlib.txt")
    assert collect_notices._is_notice("x-1.0.dist-info/COPYING.txt")
    assert collect_notices._is_notice("x-1.0.dist-info/sboms/x.spdx.json")
    assert not collect_notices._is_notice("x-1.0.dist-info/licenses/LicenseRef-Qt-Commercial.txt")
    assert not collect_notices._is_notice("x-1.0.dist-info/METADATA")
    assert not collect_notices._is_notice("x/LICENSE.txt")


def test_licence_texts_are_the_official_ones() -> None:
    for text in collect_notices.LICENSE_TEXTS:
        collect_notices.check_license_text(INSTALLERS / "licenses" / text)  # raises if not


def test_a_wrong_licence_text_is_refused(tmp_path: Path) -> None:
    wrong = tmp_path / "GPL-3.0.txt"
    wrong.write_text("The PyInstaller licensing terms\n", encoding="utf-8")  # what happened once
    with pytest.raises(ValueError, match="not the official text"):
        collect_notices.check_license_text(wrong)
    with pytest.raises(FileNotFoundError, match=r"gpl-3\.0\.txt"):
        collect_notices.check_license_text(tmp_path / "missing" / "GPL-3.0.txt")
