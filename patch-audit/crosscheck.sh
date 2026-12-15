#!/usr/bin/env bash
# Independent cross-check of a patch_audit.py result with plain read-only shell commands.
# Usage: sudo ./crosscheck.sh result.json [container]     (needs jq; changes nothing)
# Each line: MATCH or MISMATCH, the value from the JSON, the value read by the shell.
set -u
J="${1:?result.json}"; C="${2:-postfiatd}"
export LC_ALL=C
bad=0
cmp() { # name tool_value shell_value
  if [ "$2" = "$3" ]; then echo "MATCH    $1: tool=[$2] shell=[$3]"; else echo "MISMATCH $1: tool=[$2] shell=[$3]"; bad=$((bad+1)); fi
}
q() { jq -r "$1" "$J"; }
chk() { q ".checks[] | select(.id==\"$1\") | $2"; }

# C01 reboot flag, time, packages
if [ -e /var/run/reboot-required ]; then s_p=true; else s_p=false; fi
cmp C01.pending "$(chk C01_reboot_pending .data.pending)" "$s_p"
if [ "$s_p" = true ]; then
  cmp C01.since "$(chk C01_reboot_pending .data.since)" "$(date -u -d "@$(stat -c %Y /var/run/reboot-required)" +%Y-%m-%dT%H:%M:%SZ)"
  cmp C01.packages "$(chk C01_reboot_pending '.data.packages|join(",")')" "$(sort -u /var/run/reboot-required.pkgs | paste -sd, -)"
fi
# C02 kernels
cmp C02.running "$(chk C02_kernel_current .data.running)" "$(uname -r)"
flav="$(uname -r | sed -E 's/^[0-9.]+-[0-9]+-//')"
cmp C02.newest_installed "$(chk C02_kernel_current .data.newest_installed)" \
  "$(dpkg -l 'linux-image-[0-9]*' | awk '$1=="ii"{print $2}' | sed 's/^linux-image-//' | grep -- "-${flav}\$" | sort -V | tail -n 1)"
# C03 / C04 pending upgrades
up="$(apt list --upgradable 2>/dev/null | grep 'upgradable from')"
cmp C03.security_count "$(chk C03_security_updates .data.count)" "$(printf '%s\n' "$up" | awk -F'[/ ]' 'NF && $2 ~ /-security/' | wc -l | tr -d ' ')"
cmp C03.security_packages "$(chk C03_security_updates '.data.packages|join(",")')" "$(printf '%s\n' "$up" | awk -F'[/ ]' 'NF && $2 ~ /-security/{print $1}' | paste -sd, -)"
cmp C04.other_count "$(chk C04_other_updates .data.count)" "$(printf '%s\n' "$up" | awk -F'[/ ]' 'NF && $2 !~ /-security/' | wc -l | tr -d ' ')"
# C05 package lists
cmp C05.last_update "$(chk C05_package_lists_fresh .data.last_update)" "$(date -u -d "@$(stat -c %Y /var/lib/apt/periodic/update-success-stamp)" +%Y-%m-%dT%H:%M:%SZ)"
# C06 unattended-upgrades: read the config files directly, not apt-config dump
conf() { grep -rhE "^\s*$1" /etc/apt/apt.conf.d/ | tail -n 1 | sed -E 's/.*"(.*)";.*/\1/'; }
if [ "$(conf 'APT::Periodic::Unattended-Upgrade')" = 1 ] && [ "$(conf 'APT::Periodic::Update-Package-Lists')" = 1 ] \
   && [ "$(systemctl is-enabled apt-daily.timer)/$(systemctl is-active apt-daily.timer)" = enabled/active ] \
   && [ "$(systemctl is-enabled apt-daily-upgrade.timer)/$(systemctl is-active apt-daily-upgrade.timer)" = enabled/active ] \
   && grep -rhE '^\s*"\$\{distro_id\}:\$\{distro_codename\}-security";' /etc/apt/apt.conf.d/ >/dev/null; then s_uu=true; else s_uu=false; fi
cmp C06.enabled "$(chk C06_unattended_upgrades .data.enabled)" "$s_uu"
cmp C06.allowed_origin_count "$(chk C06_unattended_upgrades '.data.allowed|length')" \
  "$(sed -n '/^Unattended-Upgrade::Allowed-Origins {/,/^};/p' /etc/apt/apt.conf.d/50unattended-upgrades | grep -cE '^\s*"')"
