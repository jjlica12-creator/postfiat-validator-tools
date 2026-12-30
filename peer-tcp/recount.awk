# Independent recount of the main figures of a peer-tcp collect.txt.
# Shares no code with peertcp.py. Use: awk -f recount.awk collect.txt
# Optional: -v listen=2559 -v others=5005,6005,6006,50051
# Prints "figure value" lines; compare.sh sets them beside the tool's output.
function secs(a, b,   sa, sb, na, nb) { # (b - a) in seconds for two nanosecond stamps, split so awk stays exact
  sa = substr(a, 1, length(a) - 9) + 0; na = substr(a, length(a) - 8) + 0
  sb = substr(b, 1, length(b) - 9) + 0; nb = substr(b, length(b) - 8) + 0
  return (sb - sa) + (nb - na) / 1e9
}
function val(word,   a) { split(word, a, "="); return a[2] }
function tail(text,   m) { m = split(text, P, ":"); return P[m] }       # port of "label:port"
function head(text) { return substr(text, 1, length(text) - length(tail(text)) - 1) }
BEGIN {
  if (listen == "") listen = "2559"
  if (others == "") others = "5005,6005,6006,50051"
  m = split(others, o, ","); for (i = 1; i <= m; i++) isother[o[i]] = 1
  nf = split("bytes_sent bytes_acked bytes_received bytes_retrans segs_out retrans busy rwnd_limited sndbuf_limited", F, " ")
}
$1 == "@sample" { n++; stamp[n] = val($3) }
$1 == "led" { led[n] = $2 }
$1 == "snmp" && $2 != "missing" { for (i = 2; i <= NF; i++) { split($i, a, "="); snmp[n, a[1]] = a[2] } }
$1 == "dev" && $2 != "missing" { ifn[$2] = 1; for (i = 3; i <= NF; i++) { split($i, a, "="); dev[n, $2, a[1]] = a[2] } }
$1 == "s" {
  lp = tail($2); pl = head($3); pp = tail($3); k = pl ":" pp "/" lp
  for (j = 1; j <= nf; j++) cur[F[j]] = 0
  lr = 0
  for (i = 6; i <= NF; i++) {
    c = index($i, ":"); if (!c) continue
    name = substr($i, 1, c - 1); v = substr($i, c + 1)
    if (name == "retrans") { split(v, a, "/"); v = a[2] }
    if (name == "busy" || name == "rwnd_limited" || name == "sndbuf_limited") { split(v, a, "ms"); v = a[1] }
    if (name == "lastrcv") lr = v + 0
    if (name in cur) cur[name] = v + 0
  }
  if (!(k in firstn)) {
    firstn[k] = n; order[++nk] = k
    kind[k] = (pl ~ /^self/ || (lp in isother)) ? "other" : (lp == listen ? "in" : "out")
    for (j = 1; j <= nf; j++) fv[k, F[j]] = cur[F[j]]
  } else for (j = 1; j <= nf; j++) if (cur[F[j]] < lv[k, F[j]]) wentdown[k] = 1
  for (j = 1; j <= nf; j++) lv[k, F[j]] = cur[F[j]]
  lastn[k] = n; cnt[k]++
  if (lr > maxlr[k]) maxlr[k] = lr
}
END {
  el = secs(stamp[1], stamp[n]); ledgers = led[n] - led[1]
  for (j = 1; j <= nk; j++) {
    k = order[j]
    ok[k] = (cnt[k] >= 2 && lastn[k] - firstn[k] + 1 == cnt[k] && !wentdown[k])
    if (ok[k]) { segs += lv[k, "segs_out"] - fv[k, "segs_out"]; rsegs += lv[k, "retrans"] - fv[k, "retrans"] }
    if (kind[k] == "other") continue
    peers++
    if (maxlr[k] > silence) silence = maxlr[k]
    if (firstn[k] == 1 && lastn[k] == n && cnt[k] == n) stable++
    else if (firstn[k] > 1 && lastn[k] == n && ok[k] + 0 >= 0 && lastn[k] - firstn[k] + 1 == cnt[k]) opened++
    else if (firstn[k] == 1 && lastn[k] < n && lastn[k] - firstn[k] + 1 == cnt[k]) closed++
    if (!ok[k]) continue
    t[k] = lv[k, "bytes_sent"] - fv[k, "bytes_sent"]; r[k] = lv[k, "bytes_received"] - fv[k, "bytes_received"]
    x[k] = lv[k, "bytes_retrans"] - fv[k, "bytes_retrans"]
    tx += t[k]; rx += r[k]; rt += x[k]; dt[kind[k]] += t[k]; dr[kind[k]] += r[k]
    span = secs(stamp[firstn[k]], stamp[lastn[k]]) * 1000
    w = 100 * (lv[k, "rwnd_limited"] - fv[k, "rwnd_limited"]) / span; if (w > rwnd || !any) rwnd = w
    w = 100 * (lv[k, "sndbuf_limited"] - fv[k, "sndbuf_limited"]) / span; if (w > sndbuf || !any) sndbuf = w
    any = 1
  }
  printf "samples %d\nelapsed_s %.3f\nledgers %d\n", n, el, ledgers
  printf "conns_peer %d\nstable %d\nopened %d\nclosed %d\n", peers, stable, opened, closed
  printf "tx_bytes %d\nrx_bytes %d\nretrans_bytes %d\n", tx, rx, rt
  if (tx > 0) printf "retrans_pct %.3f\n", 100 * rt / tx; else print "retrans_pct n/a"
  if (ledgers > 0) printf "tx_per_ledger %.1f\nrx_per_ledger %.1f\n", tx / ledgers, rx / ledgers
  else print "tx_per_ledger n/a\nrx_per_ledger n/a"
  printf "in.tx %d\nin.rx %d\nout.tx %d\nout.rx %d\n", dt["in"], dr["in"], dt["out"], dr["out"]
  for (j = 1; j <= nk; j++) {
    k = order[j]; if (kind[k] == "other" || !ok[k]) continue
    printf "conn.tx %s %d\nconn.rx %s %d\n", k, t[k], k, r[k]
    if (t[k] > 0) printf "conn.retrans_pct %s %.3f\n", k, 100 * x[k] / t[k]; else printf "conn.retrans_pct %s n/a\n", k
    printf "conn.lastrcv %s %d\n", k, maxlr[k]
  }
  os = snmp[n, "OutSegs"] - snmp[1, "OutSegs"]
  printf "out_segs %d\nretrans_segs %d\n", os, snmp[n, "RetransSegs"] - snmp[1, "RetransSegs"]
  printf "conn_segs_out %d\nconn_retrans_segs %d\n", segs, rsegs
  if (os > 0) printf "coverage_pct %.2f\n", 100 * segs / os; else print "coverage_pct n/a"
  for (i in ifn) printf "iface.tx %s %d\niface.rx %s %d\n", i, dev[n, i, "tx_bytes"] - dev[1, i, "tx_bytes"], i, dev[n, i, "rx_bytes"] - dev[1, i, "rx_bytes"]
  printf "silence_max %d\n", silence
  if (any) printf "rwnd_max_pct %.2f\nsndbuf_max_pct %.2f\n", rwnd, sndbuf; else print "rwnd_max_pct n/a\nsndbuf_max_pct n/a"
}
