#!/usr/bin/env python3
"""Self-test for threadio.py, host-collect.sh and compare.sh. One line per check.
Expected values were worked out by hand from fixtures/base.txt and the MINI
text below (see fixtures/EXPECTED.md). Use: python3 selftest.py
TOOL_DIR=<dir> tests the copies of the tool and collector in <dir> (mutants.py)."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, DIR)
import threadio as T  # noqa: E402

BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
MINI = """@begin collector=1 kernel=test n=2 interval=10
@container before StartedAt=a RestartCount=0
@sample 1 t_ns=5000000000
p 100 200 10 20 4096 8192 0 40
t 1 40 60 150 6 15 4096 4096 0 main
t 2 41 40 50 4 5 0 4096 0 work er: 1
q 100 200 10 20 4096 8192 0 5000100000
led 100
@sample 2 t_ns=15000000000
p 130 260 13 26 4096 16384 0 40
t 1 40 80 190 8 19 4096 8192 0 main
t 2 41 50 70 5 7 0 8192 0 work er: 1
q 130 260 13 26 4096 16384 0 15000100000
led 104
@container after StartedAt=a RestartCount=0
@end
"""
P2, Q2 = "p 130 260 13 26 4096 16384 0 40", "q 130 260 13 26 4096 16384 0 15000100000"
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


def seven(lines, prefix):
    """The seven counters of the first line that starts with prefix, as one string."""
    return " ".join(str(get(lines, prefix, f)) for f in T.FIELDS)


def swap(text, old, new, count=1):
    assert text.count(old) >= 1, old
    return text.replace(old, new, count)


def rows(lines, word):
    return [ln for ln in lines if ln.startswith(word + " ")]


def grade(lines, name):
    return "%s/%s" % (get(lines, "check " + name, "value"), get(lines, "check " + name, "grade"))


def case(name, text, want_overall, want_code, extra=()):
    """One edge case: overall line, exit code, then (check name, value/grade) pairs."""
    out, code = run(text)
    check(name + ": overall", out[-1], want_overall)
    check(name + ": exit code", code, want_code)
    for cname, want in extra:
        check("%s: check %s" % (name, cname), grade(out, cname), want)
    return out


# ---- 1. base fixture: every figure (fixtures/EXPECTED.md) --------------------
out, code = run(BASE)
check("base: first line", out[0], "threadio 1.0")
check("base: exit code", code, 1)
check("base: overall", out[-1], "overall WATCH")
for k, v in (("samples", "3"), ("elapsed_s", "120.500"), ("ledgers", "30"), ("max_threads", "4")):
    check("base: window %s" % k, get(out, "window", k), v)
check("base: container line", rows(out, "container")[0],
      "container before=StartedAt=a RestartCount=0 after=StartedAt=a RestartCount=0")
check("base: process deltas", seven(out, "process"), "3070 8800 32 88 8192 94208 0")
for k, v in (("write_bytes", "3140.3"), ("wchar", "293.3"), ("rchar", "102.3"), ("read_bytes", "273.1"),
             ("syscw", "2.9"), ("storage_read_pct", "266.84")):
    check("base: per_ledger %s" % k, get(out, "per_ledger", k), v)
check("base: threads (attributed) deltas", seven(out, "threads"), "3070 8300 32 83 8192 90112 0")
check("base: thread row order", [get([ln], "thread", "tid") for ln in rows(out, "thread")],
      ["11", "14", "13", "12"])
THREADS = {
    "11": ("500", "persistent", "3", "1500 5000 15 50 0 57344 0", "60.87", "56.82", "48.86", "1911.5", "JobQueue"),
    "14": ("2000", "born", "2", "70 2800 2 28 4096 28672 0", "30.43", "31.82", "2.28", "955.7", "SHAMapStore"),
    "13": ("900", "exited", "2", "0 500 0 5 0 4096 0", "4.35", "5.68", "0.00", "136.5", "SHAMapStore"),
    "12": ("501", "persistent", "3", "1500 0 15 0 4096 0 0", "0.00", "0.00", "48.86", "0.0", "db prefetch #1"),
}
for tid, (start, life, n, vals, sw, sc, sr, wpl, name) in THREADS.items():
    p = "thread tid=%s " % tid
    check("base: thread %s start/life/samples" % tid,
          (get(out, p, "start"), get(out, p, "life"), get(out, p, "samples")), (start, life, n))
    check("base: thread %s deltas" % tid, seven(out, p), vals)
    check("base: thread %s shares write/wchar/rchar" % tid,
          (get(out, p, "share_write_pct"), get(out, p, "share_wchar_pct"), get(out, p, "share_rchar_pct")),
          (sw, sc, sr))
    check("base: thread %s write_bytes_per_ledger" % tid, get(out, p, "write_bytes_per_ledger"), wpl)
    check("base: thread %s names/name" % tid, (get(out, p, "names"), get(out, p, "name")), ("1", name))
check("base: name row order", [get([ln], "name", "name") for ln in rows(out, "name")],
      ["JobQueue", "SHAMapStore", "db prefetch #1"])
nm = [ln for ln in rows(out, "name") if ln.endswith("name=SHAMapStore")]
check("base: name SHAMapStore threads", get(nm, "name", "threads"), "2")
check("base: name SHAMapStore deltas", seven(nm, "name"), "70 3300 2 33 4096 32768 0")
check("base: name SHAMapStore shares", (get(nm, "name", "share_write_pct"), get(nm, "name", "share_wchar_pct"),
                                        get(nm, "name", "share_rchar_pct")), ("34.78", "37.50", "2.28"))
check("base: interval rows", rows(out, "interval"), [
    "interval i=2 dt_s=60.000 ledgers=15 rchar=1650 wchar=4300 read_bytes=4096 write_bytes=45056",
    "interval i=3 dt_s=60.500 ledgers=15 rchar=1420 wchar=4500 read_bytes=4096 write_bytes=49152"])
check("base: lifecycle line", rows(out, "lifecycle")[0],
      "lifecycle persistent=2 born=1 exited=1 transient=0 gone_lines=1 ended=2 renamed=0")
REC = {"rchar": "3070 3070 0 10 OK", "wchar": "8800 8300 500 100 WATCH", "syscr": "32 32 0 1 OK",
       "syscw": "88 83 5 1 WATCH", "read_bytes": "8192 8192 0 0 OK", "write_bytes": "94208 90112 4096 4096 OK",
       "cancelled_write_bytes": "0 0 0 0 OK"}
for f, want in REC.items():
    p = "reconcile field=%s " % f
    check("base: reconcile %s process/attributed/unattributed/tolerance/grade" % f,
          " ".join(get(out, p, k) for k in ("process", "attributed", "unattributed", "tolerance", "grade")), want)
check("base: since_process", seven(out, "since_process"), "17370 27800 175 278 20480 278528 4096")
check("base: since_thread row order", [get([ln], "since_thread", "tid") for ln in rows(out, "since_thread")],
      ["11", "14", "12"])
check("base: since_thread 11 counters", seven(out, "since_thread tid=11 "), "2500 9000 25 90 0 98304 0")
for tid, want in (("11", ("35.29", "32.37", "14.39")), ("14", ("10.29", "10.07", "0.40")),
                  ("12", ("0.00", "0.00", "54.69"))):
    p = "since_thread tid=%s " % tid
    check("base: since_thread %s shares write/wchar/rchar" % tid,
          (get(out, p, "share_write_pct"), get(out, p, "share_wchar_pct"), get(out, p, "share_rchar_pct")), want)
check("base: since_thread 12 name", get(out, "since_thread tid=12 ", "name"), "db prefetch #1")
check("base: since_live", seven(out, "since_live"), "12070 11800 122 118 16384 126976 0")
check("base: since_exited_lo", seven(out, "since_exited_lo"), "5300 16000 53 160 4096 151552 4096")
check("base: since_exited_hi", seven(out, "since_exited_hi"), "5310 16000 54 160 4096 151552 4096")
check("base: since_exited_share line", rows(out, "since_exited_share")[0],
      "since_exited_share write_lo_pct=54.41 write_hi_pct=54.41 wchar_lo_pct=57.55 wchar_hi_pct=57.55 "
      "rchar_lo_pct=30.51 rchar_hi_pct=30.55 read_lo_pct=20.00 read_hi_pct=20.00")
check("base: exited_growth_lo", seven(out, "exited_growth_lo"), "300 6900 3 69 0 65536 4096")
check("base: exited_growth_hi", seven(out, "exited_growth_hi"), "310 7000 4 70 0 69632 4096")
for cname, want in (("complete", "yes/OK"), ("same_process", "yes/OK"), ("counters_forward", "0/OK"),
                    ("reconcile", "OK/WATCH/OK/WATCH/OK/OK/OK/WATCH"), ("exited_remainder", "54/OK")):
    check("base: check %s" % cname, grade(out, cname), want)
check("base: number of output lines", len(out), 39)

# ---- 2. MINI: a clean run with no exits --------------------------------------
out, code = run(MINI)
check("mini: overall", out[-1], "overall OK")
check("mini: exit code", code, 0)
check("mini: elapsed_s", get(out, "window", "elapsed_s"), "10.000")
check("mini: process deltas", seven(out, "process"), "30 60 3 6 0 8192 0")
check("mini: thread order (write tie broken by wchar)", [get([ln], "thread", "tid") for ln in rows(out, "thread")],
      ["1", "2"])
check("mini: thread 2 deltas", seven(out, "thread tid=2 "), "10 20 1 2 0 4096 0")
check("mini: thread 2 name with spaces", get(out, "thread tid=2 ", "name"), "work er: 1")
check("mini: per_ledger write_bytes", get(out, "per_ledger", "write_bytes"), "2048.0")
check("mini: storage_read_pct", get(out, "per_ledger", "storage_read_pct"), "0.00")
check("mini: since_exited_lo all zero", seven(out, "since_exited_lo"), "0 0 0 0 0 0 0")
check("mini: reconcile grades", grade(out, "reconcile"), "OK/OK/OK/OK/OK/OK/OK/OK")
check("mini: exited_remainder", grade(out, "exited_remainder"), "0/OK")
check("mini: read share when the process read nothing from storage",
      get(out, "since_exited_share", "read_lo_pct"), "0.00")

# ---- 3. completeness ----------------------------------------------------------
case("no @end line", swap(BASE, "@end\n", ""), "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
case("fewer samples than the header says", swap(BASE, "n=3", "n=4"), "overall UNKNOWN", 3,
     [("complete", "no/UNKNOWN")])
case("junk line inside a sample", swap(BASE, "led 1015\n", "led 1015\nsudo: a password is required\n"),
     "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
case("line before the first sample", swap(BASE, "@sample 1 ", "led 5\n@sample 1 "), "overall UNKNOWN", 3,
     [("complete", "no/UNKNOWN")])
case("thread listed twice in one sample", swap(MINI, "t 2 41 40 50 4 5 0 4096 0 work er: 1\n",
     "t 2 41 40 50 4 5 0 4096 0 work er: 1\nt 2 41 40 50 4 5 0 4096 0 work er: 1\n"), "overall UNKNOWN", 3,
     [("complete", "no/UNKNOWN")])
case("negative thread counter", swap(MINI, "t 2 41 40 50 4 5 0 4096 0", "t 2 41 40 -50 4 5 0 4096 0"),
     "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
out = case("second p line in one sample", swap(MINI, P2 + "\n", P2 + "\np 131 260 13 26 4096 16384 0 40\n"),
           "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
check("second p line in one sample: the first one is kept", get(out, "process", "rchar"), "30")
case("negative process counter with a later good line", swap(MINI, P2 + "\n", "p 130 -260 13 26 4096 16384 0 40\n" + P2 + "\n"),
     "overall UNKNOWN", 3, [("complete", "no/UNKNOWN"), ("counters_forward", "0/OK"), ("reconcile", "OK/OK/OK/OK/OK/OK/OK/OK")])
case("thread line with a letter in a counter", swap(MINI, "t 1 40 80 190", "t 1 40 8x 190"),
     "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
case("thread line with no name", swap(MINI, "t 2 41 50 70 5 7 0 8192 0 work er: 1", "t 2 41 50 70 5 7 0 8192 0"),
     "overall UNKNOWN", 3, [("complete", "no/UNKNOWN")])
case("gone line with extra words", swap(BASE, "gone 15", "gone 15 16"), "overall UNKNOWN", 3,
     [("complete", "no/UNKNOWN")])
case("blank lines are ignored", MINI.replace("\n", "\n\n"), "overall OK", 0, [("complete", "yes/OK")])

# ---- 4. no usable window ------------------------------------------------------
for name, text, reasons in (
        ("empty file", "", "incomplete,no_window"),
        ("header only", "@begin collector=1 kernel=test n=0 interval=10\n@end\n", "no_window"),
        ("p line missing in one sample", swap(MINI, P2 + "\n", ""), "no_window"),
        ("q line missing in one sample", swap(MINI, Q2 + "\n", ""), "no_window"),
        ("a sample with no thread lines", swap(swap(MINI, "t 1 40 80 190 8 19 4096 8192 0 main\n", "gone 1\n"),
                                              "t 2 41 50 70 5 7 0 8192 0 work er: 1\n", "gone 2\n"), "no_window"),
        ("both samples at the same time", swap(MINI, "t_ns=15000000000", "t_ns=5000000000"), "no_window"),
        ("p line too short (io file unreadable)", swap(MINI, P2, "p 40"), "incomplete,no_window")):
    out, code = run(text)
    check("%s: overall" % name, out[-1], "overall UNKNOWN reasons=%s" % reasons)
    check("%s: exit code" % name, code, 3)
    check("%s: lines printed" % name, len(out), 3)
out, code = run(swap(MINI, P2 + "\n", ""))
check("p line missing: window line", out[1], "window samples=2 complete=no")

# ---- 5. same process ----------------------------------------------------------
case("container restarted (StartedAt differs)", swap(MINI, "after StartedAt=a", "after StartedAt=b"),
     "overall UNKNOWN", 3, [("same_process", "no/UNKNOWN"), ("complete", "yes/OK")])
case("RestartCount differs", swap(MINI, "after StartedAt=a RestartCount=0", "after StartedAt=a RestartCount=1"),
     "overall UNKNOWN", 3, [("same_process", "no/UNKNOWN")])
case("no container line before", swap(MINI, "@container before StartedAt=a RestartCount=0\n", ""),
     "overall UNKNOWN", 3, [("same_process", "no/UNKNOWN")])
case("no container lines at all", swap(swap(MINI, "@container before StartedAt=a RestartCount=0\n", ""),
     "@container after StartedAt=a RestartCount=0\n", ""), "overall UNKNOWN", 3, [("same_process", "no/UNKNOWN")])
case("process start time differs between samples", swap(MINI, P2, "p 130 260 13 26 4096 16384 0 41"),
     "overall UNKNOWN", 3, [("same_process", "no/UNKNOWN")])

# ---- 6. counters that go backwards (a reset) -----------------------------------
case("thread counter lower than before", swap(BASE, "t 11 500 2500 9000 25 90 0 98304 0", "t 11 500 2500 6999 25 90 0 98304 0"),
     "overall UNKNOWN", 3, [("counters_forward", "1/UNKNOWN")])
case("two thread counters lower than before", swap(BASE, "t 11 500 2500 9000 25 90 0 98304 0", "t 11 500 1599 6999 25 90 0 98304 0"),
     "overall UNKNOWN", 3, [("counters_forward", "2/UNKNOWN")])
case("thread counter equal to before is not a reset", swap(BASE, "t 11 500 2500 9000 25", "t 11 500 1600 9000 25"),
     "overall WATCH", 1, [("counters_forward", "0/OK")])
case("process counter lower than in the sample before", swap(swap(MINI, P2, "p 99 260 13 26 4096 16384 0 40"),
     Q2, "q 99 260 13 26 4096 16384 0 15000100000"), "overall UNKNOWN", 3, [("counters_forward", "1/UNKNOWN")])
case("process counter lower after the threads than before them", swap(MINI, Q2, "q 130 260 13 26 4096 16383 0 15000100000"),
     "overall UNKNOWN", 3, [("counters_forward", "1/UNKNOWN")])
case("process line equal to the q line before is not a reset", swap(swap(MINI, P2, "p 100 260 13 26 4096 16384 0 40"),
     "t 1 40 80 190 8 19 4096 8192 0 main", "t 1 40 60 190 8 19 4096 8192 0 main").replace(
     "t 2 41 50 70 5 7 0 8192 0", "t 2 41 40 70 5 7 0 8192 0").replace(Q2, "q 100 260 13 26 4096 16384 0 15000100000"),
     "overall OK", 0, [("counters_forward", "0/OK")])

# ---- 7. reconciliation grades ---------------------------------------------------
def mini_w(p, q, extra=""):
    t = swap(swap(MINI, P2, "p 130 %d 13 26 4096 16384 0 40" % p), Q2, "q 130 %d 13 26 4096 16384 0 15000100000" % q)
    return swap(t, "led 104\n", extra + "led 104\n") if extra else t


out = case("process wrote 1 more than its threads, no thread ended", mini_w(261, 261), "overall OFF", 2,
           [("reconcile", "OK/OFF/OK/OK/OK/OK/OK/OFF"), ("exited_remainder", "0/OK")])
check("unattributed 1: reconcile wchar numbers", " ".join(get(out, "reconcile field=wchar ", k) for k in
      ("process", "attributed", "unattributed", "tolerance")), "61 60 1 0")
case("same, but one thread vanished while being read", mini_w(261, 261, "gone 9\n"), "overall WATCH", 1,
     [("reconcile", "OK/WATCH/OK/OK/OK/OK/OK/WATCH")])
case("difference equal to the read skew (1 = 1)", mini_w(261, 262), "overall OK", 0,
     [("reconcile", "OK/OK/OK/OK/OK/OK/OK/OK")])
case("difference one above the read skew (2 > 1)", mini_w(262, 263), "overall OFF", 2,
     [("reconcile", "OK/OFF/OK/OK/OK/OK/OK/OFF")])
case("threads wrote 1 more than the process, inside the read skew", mini_w(259, 260), "overall OK", 0,
     [("reconcile", "OK/OK/OK/OK/OK/OK/OK/OK"), ("exited_remainder", "0/OK")])
case("threads wrote 1 more than the process, even with a vanished thread", mini_w(259, 259, "gone 9\n"),
     "overall OFF", 2, [("reconcile", "OK/OFF/OK/OK/OK/OK/OK/OFF"), ("exited_remainder", "-1/OFF")])
SKEW1 = swap(MINI, "q 100 200 10 20 4096 8192 0 5000100000", "q 100 201 10 20 4096 8192 0 5000100000")
out = case("read skew in the first sample counts too", swap(swap(SKEW1, P2, "p 130 262 13 26 4096 16384 0 40"),
           Q2, "q 130 263 13 26 4096 16384 0 15000100000"), "overall OK", 0, [("reconcile", "OK/OK/OK/OK/OK/OK/OK/OK")])
check("read skew in both samples: tolerance", get(out, "reconcile field=wchar ", "tolerance"), "2")
check("read skew in both samples: exited_growth_lo wchar", get(out, "exited_growth_lo", "wchar"), "1")
check("read skew in both samples: exited_growth_hi wchar", get(out, "exited_growth_hi", "wchar"), "3")
out = case("the worst of several grades wins", swap(mini_w(261, 261, "gone 9\n"), "p 130 261 13", "p 129 261 13").replace(
           "q 130 261 13", "q 129 261 13"), "overall OFF", 2, [("reconcile", "OFF/WATCH/OK/OK/OK/OK/OK/OFF")])

# ---- 8. ledger numbers ------------------------------------------------------------
out = case("no ledger number in the last sample", swap(BASE, "led 1030", "led"), "overall WATCH", 1)
check("no last ledger: window ledgers", get(out, "window", "ledgers"), "n/a")
check("no last ledger: per_ledger write_bytes", get(out, "per_ledger", "write_bytes"), "n/a")
check("no last ledger: thread write_bytes_per_ledger", get(out, "thread tid=11 ", "write_bytes_per_ledger"), "n/a")
check("no last ledger: interval ledgers", [get([ln], "interval", "ledgers") for ln in rows(out, "interval")],
      ["15", "n/a"])
out = case("no ledger number in the first sample", swap(BASE, "led 1000", "led"), "overall WATCH", 1)
check("no first ledger: window ledgers", get(out, "window", "ledgers"), "n/a")
check("no first ledger: interval ledgers", [get([ln], "interval", "ledgers") for ln in rows(out, "interval")],
      ["n/a", "15"])
out = case("ledger did not move", swap(MINI, "led 104", "led 100"), "overall OK", 0)
check("ledger did not move: ledgers", get(out, "window", "ledgers"), "0")
check("ledger did not move: per_ledger write_bytes", get(out, "per_ledger", "write_bytes"), "n/a")

# ---- 9. thread lifecycles and names -------------------------------------------------
TR = swap(BASE, "t 14 2000 50 800 1 8 4096 8192 0 SHAMapStore\n",
          "t 14 2000 50 800 1 8 4096 8192 0 SHAMapStore\nt 16 2100 7 9 1 1 0 4096 0 helper\n")
out = case("thread seen only in the middle sample", TR, "overall WATCH", 1)
check("transient: life", get(out, "thread tid=16 ", "life"), "transient")
check("transient: counted from zero", seven(out, "thread tid=16 "), "7 9 1 1 0 4096 0")
check("transient: lifecycle line", rows(out, "lifecycle")[0],
      "lifecycle persistent=2 born=1 exited=1 transient=1 gone_lines=1 ended=3 renamed=0")
check("transient: max_threads", get(out, "window", "max_threads"), "5")
check("transient: exited_growth_lo write_bytes unchanged", get(out, "exited_growth_lo", "write_bytes"), "65536")
REUSE = swap(BASE, "t 14 2000 70 2800 2 28 4096 28672 0 SHAMapStore", "t 14 2001 70 2800 2 28 4096 28672 0 SHAMapStore")
# the process lines are not changed, so the threads now add up to more than the process: OFF
out = case("same thread id with another start time is another thread", REUSE, "overall OFF", 2,
           [("counters_forward", "0/OK"), ("reconcile", "OFF/OFF/OK/OFF/OFF/OK/OK/OFF")])
check("tid reuse: lifecycle line", rows(out, "lifecycle")[0],
      "lifecycle persistent=2 born=1 exited=1 transient=1 gone_lines=1 ended=3 renamed=0")
check("tid reuse: old thread is transient with its last seen values",
      (get(out, "thread tid=14 start=2000 ", "life"), get(out, "thread tid=14 start=2000 ", "write_bytes")),
      ("transient", "8192"))
check("tid reuse: new thread is born", (get(out, "thread tid=14 start=2001 ", "life"),
      get(out, "thread tid=14 start=2001 ", "write_bytes")), ("born", "28672"))
REN = swap(BASE, "t 11 500 2500 9000 25 90 0 98304 0 JobQueue", "t 11 500 2500 9000 25 90 0 98304 0 doJob: x")
out = case("thread renamed in the last sample", REN, "overall WATCH", 1)
check("renamed: names and most-seen name", (get(out, "thread tid=11 ", "names"), get(out, "thread tid=11 ", "name")),
      ("2", "JobQueue"))
check("renamed: lifecycle renamed", get(out, "lifecycle", "renamed"), "1")
check("renamed: since_thread shows the current name", get(out, "since_thread tid=11 ", "name"), "doJob: x")
out, _ = run(swap(MINI, "t 1 40 80 190 8 19 4096 8192 0 main", "t 1 40 80 190 8 19 4096 8192 0 later"))
check("renamed, one sample each: the earlier name wins the tie", get(out, "thread tid=1 ", "name"), "main")
MISS = swap(BASE, "t 12 501 9000 0 90 0 8192 0 0 db prefetch #1\n", "")
out = case("thread missed in the middle sample", MISS, "overall WATCH", 1, [("counters_forward", "0/OK")])
check("missed once: still persistent, 2 samples", (get(out, "thread tid=12 ", "life"), get(out, "thread tid=12 ", "samples")),
      ("persistent", "2"))
check("missed once: deltas from first to last", seven(out, "thread tid=12 "), "1500 0 15 0 4096 0 0")
ORDER = swap(swap(MINI, "t 1 40 60 150 6 15 4096 4096 0 main", "t 1 40 60 170 6 15 4096 4096 0 main"),
             "t 2 41 50 70 5 7 0 8192 0", "t 2 41 70 70 5 7 0 8192 0")
out, _ = run(swap(swap(ORDER, P2, "p 150 260 13 26 4096 16384 0 40"), Q2, "q 150 260 13 26 4096 16384 0 15000100000"))
check("order: write and wchar tie, more rchar first (30 against 20)", [get([ln], "thread", "tid") for ln in rows(out, "thread")], ["2", "1"])
check("order: since table, more wchar first", [get([ln], "since_thread", "tid") for ln in rows(out, "since_thread")], ["1", "2"])
TIE = swap(MINI, "t 2 41 50 70 5 7 0 8192 0", "t 2 41 60 90 5 7 0 8192 0")
TIE = swap(swap(TIE, P2, "p 140 280 13 26 4096 16384 0 40"), Q2, "q 140 280 13 26 4096 16384 0 15000100000")
out, _ = run(TIE.replace(" main\n", " zz\n"))
check("order: full tie, lower thread id first", [get([ln], "thread", "tid") for ln in rows(out, "thread")], ["1", "2"])
check("order: names, full tie, alphabetical", [get([ln], "name", "name") for ln in rows(out, "name")], ["work er: 1", "zz"])
NOWRITE = swap(swap(MINI, "t 1 40 80 190 8 19 4096 8192 0 main", "t 1 40 80 190 8 19 4096 4096 0 main"),
               "t 2 41 50 70 5 7 0 8192 0", "t 2 41 50 70 5 7 0 4096 0")
NOWRITE = swap(swap(NOWRITE, P2, "p 130 260 13 26 4096 8192 0 40"), Q2, "q 130 260 13 26 4096 8192 0 15000100000")
out = case("process wrote nothing in the window", NOWRITE, "overall OK", 0)
check("no writes: share_write_pct", get(out, "thread tid=1 ", "share_write_pct"), "n/a")
check("no writes: share_wchar_pct still a number", get(out, "thread tid=1 ", "share_wchar_pct"), "66.67")
check("no writes: since share still a number", get(out, "since_thread tid=1 ", "share_write_pct"), "50.00")

# ---- 10. command line -----------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="threadio-selftest.")
try:
    tool = os.path.join(DIR, "threadio.py")
    f = os.path.join(tmp, "base.txt")
    open(f, "w").write(BASE)
    pr = subprocess.run([sys.executable, tool, f], capture_output=True, text=True)
    check("command line: exit code on the base fixture", pr.returncode, 1)
    check("command line: last line", pr.stdout.splitlines()[-1], "overall WATCH")
    pr = subprocess.run([sys.executable, tool], capture_output=True, text=True)
    check("command line: no file gives usage and exit 64", (pr.returncode, pr.stdout, "Use: python3" in pr.stderr), (64, "", True))

    # ---- 11. awk recount agrees with the tool --------------------------------------
    env = dict(os.environ, TOOL_DIR=DIR)
    pr = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), f], capture_output=True, text=True, env=env)
    check("compare.sh on the base fixture: last line and exit",
          (pr.stdout.splitlines()[-1], pr.returncode), ("figures=47 mismatches=0", 0))
    g = os.path.join(tmp, "tr.txt")
    open(g, "w").write(TR)
    pr = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), g], capture_output=True, text=True, env=env)
    check("compare.sh with a transient thread: last line and exit",
          (pr.stdout.splitlines()[-1], pr.returncode), ("figures=49 mismatches=0", 0))

    # ---- 12. collector on a made-up /proc tree ----------------------------------------
    root = os.path.join(tmp, "root")
    IO = "rchar: %d\nwchar: %d\nsyscr: %d\nsyscw: %d\nread_bytes: %d\nwrite_bytes: %d\ncancelled_write_bytes: %d\n"
    STAT = "%d (%s) S 1 1 1 0 -1 4194560 1 0 0 0 5 6 0 0 20 0 2 0 %d 1000 200 1 0 0 0 0 0 0 0 0 0 0 0 0 17 0 0 0 0 0 0\n"

    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as h:
            h.write(text)

    def tree(threads, proc_io=IO % (100, 200, 3, 4, 4096, 8192, 0)):
        if os.path.isdir(root):
            shutil.rmtree(root)
        put(os.path.join(root, "seq"), "500\n")
        put(os.path.join(root, "proc/7/stat"), STAT % (7, "post fiatd) x", 40))
        if proc_io is not None:
            put(os.path.join(root, "proc/7/io"), proc_io)
        for tid, name, start, io in threads:
            put(os.path.join(root, "proc/7/task/%d/stat" % tid), STAT % (tid, name, start))
            put(os.path.join(root, "proc/7/task/%d/comm" % tid), name + "\n")
            if io is not None:
                put(os.path.join(root, "proc/7/task/%d/io" % tid), io)

    put(os.path.join(tmp, "bin/date"), "#!/bin/sh\necho 1700000000123456789\n")
    os.chmod(os.path.join(tmp, "bin/date"), 0o755)

    def collect(*args):
        e = dict(os.environ, ROOT=root, PID="7", PATH=os.path.join(tmp, "bin") + os.pathsep + os.environ["PATH"])
        pr = subprocess.run(["bash", os.path.join(DIR, "host-collect.sh")] + list(args), capture_output=True, text=True, env=e)
        return pr.stdout.splitlines(), pr.stderr

    tree([(7, "post fiatd) x", 40, IO % (10, 20, 1, 2, 0, 4096, 0)),
          (9, "io svc #0", 41, IO % (90, 180, 2, 2, 4096, 4096, 0))])
    lines, err = collect("2", "0")
    WANT = ["@begin collector=1 kernel=%s n=2 interval=0" % os.uname().release,
            "@container before StartedAt=test RestartCount=0"]
    SAMPLE = ["p 100 200 3 4 4096 8192 0 40", "t 7 40 10 20 1 2 0 4096 0 post fiatd) x",
              "t 9 41 90 180 2 2 4096 4096 0 io svc #0", "q 100 200 3 4 4096 8192 0 1700000000123456789", "led 500"]
    WANT += ["@sample 1 t_ns=1700000000123456789"] + SAMPLE + ["@sample 2 t_ns=1700000000123456789"] + SAMPLE
    WANT += ["@container after StartedAt=test RestartCount=0", "@end"]
    check("collector: whole output on a made-up tree (2 samples, names with spaces and a bracket)", lines, WANT)
    check("collector: default is 16 samples (header says n=16 when no argument is given)",
          subprocess.run(["grep", "-c", "N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}", os.path.join(DIR, "host-collect.sh")],
                         capture_output=True, text=True).stdout.strip(), "1")
    lines, err = collect("3", "0")
    check("collector: 3 samples asked, 3 written", [ln.split()[1] for ln in lines if ln.startswith("@sample")], ["1", "2", "3"])
    d = T.parse("\n".join(lines))
    check("collector: the tool reads its output with no unreadable line", (d["unreadable"], len(d["samples"]), d["end"]), (0, 3, True))
    check("collector: the tool reads the process start time", d["samples"][0]["start"], 40)
    check("collector: the tool reads thread 9", d["samples"][0]["threads"][(9, 41)], ((90, 180, 2, 2, 4096, 4096, 0), "io svc #0"))
    out, code = T.render(d, T.analyze(d))
    check("collector: same time stamp in every sample means no window", out[-1], "overall UNKNOWN reasons=no_window")
    # counters given in another order are still read by name
    tree([(7, "main", 40, "write_bytes: 6\nrchar: 1\nwchar: 2\nsyscr: 3\nsyscw: 4\nread_bytes: 5\ncancelled_write_bytes: 7\n")])
    lines, err = collect("1", "0")
    check("collector: counters are read by name, not by position", lines[4], "t 7 40 1 2 3 4 5 6 7 main")
    for missing in ("rchar", "wchar", "syscr", "syscw", "read_bytes", "write_bytes", "cancelled_write_bytes"):
        io = "".join(ln + "\n" for ln in (IO % (1, 2, 3, 4, 5, 6, 7)).splitlines() if not ln.startswith(missing + ":"))
        tree([(7, "main", 40, IO % (1, 2, 3, 4, 5, 6, 7)), (9, "w", 41, io)])
        lines, err = collect("1", "0")
        check("collector: thread io file without %s gives a gone line" % missing, lines[4:6], ["t 7 40 1 2 3 4 5 6 7 main", "gone 9"])
    tree([(7, "main", 40, IO % (1, 2, 3, 4, 5, 6, 7)), (9, "w", 41, None)])
    lines, err = collect("1", "0")
    check("collector: thread with no io file gives a gone line", lines[5], "gone 9")
    tree([(7, "main", 40, IO % (1, 2, 3, 4, 5, 6, 7))], proc_io=None)
    lines, err = collect("1", "0")
    check("collector: unreadable process io file leaves out the p and q lines",
          [ln.split()[0] for ln in lines], ["@begin", "@container", "@sample", "t", "led", "@container", "@end"])
    out, code = run("\n".join(lines))
    check("collector: the tool then reports no window", out[-1], "overall UNKNOWN reasons=no_window")
finally:
    if os.path.isdir(tmp) and os.path.basename(tmp).startswith("threadio-selftest."):
        shutil.rmtree(tmp)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
