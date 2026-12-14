#!/usr/bin/env bash
# Proves selftest.py can fail: each mutant breaks one detection path in a temp copy; selftest must exit non-zero.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mut() { # name  sed-expression
  cp "$HERE/amendment_audit.py" "$HERE/selftest.py" "$T/"; sed -i.bak "$2" "$T/amendment_audit.py"
  if cmp -s "$T/amendment_audit.py" "$T/amendment_audit.py.bak"; then echo "$1: sed did not apply"; return; fi
  out=$(cd "$T" && python3 selftest.py 2>&1); rc=$?
  [ $rc -ne 0 ] && echo "killed  $1 (selftest rc=$rc)" || echo "SURVIVED $1"
  printf '%s\n' "$out" | grep -E '^FAIL|cases passed|Traceback|Error' | sed 's/^/    /'; }
mut unsupported_ignored   's/if not feat\[h\].get("supported", False)} |/if False} |/; s/{h for h in ledger_set if h not in feat})/set())/'
mut majority_ignored      's/for m in led\["majorities"\]:/for m in []:/'
mut blocked_ignored       's/blocked = info.get("amendment_blocked") is True/blocked = False/'
mut fetch_error_swallowed 's/if lf is None or ll is None:/if False:/'
mut admin_view_assumed    's/admin_view = all(/admin_view = True or all(/'
mut crosscheck_ignored    's/bad = any(v for v in diffs.values() if isinstance(v, list))/bad = False/'
