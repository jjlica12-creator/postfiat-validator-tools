#!/usr/bin/env python3
"""netstack_audit.py - read-only network-stack health audit of a Linux validator host.

collect : read kernel counters twice, INTERVAL seconds apart, into one snapshot file.
          It only opens files under /proc and /sys for reading. It sends no packets,
          runs no other program and changes no setting.
          --netns-pid PID also reads the TCP/UDP/IP counters of the network namespace that
          process PID lives in (a container's main process), from /proc/PID/net.
build   : grade a snapshot offline with a thresholds file, write result.json, print a report.

Python 3 standard library only. Exit code of build: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

VERSION = "1.1"
RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}

TEXT_SOURCES = {
    "netstat": "proc/net/netstat",
    "snmp": "proc/net/snmp",
    "sockstat": "proc/net/sockstat",
    "softnet_stat": "proc/net/softnet_stat",
    "uptime": "proc/uptime",
    "conntrack_count": "proc/sys/net/netfilter/nf_conntrack_count",
    "conntrack_max": "proc/sys/net/netfilter/nf_conntrack_max",
}
SYSCTLS = {
    "somaxconn": "proc/sys/net/core/somaxconn",
    "netdev_max_backlog": "proc/sys/net/core/netdev_max_backlog",
    "rmem_max": "proc/sys/net/core/rmem_max",
    "wmem_max": "proc/sys/net/core/wmem_max",
    "tcp_max_syn_backlog": "proc/sys/net/ipv4/tcp_max_syn_backlog",
    "tcp_syncookies": "proc/sys/net/ipv4/tcp_syncookies",
    "tcp_max_orphans": "proc/sys/net/ipv4/tcp_max_orphans",
    "tcp_mem": "proc/sys/net/ipv4/tcp_mem",
}
QUEUE_DROP_COUNTERS = ["TCPBacklogDrop", "TCPRcvQDrop", "RcvPruned", "TCPReqQFullDrop"]
UDP_ERROR_COUNTERS = ["InErrors", "RcvbufErrors", "SndbufErrors", "InCsumErrors"]
IP_DISCARD_COUNTERS = ["InDiscards", "OutDiscards", "InHdrErrors", "OutNoRoutes"]
NETNS_TEXT = ["netstat", "snmp", "sockstat"]
NETNS_SYSCTLS = ["somaxconn", "tcp_max_syn_backlog", "tcp_syncookies"]
NIC_GRADED_COUNTERS = ["rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped"]


# ---------------------------------------------------------------- collect

def read_text(path):
    """Return the file's text, or None when it is missing or unreadable."""
    try:
        with open(path, "r") as f:
            return f.read()
    except OSError:
        return None


def alias_names(names):
    """Random-looking interface names (Docker bridges, veth pairs) become bridge#N / veth#N."""
    out, nb, nv = {}, 0, 0
    for n in sorted(names):
        if re.fullmatch(r"br-[0-9a-f]{6,}", n):
            nb += 1
            out[n] = "bridge#%d" % nb
        elif re.fullmatch(r"veth[0-9a-f]{5,}", n):
            nv += 1
            out[n] = "veth#%d" % nv
        else:
            out[n] = n
    return out


def read_interfaces(root):
    base = os.path.join(root, "sys/class/net")
    try:
        names = [n for n in os.listdir(base) if os.path.isdir(os.path.join(base, n))]
    except OSError:
        return None
    alias = alias_names(names)
    out = {}
    for n in sorted(names):
        d = os.path.join(base, n)
        stats = {}
        sdir = os.path.join(d, "statistics")
        try:
            files = sorted(os.listdir(sdir))
        except OSError:
            files = []
        for f in files:
            t = read_text(os.path.join(sdir, f))
            try:
                stats[f] = int(t.strip())
            except (AttributeError, ValueError):
                stats[f] = None
        if n == "lo":
            kind = "loopback"
        elif os.path.exists(os.path.join(d, "device")):
            kind = "physical"
        else:
            kind = "virtual"
        state = read_text(os.path.join(d, "operstate"))
        out[alias[n]] = {"kind": kind, "operstate": state.strip() if state else None,
                         "statistics": stats}
    return out


