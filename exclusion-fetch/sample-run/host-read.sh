set -o pipefail
F=/var/log/postfiatd/debug.log-20261224-000001
sudo docker exec postfiatd ls -l --time-style=+%Y-%m-%dT%H:%M:%SZ "$F" >&2
sudo docker exec postfiatd cat "$F" | tee >(sha256sum >&2) | nice -n 10 awk '
NR==1 {first=$1" "$2}
{last=$1" "$2}
/[Ee]xclusion/ {n++; p[$4]++; print}
/RemoteExclusionListFetcher: Successfully fetched and verified from / {ok++}
/RemoteExclusionListFetcher: All sources accessible, updating exclusions/ {allok++}
END {
  printf "lines_total=%d\nlines_matching_exclusion=%d\nfirst_stamp=%s\nlast_stamp=%s\nfetch_ok_lines=%d\nall_sources_ok_lines=%d\n", NR, n, first, last, ok, allok > "/dev/stderr"
  for (k in p) printf "partition_level %s=%d\n", k, p[k] > "/dev/stderr"
}'
sleep 1
