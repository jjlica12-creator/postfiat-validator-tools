#!/usr/bin/env python3
"""Self-test for threadcpu.py and host-collect.sh. One line per check.
Expected values were worked out by hand from fixtures/base.txt and the MINI
text below (see fixtures/EXPECTED.md). Use: python3 selftest.py
TOOL_DIR=<dir> tests the copies of the tool and collector in <dir> (mutants.py)."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, DIR)
import threadcpu as T  # noqa: E402

BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
MINI = """@begin collector=1 kernel=test clk_tck=100 cpus=4 n=2 interval=60
@container before StartedAt=a RestartCount=0
@sample 1 t_ns=5000000000
p 500 300 2 40
t 1 40 300 200 5000000000 100000000 50 40 10 main
t 2 41 100 60 1600000000 300000000 70 20 50 work er: 1
q 500 300 2 5001000000
led 100
@sample 2 t_ns=15000000000
p 557 338 2 40
t 1 40 340 215 5550000000 150000000 61 49 12 main
t 2 41 115 85 2000000000 380000000 100 30 70 work er: 1
q 557 338 2 15001000000
led 104
@container after StartedAt=a RestartCount=0
@end
"""
passed = failed = 0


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


def get(lines, prefix, key):
    """Value of key= in the first line that starts with prefix ('name=' takes the rest)."""
    for ln in lines:
        if ln.startswith(prefix):
            if key == "name":
                return ln.split(" name=", 1)[1]
            for w in ln.split(" name=")[0].split():
                if w.startswith(key + "="):
                    return w.split("=", 1)[1]
    return None


def swap(text, old, new, count=1):
    assert text.count(old) >= 1, old
    return text.replace(old, new, count)


def rows(lines, word):
    return [ln for ln in lines if ln.startswith(word + " ")]


# ---- 1. base fixture: every figure ------------------------------------------
L, code = run(BASE)
check("base exit", code, 1)
check("base first line", L[0], "threadcpu " + T.VERSION)
for k, v in (("samples", "3"), ("elapsed_s", "120.250"), ("ledgers", "40"), ("clk_tck", "100"),
             ("cpus", "2"), ("max_threads", "6")):
    check("base window " + k, get(L, "window", k), v)
check("base container", rows(L, "container")[0],
      "container before=StartedAt=test RestartCount=0 after=StartedAt=test RestartCount=0")
for k, v in (("user_s", "7.46"), ("sys_s", "1.90"), ("cpu_s", "9.36"), ("cpu_pct", "7.78"),
             ("capacity_pct", "3.89"), ("ms_per_ledger", "234.0")):
    check("base process " + k, get(L, "process", k), v)
for k, v in (("user_s", "7.61"), ("sys_s", "1.58"), ("cpu_s", "9.19"), ("run_s", "9.203"),
             ("wait_s", "1.592"), ("wait_pct", "14.75"), ("slices", "882"), ("vol", "690"),
             ("invol", "192")):
    check("base threads " + k, get(L, "threads", k), v)
TH = {  # tid/start: life samples user sys cpu share cpu_pct peak run wait wait_pct slices vol invol names name
    "tid=11 start=5": "persistent 3 6.00 1.00 7.00 76.17 5.82 5.86 7.004 1.250 15.14 800 630 170 2 io svc #0",
    "tid=10 start=5": "persistent 3 1.20 0.45 1.65 17.95 1.37 1.42 1.652 0.300 15.37 30 22 8 1 alpha",
    "tid=13 start=6": "exited 2 0.20 0.05 0.25 2.72 0.21 0.41 0.251 0.015 5.64 20 13 7 1 gamma",
    "tid=20 start=9000": "born 2 0.09 0.02 0.11 1.20 0.09 0.10 0.112 0.020 15.15 11 8 3 1 beta",
    "tid=12 start=6": "persistent 3 0.07 0.03 0.10 1.09 0.08 0.08 0.101 0.004 3.81 14 12 2 1 io svc #0",
    "tid=21 start=9100": "transient 1 0.03 0.02 0.05 0.54 0.04 0.08 0.052 0.001 1.89 4 3 1 1 delta",
    "tid=14 start=9500": "born 1 0.02 0.01 0.03 0.33 0.02 0.05 0.031 0.002 6.06 3 2 1 1 new",
    "tid=14 start=7": "exited 1 0.00 0.00 0.00 0.00 0.00 0.00 0.000 0.000 n/a 0 0 0 1 old",
}
KEYS = "life samples user_s sys_s cpu_s share_pct cpu_pct peak_pct run_s wait_s wait_pct slices vol invol names".split()
for key, want in TH.items():
    w = want.split(" ", 15)
    for k, v in zip(KEYS, w):
        check("base thread %s %s" % (key, k), get(L, "thread " + key + " ", k), v)
    check("base thread %s name" % key, get(L, "thread " + key + " ", "name"), w[15])
check("base thread order", [ln.split()[1] + "/" + ln.split()[2] for ln in rows(L, "thread")],
      ["tid=11/start=5", "tid=10/start=5", "tid=13/start=6", "tid=20/start=9000", "tid=12/start=6",
       "tid=21/start=9100", "tid=14/start=9500", "tid=14/start=7"])
NM = ["name threads=2 user_s=6.07 sys_s=1.03 cpu_s=7.10 share_pct=77.26 run_s=7.105 wait_s=1.254 vol=642 invol=172 name=io svc #0",
      "name threads=1 user_s=1.20 sys_s=0.45 cpu_s=1.65 share_pct=17.95 run_s=1.652 wait_s=0.300 vol=22 invol=8 name=alpha",
      "name threads=1 user_s=0.20 sys_s=0.05 cpu_s=0.25 share_pct=2.72 run_s=0.251 wait_s=0.015 vol=13 invol=7 name=gamma",
      "name threads=1 user_s=0.09 sys_s=0.02 cpu_s=0.11 share_pct=1.20 run_s=0.112 wait_s=0.020 vol=8 invol=3 name=beta",
      "name threads=1 user_s=0.03 sys_s=0.02 cpu_s=0.05 share_pct=0.54 run_s=0.052 wait_s=0.001 vol=3 invol=1 name=delta",
      "name threads=1 user_s=0.02 sys_s=0.01 cpu_s=0.03 share_pct=0.33 run_s=0.031 wait_s=0.002 vol=2 invol=1 name=new",
      "name threads=1 user_s=0.00 sys_s=0.00 cpu_s=0.00 share_pct=0.00 run_s=0.000 wait_s=0.000 vol=0 invol=0 name=old"]
got = rows(L, "name")
check("base name rows", len(got), 7)
for i, want in enumerate(NM):
    check("base name row %d" % (i + 1), got[i] if i < len(got) else None, want)
check("base lifecycle", rows(L, "lifecycle")[0],
      "lifecycle persistent=3 born=2 exited=2 transient=1 gone_lines=1 renamed=1")
check("base reconcile", rows(L, "reconcile")[0],
      "reconcile process_ticks=936 attributed_ticks=919 unattributed_ticks=17 tolerance_ticks=16 ended_threads=4")
check("base checks", rows(L, "check"), [
    "check complete value=yes grade=OK", "check same_process value=yes grade=OK",
    "check counters_forward value=0 grade=OK", "check reconcile_ticks value=17 grade=WATCH",
    "check reconcile_run value=1.3 grade=OK"])
check("base overall", L[-1], "overall WATCH")
check("base line count", len(L), 5 + 8 + 7 + 2 + 5 + 1)

# ---- 2. tick reconciliation limits (base: tolerance 2*6 + 1 + 3 = 16) --------
for p3, unatt, grade, ex in (("2745", "16", "OK", 0), ("2713", "-16", "OK", 0), ("2712", "-17", "OFF", 2)):
    L2, c2 = run(swap(swap(BASE, "p 2746 1190", "p %s 1190" % p3), "q 2748 1191", "q %d 1191" % (int(p3) + 2)))
    check("base p=%s unattributed" % p3, get(L2, "reconcile", "unattributed_ticks"), unatt)
    check("base p=%s grade" % p3, get(L2, "check reconcile_ticks", "grade"), grade)
    check("base p=%s exit" % p3, c2, ex)
L2, c2 = run(swap(BASE, "q 2001 1000 5", "q 2001 1001 5"))
check("first-sample skew adds to tolerance", get(L2, "reconcile", "tolerance_ticks"), "17")
check("first-sample skew grade", get(L2, "check reconcile_ticks", "grade"), "OK")
check("first-sample skew leaves the process figure alone", (get(L2, "reconcile", "process_ticks"), get(L2, "process", "sys_s")), ("936", "1.90"))
L2, c2 = run(swap(BASE, "q 2748 1191 5", "q 2746 1190 5"))
check("last-sample skew removed", get(L2, "reconcile", "tolerance_ticks"), "13")
L2, c2 = run(swap(BASE, "q 2400 1101 6", "q 2450 1101 6"))
check("middle-sample skew not counted", get(L2, "reconcile", "tolerance_ticks"), "16")

# ---- 3. MINI: plain two-sample run -------------------------------------------
M, code = run(MINI)
check("mini exit", code, 0)
check("mini overall", M[-1], "overall OK")
check("mini window", rows(M, "window")[0],
      "window samples=2 elapsed_s=10.000 ledgers=4 clk_tck=100 cpus=4 max_threads=2")
for k, v in (("user_s", "0.57"), ("sys_s", "0.38"), ("cpu_s", "0.95"), ("cpu_pct", "9.50"),
             ("ms_per_ledger", "237.5")):
    check("mini process " + k, get(M, "process", k), v)
check("mini threads line", rows(M, "threads")[0],
      "threads user_s=0.55 sys_s=0.40 cpu_s=0.95 run_s=0.950 wait_s=0.130 wait_pct=12.04 slices=41 vol=19 invol=22")
check("mini thread 1", rows(M, "thread")[0],
      "thread tid=1 start=40 life=persistent samples=2 user_s=0.40 sys_s=0.15 cpu_s=0.55 share_pct=57.89 "
      "cpu_pct=5.50 peak_pct=5.50 run_s=0.550 wait_s=0.050 wait_pct=8.33 slices=11 vol=9 invol=2 names=1 name=main")
check("mini thread 2", rows(M, "thread")[1],
      "thread tid=2 start=41 life=persistent samples=2 user_s=0.15 sys_s=0.25 cpu_s=0.40 share_pct=42.11 "
      "cpu_pct=4.00 peak_pct=4.00 run_s=0.400 wait_s=0.080 wait_pct=16.67 slices=30 vol=10 invol=20 names=1 name=work er: 1")
check("mini reconcile", rows(M, "reconcile")[0],
      "reconcile process_ticks=95 attributed_ticks=95 unattributed_ticks=0 tolerance_ticks=4 ended_threads=0")
check("mini run diff", get(M, "check reconcile_run", "value"), "0.0")
check("mini lifecycle", rows(M, "lifecycle")[0],
      "lifecycle persistent=2 born=0 exited=0 transient=0 gone_lines=0 renamed=0")

# ---- 4. MINI: reconciliation grades (tolerance 2*2 = 4) -----------------------
for p2, unatt, grade, ex in (("561", "4", "OK", 0), ("562", "5", "OFF", 2), ("553", "-4", "OK", 0),
                             ("552", "-5", "OFF", 2)):
    m = swap(swap(MINI, "p 557 338", "p %s 338" % p2), "q 557 338", "q %s 338" % p2)
    L2, c2 = run(m)
    check("mini p=%s unattributed" % p2, get(L2, "reconcile", "unattributed_ticks"), unatt)
    check("mini p=%s grade" % p2, get(L2, "check reconcile_ticks", "grade"), grade)
    check("mini p=%s exit" % p2, c2, ex)
over = swap(swap(MINI, "p 557 338", "p 562 338"), "q 557 338", "q 562 338")
L2, c2 = run(swap(over, "led 100", "gone 9\nled 100"))
check("mini +5 with a gone line", (get(L2, "check reconcile_ticks", "grade"), c2), ("WATCH", 1))
check("mini gone line counted", (get(L2, "lifecycle", "gone_lines"), get(L2, "reconcile", "ended_threads")), ("1", "1"))
L2, c2 = run(swap(swap(MINI, "p 557 338", "p 552 338"), "q 557 338", "q 552 338").replace("led 100", "gone 9\nled 100"))
check("mini -5 with a gone line stays OFF", (get(L2, "check reconcile_ticks", "grade"), c2), ("OFF", 2))
L2, c2 = run(swap(over, "q 500 300 2", "q 501 300 2"))
check("mini +5 with first skew 1", (get(L2, "reconcile", "tolerance_ticks"), get(L2, "check reconcile_ticks", "grade")), ("5", "OK"))
L2, c2 = run(swap(MINI, "p 557 338", "p 562 338"))
check("mini +5 with last skew -5", (get(L2, "reconcile", "tolerance_ticks"), get(L2, "check reconcile_ticks", "grade")), ("-1", "OFF"))
for run2, diff, grade, ex in (("5590000000", "4.0", "OK", 0), ("5591000000", "4.1", "OFF", 2),
                              ("5510000000", "-4.0", "OK", 0), ("5509000000", "-4.1", "OFF", 2)):
    L2, c2 = run(swap(MINI, "340 215 5550000000", "340 215 " + run2))
    check("mini run=%s diff" % run2, get(L2, "check reconcile_run", "value"), diff)
    check("mini run=%s grade" % run2, (get(L2, "check reconcile_run", "grade"), c2), (grade, ex))

# ---- 5. names ----------------------------------------------------------------
L2, _ = run(swap(MINI, "30 70 work er: 1", "30 70 other"))
check("tie: first name wins", (get(L2, "thread tid=2 ", "name"), get(L2, "thread tid=2 ", "names")), ("work er: 1", "2"))
check("tie: renamed count", get(L2, "lifecycle", "renamed"), "1")
L2, _ = run(swap(MINI, "20 50 work er: 1", "20 50 other"))
check("tie reversed", get(L2, "thread tid=2 ", "name"), "other")
b = swap(swap(BASE, "t 11 5 1000 400 14000000000 3000000000 900 700 200 io svc #0",
              "t 11 5 1000 400 14000000000 3000000000 900 700 200 first"),
         "t 11 5 1600 500 21004000000 4250000000 1700 1330 370 io svc #0",
         "t 11 5 1600 500 21004000000 4250000000 1700 1330 370 doJob: x")
L2, _ = run(b)
check("majority name wins over first", (get(L2, "thread tid=11 ", "name"), get(L2, "thread tid=11 ", "names")), ("doJob: x", "2"))
check("majority name groups", [ln.split(" name=")[1] for ln in rows(L2, "name")][:3], ["doJob: x", "alpha", "gamma"])
eq = swap(MINI, "t 2 41 115 85", "t 2 41 130 85")
L2, _ = run(swap(swap(eq, "p 557 338", "p 572 338"), "q 557 338", "q 572 338"))
check("equal cpu: thread order by tid", [ln.split()[1] for ln in rows(L2, "thread")], ["tid=1", "tid=2"])
check("equal cpu: name order by name", [ln.split(" name=")[1] for ln in rows(L2, "name")], ["main", "work er: 1"])
L2, _ = run(swap(swap(eq, "p 557 338", "p 572 338"), "q 557 338", "q 572 338").replace(" main", " zeta"))
check("equal cpu: name order by name (2)", [ln.split(" name=")[1] for ln in rows(L2, "name")], ["work er: 1", "zeta"])
check("equal cpu: thread order by tid (2)", [ln.split()[1] for ln in rows(L2, "thread")], ["tid=1", "tid=2"])

# ---- 6. a thread missed in the middle sample ----------------------------------
L2, c2 = run(swap(BASE, "t 12 6 24 10 350000000 12000000 37 31 6 io svc #0\n", ""))
check("missed: life and samples", (get(L2, "thread tid=12 ", "life"), get(L2, "thread tid=12 ", "samples")), ("persistent", "2"))
check("missed: cpu and peak", (get(L2, "thread tid=12 ", "cpu_s"), get(L2, "thread tid=12 ", "peak_pct")), ("0.10", "0.00"))
check("missed: max_threads and tolerance", (get(L2, "window", "max_threads"), get(L2, "reconcile", "tolerance_ticks")), ("5", "14"))

# ---- 7. UNKNOWN cases -----------------------------------------------------------
def unknown(name, text, checkname, value, extra=None):
    L3, c3 = run(text)
    check(name + ": check", (get(L3, "check " + checkname, "value"), get(L3, "check " + checkname, "grade")), (value, "UNKNOWN"))
    check(name + ": overall and exit", (L3[-1], c3), ("overall UNKNOWN", 3))
    return L3

unknown("no @end", MINI.replace("@end\n", ""), "complete", "no")
unknown("header n=3", swap(MINI, "n=2", "n=3"), "complete", "no")
for nm, bad in (("non-number", "t 3 41 x 1 1 1 1 1 1 bad"), ("short t line", "t 3 41 1 1 1 1 1 1 1"),
                ("repeated thread", "t 1 40 300 200 5000000000 100000000 50 40 10 main"),
                ("negative value", "t 3 41 -1 1 1 1 1 1 1 neg"), ("junk", "junk"),
                ("short p line", "p 1 2 3"), ("gone with two words", "gone 1 2")):
    L3 = unknown("unreadable " + nm, swap(MINI, "q 500 300 2", bad + "\nq 500 300 2"), "complete", "no")
    check("unreadable %s: figures unchanged" % nm, rows(L3, "threads"), rows(M, "threads"))
unknown("line before first sample", swap(MINI, "@sample 1", "led 5\n@sample 1"), "complete", "no")
unknown("container changed", swap(MINI, "after StartedAt=a", "after StartedAt=b"), "same_process", "no")
unknown("restart count changed", swap(MINI, "after StartedAt=a RestartCount=0", "after StartedAt=a RestartCount=1"), "same_process", "no")
unknown("process start changed", swap(MINI, "p 557 338 2 40", "p 557 338 2 41"), "same_process", "no")
unknown("no before line", swap(MINI, "@container before StartedAt=a RestartCount=0\n", ""), "same_process", "no")
unknown("thread counter back", swap(MINI, "t 1 40 340 215", "t 1 40 299 215"), "counters_forward", "1")
unknown("two counters back", swap(MINI, "61 49 12 main", "61 39 9 main"), "counters_forward", "2")
unknown("process counter back", swap(swap(MINI, "p 557 338", "p 499 338"), "q 557 338", "q 499 338"), "counters_forward", "1")
L3, c3 = run(swap(BASE, "after StartedAt=test", "after StartedAt=x"))
check("UNKNOWN outranks WATCH", (L3[-1], c3), ("overall UNKNOWN", 3))
for nm, text in (("one sample", MINI.split("@sample 2")[0].replace("n=2", "n=1") + "@end\n"),
                 ("no p line", swap(MINI, "p 557 338 2 40\n", "")),
                 ("no q line", swap(MINI, "q 557 338 2 15001000000\n", "")),
                 ("clk_tck=0", swap(MINI, "clk_tck=100", "clk_tck=0")),
                 ("no clk_tck", swap(MINI, "clk_tck=100 ", "")),
                 ("no elapsed time", swap(MINI, "t_ns=15000000000", "t_ns=5000000000"))):
    L3, c3 = run(text)
    check(nm + ": no window", (L3[-1].split(" reasons=")[0], c3, len(L3)), ("overall UNKNOWN", 3, 3))
    check(nm + ": reason", "no_window" in L3[-1], True)
L3, c3 = run(MINI.split("@sample 2")[0].replace("n=2", "n=1") + "@end\n")
check("one sample: window line", L3[1], "window samples=1 complete=no")

L3, c3 = run("")
check("empty input: no window", (L3[-1].split(" reasons=")[0], c3, L3[1]), ("overall UNKNOWN", 3, "window samples=0 complete=no"))
unknown("no container lines", swap(swap(MINI, "@container before StartedAt=a RestartCount=0\n", ""),
                                   "@container after StartedAt=a RestartCount=0\n", ""), "same_process", "no")
unknown("process system counter back", swap(swap(MINI, "p 557 338", "p 557 299"), "q 557 338", "q 557 299"), "counters_forward", "1")
L3, c3 = run(swap(BASE, "@sample 2 t_ns=1060500000000", "@sample 2 t_ns=1000000000000"))
check("interval of zero length is skipped", (get(L3, "thread tid=11 ", "peak_pct"), get(L3, "thread tid=13 ", "peak_pct"),
                                             get(L3, "thread tid=20 ", "peak_pct")), ("2.91", "0.00", "0.05"))

# ---- 8. small things -------------------------------------------------------------
check("CRLF line ends", run(MINI.replace("\n", "\r\n")), (M, 0))
check("blank lines", run(MINI.replace("\n", "\n\n")), (M, 0))
L3, c3 = run(swap(MINI, "led 100", "led"))
check("ledger missing", (get(L3, "window", "ledgers"), get(L3, "process", "ms_per_ledger"), c3), ("n/a", "n/a", 0))
L3, c3 = run(swap(MINI, "led 104", "led 100"))
check("no ledgers closed", (get(L3, "window", "ledgers"), get(L3, "process", "ms_per_ledger")), ("0", "n/a"))
L3, c3 = run(swap(MINI, "cpus=4", "cpus=0"))
check("cpus unknown", get(L3, "process", "capacity_pct"), "n/a")
L3, c3 = run(swap(MINI, "cpus=4", "cpus=1"))
check("one cpu", get(L3, "process", "capacity_pct"), "9.50")
check("usage exit", T.main(["threadcpu.py"]), 64)
pr = subprocess.run([sys.executable, os.path.join(DIR, "threadcpu.py"), os.path.join(HERE, "fixtures", "base.txt")],
                    capture_output=True, text=True)
check("command line run", (pr.returncode, pr.stdout.splitlines()), (1, L))

# ---- 9. the collector on a made-up /proc tree --------------------------------------
tmp = tempfile.mkdtemp(prefix="threadcpu-selftest.")
try:
    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
    tail = " S 1 77 77 0 -1 4194560 100 9 3 8 %d %d 71 72 20 0 %d 0 %d 55 66\n"
    put(tmp + "/proc/77/stat", "77 (my (odd) name)" + tail % (111, 22, 4, 4242))
    for tid, comm, ut, st, start, sched, status in (
            (77, "my (odd) name", 100, 20, 4242, "900 80 7", "Name:\tx\nvoluntary_ctxt_switches:\t5\nnonvoluntary_ctxt_switches:\t6\n"),
            (78, "io svc #0", 31, 9, 4300, "400 50 3", "voluntary_ctxt_switches:\t12\nnonvoluntary_ctxt_switches:\t1\n"),
            (79, "no counts", 1, 2, 4400, "1 2 3", "Name:\tx\nvoluntary_ctxt_switches:\t3\n"),
            (80, "no sched", 1, 2, 4500, None, "voluntary_ctxt_switches:\t1\nnonvoluntary_ctxt_switches:\t1\n")):
        d = "%s/proc/77/task/%d/" % (tmp, tid)
        put(d + "stat", "%d (%s)" % (tid, comm) + tail % (ut, st, 4, start))
        put(d + "comm", comm + "\n")
        put(d + "status", status)
        if sched:
            put(d + "schedstat", sched + "\n")
    put(tmp + "/seq", "321\n")
    put(tmp + "/bin/date", "#!/bin/bash\nf=%s/clock; n=$(cat $f 2>/dev/null || echo 0); n=$((n+1)); echo $n > $f; echo ${n}000000000\n" % tmp)
    os.chmod(tmp + "/bin/date", 0o755)
    env = dict(os.environ, ROOT=tmp, PID="77", PATH=tmp + "/bin:" + os.environ["PATH"])
    pr = subprocess.run(["bash", os.path.join(DIR, "host-collect.sh"), "2", "0"], capture_output=True, text=True, env=env)
    C = pr.stdout.splitlines()
    check("collector exit", pr.returncode, 0)
    check("collector line count", len(C), 20)
    check("collector header", (C[0].split(" kernel=")[0], C[0].endswith(" n=2 interval=0"), " clk_tck=" in C[0], " cpus=" in C[0]),
          ("@begin collector=1", True, True, True))
    one = ["p 111 22 4 4242", "t 77 4242 100 20 900 80 7 5 6 my (odd) name", "t 78 4300 31 9 400 50 3 12 1 io svc #0",
           "gone 79", "gone 80"]
    check("collector sample 1", C[1:10], ["@container before StartedAt=test RestartCount=0", "@sample 1 t_ns=1000000000"]
          + one + ["q 111 22 4 2000000000", "led 321"])
    check("collector sample 2", C[10:], ["@sample 2 t_ns=3000000000"] + one + ["q 111 22 4 4000000000", "led 321",
          "@container after StartedAt=test RestartCount=0", "@end"])
    check("collector wrote nothing but the test clock", sorted(os.listdir(tmp)), ["bin", "clock", "proc", "seq"])
    L4, c4 = run(pr.stdout)
    check("collector output parses", (get(L4, "window", "samples"), get(L4, "window", "elapsed_s"), get(L4, "lifecycle", "gone_lines"),
                                      get(L4, "lifecycle", "persistent"), get(L4, "check complete", "value")),
          ("2", "2.000", "4", "2", "yes"))
    check("collector output: nothing moved", (get(L4, "reconcile", "process_ticks"), get(L4, "reconcile", "attributed_ticks"), c4), ("0", "0", 0))
finally:
    if tmp and os.path.isdir(tmp) and os.path.basename(tmp).startswith("threadcpu-selftest."):
        shutil.rmtree(tmp)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
