#!/bin/sh
# run_live.sh - one read-only run on a validator host, with proof that the
# container was not touched. Usage: run_live.sh [CONTAINER] [BASELINE_PCT]
# CONTAINER defaults to postfiatd. BASELINE_PCT is passed as --baseline-pct.
# Writes ./run/snapshot (sadf text), ./run/out (report) and ./run/transcript.txt
set -u
C="${1:-postfiatd}"
B="${2:-}"
D="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$D/run"
state() { sudo docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}} status={{.State.Status}}' "$C" 2>&1; }
{
    echo "== start $(date -u '+%Y-%m-%d %H:%M:%S') UTC"
    echo "== python $(python3 --version 2>&1); $(sadf -V 2>&1 | head -n 1); jq $(jq --version 2>&1)"
    echo "== container before: $(state)"
    echo "== sha256 of the scripts"; (cd "$D" && sha256sum perf_latency_report.py selftest.py mutants.py collect.sh crosscheck.sh)
    echo "== selftest"; python3 "$D/selftest.py" -q; echo "selftest exit=$?"
    echo "== mutants"; python3 "$D/mutants.py" | tail -n 1
    echo "== collect"; sh "$D/collect.sh" "$D/run/snapshot"; echo "collect exit=$?"
    cat "$D/run/snapshot/meta.txt"; wc -l "$D/run/snapshot/"*.csv
    echo "== audit"; python3 "$D/perf_latency_report.py" audit "$D/run/snapshot" --out "$D/run/out" ${B:+--baseline-pct "$B"}; echo "audit exit=$?"
    echo "== crosscheck (awk on the raw sadf text vs jq on result.json)"; sh "$D/crosscheck.sh" "$D/run/snapshot" "$D/run/out"; echo "crosscheck exit=$?"
    echo "== sha256 of the outputs"; (cd "$D/run" && sha256sum snapshot/cpu.csv snapshot/queue.csv snapshot/disk.csv out/result.json out/result.txt out/intervals.csv)
    echo "== container after: $(state)"
    echo "== end $(date -u '+%Y-%m-%d %H:%M:%S') UTC"
} 2>&1 | tee "$D/run/transcript.txt"
