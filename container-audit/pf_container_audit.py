#!/usr/bin/env python3
"""pf_container_audit.py - read-only runtime configuration audit of a Docker
container (built for postfiatd validators, works for any container).

Input : `docker inspect <container>` JSON, from a file or stdin ("-").
Output: JSON (default) or a text table; one row per check with
        PASS / WARN / FAIL and a reason.  Exit code 0 = all PASS,
        1 = at least one WARN, 2 = at least one FAIL, 3 = bad input.

Safety: the script never calls docker and never writes anything except its
own output.  Config.Env (and any other key named Env) is deleted from the
parsed data before any check runs, only a whitelisted subset of the inspect
data is ever echoed (--dump-sanitized), and every output string passes a
redactor for validator/node keys (n... base58), seeds (s... base58) and
long hex secrets.

Usage:
  sudo docker inspect postfiatd | sudo python3 pf_container_audit.py -
  python3 pf_container_audit.py inspect.json --log-size 123456 --format text
  python3 pf_container_audit.py inspect.json --dump-sanitized
"""
import argparse
import datetime
import json
import os
import re
import sys

TOOL = "pf_container_audit"
VERSION = "1.0.0"

# Ports a postfiatd/rippled-style node uses for admin RPC/WS/gRPC.  These
# must never be published on all host interfaces.  2559 (peer) is meant to
# be public.  Override with --admin-ports.
DEFAULT_ADMIN_PORTS = [5005, 6005, 6006, 50051]
PUBLIC_HOST_IPS = {"", "0.0.0.0", "::"}
DANGEROUS_CAPS = {"ALL", "SYS_ADMIN", "NET_ADMIN", "SYS_PTRACE", "SYS_MODULE",
                  "DAC_READ_SEARCH", "SYS_RAWIO"}
MIN_CPUS = 2.0           # a validator capped below this will miss consensus
MAX_RESTARTS_WARN = 0    # any restart is worth a look
MAX_RESTARTS_FAIL = 5    # crash loop territory

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
REDACT_PATTERNS = [
    (re.compile(r"\bn[%s]{40,60}\b" % B58), "n<redacted-key>"),
    (re.compile(r"\bs[%s]{25,35}\b" % B58), "s<redacted-seed>"),
]
HEX_SECRET = re.compile(r"\b(?:ED)?[0-9A-F]{64,66}\b")  # upper-case hex = key material


def redact(s):
    """Redact key-like substrings.  Docker IDs are lower-case hex and are
    kept (they are not secrets and are needed for cross-checks)."""
    if not isinstance(s, str):
        return s
    s = REDACT_PATTERNS[0][0].sub(REDACT_PATTERNS[0][1], s)
    s = REDACT_PATTERNS[1][0].sub(REDACT_PATTERNS[1][1], s)
    s = HEX_SECRET.sub("<redacted-hex>", s)
    return s


def redact_tree(x):
    if isinstance(x, dict):
        return {k: redact_tree(v) for k, v in x.items()}
    if isinstance(x, list):
        return [redact_tree(v) for v in x]
    return redact(x)


def drop_env(x):
    """Remove every key named Env (case-insensitive) anywhere in the tree."""
    if isinstance(x, dict):
        return {k: drop_env(v) for k, v in x.items() if k.lower() != "env"}
    if isinstance(x, list):
        return [drop_env(v) for v in x]
    return x


