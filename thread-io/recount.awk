# Independent recount of the main figures of one collect.txt, without threadio.py.
# Use: awk -f recount.awk collect.txt      Prints "figure value" lines.
# Time stamps have 19 digits, more than awk can subtract exactly, so seconds
# and nanoseconds are taken apart first.
function sec(s) { return substr(s, 1, length(s) - 9) + 0 }
function nsec(s) { return substr(s, length(s) - 8) + 0 }
BEGIN { split("rchar wchar syscr syscw read_bytes write_bytes cancelled_write_bytes", F, " ") }
$1 == "@sample" { n++; split($3, a, "="); ts[n] = a[2]; nt[n] = 0 }
$1 == "p" { for (i = 1; i <= 7; i++) p[n, i] = $(i + 1) }
$1 == "q" { for (i = 1; i <= 7; i++) q[n, i] = $(i + 1) }
$1 == "led" { led[n] = $2 }
$1 == "gone" { gone++ }
$1 == "t" {
  k = $2 "/" $3; nt[n]++
  if (!(k in firstn)) { firstn[k] = n; order[++nk] = k; for (i = 1; i <= 7; i++) fv[k, i] = $(i + 3) }
  lastn[k] = n
  for (i = 1; i <= 7; i++) { lv[k, i] = $(i + 3); sum[n, i] += $(i + 3) }
}
END {
  print "samples", n
  printf "elapsed_s %.3f\n", (sec(ts[n]) - sec(ts[1])) + (nsec(ts[n]) - nsec(ts[1])) / 1e9
  print "ledgers", led[n] - led[1]
  for (j = 1; j <= n; j++) if (nt[j] > mx) mx = nt[j]
  print "max_threads", mx
  for (j = 1; j <= nk; j++) {
    k = order[j]
    for (i = 1; i <= 7; i++) { dv[k, i] = lv[k, i] - (firstn[k] == 1 ? fv[k, i] : 0); att[i] += dv[k, i] }
    if (firstn[k] == 1 && lastn[k] == n) c["persistent"]++
    else if (firstn[k] == 1) c["exited"]++
    else if (lastn[k] == n) c["born"]++
    else c["transient"]++
  }
  for (i = 1; i <= 7; i++) printf "process.%s %d\n", F[i], p[n, i] - p[1, i]
  for (i = 1; i <= 7; i++) printf "attributed.%s %d\n", F[i], att[i]
  for (i = 1; i <= 7; i++) printf "exited_lo.%s %d\n", F[i], p[n, i] - sum[n, i]
  for (i = 1; i <= 7; i++) printf "exited_hi.%s %d\n", F[i], q[n, i] - sum[n, i]
  printf "growth_lo.write_bytes %d\n", (p[n, 6] - sum[n, 6]) - (q[1, 6] - sum[1, 6])
  printf "growth_hi.write_bytes %d\n", (q[n, 6] - sum[n, 6]) - (p[1, 6] - sum[1, 6])
  printf "persistent %d\nborn %d\nexited %d\ntransient %d\ngone_lines %d\n", c["persistent"], c["born"], c["exited"], c["transient"], gone
  for (j = 1; j <= nk; j++) { k = order[j]; printf "write %s %d\n", k, dv[k, 6]; printf "wchar %s %d\n", k, dv[k, 2] }
}