def take_sample(root, netns=None):
    s = {"wall_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "monotonic_s": round(time.monotonic(), 6)}
    for key, rel in TEXT_SOURCES.items():
        s[key] = read_text(os.path.join(root, rel))
    s["interfaces"] = read_interfaces(root)
    s["netns"] = {}
    for label, pid in sorted((netns or {}).items()):
        s["netns"][label] = {k: read_text(os.path.join(root, "proc", str(pid), "net", k)) for k in NETNS_TEXT}
    return s


def collect(root, interval, sleep=time.sleep, netns=None):
    """netns: {label: pid}. The pid is used to find the files and is not written to the snapshot."""
    first = take_sample(root, netns)
    sleep(interval)
    second = take_sample(root, netns)
    sysctl = {k: read_text(os.path.join(root, rel)) for k, rel in SYSCTLS.items()}
    ns_sysctl = {}
    for label, pid in sorted((netns or {}).items()):
        ns_sysctl[label] = {k: read_text(os.path.join(root, "proc", str(pid), "root", SYSCTLS[k]))
                            for k in NETNS_SYSCTLS}
    return {"tool": "netstack_audit", "version": VERSION, "requested_interval_s": interval,
            "sources": dict(TEXT_SOURCES, interfaces="sys/class/net/*/statistics/*, operstate"),
            "sysctl_sources": SYSCTLS, "sysctl": sysctl,
            "netns_sources": {"counters": "proc/PID/net/{netstat,snmp,sockstat}",
                              "sysctl": "proc/PID/root/proc/sys/net/... (needs root)"},
            "netns_sysctl": ns_sysctl, "samples": [first, second]}


# ---------------------------------------------------------------- parsing

def parse_pairs(text):
    """/proc/net/netstat and /proc/net/snmp: a 'Group: names' line, then a 'Group: values' line."""
    out = {}
    if not text:
        return out
    lines = [l for l in text.splitlines() if l.strip()]
    i = 0
    while i + 1 < len(lines):
        h, v = lines[i].split(), lines[i + 1].split()
        if h and v and h[0] == v[0] and h[0].endswith(":") and len(h) == len(v):
            grp = out.setdefault(h[0][:-1], {})
            for name, val in zip(h[1:], v[1:]):
                try:
                    grp[name] = int(val)
                except ValueError:
                    pass
            i += 2
        else:
            i += 1
    return out


def parse_sockstat(text):
    out = {}
    for line in (text or "").splitlines():
        p = line.split()
        if len(p) >= 3 and p[0].endswith(":"):
            grp = out.setdefault(p[0][:-1], {})
            for k, v in zip(p[1::2], p[2::2]):
                try:
                    grp[k] = int(v)
                except ValueError:
                    pass
    return out


def parse_softnet(text):
    """Sum over CPUs of hex column 2 (dropped) and column 3 (time_squeeze)."""
    rows = [l.split() for l in (text or "").splitlines() if l.strip()]
    if not rows:
        return None
    try:
        rows = [[int(x, 16) for x in r] for r in rows]
        return {"cpus": len(rows),
                "dropped": sum(r[1] for r in rows),
                "time_squeeze": sum(r[2] for r in rows)}
    except (IndexError, ValueError):
        return None


def to_int(text):
    try:
        return int(text.strip())
    except (AttributeError, ValueError):
        return None


def to_float_first(text):
    try:
        return float(text.split()[0])
    except (AttributeError, ValueError, IndexError):
        return None


def r6(x):
    return None if x is None else round(x, 6)


# ---------------------------------------------------------------- grading

def grade_high(value, warn, fail):
    """Bigger is worse. Missing value is UNKNOWN, never PASS."""
    if value is None:
        return "UNKNOWN"
    if value > fail:
        return "FAIL"
    if value > warn:
        return "WARN"
    return "PASS"


def grade_low(value, warn, fail):
    """Smaller is worse (minimum settings)."""
    if value is None:
        return "UNKNOWN"
    if value < fail:
        return "FAIL"
    if value < warn:
        return "WARN"
    return "PASS"


def delta(a, b):
    """Counter increase between two samples. None if either is missing or it went backwards."""
    if a is None or b is None or b < a:
        return None
    return b - a


def went_back(a, b):
    return a is not None and b is not None and b < a


def pct(part, whole):
    if part is None or whole is None or whole <= 0:
        return None
    return part * 100.0 / whole


def per_min(count, seconds):
    if count is None or seconds is None or seconds <= 0:
        return None
    return count * 60.0 / seconds


def per_day(count, seconds):
    if count is None or seconds is None or seconds <= 0:
        return None
    return count * 86400.0 / seconds


class Audit:
    def __init__(self, snap, cfg, label=None):
        """label None: the host's own namespace. Otherwise one extra namespace of the snapshot."""
        self.cfg = cfg
        self.checks = []
        self.metrics = {}
        self.label = label
        self.prefix = "" if label is None else label + "."
        h1, h2 = snap["samples"]
        s1, s2 = h1, h2
        if label is not None:
            s1 = dict((h1.get("netns") or {}).get(label) or {}, monotonic_s=h1.get("monotonic_s"), uptime=h1.get("uptime"))
            s2 = dict((h2.get("netns") or {}).get(label) or {}, monotonic_s=h2.get("monotonic_s"), uptime=h2.get("uptime"))
        self.s = (s1, s2)
        self.ns = (parse_pairs(s1.get("netstat")), parse_pairs(s2.get("netstat")))
        self.sn = (parse_pairs(s1.get("snmp")), parse_pairs(s2.get("snmp")))
        self.requested = snap.get("requested_interval_s")
        m1, m2 = s1.get("monotonic_s"), s2.get("monotonic_s")
        self.secs = (m2 - m1) if (m1 is not None and m2 is not None and m2 > m1) else None
        self.up = (to_float_first(s1.get("uptime")), to_float_first(s2.get("uptime")))
        self.sysctl = dict(snap.get("sysctl") or {})
        if label is not None:
            for k in NETNS_SYSCTLS:      # these three are per namespace
                self.sysctl[k] = ((snap.get("netns_sysctl") or {}).get(label) or {}).get(k)
        self.tcp_segs_delta = None

    def counter(self, src, group, name):
        """(first, second) values of one counter; None where absent."""
        return (src[0].get(group, {}).get(name), src[1].get(group, {}).get(name))

    def add(self, cid, grade, value, unit, warn, fail, detail):
        self.checks.append({"id": self.prefix + cid, "grade": grade, "value": r6(value), "unit": unit,
                            "warn": warn, "fail": fail, "detail": detail})

    def m(self, key, value):
        self.metrics[key] = r6(value) if isinstance(value, float) else value

    # ---- individual checks

    def check_interval(self):
        tol = self.cfg["interval_tolerance_pct"]
        self.m("interval_requested_s", self.requested)
        self.m("interval_monotonic_s", self.secs)
        self.m("uptime_first_s", self.up[0])
        self.m("uptime_second_s", self.up[1])
        self.m("uptime_days", None if self.up[1] is None else self.up[1] / 86400.0)
        same_boot = None
        if self.up[0] is not None and self.up[1] is not None:
            same_boot = self.up[1] >= self.up[0]
        self.m("same_boot", same_boot)
        off = None
        if self.secs is not None and self.requested:
            off = abs(self.secs - self.requested) * 100.0 / self.requested
        self.m("interval_off_pct", off)
        if self.secs is None:
            g, d = "UNKNOWN", "no usable time between the two samples"
        elif same_boot is not True:
            g, d = "UNKNOWN", "uptime missing or it went backwards: the host rebooted between samples"
        elif off is None:
            g, d = "UNKNOWN", "requested interval missing"
        elif off > tol:
            g, d = "WARN", "samples are %.3f s apart, %.1f%% off the requested %s s" % (self.secs, off, self.requested)
        else:
            g, d = "PASS", "samples are %.3f s apart (requested %s s), same boot" % (self.secs, self.requested)
        self.add("sample.interval", g, self.secs, "s", tol, None, d)

    def check_retrans(self):
        out = self.counter(self.sn, "Tcp", "OutSegs")
        ret = self.counter(self.sn, "Tcp", "RetransSegs")
        d_out, d_ret = delta(*out), delta(*ret)
        d_in = delta(*self.counter(self.sn, "Tcp", "InSegs"))
        self.m("tcp_in_segs_delta", d_in)
        self.tcp_segs_delta = None if d_in is None or d_out is None else d_in + d_out
        self.m("tcp_out_segs_delta", d_out)
        self.m("tcp_retrans_segs_delta", d_ret)
        self.m("tcp_out_segs_boot", out[1])
        self.m("tcp_retrans_segs_boot", ret[1])
        t = self.cfg["retrans_pct"]
        minseg = self.cfg["min_out_segs_for_interval_rate"]
        p = pct(d_ret, d_out)
        self.m("tcp_retrans_pct_interval", p)
        if went_back(*out) or went_back(*ret):
            g, d = "UNKNOWN", "a counter went backwards between samples"
            p = None
        elif d_out is None or d_ret is None:
            g, d = "UNKNOWN", "Tcp OutSegs / RetransSegs not readable"
        elif d_out < minseg and d_ret == 0:
            g, d = "PASS", "idle: only %d segments sent in the interval, none retransmitted" % d_out
            p = 0.0
        elif d_out < minseg:
            g, d = "WARN", "%d retransmissions, but only %d segments sent (need %d for a rate)" % (d_ret, d_out, minseg)
            p = None
        else:
            g = grade_high(p, t["warn"], t["fail"])
            d = "%d of %d sent segments were retransmissions" % (d_ret, d_out)
        self.add("tcp.retrans_interval", g, p, "%", t["warn"], t["fail"], d)
        tb = self.cfg["retrans_boot_pct"]
        pb = pct(ret[1], out[1])
        self.m("tcp_retrans_pct_boot", pb)
        gb = grade_high(pb, tb["warn"], tb["fail"])
        db = "since boot" if pb is not None else "Tcp OutSegs / RetransSegs not readable"
        self.add("tcp.retrans_boot", gb, pb, "%", tb["warn"], tb["fail"], db)

    def check_listen(self):
        ov = self.counter(self.ns, "TcpExt", "ListenOverflows")
        dr = self.counter(self.ns, "TcpExt", "ListenDrops")
        d_ov, d_dr = delta(*ov), delta(*dr)
        self.m("listen_overflows_delta", d_ov)
        self.m("listen_drops_delta", d_dr)
        self.m("listen_overflows_boot", ov[1])
        self.m("listen_drops_boot", dr[1])
        t = self.cfg["listen_drops_per_min"]
        rate = None if (went_back(*ov) or went_back(*dr)) else per_min(d_dr, self.secs)
        self.m("listen_drops_per_min", rate)
        if went_back(*ov) or went_back(*dr):
            d = "a counter went backwards between samples"
        elif rate is None:
            d = "TcpExt ListenDrops not readable"
        else:
            d = "%d dropped connection attempts (%s from a full accept queue) in the interval" % (d_dr, d_ov)
        self.add("tcp.listen_interval", grade_high(rate, t["warn"], t["fail"]), rate, "per min",
                 t["warn"], t["fail"], d)
        tb = self.cfg["listen_drops_per_day_boot"]
        rb = per_day(dr[1], self.up[1])
        self.m("listen_drops_per_day_boot", rb)
        db = "%s drops since boot" % dr[1] if rb is not None else "ListenDrops or uptime not readable"
        self.add("tcp.listen_boot", grade_high(rb, tb["warn"], tb["fail"]), rb, "per day",
                 tb["warn"], tb["fail"], db)

    def summed(self, src, group, names, prefix):
        """Sum the increases of several counters. Returns (sum or None, missing names, backwards?)."""
        total, missing, back, seen = 0, [], False, 0
        for n in names:
            a, b = self.counter(src, group, n)
            d = delta(a, b)
            self.m("%s_%s_delta" % (prefix, n), d)
            self.m("%s_%s_boot" % (prefix, n), b)
            if went_back(a, b):
                back = True
            elif d is None:
                missing.append(n)
            else:
                total += d
                seen += 1
        if back or seen == 0:
            return None, missing, back
        return total, missing, back

    def check_summed(self, cid, src, group, names, prefix, cfgkey, what):
        total, missing, back = self.summed(src, group, names, prefix)
        t = self.cfg[cfgkey]
        rate = per_min(total, self.secs)
        self.m("%s_sum_delta" % prefix, total)
        self.m("%s_per_min" % prefix, rate)
        self.m("%s_missing_counters" % prefix, missing)
        if back:
            d = "a counter went backwards between samples"
        elif rate is None:
            d = "none of the %s counters is readable" % group
        else:
            d = "%d %s in the interval" % (total, what)
            if missing:
                d += "; not on this kernel: " + ", ".join(missing)
        self.add(cid, grade_high(rate, t["warn"], t["fail"]), rate, "per min", t["warn"], t["fail"], d)

    def check_tcp_in_errors(self):
        self.check_summed("tcp.in_errors_interval", self.sn, "Tcp", ["InErrs", "InCsumErrors"],
                          "tcp_in", "tcp_in_errors_per_min", "bad TCP segments received")

    def check_memory(self):
        pr = self.counter(self.ns, "TcpExt", "TCPMemoryPressures")
        ab = self.counter(self.ns, "TcpExt", "TCPAbortOnMemory")
        d_pr, d_ab = delta(*pr), delta(*ab)
        self.m("tcp_memory_pressures_delta", d_pr)
        self.m("tcp_abort_on_memory_delta", d_ab)
        self.m("tcp_memory_pressures_boot", pr[1])
        self.m("tcp_abort_on_memory_boot", ab[1])
        if d_pr is None or d_ab is None:
            g, d, v = "UNKNOWN", "TCPMemoryPressures / TCPAbortOnMemory not readable or went backwards", None
        elif d_ab > 0:
            g, d, v = "FAIL", "%d connections aborted for lack of socket memory in the interval" % d_ab, d_ab
        elif d_pr > 0:
            g, d, v = "WARN", "TCP entered memory pressure %d times in the interval" % d_pr, d_pr
        else:
            g, d, v = "PASS", "no memory-pressure events and no aborts in the interval", 0
        self.add("tcp.memory_events_interval", g, v, "events", 0, 0, d)

    def check_sock_usage(self):
        ss = parse_sockstat(self.s[1].get("sockstat"))
        tcp = ss.get("TCP", {})
        for k in ("inuse", "orphan", "tw", "alloc", "mem"):
            self.m("sock_tcp_%s" % k, tcp.get(k))
        self.m("sock_used", ss.get("sockets", {}).get("used"))
        self.m("sock_udp_inuse", ss.get("UDP", {}).get("inuse"))
        self.m("sock_udp_mem_pages", ss.get("UDP", {}).get("mem"))
        if self.label is not None:
            return       # TCP memory and orphans are counted for the whole kernel: graded once, on the host
        tm = (self.sysctl.get("tcp_mem") or "").split()
        try:
            tm = [int(x) for x in tm]
        except ValueError:
            tm = []
        low, pressure, high = (tm + [None, None, None])[:3] if len(tm) == 3 else (None, None, None)
        self.m("tcp_mem_low_pages", low)
        self.m("tcp_mem_pressure_pages", pressure)
        self.m("tcp_mem_high_pages", high)
        t = self.cfg["tcp_mem_pct_of_pressure"]
        p = pct(tcp.get("mem"), pressure)
        self.m("tcp_mem_pct_of_pressure", p)
        d = ("%s pages in use, pressure starts at %s" % (tcp.get("mem"), pressure)) if p is not None \
            else "sockstat TCP mem or sysctl tcp_mem not readable"
        self.add("tcp.mem_usage", grade_high(p, t["warn"], t["fail"]), p, "%", t["warn"], t["fail"], d)

        mo = to_int(self.sysctl.get("tcp_max_orphans"))
        self.m("tcp_max_orphans", mo)
        t = self.cfg["orphans_pct_of_max"]
        p = pct(tcp.get("orphan"), mo)
        self.m("tcp_orphans_pct_of_max", p)
        d = ("%s orphaned sockets, limit %s" % (tcp.get("orphan"), mo)) if p is not None \
            else "sockstat TCP orphan or sysctl tcp_max_orphans not readable"
        self.add("tcp.orphans", grade_high(p, t["warn"], t["fail"]), p, "%", t["warn"], t["fail"], d)

    def check_softnet(self):
        a, b = parse_softnet(self.s[0].get("softnet_stat")), parse_softnet(self.s[1].get("softnet_stat"))
        self.m("softnet_cpus", b["cpus"] if b else None)
        for col, cfgkey, what in (("dropped", "softnet_dropped_per_min", "packets dropped at the per-CPU input queue"),
                                  ("time_squeeze", "softnet_squeeze_per_min", "times packet processing ran out of budget")):
            va, vb = (a or {}).get(col), (b or {}).get(col)
            d_ = delta(va, vb)
            rate = per_min(d_, self.secs)
            self.m("softnet_%s_delta" % col, d_)
            self.m("softnet_%s_boot" % col, vb)
            self.m("softnet_%s_per_min" % col, rate)
            t = self.cfg[cfgkey]
            if went_back(va, vb):
                d = "a counter went backwards between samples"
            elif rate is None:
                d = "softnet_stat not readable"
            else:
                d = "%d %s in the interval" % (d_, what)
            self.add("softnet.%s_interval" % col, grade_high(rate, t["warn"], t["fail"]), rate,
                     "per min", t["warn"], t["fail"], d)

    def check_conntrack(self):
        c1, c2 = to_int(self.s[0].get("conntrack_count")), to_int(self.s[1].get("conntrack_count"))
        mx = to_int(self.s[1].get("conntrack_max"))
        count = None if c1 is None or c2 is None else max(c1, c2)
        self.m("conntrack_count_first", c1)
        self.m("conntrack_count_second", c2)
        self.m("conntrack_count_peak", count)
        self.m("conntrack_max", mx)
        p = pct(count, mx)
        self.m("conntrack_pct", p)
        t = self.cfg["conntrack_pct"]
        if p is None and not self.cfg["conntrack_required"]:
            self.m("conntrack_checked", False)
            return
        self.m("conntrack_checked", True)
        d = ("%d of %d tracked connections (higher of the two samples)" % (count, mx)) if p is not None \
            else "nf_conntrack_count / nf_conntrack_max not readable (module not loaded?)"
        self.add("conntrack.usage", grade_high(p, t["warn"], t["fail"]), p, "%", t["warn"], t["fail"], d)

    def check_sysctl(self):
        if self.label is None:
            for name in ("netdev_max_backlog", "rmem_max", "wmem_max"):
                self.m("sysctl_%s" % name, to_int(self.sysctl.get(name)))
        for name, cfgkey in (("somaxconn", "somaxconn_min"), ("tcp_max_syn_backlog", "tcp_max_syn_backlog_min")):
            v = to_int(self.sysctl.get(name))
            self.m("sysctl_%s" % name, v)
            t = self.cfg[cfgkey]
            d = "setting is %s" % v if v is not None else "not readable"
            self.add("sysctl.%s" % name, grade_low(v, t["warn"], t["fail"]), v, "value", t["warn"], t["fail"], d)
        v = to_int(self.sysctl.get("tcp_syncookies"))
        self.m("sysctl_tcp_syncookies", v)
        if v is None:
            g, d = "UNKNOWN", "not readable"
        elif v == 0:
            g, d = "WARN", "SYN cookies are off: a SYN flood can fill the backlog"
        else:
            g, d = "PASS", "SYN cookies are on (%d)" % v
        self.add("sysctl.tcp_syncookies", g, v, "value", None, None, d)

    def check_nics(self):
        i1, i2 = self.s[0].get("interfaces"), self.s[1].get("interfaces")
        out = {}
        if not isinstance(i1, dict) or not isinstance(i2, dict):
            self.add("nic.list", "UNKNOWN", None, "interfaces", None, None, "interface list not readable")
            return out
        ignore = set(self.cfg["ignore_interfaces"])
        graded = 0
        minpk = self.cfg["min_packets_for_nic_rate"]
        for name in sorted(i2):
            b = i2[name]
            a = i1.get(name)
            sb = b.get("statistics") or {}
            sa = (a or {}).get("statistics") or {}
            row = {"kind": b.get("kind"), "operstate": b.get("operstate"), "graded": name not in ignore,
                   "in_both_samples": a is not None}

            def tot(st, keys):
                vals = [st.get(k) for k in keys]
                return None if any(v is None for v in vals) else sum(vals)

            pk = (tot(sa, ["rx_packets", "tx_packets"]), tot(sb, ["rx_packets", "tx_packets"]))
            er = (tot(sa, ["rx_errors", "tx_errors"]), tot(sb, ["rx_errors", "tx_errors"]))
            dp = (tot(sa, ["rx_dropped", "tx_dropped"]), tot(sb, ["rx_dropped", "tx_dropped"]))
            for k in ("rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped",
                      "rx_fifo_errors", "rx_missed_errors", "rx_crc_errors", "tx_carrier_errors", "collisions"):
                row["%s_boot" % k] = sb.get(k)
                row["%s_delta" % k] = delta(sa.get(k), sb.get(k))
            d_pk, d_er, d_dp = delta(*pk), delta(*er), delta(*dp)
            row.update(packets_delta=d_pk, errors_delta=d_er, drops_delta=d_dp,
                       packets_boot=pk[1], errors_boot=er[1], drops_boot=dp[1],
                       error_pct_interval=r6(pct(d_er, d_pk)), drop_pct_interval=r6(pct(d_dp, d_pk)),
                       error_pct_boot=r6(pct(er[1], pk[1])), drop_pct_boot=r6(pct(dp[1], pk[1])))
            out[name] = row
            if name in ignore:
                continue
            graded += 1
            if b.get("kind") == "physical":
                st = b.get("operstate")
                g = "UNKNOWN" if st is None else ("PASS" if st == "up" else "FAIL")
                self.add("nic.%s.state" % name, g, None, "operstate", None, None, "operstate is %s" % st)
            te, td = self.cfg["nic_error_pct"], self.cfg["nic_drop_pct"]
            if a is None:
                g, d, v = "UNKNOWN", "interface was not there in the first sample", None
            elif any(went_back(sa.get(k), sb.get(k)) for k in NIC_GRADED_COUNTERS):
                g, d, v = "UNKNOWN", "a counter went backwards between samples", None
            elif d_pk is None or d_er is None or d_dp is None:
                g, d, v = "UNKNOWN", "packet, error or drop counters not readable", None
            elif d_er == 0 and d_dp == 0:
                g, d, v = "PASS", "no errors and no drops in %d packets" % d_pk, 0.0
            elif d_pk < minpk:
                g, v = "WARN", None
                d = "%d errors and %d drops, but only %d packets (need %d for a rate)" % (d_er, d_dp, d_pk, minpk)
            else:
                ge = grade_high(pct(d_er, d_pk), te["warn"], te["fail"])
                gd = grade_high(pct(d_dp, d_pk), td["warn"], td["fail"])
                g = ge if RANK[ge] >= RANK[gd] else gd
                v = max(pct(d_er, d_pk), pct(d_dp, d_pk))
                d = "%d errors (%.4f%%) and %d drops (%.4f%%) in %d packets" % (
                    d_er, pct(d_er, d_pk), d_dp, pct(d_dp, d_pk), d_pk)
            self.add("nic.%s.interval" % name, g, v, "% (worse of errors, drops)",
                     {"error": te["warn"], "drop": td["warn"]}, {"error": te["fail"], "drop": td["fail"]}, d)
            teb, tdb = self.cfg["nic_boot_error_pct"], self.cfg["nic_boot_drop_pct"]
            pe, pd = pct(er[1], pk[1]), pct(dp[1], pk[1])
            if pe is None or pd is None:
                g, d, v = "UNKNOWN", "no packets counted or counters not readable", None
                if pk[1] == 0 and er[1] == 0 and dp[1] == 0:
                    g, d, v = "PASS", "no packets, errors or drops since the interface came up", 0.0
                elif pk[1] == 0 and er[1] is not None and dp[1] is not None:
                    g, d, v = "WARN", "since boot: %d errors and %d drops, and no packet carried" % (er[1], dp[1]), None
            else:
                ge = grade_high(pe, teb["warn"], teb["fail"])
                gd = grade_high(pd, tdb["warn"], tdb["fail"])
                g = ge if RANK[ge] >= RANK[gd] else gd
                v = max(pe, pd)
                d = "since boot: %d errors (%.4f%%), %d drops (%.4f%%), %d packets" % (er[1], pe, dp[1], pd, pk[1])
            self.add("nic.%s.boot" % name, g, v, "% (worse of errors, drops)",
                     {"error": teb["warn"], "drop": tdb["warn"]}, {"error": teb["fail"], "drop": tdb["fail"]}, d)
        if graded == 0:
            self.add("nic.list", "UNKNOWN", 0, "interfaces", None, None, "no interface left to grade")
        return out

    def check_scope(self, interfaces, others):
        """Do the TCP counters that were read cover the traffic the physical interfaces carry?"""
        phys = [r["packets_delta"] for r in interfaces.values() if r.get("kind") == "physical"]
        pk = None if (not phys or any(v is None for v in phys)) else sum(phys)
        segs = [self.tcp_segs_delta] + [o.tcp_segs_delta for o in others]
        seg = None if any(v is None for v in segs) else sum(segs)
        share = pct(seg, pk)
        self.m("namespaces_sampled", ["host"] + [o.label for o in others])
        self.m("scope_physical_packets_delta", pk)
        self.m("scope_tcp_segments_delta", seg)
        self.m("scope_tcp_share_pct", share)
        minpk, minshare = self.cfg["scope_min_nic_packets"], self.cfg["scope_min_tcp_share_pct"]
        if pk is None or seg is None:
            g, d = "UNKNOWN", "physical interface packets or TCP segment counters not readable"
        elif pk < minpk:
            g, d, share = "PASS", "only %d packets on the physical interfaces: too little traffic to judge" % pk, None
        elif share < minshare:
            g = "WARN"
            d = ("the TCP counters read saw %d segments while the physical interfaces carried %d packets: "
                 "the traffic is probably in another network namespace (a container). "
                 "Collect again with --netns-pid" % (seg, pk))
        else:
            g, d = "PASS", "%d TCP segments counted for %d packets on the physical interfaces" % (seg, pk)
        self.add("scope.tcp_coverage", g, share, "% of physical packets", minshare, None, d)

    def run_namespace(self):
        self.check_retrans()
        self.check_listen()
        self.check_summed("tcp.queue_drops_interval", self.ns, "TcpExt", QUEUE_DROP_COUNTERS,
                          "tcp_queue", "tcp_queue_drops_per_min", "segments or requests dropped at TCP queues")
        self.check_tcp_in_errors()
        self.check_memory()
        self.check_sock_usage()
        self.check_summed("udp.errors_interval", self.sn, "Udp", UDP_ERROR_COUNTERS,
                          "udp", "udp_errors_per_min", "UDP receive / send errors")
        self.check_summed("ip.discards_interval", self.sn, "Ip", IP_DISCARD_COUNTERS,
                          "ip", "ip_discards_per_min", "IP packets discarded")
        self.check_sysctl()

    def run(self):
        self.check_interval()
        self.check_retrans()
        self.check_listen()
        self.check_summed("tcp.queue_drops_interval", self.ns, "TcpExt", QUEUE_DROP_COUNTERS,
                          "tcp_queue", "tcp_queue_drops_per_min", "segments or requests dropped at TCP queues")
        self.check_tcp_in_errors()
        self.check_memory()
        self.check_sock_usage()
        self.check_summed("udp.errors_interval", self.sn, "Udp", UDP_ERROR_COUNTERS,
                          "udp", "udp_errors_per_min", "UDP receive / send errors")
        self.check_summed("ip.discards_interval", self.sn, "Ip", IP_DISCARD_COUNTERS,
                          "ip", "ip_discards_per_min", "IP packets discarded")
        self.check_softnet()
        self.check_conntrack()
        self.check_sysctl()
        return self.check_nics()


def build(snap, cfg, snapshot_sha256=None):
    a = Audit(snap, cfg)
    interfaces = a.run()
    labels = sorted(set((snap["samples"][0].get("netns") or {})) | set((snap["samples"][1].get("netns") or {})))
    others = [Audit(snap, cfg, label) for label in labels]
    for o in others:
        o.run_namespace()
    a.check_scope(interfaces, others)
    for o in others:
        a.checks.extend(o.checks)
    counts = {g: 0 for g in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    overall = "PASS"
    for c in a.checks:
        counts[c["grade"]] += 1
        if RANK[c["grade"]] > RANK[overall]:
            overall = c["grade"]
    return {"tool": "netstack_audit", "version": VERSION, "overall": overall, "exit_code": EXIT[overall],
            "counts": counts, "checks_total": len(a.checks),
            "not_pass": [c["id"] for c in a.checks if c["grade"] != "PASS"],
            "sample_first_utc": snap["samples"][0].get("wall_utc"),
            "sample_second_utc": snap["samples"][1].get("wall_utc"),
            "snapshot_sha256": snapshot_sha256, "metrics": a.metrics,
            "namespaces": {o.label: {"metrics": o.metrics} for o in others}, "interfaces": interfaces,
            "checks": a.checks, "thresholds": cfg}


def report(res):
    lines = ["netstack_audit %s  samples %s -> %s  (%s s apart)" % (
        res["version"], res["sample_first_utc"], res["sample_second_utc"],
        res["metrics"].get("interval_monotonic_s"))]
    for c in res["checks"]:
        val = "-" if c["value"] is None else "%s %s" % (c["value"], c["unit"])
        lines.append("[%-7s] %-42s %-28s %s" % (c["grade"], c["id"], val, c["detail"]))
    k = res["counts"]
    lines.append("OVERALL: %s  (%d pass, %d warn, %d fail, %d unknown)" % (
        res["overall"], k["PASS"], k["WARN"], k["FAIL"], k["UNKNOWN"]))
    return "\n".join(lines)


def dump(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="read the counters twice and save a snapshot file")
    c.add_argument("--out", required=True, help="snapshot file to write")
    c.add_argument("--interval", type=float, default=60.0, help="seconds between the two samples (default 60)")
    c.add_argument("--root", default="/", help="read proc/ and sys/ under this folder (for tests)")
    c.add_argument("--netns-pid", type=int, help="also read the network namespace of this process (e.g. a container's main PID)")
    c.add_argument("--netns-label", default="container", help="name for that namespace in the output (default: container)")
    b = sub.add_parser("build", help="grade a snapshot offline")
    b.add_argument("--snapshot", required=True)
    b.add_argument("--config", required=True, help="thresholds file")
    b.add_argument("--out", required=True, help="result file to write")
    a = ap.parse_args(argv)
    if a.cmd == "collect":
        if a.interval <= 0:
            ap.error("--interval must be above 0")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", a.netns_label) or a.netns_label == "host":
            ap.error("--netns-label must be a short lower-case name other than 'host'")
        netns = {a.netns_label: a.netns_pid} if a.netns_pid else None
        dump(collect(a.root, a.interval, netns=netns), a.out)
        print("wrote %s (2 samples, %s s apart, namespaces: %s)" % (
            a.out, a.interval, ", ".join(["host"] + sorted(netns or {}))))
        return 0
    with open(a.snapshot, "rb") as f:
        raw = f.read()
    with open(a.config) as f:
        cfg = json.load(f)
    res = build(json.loads(raw), cfg, hashlib.sha256(raw).hexdigest())
    dump(res, a.out)
    print(report(res))
    return res["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
