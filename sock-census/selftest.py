#!/usr/bin/env python3
"""Self-test of sock-census. Prints one line per check (`ok   name` or
`FAIL name`) and a last line with the totals. Exit 0 when nothing failed.
Use: python3 selftest.py

Parts: (1) the analyzer's output for the two fixtures against the hand-written
expected files, one check per value; (2) one change at a time to fixtures/base.txt
with the ten grades and the exit code that must follow; (3) options and exit
codes; (4) the collector on a stand-in machine against hand-written lines;
(5) the awk recount against the analyzer, and a recount made wrong on purpose.
"""
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = load("sockcensus", "sockcensus.py")
C = load("hostcollect", "host-collect.py")
passed = failed = 0


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print("ok   %s" % name)
    else:
        failed += 1
        print("FAIL %s: got %r, expected %r" % (name, got, want))


def read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
        return f.read()


# ---- 1. fixtures against hand-written expected output -----------------------
for fx in ("base", "busy"):
    out, verdict = A.analyze(read("fixtures", fx + ".txt"))
    exp = read("fixtures", fx + ".expected.txt").splitlines()
    check("%s: number of output lines" % fx, len(out), len(exp))
    for n, (g, e) in enumerate(zip(out, exp), 1):
        gt, et = g.split(), e.split()
        label = " ".join(et[:2])
        check("%s line %d (%s): number of values" % (fx, n, label), len(gt), len(et))
        for a, b in zip(gt, et):
            check("%s line %d (%s): %s" % (fx, n, label, b.split("=")[0]), a, b)

# ---- 2. one change at a time to the base fixture ----------------------------
BASE = read("fixtures", "base.txt").splitlines()
LETTER = {"O": "OK", "W": "WARN", "U": "UNKNOWN"}


def span(lines, i):
    a = lines.index([l for l in lines if l.startswith("@sample i=%d " % i)][0])
    b = lines.index([l for l in lines if l.startswith("@done i=%d " % i)][0])
    return a, b


def apply(ops):
    L = list(BASE)
    for op in ops:
        kind, i = op[0], op[1]
        a, b = (0, len(L) - 1) if i == 0 else span(L, i)
        idx = range(a, b + 1)
        if kind == "rm":
            hit = [j for j in idx if op[2] in L[j]]
            assert len(hit) == op[3], (op, len(hit))
            for j in reversed(hit):
                del L[j]
        elif kind == "sw":
            hit = [j for j in idx if op[2] in L[j]]
            assert len(hit) == op[4], (op, len(hit))
            for j in hit:
                L[j] = L[j].replace(op[2], op[3])
        elif kind == "ins":
            hit = [j for j in idx if op[2] in L[j]]
            assert len(hit) == 1, (op, len(hit))
            L.insert(hit[0] + 1, op[3])
        elif kind == "app":
            L.append(op[2])
        elif kind == "cut":      # drop the whole sample
            del L[a:b + 1]
    return "\n".join(L) + "\n"


