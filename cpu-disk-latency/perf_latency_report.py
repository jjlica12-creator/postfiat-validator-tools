#!/usr/bin/env python3
"""perf_latency_report.py - CPU steal, iowait, run-queue and disk-latency report
for a validator host, built from existing sysstat history.

Read-only. Python standard library only. It never talks to the node and never
runs a benchmark. It reads a snapshot folder written by collect.sh:

    cpu.csv    sadf -d <sa file> -- -u ALL   (all days concatenated)
    queue.csv  sadf -d <sa file> -- -q
    disk.csv   sadf -d <sa file> -- -d
    meta.txt   ncpu=<n>

Usage:
    perf_latency_report.py audit DIR [--out OUTDIR] [--top N] [--baseline-pct P]

    --baseline-pct P   for burstable instances: the CPU share (percent of all
                       vCPUs) the plan lets you use all day without spending
                       burst credit. With it, C04 also compares the busiest
                       day's mean CPU busy with P: at or above P is FAIL
                       (credit drains all day), at or above 70% of P is WARN.

Checks (status PASS / WARN / FAIL / UNKNOWN):
    C01 sample coverage   gaps, restarts, share of expected samples present
                          (any gap is WARN; gaps at the daily file rollover
                          are counted separately in the detail)
    C02 CPU steal         time the hypervisor gave our vCPUs to someone else
    C03 CPU iowait        time the CPUs sat idle waiting for disk
    C04 CPU busy          100 - idle
    C05 run queue         1-minute load average (ldavg-1) per CPU. runq-sz is
                          shown for information only: sysstat records it as
                          one instant per sample, taken while the collector
                          and other timers are starting, so it over-reads
    C06 disk await        average time per disk request, real disks only
    C07 disk %util        share of time the disk was busy, real disks only

A missing file, a missing column or an unreadable value makes the check
UNKNOWN. UNKNOWN is never reported as PASS.

Exit code: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN (worst check wins,
FAIL > UNKNOWN > WARN > PASS).
"""
import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

TOOL_VERSION = "1.0.1"

# Thresholds. A value AT the threshold counts as reaching it (>=).
T = {
    "coverage_unknown_pct": 50.0,   # below this share of expected samples: UNKNOWN
    "gap_factor": 1.5,              # a step longer than 1.5 x the normal interval is a gap
    "steal_p95_warn": 2.0, "steal_p95_fail": 10.0,
    "steal_max_warn": 10.0, "steal_daymean_fail": 5.0,
    "iowait_p95_warn": 5.0, "iowait_p95_fail": 20.0,
    "busy_p95_warn": 60.0, "busy_p95_fail": 85.0,
    "baseline_warn_share": 0.7,     # worst-day mean busy >= 70% of the burst baseline: WARN
    "load1_p95_warn_per_cpu": 1.0, "load1_p95_fail_per_cpu": 2.0,
    "await_p95_warn_ms": 10.0, "await_p95_fail_ms": 50.0,
    "util_p95_warn": 50.0, "util_p95_fail": 80.0,
}
IGNORED_DEV = re.compile(r"^(loop|ram|zram|sr|fd)\d*$")
RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}
CHECKS = ["C01", "C02", "C03", "C04", "C05", "C06", "C07"]
NAMES = {"C01": "sample coverage", "C02": "CPU steal", "C03": "CPU iowait",
         "C04": "CPU busy", "C05": "run queue", "C06": "disk await",
         "C07": "disk %util"}


