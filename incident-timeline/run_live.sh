#!/bin/sh
# run_live.sh - one read-only run with every command echoed, for a transcript.
# Usage: ./run_live.sh "SINCE" "UNTIL" OUTDIR [DOCKER_CMD] [CONTAINER] [MONITOR_REGEX]
set -u
SINCE=${1:?since}; UNTIL=${2:?until}; OUT=${3:?outdir}
DOCKER=${4:-docker}; NAME=${5:-postfiatd}; MON=${6:-'(healthcheck|autoheal|monitor|watchdog)'}
HERE=$(cd "$(dirname "$0")" && pwd)
state() { $DOCKER inspect --format 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}}' "$NAME"; }
say() { printf '\n$ %s\n' "$*"; }
say "date -u"; date -u +%Y-%m-%dT%H:%M:%SZ
say "python3 --version"; python3 --version
say "sha256sum incident_timeline.py"; (cd "$HERE" && sha256sum incident_timeline.py)
say "$DOCKER inspect (before)"; BEFORE=$(state); echo "$BEFORE"
say "incident_timeline.py collect --since \"$SINCE\" --until \"$UNTIL\" --container $NAME --docker-cmd \"$DOCKER\" --out $OUT/snapshot"
python3 "$HERE/incident_timeline.py" collect --since "$SINCE" --until "$UNTIL" --container "$NAME" \
  --docker-cmd "$DOCKER" --monitor-regex "$MON" --out "$OUT/snapshot"; echo "exit=$?"
say "incident_timeline.py build $OUT/snapshot --json-out $OUT/result.json --text-out $OUT/timeline.txt"
python3 "$HERE/incident_timeline.py" build "$OUT/snapshot" --json-out "$OUT/result.json" --text-out "$OUT/timeline.txt"; echo "exit=$?"
say "sha256sum (snapshot and results)"; (cd "$OUT" && sha256sum snapshot/* result.json timeline.txt)
say "$DOCKER inspect (after)"; AFTER=$(state); echo "$AFTER"
if [ "$BEFORE" = "$AFTER" ]; then echo "container state unchanged by this run: YES"; else echo "container state unchanged by this run: NO"; fi
say "date -u"; date -u +%Y-%m-%dT%H:%M:%SZ
