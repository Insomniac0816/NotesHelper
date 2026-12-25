# Temporary: stop at the moment memory is damaged. Never merged.
D="$HOME/Library/Logs/DiagnosticReports"; mkdir -p "$D"; defaults write com.apple.CrashReporter DialogType none
uv sync -q; PY=.venv/bin/python; O="--capture=sys --no-qt-log -v --no-header -p no:cacheprovider -p no:faulthandler --tb=line -o faulthandler_timeout=0"
ORDER="tests/test_no_stray_windows.py $(ls tests/test_note*.py | LC_ALL=C sort | grep -v notemate) tests/test_open_long_notes.py tests/test_original_pdf.py"
report() {
  for n in $(seq 10); do ls "$D"/*.ips 2>/dev/null | grep -qi python && break; sleep 4; done
  for i in $(ls "$D"/*.ips 2>/dev/null | grep -i python); do python3 - "$i" <<'P'
import json, sys
t = open(sys.argv[1]).read().split("\n", 1); b = json.loads(t[1]); im = b["usedImages"]
print("DIAG report", b.get("exception"), b.get("asi"), b.get("vmRegionInfo", "")[:300].replace("\n", " "))
for n, th in enumerate(b["threads"]):
    if not (th.get("triggered") or "pdf" in str(th.get("name")) or n == 0): continue
    print("DIAG thread", n, th.get("name"), "TRIGGERED" if th.get("triggered") else "")
    for f in th["frames"][:70 if th.get("triggered") else 25]: print("DIAG    ", im[f["imageIndex"]].get("name"), f.get("symbol", hex(f["imageOffset"])))
P
  mv "$i" "$i.seen"; done
}
go() { n=$1; shift; "$@" > one.txt 2>&1; c=$?; echo "DIAG $n exit $c | $(grep -E '[0-9]+ (passed|failed)' one.txt | tail -1) | last: $(grep -E '^tests/.*::' one.txt | tail -1 | cut -c1-130)"; grep -iE "GuardMalloc|malloc.*(error|corrupt|check)|Debug memory|bad (leading|trailing)|FORBIDDEN|^(FAILED|ERROR)" one.txt | sort | uniq -c | sort -rn | head -14; [ $c -gt 100 ] && report; }
G=/usr/lib/libgmalloc.dylib; STRIP="strip or page_tags or zooming or paging"
case "$1" in
  guard-strip)  export PYTHONMALLOC=malloc DYLD_INSERT_LIBRARIES=$G; go $1 $PY -m pytest $O tests/test_original_pdf.py -k "$STRIP";;
  guard-before) export PYTHONMALLOC=malloc DYLD_INSERT_LIBRARIES=$G MALLOC_PROTECT_BEFORE=1; go $1 $PY -m pytest $O tests/test_original_pdf.py -k "$STRIP";;
  guard-file)   export DYLD_INSERT_LIBRARIES=$G; go $1 $PY -m pytest $O tests/test_original_pdf.py;;
  checkheap)    export MallocCheckHeapStart=2000000 MallocCheckHeapEach=20000 MallocCheckHeapAbort=1 MallocScribble=1; for n in 1 2 3; do go "$1 $n" $PY -m pytest $O $ORDER; done;;
  pydebug)      export PYTHONMALLOC=debug MallocScribble=1; for n in 1 2 3 4; do go "$1 $n" $PY -m pytest $O $ORDER; done;;
esac
exit 0
