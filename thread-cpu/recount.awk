# Independent recount of the main figures of a thread-cpu collect.txt.
# Shares no code with threadcpu.py. Use: awk -f recount.awk collect.txt
# Prints "figure value" lines; compare.sh sets them beside the tool's output.
function secs(a, b,   sa, sb, na, nb) { # (b - a) in seconds for two nanosecond stamps, split so awk stays exact
  sa = substr(a, 1, length(a) - 9) + 0; na = substr(a, length(a) - 8) + 0
  sb = substr(b, 1, length(b) - 9) + 0; nb = substr(b, length(b) - 8) + 0
  return (sb - sa) + (nb - na) / 1e9
}
$1 == "@begin" { for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == "clk_tck") tck = a[2] } }
$1 == "@sample" { n++; split($3, a, "="); stamp[n] = a[2]; live[n] = 0 }
$1 == "p" { pu[n] = $2; ps[n] = $3 }
$1 == "led" { led[n] = $2 }
$1 == "gone" { gone++ }
$1 == "t" {
  k = $2 "/" $3
  if (!(k in firstseen)) { firstseen[k] = n; order[++nk] = k; for (i = 4; i <= 10; i++) f[k, i] = $i }
  lastseen[k] = n; live[n]++
  for (i = 4; i <= 10; i++) l[k, i] = $i
}
END {
  for (j = 1; j <= nk; j++) {
    k = order[j]
    for (i = 4; i <= 10; i++) { d[i] = l[k, i] - (firstseen[k] == 1 ? f[k, i] : 0); sum[i] += d[i] }
    if (firstseen[k] == 1 && lastseen[k] == n) persistent++
    else if (firstseen[k] == 1) exited++
    else if (lastseen[k] == n) born++
    else transient++
    cpu[k] = d[4] + d[5]
  }
  for (i = 1; i <= n; i++) if (live[i] > maxlive) maxlive = live[i]
  printf "samples %d\n", n
  printf "elapsed_s %.3f\n", secs(stamp[1], stamp[n])
  printf "ledgers %d\n", led[n] - led[1]
  printf "max_threads %d\n", maxlive
  printf "process_ticks %d\n", pu[n] + ps[n] - pu[1] - ps[1]
  printf "attributed_ticks %d\n", sum[4] + sum[5]
  printf "user_s %.2f\n", sum[4] / tck
  printf "sys_s %.2f\n", sum[5] / tck
  printf "run_s %.3f\n", sum[6] / 1e9
  printf "wait_s %.3f\n", sum[7] / 1e9
  printf "slices %d\n", sum[8]
  printf "vol %d\n", sum[9]
  printf "invol %d\n", sum[10]
  printf "persistent %d\n", persistent
  printf "born %d\n", born
  printf "exited %d\n", exited
  printf "transient %d\n", transient
  printf "gone_lines %d\n", gone
  for (j = 1; j <= nk; j++) printf "thread %s %.2f\n", order[j], cpu[order[j]] / tck
}
