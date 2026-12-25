# Temporary: does the crash stop without macOS's text drawing in pdfium? Never merged.
D="$HOME/Library/Logs/DiagnosticReports"; mkdir -p "$D"; defaults write com.apple.CrashReporter DialogType none
export MallocScribble=1 MallocPreScribble=1
if [ "$1" = small ]; then
  for m in native switch native switch; do uv run python -c "" ; uv run python stress.py $m > one.txt 2>&1; echo "DIAG small $m exit $? $(tail -1 one.txt | cut -c1-150)"; done; exit 0
fi
case "$1" in
  switch*) uv run python - <<'PY'
from pathlib import Path
import re
n = 0
for f, a in (("render", "scale=scale, rev_byteorder=True"), ("crop", "scale=crop_scale(clipped),"), ("scan", "pdf_page.render(scale=scale")):
    p = Path(f"src/notes_helper/importer/{f}.py"); t = p.read_text(); assert t.count(a) == 1, f
    p.write_text(t.replace(a, a.replace("scale=", "extra_flags=0x04, scale=", 1))); n += 1
p = Path("src/notes_helper/importer/extract.py"); t = p.read_text(); assert t.count("bitmap = page.render(") == 1
p.write_text(t.replace("bitmap = page.render(", "bitmap = page.render(extra_flags=0x04, ")); print("DIAG patched", n + 1)
PY
  ;;
  newer*) uv sync -q; uv pip install -q pypdfium2==5.16.0; export UV_NO_SYNC=1;;
esac
uv run python -c "import pypdfium2.version as v; print('DIAG lib', v.PYPDFIUM_INFO, v.PDFIUM_INFO)"
T="tests/test_no_stray_windows.py $(ls tests/test_note*.py | LC_ALL=C sort | grep -v notemate) tests/test_open_long_notes.py tests/test_original_pdf.py"
for n in 1 2 3 4; do
  uv run pytest --capture=sys --no-qt-log -v --no-header -p no:cacheprovider -p no:faulthandler --tb=line $T > one.txt 2>&1; c=$?
  echo "DIAG $1 try $n exit $c | $(grep -E '[0-9]+ passed' one.txt | tail -1) | last: $(grep -E '^tests/.*::' one.txt | tail -1 | cut -c1-120)"; grep -E "^(FAILED|ERROR) " one.txt | head -5
done
exit 0
