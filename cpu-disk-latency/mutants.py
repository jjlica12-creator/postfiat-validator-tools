#!/usr/bin/env python3
"""mutants.py - check that selftest.py notices when the tool is broken.

Each mutant is one small text change to perf_latency_report.py. The changed
copy is written to a temporary folder and selftest.py is run against it. A
mutant is CAUGHT when the self-test fails. Exit 0 only if all are caught.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "perf_latency_report.py")

# id, what it breaks, old text, new text
MUTANTS = [
    ("M01", "steal p95 FAIL threshold 10 -> 1000", '"steal_p95_fail": 10.0', '"steal_p95_fail": 1000.0'),
    ("M02", "steal p95 WARN threshold 2 -> 200", '"steal_p95_warn": 2.0', '"steal_p95_warn": 200.0'),
    ("M03", "disk await FAIL threshold 50 -> 5000 ms", '"await_p95_fail_ms": 50.0', '"await_p95_fail_ms": 5000.0'),
    ("M04", "threshold compare >= becomes > for FAIL", "    if value >= fail:", "    if value > fail:"),
    ("M05", "threshold compare >= becomes > for WARN", "    if value >= warn:", "    if value > warn:"),
    ("M06", "missing column is skipped instead of UNKNOWN",
     '            return [], "column %s missing" % name', "            continue"),
    ("M07", "unreadable value is skipped instead of UNKNOWN",
     '            return [], "column %s has an unreadable value at %s" % (name, r.get("timestamp", "?"))',
     "            continue"),
    ("M08", "unreadable value is read as 0", "        return None\n    return v if math.isfinite(v) else None",
     "        return 0.0\n    return v if math.isfinite(v) else None"),
    ("M09", "gaps are never detected (gap factor 1.5 -> 1000)", '"gap_factor": 1.5', '"gap_factor": 1000.0'),
    ("M10", "gaps and restarts no longer downgrade PASS", "    elif gaps or restarts:", "    elif False:"),
    ("M11", "restart markers are ignored", "                restarts.append(parse_ts(parts[2]))", "                pass"),
    ("M12", "low coverage is no longer UNKNOWN", '"coverage_unknown_pct": 50.0', '"coverage_unknown_pct": 0.0'),
    ("M13", "loop devices are no longer ignored", 'r"^(loop|ram|zram|sr|fd)\\d*$"', 'r"^(nothing)\\d*$"'),
    ("M14", "run queue is not scaled by the CPU count", "st[\"status\"] = level(st[\"p95\"], warn * scale, fail * scale)",
     "st[\"status\"] = level(st[\"p95\"], warn, fail)"),
    ("M15", "missing ncpu is treated as 1 CPU", "    if ncpu is None or ncpu < 1:\n", "    if False:\n"),
    ("M16", "steal single-spike (max) rule removed", 'if status == "PASS" and st["max"] >= T["steal_max_warn"]:',
     "if False:"),
    ("M17", "steal worst-day-mean rule removed", 'if daymeans[worst_day] >= T["steal_daymean_fail"]:', "if False:"),
    ("M18", "p95 becomes the median", '"p95": pctl(values, 95)', '"p95": pctl(values, 50)'),
    ("M19", "p95 becomes the maximum", '"p95": pctl(values, 95)', '"p95": max(values)'),
    ("M20", "UNKNOWN ranks below PASS", '"UNKNOWN": 2, "FAIL": 3}', '"UNKNOWN": -1, "FAIL": 3}'),
    ("M21", "UNKNOWN ranks above FAIL", '"UNKNOWN": 2, "FAIL": 3}', '"UNKNOWN": 4, "FAIL": 3}'),
    ("M22", "UNKNOWN exits 0", '"FAIL": 2, "UNKNOWN": 3}', '"FAIL": 2, "UNKNOWN": 0}'),
    ("M23", "missing cpu.csv is not reported", '        return {"status": "UNKNOWN", "detail": "cpu.csv not found"}',
     "        pass"),
    ("M24", "missing queue/disk sample times are not checked", "    if missing == 0:\n        return check",
     "    if True:\n        return check"),
    ("M25", "busy is computed as idle", '"busy": None if idle is None else round(100.0 - idle, 2)',
     '"busy": None if idle is None else idle'),
    ("M26", "CPU busy check uses idle directly", "    busy = [round(100.0 - v, 2) for v in vals]", "    busy = list(vals)"),
    ("M27", "missing value written as 0 in intervals.csv", '    return "" if v is None else ("%g" % v)',
     '    return "0" if v is None else ("%g" % v)'),
    ("M28", "disk value of an interval is the smallest device, not the largest",
     '"await": max(aw) if aw and None not in aw else None', '"await": min(aw) if aw and None not in aw else None'),
    ("M29", "iowait FAIL threshold 20 -> 2000", '"iowait_p95_fail": 20.0', '"iowait_p95_fail": 2000.0'),
    ("M30", "disk %util FAIL threshold 80 -> 8000", '"util_p95_fail": 80.0', '"util_p95_fail": 8000.0'),
    ("M31", "headroom ignores disk await", 'for c in ("C03", "C06", "C07")])', 'for c in ("C03", "C07")])'),
    ("M33", "C05 graded on the instant runq-sz again (the v1.0.0 defect)",
     'checks["C05"] = check_simple(queue, "ldavg-1",', 'checks["C05"] = check_simple(queue, "runq-sz",'),
    ("M34", "burst baseline is ignored", "    if baseline is not None:\n        st[\"baseline_pct\"]", "    if False:\n        st[\"baseline_pct\"]"),
    ("M35", "burst baseline WARN share 0.7 -> 7", '"baseline_warn_share": 0.7', '"baseline_warn_share": 7.0'),
    ("M36", "burst baseline compare >= becomes >", "        if daymeans[wd] >= baseline:", "        if daymeans[wd] > baseline:"),
    ("M32", "worst intervals sorted smallest first", "have.sort(key=lambda r: (-r[f], r[\"ts\"]))",
     "have.sort(key=lambda r: (r[f], r[\"ts\"]))"),
]


def main():
    src = open(TOOL, encoding="utf-8").read()
    tmp = tempfile.mkdtemp(prefix="plr-mutants-")
    caught = 0
    try:
        base = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), "-q"],
                              capture_output=True, text=True)
        print("unchanged tool: %s" % base.stdout.strip().splitlines()[-1])
        if base.returncode != 0:
            print("self-test fails on the unchanged tool; mutant results would mean nothing")
            return 1
        for mid, what, old, new in MUTANTS:
            if src.count(old) != 1:
                print("%s NOT APPLIED (text found %d times): %s" % (mid, src.count(old), what))
                continue
            path = os.path.join(tmp, mid + ".py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace(old, new))
            r = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), "-q", "--tool", path],
                               capture_output=True, text=True)
            fails = [l.split()[1] if l.split()[1] != "X" else l.split()[2]
                     for l in r.stdout.splitlines() if l.startswith("FAIL")]
            ok = r.returncode != 0
            caught += 1 if ok else 0
            print("%s %-8s %-58s failing: %s" % (mid, "CAUGHT" if ok else "SURVIVED", what,
                                                 ",".join(fails[:6]) or "-"))
    finally:
        if os.path.basename(tmp).startswith("plr-mutants-"):
            shutil.rmtree(tmp, ignore_errors=True)
    print("MUTANTS: %d of %d caught" % (caught, len(MUTANTS)))
    return 0 if caught == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
