#!/usr/bin/env python3
"""thread-io: which threads of a process read and wrote between the first and
last sample of a host-collect.sh run, and how much of the process total since
start belongs to threads that have exited. Python 3 standard library only.

Use: python3 threadio.py collect.txt
Exit: 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN (see NOTE.md section 5).
"""
import sys

VERSION = "1.0"
FIELDS = ("rchar", "wchar", "syscr", "syscw", "read_bytes", "write_bytes", "cancelled_write_bytes")
WB, WC, RC, RB = 5, 1, 0, 4
RANK = {"OK": 0, "WATCH": 1, "OFF": 2, "UNKNOWN": 3}
ZERO = (0,) * 7


def parse(text):
    """Text of collect.txt -> dict with header, samples and counts."""
    d = {"head": {}, "before": None, "after": None, "samples": [], "end": False,
         "unreadable": 0, "gone": 0}
    cur = None
    for line in text.splitlines():
        if not line.strip():
            continue
        w = line.split()
        try:
            if w[0] == "@begin":
                d["head"] = dict(x.split("=", 1) for x in w[1:])
            elif w[0] == "@container" and w[1] in ("before", "after"):
                d[w[1]] = " ".join(w[2:])
            elif w[0] == "@sample":
                cur = {"i": int(w[1]), "t_ns": int(w[2].split("=", 1)[1]), "p": None, "start": None,
                       "q": None, "led": None, "threads": {}, "order": []}
                d["samples"].append(cur)
            elif w[0] == "@end":
                d["end"] = True
            elif cur is None:
                d["unreadable"] += 1
            elif w[0] in ("p", "q") and len(w) == 9:
                vals = tuple(int(x) for x in w[1:8])
                if min(vals) < 0 or cur[w[0]] is not None:
                    d["unreadable"] += 1
                else:
                    cur[w[0]] = vals
                    if w[0] == "p":
                        cur["start"] = int(w[8])
            elif w[0] == "led":
                cur["led"] = int(w[1]) if len(w) == 2 else None
            elif w[0] == "gone" and len(w) == 2:
                d["gone"] += 1
            elif w[0] == "t" and len(w) >= 11:
                key = (int(w[1]), int(w[2]))
                vals = tuple(int(x) for x in w[3:10])
                if key in cur["threads"] or min(vals) < 0:
                    d["unreadable"] += 1
                else:
                    cur["threads"][key] = (vals, " ".join(w[10:]))
                    cur["order"].append(key)
            else:
                d["unreadable"] += 1
        except (ValueError, IndexError):
            d["unreadable"] += 1
    return d


def label(names):
    """The name seen in most samples; the earliest seen wins a tie."""
    best = None
    for n in names:
        if best is None or names.count(n) > names.count(best):
            best = n
    return best


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def live(s):
    """Sum of the counters of the threads listed in one sample."""
    tot = ZERO
    for k in s["order"]:
        tot = add(tot, s["threads"][k][0])
    return tot


