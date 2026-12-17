#!/bin/bash
# crosscheck.sh SNAPSHOT_DIR [DOCKER_CMD] [CONTAINER]
# Independent re-check of a host-drift snapshot with sha256sum, readlink, stat, uname and
# docker inspect (no Python). Secret files are only stat()ed, never opened.
# Exit 0 = every value matches, 1 = at least one mismatch.
set -u
S="$1/snapshot.json"; DOCKER="${2:-docker}"; C="${3:-postfiatd}"
n=0; bad=0
chk() {  # label independent tool
  n=$((n+1))
  if [ "$2" = "$3" ]; then echo "MATCH    $1  $2"; else echo "MISMATCH $1  independent=$2  snapshot=$3"; bad=$((bad+1)); fi
}
while IFS=$'\t' read -r path want; do
  chk "sha256 $path" "$(sha256sum "$path" 2>/dev/null | awk '{print $1}')" "$want"
done < <(jq -r '.items|to_entries[]|select(.value.kind=="file" and .value.state=="ok" and .value.type=="file")|[.value.path,.value.sha256]|@tsv' "$S")
while IFS=$'\t' read -r path want; do
  chk "link   $path" "$(readlink "$path")" "$want"
done < <(jq -r '.items|to_entries[]|select(.value.kind=="file" and .value.state=="ok" and .value.type=="symlink")|[.value.path,.value.link_target]|@tsv' "$S")
while IFS=$'\t' read -r path want; do
  got=$(stat -c '%a %u %g %s %.9Y' "$path" | awk '{sub(/\./,"",$5); printf "%04d %s %s %s %s", $1,$2,$3,$4,$5}')
  chk "stat   $path (mode uid gid size mtime_ns)" "$got" "$want"
done < <(jq -r '.items|to_entries[]|select(.value.kind=="secret" and .value.state=="ok")|[.value.path,"\(.value.mode) \(.value.uid) \(.value.gid) \(.value.size) \(.value.mtime_ns)"]|@tsv' "$S")
fact() { jq -r --arg k "fact:$1" '.items[$k].value|tostring' "$S"; }
chk "fact kernel.release" "$(uname -r)" "$(fact kernel.release)"
chk "fact docker.server_version" "$($DOCKER version --format '{{.Server.Version}}')" "$(fact docker.server_version)"
chk "fact container.image_id" "$($DOCKER inspect -f '{{.Image}}' "$C")" "$(fact container.image_id)"
chk "fact container.config_image" "$($DOCKER inspect -f '{{.Config.Image}}' "$C")" "$(fact container.config_image)"
chk "fact container.started_at" "$($DOCKER inspect -f '{{.State.StartedAt}}' "$C")" "$(fact container.started_at)"
chk "fact container.restart_count" "$($DOCKER inspect -f '{{.RestartCount}}' "$C")" "$(fact container.restart_count)"
chk "fact container.network_mode" "$($DOCKER inspect -f '{{.HostConfig.NetworkMode}}' "$C")" "$(fact container.network_mode)"
while IFS=$'\t' read -r pattern want; do
  got=$(compgen -G "$pattern" | wc -l | tr -d ' ')
  chk "count  $pattern" "$got" "$want"
done < <(jq -r '.items|to_entries[]|select(.value.kind=="group" and .value.state=="ok")|[(.key|ltrimstr("group:")),(.value.count|tostring)]|@tsv' "$S")
echo "CROSSCHECK: $n checks, $bad mismatch(es)"
[ "$bad" -eq 0 ]
