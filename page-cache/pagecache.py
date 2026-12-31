#!/usr/bin/env python3
"""Grade one run of host-collect.py: which of the node's files are in the page
cache, what share of the cgroup's and the host's file cache they are, how that
moved from sample to sample, and whether the per-file sums fit the cgroup's own
figure. Counts are whole pages; percentages are rounded half up from integers.
Use: python3 pagecache.py collect.txt
Exit: 0 verdict OK, 1 WARN, 2 UNKNOWN, 3 the file could not be read."""
import sys

VERSION = "1.0"
LIM = {"store_cached_pct": 90,     # node store pages in cache, lowest sample
       "dirty_pct": 10,            # cgroup dirty + writeback against its file cache
       "refault_per_s": 1,         # file pages read back after eviction, per second
       "cover_tol_pct": 10,        # slack when fitting the sums to the cgroup figure
       "fincore_pages": 8,         # allowed difference to fincore, pages ...
       "fincore_pct": 1}           # ... or this share of the file's cached pages
STORE = ("store_dat", "store_key")
FKEYS = ("ino", "role", "dir", "src", "nfd", "deleted", "size", "via",
         "cache", "dirty", "writeback", "evicted", "recent", "name")
XKEYS = ("ino", "role", "dir", "src", "nfd", "deleted", "size", "via", "reason", "name")
XSHORT = ("ino", "role", "dir", "name", "reason")   # the file went away while being looked at
CG = ("anon", "file", "kernel", "shmem", "file_mapped", "file_dirty", "file_writeback",
      "inactive_file", "active_file", "workingset_refault_file",
      "workingset_activate_file", "pgscan", "pgsteal")
MI = ("MemTotal", "MemFree", "MemAvailable", "Buffers", "Cached", "SwapCached",
      "Active(file)", "Inactive(file)", "Dirty", "Writeback", "Mapped", "Shmem")
INTS = ("ino", "nfd", "deleted", "size", "cache", "dirty", "writeback", "evicted", "recent")


