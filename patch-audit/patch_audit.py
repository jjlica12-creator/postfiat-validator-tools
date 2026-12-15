#!/usr/bin/env python3
"""patch_audit.py - read-only OS patch and automatic-update risk audit for a
validator host (Ubuntu/Debian with apt, validator in Docker).

  collect  DIR   copy existing host state into DIR (read-only commands only)
  audit    DIR   grade a collected snapshot: PASS / WARN / FAIL / UNKNOWN per check
  run            collect into a temporary directory, audit it, remove the directory
  selftest       offline tests against fixtures/ (no host access)

Never runs apt update/upgrade, never restarts or reconfigures anything.
Exit code: 0 PASS, 1 WARN or UNKNOWN, 2 FAIL, 3 usage or internal error.
Python 3 standard library only.
"""
import argparse
import fnmatch
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOL_VERSION = "1.0.0"
ENGINE_PKGS = ["docker.io", "docker-ce", "moby-engine"]
CONTAINERD_PKGS = ["containerd", "containerd.io"]
RUNTIME_PKGS = ENGINE_PKGS + CONTAINERD_PKGS + ["runc"]
RANK = {"PASS": 0, "UNKNOWN": 1, "WARN": 1, "FAIL": 2}
CHECK_IDS = ["C01_reboot_pending", "C02_kernel_current", "C03_security_updates",
             "C04_other_updates", "C05_package_lists_fresh", "C06_unattended_upgrades",
             "C07_automatic_reboot", "C08_docker_auto_upgrade", "C09_containerd_auto_upgrade",
             "C10_needrestart", "C11_container_restart_policy", "C12_upgrade_activity"]


# ----------------------------------------------------------------- collect
def _run(cmd):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=60, env=dict(os.environ, LC_ALL="C", LANG="C"))
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


