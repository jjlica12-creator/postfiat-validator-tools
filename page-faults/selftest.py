#!/usr/bin/env python3
"""Self-test for the page-faults tools. One line per check with the expected
value. Needs python3, bash and awk; no validator. Exit 0 when every check passes.
Parts: A fixtures against the hand-worked expected output (fixtures/EXPECTED.md),
B edited fixtures for every grade and limit, C the awk recount, D the collector
on a made-up /proc and cgroup tree.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pagefaults  # noqa: E402

N = [0, 0]


def check(name, got, want):
    N[0] += 1
    if got == want:
        N[1] += 1
        print("ok   %s = %s" % (name, want))
    else:
        print("FAIL %s got=%s want=%s" % (name, got, want))


def read(*p):
    with open(os.path.join(HERE, *p), encoding="utf-8") as f:
        return f.read()


def run(text):
    try:
        out, v = pagefaults.analyze(pagefaults.parse(text))
        return out, v
    except Exception as e:  # a broken tool must show as failed checks, not stop the run
        return ["exception %s" % type(e).__name__], "exception"


def sub(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old))
    return text.replace(old, new)


def field(out, prefix, key):
    """Value of key= on the first output line that starts with prefix."""
    for line in out:
        if line.startswith(prefix + " ") or line == prefix:
            for w in line.split()[1:]:
                if w.startswith(key + "="):
                    return w[len(key) + 1:]
            return "<no %s>" % key
    return "<no line>"


def grade(out, name):
    return field(out, "check " + name, "grade")


def value(out, name):
    return field(out, "check " + name, "value")


# ---- A. fixtures against the hand-worked expected output -------------------
for fx, want_exit in (("base", 1), ("mini", 0)):
    out, v = run(read("fixtures", fx + ".txt"))
    got = ["pagefaults.py %s" % pagefaults.VERSION] + out
    exp = read("fixtures", fx + ".expected.txt").splitlines()
    check("A %s lines" % fx, len(got), len(exp))
    for n, want in enumerate(exp):
        have = got[n] if n < len(got) else ""
        hw, ww = have.split(), want.split()
        check("A %s line %d words" % (fx, n + 1), len(hw), len(ww))
        for m, w in enumerate(ww):
            check("A %s line %d %s" % (fx, n + 1, w.split("=")[0] if "=" in w else "word%d" % m),
                  hw[m] if m < len(hw) else "", w)
    check("A %s exit code" % fx, pagefaults.EXIT.get(v, -1), want_exit)
    p = subprocess.run([sys.executable, os.path.join(HERE, "pagefaults.py"), os.path.join(HERE, "fixtures", fx + ".txt")],
                       capture_output=True, text=True)
    check("A %s command line: exit" % fx, p.returncode, want_exit)
    check("A %s command line: output is the expected file" % fx, p.stdout, read("fixtures", fx + ".expected.txt"))
p = subprocess.run([sys.executable, os.path.join(HERE, "pagefaults.py")], capture_output=True, text=True)
check("A command line without a file: exit", p.returncode, 3)
check("A command line without a file: no output", p.stdout, "")

# ---- B. edited fixtures ------------------------------------------------------
M, B = read("fixtures", "mini.txt"), read("fixtures", "base.txt")
CG2 = "cg pgfault=3033 pgmajfault=28 workingset_refault_anon=7 workingset_refault_file=33 pswpin=7 thp_fault_alloc=0"
VM2 = "vm pgfault=50100 pgmajfault=95 workingset_refault_anon=9 workingset_refault_file=80 pswpin=9 thp_fault_alloc=0"

# input problems
for label, text, val in (
        ("no @end", sub(M, "@end\n", ""), "begin=yes end=no bad_lines=0 samples=2"),
        ("no @begin", "\n".join(M.splitlines()[1:]), "begin=no end=yes bad_lines=0 samples=2"),
        ("unknown line", sub(M, "led 500\n", "led 500\nxyz 1\n"), "begin=yes end=yes bad_lines=1 samples=2"),
        ("bad number", sub(M, "p 830 23 2 50", "p 830 x 2 50"), "begin=yes end=yes bad_lines=1 samples=2"),
        ("thread twice", sub(M, "t 6 55 270 10 JobQueue\n", "t 6 55 270 10 JobQueue\nt 6 55 271 10 JobQueue\n"), "begin=yes end=yes bad_lines=1 samples=2"),
        ("thread without name", sub(M, "t 6 55 270 10 JobQueue", "t 6 55 270 10"), "begin=yes end=yes bad_lines=1 samples=2"),
        ("line before first sample", sub(M, "@sample 1 ", "led 1\n@sample 1 "), "begin=yes end=yes bad_lines=1 samples=2"),
        ("one sample", M.split("@sample 2")[0] + "@container after StartedAt=test RestartCount=0\n@end\n", "begin=yes end=yes bad_lines=0 samples=1"),
        ("sample without q", sub(M, "q 830 23 2 2030250000000\n", ""), "begin=yes end=yes bad_lines=0 samples=2"),
        ("sample without p", sub(M, "p 830 23 2 50\n", ""), "begin=yes end=yes bad_lines=0 samples=2"),
        ("sample without threads", sub(sub(M, "t 5 50 510 13 postfiatd\n", ""), "t 6 55 270 10 JobQueue\n", ""), "begin=yes end=yes bad_lines=0 samples=2"),
        ("empty file", "", "begin=no end=no bad_lines=0 samples=0")):
    out, v = run(text)
    check("B input %s: grade" % label, grade(out, "input"), "UNKNOWN")
    check("B input %s: value" % label, " ".join(
        w for w in " ".join(out).split("check input ")[-1].split(" limit=")[0].split()).replace("value=", ""), val)
    check("B input %s: verdict" % label, v, "UNKNOWN")
    check("B input %s: lines" % label, len(out), 3)
out, v = run(M + "\n\n")
check("B blank lines are skipped", v, "OK")

# container and process identity
for label, text in (
        ("restart count", sub(M, "@container after StartedAt=test RestartCount=0", "@container after StartedAt=test RestartCount=1")),
        ("start time", sub(M, "@container after StartedAt=test", "@container after StartedAt=later")),
        ("no after line", sub(M, "@container after StartedAt=test RestartCount=0\n", "")),
        ("no before line", sub(M, "@container before StartedAt=test RestartCount=0\n", "")),
        ("process start changes", sub(M, "p 830 23 2 50", "p 830 23 2 51"))):
    out, v = run(text)
    check("B container %s: grade" % label, grade(out, "container_unchanged"), "UNKNOWN")
    check("B container %s: value" % label, value(out, "container_unchanged"), "no")
    check("B container %s: verdict" % label, v, "UNKNOWN")
    check("B container %s: other checks still run" % label, grade(out, "major_rate"), "OK")

# counters that fall
for label, text in (
        ("thread min", sub(M, "t 5 50 510 13", "t 5 50 499 13")),
        ("thread maj", sub(M, "t 5 50 510 13", "t 5 50 510 11")),
        ("process min", sub(sub(M, "p 830 23 2 50", "p 799 23 2 50"), "q 830 23 2 2030250000000", "q 799 23 2 2030250000000")),
        ("process maj", sub(sub(M, "p 830 23 2 50", "p 830 19 2 50"), "q 830 23 2 2030250000000", "q 830 19 2 2030250000000")),
        ("q below p", sub(M, "p 830 23 2 50", "p 831 23 2 50")),
        ("cgroup pgfault", sub(M, CG2, CG2.replace("pgfault=3033", "pgfault=2999"))),
        ("cgroup pswpin", sub(M, CG2, CG2.replace("pswpin=7", "pswpin=6"))),
        ("host pgmajfault", sub(M, VM2, VM2.replace("pgmajfault=95", "pgmajfault=89"))),
        ("host thp", sub(M, VM2.replace("thp_fault_alloc=0", "thp_fault_alloc=0"), VM2.replace("thp_fault_alloc=0", "thp_fault_alloc=-1")))):
    out, v = run(text)
    check("B falling %s: grade" % label, grade(out, "counters_monotonic"), "UNKNOWN")
    check("B falling %s: value" % label, value(out, "counters_monotonic"), "no")
    check("B falling %s: verdict" % label, v, "UNKNOWN")
out, v = run(sub(B, "t 14 90 130 3 SHAMapStore", "t 14 90 99 3 SHAMapStore"))
check("B falling in a middle sample: grade", grade(out, "counters_monotonic"), "UNKNOWN")
out, v = run(sub(B, "cg pgfault=90800", "cg pgfault=89999"))
check("B cgroup falls in a middle sample: grade", grade(out, "counters_monotonic"), "UNKNOWN")
check("B cgroup falls in a middle sample: interval", field(out, "interval i=2", "cgroup_pgfault"), "-1")

# gone lines
out, v = run(sub(M, "t 6 55 270 10 JobQueue\n", "t 6 55 270 10 JobQueue\ngone 9\n"))
check("B gone line: lifecycle", field(out, "lifecycle", "gone_lines"), "1")
check("B gone line: min grade", grade(out, "thread_process_min"), "UNKNOWN")
check("B gone line: maj grade", grade(out, "thread_process_maj"), "UNKNOWN")
check("B gone line: value", value(out, "thread_process_min"), "gone_lines")
check("B gone line: verdict", v, "UNKNOWN")
check("B gone line: bad lines", grade(out, "input"), "OK")

# R1: exited-thread counter
out, v = run(sub(sub(B, "p 5790 322 5 77", "p 5745 322 5 77"), "q 5794 322 5 1120500000000", "q 5749 322 5 1120500000000"))
check("B R1 growth 180 under seen exits 190: grade", grade(out, "thread_process_min"), "WATCH")
check("B R1 growth 180: growth_max", field(out, "exited_min", "growth_max"), "180")
check("B R1 growth 180: maj still OK", grade(out, "thread_process_maj"), "OK")
check("B R1 growth 180: verdict", v, "WATCH")
out, v = run(sub(sub(B, "p 5790 322 5 77", "p 5755 322 5 77"), "q 5794 322 5 1120500000000", "q 5759 322 5 1120500000000"))
check("B R1 growth exactly 190: grade", grade(out, "thread_process_min"), "OK")
check("B R1 growth exactly 190: growth_max", field(out, "exited_min", "growth_max"), "190")
out, v = run(sub(sub(B, "p 5790 322 5 77", "p 5790 316 5 77"), "q 5794 322 5 1120500000000", "q 5794 316 5 1120500000000"))
check("B R1 maj growth 0..3 under seen exits 4: grade", grade(out, "thread_process_maj"), "WATCH")
check("B R1 maj growth: counters_monotonic", grade(out, "counters_monotonic"), "OK")
out, v = run(sub(M, "t 5 50 510 13 postfiatd", "t 5 50 570 13 postfiatd"))
check("B R1 threads above the process: grade", grade(out, "thread_process_min"), "WATCH")
check("B R1 threads above the process: last_hi", field(out, "exited_min", "last_hi"), "-10")
check("B R1 threads above the process: value", value(out, "thread_process_min"), "50..-10")
out, v = run(sub(sub(B, "p 5400 310 6 77", "p 5300 310 6 77"), "q 5400 310 6 1060500000000", "q 5300 310 6 1060500000000"))
check("B R1 exited counter falls in the middle sample (20 after 100..110): grade", grade(out, "thread_process_min"), "WATCH")
out, v = run(sub(sub(B, "p 5400 310 6 77", "p 5380 310 6 77"), "q 5400 310 6 1060500000000", "q 5390 310 6 1060500000000"))
check("B R1 middle sample 100..110 overlaps first 100..110: grade", grade(out, "thread_process_min"), "OK")
out, v = run(sub(sub(B, "p 5400 310 6 77", "p 5370 310 6 77"), "q 5400 310 6 1060500000000", "q 5379 310 6 1060500000000"))
check("B R1 middle sample hi 99 below first lo 100: grade", grade(out, "thread_process_min"), "WATCH")
out, v = run(sub(sub(B, "p 5400 310 6 77", "p 5370 310 6 77"), "q 5400 310 6 1060500000000", "q 5380 310 6 1060500000000"))
check("B R1 middle sample hi 100 equals first lo 100: grade", grade(out, "thread_process_min"), "OK")

# coverage limit (5 % of the process's faults)
out, v = run(sub(sub(M, "t 6 55 270 10 JobQueue", "t 6 55 332 10 JobQueue"), "q 830 23 2 2030250000000", "q 897 23 2 2030250000000"))
check("B coverage 5 of 100: value", value(out, "coverage"), "5.00")
check("B coverage 5 of 100: grade", grade(out, "coverage"), "WATCH")
check("B coverage 5 of 100: unattributed", field(out, "attributed", "unattributed"), "5")
out, v = run(sub(sub(M, "t 6 55 270 10 JobQueue", "t 6 55 333 10 JobQueue"), "q 830 23 2 2030250000000", "q 897 23 2 2030250000000"))
check("B coverage 4 of 100: value", value(out, "coverage"), "4.00")
check("B coverage 4 of 100: grade", grade(out, "coverage"), "OK")
out, v = run(sub(sub(M, "t 6 55 270 10 JobQueue", "t 6 55 342 10 JobQueue"), "q 830 23 2 2030250000000", "q 897 23 2 2030250000000"))
check("B coverage -5 of 100: unattributed", field(out, "attributed", "unattributed"), "-5")
check("B coverage -5 of 100: value", value(out, "coverage"), "5.00")
check("B coverage -5 of 100: grade", grade(out, "coverage"), "WATCH")
out, v = run(sub(sub(M, "t 6 55 270 10 JobQueue", "t 6 55 341 10 JobQueue"), "q 830 23 2 2030250000000", "q 897 23 2 2030250000000"))
check("B coverage -4 of 100: grade", grade(out, "coverage"), "OK")

# process against cgroup (tolerance 64 on one CPU)
out, v = run(sub(sub(M, "p 830 23 2 50", "p 830 23 2 50"), "q 830 23 2 2030250000000", "q 894 23 2 2030250000000"))
check("B process 97 against cgroup 33+64: grade", grade(out, "process_cgroup"), "OK")
check("B process 97 against cgroup 33+64: value", value(out, "process_cgroup"), "97<=33")
out, v = run(sub(M, "q 830 23 2 2030250000000", "q 895 23 2 2030250000000"))
check("B process 98 against cgroup 33+64: grade", grade(out, "process_cgroup"), "WATCH")
check("B process 98 against cgroup 33+64: value", value(out, "process_cgroup"), "98>33")
check("B process 98: cgroup_minus_process", field(out, "reconcile", "cgroup_minus_process"), "-65")
out, v = run(sub(sub(M, "cpus=1", "cpus=2"), "q 830 23 2 2030250000000", "q 895 23 2 2030250000000"))
check("B two CPUs double the tolerance: grade", grade(out, "process_cgroup"), "OK")
check("B two CPUs double the tolerance: figure", field(out, "reconcile", "tolerance"), "128")

# cgroup against host
out, v = run(sub(M, CG2, CG2.replace("pgfault=3033", "pgfault=3164")))
check("B cgroup 164 against host 100+64: grade", grade(out, "cgroup_host_pgfault"), "OK")
check("B cgroup 164 against host 100+64: value", value(out, "cgroup_host_pgfault"), "164<=100")
check("B cgroup 164: share of host", field(out, "reconcile", "cgroup_pct_of_host"), "164.00")
out, v = run(sub(M, CG2, CG2.replace("pgfault=3033", "pgfault=3165")))
check("B cgroup 165 against host 100+64: grade", grade(out, "cgroup_host_pgfault"), "WATCH")
check("B cgroup 165 against host 100+64: value", value(out, "cgroup_host_pgfault"), "165>100")
check("B cgroup 165: major check untouched", grade(out, "cgroup_host_pgmajfault"), "OK")
out, v = run(sub(M, CG2, CG2.replace("pgmajfault=28", "pgmajfault=94")))
check("B cgroup major 69 against host 5+64: grade", grade(out, "cgroup_host_pgmajfault"), "OK")
out, v = run(sub(M, CG2, CG2.replace("pgmajfault=28", "pgmajfault=95")))
check("B cgroup major 70 against host 5+64: grade", grade(out, "cgroup_host_pgmajfault"), "WATCH")
check("B cgroup major 70: value", value(out, "cgroup_host_pgmajfault"), "70>5")
check("B cgroup major 70: pgfault check untouched", grade(out, "cgroup_host_pgfault"), "OK")

# major fault rate (30 s window: 300 majors = 10 a second, 3000 = 100 a second)
for q, want, val in (("q 1127 320 2 2030250000000", "WATCH", "10.000"), ("q 1127 319 2 2030250000000", "OK", "9.967"),
                     ("q 3827 3020 2 2030250000000", "ALERT", "100.000"), ("q 3827 3019 2 2030250000000", "WATCH", "99.967")):
    out, v = run(sub(M, "q 830 23 2 2030250000000", q))
    check("B major rate %s: grade" % val, grade(out, "major_rate"), want)
    check("B major rate %s: value" % val, value(out, "major_rate"), val)
out, v = run(sub(sub(sub(M, "q 830 23 2 2030250000000", "q 3827 3020 2 2030250000000"), "@end\n", "@end\n"),
                 "@container after StartedAt=test RestartCount=0", "@container after StartedAt=test RestartCount=9"))
check("B ALERT outranks UNKNOWN in the verdict", v, "ALERT")
check("B ALERT exit code", pagefaults.EXIT[v], 2)
check("B exit codes", (pagefaults.EXIT["OK"], pagefaults.EXIT["WATCH"], pagefaults.EXIT["UNKNOWN"]), (0, 1, 3))

# swap-in and the cause line
out, v = run(sub(M, CG2, CG2.replace("pswpin=7", "pswpin=8")))
check("B one page swapped in: grade", grade(out, "swap_in"), "WATCH")
check("B one page swapped in: value", value(out, "swap_in"), "1")
check("B one page swapped in: cause", field(out, "cause", "value"), "swap_seen")
check("B one page swapped in: verdict", v, "WATCH")
out, v = run(sub(M, CG2, CG2.replace("workingset_refault_anon=7", "workingset_refault_anon=8")))
check("B anonymous refault without pswpin: cause", field(out, "cause", "value"), "swap_seen")
check("B anonymous refault without pswpin: swap_in grade", grade(out, "swap_in"), "OK")
out, v = run(sub(M, CG2, CG2.replace("workingset_refault_file=33", "workingset_refault_file=30")))
check("B major faults without file refaults: cause", field(out, "cause", "value"), "file_only")
nomaj = sub(sub(sub(sub(sub(M, "p 830 23 2 50", "p 830 20 2 50"), "q 830 23 2 2030250000000", "q 830 20 2 2030250000000"),
                        "t 5 50 510 13", "t 5 50 510 12"), "t 6 55 270 10", "t 6 55 270 8"), CG2, CG2.replace("pgmajfault=28", "pgmajfault=25"))
out, v = run(nomaj)
check("B no major faults: cause", field(out, "cause", "value"), "none")
check("B no major faults: maj_pct", field(out, "process", "maj_pct"), "0.00")
check("B no major faults: verdict", v, "OK")
out, v = run(sub(nomaj, CG2.replace("pgmajfault=28", "pgmajfault=25"), CG2.replace("pgmajfault=28", "pgmajfault=26")))
check("B cgroup major fault from another process: cause", field(out, "cause", "value"), "file_only")
out, v = run(sub(sub(sub(sub(sub(M, "p 830 23 2 50", "p 830 20 2 50"), "q 830 23 2 2030250000000", "q 830 21 2 2030250000000"),
                         "t 5 50 510 13", "t 5 50 510 12"), "t 6 55 270 10", "t 6 55 270 8"), CG2, CG2.replace("pgmajfault=28", "pgmajfault=25")))
check("B process major fault the cgroup did not count: cause", field(out, "cause", "value"), "file_only")

# missing inputs -> UNKNOWN
for key in ("pgfault", "pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin", "thp_fault_alloc"):
    old = [w for w in CG2.split() if w.startswith(key + "=")][0]
    out, v = run(sub(M, CG2, CG2.replace(old, key + "=-")))
    want = {"pgfault": ("UNKNOWN", "UNKNOWN", "OK", "OK", "file_only", "UNKNOWN"),
            "pgmajfault": ("OK", "OK", "UNKNOWN", "OK", "unknown", "UNKNOWN"),
            "workingset_refault_anon": ("OK", "OK", "OK", "OK", "unknown", "OK"),
            "workingset_refault_file": ("OK", "OK", "OK", "OK", "unknown", "OK"),
            "pswpin": ("OK", "OK", "OK", "UNKNOWN", "unknown", "UNKNOWN"),
            "thp_fault_alloc": ("OK", "OK", "OK", "OK", "file_only", "OK")}[key]
    got = (grade(out, "process_cgroup"), grade(out, "cgroup_host_pgfault"), grade(out, "cgroup_host_pgmajfault"),
           grade(out, "swap_in"), field(out, "cause", "value"), v)
    for m, what in enumerate(("process_cgroup", "cgroup_host_pgfault", "cgroup_host_pgmajfault", "swap_in", "cause", "verdict")):
        check("B cgroup has no %s: %s" % (key, what), got[m], want[m])
    check("B cgroup has no %s: figure" % key, field(out, "cgroup", key), "-")
out, v = run(sub(M, CG2, CG2.replace("pswpin=7", "pswpin=-")).replace("pswpin=7 thp_fault_alloc=0\ncgn procs=1\nvm pgfault=50000", "pswpin=- thp_fault_alloc=0\ncgn procs=1\nvm pgfault=50000"))
check("B pswpin missing in both samples: swap_in", grade(out, "swap_in"), "UNKNOWN")
out, v = run(sub(M, CG2, "cg missing"))
check("B cg missing in the last sample: process_cgroup", grade(out, "process_cgroup"), "UNKNOWN")
check("B cg missing in the last sample: cgroup_host_pgfault", grade(out, "cgroup_host_pgfault"), "UNKNOWN")
check("B cg missing in the last sample: swap_in", grade(out, "swap_in"), "UNKNOWN")
check("B cg missing in the last sample: cause", field(out, "cause", "value"), "unknown")
check("B cg missing in the last sample: interval", field(out, "interval i=2", "cgroup_pgfault"), "-")
check("B cg missing in the last sample: share of host", field(out, "reconcile", "cgroup_pct_of_host"), "-")
check("B cg missing in the last sample: thread checks still run", grade(out, "thread_process_min"), "OK")
check("B cg missing in the last sample: verdict", v, "UNKNOWN")
out, v = run(sub(M, VM2, "vm missing"))
check("B vm missing: cgroup_host_pgfault", grade(out, "cgroup_host_pgfault"), "UNKNOWN")
check("B vm missing: cgroup_host_pgmajfault", grade(out, "cgroup_host_pgmajfault"), "UNKNOWN")
check("B vm missing: process_cgroup still OK", grade(out, "process_cgroup"), "OK")
check("B vm missing: host figure", field(out, "host", "pgfault"), "-")
out, v = run(sub(sub(M, "cgn procs=1\nvm pgfault=50100", "cgn missing\nvm pgfault=50100"), "cgn procs=1\nvm pgfault=50000", "cgn missing\nvm pgfault=50000"))
check("B cgn missing: procs", field(out, "cgroup", "procs_max"), "-")
check("B cgn missing: verdict", v, "OK")
out, v = run(sub(M, "led 508", "led"))
check("B no ledger number: ledgers", field(out, "window", "ledgers"), "-")
check("B no ledger number: per_ledger", field(out, "process", "per_ledger"), "-")
check("B no ledger number: name per_ledger", field(out, "name threads=1 min=20", "per_ledger"), "-")
check("B no ledger number: verdict", v, "OK")
out, v = run(sub(M, "led 508", "led 500"))
check("B ledger did not advance: per_ledger", field(out, "process", "per_ledger"), "-")
out, v = run(sub(B, "cgn procs=3", "cgn procs=1"))
check("B procs range", (field(out, "cgroup", "procs_min"), field(out, "cgroup", "procs_max")), ("1", "2"))

# thread life cycles one at a time, and the order of the per-name lines
APPEAR = sub(M, "t 6 55 270 10 JobQueue\n", "t 6 55 270 10 JobQueue\nt 7 60 0 0 late\n")
VANISH = sub(M, "t 6 55 250 8 JobQueue\n", "t 6 55 250 8 JobQueue\nt 8 40 0 0 early\n")
out, v = run(APPEAR)
check("B one thread appears: lifecycle", [field(out, "lifecycle", k) for k in ("full", "appeared", "vanished", "passing")], ["2", "1", "0", "0"])
check("B one thread appears: its line", field(out, "thread tid=7", "life"), "appeared")
check("B one thread appears: verdict", v, "OK")
out, v = run(VANISH)
check("B one thread vanishes: lifecycle", [field(out, "lifecycle", k) for k in ("full", "appeared", "vanished", "passing")], ["2", "0", "1", "0"])
check("B one thread vanishes: its line", field(out, "thread tid=8", "life"), "vanished")
check("B one thread vanishes: verdict", v, "OK")
out, v = run(sub(B, "t 13 81 340 7 io svc #0", "t 13 81 340 60 io svc #0"))
check("B per-name lines are ordered by all faults, not by minor faults",
      [x.split("name=")[1] for x in out if x.startswith("name ")][:3], ["JobQueue", "io_svc_#0", "SHAMapStore"])
out, v = run(sub(sub(M, "t 6 55 270 10 JobQueue", "t 6 55 342 10 JobQueue"), "q 830 23 2 2030250000000", "q 897 23 2 2030250000000"))
check("B coverage -5 of 100: unattributed_pct", field(out, "attributed", "unattributed_pct"), "5.00")

# ---- C. awk recount ----------------------------------------------------------
for fx, figs in (("base", 53), ("mini", 40)):
    p = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), os.path.join(HERE, "fixtures", fx + ".txt")],
                       capture_output=True, text=True)
    lines = p.stdout.splitlines()
    check("C %s compare exit" % fx, p.returncode, 0)
    check("C %s compare summary" % fx, lines[-1] if lines else "", "figures=%d mismatches=0" % figs)
    check("C %s compare MATCH lines" % fx, sum(1 for x in lines if x.startswith("MATCH ")), figs)
ctmp = tempfile.mkdtemp(prefix="pagefaults-selftest-c.")
try:
    for label, text in (("appear", APPEAR), ("vanish", VANISH)):
        path = os.path.join(ctmp, label + ".txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        p = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), path], capture_output=True, text=True)
        check("C %s variant compare exit" % label, p.returncode, 0)
        check("C %s variant compare summary" % label, (p.stdout.splitlines() or [""])[-1], "figures=43 mismatches=0")
finally:
    shutil.rmtree(ctmp, ignore_errors=True)
awk = subprocess.run(["awk", "-f", os.path.join(HERE, "recount.awk"), os.path.join(HERE, "fixtures", "base.txt")],
                     capture_output=True, text=True).stdout.splitlines()
for want in ("samples 3", "elapsed_s 120.000", "ledgers 40", "process.min 784", "process.maj 21", "process.faults 805",
             "process.maj_pct 2.61", "process.per_s 6.708", "process.maj_per_s 0.175", "process.per_ledger 20.125",
             "attributed.min 759", "attributed.maj 20", "unattributed 26", "lifecycle.full 4", "lifecycle.appeared 1",
             "lifecycle.vanished 1", "lifecycle.passing 1", "gone_lines 0", "thread.faults 10/77 4", "thread.faults 11/80 510",
             "thread.faults 12/80 106", "thread.faults 13/81 42", "thread.faults 14/90 31", "thread.faults 20/500 61",
             "thread.faults 21/600 25", "name.faults JobQueue 616", "name.maj JobQueue 16", "name.faults SHAMapStore 92",
             "name.faults io_svc_#0 42", "name.faults db_prefetch_#1 25", "name.faults postfiatd 4", "interval.min 2 390",
             "interval.maj 2 9", "interval.min 3 394", "interval.maj 3 12", "exited_min.first_lo 100", "exited_min.last_hi 325",
             "exited_min.seen_exit 190", "exited_maj.first_lo 3", "exited_maj.last_hi 9", "exited_maj.seen_exit 4",
             "cgroup.pgfault 2000", "cgroup.pgmajfault 30", "cgroup.pswpin 2", "cgroup.workingset_refault_anon 2",
             "cgroup.workingset_refault_file 15", "cgroup_minus_process 1195", "host.pgfault 25000", "host.pgmajfault 80"):
    check("C awk base: %s" % " ".join(want.split()[:-1]), want in awk, True)

# ---- D. collector on a made-up tree -----------------------------------------
STAT = "%d (%s) S 1 42 42 0 -1 4194560 %d 0 %d 0 5 6 0 0 20 0 3 0 %d 1000 200 18446744073709551615\n"
MEMSTAT = "anon 1\nfile 2\npgfault 3000\npgmajfault 25\nworkingset_refault_anon 7\nworkingset_refault_file 30\npswpin 7\npgscan 4\n"
VMSTAT = "nr_free_pages 9\npgfault 50000\npgmajfault 90\nworkingset_refault_anon 9\nworkingset_refault_file 70\npswpin 9\nthp_fault_alloc 0\npgfault_other 1\n"


def tree(root, extra=True, memstat=True, procs=True, vmstat=True, cgroup=True):
    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
    proc = os.path.join(root, "proc")
    put(os.path.join(proc, "42", "stat"), STAT % (42, "post) fiat d", 800, 20, 50))
    put(os.path.join(proc, "42", "task", "42", "stat"), STAT % (42, "post) fiat d", 500, 12, 50))
    put(os.path.join(proc, "42", "task", "42", "comm"), "postfiatd\n")
    put(os.path.join(proc, "42", "task", "43", "stat"), STAT % (43, "io svc #0", 250, 8, 55))
    put(os.path.join(proc, "42", "task", "43", "comm"), "io svc #0\n")
    if extra:
        put(os.path.join(proc, "42", "task", "44", "comm"), "nostat\n")          # exited: no stat
        put(os.path.join(proc, "42", "task", "45", "stat"), "45 (short) S 1 2 3 4 5 6 7 8 9 10\n")  # cut short: 10 fields after the name
        put(os.path.join(proc, "42", "task", "45", "comm"), "short\n")
        put(os.path.join(proc, "42", "task", "46", "stat"), STAT % (46, "nocomm", 1, 1, 60))  # no comm
    if cgroup:
        put(os.path.join(proc, "42", "cgroup"), "1:name=x:/other\n0::/system.slice/box.scope\n")
    g = os.path.join(root, "sys", "fs", "cgroup", "system.slice", "box.scope")
    os.makedirs(g, exist_ok=True)
    if memstat:
        put(os.path.join(g, "memory.stat"), MEMSTAT)
    if procs:
        put(os.path.join(g, "cgroup.procs"), "42\n99\n")
    if vmstat:
        put(os.path.join(proc, "vmstat"), VMSTAT)
    put(os.path.join(root, "seq"), "777\n")


class Lines(list):
    """List of output lines; a missing index reads as a marker instead of stopping the run."""
    def __getitem__(self, i):
        if isinstance(i, slice):
            return list.__getitem__(self, i)
        return list.__getitem__(self, i) if -len(self) <= i < len(self) else "<missing line %d>" % i


def collect(root, binp):
    env = dict(os.environ, ROOT=root, PID="42", PATH=binp + os.pathsep + os.environ["PATH"])
    p = subprocess.run(["bash", os.path.join(HERE, "host-collect.sh"), "2", "0"], env=env, capture_output=True, text=True)
    return Lines(p.stdout.splitlines()), p.stdout


tmp = tempfile.mkdtemp(prefix="pagefaults-selftest.")
try:
    binp = os.path.join(tmp, "bin")
    os.makedirs(binp)
    with open(os.path.join(binp, "date"), "w") as f:   # nanosecond clock that works without GNU date
        f.write("#!/bin/bash\nn=$(cat '%s/clock' 2>/dev/null || echo 0); n=$((n+1)); echo $n > '%s/clock'; echo \"${n}000000000\"\n" % (tmp, tmp))
    os.chmod(os.path.join(binp, "date"), 0o755)
    r1 = os.path.join(tmp, "r1")
    tree(r1)
    lines, text = collect(r1, binp)
    check("D line count", len(lines), 28)
    check("D begin", lines[0].split()[0:2] + lines[0].split()[-2:], ["@begin", "collector=1", "n=2", "interval=0"])
    check("D begin has kernel, page size and cpus", [w.split("=")[0] for w in lines[0].split()[2:5]], ["kernel", "page_size", "cpus"])
    check("D container before", lines[1], "@container before StartedAt=test RestartCount=0")
    check("D sample line", lines[2], "@sample 1 t_ns=1000000000")
    check("D process line", lines[3], "p 800 20 3 50")
    check("D thread with ') ' in the stat name", lines[4], "t 42 50 500 12 postfiatd")
    check("D thread name with spaces", lines[5], "t 43 55 250 8 io svc #0")
    check("D thread without stat", lines[6], "gone 44")
    check("D thread with a short stat", lines[7], "gone 45")
    check("D thread without comm", lines[8], "gone 46")
    check("D second process line", lines[9], "q 800 20 3 2000000000")
    check("D cgroup line, missing key as -", lines[10], "cg pgfault=3000 pgmajfault=25 workingset_refault_anon=7 workingset_refault_file=30 pswpin=7 thp_fault_alloc=-")
    check("D cgroup procs", lines[11], "cgn procs=2")
    check("D host line", lines[12], "vm pgfault=50000 pgmajfault=90 workingset_refault_anon=9 workingset_refault_file=70 pswpin=9 thp_fault_alloc=0")
    check("D ledger line", lines[13], "led 777")
    check("D second sample", lines[14], "@sample 2 t_ns=3000000000")
    check("D second sample repeats the 11 lines", [x for x in lines[15:26] if not x.startswith("q ")], [x for x in lines[3:14] if not x.startswith("q ")])
    check("D container after", lines[26], "@container after StartedAt=test RestartCount=0")
    check("D end", lines[27], "@end")
    out, v = run(text)
    check("D tool on collector output: gone lines", field(out, "lifecycle", "gone_lines"), "6")
    check("D tool on collector output: thread check", grade(out, "thread_process_min"), "UNKNOWN")
    check("D tool on collector output: input", grade(out, "input"), "OK")
    r2 = os.path.join(tmp, "r2")
    tree(r2, extra=False)
    lines, text = collect(r2, binp)
    out, v = run(text)
    check("D clean tree: lines", len(lines), 22)
    check("D clean tree: elapsed", field(out, "window", "elapsed_s"), "2.000")
    check("D clean tree: faults", field(out, "process", "faults"), "0")
    check("D clean tree: exited", (field(out, "exited_min", "first_lo"), field(out, "exited_maj", "last_hi")), ("50", "0"))
    check("D clean tree: cause", field(out, "cause", "value"), "none")
    check("D clean tree: thp missing in the cgroup", field(out, "cgroup", "thp_fault_alloc"), "-")
    check("D clean tree: verdict", v, "OK")
    for label, kw, idx, want in (("no memory.stat", {"memstat": False}, 7, "cg missing"), ("no cgroup.procs", {"procs": False}, 8, "cgn missing"),
                                 ("no vmstat", {"vmstat": False}, 9, "vm missing"), ("no cgroup file", {"cgroup": False}, 7, "cg missing")):
        rr = os.path.join(tmp, "r-" + label.replace(" ", "-"))
        tree(rr, extra=False, **kw)
        lines, text = collect(rr, binp)
        check("D %s" % label, lines[idx] if len(lines) > idx else "", want)
    check("D no cgroup file: procs too", lines[8], "cgn missing")
    src = read("host-collect.sh")
    check("D collector has no here-document", "<<" in src, False)
    check("D collector writes no file", [x for x in (y.split(" # ")[0] for y in src.splitlines() if not y.startswith("#")) if ("> " in x or ">>" in x) and ">&2" not in x and "/dev/null" not in x], [])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("checks=%d passed=%d failed=%d" % (N[0], N[1], N[0] - N[1]))
sys.exit(0 if N[0] == N[1] else 1)
