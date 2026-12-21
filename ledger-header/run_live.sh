#!/bin/bash
# Read-only live run on a validator host. Reads the complete_ledgers range once,
# then asks the node's admin RPC (inside the container) for the header of every
# ledger in the newest range with the read-only `ledger` method, checks them with
# ledgerhdr.py and cross-checks the figures with jq, the shell and openssl.
# Nothing in the container or its configuration is changed.
# Usage: run_live.sh [container] [rpc port inside the container] [log path inside the container]
# Needs: docker, python3, jq, xxd, openssl. The run folder holds ledger headers
# only (public ledger data); no key, address or host detail is read or saved.
CONTAINER="${1:-postfiatd}"
PORT="${2:-5005}"
LOGPATH="${3:-/var/log/postfiatd/debug.log}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$RUN" || exit 4
cd "$RUN" || exit 4
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
state() {
  sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}} Image={{.Image}}' "$CONTAINER"
  printf 'settings_sha256=%s\n' "$(sudo docker inspect "$CONTAINER" | jq -S -c '.[0] | {Config, HostConfig, Mounts: (.Mounts | sort_by(.Destination))}' | sha256sum | cut -d' ' -f1)"
}
rpc() { sudo docker exec "$CONTAINER" curl -s "localhost:$PORT" -d "$1"; }

echo "== start"; run date -u
LOG_D=$(date -u +%Y-%b-%d); LOG_T=$(date -u +%H:%M:%S)
echo "== tool files"; (cd "$HERE" && run sha256sum ledgerhdr.py fields.json run_live.sh)
echo "== container state before (settings_sha256 is a hash of the container's Config, HostConfig and Mounts sorted by path; the settings themselves are not printed)"
printf '%s\n' "\$ sudo docker inspect $CONTAINER | jq -S -c '.[0] | {Config, HostConfig, Mounts: (.Mounts | sort_by(.Destination))}' | sha256sum"
state | tee state_before.txt
echo "== range the node reports (only this one field of server_info is read)"
printf '%s\n' "\$ sudo docker exec $CONTAINER curl -s localhost:$PORT -d '{\"method\":\"server_info\"}' | jq -r .result.info.complete_ledgers"
RANGE=$(rpc '{"method":"server_info"}' | jq -r .result.info.complete_ledgers)
echo "$RANGE"
LAST_RANGE="${RANGE##*,}"
A="${LAST_RANGE%-*}"; B="${LAST_RANGE#*-}"
case "$A$B" in ''|*[!0-9]*) echo "cannot read a ledger range from: $RANGE"; exit 4;; esac
echo "newest range: $A to $B ($((B - A + 1)) ledgers)"
echo "== read every header in that range (one docker exec, one 'ledger' call per ledger, headers only)"
printf '%s\n' "\$ sudo docker exec $CONTAINER sh -c 'i=$A; while [ \$i -le $B ]; do curl -s localhost:$PORT -d \"{\\\"method\\\":\\\"ledger\\\",\\\"params\\\":[{\\\"ledger_index\\\":\$i}]}\"; echo; i=\$((i+1)); done' > raw_headers.jsonl"
T0=$(date +%s)
{ echo "# range $A $B"; sudo docker exec "$CONTAINER" sh -c "i=$A; while [ \$i -le $B ]; do curl -s localhost:$PORT -d \"{\\\"method\\\":\\\"ledger\\\",\\\"params\\\":[{\\\"ledger_index\\\":\$i}]}\"; echo; i=\$((i+1)); done"; } > raw_headers.jsonl
echo "exit=$? seconds=$(( $(date +%s) - T0 ))"
run wc -l raw_headers.jsonl
echo "== check"
printf '%s\n' '$ python3 ledgerhdr.py check raw_headers.jsonl --json result.json > report.txt; cat report.txt'
python3 "$HERE/ledgerhdr.py" check raw_headers.jsonl --json result.json > report.txt; RC=$?
cat report.txt; echo "exit=$RC"
printf '%s\n' '$ python3 ledgerhdr.py extract raw_headers.jsonl > headers.jsonl'
python3 "$HERE/ledgerhdr.py" extract raw_headers.jsonl > headers.jsonl; echo "exit=$?"
printf '%s\n' '$ python3 ledgerhdr.py check headers.jsonl | tail -n 1   (the extracted file must give the same verdict)'
python3 "$HERE/ledgerhdr.py" check headers.jsonl | tail -n 1

