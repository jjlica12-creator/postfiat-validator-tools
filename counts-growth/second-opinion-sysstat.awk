# second-opinion-sysstat.awk - day means of the sysstat memory history, a second way.
#
#   awk -f second-opinion-sysstat.awk sysstat-memory.txt
#
# Prints one line per UTC day in the layout of the table in the report:
#   | day | n | kbcommit | kbmemused | kbavail | swap n | kbswpused |
# Means are rounded half up to whole kB.  Shares no code with countsgrowth.py.
BEGIN { FS = ";" }
/^== / { kind = ($0 ~ / memory$/) ? "m" : (($0 ~ / swap$/) ? "s" : ""); next }
$1 == "interval" { for (i = 1; i <= NF; i++) col[$i] = i; next }
kind == "m" && $2 ~ /^[0-9-]+ [0-9:]+ UTC$/ {
    d = substr($2, 1, 10); days[d] = 1; nm[d]++
    c[d] += $(col["kbcommit"]); u[d] += $(col["kbmemused"]); a[d] += $(col["kbavail"])
}
kind == "s" && $2 ~ /^[0-9-]+ [0-9:]+ UTC$/ {
    d = substr($2, 1, 10); days[d] = 1; ns[d]++; w[d] += $(col["kbswpused"])
}
function r(x) { return int(x + 0.5) }
END {
    n = 0
    for (d in days) list[++n] = d
    for (i = 1; i <= n; i++) for (j = i + 1; j <= n; j++) if (list[j] < list[i]) { t = list[i]; list[i] = list[j]; list[j] = t }
    for (i = 1; i <= n; i++) {
        d = list[i]
        printf "| %s | %d | %s | %s | %s | %d | %s |\n", d, nm[d], (nm[d] ? r(c[d] / nm[d]) : "-"), (nm[d] ? r(u[d] / nm[d]) : "-"), (nm[d] ? r(a[d] / nm[d]) : "-"), ns[d], (ns[d] ? r(w[d] / ns[d]) : "-")
    }
}
