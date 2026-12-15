#!/usr/bin/env bash
# Independent cross-check of memtrend.py with jq + awk only (no Python).
# Recomputes consumed memory, restart segments, hourly means, the least-squares
# slope, R2 and both projections from samples.csv + snapshot.json, and compares
# them with hourly.csv and result.json written by `memtrend.py analyze`.
# usage: crosscheck.sh DIR [reset_drop_kb] [bucket_s]      exit 0 = all MATCH
set -u
D=${1:?usage: crosscheck.sh DIR [reset_drop_kb] [bucket_s]}
DROP=${2:-307200}
BUCKET=${3:-3600}
MT=$(jq -r '.meminfo.MemTotal' "$D/snapshot.json")
ST=$(jq -r '.meminfo.SwapTotal' "$D/snapshot.json")
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
awk -F, -v mt="$MT" -v drop="$DROP" -v b="$BUCKET" '
NR==1 { next }
{ c = mt - $2 + $3
  if (seen && prev - c >= drop) seg++
  prev = c; seen = 1
  k = seg "," int($1 / b)
  if (!(k in n)) { order[++m] = k; sg[k] = seg }
  n[k]++; st[k] += $1; sc[k] += c }
END { print "segment,epoch,consumed_kb,n"
      for (i = 1; i <= m; i++) { k = order[i]
        printf "%d,%d,%d,%d\n", sg[k], int(st[k]/n[k] + 0.5), int(sc[k]/n[k] + 0.5), n[k] } }
' "$D/samples.csv" > "$TMP/hourly.awk.csv"
rc=0
if cmp -s "$TMP/hourly.awk.csv" "$D/hourly.csv"; then
  echo "MATCH    hourly rows: $(($(wc -l < "$D/hourly.csv") - 1)) rows identical (awk vs memtrend)"
else
  echo "MISMATCH hourly rows differ:"; diff "$TMP/hourly.awk.csv" "$D/hourly.csv" | head -n 6; rc=1
fi
awk -F, -v mt="$MT" -v st="$ST" '
NR==1 { next }
{ seg[NR] = $1; t[NR] = $2; y[NR] = $3; last = $1; rows = NR }
END { for (i = 2; i <= rows; i++) if (seg[i] == last) { if (!n) t0 = t[i]; n++; x[n] = (t[i] - t0) / 86400; v[n] = y[i] }
      for (i = 1; i <= n; i++) { mx += x[i]; my += v[i] }
      mx /= n; my /= n
      for (i = 1; i <= n; i++) { sxx += (x[i]-mx)^2; sxy += (x[i]-mx)*(v[i]-my); syy += (v[i]-my)^2 }
      slope = sxy / sxx; icpt = my - slope * mx
      for (i = 1; i <= n; i++) sse += (v[i] - (icpt + slope * x[i]))^2
      level = icpt + slope * x[n]
      dram = (mt - level) / slope; if (dram < 0) dram = 0
      dall = (mt + st - level) / slope; if (dall < 0) dall = 0
      printf "points %d\nslope_kb_per_day %.9f\nr2 %.12f\nlevel_kb %.6f\ndays_ram %.9f\ndays_ram_swap %.9f\n", n, slope, 1 - sse/syy, level, dram, dall }
' "$TMP/hourly.awk.csv" > "$TMP/fit.txt"
echo "awk fit:"; sed 's/^/  /' "$TMP/fit.txt"
cmpval() { # name awk_value result.json_path
  a=$(awk -v k="$1" '$1==k {print $2}' "$TMP/fit.txt")
  p=$(jq -r "$2 // \"null\"" "$D/result.json")
  if [ "$p" = "null" ]; then echo "SKIP     $1: not in result.json (status $(jq -r .status "$D/result.json"))"; return; fi
  if awk -v a="$a" -v p="$p" 'BEGIN { d = a - p; if (d < 0) d = -d; s = (p < 0 ? -p : p); exit !(d <= 1e-6 * (s > 1 ? s : 1)) }'; then
    echo "MATCH    $1: awk $a | memtrend $p"
  else
    echo "MISMATCH $1: awk $a | memtrend $p"; rc=1
  fi
}
cmpval points '.segments.points'
cmpval slope_kb_per_day '.fit.slope_kb_per_day'
cmpval r2 '.fit.r2'
cmpval level_kb '.fit.fitted_level_now_kb'
cmpval days_ram '.projection.days_to_ram_exhausted'
cmpval days_ram_swap '.projection.days_to_ram_plus_swap_exhausted'
echo "crosscheck rc=$rc"
exit $rc
