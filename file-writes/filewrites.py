#!/usr/bin/env python3
"""filewrites.py: which files a node's process has open, how much each grew
between the first and last sample of host-collect.sh, and how that growth
compares with the process's write counters.
Use: python3 filewrites.py collect.txt    Exit 0 OK, 1 WATCH, 3 UNKNOWN, 2 usage.
Python 3 standard library only. Nothing is written anywhere."""
import sys

VERSION = "1.0"
FIELDS = ("rchar", "wchar", "syscr", "syscw", "read_bytes", "write_bytes", "cancelled_write_bytes")
WC, SW, WB, CW = 1, 3, 5, 6
O_APPEND = 0o2000
BLOCK = 512          # st_blocks unit
KINDS = ("log", "sqlite-db", "sqlite-wal", "sqlite-shm", "sqlite-journal",
         "nudb-data", "nudb-key", "nudb-log", "other", "device")
DELETED = " (deleted)"


def kind_of(path):
    """Kind of a file from its path alone (see NOTE.md section 4)."""
    base = path.rsplit("/", 1)[-1]
    if path.startswith("/dev/"):
        return "device"
    if base.endswith("-wal"):
        return "sqlite-wal"
    if base.endswith("-shm"):
        return "sqlite-shm"
    if base.endswith("-journal"):
        return "sqlite-journal"
    if base == "nudb.dat":
        return "nudb-data"
    if base == "nudb.key":
        return "nudb-key"
    if base == "nudb.log":
        return "nudb-log"
    if base.endswith(".db") or base.endswith(".sqlite"):
        return "sqlite-db"
    if base.endswith(".log"):
        return "log"
    return "other"


def parse(text):
    d = {"n": None, "interval": None, "before": None, "after": None, "end": False,
         "samples": [], "unreadable": 0, "gone": 0}
    cur = None
    for line in text.splitlines():
        if not line.strip():
            continue
        w = line.split()
        try:
            if w[0] == "@begin":
                kv = dict(x.split("=", 1) for x in w[1:])
                d["n"], d["interval"] = int(kv["n"]), int(kv["interval"])
            elif w[0] == "@container" and w[1] in ("before", "after"):
                d[w[1]] = " ".join(w[2:])
            elif w[0] == "@end":
                d["end"] = True
            elif w[0] == "@sample" and len(w) == 3:
                cur = {"i": int(w[1]), "t_ns": int(w[2].split("=", 1)[1]), "p": None, "q": None,
                       "led": None, "files": {}, "fds": 0, "others": {}}
                d["samples"].append(cur)
            elif cur is None:
                d["unreadable"] += 1
            elif w[0] in ("p", "q") and len(w) == (8 if w[0] == "p" else 9):
                vals = tuple(int(x) for x in w[1:8])
                if min(vals) < 0 or cur[w[0]] is not None:
                    d["unreadable"] += 1
                else:
                    cur[w[0]] = vals
            elif w[0] == "led":
                cur["led"] = int(w[1]) if len(w) == 2 else None
            elif w[0] == "gone" and len(w) == 2:
                d["gone"] += 1
            elif w[0] == "o" and len(w) == 4:
                int(w[1]), int(w[2], 8)
                cur["others"][w[3]] = cur["others"].get(w[3], 0) + 1
                cur["fds"] += 1
            elif w[0] == "f" and len(w) >= 9:
                flags, pos = int(w[2], 8), int(w[3])
                dev, ino, size, blocks = int(w[4]), int(w[5]), int(w[6]), int(w[7])
                path = line.split(None, 8)[8]
                if min(pos, size, blocks) < 0:
                    d["unreadable"] += 1
                    continue
                key = (dev, ino)
                rec = cur["files"].get(key)
                nfd = rec["nfd"] + 1 if rec else 1
                # several descriptors on one file: the last line read gives the size
                cur["files"][key] = {"size": size, "blocks": blocks, "path": path, "nfd": nfd,
                                     "append": bool(flags & O_APPEND) or bool(rec and rec["append"]),
                                     "pos": pos if flags & O_APPEND else (rec["pos"] if rec else None),
                                     "pos_bad": (bool(flags & O_APPEND) and pos > size) or bool(rec and rec["pos_bad"])}
                cur["fds"] += 1
            else:
                d["unreadable"] += 1
        except (ValueError, IndexError, KeyError):
            d["unreadable"] += 1
    return d


