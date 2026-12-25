# Temporary: which change or test file the crash needs, and its native calls. Never merged.
D="$HOME/Library/Logs/DiagnosticReports"; mkdir -p "$D"
defaults write com.apple.CrashReporter DialogType none
STRAY=tests/test_no_stray_windows.py; NOTE=$(ls tests/test_note*.py | LC_ALL=C sort); END="tests/test_open_long_notes.py tests/test_original_pdf.py"
case "$1" in
  today)      T="$STRAY $NOTE $END";;
  no-stray)   T="$NOTE $END";;
  old-code)   git checkout -q $OLD -- src; T="$STRAY $NOTE $END";;
  old-all)    git checkout -q $OLD -- src tests; T="$NOTE $END";;
  no-notemate) T="$STRAY $(echo "$NOTE" | grep -v notemate) $END";;
esac
echo "DIAG variant $1: $(echo $T | wc -w) files; src differs from main: $(git diff --cached --name-only -- src | wc -l)"
export MallocScribble=1 MallocPreScribble=1
uv run pytest --capture=sys --no-qt-log -v --no-header -p no:cacheprovider -p no:faulthandler --tb=line $T > one.txt 2>&1; c=$?
echo "DIAG $1 exit $c | $(grep -E '[0-9]+ passed' one.txt | tail -1) | last: $(grep -E '^tests/.*::' one.txt | tail -1 | cut -c1-150)"
grep -E "^(FAILED|ERROR) |malloc" one.txt | head -15
[ $c -gt 100 ] || exit 0
for n in $(seq 12); do ls "$D"/*.ips 2>/dev/null | grep -qi python && break; sleep 5; done; ls "$D"
for i in $(ls "$D"/*.ips | grep -i python); do python3 - "$i" <<'PY'
import json, sys
t = open(sys.argv[1]).read().split("\n", 1); b = json.loads(t[1]); im = b["usedImages"]
print("DIAG report", b.get("procName"), b.get("exception"), b.get("termination"), b.get("asi"))
for n, th in enumerate(b["threads"]):
    print("DIAG thread", n, th.get("name"), "TRIGGERED" if th.get("triggered") else "")
    for f in th["frames"][:60 if th.get("triggered") else 12]:
        print("DIAG    ", im[f["imageIndex"]].get("name"), f.get("symbol", hex(f["imageOffset"])))
PY
done
exit 0
