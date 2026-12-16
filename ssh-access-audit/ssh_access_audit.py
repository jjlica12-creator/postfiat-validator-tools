#!/usr/bin/env python3
"""ssh_access_audit.py - read-only SSH access and login-attempt audit for a validator host.

  collect DIR [--hours N] [--sudo]   save a snapshot of read-only command output into DIR
  audit DIR [--config F] [--json F] [--no-redact]   audit a snapshot, print the checks
  known-keys DIR                     print a known_keys config snippet from a snapshot
  selftest CASES_DIR                 audit generated fixture snapshots against cases.json

Python standard library only. `collect` runs: sshd -T, journalctl (sshd and sudo
identifiers), ssh-keygen -lf on authorized_keys files, ss -Htln, ufw status verbose.
It changes nothing. The snapshot holds raw addresses and names, so keep it private;
`audit` prints addresses, user names and key fingerprints only as short salted hashes.

Exit codes: 0 all PASS, 1 a WARN or UNKNOWN, 2 a FAIL, 3 self-test failed, 4 usage/error.
"""
import argparse, hashlib, ipaddress, json, os, re, subprocess, sys, time, datetime

VERSION = "1.0.1"
DEFAULTS = {
    "allowed_public_ports": [22, 2559],
    "admin_ports": [5005, 6005, 6006, 50051],
    "max_auth_tries": 6,
    "fail_rate_warn_per_hour": 300,
    "new_source_hours": 24,
    "fail_then_accept_min": 5,
    "known_keys": [],
    "known_sources": [],
}
CHECKS = [
    ("C01", "root login over SSH"),
    ("C02", "password login"),
    ("C03", "auth tries per connection"),
    ("C04", "accepted logins"),
    ("C05", "login keys still authorized"),
    ("C06", "authorized keys are known"),
    ("C07", "new login source"),
    ("C08", "failed-attempt rate"),
    ("C09", "failures before a login"),
    ("C10", "connection throttling"),
    ("C11", "sudo activity"),
    ("C12", "listening ports"),
    ("C13", "host firewall"),
    ("C14", "SSH source restriction"),
]
FILES = ["sshd_T.txt", "sshd_journal.txt", "sudo_journal.txt", "authorized_keys.txt", "listen.txt", "firewall.txt"]
NO_ENTRIES = "-- No entries --"


# ---------------------------------------------------------------- collect
def run(argv, use_sudo):
    cmd = (["sudo", "-n"] if use_sudo else []) + argv
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, ""


