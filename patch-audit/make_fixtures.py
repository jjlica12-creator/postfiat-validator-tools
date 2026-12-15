#!/usr/bin/env python3
"""Writes fixtures/clean/ (a synthetic healthy host snapshot) and fixtures/cases.json.
Each case replaces or removes files of the clean snapshot (null = remove) and lists the
checks expected to be non-PASS plus the expected exit code. All data is synthetic."""
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = 1800000000  # fixed "now" so ages are deterministic (2027-01-15T08:00:00Z)
DAY = 86400

SRC = """Package files:
 100 /var/lib/dpkg/status
     release a=now
 500 http://security.ubuntu.com/ubuntu noble-security/universe amd64 Packages
     release v=24.04,o=Ubuntu,a=noble-security,n=noble,l=Ubuntu,c=universe,b=amd64
     origin security.ubuntu.com
 500 http://security.ubuntu.com/ubuntu noble-security/main amd64 Packages
     release v=24.04,o=Ubuntu,a=noble-security,n=noble,l=Ubuntu,c=main,b=amd64
     origin security.ubuntu.com
 500 http://archive.ubuntu.com/ubuntu noble-updates/universe amd64 Packages
     release v=24.04,o=Ubuntu,a=noble-updates,n=noble,l=Ubuntu,c=universe,b=amd64
     origin archive.ubuntu.com
 500 http://archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages
     release v=24.04,o=Ubuntu,a=noble-updates,n=noble,l=Ubuntu,c=main,b=amd64
     origin archive.ubuntu.com
 500 http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages
     release v=24.04,o=Ubuntu,a=noble,n=noble,l=Ubuntu,c=universe,b=amd64
     origin archive.ubuntu.com
 500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages
     release v=24.04,o=Ubuntu,a=noble,n=noble,l=Ubuntu,c=main,b=amd64
     origin archive.ubuntu.com
Pinned packages:
"""
SRC_DOCKER_REPO = SRC.replace("Pinned packages:\n", """ 500 https://download.docker.com/linux/ubuntu noble/stable amd64 Packages
     release o=Docker,a=noble,l=Docker CE,c=stable,b=amd64
     origin download.docker.com
Pinned packages:
""")


def policy(docker_candidate="29.1.3-0ubuntu3", containerd_candidate="2.2.1-0ubuntu1"):
    out = "docker.io:\n  Installed: 29.1.3-0ubuntu3\n  Candidate: %s\n  Version table:\n" % docker_candidate
    if docker_candidate != "29.1.3-0ubuntu3":
        out += "     %s 500\n        500 http://security.ubuntu.com/ubuntu noble-security/universe amd64 Packages\n" % docker_candidate
    out += (" *** 29.1.3-0ubuntu3 500\n"
            "        500 http://archive.ubuntu.com/ubuntu noble-updates/universe amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n"
            "     24.0.7-0ubuntu4 500\n"
            "        500 http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages\n")
    out += "containerd:\n  Installed: 2.2.1-0ubuntu1\n  Candidate: %s\n  Version table:\n" % containerd_candidate
    if containerd_candidate != "2.2.1-0ubuntu1":
        out += "     %s 500\n        500 http://security.ubuntu.com/ubuntu noble-security/main amd64 Packages\n" % containerd_candidate
    out += (" *** 2.2.1-0ubuntu1 500\n"
            "        500 http://archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n")
    out += ("runc:\n  Installed: 1.3.4-0ubuntu1\n  Candidate: 1.3.4-0ubuntu1\n  Version table:\n"
            " *** 1.3.4-0ubuntu1 500\n"
            "        500 http://archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages\n"
            "        100 /var/lib/dpkg/status\n")
    return out


POLICY_DOCKER_CE = """docker-ce:
  Installed: 5:29.1.3-1~ubuntu.24.04~noble
  Candidate: 5:29.2.0-1~ubuntu.24.04~noble
  Version table:
     5:29.2.0-1~ubuntu.24.04~noble 500
        500 https://download.docker.com/linux/ubuntu noble/stable amd64 Packages
 *** 5:29.1.3-1~ubuntu.24.04~noble 500
        500 https://download.docker.com/linux/ubuntu noble/stable amd64 Packages
        100 /var/lib/dpkg/status
containerd.io:
  Installed: 2.2.1-1
  Candidate: 2.2.1-1
  Version table:
 *** 2.2.1-1 500
        500 https://download.docker.com/linux/ubuntu noble/stable amd64 Packages
        100 /var/lib/dpkg/status
"""


