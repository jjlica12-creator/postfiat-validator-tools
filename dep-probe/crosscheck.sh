#!/usr/bin/env bash
# crosscheck.sh SNAPSHOT_DIR
# Independent check of a dep_probe snapshot with curl, openssl, jq and chronyc only
# (no Python). Prints MATCH / MISMATCH / INFO lines; exit 1 if any MISMATCH.
# Timings are measured at a different moment, so they are compared by side of the
# WARN threshold, not by value. Read-only: one request per endpoint and tool.
set -u
S="${1:?usage: crosscheck.sh SNAPSHOT_DIR}"
VL_CMD="${VL_CMD:-sudo docker exec postfiatd curl -s -m 10 localhost:5005 -d {\"method\":\"validator_list_sites\"}}"
mm=0
cmp() { # label tool_value independent_value
  if [ "$2" = "$3" ]; then echo "MATCH    $1: tool='$2' independent='$3'"; else echo "MISMATCH $1: tool='$2' independent='$3'"; mm=$((mm+1)); fi
}
side() { awk -v v="$1" -v t="$2" 'BEGIN{ if (v=="" || v=="null") print "none"; else print (v+0 < t+0) ? "under" : "over" }'; }

n=$(jq '.endpoints | length' "$S/endpoints.json")
for i in $(seq 0 $((n-1))); do
  name=$(jq -r ".endpoints[$i].name" "$S/endpoints.json")
  url=$(jq -r ".endpoints[$i].url" "$S/endpoints.json")
  host=$(printf '%s' "$url" | sed -E 's#^https?://([^/:]+).*#\1#')
  echo "$ curl -s -o /dev/null -m 10 -w '%{http_code} %{time_namelookup} %{time_connect} %{time_appconnect}' $url"
  out=$(curl -s -o /dev/null -m 10 -w '%{http_code} %{time_namelookup} %{time_connect} %{time_appconnect}' "$url")
  echo "$out"
  set -- $out
  cmp "$name http status" "$(jq -r ".endpoints[$i].http_status" "$S/endpoints.json")" "$1"
  c_dns=$(awk -v a="$2" 'BEGIN{printf "%.1f", a*1000}')
  c_conn=$(awk -v a="$4" 'BEGIN{printf "%.1f", a*1000}')   # appconnect = DNS + TCP + TLS
  t_dns=$(jq -r ".endpoints[$i].dns_ms" "$S/endpoints.json")
  t_conn=$(jq -r ".endpoints[$i] | ((.tcp_ms + (.tls_ms // 0)) * 10 | round / 10)" "$S/endpoints.json")
  echo "INFO     $name timings ms: tool dns=$t_dns tcp+tls=$t_conn; curl dns=$c_dns dns+tcp+tls=$c_conn"
  cmp "$name dns side of 500 ms" "$(side "$t_dns" 500)" "$(side "$c_dns" 500)"
  cmp "$name connect side of 1500 ms" "$(side "$t_conn" 1500)" "$(side "$c_conn" 1500)"
  if [ "$(jq -r ".endpoints[$i].https" "$S/endpoints.json")" = "true" ]; then
    echo "$ openssl s_client -connect $host:443 -servername $host </dev/null 2>/dev/null | openssl x509 -noout -enddate"
    end=$(openssl s_client -connect "$host:443" -servername "$host" </dev/null 2>/dev/null | openssl x509 -noout -enddate)
    echo "$end"
    cmp "$name certificate notAfter" "$(jq -r ".endpoints[$i].cert_not_after" "$S/endpoints.json")" "${end#notAfter=}"
  fi
done

echo "$ <validator_list_sites RPC> | jq -r '.result.validator_sites[] | \"\\(.uri) \\(.last_refresh_status) \\(.refresh_interval_min) \\(.last_refresh_time)\"'"
live=$($VL_CMD | jq -r '.result.validator_sites[] | "\(.uri) \(.last_refresh_status) \(.refresh_interval_min) \(.last_refresh_time)"')
echo "$live"
echo "INFO     snapshot refresh time: $(jq -r '.validator_sites[0].last_refresh_time' "$S/vl_sites.json") (a refresh happens every interval, so the live time may be newer)"
cmp "validator-list site uri" "$(jq -r '.validator_sites[0].uri' "$S/vl_sites.json")" "$(echo "$live" | head -n1 | cut -d' ' -f1)"
cmp "validator-list refresh interval" "$(jq -r '.validator_sites[0].refresh_interval_min' "$S/vl_sites.json")" "$(echo "$live" | head -n1 | cut -d' ' -f3)"
ok() { case "$1" in accepted|same_sequence) echo ok;; *) echo "not-ok($1)";; esac; }
cmp "validator-list refresh status class" "$(ok "$(jq -r '.validator_sites[0].last_refresh_status' "$S/vl_sites.json")")" "$(ok "$(echo "$live" | head -n1 | cut -d' ' -f2)")"

echo "$ grep -c '^nameserver' /run/systemd/resolve/resolv.conf"
rn=$(grep -c '^nameserver' /run/systemd/resolve/resolv.conf); echo "$rn"
cmp "upstream resolver count" "$(jq -r '.checks[] | select(.id=="dns.resolvers").detail' "$S/result.json" | sed -E 's/^([0-9]+) upstream.*/\1/')" "$rn"

echo "$ chronyc tracking | grep -E 'Leap status|System time'"
tr=$(chronyc tracking | grep -E 'Leap status|System time'); echo "$tr"
cmp "leap status" "$(awk -F': ' '/Leap status/{print $2}' "$S/chrony_tracking.txt")" "$(echo "$tr" | awk -F': ' '/Leap status/{print $2}')"
cmp "clock offset side of 0.1 s" "$(side "$(awk '/System time/{print $4}' "$S/chrony_tracking.txt")" 0.1)" "$(side "$(echo "$tr" | awk '/System time/{print $4}')" 0.1)"
echo "$ timedatectl show -p NTPSynchronized --value"
ts=$(timedatectl show -p NTPSynchronized --value); echo "$ts"
cmp "time.sync PASS agrees with timedatectl" "$(jq -r '.checks[] | select(.id=="time.sync").status' "$S/result.json")" "$([ "$ts" = yes ] && echo PASS || echo not-synchronised)"
echo "$ chronyc -n sources | awk '/^\\^/ && \$5 != \"0\"' | wc -l    (and total rows)"
sr=$(chronyc -n sources | awk '/^\^/ && $5 != "0"' | wc -l | tr -d ' '); st=$(chronyc -n sources | grep -c '^\^'); echo "$sr reachable of $st"
cmp "time sources listed/reachable" "$(jq -r '.checks[] | select(.id=="time.sources").detail' "$S/result.json" | sed -E 's/^([0-9]+) source\(s\) listed, ([0-9]+) reachable.*/\2 of \1/')" "$sr of $st"

echo "crosscheck: $mm MISMATCH"
[ "$mm" -eq 0 ]
