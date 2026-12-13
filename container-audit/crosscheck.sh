#!/usr/bin/env bash
# crosscheck.sh <container> <audit.json>
# Re-derives every audit row with a second method (docker inspect -f Go
# templates and stat) and compares it with the auditor's JSON (read by jq).
# Read-only: only `docker inspect`, `stat` and `jq`.  Needs root for docker/stat.
set -u
C=${1:?container}; J=${2:?audit json}
fails=0
di() { echo "+ docker inspect -f '$1' $C" >&2; docker inspect -f "$1" "$C"; }
cmp_row() { # check  second_method_value  auditor_value
  local res=MATCH; [ "$2" == "$3" ] || { res=MISMATCH; fails=$((fails+1)); }
  printf '%-15s | %-40s | %-40s | %s\n' "$1" "$2" "$3" "$res"
}
av() { jq -r --arg c "$1" ".checks[] | select(.check==\$c) | $2" "$J"; }
printf '%-15s | %-40s | %-40s | %s\n' check docker_inspect_-f auditor_json result

cmp_row state          "$(di '{{.State.Status}}')"                         "$(av state .value)"
cmp_row restart_policy "$(di '{{.HostConfig.RestartPolicy.Name}}')"        "$(av restart_policy .value)"
cmp_row log_rotation   "$(di '{{.HostConfig.LogConfig.Type}} max-size={{index .HostConfig.LogConfig.Config "max-size"}} max-file={{index .HostConfig.LogConfig.Config "max-file"}}')" \
                       "$(av log_rotation '.value | sub(" \\(budget.*$"; "")')"
LP=$(di '{{.LogPath}}'); echo "+ stat -c %s <LogPath>" >&2
# The json log is live and append-only between rotations, so the second read is
# a little later and may be a few KB bigger. MATCH = same file, grew 0..1 MiB, and
# both reads are on the same side of max-size (the thing the check decides).
S2=$(stat -c %s "$LP"); S1=$(av json_log_size .value)
MS=$(numfmt --from=iec "$(di '{{index .HostConfig.LogConfig.Config "max-size"}}' | tr a-z A-Z)" 2>/dev/null || echo 0)
D=$((S2 - S1)); res=MATCH
if [ "$D" -lt 0 ] || [ "$D" -gt 1048576 ] || { [ "$MS" -gt 0 ] && [ $((S1 > MS)) -ne $((S2 > MS)) ]; }; then res=MISMATCH; fails=$((fails+1)); fi
printf '%-15s | %-40s | %-40s | %s\n' json_log_size "$S2 (later read, +$D B)" "$S1 (max-size $MS)" "$res"
cmp_row memory_limit   "$(di '{{.HostConfig.Memory}}')"                    "$(av memory_limit .value)"
cmp_row cpu_limit      "$(di '{{.HostConfig.NanoCpus}}/{{.HostConfig.CpuQuota}}')" "$(av cpu_limit '.value|tostring')/0"
HC=$(di '{{if .Config.Healthcheck}}{{json .Config.Healthcheck.Test}}{{else}}none{{end}}')
cmp_row healthcheck    "$HC"                                               "$(av healthcheck .value)"
cmp_row privileged     "$(di '{{.HostConfig.Privileged}}')"                "$(av privileged .value)"
cmp_row cap_add        "$(di '{{if .HostConfig.CapAdd}}{{len .HostConfig.CapAdd}}{{else}}0{{end}}')"                "$(av cap_add '.value|length')"
cmp_row network_mode   "$(di '{{.HostConfig.NetworkMode}}')"               "$(av network_mode .value)"
PB=$(di '{{range $p,$b := .HostConfig.PortBindings}}{{range $b}}{{$p}}->{{if .HostIp}}{{.HostIp}}{{else}}0.0.0.0{{end}}:{{.HostPort}} {{end}}{{end}}' | tr ' ' '\n' | sed '/^$/d' | sort | paste -sd, -)
cmp_row admin_ports    "$PB"                                               "$(av admin_ports '.value|sort|join(",")')"
PUB=$(echo "$PB" | tr ',' '\n' | grep -E '^(5005|6005|6006|50051)/tcp->0\.0\.0\.0' | wc -l)
cmp_row admin_public_n "$PUB"                                              "$(av admin_ports 'if .status=="FAIL" then "≥1" else "0" end')"
MT=$(di '{{range .Mounts}}{{.Destination}}={{.RW}} {{end}}' | tr ' ' '\n' | sed '/^$/d' | sort | paste -sd, -)
cmp_row mounts_rw      "$MT"                                               "$(av mounts '[.value[]|"\(.dst)=\(.rw)"]|sort|join(",")')"
ANON=$(di '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}} {{end}}{{end}}' | tr ' ' '\n' | grep -cE '^[0-9a-f]{64}$')
cmp_row mounts_anon_n  "$ANON"                                             "$(av mounts '[.value[]|select(.note|startswith("anonymous"))]|length')"
cmp_row image_pin      "$(di '{{.Config.Image}} (running {{printf "%.19s" .Image}})')" "$(av image_pin .value)"
cmp_row restart_count  "$(di '{{.RestartCount}}')"                         "$(av restart_count .value)"
cmp_row oom_killed     "$(di '{{.State.OOMKilled}}')"                      "$(av oom_killed .value)"
echo "CROSSCHECK: $fails mismatch(es)"
exit $((fails>0))
