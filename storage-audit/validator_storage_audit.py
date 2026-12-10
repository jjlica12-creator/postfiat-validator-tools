#!/usr/bin/env python3
"""validator_storage_audit.py - read-only storage & ledger-retention audit for a
Post Fiat (postfiatd / rippled-family) validator running in Docker.

What it does (all read-only):
  * docker inspect  -> container state (StartedAt, RestartCount, Id, Image) before/after,
                       mounts (to find the host path of the DB and log directories)
  * docker exec cat <cfg> -> parses ONLY whitelisted, non-secret keys:
                       [node_db] type/path/online_delete/advisory_delete/delete_batch/
                       back_off_milliseconds/age_threshold_seconds, [ledger_history],
                       [database_path], [node_size]. Nothing else is read into memory
                       beyond the line scan; [validator_token] etc. are never stored.
  * docker exec curl server_info (admin RPC on localhost inside the container) ->
                       stores only complete_ledgers, validated seq, server_state, uptime.
                       Validator/node public keys and hostid are NOT stored.
  * os.statvfs + directory walk (stat only) of the DB and log directories.
  * docker image ls  -> image size (headroom needed for an image update).
  * optional logrotate file in the container -> log ceiling estimate.

It never restarts, stops, writes into, or reconfigures the container. Output: a small
JSON raw file + a plain text report. Projections are refused (INSUFFICIENT_DATA) when
the sample window is too short or too sparse.

Exit codes: 0 OK, 1 WARN, 2 CRIT, 3 error (could not collect).

Usage (as root, because Docker volume directories are root-only):
  sudo ./validator_storage_audit.py --samples 50 --interval 60 --out /root/storage_audit
Env/flags: PF_CONTAINER (postfiatd), PF_CFG (/etc/postfiatd/postfiatd.cfg),
  PF_DB_DEST (/var/lib/postfiatd/db), PF_LOG_DEST (/var/log/postfiatd), PF_RPC_PORT (5005).
"""
import argparse, json, os, re, subprocess, sys, time
from datetime import datetime, timezone

VERSION = "1.0.0"
CFG_WHITELIST = {
    "node_db": {"type", "path", "online_delete", "advisory_delete", "delete_batch",
                "back_off_milliseconds", "age_threshold_seconds", "recovery_wait_seconds",
                "earliest_seq"},
    "ledger_history": None,   # single-value sections
    "database_path": None,
    "node_size": None,
    "fetch_depth": None,
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, timeout=30):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0:3]} exit {r.returncode}: {r.stderr.strip()[:200]}")
    return r.stdout


def container_state(c):
    fmt = ("{{.State.Status}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.Id}}|{{.Image}}|"
           "{{.State.Pid}}")
    s = run(["docker", "inspect", c, "--format", fmt]).strip().split("|")
    return {"status": s[0], "started_at": s[1], "restart_count": int(s[2]),
            "container_id": s[3][:12], "image_id": s[4].replace("sha256:", "")[:12],
            "pid": int(s[5])}


def mounts(c):
    m = json.loads(run(["docker", "inspect", c, "--format", "{{json .Mounts}}"]))
    return [{"type": x.get("Type"), "source": x.get("Source"), "dest": x.get("Destination"),
             "rw": x.get("RW")} for x in m]


def host_path(mlist, dest):
    """Map a container path to the host path via the longest matching mount."""
    best = None
    for m in mlist:
        d = m["dest"].rstrip("/")
        if dest == d or dest.startswith(d + "/"):
            if best is None or len(d) > len(best["dest"]):
                best = m
    if not best:
        return None
    return best["source"] + dest[len(best["dest"].rstrip("/")):]


def parse_cfg(c, cfg_path):
    """Return only whitelisted, non-secret settings. Secret sections are skipped line by line."""
    text = run(["docker", "exec", c, "cat", cfg_path])
    out, sec = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[([A-Za-z0-9_]+)\]$", line)
        if m:
            sec = m.group(1).lower()
            continue
        if sec not in CFG_WHITELIST:
            continue                       # validator_token, keys, etc. are never kept
        keys = CFG_WHITELIST[sec]
        if keys is None:
            out.setdefault(sec, line)
        elif "=" in line:
            k, v = [x.strip() for x in line.split("=", 1)]
            if k.lower() in keys:
                out.setdefault(sec, {})[k.lower()] = v
    return out


