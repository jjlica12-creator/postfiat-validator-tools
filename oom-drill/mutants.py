#!/usr/bin/env python3
"""Mutation test: break one rule of oom_precheck.py at a time and confirm the self-test notices.

Each mutant is a text replacement that must match exactly once. A mutant is KILLED when
the self-test exits non-zero; the failing case lines are printed so it is visible how.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MUTANTS = [
    ("M01 warn line becomes inclusive (<=)", "if p < a.mem_warn_pct:", "if p <= a.mem_warn_pct:"),
    ("M02 no swap configured counts as PASS", 'return "WARN", "no swap configured', 'return "PASS", "no swap configured'),
    ("M03 kernel OOM kill only warns", 'if n >= a.kernel_oom_fail:\n        return "FAIL"', 'if n >= a.kernel_oom_fail:\n        return "WARN"'),
    ("M04 docker OOMKilled flag ignored", 'if ds is not None and ds["oom_killed"]:', 'if False:'),
    ("M05 unreadable counter defaults to 0", "return int(m.group(1)) if m else None\n\n\ndef psi_avg60", "return int(m.group(1)) if m else 0\n\n\ndef psi_avg60"),
    ("M06 UNKNOWN outranks FAIL in the exit code", 'if "FAIL" in statuses:\n        return 2\n    if "UNKNOWN" in statuses:\n        return 3',
     'if "UNKNOWN" in statuses:\n        return 3\n    if "FAIL" in statuses:\n        return 2'),
    ("M07 inject with an UNKNOWN check reads NOT_FIRED", 'if "UNKNOWN" in linked:\n        return "UNKNOWN"', 'if "UNKNOWN" in linked:\n        return "NOT_FIRED"'),
    ("M08 syncing counts as healthy", 'STATES_OK = ("full", "proposing", "validating")', 'STATES_OK = ("full", "proposing", "validating", "syncing")'),
    ("M09 recent-start check removed", "if up_min < a.min_uptime_min:", "if False:"),
    ("M10 missing OOM source counts as PASS", "if ev is None or ds is None:", "if False:"),
    ("M11 swap fail line never reached", "if p >= a.swap_fail_pct:", "if False:"),
    ("M12 missing PSI line reads 0.0", "return float(m.group(1)) if m else None", "return float(m.group(1)) if m else 0.0"),
]


def main():
    src = open(os.path.join(HERE, "oom_precheck.py")).read()
    killed = 0
    for title, old, new in MUTANTS:
        if src.count(old) != 1:
            print("BROKEN  %s: pattern matches %d times" % (title, src.count(old)))
            continue
        tmp = tempfile.mkdtemp(prefix="oomdrill-mutant-")
        try:
            with open(os.path.join(tmp, "oom_precheck.py"), "w") as f:
                f.write(src.replace(old, new))
            shutil.copytree(os.path.join(HERE, "fixtures"), os.path.join(tmp, "fixtures"))
            r = subprocess.run([sys.executable, os.path.join(tmp, "oom_precheck.py"), "selftest"],
                               capture_output=True, text=True, timeout=120)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        bad = [l for l in r.stdout.splitlines() if l.startswith(("FAIL", "CRASH"))]
        if r.returncode != 0 and bad:
            killed += 1
            print("KILLED  %s (selftest exit %d, %d case(s))" % (title, r.returncode, len(bad)))
            for l in bad:
                print("          " + l.split("  rc=")[0] + "  [" + l.split("[", 1)[-1])
        else:
            print("SURVIVED %s (selftest exit %d)" % (title, r.returncode))
    print("mutants: %d/%d killed" % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
