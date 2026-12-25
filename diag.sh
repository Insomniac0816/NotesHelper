# Temporary: how often each older version crashes. Never merged.
defaults write com.apple.CrashReporter DialogType none
git checkout -q $2 -- src tests pyproject.toml uv.lock README.md 2>/dev/null || git checkout -q $2 -- src tests pyproject.toml uv.lock
uv sync -q; export MallocScribble=1
T="$(ls tests/test_note*.py | LC_ALL=C sort | grep -v notemate) tests/test_open_long_notes.py tests/test_original_pdf.py"; F=""; for f in $T; do [ -f $f ] && F="$F $f"; done
echo "DIAG $1 $2:$F"; end=$(($(date +%s) + 2100)); n=0; bad=0
while [ $(date +%s) -lt $end ]; do n=$((n+1))
  uv run --no-sync pytest --capture=sys --no-qt-log -v --no-header -p no:cacheprovider -p no:faulthandler --tb=line $F > one.txt 2>&1; c=$?; [ $c -gt 100 ] && bad=$((bad+1))
  echo "DIAG $1 try $n exit $c | $(grep -E '[0-9]+ (passed|failed)' one.txt | tail -1 | tr -d =) | $([ $c -gt 100 ] && grep -E '^tests/.*::' one.txt | tail -1 | cut -c1-120)"
done; echo "DIAG $1 TOTAL $bad crashes in $n runs"; exit 0
