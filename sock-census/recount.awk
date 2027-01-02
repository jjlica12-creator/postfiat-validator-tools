# Independent recount of the main figures of sockcensus.py from one collect.txt.
# Prints "figure value" lines; compare.sh sets them against the tool's output.
# Use: awk -f recount.awk collect.txt
function kv(key,   i, a) { for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == key) return a[2] } return "" }
function flush() {
  if (!has) return
  if (nh >= 2) c["shared"]++
  if (out) c["outside"]++
  if (live && ino != "0" && isub != "1" && nh == 0) c["noholder"]++
  has = 0
}
$1 == "@sample" { ins = 1; i = kv("i"); split("", c); split("", conn); split("", K); has = 0; used = ""; next }
ins && $1 == "k" {
  flush(); has = 1; nh = 0; out = 0
  ino = kv("ino"); isub = kv("sub"); st = kv("state"); pr = kv("proto"); fam = kv("fam"); rowkey = ino "/" (pr == "mptcp")
  live = (st != "TIME-WAIT")
  if (!live) { c["tw"]++; next }
  c["listed"]++
  if (fam == "4" || fam == "6") { if (pr == "tcp" || pr == "udp" || pr == "raw") c[pr fam]++ } else c["other"]++
  if (pr == "mptcp") c["mptcp"]++
  if (isub == "1") c["sub"]++
  if (pr == "tcp" && (st == "ESTAB" || st == "CLOSE-WAIT")) c["estab"]++
  if (ino == "0") c["noino"]++
  if ((st == "LISTEN" || (st == "UNCONN" && (pr == "udp" || pr == "raw"))) && kv("l") == "wild") c["wild"]++
  if (pr == "tcp" && st != "LISTEN" && ino != "0") conn[ino] = 1
  next
}
ins && $1 == "h" {
  nh++
  if (kv("cgroup") == "0" || kv("pidns") == "0") out = 1
  w = kv("who")
  if (w == "node") c["nodeheld"] += kv("fds")
  if (live && ino != "0" && !((w, rowkey) in held)) { held[w, rowkey] = 1; H[w]++ }
  next
}
ins && $1 == "s4" { used = kv("sockets_used"); K["tcp4"] = kv("tcp_inuse"); K["udp4"] = kv("udp_inuse"); K["raw4"] = kv("raw_inuse"); K["tw"] = kv("tcp_tw"); next }
ins && $1 == "s6" { K["tcp6"] = kv("tcp6_inuse"); K["udp6"] = kv("udp6_inuse"); K["raw6"] = kv("raw6_inuse"); next }
ins && $1 == "t" { K["estab"] = kv("curr"); act = kv("active"); pas = kv("passive"); fl = kv("fails"); next }
$1 == "@done" && ins {
  flush(); done++; ins = 0
  differ = 0; np = split("tcp4 tcp6 udp4 udp6 raw4 raw6 tw estab", P, " ")
  for (j = 1; j <= np; j++) if (c[P[j]] + 0 != K[P[j]] + 0) differ++
  nw = 0; cl = 0
  if (done > 1) { for (x in conn) if (!(x in prevc)) nw++; for (x in prevc) if (!(x in conn)) cl++ }
  split("", prevc); for (x in conn) prevc[x] = 1
  nf = split("listed tcp4 tcp6 udp4 udp6 raw4 raw6 mptcp sub other tw estab noino noholder outside shared wild nodeheld", N, " ")
  for (j = 1; j <= nf; j++) printf "sample[i=%s].%s %d\n", i, N[j], c[N[j]]
  printf "sample[i=%s].unlisted %d\n", i, used - c["listed"]
  printf "sample[i=%s].differ %d\n", i, differ
  printf "sample[i=%s].new %d\n", i, nw
  printf "sample[i=%s].closed %d\n", i, cl
  if (done == 1) { a0 = act; p0 = pas; f0 = fl }
  a1 = act; p1 = pas; f1 = fl; sn += nw; sc += cl
}
END {
  printf "run.complete %d\n", done
  if (done >= 2) {
    opened = (a1 - a0) + (p1 - p0)
    printf "churn.opened %d\nchurn.failed %d\nchurn.seen_new %d\nchurn.seen_closed %d\nchurn.unseen %d\n", opened, f1 - f0, sn, sc, opened - (f1 - f0) - sn
  }
  for (w in H) printf "holder[who=%s].sockets %d\n", w, H[w]
}
