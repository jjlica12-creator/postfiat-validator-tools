#!/usr/bin/env python3
"""headroom_audit.py - read-only resource-limit and kernel-headroom audit for a
validator process that runs in Docker (or as a plain process).

  collect DIR [--container NAME | --pid N]   copy raw /proc, /sys and docker inspect
                                             facts into a snapshot folder (needs root
                                             to read another user's /proc/<pid>/fd)
  audit DIR [--json FILE]                    grade a snapshot; reads only DIR
  run DIR [...]                              collect, then audit
  selftest [FIXTURES]                        offline test with fixture snapshots

It only reads. It never writes a sysctl, never signals or restarts anything and never
reads the process command line, environment or any config file.
Exit code: 0 all PASS, 1 any WARN or UNKNOWN, 2 any FAIL, 3 self-test failed.
Python 3 standard library only.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

VERSION = "1.0.1"

DEFAULTS = {
    "warn_pct": 70.0,          # used share of a hard limit that gives WARN
    "fail_pct": 90.0,          # ... and FAIL
    "mem_avail_warn_pct": 15.0,  # host MemAvailable below this share of MemTotal: WARN
    "mem_avail_fail_pct": 5.0,
    "min_somaxconn": 512,
}

SYS_FILES = {
    # snapshot file name -> path on the host
    "meminfo.txt": "/proc/meminfo",
    "file-nr.txt": "/proc/sys/fs/file-nr",
    "max_map_count.txt": "/proc/sys/vm/max_map_count",
    "threads-max.txt": "/proc/sys/kernel/threads-max",
    "somaxconn.txt": "/proc/sys/net/core/somaxconn",
    "conntrack_count.txt": "/proc/sys/net/netfilter/nf_conntrack_count",
    "conntrack_max.txt": "/proc/sys/net/netfilter/nf_conntrack_max",
    "thp-enabled.txt": "/sys/kernel/mm/transparent_hugepage/enabled",
}
PROC_FILES = {
    "proc-limits.txt": "limits",
    "proc-status.txt": "status",
    "oom_score.txt": "oom_score",
    "oom_score_adj.txt": "oom_score_adj",
    "proc-cgroup.txt": "cgroup",
}
CGROUP_FILES = ["memory.max", "memory.current", "memory.events", "pids.max", "pids.current"]
DOCKER_FMT = ("pid={{.State.Pid}} started={{.State.StartedAt}} restarts={{.RestartCount}} "
              "status={{.State.Status}}")


# ----------------------------------------------------------------- collect

def _copy(src, dst):
    """Copy one small text file. A missing source leaves no file (the audit says UNKNOWN
    or NOT_APPLICABLE); returns True when copied."""
    try:
        with open(src, "r", errors="replace") as f:
            data = f.read()
    except OSError:
        return False
    with open(dst, "w") as f:
        f.write(data)
    return True


def collect(snap, container=None, pid=None):
    os.makedirs(snap, exist_ok=True)
    with open(os.path.join(snap, "now.txt"), "w") as f:
        f.write("%d\n" % time.time())
    if pid is None:
        out = subprocess.run(["docker", "inspect", "-f", DOCKER_FMT, container],
                             capture_output=True, text=True)
        if out.returncode != 0:
            sys.exit("collect: docker inspect failed: " + out.stderr.strip())
        with open(os.path.join(snap, "container.txt"), "w") as f:
            f.write(out.stdout)
        pid = int(out.stdout.split()[0].split("=")[1])
        if pid <= 0:
            sys.exit("collect: container is not running")
    proc = "/proc/%d" % pid
    with open(os.path.join(snap, "pid.txt"), "w") as f:
        f.write("%d\n" % pid)
    for name, rel in PROC_FILES.items():
        _copy(os.path.join(proc, rel), os.path.join(snap, name))
    for name, path in SYS_FILES.items():
        _copy(path, os.path.join(snap, name))
    # counts only: the fd targets and the map contents are never stored
    try:
        n = len(os.listdir(os.path.join(proc, "fd")))
        with open(os.path.join(snap, "fd-count.txt"), "w") as f:
            f.write("%d\n" % n)
    except OSError:
        pass
    try:
        with open(os.path.join(proc, "maps"), "rb") as f:
            n = sum(1 for _ in f)
        with open(os.path.join(snap, "maps-count.txt"), "w") as f:
            f.write("%d\n" % n)
    except OSError:
        pass
    # cgroup v2 files of the process's own cgroup
    cg = None
    try:
        with open(os.path.join(proc, "cgroup")) as f:
            for line in f:
                parts = line.strip().split(":", 2)
                if len(parts) == 3 and parts[0] == "0":
                    cg = "/sys/fs/cgroup" + parts[2]
    except OSError:
        pass
    if cg:
        for name in CGROUP_FILES:
            _copy(os.path.join(cg, name), os.path.join(snap, "cgroup-" + name + ".txt"))
    return pid


# ----------------------------------------------------------------- audit

class Snap:
    def __init__(self, d):
        self.d = d

    def text(self, name):
        try:
            with open(os.path.join(self.d, name)) as f:
                return f.read()
        except OSError:
            return None

    def integer(self, name):
        t = self.text(name)
        if t is None:
            return None
        return int(t.split()[0])

    def line(self, name, prefix):
        """First line of a file that starts with prefix, or None."""
        t = self.text(name)
        if t is None:
            return None
        for ln in t.splitlines():
            if ln.startswith(prefix):
                return ln
        return None


class Missing(Exception):
    pass


def need(value, what):
    if value is None:
        raise Missing(what)
    return value


def grade_pct(pct, cfg):
    if pct >= cfg["fail_pct"]:
        return "FAIL"
    if pct >= cfg["warn_pct"]:
        return "WARN"
    return "PASS"


def ratio(used, limit, cfg, unit, raw):
    pct = 100.0 * used / limit
    return {"status": grade_pct(pct, cfg), "used": used, "limit": limit,
            "headroom": limit - used, "used_pct": round(pct, 2), "unit": unit, "raw": raw}


def kb(line):
    return int(line.split()[1])


def c01_open_files(s, cfg):
    lim = need(s.line("proc-limits.txt", "Max open files"), "proc-limits.txt: Max open files")
    soft = lim.split()[3]
    count = need(s.integer("fd-count.txt"), "fd-count.txt")
    raw = ["proc-limits.txt: " + " ".join(lim.split()), "fd-count.txt: %d" % count]
    if soft == "unlimited":
        return {"status": "PASS", "used": count, "limit": None, "raw": raw,
                "note": "soft limit is unlimited"}
    r = ratio(count, int(soft), cfg, "file descriptors", raw)
    r["note"] = "limit is the process's SOFT 'Max open files'"
    return r


def c02_cgroup_pids(s, cfg):
    mx = s.text("cgroup-pids.max.txt")
    cur = s.integer("cgroup-pids.current.txt")
    if mx is None or cur is None:
        return {"status": "NOT_APPLICABLE", "raw": [], "note": "no cgroup v2 pids files"}
    raw = ["cgroup-pids.max.txt: " + mx.strip(), "cgroup-pids.current.txt: %d" % cur]
    if mx.strip() == "max":
        return {"status": "PASS", "used": cur, "limit": None, "raw": raw,
                "note": "no pids limit on the cgroup"}
    return ratio(cur, int(mx), cfg, "tasks in cgroup", raw)


def c03_threads(s, cfg):
    ln = need(s.line("proc-status.txt", "Threads:"), "proc-status.txt: Threads")
    tmax = need(s.integer("threads-max.txt"), "threads-max.txt")
    return ratio(int(ln.split()[1]), tmax, cfg, "threads (vs kernel.threads-max)",
                 ["proc-status.txt: " + " ".join(ln.split()), "threads-max.txt: %d" % tmax])


def c04_memory_maps(s, cfg):
    n = need(s.integer("maps-count.txt"), "maps-count.txt")
    mx = need(s.integer("max_map_count.txt"), "max_map_count.txt")
    return ratio(n, mx, cfg, "memory maps (vs vm.max_map_count)",
                 ["maps-count.txt: %d" % n, "max_map_count.txt: %d" % mx])


def c05_host_memory(s, cfg):
    tot = need(s.line("meminfo.txt", "MemTotal:"), "meminfo.txt: MemTotal")
    av = need(s.line("meminfo.txt", "MemAvailable:"), "meminfo.txt: MemAvailable")
    total, avail = kb(tot), kb(av)
    pct = 100.0 * avail / total
    st = "FAIL" if pct < cfg["mem_avail_fail_pct"] else \
         "WARN" if pct < cfg["mem_avail_warn_pct"] else "PASS"
    return {"status": st, "used": total - avail, "limit": total, "headroom": avail,
            "used_pct": round(100.0 - pct, 2), "unit": "kB host memory (headroom = MemAvailable)",
            "raw": ["meminfo.txt: " + " ".join(tot.split()), "meminfo.txt: " + " ".join(av.split())],
            "note": "available %.2f%% of total; WARN below %g%%, FAIL below %g%%"
                    % (pct, cfg["mem_avail_warn_pct"], cfg["mem_avail_fail_pct"])}


def c06_process_rss(s, cfg):
    rss = need(s.line("proc-status.txt", "VmRSS:"), "proc-status.txt: VmRSS")
    tot = need(s.line("meminfo.txt", "MemTotal:"), "meminfo.txt: MemTotal")
    return ratio(kb(rss), kb(tot), cfg, "kB resident (vs host MemTotal)",
                 ["proc-status.txt: " + " ".join(rss.split()), "meminfo.txt: " + " ".join(tot.split())])


def c07_swap(s, cfg):
    st_ = need(s.line("meminfo.txt", "SwapTotal:"), "meminfo.txt: SwapTotal")
    sf = need(s.line("meminfo.txt", "SwapFree:"), "meminfo.txt: SwapFree")
    vs = need(s.line("proc-status.txt", "VmSwap:"), "proc-status.txt: VmSwap")
    total, free, proc = kb(st_), kb(sf), kb(vs)
    raw = ["meminfo.txt: " + " ".join(st_.split()), "meminfo.txt: " + " ".join(sf.split()),
           "proc-status.txt: " + " ".join(vs.split())]
    if total == 0:
        return {"status": "PASS", "used": 0, "limit": 0, "raw": raw,
                "note": "host has no swap: when memory runs out the kernel kills a process "
                        "instead of slowing down (see C05, C06, C09)"}
    r = ratio(total - free, total, cfg, "kB swap", raw)
    if proc > 0 and r["status"] == "PASS":
        r["status"] = "WARN"
    r["note"] = "process has %d kB swapped out" % proc
    return r


def c08_cgroup_memory(s, cfg):
    mx = s.text("cgroup-memory.max.txt")
    cur = s.integer("cgroup-memory.current.txt")
    if mx is None or cur is None:
        return {"status": "NOT_APPLICABLE", "raw": [], "note": "no cgroup v2 memory files"}
    raw = ["cgroup-memory.max.txt: " + mx.strip(), "cgroup-memory.current.txt: %d" % cur]
    if mx.strip() == "max":
        return {"status": "PASS", "used": cur, "limit": None, "raw": raw,
                "note": "no memory limit on the cgroup; the host limit applies (C05)"}
    return ratio(cur, int(mx), cfg, "bytes (cgroup memory.max)", raw)


def c09_oom(s, cfg):
    adj = need(s.integer("oom_score_adj.txt"), "oom_score_adj.txt")
    score = need(s.integer("oom_score.txt"), "oom_score.txt")
    raw = ["oom_score_adj.txt: %d" % adj, "oom_score.txt: %d" % score]
    kills = None
    ev = s.text("cgroup-memory.events.txt")
    if ev is not None:
        for ln in ev.splitlines():
            if ln.startswith("oom_kill "):
                kills = int(ln.split()[1])
                raw.append("cgroup-memory.events.txt: " + ln)
    if kills is None:
        # no file, or no oom_kill line in it: the kill count is not known, so not PASS
        st = "UNKNOWN"
        note = ("OOM kill count not in snapshot (cgroup-memory.events.txt missing or without "
                "an oom_kill line); oom_score_adj is %d" % adj)
    elif kills > 0:
        st, note = "FAIL", "%d OOM kill(s) recorded in this cgroup since it was created" % kills
    elif adj > 0:
        st, note = "WARN", "oom_score_adj is positive: the kernel prefers to kill this process"
    else:
        st, note = "PASS", "no OOM kill recorded; oom_score is shown for information only"
    return {"status": st, "oom_kills": kills, "oom_score": score, "oom_score_adj": adj,
            "raw": raw, "note": note}


def c10_conntrack(s, cfg):
    cnt = s.integer("conntrack_count.txt")
    mx = s.integer("conntrack_max.txt")
    if cnt is None or mx is None:
        return {"status": "NOT_APPLICABLE", "raw": [], "note": "nf_conntrack is not loaded"}
    return ratio(cnt, mx, cfg, "tracked connections",
                 ["conntrack_count.txt: %d" % cnt, "conntrack_max.txt: %d" % mx])


def c11_system_files(s, cfg):
    t = need(s.text("file-nr.txt"), "file-nr.txt")
    a, _unused, mx = [int(x) for x in t.split()[:3]]
    return ratio(a, mx, cfg, "file handles (whole host)", ["file-nr.txt: " + " ".join(t.split())])


def c12_listen_backlog(s, cfg):
    v = need(s.integer("somaxconn.txt"), "somaxconn.txt")
    st = "PASS" if v >= cfg["min_somaxconn"] else "WARN"
    return {"status": st, "value": v, "raw": ["somaxconn.txt: %d" % v],
            "note": "WARN below %d" % cfg["min_somaxconn"]}


def c13_thp(s, cfg):
    t = need(s.text("thp-enabled.txt"), "thp-enabled.txt").strip()
    if "[" not in t or "]" not in t:
        raise Missing("thp-enabled.txt: no [selected] value")
    mode = t[t.index("[") + 1:t.index("]")]
    st = "WARN" if mode == "always" else "PASS"
    return {"status": st, "value": mode, "raw": ["thp-enabled.txt: " + t],
            "note": "WARN when 'always' (background compaction can stall a busy process)"}


CHECKS = [
    ("C01_open_files", c01_open_files),
    ("C02_cgroup_pids", c02_cgroup_pids),
    ("C03_threads", c03_threads),
    ("C04_memory_maps", c04_memory_maps),
    ("C05_host_memory", c05_host_memory),
    ("C06_process_rss", c06_process_rss),
    ("C07_swap", c07_swap),
    ("C08_cgroup_memory", c08_cgroup_memory),
    ("C09_oom", c09_oom),
    ("C10_conntrack", c10_conntrack),
    ("C11_system_files", c11_system_files),
    ("C12_listen_backlog", c12_listen_backlog),
    ("C13_transparent_hugepage", c13_thp),
]


def audit(snap, cfg=None):
    cfg = dict(DEFAULTS, **(cfg or {}))
    s = Snap(snap)
    checks = {}
    for cid, fn in CHECKS:
        try:
            checks[cid] = fn(s, cfg)
        except Missing as e:
            checks[cid] = {"status": "UNKNOWN", "raw": [], "note": "missing in snapshot: %s" % e}
        except (ValueError, IndexError) as e:
            checks[cid] = {"status": "UNKNOWN", "raw": [],
                           "note": "could not parse snapshot value: %s" % e}
    statuses = [c["status"] for c in checks.values()]
    if "FAIL" in statuses:
        overall, rc = "FAIL", 2
    elif "WARN" in statuses or "UNKNOWN" in statuses:
        overall, rc = "WARN", 1
    else:
        overall, rc = "PASS", 0
    tight = sorted(((c["used_pct"], cid) for cid, c in checks.items() if "used_pct" in c),
                   reverse=True)
    return {"tool": "headroom_audit", "version": VERSION,
            "snapshot_time": s.integer("now.txt"), "pid": s.integer("pid.txt"),
            "container": (s.text("container.txt") or "").strip() or None,
            "thresholds": cfg, "checks": checks,
            "tightest": [{"check": cid, "used_pct": p} for p, cid in tight],
            "overall": overall, "exit_code": rc}


def render(res):
    out = ["headroom_audit %s  snapshot_time=%s  pid=%s" % (res["version"], res["snapshot_time"], res["pid"])]
    if res["container"]:
        out.append("container: " + res["container"])
    for cid, c in res["checks"].items():
        if "used_pct" in c:
            body = "used %s of %s %s = %.2f%%, headroom %s" % (
                c["used"], c["limit"], c["unit"], c["used_pct"], c["headroom"])
        elif "value" in c:
            body = "value %s" % c["value"]
        elif "used" in c:
            body = "used %s, no limit" % c["used"]
        else:
            body = ""
        if c.get("note"):
            body = (body + "; " if body else "") + c["note"]
        out.append("[%-14s] %-25s %s" % (c["status"], cid, body))
        for r in c["raw"]:
            out.append("                   raw  %s" % r)
    out.append("Tightest limits (highest used share first):")
    for t in res["tightest"][:5]:
        out.append("  %6.2f%%  %s" % (t["used_pct"], t["check"]))
    out.append("OVERALL: %s (exit %d)" % (res["overall"], res["exit_code"]))
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------- selftest

def selftest(fixtures):
    with open(os.path.join(fixtures, "cases.json")) as f:
        cases = json.load(f)
    ids = [cid for cid, _ in CHECKS]
    failed = 0
    for case in cases:
        name = case["name"]
        tmp = tempfile.mkdtemp(prefix="headroom-selftest-")
        try:
            snap = os.path.join(tmp, "snap")
            shutil.copytree(os.path.join(fixtures, "clean"), snap)
            for fn, content in case.get("set", {}).items():
                with open(os.path.join(snap, fn), "w") as f:
                    f.write(content)
            for fn in case.get("remove", []):
                os.remove(os.path.join(snap, fn))
            res = audit(snap)
            got = {cid: res["checks"][cid]["status"] for cid in ids}
            exp = dict.fromkeys(ids, "PASS")
            exp.update(case["expect"])
            problems = ["%s: expected %s, got %s" % (c, exp[c], got[c]) for c in ids if exp[c] != got[c]]
            if res["exit_code"] != case["exit"]:
                problems.append("exit: expected %d, got %d" % (case["exit"], res["exit_code"]))
            for cid, fields in case.get("values", {}).items():
                for k, v in fields.items():
                    if res["checks"][cid].get(k) != v:
                        problems.append("%s.%s: expected %r, got %r" % (cid, k, v, res["checks"][cid].get(k)))
        except Exception as e:  # a crash is a reported case failure, never a traceback
            problems = ["CRASH %s: %s" % (type(e).__name__, e)]
            got, exp = {}, {}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if problems:
            failed += 1
            print("FAIL %-28s %s" % (name, "; ".join(problems)))
        else:
            target = case.get("target")
            non_pass = {c: s_ for c, s_ in got.items() if s_ != "PASS"}
            print("PASS %-28s exit=%d target %s=%s non-PASS=%s values=%s" % (
                name, case["exit"], target, got.get(target), json.dumps(non_pass, sort_keys=True),
                json.dumps(case.get("values", {}), sort_keys=True)))
    print("selftest: %d cases, %d failed" % (len(cases), failed))
    return 3 if failed else 0


# ----------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("collect", "run"):
        p = sub.add_parser(name)
        p.add_argument("dir")
        g = p.add_mutually_exclusive_group()
        g.add_argument("--container", default="postfiatd")
        g.add_argument("--pid", type=int)
    for name in ("audit", "run"):
        p = sub.choices[name] if name in sub.choices else sub.add_parser(name)
        if name == "audit":
            p.add_argument("dir")
        p.add_argument("--json", help="also write the result as JSON to this file")
        p.add_argument("--warn-pct", type=float, default=DEFAULTS["warn_pct"])
        p.add_argument("--fail-pct", type=float, default=DEFAULTS["fail_pct"])
        p.add_argument("--min-somaxconn", type=int, default=DEFAULTS["min_somaxconn"])
    p = sub.add_parser("selftest")
    p.add_argument("fixtures", nargs="?",
                   default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"))
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest(a.fixtures)
    if a.cmd in ("collect", "run"):
        collect(a.dir, container=a.container, pid=a.pid)
        if a.cmd == "collect":
            print("snapshot written to", a.dir)
            return 0
    res = audit(a.dir, {"warn_pct": a.warn_pct, "fail_pct": a.fail_pct,
                        "min_somaxconn": a.min_somaxconn})
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)
            f.write("\n")
    sys.stdout.write(render(res))
    return res["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
