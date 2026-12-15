#!/usr/bin/env python3
"""Mutation check for memtrend.py: each mutant breaks one rule; the self-test must fail.
usage: mutants.py [path/to/memtrend.py]   exit 0 = every mutant was caught by an assertion."""
import os, shutil, subprocess, sys, tempfile

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "memtrend.py")
MUTANTS = [
    ("M1 restart reset not detected", 'if prev is not None and prev - consumed >= opt["reset_drop_kb"]:', 'if False:'),
    ("M2 slope per hour instead of per day", 'xs = [(p[1] - t0) / 86400.0 for p in pts]', 'xs = [(p[1] - t0) / 3600.0 for p in pts]'),
    ("M3 insufficient-data gate removed", 'if len(pts) < opt["min_points"] or span_h < opt["min_span_h"]:', 'if False:'),
    ("M4 swap left out of the projection", 'd_all = days_to(mem_total + swap_total, slope)', 'd_all = days_to(mem_total, slope)'),
    ("M5 fit-quality gate removed", 'if r2 < opt["min_r2"]:', 'if False:'),
    ("M6 no-growth gate removed", 'if slope < opt["min_growth_kb_day"]:', 'if slope == 0:'),
    ("M7 swap use not counted as consumed", 'consumed = mem_total - avail + swpused', 'consumed = mem_total - avail'),
    ("M8 missing MemTotal treated as 4 GiB", 'mem_total, swap_total = mi.get("MemTotal"), mi.get("SwapTotal")', 'mem_total, swap_total = mi.get("MemTotal", 4194304), mi.get("SwapTotal", 0)'),
]
text = open(SRC).read()
tmp = tempfile.mkdtemp(prefix="memtrend-mutants-")
survived = crash_only = 0
try:
    for name, old, new in MUTANTS:
        if text.count(old) != 1:
            print("ERROR %s: pattern found %d times" % (name, text.count(old))); survived += 1; continue
        path = os.path.join(tmp, "memtrend.py")
        with open(path, "w") as f:
            f.write(text.replace(old, new))
        p = subprocess.run([sys.executable, path, "selftest"], capture_output=True, text=True, timeout=300)
        fails = [l for l in p.stdout.splitlines() if l.startswith("FAIL")]
        asserted = [l for l in fails if "CRASH" not in l]
        if p.returncode == 0 or not fails:
            survived += 1; verdict = "SURVIVED"
        elif not asserted:
            crash_only += 1; verdict = "KILLED (crash only)"
        else:
            verdict = "KILLED by assertion"
        print("%s -> selftest rc=%d, %d FAIL lines: %s" % (name, p.returncode, len(fails), verdict))
        for l in fails:
            print("    " + l[:230])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("mutants: %d, survived %d, killed only by a crash %d" % (len(MUTANTS), survived, crash_only))
sys.exit(0 if survived == 0 and crash_only == 0 else 1)
