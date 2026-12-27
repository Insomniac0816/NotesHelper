# Temporary (task 9.20), never merged. probe.sh <set> <lock 0|1> <runs>
set -u
defaults write com.apple.CrashReporter DialogType none
SET=$1; export PROBE_LOCK=$2; RUNS=$3; TAG="$(uname -m) $1 lock=$2"; T=tests/test_
target="${T}original_pdf.py::test_page_tags_chapters_and_go_to_selected_scroll_the_strip ${T}original_pdf.py::test_zooming_the_strip_keeps_the_place_being_read"
case "$SET" in
  eight) F="${T}edit_mode.py ${T}formatting_ui.py ${T}hoist_ui.py ${T}note_font.py ${T}notebook_files.py ${T}notebooks_screen.py ${T}open_long_notes.py ${T}original_pdf.py";;
  pdf) F="${T}original_pdf.py";;
  long) F="${T}open_long_notes.py $target";;
  books) F="${T}notebook_files.py ${T}notebooks_screen.py $target";;
  edit) F="${T}edit_mode.py $target";;
esac
mkdir -p out; bad=0; met=0
for i in $(seq "$RUNS"); do
  f="out/$SET-$PROBE_LOCK-$i.txt"
  if [ "$SET" = collide ]; then uv run --no-sync python collide.py 8 > "$f" 2>&1
  else uv run --no-sync pytest --capture=sys --no-qt-log -v --no-header -p no:cacheprovider --tb=short $F > "$f" 2>&1; fi; c=$?
  n=$(grep -c '^OVERLAP' "$f"); [ "$n" -gt 0 ] && met=$((met+1)); [ $c -gt 100 ] && bad=$((bad+1))
  echo "PROBE $TAG try $i exit $c overlaps $n | $(grep -E '[0-9]+ (passed|failed).* in |no crash' "$f" | tail -1 | tr -d =)"
  grep -E '^(OVERLAP|FAILED)' "$f" | cut -c1-200 | sed "s/^/PROBE   $i /"
  [ $c -gt 100 ] && grep -E -A40 'Fatal Python error|fatal exception' "$f" | cut -c1-200 | head -50 | sed "s/^/TRACE $TAG $i /"
done
echo "PROBE $TAG TOTAL $bad crashes, $met with an overlap, in $RUNS runs"