def apt_config(update="1", uu="1", reboot=None, blacklist=(), origins=True):
    out = 'APT::Periodic "";\nAPT::Periodic::Update-Package-Lists "%s";\n' % update
    out += 'APT::Periodic::Unattended-Upgrade "%s";\nUnattended-Upgrade "";\n' % uu
    out += 'Unattended-Upgrade::Allowed-Origins "";\n'
    if origins:
        out += 'Unattended-Upgrade::Allowed-Origins:: "${distro_id}:${distro_codename}";\n'
        out += 'Unattended-Upgrade::Allowed-Origins:: "${distro_id}:${distro_codename}-security";\n'
        out += 'Unattended-Upgrade::Allowed-Origins:: "${distro_id}ESM:${distro_codename}-infra-security";\n'
    if blacklist:
        out += 'Unattended-Upgrade::Package-Blacklist "";\n'
        for b in blacklist:
            out += 'Unattended-Upgrade::Package-Blacklist:: "%s";\n' % b
    if reboot:
        out += 'Unattended-Upgrade::Automatic-Reboot "true";\n'
        out += 'Unattended-Upgrade::Automatic-Reboot-Time "%s";\n' % reboot
    return out


def needrestart(docker_excluded=True, mode=None):
    out = "# needrestart configuration (synthetic)\n#$nrconf{restart} = 'i';\n"
    if mode:
        out += "$nrconf{restart} = '%s';\n" % mode
    out += "$nrconf{override_rc} = {\n    qr(^dbus) => 0,\n    qr(^getty@.+\\.service) => 0,\n"
    out += "    qr(^docker) => 0,\n" if docker_excluded else "    #qr(^docker) => 0,\n"
    out += "};\n"
    return out


def timers(upgrade_state="enabled", upgrade_active="active"):
    return ("Id=apt-daily.timer\nActiveState=active\nUnitFileState=enabled\n\n"
            "Id=apt-daily-upgrade.timer\nActiveState=%s\nUnitFileState=%s\n" % (upgrade_active, upgrade_state))


def stamps(update_age_h=6):
    return "update-stamp %d\nupdate-success-stamp %d\nupgrade-stamp %d\n" % (
        NOW - update_age_h * 3600, NOW - update_age_h * 3600, NOW - 2 * 3600)


def uu_log(last_age_days=0.1):
    import time
    t = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(NOW - int(last_age_days * DAY)))
    return ("%s,101 INFO Starting unattended upgrades script\n"
            "%s,102 INFO Allowed origins are: o=Ubuntu,a=noble, o=Ubuntu,a=noble-security\n"
            "%s,900 INFO No packages found that can be upgraded unattended and no pending auto-removals\n" % (t, t, t))


UPG_HEAD = "Listing...\n"
UPG_SEC = ("libarchive13t64/noble-security 3.7.2-2ubuntu0.10 amd64 [upgradable from: 3.7.2-2ubuntu0.9]\n"
           "openssl/noble-updates,noble-security 3.0.13-0ubuntu3.9 amd64 [upgradable from: 3.0.13-0ubuntu3.8]\n")
UPG_OTHER = ("tmux/noble-updates 3.4-1ubuntu0.3 amd64 [upgradable from: 3.4-1ubuntu0.2]\n"
             "nftables/noble-updates 1.0.9-1ubuntu0.2 amd64 [upgradable from: 1.0.9-1ubuntu0.1]\n"
             "gpg/noble-updates 2.4.4-2ubuntu17.7 amd64 [upgradable from: 2.4.4-2ubuntu17.6]\n")
UPG_DOCKER = "docker.io/noble-security 29.1.3-0ubuntu3.1 amd64 [upgradable from: 29.1.3-0ubuntu3]\n"
UPG_CONTAINERD = "containerd/noble-security 2.2.1-0ubuntu1.1 amd64 [upgradable from: 2.2.1-0ubuntu1]\n"

KERNELS_ONE = "ii \tlinux-image-7.0.0-1018-aws\t7.0.0-1018.19\nii \tlinux-image-aws\t7.0.0-1018.19\n"
KERNELS_TWO = ("ii \tlinux-image-7.0.0-1018-aws\t7.0.0-1018.19\nii \tlinux-image-7.0.0-1021-aws\t7.0.0-1021.22\n"
               "rc \tlinux-image-7.0.0-1030-aws\t7.0.0-1030.1\nii \tlinux-image-7.0.0-1099-generic\t7.0.0-1099.1\n"
               "ii \tlinux-image-aws\t7.0.0-1021.22\n")

