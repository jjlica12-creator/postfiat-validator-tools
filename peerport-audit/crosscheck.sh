#!/usr/bin/env bash
# Independent re-check of a peerport_audit.py report with curl, jq and openssl only.
# Usage: crosscheck.sh HOST [PORT] REPORT.json
# Makes 4 light requests (TLS handshake, /crawl, /health, /vl) and prints one line per fact:
#   OK|MISMATCH  <fact>  curl=<value>  report=<value>
set -u
HOST="$1"; PORT="${2:-2559}"; REP="${3:?report.json}"
W="$(mktemp -d "${TMPDIR:-/tmp}/peerport-xc.XXXXXX")"
cleanup() { case "$W" in "${TMPDIR:-/tmp}"/peerport-xc.*) rm -rf "$W";; esac; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
U="https://$HOST:$PORT"
# LibreSSL prints "Protocol : TLSv1.3"; OpenSSL 3 often prints only "New, TLSv1.3, Cipher is ..."
tlsv=$(echo | openssl s_client -connect "$HOST:$PORT" 2>/dev/null |
  awk '/Protocol *:/{p=$3} /^New,/{gsub(",","",$2); n=$2} END{print (p!="" ? p : n)}')
tls_old() { case "$1" in TLSv1.2|TLSv1.3) echo no;; *) echo yes;; esac; }
crawl_code=$(curl -sk -m 10 -D "$W/crawl.h" -o "$W/crawl.json" -w '%{http_code}' "$U/crawl")
health_code=$(curl -sk -m 10 -o /dev/null -w '%{http_code}' "$U/health")
vl_code=$(curl -sk -m 10 -o /dev/null -w '%{http_code}' "$U/vl")
server_hdr=$(tr -d '\r' < "$W/crawl.h" | awk -F': ' 'tolower($1)=="server"{print $2}')
has() { jq -e --arg id "$1" '[.findings[].id] | index($id) != null' "$REP" >/dev/null && echo yes || echo no; }
yn() { [ "$1" = 1 ] && echo yes || echo no; }
n=0; bad=0
chk() { n=$((n+1)); if [ "$2" = "$3" ]; then r=OK; else r=MISMATCH; bad=$((bad+1)); fi
        printf '%-9s %-34s curl=%-14s report=%s\n' "$r" "$1" "$2" "$3"; }
rv() { jq -r --arg id "$1" --arg ep "$2" '[.findings[] | select(.id==$id and .endpoint==$ep) | .value][0] // "none"' "$REP"; }

chk "tls version"              "$tlsv"         "$(jq -r '[.findings[]|select(.id=="TLS_INFO")|.value][0]|split(" ")[0]' "$REP")"
chk "tls >= 1.2 (no HIGH)"     "$(tls_old "$tlsv")" "$(has TLS_PROTO_OLD)"
chk "/crawl open"              "$(yn $([ "$crawl_code" = 200 ] && echo 1))" "$(has CRAWL_OPEN)"
if [ "$crawl_code" = 200 ]; then
  chk "pubkey_validator shown"   "$(jq -r 'if (.server.pubkey_validator // "none") != "none" then "yes" else "no" end' "$W/crawl.json")" "$(has CRAWL_VALIDATOR_KEY)"
  chk "validator key (redacted)" "$(jq -r '.server.pubkey_validator|.[0:6]+"..."+.[-4:]' "$W/crawl.json")" "$(rv CRAWL_VALIDATOR_KEY /crawl)"
  chk "peers with ip / total"    "$(jq -r '[.overlay.active[]|select(.ip)]|length|tostring' "$W/crawl.json")/$(jq -r '.overlay.active|length' "$W/crawl.json")" "$(rv CRAWL_PEER_IPS /crawl | awk '{print $1"/"$3}')"
  chk "non-peer ports"           "$(jq -r '[.server.ports[]|select((.protocol|index("peer"))|not)|.port+"/"+(.protocol|join("+"))]|join(",")' "$W/crawl.json")" "$(rv CRAWL_PORTS_NONPEER /crawl)"
  chk "build_version"            "$(jq -r '.server.build_version' "$W/crawl.json")" "$(rv CRAWL_BUILD_VERSION /crawl)"
  priv=$(jq -r '.. | strings' "$W/crawl.json" | grep -Eo '(^|[^0-9.])(10\.[0-9]+|127\.[0-9]+|192\.168|172\.(1[6-9]|2[0-9]|3[01])|169\.254|100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7]))\.[0-9]+\.?[0-9]*' | wc -l | tr -d ' ')
  chk "private IPv4 in /crawl"   "$([ "$priv" -gt 0 ] && echo yes || echo no)" "$(jq -r '[.findings[]|select(.id=="PRIVATE_IP" and .endpoint=="/crawl")]|if length>0 then "yes" else "no" end' "$REP")"
fi
chk "Server header"            "$server_hdr"   "$(rv SERVER_HEADER_VERSION /crawl)"
chk "/health status"           "$health_code"  "$(rv HEALTH_STATUS /health)"
chk "/vl status"               "$vl_code"      "$(jq -r '[.findings[]|select(.endpoint=="/vl")|.value][0]' "$REP")"
echo "crosscheck: $((n-bad))/$n facts match"
[ "$bad" -eq 0 ]
