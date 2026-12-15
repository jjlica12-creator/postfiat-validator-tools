#!/usr/bin/env python3
"""Mutation check for patch_audit.py. Each mutant is a copy of the script with one
piece of logic broken; the self-test must fail on it through a case assertion
(a 'FAIL case' line), not through a crash. Runs in a temporary directory that is
removed afterwards. Exit 0 only if the unmodified script passes and every mutant is killed."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MUTANTS = [
    ("A reboot flag ignored", 'if rr is None:', 'if rr is None or True:'),
    ("B reboot age limit ignored", 'days > opts.max_reboot_days:', 'days > 10**9:'),
    ("C kernel comparison off", 'if kernel_tuple(newest)[0] > rk[0]:', 'if False:'),
    ("D security pocket not recognised", 'any("-security" in s for s in u["suites"])',
     'any("-nomatch" in s for s in u["suites"])'),
    ("E stale package lists accepted", 'if hours > opts.max_list_age_hours:', 'if False:'),
    ("F unattended-upgrades off not seen", 'if uu in ("0", ""):', 'if False:'),
    ("G timer state ignored",
     'if not b or b.get("UnitFileState") != "enabled" or b.get("ActiveState") != "active":', 'if False:'),
    ("H automatic reboot ignored", 'elif ar in ("true", "1", "yes"):', 'elif False:'),
    ("I live-restore assumed on", 'live, live_src = lr.strip() == "true", "docker info"',
     'live, live_src = True, "docker info"'),
    ("J every package treated as blacklisted", '"blacklisted": blacklisted(name, blacklist)}', '"blacklisted": True}'),
    ("K blacklist never matches", '"blacklisted": blacklisted(name, blacklist)}', '"blacklisted": False}'),
    ("L every origin counts as allowed",
     'if all(fnmatch.fnmatchcase(rel.get(k, ""), v) for k, v in pat.items()):', 'if True:'),
    ("M pending upgrade not detected",
     'pending = bool(p["candidate"]) and p["candidate"] != p["installed"] and \\', 'pending = False and \\'),
    ("N docker/containerd coupling ignored",
     'hard = [k for k in ("Requires", "BindsTo", "PartOf") if "containerd.service" in unit.get(k, "").split()]',
     'hard = []'),
    ("O needrestart exclusion always found", 'if re.search(pat, "docker.service"):', 'if True:'),
    ("P restart policy no accepted", 'if pol in ("always", "unless-stopped"):',
     'if pol in ("always", "unless-stopped", "no", "on-failure"):'),
    ("Q idle unattended log accepted", 'elif (now - last_run) / 86400.0 > opts.max_uu_idle_days:', 'elif False:'),
    ("R exit code always 0", '"checks": checks, "overall": overall, "exit_code": worst}',
     '"checks": checks, "overall": overall, "exit_code": 0}'),
    ("S UNKNOWN treated as PASS for the exit code", '"UNKNOWN": 1,', '"UNKNOWN": 0,'),
]


def selftest(workdir):
    p = subprocess.run([sys.executable, os.path.join(workdir, "patch_audit.py"), "selftest"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def main():
    with open(os.path.join(HERE, "patch_audit.py")) as f:
        src = f.read()
    tmp = tempfile.mkdtemp(prefix="patch_audit_mutants_")
    bad = 0
    try:
        shutil.copytree(os.path.join(HERE, "fixtures"), os.path.join(tmp, "fixtures"))
        shutil.copy(os.path.join(HERE, "patch_audit.py"), tmp)
        rc, out = selftest(tmp)
        print("baseline (unmodified): selftest rc=%d  %s" % (rc, out.strip().splitlines()[-1]))
        if rc != 0:
            bad += 1
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                print("NOT APPLIED %s: target text found %d times" % (name, src.count(old)))
                bad += 1
                continue
            with open(os.path.join(tmp, "patch_audit.py"), "w") as f:
                f.write(src.replace(old, new))
            rc, out = selftest(tmp)
            fails = [l for l in out.splitlines() if l.startswith("FAIL case")]
            crashes = [l for l in fails if " CRASH " in l] + (["traceback"] if "Traceback" in out else [])
            killed = rc == 1 and fails and not crashes
            print("%s mutant %s: selftest rc=%d, %d case(s) failed by assertion, %d crash(es)"
                  % ("KILLED  " if killed else "SURVIVED", name, rc, len(fails) - len([c for c in crashes if c != "traceback"]), len(crashes)))
            for l in fails[:3]:
                print("    " + " ".join(l.split()))
            if len(fails) > 3:
                print("    ... and %d more failing case(s)" % (len(fails) - 3))
            if not killed:
                bad += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants: %d, not killed or not applied: %d -> %s" % (len(MUTANTS), bad, "FAIL" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
