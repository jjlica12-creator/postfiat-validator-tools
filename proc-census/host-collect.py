#!/usr/bin/env python3
"""proc-census collector. Read-only: it polls the cgroup.procs file of the
validator container's cgroup and, for every process listed there other than the
node, reads /proc/PID/stat, /proc/PID/comm of its parent and the length of
/proc/PID/cmdline (the number of arguments; the arguments are never printed or
kept). The line for a process first seen carries its counters at that moment,
the line for its end the last counters read. At the start, every EVERY seconds and at the end it also reads the
cgroup's pids.current, pids.peak, cpu.stat and memory.stat, the host's
/proc/stat "processes" line, the node's own /proc/PID/stat and that of the
node's parent (the container shim, which collects the counters of commands
started in the container from outside). It prints to stdout, writes nothing on
the host and starts no process except two `docker inspect` calls at the start
and one at the end. Reading another user's /proc/PID/cmdline needs root.

Use:  ssh HOST 'sudo python3 - 900 0.1 60' < host-collect.py > collect.txt 2> collect.err
Arguments: seconds to run (900), seconds between polls (0.1), seconds between
counter lines (60), container name (postfiatd).
The SHA-256 of everything printed goes to stderr as `host_sha256 <hex>`.
"""
import hashlib
import os
import subprocess
import sys
import time

OK_CHARS = "._:[]/-"


def clean(s):
    """A command name as one token: letters, digits and ._:[]/- only."""
    s = s.strip()
    return "".join(c if (c.isascii() and c.isalnum()) or c in OK_CHARS else "?" for c in s) or "?"


def stat_fields(text):
    """/proc/PID/stat -> (comm, list of the fields after comm), or None."""
    if not text:
        return None
    a = text.find("(")
    b = text.rfind(")")
    if a < 0 or b < a:
        return None
    r = text[b + 2:].split()
    if len(r) < 20:
        return None
    return text[a + 1:b], r


# positions in the list after comm: field number in proc(5) minus 3
NAMES = (("minflt", 7), ("cminflt", 8), ("majflt", 9), ("cmajflt", 10),
         ("utime", 11), ("stime", 12), ("cutime", 13), ("cstime", 14))