echo "== ledgers inside the reported range that the node did not serve"
NOTSERVED=$(grep -c '"status":"error"' raw_headers.jsonl)
echo "not served: $NOTSERVED"
if [ "$NOTSERVED" -gt 0 ]; then
  grep '"status":"error"' raw_headers.jsonl | jq -r '[.result.request.ledger_index, .result.error] | @tsv' | head -n 12
  FIRST_OK=$(grep -m1 '"status":"success"' raw_headers.jsonl)
  PH=$(printf '%s' "$FIRST_OK" | jq -r .result.ledger.parent_hash)
  FS=$(printf '%s' "$FIRST_OK" | jq -r .result.ledger.ledger_index)
  echo "probe 1: ask for ledger $((FS - 1)) by its hash (the parent_hash of ledger $FS, the first one served)"
  printf '%s\n' "\$ ... -d '{\"method\":\"ledger\",\"params\":[{\"ledger_hash\":\"$PH\"}]}' | jq -c '.result | {status, error, ledger_index, validated}'"
  rpc "{\"method\":\"ledger\",\"params\":[{\"ledger_hash\":\"$PH\"}]}" > probe_by_hash.json
  jq -c '.result | {status, error, ledger_index, validated}' probe_by_hash.json
  echo "probe 2: ask again for ledger $A, the start of the range, by number"
  rpc "{\"method\":\"ledger\",\"params\":[{\"ledger_index\":$A}]}" | jq -c '.result | {status, error}'
  echo "probe 3: the range the node reports now"
  rpc '{"method":"server_info"}' | jq -r .result.info.complete_ledgers
fi

echo "== lines about missing ledger data that the node logged since this run started ($LOG_D $LOG_T UTC)"
printf '%s\n' "\$ sudo docker exec $CONTAINER grep -E 'NodeFamily:ERR Missing node|have state data root' $LOGPATH | awk -v d=$LOG_D -v t=$LOG_T '\$1 == d && \$2 >= t' | wc -l"
sudo docker exec "$CONTAINER" grep -E 'NodeFamily:ERR Missing node|have state data root' "$LOGPATH" | awk -v d="$LOG_D" -v t="$LOG_T" '$1 == d && $2 >= t' > log_missing.txt
LOGMISS=$(wc -l < log_missing.txt | tr -d ' ')
echo "$LOGMISS"; head -n 3 log_missing.txt | cut -c1-140

echo "== cross-check (computed from raw_headers.jsonl with grep, jq, the shell and openssl, not by the tool)"
MISM=0
xc() { # name, value computed independently, jq path into a result file, result file
  local name="$1" indep="$2" path="$3" file="${4:-result.json}" tool v
  tool=$(jq -r "$path" "$file")
  if [ "$indep" = "$tool" ]; then v=MATCH; else v=MISMATCH; MISM=$((MISM+1)); fi
  echo "$name: independent=$indep tool=$tool $v"; }
