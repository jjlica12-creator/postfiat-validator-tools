#!/usr/bin/env python3
"""Self-test for the fd-census tools. Use: python3 selftest.py   Exit 0 when every check passes.
Parts: (1) the two hand-worked fixtures, one check per key=value of every output
line; (2) rounding; (3) every grading limit at the limit and just past it, and
every missing input; (4) what counts as the same descriptor; (5) the collector
on a made-up /proc tree, with and without its inputs; (6) the awk recount.
Needs python3, bash and awk. Writes only inside a temporary folder it removes.
"""
import copy
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fdcensus as T  # noqa: E402

N = [0, 0]


def ck(name, cond, got=None):
    N[0] += 1
    if cond:
        N[1] += 1
        print("ok   %s" % name)
    else:
        print("FAIL %s%s" % (name, "" if got is None else " got=%r" % (got,)))


def eq(name, got, want):
    ck("%s = %s" % (name, want), got == want, got)


def read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as fh:
        return fh.read()


def run_text(text):
    return T.analyze(T.parse(text))


def grade(lines, name):
    for l in lines:
        w = l.split()
        if w[0] == "check" and w[1] == "name=" + name:
            return w[2].split("=")[1]
    return None


def field(lines, first, key, sel=None):
    for l in lines:
        w = l.split()
        if w[0] == first and (sel is None or sel in w):
            for x in w[1:]:
                if x.startswith(key + "="):
                    return x.split("=", 1)[1]
    return None


# ---- 1. fixtures, one check per word of every line
for fx, code_want in (("base", 0), ("mini", 1)):
    got, code = run_text(read("fixtures/%s.txt" % fx))
    want = read("fixtures/%s.expected.txt" % fx).rstrip("\n").split("\n")
    eq("%s: exit code" % fx, code, code_want)
    eq("%s: number of output lines" % fx, len(got), len(want))
    for i, wl in enumerate(want):
        gl = got[i] if i < len(got) else ""
        gw, ww = gl.split(), wl.split()
        eq("%s line %d: word count" % (fx, i + 1), len(gw), len(ww))
        for j, x in enumerate(ww):
            eq("%s line %d (%s) word %d" % (fx, i + 1, ww[0], j + 1), gw[j] if j < len(gw) else None, x)

# ---- 2. rounding by integers, half up
for n, d, p, want in ((1, 3, 2, "0.33"), (2, 3, 2, "0.67"), (1, 8, 2, "0.13"), (1, 8, 3, "0.125"), (5, 2, 0, "3"),
                      (12, 40, 2, "0.30"), (1200, 40, 2, "30.00"), (0, 7, 3, "0.000"), (7, 0, 2, "-"),
                      (-1, 3, 2, "-0.33"), (-1, 1000, 2, "0.00"), (999, 1000, 0, "1"), (1451, 100, 1, "14.5"),
                      (180 * 10 ** 9 + 499999, 10 ** 9, 3, "180.000"), (180 * 10 ** 9 + 500000, 10 ** 9, 3, "180.001")):
    eq("ratio(%d, %d, %d)" % (n, d, p), T.ratio(n, d, p), want)

# ---- 3. grading limits, on changed copies of the parsed base fixture
BASE = T.parse(read("fixtures/base.txt"))


def variant(change):
    r = copy.deepcopy(BASE)
    change(r)
    return T.analyze(r)


def set_soft(v):
    def f(r):
        for s in r["samples"]:
            s["lim"] = (v, s["lim"][1])
    return f


for soft, want, pct in (("25", "OK", "48.00"), ("24", "WARN", "50.00"), ("23", "WARN", "52.17"), ("12", "WARN", "100.00")):
    L, _ = variant(set_soft(soft))
    eq("headroom with soft=%s" % soft, grade(L, "headroom"), want)
    eq("headroom used_pct with soft=%s" % soft, field(L, "headroom", "used_pct"), pct)
