#!/usr/bin/env python3
"""thread-cpu: which threads of a process used the CPU between the first and
last sample of a host-collect.sh run. Python 3 standard library only.

Use: python3 threadcpu.py collect.txt
Exit: 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN (see NOTE.md section 4).
"""
import sys

VERSION = "1.0"
FIELDS = ("utime", "stime", "run_ns", "wait_ns", "slices", "vol", "invol")
RANK = {"OK": 0, "WATCH": 1, "OFF": 2, "UNKNOWN": 3}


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
                cur = {"i": int(w[1]), "t_ns": int(w[2].split("=", 1)[1]), "p": None,
                       "q": None, "led": None, "threads": {}, "order": []}
                d["samples"].append(cur)
            elif w[0] == "@end":
                d["end"] = True
            elif cur is None:
                d["unreadable"] += 1
            elif w[0] == "p" and len(w) == 5:
                cur["p"] = tuple(int(x) for x in w[1:5])
            elif w[0] == "q" and len(w) == 5:
                cur["q"] = tuple(int(x) for x in w[1:5])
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


def analyze(d):
    """Parsed data -> result dict (figures as integers; printing rounds)."""
    S = d["samples"]
    r = {"unknown": [], "threads": [], "names": [], "n": len(S)}
    r["tck"] = int(d["head"].get("clk_tck", 0) or 0)
    r["cpus"] = int(d["head"].get("cpus", 0) or 0)
    want = int(d["head"].get("n", 0) or 0)
    if not d["end"] or len(S) != want or d["unreadable"]:
        r["unknown"].append("incomplete")
    if not S or r["tck"] <= 0 or any(s["p"] is None or s["q"] is None for s in S):
        r["unknown"].append("no_window")
        return r
    if d["before"] is None or d["before"] != d["after"] or len({s["p"][3] for s in S}) != 1:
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
    tot = dict.fromkeys(FIELDS, 0)
    for k in keys:
        seen = [(i, s["threads"][k]) for i, s in enumerate(S) if k in s["threads"]]
        for (_, a), (_, b) in zip(seen, seen[1:]):
            back += sum(1 for x, y in zip(a[0], b[0]) if y < x)
        in_first, in_last = k in first["threads"], k in last["threads"]
        base = seen[0][1][0] if in_first else (0,) * 7
        delta = dict(zip(FIELDS, (y - x for x, y in zip(base, seen[-1][1][0]))))
        peak = 0.0
        for j in range(1, len(S)):
            if k not in S[j]["threads"]:
                continue
            now = S[j]["threads"][k][0]
            if k in S[j - 1]["threads"]:
                was = S[j - 1]["threads"][k][0]
            elif j == seen[0][0]:
                was = (0,) * 7  # first sighting after the first sample: new thread
            else:
                continue        # missed for one sample: no figure for this interval
            dt = S[j]["t_ns"] - S[j - 1]["t_ns"]
            if dt > 0:
                peak = max(peak, (now[0] + now[1] - was[0] - was[1]) / r["tck"] * 1e9 / dt * 100)
        names = [x[1][1] for x in seen]
        life = {(True, True): "persistent", (False, True): "born",
                (True, False): "exited", (False, False): "transient"}[(in_first, in_last)]
        t = {"tid": k[0], "start": k[1], "life": life, "samples": len(seen), "peak": peak,
             "name": label(names), "names": len(set(names)), "cpu": delta["utime"] + delta["stime"]}
        t.update(delta)
        r["threads"].append(t)
        for f in FIELDS:
            tot[f] += delta[f]
    r["threads"].sort(key=lambda t: (-t["cpu"], t["tid"], t["start"]))
    groups = {}
    for t in r["threads"]:
        g = groups.setdefault(t["name"], dict.fromkeys(FIELDS + ("cpu", "threads"), 0))
        g["threads"] += 1
        for f in FIELDS + ("cpu",):
            g[f] += t[f]
    r["names"] = sorted(groups.items(), key=lambda kv: (-kv[1]["cpu"], kv[0]))
    r["tot"] = tot
    r["attributed"] = tot["utime"] + tot["stime"]
    r["proc_user"] = last["p"][0] - first["p"][0]
    r["proc_sys"] = last["p"][1] - first["p"][1]
    r["proc"] = r["proc_user"] + r["proc_sys"]
    r["back"] = back + (1 if r["proc_user"] < 0 or r["proc_sys"] < 0 else 0)
    r["maxthreads"] = max(len(s["threads"]) for s in S)
    skew = sum(s["q"][0] + s["q"][1] - s["p"][0] - s["p"][1] for s in (first, last))
    r["tol"] = 2 * r["maxthreads"] + skew
    r["tol_run"] = 2 * r["maxthreads"]
    r["unattributed"] = r["proc"] - r["attributed"]
    r["ended"] = sum(1 for t in r["threads"] if t["life"] in ("exited", "transient")) + d["gone"]
    r["life"] = {x: sum(1 for t in r["threads"] if t["life"] == x)
                 for x in ("persistent", "born", "exited", "transient")}
    r["gone"] = d["gone"]
    r["renamed"] = sum(1 for t in r["threads"] if t["names"] > 1)
    if abs(r["unattributed"]) <= r["tol"]:
        r["g_ticks"] = "OK"
    elif r["unattributed"] > 0 and r["ended"] > 0:
        r["g_ticks"] = "WATCH"
    else:
        r["g_ticks"] = "OFF"
    r["run_diff"] = tot["run_ns"] * r["tck"] / 1e9 - r["attributed"]
    r["g_run"] = "OK" if abs(r["run_diff"]) <= r["tol_run"] else "OFF"
    return r


