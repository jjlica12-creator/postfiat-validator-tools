# Independent recount of the main figures of a cpu-wait collect.txt.
# Shares no code with cpuwait.py. Use: awk -f recount.awk collect.txt
# Prints "figure value" lines; compare.sh sets them beside the tool's output.
function secs(a, b,   sa, sb, na, nb) { # (b - a) in seconds for two nanosecond stamps, split so awk stays exact
  sa = substr(a, 1, length(a) - 9) + 0; na = substr(a, length(a) - 8) + 0
  sb = substr(b, 1, length(b) - 9) + 0; nb = substr(b, length(b) - 8) + 0
  return (sb - sa) + (nb - na) / 1e9
}
function val(word,   a) { split(word, a, "="); return a[2] }
function show(name, v, fmt) { if (v == "n/a") printf "%s n/a\n", name; else printf "%s " fmt "\n", name, v }
$1 == "@begin" { for (i = 2; i <= NF; i++) if ($i ~ /^clk_tck=/) tck = val($i) }
$1 == "@sample" { n++; stamp[n] = val($3) }
$1 == "p" { pt[n] = $2 + $3 }
$1 == "led" { led[n] = $2 }
$1 == "gone" { gone++ }
$1 == "cg" && $2 != "missing" { for (i = 2; i <= NF; i++) { split($i, a, "="); cg[n, a[1]] = a[2] }; hascg[n] = 1 }
$1 == "psi" && $3 != "missing" { psi[n, $2, "some"] = val($3); psi[n, $2, "full"] = val($4); haspsi[n, $2] = 1 }
$1 == "hst" && $2 != "missing" { tot[n] = 0; for (i = 2; i <= NF; i++) { split($i, a, "="); tot[n] += a[2]; hst[n, a[1]] = a[2] }; hashst[n] = 1 }
$1 == "t" {
  k = $2 "/" $3
  if (!(k in firstseen)) { firstseen[k] = n; order[++nk] = k; for (i = 6; i <= 10; i++) f[k, i] = $i }
  lastseen[k] = n
  for (i = 6; i <= 10; i++) l[k, i] = $i
  if (n > 1) { # per interval: a thread counts when it was in the sample before, or is new
    if (seenat[k] == n - 1) { iw[n] += $7 - pw[k]; ir[n] += $6 - pr[k] }
    else if (firstseen[k] == n) { iw[n] += $7; ir[n] += $6 }
  }
  seenat[k] = n; pr[k] = $6; pw[k] = $7
}
END {
  el = secs(stamp[1], stamp[n])
  for (j = 1; j <= nk; j++) {
    k = order[j]
    for (i = 6; i <= 10; i++) { d[i] = l[k, i] - (firstseen[k] == 1 ? f[k, i] : 0); sum[i] += d[i] }
    w[k] = d[7]; r[k] = d[6]
    if (d[7] * 100 >= 0.1 * el * 1e9 && d[7] * 100 >= 20 * (d[6] + d[7])) waiting++
  }
  printf "samples %d\n", n
  printf "elapsed_s %.3f\n", el
  printf "ledgers %d\n", led[n] - led[1]
  printf "process_ticks %d\n", pt[n] - pt[1]
  printf "run_s %.3f\n", sum[6] / 1e9
  printf "wait_s %.3f\n", sum[7] / 1e9
  printf "wait_pct %.2f\n", 100 * sum[7] / (sum[6] + sum[7])
  printf "window_pct %.3f\n", 100 * sum[7] / 1e9 / el
  printf "slices %d\n", sum[8]
  printf "wait_us_per_slice %.1f\n", sum[7] / 1000 / sum[8]
  printf "vol %d\n", sum[9]
  printf "invol %d\n", sum[10]
  printf "invol_pct %.2f\n", 100 * sum[10] / (sum[9] + sum[10])
  printf "threads_waiting %d\n", waiting
  printf "gone_lines %d\n", gone
  if (hascg[1] && hascg[n]) {
    printf "throttle.periods %d\n", cg[n, "nr_periods"] - cg[1, "nr_periods"]
    printf "throttle.throttled %d\n", cg[n, "nr_throttled"] - cg[1, "nr_throttled"]
    printf "throttle.throttled_s %.3f\n", (cg[n, "throttled_usec"] - cg[1, "throttled_usec"]) / 1e6
    cgs = (cg[n, "usage_usec"] - cg[1, "usage_usec"]) / 1e6
    printf "cgroup_s %.3f\n", cgs
    printf "other_s %.3f\n", cgs - (pt[n] - pt[1]) / tck
  }
  if (haspsi[1, "cgroup"] && haspsi[n, "cgroup"]) {
    printf "cgroup.some_s %.3f\n", (psi[n, "cgroup", "some"] - psi[1, "cgroup", "some"]) / 1e6
    printf "cgroup.some_pct %.2f\n", (psi[n, "cgroup", "some"] - psi[1, "cgroup", "some"]) / 1e4 / el
    printf "cgroup.full_s %.3f\n", (psi[n, "cgroup", "full"] - psi[1, "cgroup", "full"]) / 1e6
  }
  if (haspsi[1, "host"] && haspsi[n, "host"]) {
    printf "host.some_s %.3f\n", (psi[n, "host", "some"] - psi[1, "host", "some"]) / 1e6
    printf "host.some_pct %.2f\n", (psi[n, "host", "some"] - psi[1, "host", "some"]) / 1e4 / el
  }
  if (hashst[1] && hashst[n] && tot[n] > tot[1]) {
    printf "steal_pct %.2f\n", 100 * (hst[n, "steal"] - hst[1, "steal"]) / (tot[n] - tot[1])
    printf "busy_pct %.2f\n", 100 * (1 - (hst[n, "idle"] + hst[n, "iowait"] - hst[1, "idle"] - hst[1, "iowait"]) / (tot[n] - tot[1]))
  }
  for (i = 2; i <= n; i++) printf "interval.%d %.3f\n", i - 1, iw[i] / 1e9
  for (j = 1; j <= nk; j++) { k = order[j]; printf "thread.wait %s %.3f\n", k, w[k] / 1e9 }
  for (j = 1; j <= nk; j++) { k = order[j]; printf "thread.run %s %.3f\n", k, r[k] / 1e9 }
}
