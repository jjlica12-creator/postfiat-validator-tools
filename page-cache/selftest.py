#!/usr/bin/env python3
"""Self-test of pagecache.py, host-collect.py, recount.awk and compare.sh.
Part 1 sets the tool's output for fixtures/base.txt against fixtures/base.expected,
which was worked out by hand (fixtures/EXPECTED.md), one check per key=value.
Part 2 changes one thing at a time in that fixture and checks the grade.
Part 3 runs the collector's own code on a made-up /proc tree in a temp folder.
Part 4 runs the awk recount. Use: python3 selftest.py   Exit 0 when all pass.
TOOL_DIR=<dir> takes pagecache.py and host-collect.py from <dir> (mutants.py)."""
import contextlib, hashlib, io, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, TOOL)
sys.dont_write_bytecode = True
import pagecache as pc  # noqa: E402

N = [0, 0]


def check(name, cond, detail=""):
    N[0] += 1
    if cond:
        print("ok   " + name)
    else:
        N[1] += 1
        print("FAIL " + name + ((" :: " + str(detail)) if detail else ""))


def run(text):
    d = pc.parse(text)
    r = pc.analyze(d)
    return pc.render(d, r), pc.verdict(r)


def line(lines, *start):
    for x in lines:
        if x.split()[:len(start)] == list(start):
            return x
    return ""


def sub(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old))
    return text.replace(old, new)


def grade(text, name):
    """'value... grade' of one check after analysing text."""
    return line(run(text)[0], "check", name).split(" ", 2)[-1]


BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
EXP = open(os.path.join(HERE, "fixtures", "base.expected")).read().splitlines()

# ---- part 1: the hand-worked fixture, figure by figure
out, v = run(BASE)
check("base: number of lines", len(out) == len(EXP), "%d != %d" % (len(out), len(EXP)))
for e in EXP:
    w = e.split()
    head = w[:2] if w[0] in ("file", "role", "sum", "interval", "check") else w[:1]
    got = line(out, *head).split()
    for n, word in enumerate(w[len(head):], len(head)):
        check("base: %s %s" % (" ".join(head), word), n < len(got) and got[n] == word,
              got[n] if n < len(got) else "missing")
check("base: verdict", v == ("WARN", "none"), v)
check("pct rounds half up", pc.pct(1, 8) == "12.50" and pc.pct(1, 16) == "6.25" and pc.pct(5, 1000) == "0.50"
      and pc.pct(1, 2000) == "0.05" and pc.pct(15, 10000) == "0.15" and pc.pct(149, 100000) == "0.15")
check("pct without a base", pc.pct(1, 0) == "-" and pc.pct(-1, 5) == "-" and pc.pct(0, 5) == "0.00")
check("pct above 100", pc.pct(3, 2) == "150.00")

# ---- part 2: one change at a time
# the window
for name, text, why in [
    ("no @end", sub(BASE, "@end\n", ""), "incomplete"),
    ("a sample short", sub(BASE, "n=3 interval", "n=4 interval"), "incomplete"),
    ("one sample only", BASE.split("@sample 2")[0].replace("n=3", "n=1") + "@container after StartedAt=test RestartCount=0\n@end\n", "incomplete"),
    ("sample numbers out of order", sub(sub(BASE, "@sample 2 ", "@sample 3 "), "@done 2 ", "@done 3 "), "incomplete"),
    ("a sample without @done", sub(BASE, "@done 2 t_ns=1060550000000\n", ""), "incomplete"),
    ("@done of another sample", sub(BASE, "@done 2 t_ns", "@done 1 t_ns"), "incomplete,bad_lines"),
    ("container restarted", sub(BASE, "@container after StartedAt=test RestartCount=0", "@container after StartedAt=test RestartCount=1"), "container"),
    ("both container lines missing", sub(sub(BASE, "@container before StartedAt=test RestartCount=0\n", ""), "@container after StartedAt=test RestartCount=0\n", ""), "container"),
    ("container line missing", sub(BASE, "@container before StartedAt=test RestartCount=0\n", ""), "container"),
    ("a line the tool does not know", sub(BASE, "led 5020\n", "led 5020\nwhat is this\n"), "bad_lines"),
    ("a line before the first sample", sub(BASE, "@sample 1 ", "scan unreadable=0 dir_skipped=0\n@sample 1 "), "bad_lines"),
    ("a file line with a key missing", sub(BASE, "cache=501 dirty=3", "dirty=3"), "bad_lines"),
    ("a file line with a negative count", sub(BASE, "cache=501 dirty=3", "cache=-501 dirty=3"), "bad_lines"),
    ("a file line with a word for a number", sub(BASE, "cache=501 dirty=3", "cache=many dirty=3"), "bad_lines"),
    ("the same file twice in a sample", sub(BASE, "f ino=402 role=other dir=d4 src=dir nfd=0 deleted=0 size=5000 via=direct cache=1 ", "f ino=401 role=other dir=d4 src=dir nfd=0 deleted=0 size=5000 via=direct cache=1 "), "bad_lines"),
    ("another method", sub(BASE, "method=cachestat", "method=mincore"), "method"),
    ("page size missing", sub(BASE, " page=4096", ""), "method"),
    ("clock went back", sub(BASE, "@sample 3 t_ns=1120250000000", "@sample 3 t_ns=1000000000000"), "clock"),
]:
    o, vv = run(text)
    check("window: %s -> UNKNOWN %s" % (name, why), vv == ("UNKNOWN", why) and len(o) == 2
          and o[0].endswith("complete=0 reasons=" + why) and o[1] == "verdict grade=UNKNOWN unknown_parts=" + why, vv)
o, vv = run(sub(sub(BASE, "@end\n", ""), "led 5020\n", "led 5020\nwhat\n"))
check("window: two reasons are both named", vv == ("UNKNOWN", "incomplete,bad_lines"), vv)
o, vv = run(sub(BASE, "led 5000\n", "led\n"))
check("ledger missing in the first sample", " ledgers=- " in o[0] and line(o, "interval", "i=1").endswith("ledgers=-")
      and line(o, "interval", "i=2").endswith("ledgers=19") and vv == ("WARN", "none"), o[0])
o, vv = run(sub(BASE, "evicted=0 recent=0 name=o1\nscan unreadable=0 dir_skipped=0\ncg anon=4136960", "evicted=0 recent=0 name=two words\nscan unreadable=0 dir_skipped=0\ncg anon=4136960"))
check("a name with a space is kept whole", " name=two words src=dir " in line(o, "file", "id=d4/402"), line(o, "file", "id=d4/402"))

