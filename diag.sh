# Temporary: how often each older version crashes, the same tests in each. Never merged.
defaults write com.apple.CrashReporter DialogType none
git rm -rq src tests && git checkout -q $2 -- src tests pyproject.toml uv.lock
uv sync -q; export MallocScribble=1; F="tests/test_edit_mode.py tests/test_formatting_ui.py tests/test_hoist_ui.py tests/test_note_font.py tests/test_notebook_files.py tests/test_notebooks_screen.py tests/test_open_long_notes.py tests/test_original_pdf.py"
echo "DIAG $1 $2 version $(grep -m1 '^version' pyproject.toml), $(ls tests/test_*.py | wc -l) test files"; end=$(($(date +%s) + 2100)); n=0; bad=0
while [ $(date +%s) -lt $end ]; do n=$((n+1))
  uv run --no-sync pytest --capture=sys --no-qt-log -v --no-header -p no:cacheprovider -p no:faulthandler --tb=line $F > one.txt 2>&1; c=$?
  [ $c -ge 2 ] && [ $c -lt 100 ] && { echo "DIAG $1 INVALID exit $c"; tail -15 one.txt; exit 1; }
  [ $c -gt 100 ] && bad=$((bad+1))
  echo "DIAG $1 try $n exit $c | $(grep -E '[0-9]+ (passed|failed)' one.txt | tail -1 | tr -d =) | $([ $c -gt 100 ] && grep -E '^tests/.*::' one.txt | tail -1 | cut -c1-120)"
done; echo "DIAG $1 TOTAL $bad crashes in $n runs"; exit 0