def collect(args):
    d = args.dir
    os.makedirs(d, exist_ok=True)
    now = int(time.time())
    since = "@%d" % (now - args.hours * 3600)
    jopts = ["--since", since, "--no-pager", "-o", "short-iso"]
    plan = [
        ("sshd_T.txt", ["sshd", "-T"]),
        ("sshd_journal.txt", ["journalctl", "-t", "sshd", "-t", "sshd-session"] + jopts),
        ("sudo_journal.txt", ["journalctl", "-t", "sudo"] + jopts),
        ("listen.txt", ["ss", "-Htln"]),
        ("firewall.txt", ["ufw", "status", "verbose"]),
    ]
    cmds = []
    for name, argv in plan:
        rc, out = run(argv, args.sudo)
        cmds.append({"file": name, "argv": argv, "rc": rc, "lines": len(out.splitlines())})
        if rc == 0 and out.strip():
            with open(os.path.join(d, name), "w") as f:
                f.write(out)
    # authorized_keys: key type and SHA-256 fingerprint only, never the key or its comment
    rows, users, failed, forced = [], 0, 0, []
    for line in open("/etc/passwd"):
        p = line.rstrip("\n").split(":")
        if len(p) < 7 or p[6].endswith(("nologin", "false")):
            continue
        users += 1
        path = os.path.join(p[5], ".ssh", "authorized_keys")
        rc, _ = run(["test", "-s", path], args.sudo)
        if rc != 0:
            continue
        rc, out = run(["ssh-keygen", "-lf", path], args.sudo)
        if rc != 0:
            failed += 1
            continue
        rc2, cnt = run(["grep", "-c", 'command="', path], args.sudo)
        forced.append("%s=%s" % (p[0], cnt.strip() or "0"))
        for l in out.splitlines():
            m = re.match(r"(\d+) (SHA256:\S+) .*\((\S+)\)\s*$", l)
            if m:
                rows.append("%s\t%s\t%s\t%s" % (p[0], m.group(1), m.group(2), m.group(3)))
    cmds.append({"file": "authorized_keys.txt", "argv": ["ssh-keygen", "-lf", "<home>/.ssh/authorized_keys"],
                 "rc": 1 if failed else 0, "lines": len(rows)})
    if not failed:
        with open(os.path.join(d, "authorized_keys.txt"), "w") as f:
            f.write("# login-capable accounts checked: %d\n# forced-command lines: %s\n" % (users, " ".join(forced) or "none") + "".join(r + "\n" for r in rows))
    meta = {"tool": "ssh_access_audit", "version": VERSION, "collected_at": now, "window_hours": args.hours,
            "salt": hashlib.sha256(os.urandom(32)).hexdigest()[:16], "commands": cmds}
    with open(os.path.join(d, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    for c in cmds:
        print("collect %-20s rc=%d lines=%d" % (c["file"], c["rc"], c["lines"]))
    print("snapshot written to %s (private: raw addresses and names inside)" % d)
    return 0


# ---------------------------------------------------------------- parsing
class Snap:
    def __init__(self, d):
        self.d = d
        self.meta = json.load(open(os.path.join(d, "meta.json")))

    def text(self, name):
        """File content, or None when the file is absent or empty (= not collected)."""
        p = os.path.join(self.d, name)
        if not os.path.isfile(p):
            return None
        t = open(p, errors="replace").read()
        return t if t.strip() else None


def ts(s):
    s = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s)
    return datetime.datetime.fromisoformat(s).timestamp()


LINE = re.compile(r"^(\S+) \S+ ([\w-]+)\[\d+\]: (.*)$")
ACC = re.compile(r"^Accepted (\S+) for (\S+) from (\S+) port \d+ \w+(?:: \S+ (SHA256:\S+))?")
INV = re.compile(r"^Invalid user .* from (\S+) port \d+")
FPW = re.compile(r"^Failed (\S+) for (invalid user )?.* from (\S+) port \d+")
EXITED = re.compile(r"^exited MaxStartups throttling after \S+, (\d+) connections dropped")
PRE = re.compile(r"^(?:Connection closed by|Disconnected from|Disconnecting) authenticating user \S+ (\S+) port \d+")


def parse_sshd(text):
    j = {"accepted": [], "fail": [], "invalid": 0, "auth_pre": 0, "failed_valid": 0, "throttle_drops": 0,
         "throttle_starts": 0, "throttle_dropped": 0, "lines": 0}
    if text is None:
        return None
    for line in text.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        j["lines"] += 1
        t, msg = ts(m.group(1)), m.group(3)
        a = ACC.match(msg)
        if a:
            j["accepted"].append({"t": t, "method": a.group(1), "user": a.group(2), "src": a.group(3), "fp": a.group(4)})
            continue
        a = INV.match(msg)
        if a:
            j["invalid"] += 1
            j["fail"].append((t, a.group(1)))
            continue
        a = PRE.match(msg)
        if a:
            j["auth_pre"] += 1
            j["fail"].append((t, a.group(1)))
            continue
        a = FPW.match(msg)
        if a and not a.group(2):
            j["failed_valid"] += 1
            j["fail"].append((t, a.group(3)))
            continue
        if msg.startswith("drop connection #"):
            j["throttle_drops"] += 1
        elif "beginning MaxStartups throttling" in msg:
            j["throttle_starts"] += 1
        else:
            a = EXITED.match(msg)
            if a:  # sshd logs only the first drop of an episode; the total is in this line
                j["throttle_dropped"] += int(a.group(1))
    return j


def parse_sudo(text):
    if text is None:
        return None
    s = {"commands": [], "not_in_sudoers": 0, "auth_problems": 0}
    for line in text.splitlines():
        m = LINE.match(line)
        if not m or m.group(2) != "sudo":
            continue
        msg = m.group(3)
        u = re.match(r"^\s*(\S+) : (.*)$", msg)
        if not u:
            continue
        rest = u.group(2)
        if "NOT in sudoers" in rest:
            s["not_in_sudoers"] += 1
        elif "incorrect password" in rest or "command not allowed" in rest or "a password is required" in rest:
            s["auth_problems"] += 1
        else:
            c = re.search(r"COMMAND=(\S+)", rest)
            if c:
                s["commands"].append((u.group(1), os.path.basename(c.group(1))))
    return s


def parse_keys(text):
    if text is None:
        return None
    keys = []
    for line in text.splitlines():
        p = line.split("\t")
        if len(p) == 4 and not line.startswith("#"):
            keys.append({"user": p[0], "bits": p[1], "fp": p[2], "type": p[3]})
    return keys


def parse_listen(text):
    if text is None:
        return None
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) < 5 or p[0] != "LISTEN":
            continue
        addr, _, port = p[3].rpartition(":")
        addr = addr.strip("[]").split("%")[0]
        if addr == "*":
            cls = "any"
        else:
            try:
                ip = ipaddress.ip_address(addr)
            except ValueError:
                cls = "other"
            else:
                cls = "loopback" if ip.is_loopback else "any" if ip.is_unspecified else "address"
        if port.isdigit():
            out.append((cls, int(port)))
    return sorted(set(out))