def render(d, r):
    out = ["threadcpu %s" % VERSION]
    if "no_window" in r["unknown"]:
        out.append("window samples=%d complete=no" % r["n"])
        out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))
        return out, 3
    tck, el = r["tck"], r["elapsed_ns"] / 1e9
    sec = lambda ticks: "%.2f" % (ticks / tck)
    ns = lambda v: "%.3f" % (v / 1e9)
    pct = lambda a, b: "%.2f" % (100.0 * a / b) if b else "n/a"
    out.append("window samples=%d elapsed_s=%.3f ledgers=%s clk_tck=%d cpus=%d max_threads=%d" % (
        r["n"], el, "n/a" if r["ledgers"] is None else r["ledgers"], tck, r["cpus"], r["maxthreads"]))
    out.append("container before=%s after=%s" % (d["before"], d["after"]))
    out.append("process user_s=%s sys_s=%s cpu_s=%s cpu_pct=%s capacity_pct=%s ms_per_ledger=%s" % (
        sec(r["proc_user"]), sec(r["proc_sys"]), sec(r["proc"]), pct(r["proc"] / tck, el),
        pct(r["proc"] / tck, el * r["cpus"]),
        "%.1f" % (r["proc"] / tck * 1000 / r["ledgers"]) if r["ledgers"] else "n/a"))
    t = r["tot"]
    out.append("threads user_s=%s sys_s=%s cpu_s=%s run_s=%s wait_s=%s wait_pct=%s slices=%d vol=%d invol=%d" % (
        sec(t["utime"]), sec(t["stime"]), sec(r["attributed"]), ns(t["run_ns"]), ns(t["wait_ns"]),
        pct(t["wait_ns"], t["run_ns"] + t["wait_ns"]), t["slices"], t["vol"], t["invol"]))
    for x in r["threads"]:
        out.append("thread tid=%d start=%d life=%s samples=%d user_s=%s sys_s=%s cpu_s=%s share_pct=%s "
                   "cpu_pct=%s peak_pct=%.2f run_s=%s wait_s=%s wait_pct=%s slices=%d vol=%d invol=%d "
                   "names=%d name=%s" % (
                       x["tid"], x["start"], x["life"], x["samples"], sec(x["utime"]), sec(x["stime"]),
                       sec(x["cpu"]), pct(x["cpu"], r["attributed"]), pct(x["cpu"] / tck, el), x["peak"],
                       ns(x["run_ns"]), ns(x["wait_ns"]), pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]),
                       x["slices"], x["vol"], x["invol"], x["names"], x["name"]))
    for name, g in r["names"]:
        out.append("name threads=%d user_s=%s sys_s=%s cpu_s=%s share_pct=%s run_s=%s wait_s=%s vol=%d "
                   "invol=%d name=%s" % (g["threads"], sec(g["utime"]), sec(g["stime"]), sec(g["cpu"]),
                                         pct(g["cpu"], r["attributed"]), ns(g["run_ns"]), ns(g["wait_ns"]),
                                         g["vol"], g["invol"], name))
    L = r["life"]
    out.append("lifecycle persistent=%d born=%d exited=%d transient=%d gone_lines=%d renamed=%d" % (
        L["persistent"], L["born"], L["exited"], L["transient"], r["gone"], r["renamed"]))
    out.append("reconcile process_ticks=%d attributed_ticks=%d unattributed_ticks=%d tolerance_ticks=%d "
               "ended_threads=%d" % (r["proc"], r["attributed"], r["unattributed"], r["tol"], r["ended"]))
    grades = []
    def check(name, value, grade):
        grades.append(grade)
        out.append("check %s value=%s grade=%s" % (name, value, grade))
    check("complete", "no" if "incomplete" in r["unknown"] else "yes",
          "UNKNOWN" if "incomplete" in r["unknown"] else "OK")
    check("same_process", "no" if "restarted" in r["unknown"] else "yes",
          "UNKNOWN" if "restarted" in r["unknown"] else "OK")
    check("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")
    check("reconcile_ticks", r["unattributed"], r["g_ticks"])
    check("reconcile_run", "%.1f" % r["run_diff"], r["g_run"])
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