OKL() { grep '"status":"success"' raw_headers.jsonl | jq -c .result.ledger; }
show() { printf '%s\n' "\$ $1"; }
show "grep -c '\"status\":\"success\"' raw_headers.jsonl"
xc headers "$(grep -c '"status":"success"' raw_headers.jsonl)" '.figures.headers'
show "grep -c '\"error\":\"lgrNotFound\"' raw_headers.jsonl"
xc not_served "$(grep -c '"error":"lgrNotFound"' raw_headers.jsonl)" '.figures.unavailable'
Q1='select(.close_time % .close_time_resolution == 0 and .close_time > .parent_close_time)'
Q2='select(.close_time == .parent_close_time + 1 and .close_time % .close_time_resolution != 0)'
show "... | jq -c '$Q1' | wc -l"
xc on_grid "$(OKL | jq -c "$Q1" | wc -l | tr -d ' ')" '.figures.classes.on_grid'
show "... | jq -c '$Q2' | wc -l"
xc parent_plus_1 "$(OKL | jq -c "$Q2" | wc -l | tr -d ' ')" '.figures.classes.parent_plus_1'
show "... | jq -c 'select(.close_flags != 0)' | wc -l"
xc close_flags_not_zero "$(OKL | jq -c 'select(.close_flags != 0)' | wc -l | tr -d ' ')" '.figures.classes.no_agreement'
show "... | jq -r .close_time_resolution | grep -c '^10\$'"
xc resolution_10 "$(OKL | jq -r .close_time_resolution | grep -c '^10$')" '.figures.resolutions["10"]'
show "... | jq -r .transaction_hash | grep -c -v '^0*\$'"
xc with_transactions "$(OKL | jq -r .transaction_hash | grep -c -v '^0*$')" '.figures.ledgers_with_transactions'
C1=$(OKL | head -n 1 | jq -r .total_coins); C2=$(OKL | tail -n 1 | jq -r .total_coins)
show "echo \$(( $C1 - $C2 ))   (total_coins of the first header minus the last, 64-bit shell arithmetic)"
xc drops_burned "$(( C1 - C2 ))" '.figures.drops_burned'
show "... | jq -r .total_coins | uniq | wc -l   (distinct runs of total_coins, minus 1)"
xc coins_fell "$(( $(OKL | jq -r .total_coins | uniq | wc -l) - 1 ))" '.figures.ledgers_where_coins_fell'
T1=$(OKL | head -n 1 | jq -r .close_time); T2=$(OKL | tail -n 1 | jq -r .close_time)
show "echo \$(( $T2 - $T1 ))   (close_time of the last header minus the first)"
xc span_s "$(( T2 - T1 ))" '.figures.close_time_span_s'
show "... | jq -s '[range(1; length) as \$i | select(.[\$i].parent_hash != .[\$i-1].ledger_hash)] | length'"
xc broken_links "$(OKL | jq -s '[range(1; length) as $i | select(.[$i].parent_hash != .[$i-1].ledger_hash)] | length')" '.rules.parent_hash.failed'
show "... | jq -s '[range(1; length) as \$i | select(.[\$i].parent_close_time != .[\$i-1].close_time)] | length'"
xc broken_time_links "$(OKL | jq -s '[range(1; length) as $i | select(.[$i].parent_close_time != .[$i-1].close_time)] | length')" '.rules.parent_close_time.failed'
show "date -u -d @\$(( $T2 + 946684800 )) +%Y-%m-%dT%H:%M:%SZ   (close_time of the last header as a date, against the node's own text)"
D1=$(date -u -d "@$(( T2 + 946684800 ))" +%Y-%m-%dT%H:%M:%SZ); D2=$(OKL | tail -n 1 | jq -r .close_time_iso)
if [ "$D1" = "$D2" ]; then echo "last_close_time_iso: independent=$D1 node=$D2 MATCH"; else echo "last_close_time_iso: independent=$D1 node=$D2 MISMATCH"; MISM=$((MISM+1)); fi