def collect(outdir, container):
    """Read existing state only. Every command here is a query."""
    os.makedirs(outdir, exist_ok=True)
    meta = {"tool_version": TOOL_VERSION, "commands": []}

    def put(name, text):
        with open(os.path.join(outdir, name), "w") as f:
            f.write(text)

    def cmd(name, argv):
        rc, out = _run(argv)
        meta["commands"].append({"file": name, "argv": argv, "rc": rc})
        if rc == 0:
            put(name, out)
        return rc, out

    def copy(name, path):
        try:
            with open(path, "r", errors="replace") as f:
                put(name, f.read())
            return True
        except OSError:
            return False

    put("now.txt", "%d\n" % time.time())
    copy("os-release", "/etc/os-release")
    cmd("uname-r.txt", ["uname", "-r"])
    if copy("reboot-required", "/var/run/reboot-required"):
        put("reboot-required.mtime", "%d\n" % os.stat("/var/run/reboot-required").st_mtime)
        copy("reboot-required.pkgs", "/var/run/reboot-required.pkgs")
    cmd("apt-upgradable.txt", ["apt", "list", "--upgradable"])
    cmd("kernels.txt", ["dpkg-query", "-W", "-f",
                        "${db:Status-Abbrev}\t${Package}\t${Version}\n", "linux-image-*"])
    cmd("apt-config.txt", ["apt-config", "dump"])
    cmd("apt-policy-sources.txt", ["apt-cache", "policy"])
    cmd("apt-policy-runtime.txt", ["apt-cache", "policy"] + RUNTIME_PKGS)
    cmd("pkg-needrestart.txt", ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\n", "needrestart"])
    nr = ""
    for path in ["/etc/needrestart/needrestart.conf"] + sorted(glob.glob("/etc/needrestart/conf.d/*.conf")):
        try:
            with open(path, "r", errors="replace") as f:
                nr += f.read() + "\n"
        except OSError:
            pass
    if nr:
        put("needrestart.conf", nr)
    if not copy("docker-daemon.json", "/etc/docker/daemon.json"):
        if os.path.isdir("/etc/docker") and not os.path.exists("/etc/docker/daemon.json"):
            put("docker-daemon.json.absent", "")
    cmd("docker-live-restore.txt", ["docker", "info", "--format", "{{json .LiveRestoreEnabled}}"])
    cmd("docker-unit.txt", ["systemctl", "show", "docker.service",
                            "-p", "Requires,BindsTo,PartOf,Wants"])
    cmd("container.txt", ["docker", "inspect", "--format",
                          "{{.HostConfig.RestartPolicy.Name}}|{{.State.StartedAt}}", container])
    hist = ""
    files = sorted(glob.glob("/var/log/apt/history.log*"),
                   key=lambda p: os.stat(p).st_mtime)
    for path in files:
        try:
            if path.endswith(".gz"):
                with gzip.open(path, "rt", errors="replace") as f:
                    hist += f.read()
            else:
                with open(path, "r", errors="replace") as f:
                    hist += f.read()
        except OSError:
            pass
    if files:
        put("apt-history.log", hist)
    try:
        with open("/var/log/unattended-upgrades/unattended-upgrades.log", "r", errors="replace") as f:
            put("uu-log-tail.txt", "".join(f.readlines()[-400:]))
    except OSError:
        pass
    cmd("timers.txt", ["systemctl", "show", "apt-daily.timer", "apt-daily-upgrade.timer",
                       "-p", "Id,UnitFileState,ActiveState"])
    stamps = ""
    for path in sorted(glob.glob("/var/lib/apt/periodic/*")):
        stamps += "%s %d\n" % (os.path.basename(path), os.stat(path).st_mtime)
    put("stamps.txt", stamps)
    put("collect-meta.json", json.dumps(meta, indent=1) + "\n")
    return meta


# ----------------------------------------------------------------- parsers
def read(snap, name):
    try:
        with open(os.path.join(snap, name), "r", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def parse_os_release(text):
    out = {}
    for line in (text or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def kernel_tuple(s):
    """'7.0.0-1018-aws' -> ((7,0,0,1018), 'aws'); None if not that shape."""
    m = re.match(r"^(\d+(?:\.\d+)*)-(\d+)-(.+)$", s.strip())
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split(".")) + (int(m.group(2)),), m.group(3)


def parse_kernels(text):
    out = []
    for line in (text or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0].startswith("ii"):
            continue
        m = re.match(r"^linux-image-(?:unsigned-)?(\d.*)$", parts[1])
        if m and kernel_tuple(m.group(1)):
            out.append(m.group(1))
    return out


def parse_upgradable(text):
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^(\S+?)/(\S+) (\S+) (\S+) \[upgradable from: (\S+)\]$", line.strip())
        if m:
            out.append({"package": m.group(1), "suites": m.group(2).split(","),
                        "candidate": m.group(3), "installed": m.group(5)})
    return out


def parse_apt_config(text):
    """apt-config dump -> {key: value} and {key: [list values]} for 'Key:: "v";' lines."""
    scalars, lists = {}, {}
    for line in (text or "").splitlines():
        m = re.match(r'^(\S+?)(::)? "(.*)";$', line.strip())
        if not m:
            continue
        key, is_list, val = m.group(1), m.group(2), m.group(3)
        if is_list:
            lists.setdefault(key, []).append(val)
        else:
            scalars[key] = val
    return scalars, lists


def parse_sources(text):
    """apt-cache policy (no args) -> {(url, 'suite/comp'): {o,a,n,l,...}}"""
    out, key = {}, None
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(-?\d+) (\S+) (\S+) (\S+) Packages$", line)
        if m:
            key = (m.group(2), m.group(3))
            continue
        m = re.match(r"^\s+release (.*)$", line)
        if m and key:
            rel = {}
            for part in m.group(1).split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    rel[k] = v
            out[key] = rel
            key = None
    return out


def parse_policy(text):
    """apt-cache policy PKG... -> {pkg: {installed, candidate, versions{ver: [(url,suite)]}}}"""
    out, pkg, ver = {}, None, None
    for line in (text or "").splitlines():
        m = re.match(r"^(\S+):$", line)
        if m:
            pkg = out.setdefault(m.group(1), {"installed": None, "candidate": None, "versions": {}})
            ver = None
            continue
        if pkg is None:
            continue
        m = re.match(r"^  (Installed|Candidate): (.+)$", line)
        if m:
            pkg[m.group(1).lower()] = None if m.group(2) == "(none)" else m.group(2)
            continue
        m = re.match(r"^ (?:\*\*\*|   ) (\S+) -?\d+$", line)
        if m:
            ver = m.group(1)
            pkg["versions"][ver] = []
            continue
        m = re.match(r"^\s+-?\d+ (\S+) (\S+) (\S+) Packages$", line)
        if m and ver is not None:
            pkg["versions"][ver].append((m.group(1), m.group(2)))
    return out


def allowed_patterns(lists, distro_id, codename):
    """Unattended-Upgrade Allowed-Origins / Origins-Pattern -> list of {key: glob}."""
    def sub(s):
        return s.replace("${distro_id}", distro_id).replace("${distro_codename}", codename)
    keymap = {"o": "o", "origin": "o", "a": "a", "archive": "a", "suite": "a",
              "n": "n", "codename": "n", "l": "l", "label": "l", "c": "c", "component": "c"}
    pats = []
    for raw in lists.get("Unattended-Upgrade::Allowed-Origins", []):
        if ":" in raw:
            o, a = sub(raw).split(":", 1)
            pats.append({"o": o, "a": a})
    for raw in lists.get("Unattended-Upgrade::Origins-Pattern", []):
        pat, ok = {}, True
        for part in sub(raw).split(","):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            if k.strip() not in keymap:
                ok = False          # a key this tool cannot evaluate: never claim a match
                break
            pat[keymap[k.strip()]] = v.strip()
        if ok and pat:
            pats.append(pat)
    return pats


def release_allowed(rel, pats):
    for pat in pats:
        if all(fnmatch.fnmatchcase(rel.get(k, ""), v) for k, v in pat.items()):
            return True
    return False


def blacklisted(pkg, blacklist):
    for expr in blacklist:
        try:
            if re.match(expr, pkg):
                return True
        except re.error:
            continue
    return False


def parse_show(text):
    blocks, cur = [], {}
    for line in (text or "").splitlines() + [""]:
        if not line.strip():
            if cur:
                blocks.append(cur)
            cur = {}
        elif "=" in line:
            k, v = line.split("=", 1)
            cur[k] = v
    return blocks


def parse_history(text):
    out, cur = [], {}
    for line in (text or "").splitlines() + [""]:
        if not line.strip():
            if cur.get("Start-Date"):
                out.append(cur)
            cur = {}
        elif ": " in line:
            k, v = line.split(": ", 1)
            cur[k] = v
    return out


def epoch(datestr, fmt):
    import calendar
    return calendar.timegm(time.strptime(datestr, fmt))


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


# ----------------------------------------------------------------- audit
def audit(snap, opts):
    checks = []

    def add(cid, status, reason, **data):
        checks.append({"id": cid, "status": status, "reason": reason, "data": data})

    now_txt = read(snap, "now.txt")
    now = int(now_txt.strip()) if now_txt and now_txt.strip().isdigit() else int(time.time())
    osr = parse_os_release(read(snap, "os-release"))
    distro_id = osr.get("ID", "").capitalize()
    codename = osr.get("VERSION_CODENAME", "")
    scalars, lists = parse_apt_config(read(snap, "apt-config.txt"))
    have_cfg = read(snap, "apt-config.txt") is not None

    # C01 reboot pending
    rr = read(snap, "reboot-required")
    if rr is None:
        add("C01_reboot_pending", "PASS", "no /var/run/reboot-required flag", pending=False)
    else:
        pk = sorted(set((read(snap, "reboot-required.pkgs") or "").split()))
        mt = read(snap, "reboot-required.mtime")
        days = (now - int(mt.strip())) / 86400.0 if mt and mt.strip().isdigit() else None
        since = iso(int(mt.strip())) if days is not None else None
        if days is not None and days > opts.max_reboot_days:
            add("C01_reboot_pending", "FAIL", "reboot pending for %.1f days (limit %d); requested by: %s"
                % (days, opts.max_reboot_days, ", ".join(pk) or "?"), pending=True, since=since,
                age_days=round(days, 1), packages=pk)
        else:
            add("C01_reboot_pending", "WARN", "reboot pending%s; requested by: %s"
                % ("" if days is None else " for %.1f days" % days, ", ".join(pk) or "?"),
                pending=True, since=since, age_days=None if days is None else round(days, 1), packages=pk)

    # C02 running kernel vs newest installed (same flavour)
    running = (read(snap, "uname-r.txt") or "").strip()
    rk = kernel_tuple(running) if running else None
    installed = parse_kernels(read(snap, "kernels.txt"))
    same = [k for k in installed if rk and kernel_tuple(k)[1] == rk[1]]
    if not rk or not same:
        add("C02_kernel_current", "UNKNOWN", "running kernel or installed kernel list not readable",
            running=running or None, installed=installed)
    else:
        newest = max(same, key=lambda k: kernel_tuple(k)[0])
        if kernel_tuple(newest)[0] > rk[0]:
            add("C02_kernel_current", "WARN", "running %s, newest installed %s: the new kernel loads only after a reboot"
                % (running, newest), running=running, newest_installed=newest, installed=sorted(installed))
        else:
            add("C02_kernel_current", "PASS", "running the newest installed kernel %s" % running,
                running=running, newest_installed=newest, installed=sorted(installed))

    # C03 / C04 pending upgrades
    up_txt = read(snap, "apt-upgradable.txt")
    ups = parse_upgradable(up_txt)
    sec = [u for u in ups if any("-security" in s for s in u["suites"])]
    oth = [u for u in ups if u not in sec]
    if up_txt is None:
        add("C03_security_updates", "UNKNOWN", "apt list --upgradable output missing")
        add("C04_other_updates", "UNKNOWN", "apt list --upgradable output missing")
    else:
        if sec:
            add("C03_security_updates", "WARN", "%d security update(s) not installed: %s"
                % (len(sec), ", ".join(u["package"] for u in sec[:8])), count=len(sec),
                packages=[u["package"] for u in sec])
        else:
            add("C03_security_updates", "PASS", "no pending security updates", count=0, packages=[])
        if len(oth) > opts.max_other:
            add("C04_other_updates", "WARN", "%d non-security updates pending (limit %d)"
                % (len(oth), opts.max_other), count=len(oth), packages=[u["package"] for u in oth])
        else:
            add("C04_other_updates", "PASS", "%d non-security update(s) pending (limit %d)"
                % (len(oth), opts.max_other), count=len(oth), packages=[u["package"] for u in oth])

    # C05 package lists fresh
    stamps = {}
    for line in (read(snap, "stamps.txt") or "").splitlines():
        p = line.split()
        if len(p) == 2 and p[1].isdigit():
            stamps[p[0]] = int(p[1])
    st = stamps.get("update-success-stamp")
    if st is None:
        add("C05_package_lists_fresh", "UNKNOWN", "no update-success-stamp: age of the package lists unknown")
    else:
        hours = (now - st) / 3600.0
        if hours > opts.max_list_age_hours:
            add("C05_package_lists_fresh", "WARN", "package lists last refreshed %.1f h ago (limit %d h): the pending list may be out of date"
                % (hours, opts.max_list_age_hours), last_update=iso(st), age_hours=round(hours, 1))
        else:
            add("C05_package_lists_fresh", "PASS", "package lists refreshed %.1f h ago" % hours,
                last_update=iso(st), age_hours=round(hours, 1))

    # C06 unattended upgrades enabled
    pats = allowed_patterns(lists, distro_id, codename)
    upd = scalars.get("APT::Periodic::Update-Package-Lists", "0")
    uu = scalars.get("APT::Periodic::Unattended-Upgrade", "0")
    timers = {b.get("Id"): b for b in parse_show(read(snap, "timers.txt"))}
    problems = []
    if upd in ("0", ""):
        problems.append("APT::Periodic::Update-Package-Lists is off")
    if uu in ("0", ""):
        problems.append("APT::Periodic::Unattended-Upgrade is off")
    for t in ("apt-daily.timer", "apt-daily-upgrade.timer"):
        b = timers.get(t)
        if not b or b.get("UnitFileState") != "enabled" or b.get("ActiveState") != "active":
            problems.append("%s is %s/%s" % (t, (b or {}).get("UnitFileState", "missing"),
                                             (b or {}).get("ActiveState", "missing")))
    sec_allowed = any("security" in p.get("a", "") or "ecurity" in p.get("l", "") for p in pats)
    if not sec_allowed:
        problems.append("no security origin in Allowed-Origins / Origins-Pattern")
    uu_on = have_cfg and not problems
    if not have_cfg:
        add("C06_unattended_upgrades", "UNKNOWN", "apt-config dump missing")
    elif problems:
        add("C06_unattended_upgrades", "WARN", "security patches are not installed automatically: "
            + "; ".join(problems), enabled=False, problems=problems, allowed=pats)
    else:
        add("C06_unattended_upgrades", "PASS", "unattended-upgrades is on for %d origin pattern(s)" % len(pats),
            enabled=True, problems=[], allowed=pats)

    # C07 automatic reboot
    ar = scalars.get("Unattended-Upgrade::Automatic-Reboot", "false").lower()
    art = scalars.get("Unattended-Upgrade::Automatic-Reboot-Time", "")
    if not have_cfg:
        add("C07_automatic_reboot", "UNKNOWN", "apt-config dump missing")
    elif ar in ("true", "1", "yes"):
        add("C07_automatic_reboot", "FAIL", "Unattended-Upgrade::Automatic-Reboot is on%s: the host, and the validator, can reboot without an operator"
            % (" at " + art if art else " (right after the upgrade)"), automatic_reboot=True, time=art or None)
    else:
        add("C07_automatic_reboot", "PASS", "automatic reboot is off: a reboot happens only when the operator does it",
            automatic_reboot=False, time=None)

    # live-restore (shared by C08 / C09)
    live, live_src = None, None
    lr = read(snap, "docker-live-restore.txt")
    dj = read(snap, "docker-daemon.json")
    if lr is not None and lr.strip() in ("true", "false"):
        live, live_src = lr.strip() == "true", "docker info"
    elif dj is not None:
        try:
            live, live_src = bool(json.loads(dj).get("live-restore", False)), "daemon.json"
        except ValueError:
            live = None
    elif read(snap, "docker-daemon.json.absent") is not None:
        live, live_src = False, "no daemon.json (default)"

    sources = parse_sources(read(snap, "apt-policy-sources.txt"))
    policy = parse_policy(read(snap, "apt-policy-runtime.txt"))
    blacklist = lists.get("Unattended-Upgrade::Package-Blacklist", [])

    def exposure(names):
        """How unattended-upgrades treats the first installed package in names."""
        for name in names:
            p = policy.get(name)
            if not p or not p["installed"]:
                continue
            origins = sorted({sources[k].get("o", "") for k in p["versions"].get(p["installed"], [])
                              if k in sources})
            pockets = sorted({"%s:%s" % (r.get("o", ""), r.get("a", "")) for r in sources.values()
                              if release_allowed(r, pats) and r.get("o", "") in origins
                              and not (r.get("o") == distro_id and r.get("a") == codename)})
            cand_rel = [sources[k] for k in p["versions"].get(p["candidate"] or "", []) if k in sources]
            pending = bool(p["candidate"]) and p["candidate"] != p["installed"] and \
                any(release_allowed(r, pats) for r in cand_rel)
            return {"package": name, "installed": p["installed"], "candidate": p["candidate"],
                    "origins": origins, "auto_pockets": pockets, "pending_now": pending,
                    "blacklisted": blacklisted(name, blacklist)}
        return None

    def grade(cid, exp, what, restarts_engine, coupling_note):
        if read(snap, "apt-policy-runtime.txt") is None or not sources:
            add(cid, "UNKNOWN", "apt-cache policy output missing: cannot tell where %s comes from" % what)
            return
        if exp is None:
            add(cid, "PASS", "no %s package installed from apt" % what, package=None)
            return
        d = dict(exp, live_restore=live, live_restore_source=live_src)
        name = exp["package"]
        if not uu_on:
            add(cid, "PASS", "%s is not upgraded automatically: unattended-upgrades is not active (see C06)" % name, **d)
        elif exp["blacklisted"]:
            add(cid, "PASS", "%s is in Unattended-Upgrade::Package-Blacklist: upgraded only by the operator" % name, **d)
        elif not exp["auto_pockets"] and not exp["pending_now"]:
            add(cid, "PASS", "%s comes from %s, which unattended-upgrades does not upgrade from"
                % (name, ", ".join(exp["origins"]) or "an unknown origin"), **d)
        elif restarts_engine is False:
            add(cid, "PASS", "%s can be upgraded automatically, but %s" % (name, coupling_note), **d)
        elif restarts_engine is None:
            add(cid, "UNKNOWN", "%s can be upgraded automatically; %s" % (name, coupling_note), **d)
        elif live is True:
            add(cid, "PASS", "%s can be upgraded automatically (%s), but live-restore is on (%s): containers keep running while the daemon restarts"
                % (name, ", ".join(exp["auto_pockets"]), live_src), **d)
        elif live is None:
            add(cid, "UNKNOWN", "%s can be upgraded automatically (%s) and the live-restore setting is not readable"
                % (name, ", ".join(exp["auto_pockets"])), **d)
        elif exp["pending_now"]:
            add(cid, "FAIL", "%s %s -> %s is due at the next unattended run, live-restore is off (%s): %s the validator container will be stopped"
                % (name, exp["installed"], exp["candidate"], live_src, coupling_note), **d)
        else:
            add(cid, "WARN", "a future %s update from %s installs unattended; live-restore is off (%s): %s the validator container is stopped until Docker starts it again"
                % (name, ", ".join(exp["auto_pockets"]), live_src, coupling_note), **d)

    # C08 Docker engine package
    grade("C08_docker_auto_upgrade", exposure(ENGINE_PKGS), "Docker engine", True,
          "the package upgrade restarts the Docker daemon and")

    # C09 containerd package: matters when docker.service is tied to containerd.service
    unit = (parse_show(read(snap, "docker-unit.txt")) or [{}])[0]
    if read(snap, "docker-unit.txt") is None:
        coupled, note = None, "docker.service dependencies not readable, so the effect of a containerd restart is unknown"
    else:
        hard = [k for k in ("Requires", "BindsTo", "PartOf") if "containerd.service" in unit.get(k, "").split()]
        if hard:
            coupled, note = True, "docker.service has %s=containerd.service, so a containerd restart restarts Docker and" % "/".join(hard)
        else:
            coupled, note = False, "docker.service does not require containerd.service (Wants only): a containerd restart leaves running containers under their shims"
    grade("C09_containerd_auto_upgrade", exposure(CONTAINERD_PKGS), "containerd", coupled, note)

    # C10 needrestart
    nr_pkg = read(snap, "pkg-needrestart.txt")
    nr = read(snap, "needrestart.conf")
    if nr_pkg is None or not nr_pkg.startswith("ii"):
        add("C10_needrestart", "PASS", "needrestart is not installed: no automatic service restarts after upgrades",
            installed=False)
    elif nr is None:
        add("C10_needrestart", "UNKNOWN", "needrestart is installed but its configuration is not readable", installed=True)
    else:
        active = "\n".join(l for l in nr.splitlines() if not l.lstrip().startswith("#"))
        m = re.search(r"\$nrconf\{restart\}\s*=\s*'(\w)'", active)
        mode = m.group(1) if m else "i"
        excl = []
        for pat, val in re.findall(r"qr\((.+?)\)\s*=>\s*(\d)", active):
            if val == "0":
                try:
                    if re.search(pat, "docker.service"):
                        excl.append(pat)
                except re.error:
                    pass
        d = {"installed": True, "restart_mode": mode, "mode_is_default": not m, "docker_excluded_by": excl}
        if mode == "l":
            add("C10_needrestart", "PASS", "needrestart only lists services (mode l): it restarts nothing", **d)
        elif excl:
            add("C10_needrestart", "PASS", "needrestart mode '%s', docker.service is excluded by override_rc %s"
                % (mode, ", ".join(excl)), **d)
        else:
            add("C10_needrestart", "WARN", "needrestart mode '%s' and docker.service is not excluded in override_rc: a library upgrade can make it restart Docker"
                % mode, **d)

    # C11 container restart policy
    ct = read(snap, "container.txt")
    started = None
    if ct is None or "|" not in ct:
        add("C11_container_restart_policy", "UNKNOWN", "docker inspect output for the container missing")
    else:
        pol, started_s = ct.strip().split("|", 1)
        try:
            started = epoch(started_s[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            started = None
        if pol in ("always", "unless-stopped"):
            add("C11_container_restart_policy", "PASS", "restart policy '%s': Docker starts the container again after a daemon restart or reboot"
                % pol, policy=pol, started_at=started_s[:19] + "Z")
        elif pol == "on-failure":
            add("C11_container_restart_policy", "WARN", "restart policy 'on-failure': not started again after a clean daemon stop or a reboot",
                policy=pol, started_at=started_s[:19] + "Z")
        else:
            add("C11_container_restart_policy", "FAIL", "restart policy '%s': the container stays down after a daemon restart or reboot"
                % (pol or "no"), policy=pol or "no", started_at=started_s[:19] + "Z")

    # C12 upgrade activity
    hist = parse_history(read(snap, "apt-history.log"))
    recent, unattended, runtime_up = 0, 0, []
    for h in hist:
        try:
            ts = epoch(" ".join(h["Start-Date"].split()), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if now - ts <= 30 * 86400:
            recent += 1
            if "unattended-upgrade" in h.get("Commandline", ""):
                unattended += 1
        for name in re.findall(r"(?:^|, )([a-z0-9.+-]+):\S+ \(", h.get("Upgrade", "")):
            if name in RUNTIME_PKGS:
                runtime_up.append({"package": name, "at": iso(ts), "by": h.get("Commandline", "?"),
                                   "after_container_start": bool(started and ts > started)})
    starts = re.findall(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO Starting unattended upgrades script",
                        read(snap, "uu-log-tail.txt") or "", re.M)
    last_run = epoch(starts[-1], "%Y-%m-%d %H:%M:%S") if starts else None
    d = {"transactions_30d": recent, "unattended_transactions_30d": unattended,
         "runtime_package_upgrades": runtime_up,
         "last_unattended_run": iso(last_run) if last_run else None}
    if not uu_on:
        add("C12_upgrade_activity", "PASS", "unattended-upgrades is not active (see C06); %d apt transaction(s) in 30 days"
            % recent, **d)
    elif last_run is None:
        add("C12_upgrade_activity", "UNKNOWN", "unattended-upgrades is on but its log shows no run", **d)
    elif (now - last_run) / 86400.0 > opts.max_uu_idle_days:
        add("C12_upgrade_activity", "WARN", "unattended-upgrades is on but last ran %.1f days ago (limit %d)"
            % ((now - last_run) / 86400.0, opts.max_uu_idle_days), **d)
    else:
        add("C12_upgrade_activity", "PASS", "last unattended run %s; %d apt transaction(s) in 30 days, %d unattended; %d container-runtime upgrade(s) on record"
            % (iso(last_run), recent, unattended, len(runtime_up)), **d)

    worst = max(RANK[c["status"]] for c in checks)
    overall = "FAIL" if worst == 2 else ("WARN" if worst == 1 else "PASS")
    return {"tool": "patch_audit", "tool_version": TOOL_VERSION, "label": opts.label,
            "snapshot_time": iso(now), "os": "%s %s (%s)" % (osr.get("ID", "?"), osr.get("VERSION_ID", "?"), codename or "?"),
            "thresholds": {"max_reboot_days": opts.max_reboot_days, "max_list_age_hours": opts.max_list_age_hours,
                           "max_uu_idle_days": opts.max_uu_idle_days, "max_other": opts.max_other},
            "checks": checks, "overall": overall, "exit_code": worst}


def text_report(res):
    lines = ["patch_audit %s  %s  %s  snapshot %s" % (res["tool_version"], res["label"], res["os"], res["snapshot_time"])]
    for c in res["checks"]:
        lines.append("[%-7s] %-30s %s" % (c["status"], c["id"], c["reason"]))
    n = {s: sum(1 for c in res["checks"] if c["status"] == s) for s in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    lines.append("OVERALL: %s  (%d pass, %d warn, %d fail, %d unknown)  exit %d"
                 % (res["overall"], n["PASS"], n["WARN"], n["FAIL"], n["UNKNOWN"], res["exit_code"]))
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------- selftest
def selftest(opts):
    here = os.path.dirname(os.path.abspath(__file__))
    base = os.path.join(here, "fixtures", "clean")
    with open(os.path.join(here, "fixtures", "cases.json")) as f:
        cases = json.load(f)
    failed = 0
    for case in cases:
        tmp = tempfile.mkdtemp(prefix="patch_audit_selftest_")
        try:
            snap = os.path.join(tmp, "snap")
            shutil.copytree(base, snap)
            for name, content in case.get("files", {}).items():
                path = os.path.join(snap, name)
                if content is None:
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    with open(path, "w") as f:
                        f.write(content)
            want = {cid: "PASS" for cid in CHECK_IDS}
            want.update(case["expect"])
            want_exit = case["exit"]
            try:
                res = audit(snap, opts)
                got = {c["id"]: c["status"] for c in res["checks"]}
                got_exit = res["exit_code"]
                crash = None
            except Exception as e:  # a crash is a reported case failure, never a traceback
                got, got_exit, crash = {}, None, "%s: %s" % (type(e).__name__, e)
            nonpass = {k: v for k, v in want.items() if v != "PASS"}
            if crash:
                failed += 1
                print("FAIL case %-34s CRASH %s" % (case["name"], crash))
            elif got != want or got_exit != want_exit:
                failed += 1
                diff = {k: "%s!=%s" % (got.get(k), want.get(k)) for k in sorted(set(got) | set(want))
                        if got.get(k) != want.get(k)}
                print("FAIL case %-34s exit got %s want %s; status got!=want %s"
                      % (case["name"], got_exit, want_exit, json.dumps(diff, sort_keys=True)))
            else:
                print("PASS case %-34s exit=%d non-PASS=%s all %d other checks PASS"
                      % (case["name"], got_exit, json.dumps(nonpass, sort_keys=True),
                         len(CHECK_IDS) - len(nonpass)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("selftest: %d cases, %d failed -> %s" % (len(cases), failed, "FAIL" if failed else "PASS"))
    return 1 if failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["collect", "audit", "run", "selftest"])
    ap.add_argument("dir", nargs="?", help="snapshot directory (collect, audit)")
    ap.add_argument("--container", default="postfiatd", help="validator container name")
    ap.add_argument("--label", default="validator-host", help="host label for the report (not the hostname)")
    ap.add_argument("--json", help="write the JSON result to this file")
    ap.add_argument("--max-reboot-days", type=int, default=30)
    ap.add_argument("--max-list-age-hours", type=int, default=48)
    ap.add_argument("--max-uu-idle-days", type=int, default=3)
    ap.add_argument("--max-other", type=int, default=100)
    try:
        opts = ap.parse_args(argv)
    except SystemExit:
        return 3
    if opts.command == "selftest":
        return selftest(opts)
    if opts.command in ("collect", "audit") and not opts.dir:
        print("error: %s needs a snapshot directory" % opts.command, file=sys.stderr)
        return 3
    tmp = None
    try:
        if opts.command == "collect":
            meta = collect(opts.dir, opts.container)
            bad = [c["file"] for c in meta["commands"] if c["rc"] != 0]
            print("collected into %s; commands that returned non-zero: %s" % (opts.dir, bad or "none"))
            return 0
        if opts.command == "run":
            tmp = tempfile.mkdtemp(prefix="patch_audit_")
            collect(tmp, opts.container)
            snap = tmp
        else:
            snap = opts.dir
            if not os.path.isdir(snap):
                print("error: %s is not a directory" % snap, file=sys.stderr)
                return 3
        res = audit(snap, opts)
        if opts.json:
            with open(opts.json, "w") as f:
                json.dump(res, f, indent=1, sort_keys=True)
                f.write("\n")
        sys.stdout.write(text_report(res))
        return res["exit_code"]
    finally:
        if tmp and os.path.isdir(tmp) and os.path.basename(tmp).startswith("patch_audit_"):
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