# what could not be read
X = "x ino=402 role=other dir=d4 src=dir nfd=0 deleted=0 size=5000 via=direct reason=eacces name=o1\n"
F2 = "f ino=402 role=other dir=d4 src=dir nfd=0 deleted=0 size=5000 via=direct cache=1 dirty=0 writeback=0 evicted=0 recent=0 name=o1\n"
t = sub(BASE, F2, X)
o, vv = run(t)
check("a file that could not be asked: residency_read UNKNOWN", grade(t, "residency_read") == "value=1 limit=0 grade=UNKNOWN")
check("a file that could not be asked: verdict UNKNOWN names the part", vv == ("UNKNOWN", "residency_read"), vv)
check("a file that could not be asked: the other figures are still printed",
      line(o, "sum", "sample=2").split()[2:5] == ["files=8", "held=2290", "listed=2590"], line(o, "sum", "sample=2"))
check("f line and x line of one file in a sample -> bad", run(sub(BASE, F2, F2 + X))[1] == ("UNKNOWN", "bad_lines"))
check("x line and f line of one file in a sample -> bad", run(sub(BASE, F2, X + F2))[1] == ("UNKNOWN", "bad_lines"))
XS = "x ino=402 role=other dir=d4 name=o1 reason=stat\n"
check("the short x line (file went away) counts as not read", grade(sub(BASE, F2, XS), "residency_read") == "value=1 limit=0 grade=UNKNOWN" and run(sub(BASE, F2, XS))[1] == ("UNKNOWN", "residency_read"), run(sub(BASE, F2, XS))[1])
check("a short x line with a word too many is a bad line", run(sub(BASE, F2, XS.replace("reason=stat", "reason=stat now")))[1] == ("UNKNOWN", "bad_lines"))
check("a short f line is a bad line", run(sub(BASE, F2, "f" + XS[1:]))[1] == ("UNKNOWN", "bad_lines"))
check("two x lines of one file in a sample -> bad", run(sub(BASE, F2, X + X))[1] == ("UNKNOWN", "bad_lines"))
check("an unread file and no fincore: both parts are named", run(sub(sub(BASE, F2, X), "fincore=present", "fincore=missing"))[1] == ("UNKNOWN", "residency_read,fincore_crosscheck"))
for name, old, new, val in [
    ("a descriptor that could not be read", "scan unreadable=0 dir_skipped=0\ncg anon=4136960", "scan unreadable=2 dir_skipped=0\ncg anon=4136960", 2),
    ("a directory cut short", "scan unreadable=0 dir_skipped=0\ncg anon=4136960", "scan unreadable=0 dir_skipped=3\ncg anon=4136960", 3),
    ("no scan line", "scan unreadable=0 dir_skipped=0\ncg anon=4136960", "cg anon=4136960", 1),
    ("a scan line with a word", "scan unreadable=0 dir_skipped=0\ncg anon=4136960", "scan unreadable=x dir_skipped=0\ncg anon=4136960", 1),
    ("descriptor list missing", "@sample 2 t_ns=1060500000000\n", "@sample 2 t_ns=1060500000000\nfds missing\n", 1),
    ("map list missing", "@sample 2 t_ns=1060500000000\n", "@sample 2 t_ns=1060500000000\nmaps missing\n", 1),
]:
    t = sub(BASE, old, new)
    check("%s: residency_read value=%d UNKNOWN" % (name, val),
          grade(t, "residency_read") == "value=%d limit=0 grade=UNKNOWN" % val and run(t)[1][0] == "UNKNOWN", grade(t, "residency_read"))
CG2 = "cg anon=4096000 file=11182080 kernel=409600 shmem=40960 file_mapped=2867200 file_dirty=45056 file_writeback=8192 inactive_file=8273920 active_file=2867200 workingset_refault_file=1000 workingset_activate_file=10 pgscan=5000 pgsteal=4000\n"
for name, new in [("cgroup missing", "cg missing\n"), ("cgroup line short", CG2.replace(" pgsteal=4000", "")),
                  ("cgroup line with a negative number", CG2.replace("file_dirty=45056", "file_dirty=-45056")),
                  ("cgroup line with a word", CG2.replace("file=11182080", "file=lots")),
                  ("cgroup keys in another order", CG2.replace("anon=4096000 file=11182080", "file=11182080 anon=4096000")),
                  ("shmem larger than file", CG2.replace("shmem=40960", "shmem=11186176"))]:
    t = sub(BASE, CG2, new)
    o, vv = run(t)
    check(name + ": cgroup_read UNKNOWN", grade(t, "cgroup_read") == "value=1 limit=0 grade=UNKNOWN")
    check(name + ": refault, dirty and reconcile UNKNOWN", [grade(t, c)[-13:] for c in ("refault_rate", "dirty_backlog", "reconcile")] == ["grade=UNKNOWN"] * 3)
    check(name + ": verdict lists them", vv == ("UNKNOWN", "cgroup_read,refault_rate,dirty_backlog,reconcile"), vv)
    check(name + ": the sample's cgroup figures print as -", "cgroup_file=- " in line(o, "sum", "sample=2")
          and "cover_lo_pct=- cover_hi_pct=- node_of_host_pct=- " in line(o, "sum", "sample=2")
          and "cgroup_file=- " in line(o, "interval", "i=1") and "cgroup_file=- " in line(o, "interval", "i=2"), line(o, "sum", "sample=2"))
MI2 = "mi MemTotal=4000000 MemFree=90000 MemAvailable=1100000 Buffers=40000 Cached=1000400 SwapCached=5000 Active(file)=200000 Inactive(file)=800400 Dirty=120 Writeback=8 Mapped=150000 Shmem=4000\n"
for name, new in [("meminfo missing", "mi missing\n"), ("meminfo line short", MI2.replace(" Shmem=4000", ""))]:
    t = sub(BASE, MI2, new)
    o, vv = run(t)
    check(name + ": host_read UNKNOWN and verdict", grade(t, "host_read") == "value=1 limit=0 grade=UNKNOWN" and vv == ("UNKNOWN", "host_read"), vv)
    check(name + ": host figures print as -", "host_file=- " in line(o, "sum", "sample=2") and "listed_of_host_pct=- " in line(o, "sum", "sample=2")
          and "node_of_host_pct=- " in line(o, "sum", "sample=2") and "host_file=- " in line(o, "interval", "i=1"), line(o, "sum", "sample=2"))