L, code = variant(set_soft("unlimited"))
eq("headroom with soft=unlimited", grade(L, "headroom"), "UNKNOWN")
eq("limit_read with soft=unlimited", grade(L, "limit_read"), "OK")
eq("exit code with one UNKNOWN", code, 2)
eq("verdict line with one UNKNOWN", L[-1], "verdict UNKNOWN ok=10 warn=0 unknown=1")
L, _ = variant(set_soft("0"))
eq("headroom with soft=0", grade(L, "headroom"), "UNKNOWN")


def add_fds(sample, count, kind="pipe"):
    def f(r):
        s = r["samples"][sample]
        for i in range(count):
            s["fds"].append({"fd": str(900 + i), "kind": kind, "id": str(9000 + i), "flags": "01", "name": "-"})
        s["n"] = (len(s["fds"]), len(s["fds"]))
    return f


for extra, want in ((5, "OK"), (6, "WARN")):   # base rises by 3; limit is 8
    L, _ = variant(add_fds(3, extra))
    eq("growth with rise %d" % (3 + extra), grade(L, "growth"), want)
    eq("growth detail with rise %d" % (3 + extra), field(L, "check", "last_minus_first", "name=growth"), str(3 + extra))
L, _ = variant(add_fds(0, 20))
eq("growth with a falling total", grade(L, "growth"), "OK")
eq("total peak_sample with the peak first", field(L, "total", "peak_sample"), "1")
eq("headroom peak with the peak first", field(L, "headroom", "peak"), "29")


def set_peers(vals):
    def f(r):
        for s, v in zip(r["samples"], vals):
            s["peers"] = v
    return f


# socket descriptors in base: 3, 4, 4, 5
for vals, want, lo, hi in (((3, 3, 2, 0), "WARN", "0", "5"), ((2, 3, 2, 0), "OK", "1", "5"), ((3, 4, 4, 5), "OK", "0", "0"),
                           ((3, 4, 5, 5), "WARN", "-1", "0"), ((0, 4, 4, 5), "OK", "0", "3")):
    L, _ = variant(set_peers(vals))
    eq("sockets_vs_peers with peers %s" % (vals,), grade(L, "sockets_vs_peers"), want)
    eq("other_min with peers %s" % (vals,), field(L, "sockets", "other_min"), lo)
    eq("other_max with peers %s" % (vals,), field(L, "sockets", "other_max"), hi)
L, _ = variant(set_peers((2, None, 2, 3)))
eq("sockets_vs_peers with one peer count missing", grade(L, "sockets_vs_peers"), "UNKNOWN")


def drop_listed(sample, inodes):
    def f(r):
        s = r["samples"][sample]
        s["s"] = [x for x in s["s"] if x[0] not in inodes]
    return f


for inodes, want, n in ((("503",), "OK", "1"), (("503", "504"), "OK", "2"), (("503", "504", "505"), "WARN", "3")):
    L, _ = variant(drop_listed(3, inodes))
    eq("socket_listing with %d descriptors not listed" % len(inodes), grade(L, "socket_listing"), want)
    eq("fd_not_listed_max with %d not listed" % len(inodes), field(L, "socklist", "fd_not_listed_max"), n)


def no_inode(r):
    r["samples"][1]["s"].append(("-", "tcp/ESTAB"))
    r["samples"][1]["s_noino"] += 1


L, _ = variant(no_inode)
eq("socket_listing with a line that has no inode", grade(L, "socket_listing"), "UNKNOWN")
eq("lines_without_inode", field(L, "socklist", "lines_without_inode"), "1")


def no_list(r):
    r["samples"][2]["s"] = None


L, _ = variant(no_list)
eq("socket_listing with one socket list missing", grade(L, "socket_listing"), "UNKNOWN")
eq("socklist line with one socket list missing", field(L, "socklist", "fd_not_listed_max"), "-")


def add_stale(sample, count):
    def f(r):
        for i in range(count):
            r["samples"][sample]["e"].append(("6", str(700 + i), "19"))
    return f


for count, want in ((1, "OK"), (2, "WARN")):   # sample 3 of base has one already
    L, _ = variant(add_stale(2, count))
    eq("epoll with %d registrations not open" % (1 + count), grade(L, "epoll"), want)
    eq("not_open_max with %d" % (1 + count), field(L, "epoll", "not_open_max"), str(1 + count))