def server_info(c, port):
    body = '{"method":"server_info"}'
    j = json.loads(run(["docker", "exec", c, "curl", "-s", "-m", "10",
                        f"http://127.0.0.1:{port}", "-d", body]))
    i = j["result"]["info"]
    cl = i.get("complete_ledgers", "")
    ranges = []
    for part in cl.split(","):
        part = part.strip()
        if re.match(r"^\d+-\d+$", part):
            a, b = map(int, part.split("-"))
            ranges.append([a, b])
        elif part.isdigit():
            ranges.append([int(part), int(part)])
    return {"server_state": i.get("server_state"), "uptime_s": i.get("uptime"),
            "complete_ledgers": cl, "ranges": ranges,
            "retained": sum(b - a + 1 for a, b in ranges),
            "validated_seq": (i.get("validated_ledger") or {}).get("seq"),
            "validated_age_s": (i.get("validated_ledger") or {}).get("age")}


def dir_bytes(path, by_child=False):
    """Sum apparent file sizes (stat only, no reads). Optionally per top-level child."""
    total, kids = 0, {}
    if not path or not os.path.isdir(path):
        return None, {}
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                sz = os.lstat(os.path.join(root, f)).st_size
            except FileNotFoundError:
                continue                   # rotated/deleted between walk and stat
            total += sz
            if by_child:
                rel = os.path.relpath(os.path.join(root, f), path).split(os.sep)[0]
                kids[rel] = kids.get(rel, 0) + sz
    return total, kids


def fs_usage(path):
    st = os.statvfs(path)
    size = st.f_blocks * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    used = (st.f_blocks - st.f_bfree) * st.f_frsize
    return {"size": size, "used": used, "avail": avail,
            "pct_used": round(100.0 * used / (used + avail), 2) if used + avail else None}


def _human_bytes(s):
    m = re.match(r"^([\d.]+)\s*([kKMG]?B)$", s.strip())
    if not m:
        return None
    return int(float(m.group(1)) * {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9}[m.group(2)])


def image_bytes(c):
    """Largest of `docker image inspect .Size` and `docker image ls` SIZE for the running image.
    With the containerd snapshotter, inspect .Size is only the compressed content, while
    image ls reports content + unpacked snapshot, which is what an update must fit."""
    try:
        img = run(["docker", "inspect", c, "--format", "{{.Image}}"]).strip()
        sizes = [int(run(["docker", "image", "inspect", img, "--format", "{{.Size}}"]).strip())]
        short = img.replace("sha256:", "")[:12]
        for line in run(["docker", "image", "ls", "--no-trunc", "--format", "{{.ID}} {{.Size}}"]).splitlines():
            iid, _, sz = line.partition(" ")
            if iid.replace("sha256:", "")[:12] == short and _human_bytes(sz):
                sizes.append(_human_bytes(sz))
        return max(sizes)
    except Exception:
        return None


def logrotate_cfg(c):
    for p in ("/etc/logrotate.d/postfiatd", "/etc/logrotate.d/rippled"):
        try:
            t = run(["docker", "exec", c, "cat", p])
        except Exception:
            continue
        size = re.search(r"^\s*size\s+(\d+)([kMG]?)", t, re.M)
        rot = re.search(r"^\s*rotate\s+(\d+)", t, re.M)
        mult = {"": 1, "k": 1024, "M": 1024 ** 2, "G": 1024 ** 3}
        return {"file": p,
                "size_bytes": int(size.group(1)) * mult[size.group(2)] if size else None,
                "rotate": int(rot.group(1)) if rot else None,
                "compress": bool(re.search(r"^\s*compress\b", t, re.M)),
                "delaycompress": bool(re.search(r"^\s*delaycompress\b", t, re.M))}
    return None


def sample(c, port, db_host, log_host, fs_path):
    t = time.time()
    db_total, db_kids = dir_bytes(db_host, by_child=True)
    log_total, log_kids = dir_bytes(log_host, by_child=True)
    si = server_info(c, port)
    return {"t": round(t, 1), "utc": datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M:%S"),
            "fs": fs_usage(fs_path), "db_bytes": db_total,
            "db_parts": {k: v for k, v in sorted(db_kids.items())},
            "log_bytes": log_total, "log_files": len(log_kids),
            "srv": {k: si[k] for k in ("server_state", "complete_ledgers", "retained",
                                       "validated_seq", "validated_age_s")}}


