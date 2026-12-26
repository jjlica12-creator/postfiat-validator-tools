# second-opinion.awk - count the main figures of a comparison a second way, without the tool.
#
#   awk -f second-opinion.awk OLD.json SERIES.jsonl
#
# OLD.json is one saved get_counts answer (any layout), SERIES.jsonl is what host-series.sh
# wrote (one sample per line).  For a fixed list of counters it prints
#   name,first,later low,later high,last,change
# where first comes from OLD.json and the rest from the series; for the process memory lines
# first is the first sample of the series and the rest are the samples after it.  The same
# six columns can be cut out of the tool's CSV and compared (reproduce.sh does that).
# It shares no code with countsgrowth.py: values are found by plain text search.
# It takes the samples in the order of the file, which host-series.sh writes in time order
# (the tool sorts by uptime instead), and it skips lines without a successful answer.

function val(s, key,    k, i, rest) {
    k = "\"" key "\":"
    i = index(s, k)
    if (!i) return ""
    rest = substr(s, i + length(k))
    sub(/^ */, "", rest)
    sub(/^"/, "", rest)
    if (!match(rest, /^-?[0-9]+/)) return ""
    return substr(rest, 1, RLENGTH) + 0
}
function objects(s,    total, rest) {
    total = 0
    rest = s
    while (match(rest, /"[A-Za-z_]+::[^"]*": *[0-9]+/)) {
        piece = substr(rest, RSTART, RLENGTH)
        rest = substr(rest, RSTART + RLENGTH)
        if (piece ~ /^"CachedView::/) continue
        sub(/^.*: */, "", piece)
        total += piece
    }
    return total
}
function seconds(s,    i, rest, n, parts, j, w, t) {
    i = index(s, "\"uptime\":")
    rest = substr(s, i + 9)
    sub(/^ *"/, "", rest)
    sub(/".*$/, "", rest)
    n = split(rest, parts, ", ")
    t = 0
    for (j = 1; j <= n; j++) {
        split(parts[j], w, " ")
        if (w[2] ~ /^year/) t += w[1] * 31536000
        else if (w[2] ~ /^day/) t += w[1] * 86400
        else if (w[2] ~ /^hour/) t += w[1] * 3600
        else if (w[2] ~ /^minute/) t += w[1] * 60
        else if (w[2] ~ /^second/) t += w[1]
    }
    return t
}
BEGIN {
    nk = split("ripple::STValidation ripple::Ledger ripple::SHAMapInnerNode ripple::STBlob ripple::HashRouter::Entry CachedView::hit AL_size treenode_cache_size treenode_track_size fullbelow_size dbKBTotal dbKBLedger dbKBTransaction node_writes node_written_bytes", keys, " ")
    nm = split("VmRSS VmSwap VmData", mems, " ")
}
FNR == 1 { file++ }
file == 1 { old = old $0; next }
file == 2 && index($0, "\"response\":{") && index($0, "\"status\":\"success\"") {
    n++
    up = seconds($0)
    if (n == 1) upfirst = up
    uplast = up
    for (i = 1; i <= nk; i++) {
        v = val($0, keys[i])
        if (n == 1 || v < lo[i]) lo[i] = v
        if (n == 1 || v > hi[i]) hi[i] = v
        last[i] = v
    }
    o = objects($0)
    if (n == 1 || o < olo) olo = o
    if (n == 1 || o > ohi) ohi = o
    olast = o
    for (i = 1; i <= nm; i++) {
        v = val($0, mems[i])
        if (n == 1) mfirst[i] = v
        else {
            if (n == 2 || v < mlo[i]) mlo[i] = v
            if (n == 2 || v > mhi[i]) mhi[i] = v
        }
        mlast[i] = v
    }
    rs = val($0, "VmRSS") + val($0, "VmSwap")
    if (n == 1) rsfirst = rs
    else {
        if (n == 2 || rs < rslo) rslo = rs
        if (n == 2 || rs > rshi) rshi = rs
    }
    rslast = rs
}
END {
    printf "samples in the series: %d\n", n
    printf "uptime of the old answer: %d s, of the first sample: %d s, of the last sample: %d s\n", seconds(old), upfirst, uplast
    printf "span old answer to last sample: %d s\n", uplast - seconds(old)
    for (i = 1; i <= nk; i++) {
        f = val(old, keys[i])
        printf "%s,%.0f,%.0f,%.0f,%.0f,%.0f\n", keys[i], f, lo[i], hi[i], last[i], last[i] - f
    }
    f = objects(old)
    printf "(all counted classes together),%.0f,%.0f,%.0f,%.0f,%.0f\n", f, olo, ohi, olast, olast - f
    for (i = 1; i <= nm; i++)
        printf "%s,%.0f,%.0f,%.0f,%.0f,%.0f\n", mems[i], mfirst[i], mlo[i], mhi[i], mlast[i], mlast[i] - mfirst[i]
    printf "VmRSS+VmSwap,%.0f,%.0f,%.0f,%.0f,%.0f\n", rsfirst, rslo, rshi, rslast, rslast - rsfirst
}
