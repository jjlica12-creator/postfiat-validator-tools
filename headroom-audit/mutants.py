#!/usr/bin/env python3
"""Mutation check: each mutant is a copy of headroom_audit.py with one piece of logic
broken. The self-test must fail (exit 3) on every mutant by a case assertion."""
import os, subprocess, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "headroom_audit.py")).read()
MUTANTS = [
    ("M01 fail threshold never reached", 'if pct >= cfg["fail_pct"]:', 'if pct >= 1e9:'),
    ("M02 warn threshold never reached", 'if pct >= cfg["warn_pct"]:', 'if pct >= 1e9:'),
    ("M03 warn boundary exclusive", 'if pct >= cfg["warn_pct"]:', 'if pct > cfg["warn_pct"] + 0.05:'),
    ("M04 fd check reads hard limit", "soft = lim.split()[3]", "soft = lim.split()[4]"),
    ("M05 headroom is the limit", '"headroom": limit - used,', '"headroom": limit,'),
    ("M06 memory warn ignored", '"WARN" if pct < cfg["mem_avail_warn_pct"] else "PASS"', '"PASS"'),
    ("M07 memory fail ignored", '"FAIL" if pct < cfg["mem_avail_fail_pct"] else', '"WARN" if pct < 0 else'),
    ("M08 oom kills ignored", "if kills > 0:", "if kills > 99:"),
    ("M09 positive oom adj ignored", "elif adj > 0:", "elif adj > 9999:"),
    ("M10 swapped process ignored", 'if proc > 0 and r["status"] == "PASS":', "if False:"),
    ("M11 thp always accepted", 'st = "WARN" if mode == "always" else "PASS"', 'st = "PASS"'),
    ("M12 somaxconn never warns", 'st = "PASS" if v >= cfg["min_somaxconn"] else "WARN"', 'st = "PASS"'),
    ("M13 missing file passes", 'checks[cid] = {"status": "UNKNOWN", "raw": [], "note": "missing in snapshot: %s" % e}',
     'checks[cid] = {"status": "PASS", "raw": [], "note": ""}'),
    ("M14 unknown does not change exit", 'elif "WARN" in statuses or "UNKNOWN" in statuses:', 'elif "WARN" in statuses:'),
    ("M15 fail does not change exit", 'overall, rc = "FAIL", 2', 'overall, rc = "FAIL", 1'),
    ("M16 pids limit ignored", 'return ratio(cur, int(mx), cfg, "tasks in cgroup", raw)',
     'return {"status": "PASS", "raw": raw}'),
    ("M17 rss compared with itself", 'return ratio(kb(rss), kb(tot), cfg, "kB resident', 'return ratio(0, kb(tot), cfg, "kB resident'),
    ("M19 missing oom events treated as zero kills", "    kills = None\n    ev = s.text", "    kills = 0\n    ev = s.text"),
    ("M18 conntrack absent treated as pass", '"status": "NOT_APPLICABLE", "raw": [], "note": "nf_conntrack is not loaded"',
     '"status": "PASS", "raw": [], "note": "nf_conntrack is not loaded"'),
]
bad = 0
tmp = tempfile.mkdtemp(prefix="headroom-mutants-")
try:
    for name, old, new in MUTANTS:
        if SRC.count(old) != 1:
            print("ERROR %s: pattern found %d times" % (name, SRC.count(old))); bad += 1; continue
        path = os.path.join(tmp, "mutant.py")
        open(path, "w").write(SRC.replace(old, new))
        p = subprocess.run([sys.executable, path, "selftest", os.path.join(HERE, "fixtures")],
                           capture_output=True, text=True)
        fails = [l for l in p.stdout.splitlines() if l.startswith("FAIL ")]
        crash = "Traceback" in p.stderr or any("CRASH" in l for l in fails)
        ok = p.returncode == 3 and fails and not crash
        bad += 0 if ok else 1
        print("%s %s: selftest exit=%d, %d case(s) failed%s" % ("KILLED  " if ok else "SURVIVED", name, p.returncode, len(fails), " (crash)" if crash else ""))
        for l in fails[:2]:
            print("    " + " ".join(l.split()))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("mutants: %d, not killed by an assertion: %d" % (len(MUTANTS), bad))
sys.exit(1 if bad else 0)