# C07 automatic reboot
if grep -rhE '^\s*Unattended-Upgrade::Automatic-Reboot\s+"(true|1|yes)"' /etc/apt/apt.conf.d/ >/dev/null; then s_ar=true; else s_ar=false; fi
cmp C07.automatic_reboot "$(chk C07_automatic_reboot .data.automatic_reboot)" "$s_ar"
# C08 Docker engine package and live-restore
pkg="$(chk C08_docker_auto_upgrade .data.package)"
cmp C08.installed "$(chk C08_docker_auto_upgrade .data.installed)" "$(dpkg-query -W -f '${Version}' "$pkg")"
cmp C08.candidate "$(chk C08_docker_auto_upgrade .data.candidate)" "$(apt-cache policy "$pkg" | awk '/Candidate:/{print $2}')"
cmp C08.live_restore "$(chk C08_docker_auto_upgrade .data.live_restore)" "$(docker info 2>/dev/null | awk -F': ' '/Live Restore Enabled/{print $2}')"
if grep -rhE '^\s*"' <(sed -n '/^Unattended-Upgrade::Package-Blacklist {/,/^};/p' /etc/apt/apt.conf.d/50unattended-upgrades) >/dev/null; then s_bl=nonempty; else s_bl=empty; fi
cmp C08.blacklist "$( [ "$(chk C08_docker_auto_upgrade .data.blacklisted)" = false ] && echo empty || echo nonempty)" "$s_bl"
cmp C08.in_security_pocket "$(chk C08_docker_auto_upgrade '.data.auto_pockets|join(",")')" \
  "$(apt-cache madison "$pkg" | awk -F'|' '{print $3}' | grep -oE '[a-z]+-security' | sort -u | sed 's/^/Ubuntu:/' | paste -sd, -)"
# C09 containerd and docker.service dependencies
pkg9="$(chk C09_containerd_auto_upgrade .data.package)"
cmp C09.installed "$(chk C09_containerd_auto_upgrade .data.installed)" "$(dpkg-query -W -f '${Version}' "$pkg9")"
if systemctl cat docker.service 2>/dev/null | grep -E '^(Requires|BindsTo|PartOf)=' | grep -q containerd.service; then s_c=coupled; else s_c=not-coupled; fi
cmp C09.docker_requires_containerd "$(chk C09_containerd_auto_upgrade .reason | grep -q 'does not require' && echo not-coupled || echo coupled)" "$s_c"
# C10 needrestart
cmp C10.installed "$(chk C10_needrestart .data.installed)" "$(dpkg -s needrestart 2>/dev/null | grep -q '^Status: install ok installed' && echo true || echo false)"
cmp C10.docker_excluded "$(chk C10_needrestart '.data.docker_excluded_by|join(",")')" \
  "$(grep -hE '^\s*qr\(\^docker\)\s*=>\s*0' /etc/needrestart/needrestart.conf | sed -E 's/.*qr\((.*)\).*/\1/' | paste -sd, -)"
cmp C10.restart_mode_set "$(chk C10_needrestart .data.mode_is_default)" "$(grep -qE '^\s*\$nrconf\{restart\}' /etc/needrestart/needrestart.conf /etc/needrestart/conf.d/*.conf 2>/dev/null && echo false || echo true)"
# C11 container
cmp C11.policy "$(chk C11_container_restart_policy .data.policy)" "$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$C")"
cmp C11.started_at "$(chk C11_container_restart_policy .data.started_at)" "$(docker inspect -f '{{.State.StartedAt}}' "$C" | cut -c1-19)Z"
# C12 upgrade activity
snap="$(date -u -d "$(q .snapshot_time)" +%s)"
hist="$( (for f in $(ls -tr /var/log/apt/history.log*); do case "$f" in *.gz) zcat "$f";; *) cat "$f";; esac; done) )"
cmp C12.transactions_30d "$(chk C12_upgrade_activity .data.transactions_30d)" \
  "$(printf '%s\n' "$hist" | awk -v s="$snap" '/^Start-Date:/{cmd="date -u -d \""$2" "$3"\" +%s"; cmd | getline t; close(cmd); if (s-t <= 30*86400) n++} END{print n+0}')"
cmp C12.unattended_30d "$(chk C12_upgrade_activity .data.unattended_transactions_30d)" \
  "$(printf '%s\n' "$hist" | awk -v s="$snap" '/^Start-Date:/{cmd="date -u -d \""$2" "$3"\" +%s"; cmd | getline t; close(cmd); ok=(s-t <= 30*86400)} /^Commandline:.*unattended-upgrade/{if (ok) n++} END{print n+0}')"
cmp C12.runtime_upgrades "$(chk C12_upgrade_activity '.data.runtime_package_upgrades|length')" \
  "$(printf '%s\n' "$hist" | grep '^Upgrade:' | grep -cE '(^Upgrade: |, )(docker\.io|docker-ce|moby-engine|containerd|containerd\.io|runc):')"
cmp C12.last_unattended_run "$(chk C12_upgrade_activity .data.last_unattended_run)" \
  "$(grep 'INFO Starting unattended upgrades script' /var/log/unattended-upgrades/unattended-upgrades.log | awk -v s="$(q .snapshot_time | tr 'T' ' ' | tr -d 'Z')" '($1" "substr($2,1,8)) <= s' | tail -n 1 | awk '{print $1"T"substr($2,1,8)"Z"}')"
# worst status -> exit code
cmp exit_code "$(q .exit_code)" "$(q '[.checks[].status] | if index("FAIL") then 2 elif (index("WARN") or index("UNKNOWN")) then 1 else 0 end')"
echo "crosscheck: $bad mismatch(es)"
[ "$bad" -eq 0 ]
