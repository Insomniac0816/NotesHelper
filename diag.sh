# Temporary: where the crash after test_original_pdf's strip tests comes from. Never merged.
D="$HOME/Library/Logs/DiagnosticReports"; mkdir -p "$D"
O="--capture=sys --no-qt-log -q --no-header -p no:cacheprovider --tb=short"
export MallocScribble=1 MallocPreScribble=1 MallocErrorAbort=1
report() {
  sleep 8
  for i in $(ls -t "$D"/*.ips 2>/dev/null); do
    python3 - "$i" <<'PY'
import json, sys
t = open(sys.argv[1]).read().split("\n", 1); b = json.loads(t[1])
print("DIAG report", b.get("procName"), b.get("exception"), b.get("termination"), b.get("asi"))
im = b["usedImages"]
for n, th in enumerate(b["threads"]):
    if not (th.get("triggered") or "pdf" in str(th.get("name")).lower() or "QThread" in str(th.get("name")) or n < 6): continue
    print("DIAG thread", n, th.get("name"), th.get("queue"), "TRIGGERED" if th.get("triggered") else "")
    for f in th["frames"][:45 if th.get("triggered") else 14]:
        print("DIAG    ", im[f["imageIndex"]].get("name"), f.get("symbol", hex(f["imageOffset"])))
PY
    mv "$i" "$i.seen"
  done
}
go() { name=$1; shift; uv run pytest $O "$@" > one.txt 2>&1; c=$?; echo "DIAG $name exit $c $(grep -E 'Fatal|malloc|[0-9]+ passed' one.txt | tr '\n' ' ' | cut -c1-300)"; [ $c = 0 ] || { grep -E "^(FAILED|ERROR) " one.txt; grep -E "^tests/|Fatal|^\S*\.+" one.txt | tail -3; [ $c -gt 100 ] && report; }; }
for n in 1 2 3; do
  go "$n original alone" tests/test_original_pdf.py
  go "$n stray+original" tests/test_no_stray_windows.py tests/test_original_pdf.py
done
go "today's order" tests/test_no_stray_windows.py tests/test_note*.py tests/test_open_long_notes.py tests/test_original_pdf.py
go "yesterday's order" tests/test_note*.py tests/test_open_long_notes.py tests/test_original_pdf.py
exit 0