def pct(a, b):
    """a as a percentage of b with two decimals, rounded half up; '-' without b."""
    if b <= 0 or a < 0:
        return "-"
    q = (a * 20000 + b) // (2 * b)
    return "%d.%02d" % (q // 100, q % 100)


def kvwords(words, keys):
    """['k=v', ...] in exactly this key order -> dict, the last value taking the
    rest of the line; None when a key is missing or out of place."""
    out = {}
    for n, k in enumerate(keys):
        if n >= len(words) or not words[n].startswith(k + "="):
            return None
        out[k] = words[n][len(k) + 1:]
    if len(words) > len(keys):
        out[keys[-1]] += " " + " ".join(words[len(keys):])
    return out


def kvints(words, keys):
    d = kvwords(words, keys)
    if d is None or len(words) != len(keys):
        return None
    try:
        out = {k: int(v) for k, v in d.items()}
    except ValueError:
        return None
    return None if min(out.values()) < 0 else out


def parse(text):
    d = {"begin": None, "fincore": None, "overlay": None, "before": None, "after": None,
         "end": False, "samples": [], "bad": 0}
    cur, fc = None, None
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "@begin":
            d["begin"] = dict(x.partition("=")[::2] for x in w[1:])
        elif w[0] == "@tools" and len(w) == 2 and w[1] in ("fincore=present", "fincore=missing"):
            d["fincore"] = w[1][8:]
        elif w[0] == "@overlay":
            d["overlay"] = " ".join(w[1:])
        elif w[0] == "@container" and len(w) >= 3 and w[1] in ("before", "after"):
            d[w[1]] = " ".join(w[2:])
        elif w[0] == "@end":
            d["end"] = True
        elif w[0] == "@sample" and len(w) == 3 and w[2].startswith("t_ns="):
            cur = {"i": int(w[1]), "t_ns": int(w[2][5:]), "done": None, "files": {}, "order": [],
                   "x": [], "scan": None, "cg": None, "mi": None, "led": None, "fc": {},
                   "noscan": 0}
            d["samples"].append(cur)
            fc = None
        elif cur is None:
            d["bad"] += 1
        elif w[0] == "@done" and len(w) == 3 and w[1] == str(cur["i"]):
            cur["done"] = int(w[2][5:])
        elif w[0] == "fc" and len(w) == 3 and w[1].startswith("ino=") and w[2].startswith("pages="):
            fc = (w[1][4:], None if w[2][6:] == "-" else int(w[2][6:]))
        elif w[0] in ("f", "x"):
            rec = kvwords(w[1:], FKEYS if w[0] == "f" else XKEYS)
            if rec is None and w[0] == "x" and len(w) == 6:
                rec = kvwords(w[1:], XSHORT)
            try:
                for k in INTS:
                    if rec is not None and k in rec:
                        rec[k] = int(rec[k])
                        if rec[k] < 0:
                            rec = None
            except ValueError:
                rec = None
            if rec is None:
                d["bad"] += 1
                continue
            key = "%s/%d" % (rec["dir"], rec["ino"])
            if key in cur["files"] or any(key == k for k, _ in cur["x"]):
                d["bad"] += 1
                continue
            if fc is not None and fc[0] == str(rec["ino"]):
                cur["fc"][key] = fc[1]
            fc = None
            if w[0] == "f":
                rec["held"] = any(s in ("fd", "map") for s in rec["src"].split("+"))
                cur["files"][key] = rec
                cur["order"].append(key)
            else:
                cur["x"].append((key, rec))
        elif w[0] == "scan":
            cur["scan"] = kvints(w[1:], ("unreadable", "dir_skipped"))
        elif w[0] in ("fds", "maps") and w[1:] == ["missing"]:
            cur["noscan"] += 1
        elif w[0] == "cg":
            cur["cg"] = None if w[1:] == ["missing"] else kvints(w[1:], CG)
        elif w[0] == "mi":
            cur["mi"] = None if w[1:] == ["missing"] else kvints(w[1:], MI)
        elif w[0] == "led":
            cur["led"] = int(w[1]) if len(w) == 2 and w[1].isdigit() else None
        else:
            d["bad"] += 1
    return d


def analyze(d):
    """-> result dict; r["core"] lists the reasons nothing can be graded."""
    r = {"core": [], "files": [], "roles": [], "sums": [], "intervals": [], "checks": []}
    S, b = d["samples"], d["begin"] or {}
    try:
        want, page = int(b.get("n", "0")), int(b.get("page", "0"))
    except ValueError:
        want, page = 0, 0
    r["want"], r["page"], r["method"] = want, page, b.get("method", "-")
    r["fincore"] = d["fincore"] or "-"
    if not d["end"] or want < 2 or len(S) != want or [s["i"] for s in S] != list(range(1, want + 1)) \
            or any(s["done"] is None for s in S):
        r["core"].append("incomplete")
    if d["before"] is None or d["before"] != d["after"]:
        r["core"].append("container")
    if d["bad"]:
        r["core"].append("bad_lines")
    if page <= 0 or r["method"] != "cachestat":
        r["core"].append("method")
    if r["core"]:
        return r
    first, last = S[0], S[-1]
    r["elapsed_ns"] = last["t_ns"] - first["t_ns"]
    r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else None
    if r["elapsed_ns"] <= 0:
        r["core"].append("clock")
        return r

    def npages(size):
        return (size + page - 1) // page
    # per sample
    for s in S:
        L = sum(f["cache"] for f in s["files"].values())
        H = sum(f["cache"] for f in s["files"].values() if f["held"])
        cg, mi = s["cg"], s["mi"]
        F = (cg["file"] - cg["shmem"]) // page if cg and cg["file"] >= cg["shmem"] else None
        host = (mi["Cached"] + mi["Buffers"] - mi["Shmem"]) * 1024 // page if mi else None
        dirty = (cg["file_dirty"] + cg["file_writeback"]) // page if cg else None
        r["sums"].append({"i": s["i"], "files": len(s["files"]), "listed": L, "held": H, "cg": F,
                          "host": host, "dirty": dirty,
                          "cgfile": cg["file"] // page if cg else None})
    # per file, in order of first sight
    keys = []
    for s in S:
        keys += [k for k in s["order"] if k not in keys]
    for k in keys:
        seen = [(s["i"], s["files"][k]) for s in S if k in s["files"]]
        a, z = seen[0][1], seen[-1][1]
        fr = [(f["cache"], npages(f["size"])) for _, f in seen]
        low = None
        for c, n in fr:      # lowest cached share, compared as fractions
            if n > 0 and (low is None or c * low[1] < low[0] * n):
                low = (c, n)
        r["files"].append({
            "id": k, "role": z["role"], "name": z["name"], "src": z["src"], "via": z["via"],
            "held": z["held"], "seen": len(seen), "first": seen[0][0], "last": seen[-1][0],
            "size_first": a["size"], "size_last": z["size"],
            "pages_first": a["cache"], "pages_last": z["cache"],
            "pct_first": pct(a["cache"], npages(a["size"])),
            "pct_last": pct(z["cache"], npages(z["size"])),
            "pct_min": pct(low[0], low[1]) if low else "-",
            "dirty_max": max(f["dirty"] + f["writeback"] for _, f in seen),
            "evicted_first": a["evicted"], "evicted_last": z["evicted"],
            "recent_max": max(f["recent"] for _, f in seen),
            "delta": z["cache"] - a["cache"]})
    # per role
    names = []
    for f in r["files"]:
        if f["role"] not in names:
            names.append(f["role"])
    for role in names:
        def tot(s, what):
            return sum(f[what] if what != "np" else npages(f["size"])
                       for f in s["files"].values() if f["role"] == role)
        low = None
        for s in S:
            c, n = tot(s, "cache"), tot(s, "np")
            if n > 0 and (low is None or c * low[1] < low[0] * n):
                low = (c, n)
        pf, pl = tot(first, "cache"), tot(last, "cache")
        r["roles"].append({
            "role": role, "files": sum(1 for f in r["files"] if f["role"] == role),
            "held": sum(1 for f in r["files"] if f["role"] == role and f["held"]),
            "pages_first": pf, "pages_last": pl, "delta": pl - pf,
            "share_first": pct(pf, r["sums"][0]["cg"] or 0),
            "share_last": pct(pl, r["sums"][-1]["cg"] or 0),
            "pct_min": pct(low[0], low[1]) if low else "-"})
    # intervals
    for j in range(1, len(S)):
        p, q, sp, sq = S[j - 1], S[j], r["sums"][j - 1], r["sums"][j]
        both = set(p["files"]) | set(q["files"])
        moved = sum(1 for k in both if k not in p["files"] or k not in q["files"]
                    or p["files"][k]["cache"] != q["files"][k]["cache"])

        def diff(what):
            return "-" if None in (sp[what], sq[what]) else "%+d" % (sq[what] - sp[what])
        r["intervals"].append({
            "i": j, "ns": q["t_ns"] - p["t_ns"], "listed": diff("listed"), "held": diff("held"),
            "cg": diff("cg"), "host": diff("host"), "moved": moved,
            "ledgers": "-" if None in (p["led"], q["led"]) else str(q["led"] - p["led"])})
    # checks
    C = r["checks"]
    nx = sum(len(s["x"]) for s in S)
    noscan = sum(1 for s in S if s["scan"] is None) + sum(s["noscan"] for s in S)
    unread = sum(s["scan"]["unreadable"] + s["scan"]["dir_skipped"] for s in S if s["scan"])
    miss = nx + noscan + unread
    C.append(("residency_read", "value=%d" % miss, "limit=0", "UNKNOWN" if miss else "OK"))
    nocg = sum(1 for x in r["sums"] if x["cg"] is None)
    C.append(("cgroup_read", "value=%d" % nocg, "limit=0", "UNKNOWN" if nocg else "OK"))
    nomi = sum(1 for x in r["sums"] if x["host"] is None)
    C.append(("host_read", "value=%d" % nomi, "limit=0", "UNKNOWN" if nomi else "OK"))
    low = None
    for s in S:
        c = sum(f["cache"] for f in s["files"].values() if f["role"] in STORE)
        n = sum(npages(f["size"]) for f in s["files"].values() if f["role"] in STORE)
        if n > 0 and (low is None or c * low[1] < low[0] * n):
            low = (c, n, s["i"])
    if low is None:
        C.append(("store_cached", "value=-", "limit=%d" % LIM["store_cached_pct"], "UNKNOWN"))
    else:
        C.append(("store_cached", "value=%s sample=%d" % (pct(low[0], low[1]), low[2]),
                  "limit=%d" % LIM["store_cached_pct"],
                  "OK" if low[0] * 100 >= LIM["store_cached_pct"] * low[1] else "WARN"))
    rec = max(sum(f["recent"] for f in s["files"].values() if f["held"]) for s in S)
    C.append(("recent_evictions", "value=%d" % rec, "limit=0", "WARN" if rec else "OK"))
    if nocg:
        C.append(("refault_rate", "value=-", "limit=%d" % LIM["refault_per_s"], "UNKNOWN"))
        C.append(("dirty_backlog", "value=-", "limit=%d" % LIM["dirty_pct"], "UNKNOWN"))
        C.append(("reconcile", "value=-", "limit=%d" % LIM["cover_tol_pct"], "UNKNOWN"))
    else:
        dr = last["cg"]["workingset_refault_file"] - first["cg"]["workingset_refault_file"]
        r["refault"] = dr
        if dr < 0:
            C.append(("refault_rate", "value=-", "limit=%d" % LIM["refault_per_s"], "UNKNOWN"))
        else:
            C.append(("refault_rate", "value=%.3f pages=%d" % (dr * 1e9 / r["elapsed_ns"], dr),
                      "limit=%d" % LIM["refault_per_s"],
                      "OK" if dr * 10 ** 9 < LIM["refault_per_s"] * r["elapsed_ns"] else "WARN"))
        worst = None
        for x in r["sums"]:
            if x["cgfile"] > 0 and (worst is None or x["dirty"] * worst[1] > worst[0] * x["cgfile"]):
                worst = (x["dirty"], x["cgfile"], x["i"])
        if worst is None:
            C.append(("dirty_backlog", "value=-", "limit=%d" % LIM["dirty_pct"], "UNKNOWN"))
        else:
            C.append(("dirty_backlog", "value=%s sample=%d" % (pct(worst[0], worst[1]), worst[2]),
                      "limit=%d" % LIM["dirty_pct"],
                      "OK" if worst[0] * 100 <= LIM["dirty_pct"] * worst[1] else "WARN"))
        tol = LIM["cover_tol_pct"]
        out = [x["i"] for x in r["sums"]
               if x["held"] * 100 > x["cg"] * (100 + tol) or x["listed"] * 100 < x["cg"] * (100 - tol)]
        lo = min(r["sums"], key=lambda x: x["listed"] * 10 ** 9 // max(x["cg"], 1))
        hi = max(r["sums"], key=lambda x: x["held"] * 10 ** 9 // max(x["cg"], 1))
        if any(x["cg"] <= 0 for x in r["sums"]):
            C.append(("reconcile", "value=-", "limit=%d" % tol, "UNKNOWN"))
        else:
            C.append(("reconcile", "value=%d held_max=%s@%d listed_min=%s@%d" % (
                len(out), pct(hi["held"], hi["cg"]), hi["i"], pct(lo["listed"], lo["cg"]), lo["i"]),
                "limit=%d" % tol, "WARN" if out else "OK"))
    if d["fincore"] != "present":
        C.append(("fincore_crosscheck", "value=-", "limit=%d" % LIM["fincore_pages"], "UNKNOWN"))
    else:
        n, off, none = 0, 0, 0
        for s in (first, last):
            for k, f in s["files"].items():
                if k not in s["fc"] or s["fc"][k] is None:
                    none += 1
                    continue
                n += 1
                if abs(s["fc"][k] - f["cache"]) > max(LIM["fincore_pages"],
                                                      f["cache"] * LIM["fincore_pct"] // 100):
                    off += 1
        C.append(("fincore_crosscheck", "value=%d compared=%d missing=%d" % (off, n, none),
                  "limit=%d" % LIM["fincore_pages"],
                  "UNKNOWN" if none or not n else ("WARN" if off else "OK")))
    return r


def verdict(r):
    if r["core"]:
        return "UNKNOWN", ",".join(r["core"])
    side = [c[0] for c in r["checks"] if c[3] == "UNKNOWN" and c[0] == "fincore_crosscheck"]
    unk = [c[0] for c in r["checks"] if c[3] == "UNKNOWN" and c[0] != "fincore_crosscheck"]
    if unk:
        return "UNKNOWN", ",".join(unk + side)
    warn = [c[0] for c in r["checks"] if c[3] == "WARN"]
    return ("WARN" if warn else "OK"), ",".join(side) or "none"


def render(d, r):
    o = []
    g, parts = verdict(r)
    if r["core"]:
        o.append("window samples=%d expected=%d complete=0 reasons=%s" % (
            len(d["samples"]), r["want"], ",".join(r["core"])))
        o.append("verdict grade=UNKNOWN unknown_parts=%s" % parts)
        return o
    o.append("window samples=%d expected=%d complete=1 elapsed_s=%.3f ledgers=%s page=%d method=%s fincore=%s" % (
        len(d["samples"]), r["want"], r["elapsed_ns"] / 1e9,
        "-" if r["ledgers"] is None else r["ledgers"], r["page"], r["method"], r["fincore"]))
    o.append("container same=1 %s" % d["before"])
    for f in r["files"]:
        o.append("file id=%(id)s role=%(role)s name=%(name)s src=%(src)s via=%(via)s seen=%(seen)d "
                 "first=%(first)d last=%(last)d size_first=%(size_first)d size_last=%(size_last)d "
                 "pages_first=%(pages_first)d pages_last=%(pages_last)d delta=%(delta)+d "
                 "pct_first=%(pct_first)s pct_last=%(pct_last)s pct_min=%(pct_min)s "
                 "dirty_max=%(dirty_max)d evicted_first=%(evicted_first)d "
                 "evicted_last=%(evicted_last)d recent_max=%(recent_max)d" % f)
    for x in r["roles"]:
        o.append("role role=%(role)s files=%(files)d held=%(held)d pages_first=%(pages_first)d "
                 "pages_last=%(pages_last)d delta=%(delta)+d share_first_pct=%(share_first)s "
                 "share_last_pct=%(share_last)s pct_min=%(pct_min)s" % x)

    def n(v):
        return "-" if v is None else str(v)
    for x in r["sums"]:
        o.append("sum sample=%d files=%d held=%d listed=%d cgroup_file=%s host_file=%s cover_lo_pct=%s "
                 "cover_hi_pct=%s node_of_host_pct=%s listed_of_host_pct=%s dirty=%s" % (
                     x["i"], x["files"], x["held"], x["listed"], n(x["cg"]), n(x["host"]),
                     pct(x["held"], x["cg"] or 0), pct(x["listed"], x["cg"] or 0),
                     pct(x["cg"] or 0, x["host"] or 0) if x["cg"] is not None else "-",
                     pct(x["listed"], x["host"] or 0), n(x["dirty"])))
    for x in r["intervals"]:
        o.append("interval i=%d seconds=%.3f listed=%s held=%s cgroup_file=%s host_file=%s "
                 "files_moved=%d ledgers=%s" % (x["i"], x["ns"] / 1e9, x["listed"], x["held"],
                                                x["cg"], x["host"], x["moved"], x["ledgers"]))
    S = d["samples"]
    if S[0]["cg"] and S[-1]["cg"]:
        o.append("cgroup " + " ".join("%s=%d/%d" % (k, S[0]["cg"][k] // (r["page"] if k in CG[:9] else 1),
                                                    S[-1]["cg"][k] // (r["page"] if k in CG[:9] else 1))
                                      for k in CG))
    if S[0]["mi"] and S[-1]["mi"]:
        o.append("host " + " ".join("%s=%d/%d" % (k, S[0]["mi"][k], S[-1]["mi"][k]) for k in MI))
    for c in r["checks"]:
        o.append("check %s %s %s grade=%s" % c)
    o.append("verdict grade=%s unknown_parts=%s" % (g, parts))
    return o


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(__doc__ + "\n")
        return 3
    try:
        with open(argv[1]) as f:
            text = f.read()
    except OSError as e:
        sys.stderr.write("cannot read %s: %s\n" % (argv[1], e.strerror))
        return 3
    d = parse(text)
    r = analyze(d)
    print("\n".join(render(d, r)))
    return {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict(r)[0]]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