def analyze(d):
    S = d["samples"]
    r = {"unknown": [], "files": [], "kinds": {}, "checks": []}
    want = d["n"]
    if not d["end"] or want is None or len(S) != want or d["unreadable"]:
        r["unknown"].append("complete")
    if d["before"] is None or d["before"] != d["after"]:
        r["unknown"].append("restart")
    if len(S) < 2 or any(s["p"] is None or s["q"] is None or not s["files"] for s in S) \
            or S[-1]["t_ns"] - S[0]["t_ns"] <= 0:
        r["unknown"].append("no_window")
        return r
    first, last = S[0], S[-1]
    r["elapsed_ns"] = last["t_ns"] - first["t_ns"]
    r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else None
    back = 0
    for a, b in zip(S, S[1:]):
        back += sum(1 for x, y in zip(a["p"], b["p"]) if y < x)
    back += sum(1 for s in S for x, y in zip(s["p"], s["q"]) if y < x)
    r["back"] = back
    # --- files, by (device, inode)
    keys = []
    for s in S:
        for k in s["files"]:
            if k not in keys:
                keys.append(k)
    paths = {}
    life = {"persistent": 0, "opened": 0, "closed": 0, "transient": 0}
    tot = {"files": 0, "grown": 0, "shrunk": 0, "net": 0, "alloc_grown": 0, "alloc_net": 0}
    pos_bad = appenders = 0
    for k in keys:
        seen = [s["files"][k] for s in S if k in s["files"]]
        path = seen[-1]["path"]
        deleted = path.endswith(DELETED)
        clean = path[:-len(DELETED)] if deleted else path
        kind = kind_of(clean)
        grown = shrunk = bg = bs = 0
        for a, b in zip(seen, seen[1:]):     # steps between one sighting and the next
            ds = b["size"] - a["size"]
            db = b["blocks"] - a["blocks"]
            grown += max(ds, 0)
            shrunk += max(-ds, 0)
            bg += max(db, 0)
            bs += max(-db, 0)
        lf = {(True, True): "persistent", (False, True): "opened",
              (True, False): "closed", (False, False): "transient"}[(k in first["files"], k in last["files"])]
        app = any(x["append"] for x in seen)
        f = {"id": "%d:%d" % k, "kind": kind, "life": lf, "deleted": deleted, "path": clean,
             "fds": max(x["nfd"] for x in seen), "append": app,
             "size_first": seen[0]["size"], "size_last": seen[-1]["size"],
             "grown": grown, "shrunk": shrunk, "net": grown - shrunk,
             "alloc_grown": bg * BLOCK, "alloc_net": (bg - bs) * BLOCK,
             "pos_delta": (seen[-1]["pos"] - seen[0]["pos"])
             if app and None not in (seen[-1]["pos"], seen[0]["pos"]) else None}
        r["files"].append(f)
        if kind == "device":
            continue
        life[lf] += 1
        paths.setdefault(clean, set()).add(k)
        if app:
            appenders += 1
            pos_bad += sum(1 for x in seen if x["pos_bad"])
        g = r["kinds"].setdefault(kind, {"files": 0, "grown": 0, "shrunk": 0, "net": 0, "alloc_grown": 0, "alloc_net": 0})
        for t in (g, tot):
            t["files"] += 1
            for c in ("grown", "shrunk", "net", "alloc_grown", "alloc_net"):
                t[c] += f[c]
    r["files"].sort(key=lambda f: (-f["grown"], f["path"], f["id"]))
    r["tot"], r["life"] = tot, life
    r["replaced"] = sum(1 for v in paths.values() if len(v) > 1)
    # --- process counters. Files are read between a sample's p and q lines, so the
    # writes that belong to the measured growth lie between lo and hi.
    r["proc"] = tuple(b - a for a, b in zip(first["p"], last["p"]))
    r["lo"] = tuple(b - a for a, b in zip(first["q"], last["p"]))
    r["hi"] = tuple(b - a for a, b in zip(first["p"], last["q"]))
    W, G = r["proc"][WB], tot["grown"]
    # --- graded checks of the measurement
    C = r["checks"]
    C.append(("complete", "UNKNOWN" if "complete" in r["unknown"] else "OK",
              "samples=%d expected=%s end=%d unreadable=%d" % (len(S), want, d["end"], d["unreadable"])))
    C.append(("restart", "UNKNOWN" if "restart" in r["unknown"] else "OK",
              "before_equals_after=%d" % (d["before"] is not None and d["before"] == d["after"])))
    C.append(("counters", "UNKNOWN" if back else "OK", "backward_steps=%d" % back))
    C.append(("descriptors", "WATCH" if d["gone"] else "OK", "gone_lines=%d" % d["gone"]))
    moved = life["opened"] + life["closed"] + life["transient"]     # a replaced path is one closed and one opened file
    C.append(("stable_set", "WATCH" if moved else "OK",
              "opened=%d closed=%d transient=%d replaced_paths=%d" % (life["opened"], life["closed"], life["transient"], r["replaced"])))
    C.append(("append", "WATCH" if pos_bad else "OK", "append_files=%d position_past_size=%d" % (appenders, pos_bad)))
    if G > r["hi"][WB]:
        C.append(("coverage", "WATCH", "grown=%d above write_bytes_hi=%d" % (G, r["hi"][WB])))
    else:
        C.append(("coverage", "OK", "grown=%d write_bytes_hi=%d" % (G, r["hi"][WB])))
    if r["ledgers"] is None or r["ledgers"] <= 0:
        C.append(("ledgers", "UNKNOWN", "ledgers=%s" % ("n/a" if r["ledgers"] is None else r["ledgers"])))
    else:
        C.append(("ledgers", "OK", "ledgers=%d" % r["ledgers"]))
    r["W"], r["G"] = W, G
    return r


