# Temporary (task 9.20), never merged. probe.sh <set: one|eight> <lock 0|1> <busy> <runs> <at once>
set -u
defaults write com.apple.CrashReporter DialogType none
SET=$1; export PROBE_LOCK=$2 PROBE_BUSY=$3; RUNS=$4; WIDE=$5; TAG="$SET lock=$2 busy=$3"
one="tests/test_original_pdf.py::test_page_tags_chapters_and_go_to_selected_scroll_the_strip"
eight="tests/test_edit_mode.py tests/test_formatting_ui.py tests/test_hoist_ui.py tests/test_note_font.py tests/test_notebook_files.py tests/test_notebooks_screen.py tests/test_open_long_notes.py tests/test_original_pdf.py"
[ "$SET" = one ] && F=$one || F=$eight
mkdir -p out
try() {
  f="out/$SET-$PROBE_LOCK-$PROBE_BUSY-$1.txt"
  PYTHONPATH="$PWD" uv run --no-sync pytest -p probe_busy --capture=sys --no-qt-log -v --no-header -p no:cacheprovider --tb=short $F > "$f" 2>&1; c=$?
  echo "PROBE $TAG try $1 exit $c | $(grep -E '[0-9]+ (passed|failed)' "$f" | tail -1 | tr -d =)"
  if [ $c -gt 100 ]; then echo "$c" > "$f.crash"; grep -n -A45 'Fatal Python error' "$f" | head -60 | sed "s/^/TRACE $1 /"; fi
}
for i in $(seq "$RUNS"); do
  try "$i" & 
  while [ "$(jobs -rp | wc -l)" -ge "$WIDE" ]; do sleep 0.3; done
done; wait
echo "PROBE $TAG TOTAL $(ls out/$SET-$PROBE_LOCK-$PROBE_BUSY-*.crash 2>/dev/null | wc -l | tr -d ' ') crashes in $RUNS runs"