def parse_firewall(text):
    if text is None:
        return None
    fw = {"active": None, "default_in": None, "rules": []}
    for line in text.splitlines():
        m = re.match(r"^Status: (\S+)", line)
        if m:
            fw["active"] = m.group(1) == "active"
        m = re.match(r"^Default: (\S+) \(incoming\)", line)
        if m:
            fw["default_in"] = m.group(1)
        m = re.match(r"^(\S+)(?: \(v6\))?\s+(ALLOW|LIMIT|DENY|REJECT)(?: IN)?\s+(.*?)\s*(?:#.*)?$", line)
        if m:
            src = re.sub(r" \(v6\)$", "", m.group(3).strip())
            fw["rules"].append({"to": m.group(1), "action": m.group(2), "anywhere": src == "Anywhere"})
    return fw


def rule_port(to):
    if to == "OpenSSH":
        return 22
    m = re.match(r"^(\d+)(?:/\w+)?$", to)
    return int(m.group(1)) if m else None


def root_keys_note(s):
    t = s.text("authorized_keys.txt")
    if t is None:
        return ""
    n = sum(1 for l in t.splitlines() if l.startswith("root\t"))
    m = re.search(r"^# forced-command lines: .*\broot=(\d+)", t, re.M)
    return " (root has %d authorized key(s)%s)" % (n, ", %s line(s) limited by a forced command" % m.group(1) if m else "")


