#!/usr/bin/env bash
# Passes every workshop bundle through ESDiag before the session.
#   ./smoke-test.sh            -> processing into local files (no stack needed): checks the parsing
#   ./smoke-test.sh --stack    -> processing into the local stack (esdiag local up beforehand)
set -uo pipefail
cd "$(dirname "$0")"
MODE="${1:-files}"
fail=0
for z in bundles/atelier-esdiag-*.zip; do
  n=$(basename "$z" .zip)
  if [[ "$MODE" == "--stack" ]]; then
    out=$(esdiag process "$z" 2>&1); rc=$?
  else
    rm -rf "out/$n"; mkdir -p "out/$n"
    out=$(esdiag process "$z" "out/$n" 2>&1); rc=$?
  fi
  errors=$(grep -ciE '\b(error|panic|failed)\b' <<<"$out")
  if [[ $rc -ne 0 || $errors -gt 0 ]]; then
    echo "KO  $n  (rc=$rc, $errors error lines)"; grep -iE '\b(error|panic|failed)\b' <<<"$out" | head -5; fail=1
  else
    echo "OK  $n"
  fi
done
exit $fail
