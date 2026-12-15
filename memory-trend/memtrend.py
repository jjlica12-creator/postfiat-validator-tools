#!/usr/bin/env python3
"""memtrend: read-only memory-growth trend and time-to-exhaustion estimator.

Reads the memory history that sysstat already keeps on a host (sar daily files,
through `sadf -j`), plus one snapshot of /proc, and answers: how fast is memory
use growing, and how many days are left before RAM, and RAM plus swap, run out?

  memtrend.py collect OUTDIR [--sa-dir DIR] [--process NAME]
  memtrend.py analyze DIR [options]
  memtrend.py selftest

collect only reads (sadf, /proc) and writes two files into OUTDIR.
analyze needs no privileges and can run on another machine.
Python 3 standard library only.
"""
import argparse
import calendar
import csv
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

VERSION = "1.0.0"
KIB_PER_MIB = 1024

DEFAULTS = {
    "bucket_s": 3600,            # fit on hourly means
    "reset_drop_kb": 307200,     # a one-step fall of 300 MiB starts a new segment
    "min_points": 12,            # hourly points needed in the last segment
    "min_span_h": 24.0,          # hours the last segment must cover
    "min_growth_kb_day": 10240,  # below 10 MiB/day is NO_GROWTH
    "min_r2": 0.5,               # below this the trend is not trusted
    "act_days": 7.0,
    "schedule_days": 14.0,
    "plan_days": 30.0,
}
EXIT = {"OK": 0, "NO_GROWTH": 0, "PLAN": 1, "SCHEDULE": 1, "ACT": 2,
        "INSUFFICIENT_DATA": 3, "TREND_UNCERTAIN": 3, "UNKNOWN": 3}


# ---------------------------------------------------------------- collect

def parse_sadf_json(text):
    """Return [(epoch, avail_kb, swpused_kb, swpfree_kb)] from `sadf -j ... -- -r -S`."""
    doc = json.loads(text)
    rows = []
    for host in doc.get("sysstat", {}).get("hosts", []):
        for st in host.get("statistics", []):
            mem = st.get("memory")
            ts = st.get("timestamp")
            if not mem or not ts or "avail" not in mem:
                continue
            epoch = calendar.timegm(time.strptime(ts["date"] + " " + ts["time"], "%Y-%m-%d %H:%M:%S"))
            rows.append((epoch, int(mem["avail"]), int(mem.get("swpused", 0)), int(mem.get("swpfree", 0))))
    return rows


def read_meminfo(path="/proc/meminfo"):
    out = {}
    with open(path) as f:
        for line in f:
            m = re.match(r"(\w+):\s+(\d+)", line)
            if m and m.group(1) in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                out[m.group(1)] = int(m.group(2))
    return out


def read_psi(path="/proc/pressure/memory"):
    out = {}
    try:
        with open(path) as f:
            for line in f:
                parts = line.split()
                out[parts[0]] = {k: float(v) for k, v in (p.split("=") for p in parts[1:])}
    except OSError:
        return None
    return out


def read_process(name):
    """Sum VmRSS and VmSwap over processes whose comm is NAME. None if not found."""
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/comm" % pid) as f:
                if f.read().strip() != name:
                    continue
            vals = {}
            with open("/proc/%s/status" % pid) as f:
                for line in f:
                    m = re.match(r"(VmRSS|VmSwap):\s+(\d+)", line)
                    if m:
                        vals[m.group(1)] = int(m.group(2))
            found.append(vals)
        except OSError:
            continue
    if not found:
        return None
    return {"name": name, "count": len(found),
            "rss_kb": sum(v.get("VmRSS", 0) for v in found),
            "swap_kb": sum(v.get("VmSwap", 0) for v in found)}


