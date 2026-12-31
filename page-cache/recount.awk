# Independent recount of one host-collect.py output with awk: no code shared
# with pagecache.py. Prints "name value" lines; compare.sh sets them side by side.
# Use: awk -f recount.awk collect.txt
function val(key,   i, n, a) { for (i = 2; i <= NF; i++) { n = index($i, "="); if (substr($i, 1, n - 1) == key) return substr($i, n + 1) } return "" }
function p2(a, b) { if (b <= 0) return "-"; return sprintf("%.2f", int(a * 10000 / b + 0.5) / 100) }
$1 == "@begin" { page = val("page") + 0 }
$1 == "@sample" { s = $2 + 0; n = s; t[s] = substr($3, 6); listed[s] = 0; held[s] = 0; st_c[s] = 0; st_n[s] = 0; rec[s] = 0 }
$1 == "f" {
  c = val("cache") + 0; src = val("src"); role = val("role"); sz = val("size") + 0
  listed[s] += c
  h = (src ~ /(^|\+)(fd|map)(\+|$)/)
  if (h) { held[s] += c; rec[s] += val("recent") + 0 }
  np = int((sz + page - 1) / page)
  if (role == "store_dat" || role == "store_key") { st_c[s] += c; st_n[s] += np }
  rp[role, s] += c; if (!(role in seenrole)) { seenrole[role] = 1; order[++nr] = role }
  id = val("dir") "/" val("ino"); fp[id, s] = c; fn[id, s] = np; if (!(id in seenid)) { seenid[id] = 1; ids[++ni] = id; frole[id] = role }
}
$1 == "x" { xs++ }
$1 == "cg" && $2 != "missing" { f = val("file") / page; sh = val("shmem") / page; F[s] = f - sh; cgf[s] = f
  d[s] = (val("file_dirty") + val("file_writeback")) / page; rf[s] = val("workingset_refault_file") + 0 }
$1 == "mi" && $2 != "missing" { H[s] = int((val("Cached") + val("Buffers") - val("Shmem")) * 1024 / page) }
$1 == "led" { led[s] = $2 }
END {
  print "samples", n
  printf "elapsed_s %.3f\n", (t[n] - t[1]) / 1e9
  print "ledgers", led[n] - led[1]
  print "x_lines", xs + 0
  for (i = 1; i <= n; i++) {
    print "held." i, held[i]; print "listed." i, listed[i]; print "cgroup_file." i, F[i]; print "host_file." i, H[i]
    print "cover_lo." i, p2(held[i], F[i]); print "cover_hi." i, p2(listed[i], F[i])
    print "node_of_host." i, p2(F[i], H[i]); print "dirty." i, d[i]
  }
  for (k = 1; k <= nr; k++) { r = order[k]
    print "role_first." r, rp[r, 1] + 0; print "role_last." r, rp[r, n] + 0
    print "role_share_last." r, p2(rp[r, n] + 0, F[n]) }
  for (k = 1; k <= ni; k++) { id = ids[k]
    if (frole[id] == "store_dat" || frole[id] == "store_key" || frole[id] == "debug_log" || frole[id] == "binary")
      if ((id, n) in fp) print "file_pct_last." id, p2(fp[id, n], fn[id, n]) }
  lowc = -1
  for (i = 1; i <= n; i++) if (st_n[i] > 0 && (lowc < 0 || st_c[i] * lown < lowc * st_n[i])) { lowc = st_c[i]; lown = st_n[i] }
  print "store_cached", (lowc < 0 ? "-" : p2(lowc, lown))
  m = 0; for (i = 1; i <= n; i++) if (rec[i] > m) m = rec[i]
  print "recent_evictions", m
  print "refault_pages", rf[n] - rf[1]
  wc = -1; for (i = 1; i <= n; i++) if (cgf[i] > 0 && (wc < 0 || d[i] * wn > wc * cgf[i])) { wc = d[i]; wn = cgf[i] }
  print "dirty_backlog", p2(wc, wn)
  out = 0; for (i = 1; i <= n; i++) if (held[i] * 100 > F[i] * 110 || listed[i] * 100 < F[i] * 90) out++
  print "reconcile_out", out
}