t = sub(BASE, "mi MemTotal=4000000 MemFree=100000", "mi missing\nmi2 MemTotal=4000000 MemFree=100000")
check("meminfo missing in the first sample: no host line", run(t)[1][0] == "UNKNOWN")
t = sub(BASE, "mi MemTotal=4000000 MemFree=100000 MemAvailable=1100000 Buffers=40000 Cached=1000000 SwapCached=5000 Active(file)=200000 Inactive(file)=800000 Dirty=100 Writeback=0 Mapped=150000 Shmem=4000\n", "mi missing\n")
check("meminfo missing in the first sample: host line left out", line(run(t)[0], "host") == "" and line(run(t)[0], "cgroup") != "")
t = sub(BASE, "cg anon=4136960", "cg missing\ncgx anon=4136960")
check("cgroup missing in the last sample -> bad line, UNKNOWN", run(t)[1] == ("UNKNOWN", "bad_lines"))

# the node store
ST = "f ino=200 role=store_dat dir=d2 src=fd+dir nfd=1 deleted=0 size=4104192 via=direct cache=940 "
t90 = sub(BASE, ST, ST.replace("size=4104192", "size=4096000").replace("cache=940", "cache=900"))
t89 = sub(BASE, ST, ST.replace("size=4104192", "size=4096000").replace("cache=940", "cache=899"))
check("store exactly at 90 % -> OK", grade(t90, "store_cached") == "value=90.00 sample=3 limit=90 grade=OK", grade(t90, "store_cached"))
check("store one page below 90 % -> WARN", grade(t89, "store_cached") == "value=89.91 sample=3 limit=90 grade=WARN", grade(t89, "store_cached"))
tn = re.sub(r"(?m)^f ino=20[01] .*\n", "", BASE)
check("no node store file -> store_cached UNKNOWN", grade(tn, "store_cached") == "value=- limit=90 grade=UNKNOWN" and run(tn)[1] == ("UNKNOWN", "store_cached"), grade(tn, "store_cached"))
tk = re.sub(r"(?m)^f ino=200 .*\n", "", BASE)
check("store key file alone is graded", grade(tk, "store_cached") == "value=90.00 sample=3 limit=90 grade=OK", grade(tk, "store_cached"))
te = sub(BASE, "size=4096000 via=direct cache=950", "size=0 via=direct cache=0")
check("an empty store file adds nothing", grade(te, "store_cached") == "value=93.47 sample=3 limit=90 grade=OK" and "pct_first=- " in line(run(te)[0], "file", "id=d2/200"), grade(te, "store_cached"))
tl = sub(BASE, "cache=100 dirty=0 writeback=0 evicted=0 recent=0 name=nudb.key\nf ino=300", "cache=20 dirty=0 writeback=0 evicted=0 recent=0 name=nudb.key\nf ino=300")
check("the lowest sample is the one graded (sample 2)", grade(tl, "store_cached") == "value=88.19 sample=2 limit=90 grade=WARN", grade(tl, "store_cached"))

# recent evictions
t0 = sub(sub(BASE, "evicted=62 recent=3", "evicted=62 recent=0"), "evicted=10 recent=2", "evicted=10 recent=0")
check("no recent eviction -> OK and verdict OK", grade(t0, "recent_evictions") == "value=0 limit=0 grade=OK" and run(t0)[1] == ("OK", "none"), run(t0)[1])
t1 = sub(t0, "cache=300 dirty=0 writeback=0 evicted=0 recent=0 name=debug.log-1.gz\nfc", "cache=300 dirty=0 writeback=0 evicted=0 recent=4 name=debug.log-1.gz\nfc")
check("a recent eviction in a file the node does not hold is not counted", grade(t1, "recent_evictions") == "value=0 limit=0 grade=OK", grade(t1, "recent_evictions"))
t1 = sub(t0, "evicted=1700 recent=0 name=postfiatd\nf ino=400 role=debug_log dir=d4 src=fd+dir nfd=2 deleted=0 size=2052096", "evicted=1700 recent=1 name=postfiatd\nf ino=400 role=debug_log dir=d4 src=fd+dir nfd=2 deleted=0 size=2052096")
check("one recent eviction in a mapped file -> WARN", grade(t1, "recent_evictions") == "value=1 limit=0 grade=WARN" and run(t1)[1] == ("WARN", "none"), grade(t1, "recent_evictions"))
t1 = sub(BASE, "evicted=50 recent=0 name=nudb.dat\nfc ino=201", "evicted=50 recent=7 name=nudb.dat\nfc ino=201")
check("the highest sample counts (7 in sample 1 against 5 in sample 3)", grade(t1, "recent_evictions") == "value=7 limit=0 grade=WARN", grade(t1, "recent_evictions"))

# refaults
T120 = sub(BASE, "@sample 3 t_ns=1120250000000", "@sample 3 t_ns=1120000000000")
check("refaults exactly 1 a second -> WARN", grade(sub(T120, "workingset_refault_file=1090", "workingset_refault_file=1120"), "refault_rate") == "value=1.000 pages=120 limit=1 grade=WARN")
check("refaults just under 1 a second -> OK", grade(sub(T120, "workingset_refault_file=1090", "workingset_refault_file=1119"), "refault_rate") == "value=0.992 pages=119 limit=1 grade=OK")
t = sub(BASE, "workingset_refault_file=1090", "workingset_refault_file=999")
check("refault counter going down -> UNKNOWN", grade(t, "refault_rate") == "value=- limit=1 grade=UNKNOWN" and run(t)[1] == ("UNKNOWN", "refault_rate"), grade(t, "refault_rate"))
t = sub(BASE, "workingset_refault_file=1000 workingset_activate_file=10 pgscan=5000 pgsteal=4000\nmi MemTotal=4000000 MemFree=90000", "workingset_refault_file=5000 workingset_activate_file=10 pgscan=5000 pgsteal=4000\nmi MemTotal=4000000 MemFree=90000")
check("refaults use the first and the last sample only", grade(t, "refault_rate") == "value=0.748 pages=90 limit=1 grade=OK", grade(t, "refault_rate"))

# dirty pages
check("dirty exactly 10 % -> OK", grade(sub(BASE, "file_dirty=45056 file_writeback=8192", "file_dirty=1110016 file_writeback=8192"), "dirty_backlog") == "value=10.00 sample=2 limit=10 grade=OK")
check("dirty one page over 10 % -> WARN", grade(sub(BASE, "file_dirty=45056 file_writeback=8192", "file_dirty=1114112 file_writeback=8192"), "dirty_backlog") == "value=10.04 sample=2 limit=10 grade=WARN")
check("writeback alone counts", grade(sub(BASE, "file_dirty=45056 file_writeback=8192", "file_dirty=0 file_writeback=1118208"), "dirty_backlog") == "value=10.00 sample=2 limit=10 grade=OK")
t = sub(BASE, "file=11182080 kernel=409600 shmem=40960", "file=0 kernel=409600 shmem=0")
check("a sample with no file cache is left out of the dirty check", grade(t, "dirty_backlog") == "value=0.26 sample=1 limit=10 grade=OK", grade(t, "dirty_backlog"))
check("... and makes reconcile UNKNOWN", grade(t, "reconcile") == "value=- limit=10 grade=UNKNOWN", grade(t, "reconcile"))