def cmd_collect(args):
    os.makedirs(args.outdir, exist_ok=True)
    files = sorted(f for f in os.listdir(args.sa_dir) if re.fullmatch(r"sa\d{2,8}", f))
    rows, used = {}, []
    env = dict(os.environ, LC_ALL="C", TZ="UTC")
    for name in files:
        path = os.path.join(args.sa_dir, name)
        p = subprocess.run(["sadf", "-j", path, "--", "-r", "-S"], capture_output=True,
                           text=True, env=env, timeout=120)
        if p.returncode != 0:
            used.append({"file": name, "rows": 0, "error": "sadf rc=%d" % p.returncode})
            continue
        try:
            got = parse_sadf_json(p.stdout)
        except ValueError as e:
            used.append({"file": name, "rows": 0, "error": "bad json: %s" % e})
            continue
        for r in got:
            rows[r[0]] = r
        used.append({"file": name, "rows": len(got)})
    with open(os.path.join(args.outdir, "samples.csv"), "w") as f:
        f.write("epoch,avail_kb,swpused_kb,swpfree_kb\n")
        for epoch in sorted(rows):
            f.write("%d,%d,%d,%d\n" % rows[epoch])
    snap = {"tool_version": VERSION, "collected_at": int(time.time()),
            "meminfo": read_meminfo(), "psi_memory": read_psi(),
            "process": read_process(args.process), "sa_files": used}
    with open(os.path.join(args.outdir, "snapshot.json"), "w") as f:
        json.dump(snap, f, indent=1, sort_keys=True)
        f.write("\n")
    print("collect: %d samples from %d sa files -> %s" % (len(rows), len(files), args.outdir))
    return 0 if rows else 3


# ---------------------------------------------------------------- analyze

def load_samples(path):
    rows = {}
    with open(path) as f:
        for rec in csv.DictReader(f):
            rows[int(rec["epoch"])] = (int(rec["epoch"]), int(rec["avail_kb"]),
                                       int(rec["swpused_kb"]), int(rec["swpfree_kb"]))
    return [rows[k] for k in sorted(rows)]