L, _ = variant(add_stale(0, 2))
eq("epoll with the most stale registrations in sample 1", field(L, "epoll", "not_open_max"), "2")


def ep_missing(r):
    r["samples"][0]["ep"]["6"] = "missing"


L, _ = variant(ep_missing)
eq("epoll with fdinfo missing once", grade(L, "epoll"), "UNKNOWN")


def no_epoll(r):
    for s in r["samples"]:
        s["fds"] = [f for f in s["fds"] if f["kind"] != "eventpoll"]
        s["n"] = (len(s["fds"]), len(s["fds"]))


L, _ = variant(no_epoll)
eq("epoll with no epoll descriptor", grade(L, "epoll"), "UNKNOWN")


def set_alloc(sample, v, mx=None):
    def f(r):
        r["samples"][sample]["nr"]["alloc"] = str(v)
        if mx is not None:
            for s in r["samples"]:
                s["nr"]["max"] = mx
    return f


for v, want in ((499, "OK"), (500, "WARN"), (501, "WARN")):
    L, _ = variant(set_alloc(1, v))
    eq("host_table with alloc_max=%d of 1000" % v, grade(L, "host_table"), want)
    eq("host alloc_max with %d" % v, field(L, "host", "alloc_max"), str(v))
L, _ = variant(set_alloc(1, 100))
eq("host alloc_min", field(L, "host", "alloc_min"), "100")
L, _ = variant(set_alloc(1, 210, "-"))
eq("host_table with file-max not read", grade(L, "host_table"), "UNKNOWN")
L, _ = variant(set_alloc(1, 210, "0"))
eq("host_table with file-max 0", grade(L, "host_table"), "UNKNOWN")


def no_nr(r):
    r["samples"][3]["nr"] = None


L, _ = variant(no_nr)
eq("host_table with one file-nr missing", grade(L, "host_table"), "UNKNOWN")
eq("limit line nr_open with the last file-nr missing", field(L, "limit", "nr_open"), "-")


def lim_change(r):
    r["samples"][2]["lim"] = ("41", "100")


L, code = variant(lim_change)
eq("limit_read with the soft limit changed once", grade(L, "limit_read"), "WARN")
eq("limit changes (there and back)", field(L, "limit", "changes"), "2")
eq("exit code with one WARN", code, 1)


def hard_change(r):
    r["samples"][3]["lim"] = ("40", "101")


L, _ = variant(hard_change)
eq("limit_read with the hard limit changed in the last sample", grade(L, "limit_read"), "WARN")
eq("limit changes (last sample only)", field(L, "limit", "changes"), "1")
eq("hard_used_pct after the change", field(L, "headroom", "hard_used_pct"), "11.88")


def no_lim(r):
    r["samples"][0]["lim"] = None


L, _ = variant(no_lim)
eq("limit_read with one limit missing", grade(L, "limit_read"), "UNKNOWN")
eq("headroom with one limit missing", grade(L, "headroom"), "UNKNOWN")


def after_differs(r):
    r["after"] = "StartedAt=test RestartCount=1"


L, _ = variant(after_differs)
eq("container_unchanged with another restart count", grade(L, "container_unchanged"), "WARN")
eq("container same", field(L, "container", "same"), "no")


def no_before(r):
    r["before"] = None


L, _ = variant(no_before)
eq("container_unchanged with no before line", grade(L, "container_unchanged"), "UNKNOWN")
for name, ch in (("no @end", lambda r: r.update(end=False)), ("no @begin", lambda r: r.update(begin=None)),
                 ("one unparsed line", lambda r: r.update(bad=1)), ("a sample missing", lambda r: r["samples"].pop(1)),
                 ("fewer samples than announced", lambda r: r["begin"].update(n="5")),
                 ("samples out of order", lambda r: r["samples"].reverse())):
    L, _ = variant(ch)
    eq("run_complete with %s" % name, grade(L, "run_complete"), "WARN")


def gone(r):
    r["samples"][1]["gone"] = 1
    r["samples"][1]["n"] = (12, 12)


