#!/usr/bin/env bash
# Build the macOS app and its DMG (task 5.6). Run on a Mac from anywhere:
#   bash installers/macos/build.sh [--skip-tests] [--skip-dmg]
#
# In order:
#   1. uv sync --group build    (app dependencies, dev tools and PyInstaller)
#   2. uv run pytest            (skip with --skip-tests)
#   3. build/icons              (NotesHelper.icns from the logo)
#   4. build/licenses           (third-party notices for what is bundled)
#   5. PyInstaller              -> "dist/macos/Notes Helper.app"
#   6. bundle check             (runs the built app with --check-bundle: pdfium, GIF/WebP
#                                plugins, logo, version; fails the build if any is missing)
#   7. DMG                      -> dist/macos/NotesHelper-<version>-macos-<arch>.dmg
#                                (skip with --skip-dmg)
#
# Needs uv (https://docs.astral.sh/uv/) and the Xcode command line tools (xcode-select --install).
# Optional: CODESIGN_IDENTITY="Developer ID Application: ..." to sign (see notes_helper.spec).
set -euo pipefail

skip_tests=0
skip_dmg=0
for arg in "$@"; do
  case "$arg" in
    --skip-tests) skip_tests=1 ;;
    --skip-dmg) skip_dmg=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
dist_dir="$root/dist/macos"
work_dir="$root/build/pyinstaller-macos"
icon_dir="$root/build/icons"
license_dir="$root/build/licenses"
app="$dist_dir/Notes Helper.app"
report="$root/build/bundle-check.txt"

step() { printf '\n==> %s\n' "$1"; }

command -v uv >/dev/null || { echo "uv is not on PATH: https://docs.astral.sh/uv/" >&2; exit 1; }

step "Installing dependencies and PyInstaller (uv sync --group build)"
uv sync --group build

if [ "$skip_tests" -eq 0 ]; then
  step "Running tests"
  uv run --group build pytest -q
fi

step "Making icons"
uv run --group build python installers/make_icons.py "$icon_dir"

step "Collecting licence notices"
uv run --group build python installers/collect_notices.py "$license_dir"

version="$(uv run -q --group build python installers/bundle.py version | tail -n 1)"
arch="$(uname -m)"
echo "Version $version ($arch)"

step "Building the app with PyInstaller"
uv run --group build pyinstaller installers/macos/notes_helper.spec \
  --noconfirm --clean --distpath "$dist_dir" --workpath "$work_dir"
[ -d "$app" ] || { echo "PyInstaller did not produce $app" >&2; exit 1; }

step "Checking the built app (no window opens)"
rm -f "$report"
status=0
"$app/Contents/MacOS/NotesHelper" --check-bundle="$report" || status=$?
if [ -f "$report" ]; then
  sed 's/^/    /' "$report"
else
  echo "    (no report written: the app failed before it could check anything)"
fi
if [ "$status" -ne 0 ]; then
  echo "Bundle check failed (exit code $status). Send build/bundle-check.txt and" \
    "$work_dir/notes_helper/warn-notes_helper.txt." >&2
  exit 1
fi

if [ "$skip_dmg" -eq 0 ]; then
  step "Making the DMG"
  staging="$root/build/dmg"
  dmg="$dist_dir/NotesHelper-$version-macos-$arch.dmg"
  rm -rf "$staging" "$dmg"
  mkdir -p "$staging"
  ditto "$app" "$staging/Notes Helper.app"  # ditto keeps the bundle's symlinks and signature
  ln -s /Applications "$staging/Applications"
  cp "$license_dir/THIRD-PARTY-NOTICES.txt" "$staging/"
  # hdiutil sometimes fails with "Resource busy" on CI runners (task 7.15): try three times.
  for attempt in 1 2 3; do
    if hdiutil create -volname "Notes Helper $version" -srcfolder "$staging" -ov -format UDZO "$dmg"; then
      break
    fi
    [ "$attempt" -eq 3 ] && { echo "hdiutil could not make the DMG" >&2; exit 1; }
    echo "hdiutil failed (attempt $attempt); trying again in 10 seconds" >&2
    sleep 10
  done
  rm -rf "$staging"
fi

step "Done"
echo "App: $app"
[ "$skip_dmg" -eq 0 ] && echo "DMG: $dist_dir/NotesHelper-$version-macos-$arch.dmg"
exit 0
