#!/usr/bin/env bash
# Breaks one detection or safety path at a time in a temp copy of peerport_audit.py and
# checks that the self-test fails (mutant KILLED). Prints the failing case lines.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/peerport-mutants.XXXXXX")"
cleanup() { [ -n "$W" ] && case "$W" in "${TMPDIR:-/tmp}"/peerport-mutants.*) rm -rf "$W";; esac; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP

# name | python expression to find | replacement
MUTANTS=(
  'private_ip_check_off|if is_private_ip(ip) and (name, ip) not in seen:|if False:'
  'tls_version_check_off|if tls.get("version") not in OK_TLS:|if False:'
  'validator_key_check_off|if s.get("pubkey_validator") not in (None, "", "none"):|if False:'
  'key_redaction_off|return NODEKEY_RE.sub(lambda m: redact_key(m.group(0)), s)|return s'
  'ipv4_redaction_off|s = IPV4_RE.sub(|s = (lambda f, t: t)('
)
killed=0; total=0
for m in "${MUTANTS[@]}"; do
  IFS='|' read -r name find repl <<<"$m"
  total=$((total+1))
  python3 - "$HERE/peerport_audit.py" "$W/peerport_audit.py" "$find" "$repl" <<'EOF'
import sys
src, dst, find, repl = sys.argv[1:]
s = open(src).read()
assert s.count(find) == 1, "pattern not unique: %r" % find
open(dst, "w").write(s.replace(find, repl))
EOF
  out="$(python3 "$W/peerport_audit.py" selftest --fixtures "$HERE/fixtures" 2>&1)"; rc=$?
  if [ "$rc" -ne 0 ]; then killed=$((killed+1)); verdict=KILLED; else verdict=SURVIVED; fi
  echo "MUTANT $name: $verdict (rc=$rc)"
  printf '%s\n' "$out" | grep -E '^CASE FAIL|^selftest:' | sed 's/^/    /'
done
echo "mutants killed: $killed/$total"
[ "$killed" -eq "$total" ]
