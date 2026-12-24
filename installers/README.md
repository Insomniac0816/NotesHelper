# Building the installers (task 5.6)

The apps are built with [PyInstaller](https://pyinstaller.org/) on each platform, Windows on
Windows and macOS on a Mac. PyInstaller does not cross-compile. The Windows installer is
made with [Inno Setup](https://jrsoftware.org/isinfo.php); the macOS app ships in a DMG.

| File | What it does |
|------|--------------|
| `bundle.py` | What goes into the app and why (pdfium, Qt plugins, logo, metadata, exclusions). Both specs import it. |
| `launcher.py` | The app's entry script. |
| `make_icons.py` | Makes `build/icons/NotesHelper.ico` and `.icns` from `src/notes_helper/ui/assets/logo.svg`. |
| `collect_notices.py` | Copies the licence notices of everything bundled into `build/licenses/`. |
| `THIRD-PARTY-NOTICES.md` | The notices summary shipped with the app. |
| `licenses/` | LGPL 3.0 and GPL 3.0 texts (Qt and PySide6 do not ship them). |
| `sample_covers.py` | Writes an animated GIF and WebP for the hand test below. |
| `windows/build.ps1`, `windows/notes_helper.spec`, `windows/notes_helper.iss` | The Windows build. |
| `macos/build.sh`, `macos/notes_helper.spec` | The macOS build. |

The version comes from `pyproject.toml` (`[project] version`). Change it there only. The exe's
file version, the installer's name and Settings > About all follow it.

Both build scripts run the built app with `--check-bundle=REPORT` before packaging it. Without
opening a window, it checks that pdfium loads, that Qt can play GIF and WebP and read SVG, that
the logo is bundled and that the version metadata is there. A missing piece fails the build,
with the report in `build/bundle-check.txt`.

## One-time setup

1. Download the GPL 3.0 text from https://www.gnu.org/licenses/gpl-3.0.txt and save it as
   `installers/licenses/GPL-3.0.txt`. The LGPL 3.0 text is already there. Both must ship with
   the app. Commit it.
2. Windows: install Inno Setup 6.3 or later: `winget install JRSoftware.InnoSetup`, or the
   installer from https://jrsoftware.org/isdl.php.
3. macOS: install the Xcode command line tools: `xcode-select --install`.
4. Both: [uv](https://docs.astral.sh/uv/) on PATH, as for development.

## Windows

From the repository root, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File installers\windows\build.ps1
```

Options: `-SkipTests` and `-SkipInstaller` (app folder only). Output:

- `dist\windows\NotesHelper\NotesHelper.exe`: the app folder; it runs in place.
- `dist\windows\NotesHelper-<version>-windows-x64-setup.exe`: the installer.

The installer installs for the current user by default, with no administrator prompt, in
`%LOCALAPPDATA%\Programs\Notes Helper`. Its first page also offers "all users". It adds a Start
menu entry and, if ticked, a desktop shortcut. An upgrade installs over the old version.
Uninstalling keeps the student's notebooks in `%APPDATA%\Notes Helper`.

The build is unsigned, so SmartScreen shows "Windows protected your PC" on other machines. Choose
**More info**, then **Run anyway**. Signing needs a code-signing certificate, which is not part
of v1.

## macOS

From the repository root, in Terminal:

```sh
bash installers/macos/build.sh
```

Options: `--skip-tests` and `--skip-dmg`. Output:

- `dist/macos/Notes Helper.app`
- `dist/macos/NotesHelper-<version>-macos-<arch>.dmg` (`arm64` on Apple silicon, `x86_64` on
  Intel). Build on each kind of Mac you want to support.

The app is signed ad hoc, not notarised. Gatekeeper on another Mac says it "cannot be opened" or
"cannot be verified". On macOS 15 and later: try to open it once, then go to **System Settings >
Privacy & Security**, choose **Open Anyway** and confirm. On older versions, Control-click
the app and choose **Open**. To sign properly, set `CODESIGN_IDENTITY` to a Developer ID
identity before building, then notarise the DMG with `xcrun notarytool`. That needs a paid Apple
Developer account.

Notebooks live in `~/Library/Application Support/Notes Helper`.

### macOS in GitHub Actions (task 7.15)

Without a Mac, `.github/workflows/macos.yml` builds both DMGs on GitHub's runners: `arm64` on
`macos-latest` and `x86_64` on `macos-15-intel`. It runs by hand (Actions > macOS build > Run
workflow) and on every `v*` tag. Each job runs `build.sh` as it is (tests, bundle check, DMG)
and uploads the DMG and `build/bundle-check.txt` as artifacts. It only builds: no secrets, ad
hoc signing, no notarisation, nothing published.

The DMGs go on a separate GitHub pre-release (not latest) named "experimental, untested on a
Mac", with the Open Anyway steps above. It becomes a normal release only after someone has
opened it on a real Mac and checked the macOS shortcuts.

## Testing on a clean machine

"Clean" means no Python, no uv and no copy of this repository: a second computer, or a virtual
machine such as VirtualBox with a Windows 11 evaluation image, or UTM on a Mac. Windows 11 Home
has no Windows Sandbox. A new user account on your own computer is a quick first check, but it
is not clean: Python installed for all users is still there.

1. Make the sample covers: `uv run python installers/sample_covers.py build/sample-covers`.
2. Copy the installer (or DMG), the two sample covers and lectures of your own (not fixtures) to
   the test machine: a PDF, a scanned PDF, a PPTX and a DOCX.
3. Check each item and note anything that fails:
   - [ ] The installer runs and ends with "Launch Notes Helper"; the app opens.
   - [ ] The Start menu (or Applications) entry, the window and the taskbar (or Dock) show the
     stack-of-books logo.
   - [ ] Settings > About shows the version from `pyproject.toml` (not a fallback).
   - [ ] Import the PDF in a notebook: progress shows, then the new note opens. With Settings >
     Import > Review before saving on, the review screen comes first and shows the pages.
   - [ ] Import a scanned PDF: its text is read, and the note says to check it.
   - [ ] Import a PPTX and a DOCX: each becomes a note, and Open original opens the file.
   - [ ] Notebook cover: choose `animated-cover.gif`; it cycles colours. Then
     `animated-cover.webp`; it cycles too. (Settings > Play animations must be on.)
   - [ ] A wallpaper set to an animated file plays as well.
   - [ ] Export Markdown and Back up now both write their files.
   - [ ] Close and reopen: the notebook is still there. Starting a second copy brings the first
     to the front.
   - [ ] Windows: install again over it (an upgrade), then uninstall. The notebooks are still in
     `%APPDATA%\Notes Helper` after uninstalling.
   - [ ] The `licenses` folder is in the install folder (Windows) or in
     `Notes Helper.app/Contents/Resources/licenses` (macOS).

## When something fails

Send these back:

- the console output of the build script, especially any red lines;
- `build/bundle-check.txt`;
- PyInstaller's list of missing modules: `build/pyinstaller-windows/notes_helper/warn-notes_helper.txt`
  (or `build/pyinstaller-macos/...`);
- if the app starts on the test machine but something fails, what you did and what you saw.
  If it does not start at all, run it from a terminal: on Windows
  `"%LOCALAPPDATA%\Programs\Notes Helper\NotesHelper.exe" --check-bundle=%TEMP%\check.txt`,
  then send `%TEMP%\check.txt`. On macOS run
  `"/Applications/Notes Helper.app/Contents/MacOS/NotesHelper"` and send what it prints.

## Licences

`collect_notices.py` gathers what the installed packages ship; `THIRD-PARTY-NOTICES.md`
summarises it. When you add or update a dependency that ends up in the app, check that its
licence is in `build/licenses` after a build and add it to the summary. Qt is used under the
LGPL 3.0. That is why the app is built as a folder of separate libraries (a user can replace
them), not as one file, and why the notices point to Qt's source code.
