#!/bin/sh
# crosscheck.sh - check incident_timeline.py's numbers without using the tool.
# Reads the journal again with journalctl + jq + grep + awk and compares the
# key timestamps and durations with a result.json made by `build`.
# Read-only. Usage:
#   ./crosscheck.sh RESULT_JSON "SINCE" "UNTIL" [DOCKER_CMD] [CONTAINER]
set -u
RES=${1:?result.json}; SINCE=${2:?since}; UNTIL=${3:?until}
DOCKER=${4:-docker}; NAME=${5:-postfiatd}
TMP=$(mktemp -d) || exit 2
trap 'rm -rf "$TMP"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
fail=0

CID=$($DOCKER inspect --format '{{.Id}}' "$NAME")
journalctl --no-pager -q --utc -o json --since "$SINCE" --until "$UNTIL" > "$TMP/raw.json"
jq -r 'select(.MESSAGE|type=="string")
       | [.__REALTIME_TIMESTAMP, .__MONOTONIC_TIMESTAMP, ._BOOT_ID[0:8], (.SYSLOG_IDENTIFIER // ._COMM // "-"), .MESSAGE]
       | @tsv' "$TMP/raw.json" > "$TMP/all.tsv"
echo "journal entries in the window (wc -l): $(wc -l < "$TMP/raw.json")"
echo "boots in the window (jq, uniq):        $(jq -r '._BOOT_ID[0:8]' "$TMP/raw.json" | uniq | tr '\n' ' ')"

pick() {  # pick NAME first|last IDENT PATTERN -> sets $NAME_rt and $NAME_mono, prints the line
  if [ "$2" = first ]; then sel='head -n 1'; else sel='tail -n 1'; fi
  line=$(awk -F'\t' -v id="$3" '$4==id' "$TMP/all.tsv" | grep -E "$4" | $sel)
  eval "$1_rt=\$(printf '%s' \"\$line\" | cut -f1)"
  eval "$1_mono=\$(printf '%s' \"\$line\" | cut -f2)"
  printf '  %-10s %s\n' "$1" "$(printf '%s' "$line" | cut -f1,3,4,5 | tr '\t' ' ' | sed "s/$CID/<container id>/g" | cut -c1-150)"
}
echo "key lines (microseconds since 1970, boot, identifier, message):"
pick req    first sudo             'COMMAND=.*systemctl reboot'
pick cstop  last  systemd          "^[^	]*	[^	]*	[^	]*	[^	]*	docker-$CID\.scope: Deactivated"
pick jstop  last  systemd-journald 'Journal stopped'
pick kboot  first kernel           'Linux version '
pick net    first systemd          'Reached target network-online\.target'
pick cstart first systemd          "Started docker-$CID\.scope"
pick step   first chronyd          'System clock was stepped by'
STEP_TEXT=$(awk -F'\t' '$4=="chronyd"' "$TMP/all.tsv" | grep -m1 -oE 'stepped by [-0-9.]+' | awk '{print $3}')

secs() { awk -v a="$1" -v b="$2" 'BEGIN{ if (a=="" || b=="") print "missing"; else printf "%.3f", (b-a)/1e6 }'; }
cmp() {   # cmp LABEL INDEPENDENT_VALUE JQ_PATH
  tool=$(jq -r "$3 | if . == null then \"null\" else (. * 1000 | round / 1000 | tostring) end" "$RES")
  mine=$(awk -v v="$2" 'BEGIN{ if (v=="missing") print v; else printf "%s", sprintf("%.3f", v)+0 }')   # both sides rounded to 1 ms
  if [ "$mine" = "$tool" ]; then r=MATCH; else r=DIFF; fail=1; fi
  printf '  %-42s independent=%-10s tool=%-10s %s\n' "$1" "$mine" "$tool" "$r"
}
echo "durations (seconds):"
cmp "host_down (jstop -> kboot)"            "$(secs "$jstop_rt" "$kboot_rt")"   '.reboots[0].host_down.value_s'
cmp "container_not_running (cstop->cstart)" "$(secs "$cstop_rt" "$cstart_rt")"  '.reboots[0].container_not_running.value_s'
cmp "shutdown_duration (req -> jstop)"      "$(secs "$req_rt" "$jstop_rt")"     '.reboots[0].shutdown_duration.value_s'
cmp "request_to_container_stop"             "$(secs "$req_rt" "$cstop_rt")"     '.reboots[0].request_to_container_stop.value_s'
cmp "boot_to_network_online (monotonic)"    "$(secs "$kboot_mono" "$net_mono")" '.reboots[0].boot_to_network_online.value_s'
cmp "boot_to_container_start (monotonic)"   "$(secs "$kboot_mono" "$cstart_mono")" '.reboots[0].boot_to_container_start.value_s'
cmp "clock step (chronyd's own log text)"   "${STEP_TEXT:-missing}"             '.reboots[0].clock_step_total_s'
cmp "host_down clock-corrected (+ step)"    "$(awk -v a="$jstop_rt" -v b="$kboot_rt" -v s="${STEP_TEXT:-0}" 'BEGIN{printf "%.3f", (b-a)/1e6+s}')" '.reboots[0].host_down.clock_corrected_s'
cmp "journal entries read"                  "$(wc -l < "$TMP/raw.json" | tr -d ' ')" '.summary.journal_entries_read'

echo "docker's own record now:"
$DOCKER inspect --format '  StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}}' "$NAME"
echo "  tool: $(jq -c '.container_now | {started_at, restart_count, status, matches_last_start_in_window}' "$RES")"
echo "boot list (journalctl --list-boots, last 3):"
journalctl --list-boots --no-pager | tail -n 3 | sed 's/^/  /'
if [ "$fail" = 0 ]; then echo "crosscheck: all values MATCH"; else echo "crosscheck: at least one DIFF"; fi
exit $fail
