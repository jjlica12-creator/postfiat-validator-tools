#!/usr/bin/env python3
"""selftest.py - fixture tests for perf_latency_report.py.

Builds small sadf-style snapshot folders in a temporary directory, runs the
audit on each and compares statuses with what is expected. Nothing is read
from the host. Usage: selftest.py [--tool PATH] [-q]
Exit 0 when every case passes, 1 otherwise.
"""
import argparse
import importlib.util
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CPU_H = "# hostname;interval;timestamp;CPU;%usr;%nice;%sys;%iowait;%steal;%irq;%soft;%guest;%gnice;%idle"
Q_H = "# hostname;interval;timestamp;runq-sz;plist-sz;ldavg-1;ldavg-5;ldavg-15;blocked"
D_H = "# hostname;interval;timestamp;DEV;tps;rkB/s;wkB/s;dkB/s;areq-sz;aqu-sz;await;%util"
START = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


def build(path, n=288, step=600, steal=0.2, iowait=0.3, idle=95.0, runq=0, load=0.1,
          await_ms=1.0, util=1.0, ncpu=2, spikes=None, drop=(), restart_at=None,
          cpu_header=CPU_H, disk_header=D_H, queue_header=Q_H, devices=("loop0", "nvme0n1"),
          loop_await=0.0, skip_files=(), blank=None, queue_drop=(), dev_await=None):
    """Write one snapshot. spikes: {index: {field: value}}. drop: sample
    indexes left out of all three files. blank: (file, column, index) whose
    value is written empty."""
    os.makedirs(path)
    cpu, q, d = [cpu_header], [queue_header], [disk_header]
    for i in range(n):
        if i in drop:
            continue
        ts = (START + timedelta(seconds=step * (i + 1))).strftime("%Y-%m-%d %H:%M:%S UTC")
        v = {"steal": steal, "iowait": iowait, "idle": idle, "runq": runq, "load": load,
             "await": await_ms, "util": util}
        v.update((spikes or {}).get(i, {}))
        if restart_at == i:
            cpu.append("host;-1;%s;LINUX-RESTART\t(2 CPU)" % ts)
        c = {"%usr": "2.00", "%nice": "0.00", "%sys": "1.00", "%iowait": "%.2f" % v["iowait"],
             "%steal": "%.2f" % v["steal"], "%irq": "0.00", "%soft": "0.10", "%guest": "0.00",
             "%gnice": "0.00", "%idle": "%.2f" % v["idle"]}
        if blank and blank[0] == "cpu" and blank[2] == i:
            c[blank[1]] = ""
        cols = cpu_header[2:].split(";")[4:]
        cpu.append(";".join(["host", str(step), ts, "-1"] + [c[k] for k in cols]))
        if i not in queue_drop:
            qv = {"runq-sz": "%d" % v["runq"], "plist-sz": "250", "ldavg-1": "%.2f" % v["load"],
                  "ldavg-5": "0.10", "ldavg-15": "0.10", "blocked": "0"}
            q.append(";".join(["host", str(step), ts] + [qv[k] for k in queue_header[2:].split(";")[3:]]))
        for dev in devices:
            aw = loop_await if dev.startswith("loop") else (dev_await or {}).get(dev, v["await"])
            dv = {"tps": "10.00", "rkB/s": "20.00", "wkB/s": "100.00", "dkB/s": "0.00",
                  "areq-sz": "11.00", "aqu-sz": "0.01", "await": "%.2f" % aw,
                  "%util": "%.2f" % (0.0 if dev.startswith("loop") else v["util"])}
            if blank and blank[0] == "disk" and blank[2] == i and not dev.startswith("loop"):
                dv[blank[1]] = ""
            dcols = disk_header[2:].split(";")[4:]
            d.append(";".join(["host", str(step), ts, dev] + [dv[k] for k in dcols]))
    files = {"cpu.csv": cpu, "queue.csv": q, "disk.csv": d}
    for name, lines in files.items():
        if name not in skip_files:
            with open(os.path.join(path, name), "w") as fh:
                fh.write("\n".join(lines) + "\n")
    if "meta.txt" not in skip_files and ncpu is not None:
        with open(os.path.join(path, "meta.txt"), "w") as fh:
            fh.write("ncpu=%d\n" % ncpu)