NODE_H = "who=node comm=postfiatd fds=1 netns=1 pidns=1 cgroup=1"
K201 = "k fam=4 proto=tcp state=ESTAB l=own lport=2559 r=peer1 rport=eph ino=201 sub=0 holders=1"
# name, changes, grades in the order of sockcensus.CHECKS (O, W, U), options
CASES = [
    ("unchanged", [], "OOOOOOOOOO", {}),
    ("no @end line", [("rm", 0, "@end", 1)], "UOOOOOOOOO", {}),
    ("no @begin line", [("rm", 0, "@begin", 1)], "UOOOOOOOOO", {}),
    ("no @ns line", [("rm", 0, "@ns", 1)], "UOOOOOOOOO", {}),
    ("an @error line", [("app", 0, "@error no node process")], "UOOOOOOOOO", {}),
    ("a stray line after the end", [("app", 0, "zz junk=1")], "UOOOOOOOOO", {}),
    ("last sample not finished", [("rm", 3, "@done i=3", 1)], "UOOOOOOOOU", {}),
    ("first sample not finished", [("rm", 1, "@done i=1", 1)], "UOOOOOOOOU", {}),
    ("@done of sample 2 carries another number", [("sw", 2, "@done i=2", "@done i=9", 1)], "UOOOOOOOOU", {}),
    ("third sample absent", [("cut", 3)], "UOOOOOOOOO", {}),
    ("a fourth sample begun and not finished", [("app", 0, "@sample i=4 t_ns=1180000000000")], "UOOOOOOOOU", {}),
    ("one sample declared and present", [("cut", 3), ("cut", 2), ("sw", 0, "samples=3", "samples=1", 1)], "OOOOOOOOOU", {}),
    ("ss failed for IPv4 in sample 2", [("ins", 2, "@sample", "x what=ss fam=4")], "UOUUUUUUUU", {}),
    ("netlink list unreadable in sample 1", [("ins", 1, "@sample", "x what=netlink")], "UOUUUOOUUO", {}),
    ("unix list unreadable in sample 3", [("ins", 3, "@sample", "x what=unix")], "UOUUUOOUUO", {}),
    ("packet list unreadable in sample 2", [("ins", 2, "@sample", "x what=packet")], "UOUUUOOUUO", {}),
    ("/proc unreadable in sample 3", [("ins", 3, "@sample", "x what=proc")], "UOUUUOOUOO", {}),
    ("one process's descriptors denied in sample 2", [("sw", 2, "denied=0", "denied=1", 1)], "OOUUUOOUOO", {}),
    ("denied count absent in sample 1", [("sw", 1, "denied=0", "denied=-", 1)], "OOUUUOOUOO", {}),
    ("p line absent in sample 1", [("rm", 1, "p scanned", 1)], "OOUUUOOUOO", {}),
    ("node descriptor count absent in sample 3", [("sw", 3, "nodefds=6", "nodefds=-", 1)], "OOUUUOOUOO", {}),
    ("sockstat unreadable in sample 2", [("rm", 2, "s4 ", 1), ("ins", 2, "p scanned", "x what=sockstat")], "UOOOOOUOUO", {}),
    ("sockstat6 line absent in sample 1", [("rm", 1, "s6 ", 1)], "OOOOOOUOUO", {}),
    ("tw counter absent in sample 3", [("sw", 3, "tcp_tw=0", "tcp_tw=-", 1)], "OOOOOOUOUO", {}),
    ("sockets_used absent in sample 2", [("sw", 2, "sockets_used=10", "sockets_used=-", 1)], "OOOOOOUOUO", {}),
    ("snmp unreadable in sample 2", [("rm", 2, "t active", 1), ("ins", 2, "s6 ", "x what=snmp")], "UOOOOOUOOU", {}),
    ("active counter absent in sample 1", [("sw", 1, "active=100", "active=-", 1)], "OOOOOOUOOU", {}),
    ("curr counter absent in sample 3", [("sw", 3, "curr=3", "curr=-", 1)], "OOOOOOUOOU", {}),
    ("an unreadable line inside sample 2", [("ins", 2, "@sample", "zz junk=1")], "UOUUUUUUUU", {}),
    ("a holder line whose socket line is absent", [("rm", 1, K201, 1)], "UOUUUOWUWW", {}),
    ("a holder line absent, count says 1", [("rm", 1, "h ino=201 who", 1)], "OOUUUOOUOO", {}),
    ("holder flags: cgroup not known", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=1 netns=1 pidns=1 cgroup=-", 1)], "OOOUOOOOOO", {}),
    ("holder flags: pidns not known", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=1 netns=1 pidns=- cgroup=1", 1)], "OOOUOOOOOO", {}),
    ("holder flags: cgroup not known but pidns differs", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=1 netns=1 pidns=0 cgroup=-", 1)], "OOOWOOOOOO", {}),
    ("container state after: missing", [("sw", 0, "@container after StartedAt=2026-01-01T00:00:00Z RestartCount=0", "@container after missing", 1)], "OUOOOOOOOO", {}),
    ("container state before: line absent", [("rm", 0, "@container before", 1)], "OUOOOOOOOO", {}),
    ("container started at another time", [("sw", 0, "@container after StartedAt=2026-01-01T00:00:00Z", "@container after StartedAt=2026-01-01T00:10:00Z", 1)], "OWOOOOOOOO", {}),
    ("container restart count rose", [("sw", 0, "@container after StartedAt=2026-01-01T00:00:00Z RestartCount=0", "@container after StartedAt=2026-01-01T00:00:00Z RestartCount=1", 1)], "OWOOOOOOOO", {}),
    ("a connection nobody holds", [("sw", 1, K201, K201[:-1] + "0", 1), ("rm", 1, "h ino=201 who", 1)], "OOWOOOOWOO", {}),
    ("the same connection without an inode", [("sw", 1, K201, K201.replace("ino=201", "ino=0")[:-1] + "0", 1), ("rm", 1, "h ino=201 who", 1)], "OOOOOOOWOW", {}),
    ("subflow line not marked as one", [("sw", 1, "ino=91 sub=1 holders=0", "ino=91 sub=0 holders=0", 1)], "OOWOOOOOOO", {}),
    ("a netlink socket nobody holds", [("sw", 3, "ino=89 sub=0 holders=1", "ino=89 sub=0 holders=0", 1), ("rm", 3, "h ino=89 ", 1)], "OOWOOOOOOO", {}),
    ("outside holder with another name", [("sw", 0, "h ino=90 who=o1 comm=dockerd", "h ino=90 who=o1 comm=containerd", 3)], "OOOWOOOOOO", {}),
    ("that name allowed by option", [("sw", 0, "h ino=90 who=o1 comm=dockerd", "h ino=90 who=o1 comm=containerd", 3)], "OOOOOOOOOO", {"outside_comm": ("containerd", "dockerd")}),
    ("option names another daemon only", [], "OOOWOOOOOO", {"outside_comm": ("containerd",)}),
    ("outside holder on a loopback socket", [("sw", 0, "proto=udp state=UNCONN l=dockerdns", "proto=udp state=UNCONN l=loop", 3)], "OOOWOOOOOO", {}),
    ("outside holder on a unix socket", [("sw", 0, "k fam=nl proto=netlink state=eth0", "k fam=ux proto=unix state=st01", 3)], "OOOWOOOOOO", {}),
    ("node holder in another PID namespace", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=1 netns=1 pidns=0 cgroup=1", 1)], "OOOWOOOOOO", {}),
    ("node holder in another cgroup", [("sw", 3, "h ino=103 " + NODE_H, "h ino=103 who=node comm=postfiatd fds=1 netns=1 pidns=1 cgroup=0", 1)], "OOOWOOOOOO", {}),
    ("holder in another network namespace only", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=1 netns=0 pidns=1 cgroup=1", 1)], "OOOOOOOOOO", {}),
    ("a socket held by two processes", [("sw", 3, "ino=101 sub=0 holders=1", "ino=101 sub=0 holders=2", 1), ("ins", 3, "h ino=101 ", "h ino=101 who=o2 comm=helper fds=1 netns=1 pidns=1 cgroup=1")], "OOOOWOOOOO", {}),
    ("a socket held by two processes in sample 1 only", [("sw", 1, "ino=101 sub=0 holders=1", "ino=101 sub=0 holders=2", 1), ("ins", 1, "h ino=101 who", "h ino=101 who=o2 comm=helper fds=1 netns=1 pidns=1 cgroup=1")], "OOOOWOOOOO", {}),
    ("one process, two descriptors of one socket", [("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=2 netns=1 pidns=1 cgroup=1", 1), ("sw", 2, "nodefds=6", "nodefds=7", 1)], "OOOOOOOOOO", {}),
    ("wildcard listener in sample 1 only", [("sw", 1, "state=LISTEN l=loop lport=5005 r", "state=LISTEN l=wild lport=5005 r", 1)], "OOOOOWOOOO", {}),
    ("wildcard listener in sample 3 only", [("sw", 3, "state=LISTEN l=loop lport=5005 r", "state=LISTEN l=wild lport=5005 r", 1)], "OOOOOWOOOO", {}),
    ("that port expected by option", [("sw", 0, "state=LISTEN l=loop lport=5005 r", "state=LISTEN l=wild lport=5005 r", 3)], "OOOOOOOOOO", {"expect_wild": ("5005",)}),
    ("another port expected by option", [("sw", 0, "state=LISTEN l=loop lport=5005 r", "state=LISTEN l=wild lport=5005 r", 3)], "OOOOOWOOOO", {"expect_wild": ("2559",)}),
    ("wildcard IPv6 listener", [("sw", 0, "k fam=6 proto=tcp state=LISTEN l=loop", "k fam=6 proto=tcp state=LISTEN l=wild", 3)], "OOOOOWOOOO", {}),
    ("wildcard UDP socket of the daemon", [("sw", 0, "proto=udp state=UNCONN l=dockerdns", "proto=udp state=UNCONN l=wild", 3)], "OOOWOWOOOO", {}),
    ("a connection from a wildcard address is no listener", [("sw", 1, "state=ESTAB l=own lport=2559", "state=ESTAB l=wild lport=2559", 1)], "OOOOOOOOOO", {}),
    ("a wildcard line in TIME-WAIT is no listener", [("sw", 2, "state=TIME-WAIT l=loop", "state=TIME-WAIT l=wild", 1)], "OOOOOOOOOO", {}),
    ("TCP in use differs", [("sw", 1, "tcp_inuse=5", "tcp_inuse=6", 1)], "OOOOOOWOOO", {}),
    ("TCP6 in use differs", [("sw", 2, "tcp6_inuse=1", "tcp6_inuse=0", 1)], "OOOOOOWOOO", {}),
    ("UDP in use differs", [("sw", 3, "udp_inuse=1", "udp_inuse=2", 1)], "OOOOOOWOOO", {}),
    ("UDP6 in use differs", [("sw", 1, "udp6_inuse=0", "udp6_inuse=1", 1)], "OOOOOOWOOO", {}),
    ("RAW in use differs", [("sw", 2, "raw_inuse=0", "raw_inuse=1", 1)], "OOOOOOWOOO", {}),
    ("RAW6 in use differs", [("sw", 3, "raw6_inuse=0", "raw6_inuse=1", 1)], "OOOOOOWOOO", {}),
    ("time-wait count differs", [("sw", 2, "tcp_tw=1", "tcp_tw=0", 1)], "OOOOOOWOOO", {}),
    ("established count differs", [("sw", 3, "curr=3", "curr=2", 1)], "OOOOOOWOOO", {}),
    ("CLOSE-WAIT line becomes FIN-WAIT-2", [("sw", 3, "state=CLOSE-WAIT", "state=FIN-WAIT-2", 1)], "OOOOOOWOOO", {}),
    ("TIME-WAIT line becomes ESTAB", [("sw", 2, "state=TIME-WAIT", "state=ESTAB", 1)], "OOOOOOWOWO", {}),
    ("orphan and tcp_alloc counters are not compared", [("sw", 3, "tcp_orphan=1", "tcp_orphan=7", 1), ("sw", 1, "tcp_alloc=30", "tcp_alloc=99", 1)], "OOOOOOOOOO", {}),
    ("node holds one descriptor more than listed", [("sw", 2, "nodefds=6", "nodefds=7", 1)], "OOOOOOOWOO", {}),
    ("node holds one descriptor fewer than listed", [("sw", 1, "nodefds=5", "nodefds=4", 1)], "OOOOOOOWOO", {}),
    ("namespace counts one socket more", [("sw", 1, "sockets_used=9", "sockets_used=10", 1)], "OOOOOOOOWO", {}),
    ("namespace counts one socket fewer", [("sw", 3, "sockets_used=11", "sockets_used=10", 1)], "OOOOOOOOWO", {}),
    ("MPTCP line absent in sample 1", [("rm", 1, "proto=mptcp", 1), ("rm", 1, "h ino=91 ", 1)], "OOOOOOOOWO", {}),
    ("one more passive open than seen", [("sw", 3, "passive=52", "passive=53", 1)], "OOOOOOOOOW", {}),
    ("one more active open than seen", [("sw", 3, "active=101", "active=102", 1)], "OOOOOOOOOW", {}),
    ("one more failed attempt", [("sw", 3, "fails=11", "fails=12", 1)], "OOOOOOOOOW", {}),
    ("the middle sample's counters do not matter", [("sw", 2, "active=101 passive=50", "active=170 passive=90", 1)], "OOOOOOOOOO", {}),
    ("active counter went back", [("sw", 3, "active=101", "active=99", 1)], "OOOOOOOOOU", {}),
    ("failed counter went back", [("sw", 3, "fails=11", "fails=9", 1)], "OOOOOOOOOU", {}),
    ("reset counter does not matter", [("sw", 3, "resets=6", "resets=60", 1)], "OOOOOOOOOO", {}),
    ("a listener appearing later is no new connection", [("rm", 1, "lport=50051", 1), ("rm", 1, "h ino=103 ", 1), ("sw", 1, "tcp6_inuse=1", "tcp6_inuse=0", 1), ("sw", 1, "sockets_used=9", "sockets_used=8", 1), ("sw", 1, "nodefds=5", "nodefds=4", 1)], "OOOOOOOOOO", {}),
]
for name, ops, letters, opts in CASES:
    out, verdict = A.analyze(apply(ops), **opts)
    got = {l.split()[1]: l.split()[2].split("=")[1] for l in out if l.startswith("check ")}
    want = {c: LETTER[x] for c, x in zip(A.CHECKS, letters)}
    differs = ", ".join("%s=%s" % (c, want[c]) for c in A.CHECKS if want[c] != "OK") or "all ten OK"
    check("case '%s': %s" % (name, differs), got, want)
    wv = "UNKNOWN" if "U" in letters else "WARN" if "W" in letters else "OK"
    check("case '%s': verdict %s" % (name, wv), verdict, wv)

# details that a grade alone does not show
out, _ = A.analyze(apply([("sw", 1, "tcp_inuse=5", "tcp_inuse=6", 1)]))
check("detail: first differing pair names sample, figure, listed, kernel",
      [l for l in out if l.startswith("check sockstat")][0], "check sockstat grade=WARN compared=24 differ=1 first=1:tcp4:5:6")
out, _ = A.analyze(apply([("sw", 0, "state=LISTEN l=loop lport=5005 r", "state=LISTEN l=wild lport=5005 r", 3),
                          ("sw", 0, "state=LISTEN l=own lport=2559", "state=LISTEN l=wild lport=2559", 3)]), expect_wild=("2559",))
check("detail: expected and unexpected wildcard ports are counted apart",
      [l for l in out if l.startswith("check wildcard")][0], "check wildcard grade=WARN wild=2 expected=1 unexpected=1 ports=tcp:5005")
out, _ = A.analyze(read("fixtures", "busy.txt"), expect_wild=("2559", "546", "icmp"))
check("detail: busy fixture with three expected ports",
      [l for l in out if l.startswith("check wildcard")][0],
      "check wildcard grade=WARN wild=6 expected=3 unexpected=3 ports=tcp:5005,tcp:6006,udp:5353")
out, _ = A.analyze(apply([("sw", 1, "state=ESTAB l=own lport=2559", "state=ESTAB l=wild lport=2559", 1)]))
check("detail: a connection from a wildcard address is not counted as a wildcard listener in its sample",
      [t for t in out[4].split() if t.startswith(("i=", "wild="))], ["i=1", "wild=0"])
out, _ = A.analyze(apply([("sw", 2, "h ino=101 " + NODE_H, "h ino=101 who=node comm=postfiatd fds=2 netns=1 pidns=1 cgroup=1", 1),
                          ("sw", 2, "nodefds=6", "nodefds=7", 1)]))
check("detail: the socket row shows the largest number of descriptors one holder had",
      [t for l in out if l.startswith("socket n=2 ") for t in l.split() if t.startswith("holders=")], ["holders=node:postfiatd:2"])
out, _ = A.analyze(apply([("cut", 3), ("cut", 2), ("cut", 1)]))
check("no complete sample: every per-sample check UNKNOWN",
      [l.split()[2] for l in out if l.startswith("check ")],
      ["grade=UNKNOWN", "grade=OK"] + ["grade=UNKNOWN"] * 8)
out, _ = A.analyze("")
check("empty input: ten UNKNOWN", [l for l in out if l.startswith("verdict")][0], "verdict grade=UNKNOWN ok=0 warn=0 unknown=10")

# ---- 3. options and exit codes ----------------------------------------------


def run_main(args):
    so, se = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = io.StringIO(), io.StringIO()
    try:
        rc = A.main(["sockcensus.py"] + args)
        return rc, sys.stdout.getvalue(), sys.stderr.getvalue()
    finally:
        sys.stdout, sys.stderr = so, se


T = tempfile.mkdtemp(prefix="sockcensus-selftest.")
try:
    bp, yp = os.path.join(HERE, "fixtures", "base.txt"), os.path.join(HERE, "fixtures", "busy.txt")
    up = os.path.join(T, "unknown.txt")
    with open(up, "w") as f:
        f.write(apply([("rm", 0, "@end", 1)]))
    check("exit code 0 for the base fixture", run_main([bp])[0], 0)
    check("exit code 1 for the busy fixture", run_main([yp])[0], 1)
    check("exit code 2 for an UNKNOWN run", run_main([up])[0], 2)
    check("exit code 3 without a file", run_main([])[0], 3)
    check("exit code 3 for two files", run_main([bp, yp])[0], 3)
    check("exit code 3 for an unknown option", run_main([bp, "--nope"])[0], 3)
    check("exit code 3 for a file that is not there", run_main([os.path.join(T, "absent.txt")])[0], 3)
    rc, so, _ = run_main([yp, "--expect-wild", "2559,546,icmp,5005,6006,5353"])
    check("--expect-wild on the command line reaches the check",
          [l for l in so.splitlines() if l.startswith("check wildcard")][0],
          "check wildcard grade=OK wild=6 expected=6 unexpected=0 ports=-")
    wp = os.path.join(T, "renamed.txt")
    with open(wp, "w") as f:
        f.write(read("fixtures", "base.txt").replace("comm=dockerd", "comm=containerd"))
    check("--outside-comm on the command line: exit 0", run_main([wp, "--outside-comm", "containerd"])[0], 0)
    check("without it: exit 1", run_main([wp])[0], 1)
    check("output of main equals analyze()", run_main([bp])[1], "\n".join(A.analyze(read("fixtures", "base.txt"))[0]) + "\n")

    # ---- 4. the collector on a stand-in machine -----------------------------
    def ip(n):      # made-up addresses, built here so that no address literal is in the repository
        return ".".join(str(x) for x in (10, 9, 8, n))

    OWN, PA, PB = ip(2), ip(77), ip(88)
    V6OWN, V6P, V6Q = "fd00::2", "fd00::77", "fd00::99"
    LO, DNS, ANY = ".".join(("127", "0", "0", "1")), ".".join(("127", "0", "0", "11")), ".".join("0000")
    SS4 = "\n".join([
        "udp UNCONN 0 0 %s:40000 %s:* ino:90 sk:1 cgroup:/x <->" % (DNS, ANY),
        "tcp LISTEN 0 4096 %s:2559 %s:* ino:102 sk:2 <->" % (ANY, ANY),
        "tcp LISTEN 0 4096 %s:5005 %s:* ino:101 sk:3 <->" % (LO, ANY),
        "tcp LISTEN 0 4096 %s:41000 %s:* ino:91 sk:4 <->" % (DNS, ANY),
        "tcp ESTAB 0 0 %s:2559 %s:40123 timer:(keepalive,1min,0) ino:201 sk:5 <->" % (OWN, PA),
        "tcp ESTAB 0 0 %s:51000 %s:2559 ino:202 sk:6 <->" % (OWN, PB),
        "tcp ESTAB 0 0 %s:51001 %s:443 ino:203 sk:7 <->" % (OWN, PA),
        "tcp ESTAB 0 0 %s:5005 %s:43210 ino:0 sk:8 <->" % (LO, LO),
        "tcp TIME-WAIT 0 0 %s%%eth0:51002 %s:2559 timer:(timewait,10sec,0) ino:0 sk:9" % (OWN, OWN),
        "mptcp LISTEN 0 4096 %s:41000 %s:* ino:91 sk:a <->" % (DNS, ANY),
        "raw UNCONN 0 0 %s:icmp %s:* ino:97 sk:b <->" % (ANY, ANY),
        "garbage",
    ]) + "\n"
    SS6 = "\n".join([
        "tcp LISTEN 0 4096 [::ffff:%s]:50051 *:* ino:103 sk:c v6only:0 <->" % LO,
        "udp UNCONN 0 0 [::]:546 [::]:* ino:96 sk:d <->",
        "tcp ESTAB 0 0 [%s]:2559 [%s]:50000 ino:204 sk:e <->" % (V6OWN, V6P),
    ]) + "\n"
    SS6B = "\n".join([
        "tcp LISTEN 0 4096 [::ffff:%s]:50051 *:* ino:103 sk:c v6only:0 <->" % LO,
        "udp UNCONN 0 0 [::]:546 [::]:* ino:96 sk:d <->",
        "tcp ESTAB 0 0 [%s]:2559 [%s]:50000 ino:205 sk:f <->" % (V6OWN, V6Q),
    ]) + "\n"
    NETLINK = ("sk               Eth Pid        Groups   Rmem     Wmem     Dump  Locks    Drops    Inode\n"
               "0000000000000000 0   0          00000000 0        0        0     2        0        70\n"
               "0000000000000000 0   700        00000000 0        0        0     2        0        89\n"
               "0000000000000000 15  0          00000000 0        0        0     2        0        88\n")
    UNIX = ("Num       RefCount Protocol Flags    Type St Inode Path\n"
            "0000000000000000: 00000002 00000000 00010000 0001 01 120 /run/a-private-path\n"
            "0000000000000000: 00000002 00000000 00010000 0001 01\n")
    PACKET = "sk               RefCnt Type Proto  Iface R Rmem   User   Inode\n"
    SOCKSTAT = ("sockets: used 17\nTCP: inuse 7 orphan 0 tw 1 alloc 9 mem 3\nUDP: inuse 1 mem 0\n"
                "UDPLITE: inuse 0\nRAW: inuse 1\nFRAG: inuse 0 memory 0\n")
    SOCKSTAT6 = "TCP6: inuse 2\nUDP6: inuse 1\nUDPLITE6: inuse 0\nRAW6: inuse 0\nFRAG6: inuse 0 memory 0\n"
    SNMP = ("Ip: a b\nIp: 1 2\nTcp: RtoAlgorithm RtoMin RtoMax MaxConn ActiveOpens PassiveOpens AttemptFails "
            "EstabResets CurrEstab InSegs\nTcp: 1 200 120000 -1 10 20 3 4 5 999\nUdp: x\nUdp: 1\n")

    def stat(pid, comm, start):
        return "%d (%s) S 1 %d %d 0 -1 4194560 " % (pid, comm, pid, pid) + " ".join(["0"] * 12) + " %d 0 0\n" % start

    class Fake:
        def __init__(self, **kw):
            self.t = 7000000000000
            self.m = 0.0
            self.sleeps = []
            self.sample = 0
            self.node = "500"
            self.hostnet = "net:[H]"
            self.nopids = False
            self.files = {
                "/proc/500/cgroup": "0::/system.slice/docker-abc.scope\n", "/proc/600/cgroup": "0::/system.slice/docker-abc.scope\n",
                "/proc/700/cgroup": "0::/system.slice/docker.service\n",
                "/proc/500/comm": "postfiatd\n", "/proc/600/comm": "helper\n", "/proc/700/comm": "dockerd\n",
                "/proc/600/stat": stat(600, "helper", 4242), "/proc/700/stat": stat(700, "dockerd", 111),
                "/proc/500/net/netlink": NETLINK, "/proc/500/net/unix": UNIX, "/proc/500/net/packet": PACKET,
                "/proc/500/net/sockstat": SOCKSTAT, "/proc/500/net/sockstat6": SOCKSTAT6, "/proc/500/net/snmp": SNMP,
            }
            self.links = {"/proc/500/ns/net": "net:[A]", "/proc/500/ns/pid": "pid:[A]", "/proc/600/ns/net": "net:[A]",
                          "/proc/600/ns/pid": "pid:[A]", "/proc/700/ns/net": "net:[H]", "/proc/700/ns/pid": "pid:[H]",
                          "/proc/1/ns/pid": "pid:[H]"}
            self.fdt = {1: {}, 500: {"0": "/dev/null", "3": "socket:[101]", "4": "socket:[102]", "5": "socket:[103]",
                                     "6": "socket:[201]", "7": "socket:[202]", "8": "socket:[203]", "9": "socket:[204]",
                                     "10": "socket:[97]", "11": "socket:[120]", "12": "socket:[120]",
                                     "13": "anon_inode:[eventpoll]", "14": "socket:[999]"},
                        600: {"3": "socket:[88]", "4": "socket:[97]"},
                        700: {"5": "socket:[90]", "6": "socket:[91]", "7": "socket:[89]", "8": "socket:[5555]"},
                        800: "gone", 900: "denied"}
            self.__dict__.update(kw)

        def read(self, path):
            if self.sample == 2 and path in ("/proc/500/net/unix", "/proc/500/net/snmp", "/proc/500/net/sockstat6"):
                return None
            return self.files.get(path)

        def link(self, path):
            if path == "/proc/1/ns/net":
                return self.hostnet
            if path in self.links:
                return self.links[path]
            p = path.split("/")
            if len(p) == 5 and p[3] == "fd" and isinstance(self.fdt.get(int(p[2])), dict):
                return self.fdt[int(p[2])].get(p[4])
            return None

        def pids(self):
            return None if self.nopids else sorted(self.fdt)

        def fds(self, pid):
            v = self.fdt[pid]
            return v if isinstance(v, str) else sorted(v)

        def now_ns(self):
            self.t += 1000000
            return self.t

        def mono(self):
            return self.m

        def sleep(self, s):
            self.sleeps.append(s)
            self.m += s

        def kernel(self):
            return "fake-kernel"

        def node_pid(self):
            return self.node

        def state(self):
            return "StartedAt=S RestartCount=0"

        def ss(self, pid, fam):
            if fam == "4":
                self.sample += 1
                return SS4 if self.sample == 1 else None
            return SS6 if self.sample == 1 else SS6B

    def collect(fake, samples=2, interval=30.0):
        got = []
        C.run(fake, got.append, samples, interval)
        return got

    NH = "netns=1 pidns=1 cgroup=1"
    OH = "netns=0 pidns=0 cgroup=0"
    WANT = [
        "@begin collector=1 kernel=fake-kernel samples=2 interval_s=30",
        "@container before StartedAt=S RestartCount=0",
        "@ns node_comm=postfiatd net_known=1 pid_known=1 cgroup_known=1 shares_host_net=0",
        "@sample i=1 t_ns=7000001000000",
        "k fam=4 proto=udp state=UNCONN l=dockerdns lport=40000 r=wild rport=* ino=90 sub=0 holders=1",
        "h ino=90 who=o1 comm=dockerd fds=1 " + OH,
        "k fam=4 proto=tcp state=LISTEN l=wild lport=2559 r=wild rport=* ino=102 sub=0 holders=1",
        "h ino=102 who=node comm=postfiatd fds=1 " + NH,
        "k fam=4 proto=tcp state=LISTEN l=loop lport=5005 r=wild rport=* ino=101 sub=0 holders=1",
        "h ino=101 who=node comm=postfiatd fds=1 " + NH,
        "k fam=4 proto=tcp state=LISTEN l=dockerdns lport=41000 r=wild rport=* ino=91 sub=1 holders=0",
        "k fam=4 proto=tcp state=ESTAB l=own lport=2559 r=peer1 rport=eph ino=201 sub=0 holders=1",
        "h ino=201 who=node comm=postfiatd fds=1 " + NH,
        "k fam=4 proto=tcp state=ESTAB l=own lport=eph r=peer2 rport=2559 ino=202 sub=0 holders=1",
        "h ino=202 who=node comm=postfiatd fds=1 " + NH,
        "k fam=4 proto=tcp state=ESTAB l=own lport=eph r=peer1 rport=443 ino=203 sub=0 holders=1",
        "h ino=203 who=node comm=postfiatd fds=1 " + NH,
        "k fam=4 proto=tcp state=ESTAB l=loop lport=5005 r=loop rport=eph ino=0 sub=0 holders=0",
        "k fam=4 proto=tcp state=TIME-WAIT l=own lport=eph r=own rport=2559 ino=0 sub=0 holders=0",
        "k fam=4 proto=mptcp state=LISTEN l=dockerdns lport=41000 r=wild rport=* ino=91 sub=0 holders=1",
        "h ino=91 who=o1 comm=dockerd fds=1 " + OH,
        "k fam=4 proto=raw state=UNCONN l=wild lport=icmp r=wild rport=* ino=97 sub=0 holders=2",
        "h ino=97 who=node comm=postfiatd fds=1 " + NH,
        "h ino=97 who=o2 comm=helper fds=1 " + NH,
        "k fam=6 proto=tcp state=LISTEN l=loop lport=50051 r=wild rport=* ino=103 sub=0 holders=1",
        "h ino=103 who=node comm=postfiatd fds=1 " + NH,
        "k fam=6 proto=udp state=UNCONN l=wild lport=546 r=wild rport=* ino=96 sub=0 holders=0",
        "k fam=6 proto=tcp state=ESTAB l=own lport=2559 r=peer3 rport=eph ino=204 sub=0 holders=1",
        "h ino=204 who=node comm=postfiatd fds=1 " + NH,
        "k fam=nl proto=netlink state=eth0 l=- lport=- r=- rport=- ino=89 sub=0 holders=1",
        "h ino=89 who=o1 comm=dockerd fds=1 " + OH,
        "k fam=nl proto=netlink state=eth15 l=- lport=- r=- rport=- ino=88 sub=0 holders=1",
        "h ino=88 who=o2 comm=helper fds=1 " + NH,
        "k fam=ux proto=unix state=st01 l=- lport=- r=- rport=- ino=120 sub=0 holders=1",
        "h ino=120 who=node comm=postfiatd fds=2 " + NH,
        "p scanned=4 gone=1 denied=1 nodefds=11 nsprocs=2 nl_kernel=1",
        "s4 sockets_used=17 tcp_inuse=7 tcp_orphan=0 tcp_tw=1 tcp_alloc=9 udp_inuse=1 raw_inuse=1",
        "s6 tcp6_inuse=2 udp6_inuse=1 raw6_inuse=0",
        "t active=10 passive=20 fails=3 resets=4 curr=5",
        "@done i=1 t_ns=7000002000000",
        "@sample i=2 t_ns=7000003000000",
        "x what=ss fam=4",
        "x what=unix",
        "k fam=6 proto=tcp state=LISTEN l=loop lport=50051 r=wild rport=* ino=103 sub=0 holders=1",
        "h ino=103 who=node comm=postfiatd fds=1 " + NH,
        "k fam=6 proto=udp state=UNCONN l=wild lport=546 r=wild rport=* ino=96 sub=0 holders=0",
        "k fam=6 proto=tcp state=ESTAB l=own lport=eph r=peer4 rport=eph ino=205 sub=0 holders=0",
        "k fam=nl proto=netlink state=eth0 l=- lport=- r=- rport=- ino=89 sub=0 holders=1",
        "h ino=89 who=o1 comm=dockerd fds=1 " + OH,
        "k fam=nl proto=netlink state=eth15 l=- lport=- r=- rport=- ino=88 sub=0 holders=1",
        "h ino=88 who=o2 comm=helper fds=1 " + NH,
        "p scanned=4 gone=1 denied=1 nodefds=11 nsprocs=2 nl_kernel=1",
        "s4 sockets_used=17 tcp_inuse=7 tcp_orphan=0 tcp_tw=1 tcp_alloc=9 udp_inuse=1 raw_inuse=1",
        "x what=sockstat6",
        "x what=snmp",
        "@done i=2 t_ns=7000004000000",
        "@labels peers=4 others=2",
        "@container after StartedAt=S RestartCount=0",
        "@end",
    ]
    fake = Fake()
    got = collect(fake)
    check("collector: number of lines", len(got), len(WANT))
    for n, (g, e) in enumerate(zip(got, WANT), 1):
        check("collector line %d: %s" % (n, e), g, e)
    check("collector: one sleep of the interval between two samples", fake.sleeps, [30.0])
    text = "\n".join(got)
    for label, addr in (("own", OWN), ("peer A", PA), ("peer B", PB), ("own v6", V6OWN), ("peer v6", V6P),
                        ("second peer v6", V6Q), ("loopback", LO), ("resolver", DNS), ("a path of a unix socket", "private-path")):
        check("collector: %s does not appear in the output" % label, addr in text, False)
    check("collector: the analyzer grades its second sample UNKNOWN for what was missing",
          [l.split()[2] for l in A.analyze(text + "\n")[0] if l.startswith("check ")],
          ["grade=UNKNOWN", "grade=OK"] + ["grade=UNKNOWN"] * 8)
    got = collect(Fake(node=""))
    check("collector without a container: four lines", got,
          ["@begin collector=1 kernel=fake-kernel samples=2 interval_s=30", "@container before StartedAt=S RestartCount=0",
           "@error no node process", "@end"])
    check("collector: process id 0 is no node", collect(Fake(node="0"))[2], "@error no node process")
    check("collector: host network namespace is reported", collect(Fake(hostnet="net:[A]"), 1)[2],
          "@ns node_comm=postfiatd net_known=1 pid_known=1 cgroup_known=1 shares_host_net=1")
    got = collect(Fake(nopids=True), 1)
    check("collector: /proc not listable gives an x line", "x what=proc" in got, True)
    check("collector: and nothing is counted as scanned", [l for l in got if l.startswith("p ")][0],
          "p scanned=0 gone=0 denied=0 nodefds=0 nsprocs=0 nl_kernel=2")
    check("collector: then both netlink rows with port id 0 count as the kernel's",
          [l for l in got if "proto=netlink" in l],
          ["k fam=nl proto=netlink state=eth0 l=- lport=- r=- rport=- ino=89 sub=0 holders=0"])
    f3 = Fake()
    collect(f3, 3, 30.0)
    check("collector: sleeps aim at multiples of the interval", f3.sleeps, [30.0, 30.0])
    f4 = Fake()
    f4.m = 0.0
    orig = f4.ss

    def slow(pid, fam):
        if fam == "4":
            f4.m += 12.5
        return orig(pid, fam)
    f4.ss = slow
    collect(f4, 2, 30.0)
    check("collector: time spent in a sample is taken off the sleep", f4.sleeps, [17.5])
    for a, want in (("*", "wild"), (ANY, "wild"), ("::", "wild"), (DNS, "dockerdns"), ("::ffff:" + DNS, "dockerdns"),
                    (LO, "loop"), (".".join(("127", "5", "6", "7")), "loop"), ("::1", "loop"), ("::ffff:" + LO, "loop"),
                    (OWN, None), (V6OWN, None)):
        check("addr_class of a %s address" % (want or "plain"), C.addr_class(a), want)
    check("split_addr: bracketed IPv6", C.split_addr("[%s]:2559" % V6OWN), (V6OWN, "2559"))
    check("split_addr: scope is cut", C.split_addr("%s%%eth0:53" % OWN), (OWN, "53"))
    check("split_addr: star", C.split_addr("*:*"), ("*", "*"))
    check("split_addr: no colon", C.split_addr("weird"), ("weird", "?"))
    check("clean: other characters become ?", C.clean("a b\tc;d"), "a?b?c?d")
    check("clean: empty becomes ?", C.clean("  "), "?")
    check("table: absent counter is -", C.table("TCP: inuse 7\n", C.STAT4),
          "sockets_used=- tcp_inuse=7 tcp_orphan=- tcp_tw=- tcp_alloc=- udp_inuse=- raw_inuse=-")
    check("snmp_tcp: one Tcp line only gives -", C.snmp_tcp("Tcp: ActiveOpens\n"), "active=- passive=- fails=- resets=- curr=-")
    check("the collector asks ss for TCP, UDP, raw and MPTCP, all states, with inode, no names",
          (C.SS_ARGS["4"], C.SS_ARGS["6"]), (["ss", "-H", "-4", "-tuwMane"], ["ss", "-H", "-6", "-tuwMane"]))
    # main(): the hash on stderr is the hash of stdout
    so, se = sys.stdout, sys.stderr

    class Out:
        def __init__(self):
            self.buffer = io.BytesIO()
    sys.stdout, sys.stderr = Out(), io.StringIO()
    real = C.Host
    try:
        C.Host = lambda container: Fake()
        C.main(["host-collect.py", "2", "30"])
        data, err = sys.stdout.buffer.getvalue(), sys.stderr.getvalue()
    finally:
        C.Host = real
        sys.stdout, sys.stderr = so, se
    check("collector main: stdout is the same lines", data.decode(), "\n".join(WANT) + "\n")
    check("collector main: stderr carries the SHA-256 of stdout", err, "host_sha256 %s\n" % hashlib.sha256(data).hexdigest())

    # ---- 5. awk recount -------------------------------------------------------
    def compare(folder, path):
        r = subprocess.run(["bash", os.path.join(folder, "compare.sh"), path], capture_output=True, text=True)
        lines = r.stdout.strip().splitlines()
        return r.returncode, lines[-1] if lines else "", [l for l in lines if l.startswith("MISMATCH")]
    check("awk recount equals the analyzer on the base fixture", compare(HERE, bp), (0, "figures=74 mismatches=0", []))
    check("awk recount equals the analyzer on the busy fixture", compare(HERE, yp), (0, "figures=54 mismatches=0", []))
    cp = os.path.join(T, "collector.txt")
    with open(cp, "w") as f:
        f.write(text + "\n")
    check("the comparison refuses a run with missing inputs (the stand-in collector's second sample)", compare(HERE, cp),
          (2, "skipped: the run has missing inputs or no end line", []))
    with open(cp, "w") as f:
        f.write(apply([("rm", 0, "@end", 1)]))
    check("the comparison refuses a run without an end line", compare(HERE, cp)[0], 2)
    W = os.path.join(T, "wrong")
    os.mkdir(W)
    for fn in ("compare.sh", "sockcensus.py", "recount.awk"):
        shutil.copy(os.path.join(HERE, fn), W)
    with open(os.path.join(W, "recount.awk")) as f:
        src = f.read()
    assert src.count('st == "CLOSE-WAIT"') == 1
    with open(os.path.join(W, "recount.awk"), "w") as f:
        f.write(src.replace('st == "CLOSE-WAIT"', 'st == "CLOSE-WAIT-x"'))
    check("a recount that forgets CLOSE-WAIT is reported as a mismatch", compare(W, bp),
          (1, "figures=74 mismatches=2", ["MISMATCH sample[i=3].estab tool=3 awk=2", "MISMATCH sample[i=3].differ tool=0 awk=1"]))
finally:
    shutil.rmtree(T, ignore_errors=True)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