# fitting the sums to the cgroup figure
G1 = "size=1228800 via=direct cache=300 dirty=0 writeback=0 evicted=0 recent=0 name=debug.log-1.gz\nfc ino=100 pages=400"
check("listed exactly 90 % of the cgroup figure -> OK", grade(sub(BASE, G1, G1.replace("cache=300", "cache=150")), "reconcile") == "value=0 held_max=97.70@3 listed_min=90.00@1 limit=10 grade=OK",
      grade(sub(BASE, G1, G1.replace("cache=300", "cache=150")), "reconcile"))
check("listed one page under 90 % -> WARN", grade(sub(BASE, G1, G1.replace("cache=300", "cache=149")), "reconcile") == "value=1 held_max=97.70@3 listed_min=89.96@1 limit=10 grade=WARN",
      grade(sub(BASE, G1, G1.replace("cache=300", "cache=149")), "reconcile"))
C1 = "size=4096000 via=direct cache=950 dirty=1"
check("held exactly 110 % of the cgroup figure -> OK", grade(sub(BASE, C1, C1.replace("cache=950", "cache=1640")), "reconcile") == "value=0 held_max=110.00@1 listed_min=95.26@2 limit=10 grade=OK",
      grade(sub(BASE, C1, C1.replace("cache=950", "cache=1640")), "reconcile"))
check("held one page over 110 % -> WARN", grade(sub(BASE, C1, C1.replace("cache=950", "cache=1641")), "reconcile") == "value=1 held_max=110.04@1 listed_min=95.26@2 limit=10 grade=WARN",
      grade(sub(BASE, C1, C1.replace("cache=950", "cache=1641")), "reconcile"))
t = sub(sub(BASE, G1, G1.replace("cache=300", "cache=149")), "size=5000 via=direct cache=2 dirty", "size=5000 via=direct cache=0 dirty")
t = sub(t, "file=9469952", "file=10280960")
check("two samples outside are both counted", grade(t, "reconcile") == "value=2 held_max=89.95@3 listed_min=89.95@3 limit=10 grade=WARN", grade(t, "reconcile"))
t = sub(BASE, "shmem=40960 file_mapped=2867200 file_dirty=28672", "shmem=0 file_mapped=2867200 file_dirty=28672")
check("shmem is taken off the cgroup figure", "cgroup_file=2710 " in line(run(t)[0], "sum", "sample=1") and "cgroup_file=2700 " in line(out, "sum", "sample=1"))
t = sub(BASE, "role=binary dir=d3 src=map nfd=0 deleted=0 size=8192000 via=lower2 cache=300 dirty=0 writeback=0 evicted=1700 recent=0 name=postfiatd\nfc ino=400 pages=500",
        "role=binary dir=d3 src=dir nfd=0 deleted=0 size=8192000 via=lower2 cache=300 dirty=0 writeback=0 evicted=1700 recent=0 name=postfiatd\nfc ino=400 pages=500")
t2 = sub(BASE, "role=debug_log_old dir=d4 src=dir nfd=0 deleted=0 size=1228800 via=direct cache=300 dirty=0 writeback=0 evicted=0 recent=0 name=debug.log-1.gz\nf ino=100",
         "role=debug_log_old dir=d4 src=fd+dir nfd=1 deleted=0 size=1228800 via=direct cache=300 dirty=0 writeback=0 evicted=0 recent=0 name=debug.log-1.gz\nf ino=100")
check("a file opened during the run counts as held in its role from then on", "files=1 held=1 " in line(run(t2)[0], "role", "role=debug_log_old")
      and "held=2280 listed=2580" in line(run(t2)[0], "sum", "sample=1") and "held=2590 listed=2591" in line(run(t2)[0], "sum", "sample=2"), line(run(t2)[0], "role", "role=debug_log_old"))
check("held follows the sample's own source field", "held=1980 listed=2580" in line(run(t)[0], "sum", "sample=1"), line(run(t)[0], "sum", "sample=1"))
t = sub(BASE, "Buffers=40000 Cached=1000000", "Buffers=0 Cached=1000000")
check("host file cache = Cached + Buffers - Shmem", "host_file=249000 " in line(run(t)[0], "sum", "sample=1"), line(run(t)[0], "sum", "sample=1"))
t = sub(BASE, "Dirty=100 Writeback=0 Mapped=150000 Shmem=4000", "Dirty=100 Writeback=0 Mapped=150000 Shmem=0")
check("... Shmem taken off", "host_file=260000 " in line(run(t)[0], "sum", "sample=1"), line(run(t)[0], "sum", "sample=1"))

# fincore
t = sub(BASE, "fincore=present", "fincore=missing")
check("fincore missing -> that check UNKNOWN", grade(t, "fincore_crosscheck") == "value=- limit=8 grade=UNKNOWN")
check("fincore missing -> verdict keeps its grade and names the part", run(t)[1] == ("WARN", "fincore_crosscheck"), run(t)[1])
check("fincore missing, nothing else wrong -> OK with the part named",
      run(sub(t0, "fincore=present", "fincore=missing"))[1] == ("OK", "fincore_crosscheck") and
      run(sub(t0, "fincore=present", "fincore=missing"))[0][-1] == "verdict grade=OK unknown_parts=fincore_crosscheck")
