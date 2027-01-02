#!/usr/bin/env python3
"""sock-census collector. Read-only: for the network namespace of one container
it lists the TCP, UDP, raw and MPTCP sockets (`nsenter -t PID -n ss -H -4|-6 -tuwMane`)
and the netlink, unix and packet sockets (/proc/PID/net/netlink, unix, packet;
inode and kind only, never a path), finds which processes on the host hold each
of them (the `socket:[inode]` links in /proc/*/fd), and reads the namespace's
sockstat, sockstat6 and the Tcp line of snmp through /proc/PID/net. A netlink
socket with port id 0 that no process holds is the kernel's own and is only
counted (nl_kernel). A TCP line that carries the inode of an MPTCP line of the
same sample is that socket's subflow: it is printed with sub=1 and without
holders, because the descriptor belongs to the MPTCP socket. It prints to stdout and writes nothing on the
host. It starts `docker inspect` three times and `nsenter ... ss` twice a
sample, and nothing else. It needs root (nsenter, other users' /proc/PID/fd).

No IP address is printed or kept after a sample: an address becomes a class
(wild, loop, dockerdns, own) or, for a remote address, a label peerN that is
numbered in order of first sight and held only in memory for the run. A port is
printed when the socket is bound and not connected, when it is one of the ports
listened on in the same sample, or when it is below 1024; otherwise `eph`.

Use:  ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
Arguments: number of samples (16), seconds between samples (60), container
name (postfiatd). The SHA-256 of everything printed goes to stderr as
`host_sha256 <hex>`.
"""
import hashlib
import os
import subprocess
import sys
import time

OK_CHARS = "._:[]/-"
SS_ARGS = {"4": ["ss", "-H", "-4", "-tuwMane"], "6": ["ss", "-H", "-6", "-tuwMane"]}
STAT4 = (("sockets", "used", "sockets_used"), ("TCP", "inuse", "tcp_inuse"), ("TCP", "orphan", "tcp_orphan"),
         ("TCP", "tw", "tcp_tw"), ("TCP", "alloc", "tcp_alloc"), ("UDP", "inuse", "udp_inuse"),
         ("RAW", "inuse", "raw_inuse"))
STAT6 = (("TCP6", "inuse", "tcp6_inuse"), ("UDP6", "inuse", "udp6_inuse"), ("RAW6", "inuse", "raw6_inuse"))
SNMP = (("ActiveOpens", "active"), ("PassiveOpens", "passive"), ("AttemptFails", "fails"),
        ("EstabResets", "resets"), ("CurrEstab", "curr"))


def clean(s):
    """A name as one token: letters, digits and ._:[]/- only."""
    s = s.strip()
    return "".join(c if (c.isascii() and c.isalnum()) or c in OK_CHARS else "?" for c in s) or "?"


def split_addr(text):
    """'ADDR:PORT' -> (address without brackets and %scope, port)."""
    if ":" not in text:
        return text, "?"
    a, p = text.rsplit(":", 1)
    if a.startswith("[") and a.endswith("]"):
        a = a[1:-1]
    if "%" in a:
        a = a.split("%", 1)[0]
    return a, p


def addr_class(a):
    """wild, dockerdns or loop for an address that needs no label; else None."""
    if a.startswith("::ffff:"):
        a = a[7:]
    if a in ("*", "0.0.0.0", "::"):
        return "wild"
    if a == "127.0.0.11":
        return "dockerdns"
    if a == "::1" or a.startswith("127."):
        return "loop"
    return None


def parse_ss(text, fam):
    """Lines of `ss -H -tuwMane` -> list of dicts (addresses still raw)."""
    out = []
    for line in text.splitlines():
        p = line.split()
        if len(p) < 6:
            continue
        ino = "0"
        for tok in p[6:]:
            if tok.startswith("ino:") and tok[4:].isdigit():
                ino = tok[4:]
        la, lp = split_addr(p[4])
        ra, rp = split_addr(p[5])
        out.append({"fam": fam, "proto": clean(p[0]), "state": clean(p[1]), "la": la, "lp": lp,
                    "ra": ra, "rp": rp, "ino": ino})
    return out