def ols(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def analyse(samples, cfg, lr, img, args):
    xs = [s["t"] for s in samples]
    window = xs[-1] - xs[0] if len(xs) > 1 else 0
    seqs = [s["srv"]["validated_seq"] for s in samples if s["srv"]["validated_seq"]]
    ledger_interval = (window / (seqs[-1] - seqs[0])) if len(seqs) > 1 and seqs[-1] > seqs[0] else None
    od = None
    try:
        od = int(cfg.get("node_db", {}).get("online_delete", 0)) or None
    except ValueError:
        pass
    rot_period = od * ledger_interval if od and ledger_interval else None
    min_window = max(args.min_window, 2 * rot_period) if rot_period else args.min_window
    d = {"samples": len(samples), "window_s": round(window, 1),
         "ledger_interval_s": round(ledger_interval, 3) if ledger_interval else None,
         "online_delete": od, "rotation_period_s": round(rot_period, 1) if rot_period else None,
         "min_window_s_required": round(min_window, 1), "min_samples_required": args.min_samples}

    # Retention vs online_delete
    ret = [s["srv"]["retained"] for s in samples]
    gaps = max(len(s["srv"]["complete_ledgers"].split(",")) for s in samples)
    d["retained_min"], d["retained_max"], d["retained_last"] = min(ret), max(ret), ret[-1]
    d["complete_ledgers_last"] = samples[-1]["srv"]["complete_ledgers"]
    d["max_ranges_seen"] = gaps
    # online_delete keeps roughly [online_delete, 2*online_delete] ledgers between rotations
    # (rippled SHAMapStore rotates when validated - last_rotated >= online_delete).
    d["rotations_seen"] = sum(1 for a, b in zip(ret, ret[1:]) if b < a - (od or 0) // 4)
    if od:
        d["retained_expected_range"] = [od, 2 * od]

    # Growth (OLS slope, bytes/day) for filesystem, db, logs
    ys_fs = [s["fs"]["used"] for s in samples]
    ys_db = [s["db_bytes"] or 0 for s in samples]
    ys_log = [s["log_bytes"] or 0 for s in samples]
    g = {}
    for name, ys in (("fs_used", ys_fs), ("db", ys_db), ("logs", ys_log)):
        sl = ols(xs, ys)
        g[name] = {"first": ys[0], "last": ys[-1], "min": min(ys), "max": max(ys),
                   "delta": ys[-1] - ys[0],
                   "slope_bytes_per_day": round(sl * 86400) if sl is not None else None}
    d["growth"] = g

    # Bounded ceilings
    db_ceiling = max(ys_db) if d["rotations_seen"] >= 1 else None
    log_ceiling = None
    if lr and lr.get("size_bytes") and lr.get("rotate"):
        # live file can exceed `size` by up to one cron period of growth; we use 1.15x.
        # one uncompressed copy (delaycompress) + (rotate-1) compressed copies (~7% ratio
        # observed for debug.log; we use 10% to be conservative).
        unc = lr["size_bytes"] * 1.15
        comp = 0.10 if lr.get("compress") else 1.0
        n_unc = 1 if lr.get("delaycompress") else 0
        log_ceiling = round(unc + n_unc * unc + (lr["rotate"] - n_unc) * unc * comp)
    d["db_ceiling_bytes"] = db_ceiling
    d["log_ceiling_bytes"] = log_ceiling
    d["image_bytes"] = img

    fs_last = samples[-1]["fs"]
    sufficient = len(samples) >= args.min_samples and window >= min_window
    slope = g["fs_used"]["slope_bytes_per_day"]
    proj = {"sufficient_data": sufficient,
            "assumption": "linear OLS of filesystem used bytes over the sample window; "
                          "DB and logs are bounded by online_delete/logrotate so a short-window "
                          "slope is dominated by sawtooth noise and non-validator writers"}
    if not sufficient:
        proj["days_to_full"] = None
        proj["status"] = "INSUFFICIENT_DATA"
        proj["reason"] = (f"need >= {args.min_samples} samples and >= {round(min_window)} s "
                          f"(2 online_delete rotations); have {len(samples)} / {round(window)} s")
    elif slope is None or slope <= 0:
        proj["days_to_full"] = None
        proj["status"] = "NO_NET_GROWTH"
        proj["reason"] = "filesystem used bytes did not increase over the window"
    else:
        proj["days_to_full"] = round(fs_last["avail"] / slope, 1)
        proj["status"] = "PROJECTED"
    d["projection"] = proj

    # Checks
    checks = []
    def add(name, level, msg):
        checks.append({"check": name, "level": level, "detail": msg})
    free_pct = 100 - fs_last["pct_used"]
    lvl = "CRIT" if free_pct < args.crit_free_pct else "WARN" if free_pct < args.warn_free_pct else "OK"
    add("disk free %", lvl, f"{free_pct:.1f}% free ({fs_last['avail'] / 1e9:.1f} GB); "
        f"WARN <{args.warn_free_pct}%, CRIT <{args.crit_free_pct}%")
    if img:
        need = 2 * img
        lvl = "CRIT" if fs_last["avail"] < img else "WARN" if fs_last["avail"] < need else "OK"
        add("image-update headroom", lvl, f"avail {fs_last['avail'] / 1e9:.1f} GB vs image "
            f"{img / 1e9:.2f} GB (WARN < 2x image, CRIT < 1x image)")
    if od:
        lo, hi = od, 2 * od
        r = ret[-1]
        if gaps > 1:
            lvl, why = "WARN", f"complete_ledgers had {gaps} ranges (gap)"
        elif r > 3 * od:
            lvl, why = "CRIT", "retained > 3x online_delete: deletion appears stalled"
        elif r > hi + od // 4:
            lvl, why = "WARN", "retained above 2x online_delete (+25%)"
        elif r < lo // 2:
            lvl, why = "WARN", "retained below 0.5x online_delete (recent resync?)"
        else:
            lvl, why = "OK", f"within expected ~{lo}-{hi}"
        add("retention vs online_delete", lvl, f"retained {r} ledgers ({d['complete_ledgers_last']}); {why}")
        adv = cfg.get("node_db", {}).get("advisory_delete", "0")
        add("advisory_delete", "OK" if adv in ("0", "") else "WARN",
            f"advisory_delete={adv} (1 means deletion waits for can_delete RPC)")
    else:
        add("retention vs online_delete", "WARN", "online_delete not set: full history, unbounded DB growth")
    if proj["status"] == "PROJECTED":
        dtf = proj["days_to_full"]
        lvl = "CRIT" if dtf < args.crit_days else "WARN" if dtf < args.warn_days else "OK"
        add("days to full", lvl, f"{dtf} d at {slope / 1e6:.1f} MB/day (window {round(window)} s)")
    else:
        add("days to full", "OK", f"{proj['status']}: {proj['reason']}")
    d["checks"] = checks
    order = {"OK": 0, "WARN": 1, "CRIT": 2}
    d["overall"] = max((c["level"] for c in checks), key=lambda x: order[x])
    return d


def report(meta, d):
    L = [f"validator_storage_audit {VERSION}  {meta['finished_utc']}",
         f"container: {meta['container']} state before={meta['before']['status']}/"
         f"StartedAt {meta['before']['started_at']}/restarts {meta['before']['restart_count']}  "
         f"after={meta['after']['status']}/StartedAt {meta['after']['started_at']}/"
         f"restarts {meta['after']['restart_count']}  unchanged={meta['container_unchanged']}",
         f"config (non-secret): {json.dumps(meta['cfg'], sort_keys=True)}",
         f"db dir: {meta['db_host']}   log dir: {meta['log_host']}",
         f"samples {d['samples']} over {d['window_s']} s; ledger interval {d['ledger_interval_s']} s; "
         f"online_delete {d['online_delete']} -> rotation every ~{d['rotation_period_s']} s; "
         f"rotations seen {d['rotations_seen']}",
         f"retained ledgers min/max/last {d['retained_min']}/{d['retained_max']}/{d['retained_last']}"
         f"  expected {d.get('retained_expected_range')}"]
    for k, g in d["growth"].items():
        L.append(f"growth {k:8s} first {g['first']:>14,} last {g['last']:>14,} min {g['min']:>14,} "
                 f"max {g['max']:>14,} slope {g['slope_bytes_per_day']} B/day")
    L.append(f"ceilings: db {d['db_ceiling_bytes']}  logs {d['log_ceiling_bytes']}  image {d['image_bytes']}")
    p = d["projection"]
    L.append(f"projection: {p['status']} days_to_full={p['days_to_full']} "
             f"{p.get('reason', '')}")
    for c in d["checks"]:
        L.append(f"[{c['level']:4s}] {c['check']:28s} {c['detail']}")
    L.append(f"OVERALL: {d['overall']}")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--container", default=os.environ.get("PF_CONTAINER", "postfiatd"))
    ap.add_argument("--cfg", default=os.environ.get("PF_CFG", "/etc/postfiatd/postfiatd.cfg"))
    ap.add_argument("--db-dest", default=os.environ.get("PF_DB_DEST", "/var/lib/postfiatd/db"))
    ap.add_argument("--log-dest", default=os.environ.get("PF_LOG_DEST", "/var/log/postfiatd"))
    ap.add_argument("--rpc-port", default=os.environ.get("PF_RPC_PORT", "5005"))
    ap.add_argument("--samples", type=int, default=50)
    ap.add_argument("--interval", type=float, default=60)
    ap.add_argument("--min-samples", type=int, default=10)
    ap.add_argument("--min-window", type=float, default=1800)
    ap.add_argument("--warn-free-pct", type=float, default=20)
    ap.add_argument("--crit-free-pct", type=float, default=10)
    ap.add_argument("--warn-days", type=float, default=30)
    ap.add_argument("--crit-days", type=float, default=7)
    ap.add_argument("--out", default=None, help="directory for raw.json + report.txt")
    a = ap.parse_args()
    c = a.container
    try:
        started = now()
        before = container_state(c)
        ml = mounts(c)
        cfg = parse_cfg(c, a.cfg)
        db_dest = cfg.get("database_path", a.db_dest) if isinstance(cfg.get("database_path"), str) else a.db_dest
        db_host, log_host = host_path(ml, db_dest), host_path(ml, a.log_dest)
        fs_path = db_host or "/"
        lr, img = logrotate_cfg(c), image_bytes(c)
        samples = []
        for i in range(a.samples):
            samples.append(sample(c, a.rpc_port, db_host, log_host, fs_path))
            print(f"sample {i + 1}/{a.samples} {samples[-1]['utc']} fs_used={samples[-1]['fs']['used']} "
                  f"db={samples[-1]['db_bytes']} logs={samples[-1]['log_bytes']} "
                  f"retained={samples[-1]['srv']['retained']}", file=sys.stderr, flush=True)
            if i + 1 < a.samples:
                time.sleep(a.interval)
        after = container_state(c)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(3)
    unchanged = all(before[k] == after[k] for k in ("started_at", "restart_count", "container_id", "pid"))
    meta = {"tool": "validator_storage_audit", "version": VERSION, "started_utc": started,
            "finished_utc": now(), "container": c, "before": before, "after": after,
            "container_unchanged": unchanged, "cfg": cfg, "mounts": ml, "db_host": db_host,
            "log_host": log_host, "logrotate": lr,
            "args": {k: v for k, v in vars(a).items() if k != "out"}}
    d = analyse(samples, cfg, lr, img, a)
    if not unchanged:
        d["checks"].append({"check": "container unchanged", "level": "CRIT",
                            "detail": "container restarted during the audit window"})
        d["overall"] = "CRIT"
    txt = report(meta, d)
    print(txt)
    if a.out:
        os.makedirs(a.out, mode=0o700, exist_ok=True)
        with open(os.path.join(a.out, "raw.json"), "w") as f:
            json.dump({"meta": meta, "samples": samples, "analysis": d}, f, separators=(",", ":"))
            f.write("\n")
        with open(os.path.join(a.out, "report.txt"), "w") as f:
            f.write(txt + "\n")
    sys.exit({"OK": 0, "WARN": 1, "CRIT": 2}[d["overall"]])


if __name__ == "__main__":
    main()