def vals(r):
    return " ".join("%s=%s" % (k, r[i]) for k, i in NAMES)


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

    def now_ns(self):
        return time.time_ns()

    def mono(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def hz(self):
        return os.sysconf("SC_CLK_TCK")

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


def keyed(text, keys, sep=" "):
    """Lines 'key value' -> {key: value} for the wanted keys."""
    d = {}
    for line in (text or "").splitlines():
        p = line.split(sep, 1)
        if len(p) == 2 and p[0] in keys:
            d[p[0]] = p[1].strip()
    return d


def run(h, w, duration, poll, every):
    node = h.node_pid()
    cg = None
    for line in (h.read("/proc/%s/cgroup" % node) or "").splitlines():
        if line.startswith("0::"):
            cg = "/sys/fs/cgroup" + line[3:].strip()
    hz = h.hz()
    w("@begin collector=1 kernel=%s hz=%s poll_ms=%d duration_s=%d every_s=%d"
      % (h.kernel(), hz, round(poll * 1000), duration, every))
    w("@container before " + h.state())
    if not node.isdigit() or cg is None:
        w("@error no node process or no cgroup v2 path")
        w("@end")
        return
    node = int(node)
    sf = stat_fields(h.read("/proc/%d/stat" % node))
    shim = int(sf[1][1]) if sf else 0

    def one(path):
        t = h.read(path)
        return t.strip() if t is not None and t.strip() else "-"

    def counters():
        cpu = keyed(h.read(cg + "/cpu.stat"), ("usage_usec", "user_usec", "system_usec"))
        mem = keyed(h.read(cg + "/memory.stat"), ("pgfault", "pgmajfault"))
        st = keyed(h.read("/proc/stat"), ("processes",))
        w("c t_ns=%d pids=%s peak=%s usage_usec=%s user_usec=%s system_usec=%s pgfault=%s pgmajfault=%s forks=%s"
          % (h.now_ns(), one(cg + "/pids.current"), one(cg + "/pids.peak"),
             cpu.get("usage_usec", "-"), cpu.get("user_usec", "-"), cpu.get("system_usec", "-"),
             mem.get("pgfault", "-"), mem.get("pgmajfault", "-"), st.get("processes", "-")))
        for tag, pid in (("n", node), ("h", shim)):
            s = stat_fields(h.read("/proc/%d/stat" % pid))
            if s is None:
                w("%s t_ns=%d missing" % (tag, h.now_ns()))
            else:
                w("%s t_ns=%d %s threads=%s comm=%s" % (tag, h.now_ns(), vals(s[1]), s[1][17], clean(s[0])))

    def argc(pid):
        t = h.read("/proc/%d/cmdline" % pid)
        return "-" if t is None else str(t.count("\0"))

    seen = {}      # (pid, start time) -> record
    order = []
    polls = late = gone = errs = 0
    maxgap = 0.0
    t0 = h.mono()
    last = None
    next_c = 0.0
    while True:
        m = h.mono() - t0
        if last is not None:
            gap = m - last
            maxgap = max(maxgap, gap)
            if gap > 2 * poll:
                late += 1
        last = m
        final = m >= duration
        if final or m >= next_c:
            counters()
            next_c += every
        txt = h.read(cg + "/cgroup.procs")
        polls += 1
        if txt is None:
            errs += 1
        else:
            now = h.now_ns()
            pids = [int(x) for x in txt.split() if x.isdigit()]
            live = set()
            for pid in pids:
                if pid == node:
                    continue
                s = stat_fields(h.read("/proc/%d/stat" % pid))
                if s is None:
                    gone += 1
                    w("g t_ns=%d pid=%d" % (now, pid))
                    continue
                comm, r = clean(s[0]), s[1]
                key = (pid, r[19])
                live.add(key)
                rec = seen.get(key)
                if rec is None:
                    ppid = int(r[1])
                    rel = "node" if ppid == node else ("in" if ppid in pids else "out")
                    up = h.read("/proc/uptime")
                    up = str(round(float(up.split()[0]) * hz)) if up else "-"
                    rec = {"id": len(order) + 1, "comm": comm, "polls": 0, "alive": True}
                    seen[key] = rec
                    order.append(key)
                    w("+ t_ns=%d id=%d pid=%d comm=%s pcomm=%s prel=%s argc=%s start=%s up=%s pre=%d %s"
                      % (now, rec["id"], pid, comm, clean(h.read("/proc/%d/comm" % ppid) or "?"),
                         rel, argc(pid), r[19], up, 1 if polls == 1 else 0, vals(r)))
                elif comm != rec["comm"]:
                    rec["comm"] = comm
                    w("x t_ns=%d id=%d comm=%s argc=%s" % (now, rec["id"], comm, argc(pid)))
                rec["polls"] += 1
                rec["vals"] = vals(r)
                rec["read"] = now
            for key in order:
                rec = seen[key]
                if rec["alive"] and key not in live:
                    rec["alive"] = False
                    w("- t_ns=%d id=%d polls=%d %s read_ns=%d" % (now, rec["id"], rec["polls"], rec["vals"], rec["read"]))
        if final:
            break
        target = (int((h.mono() - t0) / poll) + 1) * poll
        h.sleep(max(0.0, target - (h.mono() - t0)))
    for key in order:
        rec = seen[key]
        if rec["alive"]:
            w("= t_ns=%d id=%d polls=%d %s read_ns=%d" % (h.now_ns(), rec["id"], rec["polls"], rec["vals"], rec["read"]))
    w("@polls n=%d max_gap_ms=%d late=%d gone=%d read_errors=%d" % (polls, round(maxgap * 1000), late, gone, errs))
    w("@container after " + h.state())
    w("@end")


def main(argv):
    duration = int(argv[1]) if len(argv) > 1 else 900
    poll = float(argv[2]) if len(argv) > 2 else 0.1
    every = int(argv[3]) if len(argv) > 3 else 60
    container = argv[4] if len(argv) > 4 else "postfiatd"
    digest = hashlib.sha256()

    def w(line):
        b = (line + "\n").encode()
        digest.update(b)
        sys.stdout.buffer.write(b)
        sys.stdout.buffer.flush()

    run(Host(container), w, duration, poll, every)
    sys.stderr.write("host_sha256 %s\n" % digest.hexdigest())


if __name__ == "__main__":
    main(sys.argv)