def parse_size(s):
    """Docker log-opt sizes: 100m, 10k, 1g, plain bytes."""
    if s is None:
        return None
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmMgG]?)[bB]?\s*", str(s))
    if not m:
        return None
    mult = {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[m.group(2).lower()]
    return int(float(m.group(1)) * mult)


def fmt_bytes(n):
    if n is None:
        return "unknown"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def row(cid, status, value, reason):
    return {"check": cid, "status": status, "value": value, "reason": reason}


# ---------------------------------------------------------------- checks
def check_restart_policy(c, ctx):
    rp = (c.get("HostConfig") or {}).get("RestartPolicy") or {}
    name = rp.get("Name") or "no"
    if name in ("unless-stopped", "always"):
        return row("restart_policy", "PASS", name, "container comes back after a crash or host reboot")
    if name == "on-failure":
        return row("restart_policy", "WARN", "%s:%s" % (name, rp.get("MaximumRetryCount")),
                   "restarts on crash but not after a host reboot / daemon restart")
    return row("restart_policy", "FAIL", name, "container stays down after a crash or reboot")


def check_log_driver(c, ctx):
    lc = (c.get("HostConfig") or {}).get("LogConfig") or {}
    drv = lc.get("Type") or "json-file"
    cfg = lc.get("Config") or {}
    if drv in ("json-file", "local"):
        ms, mf = cfg.get("max-size"), cfg.get("max-file")
        if drv == "local" and not ms:
            return row("log_rotation", "PASS", "local (default 20m x 5)", "local driver rotates by default")
        if not ms:
            return row("log_rotation", "FAIL", "%s, no max-size" % drv,
                       "json log grows without bound and can fill the disk")
        budget = parse_size(ms) * int(mf or 1) if parse_size(ms) else None
        ctx["log_max_size"] = parse_size(ms)
        if budget is None:
            return row("log_rotation", "WARN", "%s max-size=%s" % (drv, ms), "cannot parse max-size")
        st = "PASS" if budget <= 2 * 1024 ** 3 else "WARN"
        return row("log_rotation", st, "%s max-size=%s max-file=%s (budget %s)" % (drv, ms, mf or 1, fmt_bytes(budget)),
                   "rotation set" + ("" if st == "PASS" else "; total budget above 2 GiB, check disk headroom"))
    if drv == "none":
        return row("log_rotation", "WARN", drv, "no container logs kept: incident triage has nothing to read")
    return row("log_rotation", "PASS", drv, "logs go to %s; rotation handled outside Docker" % drv)


def check_log_size(c, ctx):
    size = ctx.get("log_size")
    path = c.get("LogPath") or ""
    if size is None and path:
        try:
            size = os.stat(path).st_size
        except OSError as e:
            return row("json_log_size", "WARN", "unknown",
                       "cannot stat LogPath (%s); run as root or pass --log-size" % e.__class__.__name__)
    if size is None:
        return row("json_log_size", "WARN", "unknown", "no LogPath (non-file log driver?) and no --log-size")
    ms = ctx.get("log_max_size")
    if ms and size > ms * 1.1:
        return row("json_log_size", "FAIL", size,
                   "current file %s is above max-size %s: rotation is not working" % (fmt_bytes(size), fmt_bytes(ms)))
    if not ms and size > 1024 ** 3:
        return row("json_log_size", "FAIL", size, "current file %s with no rotation limit" % fmt_bytes(size))
    return row("json_log_size", "PASS", size, "current file %s%s" % (
        fmt_bytes(size), (" of %s max-size" % fmt_bytes(ms)) if ms else ""))


def check_memory(c, ctx):
    hc = c.get("HostConfig") or {}
    mem = hc.get("Memory") or 0
    if mem == 0:
        return row("memory_limit", "WARN", 0,
                   "no memory limit: a leak can push the whole host into swap/OOM (a limit set too low gets the validator OOM-killed instead; size it from observed peak)")
    if mem < 4 * 1024 ** 3:
        return row("memory_limit", "WARN", mem, "limit %s is below 4 GiB; postfiatd may be OOM-killed under load" % fmt_bytes(mem))
    return row("memory_limit", "PASS", mem, "limit %s" % fmt_bytes(mem))


def check_cpu(c, ctx):
    hc = c.get("HostConfig") or {}
    nano = hc.get("NanoCpus") or 0
    quota, period = hc.get("CpuQuota") or 0, hc.get("CpuPeriod") or 100000
    cpus = nano / 1e9 if nano else (quota / period if quota > 0 else 0)
    if cpus == 0:
        return row("cpu_limit", "PASS", 0, "no CPU cap (normal for a dedicated validator host)")
    if cpus < MIN_CPUS:
        return row("cpu_limit", "WARN", cpus, "capped at %.2f CPUs, below %.0f: consensus rounds may be missed under load" % (cpus, MIN_CPUS))
    return row("cpu_limit", "PASS", cpus, "capped at %.2f CPUs" % cpus)


def check_healthcheck(c, ctx):
    hcfg = (c.get("Config") or {}).get("Healthcheck")
    test = (hcfg or {}).get("Test") or []
    if not test or test[0] == "NONE":
        return row("healthcheck", "WARN", "none",
                   "Docker reports 'running' even if postfiatd is stuck; rely on an external check or add one")
    status = ((c.get("State") or {}).get("Health") or {}).get("Status", "unknown")
    if status == "unhealthy":
        return row("healthcheck", "FAIL", status, "health check is failing")
    return row("healthcheck", "PASS", status, "health check defined: %s" % redact(" ".join(test[1:])[:80]))


def check_privileged(c, ctx):
    p = bool((c.get("HostConfig") or {}).get("Privileged"))
    if p:
        return row("privileged", "FAIL", True, "privileged container = root on the host if postfiatd is compromised")
    return row("privileged", "PASS", False, "not privileged")


def check_caps(c, ctx):
    caps = (c.get("HostConfig") or {}).get("CapAdd") or []
    caps = [x.upper().replace("CAP_", "") for x in caps]
    bad = sorted(set(caps) & DANGEROUS_CAPS)
    if bad:
        return row("cap_add", "FAIL", caps, "dangerous capabilities added: %s" % ", ".join(bad))
    if caps:
        return row("cap_add", "WARN", caps, "extra capabilities added; postfiatd needs none")
    return row("cap_add", "PASS", [], "no added capabilities")


def check_network_mode(c, ctx):
    nm = (c.get("HostConfig") or {}).get("NetworkMode") or "default"
    if nm == "host":
        return row("network_mode", "WARN", nm,
                   "host networking: port publishing rules do not apply; admin ports are only as private as postfiatd.cfg ip= settings")
    if nm == "none":
        return row("network_mode", "FAIL", nm, "no network: the validator cannot reach peers")
    return row("network_mode", "PASS", nm, "isolated container network; exposure controlled by published ports")


def check_ports(c, ctx):
    pb = (c.get("HostConfig") or {}).get("PortBindings") or {}
    admin = set(ctx["admin_ports"])
    public_admin, summary = [], []
    for key, binds in sorted(pb.items()):
        port = int(key.split("/")[0])
        for b in binds or []:
            hip = b.get("HostIp") or ""
            summary.append("%s->%s:%s" % (key, hip or "0.0.0.0", b.get("HostPort")))
            if port in admin and hip in PUBLIC_HOST_IPS:
                public_admin.append(key)
    if public_admin:
        return row("admin_ports", "FAIL", summary,
                   "admin port(s) %s published on all interfaces: anyone can reach admin RPC" % ", ".join(sorted(set(public_admin))))
    if (c.get("HostConfig") or {}).get("PublishAllPorts"):
        return row("admin_ports", "FAIL", summary, "PublishAllPorts (-P) publishes every exposed port on all interfaces")
    return row("admin_ports", "PASS", summary, "admin ports %s are loopback-only or unpublished" % sorted(admin))


def check_mounts(c, ctx):
    mounts = c.get("Mounts") or []
    out, worst = [], "PASS"
    order = {"PASS": 0, "WARN": 1, "FAIL": 2}
    for m in mounts:
        dst, rw = m.get("Destination", ""), bool(m.get("RW"))
        src = m.get("Name") if m.get("Type") == "volume" else m.get("Source", "")
        st, why = "PASS", ""
        if src and "docker.sock" in str(src) or dst.endswith("docker.sock"):
            st, why = "FAIL", "docker socket mounted: container controls the Docker daemon"
        elif dst.endswith(".cfg") and rw:
            st, why = "WARN", "config file is writable from inside the container"
        elif m.get("Type") == "volume" and re.fullmatch(r"[0-9a-f]{64}", m.get("Name") or ""):
            st, why = "WARN", "anonymous volume: not named in compose, easy to lose with `rm -v`/`down -v` and to miss in backups"
        elif m.get("Type") == "bind" and m.get("Source") in ("/", "/etc", "/root", "/var/run"):
            st, why = "FAIL", "host system directory bind-mounted"
        out.append({"type": m.get("Type"), "src": redact(str(src)), "dst": dst,
                    "rw": rw, "status": st, "note": why})
        if order[st] > order[worst]:
            worst = st
    notes = [o["dst"] + ": " + o["note"] for o in out if o["note"]]
    return row("mounts", worst, out, "; ".join(notes) if notes else "mount modes as expected")


def check_image_pin(c, ctx):
    ref = (c.get("Config") or {}).get("Image") or ""
    img_id = (c.get("Image") or "")[:19]
    if "@sha256:" in ref:
        return row("image_pin", "PASS", ref, "pinned by digest")
    tag = ref.rsplit(":", 1)[1] if ":" in ref.split("/")[-1] else "latest"
    if tag == "latest" or tag.endswith("-latest") or tag in ("main", "master", "edge"):
        return row("image_pin", "WARN", "%s (running %s)" % (ref, img_id),
                   "moving tag '%s': a pull + recreate can silently change the version; record the digest" % tag)
    return row("image_pin", "PASS", "%s (running %s)" % (ref, img_id), "fixed version tag (not digest-pinned)")


def check_restart_count(c, ctx):
    n = c.get("RestartCount") or 0
    if n > MAX_RESTARTS_FAIL:
        return row("restart_count", "FAIL", n, "%d restarts since create: crash loop" % n)
    if n > MAX_RESTARTS_WARN:
        return row("restart_count", "WARN", n, "%d restart(s) since create: check logs for the cause" % n)
    return row("restart_count", "PASS", 0, "no restarts since the container was created")


def check_oom(c, ctx):
    oom = bool((c.get("State") or {}).get("OOMKilled"))
    if oom:
        return row("oom_killed", "FAIL", True, "last exit was an OOM kill")
    return row("oom_killed", "PASS", False, "not OOM-killed")


def check_state(c, ctx):
    st = c.get("State") or {}
    s = st.get("Status") or ("running" if st.get("Running") else "unknown")
    if s != "running":
        return row("state", "FAIL", s, "container is not running")
    return row("state", "PASS", s, "running since %s" % st.get("StartedAt", "?"))


CHECKS = [check_state, check_restart_policy, check_log_driver, check_log_size,
          check_memory, check_cpu, check_healthcheck, check_privileged, check_caps,
          check_network_mode, check_ports, check_mounts, check_image_pin,
          check_restart_count, check_oom]

WHITELIST = {
    "Id": None, "Name": None, "Created": None, "Image": None, "LogPath": None,
    "RestartCount": None, "Mounts": None,
    "State": ["Status", "Running", "OOMKilled", "StartedAt", "Health"],
    "Config": ["Image", "Healthcheck", "ExposedPorts"],
    "HostConfig": ["RestartPolicy", "LogConfig", "Memory", "NanoCpus", "CpuQuota",
                   "CpuPeriod", "Privileged", "CapAdd", "NetworkMode",
                   "PortBindings", "PublishAllPorts", "ReadonlyRootfs"],
}


def sanitize(c):
    out = {}
    for k, sub in WHITELIST.items():
        if k not in c:
            continue
        if sub is None:
            out[k] = c[k]
        else:
            out[k] = {s: (c[k] or {}).get(s) for s in sub if s in (c[k] or {})}
    return redact_tree(drop_env(out))


def audit(c, admin_ports, log_size=None):
    c = drop_env(c)
    ctx = {"admin_ports": admin_ports, "log_size": log_size}
    rows = []
    for fn in CHECKS:
        try:
            rows.append(fn(c, ctx))
        except Exception as e:  # a malformed field must not hide the other rows
            rows.append(row(fn.__name__.replace("check_", ""), "WARN", None, "check error: %s" % e))
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("PASS", "WARN", "FAIL")}
    return redact_tree({
        "tool": TOOL, "tool_version": VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "container": (c.get("Name") or "").lstrip("/"),
        "container_id": (c.get("Id") or "")[:12],
        "admin_ports": admin_ports,
        "summary": counts,
        "overall": "FAIL" if counts["FAIL"] else ("WARN" if counts["WARN"] else "PASS"),
        "checks": rows,
    })


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("input", help="docker inspect JSON file, or - for stdin")
    ap.add_argument("--admin-ports", default=",".join(map(str, DEFAULT_ADMIN_PORTS)))
    ap.add_argument("--log-size", type=int, help="bytes of the json log (if LogPath is not readable)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    ap.add_argument("--dump-sanitized", action="store_true",
                    help="print the whitelisted, Env-free, redacted inspect subset and exit")
    a = ap.parse_args(argv)
    try:
        raw = sys.stdin.read() if a.input == "-" else open(a.input).read()
        data = json.loads(raw)
    except (OSError, ValueError) as e:
        print("input error: %s" % e, file=sys.stderr)
        return 3
    del raw
    if isinstance(data, list):
        if len(data) != 1:
            print("input error: expected exactly one container, got %d" % len(data), file=sys.stderr)
            return 3
        data = data[0]
    data = drop_env(data)
    if a.dump_sanitized:
        print(json.dumps(sanitize(data), indent=1, sort_keys=True))
        return 0
    ports = [int(p) for p in a.admin_ports.split(",") if p.strip()]
    res = audit(data, ports, a.log_size)
    if a.format == "json":
        print(json.dumps(res, indent=1))
    else:
        print("%s %s  container=%s  overall=%s  %s" % (TOOL, VERSION, res["container"], res["overall"], res["summary"]))
        for r in res["checks"]:
            v = r["value"] if not isinstance(r["value"], (list, dict)) else "(%d items)" % len(r["value"])
            print("%-5s %-15s %-45s %s" % (r["status"], r["check"], str(v)[:45], r["reason"]))
    return {"PASS": 0, "WARN": 1, "FAIL": 2}[res["overall"]]


if __name__ == "__main__":
    sys.exit(main())