# ---------------------------------------------------------------- audit
def audit_snapshot(d, cfg, redact=True):
    s = Snap(d)
    salt = s.meta.get("salt", "")

    def R(kind, v):
        if not redact or v == "root":
            return v
        return "%s_%s" % (kind, hashlib.sha256((salt + ":" + v).encode()).hexdigest()[:8])

    res, counts = {}, {}

    def put(cid, status, detail):
        res[cid] = {"status": status, "detail": detail}

    # --- sshd settings
    conf = None
    t = s.text("sshd_T.txt")
    if t is not None:
        conf = {}
        for line in t.splitlines():
            k, _, v = line.strip().partition(" ")
            conf.setdefault(k.lower(), v.strip().lower())

    def setting(key):
        return None if conf is None else conf.get(key)

    v = setting("permitrootlogin")
    if v is None:
        put("C01", "UNKNOWN", "permitrootlogin not in snapshot")
    elif v == "no":
        put("C01", "PASS", "permitrootlogin no")
    elif v == "yes":
        put("C01", "FAIL", "permitrootlogin yes: root can log in with a password")
    else:
        put("C01", "WARN", "permitrootlogin %s: root can log in with a key" % v + root_keys_note(s))

    pw, kbd = setting("passwordauthentication"), setting("kbdinteractiveauthentication")
    if pw is None or kbd is None:
        put("C02", "UNKNOWN", "passwordauthentication / kbdinteractiveauthentication not in snapshot")
    elif pw == "yes":
        put("C02", "FAIL", "passwordauthentication yes")
    elif kbd == "yes":
        put("C02", "WARN", "passwordauthentication no, but kbdinteractiveauthentication yes")
    else:
        put("C02", "PASS", "passwordauthentication no, kbdinteractiveauthentication no")

    v = setting("maxauthtries")
    if v is None or not v.isdigit():
        put("C03", "UNKNOWN", "maxauthtries not in snapshot")
    elif int(v) > cfg["max_auth_tries"]:
        put("C03", "WARN", "maxauthtries %s is above %d" % (v, cfg["max_auth_tries"]))
    else:
        put("C03", "PASS", "maxauthtries %s (limit %d)" % (v, cfg["max_auth_tries"]))

    # --- journal
    j = parse_sshd(s.text("sshd_journal.txt"))
    keys = parse_keys(s.text("authorized_keys.txt"))
    hours = s.meta.get("window_hours") or 0
    now = s.meta.get("collected_at") or 0
    known_keys = set(cfg["known_keys"])
    nets = [ipaddress.ip_network(n, strict=False) for n in cfg["known_sources"]]

    def known_src(a):
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            return False
        return any(ip.version == n.version and ip in n for n in nets)

    table = []
    if j is None:
        for cid in ("C04", "C05", "C07", "C08", "C09", "C10"):
            put(cid, "UNKNOWN", "sshd journal not in snapshot")
    else:
        acc = j["accepted"]
        by = {}
        for a in acc:
            k = (a["user"], a["method"], a["fp"] or "-", a["src"])
            e = by.setdefault(k, [0, a["t"], a["t"]])
            e[0] += 1
            e[1], e[2] = min(e[1], a["t"]), max(e[2], a["t"])
        for (u, m, fp, src), e in sorted(by.items(), key=lambda x: -x[1][0]):
            table.append({"user": R("user", u), "method": m, "key": R("key", fp) if fp != "-" else "-",
                          "source": R("src", src), "logins": e[0],
                          "first_h_ago": round((now - e[1]) / 3600, 1), "last_h_ago": round((now - e[2]) / 3600, 1)})
        pw_acc = [a for a in acc if a["method"] in ("password", "keyboard-interactive")]
        other = [a for a in acc if a["method"] not in ("password", "keyboard-interactive", "publickey")]
        counts.update({"sshd_lines": j["lines"], "accepted": len(acc),
                       "accepted_publickey": sum(1 for a in acc if a["method"] == "publickey"),
                       "accepted_password": len(pw_acc),
                       "accepted_sources": len(set(a["src"] for a in acc)),
                       "accepted_users": len(set(a["user"] for a in acc)),
                       "accepted_keys": len(set(a["fp"] for a in acc if a["fp"])),
                       "invalid_user": j["invalid"], "auth_preauth_end": j["auth_pre"],
                       "failed_valid_user": j["failed_valid"],
                       "failed_events": len(j["fail"]), "failed_sources": len(set(x[1] for x in j["fail"])),
                       "throttle_drops": j["throttle_drops"], "throttle_starts": j["throttle_starts"],
                       "throttle_dropped": j["throttle_dropped"]})
        d4 = "%d accepted logins: %d user(s), %d key(s), %d source(s)" % (
            len(acc), counts["accepted_users"], counts["accepted_keys"], counts["accepted_sources"])
        if pw_acc:
            put("C04", "FAIL", d4 + "; %d by password or keyboard-interactive" % len(pw_acc))
        elif other:
            put("C04", "WARN", d4 + "; %d by a method other than publickey" % len(other))
        else:
            put("C04", "PASS", d4 + "; all by publickey")

        used = set(a["fp"] for a in acc if a["method"] == "publickey" and a["fp"])
        nofp = [a for a in acc if a["method"] == "publickey" and not a["fp"]]
        if keys is None:
            put("C05", "UNKNOWN", "authorized_keys data not in snapshot")
        elif nofp:
            put("C05", "UNKNOWN", "%d publickey logins were logged without a fingerprint" % len(nofp))
        else:
            gone = used - set(k["fp"] for k in keys)
            if gone:
                put("C05", "WARN", "%d key(s) used for a login are not in any authorized_keys file now: %s" % (
                    len(gone), ", ".join(sorted(R("key", g) for g in gone))))
            else:
                put("C05", "PASS", "%d key(s) used, all present in authorized_keys" % len(used))

        nh = cfg["new_source_hours"]
        first = {}
        for a in acc:
            first[a["src"]] = min(first.get(a["src"], a["t"]), a["t"])
        if hours < 2 * nh:
            put("C07", "UNKNOWN", "window %s h is shorter than twice new_source_hours (%d h)" % (hours, nh))
        else:
            new = sorted(R("src", a) for a, t0 in first.items() if now - t0 < nh * 3600 and not known_src(a))
            if new:
                put("C07", "WARN", "%d source(s) first logged in during the last %d h: %s" % (len(new), nh, ", ".join(new)))
            else:
                put("C07", "PASS", "no login source first seen in the last %d h (%d source(s) in %s h)" % (nh, len(first), hours))

        if hours <= 0:
            put("C08", "UNKNOWN", "window length not in snapshot")
        else:
            rate = len(j["fail"]) / hours
            counts["failed_per_hour"] = round(rate, 2)
            d8 = "%d failed attempts in %s h = %.2f per hour from %d source(s) (warn at %s)" % (
                len(j["fail"]), hours, rate, counts["failed_sources"], cfg["fail_rate_warn_per_hour"])
            put("C08", "WARN" if rate >= cfg["fail_rate_warn_per_hour"] else "PASS", d8)

        noisy = []
        for a, t0 in first.items():
            n = sum(1 for (t, src) in j["fail"] if src == a and t < t0)
            if n >= cfg["fail_then_accept_min"]:
                noisy.append("%s (%d)" % (R("src", a), n))
        if noisy:
            put("C09", "WARN", "source(s) with %d or more failed attempts before their first login: %s" % (
                cfg["fail_then_accept_min"], ", ".join(sorted(noisy))))
        else:
            put("C09", "PASS", "no login source had %d or more failed attempts before its first login" % cfg["fail_then_accept_min"])

        if j["throttle_drops"] or j["throttle_starts"] or j["throttle_dropped"]:
            put("C10", "WARN", "sshd throttled new connections %d time(s) and dropped %d connection(s) (MaxStartups): a real login can be refused during a flood" % (
                j["throttle_starts"], max(j["throttle_dropped"], j["throttle_drops"])))
        else:
            put("C10", "PASS", "no MaxStartups throttling in the window")

    # --- known keys
    if keys is None:
        put("C06", "UNKNOWN", "authorized_keys data not in snapshot")
    elif not known_keys:
        put("C06", "UNKNOWN", "no known_keys list configured (%d authorized key(s) found; see known-keys)" % len(keys))
    else:
        unknown = set(k["fp"] for k in keys if k["fp"] not in known_keys)
        if j is not None:
            unknown |= set(a["fp"] for a in j["accepted"] if a["fp"] and a["fp"] not in known_keys)
        if unknown:
            put("C06", "FAIL", "%d key(s) authorized or used that are not in known_keys: %s" % (
                len(unknown), ", ".join(sorted(R("key", u) for u in unknown))))
        else:
            put("C06", "PASS", "%d authorized key(s), all in known_keys" % len(keys))
    if keys is not None:
        counts["authorized_keys"] = len(keys)
        counts["authorized_key_users"] = len(set(k["user"] for k in keys))

    # --- sudo
    su = parse_sudo(s.text("sudo_journal.txt"))
    sudo_table = []
    if su is None:
        put("C11", "UNKNOWN", "sudo journal not in snapshot")
    else:
        agg = {}
        for u, c in su["commands"]:
            agg[(u, c)] = agg.get((u, c), 0) + 1
        sudo_table = [{"user": R("user", u), "command": c, "count": n} for (u, c), n in sorted(agg.items(), key=lambda x: -x[1])]
        counts.update({"sudo_commands": len(su["commands"]), "sudo_not_in_sudoers": su["not_in_sudoers"],
                       "sudo_auth_problems": su["auth_problems"]})
        d11 = "%d sudo commands by %d user(s)" % (len(su["commands"]), len(set(u for u, _ in su["commands"])))
        if su["not_in_sudoers"]:
            put("C11", "FAIL", d11 + "; %d attempt(s) by a user NOT in sudoers" % su["not_in_sudoers"])
        elif su["auth_problems"]:
            put("C11", "WARN", d11 + "; %d refused attempt(s) (wrong or missing password, command not allowed)" % su["auth_problems"])
        else:
            put("C11", "PASS", d11 + "; no refused attempts")

    # --- listeners
    ls = parse_listen(s.text("listen.txt"))
    if not ls:
        put("C12", "UNKNOWN", "listening sockets not in snapshot")
    else:
        public = sorted(set(p for cls, p in ls if cls != "loopback"))
        counts["public_listen_ports"] = public
        counts["loopback_listen_ports"] = sorted(set(p for cls, p in ls if cls == "loopback"))
        admin = [p for p in public if p in cfg["admin_ports"]]
        extra = [p for p in public if p not in cfg["allowed_public_ports"] and p not in cfg["admin_ports"]]
        d12 = "ports listening beyond loopback: %s" % (public or "none")
        if admin:
            put("C12", "FAIL", d12 + "; admin port(s) %s must listen on loopback only" % admin)
        elif extra:
            put("C12", "WARN", d12 + "; not in allowed_public_ports: %s" % extra)
        else:
            put("C12", "PASS", d12 + "; admin ports on loopback only")

    # --- firewall
    fw = parse_firewall(s.text("firewall.txt"))
    if fw is None or fw["active"] is None:
        put("C13", "UNKNOWN", "firewall status not in snapshot")
        put("C14", "UNKNOWN", "firewall status not in snapshot")
    elif not fw["active"]:
        put("C13", "WARN", "host firewall (ufw) is inactive; exposure depends on listeners and any cloud firewall")
        put("C14", "UNKNOWN", "ufw inactive: cannot tell which sources reach the SSH port")
    else:
        opened = [r for r in fw["rules"] if r["action"] in ("ALLOW", "LIMIT") and r["anywhere"]]
        ports = sorted(set(str(rule_port(r["to"]) or r["to"]) for r in opened))
        counts["firewall_open_to_any"] = ports
        admin = sorted(set(rule_port(r["to"]) for r in opened if rule_port(r["to"]) in cfg["admin_ports"]))
        extra = sorted(set(str(rule_port(r["to"]) or r["to"]) for r in opened
                           if rule_port(r["to"]) not in cfg["allowed_public_ports"] and rule_port(r["to"]) not in cfg["admin_ports"]))
        d13 = "ufw active, default incoming %s, open to any source: %s" % (fw["default_in"] or "?", ports or "none")
        if admin:
            put("C13", "FAIL", d13 + "; admin port(s) %s allowed from anywhere" % admin)
        elif fw["default_in"] == "allow":
            put("C13", "WARN", d13 + "; default policy allows incoming traffic")
        elif extra:
            put("C13", "WARN", d13 + "; not in allowed_public_ports: %s" % extra)
        else:
            put("C13", "PASS", d13)
        sshp = set(int(p) for p in (conf.get("port", "22").split() if conf else ["22"]) if p.isdigit())
        wide = [r for r in opened if rule_port(r["to"]) in sshp]
        if wide or fw["default_in"] == "allow":
            put("C14", "WARN", "SSH port %s is open to any source address%s" % (
                sorted(sshp), " (rate-limited)" if wide and all(r["action"] == "LIMIT" for r in wide) else ""))
        else:
            put("C14", "PASS", "no ufw rule opens SSH port %s to any source" % sorted(sshp))

    statuses = [res[c]["status"] for c, _ in CHECKS]
    if "FAIL" in statuses:
        overall, rc = "FAIL", 2
    elif "WARN" in statuses or "UNKNOWN" in statuses:
        overall, rc = "WARN", 1
    else:
        overall, rc = "PASS", 0
    return {"tool": "ssh_access_audit", "version": VERSION, "collected_at": now, "window_hours": hours,
            "redacted": redact, "overall": overall, "exit_code": rc, "checks": res, "counts": counts,
            "logins": table, "sudo": sudo_table}


