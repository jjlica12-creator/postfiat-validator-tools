# second-opinion.awk - class totals of a saved smaps, counted a second way.
#
#   awk -f second-opinion.awk SNAPSHOT        (host-snapshot.sh output or bare smaps)
#
# Prints one line per class in the layout of the tool's classes.csv, without the
# snapshot column:  class,mappings,size_kb,rss_kb,pss_kb,private_dirty_kb,swap_kb,anon_huge_kb,rss_plus_swap_kb
# Shares no code with smapsattr.py: plain POSIX awk, addresses taken as 64 MB
# window number plus offset in kB, classes decided in one pass at the end.
# Defaults only (program name postfiatd, 64 MB heaps, guard up to 64 kB).
function hexval(s,    i, n, c) {
    n = 0
    for (i = 1; i <= length(s); i++) {
        c = index("0123456789abcdef", substr(s, i, 1)) - 1
        n = n * 16 + c
    }
    return n
}
function anonp(i, p) { return name[i] == "" && perm[i] == p }
function setc(i, c) { cls[i] = c }
BEGIN { inbody = 1; first = 1; W = 65536 }
first { first = 0; if ($0 ~ /^#@ /) inbody = 0 }
!inbody { if ($0 == "#@ smaps") inbody = 1; next }
/^[0-9a-f]+-[0-9a-f]+ [-r][-w][-x][ps] / {
    n++
    split($1, ab, "-")
    s[n] = hexval(ab[1]) / 1024; e[n] = hexval(ab[2]) / 1024      # kB, exact below 2^53
    perm[n] = $2
    nm = ""
    for (k = 6; k <= NF; k++) nm = nm (k > 6 ? " " : "") $k
    name[n] = nm
    next
}
$1 == "Size:" { size[n] = $2 }
$1 == "Rss:" { rss[n] = $2 }
$1 == "Pss:" { pss[n] = $2 }
$1 == "Private_Dirty:" { pd[n] = $2 }
$1 == "Swap:" { swap[n] = $2 }
$1 == "AnonHugePages:" { ahp[n] = $2 }
END {
    # heaps with a tail: walk up from each window base
    for (i = 2; i <= n; i++) {
        if (!(anonp(i, "---p") && e[i] % W == 0 && size[i] < W)) continue
        base = e[i] - W
        # lowest mapping of an unbroken run of writable anonymous mappings ending at the tail
        j = i - 1; lowest = 0
        while (j >= 1 && anonp(j, "rw-p") && e[j] == s[j + 1]) { lowest = j; if (s[j] <= base) break; j-- }
        if (!lowest || s[lowest] > base) continue
        setc(i, "arena_reserve")
        for (k = lowest; k < i; k++) setc(k, "arena_heap")
        if (s[lowest] < base) setc(lowest, "arena_heap_mixed")
    }
    for (i = 1; i <= n; i++)
        if (cls[i] == "" && anonp(i, "rw-p") && s[i] % W == 0 && size[i] == W) setc(i, "arena_heap")
    for (i = 1; i <= n; i++) {
        if (cls[i] != "") continue
        touch = (i > 1 && e[i - 1] == s[i])
        nm = name[i]; b = nm; sub(/.*\//, "", b); sub(/ \(deleted\)$/, "", b)
        if (nm == "[heap]") c = "main_heap"
        else if (nm == "[stack]") c = "main_stack"
        else if (substr(nm, 1, 5) == "[anon") c = "anon_named"
        else if (substr(nm, 1, 1) == "[") c = "kernel"
        else if (nm != "") {
            if (substr(perm[i], 4, 1) == "s") c = "file_shared"
            else if (b == "postfiatd") c = "binary"
            else if (b ~ /\.so(\.[0-9]+)*$/) c = "library"
            else c = "file_other"
        }
        else if (substr(perm[i], 4, 1) != "p") c = "file_shared"
        else if (perm[i] == "rw-p" && touch && anonp(i - 1, "---p") && (cls[i - 1] == "" || cls[i - 1] == "anon_noaccess") && size[i - 1] <= 64) {
            c = "thread_stack"; setc(i - 1, "stack_guard")
        }
        else if (perm[i] == "rw-p" && touch && substr(name[i - 1], 1, 1) == "/" && substr(perm[i - 1], 4, 1) == "p") c = "file_bss"
        else if (perm[i] == "---p") c = "anon_noaccess"
        else c = "anon_other"
        setc(i, c)
    }
    for (i = 1; i <= n; i++) {
        c = cls[i]; cnt[c]++; S[c] += size[i]; R[c] += rss[i]; P[c] += pss[i]; D[c] += pd[i]; SW[c] += swap[i]; A[c] += ahp[i]
    }
    m = split("binary library file_shared file_other file_bss main_heap arena_heap arena_heap_mixed arena_reserve thread_stack stack_guard anon_named anon_other anon_noaccess main_stack kernel", order, " ")
    for (k = 1; k <= m; k++) {
        c = order[k]
        printf "%s,%d,%d,%d,%d,%d,%d,%d,%d\n", c, cnt[c], S[c], R[c], P[c], D[c], SW[c], A[c], R[c] + SW[c]
    }
}