t = sub(BASE, "@tools fincore=present\n", "")
check("no @tools line -> treated as not present", grade(t, "fincore_crosscheck") == "value=- limit=8 grade=UNKNOWN" and " fincore=-" in run(t)[0][0], run(t)[0][0])
check("fincore 9 pages off on a small file -> WARN", grade(sub(BASE, "fc ino=300 pages=308", "fc ino=300 pages=309"), "fincore_crosscheck") == "value=1 compared=16 missing=0 limit=8 grade=WARN")
check("fincore 9 pages under -> WARN", grade(sub(BASE, "fc ino=300 pages=308", "fc ino=300 pages=291"), "fincore_crosscheck") == "value=1 compared=16 missing=0 limit=8 grade=WARN")
check("fincore 10 pages off on a file of 940 pages -> WARN (1 % is 9)", grade(sub(BASE, "fc ino=200 pages=949", "fc ino=200 pages=950"), "fincore_crosscheck") == "value=1 compared=16 missing=0 limit=8 grade=WARN")
check("fincore could not count one file -> UNKNOWN", grade(sub(BASE, "fc ino=300 pages=308", "fc ino=300 pages=-"), "fincore_crosscheck") == "value=0 compared=15 missing=1 limit=8 grade=UNKNOWN")
check("a file without its fincore line -> UNKNOWN", grade(sub(BASE, "fc ino=300 pages=308\n", ""), "fincore_crosscheck") == "value=0 compared=15 missing=1 limit=8 grade=UNKNOWN")
check("the fincore line belongs to the next file line only", grade(sub(BASE, "fc ino=300 pages=308\n", "fc ino=999 pages=308\n"), "fincore_crosscheck") == "value=0 compared=15 missing=1 limit=8 grade=UNKNOWN")
t = sub(t0, "fc ino=300 pages=308", "fc ino=300 pages=309")
check("fincore disagreeing alone gives verdict WARN", run(t)[1] == ("WARN", "none"), run(t)[1])
t = sub(BASE, "fc ino=100 pages=10\nf ino=100 role=sqlite_db dir=d1 src=fd+dir nfd=1 deleted=0 size=40960 via=direct cache=10 dirty=0 writeback=0 evicted=0 recent=0 name=ledger.db\nfc ino=101 pages=20",
        "fc ino=100 pages=400\nf ino=100 role=sqlite_db dir=d1 src=fd+dir nfd=1 deleted=0 size=40960 via=direct cache=10 dirty=0 writeback=0 evicted=0 recent=0 name=ledger.db\nfc ino=101 pages=20")
check("two files with one inode number in two directories are kept apart", grade(t, "fincore_crosscheck") == "value=1 compared=16 missing=0 limit=8 grade=WARN", grade(t, "fincore_crosscheck"))
t = re.sub(r"(?m)^fc .*\n", "", BASE)
check("fincore present but no lines -> UNKNOWN", grade(t, "fincore_crosscheck") == "value=0 compared=0 missing=16 limit=8 grade=UNKNOWN", grade(t, "fincore_crosscheck"))