def parse_ts(text):
    """'2026-12-17 00:10:00 UTC' -> epoch seconds, or None."""
    try:
        t = datetime.strptime(text.replace(" UTC", ""), "%Y-%m-%d %H:%M:%S")
        return int(t.replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def num(text):
    """A number, or None when the value is missing or not a number."""
    if text is None:
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def read_sadf(path):
    """Read one concatenated sadf -d file.

    Returns (rows, restarts, present). rows are dicts keyed by the header
    names of the block they sit in. restarts are timestamps of LINUX-RESTART
    lines. present is False when the file does not exist."""
    rows, restarts = [], []
    if not os.path.isfile(path):
        return rows, restarts, False
    header = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line:
                continue
            if line.startswith("#"):
                header = line[1:].strip().split(";")
                continue
            parts = line.split(";")
            if len(parts) >= 4 and parts[3].startswith("LINUX-RESTART"):
                restarts.append(parse_ts(parts[2]))
                continue
            if header is None:
                continue
            rows.append(dict(zip(header, parts)))
    return rows, restarts, True


def pctl(values, p):
    """Nearest-rank percentile of a non-empty list."""
    s = sorted(values)
    k = max(1, math.ceil(p / 100.0 * len(s)))
    return s[k - 1]


def stats(values):
    return {"n": len(values), "mean": round(sum(values) / len(values), 3),
            "p95": pctl(values, 95), "max": max(values)}


def column(rows, name):
    """Values of one column. Returns (values, problem).

    problem is None when every row has a readable number; otherwise a short
    text. Callers turn any problem into UNKNOWN."""
    if not rows:
        return [], "no rows"
    vals = []
    for r in rows:
        if name not in r:
            return [], "column %s missing" % name
        v = num(r[name])
        if v is None:
            return [], "column %s has an unreadable value at %s" % (name, r.get("timestamp", "?"))
        vals.append(v)
    return vals, None


def level(value, warn, fail):
    if value >= fail:
        return "FAIL"
    if value >= warn:
        return "WARN"
    return "PASS"


def worst(statuses):
    return max(statuses, key=lambda s: RANK[s])


def check_coverage(cpu_rows, restarts, present):
    if not present:
        return {"status": "UNKNOWN", "detail": "cpu.csv not found"}
    stamps = [parse_ts(r.get("timestamp", "")) for r in cpu_rows]
    if not stamps or any(s is None for s in stamps):
        return {"status": "UNKNOWN", "detail": "no readable CPU samples"}
    stamps = sorted(set(stamps))
    if len(stamps) < 3:
        return {"status": "UNKNOWN", "detail": "fewer than 3 samples", "samples": len(stamps)}
    steps = [b - a for a, b in zip(stamps, stamps[1:])]
    nominal = sorted(steps)[len(steps) // 2]
    gaps = [{"after": iso(a), "before": iso(b), "seconds": b - a,
             "rollover": iso(a)[:10] != iso(b)[:10] and b - a <= 2.5 * nominal}
            for a, b in zip(stamps, stamps[1:]) if b - a > T["gap_factor"] * nominal]
    rollover = sum(1 for g in gaps if g["rollover"])
    expected = int(round((stamps[-1] - stamps[0]) / float(nominal))) + 1
    coverage = round(100.0 * len(stamps) / expected, 2)
    out = {"samples": len(stamps), "expected": expected, "coverage_pct": coverage,
           "nominal_interval_s": nominal, "gaps": gaps, "gap_count": len(gaps),
           "restarts": len(restarts), "first": iso(stamps[0]), "last": iso(stamps[-1])}
    if coverage < T["coverage_unknown_pct"]:
        out["status"] = "UNKNOWN"
        out["detail"] = "only %.2f%% of expected samples present" % coverage
    elif gaps or restarts:
        out["status"] = "WARN"
        out["detail"] = ("%d gap(s) (%d one-sample gaps at the daily file rollover, "
                         "%d other), %d restart marker(s); %d of %d samples (%.2f%%)" % (
                             len(gaps), rollover, len(gaps) - rollover, len(restarts),
                             len(stamps), expected, coverage))
    else:
        out["status"] = "PASS"
        out["detail"] = "%d of %d samples, no gaps" % (len(stamps), expected)
    return out


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def check_steal(cpu_rows):
    vals, problem = column(cpu_rows, "%steal")
    if problem:
        return {"status": "UNKNOWN", "detail": problem}
    st = stats(vals)
    days = {}
    for r, v in zip(cpu_rows, vals):
        days.setdefault(r.get("timestamp", "")[:10], []).append(v)
    daymeans = {d: round(sum(v) / len(v), 3) for d, v in days.items()}
    worst_day = max(daymeans, key=lambda d: daymeans[d])
    status = level(st["p95"], T["steal_p95_warn"], T["steal_p95_fail"])
    if daymeans[worst_day] >= T["steal_daymean_fail"]:
        status = "FAIL"
    if status == "PASS" and st["max"] >= T["steal_max_warn"]:
        status = "WARN"
    st.update({"status": status, "worst_day": worst_day,
               "worst_day_mean": daymeans[worst_day],
               "detail": "p95 %.2f%%, max %.2f%%, worst day mean %.3f%% (%s)" % (
                   st["p95"], st["max"], daymeans[worst_day], worst_day)})
    return st


def check_simple(rows, col, warn, fail, unit, scale=1.0):
    vals, problem = column(rows, col)
    if problem:
        return {"status": "UNKNOWN", "detail": problem}
    st = stats(vals)
    st["status"] = level(st["p95"], warn * scale, fail * scale)
    st["detail"] = "p95 %.2f%s, max %.2f%s, mean %.3f%s" % (
        st["p95"], unit, st["max"], unit, st["mean"], unit)
    return st


def check_busy(cpu_rows, baseline=None):
    vals, problem = column(cpu_rows, "%idle")
    if problem:
        return {"status": "UNKNOWN", "detail": problem}
    busy = [round(100.0 - v, 2) for v in vals]
    st = stats(busy)
    st["status"] = level(st["p95"], T["busy_p95_warn"], T["busy_p95_fail"])
    st["detail"] = "p95 %.2f%%, max %.2f%%, mean %.3f%%" % (st["p95"], st["max"], st["mean"])
    days = {}
    for r, b in zip(cpu_rows, busy):
        days.setdefault(r.get("timestamp", "")[:10], []).append(b)
    daymeans = {d: round(sum(v) / len(v), 3) for d, v in days.items()}
    wd = max(daymeans, key=lambda d: daymeans[d])
    st["worst_day"], st["worst_day_mean"] = wd, daymeans[wd]
    st["detail"] += ", busiest day mean %.3f%% (%s)" % (daymeans[wd], wd)
    if baseline is not None:
        st["baseline_pct"] = baseline
        if daymeans[wd] >= baseline:
            st["status"] = "FAIL"
        elif daymeans[wd] >= T["baseline_warn_share"] * baseline and st["status"] == "PASS":
            st["status"] = "WARN"
        st["detail"] += "; burst baseline %g%%, busiest day uses %.1f%% of it" % (
            baseline, 100.0 * daymeans[wd] / baseline)
    else:
        st["detail"] += "; burst baseline not given (--baseline-pct), not compared"
    return st


def match_cpu_times(check, rows, cpu_rows, what):
    """Queue and disk rows must exist for every CPU sample time. Missing
    times never stay PASS: under 50% present is UNKNOWN, otherwise WARN."""
    if check["status"] == "UNKNOWN":
        return check
    want = set(r.get("timestamp") for r in cpu_rows)
    have = set(r.get("timestamp") for r in rows)
    if not want:
        return check
    missing = len(want - have)
    check["missing_sample_times"] = missing
    if missing == 0:
        return check
    present = 100.0 * (len(want) - missing) / len(want)
    note = "; %s rows missing for %d of %d sample times" % (what, missing, len(want))
    if present < T["coverage_unknown_pct"]:
        check["status"] = "UNKNOWN"
    elif check["status"] == "PASS":
        check["status"] = "WARN"
    check["detail"] = check.get("detail", "") + note
    return check


def real_disk_rows(disk_rows):
    return [r for r in disk_rows if not IGNORED_DEV.match(r.get("DEV", ""))]


def audit(snapshot, top=10, baseline=None):
    cpu_all, restarts, cpu_present = read_sadf(os.path.join(snapshot, "cpu.csv"))
    cpu = [r for r in cpu_all if r.get("CPU") in ("-1", "all")]
    queue, _, _ = read_sadf(os.path.join(snapshot, "queue.csv"))
    disk_all, _, _ = read_sadf(os.path.join(snapshot, "disk.csv"))
    disk = real_disk_rows(disk_all)
    ncpu = None
    meta = os.path.join(snapshot, "meta.txt")
    if os.path.isfile(meta):
        for line in open(meta, encoding="utf-8"):
            if line.startswith("ncpu="):
                ncpu = num(line.split("=", 1)[1].strip())

    checks = {}
    checks["C01"] = check_coverage(cpu, restarts, cpu_present)
    checks["C02"] = check_steal(cpu)
    checks["C03"] = check_simple(cpu, "%iowait", T["iowait_p95_warn"], T["iowait_p95_fail"], "%")
    checks["C04"] = check_busy(cpu, baseline)
    if ncpu is None or ncpu < 1:
        checks["C05"] = {"status": "UNKNOWN", "detail": "ncpu not given in meta.txt"}
    else:
        checks["C05"] = check_simple(queue, "ldavg-1", T["load1_p95_warn_per_cpu"],
                                     T["load1_p95_fail_per_cpu"], "", scale=ncpu)
        checks["C05"]["ncpu"] = ncpu
        if checks["C05"]["status"] != "UNKNOWN":
            checks["C05"]["detail"] = "1-min load " + checks["C05"]["detail"] + " on %g CPU(s)" % ncpu
            rq, rq_problem = column(queue, "runq-sz")
            if rq_problem is None:
                checks["C05"]["runq_instant"] = stats(rq)
                checks["C05"]["detail"] += "; instant runq-sz p95 %g, max %g (not graded)" % (
                    pctl(rq, 95), max(rq))
    checks["C06"] = check_simple(disk, "await", T["await_p95_warn_ms"], T["await_p95_fail_ms"], " ms")
    checks["C07"] = check_simple(disk, "%util", T["util_p95_warn"], T["util_p95_fail"], "%")
    checks["C05"] = match_cpu_times(checks["C05"], queue, cpu, "queue")
    checks["C06"] = match_cpu_times(checks["C06"], disk, cpu, "disk")
    checks["C07"] = match_cpu_times(checks["C07"], disk, cpu, "disk")
    devices = sorted(set(r.get("DEV", "") for r in disk))
    ignored = sorted(set(r.get("DEV", "") for r in disk_all) - set(devices))
    for c in ("C06", "C07"):
        checks[c]["devices"] = devices

    overall = worst([checks[c]["status"] for c in CHECKS])
    intervals = join_intervals(cpu, queue, disk)
    result = {
        "tool": "perf_latency_report", "tool_version": TOOL_VERSION,
        "overall": overall, "exit_code": EXIT[overall],
        "statuses": {c: checks[c]["status"] for c in CHECKS},
        "checks": checks, "thresholds": T, "ncpu": ncpu,
        "devices_used": devices, "devices_ignored": ignored,
        "per_day": group(intervals, lambda r: r["ts"][:10]),
        "per_hour_utc": group(intervals, lambda r: r["ts"][11:13]),
        "worst_intervals": worst_intervals(intervals, top),
        "headroom": headroom(overall, checks),
        "interval_count": len(intervals),
    }
    return result, intervals


FIELDS = ["steal", "iowait", "busy", "load1", "runq", "await", "util"]


def join_intervals(cpu, queue, disk):
    """One row per CPU sample time, with queue and disk values of the same
    time. Disk values are the largest over the real devices. A value that is
    missing or unreadable stays None (written as an empty field)."""
    q = {r.get("timestamp"): r for r in queue}
    d = {}
    for r in disk:
        d.setdefault(r.get("timestamp"), []).append(r)
    out = []
    for r in cpu:
        ts = r.get("timestamp", "")
        idle = num(r.get("%idle"))
        drows = d.get(ts, [])
        aw = [num(x.get("await")) for x in drows]
        ut = [num(x.get("%util")) for x in drows]
        out.append({
            "ts": ts.replace(" UTC", ""),
            "interval_s": num(r.get("interval")),
            "steal": num(r.get("%steal")), "iowait": num(r.get("%iowait")),
            "busy": None if idle is None else round(100.0 - idle, 2),
            "load1": num(q.get(ts, {}).get("ldavg-1")),
            "runq": num(q.get(ts, {}).get("runq-sz")),
            "await": max(aw) if aw and None not in aw else None,
            "util": max(ut) if ut and None not in ut else None,
        })
    return out


def group(intervals, keyfn):
    buckets = {}
    for r in intervals:
        buckets.setdefault(keyfn(r), []).append(r)
    out = []
    for key in sorted(buckets):
        row = {"key": key, "samples": len(buckets[key])}
        for f in FIELDS:
            vals = [r[f] for r in buckets[key] if r[f] is not None]
            row[f + "_mean"] = round(sum(vals) / len(vals), 3) if vals else None
            row[f + "_max"] = max(vals) if vals else None
        out.append(row)
    return out


def worst_intervals(intervals, top):
    out = {}
    for f in FIELDS:
        have = [r for r in intervals if r[f] is not None]
        have.sort(key=lambda r: (-r[f], r["ts"]))
        out[f] = have[:top]
    return out


def headroom(overall, checks):
    cpu_s = worst([checks[c]["status"] for c in ("C02", "C04", "C05")])
    # C01 (history) is reported on its own line and does not change these two.
    disk_s = worst([checks[c]["status"] for c in ("C03", "C06", "C07")])
    words = {"PASS": "enough headroom", "WARN": "headroom is getting thin",
             "FAIL": "not enough headroom", "UNKNOWN": "cannot tell (data missing)"}
    return {"cpu": cpu_s, "disk": disk_s, "data": checks["C01"]["status"],
            "text": "CPU: %s. Disk: %s. History: %s." % (
                words[cpu_s], words[disk_s], checks["C01"].get("detail", ""))}


def fmt(v):
    return "" if v is None else ("%g" % v)


def intervals_csv(intervals):
    lines = ["ts_utc,interval_s," + ",".join(FIELDS)]
    for r in intervals:
        lines.append(",".join([r["ts"], fmt(r["interval_s"])] + [fmt(r[f]) for f in FIELDS]))
    return "\n".join(lines) + "\n"


def render(result):
    L = ["perf_latency_report %s" % result["tool_version"],
         "OVERALL: %s (exit %d)" % (result["overall"], result["exit_code"]),
         "ncpu: %s   real disks: %s   ignored devices: %s" % (
             fmt(result["ncpu"]), ",".join(result["devices_used"]) or "-",
             ",".join(result["devices_ignored"]) or "-"), ""]
    for c in CHECKS:
        ch = result["checks"][c]
        L.append("[%-7s] %s %-16s %s" % (ch["status"], c, NAMES[c], ch.get("detail", "")))
    L += ["", "HEADROOM: " + result["headroom"]["text"], ""]
    for title, key in (("Per day (UTC)", "per_day"), ("Per hour of day (UTC)", "per_hour_utc")):
        L.append(title + ": mean/max per column")
        L.append("%-10s %4s %13s %13s %13s %11s %9s %13s %13s" % (
            "key", "n", "steal%", "iowait%", "busy%", "load1", "runq", "await ms", "util%"))
        for row in result[key]:
            cells = ["%s/%s" % (fmt(row[f + "_mean"]) or "?", fmt(row[f + "_max"]) or "?") for f in FIELDS]
            L.append("%-10s %4d %13s %13s %13s %11s %9s %13s %13s" % tuple([row["key"], row["samples"]] + cells))
        L.append("")
    L.append("Worst intervals (raw rows: ts, steal, iowait, busy, load1, runq, await, util)")
    for f in FIELDS:
        L.append("  by %s:" % f)
        for r in result["worst_intervals"][f]:
            L.append("    %s  %s" % (r["ts"], "  ".join(fmt(r[x]) or "?" for x in FIELDS)))
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit a snapshot folder")
    a.add_argument("dir")
    a.add_argument("--out", help="write result.json, result.txt, intervals.csv here")
    a.add_argument("--top", type=int, default=10)
    a.add_argument("--baseline-pct", type=float, default=None,
                   help="burstable-instance CPU baseline, percent of all vCPUs")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.dir):
        print("snapshot folder not found: %s" % args.dir, file=sys.stderr)
        return 3
    if args.baseline_pct is not None and not args.baseline_pct > 0:
        print("--baseline-pct must be above 0", file=sys.stderr)
        return 3
    result, intervals = audit(args.dir, args.top, args.baseline_pct)
    text = render(result)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, sort_keys=True)
            fh.write("\n")
        with open(os.path.join(args.out, "result.txt"), "w", encoding="utf-8") as fh:
            fh.write(text)
        with open(os.path.join(args.out, "intervals.csv"), "w", encoding="utf-8") as fh:
            fh.write(intervals_csv(intervals))
    sys.stdout.write(text)
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