HISTORY = """
Start-Date: 2027-01-10  06:54:24
Commandline: /usr/bin/unattended-upgrade
Upgrade: rsyslog:amd64 (8.2312.0-3ubuntu9.6, 8.2312.0-3ubuntu9.7)
End-Date: 2027-01-10  06:54:28

Start-Date: 2027-01-12  10:00:00
Commandline: apt-get install -y jq
Install: jq:amd64 (1.7.1-3)
End-Date: 2027-01-12  10:00:05
"""

CLEAN = {
    "now.txt": "%d\n" % NOW,
    "os-release": 'NAME="Ubuntu"\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\nID=ubuntu\n',
    "uname-r.txt": "7.0.0-1018-aws\n",
    "apt-upgradable.txt": UPG_HEAD + UPG_OTHER,
    "kernels.txt": KERNELS_ONE,
    "apt-config.txt": apt_config(),
    "apt-policy-sources.txt": SRC,
    "apt-policy-runtime.txt": policy(),
    "pkg-needrestart.txt": "ii \n",
    "needrestart.conf": needrestart(),
    "docker-live-restore.txt": "true\n",
    "docker-daemon.json": '{"live-restore": true}\n',
    "docker-unit.txt": "Requires=sysinit.target docker.socket system.slice\nWants=network-online.target containerd.service\nBindsTo=\nPartOf=\n",
    "container.txt": "unless-stopped|2027-01-01T18:14:27.123456789Z\n",
    "apt-history.log": HISTORY,
    "uu-log-tail.txt": uu_log(),
    "timers.txt": timers(),
    "stamps.txt": stamps(),
}

LIVE_OFF = {"docker-live-restore.txt": "false\n", "docker-daemon.json": None, "docker-daemon.json.absent": ""}
COUPLED = "Requires=sysinit.target docker.socket containerd.service\nWants=network-online.target\nBindsTo=\nPartOf=\n"

