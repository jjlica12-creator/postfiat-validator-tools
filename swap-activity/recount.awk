# Independent recount of the main figures in a collect.txt, without swapwatch.py.
# Use: awk -f recount.awk collect.txt
# Sample times are 19-digit nanosecond stamps, too long for awk's numbers, so
# they are split into seconds and nanoseconds before subtracting.
function stamp(s) { sub("t_ns=", "", s); sec = substr(s, 1, length(s) - 9) + 0; ns = substr(s, length(s) - 8) + 0 }
/^@sample/ { n++; stamp($3); if (n == 1) { s1 = sec; n1 = ns } s2 = sec; n2 = ns; mode = "s"; next }
/^@sar W/  { mode = "W"; next }
/^@sar B/  { mode = "B"; next }
/^@/       { mode = ""; next }
mode == "s" && NF == 3 && $3 ~ /^[0-9]+$/ { k = $1 "." $2; if (!(k in first)) first[k] = $3; last[k] = $3; next }
mode == "W" { split($0, c, ";"); if (c[1] == "interval") next; if ($0 ~ /LINUX-RESTART/) next
              rw++; if (c[3] + 0 > maxin) maxin = c[3] + 0; if (c[3] + 0 > 0) nz++; next }
mode == "B" { m = split($0, c, ";"); if (c[1] == "interval") { for (i = 1; i <= m; i++) if (c[i] == "majflt/s") col = i; next }
              if ($0 ~ /LINUX-RESTART/) next
              rb++; if (c[col] + 0 > maxmaj) maxmaj = c[col] + 0; next }
END {
  el = (s2 - s1) + (n2 - n1) / 1e9
  printf "samples %d\nelapsed_s %.3f\n", n, el
  led = last["led.seq"] - first["led.seq"]
  printf "ledgers %d\ns_per_ledger %.3f\n", led, el / led
  split("vm.pswpin vm.pswpout vm.pgmajfault cg.pswpin cg.pgmajfault cg.workingset_refault_anon pr.majflt psi.mem_some psi.mem_full", K, " ")
  for (i = 1; i <= 9; i++) printf "delta %s %d\n", K[i], last[K[i]] - first[K[i]]
  printf "swapin_rate %.3f\n", (last["vm.pswpin"] - first["vm.pswpin"]) / el
  printf "swapout_rate %.3f\n", (last["vm.pswpout"] - first["vm.pswpout"]) / el
  printf "proc_majflt_rate %.3f\n", (last["pr.majflt"] - first["pr.majflt"]) / el
  printf "cg_refault_anon_rate %.3f\n", (last["cg.workingset_refault_anon"] - first["cg.workingset_refault_anon"]) / el
  printf "psi_mem_some_pct %.3f\n", (last["psi.mem_some"] - first["psi.mem_some"]) / (el * 1e6) * 100
  printf "psi_mem_full_pct %.3f\n", (last["psi.mem_full"] - first["psi.mem_full"]) / (el * 1e6) * 100
  printf "stall_ms_per_ledger %.3f\n", (last["psi.mem_some"] - first["psi.mem_some"]) / 1000 / led
  printf "swap_free_pct %.3f\n", last["mi.SwapFree"] * 100 / last["mi.SwapTotal"]
  printf "hist_swapin_max %.3f\nhist_majflt_max %.3f\n", maxin, maxmaj
  printf "rows_W %d\nrows_B %d\nintervals_swapin_nonzero %d\n", rw, rb, nz
}
