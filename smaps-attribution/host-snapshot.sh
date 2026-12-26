#!/bin/bash
# Read-only snapshot of one process's memory map. Writes nothing on the host:
# everything goes to stdout. /proc/PID/smaps is read once.
# Usage: ssh HOST 'bash -s' < host-snapshot.sh > snapshot.txt
#   CONTAINER (default postfiatd) names the Docker container whose main process is read;
#   set PID instead to read a process directly.
set -u
CONTAINER=${CONTAINER:-postfiatd}
PID=${PID:-$(sudo docker inspect -f '{{.State.Pid}}' "$CONTAINER")}
sec() { printf '#@ %s\n' "$1"; }
sec "meta"
echo "utc_start $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "kernel $(uname -r)"
echo "cores $(nproc)"
echo "page_kb $(( $(getconf PAGESIZE) / 1024 ))"
echo "malloc_env_vars $(sudo cat /proc/$PID/environ | tr '\0' '\n' | grep -c -E '^(MALLOC_[A-Z_]*|GLIBC_TUNABLES|LD_PRELOAD)=')"
sec "status_before"
sudo grep -E '^(Name|VmPeak|VmSize|VmHWM|VmRSS|RssAnon|RssFile|RssShmem|VmData|VmStk|VmExe|VmLib|VmPTE|VmSwap|Threads):' /proc/$PID/status
sec "rollup_before"
sudo cat /proc/$PID/smaps_rollup
S=$(sudo cat /proc/$PID/smaps)
R=$(sudo cat /proc/$PID/smaps_rollup)
T=$(sudo grep -E '^(Name|VmPeak|VmSize|VmHWM|VmRSS|RssAnon|RssFile|RssShmem|VmData|VmStk|VmExe|VmLib|VmPTE|VmSwap|Threads):' /proc/$PID/status)
sec "rollup_after"
printf '%s\n' "$R"
sec "status_after"
printf '%s\n' "$T"
sec "smaps_sha256"
printf '%s\n' "$S" | sha256sum | cut -d' ' -f1
sec "smaps_lines"
printf '%s\n' "$S" | wc -l
sec "utc_end"
date -u +%Y-%m-%dT%H:%M:%SZ
sec "smaps"
printf '%s\n' "$S"