echo "== every ledger hash again with printf, xxd and openssl (no Python)"
show "for each header: printf '4C575200%08X%016X%s%s%s%08X%08X%02X%02X' index coins parent_hash transaction_hash account_hash parent_close_time close_time resolution flags | xxd -r -p | openssl dgst -sha512 -binary | xxd -p -c 64 | head -c 64"
osl() { printf '4C575200%08X%016X%s%s%s%08X%08X%02X%02X' "$1" "$2" "$3" "$4" "$5" "$6" "$7" "$8" "$9" | xxd -r -p | openssl dgst -sha512 -binary | xxd -p -c 64 | head -c 64 | tr a-f A-F; }
HOK=0; HBAD=0; : > openssl_hashes.txt
while read -r seq coins ph th ah pct ct res fl lh; do
  got=$(osl "$seq" "$coins" "$ph" "$th" "$ah" "$pct" "$ct" "$res" "$fl")
  if [ "$got" = "$lh" ]; then HOK=$((HOK+1)); else HBAD=$((HBAD+1)); fi
  echo "$seq $got" >> openssl_hashes.txt
done < <(OKL | jq -r '[.ledger_index, .total_coins, .parent_hash, .transaction_hash, .account_hash, .parent_close_time, .close_time, .close_time_resolution, .close_flags, .ledger_hash] | join(" ")')
echo "openssl: $HOK hashes equal the node's ledger_hash, $HBAD differ"
xc hashes_matching "$HOK" '.rules.hash.checked - .rules.hash.failed'
show "python3 ledgerhdr.py hash raw_headers.jsonl | cut -d' ' -f1,2 | cmp - openssl_hashes.txt   (the tool's hashes against openssl's, line by line)"
python3 "$HERE/ledgerhdr.py" hash raw_headers.jsonl | cut -d' ' -f1,2 | cmp - openssl_hashes.txt; CMP=$?; echo "exit=$CMP"
[ "$CMP" = 0 ] || MISM=$((MISM+1))
echo "cross-check mismatches=$MISM"

echo "== controls: a changed figure and a changed header must be reported"
jq '.figures.classes.on_grid += 1' result.json > tampered.json
SAVE=$MISM; MISM=0
xc on_grid "$(OKL | jq -c "$Q1" | wc -l | tr -d ' ')" '.figures.classes.on_grid' tampered.json
CTRL=$MISM; MISM=$SAVE; rm -f tampered.json
read -r seq coins ph th ah pct ct res fl lh < <(OKL | head -n 1 | jq -r '[.ledger_index, .total_coins, .parent_hash, .transaction_hash, .account_hash, .parent_close_time, .close_time, .close_time_resolution, .close_flags, .ledger_hash] | join(" ")')
if [ "$(osl "$seq" "$((coins + 1))" "$ph" "$th" "$ah" "$pct" "$ct" "$res" "$fl")" != "$lh" ]; then CTRL=$((CTRL+1)); echo "openssl hash of ledger $seq with one more drop: differs from the node's ledger_hash (as it must)"; else echo "openssl control did NOT differ"; fi
echo "control findings=$CTRL (expected 2)"

echo "== keys, addresses and IP addresses in the output files (count of matching lines per file)"
PAT='\bn[1-9A-HJ-NP-Za-km-z]{40,}|\br[1-9A-HJ-NP-Za-km-z]{24,34}\b|[0-9]{1,3}(\.[0-9]{1,3}){3}'
show "grep -c -E '$PAT' raw_headers.jsonl headers.jsonl report.txt result.json openssl_hashes.txt"
grep -c -E "$PAT" raw_headers.jsonl headers.jsonl report.txt result.json openssl_hashes.txt
echo "== container state after"; state | tee state_after.txt
run cmp state_before.txt state_after.txt
SAME=$?
echo "== output files"; run sha256sum headers.jsonl report.txt result.json openssl_hashes.txt
echo "== end"; run date -u
echo "SUMMARY check_exit=$RC crosscheck_mismatches=$MISM control_findings=$CTRL state_unchanged=$([ $SAME = 0 ] && echo yes || echo NO) not_served=$NOTSERVED log_missing_lines=$LOGMISS run_dir=$(basename "$RUN")"
