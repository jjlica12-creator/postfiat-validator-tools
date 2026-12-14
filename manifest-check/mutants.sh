#!/usr/bin/env bash
# Shows the self-test catches broken detection paths. Each mutant is a copy of the
# script with one check disabled; the self-test must then report FAIL.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; src="$here/manifest_rotation_check.py"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
mut() { # name, python-literal old, python-literal new
  python3 - "$src" "$tmp/$1.py" "$2" "$3" <<'PY'
import sys; s=open(sys.argv[1]).read(); old,new=sys.argv[3],sys.argv[4]
assert s.count(old)==1, "anchor not unique: "+old; open(sys.argv[2],"w").write(s.replace(old,new))
PY
  out="$(python3 "$tmp/$1.py" selftest)"; rc=$?
  if [ $rc -ne 0 ]; then echo "KILLED   $1 (rc=$rc): $(echo "$out" | grep '^FAIL' | head -n 2 | tr '\n' ' ')"; else echo "SURVIVED $1"; fi
}
mut no_seq_compare        '("seq", "SEQ_MISMATCH"), '                 ''
mut no_blob_seq_check     'if m.get("Sequence") != det.get("seq"):'   'if False:'
mut unknown_key_is_ok     'row["status"] = "UNKNOWN_KEY"'             'row["status"] = "OK"'
mut rpc_error_swallowed   'row["status"] = "RPC_ERROR"
        row["reasons"].append("manifest call failed'  'row["status"] = "OK"
        row["reasons"].append("manifest call failed'
mut no_revoked_check      'if det.get("seq") == REVOKED_SEQ:'         'if False:'
mut admin_check_ignored   'if admin is not None and not admin["matches_key"]:' 'if False:'
mut leak_full_ephemeral   '"ephemeral_key": short(det.get("ephemeral_key")),' '"ephemeral_key": det.get("ephemeral_key"),'
