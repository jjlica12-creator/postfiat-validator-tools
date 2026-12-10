#!/usr/bin/env python3
"""validator_dr_inventory.py - read-only disaster-recovery inventory for a
Dockerized postfiatd (Post Fiat) validator.

Lists what an operator must back up or recreate to rebuild the validator on a
new host: container, image and version, run/Compose parameters, config paths,
data and log paths with sizes, ports, systemd units/timers, cron entries and
monitoring scripts.

Rules the code enforces:
  * Read-only. It only runs `docker inspect`, `docker version`, optional
    `docker exec <c> curl localhost:<port> server_info` (build_version and
    server_state only), `systemctl is-enabled/is-active/show`, `crontab -l`
    (line count + hash only) and `ss -ltnH`. It never starts, stops or
    changes anything.
  * Secret files (matched by name: *.cfg, .env, *token*, *key*, *seed*,
    *secret*, *wallet*, *.pem, ... plus any --secret-path) are recorded with
    presence, size, mode, owner and mtime only. They are never opened, so no
    hash and no content can leak.
  * Non-secret files get SHA-256 (up to --max-hash-bytes). Data directories
    get only total size and file count.
  * Environment variables: names only. Hostname: not recorded. Validator
    public keys: not requested (server_info is reduced to two fields).
  * The finished JSON is scanned for key-like strings and token markers;
    the run fails (exit 3) instead of writing output if anything matches.

Python 3.8+ standard library only. Run as root (needs docker + root-owned
paths). Usage:
  sudo python3 validator_dr_inventory.py --out inventory.json
  python3 validator_dr_inventory.py --self-test
"""
import argparse
import datetime
import fnmatch
import grp
import hashlib
import json
import os
import platform
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile

VERSION = "1.0.0"

DEFAULT_SECRET_GLOBS = [
    "*.cfg", "*.cfg.*", ".env", "*.env", "*token*", "*key*", "*seed*",
    "*secret*", "*wallet*", "*.pem", "*.p12", "id_*", "*credential*",
    "*password*", "*.kdbx",
]
DEFAULT_NON_SECRET_NAMES = ["validators.txt", "docker-compose.yml",
                            "docker-compose.yaml", "compose.yml", "compose.yaml"]
