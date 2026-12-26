#!/bin/sh
# host-series.sh - take a short series of get_counts answers from a running node, read-only.
#
#   ssh VALIDATOR_HOST sh -s -- 16 60 postfiatd < host-series.sh > series.jsonl
#
# Arguments: number of samples (default 16), seconds between samples (default 60),
# container name (default postfiatd).  Needs sudo for docker and for /proc/PID/status.
# Writes nothing on the host: every line goes to standard output.
#   line 1      {"meta": {...}}       container start time and restart count (docker inspect)
#   then        one line per sample:  UTC time, the node process's memory lines from
#               /proc/PID/status (kB), and the unchanged answer of the admin RPC
#               get_counts with min_count 0 (every counter, also those at zero),
#               with its line ends removed so that one sample is one line.
# The RPC is asked on the container's own localhost admin port; nothing is restarted,
# changed or installed.  The answer holds counts and sizes only, no keys or addresses.
N=${1:-16}; GAP=${2:-60}; C=${3:-postfiatd}
REQ='{"method":"get_counts","params":[{"min_count":0}]}'
PID=$(sudo docker inspect -f '{{.State.Pid}}' "$C") || exit 2
printf '{"meta":{"started_at":"%s","restart_count":%s,"samples":%s,"gap_s":%s}}\n' \
    "$(sudo docker inspect -f '{{.State.StartedAt}}' "$C")" \
    "$(sudo docker inspect -f '{{.RestartCount}}' "$C")" "$N" "$GAP"
i=0
while [ "$i" -lt "$N" ]; do
    i=$((i+1))
    T=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    MEM=$(sudo awk '/^(VmSize|VmHWM|VmRSS|RssAnon|RssFile|VmData|VmSwap|Threads):/ {
              gsub(":", "", $1); printf "%s\"%s\":%s", (n++ ? "," : ""), $1, $2 }' "/proc/$PID/status")
    RESP=$(sudo docker exec "$C" curl -s --max-time 10 localhost:5005 -d "$REQ" | tr -d '\r\n')
    [ -n "$RESP" ] || RESP=null
    printf '{"taken_utc":"%s","process_kB":{%s},"response":%s}\n' "$T" "$MEM" "$RESP"
    if [ "$i" -lt "$N" ]; then sleep "$GAP"; fi
done
