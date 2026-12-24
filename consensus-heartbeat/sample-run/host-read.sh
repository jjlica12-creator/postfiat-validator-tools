# host-read.sh - the one read of the rotated log, run on the validator host.
# Reads the file once through a pipe, prints its heartbeat lines on standard
# output and the file details, SHA-256 and a few counts on standard error.
# Writes nothing on the host.
set -o pipefail
F=/var/log/postfiatd/debug.log-20261224-000001
sudo docker exec postfiatd ls -l --time-style=+%Y-%m-%dT%H:%M:%SZ "$F" >&2
sudo docker exec postfiatd cat "$F" | tee >(sha256sum >&2) | nice -n 10 awk '
NR==1 {first=$1" "$2}
{last=$1" "$2}
index($0, " NetworkOPs:NFO ConsensusLogger Heartbeat Timer: ") {hb++; print; next}
index($0, "Heartbeat Timer") {odd++}
END {
  printf "lines_total=%d\nheartbeat_lines=%d\nother_lines_naming_the_timer=%d\nfirst_stamp=%s\nlast_stamp=%s\n", NR, hb, odd, first, last > "/dev/stderr"
}'
sleep 1
