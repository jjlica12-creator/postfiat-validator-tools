#!/usr/bin/env python3
"""Mutation check: each mutant is a copy of ssh_access_audit.py with one rule broken.
The self-test must fail (exit 3) on every mutant through a case assertion, not a crash."""
import os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "ssh_access_audit.py")).read()
MUTANTS = [
    ("M01 root login yes not a FAIL", 'elif v == "yes":', 'elif v == "never":'),
    ("M02 root login by key passes", 'put("C01", "WARN", "permitrootlogin %s: root can log in with a key" % v + root_keys_note(s))', 'put("C01", "PASS", "")'),
    ("M03 password login ignored", 'elif pw == "yes":', 'elif pw == "never":'),
    ("M04 keyboard-interactive ignored", 'elif kbd == "yes":', 'elif kbd == "never":'),
    ("M05 auth-tries limit off by one", 'elif int(v) > cfg["max_auth_tries"]:', 'elif int(v) >= cfg["max_auth_tries"]:'),
    ("M06 missing sshd setting passes", 'put("C01", "UNKNOWN", "permitrootlogin not in snapshot")', 'put("C01", "PASS", "")'),
    ("M07 accepted password login passes", "if pw_acc:", "if False:"),
    ("M08 keyboard-interactive login not counted", 'pw_acc = [a for a in acc if a["method"] in ("password", "keyboard-interactive")]',
     'pw_acc = [a for a in acc if a["method"] in ("password",)]'),
    ("M09 login with removed key ignored", "if gone:", "if False:"),
    ("M10 unknown key passes", "if unknown:", "if False:"),
    ("M11 no known_keys list passes", 'put("C06", "UNKNOWN", "no known_keys list configured', 'put("C06", "PASS", "no known_keys list configured'),
    ("M12 missing authorized_keys passes", 'put("C06", "UNKNOWN", "authorized_keys data not in snapshot")', 'put("C06", "PASS", "")'),
    ("M13 new-source window doubled", "if now - t0 < nh * 3600 and", "if now - t0 < nh * 7200 and"),
    ("M14 known_sources ignored", "and not known_src(a))", "and True)"),
    ("M15 short window not UNKNOWN", "if hours < 2 * nh:", "if hours < 0:"),
    ("M16 rate threshold exclusive", 'put("C08", "WARN" if rate >= cfg', 'put("C08", "WARN" if rate > cfg'),
    ("M17 failures after the login counted", "if src == a and t < t0)", "if src == a)"),
    ("M18 failures-before-login off by one", 'if n >= cfg["fail_then_accept_min"]:', 'if n > cfg["fail_then_accept_min"]:'),
    ("M19 throttling ignored", 'if j["throttle_drops"] or j["throttle_starts"] or j["throttle_dropped"]:', "if False:"),
    ("M35 dropped total from the exit line ignored", 'or j["throttle_starts"] or j["throttle_dropped"]:', 'or j["throttle_starts"]:'),
    ("M36 dropped connections counted as lines", 'j["throttle_dropped"] += int(a.group(1))', 'j["throttle_dropped"] += 1'),
    ("M37 accepted sources counted as logins", '"accepted_sources": len(set(a["src"] for a in acc)),', '"accepted_sources": len([a["src"] for a in acc]),'),
    ("M20 not-in-sudoers passes", 'if su["not_in_sudoers"]:', "if False:"),
    ("M21 refused sudo ignored", 'elif su["auth_problems"]:', "elif False:"),
    ("M22 public admin port ignored", '        if admin:\n            put("C12"', '        if False:\n            put("C12"'),
    ("M23 private address treated as loopback", 'cls = "loopback" if ip.is_loopback else', 'cls = "loopback" if (ip.is_loopback or ip.version == 4 and not ip.is_unspecified) else'),
    ("M24 missing listeners pass", 'put("C12", "UNKNOWN", "listening sockets not in snapshot")', 'put("C12", "PASS", "")'),
    ("M25 inactive firewall passes", 'put("C13", "WARN", "host firewall (ufw) is inactive', 'put("C13", "PASS", "host firewall (ufw) is inactive'),
    ("M26 firewall admin port passes", 'put("C13", "FAIL", d13', 'put("C13", "PASS", d13'),
    ("M27 SSH open to anywhere ignored", 'if wide or fw["default_in"] == "allow":', "if False:"),
    ("M28 v6 firewall rules not read", r'(\S+)(?: \(v6\))?\s+(ALLOW|LIMIT', r'(\S+)\s+(ALLOW|LIMIT'),
    ("M29 UNKNOWN does not change exit", 'elif "WARN" in statuses or "UNKNOWN" in statuses:', 'elif "WARN" in statuses:'),
    ("M30 FAIL exit code wrong", 'overall, rc = "FAIL", 2', 'overall, rc = "FAIL", 1'),
    ("M31 empty file read as collected", "return t if t.strip() else None", "return t"),
    ("M32 invalid users not counted as failures", 'j["invalid"] += 1\n            j["fail"].append((t, a.group(1)))', 'j["invalid"] += 1'),
    ("M33 missing firewall status passes", 'put("C14", "UNKNOWN", "firewall status not in snapshot")', 'put("C14", "PASS", "")'),
    ("M34 missing journal passes", 'put(cid, "UNKNOWN", "sshd journal not in snapshot")', 'put(cid, "PASS", "")'),
]
bad = 0
tmp = tempfile.mkdtemp(prefix="sshaudit-mutants-")
try:
    fx = os.path.join(tmp, "fx")
    subprocess.run([sys.executable, os.path.join(HERE, "make_fixtures.py"), fx], check=True, capture_output=True)
    for name, old, new in MUTANTS:
        if SRC.count(old) != 1:
            print("ERROR %s: pattern found %d times" % (name, SRC.count(old))); bad += 1; continue
        path = os.path.join(tmp, "mutant.py")
        open(path, "w").write(SRC.replace(old, new))
        p = subprocess.run([sys.executable, path, "selftest", fx], capture_output=True, text=True)
        fails = [l for l in p.stdout.splitlines() if l.startswith("FAIL ")]
        crash = "Traceback" in p.stderr or any("CRASH" in l for l in fails)
        ok = p.returncode == 3 and fails and not crash
        bad += 0 if ok else 1
        print("%s %s: selftest exit=%d, %d case(s) failed%s" % ("KILLED  " if ok else "SURVIVED", name, p.returncode, len(fails), " (crash)" if crash else ""))
        for l in fails[:2]:
            print("    " + l)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("mutants: %d, not killed by an assertion: %d" % (len(MUTANTS), bad))
sys.exit(1 if bad else 0)
