#!/usr/bin/env python3
"""oom_precheck.py - read-only pre-checks for a "validator host runs out of memory" drill.

  collect DIR   read memory facts from the host into DIR (a snapshot of small text files)
  audit DIR     judge a snapshot: one PASS/WARN/FAIL/UNKNOWN line per check, then which
                drill injects would fire
  selftest      run the audit against saved fixtures (fixtures/clean + fixtures/cases.json)

Nothing is changed on the host: collect only reads /proc, /sys/fs/cgroup, one
`docker inspect` and one `server_info` RPC call. A value that cannot be read is UNKNOWN,
never PASS. Python 3 standard library only.

Exit code of audit: 2 if any FAIL, else 3 if any UNKNOWN, else 1 if any WARN, else 0.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

VERSION = "1.0.0"
INSPECT_FMT = "{{.State.Status}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.State.OOMKilled}}|{{.State.Pid}}"
VMSTAT_KEYS = ("oom_kill", "pswpin", "pswpout", "pgmajfault")
STATUS_KEYS = ("Name", "VmRSS", "VmSwap")

CHECKS = [
    ("C01", "mem_available"),
    ("C02", "swap_used"),
    ("C03", "psi_some_avg60"),
    ("C04", "psi_full_avg60"),
    ("C05", "kernel_oom_kills"),
    ("C06", "container_oom"),
    ("C07", "container_rss"),
    ("C08", "container_run"),
    ("C09", "server_state"),
]
INJECTS = [
    ("I1", "available memory under the warning line", ("C01",)),
    ("I2", "swap is filling", ("C02",)),
    ("I3", "memory pressure (tasks stalled on memory)", ("C03", "C04")),
    ("I4", "OOM kill recorded", ("C05", "C06")),
    ("I5", "container restarted or node catching up", ("C08", "C09")),
]
STATES_OK = ("full", "proposing", "validating")
STATES_CATCHING_UP = ("connected", "syncing", "tracking")


# ---------- parsing (every parser returns None when the value is not there) ----------

def read(d, name):
    try:
        with open(os.path.join(d, name)) as f:
            return f.read()
    except OSError:
        return None


def kv_kb(text, key):
    if text is None:
        return None
    m = re.search(r"^%s:\s+(\d+)\s*kB\s*$" % re.escape(key), text, re.M)
    return int(m.group(1)) if m else None


def counter(text, key):
    if text is None:
        return None
    m = re.search(r"^%s\s+(\d+)\s*$" % re.escape(key), text, re.M)
    return int(m.group(1)) if m else None


def psi_avg60(text, kind):
    if text is None:
        return None
    m = re.search(r"^%s\s.*\bavg60=(\d+(?:\.\d+)?)" % kind, text, re.M)
    return float(m.group(1)) if m else None


def docker_state(text):
    if text is None:
        return None
    p = text.strip().split("|")
    if len(p) != 5 or not p[2].isdigit() or p[3] not in ("true", "false"):
        return None
    return {"status": p[0], "started_at": p[1], "restart_count": int(p[2]),
            "oom_killed": p[3] == "true", "pid": p[4]}


def parse_ts(s):
    m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", s or "")
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()


def load_json(text):
    if text is None:
        return None
    try:
        v = json.loads(text)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def pct(part, whole):
    return float("%.2f" % (100.0 * part / whole))


# ---------- checks: each returns (status, text, values) ----------

def c01(s, a):
    total, avail = kv_kb(s["meminfo"], "MemTotal"), kv_kb(s["meminfo"], "MemAvailable")
    if total is None or avail is None or total == 0:
        return "UNKNOWN", "MemTotal or MemAvailable not readable", {}
    p = pct(avail, total)
    v = {"mem_total_kb": total, "mem_available_kb": avail, "available_pct": p}
    text = "%.2f%% available (%d of %d kB); warn < %s, fail < %s" % (p, avail, total, a.mem_warn_pct, a.mem_fail_pct)
    if p < a.mem_fail_pct:
        return "FAIL", text, v
    if p < a.mem_warn_pct:
        return "WARN", text, v
    return "PASS", text, v


def c02(s, a):
    total, free = kv_kb(s["meminfo"], "SwapTotal"), kv_kb(s["meminfo"], "SwapFree")
    if total is None or free is None:
        return "UNKNOWN", "SwapTotal or SwapFree not readable", {}
    if total == 0:
        return "WARN", "no swap configured: nothing absorbs growth before the OOM killer", {"swap_total_kb": 0}
    used = total - free
    p = pct(used, total)
    v = {"swap_total_kb": total, "swap_used_kb": used, "used_pct": p}
    text = "%.2f%% used (%d of %d kB); warn >= %s, fail >= %s" % (p, used, total, a.swap_warn_pct, a.swap_fail_pct)
    if p >= a.swap_fail_pct:
        return "FAIL", text, v
    if p >= a.swap_warn_pct:
        return "WARN", text, v
    return "PASS", text, v


def _psi(s, kind, warn, fail):
    x = psi_avg60(s["pressure_memory"], kind)
    if x is None:
        return "UNKNOWN", "no '%s' line with avg60 in the PSI memory file" % kind, {}
    v = {"avg60": x}
    text = "%s avg60 = %.2f%%; warn >= %s, fail >= %s" % (kind, x, warn, fail)
    if x >= fail:
        return "FAIL", text, v
    if x >= warn:
        return "WARN", text, v
    return "PASS", text, v


def c03(s, a):
    return _psi(s, "some", a.psi_some_warn, a.psi_some_fail)


def c04(s, a):
    return _psi(s, "full", a.psi_full_warn, a.psi_full_fail)


def c05(s, a):
    n = counter(s["vmstat"], "oom_kill")
    if n is None:
        return "UNKNOWN", "oom_kill counter not readable from vmstat", {}
    v = {"oom_kill_since_boot": n}
    text = "%d OOM kill(s) on this host since boot; fail >= %d" % (n, a.kernel_oom_fail)
    if n >= a.kernel_oom_fail:
        return "FAIL", text, v
    return "PASS", text, v


def c06(s, a):
    ev = counter(s["cgroup_memory_events"], "oom_kill")
    ds = docker_state(s["docker_state.txt"])
    v = {"cgroup_oom_kill": ev, "docker_oom_killed": None if ds is None else ds["oom_killed"]}
    seen = []
    if ev is not None and ev >= 1:
        seen.append("cgroup memory.events oom_kill=%d" % ev)
    if ds is not None and ds["oom_killed"]:
        seen.append("docker State.OOMKilled=true")
    if seen:
        return "FAIL", "; ".join(seen), v
    if ev is None or ds is None:
        missing = [n for n, x in (("cgroup memory.events", ev), ("docker state", ds)) if x is None]
        return "UNKNOWN", "not readable: " + ", ".join(missing), v
    return "PASS", "cgroup memory.events oom_kill=0, docker State.OOMKilled=false", v


def c07(s, a):
    total = kv_kb(s["meminfo"], "MemTotal")
    rss = kv_kb(s["proc_status"], "VmRSS")
    swp = kv_kb(s["proc_status"], "VmSwap")
    if total is None or rss is None or total == 0:
        return "UNKNOWN", "MemTotal or the container process VmRSS not readable", {}
    p = pct(rss, total)
    v = {"rss_kb": rss, "vmswap_kb": swp, "rss_pct_of_ram": p}
    text = "main process RSS %d kB = %.2f%% of RAM (swapped out: %s kB); warn >= %s, fail >= %s" % (
        rss, p, "unknown" if swp is None else swp, a.rss_warn_pct, a.rss_fail_pct)
    if p >= a.rss_fail_pct:
        return "FAIL", text, v
    if p >= a.rss_warn_pct:
        return "WARN", text, v
    return "PASS", text, v


def c08(s, a):
    ds = docker_state(s["docker_state.txt"])
    if ds is None:
        return "UNKNOWN", "docker state not readable", {}
    v = {"status": ds["status"], "started_at": ds["started_at"], "restart_count": ds["restart_count"]}
    if ds["status"] != "running":
        return "FAIL", "container status is '%s', not running" % ds["status"], v
    if ds["restart_count"] >= a.restart_warn:
        return "WARN", "RestartCount=%d (warn >= %d), StartedAt %s" % (ds["restart_count"], a.restart_warn, ds["started_at"]), v
    meta = load_json(s["meta.json"]) or {}
    now, start = meta.get("collected_epoch"), parse_ts(ds["started_at"])
    if not isinstance(now, (int, float)) or start is None:
        return "UNKNOWN", "running, RestartCount=%d, but uptime not computable (StartedAt or collection time missing)" % ds["restart_count"], v
    up_min = (now - start) / 60.0
    v["uptime_min"] = float("%.1f" % up_min)
    text = "running, RestartCount=%d, StartedAt %s, up %.1f min; warn if up < %s min" % (
        ds["restart_count"], ds["started_at"], up_min, a.min_uptime_min)
    if up_min < a.min_uptime_min:
        return "WARN", text, v
    return "PASS", text, v


def c09(s, a):
    j = load_json(s["server_state.json"])
    st = None if j is None else j.get("server_state")
    if not isinstance(st, str) or not st:
        return "UNKNOWN", "server_state not readable", {}
    v = {"server_state": st, "validated_age_s": j.get("validated_age"), "peers": j.get("peers")}
    text = "server_state=%s, validated ledger age %s s, peers %s" % (st, j.get("validated_age"), j.get("peers"))
    if st in STATES_OK:
        return "PASS", text, v
    if st in STATES_CATCHING_UP:
        return "WARN", text + " (catching up)", v
    return "FAIL", text, v


CHECK_FUNCS = {"C01": c01, "C02": c02, "C03": c03, "C04": c04, "C05": c05,
               "C06": c06, "C07": c07, "C08": c08, "C09": c09}
SNAPSHOT_FILES = ("meminfo", "pressure_memory", "vmstat", "docker_state.txt",
                  "cgroup_memory_events", "proc_status", "server_state.json", "meta.json")


def exit_code(statuses):
    if "FAIL" in statuses:
        return 2
    if "UNKNOWN" in statuses:
        return 3
    if "WARN" in statuses:
        return 1
    return 0


def inject_status(linked):
    if any(x in ("WARN", "FAIL") for x in linked):
        return "FIRED"
    if "UNKNOWN" in linked:
        return "UNKNOWN"
    return "NOT_FIRED"


def run_audit(d, a):
    s = {name: read(d, name) for name in SNAPSHOT_FILES}
    checks = []
    for cid, name in CHECKS:
        status, text, values = CHECK_FUNCS[cid](s, a)
        checks.append({"id": cid, "name": name, "status": status, "text": text, "values": values})
    by_id = {c["id"]: c["status"] for c in checks}
    injects = []
    for iid, title, linked in INJECTS:
        injects.append({"id": iid, "title": title, "checks": list(linked),
                        "status": inject_status([by_id[c] for c in linked])})
    meta = load_json(s["meta.json"]) or {}
    return {"tool": "oom_precheck", "tool_version": VERSION,
            "collected_utc": meta.get("collected_utc"), "checks": checks, "injects": injects,
            "rc": exit_code([c["status"] for c in checks])}


def render(res):
    out = ["oom_precheck %s  snapshot collected %s" % (res["tool_version"], res["collected_utc"])]
    for c in res["checks"]:
        out.append("[%-7s] %s %-17s %s" % (c["status"], c["id"], c["name"], c["text"]))
    out.append("Drill injects (FIRED = the signal is present in this snapshot):")
    for i in res["injects"]:
        out.append("  %s %-9s %s (checks %s)" % (i["id"], i["status"], i["title"], ",".join(i["checks"])))
    n = {k: sum(1 for c in res["checks"] if c["status"] == k) for k in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    out.append("SUMMARY: %d pass, %d warn, %d fail, %d unknown, exit=%d" % (n["PASS"], n["WARN"], n["FAIL"], n["UNKNOWN"], res["rc"]))
    return "\n".join(out) + "\n"


# ---------- collect (read-only) ----------

def collect(a):
    d = a.dir
    os.makedirs(d, exist_ok=True)
    if os.listdir(d):
        sys.exit("collect: %s is not empty" % d)
    errors = []

    def save(name, text):
        with open(os.path.join(d, name), "w") as f:
            f.write(text)

    def grab(label, name, func):
        print("read %s -> %s" % (label, name))
        try:
            save(name, func())
        except Exception as e:  # a failed source is recorded and its file left out (-> UNKNOWN)
            errors.append("%s: %s" % (name, str(e)[:200]))
            print("  not readable: %s" % str(e)[:200])

    def cat(path):
        with open(path) as f:
            return f.read()

    def lines(path, keys, sep):
        return "".join(l for l in cat(path).splitlines(True) if l.split(sep)[0].strip() in keys)

    grab("/proc/meminfo", "meminfo", lambda: cat("/proc/meminfo"))
    grab("/proc/pressure/memory", "pressure_memory", lambda: cat("/proc/pressure/memory"))
    grab("/proc/vmstat (lines %s)" % ",".join(VMSTAT_KEYS), "vmstat", lambda: lines("/proc/vmstat", VMSTAT_KEYS, " "))
    cmd = a.docker.split() + ["inspect", "-f", INSPECT_FMT, a.container]
    grab("$ " + " ".join(cmd), "docker_state.txt",
         lambda: subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30).stdout)
    ds = docker_state(read(d, "docker_state.txt"))
    pid = ds["pid"] if ds and ds["pid"].isdigit() and ds["pid"] != "0" else None
    if pid is None:
        errors.append("no container pid: proc_status and cgroup files skipped")
    else:
        grab("/proc/<pid>/status (lines %s)" % ",".join(STATUS_KEYS), "proc_status",
             lambda: lines("/proc/%s/status" % pid, STATUS_KEYS, ":"))
        try:
            rel = [l.split("::", 1)[1].strip() for l in cat("/proc/%s/cgroup" % pid).splitlines() if l.startswith("0::")][0]
            cg = "/sys/fs/cgroup" + rel
        except Exception as e:
            cg = None
            errors.append("cgroup path: %s" % str(e)[:200])
        if cg:
            for src, name in (("memory.events", "cgroup_memory_events"), ("memory.current", "cgroup_memory_current"),
                              ("memory.swap.current", "cgroup_memory_swap_current"), ("memory.max", "cgroup_memory_max")):
                grab("<container cgroup>/" + src, name, lambda src=src: cat(os.path.join(cg, src)))

    def rpc():
        req = urllib.request.Request(a.rpc_url, data=b'{"method":"server_info"}',
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            info = json.load(r)["result"]["info"]
        return json.dumps({"server_state": info.get("server_state"),
                           "validated_age": (info.get("validated_ledger") or {}).get("age"),
                           "peers": info.get("peers")}) + "\n"

    grab("POST %s server_info (state, validated age, peers only)" % a.rpc_url, "server_state.json", rpc)
    now = time.time()
    save("meta.json", json.dumps({"tool_version": VERSION, "collected_epoch": int(now),
                                  "collected_utc": datetime.fromtimestamp(int(now), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  "container": a.container, "errors": errors}, indent=1) + "\n")
    print("snapshot written to %s (%d source error(s))" % (d, len(errors)))
    return 0


# ---------- self-test ----------

def selftest(a, parser):
    fx = a.fixtures or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    with open(os.path.join(fx, "cases.json")) as f:
        cases = json.load(f)
    ok = 0
    crashed = False
    for case in cases:
        tmp = tempfile.mkdtemp(prefix="oomdrill-selftest-")
        try:
            d = os.path.join(tmp, "snap")
            shutil.copytree(os.path.join(fx, "clean"), d)
            for name, text in case.get("set", {}).items():
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            for name in case.get("delete", []):
                os.remove(os.path.join(d, name))
            try:
                res = run_audit(d, parser.parse_args(["audit", d] + case.get("args", [])))
                got = {"rc": res["rc"], "checks": {c["id"]: c["status"] for c in res["checks"]},
                       "injects": {i["id"]: i["status"] for i in res["injects"]}}
            except Exception as e:  # a crash is a reported case failure, never a traceback
                crashed = True
                print("CRASH %s: %s: %s" % (case["name"], type(e).__name__, e))
                continue
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        flat = "rc=%d checks=%s injects=%s" % (
            got["rc"], ",".join("%s:%s" % kv for kv in sorted(got["checks"].items())),
            ",".join("%s:%s" % kv for kv in sorted(got["injects"].items())))
        if got == case["expect"]:
            ok += 1
            print("PASS  %s  %s" % (case["name"], flat))
        else:
            exp = case["expect"]
            diff = ["rc %s!=%s" % (got["rc"], exp["rc"])] if got["rc"] != exp["rc"] else []
            for part in ("checks", "injects"):
                diff += ["%s got %s expected %s" % (k, got[part].get(k), exp[part].get(k))
                         for k in sorted(exp[part]) if got[part].get(k) != exp[part].get(k)]
            print("FAIL  %s  %s  [%s]" % (case["name"], flat, "; ".join(diff)))
    overall = "CRASH" if crashed else ("PASS" if ok == len(cases) else "FAIL")
    print("selftest: %d/%d cases passed overall=%s" % (ok, len(cases), overall))
    return 0 if overall == "PASS" else 1


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="read host facts into DIR (read-only)")
    c.add_argument("dir")
    c.add_argument("--container", default="postfiatd")
    c.add_argument("--docker", default="docker", help='docker command, e.g. "sudo docker"')
    c.add_argument("--rpc-url", default="http://127.0.0.1:5005")
    u = sub.add_parser("audit", help="judge a snapshot")
    u.add_argument("dir")
    u.add_argument("--json", help="also write the result as JSON to this file")
    u.add_argument("--mem-warn-pct", type=float, default=15.0, help="MemAvailable %% of RAM")
    u.add_argument("--mem-fail-pct", type=float, default=5.0)
    u.add_argument("--swap-warn-pct", type=float, default=50.0, help="swap used %%")
    u.add_argument("--swap-fail-pct", type=float, default=90.0)
    u.add_argument("--psi-some-warn", type=float, default=10.0, help="PSI memory some avg60")
    u.add_argument("--psi-some-fail", type=float, default=40.0)
    u.add_argument("--psi-full-warn", type=float, default=5.0, help="PSI memory full avg60")
    u.add_argument("--psi-full-fail", type=float, default=20.0)
    u.add_argument("--kernel-oom-fail", type=int, default=1, help="OOM kills since boot")
    u.add_argument("--rss-warn-pct", type=float, default=70.0, help="container RSS %% of RAM")
    u.add_argument("--rss-fail-pct", type=float, default=90.0)
    u.add_argument("--restart-warn", type=int, default=1, help="docker RestartCount")
    u.add_argument("--min-uptime-min", type=float, default=60.0, help="container younger than this = recent restart")
    t = sub.add_parser("selftest", help="run the saved fixture cases")
    t.add_argument("--fixtures")
    return p


def main():
    parser = build_parser()
    a = parser.parse_args()
    if a.cmd == "collect":
        return collect(a)
    if a.cmd == "selftest":
        return selftest(a, parser)
    res = run_audit(a.dir, a)
    sys.stdout.write(render(res))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1)
            f.write("\n")
    return res["rc"]


if __name__ == "__main__":
    sys.exit(main())