L, _ = variant(gone)
eq("listing_stable with a descriptor gone while read", grade(L, "listing_stable"), "WARN")
eq("gone_lines", field(L, "check", "gone_lines", "name=listing_stable"), "1")
for name, nn in (("second count larger", (11, 12)), ("first count not the lines printed", (10, 10))):
    L, _ = variant(lambda r, nn=nn: r["samples"][1].update(n=nn))
    eq("listing_stable with %s" % name, grade(L, "listing_stable"), "WARN")


def unlisted(r):
    s = r["samples"][1]
    s["fds"], s["n"], s["listed"] = [], None, False


L, _ = variant(unlisted)
for c in ("listing_stable", "headroom", "growth", "sockets_vs_peers", "socket_listing", "epoll", "deleted_files"):
    eq("%s with one sample not listed" % c, grade(L, c), "UNKNOWN")
eq("interval 2 with one sample not listed", field(L, "interval", "opened", "i=2"), "-")
eq("interval 3 with one sample not listed", field(L, "interval", "opened", "i=3"), "-")
eq("interval 4 with one sample not listed", field(L, "interval", "opened", "i=4"), "2")
eq("churn per ledger with one sample not listed", field(L, "churn", "opened_per_ledger"), "-")


def deleted(r):
    r["samples"][2]["fds"][2]["kind"] = "delfile"


L, _ = variant(deleted)
eq("deleted_files with one deleted file open", grade(L, "deleted_files"), "WARN")
eq("kind line for delfile", field(L, "kind", "max", "name=delfile"), "1")
L, code = run_text("")
eq("empty input: exit code", code, 3)
eq("empty input: message", L, ["error no samples"])
L, code = run_text("f 1 pipe 2 01 -\n@sample 1 t_ns=5\nled 9 peers=1\n")
eq("a line before the first sample is counted", field(L, "window", "unparsed_lines"), "1")
eq("one bare sample: exit code", code, 1)
eq("one bare sample: growth", grade(L, "growth"), "UNKNOWN")

# ---- 4. what is the same descriptor
def two(a, b):
    text = "@begin n=2\n@sample 1 t_ns=0\nlim soft=9 hard=9\n%s\nn first=1 second=1\nled 1 peers=0\n" \
           "@sample 2 t_ns=1000000000\nlim soft=9 hard=9\n%s\nn first=1 second=1\nled 3 peers=0\n@end\n" % (a, b)
    L, _ = run_text(text)
    return field(L, "churn", "opened"), field(L, "churn", "closed"), field(L, "churn", "reused_numbers")


eq("same number, kind and id: nothing opened", two("f 4 socket 50 02 -", "f 4 socket 50 02 -"), ("0", "0", "0"))
eq("same number, other socket: one closed, one opened, number reused", two("f 4 socket 50 02 -", "f 4 socket 51 02 -"), ("1", "1", "1"))
eq("same number and id, other kind", two("f 4 socket 50 02 -", "f 4 pipe 50 02 -"), ("1", "1", "1"))
eq("same socket on another number", two("f 4 socket 50 02 -", "f 5 socket 50 02 -"), ("1", "1", "0"))
eq("flags and name are not part of the identity", two("f 4 file 9:1 02 a.db", "f 4 file 9:1 0100002 b.db"), ("0", "0", "0"))
L, _ = run_text("@begin n=1\n@sample 1 t_ns=0\nf 3 dir 3:2 0200000\nf 4 file 9:1 02 my file.db\nn first=2 second=2\n@end\n")
eq("a line with an empty name is read", field(L, "total", "last"), "2")
eq("spaces in a file name become underscores", field(L, "file", "name"), "my_file.db")
eq("the empty name is not a bad line", field(L, "window", "unparsed_lines"), "0")

L, _ = run_text("@begin n=1\n@sample 1 t_ns=0\nf 3 pipe 1 01 -\nn first=1 second=1\n@end\n")
eq("one listed sample: growth cannot be graded", grade(L, "growth"), "UNKNOWN")
L, _ = run_text("@begin n=2\n@sample 1 t_ns=0\nf 3 pipe 1 01 -\nn first=1 second=2\n"
                "@sample 2 t_ns=9\nf 3 pipe 1 01 -\nn first=1 second=1\n@end\n")