def segment_and_bucket(samples, mem_total, opt):
    """consumed = MemTotal - available + swap used. Split at resets, then bucket means."""
    seg, prev, buckets, order = 0, None, {}, []
    for epoch, avail, swpused, _ in samples:
        consumed = mem_total - avail + swpused
        if prev is not None and prev - consumed >= opt["reset_drop_kb"]:
            seg += 1
        prev = consumed
        key = (seg, epoch // opt["bucket_s"])
        if key not in buckets:
            buckets[key] = [0, 0, 0]
            order.append(key)
        b = buckets[key]
        b[0] += epoch
        b[1] += consumed
        b[2] += 1
    out = []
    for key in order:
        s, c, n = buckets[key]
        out.append((key[0], int(s / n + 0.5), int(c / n + 0.5), n))
    return out


def least_squares(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx
    icpt = my - slope * mx
    sse = sum((y - (icpt + slope * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - sse / syy if syy > 0 else 0.0
    se = (sse / (n - 2) / sxx) ** 0.5 if n > 2 else None
    return slope, icpt, r2, se


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(epoch))


def analyze(samples, snap, opt):
    res = {"tool_version": VERSION, "status": "UNKNOWN", "action": "UNKNOWN", "reason": "",
           "options": opt, "samples": len(samples), "segments": None, "fit": None,
           "projection": None, "snapshot": None}
    mi = (snap or {}).get("meminfo") or {}
    mem_total, swap_total = mi.get("MemTotal"), mi.get("SwapTotal")
    proc = (snap or {}).get("process")
    psi = (snap or {}).get("psi_memory")
    res["snapshot"] = {
        "mem_total_kb": mem_total, "swap_total_kb": swap_total,
        "mem_available_kb": mi.get("MemAvailable"), "swap_free_kb": mi.get("SwapFree"),
        "process_rss_kb": proc.get("rss_kb") if proc else None,
        "process_swap_kb": proc.get("swap_kb") if proc else None,
        "psi_some_avg300": psi.get("some", {}).get("avg300") if psi else None,
    }
    if mem_total is None or swap_total is None:
        res["reason"] = "snapshot has no MemTotal/SwapTotal; no projection possible"
        return res, []
    if not samples:
        res["status"] = res["action"] = "INSUFFICIENT_DATA"
        res["reason"] = "no samples"
        return res, []
    hourly = segment_and_bucket(samples, mem_total, opt)
    last = hourly[-1][0]
    pts = [h for h in hourly if h[0] == last]
    span_h = (pts[-1][1] - pts[0][1]) / 3600.0
    res["segments"] = {"count": last + 1, "used": last, "points": len(pts),
                       "span_hours": round(span_h, 2), "from": iso(pts[0][1]), "to": iso(pts[-1][1])}
    if len(pts) < opt["min_points"] or span_h < opt["min_span_h"]:
        res["status"] = res["action"] = "INSUFFICIENT_DATA"
        res["reason"] = ("last segment has %d points over %.1f h; need %d points and %.0f h"
                         % (len(pts), span_h, opt["min_points"], opt["min_span_h"]))
        return res, hourly
    t0 = pts[0][1]
    xs = [(p[1] - t0) / 86400.0 for p in pts]
    ys = [float(p[2]) for p in pts]
    slope, icpt, r2, se = least_squares(xs, ys)
    level = icpt + slope * xs[-1]
    res["fit"] = {"slope_kb_per_day": slope, "slope_mib_per_day": slope / KIB_PER_MIB,
                  "slope_se_kb_per_day": se, "r2": r2, "intercept_kb": icpt,
                  "t0_epoch": t0, "fitted_level_now_kb": level, "last_observed_kb": pts[-1][2]}
    if slope < opt["min_growth_kb_day"]:
        res["status"] = res["action"] = "NO_GROWTH"
        res["reason"] = "slope %.1f MiB/day is under the %.1f MiB/day floor" % (
            slope / KIB_PER_MIB, opt["min_growth_kb_day"] / KIB_PER_MIB)
        return res, hourly
    if r2 < opt["min_r2"]:
        res["status"] = res["action"] = "TREND_UNCERTAIN"
        res["reason"] = "fit quality R2=%.3f is under %.2f; projection withheld" % (r2, opt["min_r2"])
        return res, hourly
    t_last = pts[-1][1]

    def days_to(limit, s):
        return max(0.0, (limit - level) / s)

    d_ram = days_to(mem_total, slope)
    d_all = days_to(mem_total + swap_total, slope)
    proj = {"days_to_ram_exhausted": d_ram, "ram_exhausted_at": iso(t_last + d_ram * 86400),
            "days_to_ram_plus_swap_exhausted": d_all,
            "ram_plus_swap_exhausted_at": iso(t_last + d_all * 86400),
            "ram_already_full": d_ram == 0.0, "range_days_ram_plus_swap": None}
    if se is not None:
        lo_s, hi_s = slope - 2 * se, slope + 2 * se
        proj["range_days_ram_plus_swap"] = [
            days_to(mem_total + swap_total, hi_s),
            days_to(mem_total + swap_total, lo_s) if lo_s > 0 else None]
    res["projection"] = proj
    res["status"] = "GROWING"
    if d_all < opt["act_days"]:
        res["action"] = "ACT"
    elif d_all < opt["schedule_days"]:
        res["action"] = "SCHEDULE"
    elif d_all < opt["plan_days"]:
        res["action"] = "PLAN"
    else:
        res["action"] = "OK"
    res["reason"] = "%.1f days to RAM plus swap exhaustion" % d_all
    return res, hourly


def fmt_kb(v):
    return "UNKNOWN" if v is None else "%d kB (%.0f MiB)" % (v, v / KIB_PER_MIB)


def render(res):
    s, L = res["snapshot"], []
    L.append("memtrend %s  status=%s  action=%s" % (res["tool_version"], res["status"], res["action"]))
    L.append("reason: %s" % res["reason"])
    L.append("MemTotal %s | SwapTotal %s" % (fmt_kb(s["mem_total_kb"]), fmt_kb(s["swap_total_kb"])))
    L.append("MemAvailable now %s | SwapFree now %s" % (fmt_kb(s["mem_available_kb"]), fmt_kb(s["swap_free_kb"])))
    L.append("process RSS %s | process swap %s | PSI some avg300 %s" % (
        fmt_kb(s["process_rss_kb"]), fmt_kb(s["process_swap_kb"]),
        "UNKNOWN" if s["psi_some_avg300"] is None else "%.2f%%" % s["psi_some_avg300"]))
    g = res["segments"]
    if g:
        L.append("samples %d | segments %d | fitted segment %d: %d hourly points, %.1f h, %s to %s" % (
            res["samples"], g["count"], g["used"], g["points"], g["span_hours"], g["from"], g["to"]))
    f = res["fit"]
    if f:
        L.append("growth %.1f MiB/day (%.0f kB/day, std err %s) | R2 %.4f | fitted level now %s" % (
            f["slope_mib_per_day"], f["slope_kb_per_day"],
            "n/a" if f["slope_se_kb_per_day"] is None else "%.0f" % f["slope_se_kb_per_day"],
            f["r2"], fmt_kb(int(f["fitted_level_now_kb"]))))
    p = res["projection"]
    if p:
        L.append("RAM exhausted:          %.1f days -> %s%s" % (
            p["days_to_ram_exhausted"], p["ram_exhausted_at"],
            "  (RAM already full, swap in use)" if p["ram_already_full"] else ""))
        L.append("RAM + swap exhausted:   %.1f days -> %s" % (
            p["days_to_ram_plus_swap_exhausted"], p["ram_plus_swap_exhausted_at"]))
        r = p["range_days_ram_plus_swap"]
        if r:
            L.append("  range at slope +/- 2 std err: %.1f to %s days" % (
                r[0], "no limit" if r[1] is None else "%.1f" % r[1]))
    else:
        L.append("projection: none (%s)" % res["status"])
    return "\n".join(L) + "\n"


def run_analysis(d, opt, write=True):
    samples = load_samples(os.path.join(d, "samples.csv"))
    try:
        with open(os.path.join(d, "snapshot.json")) as f:
            snap = json.load(f)
    except (OSError, ValueError):
        snap = None
    res, hourly = analyze(samples, snap, opt)
    if write:
        with open(os.path.join(d, "hourly.csv"), "w") as f:
            f.write("segment,epoch,consumed_kb,n\n")
            for h in hourly:
                f.write("%d,%d,%d,%d\n" % h)
        with open(os.path.join(d, "result.json"), "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)
            f.write("\n")
        with open(os.path.join(d, "result.txt"), "w") as f:
            f.write(render(res))
    return res


def cmd_analyze(args):
    opt = dict(DEFAULTS)
    for k in opt:
        v = getattr(args, k, None)
        if v is not None:
            opt[k] = v
    res = run_analysis(args.dir, opt)
    sys.stdout.write(json.dumps(res, indent=1, sort_keys=True) + "\n" if args.json else render(res))
    return EXIT[res["action"]]


# ---------------------------------------------------------------- selftest

GIB = 1024 * 1024
SADF_SAMPLE = """{"sysstat": {"hosts": [{"nodename": "validator-host", "statistics": [
 {"timestamp": {"date": "2026-01-02", "time": "00:10:00", "utc": 1, "interval": 600},
  "memory": {"memfree": 1, "avail": 905648, "memused": 2, "swpfree": 100, "swpused": 7}},
 {"timestamp": {"date": "2026-01-02", "time": "00:20:00", "utc": 1, "interval": 600}},
 {"timestamp": {"date": "2026-01-02", "time": "00:30:00", "utc": 1, "interval": 600},
  "memory": {"memfree": 1, "avail": 864004, "memused": 2}}]}]}}"""


def make_fixture(d, parts, mem_total=4 * GIB, swap_total=0, noise_kb=0, seed=1,
                 snapshot="ok", start=1767225600):
    """parts: list of (hours, start_consumed_kb, slope_kb_per_day). 10-minute samples.
    While consumed <= MemTotal it shows as less available memory; above, as swap used."""
    rng = random.Random(seed)
    t = start
    with open(os.path.join(d, "samples.csv"), "w") as f:
        f.write("epoch,avail_kb,swpused_kb,swpfree_kb\n")
        for hours, c0, slope in parts:
            for i in range(int(hours * 6)):
                c = c0 + slope * (i * 600 / 86400.0)
                if noise_kb:
                    c += rng.uniform(-noise_kb, noise_kb)
                c = int(c)
                avail = max(0, mem_total - c)
                swpused = max(0, c - mem_total)
                f.write("%d,%d,%d,%d\n" % (t, avail, swpused, max(0, swap_total - swpused)))
                t += 600
    snap = {"meminfo": {"MemTotal": mem_total, "SwapTotal": swap_total, "MemAvailable": 1, "SwapFree": swap_total},
            "psi_memory": {"some": {"avg300": 0.0}}, "process": {"name": "x", "count": 1, "rss_kb": 5, "swap_kb": 0}}
    if snapshot == "no_memtotal":
        del snap["meminfo"]["MemTotal"]
    if snapshot == "no_process":
        snap["process"] = None
        snap["psi_memory"] = None
    if snapshot != "absent":
        with open(os.path.join(d, "snapshot.json"), "w") as f:
            json.dump(snap, f)


M = KIB_PER_MIB  # kB per MiB
CASES = [
    # name, fixture kwargs, expectations
    ("steady_growth_no_swap", dict(parts=[(192, 1500 * M, 170 * M)]),
     dict(status="GROWING", action="SCHEDULE", exit=1, segments=1, slope_mib=170, tol=0.01,
          days_ram=7.29, days_all=7.29, days_tol=0.05)),
    ("steady_growth_with_swap", dict(parts=[(192, 1500 * M, 170 * M)], swap_total=8 * GIB),
     dict(status="GROWING", action="OK", exit=0, segments=1, slope_mib=170, tol=0.01,
          days_ram=7.29, days_all=55.48, days_tol=0.05)),
    ("flat", dict(parts=[(192, 2000 * M, 0)]),
     dict(status="NO_GROWTH", action="NO_GROWTH", exit=0, segments=1, projection=False)),
    ("shrinking", dict(parts=[(192, 2500 * M, -30 * M)]),
     dict(status="NO_GROWTH", action="NO_GROWTH", exit=0, segments=1, projection=False)),
    ("noisy_growth", dict(parts=[(192, 1500 * M, 170 * M)], noise_kb=60 * M, seed=7),
     dict(status="GROWING", action="SCHEDULE", exit=1, segments=1, slope_mib=170, tol=0.05,
          r2_min=0.9, r2_max=0.9999)),
    ("noise_hides_trend", dict(parts=[(192, 1500 * M, 12 * M)], noise_kb=140 * M, seed=3),
     dict(status="TREND_UNCERTAIN", action="TREND_UNCERTAIN", exit=3, segments=1, projection=False,
          r2_max=0.5)),
    ("too_few_points", dict(parts=[(5, 1500 * M, 170 * M)]),
     dict(status="INSUFFICIENT_DATA", action="INSUFFICIENT_DATA", exit=3, segments=1, projection=False)),
    ("reset_after_restart", dict(parts=[(120, 1500 * M, 170 * M), (72, 400 * M, 100 * M)]),
     dict(status="GROWING", action="OK", exit=0, segments=2, slope_mib=100, tol=0.01,
          days_ram=33.97, days_all=33.97, days_tol=0.05)),
    ("reset_three_hours_ago", dict(parts=[(168, 1500 * M, 170 * M), (3, 400 * M, 170 * M)]),
     dict(status="INSUFFICIENT_DATA", action="INSUFFICIENT_DATA", exit=3, segments=2, projection=False)),
    ("reset_mid_hour", dict(parts=[(120.5, 1500 * M, 170 * M), (71.5, 400 * M, 100 * M)]),
     dict(status="GROWING", action="OK", exit=0, segments=2, slope_mib=100, tol=0.01)),
    ("near_exhaustion", dict(parts=[(96, 3000 * M, 170 * M)]),
     dict(status="GROWING", action="ACT", exit=2, segments=1, slope_mib=170, tol=0.01,
          days_ram=2.47, days_all=2.47, days_tol=0.05)),
    ("ram_full_swap_in_use", dict(parts=[(96, 3600 * M, 170 * M)], swap_total=2 * GIB),
     dict(status="GROWING", action="SCHEDULE", exit=1, segments=1, slope_mib=170, tol=0.01,
          days_ram=0.0, days_all=10.99, days_tol=0.05, ram_full=True)),
    ("snapshot_without_memtotal", dict(parts=[(192, 1500 * M, 170 * M)], snapshot="no_memtotal"),
     dict(status="UNKNOWN", action="UNKNOWN", exit=3, segments=None, projection=False)),
    ("snapshot_file_absent", dict(parts=[(192, 1500 * M, 170 * M)], snapshot="absent"),
     dict(status="UNKNOWN", action="UNKNOWN", exit=3, segments=None, projection=False)),
    ("process_and_psi_not_found", dict(parts=[(192, 1500 * M, 170 * M)], snapshot="no_process"),
     dict(status="GROWING", action="SCHEDULE", exit=1, segments=1, slope_mib=170, tol=0.01,
          rss_unknown=True)),
]


def check_case(res, exp):
    """Return list of mismatch strings (empty = pass) and a text of what was asserted."""
    bad, seen = [], []

    def eq(label, got, want):
        seen.append("%s=%s" % (label, got))
        if got != want:
            bad.append("%s: got %r, want %r" % (label, got, want))

    def near(label, got, want, tol, absolute=False):
        seen.append("%s=%.2f" % (label, got))
        lim = tol if absolute else abs(want) * tol
        if abs(got - want) > lim:
            bad.append("%s: got %.4f, want %.4f +/- %.4f" % (label, got, want, lim))

    eq("status", res["status"], exp["status"])
    eq("action", res["action"], exp["action"])
    eq("exit", EXIT[res["action"]], exp["exit"])
    eq("segments", res["segments"]["count"] if res["segments"] else None, exp["segments"])
    if exp.get("projection") is False:
        eq("projection", res["projection"], None)
    if "slope_mib" in exp and not res["fit"]:
        bad.append("slope expected but no fit was made")
    elif "slope_mib" in exp:
        near("slope_mib_day", res["fit"]["slope_mib_per_day"], exp["slope_mib"], exp["tol"])
    if ("days_ram" in exp or exp.get("ram_full")) and not res["projection"]:
        bad.append("projection expected but none was made")
        return bad, " ".join(seen)
    if "days_ram" in exp:
        near("days_ram", res["projection"]["days_to_ram_exhausted"], exp["days_ram"], exp["days_tol"], True)
        near("days_ram_swap", res["projection"]["days_to_ram_plus_swap_exhausted"], exp["days_all"],
             exp["days_tol"], True)
    if ("r2_min" in exp or "r2_max" in exp) and not res["fit"]:
        bad.append("no fit was made, r2 cannot be checked")
        return bad, " ".join(seen)
    if "r2_min" in exp:
        seen.append("r2=%.4f" % res["fit"]["r2"])
        if not res["fit"]["r2"] >= exp["r2_min"]:
            bad.append("r2 %.4f under %.4f" % (res["fit"]["r2"], exp["r2_min"]))
    if "r2_max" in exp:
        seen.append("r2=%.4f" % res["fit"]["r2"])
        if not res["fit"]["r2"] < exp["r2_max"]:
            bad.append("r2 %.4f not under %.4f" % (res["fit"]["r2"], exp["r2_max"]))
    if exp.get("ram_full"):
        eq("ram_already_full", res["projection"]["ram_already_full"], True)
    if exp.get("rss_unknown"):
        eq("process_rss_kb", res["snapshot"]["process_rss_kb"], None)
        eq("rss_text", "process RSS UNKNOWN" in render(res), True)
    return bad, " ".join(seen)


def run_case(root, name, fx, exp):
    d = os.path.join(root, name)
    os.makedirs(d)
    try:
        make_fixture(d, **fx)
        res = run_analysis(d, dict(DEFAULTS))
        return check_case(res, exp)
    except Exception as e:  # a crash is a reported failure, never a traceback
        return ["CRASH %s: %s" % (type(e).__name__, e)], ""


def cmd_selftest(_args):
    root = tempfile.mkdtemp(prefix="memtrend-selftest-")
    fails = 0
    try:
        for name, fx, exp in CASES:
            bad, seen = run_case(root, name, fx, exp)
            if bad:
                fails += 1
                print("FAIL %-28s %s" % (name, "; ".join(bad)))
            else:
                print("PASS %-28s %s" % (name, seen))
        # negative controls: the checker itself must report wrong expectations
        neg = [("neg_wrong_status", "steady_growth_no_swap", dict(status="NO_GROWTH")),
               ("neg_wrong_slope", "steady_growth_no_swap", dict(slope_mib=150)),
               ("neg_wrong_segments", "reset_after_restart", dict(segments=1)),
               ("neg_projection_expected_none", "steady_growth_with_swap", dict(projection=False)),
               ("neg_wrong_days", "near_exhaustion", dict(days_all=9.0))]
        by_name = {c[0]: c for c in CASES}
        for nname, base, change in neg:
            _, fx, exp = by_name[base]
            bad, _ = run_case(root, nname, fx, dict(exp, **change))
            if bad and not bad[0].startswith("CRASH"):
                print("PASS %-28s checker rejected it: %s" % (nname, bad[0]))
            else:
                fails += 1
                print("FAIL %-28s checker did not reject a wrong expectation (%s)" % (nname, bad))
        # sadf parser
        try:
            rows = parse_sadf_json(SADF_SAMPLE)
            want = [(1767312600, 905648, 7, 100), (1767313800, 864004, 0, 0)]
            if rows == want:
                print("PASS %-28s rows=%s (record without memory skipped)" % ("sadf_parser", rows))
            else:
                fails += 1
                print("FAIL %-28s got %s" % ("sadf_parser", rows))
            try:
                parse_sadf_json("{not json")
                fails += 1
                print("FAIL %-28s bad JSON accepted" % "sadf_parser_bad_json")
            except ValueError:
                print("PASS %-28s bad JSON raises ValueError (collect records it per file)" % "sadf_parser_bad_json")
        except Exception as e:
            fails += 1
            print("FAIL %-28s CRASH %s: %s" % ("sadf_parser", type(e).__name__, e))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    total = len(CASES) + 5 + 2
    print("selftest: %d checks, %d failed -> %s" % (total, fails, "OK" if fails == 0 else "FAILED"))
    return 0 if fails == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="read-only memory-growth trend and time-to-exhaustion estimator")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="read sysstat history and /proc into OUTDIR")
    c.add_argument("outdir")
    c.add_argument("--sa-dir", default="/var/log/sysstat")
    c.add_argument("--process", default="postfiatd")
    c.set_defaults(fn=cmd_collect)
    a = sub.add_parser("analyze", help="fit the trend and project exhaustion dates")
    a.add_argument("dir")
    a.add_argument("--json", action="store_true")
    for k, v in DEFAULTS.items():
        a.add_argument("--" + k.replace("_", "-"), dest=k, type=type(v), default=None,
                       help="default %s" % v)
    a.set_defaults(fn=cmd_analyze)
    s = sub.add_parser("selftest", help="run built-in synthetic cases")
    s.set_defaults(fn=cmd_selftest)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
