#!/bin/sh
# crosscheck.sh SNAPSHOT [NODE_LOG] - recount five figures of a snapshot with awk only,
# then compare them with what cronaudit.py analyze prints. Shares no code with the tool.
# "jobs" counts job lines, including lines cron cannot parse.
# Cron's own rules are applied again here: /etc/crontab and /etc/cron.d files with a
# plain name, owned by root, not writable by group or other.
set -eu
SNAP=$1
LOG=${2:-/var/log/postfiatd/debug.log}
HERE=$(cd "$(dirname "$0")" && pwd)
A=$(awk -v log_path="$LOG" '
function base(p,  n, a) { n = split(p, a, "/"); return a[n] }
$1 == "X" { mode[$2] = $4; uid[$2] = $5; kind[$2] = $3; size[$2] = $6
  n = split($2, parts, "/"); d = substr($2, 1, length($2) - length(parts[n]) - 1)
  if (indir != "" && d == indir) entries[indir] = entries[indir] " " $2 }
$1 == "D" { indir = ($3 == "-") ? "" : $2 }
$1 == "E" || $1 == "F" || $1 == "B" || $1 == "C" { indir = "" }
$1 == "C" && ($5 == "cron" || $5 == "crond") { crons++ }
$1 == "F" { file = $2; left = $3; next }
left > 0 && substr($0, 1, 1) == "|" { left--
  line = substr($0, 3); sub(/^[ \t]+/, "", line)
  if (line == "" || substr(line, 1, 1) == "#") next
  if (line ~ /^[A-Za-z_][A-Za-z0-9_]*[ \t]*=/) next
  if (file == "/etc/crontab") jobs++
  else if (file ~ /^\/etc\/cron\.d\//) cand[file]++
  next }
END {
  for (f in cand) { b = base(f); m = mode[f]
    if (b ~ /^[A-Za-z0-9_-]+$/ && uid[f] == 0 && substr(m, 3, 1) !~ /[2367]/ && substr(m, 4, 1) !~ /[2367]/) jobs += cand[f] }
  n = split("/etc/cron.hourly /etc/cron.daily /etc/cron.weekly /etc/cron.monthly", dirs, " ")
  for (i = 1; i <= n; i++) { m = split(entries[dirs[i]], e, " ")
    for (k = 1; k <= m; k++) { b = base(e[k]); md = mode[e[k]]
      if (b ~ /^[A-Za-z0-9_-]+$/ && kind[e[k]] == "f" && (substr(md, 2, 1) ~ /[1357]/ || substr(md, 3, 1) ~ /[1357]/ || substr(md, 4, 1) ~ /[1357]/)) runnable++ } }
  for (p in size) { if (index(p, log_path) == 1 && kind[p] != "-") { bytes += size[p]
      if (p != log_path && substr(p, length(log_path) + 1, 1) ~ /[-.]/) copies++ } }
  printf "jobs=%d runnable=%d crons=%d copies=%d bytes=%d\n", jobs, runnable, crons, copies, bytes }' "$SNAP")
OUT=$(python3 "$HERE/cronaudit.py" analyze "$SNAP" --node-log "$LOG" || true)
T=$(printf '%s\n' "$OUT" | awk '
/^(OK|FAIL|UNKNOWN) +crontab-parse/ { for (i = 1; i <= NF; i++) if ($i == "job") jobs = $(i - 1) }
/^J[0-9]+  / { njobs++ }
/^FAIL +crontab-parse/ { njobs += $3 }
/^    runs \// { runnable++ }
/cron daemon process\(es\)/ { crons = $3 }
/^rotated copies of the node log:/ { copies = $NF }
/bytes held by the live log/ { bytes = $NF }
END { printf "jobs=%d runnable=%d crons=%d copies=%d bytes=%d\n", njobs, runnable, crons, copies, bytes }')
echo "awk : $A"
echo "tool: $T"
if [ "$A" = "$T" ]; then echo "crosscheck: MATCH"; else echo "crosscheck: DIFFER"; exit 1; fi