eq("counts that differ in the text: listing_stable", grade(L, "listing_stable"), "WARN")
eq("counts that differ in the text: samples", field(L, "check", "samples_changed_while_read", "name=listing_stable"), "1")
L, _ = run_text("@begin n=2\n@sample 1 t_ns=0\nlim soft=9 hard=9\nf 3 file 9:1 02 a.db\nf 4 file 9:2 02 b.db\nn first=2 second=2\n"
                "@sample 2 t_ns=9\nlim soft=4 hard=9\nf 3 file 9:1 02 a.db\nf 5 file 9:3 02 a.db\nn first=2 second=2\n@end\n")
eq("a file name open once, then twice", [l for l in L if l.startswith("file ")],
   ["file kind=file name=a.db first=1 last=2 min=1 max=2", "file kind=file name=b.db first=1 last=0 min=0 max=1"])
eq("the soft limit of the last sample is the one used", field(L, "headroom", "used_pct"), "50.00")
eq("a soft limit that changed: limit_read", grade(L, "limit_read"), "WARN")
L, _ = run_text("@begin n=1\n@sample 1 t_ns=0\nf 3 eventpoll 67 02 -\ne 3 5 19\nep 3 ok\nf 4 eventpoll 67 02 -\ne 4 5 19\nep 4 ok\n"
                "f 5 socket 8 02 -\nf 6 socket 9 02 -\nn first=4 second=4\n@end\n")
eq("one descriptor registered in two epoll sets counts twice",
   [l for l in L if l.startswith("epoll ")],
   ["epoll sets_min=2 sets_max=2 registered_min=2 registered_max=2 not_open_max=0 sockets_unregistered_min=1 sockets_unregistered_max=1"])

L, _ = run_text("@begin n=1\n@sample 1 t_ns=0\nf 3 file 9:1 02 a.db\nf 4 delfile 9:2 02 a.db\nn first=2 second=2\n@end\n")
eq("an open file and a deleted file of the same name are counted apart", [l for l in L if l.startswith("file ")],
   ["file kind=delfile name=a.db first=1 last=1 min=1 max=1", "file kind=file name=a.db first=1 last=1 min=1 max=1"])