CASES = [
    {"name": "clean", "files": {}, "expect": {}, "exit": 0},
    {"name": "reboot_pending_5d", "files": {"reboot-required": "*** System restart required ***\n",
                                            "reboot-required.pkgs": "linux-image-7.0.0-1021-aws\nlibc6\n",
                                            "reboot-required.mtime": "%d\n" % (NOW - 5 * DAY)},
     "expect": {"C01_reboot_pending": "WARN"}, "exit": 1},
    {"name": "reboot_pending_45d", "files": {"reboot-required": "*** System restart required ***\n",
                                             "reboot-required.pkgs": "libc6\n",
                                             "reboot-required.mtime": "%d\n" % (NOW - 45 * DAY)},
     "expect": {"C01_reboot_pending": "FAIL"}, "exit": 2},
    {"name": "kernel_behind", "files": {"kernels.txt": KERNELS_TWO},
     "expect": {"C02_kernel_current": "WARN"}, "exit": 1},
    {"name": "security_updates_pending", "files": {"apt-upgradable.txt": UPG_HEAD + UPG_SEC + UPG_OTHER},
     "expect": {"C03_security_updates": "WARN"}, "exit": 1},
    {"name": "package_lists_stale_72h", "files": {"stamps.txt": stamps(72)},
     "expect": {"C05_package_lists_fresh": "WARN"}, "exit": 1},
    {"name": "unattended_upgrades_disabled", "files": dict(LIVE_OFF, **{"apt-config.txt": apt_config(uu="0")}),
     "expect": {"C06_unattended_upgrades": "WARN"}, "exit": 1},
    {"name": "upgrade_timer_disabled", "files": {"timers.txt": timers("disabled", "inactive")},
     "expect": {"C06_unattended_upgrades": "WARN"}, "exit": 1},
    {"name": "automatic_reboot_on", "files": {"apt-config.txt": apt_config(reboot="02:00")},
     "expect": {"C07_automatic_reboot": "FAIL"}, "exit": 2},
    {"name": "docker_exposed_live_restore_off", "files": dict(LIVE_OFF),
     "expect": {"C08_docker_auto_upgrade": "WARN"}, "exit": 1},
    {"name": "docker_upgradable_live_restore_off",
     "files": dict(LIVE_OFF, **{"apt-policy-runtime.txt": policy(docker_candidate="29.1.3-0ubuntu3.1"),
                                "apt-upgradable.txt": UPG_HEAD + UPG_DOCKER + UPG_OTHER}),
     "expect": {"C08_docker_auto_upgrade": "FAIL", "C03_security_updates": "WARN"}, "exit": 2},
    {"name": "docker_upgradable_live_restore_on",
     "files": {"apt-policy-runtime.txt": policy(docker_candidate="29.1.3-0ubuntu3.1"),
               "apt-upgradable.txt": UPG_HEAD + UPG_DOCKER + UPG_OTHER},
     "expect": {"C03_security_updates": "WARN"}, "exit": 1},
    {"name": "docker_upgradable_blacklisted",
     "files": dict(LIVE_OFF, **{"apt-policy-runtime.txt": policy(docker_candidate="29.1.3-0ubuntu3.1"),
                                "apt-upgradable.txt": UPG_HEAD + UPG_DOCKER + UPG_OTHER,
                                "apt-config.txt": apt_config(blacklist=["docker\\.io", "containerd"])}),
     "expect": {"C03_security_updates": "WARN"}, "exit": 1},
    {"name": "docker_ce_origin_not_allowed",
     "files": dict(LIVE_OFF, **{"apt-policy-sources.txt": SRC_DOCKER_REPO, "apt-policy-runtime.txt": POLICY_DOCKER_CE}),
     "expect": {}, "exit": 0},
    {"name": "containerd_exposed_docker_requires_it", "files": {"docker-live-restore.txt": "false\n",
                                                               "docker-daemon.json": None, "docker-daemon.json.absent": "",
                                                               "docker-unit.txt": COUPLED,
                                                               "apt-config.txt": apt_config(blacklist=["docker\\.io"])},
     "expect": {"C09_containerd_auto_upgrade": "WARN"}, "exit": 1},
    {"name": "containerd_upgradable_docker_requires_it",
     "files": dict(LIVE_OFF, **{"docker-unit.txt": COUPLED,
                                "apt-config.txt": apt_config(blacklist=["docker\\.io"]),
                                "apt-policy-runtime.txt": policy(containerd_candidate="2.2.1-0ubuntu1.1"),
                                "apt-upgradable.txt": UPG_HEAD + UPG_CONTAINERD + UPG_OTHER}),
     "expect": {"C09_containerd_auto_upgrade": "FAIL", "C03_security_updates": "WARN"}, "exit": 2},
    {"name": "needrestart_docker_not_excluded", "files": {"needrestart.conf": needrestart(docker_excluded=False)},
     "expect": {"C10_needrestart": "WARN"}, "exit": 1},
    {"name": "needrestart_list_only_mode", "files": {"needrestart.conf": needrestart(docker_excluded=False, mode="l")},
     "expect": {}, "exit": 0},
    {"name": "restart_policy_no", "files": {"container.txt": "no|2027-01-01T18:14:27.123456789Z\n"},
     "expect": {"C11_container_restart_policy": "FAIL"}, "exit": 2},
    {"name": "restart_policy_on_failure", "files": {"container.txt": "on-failure|2027-01-01T18:14:27.123456789Z\n"},
     "expect": {"C11_container_restart_policy": "WARN"}, "exit": 1},
    {"name": "unattended_log_idle_9d", "files": {"uu-log-tail.txt": uu_log(9)},
     "expect": {"C12_upgrade_activity": "WARN"}, "exit": 1},
    {"name": "inputs_missing",
     "files": {"apt-policy-runtime.txt": None, "container.txt": None, "stamps.txt": None, "uname-r.txt": None},
     "expect": {"C02_kernel_current": "UNKNOWN", "C05_package_lists_fresh": "UNKNOWN",
                "C08_docker_auto_upgrade": "UNKNOWN", "C09_containerd_auto_upgrade": "UNKNOWN",
                "C11_container_restart_policy": "UNKNOWN"}, "exit": 1},
    {"name": "live_restore_unreadable", "files": {"docker-live-restore.txt": None, "docker-daemon.json": None},
     "expect": {"C08_docker_auto_upgrade": "UNKNOWN"}, "exit": 1},
]


def main():
    fx = os.path.join(HERE, "fixtures")
    if os.path.isdir(fx):
        shutil.rmtree(fx)
    os.makedirs(os.path.join(fx, "clean"))
    for name, content in CLEAN.items():
        with open(os.path.join(fx, "clean", name), "w") as f:
            f.write(content)
    with open(os.path.join(fx, "cases.json"), "w") as f:
        json.dump(CASES, f, indent=1)
        f.write("\n")
    print("wrote %d clean files and %d cases" % (len(CLEAN), len(CASES)))


if __name__ == "__main__":
    main()
