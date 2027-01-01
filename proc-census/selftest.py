#!/usr/bin/env python3
"""Self-test of proc-census. Use: python3 selftest.py     Exit 0 when every check passes.

Parts: (1) figures of fixtures/base.txt worked by hand (fixtures/EXPECTED.md),
(2) whole output against the expected files, (3) one input removed or changed
at a time and the grade each check must then have, (4) the collector run
against a stand-in machine (no real /proc, no docker), including that process
arguments never reach the output, (5) exit codes and the awk recount.
PROC_CENSUS_DIR=<dir> tests the tool files in <dir> (used by mutants.py); the
fixtures always come from this folder.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("PROC_CENSUS_DIR") or HERE
FIX = os.path.join(HERE, "fixtures")


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


pc = load("proccensus", os.path.join(DIR, "proccensus.py"))
hc = load("hostcollect", os.path.join(DIR, "host-collect.py"))
PASS = FAIL = 0
RANK = {"OK": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}   # kept apart from the tool's own table


def t(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("ok   " + label)
    else:
        FAIL += 1
        print("FAIL " + label)


def tool(lines):
    return pc.analyze(pc.parse(lines))


def get(out, first, key, sel=None):
    """Value of key on the output line that starts with `first` (and holds token sel)."""
    for line in out:
        w = line.split()
        if w and w[0] == first and (sel is None or sel in w):
            for tok in w[1:]:
                if tok.startswith(key + "="):
                    return tok[len(key) + 1:]
    return None


def grades(out):
    return {get([l], "check", "name"): get([l], "check", "grade") for l in out if l.startswith("check ")}


with open(os.path.join(FIX, "base.txt")) as fh:
    BASE = fh.read().splitlines()
with open(os.path.join(FIX, "mini.txt")) as fh:
    MINI = fh.read().splitlines()

# ---------------------------------------------------------------- part 1: hand-worked figures
out, verdict = tool(BASE)
HAND = [
    ("window", None, "counters", "4"), ("window", None, "elapsed_s", "180.000"), ("window", None, "polls", "1801"),
    ("window", None, "max_gap_ms", "101"), ("window", None, "late", "0"), ("window", None, "gone", "1"),
    ("procs", None, "seen", "5"), ("procs", None, "pre", "1"), ("procs", None, "started", "4"),
    ("procs", None, "ended", "3"), ("procs", None, "alive_end", "2"), ("procs", None, "unresolved", "0"),
    ("procs", None, "glimpsed", "1"),
    ("proc", "id=1", "cpu_ticks", "3"), ("proc", "id=1", "faults", "10"), ("proc", "id=1", "end", "alive"),
    ("proc", "id=1", "life_hi_ms", "-"), ("proc", "id=1", "majflt", "0"),
    ("proc", "id=2", "cpu_ticks", "3"), ("proc", "id=2", "faults", "1202"), ("proc", "id=2", "majflt", "2"),
    ("proc", "id=2", "life_lo_ms", "30.0"), ("proc", "id=2", "life_hi_ms", "130.0"), ("proc", "id=2", "polls", "1"),
    ("proc", "id=3", "comm", "curl"), ("proc", "id=3", "first", "runc:[2:INIT]"), ("proc", "id=3", "argc", "2"),
    ("proc", "id=3", "cpu_ticks", "5"), ("proc", "id=3", "faults", "1300"),
    ("proc", "id=3", "life_lo_ms", "210.0"), ("proc", "id=3", "life_hi_ms", "310.0"),
    ("proc", "id=4", "prel", "in"), ("proc", "id=4", "pcomm", "cron"), ("proc", "id=4", "life_lo_ms", "450.0"),
    ("proc", "id=4", "life_hi_ms", "550.0"), ("proc", "id=4", "faults", "300"), ("proc", "id=4", "end", "ended"),
    ("proc", "id=5", "end", "alive"), ("proc", "id=5", "cpu_ticks", "1"), ("proc", "id=5", "faults", "150"),
    ("proc", "id=5", "life_lo_ms", "-"), ("proc", "id=5", "pre", "0"),
    ("name", "comm=cron", "n", "1"), ("name", "comm=cron", "pre", "1"), ("name", "comm=cron", "started", "0"),
    ("name", "comm=cron", "per_min", "0.000"), ("name", "comm=cron", "cpu_ticks", "3"), ("name", "comm=cron", "faults", "10"),
    ("name", "comm=curl", "n", "2"), ("name", "comm=curl", "started", "2"), ("name", "comm=curl", "ended", "2"),
    ("name", "comm=curl", "per_min", "0.667"), ("name", "comm=curl", "polls_min", "1"), ("name", "comm=curl", "polls_max", "3"),
    ("name", "comm=curl", "life_lo_min_ms", "30.0"), ("name", "comm=curl", "life_hi_med_ms", "130.0"),
    ("name", "comm=curl", "life_hi_max_ms", "310.0"), ("name", "comm=curl", "cpu_ticks", "8"), ("name", "comm=curl", "faults", "2502"),
    ("name", "comm=sh", "per_min", "0.333"), ("name", "comm=sh", "life_hi_med_ms", "550.0"), ("name", "comm=sh", "polls_min", "5"),
    ("name", "comm=sleep", "ended", "0"), ("name", "comm=sleep", "polls_max", "801"), ("name", "comm=sleep", "faults", "150"),
    ("name", "comm=sleep", "life_hi_max_ms", "-"),
    ("parent", "prel=in", "n", "1"), ("parent", "prel=node", "n", "1"), ("parent", "prel=out", "n", "3"),
    ("parent", "prel=out", "pcomm", "containerd-shim"),
    ("minute", "i=1", "starts", "2"), ("minute", "i=1", "cg_cpu_ms", "3300.000"), ("minute", "i=1", "node_cpu_ms", "3200.000"),
    ("minute", "i=1", "started_cpu_ms", "80.000"), ("minute", "i=1", "rem_cpu_ms", "20.000"), ("minute", "i=1", "cg_faults", "2700"),
    ("minute", "i=1", "node_faults", "151"), ("minute", "i=1", "started_faults", "2502"), ("minute", "i=1", "rem_faults", "47"),
    ("minute", "i=2", "starts", "2"), ("minute", "i=2", "started_cpu_ms", "30.000"), ("minute", "i=2", "rem_cpu_ms", "20.000"),
    ("minute", "i=2", "started_faults", "450"), ("minute", "i=2", "rem_faults", "20"),
    ("minute", "i=3", "starts", "0"), ("minute", "i=3", "rem_cpu_ms", "10.000"), ("minute", "i=3", "rem_faults", "5"),
    ("recon", "what=cpu_ms", "cgroup", "9760.000"), ("recon", "what=cpu_ms", "node", "9600.000"),
    ("recon", "what=cpu_ms", "others", "140.000"), ("recon", "what=cpu_ms", "remainder", "20.000"),
    ("recon", "what=cpu_ms", "remainder_pct", "0.20"),
    ("recon", "what=faults", "cgroup", "3240"), ("recon", "what=faults", "node", "216"), ("recon", "what=faults", "others", "2962"),
    ("recon", "what=faults", "remainder", "62"), ("recon", "what=faults", "remainder_pct", "1.91"),
    ("recon", "what=majfaults", "cgroup", "3"), ("recon", "what=majfaults", "node", "1"),
    ("recon", "what=majfaults", "others", "2"), ("recon", "what=majfaults", "remainder", "0"),
    ("reaped", "who=shim", "cpu_ms", "100.000"), ("reaped", "who=shim", "faults", "2702"),
    ("reaped", "who=node", "cpu_ms", "0.000"), ("reaped", "who=node", "faults", "0"),
    ("reaped", "who=seen", "cpu_ms", "20.000"), ("reaped", "who=seen", "faults", "300"),
    ("cover", None, "out_ended", "2"), ("cover", None, "seen_cpu_ms", "80.000"), ("cover", None, "seen_faults", "2502"),
    ("cover", None, "shim_faults", "2702"), ("cover", None, "faults_pct", "92.60"),
    ("bound", None, "single_poll", "1"), ("bound", None, "smallest_started_faults", "150"), ("bound", None, "quiet_minutes", "1"),
    ("bound", None, "quiet_max_rem_faults", "5"), ("bound", None, "quiet_max_rem_cpu_ms", "10.000"), ("bound", None, "busy_minutes", "2"),
    ("bound", None, "busy_rem_faults_per_start_min", "10.0"), ("bound", None, "busy_rem_faults_per_start_max", "23.5"),
    ("host", None, "forks", "200"), ("host", None, "pids_min", "24"), ("host", None, "pids_max", "25"),
    ("host", None, "peak_first", "40"), ("host", None, "peak_last", "40"), ("host", None, "node_threads_min", "23"),
    ("host", None, "node_threads_max", "24"),
]
for first, sel, key, want in HAND:
    got = get(out, first, key, sel)
    t(got == want, "hand %s%s %s = %s (got %s)" % (first, "[%s]" % sel if sel else "", key, want, got))
t(verdict == "OK", "base verdict OK")
t(all(g == "OK" for g in grades(out).values()) and len(grades(out)) == 8, "base: eight checks, all OK")

# ---------------------------------------------------------------- part 2: whole output
for name, lines in (("base", BASE), ("mini", MINI)):
    with open(os.path.join(FIX, name + ".expected.txt")) as fh:
        want = fh.read().splitlines()
    got = tool(lines)[0]
    t(got == want, "%s.txt output equals %s.expected.txt (%d lines)" % (name, name, len(want)))
mg = grades(tool(MINI)[0])
t(sorted(k for k, v in mg.items() if v == "UNKNOWN") == sorted(
    ["container_unchanged", "polling", "cpu_recon", "fault_recon", "missed_bound", "shim_cover", "pids_peak"]),
  "mini: seven checks UNKNOWN")
t(mg.get("resolved") == "OK" and tool(MINI)[1] == "UNKNOWN", "mini: resolved OK, verdict UNKNOWN")

# ---------------------------------------------------------------- part 3: one change at a time


def drop(pred):
    return lambda L: [l for l in L if not pred(l)]


def edit(pred, old, new, which=None):
    """Replace old by new on the lines that match pred (which: 0 first, -1 last, None all)."""
    def fn(L):
        idx = [i for i, l in enumerate(L) if pred(l)]
        if which is not None:
            idx = [idx[which]]
        L = list(L)
        for i in idx:
            assert old in L[i], (old, L[i])
            L[i] = L[i].replace(old, new)
        return L
    return fn


def add_after(pred, new):
    def fn(L):
        i = [k for k, l in enumerate(L) if pred(l)][-1]
        return L[:i + 1] + [new] + L[i + 1:]
    return fn


def tag(x):
    return lambda l: l.split()[0] == x


def has(*subs):
    return lambda l: all(s in l for s in subs)


ALL_UNKNOWN = {"cpu_recon": "UNKNOWN", "fault_recon": "UNKNOWN", "missed_bound": "UNKNOWN"}
CASES = [
    ("no @polls line", drop(tag("@polls")), {"polling": "UNKNOWN"}),
    ("no '@container after' line", drop(has("@container after")), {"container_unchanged": "UNKNOWN"}),
    ("no @end line", drop(tag("@end")), {"container_unchanged": "UNKNOWN"}),
    ("container before says missing", edit(has("@container before"), "StartedAt=2026-01-01T00:00:00Z RestartCount=0", "missing"),
     {"container_unchanged": "UNKNOWN"}),
    ("no h (shim) lines", drop(tag("h")), {"shim_cover": "UNKNOWN"}),
    ("last h line missing", lambda L: [("h t_ns=1 missing" if l.startswith("h t_ns=118") else l) for l in L], {"shim_cover": "UNKNOWN"}),
    ("no n (node) lines", drop(tag("n")), ALL_UNKNOWN),
    ("second n line missing", lambda L: [("n t_ns=1 missing" if l.startswith("n t_ns=106") else l) for l in L], {"missed_bound": "UNKNOWN"}),
    ("first n line missing", lambda L: [("n t_ns=1 missing" if l.startswith("n t_ns=100") else l) for l in L], ALL_UNKNOWN),
    ("first pgfault is -", edit(tag("c"), "pgfault=100000", "pgfault=-", 0), {"fault_recon": "UNKNOWN", "missed_bound": "UNKNOWN"}),
    ("first usage_usec is -", edit(tag("c"), "usage_usec=5000000", "usage_usec=-", 0), {"cpu_recon": "UNKNOWN", "missed_bound": "UNKNOWN"}),
    ("last pids.peak is -", edit(tag("c"), "peak=40", "peak=-", -1), {"pids_peak": "UNKNOWN"}),
    ("first pids.peak is -", edit(tag("c"), "peak=40", "peak=-", 0), {"pids_peak": "UNKNOWN"}),
    ("no hz in @begin", edit(tag("@begin"), "hz=100 ", ""), {"cpu_recon": "UNKNOWN", "missed_bound": "UNKNOWN"}),
    ("one counter sample only", lambda L: [l for l in L if not (l[:1] in "cnh" and not l.split()[1].startswith("t_ns=100"))],
     dict(ALL_UNKNOWN, shim_cover="UNKNOWN", pids_peak="UNKNOWN")),
    ("end line of process 5 missing", drop(has("= t_ns", "id=5")), dict(ALL_UNKNOWN, resolved="FAIL")),
    ("end line of process 2 lacks utime", edit(has("- t_ns", "id=2"), "utime=2 ", ""), {"cpu_recon": "UNKNOWN", "missed_bound": "UNKNOWN"}),
    ("end line of process 2 lacks minflt", edit(has("- t_ns", "id=2"), "minflt=1200 ", ""),
     {"fault_recon": "UNKNOWN", "missed_bound": "UNKNOWN", "shim_cover": "UNKNOWN"}),
    ("no interval without a start", edit(has("+ t_ns", "id=5"), "t_ns=1100000000000", "t_ns=1180000000500"), {"missed_bound": "UNKNOWN"}),
    ("no process started", lambda L: [l for l in L if not (l[0] in "+-=x" and "id=1 " not in l)],
     {"missed_bound": "UNKNOWN", "fault_recon": "WARN"}),
    ("RestartCount changed", edit(has("@container after"), "RestartCount=0", "RestartCount=1"), {"container_unchanged": "FAIL"}),
    ("StartedAt changed", edit(has("@container after"), "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"), {"container_unchanged": "FAIL"}),
    ("one late poll", edit(tag("@polls"), "late=0", "late=1"), {"polling": "WARN"}),
    ("two failed reads", edit(tag("@polls"), "read_errors=0", "read_errors=2"), {"polling": "WARN"}),
    ("second end line for process 2", add_after(has("- t_ns", "id=2"), "- t_ns=1010200000000 id=2 polls=1 minflt=1200 cminflt=0 majflt=2 cmajflt=0 utime=2 stime=1 cutime=0 cstime=0 read_ns=1010000000000"),
     {"resolved": "FAIL"}),
    ("end line for a process never seen", add_after(has("- t_ns", "id=2"), "- t_ns=1010200000000 id=9 polls=1 minflt=1 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0 read_ns=1010000000000"),
     {"resolved": "FAIL"}),
    ("process id used twice", add_after(has("+ t_ns", "id=2"), "+ t_ns=1010000000001 id=2 pid=901 comm=curl pcomm=x prel=out argc=1 start=1 up=2 pre=0 minflt=1 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0"),
     {"resolved": "FAIL"}),
    ("pids.peak rose", edit(tag("c"), "peak=40", "peak=41", -1), {"pids_peak": "WARN"}),
    ("cpu remainder +4.98 %", edit(tag("c"), "usage_usec=14760000", "usage_usec=15250000", -1), {}),
    ("cpu remainder +5.07 %", edit(tag("c"), "usage_usec=14760000", "usage_usec=15260000", -1), {"cpu_recon": "WARN"}),
    ("cpu remainder -4.96 %", edit(tag("c"), "usage_usec=14760000", "usage_usec=14280000", -1), {}),
    ("cpu remainder -5.07 %", edit(tag("c"), "usage_usec=14760000", "usage_usec=14270000", -1), {"cpu_recon": "WARN"}),
    ("fault remainder +4.99 %", edit(tag("c"), "pgfault=103240", "pgfault=103345", -1), {}),
    ("fault remainder +5.02 %", edit(tag("c"), "pgfault=103240", "pgfault=103346", -1), {"fault_recon": "WARN"}),
    ("fault remainder -4.99 %", edit(tag("c"), "pgfault=103240", "pgfault=103027", -1), {}),
    ("fault remainder -5.02 %", edit(tag("c"), "pgfault=103240", "pgfault=103026", -1), {"fault_recon": "WARN"}),
    ("quiet interval remainder 149 < smallest 150", edit(tag("c"), "pgfault=103240", "pgfault=103384", -1), {"fault_recon": "WARN"}),
    ("quiet interval remainder 150 = smallest 150", edit(tag("c"), "pgfault=103240", "pgfault=103385", -1),
     {"fault_recon": "WARN", "missed_bound": "WARN"}),
    ("shim collected 2502 = seen 2502", edit(tag("h"), "cminflt=72700", "cminflt=72500", -1), {}),
    ("shim collected 2501 < seen 2502", edit(tag("h"), "cminflt=72700", "cminflt=72499", -1), {"shim_cover": "WARN"}),
]
for label, fn, change in CASES:
    o, v = tool(fn(BASE))
    want = {k: "OK" for k in grades(out)}
    want.update(change)
    got = grades(o)
    t(got == want, "case '%s': %s" % (label, ", ".join("%s=%s" % kv for kv in sorted(change.items())) or "all OK")
      + ("" if got == want else "  GOT " + str({k: g for k, g in got.items() if want.get(k) != g})))
    worst = max(want.values(), key=lambda g: RANK[g])
    t(v == worst, "case '%s': verdict %s" % (label, worst))

o = tool(edit(has("= t_ns", "id=1"), "= t_ns", "- t_ns")(BASE))[0]
t(get(o, "proc", "life_hi_ms", "id=1") == "-" and get(o, "proc", "end", "id=1") == "ended" and get(o, "name", "life_hi_max_ms", "comm=cron") == "-",
  "a process that was there before the window has no lifetime even when it ends")
o = tool(drop(has("= t_ns", "id=5"))(BASE))[0]
t(get(o, "procs", "alive_end") == "1" and get(o, "procs", "unresolved") == "1" and get(o, "proc", "end", "id=5") == "open",
  "a process without an end line is unresolved, not alive")
o = tool(add_after(has("h t_ns=118"), "h t_ns=1240000000200 minflt=530 cminflt=72700 majflt=5 cmajflt=9 utime=53 stime=63 cutime=906 cstime=404 threads=12 comm=containerd-shim")(
    add_after(has("h t_ns=118"), "n t_ns=1240000000100 minflt=2235 cminflt=10 majflt=21 cmajflt=1 utime=2010 stime=770 cutime=3 cstime=1 threads=23 comm=postfiatd")(
        add_after(has("h t_ns=118"), "c t_ns=1240000000000 pids=24 peak=40 usage_usec=17990000 user_usec=1 system_usec=2 pgfault=103290 pgmajfault=53 forks=9300")(BASE))))[0]
t(get(o, "minute", "rem_faults", "i=4") == "30" and get(o, "minute", "rem_cpu_ms", "i=4") == "30.000", "a fourth interval: remainders 30 faults and 30 ms")
t(get(o, "bound", "quiet_minutes") == "2" and get(o, "bound", "quiet_max_rem_faults") == "30" and get(o, "bound", "quiet_max_rem_cpu_ms") == "30.000",
  "of two intervals without a start the larger remainder is reported (30, not 5)")
t(get(o, "window", "elapsed_s") == "240.000" and get(o, "recon", "cgroup", "what=cpu_ms") == "12990.000", "and the window is the first to the last counter line")

# where a start is counted
o = tool(edit(has("+ t_ns", "id=4"), "t_ns=1070000000000", "t_ns=1060000000000")(BASE))[0]
t(get(o, "minute", "starts", "i=2") == "2" and get(o, "minute", "starts", "i=1") == "2", "a start at the instant of a counter line belongs to the interval that begins there")
o = tool(edit(has("+ t_ns", "id=4"), "t_ns=1070000000000", "t_ns=1059999999999")(BASE))[0]
t(get(o, "minute", "starts", "i=1") == "3" and get(o, "minute", "starts", "i=2") == "1", "a start 1 ns before a counter line belongs to the interval before")
o = tool(edit(has("+ t_ns", "id=5"), "t_ns=1100000000000", "t_ns=1180000000500")(BASE))[0]
t(get(o, "minute", "starts", "i=3") == "1" and get(o, "minute", "started_faults", "i=3") == "150", "a start after the last counter line belongs to the last interval")
o = tool(add_after(has("- t_ns", "id=4"), "+ t_ns=1075000000000 id=6 pid=940 comm=curl pcomm=containerd-shim prel=out argc=9 start=507499 up=507500 pre=0 minflt=1 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0")(BASE)
         + ["- t_ns=1075200000000 id=6 polls=2 minflt=1100 cminflt=5 majflt=1 cmajflt=0 utime=1 stime=0 cutime=1 cstime=0 read_ns=1075100000000"])[0]
t(get(o, "name", "life_hi_med_ms", "comm=curl") == "210.0", "median of three lifetimes 130, 210, 310 is 210")
t(get(o, "name", "life_lo_min_ms", "comm=curl") == "30.0" and get(o, "proc", "life_lo_ms", "id=6") == "110.0", "lower bound of the added process 10 + 100 ms")
t(get(o, "reaped", "faults", "who=seen") == "305" and get(o, "reaped", "cpu_ms", "who=seen") == "30.000", "children counters of a started process are added")
t(get(o, "cover", "out_ended") == "3" and get(o, "cover", "seen_faults") == "3603", "the added outside-started process is in the cover line")
t(get(o, "recon", "others", "what=majfaults") == "3", "its major fault is in the major fault line")
t(get(o, "minute", "started_faults", "i=2") == "1551" and get(o, "bound", "single_poll") == "1", "and its faults in interval 2")

# ---------------------------------------------------------------- part 4: the collector on a stand-in machine
ST = "%d (%s) S %d 1 1 0 -1 4194560 %d %d %d %d %d %d %d %d 20 0 %d 0 %d 1000 200\n"


class Fake:
    """A machine whose files depend on the time T (seconds). sleep() moves T."""

    def __init__(self, **o):
        self.T = 0.0
        self.o = o
        # pid, from, to, ppid, start tick, names [(from T, comm)], cmdline
        self.procs = [
            (30, 0.0, 99.0, 100, 996, [(0.0, "cron")], "cron\0-f\0"),
            (200, 0.5, 1.0, 50, 5000, [(0.0, "runc:[2:INIT]"), (0.25, "curl")], "curl\0-H\0Authorization: SECRET-TOKEN\0"),
            (201, 1.5, 1.75, 30, 6000, [(0.0, "my prog) x")], "sh\0-c\0echo PASSWORD=hunter2\0"),
            (200, 2.5, 3.0, 50, 7000, [(0.0, "curl")], "curl\0"),
            (400, 3.5, 99.0, 999, 8000, [(0.0, "sleep")], "sleep\0infinity\0"),
        ]
        if o.get("twin"):   # another pid with the same start tick, whose name changes once
            self.procs.append((401, 3.5, 99.0, 999, 8000, [(0.0, "a"), (0.25, "b")], "b\0"))

    def mono(self):
        return self.T

    def sleep(self, s):
        self.T += s * (self.o.get("slow", 1) if self.T < self.o.get("slow_until", 1e9) else 1)

    def now_ns(self):
        return 10 ** 18 + int(self.T * 1e9)

    def hz(self):
        return 100

    def kernel(self):
        return "test"

    def node_pid(self):
        return self.o.get("node", "100")

    def state(self):
        return "StartedAt=S RestartCount=0"

    def live(self):
        return [p for p in self.procs if p[1] <= self.T < p[2]]

    def read(self, path):
        T = self.T
        if path == "/proc/100/cgroup":
            return None if self.o.get("nocg") else "0::/cg\n12:pids:/old\n"
        if path.startswith("/sys/fs/cgroup/cg/"):
            name = path.rsplit("/", 1)[1]
            if name == "cgroup.procs":
                if T in self.o.get("procs_err", ()):
                    return None
                ghost = ["300"] if 2.0 <= T < 2.25 else []
                return "\n".join(["100"] + [str(p[0]) for p in self.live()] + ghost) + "\n"
            if name == "pids.current":
                return "24\n"
            if name == "pids.peak":
                return None if self.o.get("nopeak") else "40\n"
            if name == "cpu.stat":
                return "usage_usec %d\nuser_usec 1\nsystem_usec 2\nnr_periods 0\n" % (1000000 + int(T * 500000))
            if name == "memory.stat":
                return "anon 5\npgfault %d\npgmajfault 7\npgfault_extra 9\n" % (9000 + int(T * 100))
            return None
        if path == "/proc/stat":
            return "cpu 1 2 3\nprocesses %d\nprocs_running 1\n" % (700 + int(T * 4))
        if path == "/proc/uptime":
            return "%.2f 1.00\n" % (50 + T)
        parts = path.split("/")
        if len(parts) == 4 and parts[1] == "proc" and parts[2].isdigit():
            pid, what = int(parts[2]), parts[3]
            if pid == 100:
                if what == "stat":
                    if T in self.o.get("node_err", ()):
                        return None
                    return ST % (100, "postfiatd", 50, 2000 + int(T * 8), 10, 20, 1, 1000 + int(T * 40), 500 + int(T * 8), 3, 1, 23, 900)
                return "postfiatd\n" if what == "comm" else None
            if pid == 50:
                if what == "stat":
                    return ST % (50, "containerd-shim", 1, 500, 70000 + int(T * 1000), 5, 7, 50, 60, 900 + int(T * 4), 400, 12, 800)
                return "containerd-shim\n" if what == "comm" else None
            for p in self.live():
                if p[0] == pid:
                    age = T - p[1]
                    comm = [c for (since, c) in p[5] if age >= since][-1]
                    if what == "stat":
                        return ST % (pid, comm, p[3], 100 + int(age * 400), 1, 2, 0, int(age * 8), int(age * 4), 0, 0, 1, p[4])
                    if what == "comm":
                        return comm + "\n"
                    if what == "cmdline":
                        return p[6]
        return None


def collect(duration=4, poll=0.25, every=1, **o):
    lines = []
    hc.run(Fake(**o), lines.append, duration, poll, every)
    return lines


def ns(T):
    return 10 ** 18 + int(T * 1e9)


L = collect()
text = "\n".join(L)
t(L[0] == "@begin collector=1 kernel=test hz=100 poll_ms=250 duration_s=4 every_s=1", "collector: begin line")
t(L[1] == "@container before StartedAt=S RestartCount=0" and L[-2] == "@container after StartedAt=S RestartCount=0" and L[-1] == "@end",
  "collector: container lines and end line")
for tg, want in (("c", 5), ("n", 5), ("h", 5), ("+", 5), ("-", 3), ("=", 2), ("x", 1), ("g", 1)):
    n = len([l for l in L if l.split()[0] == tg])
    t(n == want, "collector: %d '%s' lines (got %d)" % (want, tg, n))
for word in ("SECRET", "Authorization", "PASSWORD", "hunter2", "infinity", "echo", "-H"):
    t(word not in text, "collector: the argument text '%s' is not in the output" % word)
t("/cg" not in text and "docker" not in text, "collector: the cgroup path is not in the output")
plus = [l for l in L if l.startswith("+ ")]
t(plus[0] == "+ t_ns=%d id=1 pid=30 comm=cron pcomm=postfiatd prel=node argc=2 start=996 up=5000 pre=1 minflt=100 cminflt=1 majflt=2 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0" % ns(0),
  "collector: a process there at the first poll has pre=1, its parent relation and its counters")
t(plus[1] == "+ t_ns=%d id=2 pid=200 comm=runc:[2:INIT] pcomm=containerd-shim prel=out argc=3 start=5000 up=5050 pre=0 minflt=100 cminflt=1 majflt=2 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0" % ns(0.5),
  "collector: first line of a command started from outside (3 arguments counted, none printed)")
t("x t_ns=%d id=2 comm=curl argc=3" % ns(0.75) in L, "collector: a changed command name gives an x line")
t("- t_ns=%d id=2 polls=2 minflt=200 cminflt=1 majflt=2 cmajflt=0 utime=2 stime=1 cutime=0 cstime=0 read_ns=%d" % (ns(1.0), ns(0.75)) in L,
  "collector: end line has the poll that missed it, the last counters read and when they were read")
t(plus[2].split()[4:8] == ["comm=my?prog??x", "pcomm=cron", "prel=in", "argc=3"], "collector: odd characters in a name become ?, parent in the cgroup gives prel=in")
t("- t_ns=%d id=3 polls=1 " % ns(1.75) in text, "collector: a process seen in one poll only has polls=1")
t(plus[3].split()[2:4] == ["id=4", "pid=200"] and "start=7000" in plus[3], "collector: a reused pid with another start time is a new process")
t("g t_ns=%d pid=300" % ns(2.0) in L, "collector: a pid listed whose stat cannot be read gives a g line")
t(plus[4].split()[4:7] == ["comm=sleep", "pcomm=?", "prel=out"], "collector: unreadable parent name is ?")
eq = [l for l in L if l.startswith("= ")]
t(eq[0].startswith("= t_ns=%d id=1 polls=17 " % ns(4.0)) and eq[1].startswith("= t_ns=%d id=5 polls=3 minflt=300 " % ns(4.0)),
  "collector: processes alive at the end get = lines with their poll counts")
t("@polls n=17 max_gap_ms=250 late=0 gone=1 read_errors=0" in L, "collector: polls line (17 polls in 4 s at 0.25 s)")
cl = [l for l in L if l.startswith("c ")]
t(cl[0] == "c t_ns=%d pids=24 peak=40 usage_usec=1000000 user_usec=1 system_usec=2 pgfault=9000 pgmajfault=7 forks=700" % ns(0), "collector: first counter line")
t(cl[4] == "c t_ns=%d pids=24 peak=40 usage_usec=3000000 user_usec=1 system_usec=2 pgfault=9400 pgmajfault=7 forks=716" % ns(4.0), "collector: last counter line")
t([l for l in L if l.startswith("n ")][4] == "n t_ns=%d minflt=2032 cminflt=10 majflt=20 cmajflt=1 utime=1160 stime=532 cutime=3 cstime=1 threads=23 comm=postfiatd" % ns(4.0),
  "collector: node line")
t([l for l in L if l.startswith("h ")][4] == "h t_ns=%d minflt=500 cminflt=74000 majflt=5 cmajflt=7 utime=50 stime=60 cutime=916 cstime=400 threads=12 comm=containerd-shim" % ns(4.0),
  "collector: shim line (the node's parent)")
o, v = tool(L)
g = grades(o)
t(g["container_unchanged"] == "OK" and g["polling"] == "OK" and g["resolved"] == "OK" and g["pids_peak"] == "OK", "collector output read by the tool: four checks OK")
t(get(o, "procs", "seen") == "5" and get(o, "procs", "started") == "4" and get(o, "procs", "ended") == "3" and get(o, "procs", "glimpsed") == "1",
  "collector output read by the tool: 5 seen, 4 started, 3 ended, 1 glimpsed")
t(get(o, "recon", "cgroup", "what=cpu_ms") == "2000.000" and get(o, "recon", "node", "what=cpu_ms") == "1920.000", "collector output read by the tool: cgroup 2000 ms, node 192 ticks")
t(get(o, "proc", "life_lo_ms", "id=2") == "750.0" and get(o, "proc", "life_hi_ms", "id=2") == "1000.0", "collector output read by the tool: lifetime bounds 750 and 1000 ms")
L2 = collect(nopeak=True)
t(all("peak=- " in l for l in L2 if l.startswith("c ")) and grades(tool(L2)[0])["pids_peak"] == "UNKNOWN", "collector: unreadable pids.peak prints - and the check is UNKNOWN")
L2 = collect(node_err=(4.0,))
t("n t_ns=%d missing" % ns(4.0) in L2 and grades(tool(L2)[0])["cpu_recon"] == "UNKNOWN", "collector: unreadable node stat prints missing and the CPU check is UNKNOWN")
L2 = collect(procs_err=(1.0, 2.0))
t("@polls n=17 max_gap_ms=250 late=0 gone=0 read_errors=2" in L2 and grades(tool(L2)[0])["polling"] == "WARN", "collector: two failed reads of cgroup.procs are counted and the check is WARN")
t("- t_ns=%d id=2 polls=2 " % ns(1.25) in "\n".join(L2), "collector: after a failed read the end is reported at the next good poll")
L2 = collect(slow=3)
t("@polls n=7 max_gap_ms=750 late=6 gone=0 read_errors=0" in L2 and grades(tool(L2)[0])["polling"] == "WARN",
  "collector: slow polls are counted as late (7 polls, six gaps of 750 ms, each over twice 250 ms)")
L2 = collect(slow=2)
t("@polls n=9 max_gap_ms=500 late=0 gone=1 read_errors=0" in L2, "collector: a gap of exactly twice the interval is not late")
L2 = collect(slow=3, slow_until=1.0)
t("@polls n=13 max_gap_ms=750 late=2 gone=1 read_errors=0" in L2, "collector: the largest gap is kept, not the last (two slow polls, then normal ones)")
L2 = collect(every=3)
t(len([l for l in L2 if l.startswith("c ")]) == 3 and [l for l in L2 if l.startswith("c ")][2].startswith("c t_ns=%d " % ns(4.0)),
  "collector: counter lines at 0 s, 3 s and at the end (4 s) when the run is not a multiple of the counter interval")
L2 = collect(twin=True)
t(len([l for l in L2 if l.startswith("+ ")]) == 6 and len([l for l in L2 if l.startswith("= ")]) == 3,
  "collector: two pids with the same start tick are two processes")
t(len([l for l in L2 if l.startswith("x ") and "id=6" in l]) == 1 and "x t_ns=%d id=6 comm=b argc=1" % ns(3.75) in L2,
  "collector: one x line per change of name, not one per poll after it")
L2 = collect(nocg=True)
t(L2 == ["@begin collector=1 kernel=test hz=100 poll_ms=250 duration_s=4 every_s=1", "@container before StartedAt=S RestartCount=0",
         "@error no node process or no cgroup v2 path", "@end"], "collector: no cgroup path gives an error line and stops")
t(tool(L2)[1] == "UNKNOWN", "collector: that output is graded UNKNOWN")
L2 = collect(node="")
t("@error no node process or no cgroup v2 path" in L2, "collector: no node pid gives the error line")
t(hc.clean("a b\tc=d;e") == "a?b?c?d?e" and hc.clean("") == "?" and hc.clean("kworker/0:1-ev") == "kworker/0:1-ev", "collector: clean()")
t(hc.stat_fields("1 (a) b) S 2 " + "0 " * 30)[0] == "a) b" and hc.stat_fields("1 (a) S 2 3") is None and hc.stat_fields(None) is None,
  "collector: stat_fields() takes the name up to the last ) and refuses a short line")

# ---------------------------------------------------------------- part 5: exit codes and the awk recount


def rc(*args):
    return subprocess.run(list(args), capture_output=True, text=True, timeout=120)


r = rc(sys.executable, os.path.join(DIR, "proccensus.py"), os.path.join(FIX, "base.txt"))
t(r.returncode == 0 and r.stdout.splitlines() == out, "exit 0 on base.txt and the same output as in part 1")
t(rc(sys.executable, os.path.join(DIR, "proccensus.py"), os.path.join(FIX, "mini.txt")).returncode == 2, "exit 2 on mini.txt (UNKNOWN)")
t(rc(sys.executable, os.path.join(DIR, "proccensus.py"), os.path.join(FIX, "nothing.txt")).returncode == 3, "exit 3 on a file that is not there")
t(rc(sys.executable, os.path.join(DIR, "proccensus.py")).returncode == 3, "exit 3 without an argument")
r = rc("bash", os.path.join(DIR, "compare.sh"), os.path.join(FIX, "base.txt"))
last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
t(r.returncode == 0 and last == "figures=62 mismatches=0", "compare.sh on base.txt: 62 figures, no mismatch (got '%s')" % last)
with open(os.path.join(FIX, "awk.expected.txt")) as fh:
    want = fh.read()
r = rc("awk", "-f", os.path.join(DIR, "recount.awk"), os.path.join(FIX, "base.txt"))
t(r.stdout == want, "recount.awk on base.txt equals fixtures/awk.expected.txt")

import re
with open(os.path.join(HERE, "NOTE.md")) as fh:
    cited = set(re.findall(r"`([a-z/_.-]+\.[ch]:[0-9]+)`", fh.read()))
with open(os.path.join(HERE, "refs.tsv")) as fh:
    rows = set("%s:%s" % (p[2], p[3]) for p in (l.rstrip("\n").split("\t") for l in fh) if len(p) == 5 and not p[0].startswith("#"))
t(len(cited) >= 50 and cited <= rows, "every path:line cited in NOTE.md (%d) is a row of refs.tsv (%d rows); not found: %s"
  % (len(cited), len(rows), sorted(cited - rows) or "none"))

print("selftest: %d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