ALLPASS = dict.fromkeys(["C01", "C02", "C03", "C04", "C05", "C06", "C07"], "PASS")


def exp(**over):
    e = dict(ALLPASS)
    e.update(over)
    return e


hi = lambda f, v, k=20: {i: {f: v} for i in range(100, 100 + k)}  # k of 288 samples (k=20 is 6.9%)
NO_STEAL = CPU_H.replace(";%steal", "")
NO_AWAIT = D_H.replace(";await", "")

# name, build arguments, expected statuses, expected overall, expected exit
CASES = [
    ("healthy-baseline", {}, exp(), "PASS", 0),
    ("high-steal [named negative control]", {"spikes": hi("steal", 25.0)}, exp(C02="FAIL"), "FAIL", 2),
    ("steal-p95-warn", {"spikes": hi("steal", 3.0)}, exp(C02="WARN"), "WARN", 1),
    ("steal-p95-exactly-at-warn-2.00", {"steal": 2.0}, exp(C02="WARN"), "WARN", 1),
    ("steal-p95-just-below-warn-1.99", {"steal": 1.99}, exp(), "PASS", 0),
    ("steal-p95-exactly-at-fail-10.00", {"spikes": hi("steal", 10.0)}, exp(C02="FAIL"), "FAIL", 2),
    ("steal-single-spike-max-rule", {"spikes": {50: {"steal": 12.0}}}, exp(C02="WARN"), "WARN", 1),
    ("steal-one-bad-day-daymean-rule", {"spikes": {i: {"steal": 99.0} for i in range(0, 12)}}, exp(C02="FAIL"), "FAIL", 2),
    ("high-disk-await [named negative control]", {"spikes": hi("await", 80.0)}, exp(C06="FAIL"), "FAIL", 2),
    ("disk-await-warn", {"spikes": hi("await", 12.0)}, exp(C06="WARN"), "WARN", 1),
    ("disk-await-high-only-on-loop-device-is-ignored", {"loop_await": 500.0}, exp(), "PASS", 0),
    ("sample-gap [named negative control]", {"drop": tuple(range(60, 66))}, exp(C01="WARN"), "WARN", 1),
    ("sample-gap-one-missing-sample", {"drop": (200,)}, exp(C01="WARN"), "WARN", 1),
    ("restart-marker", {"restart_at": 30}, exp(C01="WARN"), "WARN", 1),
    ("coverage-under-half", {"drop": tuple(range(10, 200))}, exp(C01="UNKNOWN"), "UNKNOWN", 3),
    ("missing-field-steal-column [named negative control]", {"cpu_header": NO_STEAL}, exp(C02="UNKNOWN"), "UNKNOWN", 3),
    ("missing-field-await-column", {"disk_header": NO_AWAIT}, exp(C06="UNKNOWN"), "UNKNOWN", 3),
    ("missing-field-one-empty-steal-value", {"blank": ("cpu", "%steal", 77)}, exp(C02="UNKNOWN"), "UNKNOWN", 3),
    ("missing-field-one-empty-await-value", {"blank": ("disk", "await", 77)}, exp(C06="UNKNOWN"), "UNKNOWN", 3),
    ("missing-file-queue", {"skip_files": ("queue.csv",)}, exp(C05="UNKNOWN"), "UNKNOWN", 3),
    ("missing-file-disk", {"skip_files": ("disk.csv",)}, exp(C06="UNKNOWN", C07="UNKNOWN"), "UNKNOWN", 3),
    ("missing-file-cpu", {"skip_files": ("cpu.csv",)},
     exp(C01="UNKNOWN", C02="UNKNOWN", C03="UNKNOWN", C04="UNKNOWN"), "UNKNOWN", 3),
    ("missing-ncpu", {"ncpu": None}, exp(C05="UNKNOWN"), "UNKNOWN", 3),
    ("only-loop-devices", {"devices": ("loop0", "loop1")}, exp(C06="UNKNOWN", C07="UNKNOWN"), "UNKNOWN", 3),
    ("queue-rows-missing-for-some-times", {"queue_drop": tuple(range(5, 25))}, exp(C05="WARN"), "WARN", 1),
    ("queue-rows-missing-for-most-times", {"queue_drop": tuple(range(5, 200))}, exp(C05="UNKNOWN"), "UNKNOWN", 3),
    ("high-iowait", {"spikes": hi("iowait", 30.0)}, exp(C03="FAIL"), "FAIL", 2),
    ("iowait-warn", {"spikes": hi("iowait", 6.0)}, exp(C03="WARN"), "WARN", 1),
    ("cpu-busy-fail", {"spikes": hi("idle", 5.0)}, exp(C04="FAIL"), "FAIL", 2),
    ("cpu-busy-warn", {"spikes": hi("idle", 35.0)}, exp(C04="WARN"), "WARN", 1),
    ("load-2.0-on-2-cpus-warn", {"spikes": hi("load", 2.0)}, exp(C05="WARN"), "WARN", 1),
    ("load-4.0-on-2-cpus-fail", {"spikes": hi("load", 4.0)}, exp(C05="FAIL"), "FAIL", 2),
    ("load-4.0-on-8-cpus-pass", {"spikes": hi("load", 4.0), "ncpu": 8}, exp(), "PASS", 0),
    ("instant-runq-spikes-with-low-load-stay-pass [from the live run]", {"spikes": hi("runq", 6, 70)}, exp(), "PASS", 0),
    ("missing-field-ldavg-1-column", {"queue_header": Q_H.replace(";ldavg-1;", ";")}, exp(C05="UNKNOWN"), "UNKNOWN", 3),
    ("burst-baseline-20-with-day-mean-busy-20-fail", {"idle": 80.0, "_baseline": 20.0}, exp(C04="FAIL"), "FAIL", 2),
    ("burst-baseline-25-with-day-mean-busy-20-warn", {"idle": 80.0, "_baseline": 25.0}, exp(C04="WARN"), "WARN", 1),
    ("burst-baseline-40-with-day-mean-busy-20-pass", {"idle": 80.0, "_baseline": 40.0}, exp(), "PASS", 0),
    ("burst-baseline-not-given-day-mean-busy-20-pass", {"idle": 80.0}, exp(), "PASS", 0),
    ("disk-util-fail", {"spikes": hi("util", 90.0)}, exp(C07="FAIL"), "FAIL", 2),
    ("spike-below-p95-share-stays-pass", {"spikes": hi("await", 80.0, 10)}, exp(), "PASS", 0),
    ("fail-outranks-unknown", {"spikes": hi("steal", 25.0), "skip_files": ("queue.csv",)},
     exp(C02="FAIL", C05="UNKNOWN"), "FAIL", 2),
    ("unknown-outranks-warn", {"spikes": hi("await", 12.0), "ncpu": None},
     exp(C06="WARN", C05="UNKNOWN"), "UNKNOWN", 3),
]


