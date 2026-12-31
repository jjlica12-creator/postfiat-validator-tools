# Independent recount of a page-faults collect.txt, in awk, without pagefaults.py.
# Prints "figure value" lines; compare.sh sets them against the tool's output.
# Use: awk -f recount.awk collect.txt
function kv(key,   i, a) { for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == key) return a[2] } return "-" }
$1 == "@sample" { n++; smin = 0; smaj = 0; next }
$1 == "p" { pmin[n] = $2; pmaj[n] = $3; next }
$1 == "t" {
  k = $2 "/" $3; smin += $4; smaj += $5
  if (!(k in f)) { f[k] = n; fmin[k] = $4; fmaj[k] = $5; order[++nk] = k
    nm = $6; for (i = 7; i <= NF; i++) nm = nm "_" $i; name[k] = nm }
  l[k] = n; lmin[k] = $4; lmaj[k] = $5; next }
$1 == "gone" { gone++; next }
$1 == "q" { qmin[n] = $2; qmaj[n] = $3; qt[n] = $5; summin[n] = smin; summaj[n] = smaj; next }
$1 == "cg" && $2 != "missing" { cgf[n] = kv("pgfault"); cgm[n] = kv("pgmajfault"); cgs[n] = kv("pswpin"); cga[n] = kv("workingset_refault_anon"); cgr[n] = kv("workingset_refault_file"); next }
$1 == "vm" && $2 != "missing" { vmf[n] = kv("pgfault"); vmm[n] = kv("pgmajfault"); next }
$1 == "led" { led[n] = $2; next }
END {
  el = (qt[n] - qt[1]) / 1e9; dl = led[n] - led[1]
  dmin = qmin[n] - qmin[1]; dmaj = qmaj[n] - qmaj[1]; all = dmin + dmaj
  printf "samples %d\n", n; printf "elapsed_s %.3f\n", el; printf "ledgers %d\n", dl
  printf "process.min %d\nprocess.maj %d\nprocess.faults %d\n", dmin, dmaj, all
  printf "process.maj_pct %.2f\n", all ? dmaj * 100.0 / all : 0
  printf "process.per_s %.3f\nprocess.maj_per_s %.3f\nprocess.per_ledger %.3f\n", all / el, dmaj / el, all / dl
  for (j = 1; j <= nk; j++) { k = order[j]
    bmin = (f[k] == 1) ? fmin[k] : 0; bmaj = (f[k] == 1) ? fmaj[k] : 0
    tm = lmin[k] - bmin; tj = lmaj[k] - bmaj; amin += tm; amaj += tj
    if (l[k] != n) { vmin += lmin[k]; vmaj += lmaj[k] }
    if (f[k] == 1 && l[k] == n) full++; else if (l[k] == n) app++; else if (f[k] == 1) van++; else pas++
    tf[k] = tm + tj; nf[name[k]] += tm + tj; nj[name[k]] += tj }
  printf "attributed.min %d\nattributed.maj %d\nunattributed %d\n", amin, amaj, all - amin - amaj
  printf "lifecycle.full %d\nlifecycle.appeared %d\nlifecycle.vanished %d\nlifecycle.passing %d\ngone_lines %d\n", full, app, van, pas, gone
  for (j = 1; j <= nk; j++) { k = order[j]; printf "thread.faults %s %d\n", k, tf[k] }
  for (x in nf) { printf "name.faults %s %d\n", x, nf[x]; printf "name.maj %s %d\n", x, nj[x] }
  for (i = 2; i <= n; i++) { printf "interval.min %d %d\n", i, qmin[i] - qmin[i - 1]; printf "interval.maj %d %d\n", i, qmaj[i] - qmaj[i - 1] }
  printf "exited_min.first_lo %d\nexited_min.last_hi %d\nexited_min.seen_exit %d\n", pmin[1] - summin[1], qmin[n] - summin[n], vmin
  printf "exited_maj.first_lo %d\nexited_maj.last_hi %d\nexited_maj.seen_exit %d\n", pmaj[1] - summaj[1], qmaj[n] - summaj[n], vmaj
  if (n in cgf && 1 in cgf) { printf "cgroup.pgfault %d\ncgroup.pgmajfault %d\n", cgf[n] - cgf[1], cgm[n] - cgm[1]
    if (cgs[n] != "-" && cgs[1] != "-") printf "cgroup.pswpin %d\n", cgs[n] - cgs[1]
    if (cga[n] != "-" && cga[1] != "-") printf "cgroup.workingset_refault_anon %d\n", cga[n] - cga[1]
    if (cgr[n] != "-" && cgr[1] != "-") printf "cgroup.workingset_refault_file %d\n", cgr[n] - cgr[1]
    printf "cgroup_minus_process %d\n", cgf[n] - cgf[1] - all }
  if (n in vmf && 1 in vmf) printf "host.pgfault %d\nhost.pgmajfault %d\n", vmf[n] - vmf[1], vmm[n] - vmm[1]
}