# command line
def cli(text=None, args=None):
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "in.txt")
        if text is not None:
            open(p, "w").write(text)
        r = subprocess.run([sys.executable, os.path.join(TOOL, "pagecache.py")] + (args if args is not None else [p]),
                           capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr


rc, so, se = cli(BASE)
check("exit 1 on WARN, output equals the expected file", rc == 1 and so.splitlines() == EXP, rc)
check("exit 0 on OK", cli(t0)[0] == 0)
check("exit 2 on UNKNOWN", cli(sub(BASE, "@end\n", ""))[0] == 2)
rc, so, se = cli(None)
check("exit 3 and a message when the file is missing", rc == 3 and so == "" and se.startswith("cannot read "), (rc, se))
check("exit 3 without an argument", cli(None, [])[0] == 3)
check("an empty file is UNKNOWN", cli("")[0] == 2)

# ---- part 3: the collector's own code on a made-up /proc tree
SRC = open(os.path.join(TOOL, "host-collect.py")).read()
check("collector ends with the call of main()", SRC.endswith("\n\nmain()\n"))


class Shim:
    """os for the collector: /proc/PID/fd links are plain links here, so stat
    follows a table instead; .cs and .fc helper files are hidden from listings."""
    def __init__(self, fddir, back):
        self.fddir, self.back = fddir, back

    def __getattr__(self, n):
        return getattr(os, n)

    def stat(self, p, **kw):
        if os.path.dirname(p) == self.fddir:
            b = self.back.get(os.path.basename(p))
            if b is None:
                raise OSError(2, "gone")
            return os.stat(b)
        return os.stat(p, **kw)

    def listdir(self, p):
        return [x for x in os.listdir(p) if not x.endswith((".cs", ".fc"))]


def put(path, size, cs=None, fc=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\0" * size)
    if cs is not None:
        open(path + ".cs", "w").write(cs)
    if fc is not None:
        open(path + ".fc", "w").write(fc)


def tree(td, upper=True, mountinfo=True):
    R = os.path.join(td, "root")
    pr = R + "/proc/7"
    rt = pr + "/root"
    os.makedirs(pr + "/fd")
    put(rt + "/data/db/ledger.db", 8192)
    put(rt + "/data/db/ledger.db-wal", 12288)
    put(rt + "/data/db/ledger.db-shm", 32768)
    put(rt + "/data/db/private-name.txt", 10, "1 0 0 0 0", "1")
    os.makedirs(rt + "/data/db/subdir")
    os.symlink("../../usr/lib/other.bin", rt + "/data/db/link.db")
    put(rt + "/data/log/debug.log", 5000)
    put(rt + "/data/log/debug.log-20260101.gz", 900)          # no .cs: cannot be asked
    put(rt + "/etc/conf.cfg", 100)
    put(rt + "/usr/bin/postfiatd", 20000)
    put(rt + "/usr/lib/libc.so.6", 9000)
    put(rt + "/usr/lib/other.bin", 4096)
    put(td + "/aside/gone.db", 4096)
    lib = "/U" if upper else "/L1"
    put(R + "/L2/usr/bin/postfiatd", 20000, "3 0 0 2 0", "3")
    put(R + lib + "/usr/lib/libc.so.6", 9000, "2 0 0 1 0", "2")
    os.makedirs(R + "/L1/usr/bin", exist_ok=True)
    back = {"3": rt + "/data/db/ledger.db", "4": rt + "/data/db/ledger.db", "5": rt + "/data/db/ledger.db-wal",
            "6": rt + "/data", "7": rt + "/data/log/debug.log", "8": rt + "/data/db/ledger.db-shm",
            "9": rt + "/etc/conf.cfg", "10": td + "/aside/gone.db", "11": None, "12": rt + "/data/db/ledger.db",
            "13": rt + "/data/db/subdir"}
    link = {"3": "/data/db/ledger.db", "4": "/data/db/ledger.db", "5": "/data/db/ledger.db-wal", "6": "socket:[1]",
            "7": "/data/log/debug.log", "8": "/data/db/ledger.db-shm", "9": "/etc/conf.cfg",
            "10": "/data/db/gone.db (deleted)", "11": "/data/db/vanished", "12": "pipe:[5]", "13": "/data/db/subdir"}
    for n, t in link.items():
        os.symlink(t, pr + "/fd/" + n)
    for n, cs, fc in [("3", "2 1 0 0 0", "2"), ("5", "3 2 1 0 0", "3"), ("7", "2 1 0 0 4", None),
                      ("8", "8 5 0 0 0", "20"), ("10", "1 0 0 0 0", "1")]:
        open(pr + "/fd/" + n + ".cs", "w").write(cs)
        if fc:
            open(pr + "/fd/" + n + ".fc", "w").write(fc)
    ino = {k: os.stat(v).st_ino for k, v in [("bin", rt + "/usr/bin/postfiatd"), ("lib", rt + "/usr/lib/libc.so.6"),
                                             ("shm", rt + "/data/db/ledger.db-shm"), ("db", rt + "/data/db/ledger.db"),
                                             ("wal", rt + "/data/db/ledger.db-wal"), ("log", rt + "/data/log/debug.log"),
                                             ("cfg", rt + "/etc/conf.cfg"), ("gone", td + "/aside/gone.db"),
                                             ("priv", rt + "/data/db/private-name.txt"),
                                             ("old", rt + "/data/log/debug.log-20260101.gz"),
                                             ("oth", rt + "/usr/lib/other.bin")]}
    open(pr + "/maps", "w").write("".join([
        "55d0-55d1 r--p 00000000 00:32 %d                    /usr/bin/postfiatd\n" % ino["bin"],
        "55d1-55d2 r-xp 00001000 00:32 %d                    /usr/bin/postfiatd\n" % ino["bin"],
        "55d3-55d4 rw-p 00000000 00:00 0                     [heap]\n",
        "7f00-7f01 rw-p 00000000 00:00 0 \n",
        "7f01-7f02 r--p 00000000 00:32 %d                    /usr/lib/libc.so.6\n" % ino["lib"],
        "7f02-7f03 rw-s 00000000 08:01 %d                    /data/db/ledger.db-shm\n" % ino["shm"],
        "7f03-7f04 r--p 00000000 00:32 %d                    /usr/lib/other.bin\n" % (ino["oth"] + 1),
        "7f04-7f05 r--p 00000000 00:32 77                    /usr/lib/not-there.so\n",
        "7f05-7f06 r--p 00000000 00:32 %d                    /data/db/ledger.db-wal (deleted)\n" % ino["wal"],
        "7f06-7f07 rw-s 00000000 00:01 5                     /dev/zero\n"]))
    open(pr + "/cgroup", "w").write("1:name=x:/no\n0::/docker/abc\n")
    if mountinfo:
        open(pr + "/mountinfo", "w").write(
            "100 50 0:50 / / rw,relatime - overlay overlay rw,lowerdir=/L1:/L2%s,workdir=/W\n"
            "101 100 8:1 /vol /data rw - ext4 /dev/x rw\n"
            "102 100 0:5 / /proc rw - proc proc rw\nshort line\n" % (",upperdir=/U" if upper else ""))
    os.makedirs(R + "/sys/fs/cgroup/docker/abc")
    open(R + "/sys/fs/cgroup/docker/abc/memory.stat", "w").write(
        "anon 4096\nfile 81920\nkernel 1\nshmem 0\nfile_mapped 2\nfile_dirty 3\nfile_writeback 4\ninactive_file 5\n"
        "active_file 6\nextra 99\nworkingset_refault_file 7\nworkingset_activate_file 8\npgscan 9\npgsteal 10\n")
    open(R + "/proc/meminfo", "w").write(
        "MemTotal:        4000 kB\nMemFree:         100 kB\nMemAvailable:    200 kB\nBuffers:          10 kB\n"
        "Cached:          500 kB\nSwapCached:        1 kB\nActive(file):     50 kB\nInactive(file):  450 kB\n"
        "Unevictable:       0 kB\nDirty:             7 kB\nWriteback:         0 kB\nMapped:           30 kB\nShmem:             2 kB\n")
    open(R + "/seq", "w").write("700\n")
    open(R + "/t_ns", "w").write("5000")
    return R, pr, back, ino


def collect(td, R, pr, back, n=2, env=None, patch=None):
    old_env, old_argv = dict(os.environ), sys.argv
    os.environ.update({"ROOT": R, "PID": "7"})
    os.environ.pop("STEP", None)
    os.environ.pop("FINCORE", None)
    os.environ.update(env or {})
    sys.argv = ["collector", str(n), "0"]
    ns = {"__name__": "collector"}
    err = io.StringIO()
    try:
        exec(compile(SRC[:-len("main()\n")], "host-collect.py", "exec"), ns)
        ns["os"] = Shim(pr + "/fd", back)
        ns["emit"] = lambda s: ns["OUT"].append(s)
        if patch:
            patch(ns)
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            ns["main"]()
    finally:
        os.environ.clear()
        os.environ.update(old_env)
        sys.argv = old_argv
    return ns["OUT"], err.getvalue(), ns


with tempfile.TemporaryDirectory() as td:
    R, pr, back, ino = tree(td)
    step = td + "/step.sh"
    open(step, "w").write("echo 9000 > '%s/t_ns'\necho 701 > '%s/seq'\necho '4 0 0 0 0' > '%s/fd/3.cs'\n"
                          "rm '%s/root/data/db/private-name.txt' '%s/root/data/db/private-name.txt.cs'\n"
                          "echo x > '%s/root/data/db/new file.bin'; echo '1 0 0 0 0' > '%s/root/data/db/new file.bin.cs'\n"
                          % (R, R, pr, pr, pr, pr, pr))
    stub = td + "/fincore"
    open(stub, "w").write('#!/bin/sh\n[ "$1 $2 $3 $4" = "--raw --noheadings --output PAGES" ] || exit 9\ncat "$5.fc" 2>/dev/null || exit 1\n')
    os.chmod(stub, 0o755)
    O, err, ns = collect(td, R, pr, back, env={"STEP": step, "FINCORE": stub})
    newino = os.stat(pr + "/root/data/db/new file.bin").st_ino
    want = """@begin collector=1 kernel=test page=4096 n=2 interval=0 method=cachestat
@tools fincore=present
@overlay mounts=1 layers=3
@container before StartedAt=test RestartCount=0
@sample 1 t_ns=5000
fc ino=%(db)d pages=2
f ino=%(db)d role=sqlite_db dir=d1 src=fd+dir nfd=2 deleted=0 size=8192 via=direct cache=2 dirty=1 writeback=0 evicted=0 recent=0 name=ledger.db
fc ino=%(wal)d pages=3
f ino=%(wal)d role=sqlite_wal dir=d1 src=fd+map+dir nfd=1 deleted=0 size=12288 via=direct cache=3 dirty=2 writeback=1 evicted=0 recent=0 name=ledger.db-wal
fc ino=%(log)d pages=-
f ino=%(log)d role=debug_log dir=d2 src=fd+dir nfd=1 deleted=0 size=5000 via=direct cache=2 dirty=1 writeback=0 evicted=0 recent=4 name=debug.log
fc ino=%(shm)d pages=20
f ino=%(shm)d role=sqlite_shm dir=d1 src=fd+map+dir nfd=1 deleted=0 size=32768 via=direct cache=8 dirty=5 writeback=0 evicted=0 recent=0 name=ledger.db-shm
x ino=%(cfg)d role=other dir=d3 src=fd+dir nfd=1 deleted=0 size=100 via=overlay reason=overlay name=o1
fc ino=%(gone)d pages=1
f ino=%(gone)d role=sqlite_db dir=d1 src=fd nfd=1 deleted=1 size=4096 via=direct cache=1 dirty=0 writeback=0 evicted=0 recent=0 name=gone.db
fc ino=%(bin)d pages=3
f ino=%(bin)d role=binary dir=d4 src=map nfd=0 deleted=0 size=20000 via=lower2 cache=3 dirty=0 writeback=0 evicted=2 recent=0 name=postfiatd
fc ino=%(lib)d pages=2
f ino=%(lib)d role=library dir=d5 src=map nfd=0 deleted=0 size=9000 via=upper cache=2 dirty=0 writeback=0 evicted=1 recent=0 name=libc.so.6
fc ino=%(priv)d pages=1
f ino=%(priv)d role=other dir=d1 src=dir nfd=0 deleted=0 size=10 via=direct cache=1 dirty=0 writeback=0 evicted=0 recent=0 name=o2
fc ino=%(old)d pages=-
x ino=%(old)d role=debug_log_old dir=d2 src=dir nfd=0 deleted=0 size=900 via=direct reason=nosys name=debug.log-20260101.gz
scan unreadable=4 dir_skipped=0
cg anon=4096 file=81920 kernel=1 shmem=0 file_mapped=2 file_dirty=3 file_writeback=4 inactive_file=5 active_file=6 workingset_refault_file=7 workingset_activate_file=8 pgscan=9 pgsteal=10
mi MemTotal=4000 MemFree=100 MemAvailable=200 Buffers=10 Cached=500 SwapCached=1 Active(file)=50 Inactive(file)=450 Dirty=7 Writeback=0 Mapped=30 Shmem=2
led 700
@done 1 t_ns=5001
@sample 2 t_ns=9000
fc ino=%(db)d pages=2
f ino=%(db)d role=sqlite_db dir=d1 src=fd+dir nfd=2 deleted=0 size=8192 via=direct cache=4 dirty=0 writeback=0 evicted=0 recent=0 name=ledger.db
fc ino=%(wal)d pages=3
f ino=%(wal)d role=sqlite_wal dir=d1 src=fd+map+dir nfd=1 deleted=0 size=12288 via=direct cache=3 dirty=2 writeback=1 evicted=0 recent=0 name=ledger.db-wal
fc ino=%(log)d pages=-
f ino=%(log)d role=debug_log dir=d2 src=fd+dir nfd=1 deleted=0 size=5000 via=direct cache=2 dirty=1 writeback=0 evicted=0 recent=4 name=debug.log
fc ino=%(shm)d pages=20
f ino=%(shm)d role=sqlite_shm dir=d1 src=fd+map+dir nfd=1 deleted=0 size=32768 via=direct cache=8 dirty=5 writeback=0 evicted=0 recent=0 name=ledger.db-shm
x ino=%(cfg)d role=other dir=d3 src=fd+dir nfd=1 deleted=0 size=100 via=overlay reason=overlay name=o1
fc ino=%(gone)d pages=1
f ino=%(gone)d role=sqlite_db dir=d1 src=fd nfd=1 deleted=1 size=4096 via=direct cache=1 dirty=0 writeback=0 evicted=0 recent=0 name=gone.db
fc ino=%(bin)d pages=3
f ino=%(bin)d role=binary dir=d4 src=map nfd=0 deleted=0 size=20000 via=lower2 cache=3 dirty=0 writeback=0 evicted=2 recent=0 name=postfiatd
fc ino=%(lib)d pages=2
f ino=%(lib)d role=library dir=d5 src=map nfd=0 deleted=0 size=9000 via=upper cache=2 dirty=0 writeback=0 evicted=1 recent=0 name=libc.so.6
fc ino=%(new)d pages=-
f ino=%(new)d role=other dir=d1 src=dir nfd=0 deleted=0 size=2 via=direct cache=1 dirty=0 writeback=0 evicted=0 recent=0 name=o3
fc ino=%(old)d pages=-
x ino=%(old)d role=debug_log_old dir=d2 src=dir nfd=0 deleted=0 size=900 via=direct reason=nosys name=debug.log-20260101.gz
scan unreadable=4 dir_skipped=0
cg anon=4096 file=81920 kernel=1 shmem=0 file_mapped=2 file_dirty=3 file_writeback=4 inactive_file=5 active_file=6 workingset_refault_file=7 workingset_activate_file=8 pgscan=9 pgsteal=10
mi MemTotal=4000 MemFree=100 MemAvailable=200 Buffers=10 Cached=500 SwapCached=1 Active(file)=50 Inactive(file)=450 Dirty=7 Writeback=0 Mapped=30 Shmem=2
led 701
@done 2 t_ns=9001
@container after StartedAt=test RestartCount=0
@end""" % dict(ino, new=newino)
    want = want.splitlines()
    check("collector: number of lines", len(O) == len(want), "%d != %d" % (len(O), len(want)))
    for n, w in enumerate(want):
        check("collector line %d: %s" % (n + 1, re.sub(r"ino=\d+", "ino=N", w)[:70]), n < len(O) and O[n] == w, O[n] if n < len(O) else "missing")
    check("collector: no path, private name or directory name is printed",
          not any(s in "\n".join(O) for s in ("private", "/data", "/usr", "/etc", "/L2", "/U", td, "new file")))
    check("collector: the hash on stderr is the hash of what was printed",
          err == "host_sha256 %s\n" % hashlib.sha256(("\n".join(O) + "\n").encode()).hexdigest(), err)
    d = pc.parse("\n".join(O) + "\n")
    r = pc.analyze(d)
    check("collector output is read by the tool without a bad line", d["bad"] == 0 and not r["core"], (d["bad"], r["core"]))
    rr = {c[0]: c for c in r["checks"]}
    check("... and graded UNKNOWN for what could not be read", rr.get("residency_read", ())[1:] == ("value=12", "limit=0", "UNKNOWN"), rr.get("residency_read"))
    check("... with the fincore count compared where there is one", rr.get("fincore_crosscheck", ("", ""))[1] == "value=2 compared=13 missing=3", rr.get("fincore_crosscheck"))

    class Flaky(Shim):
        """The debug log goes away between being found and being asked."""
        calls = 0

        def stat(self, p, **kw):
            if p == pr + "/fd/7":
                Flaky.calls += 1
                if Flaky.calls == 2:
                    raise OSError(2, "gone")
            return Shim.stat(self, p, **kw)

    def flaky(ns):
        ns["os"] = Flaky(pr + "/fd", back)
    O2, err, ns = collect(td, R, pr, back, n=1, env={"FINCORE": stub}, patch=flaky)
    check("collector: a file that goes away while being looked at gets a short x line",
          "x ino=%d role=debug_log dir=d2 name=debug.log reason=stat" % ino["log"] in O2 and not any(x.startswith("f ino=%d " % ino["log"]) for x in O2),
          [x for x in O2 if "debug.log" in x])
    d2 = pc.parse("\n".join(O2) + "\n")
    check("... which the tool reads as one more unread file", d2["bad"] == 0 and sum(len(s["x"]) for s in d2["samples"]) == 3, d2["bad"])

with tempfile.TemporaryDirectory() as td:
    R, pr, back, ino = tree(td, upper=False)
    O, err, ns = collect(td, R, pr, back, n=1)
    check("collector: fincore not installed is said", O[1] == "@tools fincore=missing" and not any(x.startswith("fc ") for x in O), O[1])
    check("collector: without an upper layer the first lower layer is lower1",
          any(x.startswith("f ino=%d role=library dir=d5 src=map nfd=0 deleted=0 size=9000 via=lower1 cache=2 " % ino["lib"]) for x in O)
          and any(" via=lower2 cache=3 " in x for x in O) and O[2] == "@overlay mounts=1 layers=2", O[2])
    check("collector: one sample has no step and one @done", sum(1 for x in O if x.startswith("@done")) == 1 and O[-1] == "@end")

    def cap(ns):
        ns["DIR_CAP"] = 2
    O, err, ns = collect(td, R, pr, back, n=1, patch=cap)
    check("collector: a directory over the cap is cut and counted", "scan unreadable=4 dir_skipped=2" in O and not any("name=o2" in x for x in O), [x for x in O if x.startswith("scan")])
    os.remove(R + "/sys/fs/cgroup/docker/abc/memory.stat")
    os.remove(R + "/proc/meminfo")
    os.remove(R + "/seq")
    os.remove(pr + "/maps")
    O, err, ns = collect(td, R, pr, back, n=1)
    check("collector: missing cgroup, meminfo, ledger and maps are said", "cg missing" in O and "mi missing" in O and "led " in O and "maps missing" in O
          and "scan unreadable=1 dir_skipped=0" in O, [x for x in O if x[:2] in ("cg", "mi", "le", "ma", "sc")])
    open(R + "/proc/meminfo", "w").write("MemTotal: 1 kB\n")
    os.remove(pr + "/cgroup")
    shutil.rmtree(pr + "/fd")
    O, err, ns = collect(td, R, pr, back, n=1)
    check("collector: a short meminfo, no cgroup file and no fd list are said", "mi missing" in O and "cg missing" in O and "fds missing" in O
          and not any(x.startswith(("f ", "x ")) for x in O), O)
with tempfile.TemporaryDirectory() as td:
    R, pr, back, ino = tree(td, mountinfo=False)
    O, err, ns = collect(td, R, pr, back, n=1)
    check("collector: no mountinfo is said and files are asked where they are", O[2] == "@overlay missing"
          and any(x.startswith("x ino=%d role=binary" % ino["bin"]) and "via=direct reason=nosys" in x for x in O), O[2])
    rl = ns["role"]
    for nm, want in [("nudb.dat", "store_dat"), ("nudb.key", "store_key"), ("nudb.log", "store_log"), ("ledger.db", "sqlite_db"),
                     ("a.db-wal", "sqlite_wal"), ("a.db-shm", "sqlite_shm"), ("a.db-journal", "sqlite_journal"),
                     ("debug.log", "debug_log"), ("debug.log-20261230-180001", "debug_log_old"), ("debug.log.1.gz", "debug_log_old"),
                     ("debug.log extra", None), ("libstdc++.so.6.0.33", "library"), ("libm.so", "library"), ("x.so.conf", None),
                     ("postfiatd", "binary"), ("rippled", "binary"), ("validators.txt", None), ("nudb.dat.bak", None), ("db", None)]:
        check("collector: role of %s is %s" % (nm, want), rl(nm) == want, rl(nm))
    kv = ns["kv"]
    p = td + "/kv"
    open(p, "w").write("a 1\nb 2 x\nc\n")
    check("collector: key lines are picked in the asked order", kv(p, ("b", "a"), " ") == " b=2 a=1" and kv(p, ("a", "c"), " ") is None and kv(td + "/none", ("a",), " ") is None)

# ---- part 4: the awk recount agrees with the tool
def compare(text):
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "in.txt")
        open(p, "w").write(text)
        r = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), p], capture_output=True, text=True,
                           env=dict(os.environ, TOOL_DIR=TOOL))
        return r.returncode, r.stdout.splitlines()