# ---- 5. the collector on a made-up tree
tmp = tempfile.mkdtemp(prefix="fdcensus-selftest.")
try:
    stub = os.path.join(tmp, "bin")
    os.makedirs(stub)
    with open(os.path.join(stub, "date"), "w") as fh:
        fh.write("#!/bin/sh\necho 1000000000\n")
    os.chmod(os.path.join(stub, "date"), 0o755)
    env = dict(os.environ, PATH=stub + os.pathsep + os.environ["PATH"], PID="1")

    def collect(root, *args):
        e = dict(env, ROOT=root)
        p = subprocess.run(["bash", os.path.join(HERE, "host-collect.sh")] + list(args), env=e,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        return p.stdout.split("\n"), p.stderr

    full = os.path.join(tmp, "full")
    fd = os.path.join(full, "proc", "1", "fd")
    fi = os.path.join(full, "proc", "1", "fdinfo")
    os.makedirs(fd)
    os.makedirs(fi)
    os.makedirs(os.path.join(full, "proc", "sys", "fs"))
    links = {"0": "/dev/null", "1": "pipe:[700]", "3": "/data/db/state.db", "4": "socket:[501]",
             "5": "anon_inode:[eventpoll]", "6": "anon_inode:[eventfd]", "7": "/var/log/old log.1 (deleted)",
             "8": "/", "9": "anon_inode:bpf-map", "10": "weird", "12": "anon_inode:[eventpoll]"}
    for k, v in links.items():
        os.symlink(v, os.path.join(fd, k))
    with open(os.path.join(fd, "not-a-link"), "w") as fh:
        fh.write("x")
    info = {"0": ("0100002", 5, 5), "1": ("01", 14, 700), "3": ("02500002", 9, 100), "4": ("04002", 10, 501),
            "5": ("02000002", 15, 67), "6": ("02004002", 15, 67), "7": ("0102001", 9, 7), "8": ("0200000", 3, 2),
            "9": ("02", 15, 68)}
    for k, (fl, mnt, ino) in info.items():
        body = "pos:\t0\nflags:\t%s\nmnt_id:\t%d\nino:\t%d\n" % (fl, mnt, ino)
        if k == "5":
            body += "tfd:        4 events: 8000001f data:     7f00deadbeef  pos:0 ino:1f5 sdev:9\n"
            body += "tfd:        6 events:       19 data:                6  pos:0 ino:43 sdev:f\n"
        with open(os.path.join(fi, k), "w") as fh:
            fh.write(body)
    with open(os.path.join(full, "proc", "1", "limits"), "w") as fh:
        fh.write("Limit                     Soft Limit           Hard Limit           Units     \n"
                 "Max processes             unlimited            unlimited            processes \n"
                 "Max open files            1024                 524288               files     \n"
                 "Max locked memory         8388608              8388608              bytes     \n")
    with open(os.path.join(full, "proc", "1", "status"), "w") as fh:
        fh.write("Name:\tnode\nFDSize:\t256\nThreads:\t23\n")
    with open(os.path.join(full, "proc", "sys", "fs", "file-nr"), "w") as fh:
        fh.write("1451\t0\t9223372036854775807\n")
    with open(os.path.join(full, "proc", "sys", "fs", "nr_open"), "w") as fh:
        fh.write("1048576\n")
    with open(os.path.join(full, "ss"), "w") as fh:
        fh.write('tcp   LISTEN 0      4096   10.1.2.3:2559   0.0.0.0:*    users:(("node",pid=1,fd=4)) ino:501 sk:1 cgroup:/x <->\n'
                 "udp   UNCONN 0      0      127.0.0.11:53   0.0.0.0:*    ino:900 sk:2 <->\n"
                 "tcp   TIME-WAIT 0   0      10.1.2.3:44444  192.0.2.77:51235 timer:(timewait,5sec,0) ino:0 sk:3\n"
                 "u_str ESTAB  0      0      * 55            * 56\n\n")
    with open(os.path.join(full, "seq"), "w") as fh:
        fh.write("777\n")
    with open(os.path.join(full, "peers"), "w") as fh:
        fh.write("21\n")
    out, err = collect(full, "2", "0")
    sample = ["@sample 1 t_ns=1000000000", "lim soft=1024 hard=524288", "st fdsize=256 threads=23",
              "nr alloc=1451 unused=0 max=9223372036854775807 nr_open=1048576",
              "f 0 chr 5:5 0100002 null", "f 1 pipe 700 01 -", "f 10 other - - -", "f 12 eventpoll - - -", "ep 12 missing",
              "f 3 file 9:100 02500002 state.db", "f 4 socket 501 04002 -", "f 5 eventpoll 67 02000002 -",
              "e 5 4 8000001f", "e 5 6 19", "ep 5 ok", "f 6 eventfd 67 02004002 -", "f 7 delfile 9:7 0102001 old log.1",
              "f 8 dir 3:2 0200000 ", "f 9 bpf-map 68 02 -", "n first=11 second=11",
              "s 501 tcp LISTEN", "s 900 udp UNCONN", "s 0 tcp TIME-WAIT", "s - u_str ESTAB", "led 777 peers=21"]
    want = ["@container before StartedAt=test RestartCount=0"] + sample + \
           ["@sample 2 t_ns=1000000000"] + sample[1:] + ["@container after StartedAt=test RestartCount=0", "@end", ""]
    # where sha256sum exists the collector prints the hash of its own output on stderr
    digest = "host_sha256 %s  -\n" % hashlib.sha256("\n".join(out).encode()).hexdigest()
    ck("collector, full tree: stderr is empty or the hash of the output", err in ("", digest), err)
    ck("collector, full tree: first line", out[0].startswith("@begin collector=1 kernel=") and out[0].endswith(" n=2 interval=0"), out[0])
    eq("collector, full tree: number of lines", len(out), len(want) + 1)
    for i, wl in enumerate(want):
        eq("collector, full tree: line %d" % (i + 2), out[i + 1] if i + 1 < len(out) else None, wl)
    joined = "\n".join(out)
    for secret in ("10.1.2.3", "192.0.2.77", "127.0.0.11", "2559", "51235", "/data/db", "/var/log", "deadbeef", "users:", "cgroup:"):
        ck("collector, full tree: %r is not in the output" % secret, secret not in joined)
    L, code = run_text(joined)
    eq("tool on the collector's output: total", field(L, "total", "last"), "11")
    eq("tool on the collector's output: unparsed lines", field(L, "window", "unparsed_lines"), "0")
    eq("tool on the collector's output: kinds", [l.split()[1] for l in L if l.startswith("kind ")],
       ["name=socket", "name=file", "name=delfile", "name=pipe", "name=eventpoll", "name=eventfd", "name=chr", "name=dir", "name=bpf-map", "name=other"])
    eq("tool on the collector's output: epoll", grade(L, "epoll"), "UNKNOWN")
    eq("tool on the collector's output: socket_listing", grade(L, "socket_listing"), "UNKNOWN")
    eq("tool on the collector's output: deleted_files", grade(L, "deleted_files"), "WARN")
    eq("tool on the collector's output: headroom", field(L, "headroom", "used_pct"), "1.07")
    eq("tool on the collector's output: file names", [l.split()[2] for l in L if l.startswith("file ")],
       ["name=old_log.1", "name=state.db"])

    bare = os.path.join(tmp, "bare")
    os.makedirs(os.path.join(bare, "proc", "1"))
    out, err = collect(bare, "1", "0")
    eq("collector, bare tree: lines", out[1:], ["@container before StartedAt=test RestartCount=0", "@sample 1 t_ns=1000000000",
       "lim missing", "st fdsize=- threads=-", "nr missing", "n missing", "s missing", "led - peers=-",
       "@container after StartedAt=test RestartCount=0", "@end", ""])
    L, code = run_text("\n".join(out))
    eq("tool on the bare tree: verdict", L[-1], "verdict UNKNOWN ok=2 warn=0 unknown=9")
    eq("tool on the bare tree: exit code", code, 2)

    part = os.path.join(tmp, "part")
    os.makedirs(os.path.join(part, "proc", "1", "fd"))
    os.makedirs(os.path.join(part, "proc", "sys", "fs"))
    os.symlink("socket:[5]", os.path.join(part, "proc", "1", "fd", "3"))
    with open(os.path.join(part, "proc", "1", "limits"), "w") as fh:
        fh.write("Max processes             unlimited            unlimited            processes \n")
    with open(os.path.join(part, "proc", "sys", "fs", "file-nr"), "w") as fh:
        fh.write("7\t0\t99\n")
    with open(os.path.join(part, "ss"), "w") as fh:
        fh.write("")
    with open(os.path.join(part, "seq"), "w") as fh:
        fh.write("12\n")
    out, err = collect(part, "1", "0")
    eq("collector, partial tree: lines", out[2:], ["@sample 1 t_ns=1000000000", "lim missing", "st fdsize=- threads=-",
       "nr alloc=7 unused=0 max=99 nr_open=-", "f 3 socket 5 - -", "n first=1 second=1", "s missing", "led 12 peers=-",
       "@container after StartedAt=test RestartCount=0", "@end", ""])

    # ---- 6. the awk recount
    def sh(*cmd):
        p = subprocess.run(list(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120)
        return p.returncode, p.stdout.rstrip("\n").split("\n")

    code, rows = sh("awk", "-f", os.path.join(HERE, "recount.awk"), os.path.join(HERE, "fixtures", "base.txt"))
    A = dict(r.rsplit(" ", 1) for r in rows)
    hand = {"window.samples": "4", "window.elapsed_s": "180.000", "window.ledgers": "60", "limit.soft": "40", "limit.hard": "100",
            "total.first": "9", "total.last": "12", "total.min": "9", "total.max": "12", "total.peak_sample": "4",
            "headroom.peak": "12", "headroom.free": "28", "headroom.used_pct": "30.00",
            "kind[name=socket].first": "3", "kind[name=socket].last": "5", "kind[name=socket].mean": "4.00",
            "kind[name=file].max": "3", "kind[name=file].mean": "2.25", "kind[name=pipe].max": "2", "kind[name=eventfd].min": "0",
            "kind[name=eventfd].mean": "0.25", "interval[i=2].opened": "2", "interval[i=2].closed": "0",
            "interval[i=3].opened": "2", "interval[i=3].closed": "2", "interval[i=3].reused_numbers": "1",
            "interval[i=4].opened": "2", "interval[i=4].closed": "1", "interval[i=4].reused_numbers": "0",
            "churn.opened": "6", "churn.closed": "3", "churn.net": "3", "churn.reused_numbers": "1",
            "churnkind[kind=socket].opened": "3", "churnkind[kind=socket].closed": "1", "churnkind[kind=file].opened": "1",
            "churnkind[kind=pipe].closed": "1", "churnkind[kind=eventfd].opened": "1", "churnkind[kind=eventfd].closed": "0",
            "sockets.peers_min": "2", "sockets.peers_max": "3", "sockets.other_min": "1", "sockets.other_max": "2",
            "epoll.registered_min": "3", "epoll.registered_max": "6", "epoll.not_open_max": "1", "epoll.sockets_unregistered_max": "2",
            "socklist.fd_not_listed_max": "1", "socklist.listed_not_fd_min": "1", "socklist.listed_not_fd_max": "3",
            "host.alloc_first": "200", "host.alloc_last": "220"}
    eq("awk recount: exit code", code, 0)
    eq("awk recount: number of figures", len(rows), 82)
    for k in sorted(hand):
        eq("awk recount, by hand: %s" % k, A.get(k), hand[k])
    code, rows = sh("bash", os.path.join(HERE, "compare.sh"), os.path.join(HERE, "fixtures", "base.txt"))
    eq("compare.sh on base: exit code", code, 0)
    eq("compare.sh on base: last line", rows[-1], "figures=82 mismatches=0")
    eq("compare.sh on base: MATCH lines", sum(1 for r in rows if r.startswith("MATCH ")), 82)
    other = os.path.join(tmp, "other.txt")
    with open(other, "w") as fh:
        fh.write(read("fixtures/base.txt").replace("f 13 socket 506 04002 -\nn first=12 second=12", "f 13 socket 506 04002 -\nf 14 pipe 702 01 -\nn first=13 second=13"))
    code, rows = sh("bash", os.path.join(HERE, "compare.sh"), other)
    eq("compare.sh on a changed copy: exit code", code, 0)
    eq("compare.sh on a changed copy: total.max", [r for r in rows if " total.max " in r], ["MATCH    total.max tool=13 awk=13"])
    small = os.path.join(tmp, "small.txt")
    one = "lim soft=9 hard=9\nnr alloc=5 unused=0 max=9 nr_open=9\nf 3 eventpoll 67 02 -\nep 3 ok\nn first=1 second=1\ns 900 udp UNCONN\n"
    with open(small, "w") as fh:
        fh.write("@begin n=2\n@sample 1 t_ns=0\n" + one + "led 5 peers=0\n@sample 2 t_ns=2000000000\n" + one + "led 6 peers=0\n@end\n")
    code, rows = sh("bash", os.path.join(HERE, "compare.sh"), small)
    eq("compare.sh on a run with too few figures: last line", rows[-1], "figures=38 mismatches=0")
    eq("compare.sh on a run with too few figures: exit code", code, 1)
    code, rows = sh("bash", os.path.join(HERE, "compare.sh"), os.path.join(HERE, "fixtures", "mini.txt"))
    eq("compare.sh on mini (not a complete run): exit code", code, 1)
    eq("compare.sh on mini: the limit the tool could not use is a mismatch", [r for r in rows if " limit.soft " in r], ["MISMATCH limit.soft tool=- awk=4"])
    ck("compare.sh on mini: it still counts its figures", rows[-1].startswith("figures=") and "mismatches=" in rows[-1] and not rows[-1].endswith("mismatches=0"), rows[-1])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("checks=%d passed=%d failed=%d" % (N[0], N[1], N[0] - N[1]))
sys.exit(0 if N[0] == N[1] else 1)