KEY_PATTERNS = [
    # base58 node/validator public keys and account seeds (n..., s...)
    re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{50,}\b"),
    re.compile(r"\bs[1-9A-HJ-NP-Za-km-z]{28,}\b"),
    re.compile(r"\[validator_token\]"),
    re.compile(r"\bbot[0-9]{6,}:[A-Za-z0-9_-]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, timeout=30):
    """Run a read-only command; return (rc, stdout, stderr)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr.strip()
    except FileNotFoundError:
        return 127, "", "not found: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


class Classifier:
    def __init__(self, secret_globs, secret_paths, non_secret_names):
        self.globs = secret_globs
        self.paths = [os.path.abspath(p) for p in secret_paths]
        self.non_secret = set(non_secret_names)

    def is_secret(self, path):
        ap = os.path.abspath(path)
        for p in self.paths:
            if ap == p or ap.startswith(p.rstrip("/") + "/"):
                return True
        name = os.path.basename(ap)
        if name in self.non_secret:
            return False
        low = name.lower()
        return any(fnmatch.fnmatch(low, g) for g in self.globs)


def owner_of(st):
    try:
        u = pwd.getpwuid(st.st_uid).pw_name
    except KeyError:
        u = str(st.st_uid)
    try:
        g = grp.getgrgid(st.st_gid).gr_name
    except KeyError:
        g = str(st.st_gid)
    return "%s:%s" % (u, g)


def sha256_file(path, limit):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            n += len(b)
            if n > limit:
                return None
            h.update(b)
    return h.hexdigest()


def describe_file(path, cls, role, max_hash):
    """Metadata for one path. Secret files are never opened."""
    rec = {"path": path, "role": role}
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        rec.update(present=False)
        return rec
    except PermissionError:
        rec.update(present="unknown", error="permission denied")
        return rec
    rec.update(
        present=True,
        type="dir" if stat.S_ISDIR(st.st_mode) else
             "symlink" if stat.S_ISLNK(st.st_mode) else "file",
        mode=oct(stat.S_IMODE(st.st_mode)),
        owner=owner_of(st),
        size_bytes=st.st_size,
        mtime=datetime.datetime.fromtimestamp(
            st.st_mtime, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    if rec["type"] != "file":
        return rec
    secret = cls.is_secret(path)
    rec["secret"] = secret
    if secret:
        rec["sha256"] = None
        rec["note"] = "secret by name: presence/permissions only, never opened"
        if stat.S_IMODE(st.st_mode) & 0o007:
            rec["warning"] = "secret file readable by other users"
        elif stat.S_IMODE(st.st_mode) & 0o070:
            rec["group_readable"] = rec["owner"].split(":", 1)[1]
    else:
        try:
            rec["sha256"] = sha256_file(path, max_hash)
            if rec["sha256"] is None:
                rec["note"] = "larger than --max-hash-bytes, not hashed"
        except PermissionError:
            rec["sha256"] = None
            rec["error"] = "permission denied"
    return rec


def dir_usage(path):
    total, files, errors = 0, 0, 0
    for root, dirs, names in os.walk(path, onerror=lambda e: None):
        for n in names:
            try:
                st = os.lstat(os.path.join(root, n))
                total += st.st_size
                files += 1
            except OSError:
                errors += 1
    return {"total_bytes": total, "file_count": files, "stat_errors": errors}


def describe_dir(path, cls, role, max_hash, list_files=True, max_files=50):
    rec = describe_file(path, cls, role, max_hash)
    if rec.get("type") != "dir":
        return rec
    rec["usage"] = dir_usage(path)
    if list_files:
        entries = []
        try:
            names = sorted(os.listdir(path))
        except PermissionError:
            rec["error"] = "permission denied"
            return rec
        for n in names[:max_files]:
            p = os.path.join(path, n)
            if os.path.isfile(p) and not os.path.islink(p):
                entries.append(describe_file(p, cls, role, max_hash))
        rec["files"] = entries
        if len(names) > max_files:
            rec["files_truncated"] = len(names) - max_files
    return rec


def docker_inspect(docker, ref, kind="container"):
    rc, out, err = run([docker, kind, "inspect", ref])
    if rc != 0:
        return None, err
    try:
        return json.loads(out)[0], None
    except (ValueError, IndexError) as e:
        return None, str(e)


def container_section(a, cls):
    c, err = docker_inspect(a.docker, a.container)
    if c is None:
        return {"name": a.container, "found": False, "error": err}, None
    cfg, hc, st = c.get("Config", {}), c.get("HostConfig", {}), c.get("State", {})
    labels = cfg.get("Labels") or {}
    img, ierr = docker_inspect(a.docker, c.get("Image", ""), "image")
    sec = {
        "name": c.get("Name", "").lstrip("/"),
        "found": True,
        "id_short": c.get("Id", "")[:12],
        "image_ref": cfg.get("Image"),
        "image_id": c.get("Image"),
        "image_repo_digests": (img or {}).get("RepoDigests", []),
        "image_created": (img or {}).get("Created"),
        "entrypoint": cfg.get("Entrypoint"),
        "cmd": cfg.get("Cmd"),
        "user": cfg.get("User"),
        "env_var_names": sorted(e.split("=", 1)[0] for e in (cfg.get("Env") or [])),
        "restart_policy": (hc.get("RestartPolicy") or {}).get("Name"),
        "network_mode": hc.get("NetworkMode"),
        "port_bindings": hc.get("PortBindings"),
        "log_config": hc.get("LogConfig"),
        "resource_limits": {k: hc.get(k) for k in
                            ("Memory", "NanoCpus", "CpuShares", "PidsLimit")},
        "state": {"status": st.get("Status"), "started_at": st.get("StartedAt"),
                  "restart_count": c.get("RestartCount")},
        "compose": {k.split("com.docker.compose.", 1)[1]: v for k, v in labels.items()
                    if k.startswith("com.docker.compose.")},
        "mounts": [],
        "docker_log": None,
    }
    for m in c.get("Mounts", []):
        src = m.get("Source", "")
        mrec = {"type": m.get("Type"), "name": m.get("Name"), "source": src,
                "destination": m.get("Destination"), "rw": m.get("RW")}
        dest = m.get("Destination", "")
        if "/db" in dest or "/lib/" in dest:
            role = "data"
        elif "/log" in dest:
            role = "log"
        else:
            role = "config"
        mrec["role"] = role
        if os.path.isdir(src):
            mrec["detail"] = describe_dir(src, cls, role, a.max_hash_bytes,
                                          list_files=(role == "config"))
        else:
            mrec["detail"] = describe_file(src, cls, role, a.max_hash_bytes)
        sec["mounts"].append(mrec)
    lp = c.get("LogPath")
    if lp:
        d = describe_file(lp, cls, "log", 0)
        d.pop("sha256", None)
        d.pop("note", None)
        sec["docker_log"] = d
    # version via admin RPC inside the container: keep only 2 fields
    if a.rpc_port:
        rc, out, e2 = run([a.docker, "exec", a.container, "curl", "-s", "-m", "10",
                           "localhost:%d" % a.rpc_port, "-d",
                           '{"method":"server_info"}'])
        try:
            info = json.loads(out)["result"]["info"]
            sec["server_info"] = {"build_version": info.get("build_version"),
                                  "server_state": info.get("server_state")}
        except (ValueError, KeyError, TypeError):
            sec["server_info"] = {"error": e2 or "unparsable"}
    return sec, c


def compose_section(c, cls, a):
    if c is None:
        return {}
    labels = (c.get("Config") or {}).get("Labels") or {}
    files = labels.get("com.docker.compose.project.config_files", "")
    wd = labels.get("com.docker.compose.project.working_dir")
    out = {"working_dir": wd, "files": []}
    for f in [x for x in files.split(",") if x]:
        out["files"].append(describe_file(f, cls, "compose", a.max_hash_bytes))
    if wd and os.path.isdir(wd):
        out["working_dir_detail"] = describe_dir(wd, cls, "config", a.max_hash_bytes)
    return out


def systemd_section(a, cls):
    units = []
    for d in a.unit_dirs:
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if not any(fnmatch.fnmatch(n, g) for g in a.unit_globs):
                continue
            p = os.path.join(d, n)
            if not os.path.isfile(p):
                continue
            rec = describe_file(p, cls, "systemd", a.max_hash_bytes)
            _, en, _ = run(["systemctl", "is-enabled", n])
            _, ac, _ = run(["systemctl", "is-active", n])
            rec.update(unit=n, enabled=en.strip(), active=ac.strip())
            refs = {"exec": [], "environment_files": []}
            if not rec.get("secret"):
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        for line in f:
                            line = line.strip()
                            if line.startswith(("ExecStart=", "ExecStartPre=", "ExecStop=")):
                                tok = line.split("=", 1)[1].lstrip("-@+!:").split()
                                if tok:
                                    refs["exec"].append(tok[0])
                            elif line.startswith("EnvironmentFile="):
                                refs["environment_files"].append(
                                    line.split("=", 1)[1].lstrip("-"))
                            elif line.startswith("OnCalendar="):
                                rec["on_calendar"] = line.split("=", 1)[1]
                except OSError as e:
                    rec["error"] = str(e)
            rec["references"] = refs
            rec["environment_files_detail"] = [
                describe_file(e, Classifier(cls.globs, cls.paths + [e], []),
                              "secret", 0) for e in refs["environment_files"]]
            units.append(rec)
    return units


def cron_section(a, cls):
    out = {"root_crontab": None, "cron_d": []}
    rc, txt, err = run(["crontab", "-l"])
    if rc == 0:
        lines = [l for l in txt.splitlines() if l.strip() and not l.lstrip().startswith("#")]
        out["root_crontab"] = {"present": True, "active_lines": len(lines),
                               "sha256": hashlib.sha256(txt.encode()).hexdigest()}
    else:
        out["root_crontab"] = {"present": False, "detail": err[:80]}
    if os.path.isdir("/etc/cron.d"):
        for n in sorted(os.listdir("/etc/cron.d")):
            out["cron_d"].append(describe_file(os.path.join("/etc/cron.d", n), cls,
                                               "cron", a.max_hash_bytes))
    return out


def scripts_section(a, cls):
    out = []
    for d in a.script_dirs:
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if any(fnmatch.fnmatch(n, g) for g in a.script_globs):
                p = os.path.join(d, n)
                if os.path.isfile(p):
                    out.append(describe_file(p, cls, "monitoring-script", a.max_hash_bytes))
    return out


def ports_section(c):
    rc, out, err = run(["ss", "-ltnH"])
    listening = []
    if rc == 0:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                listening.append(parts[3])
    wanted = set()
    for cport, binds in ((c or {}).get("HostConfig", {}).get("PortBindings") or {}).items():
        for b in binds or []:
            wanted.add((b.get("HostIp") or "0.0.0.0", b.get("HostPort")))
    rows = []
    for ip, port in sorted(wanted, key=lambda x: int(x[1])):
        hits = [l for l in listening if l.rsplit(":", 1)[-1] == port]
        rows.append({"host_ip": ip, "host_port": port,
                     "exposure": "loopback" if ip.startswith("127.") else "public",
                     "listening": bool(hits), "listen_addrs": sorted(set(hits))})
    return {"bindings": rows, "ss_rc": rc}


def host_section(a):
    osr = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip().split("=", 1)
                    osr[k] = v.strip('"')
    except OSError:
        pass
    mem = None
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem = int(line.split()[1]) * 1024
    except OSError:
        pass
    du = shutil.disk_usage("/")
    rc, dv, _ = run([a.docker, "version", "--format", "{{.Server.Version}}"])
    rc2, cv, _ = run([a.docker, "compose", "version", "--short"])
    return {
        "hostname": "not recorded",
        "os": osr.get("PRETTY_NAME"),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "cpu_count": os.cpu_count(),
        "mem_total_bytes": mem,
        "root_fs": {"total_bytes": du.total, "free_bytes": du.free},
        "docker_server_version": dv.strip() if rc == 0 else None,
        "docker_compose_version": cv.strip() if rc2 == 0 else None,
        "python": platform.python_version(),
    }


def secret_paths_section(a, cls):
    out = []
    for p in a.secret_path:
        if os.path.isdir(p):
            rec = describe_file(p, cls, "secret", 0)
            try:
                rec["files"] = [describe_file(os.path.join(p, n), cls, "secret", 0)
                                for n in sorted(os.listdir(p))]
            except PermissionError:
                rec["error"] = "permission denied"
            out.append(rec)
        else:
            out.append(describe_file(p, cls, "secret", 0))
    return out


def build_plan(inv):
    """Turn the inventory into an ordered back-up / recreate list."""
    plan = []

    def add(item, path, action, why):
        plan.append({"item": item, "path": path, "action": action, "why": why})

    cs = inv.get("container", {})
    add("image", cs.get("image_ref"), "recreate: docker pull by digest",
        "pin %s" % ((cs.get("image_repo_digests") or ["(no digest)"])[0]))
    for f in inv.get("compose", {}).get("files", []):
        add("compose file", f["path"], "back up (non-secret)", "defines run parameters")
    for m in cs.get("mounts", []):
        d = m.get("detail", {})
        if m["role"] == "data":
            add("ledger database", m["source"], "recreate: resync from network",
                "%d bytes; node re-syncs, no backup needed" %
                d.get("usage", {}).get("total_bytes", 0))
        elif m["role"] == "log":
            add("logs", m["source"], "optional: archive for forensics", "not needed to run")
        else:
            secret = d.get("secret") or any(x.get("secret") for x in d.get("files", []))
            add("config mount %s" % m.get("destination"), m["source"],
                "back up ENCRYPTED, offline" if secret else "back up (non-secret)",
                "contains secret-classified file(s)" if secret else "config")
    for u in inv.get("systemd", []):
        add("systemd unit", u["path"], "back up (non-secret)",
            "enabled=%s" % u.get("enabled"))
        for e in u.get("environment_files_detail", []):
            add("unit EnvironmentFile", e["path"], "back up ENCRYPTED, offline",
                "secret: referenced by %s" % u["unit"])
    for s in inv.get("monitoring_scripts", []):
        add("script", s["path"], "back up (non-secret)", "monitoring/ops tooling")
    for s in inv.get("secret_paths", []):
        add("secret path", s["path"], "back up ENCRYPTED, offline",
            "presence only recorded")
    seen, uniq = set(), []
    for p in plan:
        k = (p["path"], p["action"])
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def leak_scan(text):
    hits = []
    for rx in KEY_PATTERNS:
        for m in rx.finditer(text):
            hits.append(rx.pattern[:30] + " -> " + m.group(0)[:6] + "...")
    return hits


def inventory(a):
    cls = Classifier(a.secret_glob, a.secret_path, a.non_secret_name)
    inv = {"tool": "validator_dr_inventory.py", "version": VERSION,
           "generated_at": now_utc(), "read_only": True}
    inv["host"] = host_section(a)
    inv["container"], raw = container_section(a, cls)
    inv["compose"] = compose_section(raw, cls, a)
    inv["ports"] = ports_section(raw)
    inv["systemd"] = systemd_section(a, cls)
    inv["cron"] = cron_section(a, cls)
    inv["monitoring_scripts"] = scripts_section(a, cls)
    inv["secret_paths"] = secret_paths_section(a, cls)
    inv["backup_plan"] = build_plan(inv)
    files = []

    def walk(o):
        if isinstance(o, dict):
            if "secret" in o and "path" in o:
                files.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(inv)
    byp = {}
    for f in files:
        byp.setdefault(f["path"], f)
    files = list(byp.values())
    inv["summary"] = {
        "unique_files_recorded": len(files),
        "systemd_units": len(inv["systemd"]),
        "monitoring_scripts": len(inv["monitoring_scripts"]),
        "group_readable_secrets": [f["path"] + " (group " + f["group_readable"] + ")"
                                   for f in files if f.get("group_readable")],
        "secret_files": sum(1 for f in files if f.get("secret")),
        "secret_files_hashed": sum(1 for f in files if f.get("secret") and f.get("sha256")),
        "non_secret_hashed": sum(1 for f in files if not f.get("secret") and f.get("sha256")),
        "warnings": [f["path"] + ": " + f["warning"] for f in files if f.get("warning")],
        "plan_items": len(inv["backup_plan"]),
    }
    return inv


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--container", default="postfiatd")
    p.add_argument("--docker", default="docker")
    p.add_argument("--rpc-port", type=int, default=5005,
                   help="admin RPC port inside the container (0 = skip)")
    p.add_argument("--unit-dirs", nargs="*", default=["/etc/systemd/system"])
    p.add_argument("--unit-globs", nargs="*", default=["postfiat*"])
    p.add_argument("--script-dirs", nargs="*", default=["/usr/local/bin"])
    p.add_argument("--script-globs", nargs="*",
                   default=["postfiat*", "validator_*", "*postfiat*"])
    p.add_argument("--secret-path", nargs="*", default=["/etc/postfiat"],
                   help="extra paths that are always secret (presence only)")
    p.add_argument("--secret-glob", nargs="*", default=DEFAULT_SECRET_GLOBS)
    p.add_argument("--non-secret-name", nargs="*", default=DEFAULT_NON_SECRET_NAMES)
    p.add_argument("--max-hash-bytes", type=int, default=5 * 1024 * 1024)
    p.add_argument("--out", default="-")
    p.add_argument("--self-test", action="store_true")
    return p.parse_args(argv)


def self_test():
    """Negative controls without docker: a canary secret must never leak."""
    ok = True
    canary = "CANARY_" + hashlib.sha256(os.urandom(16)).hexdigest()[:16]
    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "node.cfg")
        with open(sp, "w") as f:
            f.write("[validator_token]\n%s\n" % canary)
        os.chmod(sp, 0o644)
        np_ = os.path.join(td, "validators.txt")
        with open(np_, "w") as f:
            f.write("public list\n")
        envp = os.path.join(td, "alert.env")
        with open(envp, "w") as f:
            f.write("TOKEN=%s\n" % canary)
        os.chmod(envp, 0o640)
        cls = Classifier(DEFAULT_SECRET_GLOBS, [envp], DEFAULT_NON_SECRET_NAMES)
        d = describe_dir(td, cls, "config", 1 << 20)
        txt = json.dumps(d)
        checks = [
            ("canary absent from output", canary not in txt),
            ("node.cfg classified secret", any(f["path"] == sp and f["secret"] for f in d["files"])),
            ("secret file not hashed", all(f["sha256"] is None for f in d["files"] if f["secret"])),
            ("world-readable secret warned", any(f.get("warning") for f in d["files"] if f["path"] == sp)),
            ("0640 secret not warned", not [f for f in d["files"] if f["path"] == envp and f.get("warning")]),
            ("validators.txt hashed", any(f["path"] == np_ and f["sha256"] == hashlib.sha256(b"public list\n").hexdigest() for f in d["files"])),
            ("--secret-path file secret", any(f["path"] == envp and f["secret"] for f in d["files"])),
            ("leak_scan catches token marker", bool(leak_scan("[validator_token]"))),
            ("leak_scan catches node key", bool(leak_scan("n" + "9" * 51))),
            ("leak_scan clean on sha256", not leak_scan(hashlib.sha256(b"x").hexdigest())),
            ("missing path -> present false", describe_file(os.path.join(td, "nope"), cls, "x", 1)["present"] is False),
        ]
    for name, res in checks:
        print("%-36s %s" % (name, "PASS" if res else "FAIL"))
        ok &= bool(res)
    print("SELF-TEST", "PASS" if ok else "FAIL", "(%d checks)" % len(checks))
    return 0 if ok else 1


def main(argv=None):
    a = parse_args(sys.argv[1:] if argv is None else argv)
    if a.self_test:
        return self_test()
    inv = inventory(a)
    text = json.dumps(inv, indent=2, sort_keys=False) + "\n"
    hits = leak_scan(text)
    if hits:
        print("REFUSING TO WRITE: key-like strings found: %s" % hits, file=sys.stderr)
        return 3
    if a.out == "-":
        sys.stdout.write(text)
    else:
        fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        s = inv["summary"]
        print("wrote %s: %d unique files, %d secret (hashed %d), %d plan items, %d warnings"
              % (a.out, s["unique_files_recorded"], s["secret_files"], s["secret_files_hashed"],
                 s["plan_items"], len(s["warnings"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
