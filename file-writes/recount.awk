# Independent recount of the main figures of one collect.txt, without filewrites.py.
# Use: awk -f recount.awk collect.txt      Prints "figure value" lines.
# Time stamps have 19 digits, more than awk can subtract exactly, so seconds
# and nanoseconds are taken apart first.
function sec(s) { return substr(s, 1, length(s) - 9) + 0 }
function nsec(s) { return substr(s, length(s) - 8) + 0 }
function kind(p,   b, m) {
  m = split(p, parts, "/"); b = parts[m]
  if (p ~ /^\/dev\//) return "device"
  if (b ~ /-wal$/) return "sqlite-wal"
  if (b ~ /-shm$/) return "sqlite-shm"
  if (b ~ /-journal$/) return "sqlite-journal"
  if (b == "nudb.dat") return "nudb-data"
  if (b == "nudb.key") return "nudb-key"
  if (b == "nudb.log") return "nudb-log"
  if (b ~ /\.db$/ || b ~ /\.sqlite$/) return "sqlite-db"
  if (b ~ /\.log$/) return "log"
  return "other"
}
$1 == "@sample" { n++; split($3, a, "="); ts[n] = a[2] }
$1 == "p" { for (i = 1; i <= 7; i++) p[n, i] = $(i + 1) }
$1 == "q" { for (i = 1; i <= 7; i++) q[n, i] = $(i + 1) }
$1 == "led" { led[n] = $2 }
$1 == "gone" { gone++ }
$1 == "f" {
  k = $5 ":" $6
  path = $9; for (i = 10; i <= NF; i++) path = path " " $i
  sub(/ \(deleted\)$/, "", path)
  if (!(k in kd)) { order[++nk] = k; firstn[k] = n }
  kd[k] = kind(path); pth[k] = path
  if (lastn[k] > 0 && lastn[k] < n) {       # seen in an earlier sample: one step
    ds = $7 - sz[k]; db = $8 - bl[k]
    if (ds > 0) grown[k] += ds; else shrunk[k] -= ds
    if (db > 0) bgrown[k] += db
  }
  sz[k] = $7; bl[k] = $8
  lastn[k] = n
}
END {
  print "samples", n
  ds = sec(ts[n]) - sec(ts[1]); dn = nsec(ts[n]) - nsec(ts[1])
  if (dn < 0) { ds--; dn += 1000000000 }
  printf "elapsed_s %d.%03d\n", ds, int(dn / 1000000)
  L = led[n] - led[1]; print "ledgers", L
  for (j = 1; j <= nk; j++) {
    k = order[j]; if (kd[k] == "device") continue
    files++; G += grown[k]; S += shrunk[k]; A += bgrown[k] * 512
    kg[kd[k]] += grown[k]; kf[kd[k]]++
    if (firstn[k] == 1 && lastn[k] == n) persistent++
    else if (firstn[k] != 1 && lastn[k] == n) opened++
    else if (firstn[k] == 1) closed++
    else transient++
    if (!((pth[k], k) in seenpair)) { seenpair[pth[k], k] = 1; ids[pth[k]]++ }
    printf "grown %s %d\n", k, grown[k]
    printf "shrunk %s %d\n", k, shrunk[k]
  }
  for (x in ids) if (ids[x] > 1) replaced++
  print "total.files", files
  print "total.grown", G + 0
  print "total.shrunk", S + 0
  print "total.alloc_grown", A + 0
  nkn = split("log sqlite-db sqlite-wal sqlite-shm sqlite-journal nudb-data nudb-key nudb-log other", KN, " ")
  for (j = 1; j <= nkn; j++) if (KN[j] in kf) { printf "kind.%s.files %d\n", KN[j], kf[KN[j]]; printf "kind.%s.grown %d\n", KN[j], kg[KN[j]] }
  W = p[n, 6] - p[1, 6]
  print "process.write_bytes", W
  print "process.wchar", p[n, 2] - p[1, 2]
  print "process.syscw", p[n, 4] - p[1, 4]
  print "lo.write_bytes", p[n, 6] - q[1, 6]
  print "hi.write_bytes", q[n, 6] - p[1, 6]
  if (W > 0) printf "visible_pct %.2f\n", 100 * G / W; else print "visible_pct n/a"
  print "not_visible", W - G
  if (L > 0) printf "grown_per_ledger %.1f\n", G / L; else print "grown_per_ledger n/a"
  print "persistent", persistent + 0
  print "opened", opened + 0
  print "closed", closed + 0
  print "transient", transient + 0
  print "replaced_paths", replaced + 0
  print "gone_lines", gone + 0
}
