#!/usr/bin/env python3
"""Self-test for cpuwait.py, host-collect.sh and compare.sh. One line per check.
The expected values for fixtures/base.txt and fixtures/mini.txt were worked out
by hand (fixtures/EXPECTED.md). Use: python3 selftest.py
TOOL_DIR=<dir> tests the copies of the tool and collector in <dir> (mutants.py)."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, DIR)
import cpuwait as T  # noqa: E402

BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
MINI = open(os.path.join(HERE, "fixtures", "mini.txt")).read()
passed = failed = 0

# Hand-worked output for fixtures/base.txt (fixtures/EXPECTED.md). Every
# key=value below is one check.
BASE_WANT = """window samples=3 elapsed_s=120.000 ledgers=50 clk_tck=100 cpus=2 max_threads=6
container before=StartedAt=a RestartCount=0 after=StartedAt=a RestartCount=0
cgroup quota=150000/100000 weight=100 procs=2-3 threads=5-8
process cpu_s=9.25 run_s=9.200 wait_s=2.586 wait_pct=21.94 window_pct=2.155 slices=13140 wait_us_per_slice=196.8 vol=8673 invol=4468 invol_pct=34.00 vol_per_ledger=173.5 invol_per_ledger=89.4
thread tid=11 start=51 life=persistent samples=3 run_s=7.030 wait_s=2.000 wait_pct=22.15 wait_share_pct=77.34 slices=10000 wait_us_per_slice=200.0 vol=6000 invol=4000 invol_pct=40.00 sw_per_ledger=200.0 grade=WATCH name=io svc #0
thread tid=13 start=53 life=exited samples=2 run_s=0.300 wait_s=0.300 wait_pct=50.00 wait_share_pct=11.60 slices=600 wait_us_per_slice=500.0 vol=400 invol=200 invol_pct=33.33 sw_per_ledger=12.0 grade=WATCH name=JobQueue
thread tid=12 start=52 life=persistent samples=3 run_s=1.400 wait_s=0.150 wait_pct=9.68 wait_share_pct=5.80 slices=2000 wait_us_per_slice=75.0 vol=1800 invol=200 invol_pct=10.00 sw_per_ledger=40.0 grade=OK name=JobQueue
thread tid=14 start=900 life=born samples=2 run_s=0.400 wait_s=0.130 wait_pct=24.53 wait_share_pct=5.03 slices=500 wait_us_per_slice=260.0 vol=440 invol=60 invol_pct=12.00 sw_per_ledger=10.0 grade=WATCH name=JobQueue
thread tid=15 start=950 life=transient samples=1 run_s=0.040 wait_s=0.005 wait_pct=11.11 wait_share_pct=0.19 slices=20 wait_us_per_slice=250.0 vol=15 invol=5 invol_pct=25.00 sw_per_ledger=0.4 grade=OK name=SHAMapStore
thread tid=10 start=50 life=persistent samples=3 run_s=0.030 wait_s=0.001 wait_pct=3.23 wait_share_pct=0.04 slices=20 wait_us_per_slice=50.0 vol=18 invol=3 invol_pct=14.29 sw_per_ledger=0.4 grade=OK name=main
name threads=1 run_s=7.030 wait_s=2.000 wait_pct=22.15 wait_share_pct=77.34 slices=10000 wait_us_per_slice=200.0 name=io svc #0
name threads=3 run_s=2.100 wait_s=0.580 wait_pct=21.64 wait_share_pct=22.43 slices=3100 wait_us_per_slice=187.1 name=JobQueue
name threads=1 run_s=0.040 wait_s=0.005 wait_pct=11.11 wait_share_pct=0.19 slices=20 wait_us_per_slice=250.0 name=SHAMapStore
name threads=1 run_s=0.030 wait_s=0.001 wait_pct=3.23 wait_share_pct=0.04 slices=20 wait_us_per_slice=50.0 name=main
interval i=1 elapsed_s=60.000 run_s=5.120 wait_s=1.415 wait_pct=21.66 psi_cgroup_some_pct=1.67
interval i=2 elapsed_s=60.000 run_s=4.080 wait_s=1.171 wait_pct=22.29 psi_cgroup_some_pct=2.33
throttle periods=1200 throttled=3 throttled_s=0.240
pressure scope=cgroup some_s=2.400 some_pct=2.00 full_s=0.600 full_pct=0.50
pressure scope=host some_s=12.000 some_pct=10.00 full_s=0.000 full_pct=0.00
host busy_pct=7.67 steal_pct=2.50 iowait_pct=0.25 load1_first=0.50 load1_last=0.75 load1_max=1.25
lifecycle persistent=3 born=1 exited=1 transient=1 gone_lines=1
reconcile process_ticks=925 attributed_ticks=917 unattributed_ticks=8 tolerance_ticks=14 ended_threads=3 run_ticks=920.0
reconcile_cgroup cgroup_s=9.600 process_s=9.250 other_s=0.350 tolerance_s=0.060
check complete value=yes limit=- grade=OK
check same_process value=yes limit=- grade=OK
check counters_forward value=0 limit=- grade=OK
check wait_share value=21.94 limit=10.0 grade=WATCH
check wait_per_slice value=196.8 limit=1000.0 grade=OK
check threads_waiting value=3 limit=20.0/0.1 grade=WATCH
check involuntary value=34.00 limit=50.0 grade=OK
check throttling value=3 limit=0 grade=WATCH
check pressure_cgroup value=2.00 limit=5.0 grade=OK
check pressure_host value=10.00 limit=5.0 grade=WATCH
check steal value=2.50 limit=2.0 grade=WATCH
check reconcile_run value=3.0 limit=12 grade=OK
check reconcile_process value=8 limit=14 grade=OK
check cgroup_other value=3.65 limit=5.0 grade=OK
overall WATCH"""
MINI_WANT = """window samples=2 elapsed_s=100.000 ledgers=25 clk_tck=100 cpus=4 max_threads=2
cgroup quota=200000/100000 weight=100 procs=1-1 threads=2-2
process cpu_s=0.95 run_s=0.950 wait_s=0.050 wait_pct=5.00 window_pct=0.050 slices=200 wait_us_per_slice=250.0 vol=160 invol=40 invol_pct=20.00 vol_per_ledger=6.4 invol_per_ledger=1.6
thread tid=2 start=41 life=persistent samples=2 run_s=0.400 wait_s=0.030 wait_pct=6.98 wait_share_pct=60.00 slices=89 wait_us_per_slice=337.1 vol=60 invol=30 invol_pct=33.33 sw_per_ledger=3.6 grade=OK name=work er: 1
thread tid=1 start=40 life=persistent samples=2 run_s=0.550 wait_s=0.020 wait_pct=3.51 wait_share_pct=40.00 slices=111 wait_us_per_slice=180.2 vol=100 invol=10 invol_pct=9.09 sw_per_ledger=4.4 grade=OK name=main
interval i=1 elapsed_s=100.000 run_s=0.950 wait_s=0.050 wait_pct=5.00 psi_cgroup_some_pct=1.00
throttle periods=1000 throttled=0 throttled_s=0.000
pressure scope=cgroup some_s=1.000 some_pct=1.00 full_s=0.500 full_pct=0.50
pressure scope=host some_s=2.000 some_pct=2.00 full_s=0.000 full_pct=0.00
host busy_pct=2.45 steal_pct=0.10 iowait_pct=0.05 load1_first=0.10 load1_last=0.20 load1_max=0.20
lifecycle persistent=2 born=0 exited=0 transient=0 gone_lines=0
reconcile process_ticks=95 attributed_ticks=95 unattributed_ticks=0 tolerance_ticks=4 ended_threads=0 run_ticks=95.0
reconcile_cgroup cgroup_s=0.960 process_s=0.950 other_s=0.010 tolerance_s=0.040
check wait_share value=5.00 limit=10.0 grade=OK
check wait_per_slice value=250.0 limit=1000.0 grade=OK
check threads_waiting value=0 limit=20.0/0.1 grade=OK
check involuntary value=20.00 limit=50.0 grade=OK
check throttling value=0 limit=0 grade=OK
check pressure_cgroup value=1.00 limit=5.0 grade=OK
check pressure_host value=2.00 limit=5.0 grade=OK
check steal value=0.10 limit=2.0 grade=OK
check reconcile_run value=0.0 limit=4 grade=OK
check reconcile_process value=0 limit=4 grade=OK
check cgroup_other value=1.04 limit=5.0 grade=OK
overall OK"""


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print("PASS %s = %s" % (name, want))
    else:
        failed += 1
        print("FAIL %s got=%r want=%r" % (name, got, want))


def run(text):
    d = T.parse(text)
    return T.render(d, T.analyze(d))


def ident(line):
    """What makes a line findable: its first word plus tid=, i=, scope= or the check name."""
    w = line.split(" name=")[0].split()
    if w[0] == "check":
        return "check " + w[1]
    if w[0] == "name":
        return "name " + line.split(" name=", 1)[1]
    for x in w[1:2]:
        if x.split("=")[0] in ("tid", "i", "scope"):
            return w[0] + " " + x
    return w[0]


def fields(line):
    head = line.split(" name=")
    out = [x.split("=", 1) for x in head[0].split() if "=" in x]
    if line.startswith("container"):
        return [("line", line)]
    if len(head) > 1:
        out.append(("name", head[1]))
    if line.startswith("overall"):
        out.append(("overall", line.split()[1]))
    return out


def whole(tag, lines, want):
    """One check per key=value of every wanted line, plus the order of the lines."""
    got = {ident(ln): dict(fields(ln)) for ln in lines[1:]}
    for ln in want.splitlines():
        for k, v in fields(ln):
            check("%s %s %s" % (tag, ident(ln), k), got.get(ident(ln), {}).get(k), v)
    order = [ident(ln) for ln in lines[1:] if ident(ln) in {ident(x) for x in want.splitlines()}]
    check("%s line order" % tag, order, [ident(x) for x in want.splitlines()])


def get(lines, idn, key):
    for ln in lines:
        if ident(ln) == idn:
            return dict(fields(ln)).get(key)
    return None


def swap(text, old, new, count=1):
    assert text.count(old) >= 1, old
    return text.replace(old, new, count)


def rswap(text, old, new):
    """Replace the last occurrence."""
    assert old in text, old
    i = text.rindex(old)
    return text[:i] + new + text[i + len(old):]


def grade(lines, name):
    return get(lines, "check " + name, "grade")


# ---- 1. both fixtures: every figure -------------------------------------------
out, code = run(BASE)
check("base first line", out[0], "cpuwait %s" % T.VERSION)
whole("base", out, BASE_WANT)
check("base exit", code, 1)
check("base line count", len(out), 1 + len(BASE_WANT.splitlines()))
out, code = run(MINI)
whole("mini", out, MINI_WANT)
check("mini exit", code, 0)

# ---- 2. limits: at the limit is WATCH, one step below is OK -------------------
check("at_least 10 of 100 at 10", T.at_least(10, 100, 10.0), True)
check("at_least 9 of 100 at 10", T.at_least(9, 100, 10.0), False)
check("at_least 0 of 0", T.at_least(0, 0, 10.0), True)
check("LIM", T.LIM, {"wait_share": 10.0, "thread_wait": 20.0, "thread_floor": 0.1, "slice_us": 1000.0,
                     "involuntary": 50.0, "pressure": 5.0, "steal": 2.0, "cgroup_other": 5.0})
E = 100 * 10 ** 9   # a 100 s window: the floor of 0.1 % is 0.1 s
for name, args, want in [
        ("share 20 %, wait at the floor", (400000000, 100000000, E, 0), "WATCH"),
        ("share 20 %, wait just under the floor", (399999996, 99999999, E, 0), "OK"),
        ("share 19 %, wait over the floor", (810000000, 190000000, E, 0), "OK"),
        ("share 100 %, wait at the floor", (0, 100000000, E, 0), "WATCH"),
        ("share 50 %, wait far under the floor", (1000, 1000, E, 0), "OK"),
        ("idle thread", (0, 0, E, 0), "OK"),
        ("counter went backwards", (400000000, 100000000, E, 1), "UNKNOWN"),
        ("backwards and idle", (0, 0, E, 2), "UNKNOWN")]:
    check("tgrade %s" % name, T.tgrade(*args), want)


def regrade(text, **over):
    """Grades of a fixture after replacing figures of the result."""
    d = T.parse(text)
    r = T.analyze(d)
    for k, v in over.items():
        if k in r["tot"]:
            r["tot"][k] = v
        elif "." in k:
            a, b = k.split(".")
            r[a][b] = v
        else:
            r[k] = v
    return {g[0]: (g[1], g[2]) for g in T.grades(r)}


for name, chk, over, want in [
        ("wait_share at 10 %", "wait_share", dict(run_ns=900, wait_ns=100), ("10.00", "WATCH")),
        ("wait_share at 9.9 %", "wait_share", dict(run_ns=901, wait_ns=99), ("9.90", "OK")),
        ("wait_share nothing ran", "wait_share", dict(run_ns=0, wait_ns=0), ("n/a", "UNKNOWN")),
        ("wait_per_slice at 1000 us", "wait_per_slice", dict(wait_ns=3000000, slices=3), ("1000.0", "WATCH")),
        ("wait_per_slice at 999 us", "wait_per_slice", dict(wait_ns=2997000, slices=3), ("999.0", "OK")),
        ("wait_per_slice no slices", "wait_per_slice", dict(wait_ns=5, slices=0), ("n/a", "UNKNOWN")),
        ("threads_waiting one", "threads_waiting", dict(waiting=1), (1, "WATCH")),
        ("involuntary at 50 %", "involuntary", dict(vol=7, invol=7), ("50.00", "WATCH")),
        ("involuntary at 49 %", "involuntary", dict(vol=51, invol=49), ("49.00", "OK")),
        ("involuntary no switches", "involuntary", dict(vol=0, invol=0), ("n/a", "UNKNOWN")),
        ("throttling one period", "throttling", {"cg.nr_throttled": 1}, (1, "WATCH")),
        ("throttling time without a period", "throttling", {"cg.throttled_usec": 1}, (0, "WATCH")),
        ("pressure_cgroup at 5 %", "pressure_cgroup", {"psi_cgroup.some": 5000000}, ("5.00", "WATCH")),
        ("pressure_cgroup at 4.9 %", "pressure_cgroup", {"psi_cgroup.some": 4900000}, ("4.90", "OK")),
        ("pressure_cgroup full is not graded", "pressure_cgroup", {"psi_cgroup.full": 90000000}, ("1.00", "OK")),
        ("pressure_host at 5 %", "pressure_host", {"psi_host.some": 5000000}, ("5.00", "WATCH")),
        ("pressure_host at 4.9 %", "pressure_host", {"psi_host.some": 4900000}, ("4.90", "OK")),
        ("steal at 2 %", "steal", {"hst.steal": 800}, ("2.00", "WATCH")),
        ("steal at 1.9 %", "steal", {"hst.steal": 760}, ("1.90", "OK")),
        ("steal no host time", "steal", dict(hst_total=0), ("n/a", "UNKNOWN")),
        ("reconcile_run at the tolerance", "reconcile_run", dict(run_diff=4.0), ("4.0", "OK")),
        ("reconcile_run over", "reconcile_run", dict(run_diff=4.5), ("4.5", "UNKNOWN")),
        ("reconcile_run under", "reconcile_run", dict(run_diff=-4.5), ("-4.5", "UNKNOWN")),
        ("reconcile_process at the tolerance", "reconcile_process", dict(unattributed=4), (4, "OK")),
        ("reconcile_process over", "reconcile_process", dict(unattributed=5), (5, "UNKNOWN")),
        ("reconcile_process under", "reconcile_process", dict(unattributed=-5), (-5, "UNKNOWN")),
        ("cgroup_other at 5 %", "cgroup_other", dict(other_usec=48000), ("5.00", "WATCH")),
        ("cgroup_other at 4.9 %", "cgroup_other", dict(other_usec=47040), ("4.90", "OK")),
        ("cgroup_other at minus the tolerance", "cgroup_other", dict(other_usec=-40000), ("-4.17", "OK")),
        ("cgroup_other below minus the tolerance", "cgroup_other", dict(other_usec=-40001), ("-4.17", "UNKNOWN")),
        ("cgroup_other no cgroup time", "cgroup_other", {"cg.usage_usec": 0}, ("n/a", "UNKNOWN"))]:
    check("limit %s" % name, regrade(MINI, **over)[chk], want)

# ---- 3. the window ------------------------------------------------------------
for name, text in [
        ("no @end", swap(MINI, "@end\n", "")),
        ("fewer samples than announced", swap(MINI, "n=2 interval", "n=3 interval")),
        ("a line nobody knows", swap(MINI, "led 100\n", "led 100\nwhat 1\n")),
        ("a thread line before the first sample", swap(MINI, "@sample 1", "t 9 9 1 1 1 1 1 1 1 x\n@sample 1")),
        ("a thread twice in one sample", swap(MINI, "led 100\n", "t 1 40 300 200 5000000000 100000000 50 40 10 main\nled 100\n")),
        ("a negative thread counter", swap(MINI, "t 1 40 300 200 5000000000 100000000 50 40 10 main", "t 1 40 300 200 5000000000 100000000 50 40 -1 main")),
        ("a short thread line", swap(MINI, "t 1 40 300 200 5000000000 100000000 50 40 10 main", "t 1 40 300 200 5000000000 100000000 50 40 10")),
        ("a p line with a word too many", swap(MINI, "p 500 300 2 40\n", "p 500 300 2 40\np 500 300 2 40 7\n")),
        ("a q line with a word too many", swap(MINI, "q 500 300 2 5001000000\n", "q 500 300 2 5001000000\nq 500 300 2 5001000000 7\n")),
        ("a gone line with a word too many", swap(MINI, "led 100\n", "gone 5 6\nled 100\n")),
        ("a cg line without usage_usec", swap(MINI, "cg usage_usec=50000000 ", "cg ")),
        ("a number that is not one", swap(MINI, "psi host some=3000000", "psi host some=x")),
        ("a psi line for another scope", swap(MINI, "psi host some=3000000 full=0\n", "psi host some=3000000 full=0\npsi disk some=1 full=1\n")),
        ("a @cgroup line without weight", swap(MINI, " weight=100", ""))]:
    out, code = run(text)
    check("window %s: complete" % name, grade(out, "complete"), "UNKNOWN")
    check("window %s: exit" % name, code, 3)
out, code = run(swap(MINI, "led 100\n", "\n   \nled 100\n"))
check("window empty lines are skipped", (grade(out, "complete"), code), ("OK", 0))
for name, text in [
        ("no p line", swap(MINI, "p 500 300 2 40\n", "")),
        ("no q line", swap(MINI, "q 557 338 2 105001000000\n", "")),
        ("no samples", MINI.split("@sample")[0] + "@container after StartedAt=a RestartCount=0\n@end\n"),
        ("clk_tck 0", swap(MINI, "clk_tck=100", "clk_tck=0")),
        ("clk_tck absent", swap(MINI, "clk_tck=100 ", "")),
        ("no time passed", swap(MINI, "t_ns=105000000000", "t_ns=5000000000")),
        ("time went backwards", swap(MINI, "t_ns=105000000000", "t_ns=4000000000"))]:
    out, code = run(text)
    check("no window %s: lines" % name, len(out), 3)
    check("no window %s: last line starts" % name, out[-1].split(" reasons=")[0], "overall UNKNOWN")
    check("no window %s: reason" % name, "no_window" in out[-1], True)
    check("no window %s: exit" % name, code, 3)
out, code = run(swap(MINI, "@end\n", "").replace("p 500 300 2 40\n", ""))
check("no window and incomplete: reasons", out[-1], "overall UNKNOWN reasons=incomplete,no_window")
for name, text in [
        ("container line changed", rswap(MINI, "StartedAt=a", "StartedAt=b")),
        ("restart count changed", rswap(MINI, "RestartCount=0", "RestartCount=1")),
        ("no container lines", MINI.replace("@container before StartedAt=a RestartCount=0\n", "").replace("@container after StartedAt=a RestartCount=0\n", "")),
        ("process start time changed", swap(MINI, "p 557 338 2 40", "p 557 338 2 41"))]:
    out, code = run(text)
    check("same process %s" % name, (grade(out, "same_process"), code), ("UNKNOWN", 3))
out, code = run(swap(MINI, "led 125", "led"))
check("no ledger number: window", get(out, "window", "ledgers"), "n/a")
check("no ledger number: process", (get(out, "process", "vol_per_ledger"), get(out, "process", "invol_per_ledger")), ("n/a", "n/a"))
check("no ledger number: thread", get(out, "thread tid=2", "sw_per_ledger"), "n/a")
check("no ledger number: still complete", (grade(out, "complete"), code), ("OK", 0))
out, code = run(swap(MINI, "led 100", "led"))
check("no first ledger number", get(out, "window", "ledgers"), "n/a")
out, code = run(swap(MINI, "led 125", "led 100"))
check("no ledger closed", (get(out, "window", "ledgers"), get(out, "process", "vol_per_ledger")), ("0", "n/a"))

# ---- 4. threads ---------------------------------------------------------------
out, code = run(swap(MINI, "t 2 41 115 85 2000000000 330000000 159 80 80", "t 2 41 115 85 2000000000 299999999 159 80 80"))
check("thread wait went backwards: counters_forward", (get(out, "check counters_forward", "value"), grade(out, "counters_forward")), ("1", "UNKNOWN"))
check("thread wait went backwards: its grade", get(out, "thread tid=2", "grade"), "UNKNOWN")
check("thread wait went backwards: the other thread", get(out, "thread tid=1", "grade"), "OK")
check("thread wait went backwards: threads_waiting", get(out, "check threads_waiting", "value"), "0")
out, code = run(swap(MINI, "t 2 41 115 85 2000000000 330000000 159 80 80", "t 2 41 99 59 2000000000 330000000 159 80 80"))
check("two thread counters went backwards", get(out, "check counters_forward", "value"), "2")
out, code = run(swap(MINI, "p 557 338 2 40", "p 499 338 2 40"))
check("process user time went backwards", (get(out, "check counters_forward", "value"), grade(out, "counters_forward")), ("1", "UNKNOWN"))
out, code = run(swap(MINI, "p 557 338 2 40", "p 600 299 2 40"))
check("process system time went backwards", get(out, "check counters_forward", "value"), "1")
# thread 2 waits 0.4 s of 100 s with a share of 50 %: over both limits
out, code = run(swap(MINI, "t 2 41 115 85 2000000000 330000000", "t 2 41 115 85 2000000000 700000000"))
check("one waiting thread: grade", get(out, "thread tid=2", "grade"), "WATCH")
check("one waiting thread: check", (get(out, "check threads_waiting", "value"), grade(out, "threads_waiting")), ("1", "WATCH"))
check("one waiting thread: exit", code, 1)
check("one waiting thread: sorted first", [ident(x) for x in out if x.startswith("thread")], ["thread tid=2", "thread tid=1"])
# equal waits: the lower thread id comes first
out, code = run(swap(MINI, "t 2 41 115 85 2000000000 330000000", "t 2 41 115 85 2000000000 320000000"))
check("equal waits sort by thread id", [ident(x) for x in out if x.startswith("thread")], ["thread tid=1", "thread tid=2"])
out, code = run(swap(MINI, "t 2 41 115 85 2000000000 330000000", "t 2 41 115 85 2000000000 320000000").replace(" main", " zz"))
check("equal waits sort names by name", [ident(x) for x in out if x.startswith("name")], ["name work er: 1", "name zz"])
# the same thread id with another start time is another thread
out, code = run(swap(MINI, "t 2 41 115 85", "t 2 77 115 85"))
check("reused thread id: lifecycle", (get(out, "lifecycle", "persistent"), get(out, "lifecycle", "exited"), get(out, "lifecycle", "born")), ("1", "1", "1"))
check("reused thread id: the new one counts from zero", [(dict(fields(x))["start"], dict(fields(x))["wait_s"], dict(fields(x))["life"]) for x in out if x.startswith("thread tid=2 ")], [("77", "0.330", "born"), ("41", "0.000", "exited")])
# a thread missed in the middle sample of three keeps its first-to-last difference
T3 = swap(BASE, "t 12 52 650 220 8700000000 600000000 21000 19900 1100 JobQueue\n", "")
out, code = run(T3)
check("missed in the middle: thread figure", (get(out, "thread tid=12", "wait_s"), get(out, "thread tid=12", "samples")), ("0.150", "2"))
check("missed in the middle: intervals leave it out", (get(out, "interval i=1", "wait_s"), get(out, "interval i=2", "wait_s")), ("1.315", "1.121"))
check("missed in the middle: process total keeps it", get(out, "process", "wait_s"), "2.586")
# a name seen once against a name seen twice, and a tie
out, code = run(swap(BASE, "t 10 50 100 50 1500000000 20000000 300 280 20 main", "t 10 50 100 50 1500000000 20000000 300 280 20 early"))
check("name seen most wins", get(out, "thread tid=10", "name"), "main")
out, code = run(swap(MINI, "t 1 40 300 200 5000000000 100000000 50 40 10 main", "t 1 40 300 200 5000000000 100000000 50 40 10 early"))
check("name tie: the earliest wins", get(out, "thread tid=1", "name"), "early")
out, code = run(swap(MINI, "led 100\n", "gone 5\ngone 6\nled 100\n"))
check("gone lines are counted", (get(out, "lifecycle", "gone_lines"), get(out, "reconcile", "ended_threads")), ("2", "2"))

# ---- 5. cgroup, pressure and host lines that are missing or go backwards ------
CGL1 = "cg usage_usec=50000000 user_usec=1 system_usec=1 nr_periods=100 nr_throttled=5 throttled_usec=9000"
CGL2 = "cg usage_usec=50960000 user_usec=1 system_usec=1 nr_periods=1100 nr_throttled=5 throttled_usec=9000"
for name, text in [("first", swap(MINI, CGL1, "cg missing")), ("last", swap(MINI, CGL2, "cg missing")),
                   ("line absent", swap(MINI, CGL2 + "\n", "")),
                   ("usage went backwards", swap(MINI, "cg usage_usec=50960000", "cg usage_usec=49999999")),
                   ("throttled count went backwards", swap(MINI, "nr_periods=1100 nr_throttled=5", "nr_periods=1100 nr_throttled=4")),
                   ("throttled time went backwards", rswap(MINI, "throttled_usec=9000", "throttled_usec=8999")),
                   ("periods went backwards", swap(MINI, "nr_periods=1100", "nr_periods=99"))]:
    out, code = run(text)
    check("cg %s: throttling" % name, (get(out, "check throttling", "value"), grade(out, "throttling")), ("n/a", "UNKNOWN"))
    check("cg %s: cgroup_other" % name, (get(out, "check cgroup_other", "value"), grade(out, "cgroup_other")), ("n/a", "UNKNOWN"))
    check("cg %s: lines" % name, (get(out, "throttle", "periods"), get(out, "throttle", "throttled_s"), get(out, "reconcile_cgroup", "other_s")), ("n/a", "n/a", "n/a"))
    check("cg %s: complete stays OK, exit 3" % name, (grade(out, "complete"), code), ("OK", 3))
out, code = run(swap(MINI, "@cgroup max=200000,100000 weight=100", "@cgroup missing"))
check("@cgroup missing: throttling", (get(out, "check throttling", "value"), grade(out, "throttling")), ("n/a", "UNKNOWN"))
check("@cgroup missing: line", (get(out, "cgroup", "quota"), get(out, "cgroup", "weight")), ("n/a", "n/a"))
check("@cgroup missing: cgroup_other is still graded", grade(out, "cgroup_other"), "OK")
out, code = run(swap(MINI, "@cgroup max=200000,100000 weight=100\n", ""))
check("@cgroup line absent: throttling", grade(out, "throttling"), "UNKNOWN")
out, code = run(swap(MINI, "@cgroup max=200000,100000", "@cgroup max=max,100000"))
check("no quota: line", get(out, "cgroup", "quota"), "none")
check("no quota: throttling is graded", (get(out, "check throttling", "value"), grade(out, "throttling")), ("0", "OK"))
for scope, l1, l2 in [("cgroup", "psi cgroup some=1000000 full=0", "psi cgroup some=2000000 full=500000"),
                      ("host", "psi host some=3000000 full=0", "psi host some=5000000 full=0")]:
    other = "host" if scope == "cgroup" else "cgroup"
    for name, text in [("first", swap(MINI, l1, "psi %s missing" % scope)),
                       ("last", swap(MINI, l2, "psi %s missing" % scope)),
                       ("some went backwards", swap(MINI, l2, l2.replace("some=", "some=1"[:5]).replace("some=2000000", "some=999999").replace("some=5000000", "some=2999999"))),
                       ("full went backwards", swap(MINI.replace(l1, l1.replace("full=0", "full=600000")), l2, l2.replace("full=500000", "full=599999").replace("full=0", "full=599999")))]:
        out, code = run(text)
        check("psi %s %s: grade" % (scope, name), (get(out, "check pressure_" + scope, "value"), grade(out, "pressure_" + scope)), ("n/a", "UNKNOWN"))
        check("psi %s %s: line" % (scope, name), (get(out, "pressure scope=" + scope, "some_s"), get(out, "pressure scope=" + scope, "full_pct")), ("n/a", "n/a"))
        check("psi %s %s: the other scope" % (scope, name), grade(out, "pressure_" + other), "OK")
        check("psi %s %s: exit" % (scope, name), code, 3)
out, code = run(swap(MINI, "psi cgroup some=2000000 full=500000", "psi cgroup missing"))
check("psi cgroup missing: interval", get(out, "interval i=1", "psi_cgroup_some_pct"), "n/a")
HL1 = "hst user=1000 nice=0 system=500 idle=90000 iowait=10 irq=0 softirq=20 steal=5"
HL2 = "hst user=1600 nice=0 system=800 idle=129000 iowait=30 irq=0 softirq=60 steal=45"
for name, text in [("first", swap(MINI, HL1, "hst missing")), ("last", swap(MINI, HL2, "hst missing")),
                   ("idle went backwards", swap(MINI, "idle=129000", "idle=89999")),
                   ("steal went backwards", swap(MINI, "steal=45", "steal=4")),
                   ("no host time passed", swap(MINI, HL2, HL1))]:
    out, code = run(text)
    check("hst %s: steal" % name, (get(out, "check steal", "value"), grade(out, "steal")), ("n/a", "UNKNOWN"))
    check("hst %s: line" % name, (get(out, "host", "busy_pct"), get(out, "host", "steal_pct"), get(out, "host", "iowait_pct")), ("n/a", "n/a", "n/a"))
    check("hst %s: load is still there" % name, get(out, "host", "load1_max"), "0.20")
for name, text in [("first", swap(MINI, "load 0.10 0.10 0.10 1/50", "load missing")),
                   ("last", swap(MINI, "load 0.20 0.10 0.10 1/50", "load missing"))]:
    out, code = run(text)
    check("load %s missing" % name, (get(out, "host", "load1_first"), get(out, "host", "load1_last"), get(out, "host", "load1_max"), code), ("n/a", "n/a", "n/a", 0))
out, code = run(swap(BASE, "load 1.25 0.60 0.35 3/203", "load missing"))
check("load missing in the middle", (get(out, "host", "load1_first"), get(out, "host", "load1_last"), get(out, "host", "load1_max")), ("0.50", "0.75", "0.75"))
out, code = run(MINI.replace("cgn procs=1 threads=2", "cgn missing"))
check("cgn missing everywhere", (get(out, "cgroup", "procs"), get(out, "cgroup", "threads"), code), ("n/a", "n/a", 0))
out, code = run(swap(BASE, "cgn procs=3 threads=8", "cgn missing"))
check("cgn missing in the middle", (get(out, "cgroup", "procs"), get(out, "cgroup", "threads")), ("2-2", "5-5"))
out, code = run(swap(BASE, "cgn procs=2 threads=5", "cgn procs=1 threads=9"))
check("cgn smallest and largest", (get(out, "cgroup", "procs"), get(out, "cgroup", "threads")), ("1-3", "5-9"))

# ---- 6. reconciliation through the text ---------------------------------------
out, code = run(swap(MINI, "p 557 338 2 40", "p 557 343 2 40"))   # 5 ticks nobody has: tolerance 4
check("process ticks beyond the threads", (get(out, "check reconcile_process", "value"), grade(out, "reconcile_process"), code), ("5", "UNKNOWN", 3))
out, code = run(swap(MINI, "q 557 338 2 105001000000", "q 558 343 2 105001000000").replace("p 557 338 2 40", "p 557 343 2 40"))
check("read skew widens the tolerance", (get(out, "reconcile", "tolerance_ticks"), grade(out, "reconcile_process")), ("5", "OK"))
check("read skew widens the cgroup tolerance", get(out, "reconcile_cgroup", "tolerance_s"), "0.050")
out, code = run(swap(MINI, "q 500 300 2 5001000000", "q 500 302 2 5001000000"))
check("read skew of the first sample counts", get(out, "reconcile", "tolerance_ticks"), "6")
out, code = run(swap(MINI, "t 1 40 340 215 5550000000", "t 1 40 340 215 5600000000"))   # 5 ticks of run time more
check("run time beyond the ticks", (get(out, "check reconcile_run", "value"), grade(out, "reconcile_run")), ("5.0", "UNKNOWN"))
out, code = run(swap(MINI, "cg usage_usec=50960000", "cg usage_usec=51000000"))   # other 0.05 of 1.0 s
check("other processes in the cgroup", (get(out, "reconcile_cgroup", "other_s"), get(out, "check cgroup_other", "value"), grade(out, "cgroup_other"), code), ("0.050", "5.00", "WATCH", 1))
out, code = run(swap(MINI, "cg usage_usec=50960000", "cg usage_usec=50900000"))   # 0.05 s less than the process
check("cgroup below the process", (get(out, "reconcile_cgroup", "other_s"), grade(out, "cgroup_other")), ("-0.050", "UNKNOWN"))

# ---- 7. the command, the collector and the recount ----------------------------
tmp = tempfile.mkdtemp(prefix="cpuwait-selftest.")
try:
    tool = os.path.join(DIR, "cpuwait.py")
    for name, text, want in [("base", BASE, 1), ("mini", MINI, 0), ("broken", MINI.replace("@end\n", ""), 3)]:
        f = os.path.join(tmp, name + ".txt")
        open(f, "w").write(text)
        p = subprocess.run([sys.executable, tool, f], capture_output=True, text=True)
        check("command %s: exit" % name, p.returncode, want)
        check("command %s: last line" % name, p.stdout.strip().splitlines()[-1], "overall " + {1: "WATCH", 0: "OK", 3: "UNKNOWN"}[want])
    p = subprocess.run([sys.executable, tool], capture_output=True, text=True)
    check("command without a file: exit", p.returncode, 64)
    for name in ("base", "mini"):
        p = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), os.path.join(tmp, name + ".txt")],
                           capture_output=True, text=True, env=dict(os.environ, TOOL_DIR=DIR))
        check("recount %s: exit" % name, p.returncode, 0)
        check("recount %s: last line" % name, p.stdout.strip().splitlines()[-1],
              {"base": "figures=41 mismatches=0", "mini": "figures=32 mismatches=0"}[name])
    # a made-up /proc and cgroup tree for the collector
    root = os.path.join(tmp, "root")
    cgd = os.path.join(root, "sys", "fs", "cgroup", "a", "b")
    os.makedirs(cgd)
    os.makedirs(os.path.join(root, "proc", "pressure"))
    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(text)
    pr = os.path.join(root, "proc")
    put(os.path.join(pr, "7", "stat"), "7 (post fiatd) S 1 7 7 0 -1 4194560 100 0 0 0 500 300 0 0 20 0 2 0 40 1000 200\n")
    put(os.path.join(pr, "7", "cgroup"), "1:name=old:/x\n0::/a/b\n")
    for t in (7, 9):
        td = os.path.join(pr, "7", "task", str(t))
        put(os.path.join(td, "stat"), "%d (x y) S 1 7 7 0 -1 4194560 100 0 0 0 %d %d 0 0 20 0 2 0 4%d 1000 200\n" % (t, t * 10, t * 3, t))
        put(os.path.join(td, "schedstat"), "%d %d %d\n" % (t * 1000000, t * 1000, t))
        put(os.path.join(td, "comm"), "io svc #%d\n" % t)
        put(os.path.join(td, "status"), "Name:\tx\nvoluntary_ctxt_switches:\t%d\nnonvoluntary_ctxt_switches:\t%d\n" % (t * 2, t))
    put(os.path.join(pr, "7", "task", "11", "stat"), "11 (z) S 1 7 7 0 -1 0 0 0 0 0 1 1 0 0 20 0 2 0 50 1 1\n")   # exits while read
    td = os.path.join(pr, "7", "task", "12")
    put(os.path.join(td, "stat"), "12 (z) S 1 7 7 0 -1 0 0 0 0 0 1 1 0 0 20 0 2 0 50 1 1\n")
    put(os.path.join(td, "schedstat"), "1 2 3\n")
    put(os.path.join(td, "comm"), "z\n")
    put(os.path.join(td, "status"), "Name:\tz\nvoluntary_ctxt_switches:\t4\n")   # second counter absent
    put(os.path.join(cgd, "cpu.stat"), "usage_usec 1000\nuser_usec 700\nsystem_usec 300\nnr_periods 8\nnr_throttled 2\nthrottled_usec 55\n")
    put(os.path.join(cgd, "cpu.max"), "150000 100000\n")
    put(os.path.join(cgd, "cpu.weight"), "100\n")
    put(os.path.join(cgd, "cpu.pressure"), "some avg10=0.00 avg60=0.08 avg300=0.05 total=717\nfull avg10=0.00 avg60=0.04 avg300=0.02 total=559\n")
    put(os.path.join(cgd, "cgroup.procs"), "7\n8\n")
    put(os.path.join(cgd, "cgroup.threads"), "7\n9\n11\n")
    put(os.path.join(pr, "pressure", "cpu"), "some avg10=0.20 avg60=0.56 avg300=0.34 total=124\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=3\n")
    put(os.path.join(pr, "stat"), "cpu  97 42 25 433 10 1 17 6 0 0\ncpu0 1 1 1 1\n")
    put(os.path.join(pr, "loadavg"), "0.25 0.16 0.05 1/266 1350591\n")
    put(os.path.join(root, "seq"), "555\n")
    bindir = os.path.join(tmp, "bin")
    put(os.path.join(bindir, "date"), "#!/bin/sh\necho 1700000000123456789\n")
    os.chmod(os.path.join(bindir, "date"), 0o755)
    env = dict(os.environ, ROOT=root, PID="7", PATH=bindir + os.pathsep + os.environ["PATH"])
    sh = os.path.join(DIR, "host-collect.sh")
    p = subprocess.run(["bash", sh, "2", "0"], capture_output=True, text=True, env=env)
    L = p.stdout.splitlines()
    check("collector exit", p.returncode, 0)
    check("collector line count", len(L), 33)
    check("collector @begin", L[0].split(" kernel=")[0] + " " + L[0].split()[-2] + " " + L[0].split()[-1], "@begin collector=1 n=2 interval=0")
    check("collector @container before", L[1], "@container before StartedAt=test RestartCount=0")
    check("collector @cgroup", L[2], "@cgroup max=150000,100000 weight=100")
    want = ["@sample 1 t_ns=1700000000123456789", "p 500 300 2 40", "gone 11", "gone 12",
            "t 7 47 70 21 7000000 7000 7 14 7 io svc #7", "t 9 49 90 27 9000000 9000 9 18 9 io svc #9",
            "q 500 300 2 1700000000123456789",
            "cg usage_usec=1000 user_usec=700 system_usec=300 nr_periods=8 nr_throttled=2 throttled_usec=55",
            "cgn procs=2 threads=3", "psi cgroup some=717 full=559", "psi host some=124 full=3",
            "hst user=97 nice=42 system=25 idle=433 iowait=10 irq=1 softirq=17 steal=6",
            "load 0.25 0.16 0.05 1/266", "led 555"]
    for i, w in enumerate(want):
        check("collector sample 1 line %d" % (i + 1), L[3 + i], w)
    check("collector sample 2 header", L[17], "@sample 2 t_ns=1700000000123456789")
    check("collector sample 2 body equals sample 1", L[18:31], want[1:])
    check("collector end", L[31:], ["@container after StartedAt=test RestartCount=0", "@end"])
    check("collector hash line on stderr", p.stderr.startswith("host_sha256 ") and len(p.stderr.split()[1]) == 64, True)
    d = T.parse(p.stdout)
    check("collector output parses", (d["unreadable"], d["gone"], len(d["samples"]), d["end"]), (0, 4, 2, True))
    check("collector output: cgroup header", d["cgroup"], {"max": "150000,100000", "weight": 100})
    check("collector output: thread", d["samples"][0]["threads"][(9, 49)], ((90, 27, 9000000, 9000, 9, 18, 9), "io svc #9"))
    check("collector output: cg", d["samples"][1]["cg"], {"usage_usec": 1000, "nr_periods": 8, "nr_throttled": 2, "throttled_usec": 55})
    check("collector output: hst", d["samples"][1]["hst"]["steal"], 6)
    for rel in ("sys", "proc/pressure", "proc/stat", "proc/loadavg"):
        x = os.path.join(root, rel)
        shutil.rmtree(x) if os.path.isdir(x) else os.remove(x)
    p = subprocess.run(["bash", sh, "1", "0"], capture_output=True, text=True, env=env)
    L = p.stdout.splitlines()
    check("collector without cgroup and host files: header", L[2], "@cgroup missing")
    check("collector without cgroup and host files: lines", L[10:16], ["cg missing", "cgn missing", "psi cgroup missing", "psi host missing", "hst missing", "load missing"])
    d = T.parse(p.stdout)
    check("collector without cgroup and host files: parses", (d["unreadable"], d["cgroup"], d["samples"][0]["cg"], d["samples"][0]["hst"]), (0, None, None, None))
    os.remove(os.path.join(root, "proc", "7", "cgroup"))
    p = subprocess.run(["bash", sh, "1", "0"], capture_output=True, text=True, env=env)
    check("collector without the process's cgroup file", p.stdout.splitlines()[2], "@cgroup missing")
finally:
    shutil.rmtree(tmp)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
