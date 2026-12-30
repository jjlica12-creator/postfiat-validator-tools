#!/usr/bin/env python3
"""Self-test for peertcp.py, host-collect.sh and compare.sh. One line per check.
The expected values for fixtures/base.txt were worked out by hand
(fixtures/EXPECTED.md). Use: python3 selftest.py
TOOL_DIR=<dir> tests the copies of the tool and collector in <dir> (mutants.py)."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("TOOL_DIR", HERE)
sys.path.insert(0, DIR)
import peertcp as T  # noqa: E402

BASE = open(os.path.join(HERE, "fixtures", "base.txt")).read()
passed = failed = 0

# Hand-worked output for fixtures/base.txt (fixtures/EXPECTED.md). Every
# key=value below is one check.
BASE_WANT = """window samples=4 expected=4 elapsed_s=180.750 ledgers=60 complete=yes container_same=yes
conns all=6 peer=5 other=1 stable=3 opened=1 closed=1 brief=0 gap=0 reset=0 inbound=2 outbound=3 peers=5
total tx_bytes=1080090 rx_bytes=1320010 retrans_bytes=15045 retrans_pct=1.393 tx_per_ledger=18001.5 rx_per_ledger=22000.2 tx_bps=47805 rx_bps=58424
direction dir=in conns=2 tx_bytes=280000 rx_bytes=320000 tx_share=25.92 rx_share=24.24
direction dir=out conns=3 tx_bytes=800090 rx_bytes=1000010 tx_share=74.08 rx_share=75.76
concentration top=peer01:2559/40001 top_share=62.50 conns_for_half=1
conn id=peer01:2559/40001 dir=out status=stable seen=4 reset=no tx_bytes=600000 rx_bytes=900000 acked_bytes=599500 retrans_bytes=3000 retrans_segs=3 retrans_pct=0.500 tx_share=55.55 rx_share=68.18 tx_per_ledger=10000.0 rx_per_ledger=15000.0 rtt_min=20.000 rtt_med=23.000 rtt_max=30.000 minrtt=18.250 lastrcv_max_ms=250 busy_pct=50.00 rwnd_pct=2.00 sndbuf_pct=0.00 recvq_samples=1 sendq_samples=2
conn id=peer02:51000/2559 dir=in status=stable seen=4 reset=no tx_bytes=200000 rx_bytes=300000 acked_bytes=200000 retrans_bytes=0 retrans_segs=0 retrans_pct=0.000 tx_share=18.52 rx_share=22.73 tx_per_ledger=3333.3 rx_per_ledger=5000.0 rtt_min=305.000 rtt_med=315.000 rtt_max=330.000 minrtt=290.000 lastrcv_max_ms=16000 busy_pct=10.00 rwnd_pct=0.00 sndbuf_pct=0.40 recvq_samples=0 sendq_samples=0
conn id=peer03:2559/40002 dir=out status=closed seen=2 reset=no tx_bytes=200000 rx_bytes=100000 acked_bytes=188000 retrans_bytes=12000 retrans_segs=8 retrans_pct=6.000 tx_share=18.52 rx_share=7.58 tx_per_ledger=n/a rx_per_ledger=n/a rtt_min=40.000 rtt_med=42.000 rtt_max=44.000 minrtt=35.000 lastrcv_max_ms=300 busy_pct=20.00 rwnd_pct=0.00 sndbuf_pct=0.00 recvq_samples=0 sendq_samples=0
conn id=peer04:52000/2559 dir=in status=opened seen=2 reset=no tx_bytes=80000 rx_bytes=20000 acked_bytes=80000 retrans_bytes=0 retrans_segs=0 retrans_pct=0.000 tx_share=7.41 rx_share=1.52 tx_per_ledger=n/a rx_per_ledger=n/a rtt_min=55.000 rtt_med=60.000 rtt_max=65.000 minrtt=50.000 lastrcv_max_ms=400 busy_pct=10.00 rwnd_pct=0.00 sndbuf_pct=0.00 recvq_samples=0 sendq_samples=0
conn id=peer05:2559/40003 dir=out status=stable seen=4 reset=no tx_bytes=90 rx_bytes=10 acked_bytes=90 retrans_bytes=45 retrans_segs=1 retrans_pct=50.000 tx_share=0.01 rx_share=0.00 tx_per_ledger=1.5 rx_per_ledger=0.2 rtt_min=100.000 rtt_med=100.000 rtt_max=100.000 minrtt=99.000 lastrcv_max_ms=14999 busy_pct=0.00 rwnd_pct=0.00 sndbuf_pct=0.00 recvq_samples=0 sendq_samples=0
conn id=self02:33000/5005 dir=other status=brief seen=1 reset=no tx_bytes=n/a rx_bytes=n/a acked_bytes=n/a retrans_bytes=n/a retrans_segs=n/a retrans_pct=n/a tx_share=n/a rx_share=n/a tx_per_ledger=n/a rx_per_ledger=n/a rtt_min=0.100 rtt_med=0.100 rtt_max=0.100 minrtt=n/a lastrcv_max_ms=0 busy_pct=n/a rwnd_pct=n/a sndbuf_pct=n/a recvq_samples=0 sendq_samples=0
namespace out_segs=1000 retrans_segs=20 in_segs=1200 active_opens=0 passive_opens=2 attempt_fails=1 estab_resets=1 conn_segs_out=982 conn_retrans_segs=12 coverage_pct=98.20 ns_retrans_pct=2.000
interface name=eth0 tx_bytes=1150000 rx_bytes=1400000 tx_packets=1000 rx_packets=1200
check input grade=OK value=4/4
check container grade=OK value=same
check ledgers grade=OK value=60
check counter_resets grade=OK value=0
check retrans_total grade=WARN value=1.393
check retrans_worst grade=FAIL value=6.000 conn=peer03:2559/40002
check silence grade=WARN value=16000 conn=peer02:51000/2559
check peer_window grade=WARN value=2.00 conn=peer01:2559/40001
check send_buffer grade=OK value=0.40 conn=peer02:51000/2559
check unread_data grade=OK value=0
check churn grade=OK value=1
check high_latency grade=WARN value=1
check coverage grade=OK value=98.20
verdict FAIL ok=8 warn=4 fail=1 unknown=0"""


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print("PASS %s" % name)
    else:
        failed += 1
        print("FAIL %s: got %r, want %r" % (name, got, want))


def run(text, **kw):
    res = T.analyze(text, **kw)
    return res if res else ("NONE", [])


def get(lines, prefix, key, sel=None):
    """value of key= on the first line that starts with prefix (and holds sel)"""
    for ln in lines:
        w = ln.split()
        if ln.startswith(prefix + " ") and (sel is None or sel in w):
            for x in w:
                if x.startswith(key + "="):
                    return x.split("=", 1)[1]
            return "<no key>"
    return "<no line>"


def chk(lines, name):
    return (get(lines, "check " + name, "grade"), get(lines, "check " + name, "value"))


def mk(conns, n=2, dt=100, led=(100, 130), snmp="auto", other="", head_n=None, end=True,
       before="StartedAt=a RestartCount=0", after="StartedAt=a RestartCount=0"):
    """A small collection. conns: list of (local, peer, [tokens for sample 1, 2, ...]);
    a token text of None means the connection is absent in that sample."""
    L = ["@begin collector=1 kernel=t n=%d interval=%d" % (head_n or n, dt),
         "@container before " + before]
    for i in range(n):
        L.append("@sample %d t_ns=%d" % (i + 1, (2000000000 + i * dt) * 10 ** 9))
        L.append("ssrc 0")
        k = 0
        for local, peer, toks in conns:
            if toks[i] is not None:
                q = "recvq=0 sendq=0"
                t = toks[i]
                if t.startswith("recvq="):
                    q, t = " ".join(t.split()[:2]), " ".join(t.split()[2:])
                L.append("s %s %s %s cubic %s" % (local, peer, q, t))
                k += 1
        L.append("sn %d" % k)
        if snmp == "auto":
            L.append("snmp ActiveOpens=1 PassiveOpens=1 AttemptFails=0 EstabResets=0 CurrEstab=1 "
                     "InSegs=%d OutSegs=%d RetransSegs=%d InErrs=0 OutRsts=0" % (i * 1000, i * 1000, i))
        elif snmp:
            L.append(snmp[i])
        L.append("dev eth0 rx_bytes=%d rx_packets=%d tx_bytes=%d tx_packets=%d" % (i, i, i, i))
        if led:
            L.append("led %d" % (led[0] + (led[1] - led[0]) * i // (n - 1) if n > 1 else led[0]))
        L.append("q t_ns=1")
    if other:
        L.append(other)
    if after is not None:
        L.append("@container after " + after)
    if end:
        L.append("@end")
    return "\n".join(L) + "\n"


def one(tok1, tok2, **kw):
    """one outbound peer connection in two samples 100 s apart; 1000 segments by default"""
    return mk([("self01:40000", "peer01:2559", [tok1, tok2])], **kw)


OUT = ("self01:40000", "peer01:2559")
OK2 = ["rtt:10/1 bytes_sent:1000 segs_out:0 lastrcv:5", "rtt:10/1 bytes_sent:1001000 segs_out:1000 lastrcv:5"]

# ---- 1. the hand-worked fixture, figure by figure
verdict, lines = run(BASE)
want = BASE_WANT.splitlines()
check("base: number of output lines", len(lines), len(want))
for n, wl in enumerate(want):
    gl = lines[n].split() if n < len(lines) else []
    ww = wl.split()
    tag = " ".join(w for w in ww[:3] if "=" not in w or w.startswith(("id=", "dir=", "name=")))
    check("base line %d starts %s" % (n + 1, ww[0]), gl[:1], ww[:1])
    for x in ww[1:]:
        if "=" in x:
            k = x.split("=", 1)[0]
            got = [g for g in gl if g.startswith(k + "=")]
            check("base %s: %s" % (tag, x), got[0] if got else None, x)
check("base: verdict returned", verdict, "FAIL")
check("base: conn lines in order", [ln.split()[1] for ln in lines if ln.startswith("conn ")],
      ["id=peer01:2559/40001", "id=peer02:51000/2559", "id=peer03:2559/40002", "id=peer04:52000/2559",
       "id=peer05:2559/40003", "id=self02:33000/5005"])

# ---- 2. reading one socket line
c = T.parse_socket("self01:40001 peer01:2559 recvq=3 sendq=264 cubic wscale:10,9 rto:230 rtt:29.904/19.206 "
                   "bytes_sent:4176981604 bytes_retrans:59207 bytes_acked:4176922134 bytes_received:4567496824 "
                   "segs_out:17302294 segs_in:17081428 data_segs_out:11389882 send 3873729bps lastrcv:81 "
                   "pacing_rate 7747392bps delivery_rate 4109496bps app_limited busy:299702920ms "
                   "rwnd_limited:16ms(0.0%) sndbuf_limited:7ms(0.0%) retrans:2/114 minrtt:16.387".split())
for k, v in (("local", "self01"), ("lport", "40001"), ("peer", "peer01"), ("pport", "2559"), ("recvq", 3),
             ("sendq", 264), ("rtt", 29.904), ("minrtt", 16.387), ("lastrcv", 81), ("bytes_sent", 4176981604),
             ("bytes_retrans", 59207), ("bytes_acked", 4176922134), ("bytes_received", 4567496824),
             ("segs_out", 17302294), ("segs_in", 17081428), ("data_segs_out", 11389882),
             ("retrans_total", 114), ("busy_ms", 299702920), ("rwnd_ms", 16), ("sndbuf_ms", 7)):
    check("socket line: %s" % k, c[k], v)
c = T.parse_socket("self01:2559 peer09:40000 recvq=0 sendq=0 cubic".split())
check("socket line with no counters: every counter is 0",
      [c[k] for k in T.COUNTERS] + [c["rtt"], c["minrtt"], c["lastrcv"]], [0] * 11 + [None, None, 0])
check("ms() reads '16ms(0.0%)'", T.ms("16ms(0.0%)"), 16)
check("ms() reads '299702920ms'", T.ms("299702920ms"), 299702920)
check("median of 3", T.median([5.0, 1.0, 3.0]), 3.0)
check("median of 4", T.median([8.0, 1.0, 3.0, 4.0]), 3.5)
check("median of 1", T.median([7.0]), 7.0)
check("pct with zero base", T.pct(5, 0), None)
check("grade below warn", T.grade(0.999, (1.0, 5.0)), "OK")
check("grade at warn", T.grade(1.0, (1.0, 5.0)), "WARN")
check("grade at fail", T.grade(5.0, (1.0, 5.0)), "FAIL")
check("grade of nothing", T.grade(None, (1.0, 5.0)), "OK")

# ---- 3. limits, each at the limit and just below (one connection, 100 s, 1,000,000 bytes sent)
def rt(n):
    return chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:5 segs_out:0",
                       "rtt:10/1 bytes_sent:1001000 bytes_retrans:%d lastrcv:5 segs_out:1000" % n))[1], "retrans_total")
check("retrans_total 4999 of 1000000", rt(4999), ("OK", "0.500"))
check("retrans_total 5000 of 1000000", rt(5000), ("WARN", "0.500"))
check("retrans_total 19999 of 1000000", rt(19999), ("WARN", "2.000"))
check("retrans_total 20000 of 1000000", rt(20000), ("FAIL", "2.000"))


def rw(n, sent=1000000):
    ln = run(one("rtt:10/1 bytes_sent:1000 lastrcv:5 segs_out:0",
                 "rtt:10/1 bytes_sent:%d bytes_retrans:%d lastrcv:5 segs_out:1000" % (1000 + sent, n)))[1]
    return chk(ln, "retrans_worst") + (get(ln, "check retrans_worst", "conn"),)
check("retrans_worst 9999 of 1000000", rw(9999), ("OK", "1.000", "peer01:2559/40000"))
check("retrans_worst 10000 of 1000000", rw(10000), ("WARN", "1.000", "peer01:2559/40000"))
check("retrans_worst 49999 of 1000000", rw(49999), ("WARN", "5.000", "peer01:2559/40000"))
check("retrans_worst 50000 of 1000000", rw(50000), ("FAIL", "5.000", "peer01:2559/40000"))
check("retrans_worst: 99999 bytes sent is too little to grade alone", rw(50000, 99999), ("OK", "n/a", "none"))
check("retrans_worst: 100000 bytes sent is graded", rw(50000, 100000), ("FAIL", "50.000", "peer01:2559/40000"))


def sil(n):
    return chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:5", "rtt:10/1 bytes_sent:2000 lastrcv:%d segs_out:1000" % n))[1], "silence")
check("silence 14999 ms", sil(14999), ("OK", "14999"))
check("silence 15000 ms", sil(15000), ("WARN", "15000"))
check("silence 59999 ms", sil(59999), ("WARN", "59999"))
check("silence 60000 ms", sil(60000), ("FAIL", "60000"))
check("silence counts the first sample too",
      chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:70000", "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:1000"))[1], "silence"),
      ("FAIL", "70000"))
ln4 = run(mk([OUT + (OK2 + [OK2[1]],), ("self01:2559", "peer02:50000", [None, "rtt:1/1 lastrcv:70000", None])], n=3))[1]
check("silence of a connection seen once still counts", chk(ln4, "silence") + (get(ln4, "check silence", "conn"),), ("FAIL", "70000", "peer02:50000/2559"))
for field, name in (("rwnd_limited", "peer_window"), ("sndbuf_limited", "send_buffer")):
    def lim(n):
        return chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:5 busy:500ms %s:100ms(1%%)" % field,
                           "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:1000 busy:90000ms %s:%dms(1%%)" % (field, 100 + n)))[1], name)
    check("%s 999 ms of 100 s" % name, lim(999), ("OK", "1.00"))
    check("%s 1000 ms of 100 s" % name, lim(1000), ("WARN", "1.00"))
    check("%s 9999 ms of 100 s" % name, lim(9999), ("WARN", "10.00"))
    check("%s 10000 ms of 100 s" % name, lim(10000), ("FAIL", "10.00"))
other_name = chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:5 busy:500ms rwnd_limited:100ms(1%)",
                         "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:1000 busy:90000ms rwnd_limited:20100ms(1%)"))[1], "send_buffer")
check("time held by the peer's window does not count as send buffer", other_name, ("OK", "0.00"))
ln = run(one("rtt:10/1 bytes_sent:1000 lastrcv:5 busy:1000ms", "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:1000 busy:26000ms"))[1]
check("busy share of the time", get(ln, "conn", "busy_pct"), "25.00")


def med(a, b, c3):
    ln = run(mk([OUT + (["rtt:%s/1 bytes_sent:1 lastrcv:5" % a, "rtt:%s/1 bytes_sent:2 lastrcv:5" % b,
                         "rtt:%s/1 bytes_sent:3 lastrcv:5 segs_out:2000" % c3],)], n=3))[1]
    return chk(ln, "high_latency") + (get(ln, "conn", "rtt_med"),)
check("high_latency: median 299.999", med("500", "299.999", "1"), ("OK", "0", "299.999"))
check("high_latency: median 300", med("500", "300", "1"), ("WARN", "1", "300.000"))


def unread(q):
    toks = ["recvq=%d sendq=0 rtt:1/1 bytes_sent:%d lastrcv:5 segs_out:%d" % (x, i + 1, i * 1000) for i, x in enumerate(q)]
    return chk(run(mk([OUT + (toks,)], n=len(q)))[1], "unread_data")
check("unread data in all of 3 samples", unread([7, 1, 2]), ("WARN", "1"))
check("unread data in 2 of 3 samples", unread([7, 0, 2]), ("OK", "0"))
check("unread data in all of 2 samples is too short to grade", unread([7, 9]), ("OK", "0"))


def churn(k):
    conns = [OUT + (["rtt:1/1 bytes_sent:1 lastrcv:5", "rtt:1/1 bytes_sent:2 lastrcv:5", "rtt:1/1 bytes_sent:3 lastrcv:5 segs_out:2000"],)]
    for j in range(k):
        conns.append(("self01:2559", "peer%02d:50000" % (j + 2), ["rtt:1/1 bytes_sent:1 lastrcv:5", "rtt:1/1 bytes_sent:2 lastrcv:5", None]))
    return chk(run(mk(conns, n=3))[1], "churn")
check("churn 0 closed", churn(0), ("OK", "0"))
check("churn 1 closed", churn(1), ("OK", "1"))
check("churn 2 closed", churn(2), ("WARN", "2"))
check("churn 4 closed", churn(4), ("WARN", "4"))
check("churn 5 closed", churn(5), ("FAIL", "5"))
ln = run(mk([OUT + (OK2 + [OK2[1]],), ("self01:2559", "peer02:50000", [None, "rtt:1/1 lastrcv:5", None]),
             ("self01:2559", "peer03:50000", [None, "rtt:1/1 lastrcv:5", None])], n=3))[1]
check("churn counts connections seen only in the middle", chk(ln, "churn"), ("WARN", "2"))
check("status of a connection seen only in the middle", get(ln, "conn", "status", "id=peer02:50000/2559"), "brief")
check("a connection seen once has no figures", get(ln, "conn", "tx_bytes", "id=peer02:50000/2559"), "n/a")
check("conns line counts brief", get(ln, "conns", "brief"), "2")


def cov(segs, snmp="auto"):
    return chk(run(one("rtt:10/1 bytes_sent:1000 lastrcv:5", "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:%d" % segs, snmp=snmp))[1], "coverage")
check("coverage 899 of 1000 segments", cov(899), ("WARN", "89.90"))
check("coverage 900 of 1000 segments", cov(900), ("OK", "90.00"))
check("coverage without the namespace counters", cov(900, snmp=["snmp missing", "snmp missing"]), ("UNKNOWN", "n/a"))
check("coverage when a namespace counter went down",
      cov(900, snmp=["snmp InSegs=5 OutSegs=5000 RetransSegs=5", "snmp InSegs=9 OutSegs=4000 RetransSegs=6"]), ("UNKNOWN", "n/a"))
for k3 in ("InSegs=5 OutSegs=5000 RetransSegs=7", "InSegs=10 OutSegs=5000 RetransSegs=5"):
    ln3 = run(one("rtt:10/1 bytes_sent:1000 lastrcv:5", "rtt:10/1 bytes_sent:2000 lastrcv:5 segs_out:900",
                  snmp=["snmp " + k3, "snmp InSegs=9 OutSegs=6000 RetransSegs=6"]))[1]
    check("namespace counter went down while segments were sent (%s)" % k3, (chk(ln3, "coverage"), [x for x in ln3 if x.startswith("namespace")]),
          (("UNKNOWN", "n/a"), ["namespace missing"]))
ln3 = run(mk([OUT + (["rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:2 segs_out:500"],),
              ("self02:5005", "self02:51000", ["rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:2 segs_out:400 retrans:0/3"])]))[1]
check("coverage counts every sampled connection, peers or not", (chk(ln3, "coverage"), get(ln3, "namespace", "conn_segs_out"), get(ln3, "namespace", "conn_retrans_segs")),
      (("OK", "90.00"), "900", "3"))
check("coverage when the namespace sent nothing",
      cov(900, snmp=["snmp InSegs=5 OutSegs=5000 RetransSegs=5", "snmp InSegs=9 OutSegs=5000 RetransSegs=6"]), ("UNKNOWN", "n/a"))

# ---- 4. UNKNOWN: missing input, counters that go down, gaps
v, ln = run(one(*OK2))
check("clean two-sample collection is OK", (v, ln[-1]), ("OK", "verdict OK ok=13 warn=0 fail=0 unknown=0"))
for name, text, key, want2 in (
        ("no @end line", one(*OK2, end=False), "input", ("UNKNOWN", "2/2")),
        ("fewer samples than announced", one(*OK2, head_n=3), "input", ("UNKNOWN", "2/3")),
        ("socket listing failed in one sample", one(*OK2).replace("ssrc 0", "ssrc 1", 1), "input", ("UNKNOWN", "2/2")),
        ("no socket listing result in one sample", one(*OK2).replace("ssrc 0\n", "", 1), "input", ("UNKNOWN", "2/2")),
        ("socket count differs from the lines", one(*OK2).replace("sn 1", "sn 2", 1), "input", ("UNKNOWN", "2/2")),
        ("no socket count line", one(*OK2).replace("sn 1\n", "", 1), "input", ("UNKNOWN", "2/2")),
        ("a line the collector could not read", one(*OK2).replace("sn 1", "bad fields=2\nsn 1", 1), "input", ("UNKNOWN", "2/2")),
        ("a socket line with a damaged number", one(*OK2).replace("sn 1", "s self01:1 peer07:2 recvq=0 sendq=0 bytes_sent:12x\nsn 1", 1), "input", ("UNKNOWN", "2/2")),
        ("the same connection twice in a sample", one(*OK2).replace("sn 1", "s self01:40000 peer01:2559 recvq=0 sendq=0 " + OK2[0] + "\nsn 2", 1), "input", ("UNKNOWN", "2/2")),
        ("container restarted", one(*OK2, after="StartedAt=b RestartCount=0"), "container", ("UNKNOWN", "changed-or-missing")),
        ("restart count changed", one(*OK2, after="StartedAt=a RestartCount=1"), "container", ("UNKNOWN", "changed-or-missing")),
        ("no container line after", one(*OK2, after=None), "container", ("UNKNOWN", "changed-or-missing")),
        ("no ledger numbers", one(*OK2, led=None), "ledgers", ("UNKNOWN", "n/a")),
        ("ledger number went backwards", one(*OK2, led=(130, 100)), "ledgers", ("UNKNOWN", "n/a")),
        ("ledger number did not move", one(*OK2, led=(100, 100)), "ledgers", ("UNKNOWN", "0")),
        ("one ledger number missing", one(*OK2).replace("led 130", "led", 1), "ledgers", ("UNKNOWN", "n/a")),
):
    v, ln = run(text)
    check("UNKNOWN: %s" % name, chk(ln, key), want2)
    check("UNKNOWN: %s: verdict" % name, v, "UNKNOWN")
    check("UNKNOWN: %s: one check unknown" % name, get(ln, "verdict", "unknown"), "1")
ln = run(one(*OK2, led=None))[1]
check("no ledgers: per-ledger figures are n/a", (get(ln, "total", "tx_per_ledger"), get(ln, "conn", "rx_per_ledger")), ("n/a", "n/a"))
check("no ledgers: byte totals still shown", get(ln, "total", "tx_bytes"), "1000000")
for field in ("bytes_sent", "bytes_acked", "bytes_received", "bytes_retrans", "segs_out", "segs_in", "data_segs_out"):
    t = mk([OUT + (OK2,), ("self01:2559", "peer02:50000", ["rtt:1/1 lastrcv:5 %s:500" % field, "rtt:1/1 lastrcv:5 %s:499" % field])])
    v, ln = run(t)
    check("reset of %s" % field, (v, chk(ln, "counter_resets"), get(ln, "conn", "reset", "id=peer02:50000/2559"),
                                  get(ln, "conn", "tx_bytes", "id=peer02:50000/2559"), get(ln, "total", "tx_bytes")),
          ("UNKNOWN", ("UNKNOWN", "1"), "yes", "n/a", "1000000"))
for a, b, name in (("retrans:0/9", "retrans:0/8", "retransmitted segments"), ("busy:9ms", "busy:8ms", "busy time"),
                   ("busy:9ms rwnd_limited:5ms(1%)", "busy:9ms rwnd_limited:4ms(1%)", "window-limited time"),
                   ("busy:9ms sndbuf_limited:5ms(1%)", "busy:9ms sndbuf_limited:4ms(1%)", "buffer-limited time")):
    ln = run(mk([OUT + (OK2,), ("self01:2559", "peer02:50000", ["rtt:1/1 lastrcv:5 " + a, "rtt:1/1 lastrcv:5 " + b])]))[1]
    check("reset of %s" % name, (chk(ln, "counter_resets"), get(ln, "conns", "reset")), (("UNKNOWN", "1"), "1"))
t = mk([OUT + (OK2 + [OK2[1]],), ("self01:2559", "peer02:50000", ["rtt:1/1 lastrcv:5 bytes_sent:9", "rtt:1/1 lastrcv:5 bytes_sent:5", "rtt:1/1 lastrcv:5 bytes_sent:20"])], n=3)
check("a counter that dips in the middle and ends higher is still a reset", chk(run(t)[1], "counter_resets"), ("UNKNOWN", "1"))
t = mk([OUT + (OK2 + [OK2[1]],), ("self01:2559", "peer02:50000", ["rtt:1/1 lastrcv:5 bytes_sent:9", None, "rtt:1/1 lastrcv:5 bytes_sent:20"])], n=3)
v, ln = run(t)
check("a connection that vanishes and returns", (v, chk(ln, "counter_resets"), get(ln, "conn", "status", "id=peer02:50000/2559"),
                                                   get(ln, "conns", "gap"), get(ln, "conn", "tx_bytes", "id=peer02:50000/2559")),
      ("UNKNOWN", ("UNKNOWN", "1"), "gap", "1", "n/a"))
t = mk([("self02:5005", "self02:40000", ["rtt:1/1 bytes_sent:9", "rtt:1/1 bytes_sent:5"]), OUT + (OK2,)])
check("a reset on a connection that is not a peer does not count", chk(run(t)[1], "counter_resets"), ("OK", "0"))
v, ln = run(mk([("self02:5005", "self02:40000", ["rtt:1/1 bytes_sent:9 segs_out:0", "rtt:1/1 bytes_sent:15 segs_out:1000"])]))
check("no peer connection at all", (v, chk(ln, "retrans_total"), chk(ln, "silence"), get(ln, "concentration", "top")),
      ("UNKNOWN", ("UNKNOWN", "n/a"), ("UNKNOWN", "n/a"), "n/a"))
check("not a collection: no @begin", T.analyze("hello\n"), None)
check("not a collection: no sample", T.analyze("@begin collector=1 n=2\n@end\n"), None)
check("one sample only", chk(run(mk([OUT + ([OK2[0]],)], n=1, head_n=1))[1], "input"), ("UNKNOWN", "1/1"))

# ---- 5. direction, totals, shares
t = mk([("self01:40000", "peer01:2559", OK2), ("self01:2559", "peer02:51000", ["rtt:1/1 bytes_sent:10 bytes_received:5", "rtt:1/1 bytes_sent:500010 bytes_received:250005"]),
        ("self01:6005", "peer03:51000", ["rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:901"]),
        ("self02:5005", "self02:51000", ["rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:801"])])
ln = run(t)[1]
check("direction by port", [get(ln, "conn", "dir", "id=" + i) for i in ("peer01:2559/40000", "peer02:51000/2559", "peer03:51000/6005", "self02:51000/5005")],
      ["out", "in", "other", "other"])
ln2 = run(mk([OUT + (OK2,), ("self02:2559", "self02:51000", ["rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:801"])]))[1]
check("a local address on the peer port is not a peer", (get(ln2, "conn", "dir", "id=self02:51000/2559"), get(ln2, "total", "tx_bytes"), get(ln2, "conns", "peer")), ("other", "1000000", "1"))
check("totals leave out connections that are not peers", (get(ln, "total", "tx_bytes"), get(ln, "total", "rx_bytes")), ("1500000", "250000"))
check("counts by direction", (get(ln, "conns", "inbound"), get(ln, "conns", "outbound"), get(ln, "conns", "other"), get(ln, "conns", "peers")), ("1", "1", "2", "2"))
check("direction shares", (get(ln, "direction dir=in", "tx_share"), get(ln, "direction dir=out", "tx_share"), get(ln, "direction dir=in", "rx_share")), ("33.33", "66.67", "100.00"))
check("no share for a connection that is not a peer", get(ln, "conn", "tx_share", "id=peer03:51000/6005"), "n/a")
check("bits per second", (get(ln, "total", "tx_bps"), get(ln, "total", "rx_bps")), ("120000", "20000"))
check("per ledger", (get(ln, "total", "tx_per_ledger"), get(ln, "conn", "tx_per_ledger", "id=peer02:51000/2559")), ("50000.0", "16666.7"))
ln = run(t, listen="6005", others=("5005",))[1]
check("another listening port", [get(ln, "conn", "dir", "id=" + i) for i in ("peer01:2559/40000", "peer02:51000/2559", "peer03:51000/6005")], ["out", "out", "in"])
t = mk([("self01:4%04d" % j, "peer%02d:2559" % j, ["rtt:1/1 bytes_sent:0", "rtt:1/1 bytes_sent:%d bytes_received:%d" % (s, r)])
        for j, (s, r) in enumerate(((100, 0), (100, 100), (300, 0), (0, 400)), 1)])
ln = run(t)[1]
check("concentration: top and connections for half", (get(ln, "concentration", "top"), get(ln, "concentration", "top_share"), get(ln, "concentration", "conns_for_half")),
      ("peer04:2559/40004", "40.00", "2"))
t2 = mk([("self01:4%04d" % j, "peer%02d:2559" % j, ["rtt:1/1 bytes_sent:0", "rtt:1/1 bytes_sent:500"]) for j in (1, 2)])
check("concentration: one connection with exactly half", get(run(t2)[1], "concentration", "conns_for_half"), "1")
check("order of conn lines by bytes", [x.split()[1] for x in ln if x.startswith("conn ")],
      ["id=peer04:2559/40004", "id=peer03:2559/40003", "id=peer02:2559/40002", "id=peer01:2559/40001"])
t = mk([OUT + (["rtt:1/1 bytes_sent:5", "rtt:1/1 bytes_sent:6", None],), ("self01:40001", "peer01:2559", [None, "rtt:1/1 bytes_sent:1", "rtt:1/1 bytes_sent:2 segs_out:2000"])], n=3)
ln = run(t)[1]
check("one peer, two connections", (get(ln, "conns", "peer"), get(ln, "conns", "peers"), get(ln, "conns", "opened"), get(ln, "conns", "closed")), ("2", "1", "1", "1"))
check("span of a connection that opened late", get(run(mk([OUT + ([None, "rtt:1/1 bytes_sent:1 busy:1ms", "rtt:1/1 bytes_sent:2 busy:50001ms"],)], n=3))[1], "conn", "busy_pct"), "50.00")

# ---- 6. command line: exit codes
tmp = tempfile.mkdtemp(prefix="peertcp-selftest.")
try:
    tool = os.path.join(DIR, "peertcp.py")
    def cli(text, *args):
        p = os.path.join(tmp, "in.txt")
        open(p, "w").write(text)
        r = subprocess.run([sys.executable, tool, p] + list(args), capture_output=True, text=True)
        return r.returncode, r.stdout.splitlines()
    check("exit 0 on OK", cli(one(*OK2))[0], 0)
    check("exit 1 on WARN", cli(one("rtt:10/1 bytes_sent:1000 lastrcv:5", "rtt:10/1 bytes_sent:2000 lastrcv:15000 segs_out:1000"))[0], 1)
    check("exit 2 on FAIL", cli(BASE)[0], 2)
    check("exit 3 on UNKNOWN", cli(one(*OK2, end=False))[0], 3)
    check("exit 4 on a file that is not a collection", cli("hello\n")[0], 4)
    check("exit 4 on a missing file", subprocess.run([sys.executable, tool, os.path.join(tmp, "none")], capture_output=True).returncode, 4)
    check("exit 4 without arguments", subprocess.run([sys.executable, tool], capture_output=True).returncode, 4)
    check("command line prints the same lines", cli(BASE)[1], lines)
    rc, ln = cli(one(*OK2), "--listen", "40000")
    check("--listen on the command line", get(ln, "conn", "dir"), "in")
    rc, ln = cli(one(*OK2), "--other-ports", "40000,1")
    check("--other-ports on the command line", get(ln, "conn", "dir"), "other")

    # ---- 7. awk recount against the tool
    cmp_sh = os.path.join(HERE, "compare.sh")
    p = os.path.join(tmp, "base.txt")
    open(p, "w").write(BASE)
    r = subprocess.run(["bash", cmp_sh, p], capture_output=True, text=True, env=dict(os.environ, TOOL_DIR=DIR))
    out = r.stdout.splitlines()
    check("compare.sh on the fixture: exit", r.returncode, 0)
    check("compare.sh on the fixture: no mismatch", [x for x in out if x.startswith("MISMATCH")], [])
    check("compare.sh on the fixture: last line", out[-1] if out else "", "figures=47 mismatches=0")
    aw = subprocess.run(["awk", "-f", os.path.join(HERE, "recount.awk"), p], capture_output=True, text=True).stdout.splitlines()
    for wantline in ("samples 4", "elapsed_s 180.750", "ledgers 60", "tx_bytes 1080090", "rx_bytes 1320010",
                     "retrans_bytes 15045", "retrans_pct 1.393", "conn.tx peer01:2559/40001 600000",
                     "conn.retrans_pct peer03:2559/40002 6.000", "coverage_pct 98.20", "closed 1", "opened 1"):
        check("awk recount of the fixture: %s" % wantline, wantline in aw, True)

    # ---- 8. the collector on a made-up input tree (addresses are built here, none is stored)
    sh = os.path.join(DIR, "host-collect.sh")
    root = os.path.join(tmp, "root")
    os.makedirs(os.path.join(root, "proc", "7", "net"))
    os.makedirs(os.path.join(tmp, "bin"))
    with open(os.path.join(tmp, "bin", "date"), "w") as h:
        h.write("#!/bin/bash\necho 1700000000123456789\n")
    os.chmod(os.path.join(tmp, "bin", "date"), 0o755)
    ip = lambda n: ".".join(["198", "51", "100", str(n)])
    me = ".".join(["172", "18", "0", "2"])
    lo = ".".join(["127", "0", "0", "1"])
    info = "\t cubic wscale:10,9 rto:230 rtt:29.9/19.2 bytes_sent:%d bytes_acked:%d send 3873729bps lastrcv:81 app_limited busy:77ms rwnd_limited:16ms(0.0%%) retrans:0/4 minrtt:16.387      \n"
    with open(os.path.join(root, "ss.1"), "w") as h:
        h.write("0      264    %s:49650     %s:2559 \n" % (me, ip(7)) + info % (1000, 990))
        h.write("3      0    %s:2559     [::ffff:%s]:40112 \n" % (me, ip(9)) + info % (10, 10))
    with open(os.path.join(root, "ss.2"), "w") as h:
        h.write("0      0    %s:2559     [::ffff:%s]:40112 \n" % (me, ip(9)) + info % (30, 30))
        h.write("0      0    %s:2559     %s:40113 \n" % (me, ip(9)) + info % (1, 1))
        h.write("0      0    %s:51000     %s:2559 \n" % (me, ip(7)) + info % (5, 5))
        h.write("0      0    %s:2559     [2001:db8::9]:40000 \n" % me + info % (6, 6))
        h.write("0      0    %s:5005     %s:33000 \n" % (lo, lo) + info % (7, 7))
        h.write("7 two\n")
    with open(os.path.join(root, "proc", "7", "net", "snmp"), "w") as h:
        h.write("Ip: Forwarding\nIp: 1\nTcp: RtoAlgorithm RtoMin RtoMax MaxConn ActiveOpens PassiveOpens AttemptFails EstabResets CurrEstab InSegs OutSegs RetransSegs InErrs OutRsts InCsumErrors\n"
                "Tcp: 1 200 120000 -1 5 6 7 8 9 10 11 12 13 14 15\nUdp: InDatagrams\nUdp: 3\n")
    with open(os.path.join(root, "proc", "7", "net", "dev"), "w") as h:
        h.write("Inter-|   Receive  |  Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                "    lo: 1 2 0 0 0 0 0 0 3 4 0 0 0 0 0 0\n  eth0: 100 20 0 0 0 0 0 0 300 40 0 0 0 0 0 0\n")
    open(os.path.join(root, "seq"), "w").write("555\n")
    env = dict(os.environ, ROOT=root, PID="7", PATH=os.path.join(tmp, "bin") + os.pathsep + os.environ["PATH"])
    p = subprocess.run(["bash", sh, "3", "0"], capture_output=True, text=True, env=env)
    L = p.stdout.splitlines()
    tail = "cubic wscale:10,9 rto:230 rtt:29.9/19.2 bytes_sent:%d bytes_acked:%d send 3873729bps lastrcv:81 app_limited busy:77ms rwnd_limited:16ms(0.0%%) retrans:0/4 minrtt:16.387"
    check("collector: header", L[:3], ["@begin collector=1 kernel=%s n=3 interval=0" % os.uname().release,
                                        "@container before StartedAt=test RestartCount=0", "@sample 1 t_ns=1700000000123456789"])
    check("collector: sample 1", L[3:11], [
        "ssrc 0",
        "s self01:49650 peer01:2559 recvq=0 sendq=264 " + tail % (1000, 990),
        "s self01:2559 peer02:40112 recvq=3 sendq=0 " + tail % (10, 10),
        "sn 2",
        "snmp ActiveOpens=5 PassiveOpens=6 AttemptFails=7 EstabResets=8 CurrEstab=9 InSegs=10 OutSegs=11 RetransSegs=12 InErrs=13 OutRsts=14",
        "dev eth0 rx_bytes=100 rx_packets=20 tx_bytes=300 tx_packets=40",
        "led 555",
        "q t_ns=1700000000123456789"])
    check("collector: sample 2 keeps each address's label, IPv4 shown as IPv6 is the same peer", L[11:20], [
        "@sample 2 t_ns=1700000000123456789",
        "ssrc 0",
        "s self01:2559 peer02:40112 recvq=0 sendq=0 " + tail % (30, 30),
        "s self01:2559 peer02:40113 recvq=0 sendq=0 " + tail % (1, 1),
        "s self01:51000 peer01:2559 recvq=0 sendq=0 " + tail % (5, 5),
        "s self01:2559 peer03:40000 recvq=0 sendq=0 " + tail % (6, 6),
        "s self02:5005 self02:33000 recvq=0 sendq=0 " + tail % (7, 7),
        "bad fields=2",
        "sn 5"])
    check("collector: sample 3 has no socket file", L[24:27], ["@sample 3 t_ns=1700000000123456789", "ssrc 1", "sn 0"])
    check("collector: end", L[-3:], ["@container after StartedAt=test RestartCount=0", "@labels peers=3 selves=2", "@end"])
    check("collector: no address in the output", [x for x in L if ip(7) in x or ip(9) in x or me in x or lo in x or "2001:" in x or "ffff" in x], [])
    check("collector: hash line on stderr", p.stderr.startswith("host_sha256 ") and len(p.stderr.split()[1]) == 64, True)
    d = T.parse(p.stdout)
    check("collector output parses", (len(d["samples"]), d["end"], d["bad"], d["samples"][0]["ssrc"], d["samples"][2]["ssrc"], d["samples"][1]["sn"]), (3, True, 1, "0", "1", 5))
    s0 = d["samples"][0]
    check("collector output: socket", (s0["socks"][("peer01", "2559", "49650")]["bytes_sent"], s0["socks"][("peer02", "40112", "2559")]["recvq"],
                                        s0["socks"][("peer01", "2559", "49650")]["rwnd_ms"], s0["socks"][("peer01", "2559", "49650")]["retrans_total"]), (1000, 3, 16, 4))
    check("collector output: namespace and interface", (s0["snmp"]["OutSegs"], s0["snmp"]["RetransSegs"], s0["dev"]["eth0"]["tx_bytes"], s0["led"]), (11, 12, 300, 555))
    check("collector output: verdict is UNKNOWN (a listing failed)", T.analyze(p.stdout)[0], "UNKNOWN")
    shutil.rmtree(os.path.join(root, "proc"))
    os.remove(os.path.join(root, "seq"))
    p = subprocess.run(["bash", sh, "1", "0"], capture_output=True, text=True, env=env)
    L = p.stdout.splitlines()
    check("collector without namespace files and ledger: lines", L[7:10], ["snmp missing", "dev missing", "led "])
    d = T.parse(p.stdout)
    check("collector without namespace files and ledger: parses", (d["samples"][0]["snmp"], d["samples"][0]["dev"], d["samples"][0]["led"]), (None, {}, None))
finally:
    if os.path.isdir(tmp) and os.path.basename(tmp).startswith("peertcp-selftest."):
        shutil.rmtree(tmp)

print("checks=%d passed=%d failed=%d" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