def analyze(d):
    """Parsed data -> result dict (all figures are integers; printing rounds)."""
    S = d["samples"]
    r = {"unknown": [], "threads": [], "names": [], "n": len(S)}
    want = int(d["head"].get("n", 0) or 0)
    if not d["end"] or len(S) != want or d["unreadable"]:
        r["unknown"].append("incomplete")
    if not S or any(s["p"] is None or s["q"] is None or not s["threads"] for s in S):
        r["unknown"].append("no_window")
        return r
    if d["before"] is None or d["before"] != d["after"] or len({s["start"] for s in S}) != 1:
        r["unknown"].append("restarted")
    first, last = S[0], S[-1]
    r["elapsed_ns"] = last["t_ns"] - first["t_ns"]
    if r["elapsed_ns"] <= 0:
        r["unknown"].append("no_window")
        return r
    r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else None
    keys = []
    for s in S:
        for k in s["order"]:
            if k not in keys:
                keys.append(k)
    back = 0
    tot = ZERO
    for k in keys:
        seen = [s["threads"][k] for s in S if k in s["threads"]]
        for a, b in zip(seen, seen[1:]):
            back += sum(1 for x, y in zip(a[0], b[0]) if y < x)
        in_first, in_last = k in first["threads"], k in last["threads"]
        base = seen[0][0] if in_first else ZERO   # a new thread starts at zero
        delta = sub(seen[-1][0], base)
        names = [x[1] for x in seen]
        life = {(True, True): "persistent", (False, True): "born",
                (True, False): "exited", (False, False): "transient"}[(in_first, in_last)]
        r["threads"].append({"tid": k[0], "start": k[1], "life": life, "samples": len(seen),
                             "name": label(names), "names": len(set(names)), "d": delta})
        tot = add(tot, delta)
    r["threads"].sort(key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"]))
    groups = {}
    for t in r["threads"]:
        g = groups.setdefault(t["name"], [0, ZERO])
        g[0] += 1
        g[1] = add(g[1], t["d"])
    r["names"] = sorted(groups.items(), key=lambda kv: (-kv[1][1][WB], -kv[1][1][WC], kv[0]))
    r["attributed"] = tot
    r["proc"] = sub(last["p"], first["p"])
    for a, b in zip(S, S[1:]):
        back += sum(1 for x, y in zip(a["q"], b["p"]) if y < x)
    for s in S:
        back += sum(1 for x, y in zip(s["p"], s["q"]) if y < x)
    r["back"] = back
    r["maxthreads"] = max(len(s["threads"]) for s in S)
    r["tol"] = add(sub(first["q"], first["p"]), sub(last["q"], last["p"]))
    r["unattributed"] = sub(r["proc"], tot)
    r["life"] = {x: sum(1 for t in r["threads"] if t["life"] == x)
                 for x in ("persistent", "born", "exited", "transient")}
    r["gone"] = d["gone"]
    r["ended"] = r["life"]["exited"] + r["life"]["transient"] + d["gone"]
    r["renamed"] = sum(1 for t in r["threads"] if t["names"] > 1)
    r["grades"] = []
    for u, tol in zip(r["unattributed"], r["tol"]):
        if abs(u) <= tol:
            r["grades"].append("OK")
        elif u > 0 and r["ended"] > 0:
            r["grades"].append("WATCH")
        else:
            r["grades"].append("OFF")
    r["intervals"] = []
    for j in range(1, len(S)):
        a, b = S[j - 1], S[j]
        led = (b["led"] - a["led"]) if None not in (a["led"], b["led"]) else None
        r["intervals"].append((b["i"], b["t_ns"] - a["t_ns"], led, sub(b["p"], a["p"])))
    # since start: the process total is the live threads plus everything exited threads did
    r["since_p"], r["since_q"] = last["p"], last["q"]
    r["since_live"] = live(last)
    r["since_threads"] = sorted(
        ((k, last["threads"][k]) for k in last["order"]),
        key=lambda kv: (-kv[1][0][WB], -kv[1][0][WC], -kv[1][0][RC], kv[0]))
    r["ex_lo"] = sub(last["p"], r["since_live"])
    r["ex_hi"] = sub(last["q"], r["since_live"])
    f_live = live(first)
    r["grow_lo"] = sub(r["ex_lo"], sub(first["q"], f_live))
    r["grow_hi"] = sub(r["ex_hi"], sub(first["p"], f_live))
    r["g_rem"] = "OK" if min(r["ex_hi"]) >= 0 else "OFF"
    return r


def seven(vals):
    return " ".join("%s=%d" % (f, v) for f, v in zip(FIELDS, vals))


def pct(a, b):
    return "%.2f" % (100.0 * a / b) if b > 0 else "n/a"


def per(a, b):
    return "%.1f" % (a / b) if b else "n/a"


def render(d, r):
    out = ["threadio %s" % VERSION]
    if "no_window" in r["unknown"]:
        out.append("window samples=%d complete=no" % r["n"])
        out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))
        return out, 3
    P, led = r["proc"], r["ledgers"]
    out.append("window samples=%d elapsed_s=%.3f ledgers=%s max_threads=%d" % (
        r["n"], r["elapsed_ns"] / 1e9, "n/a" if led is None else led, r["maxthreads"]))
    out.append("container before=%s after=%s" % (d["before"], d["after"]))
    out.append("process %s" % seven(P))
    out.append("per_ledger write_bytes=%s wchar=%s rchar=%s read_bytes=%s syscw=%s storage_read_pct=%s" % (
        per(P[WB], led), per(P[WC], led), per(P[RC], led), per(P[RB], led), per(P[3], led), pct(P[RB], P[RC])))
    out.append("threads %s" % seven(r["attributed"]))
    for x in r["threads"]:
        v = x["d"]
        out.append("thread tid=%d start=%d life=%s samples=%d %s share_write_pct=%s share_wchar_pct=%s "
                   "share_rchar_pct=%s write_bytes_per_ledger=%s names=%d name=%s" % (
                       x["tid"], x["start"], x["life"], x["samples"], seven(v), pct(v[WB], P[WB]),
                       pct(v[WC], P[WC]), pct(v[RC], P[RC]), per(v[WB], led), x["names"], x["name"]))
    for name, (n, v) in r["names"]:
        out.append("name threads=%d %s share_write_pct=%s share_wchar_pct=%s share_rchar_pct=%s name=%s" % (
            n, seven(v), pct(v[WB], P[WB]), pct(v[WC], P[WC]), pct(v[RC], P[RC]), name))
    for i, dt, il, v in r["intervals"]:
        out.append("interval i=%d dt_s=%.3f ledgers=%s rchar=%d wchar=%d read_bytes=%d write_bytes=%d" % (
            i, dt / 1e9, "n/a" if il is None else il, v[RC], v[WC], v[RB], v[WB]))
    L = r["life"]
    out.append("lifecycle persistent=%d born=%d exited=%d transient=%d gone_lines=%d ended=%d renamed=%d" % (
        L["persistent"], L["born"], L["exited"], L["transient"], r["gone"], r["ended"], r["renamed"]))
    for i, f in enumerate(FIELDS):
        out.append("reconcile field=%s process=%d attributed=%d unattributed=%d tolerance=%d grade=%s" % (
            f, P[i], r["attributed"][i], r["unattributed"][i], r["tol"][i], r["grades"][i]))
    sp, sq = r["since_p"], r["since_q"]
    out.append("since_process %s" % seven(sp))
    for (tid, start), (v, name) in r["since_threads"]:
        out.append("since_thread tid=%d start=%d %s share_write_pct=%s share_wchar_pct=%s share_rchar_pct=%s "
                   "name=%s" % (tid, start, seven(v), pct(v[WB], sp[WB]), pct(v[WC], sp[WC]),
                                pct(v[RC], sp[RC]), name))
    out.append("since_live %s" % seven(r["since_live"]))
    out.append("since_exited_lo %s" % seven(r["ex_lo"]))
    out.append("since_exited_hi %s" % seven(r["ex_hi"]))
    out.append("since_exited_share write_lo_pct=%s write_hi_pct=%s wchar_lo_pct=%s wchar_hi_pct=%s "
               "rchar_lo_pct=%s rchar_hi_pct=%s read_lo_pct=%s read_hi_pct=%s" % (
                   pct(r["ex_lo"][WB], sp[WB]), pct(r["ex_hi"][WB], sq[WB]),
                   pct(r["ex_lo"][WC], sp[WC]), pct(r["ex_hi"][WC], sq[WC]),
                   pct(r["ex_lo"][RC], sp[RC]), pct(r["ex_hi"][RC], sq[RC]),
                   pct(r["ex_lo"][RB], sp[RB]), pct(r["ex_hi"][RB], sq[RB])))
    out.append("exited_growth_lo %s" % seven(r["grow_lo"]))
    out.append("exited_growth_hi %s" % seven(r["grow_hi"]))
    grades = []

    def check(name, value, grade):
        grades.append(grade)
        out.append("check %s value=%s grade=%s" % (name, value, grade))
    check("complete", "no" if "incomplete" in r["unknown"] else "yes",
          "UNKNOWN" if "incomplete" in r["unknown"] else "OK")
    check("same_process", "no" if "restarted" in r["unknown"] else "yes",
          "UNKNOWN" if "restarted" in r["unknown"] else "OK")
    check("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")
    worst_rec = max(r["grades"], key=lambda g: RANK[g])
    check("reconcile", "/".join(g for g in r["grades"]), worst_rec)
    check("exited_remainder", min(r["ex_hi"]), r["g_rem"])
    worst = max(grades, key=lambda g: RANK[g])
    out.append("overall %s" % worst)
    return out, RANK[worst]


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(__doc__)
        return 64
    with open(argv[1], encoding="utf-8", errors="replace") as f:
        d = parse(f.read())
    out, code = render(d, analyze(d))
    print("\n".join(out))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
