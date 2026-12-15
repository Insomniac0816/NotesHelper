# PyInstaller spec for the Windows app (task 5.6). Run it through installers/windows/build.ps1,
# which makes the icons and notices first and checks the result:
#   uv run --group build pyinstaller installers/windows/notes_helper.spec --noconfirm --clean
#       --distpath dist/windows --workpath build/pyinstaller-windows
# Output: dist/windows/NotesHelper/NotesHelper.exe with its libraries in _internal/.
# One folder, not one file: it starts faster, and the Qt libraries stay replaceable (LGPL).
# What goes in and why: installers/bundle.py.
# ruff: noqa
import sys
from pathlib import Path

sys.path.insert(0, str(Path(SPECPATH).parent))
import bundle

a = Analysis(
    [str(bundle.LAUNCHER)],
    pathex=[str(bundle.SRC)],
    binaries=bundle.binaries(),
    datas=bundle.datas(include_licenses=False),  # the installer puts them beside the exe
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=bundle.EXCLUDES,
    noarchive=False,
)
a.binaries = bundle.drop_unwanted(a.binaries)
a.datas = bundle.drop_unwanted(a.datas)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=bundle.EXE_NAME,
    icon=bundle.icon("NotesHelper.ico"),
    version=str(bundle.write_windows_version_file(workpath)),
    console=False,  # a windowed app: no console window behind it
    disable_windowed_traceback=False,
    debug=False,
    strip=False,
    upx=False,  # UPX-packed DLLs trip antivirus scanners and slow start-up
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=bundle.EXE_NAME,
)
