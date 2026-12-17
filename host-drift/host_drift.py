#!/usr/bin/env python3
"""host_drift.py - read-only drift detector for a Docker-based Post Fiat validator host.

  snapshot  record fingerprints of the files and settings that define how the
            validator runs (unit and timer files, operator scripts, compose file,
            container settings, Docker and kernel versions) into DIR/snapshot.json
  compare   compare a baseline snapshot with a later one and report every item as
            UNCHANGED / CHANGED / ADDED / REMOVED / UNKNOWN

Rules:
  * Nothing on the host is changed. The only file written is the snapshot/result.
  * Secret files are never opened: only type, owner, mode, size and mtime are recorded.
  * Container environment VALUES are never recorded, only the variable names.
  * An item that cannot be read, listed or found is UNKNOWN, never UNCHANGED.

Exit codes of compare: 0 no drift, 1 drift found, 2 no drift seen but some items
UNKNOWN, 3 bad input (unreadable snapshot, different configs).
Python standard library only.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import shlex
import stat
import subprocess
import sys
import time

TOOL_VERSION = "1.0.0"

DEFAULT_CONFIG = {
    "container": "postfiatd",
    # single-directory globs: the file name part may hold wildcards, the directory may not
    "hashed_globs": [
        "/etc/systemd/system/postfiat*.service",
        "/etc/systemd/system/postfiat*.timer",
        "/etc/systemd/system/timers.target.wants/postfiat*",
        "/etc/systemd/system/multi-user.target.wants/postfiat*",
        "/usr/local/bin/postfiat*",
        "/etc/docker/*.json",
        "/etc/ssh/sshd_config.d/*.conf",
        "/etc/apt/apt.conf.d/*upgrades",
    ],
    "hashed_files": ["/opt/postfiatd/docker-compose.yml"],
    "secret_globs": ["/opt/postfiatd/postfiatd.cfg*", "/etc/postfiat/*"],
    "secret_files": ["/opt/postfiatd/.env"],
    "fact_files": {
        "kernel.release": "/proc/sys/kernel/osrelease",
    },
}

# docker inspect fields that are recorded (dotted path). Config.Env is handled apart.
INSPECT_FIELDS = [
    ("container.image_id", "Image"),
    ("container.config_image", "Config.Image"),
    ("container.cmd", "Config.Cmd"),
    ("container.entrypoint", "Config.Entrypoint"),
    ("container.user", "Config.User"),
    ("container.restart_policy", "HostConfig.RestartPolicy"),
    ("container.network_mode", "HostConfig.NetworkMode"),
    ("container.port_bindings", "HostConfig.PortBindings"),
    ("container.memory_limit", "HostConfig.Memory"),
    ("container.nano_cpus", "HostConfig.NanoCpus"),
    ("container.privileged", "HostConfig.Privileged"),
    ("container.cap_add", "HostConfig.CapAdd"),
    ("container.log_config", "HostConfig.LogConfig"),
    ("container.started_at", "State.StartedAt"),
    ("container.restart_count", "RestartCount"),
]
CONTAINER_FACTS = [f for f, _ in INSPECT_FIELDS] + ["container.env_names", "container.mounts"]

COMPARE_FIELDS = {
    "file": ["type", "sha256", "link_target", "mode", "uid", "gid"],
    "secret": ["type", "mode", "uid", "gid", "size", "mtime_ns"],
    "fact": ["value"],
}
NOT_OK = ("unreadable", "unknown")
STATUSES = ["UNCHANGED", "CHANGED", "ADDED", "REMOVED", "UNKNOWN"]


# ---------------------------------------------------------------- snapshot

def file_type(mode):
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISDIR(mode):
        return "dir"
    return "other"


def sha256_file(real):
    h = hashlib.sha256()
    with open(real, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_file(root, path, secret):
    """Fingerprint one path. A secret is only lstat()ed, never opened."""
    item = {"kind": "secret" if secret else "file", "path": path}
    real = root + path
    try:
        st = os.lstat(real)
    except FileNotFoundError:
        item["state"] = "absent"
        return item
    except OSError as e:
        item["state"] = "unreadable"
        item["error"] = type(e).__name__
        return item
    item.update({
        "type": file_type(st.st_mode),
        "mode": "%04o" % stat.S_IMODE(st.st_mode),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "size": st.st_size,
        "mtime_ns": st.st_mtime_ns,
    })
    item["state"] = "ok"
    if secret:
        return item
    try:
        if item["type"] == "symlink":
            item["link_target"] = os.readlink(real)
        elif item["type"] == "file":
            item["sha256"] = sha256_file(real)
    except OSError as e:
        item["state"] = "unreadable"
        item["error"] = type(e).__name__
    return item


def list_glob(root, pattern):
    """Return (paths, error). error is set when the directory cannot be listed."""
    d, pat = os.path.split(pattern)
    try:
        names = sorted(os.listdir(root + d))
    except OSError as e:
        return [], type(e).__name__
    return [d + "/" + n for n in names if fnmatch.fnmatchcase(n, pat)], None


def dig(doc, dotted):
    cur = doc
    for key in dotted.split("."):
        cur = cur[key]          # KeyError/TypeError -> fact is unknown
    return cur


def env_names(env_list):
    return sorted(e.split("=", 1)[0] for e in env_list)


def run_cmd(argv):
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__
    if p.returncode != 0:
        return None, "exit %d" % p.returncode
    return p.stdout.decode("utf-8", "replace"), None


def container_facts(docker_cmd, container):
    """Whitelisted settings from docker inspect. The raw output is never stored."""
    items = {}
    out, err = run_cmd(docker_cmd + ["inspect", container])
    doc = None
    if err is None:
        try:
            doc = json.loads(out)[0]
        except (ValueError, IndexError, KeyError, TypeError):
            err = "bad inspect output"
    for fact in CONTAINER_FACTS:
        if doc is None:
            items["fact:" + fact] = {"kind": "fact", "state": "unknown", "error": err}
    if doc is None:
        return items
    for fact, dotted in INSPECT_FIELDS:
        try:
            items["fact:" + fact] = {"kind": "fact", "state": "ok", "value": dig(doc, dotted)}
        except (KeyError, TypeError):
            items["fact:" + fact] = {"kind": "fact", "state": "unknown", "error": "field missing"}
    try:
        items["fact:container.env_names"] = {
            "kind": "fact", "state": "ok", "value": env_names(dig(doc, "Config.Env"))}
    except (KeyError, TypeError, AttributeError):
        items["fact:container.env_names"] = {"kind": "fact", "state": "unknown", "error": "field missing"}
    try:
        mounts = sorted([m.get("Type"), m.get("Source"), m.get("Destination"), m.get("RW")]
                        for m in dig(doc, "Mounts"))
        items["fact:container.mounts"] = {"kind": "fact", "state": "ok", "value": mounts}
    except (KeyError, TypeError, AttributeError):
        items["fact:container.mounts"] = {"kind": "fact", "state": "unknown", "error": "field missing"}
    return items


def take_snapshot(root, config, docker_cmd, label):
    items = {}
    secret_paths = set()
    # 1. secrets first, so that a secret also matched by a hashed glob stays a secret
    for path in config["secret_files"]:
        secret_paths.add(path)
        items["secret:" + path] = collect_file(root, path, True)
    for pattern in config["secret_globs"]:
        paths, err = list_glob(root, pattern)
        g = {"kind": "group", "state": "ok" if err is None else "unlistable", "count": len(paths)}
        if err:
            g["error"] = err
        items["group:" + pattern] = g
        for path in paths:
            secret_paths.add(path)
            it = collect_file(root, path, True)
            it["group"] = pattern
            items["secret:" + path] = it
    # 2. hashed files
    for path in config["hashed_files"]:
        if path in secret_paths:
            continue
        items["file:" + path] = collect_file(root, path, False)
    for pattern in config["hashed_globs"]:
        paths, err = list_glob(root, pattern)
        g = {"kind": "group", "state": "ok" if err is None else "unlistable", "count": len(paths)}
        if err:
            g["error"] = err
        items["group:" + pattern] = g
        for path in paths:
            if path in secret_paths:
                continue
            it = collect_file(root, path, False)
            it["group"] = pattern
            items["file:" + path] = it
    # 3. facts read from small non-secret files
    for fact, path in sorted(config["fact_files"].items()):
        try:
            with open(root + path, "r") as f:
                items["fact:" + fact] = {"kind": "fact", "state": "ok", "value": f.read(4096).strip()}
        except OSError as e:
            items["fact:" + fact] = {"kind": "fact", "state": "unknown", "error": type(e).__name__}
    # 4. docker
    out, err = run_cmd(docker_cmd + ["version", "--format", "{{.Server.Version}}"])
    if err is None and out.strip():
        items["fact:docker.server_version"] = {"kind": "fact", "state": "ok", "value": out.strip()}
    else:
        items["fact:docker.server_version"] = {"kind": "fact", "state": "unknown", "error": err or "empty"}
    items.update(container_facts(docker_cmd, config["container"]))
    return {
        "tool": "host-drift",
        "tool_version": TOOL_VERSION,
        "label": label,
        "taken_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": config,
        "items": items,
    }


# ---------------------------------------------------------------- compare

def item_status(kind, b, c, groups_ok):
    """Status of one item. b / c are the baseline / current records (None = not there)."""
    if not groups_ok:
        return "UNKNOWN", ["group-not-listable"]
    bs = b["state"] if b else "absent"
    cs = c["state"] if c else "absent"
    if bs in NOT_OK or cs in NOT_OK:
        return "UNKNOWN", ["state:%s->%s" % (bs, cs)]
    if bs == "absent" and cs == "absent":
        return "UNKNOWN", ["absent-in-both"]
    if bs == "absent":
        return "ADDED", []
    if cs == "absent":
        return "REMOVED", []
    changed = [f for f in COMPARE_FIELDS[kind] if b.get(f) != c.get(f)]
    return ("CHANGED" if changed else "UNCHANGED"), changed


def group_ok(snap, pattern):
    g = snap["items"].get("group:" + pattern)
    return bool(g) and g.get("state") == "ok"


def compare(base, cur):
    rows = []
    ids = sorted(set(base["items"]) | set(cur["items"]))
    for iid in ids:
        b = base["items"].get(iid)
        c = cur["items"].get(iid)
        kind = (b or c)["kind"]
        if kind == "group":
            pattern = iid[len("group:"):]
            ok = group_ok(base, pattern) and group_ok(cur, pattern)
            gstatus = "UNCHANGED" if ok else "UNKNOWN"
            rows.append({"id": iid, "kind": kind, "status": gstatus,
                         "changed": [] if ok else ["group-not-listable"]})
            continue
        pattern = (b or c).get("group")
        groups_ok = True if pattern is None else (group_ok(base, pattern) and group_ok(cur, pattern))
        status, changed = item_status(kind, b, c, groups_ok)
        row = {"id": iid, "kind": kind, "status": status, "changed": changed}
        if status == "CHANGED":
            row["detail"] = {f: [b.get(f), c.get(f)] for f in changed}
        rows.append(row)
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    drift = counts["CHANGED"] + counts["ADDED"] + counts["REMOVED"]
    unknown = counts["UNKNOWN"]
    rc = 1 if drift else (2 if unknown else 0)
    verdict = {0: "NO_DRIFT", 1: "DRIFT", 2: "INCOMPLETE"}[rc]
    return {
        "tool": "host-drift",
        "tool_version": TOOL_VERSION,
        "baseline_taken_at_utc": base.get("taken_at_utc"),
        "current_taken_at_utc": cur.get("taken_at_utc"),
        "verdict": verdict,
        "exit_code": rc,
        "counts": counts,
        "items": rows,
    }


def render(result, show_all):
    lines = ["host-drift %s  baseline %s  current %s" % (
        result["tool_version"], result["baseline_taken_at_utc"], result["current_taken_at_utc"])]
    for r in result["items"]:
        if r["status"] == "UNCHANGED" and not show_all:
            continue
        extra = ""
        if r["changed"]:
            extra = "  [" + ",".join(r["changed"]) + "]"
        lines.append("%-9s %s%s" % (r["status"], r["id"], extra))
        for f, (old, new) in sorted(r.get("detail", {}).items()):
            lines.append("            %s: %s -> %s" % (f, json.dumps(old), json.dumps(new)))
    c = result["counts"]
    lines.append("COUNTS: " + "  ".join("%s=%d" % (s, c[s]) for s in STATUSES))
    lines.append("VERDICT: %s (exit %d)" % (result["verdict"], result["exit_code"]))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- command line

def load_snapshot(d):
    with open(os.path.join(d, "snapshot.json")) as f:
        snap = json.load(f)
    if snap.get("tool") != "host-drift" or not isinstance(snap.get("items"), dict):
        raise ValueError("not a host-drift snapshot")
    return snap


def write_json(path, doc):
    with open(path, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot", help="write DIR/snapshot.json")
    s.add_argument("--out", required=True, help="new or empty folder for the snapshot")
    s.add_argument("--root", default="", help="path prefix (for offline tests on a fixture tree)")
    s.add_argument("--config", help="JSON file that replaces keys of the built-in config")
    s.add_argument("--docker-cmd", default="docker", help='e.g. "sudo -n docker"')
    s.add_argument("--label", default="validator-host")
    c = sub.add_parser("compare", help="compare BASELINE_DIR with CURRENT_DIR")
    c.add_argument("baseline")
    c.add_argument("current")
    c.add_argument("--out", help="folder for result.json and result.txt")
    c.add_argument("--all", action="store_true", help="also list UNCHANGED items")
    a = ap.parse_args(argv)

    if a.cmd == "snapshot":
        config = dict(DEFAULT_CONFIG)
        if a.config:
            try:
                with open(a.config) as f:
                    config.update(json.load(f))
            except (OSError, ValueError) as e:
                print("ERROR: cannot read config: %s" % e, file=sys.stderr)
                return 3
        target = os.path.join(a.out, "snapshot.json")
        if os.path.exists(target):
            print("ERROR: %s exists; a snapshot is never overwritten" % target, file=sys.stderr)
            return 3
        snap = take_snapshot(a.root.rstrip("/"), config, shlex.split(a.docker_cmd), a.label)
        os.makedirs(a.out, exist_ok=True)
        write_json(target, snap)
        n = snap["items"]
        bad = sorted(k for k, v in n.items() if v["state"] not in ("ok",))
        print("snapshot written: %s  items=%d  not-ok=%d" % (target, len(n), len(bad)))
        for k in bad:
            print("  %-10s %s" % (n[k]["state"], k))
        return 0

    try:
        base = load_snapshot(a.baseline)
        cur = load_snapshot(a.current)
    except (OSError, ValueError) as e:
        print("ERROR: cannot load snapshot: %s" % e, file=sys.stderr)
        return 3
    if base.get("config") != cur.get("config"):
        print("ERROR: the two snapshots were taken with different configs; take a new baseline",
              file=sys.stderr)
        return 3
    result = compare(base, cur)
    text = render(result, a.all)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        write_json(os.path.join(a.out, "result.json"), result)
        with open(os.path.join(a.out, "result.txt"), "w") as f:
            f.write(text)
    sys.stdout.write(text)
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
