#!/usr/bin/env python3
"""Self-test of netstack_audit.py on made-up counter files (no network, no real /proc).

Every case builds a small snapshot, changes one thing and checks the grade and the numbers.
Prints one line per assertion group and a final count. Exit 0 only if all pass.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("NETSTACK_TOOL_DIR", HERE))
import netstack_audit as na  # noqa: E402

TOOL = os.path.join(os.environ.get("NETSTACK_TOOL_DIR", HERE), "netstack_audit.py")
CFG = json.load(open(os.path.join(HERE, "thresholds.json")))
PASSED = FAILED = 0


def ok(cond, label):
    global PASSED, FAILED
    if cond:
        PASSED += 1
    else:
        FAILED += 1
        print("FAILED ASSERTION: " + label)


def group(name):
    print("ok so far %4d | %s" % (PASSED, name))


TCPEXT = ["SyncookiesSent", "RcvPruned", "ListenOverflows", "ListenDrops", "TCPTimeouts", "TCPAbortOnMemory",
          "TCPMemoryPressures", "TCPBacklogDrop", "TCPReqQFullDrop", "TCPSynRetrans", "TCPRcvQDrop"]
BASE = {
    "Tcp": {"ActiveOpens": 500, "InSegs": 900000, "OutSegs": 1000000, "RetransSegs": 2000, "InErrs": 0,
            "InCsumErrors": 0},
    "Udp": {"InDatagrams": 5000, "InErrors": 0, "RcvbufErrors": 0, "SndbufErrors": 0, "InCsumErrors": 0},
    "Ip": {"InReceives": 950000, "InHdrErrors": 0, "InDiscards": 0, "OutDiscards": 0, "OutNoRoutes": 0},
    "TcpExt": {k: 0 for k in TCPEXT},
}
NIC = {"rx_packets": 800000, "tx_packets": 700000, "rx_errors": 0, "tx_errors": 0, "rx_dropped": 0,
       "tx_dropped": 0, "rx_fifo_errors": 0, "rx_missed_errors": 0, "rx_crc_errors": 0,
       "tx_carrier_errors": 0, "collisions": 0}


def pairs(groups):
    out = ""
    for g in groups:
        names = list(groups[g])
        out += "%s: %s\n%s: %s\n" % (g, " ".join(names), g, " ".join(str(groups[g][n]) for n in names))
    return out


class Fix:
    """A healthy two-sample fixture. c1/c2 are the counters of sample 1 and 2."""

    def __init__(self):
        self.c1 = copy.deepcopy(BASE)
        self.c2 = copy.deepcopy(BASE)
        self.c2["Tcp"]["OutSegs"] += 6000
        self.c2["Tcp"]["RetransSegs"] += 6
        self.c2["Tcp"]["InSegs"] += 5500
        self.n1 = {"eth0": copy.deepcopy(NIC), "lo": copy.deepcopy(NIC)}
        self.n2 = copy.deepcopy(self.n1)
        self.n2["eth0"]["rx_packets"] += 5000
        self.n2["eth0"]["tx_packets"] += 5000
        self.kind = {"eth0": "physical", "lo": "loopback"}
        self.state = {"eth0": "up", "lo": "unknown"}
        self.soft1 = [[0x1000, 0, 0x10], [0x2000, 0, 0x20]]
        self.soft2 = [[0x1100, 0, 0x10], [0x2100, 0, 0x21]]
        self.sock = {"inuse": 10, "orphan": 0, "tw": 2, "alloc": 40, "mem": 100}
        self.ct = [50, 60, 1000]
        self.up = [1000000.0, 1000060.0]
        self.mono = [500.0, 560.0]
        self.req = 60
        self.sysctl = {"somaxconn": "4096\n", "netdev_max_backlog": "1000\n", "rmem_max": "4194304\n",
                       "wmem_max": "4194304\n", "tcp_max_syn_backlog": "256\n", "tcp_syncookies": "1\n",
                       "tcp_max_orphans": "16384\n", "tcp_mem": "44520\t59363\t89040\n"}
        self.drop = [set(), set()]       # text sources to leave out per sample

    def sample(self, i):
        c = (self.c1, self.c2)[i]
        n = (self.n1, self.n2)[i]
        soft = (self.soft1, self.soft2)[i]
        s = {"wall_utc": "2026-01-01T00:0%d:00Z" % i, "monotonic_s": self.mono[i],
             "netstat": pairs({"TcpExt": c["TcpExt"]}),
             "snmp": pairs({k: c[k] for k in ("Ip", "Tcp", "Udp")}),
             "sockstat": "sockets: used 211\nTCP: inuse %(inuse)d orphan %(orphan)d tw %(tw)d alloc %(alloc)d mem %(mem)d\nUDP: inuse 4 mem 0\n" % self.sock,
             "softnet_stat": "".join(" ".join("%08x" % v for v in row + [0] * 10) + "\n" for row in soft),
             "uptime": "%.2f 1234.56\n" % self.up[i],
             "conntrack_count": "%d\n" % self.ct[i], "conntrack_max": "%d\n" % self.ct[2]}
        s["interfaces"] = {k: {"kind": self.kind[k], "operstate": self.state[k], "statistics": dict(n[k])}
                           for k in n}
        for k in self.drop[i]:
            s[k] = None
        return s

    def snap(self):
        return {"tool": "netstack_audit", "version": na.VERSION, "requested_interval_s": self.req,
                "sysctl": dict(self.sysctl), "samples": [self.sample(0), self.sample(1)]}

    def res(self, cfg=None):
        return na.build(self.snap(), cfg or CFG)


def m_ok(res, key, want):
    return res["metrics"].get(key) == want


def chk(res, cid):
    for c in res["checks"]:
        if c["id"] == cid:
            return c
    return {"grade": "ABSENT", "value": None, "detail": ""}


def expect(f, cid, grade, label, value=None, cfg=None):
    r = f.res(cfg)
    c = chk(r, cid)
    ok(c["grade"] == grade, "%s: %s should be %s, got %s (%s)" % (label, cid, grade, c["grade"], c["detail"]))
    if value is not None:
        ok(c["value"] is not None and abs(c["value"] - value) < 1e-6,
           "%s: %s value should be %s, got %s" % (label, cid, value, c["value"]))
    return r


# ---- 1. healthy baseline
f = Fix()
r = f.res()
ok(r["overall"] == "PASS" and r["exit_code"] == 0, "healthy fixture is PASS / exit 0")
ok(r["counts"]["PASS"] == r["checks_total"] == len(r["checks"]), "every check of the healthy fixture passes")
ok(r["not_pass"] == [], "not_pass empty when healthy")
ok(r["checks_total"] == 22, "22 checks for one graded interface, got %d" % r["checks_total"])
ok(r["namespaces"] == {} and m_ok(r, "namespaces_sampled", ["host"]), "no extra namespace in the plain fixture")
m = r["metrics"]
ok(m["tcp_out_segs_delta"] == 6000 and m["tcp_retrans_segs_delta"] == 6, "retransmit deltas")
ok(m["tcp_retrans_pct_interval"] == 0.1, "retransmit pct interval = 6/6000*100")
ok(m["tcp_retrans_pct_boot"] == round(2006 * 100.0 / 1006000, 6), "retransmit pct since boot")
ok(m["interval_monotonic_s"] == 60.0 and m["same_boot"] is True, "interval and same_boot fields")
ok(m["softnet_cpus"] == 2 and m["softnet_time_squeeze_delta"] == 1, "softnet hex columns summed over CPUs")
ok(m["softnet_time_squeeze_per_min"] == 1.0, "softnet squeeze per minute")
ok(m["conntrack_count_peak"] == 60 and m["conntrack_pct"] == 6.0, "conntrack uses the higher sample")
ok(m["tcp_mem_pct_of_pressure"] == round(100 * 100.0 / 59363, 6), "tcp mem pct of the pressure value")
ok(r["interfaces"]["eth0"]["packets_delta"] == 10000 and r["interfaces"]["lo"]["graded"] is False,
   "interface deltas; loopback not graded")
ok(chk(r, "nic.lo.interval")["grade"] == "ABSENT", "no check for an ignored interface")
ok(r["thresholds"] == CFG, "thresholds are echoed in the result")
group("healthy baseline")

# ---- 2. grade helpers and limits (a value equal to a limit does not trip it)
ok(na.grade_high(None, 1, 5) == "UNKNOWN" and na.grade_low(None, 1, 5) == "UNKNOWN", "missing is UNKNOWN")
ok([na.grade_high(v, 1, 5) for v in (1, 1.01, 5, 5.01)] == ["PASS", "WARN", "WARN", "FAIL"], "grade_high limits")
ok([na.grade_low(v, 1024, 128) for v in (1024, 1023, 128, 127)] == ["PASS", "WARN", "WARN", "FAIL"], "grade_low limits")
ok(na.delta(5, 4) is None and na.delta(None, 4) is None and na.delta(4, 9) == 5, "delta")
ok(na.pct(1, 0) is None and na.pct(None, 5) is None and na.pct(1, 4) == 25.0, "pct")
ok(na.per_min(3, 30) == 6.0 and na.per_min(3, 0) is None and na.per_day(1, 43200) == 2.0, "per_min / per_day")
group("grade helpers")

# ---- 3. retransmits
f = Fix(); f.c2["Tcp"]["RetransSegs"] = f.c1["Tcp"]["RetransSegs"] + 60
expect(f, "tcp.retrans_interval", "PASS", "exactly 1%", 1.0)
f.c2["Tcp"]["RetransSegs"] += 1
r = expect(f, "tcp.retrans_interval", "WARN", "just above 1%")
ok(r["overall"] == "WARN" and r["exit_code"] == 1 and r["not_pass"] == ["tcp.retrans_interval"], "WARN overall, exit 1")
f.c2["Tcp"]["RetransSegs"] = f.c1["Tcp"]["RetransSegs"] + 300
expect(f, "tcp.retrans_interval", "WARN", "exactly 5%", 5.0)
f.c2["Tcp"]["RetransSegs"] += 1
r = expect(f, "tcp.retrans_interval", "FAIL", "just above 5%")
ok(r["overall"] == "FAIL" and r["exit_code"] == 2, "FAIL overall, exit 2")
f = Fix(); f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] + 99; f.c2["Tcp"]["RetransSegs"] = f.c1["Tcp"]["RetransSegs"]
expect(f, "tcp.retrans_interval", "PASS", "idle: 99 segments, none retransmitted", 0.0)
f.c2["Tcp"]["RetransSegs"] += 50
r = expect(f, "tcp.retrans_interval", "WARN", "50 retransmissions in 99 segments: too few for a rate, not a FAIL")
ok(chk(r, "tcp.retrans_interval")["value"] is None, "no rate is given below the minimum segment count")
f.c2["Tcp"]["OutSegs"] += 1
expect(f, "tcp.retrans_interval", "FAIL", "100 segments are enough for a rate", 50.0)
f = Fix(); f.drop = [set(), {"softnet_stat"}]
r = f.res()
ok(r["overall"] == "UNKNOWN" and r["exit_code"] == 3, "UNKNOWN overall, exit 3")
f = Fix(); f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] - 1
expect(f, "tcp.retrans_interval", "UNKNOWN", "OutSegs went backwards")
f = Fix(); f.c1["Tcp"]["RetransSegs"] = f.c2["Tcp"]["RetransSegs"] = 60000
expect(f, "tcp.retrans_boot", "FAIL", "since-boot above 5%")
expect(f, "tcp.retrans_interval", "PASS", "interval clean although boot is bad", 0.0)
f = Fix(); del f.c1["Tcp"]["RetransSegs"]; del f.c2["Tcp"]["RetransSegs"]
expect(f, "tcp.retrans_interval", "UNKNOWN", "RetransSegs absent")
expect(f, "tcp.retrans_boot", "UNKNOWN", "RetransSegs absent (boot)")
group("retransmits")

# ---- 4. listen queue
f = Fix(); f.c2["TcpExt"]["ListenDrops"] = 1; f.c2["TcpExt"]["ListenOverflows"] = 1
r = expect(f, "tcp.listen_interval", "WARN", "one listen drop", 1.0)
ok(r["metrics"]["listen_overflows_delta"] == 1 and r["metrics"]["listen_drops_boot"] == 1, "listen fields")
f.c2["TcpExt"]["ListenDrops"] = 10
expect(f, "tcp.listen_interval", "WARN", "10 per minute is the limit", 10.0)
f.c2["TcpExt"]["ListenDrops"] = 11
expect(f, "tcp.listen_interval", "FAIL", "11 per minute")
f = Fix(); f.mono = [500.0, 530.0]; f.req = 30; f.c2["TcpExt"]["ListenDrops"] = 6
expect(f, "tcp.listen_interval", "FAIL", "6 drops in 30 s is 12 per minute", 12.0)
f = Fix(); f.c1["TcpExt"]["ListenDrops"] = f.c2["TcpExt"]["ListenDrops"] = 200
expect(f, "tcp.listen_interval", "PASS", "old drops, none new", 0.0)
expect(f, "tcp.listen_boot", "WARN", "200 drops in 11.57 days", 200 * 86400.0 / 1000060.0)
f = Fix(); f.c1["TcpExt"]["ListenOverflows"] = 5
expect(f, "tcp.listen_interval", "UNKNOWN", "ListenOverflows went backwards")
f = Fix(); f.drop = [{"netstat"}, {"netstat"}]
r = expect(f, "tcp.listen_interval", "UNKNOWN", "netstat missing")
ok(chk(r, "tcp.queue_drops_interval")["grade"] == "UNKNOWN" and chk(r, "tcp.memory_events_interval")["grade"] == "UNKNOWN",
   "netstat missing: queue drops and memory events UNKNOWN")
ok(chk(r, "tcp.retrans_interval")["grade"] == "PASS", "netstat missing does not touch snmp checks")
group("listen queue")

# ---- 5. summed counters: queue drops, tcp in errors, udp, ip
for cid, grp, name, lim in (("tcp.queue_drops_interval", "TcpExt", "TCPBacklogDrop", 10),
                            ("tcp.queue_drops_interval", "TcpExt", "TCPRcvQDrop", 10),
                            ("tcp.queue_drops_interval", "TcpExt", "RcvPruned", 10),
                            ("tcp.queue_drops_interval", "TcpExt", "TCPReqQFullDrop", 10),
                            ("tcp.in_errors_interval", "Tcp", "InErrs", 10),
                            ("tcp.in_errors_interval", "Tcp", "InCsumErrors", 10),
                            ("udp.errors_interval", "Udp", "RcvbufErrors", 60),
                            ("udp.errors_interval", "Udp", "InErrors", 60),
                            ("ip.discards_interval", "Ip", "InDiscards", 60),
                            ("ip.discards_interval", "Ip", "OutNoRoutes", 60)):
    f = Fix(); f.c2[grp][name] += 1
    expect(f, cid, "WARN", "%s +1" % name, 1.0)
    f.c2[grp][name] = f.c1[grp][name] + lim
    expect(f, cid, "WARN", "%s at the fail limit" % name, float(lim))
    f.c2[grp][name] += 1
    expect(f, cid, "FAIL", "%s above the fail limit" % name)
f = Fix(); f.c2["TcpExt"]["TCPBacklogDrop"] = 2; f.c2["TcpExt"]["TCPRcvQDrop"] = 3
r = expect(f, "tcp.queue_drops_interval", "WARN", "two counters add up", 5.0)
ok(r["metrics"]["tcp_queue_sum_delta"] == 5 and r["metrics"]["tcp_queue_TCPRcvQDrop_delta"] == 3, "sum and per-counter fields")
f = Fix(); del f.c1["TcpExt"]["TCPRcvQDrop"]; del f.c2["TcpExt"]["TCPRcvQDrop"]
r = expect(f, "tcp.queue_drops_interval", "PASS", "one counter absent on this kernel", 0.0)
ok(r["metrics"]["tcp_queue_missing_counters"] == ["TCPRcvQDrop"], "absent counter is listed")
f = Fix(); f.c1["TcpExt"]["RcvPruned"] = 9
expect(f, "tcp.queue_drops_interval", "UNKNOWN", "RcvPruned went backwards")
f = Fix(); f.drop = [set(), {"snmp"}]
r = expect(f, "udp.errors_interval", "UNKNOWN", "snmp missing in sample 2")
ok(chk(r, "ip.discards_interval")["grade"] == "UNKNOWN" and chk(r, "tcp.retrans_interval")["grade"] == "UNKNOWN",
   "snmp missing: ip and retrans UNKNOWN")
group("summed drop and error counters")

# ---- 6. memory
f = Fix(); f.c2["TcpExt"]["TCPMemoryPressures"] = 1
expect(f, "tcp.memory_events_interval", "WARN", "one memory-pressure event")
f.c2["TcpExt"]["TCPAbortOnMemory"] = 1
expect(f, "tcp.memory_events_interval", "FAIL", "abort on memory")
f = Fix(); f.c1["TcpExt"]["TCPAbortOnMemory"] = f.c2["TcpExt"]["TCPAbortOnMemory"] = 7
r = expect(f, "tcp.memory_events_interval", "PASS", "old aborts, none new")
ok(r["metrics"]["tcp_abort_on_memory_boot"] == 7, "abort since-boot field")
f = Fix(); f.sock["mem"] = 41554
expect(f, "tcp.mem_usage", "PASS", "tcp mem just under 70% of pressure")
f.sock["mem"] = 41555
expect(f, "tcp.mem_usage", "WARN", "tcp mem just over 70%")
f.sock["mem"] = 59363
expect(f, "tcp.mem_usage", "WARN", "tcp mem at 100%", 100.0)
f.sock["mem"] = 59364
expect(f, "tcp.mem_usage", "FAIL", "tcp mem above pressure")
f = Fix(); f.sysctl["tcp_mem"] = None
expect(f, "tcp.mem_usage", "UNKNOWN", "tcp_mem unreadable")
f = Fix(); f.sysctl["tcp_mem"] = "1 2\n"
expect(f, "tcp.mem_usage", "UNKNOWN", "tcp_mem malformed")
f = Fix(); f.sock["orphan"] = 8192
expect(f, "tcp.orphans", "PASS", "orphans at 50%", 50.0)
f.sock["orphan"] = 8193
expect(f, "tcp.orphans", "WARN", "orphans over 50%")
f.sock["orphan"] = 14746
expect(f, "tcp.orphans", "FAIL", "orphans over 90%")
f = Fix(); f.drop = [set(), {"sockstat"}]
expect(f, "tcp.orphans", "UNKNOWN", "sockstat missing")
group("memory and sockets")

# ---- 7. softnet
f = Fix(); f.soft2[1][1] = 1
expect(f, "softnet.dropped_interval", "WARN", "one softnet drop", 1.0)
f.soft2[0][1] = 10
expect(f, "softnet.dropped_interval", "FAIL", "11 softnet drops per minute", 11.0)
f = Fix(); f.soft2[0][2] = 0x10 + 60
expect(f, "softnet.time_squeeze_interval", "WARN", "61 squeezes per minute", 61.0)
f.soft2[0][2] = 0x10 + 59
expect(f, "softnet.time_squeeze_interval", "PASS", "60 squeezes per minute", 60.0)
f.soft2[0][2] = 0x10 + 600
expect(f, "softnet.time_squeeze_interval", "FAIL", "601 squeezes per minute")
f = Fix(); f.soft1[0][1] = 0xff; f.soft2[0][1] = 0x10f
expect(f, "softnet.dropped_interval", "FAIL", "hex ff -> 10f is 16 drops", 16.0)
f = Fix(); f.drop = [{"softnet_stat"}, set()]
expect(f, "softnet.dropped_interval", "UNKNOWN", "softnet missing in sample 1")
ok(na.parse_softnet("zz 00 00\n") is None and na.parse_softnet("00 00\n") is None and na.parse_softnet("") is None,
   "bad or short softnet text gives None")
group("softnet")

# ---- 8. conntrack
f = Fix(); f.ct = [700, 100, 1000]
expect(f, "conntrack.usage", "PASS", "70% (first sample is the peak)", 70.0)
f.ct = [100, 701, 1000]
expect(f, "conntrack.usage", "WARN", "70.1%")
f.ct = [901, 100, 1000]
expect(f, "conntrack.usage", "FAIL", "90.1%")
f = Fix(); f.drop = [{"conntrack_count", "conntrack_max"}, {"conntrack_count", "conntrack_max"}]
r = expect(f, "conntrack.usage", "UNKNOWN", "conntrack files missing, required")
ok(r["metrics"]["conntrack_checked"] is True, "conntrack_checked true when required")
cfg2 = dict(CFG, conntrack_required=False)
r = expect(f, "conntrack.usage", "ABSENT", "conntrack missing, not required", cfg=cfg2)
ok(r["metrics"]["conntrack_checked"] is False and r["overall"] == "PASS", "not required: left out, flagged in metrics")
f = Fix(); f.ct = [901, 100, 1000]
expect(f, "conntrack.usage", "FAIL", "not required but present is still graded", cfg=cfg2)
group("conntrack")

# ---- 9. sysctl
for val, g in (("1024\n", "PASS"), ("1023\n", "WARN"), ("128\n", "WARN"), ("127\n", "FAIL"), (None, "UNKNOWN"), ("x\n", "UNKNOWN")):
    f = Fix(); f.sysctl["somaxconn"] = val
    expect(f, "sysctl.somaxconn", g, "somaxconn %r" % val)
for val, g in (("128\n", "PASS"), ("127\n", "WARN"), ("63\n", "FAIL")):
    f = Fix(); f.sysctl["tcp_max_syn_backlog"] = val
    expect(f, "sysctl.tcp_max_syn_backlog", g, "tcp_max_syn_backlog %r" % val)
for val, g in (("0\n", "WARN"), ("2\n", "PASS"), (None, "UNKNOWN")):
    f = Fix(); f.sysctl["tcp_syncookies"] = val
    expect(f, "sysctl.tcp_syncookies", g, "tcp_syncookies %r" % val)
group("sysctl settings")

# ---- 10. interfaces
f = Fix(); f.n2["eth0"]["rx_errors"] = 1
r = expect(f, "nic.eth0.interval", "WARN", "one rx error in 10000 packets", 0.01)
ok(r["interfaces"]["eth0"]["errors_delta"] == 1 and r["interfaces"]["eth0"]["error_pct_interval"] == 0.01, "interface error fields")
f.n2["eth0"]["rx_errors"] = 10
expect(f, "nic.eth0.interval", "WARN", "0.1% errors is the limit", 0.1)
f.n2["eth0"]["tx_errors"] = 1
expect(f, "nic.eth0.interval", "FAIL", "11 errors in 10000 packets")
f = Fix(); f.n2["eth0"]["rx_dropped"] = 1
expect(f, "nic.eth0.interval", "PASS", "0.01% drops is the warn limit", 0.01)
f.n2["eth0"]["tx_dropped"] = 1
expect(f, "nic.eth0.interval", "WARN", "0.02% drops", 0.02)
f.n2["eth0"]["rx_dropped"] = 100
expect(f, "nic.eth0.interval", "FAIL", "1.01% drops")
f = Fix(); f.n2["eth0"]["rx_packets"] = f.n1["eth0"]["rx_packets"] + 10; f.n2["eth0"]["tx_packets"] = f.n1["eth0"]["tx_packets"]
expect(f, "nic.eth0.interval", "PASS", "idle interface, nothing wrong", 0.0)
f.n2["eth0"]["rx_dropped"] = 1
expect(f, "nic.eth0.interval", "WARN", "a drop but too few packets for a rate")
f = Fix(); f.n2["eth0"]["rx_packets"] = f.n1["eth0"]["rx_packets"] - 1
expect(f, "nic.eth0.interval", "UNKNOWN", "packet counter went backwards")
f = Fix(); f.n2["eth0"]["rx_errors"] = None
expect(f, "nic.eth0.interval", "UNKNOWN", "error counter unreadable")
f = Fix(); f.state["eth0"] = "down"
expect(f, "nic.eth0.state", "FAIL", "physical interface down")
f.state["eth0"] = None
expect(f, "nic.eth0.state", "UNKNOWN", "operstate unreadable")
f = Fix(); f.kind["eth0"] = "virtual"; f.state["eth0"] = "down"
expect(f, "nic.eth0.state", "ABSENT", "no state check for a virtual interface")
f = Fix(); f.n1["eth0"]["rx_dropped"] = f.n2["eth0"]["rx_dropped"] = 1000
expect(f, "nic.eth0.interval", "PASS", "old drops, none new", 0.0)
expect(f, "nic.eth0.boot", "WARN", "1000 drops in 1.51 M packets since boot", 1000 * 100.0 / 1510000)
f.n1["eth0"]["rx_dropped"] = f.n2["eth0"]["rx_dropped"] = 20000
expect(f, "nic.eth0.boot", "FAIL", "1.3% drops since boot")
f = Fix()
for k in f.n1["eth0"]:
    f.n1["eth0"][k] = f.n2["eth0"][k] = 0
expect(f, "nic.eth0.boot", "PASS", "interface that never carried a packet")
f.n1["eth0"]["tx_dropped"] = f.n2["eth0"]["tx_dropped"] = 2
r = expect(f, "nic.eth0.boot", "WARN", "drops on an interface that never carried a packet")
ok("2 drops" in chk(r, "nic.eth0.boot")["detail"], "the drop count is in the reason")
expect(f, "nic.eth0.interval", "PASS", "and nothing new in the interval", 0.0)
f = Fix(); f.n2["veth#1"] = copy.deepcopy(NIC); f.kind["veth#1"] = "virtual"; f.state["veth#1"] = "up"
r = f.res()
ok(chk(r, "nic.veth#1.interval")["grade"] == "UNKNOWN" and r["interfaces"]["veth#1"]["in_both_samples"] is False,
   "interface that appeared between samples is UNKNOWN")
ok("not there in the first sample" in chk(r, "nic.veth#1.interval")["detail"], "and the reason names the missing first sample")
f = Fix(); s = f.snap(); s["samples"][1]["interfaces"] = None
ok(chk(na.build(s, CFG), "nic.list")["grade"] == "UNKNOWN", "interface list unreadable is UNKNOWN")
f = Fix(); r = f.res(dict(CFG, ignore_interfaces=["lo", "eth0"]))
ok(chk(r, "nic.list")["grade"] == "UNKNOWN", "nothing left to grade is UNKNOWN, not PASS")
group("interfaces")

# ---- 11. sample interval and boot
f = Fix(); f.mono = [500.0, 572.0]
expect(f, "sample.interval", "PASS", "20% off is the limit", 72.0)
f.mono = [500.0, 572.1]
expect(f, "sample.interval", "WARN", "20.2% off")
f = Fix(); f.up = [1000000.0, 12.0]
r = expect(f, "sample.interval", "UNKNOWN", "reboot between samples")
ok(r["metrics"]["same_boot"] is False, "same_boot false")
f = Fix(); f.mono = [500.0, 500.0]
r = expect(f, "sample.interval", "UNKNOWN", "no time between samples")
ok(chk(r, "tcp.listen_interval")["grade"] == "UNKNOWN", "rates are UNKNOWN without an interval")
f = Fix(); f.drop = [{"uptime"}, {"uptime"}]
r = expect(f, "sample.interval", "UNKNOWN", "uptime missing")
ok(chk(r, "tcp.listen_boot")["grade"] == "UNKNOWN", "per-day rate UNKNOWN without uptime")
group("sample interval")

# ---- 11b. extra namespace (a container) and the coverage check
f = Fix()
f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] + 20; f.c2["Tcp"]["InSegs"] = f.c1["Tcp"]["InSegs"] + 20
f.c2["Tcp"]["RetransSegs"] = f.c1["Tcp"]["RetransSegs"]
r = expect(f, "scope.tcp_coverage", "WARN", "40 segments for 10000 packets and no namespace sampled", 0.4)
ok("--netns-pid" in chk(r, "scope.tcp_coverage")["detail"], "the reason says how to fix it")
ok(r["metrics"]["scope_physical_packets_delta"] == 10000 and r["metrics"]["scope_tcp_segments_delta"] == 40, "coverage fields")
f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] + 250; f.c2["Tcp"]["InSegs"] = f.c1["Tcp"]["InSegs"] + 250
expect(f, "scope.tcp_coverage", "PASS", "exactly 5% is enough", 5.0)
f.c2["Tcp"]["InSegs"] -= 1
expect(f, "scope.tcp_coverage", "WARN", "just under 5%")
f.n2["eth0"]["rx_packets"] = f.n1["eth0"]["rx_packets"] + 999; f.n2["eth0"]["tx_packets"] = f.n1["eth0"]["tx_packets"]
expect(f, "scope.tcp_coverage", "PASS", "under 1000 packets is too little to judge")
f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] + 10; f.c2["Tcp"]["InSegs"] = f.c1["Tcp"]["InSegs"] + 10
r = expect(f, "scope.tcp_coverage", "PASS", "20 segments in 999 packets (2%) is still too little traffic to judge")
ok(chk(r, "scope.tcp_coverage")["value"] is None and r["metrics"]["scope_tcp_share_pct"] == round(20 * 100.0 / 999, 6),
   "no graded value below the packet minimum; the raw share stays in metrics")
f = Fix(); f.kind["eth0"] = "virtual"
expect(f, "scope.tcp_coverage", "UNKNOWN", "no physical interface")
f = Fix(); del f.c1["Tcp"]["InSegs"]; del f.c2["Tcp"]["InSegs"]
expect(f, "scope.tcp_coverage", "UNKNOWN", "InSegs absent")


def with_ns(f, c1, c2, sysctl=None):
    s = f.snap()
    for i, c in ((0, c1), (1, c2)):
        s["samples"][i]["netns"] = {"container": {
            "netstat": pairs({"TcpExt": c["TcpExt"]}), "snmp": pairs({k: c[k] for k in ("Ip", "Tcp", "Udp")}),
            "sockstat": "sockets: used 30\nTCP: inuse 26 orphan 0 tw 1 alloc 40 mem 0\nUDP: inuse 1 mem 0\n"}}
    s["netns_sysctl"] = {"container": sysctl if sysctl is not None else
                         {"somaxconn": "4096\n", "tcp_max_syn_backlog": "256\n", "tcp_syncookies": "1\n"}}
    return s


f = Fix()
f.c2["Tcp"]["OutSegs"] = f.c1["Tcp"]["OutSegs"] + 20; f.c2["Tcp"]["InSegs"] = f.c1["Tcp"]["InSegs"] + 20
f.c2["Tcp"]["RetransSegs"] = f.c1["Tcp"]["RetransSegs"]
k1 = copy.deepcopy(BASE); k2 = copy.deepcopy(BASE)
k2["Tcp"]["OutSegs"] += 4000; k2["Tcp"]["InSegs"] += 4000; k2["Tcp"]["RetransSegs"] += 100
k2["TcpExt"]["ListenDrops"] = 3
r = na.build(with_ns(f, k1, k2), CFG)
ok(chk(r, "scope.tcp_coverage")["grade"] == "PASS" and chk(r, "scope.tcp_coverage")["value"] == 80.4,
   "host 40 + container 8000 segments for 10000 packets is 80.4%")
ok(r["metrics"]["namespaces_sampled"] == ["host", "container"], "namespaces_sampled lists both")
ok(chk(r, "container.tcp.retrans_interval")["grade"] == "WARN" and chk(r, "container.tcp.retrans_interval")["value"] == 2.5,
   "container retransmits graded on the container's counters (100 of 4000)")
ok(chk(r, "tcp.retrans_interval")["grade"] == "PASS" and chk(r, "tcp.retrans_interval")["value"] == 0.0,
   "host retransmit check keeps the host's counters")
ok(chk(r, "container.tcp.listen_interval")["grade"] == "WARN" and chk(r, "tcp.listen_interval")["grade"] == "PASS",
   "listen drops land on the namespace they happened in")
nm = r["namespaces"]["container"]["metrics"]
ok(nm["tcp_retrans_segs_delta"] == 100 and nm["listen_drops_delta"] == 3 and nm["sock_tcp_inuse"] == 26,
   "container numbers are fields under namespaces.container.metrics")
ok(r["metrics"]["tcp_retrans_segs_delta"] == 0 and r["metrics"]["sock_tcp_inuse"] == 10, "host metrics are not overwritten")
ids = [c["id"] for c in r["checks"]]
ok(r["checks_total"] == 22 + 12 and len([i for i in ids if i.startswith("container.")]) == 12,
   "12 checks per extra namespace, got %d" % len([i for i in ids if i.startswith("container.")]))
for absent in ("container.tcp.mem_usage", "container.tcp.orphans", "container.softnet.dropped_interval",
               "container.conntrack.usage", "container.sample.interval", "container.scope.tcp_coverage"):
    ok(absent not in ids, "%s is not repeated per namespace" % absent)
r = na.build(with_ns(f, k1, k2, {"somaxconn": "100\n", "tcp_max_syn_backlog": None, "tcp_syncookies": "0\n"}), CFG)
ok(chk(r, "container.sysctl.somaxconn")["grade"] == "FAIL" and chk(r, "sysctl.somaxconn")["grade"] == "PASS",
   "the container's own somaxconn is graded, not the host's")
ok(chk(r, "container.sysctl.tcp_max_syn_backlog")["grade"] == "UNKNOWN", "unreadable container setting is UNKNOWN, not the host's value")
ok(chk(r, "container.sysctl.tcp_syncookies")["grade"] == "WARN", "container SYN cookies off")
s = with_ns(f, k1, k2); s["samples"][1]["netns"]["container"]["snmp"] = None
r = na.build(s, CFG)
ok(chk(r, "container.tcp.retrans_interval")["grade"] == "UNKNOWN" and chk(r, "scope.tcp_coverage")["grade"] == "UNKNOWN",
   "container counters gone in sample 2 (container stopped?): UNKNOWN there and in the coverage check")
s = with_ns(f, k1, k2); del s["samples"][0]["netns"]["container"]
r = na.build(s, CFG)
ok(chk(r, "container.tcp.listen_interval")["grade"] == "UNKNOWN", "namespace missing from the first sample is UNKNOWN")
kb = copy.deepcopy(k2); kb["Tcp"]["OutSegs"] = k1["Tcp"]["OutSegs"] - 5
r = na.build(with_ns(f, k1, kb), CFG)
ok(chk(r, "container.tcp.retrans_interval")["grade"] == "UNKNOWN", "container counters went backwards (container restarted): UNKNOWN")
group("extra namespace and coverage")

# ---- 12. overall ranking
f = Fix(); f.c2["TcpExt"]["TCPAbortOnMemory"] = 1; f.drop = [set(), {"softnet_stat"}]
r = f.res()
ok(r["overall"] == "FAIL" and r["counts"]["UNKNOWN"] == 2 and r["counts"]["FAIL"] == 1, "FAIL outranks UNKNOWN")
f = Fix(); f.c2["TcpExt"]["ListenDrops"] = 1; f.drop = [set(), {"softnet_stat"}]
ok(f.res()["overall"] == "UNKNOWN", "UNKNOWN outranks WARN")
group("overall ranking")

# ---- 13. parsers
p = na.parse_pairs("Tcp: A B\nTcp: 1 2\nUdp: C\nUdp: x\nIp: D E\nIp: 3\n")
ok(p == {"Tcp": {"A": 1, "B": 2}, "Udp": {}}, "parse_pairs skips bad values and uneven lines: %r" % p)
ok(na.parse_sockstat("TCP: inuse 3 orphan 1\nbad\n") == {"TCP": {"inuse": 3, "orphan": 1}}, "parse_sockstat")
ok(na.alias_names(["br-0123456789ab", "veth0a1b2c3", "vethb1b2c3d", "ens5", "docker0", "lo"]) ==
   {"br-0123456789ab": "bridge#1", "veth0a1b2c3": "veth#1", "vethb1b2c3d": "veth#2", "ens5": "ens5",
    "docker0": "docker0", "lo": "lo"}, "random interface names get aliases")
group("parsers")

# ---- 14. collect on a made-up /proc and /sys tree, then the command line
with tempfile.TemporaryDirectory() as td:
    root = os.path.join(td, "root")
    f = Fix(); s0 = f.sample(0)

    def put(rel, text):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    for key, rel in na.TEXT_SOURCES.items():
        if key != "conntrack_max":
            put(rel, s0[key])
    for key, rel in na.SYSCTLS.items():
        put(rel, f.sysctl[key])
    for nic, phys in (("eth0", True), ("lo", False), ("veth0a1b2c3", False)):
        for k, v in NIC.items():
            put("sys/class/net/%s/statistics/%s" % (nic, k), "%d\n" % v)
        put("sys/class/net/%s/operstate" % nic, "up\n")
        if phys:
            os.makedirs(os.path.join(root, "sys/class/net/eth0/device"))
    put("sys/class/net/eth0/statistics/rx_crc_errors", "oops\n")
    put("proc/4242/net/snmp", pairs({"Tcp": {"InSegs": 7, "OutSegs": 8, "RetransSegs": 1}}))
    put("proc/4242/net/netstat", pairs({"TcpExt": {"ListenDrops": 2}}))
    put("proc/4242/root/proc/sys/net/core/somaxconn", "512\n")
    slept = []

    def fake_sleep(n):
        slept.append(n)
        put("proc/net/snmp", f.sample(1)["snmp"])

    snap = na.collect(root, 5, sleep=fake_sleep)
    ok(slept == [5], "collect sleeps once for the interval")
    ok(snap["samples"][0]["snmp"] == s0["snmp"] and snap["samples"][1]["snmp"] == f.sample(1)["snmp"],
       "collect keeps the raw text of each sample")
    ok(snap["samples"][0]["conntrack_max"] is None, "a missing file is stored as null")
    ifs = snap["samples"][1]["interfaces"]
    ok(sorted(ifs) == ["eth0", "lo", "veth#1"], "interfaces listed with aliases: %r" % sorted(ifs))
    ok(ifs["eth0"]["kind"] == "physical" and ifs["lo"]["kind"] == "loopback" and ifs["veth#1"]["kind"] == "virtual", "interface kinds")
    ok(ifs["eth0"]["statistics"]["rx_crc_errors"] is None and ifs["eth0"]["statistics"]["rx_packets"] == 800000,
       "unreadable statistic is null")
    ok(snap["sysctl"]["somaxconn"] == "4096\n", "sysctl raw text kept")
    r = na.build(snap, CFG)
    ok(chk(r, "conntrack.usage")["grade"] == "UNKNOWN" and chk(r, "tcp.retrans_interval")["grade"] == "PASS",
       "collected snapshot grades (conntrack_max missing -> UNKNOWN)")
    ok(na.read_interfaces(os.path.join(td, "nowhere")) is None, "no /sys gives None")
    ok(snap["samples"][0]["netns"] == {} and snap["netns_sysctl"] == {}, "no namespace unless asked for")
    snap = na.collect(root, 5, sleep=lambda n: None, netns={"container": 4242})
    ok(sorted(snap["samples"][0]["netns"]) == ["container"] and sorted(snap["samples"][1]["netns"]) == ["container"],
       "the namespace is stored under its label only: %r" % sorted(snap["samples"][0]["netns"]))
    c0 = snap["samples"][0]["netns"].get("container") or {"sockstat": "absent"}
    ok(na.parse_pairs(c0.get("snmp")).get("Tcp", {}).get("OutSegs") == 8 and c0.get("sockstat") is None,
       "namespace files read from proc/PID/net; missing one is null")
    ok(snap["netns_sysctl"]["container"] == {"somaxconn": "512\n", "tcp_max_syn_backlog": None, "tcp_syncookies": None},
       "namespace settings read from proc/PID/root; unreadable ones are null")
    ok("4242" not in json.dumps(snap), "the PID is not written to the snapshot")
    r = na.build(snap, CFG)
    ok(chk(r, "container.sysctl.somaxconn")["grade"] == "WARN" and
       r["namespaces"].get("container", {}).get("metrics", {}).get("listen_drops_boot") == 2,
       "collected namespace grades")
    p = subprocess.run([sys.executable, TOOL, "collect", "--root", root, "--interval", "0.05", "--netns-pid", "4242",
                        "--netns-label", "host", "--out", os.path.join(td, "x.json")], capture_output=True, text=True)
    ok(p.returncode == 2, "CLI refuses the label 'host' for an extra namespace")
    p = subprocess.run([sys.executable, TOOL, "collect", "--root", root, "--interval", "0.05", "--netns-pid", "4242",
                        "--out", os.path.join(td, "x.json")], capture_output=True, text=True)
    ok(p.returncode == 0 and "namespaces: host, container" in p.stdout, "CLI collect with --netns-pid")

    sp, cfgp = os.path.join(td, "snap.json"), os.path.join(HERE, "thresholds.json")
    p = subprocess.run([sys.executable, TOOL, "collect", "--root", root, "--interval", "0.05", "--out", sp],
                       capture_output=True, text=True)
    ok(p.returncode == 0 and os.path.isfile(sp), "CLI collect writes the file: %s" % p.stderr[-200:])
    p = subprocess.run([sys.executable, TOOL, "collect", "--root", root, "--interval", "0", "--out", sp],
                       capture_output=True, text=True)
    ok(p.returncode == 2, "CLI collect refuses interval 0")
    for name, fx, code in (("pass", Fix(), 0), ("warn", None, 1), ("fail", None, 2), ("unknown", None, 3)):
        fx = fx or Fix()
        if name == "warn":
            fx.c2["TcpExt"]["ListenDrops"] = 1
        if name == "fail":
            fx.c2["TcpExt"]["TCPAbortOnMemory"] = 1
        if name == "unknown":
            fx.drop = [set(), {"softnet_stat"}]
        na.dump(fx.snap(), sp)
        o1, o2 = os.path.join(td, "r1.json"), os.path.join(td, "r2.json")
        p = subprocess.run([sys.executable, TOOL, "build", "--snapshot", sp, "--config", cfgp, "--out", o1],
                           capture_output=True, text=True)
        ok(p.returncode == code, "CLI build exit code %d for %s, got %d %s" % (code, name, p.returncode, p.stderr[-200:]))
        ok(("OVERALL: " + name.upper()) in p.stdout, "report ends with OVERALL %s" % name.upper())
        subprocess.run([sys.executable, TOOL, "build", "--snapshot", sp, "--config", cfgp, "--out", o2], capture_output=True)
        ok(open(o1, "rb").read() == open(o2, "rb").read(), "same snapshot gives the same bytes (%s)" % name)
        res = json.load(open(o1))
        ok(len(res["snapshot_sha256"]) == 64 and res["exit_code"] == code, "result carries the snapshot hash and exit code")
group("collect and command line")

print("selftest: %d passed, %d failed" % (PASSED, FAILED))
sys.exit(1 if FAILED else 0)