def render(r):
    out = ["ssh_access_audit %s  snapshot %s UTC  window %s h  (%s)" % (
        r["version"], time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r["collected_at"])), r["window_hours"],
        "addresses, users and keys shown as salted hashes" if r["redacted"] else "NOT redacted")]
    for cid, name in CHECKS:
        c = r["checks"][cid]
        out.append("[%-7s] %s %-28s %s" % (c["status"], cid, name, c["detail"]))
    n = {k: sum(1 for c in r["checks"].values() if c["status"] == k) for k in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    out.append("OVERALL: %s  (%d pass, %d warn, %d fail, %d unknown)  exit %d" % (
        r["overall"], n["PASS"], n["WARN"], n["FAIL"], n["UNKNOWN"], r["exit_code"]))
    if r["logins"]:
        out.append("accepted logins (user, method, key, source, logins, first/last hours ago):")
        for l in r["logins"]:
            out.append("  %-14s %-10s %-13s %-13s %5d  %7.1f %7.1f" % (
                l["user"], l["method"], l["key"], l["source"], l["logins"], l["first_h_ago"], l["last_h_ago"]))
    if r["sudo"]:
        out.append("sudo commands (user, command, count):")
        for l in r["sudo"][:15]:
            out.append("  %-14s %-28s %5d" % (l["user"], l["command"], l["count"]))
        if len(r["sudo"]) > 15:
            out.append("  ... %d more rows in the JSON result" % (len(r["sudo"]) - 15))
    return "\n".join(out)


def load_cfg(path, extra=None):
    cfg = dict(DEFAULTS)
    for src in ([json.load(open(path))] if path else []) + ([extra] if extra else []):
        for k, v in src.items():
            if k not in DEFAULTS:
                raise SystemExit("unknown config key: %s" % k)
            cfg[k] = v
    return cfg


def selftest(args):
    cases = json.load(open(os.path.join(args.dir, "cases.json")))
    bad = 0
    for c in cases:
        try:
            r = audit_snapshot(os.path.join(args.dir, c["name"]), load_cfg(None, c.get("config")))
            got = {cid: r["checks"][cid]["status"] for cid, _ in CHECKS}
            rc = r["exit_code"]
        except Exception as e:  # a crash is a failed case, not a crashed self-test
            print("FAIL %s: CRASH %s: %s" % (c["name"], type(e).__name__, e))
            bad += 1
            continue
        diff = ["%s expected %s got %s" % (k, c["expect"][k], got[k]) for k, _ in CHECKS if c["expect"][k] != got[k]]
        diff += ["count %s expected %s got %s" % (k, v, r["counts"].get(k)) for k, v in sorted(c.get("counts", {}).items()) if r["counts"].get(k) != v]
        if rc != c["exit"]:
            diff.append("exit expected %d got %d" % (c["exit"], rc))
        nonpass = {k: v for k, v in got.items() if v != "PASS"}
        focus = " ".join("%s=%s" % (k, got[k]) for k in c["focus"])
        if diff:
            bad += 1
            print("FAIL %s: %s" % (c["name"], "; ".join(diff)))
        else:
            print("PASS %-36s exit=%d under_test: %s | non-PASS: %s | %d other checks PASS%s" % (
                c["name"], rc, focus, json.dumps(nonpass, sort_keys=True) if nonpass else "none", len(CHECKS) - len(nonpass),
                " | counts ok: %s" % json.dumps(c["counts"], sort_keys=True) if c.get("counts") else ""))
    print("selftest: %d cases, %d failed" % (len(cases), bad))
    return 3 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("collect"); p.add_argument("dir"); p.add_argument("--hours", type=int, default=168)
    p.add_argument("--sudo", action="store_true", help="prefix each read-only command with sudo -n")
    p = sub.add_parser("audit"); p.add_argument("dir"); p.add_argument("--config"); p.add_argument("--json")
    p.add_argument("--no-redact", action="store_true")
    p = sub.add_parser("known-keys"); p.add_argument("dir")
    p = sub.add_parser("selftest"); p.add_argument("dir")
    args = ap.parse_args()
    if args.cmd == "collect":
        return collect(args)
    if args.cmd == "audit":
        r = audit_snapshot(args.dir, load_cfg(args.config), redact=not args.no_redact)
        if args.json:
            with open(args.json, "w") as f:
                json.dump(r, f, indent=1, sort_keys=True)
        print(render(r))
        return r["exit_code"]
    if args.cmd == "known-keys":
        keys = parse_keys(Snap(args.dir).text("authorized_keys.txt"))
        if keys is None:
            print("authorized_keys data not in snapshot", file=sys.stderr)
            return 4
        print(json.dumps({"known_keys": sorted(set(k["fp"] for k in keys))}, indent=1))
        return 0
    if args.cmd == "selftest":
        return selftest(args)
    ap.print_help()
    return 4


if __name__ == "__main__":
    sys.exit(main())
