# Temporary: what goes wrong on an Apple silicon runner. Never merged.
uv run python - <<'PY'
from PySide6.QtWidgets import QApplication
a = QApplication([]); s = a.primaryScreen(); print("DIAG screen", s.size(), s.availableSize(), s.devicePixelRatio())
PY
O="--capture=sys --no-qt-log -q --no-header -p no:cacheprovider -o faulthandler_timeout=400 --tb=long"
echo "DIAG ===== the three"
uv run pytest $O tests/test_board_ui.py tests/test_help.py "tests/test_original_pdf.py::test_dragging_the_divider_is_remembered_and_neither_side_closes" 2>&1 | tail -170
echo "DIAG ===== the crash"
for n in 1 2 3 4 5; do uv run pytest $O --tb=line tests/test_original_pdf.py > one.txt 2>&1; echo "DIAG crash try $n exit $? $(grep -E 'Fatal|[0-9]+ passed' one.txt | tr '\n' ' ')"; grep -A6 "Current thread" one.txt | head -8; done
echo "DIAG ===== files never reached"
for f in $(ls tests/test_*.py | LC_ALL=C sort | awk '$0 > "tests/test_original_pdf.py"'); do
  uv run pytest $O $f > one.txt 2>&1; c=$?
  echo "DIAG file $f exit $c $(grep -E '[0-9]+ (passed|failed|skipped).* in ' one.txt | tail -1)"
  [ $c = 0 ] || { echo "DIAG details $f"; grep -E "^(FAILED|ERROR) |^E  |Fatal|^>|^tests/.*: |^  File .*NotesHelper/(tests|src)" one.txt | head -80; }
done
exit 0