rc, lines = compare(BASE)
check("awk recount of the fixture: every figure matches", rc == 0 and lines[-1] == "figures=64 mismatches=0", lines[-1] if lines else rc)
for want in ["held.1 tool=2280 awk=2280", "listed.3 tool=2249 awk=2249", "cover_lo.3 tool=97.70 awk=97.70", "cover_hi.2 tool=95.26 awk=95.26",
             "node_of_host.3 tool=0.90 awk=0.90", "role_share_last.store_dat tool=40.87 awk=40.87", "file_pct_last.d2/200 tool=93.81 awk=93.81",
             "store_cached tool=93.47 awk=93.47", "recent_evictions tool=5 awk=5", "refault_pages tool=90 awk=90",
             "dirty_backlog tool=0.48 awk=0.48", "reconcile_out tool=0 awk=0", "elapsed_s tool=120.250 awk=120.250", "ledgers tool=39 awk=39"]:
    check("awk recount: " + want, "MATCH    " + want in lines)
rc, lines = compare(sub(BASE, G1, G1.replace("cache=300", "cache=149")))
check("awk recount of a changed fixture also matches (reconcile_out 1)", rc == 0 and "MATCH    reconcile_out tool=1 awk=1" in lines, lines[-1] if lines else rc)
rc, lines = compare(sub(BASE, F2, X))
check("awk recount sees an unread file as the tool does", rc == 0 and "MATCH    x_lines tool=nonzero awk=nonzero" in lines, lines[-1] if lines else rc)

print("checks=%d failed=%d" % (N[0], N[1]))
sys.exit(1 if N[1] else 0)
