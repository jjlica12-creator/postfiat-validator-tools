# second-opinion.awk - count the exclusion-fetcher lines without exclfetch.py.
#   awk -f second-opinion.awk debug.log
# Prints counts that the report and the CSV of exclfetch.py must agree with.
# Gaps are measured between "All sources accessible" lines from the time of day in
# nanoseconds, then rounded to whole milliseconds (halves up); a step back over
# midnight adds one day.
function ns(t,   a, frac) {
    split(t, a, /[:.]/)
    frac = substr(a[4] "000000000", 1, 9)
    return (a[1] * 3600 + a[2] * 60 + a[3]) * 1000000000 + frac
}
$4 ~ /^ValidatorExclusionManager:/ {
    part++
    level[substr($4, index($4, ":") + 1)]++
    if ($5 != "RemoteExclusionListFetcher:") other++
}
/ RemoteExclusionListFetcher: Successfully fetched and verified from / { ok++; src[$NF]++ }
/ RemoteExclusionListFetcher: (Error fetching from|Bad HTTP status from|Error reading from|Failed to parse or verify from|Exception starting fetch from) / { fail++ }
/ RemoteExclusionListFetcher: All sources accessible, updating exclusions$/ {
    closing++
    now = ns($2)
    if (closing > 1) {
        if (now < prev) now += 86400000000000
        g = int((now - prev + 500000) / 1000000)
        if (closing == 2 || g < gmin) gmin = g
        if (g > gmax) gmax = g
        if (g > 450000) above++
        gaps++
    }
    prev = now % 86400000000000
    if (closing == 1) first = $1 " " $2
    last = $1 " " $2
}
$4 ~ /^ValidatorExclusionManager:(WRN|ERR)$/ { bad++ }
END {
    printf "lines=%d\npartition_lines=%d\n", NR, part
    for (k in level) printf "level_%s=%d\n", k, level[k]
    printf "fetch_ok_lines=%d\nfetch_failure_lines=%d\nclosing_all_ok_lines=%d\n", ok, fail, closing
    printf "warning_or_error_lines=%d\nmanager_lines=%d\n", bad, other
    for (k in src) printf "source %s=%d\n", k, src[k]
    printf "gaps=%d\ngap_min_ms=%d\ngap_max_ms=%d\ngaps_above_450000_ms=%d\n", gaps, gmin, gmax, above
    printf "first_closing_line=%s\nlast_closing_line=%s\n", first, last
}