def pct(a, b):
    return "%.2f" % (100.0 * a / b) if b > 0 else "n/a"


def per(a, n):
    return "%.1f" % (a / n) if n and n > 0 else "n/a"


def render(d, r):
    out = ["filewrites %s" % VERSION]
    S = d["samples"]
    if "no_window" in r["unknown"]:
        out.append("window samples=%d expected=%s" % (len(S), d["n"]))
        out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))
        return out, 3
    L = r["ledgers"]
    out.append("window samples=%d expected=%s elapsed_s=%d.%03d ledgers=%s first_ledger=%s last_ledger=%s" % (
        len(S), d["n"], r["elapsed_ns"] // 10**9, r["elapsed_ns"] % 10**9 // 10**6,
        "n/a" if L is None else L, S[0]["led"], S[-1]["led"]))
    for tag, s in (("first", S[0]), ("last", S[-1])):
        oth = " ".join("%s=%d" % (k, v) for k, v in sorted(s["others"].items()))
        out.append("descriptors sample=%s total=%d files=%d %s" % (tag, s["fds"], sum(f["nfd"] for f in s["files"].values()), oth))
    G = r["G"]
    for f in r["files"]:
        out.append("file id=%s kind=%s life=%s deleted=%d fds=%d append=%d size_first=%d size_last=%d grown=%d shrunk=%d net=%d "
                   "alloc_grown=%d alloc_net=%d pos_delta=%s per_ledger=%s share=%s path=%s" % (
                       f["id"], f["kind"], f["life"], f["deleted"], f["fds"], f["append"], f["size_first"], f["size_last"],
                       f["grown"], f["shrunk"], f["net"], f["alloc_grown"], f["alloc_net"],
                       "n/a" if f["pos_delta"] is None else f["pos_delta"], per(f["grown"], L),
                       "n/a" if f["kind"] == "device" else pct(f["grown"], G), f["path"]))
    for k in KINDS:
        if k in r["kinds"]:
            g = r["kinds"][k]
            out.append("kind name=%s files=%d grown=%d shrunk=%d net=%d alloc_grown=%d alloc_net=%d per_ledger=%s share=%s" % (
                k, g["files"], g["grown"], g["shrunk"], g["net"], g["alloc_grown"], g["alloc_net"], per(g["grown"], L), pct(g["grown"], G)))
    t = r["tot"]
    out.append("total files=%d grown=%d shrunk=%d net=%d alloc_grown=%d alloc_net=%d per_ledger=%s" % (
        t["files"], t["grown"], t["shrunk"], t["net"], t["alloc_grown"], t["alloc_net"], per(t["grown"], L)))
    for tag, v in (("process", r["proc"]), ("process_lo", r["lo"]), ("process_hi", r["hi"])):
        out.append(tag + " " + " ".join("%s=%d" % (n, x) for n, x in zip(FIELDS, v)))
    W = r["W"]
    out.append("reconcile grown=%d write_bytes=%d visible_pct=%s not_visible=%d not_visible_pct=%s "
               "visible_pct_lo=%s visible_pct_hi=%s alloc_grown_pct=%s write_bytes_of_wchar_pct=%s write_bytes_per_ledger=%s" % (
                   G, W, pct(G, W), W - G, pct(W - G, W), pct(G, r["hi"][WB]), pct(G, r["lo"][WB]),
                   pct(t["alloc_grown"], W), pct(W, r["proc"][WC]), per(W, L)))
    lf = r["life"]
    out.append("lifecycle persistent=%d opened=%d closed=%d transient=%d replaced_paths=%d gone_lines=%d" % (
        lf["persistent"], lf["opened"], lf["closed"], lf["transient"], r["replaced"], d["gone"]))
    worst = "OK"
    for name, grade, detail in r["checks"]:
        out.append("check name=%s grade=%s %s" % (name, grade, detail))
        if grade == "UNKNOWN" or (grade == "WATCH" and worst == "OK"):
            worst = grade
    reasons = [n for n, g, _ in r["checks"] if g == worst] if worst != "OK" else []
    out.append("overall %s reasons=%s" % (worst, ",".join(reasons) if reasons else "none"))
    return out, {"OK": 0, "WATCH": 1, "UNKNOWN": 3}[worst]


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("use: filewrites.py collect.txt\n")
        return 2
    d = parse(open(argv[1]).read())
    out, code = render(d, analyze(d))
    print("\n".join(out))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
