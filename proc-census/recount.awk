# Independent recount of the main figures of proccensus.py from one collect.txt.
# Use: awk -f recount.awk collect.txt      Prints "figure value" lines for compare.sh.
# Written apart from the Python tool: plain arrays, no shared code. It assumes a
# complete run (every line present); compare.sh reports a figure it cannot make.
function kv(key,   i, a) { for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == key) return a[2] } return "-" }
$1 == "@begin" { tick = 1000 / kv("hz") }
$1 == "@polls" { polls = kv("n") }
$1 == "c" { nc++; ct[nc] = kv("t_ns"); us[nc] = kv("usage_usec"); pf[nc] = kv("pgfault"); pm[nc] = kv("pgmajfault"); fk[nc] = kv("forks") }
$1 == "n" { nn++; ncpu[nn] = kv("utime") + kv("stime"); nflt[nn] = kv("minflt") + kv("majflt"); nmaj[nn] = kv("majflt") }
$1 == "h" { nh++; hc[nh] = kv("cutime") + kv("cstime"); hf[nh] = kv("cminflt") + kv("cmajflt") }
$1 == "+" { id = kv("id"); ids[++seen] = id; pre[id] = kv("pre"); comm[id] = kv("comm"); rel[id] = kv("prel"); t[id] = kv("t_ns")
  if (pre[id] == 1) { npre++; b_cpu[id] = kv("utime") + kv("stime"); b_flt[id] = kv("minflt") + kv("majflt"); b_maj[id] = kv("majflt")
    b_cc[id] = kv("cutime") + kv("cstime"); b_cf[id] = kv("cminflt") + kv("cmajflt") } }
$1 == "x" { comm[kv("id")] = kv("comm") }
$1 == "-" || $1 == "=" { id = kv("id"); kind[id] = $1; pol[id] = kv("polls")
  cpu[id] = kv("utime") + kv("stime") - b_cpu[id]; flt[id] = kv("minflt") + kv("majflt") - b_flt[id]; maj[id] = kv("majflt") - b_maj[id]
  cc[id] = kv("cutime") + kv("cstime") - b_cc[id]; cf[id] = kv("cminflt") + kv("cmajflt") - b_cf[id]
  if ($1 == "-") nended++; else nalive++ }
$1 == "g" { g++ }
END {
  printf "window.counters %d\n", nc
  printf "window.elapsed_s %.3f\n", (ct[nc] - ct[1]) / 1e9
  printf "window.polls %d\n", polls
  printf "procs.seen %d\nprocs.pre %d\nprocs.started %d\nprocs.ended %d\nprocs.alive_end %d\nprocs.glimpsed %d\n", seen, npre, seen - npre, nended, nalive, g
  small = -1
  for (k = 1; k <= seen; k++) { id = ids[k]; o_cpu += cpu[id]; o_flt += flt[id]; o_maj += maj[id]; r_cc += cc[id]; r_cf += cf[id]
    c = comm[id]; if (!(c in n_by)) order[++nn2] = c; n_by[c]++; c_by[c] += cpu[id]; f_by[c] += flt[id]
    if (pre[id] == 0) { s_by[c]++; if (small < 0 || flt[id] < small) small = flt[id] }
    if (kind[id] == "-" && pol[id] == 1) single++
    if (kind[id] == "-" && rel[id] == "out" && pre[id] == 0) { no++; so_c += cpu[id]; so_f += flt[id] } }
  for (j = 1; j <= nn2; j++) { c = order[j]
    printf "name[comm=%s].n %d\nname[comm=%s].started %d\nname[comm=%s].cpu_ticks %d\nname[comm=%s].faults %d\n", c, n_by[c], c, s_by[c], c, c_by[c], c, f_by[c] }
  qmax = "none"; nq = 0; nb = 0
  for (i = 1; i < nc; i++) { st = 0; sc = 0; sf = 0
    for (k = 1; k <= seen; k++) { id = ids[k]
      if (pre[id] == 0 && t[id] >= ct[i] && (t[id] < ct[i + 1] || i == nc - 1)) { st++; sc += cpu[id]; sf += flt[id] } }
    rc = (us[i + 1] - us[i]) / 1000 - (ncpu[i + 1] - ncpu[i]) * tick - sc * tick
    rf = pf[i + 1] - pf[i] - (nflt[i + 1] - nflt[i]) - sf
    printf "minute[i=%d].starts %d\nminute[i=%d].rem_cpu_ms %.3f\nminute[i=%d].rem_faults %d\n", i, st, i, rc, i, rf
    if (st == 0) { nq++; if (qmax == "none" || rf > qmax) qmax = rf } else nb++ }
  cg = (us[nc] - us[1]) / 1000; nd = (ncpu[nc] - ncpu[1]) * tick; ot = o_cpu * tick
  printf "recon[what=cpu_ms].cgroup %.3f\nrecon[what=cpu_ms].node %.3f\nrecon[what=cpu_ms].others %.3f\nrecon[what=cpu_ms].remainder %.3f\nrecon[what=cpu_ms].remainder_pct %.2f\n", cg, nd, ot, cg - nd - ot, (cg - nd - ot) * 100 / cg
  cgf = pf[nc] - pf[1]; ndf = nflt[nc] - nflt[1]
  printf "recon[what=faults].cgroup %d\nrecon[what=faults].node %d\nrecon[what=faults].others %d\nrecon[what=faults].remainder %d\nrecon[what=faults].remainder_pct %.2f\n", cgf, ndf, o_flt, cgf - ndf - o_flt, (cgf - ndf - o_flt) * 100 / cgf
  printf "recon[what=majfaults].cgroup %d\nrecon[what=majfaults].node %d\nrecon[what=majfaults].others %d\nrecon[what=majfaults].remainder %d\n", pm[nc] - pm[1], nmaj[nc] - nmaj[1], o_maj, pm[nc] - pm[1] - (nmaj[nc] - nmaj[1]) - o_maj
  printf "reaped[who=shim].cpu_ms %.3f\nreaped[who=shim].faults %d\n", (hc[nh] - hc[1]) * tick, hf[nh] - hf[1]
  printf "reaped[who=seen].cpu_ms %.3f\nreaped[who=seen].faults %d\n", r_cc * tick, r_cf
  printf "cover.out_ended %d\ncover.seen_cpu_ms %.3f\ncover.seen_faults %d\n", no, so_c * tick, so_f
  if (hf[nh] - hf[1] > 0) printf "cover.faults_pct %.2f\n", so_f * 100 / (hf[nh] - hf[1])
  printf "bound.single_poll %d\nbound.quiet_minutes %d\nbound.busy_minutes %d\n", single, nq, nb
  if (small >= 0) printf "bound.smallest_started_faults %d\n", small
  if (nq > 0) printf "bound.quiet_max_rem_faults %d\n", qmax
  printf "host.forks %d\n", fk[nc] - fk[1]
}
