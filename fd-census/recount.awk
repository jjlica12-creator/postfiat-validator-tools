# Independent recount of an fd-census collect.txt, in awk, without fdcensus.py.
# For a complete run (every sample has its listing, limit, socket list and peers).
# Prints "figure value" lines; compare.sh sets them against the tool's output.
# A figure is named line.key or line[selector].key after the tool's output lines.
# Use: awk -f recount.awk collect.txt
function kv(key,   i, a) { for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == key) return a[2] } return "-" }
function close_sample(   k, o, c, r, fdnum, parts, st, un, nl, ln, x) {
  if (n == 0) return
  tot[n] = cnt
  if (n > 1) {
    o = 0; c = 0; r = 0
    for (k in cur) if (!(k in prev)) { o++; split(k, parts, SUBSEP); ofd[parts[1]] = 1; ok[parts[2]]++ }
    for (k in prev) if (!(k in cur)) { c++; split(k, parts, SUBSEP); if (parts[1] in ofd) r++; ck[parts[2]]++ }
    io[n] = o; ic[n] = c; ir[n] = r; so += o; sc += c; sr += r
    for (k in ofd) delete ofd[k]
  }
  st = 0; for (x in tfd) if (!(x in open)) st++
  un = 0; for (x in sockfd) if (!(x in tfd)) un++
  nl = 0; for (x in sockino) if (!(x in listed)) nl++
  ln = 0; for (x = 1; x <= ns; x++) if (!(sline[x] in sockino)) ln++
  stale[n] = st; unreg[n] = un; notl[n] = nl; lnf[n] = ln
  for (k in prev) delete prev[k]
  for (k in cur) { prev[k] = 1; delete cur[k] }
  for (x in tfd) delete tfd[x]; for (x in open) delete open[x]; for (x in sockfd) delete sockfd[x]
  for (x in sockino) delete sockino[x]; for (x in listed) delete listed[x]
  ns = 0; cnt = 0
}
$1 == "@sample" { close_sample(); n++; t[n] = kv("t_ns"); next }
$1 == "lim" { soft[n] = kv("soft"); hard[n] = kv("hard"); next }
$1 == "nr" { alloc[n] = kv("alloc"); next }
$1 == "f" { cnt++; cur[$2, $3, $4] = 1; open[$2] = 1; kc[$3, n]++; if (!($3 in kseen)) { kseen[$3] = 1; korder[++nk] = $3 }
  if ($3 == "socket") { sockfd[$2] = 1; sockino[$4] = 1 } next }
$1 == "e" { reg[n]++; tfd[$3] = 1; next }
$1 == "s" && NF >= 4 { listed[$2] = 1; sline[++ns] = $2; next }
$1 == "led" { led[n] = $2; peers[n] = kv("peers"); next }
END {
  close_sample()
  printf "window.samples %d\n", n
  printf "window.elapsed_s %.3f\n", (t[n] - t[1]) / 1e9
  printf "window.ledgers %d\n", led[n] - led[1]
  printf "limit.soft %s\nlimit.hard %s\n", soft[n], hard[n]
  mn = tot[1]; mx = tot[1]; pk = 1
  for (i = 1; i <= n; i++) { if (tot[i] < mn) mn = tot[i]; if (tot[i] > mx) { mx = tot[i]; pk = i } }
  printf "total.first %d\ntotal.last %d\ntotal.min %d\ntotal.max %d\ntotal.peak_sample %d\n", tot[1], tot[n], mn, mx, pk
  printf "headroom.peak %d\nheadroom.free %d\nheadroom.used_pct %.2f\n", mx, soft[n] - mx, mx * 100 / soft[n]
  for (j = 1; j <= nk; j++) { k = korder[j]; a = kc[k, 1] + 0; b = a; s = 0
    for (i = 1; i <= n; i++) { v = kc[k, i] + 0; if (v < a) a = v; if (v > b) b = v; s += v }
    printf "kind[name=%s].first %d\nkind[name=%s].last %d\nkind[name=%s].min %d\nkind[name=%s].max %d\nkind[name=%s].mean %.2f\n", k, kc[k, 1] + 0, k, kc[k, n] + 0, k, a, k, b, k, s / n }
  for (i = 2; i <= n; i++) printf "interval[i=%d].opened %d\ninterval[i=%d].closed %d\ninterval[i=%d].reused_numbers %d\n", i, io[i], i, ic[i], i, ir[i]
  printf "churn.opened %d\nchurn.closed %d\nchurn.net %d\nchurn.reused_numbers %d\n", so, sc, so - sc, sr
  for (j = 1; j <= nk; j++) { k = korder[j]; if ((k in ok) || (k in ck)) printf "churnkind[kind=%s].opened %d\nchurnkind[kind=%s].closed %d\n", k, ok[k] + 0, k, ck[k] + 0 }
  for (i = 1; i <= n; i++) { o = kc["socket", i] - peers[i]
    if (i == 1 || o < omin) omin = o; if (i == 1 || o > omax) omax = o
    if (i == 1 || peers[i] < pmin) pmin = peers[i]; if (i == 1 || peers[i] > pmax) pmax = peers[i]
    if (i == 1 || reg[i] < rmin) rmin = reg[i]; if (i == 1 || reg[i] > rmax) rmax = reg[i]
    if (stale[i] > smax) smax = stale[i]; if (i == 1 || unreg[i] > umax) umax = unreg[i]
    if (notl[i] > nlmax) nlmax = notl[i]; if (i == 1 || lnf[i] > lnmax) lnmax = lnf[i]; if (i == 1 || lnf[i] < lnmin) lnmin = lnf[i] }
  printf "sockets.peers_min %d\nsockets.peers_max %d\nsockets.other_min %d\nsockets.other_max %d\n", pmin, pmax, omin, omax
  printf "epoll.registered_min %d\nepoll.registered_max %d\nepoll.not_open_max %d\nepoll.sockets_unregistered_max %d\n", rmin, rmax, smax, umax
  printf "socklist.fd_not_listed_max %d\nsocklist.listed_not_fd_min %d\nsocklist.listed_not_fd_max %d\n", nlmax, lnmin, lnmax
  printf "host.alloc_first %d\nhost.alloc_last %d\n", alloc[1], alloc[n]
}