def load(tool):
    spec = importlib.util.spec_from_file_location("plr", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def extra_checks(mod, tmp):
    """Checks on the numbers and files, not only on statuses."""
    out = []
    d = os.path.join(tmp, "x-numbers")
    build(d, spikes={10: {"idle": 40.0, "steal": 7.0, "iowait": 3.0}, 20: {"await": 33.0}},
          drop=(60, 61, 62))
    res, iv = mod.audit(d, 5)
    b = res["worst_intervals"]["busy"][0]
    out.append(("busiest-interval-is-the-spiked-sample",
                b["ts"] == "2026-01-01 01:50:00" and b["busy"] == 60.0 and b["steal"] == 7.0))
    out.append(("max-await-interval", res["worst_intervals"]["await"][0]["ts"] == "2026-01-01 03:30:00"
                and res["worst_intervals"]["await"][0]["await"] == 33.0))
    g = res["checks"]["C01"]
    out.append(("gap-is-listed-with-times", g["gap_count"] == 1 and g["gaps"][0]["seconds"] == 2400
                and g["gaps"][0]["after"] == "2026-01-01 10:00:00" and g["samples"] == 285
                and g["expected"] == 288))
    out.append(("per-day-rows-are-the-three-utc-dates",
                [r["key"] for r in res["per_day"]] == ["2026-01-01", "2026-01-02", "2026-01-03"]))
    out.append(("instant-runq-is-reported-but-not-graded", res["checks"]["C05"]["runq_instant"]["max"] == 0
                and "not graded" in res["checks"]["C05"]["detail"]))
    out.append(("per-hour-has-24-rows", len(res["per_hour_utc"]) == 24))
    out.append(("devices-ignored-listed", res["devices_ignored"] == ["loop0"] and res["devices_used"] == ["nvme0n1"]))
    csv = mod.intervals_csv(iv).splitlines()
    out.append(("intervals-csv-one-row-per-sample", len(csv) == 286 and csv[0].startswith("ts_utc,interval_s,steal")))
    d2 = os.path.join(tmp, "x-blank")
    build(d2, blank=("disk", "await", 3))
    res2, iv2 = mod.audit(d2, 5)
    row = mod.intervals_csv(iv2).splitlines()[4].split(",")
    out.append(("missing-value-is-an-empty-csv-field-not-0", row[7] == "" and row[2] != ""))
    out.append(("headroom-says-cannot-tell-on-unknown", "cannot tell" in res2["headroom"]["text"]
                and res2["headroom"]["disk"] == "UNKNOWN"))
    d3 = os.path.join(tmp, "x-twodisks")
    build(d3, devices=("loop0", "nvme0n1", "sdb"), dev_await={"sdb": 40.0})
    res3, iv3 = mod.audit(d3, 5)
    out.append(("interval-await-is-the-slowest-real-disk", iv3[0]["await"] == 40.0
                and res3["devices_used"] == ["nvme0n1", "sdb"]))
    d4 = os.path.join(tmp, "x-nocpu")
    build(d4, skip_files=("cpu.csv",))
    res4, _ = mod.audit(d4, 5)
    out.append(("missing-cpu-file-is-named-in-the-detail", res4["checks"]["C01"]["detail"] == "cpu.csv not found"))
    rc = mod.main(["audit", os.path.join(tmp, "does-not-exist")])
    out.append(("missing-snapshot-folder-exits-3", rc == 3))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", default=os.path.join(HERE, "perf_latency_report.py"))
    ap.add_argument("-q", action="store_true")
    a = ap.parse_args()
    mod = load(a.tool)
    tmp = tempfile.mkdtemp(prefix="plr-selftest-")
    bad = 0
    total = 0
    try:
        for n, (name, kw, want, overall, code) in enumerate(CASES, 1):
            d = os.path.join(tmp, "f%02d" % n)
            kw = dict(kw)
            baseline = kw.pop("_baseline", None)
            build(d, **kw)
            try:
                res, _ = mod.audit(d, 5, baseline)
                got = (res["statuses"], res["overall"], res["exit_code"])
            except Exception as e:  # a crash is a failed case
                got = ("crash: %r" % e, None, None)
            ok = got == (want, overall, code)
            total += 1
            bad += 0 if ok else 1
            if not a.q or not ok:
                diff = "" if ok else "  got %s" % (got,)
                print("%-4s F%02d %-52s -> %s exit %d%s" % (
                    "ok" if ok else "FAIL", n, name, overall, code, diff))
        sys.stdout = sys.stderr = open(os.devnull, "w")
        try:
            extras = extra_checks(mod, tmp)
        except Exception as e:
            extras = [("extra-checks-crashed %r" % e, False)]
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        for name, ok in extras:
            total += 1
            bad += 0 if ok else 1
            if not a.q or not ok:
                print("%-4s X   %s" % ("ok" if ok else "FAIL", name))
    finally:
        if os.path.basename(tmp).startswith("plr-selftest-"):
            shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST %s: %d of %d passed" % ("PASS" if bad == 0 else "FAIL", total - bad, total))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
