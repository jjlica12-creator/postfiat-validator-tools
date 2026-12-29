#!/usr/bin/env python3
"""Self-test for filewrites.py, host-collect.sh and compare.sh. One line per check,
with the expected value on PASS lines. Expected values were worked out by hand
from fixtures/base.txt and the MINI text below (see fixtures/EXPECTED.md).
Use: python3 selftest.py
TOOL_DIR=<dir> tests the copies of the tool and collector in <dir> (mutants.py)."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, DIR)
import filewrites as T  # noqa: E402

BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
MINI = """@begin collector=1 kernel=test n=2 interval=10
@container before StartedAt=a RestartCount=0
@sample 1 t_ns=5000000000
p 100 2000 10 20 0 8192 0
f 3 0102001 500 8 11 500 8 /l/debug.log
f 4 0100002 0 8 12 4096 8 /d/nudb.key
o 5 04002 socket
q 100 2000 10 20 0 8192 0 5000100000
led 100
@sample 2 t_ns=15000000000
p 130 9000 13 26 0 20480 0
f 3 0102001 1500 8 11 1500 8 /l/debug.log
f 4 0100002 0 8 12 4096 8 /d/nudb.key
o 5 04002 socket
q 130 9000 13 26 0 20480 0 15000100000
led 104
@container after StartedAt=a RestartCount=0
@end
"""
P2, Q2 = "p 130 9000 13 26 0 20480 0", "q 130 9000 13 26 0 20480 0 15000100000"
LOG1, LOG2 = "f 3 0102001 500 8 11 500 8 /l/debug.log", "f 3 0102001 1500 8 11 1500 8 /l/debug.log"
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
    """Value of key= in the first line that starts with prefix ('path=' takes the rest)."""
    for ln in lines:
        if ln.startswith(prefix):
            if key == "path":
                return ln.split(" path=", 1)[1]
            for w in ln.split(" path=")[0].split():
                if w.startswith(key + "="):
                    return w.split("=", 1)[1]
    return None


def row(lines, prefix, keys):
    return " ".join(str(get(lines, prefix, k)) for k in keys.split())


def swap(text, old, new, count=1):
    assert text.count(old) >= 1, old
    return text.replace(old, new, count)


def grade(lines, name):
    return get(lines, "check name=%s " % name, "grade")


# ---------------------------------------------------------------- base fixture
out, code = run(BASE)
check("base: exit code (WATCH)", code, 1)
check("base: window", out[1], "window samples=3 expected=3 elapsed_s=121.250 ledgers=40 first_ledger=500 last_ledger=540")
check("base: descriptors, first sample", out[2], "descriptors sample=first total=18 files=12 anon_inode=2 pipe=1 socket=3")
check("base: descriptors, last sample", out[3], "descriptors sample=last total=19 files=12 anon_inode=2 pipe=1 socket=4")
FK = "kind life deleted fds append size_first size_last grown shrunk net alloc_grown alloc_net pos_delta per_ledger share"
for fid, want, path in (
        ("8:101", "log persistent 0 1 1 1000 6000 5000 0 5000 4096 4096 5000 125.0 14.15", "/var/log/postfiatd/debug.log"),
        ("8:102", "sqlite-db persistent 0 1 0 8192 12288 4096 0 4096 4096 4096 n/a 102.4 11.59", "/var/lib/postfiatd/db/ledger.db"),
        ("8:103", "sqlite-wal persistent 0 1 0 4000 4000 8000 8000 0 8192 0 n/a 200.0 22.63", "/var/lib/postfiatd/db/ledger.db-wal"),
        ("8:104", "sqlite-shm persistent 0 1 0 32768 32768 0 0 0 0 0 n/a 0.0 0.00", "/var/lib/postfiatd/db/ledger.db-shm"),
        ("8:105", "nudb-data persistent 0 1 1 10000 21000 11000 0 11000 12288 12288 0 275.0 31.12", "/var/lib/postfiatd/db/nudb/a/nudb.dat"),
        ("8:106", "nudb-key persistent 0 1 0 8192 8192 0 0 0 0 0 n/a 0.0 0.00", "/var/lib/postfiatd/db/nudb/a/nudb.key"),
        ("8:107", "nudb-log persistent 0 1 1 0 0 2048 2048 0 4096 0 0 51.2 5.79", "/var/lib/postfiatd/db/nudb/a/nudb.log"),
        ("8:108", "sqlite-db persistent 0 2 0 4096 4096 0 0 0 0 0 n/a 0.0 0.00", "/var/lib/postfiatd/db/wallet.db"),
        ("8:109", "other closed 1 1 0 500 300 0 200 -200 0 0 n/a 0.0 0.00", "/var/lib/x/old file.tmp"),
        ("8:110", "log closed 0 1 1 700 900 200 0 200 0 0 200 5.0 0.57", "/var/log/postfiatd/audit.log"),
        ("8:120", "nudb-data opened 0 1 1 92 5092 5000 0 5000 4096 4096 0 125.0 14.15", "/var/lib/postfiatd/db/nudb/b/nudb.dat"),
        ("8:131", "log opened 0 1 1 50 50 0 0 0 0 0 0 0.0 0.00", "/var/log/postfiatd/audit.log"),
        ("9:5", "other transient 0 1 0 100 100 0 0 0 0 0 n/a 0.0 0.00", "/tmp/scratch.bin"),
        ("5:5", "device persistent 0 1 0 0 0 0 0 0 0 0 n/a 0.0 n/a", "/dev/null")):
    check("base: file %s (%s)" % (fid, FK), row(out, "file id=%s " % fid, FK), want)
    check("base: file %s path" % fid, get(out, "file id=%s " % fid, "path"), path)
check("base: file order is by growth, then path, then id",
      [get([ln], "file ", "id") for ln in out if ln.startswith("file ")],
      ["8:105", "8:103", "8:120", "8:101", "8:102", "8:107", "8:110", "5:5", "9:5", "8:104", "8:106", "8:108", "8:109", "8:131"])
KK = "files grown shrunk net alloc_grown alloc_net per_ledger share"
for k, want in (("log", "3 5200 0 5200 4096 4096 130.0 14.71"), ("sqlite-db", "2 4096 0 4096 4096 4096 102.4 11.59"),
                ("sqlite-wal", "1 8000 8000 0 8192 0 200.0 22.63"), ("sqlite-shm", "1 0 0 0 0 0 0.0 0.00"),
                ("nudb-data", "2 16000 0 16000 16384 16384 400.0 45.27"), ("nudb-key", "1 0 0 0 0 0 0.0 0.00"),
                ("nudb-log", "1 2048 2048 0 4096 0 51.2 5.79"), ("other", "2 0 200 -200 0 0 0.0 0.00")):
    check("base: kind %s (%s)" % (k, KK), row(out, "kind name=%s " % k, KK), want)
check("base: kind lines in the fixed order, no device line",
      [get([ln], "kind ", "name") for ln in out if ln.startswith("kind ")],
      ["log", "sqlite-db", "sqlite-wal", "sqlite-shm", "nudb-data", "nudb-key", "nudb-log", "other"])
check("base: total", [ln for ln in out if ln.startswith("total ")][0],
      "total files=13 grown=35344 shrunk=10248 net=25096 alloc_grown=36864 alloc_net=24576 per_ledger=883.6")
check("base: process", [ln for ln in out if ln.startswith("process ")][0],
      "process rchar=1100 wchar=90000 syscr=11 syscw=420 read_bytes=0 write_bytes=81920 cancelled_write_bytes=0")
check("base: process_lo (first q to last p)", [ln for ln in out if ln.startswith("process_lo ")][0],
      "process_lo rchar=1100 wchar=89900 syscr=11 syscw=419 read_bytes=0 write_bytes=77824 cancelled_write_bytes=0")
check("base: process_hi (first p to last q)", [ln for ln in out if ln.startswith("process_hi ")][0],
      "process_hi rchar=1100 wchar=90200 syscr=11 syscw=421 read_bytes=0 write_bytes=86016 cancelled_write_bytes=0")
check("base: reconcile", [ln for ln in out if ln.startswith("reconcile ")][0],
      "reconcile grown=35344 write_bytes=81920 visible_pct=43.14 not_visible=46576 not_visible_pct=56.86 visible_pct_lo=41.09 "
      "visible_pct_hi=45.42 alloc_grown_pct=45.00 write_bytes_of_wchar_pct=91.02 write_bytes_per_ledger=2048.0")
check("base: lifecycle", [ln for ln in out if ln.startswith("lifecycle ")][0],
      "lifecycle persistent=8 opened=2 closed=2 transient=1 replaced_paths=1 gone_lines=1")
check("base: checks", [ln for ln in out if ln.startswith("check ")], [
    "check name=complete grade=OK samples=3 expected=3 end=1 unreadable=0",
    "check name=restart grade=OK before_equals_after=1",
    "check name=counters grade=OK backward_steps=0",
    "check name=descriptors grade=WATCH gone_lines=1",
    "check name=stable_set grade=WATCH opened=2 closed=2 transient=1 replaced_paths=1",
    "check name=append grade=OK append_files=6 position_past_size=0",
    "check name=coverage grade=OK grown=35344 write_bytes_hi=86016",
    "check name=ledgers grade=OK ledgers=40"])
check("base: overall", out[-1], "overall WATCH reasons=descriptors,stable_set")
check("base: first line names the tool version", out[0], "filewrites 1.0")

# ------------------------------------------------- variations of the base fixture
t = swap(BASE, "f 11 02500002 0 8 108 4096 8 /var/lib/postfiatd/db/wallet.db\nf 13", "f 11 02500002 0 8 108 5000 16 /var/lib/postfiatd/db/wallet.db\nf 13")
o, c = run(t)
check("two descriptors on one file, sizes differ within a sample: the last line read counts (grown, alloc_grown, size_last)",
      row(o, "file id=8:108 ", "grown alloc_grown size_last fds"), "904 4096 5000 2")
t = swap(BASE, "f 4 02500002 0 8 102 8192 16 /var/lib/postfiatd/db/ledger.db\nf 5 02500002 0 8 103 12000", "f 5 02500002 0 8 103 12000")
o, c = run(t)
check("file not seen in the middle sample: growth is taken between its two sightings",
      row(o, "file id=8:102 ", "life grown alloc_grown size_first size_last"), "persistent 4096 4096 8192 12288")
check("... and the total is unchanged", get(o, "total ", "grown"), "35344")
t = swap(BASE, "f 0 0100002 0 5 5 0 0 /dev/null\nf 3 0102001 6000", "f 0 0100002 0 5 5 77 8 /dev/null\nf 3 0102001 6000")
o, c = run(t)
check("growth of a device node is shown on its line but not in the totals",
      (row(o, "file id=5:5 ", "grown share"), get(o, "total ", "grown"), get(o, "total ", "files")), ("77 n/a", "35344", "13"))
t = swap(BASE, "f 14 0100002 0 9 5 100 8 /tmp/scratch.bin", "f 14 0100002 0 5 5 100 8 /tmp/scratch.bin")
o, c = run(t)
check("same device and inode as another line: one file (the device number is part of the identity)",
      (get(o, "total ", "files"), get(o, "lifecycle ", "transient"), get(o, "file id=5:5 ", "shrunk")), ("12", "0", "100"))
t = swap(BASE, "f 16 0102001 50 8 131 50 8 /var/log/postfiatd/audit.log", "f 16 0102001 50 8 131 50 8 /var/log/postfiatd/audit2.log")
o, c = run(t)
check("a new inode under another path is not a replaced path", get(o, "lifecycle ", "replaced_paths"), "0")
check("... stable_set is still WATCH for the opened and closed files", get(o, "check name=stable_set ", "grade"), "WATCH")
t = swap(BASE, "f 12 0100002 0 8 109 500 8 /var/lib/x/old file.tmp (deleted)", "f 12 0100002 0 8 109 500 8 /var/lib/x/old file.tmp")
o, c = run(t)
check("deleted mark is taken from the last sighting", get(o, "file id=8:109 ", "deleted"), "1")
t = BASE.replace("/var/lib/x/old file.tmp (deleted)", "/var/lib/x/old file.tmp (deleted) x")
o, c = run(t)
check("'(deleted)' counts only at the end of the path", row(o, "file id=8:109 ", "deleted path"), "0 /var/lib/x/old file.tmp (deleted) x")

# ------------------------------------------------------------------ MINI: all OK
out, code = run(MINI)
check("mini: exit code (OK)", code, 0)
check("mini: overall", out[-1], "overall OK reasons=none")
check("mini: window", out[1], "window samples=2 expected=2 elapsed_s=10.000 ledgers=4 first_ledger=100 last_ledger=104")
check("mini: log file", row(out, "file id=8:11 ", FK), "log persistent 0 1 1 500 1500 1000 0 1000 0 0 1000 250.0 100.00")
check("mini: key file", row(out, "file id=8:12 ", FK), "nudb-key persistent 0 1 0 4096 4096 0 0 0 0 0 n/a 0.0 0.00")
check("mini: reconcile", [ln for ln in out if ln.startswith("reconcile ")][0],
      "reconcile grown=1000 write_bytes=12288 visible_pct=8.14 not_visible=11288 not_visible_pct=91.86 visible_pct_lo=8.14 "
      "visible_pct_hi=8.14 alloc_grown_pct=0.00 write_bytes_of_wchar_pct=175.54 write_bytes_per_ledger=3072.0")
check("mini: all eight checks OK", [grade(out, n) for n in ("complete", "restart", "counters", "descriptors", "stable_set", "append", "coverage", "ledgers")], ["OK"] * 8)


def case(name, text, want_last, want_code, extra=None):
    o, c = run(text)
    check(name + ": overall", o[-1], want_last)
    check(name + ": exit code", c, want_code)
    if extra:
        for label, got, want in extra(o):
            check(name + ": " + label, got, want)
    return o


# ------------------------------------------------------------ incomplete inputs
case("no @end line", swap(MINI, "@end\n", ""), "overall UNKNOWN reasons=complete", 3,
     lambda o: [("detail", get(o, "check name=complete ", "end"), "0")])
case("header says 3 samples, 2 present", swap(MINI, "n=2", "n=3"), "overall UNKNOWN reasons=complete", 3,
     lambda o: [("detail", row(o, "check name=complete ", "samples expected"), "2 3")])
case("header without n", swap(MINI, " n=2", ""), "overall UNKNOWN reasons=complete", 3)
case("a line the tool cannot read", swap(MINI, "led 100\n", "led 100\nwhat is this\n"), "overall UNKNOWN reasons=complete", 3,
     lambda o: [("detail", get(o, "check name=complete ", "unreadable"), "1")])
case("a line before the first sample", swap(MINI, "@sample 1", "led 5\n@sample 1"), "overall UNKNOWN reasons=complete", 3)
case("file line without a path", swap(MINI, LOG2, "f 3 0102001 1500 8 11 1500 8"), "overall UNKNOWN reasons=complete", 3)
case("file line with a negative size", swap(MINI, LOG2, "f 3 0102001 1500 8 11 -1500 8 /l/debug.log"), "overall UNKNOWN reasons=complete", 3)
case("file line with a negative block count", swap(MINI, LOG2, "f 3 0102001 1500 8 11 1500 -8 /l/debug.log"), "overall UNKNOWN reasons=complete", 3)
case("file line with a negative position", swap(MINI, LOG2, "f 3 0102001 -1 8 11 1500 8 /l/debug.log"), "overall UNKNOWN reasons=complete", 3)
case("file line with flags that are not octal", swap(MINI, LOG2, "f 3 0109001 1500 8 11 1500 8 /l/debug.log"), "overall UNKNOWN reasons=complete", 3)
case("other-descriptor line with five words", swap(MINI, "o 5 04002 socket\nq 130", "o 5 04002 socket x\nq 130"), "overall UNKNOWN reasons=complete", 3)
case("other-descriptor line with flags that are not octal", swap(MINI, "o 5 04002 socket\nq 130", "o 5 09 socket\nq 130"), "overall UNKNOWN reasons=complete", 3)
case("second p line in one sample", swap(MINI, P2, P2 + "\n" + P2), "overall UNKNOWN reasons=complete", 3)
case("p line with a negative counter", swap(MINI, P2, "p 130 9000 13 26 0 20480 -1"), "overall UNKNOWN reasons=complete,no_window", 3)
case("p line with eight counters", swap(MINI, P2, P2 + " 9"), "overall UNKNOWN reasons=complete,no_window", 3)
case("gone line with three words", swap(MINI, "led 100\n", "led 100\ngone 7 8\n"), "overall UNKNOWN reasons=complete", 3)
# ---------------------------------------------------------------- no window
case("q line missing in the last sample", swap(MINI, Q2 + "\n", ""), "overall UNKNOWN reasons=no_window", 3)
case("p line missing in the last sample", swap(MINI, P2 + "\n", ""), "overall UNKNOWN reasons=no_window", 3)
case("no file line in the last sample", swap(swap(MINI, LOG2 + "\n", ""), "f 4 0100002 0 8 12 4096 8 /d/nudb.key\no 5 04002 socket\nq 130", "o 5 04002 socket\nq 130"),
     "overall UNKNOWN reasons=no_window", 3)
case("both samples carry the same time", swap(MINI, "t_ns=15000000000", "t_ns=5000000000"), "overall UNKNOWN reasons=no_window", 3)
case("one sample only", MINI.split("@sample 2")[0].replace("n=2", "n=1") + "@container after StartedAt=a RestartCount=0\n@end\n",
     "overall UNKNOWN reasons=no_window", 3)
o, c = run(swap(MINI, Q2 + "\n", ""))
check("no window: the output is three lines", o, ["filewrites 1.0", "window samples=2 expected=2", "overall UNKNOWN reasons=no_window"])
# ------------------------------------------------------------------ restart
case("container line differs after the run", swap(MINI, "@container after StartedAt=a RestartCount=0", "@container after StartedAt=a RestartCount=1"),
     "overall UNKNOWN reasons=restart", 3, lambda o: [("detail", get(o, "check name=restart ", "before_equals_after"), "0")])
case("start time differs after the run", swap(MINI, "@container after StartedAt=a RestartCount=0", "@container after StartedAt=b RestartCount=0"),
     "overall UNKNOWN reasons=restart", 3)
case("no container line after the run", swap(MINI, "@container after StartedAt=a RestartCount=0\n", ""), "overall UNKNOWN reasons=restart", 3)
case("no container line at all", swap(swap(MINI, "@container after StartedAt=a RestartCount=0\n", ""), "@container before StartedAt=a RestartCount=0\n", ""),
     "overall UNKNOWN reasons=restart", 3)
# ----------------------------------------------------------------- counters
case("wchar goes backward between samples", swap(swap(MINI, P2, "p 130 1999 13 26 0 20480 0"), Q2, "q 130 1999 13 26 0 20480 0 15000100000"),
     "overall UNKNOWN reasons=counters", 3, lambda o: [("detail", get(o, "check name=counters ", "backward_steps"), "1")])
case("write_bytes lower at the end of a sample than at its start", swap(MINI, Q2, "q 130 9000 13 26 0 20479 0 15000100000"),
     "overall UNKNOWN reasons=counters", 3, lambda o: [("detail", get(o, "check name=counters ", "backward_steps"), "1")])
case("two counters go backward", swap(swap(MINI, P2, "p 99 9000 9 26 0 20480 0"), Q2, "q 99 9000 9 26 0 20480 0 15000100000"),
     "overall UNKNOWN reasons=counters", 3, lambda o: [("detail", get(o, "check name=counters ", "backward_steps"), "2")])
case("counters equal in both samples (nothing written) is not a reset", swap(swap(MINI, P2, "p 100 2000 10 20 0 8192 0"), Q2, "q 100 2000 10 20 0 8192 0 15000100000"),
     "overall WATCH reasons=coverage", 1, lambda o: [("visible share", get(o, "reconcile ", "visible_pct"), "n/a"),
                                                       ("write_bytes of wchar", get(o, "reconcile ", "write_bytes_of_wchar_pct"), "n/a"),
                                                       ("counters", grade(o, "counters"), "OK")])
# ------------------------------------------------------------------ ledgers
case("no ledger number in the last sample", swap(MINI, "led 104", "led"), "overall UNKNOWN reasons=ledgers", 3,
     lambda o: [("detail", get(o, "check name=ledgers ", "ledgers"), "n/a"), ("per ledger", get(o, "total ", "per_ledger"), "n/a"),
                ("window", get(o, "window ", "ledgers"), "n/a"), ("write bytes per ledger", get(o, "reconcile ", "write_bytes_per_ledger"), "n/a")])
case("ledger number did not move", swap(MINI, "led 104", "led 100"), "overall UNKNOWN reasons=ledgers", 3,
     lambda o: [("detail", get(o, "check name=ledgers ", "ledgers"), "0"), ("per ledger", get(o, "total ", "per_ledger"), "n/a")])
case("ledger number went backward", swap(MINI, "led 104", "led 99"), "overall UNKNOWN reasons=ledgers", 3,
     lambda o: [("detail", get(o, "check name=ledgers ", "ledgers"), "-1"), ("per ledger", get(o, "total ", "per_ledger"), "n/a")])
case("one ledger", swap(MINI, "led 104", "led 101"), "overall OK reasons=none", 0,
     lambda o: [("per ledger", get(o, "total ", "per_ledger"), "1000.0")])
# -------------------------------------------------------------- descriptors
case("one gone line", swap(MINI, "led 100\n", "led 100\ngone 7\n"), "overall WATCH reasons=descriptors", 1,
     lambda o: [("detail", get(o, "check name=descriptors ", "gone_lines"), "1")])
case("two gone lines", swap(MINI, "led 100\n", "led 100\ngone 7\ngone 9\n"), "overall WATCH reasons=descriptors", 1,
     lambda o: [("detail", get(o, "lifecycle ", "gone_lines"), "2")])
# ------------------------------------------------------------------- append
case("append file: position past the size", swap(MINI, LOG1, "f 3 0102001 501 8 11 500 8 /l/debug.log"), "overall WATCH reasons=append", 1,
     lambda o: [("detail", row(o, "check name=append ", "append_files position_past_size"), "1 1"),
                ("position change", get(o, "file id=8:11 ", "pos_delta"), "999")])
case("append file: position equal to the size is fine", MINI, "overall OK reasons=none", 0)
case("file without the append flag: position past the size is not judged",
     swap(MINI, "f 4 0100002 0 8 12 4096 8 /d/nudb.key\no 5 04002 socket\nq 130", "f 4 0100002 9999 8 12 4096 8 /d/nudb.key\no 5 04002 socket\nq 130"),
     "overall OK reasons=none", 0, lambda o: [("detail", row(o, "check name=append ", "append_files position_past_size"), "1 0")])
t = swap(swap(MINI, LOG1, LOG1 + "\nf 6 0100002 7 8 11 500 8 /l/debug.log"), LOG2, LOG2 + "\nf 6 0100002 9 8 11 1500 8 /l/debug.log")
case("second descriptor on the log without the append flag", t, "overall OK reasons=none", 0,
     lambda o: [("append kept, position from the append descriptor", row(o, "file id=8:11 ", "append pos_delta fds"), "1 1000 2")])
t = swap(swap(MINI, LOG1, "f 3 0102001 501 8 11 500 8 /l/debug.log\nf 6 0100002 7 8 11 500 8 /l/debug.log"), LOG2, LOG2 + "\nf 6 0100002 9 8 11 1500 8 /l/debug.log")
case("position past the size on the first of two descriptors is kept", t, "overall WATCH reasons=append", 1,
     lambda o: [("detail", get(o, "check name=append ", "position_past_size"), "1")])
t = swap(swap(MINI, LOG1, LOG1 + "\nf 6 0100002 9999 8 11 500 8 /l/debug.log"), LOG2, LOG2 + "\nf 6 0100002 9999 8 11 1500 8 /l/debug.log")
case("second descriptor without the append flag far past the size is not judged", t, "overall OK reasons=none", 0,
     lambda o: [("detail", row(o, "check name=append ", "append_files position_past_size"), "1 0")])
t = swap(swap(MINI, LOG1, "f 6 0100002 7 8 11 500 8 /l/debug.log\n" + LOG1), LOG2, "f 6 0100002 9 8 11 1500 8 /l/debug.log\n" + LOG2)
case("append descriptor read second", t, "overall OK reasons=none", 0,
     lambda o: [("detail", row(o, "file id=8:11 ", "append pos_delta fds"), "1 1000 2")])
# ----------------------------------------------------------------- coverage
case("growth equal to the upper write_bytes bound", swap(MINI, LOG2, "f 3 0102001 1500 8 11 12788 8 /l/debug.log"), "overall OK reasons=none", 0,
     lambda o: [("detail", [ln for ln in o if ln.startswith("check name=coverage")][0], "check name=coverage grade=OK grown=12288 write_bytes_hi=12288"),
                ("visible share", row(o, "reconcile ", "visible_pct not_visible not_visible_pct"), "100.00 0 0.00")])
case("growth one byte above the upper bound", swap(MINI, LOG2, "f 3 0102001 1500 8 11 12789 8 /l/debug.log"), "overall WATCH reasons=coverage", 1,
     lambda o: [("detail", [ln for ln in o if ln.startswith("check name=coverage")][0], "check name=coverage grade=WATCH grown=12289 above write_bytes_hi=12288"),
                ("not visible is negative", row(o, "reconcile ", "visible_pct not_visible not_visible_pct"), "100.01 -1 -0.01")])
case("the upper bound uses the last q line", swap(swap(MINI, Q2, "q 130 9000 13 26 0 24576 0 15000100000"), LOG2, "f 3 0102001 1500 8 11 12789 8 /l/debug.log"),
     "overall OK reasons=none", 0, lambda o: [("bounds", row(o, "reconcile ", "visible_pct_lo visible_pct_hi"), "75.01 100.01")])
case("the lower bound uses the first q line", swap(MINI, "q 100 2000 10 20 0 8192 0 5000100000", "q 100 2100 10 21 0 12288 0 5000100000"),
     "overall OK reasons=none", 0, lambda o: [("bounds", row(o, "reconcile ", "visible_pct visible_pct_lo visible_pct_hi"), "8.14 8.14 12.21"),
                                               ("process_lo", row(o, "process_lo ", "wchar syscw write_bytes"), "6900 5 8192")])
case("blocks grow, size does not", swap(MINI, "f 4 0100002 0 8 12 4096 8 /d/nudb.key\no 5 04002 socket\nq 130", "f 4 0100002 0 8 12 4096 24 /d/nudb.key\no 5 04002 socket\nq 130"),
     "overall OK reasons=none", 0, lambda o: [("allocation", row(o, "file id=8:12 ", "grown alloc_grown alloc_net"), "0 8192 8192"),
                                               ("share of write_bytes", get(o, "reconcile ", "alloc_grown_pct"), "66.67")])
case("blocks shrink", swap(MINI, "f 4 0100002 0 8 12 4096 8 /d/nudb.key\no 5 04002 socket\nq 130", "f 4 0100002 0 8 12 4096 0 /d/nudb.key\no 5 04002 socket\nq 130"),
     "overall OK reasons=none", 0, lambda o: [("allocation", row(o, "file id=8:12 ", "alloc_grown alloc_net"), "0 -4096")])
# ------------------------------------------------------------- stable set
NEW = "f 7 0100002 0 8 13 10 8 /d/new.bin\n"
case("a file seen only in the last sample", swap(MINI, "o 5 04002 socket\nq 130", NEW + "o 5 04002 socket\nq 130"), "overall WATCH reasons=stable_set", 1,
     lambda o: [("detail", [ln for ln in o if ln.startswith("check name=stable_set")][0], "check name=stable_set grade=WATCH opened=1 closed=0 transient=0 replaced_paths=0")])
case("a file seen only in the first sample", swap(MINI, "o 5 04002 socket\nq 100", NEW + "o 5 04002 socket\nq 100"), "overall WATCH reasons=stable_set", 1,
     lambda o: [("detail", [ln for ln in o if ln.startswith("check name=stable_set")][0], "check name=stable_set grade=WATCH opened=0 closed=1 transient=0 replaced_paths=0")])
_a, _b = MINI.split("@sample 2 ")
MINI3 = (_a + "@sample 2 t_ns=10000000000\n" + _a.split("t_ns=5000000000\n")[1].replace("5000100000", "10000100000").replace("o 5 04002 socket\n", NEW + "o 5 04002 socket\n")
         + "@sample 3 " + _b).replace("n=2", "n=3")
case("a file seen only in the middle sample", MINI3, "overall WATCH reasons=stable_set", 1,
     lambda o: [("detail", [ln for ln in o if ln.startswith("check name=stable_set")][0], "check name=stable_set grade=WATCH opened=0 closed=0 transient=1 replaced_paths=0"),
                ("window", o[1], "window samples=3 expected=3 elapsed_s=10.000 ledgers=4 first_ledger=100 last_ledger=104")])
# two worst grades together
case("UNKNOWN first, WATCH later: UNKNOWN stays", swap(swap(MINI, "@end\n", ""), "led 100\n", "led 100\ngone 7\n"), "overall UNKNOWN reasons=complete", 3)
case("WATCH and UNKNOWN together: UNKNOWN wins and only its reasons are named",
     swap(swap(MINI, "led 100\n", "led 100\ngone 7\n"), "led 104", "led 100"), "overall UNKNOWN reasons=ledgers", 3)
case("two UNKNOWN reasons", swap(swap(MINI, "@end\n", ""), "led 104", "led 100"), "overall UNKNOWN reasons=complete,ledgers", 3)
# empty lines are skipped
case("empty lines are skipped", MINI.replace("\n", "\n\n"), "overall OK reasons=none", 0)

# ------------------------------------------------------------- kinds by path
for path, want in (("/var/log/postfiatd/debug.log", "log"), ("/x/ledger.db", "sqlite-db"), ("/x/peerfinder.sqlite", "sqlite-db"),
                   ("/x/ledger.db-wal", "sqlite-wal"), ("/x/ledger.db-shm", "sqlite-shm"), ("/x/ledger.db-journal", "sqlite-journal"),
                   ("/x/nudb/a/nudb.dat", "nudb-data"), ("/x/nudb/a/nudb.key", "nudb-key"), ("/x/nudb/a/nudb.log", "nudb-log"),
                   ("/dev/null", "device"), ("/dev/x.log", "device"), ("/x/dev/y", "other"), ("/x.db/y", "other"),
                   ("/x/mynudb.dat", "other"), ("/x/a.log/nudb.key", "nudb-key"), ("/x/a-wal/b", "other"), ("/x/db", "other"),
                   ("/x/a.db-wal.log", "log"), ("/x/nudb.log-shm", "sqlite-shm"),
                   ("/device/a.log", "log"), ("/x/a-shm.db", "sqlite-db"), ("/x/a-journal.db", "sqlite-db"), ("/x/my.key", "other"),
                   ("/x/mynudb.log", "log"), ("/x/a.log.1", "other"), ("/x/a.sqlite", "sqlite-db"), ("/x/a.sqlite3", "other")):
    check("kind of %s" % path, T.kind_of(path), want)

# ---------------------------------------------- compare.sh (tool against awk)
r = subprocess.run(["bash", os.path.join(HERE, "compare.sh"), os.path.join(HERE, "fixtures", "base.txt")],
                   capture_output=True, text=True, env=dict(os.environ, TOOL_DIR=DIR))
check("compare.sh on the base fixture: last line", r.stdout.strip().splitlines()[-1], "figures=63 mismatches=0")
check("compare.sh on the base fixture: exit code", r.returncode, 0)

# ----------------------------------------- the collector on a made-up /proc tree
tmp = tempfile.mkdtemp(prefix="filewrites-selftest.")
IO = "rchar: %d\nwchar: %d\nsyscr: %d\nsyscw: %d\nread_bytes: %d\nwrite_bytes: %d\ncancelled_write_bytes: %d\n"
try:
    stub = os.path.join(tmp, "bin")
    os.makedirs(stub)
    with open(os.path.join(stub, "date"), "w") as f:
        f.write("#!/bin/sh\necho 1700000000123456789\n")
    os.chmod(os.path.join(stub, "date"), 0o755)

    def tree(fds, proc_io=IO % (1, 2, 3, 4, 5, 6, 7)):
        """fds: list of (number, link target or None, fdinfo text or None, file content or None)."""
        root = os.path.join(tmp, "root")
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(os.path.join(root, "proc", "7", "fd"))
        os.makedirs(os.path.join(root, "proc", "7", "fdinfo"))
        os.makedirs(os.path.join(root, "data"))
        if proc_io is not None:
            open(os.path.join(root, "proc", "7", "io"), "w").write(proc_io)
        open(os.path.join(root, "seq"), "w").write("500\n")
        for n, target, info, content in fds:
            if target is not None and target.startswith("/"):
                if content is not None:
                    open(root + target, "w").write(content)
                os.symlink(root + target, os.path.join(root, "proc", "7", "fd", str(n)))
            elif target is not None:
                os.symlink(target, os.path.join(root, "proc", "7", "fd", str(n)))
            if info is not None:
                open(os.path.join(root, "proc", "7", "fdinfo", str(n)), "w").write(info)
        return root

    def collect(*args):
        env = dict(os.environ, ROOT=os.path.join(tmp, "root"), PID="7", PATH=stub + os.pathsep + os.environ["PATH"])
        r = subprocess.run(["bash", os.path.join(DIR, "host-collect.sh")] + list(args), capture_output=True, text=True, env=env)
        return r.stdout.splitlines(), r.stderr

    def strip(lines):
        """Device and inode numbers differ from machine to machine: replace them by D I."""
        res = []
        for ln in lines:
            w = ln.split(" ")
            if w[0] == "f":
                w[4], w[5] = "D", "I"
            res.append(" ".join(w))
        return res

    INFO = "pos:\t%d\nflags:\t%s\nmnt_id:\t5\nino:\t9\n"
    root = tree([(3, "/data/debug.log", INFO % (11, "0102001"), "hello world"),
                 (4, "socket:[991]", INFO % (0, "04002"), None),
                 (5, "/data/missing", INFO % (0, "0100002"), None),
                 (6, "anon_inode:[eventpoll]", None, None),
                 (8, "/data/old (deleted)", INFO % (2, "0100002"), "abc"),
                 (9, "pipe:[77]", INFO % (0, "01"), None),
                 (10, "anon_inode:[eventfd]", "flags:\t02\npos:\t0\n", None),
                 (11, "/data/nopos", "flags:\t02\n", "x"),
                 (12, "/data/noflags", "pos:\t0\n", "x")])
    lines, err = collect("2", "0")
    blocks = os.stat(os.path.join(root, "data", "debug.log")).st_blocks
    blocks8 = os.stat(os.path.join(root, "data", "old (deleted)")).st_blocks
    SAMPLE = ["p 1 2 3 4 5 6 7", "o 10 02 anon_inode", "gone 11", "gone 12", "f 3 0102001 11 D I 11 %d /data/debug.log" % blocks, "o 4 04002 socket",
              "gone 5", "gone 6", "f 8 0100002 2 D I 3 %d /data/old (deleted)" % blocks8, "o 9 01 pipe",
              "q 1 2 3 4 5 6 7 1700000000123456789", "led 500"]
    WANT = ["@begin collector=1 kernel=%s n=2 interval=0" % os.uname().release, "@container before StartedAt=test RestartCount=0"]
    WANT += ["@sample 1 t_ns=1700000000123456789"] + SAMPLE + ["@sample 2 t_ns=1700000000123456789"] + SAMPLE
    WANT += ["@container after StartedAt=test RestartCount=0", "@end"]
    check("collector: whole output on a made-up tree (file, socket, pipe, two anon inodes, a path with a space, "
          "a missing target, missing fdinfo, fdinfo without pos, fdinfo without flags)", strip(lines), WANT)
    check("collector: nothing on stderr but the hash line (or nothing)", [ln for ln in err.splitlines() if not ln.startswith("host_sha256 ")], [])
    st = os.stat(os.path.join(root, "data", "debug.log"))
    check("collector: device and inode of the log are the ones stat gives", [ln for ln in lines if ln.startswith("f 3 ")][0].split(" ")[4:6], [str(st.st_dev), str(st.st_ino)])
    check("collector: default is 16 samples, 60 seconds, container postfiatd",
          subprocess.run(["grep", "-c", "N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}", os.path.join(DIR, "host-collect.sh")],
                         capture_output=True, text=True).stdout.strip(), "1")
    lines, err = collect("3", "0")
    check("collector: 3 samples asked, 3 written", [ln.split()[1] for ln in lines if ln.startswith("@sample")], ["1", "2", "3"])
    d = T.parse("\n".join(lines))
    check("collector: the tool reads its output with no unreadable line", (d["unreadable"], len(d["samples"]), d["end"], d["gone"]), (0, 3, True, 12))
    check("collector: the tool sees two files and three other kinds",
          (len(d["samples"][0]["files"]), d["samples"][0]["others"]), (2, {"anon_inode": 1, "socket": 1, "pipe": 1}))
    o, c = T.render(d, T.analyze(d))
    check("collector: same time stamp in every sample means no window", o[-1], "overall UNKNOWN reasons=no_window")
    # the file grows between two runs of one sample each; counters are read by name
    root = tree([(3, "/data/debug.log", "flags:\t0102001\nmnt_id:\t1\npos:\t5\n", "x" * 5000)],
                proc_io="write_bytes: 6\nrchar: 1\nwchar: 2\nsyscr: 3\nsyscw: 4\nread_bytes: 5\ncancelled_write_bytes: 7\n")
    lines, err = collect("1", "0")
    check("collector: io counters and fdinfo fields are read by name, not by position",
          (lines[3], strip(lines)[4].rsplit(" ", 2)[0]), ("p 1 2 3 4 5 6 7", "f 3 0102001 5 D I 5000"))
    for missing in ("rchar", "wchar", "syscr", "syscw", "read_bytes", "write_bytes", "cancelled_write_bytes"):
        io = "".join(ln + "\n" for ln in (IO % (1, 2, 3, 4, 5, 6, 7)).splitlines() if not ln.startswith(missing + ":"))
        tree([(3, "/data/debug.log", INFO % (0, "02"), "x")], proc_io=io)
        lines, err = collect("1", "0")
        check("collector: process io file without %s leaves out the p and q lines" % missing,
              [ln.split()[0] for ln in lines], ["@begin", "@container", "@sample", "f", "led", "@container", "@end"])
    o, c = run("\n".join(lines))
    check("collector: the tool then reports no window", o[-1], "overall UNKNOWN reasons=no_window")
finally:
    if os.path.isdir(tmp) and os.path.basename(tmp).startswith("filewrites-selftest."):
        shutil.rmtree(tmp)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
