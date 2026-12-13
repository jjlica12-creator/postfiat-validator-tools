#!/usr/bin/env bash
# mutants.sh - proves the self-test can fail: each mutant breaks one safety feature.
cd "$(dirname "$0")"
mut() {
  M=$(mktemp -d); cp -R pf_container_audit.py selftest.py fixtures "$M"/
  python3 - "$M/pf_container_audit.py" "$@" <<'EOF'
import sys; p=sys.argv[1]; s=open(p).read()
for pair in sys.argv[2:]:
    a,b=pair.split("=>",1); assert a in s, a; s=s.replace(a,b)
open(p,'w').write(s)
EOF
  python3 "$M/selftest.py" 2>/dev/null | grep -E "FAILED|SELFTEST"; echo "selftest rc=${PIPESTATUS[0]}"; rm -rf "$M"; }
echo '== mutant A: drop_env() disabled only -> still passes (the output whitelist is a 2nd layer)'
mut 'if k.lower() != "env"}=>if True}'
echo '== mutant B: drop_env() disabled AND Config.Env added to the whitelist -> must FAIL'
mut 'if k.lower() != "env"}=>if True}' '"Config": ["Image",=>"Config": ["Env", "Image",'
echo '== mutant C: key redactor disabled -> must FAIL'
mut 's = REDACT_PATTERNS[0][0].sub(REDACT_PATTERNS[0][1], s)=>pass'
echo '== mutant D: admin-port check ignores 0.0.0.0 -> must FAIL'
mut 'PUBLIC_HOST_IPS = {"", "0.0.0.0", "::"}=>PUBLIC_HOST_IPS = {"::"}'
echo '== mutant E: json_log_size never compares with max-size -> must FAIL'
mut 'if ms and size > ms * 1.1:=>if False:'
