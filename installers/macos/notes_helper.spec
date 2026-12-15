# PyInstaller spec for the macOS app (task 5.6). Run it through installers/macos/build.sh,
# which makes the icons and notices first, checks the result and makes the DMG:
#   uv run --group build pyinstaller installers/macos/notes_helper.spec --noconfirm --clean
#       --distpath dist/macos --workpath build/pyinstaller-macos
# Output: "dist/macos/Notes Helper.app", for the Mac's own architecture (arm64 on Apple
# silicon, x86_64 on Intel): pypdfium2 ships one wheel per architecture, so build on each.
# Signing: set CODESIGN_IDENTITY to a "Developer ID Application: ..." identity to sign;
# otherwise PyInstaller signs ad hoc, which runs locally but makes Gatekeeper warn on others.
# What goes in and why: installers/bundle.py.
# ruff: noqa
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(SPECPATH).parent))
import bundle

a = Analysis(
    [str(bundle.LAUNCHER)],
    pathex=[str(bundle.SRC)],
    binaries=bundle.binaries(),
    datas=bundle.datas(include_licenses=True),  # Contents/Resources/licenses
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=bundle.EXCLUDES,
    noarchive=False,
)
a.binaries = bundle.drop_unwanted(a.binaries)
a.datas = bundle.drop_unwanted(a.datas)

pyz = PYZ(a.pure)

identity = os.environ.get("CODESIGN_IDENTITY") or None

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=bundle.EXE_NAME,
    console=False,
    argv_emulation=False,  # the app does not open files passed by Finder
    target_arch=None,  # the building Mac's architecture
    codesign_identity=identity,
    entitlements_file=None,
    debug=False,
    strip=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=bundle.EXE_NAME,
)

app = BUNDLE(
    coll,
    name=f"{bundle.APP_NAME}.app",
    icon=bundle.icon("NotesHelper.icns"),
    bundle_identifier=bundle.BUNDLE_ID,
    version=bundle.app_version(),
    info_plist={
        "CFBundleName": bundle.APP_NAME,
        "CFBundleDisplayName": bundle.APP_NAME,
        "CFBundleShortVersionString": bundle.app_version(),
        "CFBundleVersion": bundle.app_version(),
        "NSHumanReadableCopyright": bundle.COPYRIGHT,
        "LSApplicationCategoryType": "public.app-category.education",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,  # follow the system's dark mode
    },
)