class Host:
    """Everything the collector asks of the machine; the self-test replaces it."""

    def __init__(self, container):
        self.container = container

    def read(self, path):
        try:
            with open(path, "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:
            return None

    def link(self, path):
        try:
            return os.readlink(path)
        except OSError:
            return None

    def pids(self):
        try:
            return sorted(int(x) for x in os.listdir("/proc") if x.isdigit())
        except OSError:
            return None

    def fds(self, pid):
        """Names in /proc/PID/fd, or 'gone' or 'denied'."""
        try:
            return os.listdir("/proc/%d/fd" % pid)
        except (FileNotFoundError, ProcessLookupError):
            return "gone"
        except OSError:
            return "denied"

    def now_ns(self):
        return time.time_ns()

    def mono(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def kernel(self):
        return os.uname().release

    def _inspect(self, fmt):
        try:
            return subprocess.run(["docker", "inspect", "-f", fmt, self.container],
                                  capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    def node_pid(self):
        return self._inspect("{{.State.Pid}}")

    def state(self):
        return self._inspect("StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}") or "missing"

    def ss(self, pid, fam):
        """Output of ss in the namespace of PID for one address family, or None."""
        try:
            r = subprocess.run(["nsenter", "-t", str(pid), "-n"] + SS_ARGS[fam],
                               capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 else None


# file under /proc/PID/net, family tag, protocol, least number of columns,
# column of the kind, prefix of the kind, column of the inode
EXTRA = (("netlink", "nl", "netlink", 10, 1, "eth", -1), ("unix", "ux", "unix", 7, 5, "st", 6),
         ("packet", "pk", "packet", 9, 2, "type", 8))


def parse_extra(text, spec):
    """Rows of /proc/net/netlink, unix or packet -> list of dicts; no path is kept."""
    out = []
    for line in text.splitlines()[1:]:
        p = line.split()
        if len(p) >= spec[3] and p[spec[6]].isdigit():
            out.append({"fam": spec[1], "proto": spec[2], "state": spec[5] + clean(p[spec[4]]), "la": None,
                        "lp": "-", "ra": None, "rp": "-", "ino": p[spec[6]],
                        "kernel": spec[1] == "nl" and p[2] == "0"})
    return out


def table(text, wanted):
    """'Name: key value key value' lines -> 'out=value' tokens, '-' when absent."""
    d = {}
    for line in (text or "").splitlines():
        p = line.split()
        if p and p[0].endswith(":"):
            for i in range(1, len(p) - 1, 2):
                d[(p[0][:-1], p[i])] = p[i + 1]
    return " ".join("%s=%s" % (o, d.get((n, k), "-")) for n, k, o in wanted)


def snmp_tcp(text):
    """The two 'Tcp:' lines of snmp (names, values) -> 'out=value' tokens."""
    rows = [l.split() for l in (text or "").splitlines() if l.startswith("Tcp:")]
    d = dict(zip(rows[0][1:], rows[1][1:])) if len(rows) == 2 and len(rows[0]) == len(rows[1]) else {}
    return " ".join("%s=%s" % (o, d.get(k, "-")) for k, o in SNMP)


def cgroup_of(h, pid):
    for line in (h.read("/proc/%d/cgroup" % pid) or "").splitlines():
        if line.startswith("0::"):
            return line[3:].strip()
    return None


def run(h, w, samples, interval):
    w("@begin collector=1 kernel=%s samples=%d interval_s=%g" % (clean(h.kernel()), samples, interval))
    w("@container before " + h.state())
    node = h.node_pid()
    if not node.isdigit() or int(node) <= 0:
        w("@error no node process")
        w("@end")
        return
    node = int(node)
    net = h.link("/proc/%d/ns/net" % node)
    pidns = h.link("/proc/%d/ns/pid" % node)
    cg = cgroup_of(h, node)
    hostnet = h.link("/proc/1/ns/net")
    w("@ns node_comm=%s net_known=%d pid_known=%d cgroup_known=%d shares_host_net=%s"
      % (clean(h.read("/proc/%d/comm" % node) or "?"), net is not None, pidns is not None, cg is not None,
         "-" if net is None or hostnet is None else str(int(net == hostnet))))
    peers = {}      # remote address -> label, memory only
    others = {}     # (pid, start time) -> label
    t0 = h.mono()
    for i in range(1, samples + 1):
        w("@sample i=%d t_ns=%d" % (i, h.now_ns()))
        socks = []
        for fam in ("4", "6"):
            txt = h.ss(node, fam)
            if txt is None:
                w("x what=ss fam=%s" % fam)
            else:
                socks += parse_ss(txt, fam)
        listen = set(s["lp"] for s in socks if s["state"] in ("LISTEN", "UNCONN"))
        local = set(s["la"] for s in socks if addr_class(s["la"]) is None)
        for spec in EXTRA:
            txt = h.read("/proc/%d/net/%s" % (node, spec[0]))
            if txt is None:
                w("x what=%s" % spec[0])
            else:
                socks += parse_extra(txt, spec)
        # holders: every socket link of every process on the host
        held = {}       # inode -> {pid: number of descriptors}
        scanned = gone = denied = nodefds = 0
        pl = h.pids()
        if pl is None:
            w("x what=proc")
            pl = []
        for pid in pl:
            names = h.fds(pid)
            if names == "gone":
                gone += 1
                continue
            if names == "denied":
                denied += 1
                continue
            scanned += 1
            for n in names:
                t = h.link("/proc/%d/fd/%s" % (pid, n))
                if t is not None and t.startswith("socket:[") and t.endswith("]"):
                    held.setdefault(t[8:-1], {}).setdefault(pid, 0)
                    held[t[8:-1]][pid] += 1
                    if pid == node:
                        nodefds += 1
        nsprocs = sum(1 for pid in pl if net is not None and h.link("/proc/%d/ns/net" % pid) == net)
        nlk = 0
        msk = set(s["ino"] for s in socks if s["proto"] == "mptcp" and s["ino"] != "0")
        for s in socks:
            if s.get("kernel") and s["ino"] not in held:
                nlk += 1
                continue
            lc = "-" if s["la"] is None else (addr_class(s["la"]) or "own")
            rc = "-" if s["ra"] is None else addr_class(s["ra"])
            if rc is None:
                if s["ra"] in local:
                    rc = "own"
                else:
                    rc = peers.setdefault(s["ra"], "peer%d" % (len(peers) + 1))
            bound = s["state"] in ("LISTEN", "UNCONN")
            lp = s["lp"] if bound or s["lp"] == "-" or s["lp"] in listen else "eph"
            rp = s["rp"] if s["rp"] in ("*", "-") or s["rp"] in listen or (s["rp"].isdigit() and int(s["rp"]) < 1024) else "eph"
            sub = int(s["proto"] == "tcp" and s["ino"] in msk)
            hs = held.get(s["ino"], {}) if s["ino"] != "0" and not sub else {}
            w("k fam=%s proto=%s state=%s l=%s lport=%s r=%s rport=%s ino=%s sub=%d holders=%d"
              % (s["fam"], s["proto"], s["state"], lc, clean(lp), rc, rp if rp == "*" else clean(rp), s["ino"],
                 sub, len(hs)))
            for pid in sorted(hs):
                if pid == node:
                    who = "node"
                else:
                    st = h.read("/proc/%d/stat" % pid) or ""
                    start = st[st.rfind(")") + 2:].split()[19:20]
                    who = others.setdefault((pid, start[0] if start else "?"), "o%d" % (len(others) + 1))
                pn = h.link("/proc/%d/ns/net" % pid)
                pp = h.link("/proc/%d/ns/pid" % pid)
                pc = cgroup_of(h, pid)

                def same(a, b):
                    return "-" if a is None or b is None else str(int(a == b))
                w("h ino=%s who=%s comm=%s fds=%d netns=%s pidns=%s cgroup=%s"
                  % (s["ino"], who, clean(h.read("/proc/%d/comm" % pid) or "?"), hs[pid],
                     same(pn, net), same(pp, pidns), same(pc, cg)))
        w("p scanned=%d gone=%d denied=%d nodefds=%d nsprocs=%d nl_kernel=%d" % (scanned, gone, denied, nodefds, nsprocs, nlk))
        t4 = h.read("/proc/%d/net/sockstat" % node)
        t6 = h.read("/proc/%d/net/sockstat6" % node)
        tt = h.read("/proc/%d/net/snmp" % node)
        w("s4 " + table(t4, STAT4) if t4 is not None else "x what=sockstat")
        w("s6 " + table(t6, STAT6) if t6 is not None else "x what=sockstat6")
        w("t " + snmp_tcp(tt) if tt is not None else "x what=snmp")
        w("@done i=%d t_ns=%d" % (i, h.now_ns()))
        if i < samples:
            h.sleep(max(0.0, i * interval - (h.mono() - t0)))
    w("@labels peers=%d others=%d" % (len(peers), len(others)))
    w("@container after " + h.state())
    w("@end")


def main(argv):
    samples = int(argv[1]) if len(argv) > 1 else 16
    interval = float(argv[2]) if len(argv) > 2 else 60.0
    container = argv[3] if len(argv) > 3 else "postfiatd"
    digest = hashlib.sha256()

    def w(line):
        b = (line + "\n").encode()
        digest.update(b)
        sys.stdout.buffer.write(b)
        sys.stdout.buffer.flush()

    run(Host(container), w, samples, interval)
    sys.stderr.write("host_sha256 %s\n" % digest.hexdigest())


if __name__ == "__main__":
    main(sys.argv)
