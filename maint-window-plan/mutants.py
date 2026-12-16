#!/usr/bin/env python3
"""Mutation check: each mutant breaks one rule in a copy of the tool; the self-test
must then fail through reported case failures (not a crash)."""
import os, shutil, subprocess, sys, tempfile

MUTANTS = [
    ("M1_missing_number_reads_as_zero", "    if isinstance(x, bool) or x is None:\n        return None", "    if isinstance(x, bool) or x is None:\n        return 0.0"),
    ("M2_margin_counts_self", "margin = int(prop - quo)", "margin = int(prop - quo) + 1"),
    ("M3_missed_rounded_down", "missed = math.ceil(away / interval)", "missed = math.floor(away / interval)"),
    ("M4_resync_ignored", 'away = p["outage_seconds"] + p["resync_seconds"]', 'away = p["outage_seconds"]'),
    ("M5_wait_outranks_unknown", 'ORDER = ["GO", "WAIT", "UNKNOWN", "NO-GO"]', 'ORDER = ["GO", "UNKNOWN", "WAIT", "NO-GO"]'),
    ("M6_flag_ledger_ignored", "if eta > start + away + g:", "if True:"),
    ("M7_round_status_ignored", 'if last_status != "COMPLETE":', "if False:"),
    ("M8_missing_amendment_flag_is_go", "if not isinstance(ab, bool):", "if False:"),
    ("M9_30d_floor_uses_before_value", '"GO" if after >= floor else "WAIT"', '"GO" if before >= floor else "WAIT"'),
    ("M11_vhs_lag_from_sample_2", "snap_age, lag = start - col, abs(q1 - vidx)", "snap_age, lag = start - col, abs((q2 or q1) - vidx)"),
    ("M10_round_guard_ignored", 'elif hours < p["round_guard_hours"]:', "elif False:"),
]
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "maint_window_plan.py")).read()
bad = 0
for name, old, new in MUTANTS:
    if src.count(old) != 1:
        print("%-34s ERROR: pattern found %d times" % (name, src.count(old))); bad += 1; continue
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "maint_window_plan.py"), "w").write(src.replace(old, new))
        shutil.copytree(os.path.join(here, "fixtures"), os.path.join(d, "fixtures"))
        r = subprocess.run([sys.executable, os.path.join(d, "maint_window_plan.py"), "selftest"], capture_output=True, text=True)
    fails = [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
    crashed = any("CRASH" in l for l in fails) or "Traceback" in r.stderr
    killed = r.returncode == 1 and fails and not crashed
    if not killed:
        bad += 1
    print("%-34s %s rc=%d failing cases=%d crash=%s" % (name, "KILLED" if killed else "SURVIVED", r.returncode, len(fails), crashed))
    for l in fails:
        print("    " + l)
print("mutants: %d, not cleanly killed: %d" % (len(MUTANTS), bad))
sys.exit(1 if bad else 0)
