#!/usr/bin/env python3
"""cpu-wait: did the threads of a process wait for a CPU between the first and
last sample of a host-collect.sh run, and was it run-queue delay, cgroup
throttling, CPU pressure or stolen time. Python 3 standard library only.

Use: python3 cpuwait.py collect.txt
Exit: 0 OK, 1 WATCH, 3 UNKNOWN (see NOTE.md section 4).
"""
import sys

VERSION = "1.0"
FIELDS = ("utime", "stime", "run_ns", "wait_ns", "slices", "vol", "invol")
HST = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
CG = ("usage_usec", "nr_periods", "nr_throttled", "throttled_usec")
RANK = {"OK": 0, "WATCH": 1, "UNKNOWN": 3}
# The limits are this tool's own (NOTE.md section 4); a value at the limit is WATCH.
LIM = {"wait_share": 10.0,      # process: waiting as % of running plus waiting
       "thread_wait": 20.0,     # thread: the same share for one thread ...
       "thread_floor": 0.1,     # ... counted only if it waited this % of the window
       "slice_us": 1000.0,      # process: mean wait per turn on a CPU, microseconds
       "involuntary": 50.0,     # process: involuntary switches as % of all switches
       "pressure": 5.0,         # cgroup and host: PSI "some" time as % of the window
       "steal": 2.0,            # host: stolen time as % of all CPU time
       "cgroup_other": 5.0}     # cgroup CPU time not used by the process, % of cgroup


def kvints(words, need):
    d = dict(x.split("=", 1) for x in words)
    return {k: int(d[k]) for k in need}


def parse(text):
    """Text of collect.txt -> dict with header, samples and counts."""
    d = {"head": {}, "before": None, "after": None, "cgroup": None, "samples": [],
         "end": False, "unreadable": 0, "gone": 0}
    cur = None
    for line in text.splitlines():
        if not line.strip():
            continue
        w = line.split()
        miss = w[-1] == "missing"
        try:
            if w[0] == "@begin":
                d["head"] = dict(x.split("=", 1) for x in w[1:])
            elif w[0] == "@container" and w[1] in ("before", "after"):
                d[w[1]] = " ".join(w[2:])
            elif w[0] == "@cgroup":
                if not miss:
                    c = dict(x.split("=", 1) for x in w[1:])
                    d["cgroup"] = {"max": c["max"], "weight": int(c["weight"])}
            elif w[0] == "@sample":
                cur = {"i": int(w[1]), "t_ns": int(w[2].split("=", 1)[1]), "p": None,
                       "q": None, "led": None, "threads": {}, "order": [], "cg": None,
                       "cgn": None, "psi_cgroup": None, "psi_host": None, "hst": None,
                       "load": None}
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
            elif w[0] == "cg":
                cur["cg"] = None if miss else kvints(w[1:], CG)
            elif w[0] == "cgn":
                cur["cgn"] = None if miss else kvints(w[1:], ("procs", "threads"))
            elif w[0] == "psi" and w[1] in ("cgroup", "host"):
                cur["psi_" + w[1]] = None if miss else kvints(w[2:], ("some", "full"))
            elif w[0] == "hst":
                cur["hst"] = None if miss else kvints(w[1:], HST)
            elif w[0] == "load":
                cur["load"] = None if miss else float(w[1])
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
        except (ValueError, IndexError, KeyError):
            d["unreadable"] += 1
    return d


def label(names):
    """The name seen in most samples; the earliest seen wins a tie."""
    best = None
    for n in names:
        if best is None or names.count(n) > names.count(best):
            best = n
    return best


def diff(a, b, fields):
    """b - a for two samples of one source; None when either is missing or a
    counter went backwards."""
    if a is None or b is None:
        return None
    out = {f: b[f] - a[f] for f in fields}
    return None if min(out.values()) < 0 else out


def at_least(part, whole, limit_pct):
    """True when part is limit_pct percent of whole or more."""
    return part * 100 >= limit_pct * whole


def tgrade(run_ns, wait_ns, elapsed_ns, back):
    """Grade of one thread: WATCH needs both the share and the floor."""
    if back:
        return "UNKNOWN"
    if (at_least(wait_ns, elapsed_ns, LIM["thread_floor"])
            and at_least(wait_ns, run_ns + wait_ns, LIM["thread_wait"])):
        return "WATCH"
    return "OK"


def analyze(d):
    """Parsed data -> result dict (figures as integers; printing rounds)."""
    S = d["samples"]
    r = {"unknown": [], "threads": [], "names": [], "n": len(S), "intervals": []}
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
    el = r["elapsed_ns"] = last["t_ns"] - first["t_ns"]
    if el <= 0:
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
    iv = [[0, 0] for _ in S[1:]]            # per interval: run_ns, wait_ns
    for k in keys:
        seen = [(i, s["threads"][k]) for i, s in enumerate(S) if k in s["threads"]]
        tback = 0
        for (_, a), (_, b) in zip(seen, seen[1:]):
            tback += sum(1 for x, y in zip(a[0], b[0]) if y < x)
        back += tback
        in_first, in_last = k in first["threads"], k in last["threads"]
        base = seen[0][1][0] if in_first else (0,) * 7
        delta = dict(zip(FIELDS, (y - x for x, y in zip(base, seen[-1][1][0]))))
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
            iv[j - 1][0] += now[2] - was[2]
            iv[j - 1][1] += now[3] - was[3]
        names = [x[1][1] for x in seen]
        life = {(True, True): "persistent", (False, True): "born",
                (True, False): "exited", (False, False): "transient"}[(in_first, in_last)]
        t = {"tid": k[0], "start": k[1], "life": life, "samples": len(seen),
             "name": label(names)}
        t.update(delta)
        t["grade"] = tgrade(t["run_ns"], t["wait_ns"], el, tback)
        r["threads"].append(t)
        for f in FIELDS:
            tot[f] += delta[f]
    r["threads"].sort(key=lambda t: (-t["wait_ns"], t["tid"]))
    groups = {}
    for t in r["threads"]:
        g = groups.setdefault(t["name"], dict.fromkeys(("run_ns", "wait_ns", "slices", "threads"), 0))
        g["threads"] += 1
        for f in ("run_ns", "wait_ns", "slices"):
            g[f] += t[f]
    r["names"] = sorted(groups.items(), key=lambda kv: (-kv[1]["wait_ns"], kv[0]))
    r["tot"] = tot
    r["attributed"] = tot["utime"] + tot["stime"]
    r["proc"] = last["p"][0] + last["p"][1] - first["p"][0] - first["p"][1]
    r["back"] = back + (1 if last["p"][0] < first["p"][0] or last["p"][1] < first["p"][1] else 0)
    r["maxthreads"] = max(len(s["threads"]) for s in S)
    r["skew"] = sum(s["q"][0] + s["q"][1] - s["p"][0] - s["p"][1] for s in (first, last))
    r["tol"] = 2 * r["maxthreads"] + r["skew"]
    r["tol_run"] = 2 * r["maxthreads"]
    r["unattributed"] = r["proc"] - r["attributed"]
    r["run_diff"] = tot["run_ns"] * r["tck"] / 1e9 - r["attributed"]
    r["ended"] = sum(1 for t in r["threads"] if t["life"] in ("exited", "transient")) + d["gone"]
    r["life"] = {x: sum(1 for t in r["threads"] if t["life"] == x)
                 for x in ("persistent", "born", "exited", "transient")}
    r["gone"] = d["gone"]
    r["waiting"] = sum(1 for t in r["threads"] if t["grade"] == "WATCH")
    for j in range(1, len(S)):
        dt = S[j]["t_ns"] - S[j - 1]["t_ns"]
        p = diff(S[j - 1]["psi_cgroup"], S[j]["psi_cgroup"], ("some",))
        r["intervals"].append({"i": j, "dt": dt, "run": iv[j - 1][0], "wait": iv[j - 1][1],
                               "psi": None if p is None else p["some"]})
    r["cg"] = diff(first["cg"], last["cg"], CG)
    r["quota"] = d["cgroup"]
    r["psi_cgroup"] = diff(first["psi_cgroup"], last["psi_cgroup"], ("some", "full"))
    r["psi_host"] = diff(first["psi_host"], last["psi_host"], ("some", "full"))
    r["hst"] = diff(first["hst"], last["hst"], HST)
    r["hst_total"] = sum(r["hst"].values()) if r["hst"] else 0
    cgn = [s["cgn"] for s in S if s["cgn"] is not None]
    r["cgn"] = None if not cgn else tuple(
        f(c[k] for c in cgn) for k in ("procs", "threads") for f in (min, max))
    loads = [s["load"] for s in S if s["load"] is not None]
    r["load"] = (first["load"], last["load"], max(loads)) if None not in (first["load"], last["load"]) else None
    if r["cg"] is not None:
        r["proc_usec"] = r["proc"] * 1000000 // r["tck"]
        r["other_usec"] = r["cg"]["usage_usec"] - r["proc_usec"]
        r["tol_usec"] = (4 + r["skew"]) * 1000000 // r["tck"]
    return r


def grades(r):
    """Result dict -> list of (check, value text, grade, limit text)."""
    t, el, out = r["tot"], r["elapsed_ns"], []
    pct = lambda a, b: "%.2f" % (100.0 * a / b)
    def add(name, value, grade, limit="-"):
        out.append((name, value, grade, limit))
    def lim(key, known, part, whole):
        if not known:
            return "UNKNOWN"
        return "WATCH" if at_least(part, whole, LIM[key]) else "OK"
    inc, res = "incomplete" in r["unknown"], "restarted" in r["unknown"]
    add("complete", "no" if inc else "yes", "UNKNOWN" if inc else "OK")
    add("same_process", "no" if res else "yes", "UNKNOWN" if res else "OK")
    add("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")
    busy = t["run_ns"] + t["wait_ns"]
    add("wait_share", pct(t["wait_ns"], busy) if busy > 0 else "n/a",
        lim("wait_share", busy > 0, t["wait_ns"], busy), "%.1f" % LIM["wait_share"])
    add("wait_per_slice", "%.1f" % (t["wait_ns"] / 1000 / t["slices"]) if t["slices"] > 0 else "n/a",
        lim("slice_us", t["slices"] > 0, t["wait_ns"], t["slices"] * 100000), "%.1f" % LIM["slice_us"])
    add("threads_waiting", r["waiting"], "WATCH" if r["waiting"] else "OK",
        "%.1f/%.1f" % (LIM["thread_wait"], LIM["thread_floor"]))
    sw = t["vol"] + t["invol"]
    add("involuntary", pct(t["invol"], sw) if sw > 0 else "n/a",
        lim("involuntary", sw > 0, t["invol"], sw), "%.1f" % LIM["involuntary"])
    cg = r["cg"]
    if cg is None or r["quota"] is None:
        add("throttling", "n/a", "UNKNOWN", "0")
    else:
        add("throttling", cg["nr_throttled"],
            "WATCH" if cg["nr_throttled"] > 0 or cg["throttled_usec"] > 0 else "OK", "0")
    for scope in ("cgroup", "host"):
        p = r["psi_" + scope]
        add("pressure_" + scope, pct(p["some"] * 1000, el) if p else "n/a",
            lim("pressure", p is not None, p["some"] * 1000 if p else 0, el), "%.1f" % LIM["pressure"])
    h, ht = r["hst"], r["hst_total"]
    add("steal", pct(h["steal"], ht) if ht > 0 else "n/a",
        lim("steal", ht > 0, h["steal"] if h else 0, ht), "%.1f" % LIM["steal"])
    add("reconcile_run", "%.1f" % r["run_diff"],
        "OK" if abs(r["run_diff"]) <= r["tol_run"] else "UNKNOWN", "%d" % r["tol_run"])
    add("reconcile_process", r["unattributed"],
        "OK" if abs(r["unattributed"]) <= r["tol"] else "UNKNOWN", "%d" % r["tol"])
    if cg is None or cg["usage_usec"] <= 0 or r["other_usec"] < -r["tol_usec"]:
        add("cgroup_other", "n/a" if cg is None or cg["usage_usec"] <= 0 else pct(r["other_usec"], cg["usage_usec"]),
            "UNKNOWN", "%.1f" % LIM["cgroup_other"])
    else:
        add("cgroup_other", pct(r["other_usec"], cg["usage_usec"]),
            lim("cgroup_other", True, r["other_usec"], cg["usage_usec"]), "%.1f" % LIM["cgroup_other"])
    return out


def render(d, r):
    out = ["cpuwait %s" % VERSION]
    if "no_window" in r["unknown"]:
        out.append("window samples=%d complete=no" % r["n"])
        out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))
        return out, 3
    tck, el, t = r["tck"], r["elapsed_ns"], r["tot"]
    ns = lambda v: "%.3f" % (v / 1e9)
    us = lambda v: "%.3f" % (v / 1e6)
    pct = lambda a, b: "%.2f" % (100.0 * a / b) if b else "n/a"
    per = lambda a, b: "%.1f" % (a / b) if b else "n/a"
    out.append("window samples=%d elapsed_s=%.3f ledgers=%s clk_tck=%d cpus=%d max_threads=%d" % (
        r["n"], el / 1e9, "n/a" if r["ledgers"] is None else r["ledgers"], tck, r["cpus"], r["maxthreads"]))
    out.append("container before=%s after=%s" % (d["before"], d["after"]))
    q, n = r["quota"], r["cgn"]
    out.append("cgroup quota=%s weight=%s procs=%s threads=%s" % (
        "n/a" if q is None else ("none" if q["max"].startswith("max") else q["max"].replace(",", "/")),
        "n/a" if q is None else q["weight"],
        "n/a" if n is None else "%d-%d" % n[0:2], "n/a" if n is None else "%d-%d" % n[2:4]))
    L = r["ledgers"]
    out.append("process cpu_s=%.2f run_s=%s wait_s=%s wait_pct=%s window_pct=%.3f slices=%d "
               "wait_us_per_slice=%s vol=%d invol=%d invol_pct=%s vol_per_ledger=%s invol_per_ledger=%s" % (
                   r["proc"] / tck, ns(t["run_ns"]), ns(t["wait_ns"]),
                   pct(t["wait_ns"], t["run_ns"] + t["wait_ns"]), 100.0 * t["wait_ns"] / el, t["slices"],
                   per(t["wait_ns"] / 1000, t["slices"]), t["vol"], t["invol"],
                   pct(t["invol"], t["vol"] + t["invol"]), per(t["vol"], L), per(t["invol"], L)))
    for x in r["threads"]:
        out.append("thread tid=%d start=%d life=%s samples=%d run_s=%s wait_s=%s wait_pct=%s "
                   "wait_share_pct=%s slices=%d wait_us_per_slice=%s vol=%d invol=%d invol_pct=%s "
                   "sw_per_ledger=%s grade=%s name=%s" % (
                       x["tid"], x["start"], x["life"], x["samples"], ns(x["run_ns"]), ns(x["wait_ns"]),
                       pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]), pct(x["wait_ns"], t["wait_ns"]),
                       x["slices"], per(x["wait_ns"] / 1000, x["slices"]), x["vol"], x["invol"],
                       pct(x["invol"], x["vol"] + x["invol"]), per(x["vol"] + x["invol"], L),
                       x["grade"], x["name"]))
    for name, g in r["names"]:
        out.append("name threads=%d run_s=%s wait_s=%s wait_pct=%s wait_share_pct=%s slices=%d "
                   "wait_us_per_slice=%s name=%s" % (
                       g["threads"], ns(g["run_ns"]), ns(g["wait_ns"]),
                       pct(g["wait_ns"], g["run_ns"] + g["wait_ns"]), pct(g["wait_ns"], t["wait_ns"]),
                       g["slices"], per(g["wait_ns"] / 1000, g["slices"]), name))
    for x in r["intervals"]:
        out.append("interval i=%d elapsed_s=%.3f run_s=%s wait_s=%s wait_pct=%s psi_cgroup_some_pct=%s" % (
            x["i"], x["dt"] / 1e9, ns(x["run"]), ns(x["wait"]), pct(x["wait"], x["run"] + x["wait"]),
            "n/a" if x["psi"] is None else pct(x["psi"] * 1000, x["dt"])))
    c = r["cg"]
    out.append("throttle periods=%s throttled=%s throttled_s=%s" % (
        ("n/a",) * 3 if c is None else (c["nr_periods"], c["nr_throttled"], us(c["throttled_usec"]))))
    for scope in ("cgroup", "host"):
        p = r["psi_" + scope]
        out.append("pressure scope=%s some_s=%s some_pct=%s full_s=%s full_pct=%s" % (
            (scope,) + (("n/a",) * 4 if p is None else (
                us(p["some"]), pct(p["some"] * 1000, el), us(p["full"]), pct(p["full"] * 1000, el)))))
    h, ht, lo = r["hst"], r["hst_total"], r["load"]
    out.append("host busy_pct=%s steal_pct=%s iowait_pct=%s load1_first=%s load1_last=%s load1_max=%s" % (
        (("n/a",) * 3 if not ht else (pct(ht - h["idle"] - h["iowait"], ht), pct(h["steal"], ht),
                                      pct(h["iowait"], ht)))
        + (("n/a",) * 3 if lo is None else tuple("%.2f" % v for v in lo))))
    L2 = r["life"]
    out.append("lifecycle persistent=%d born=%d exited=%d transient=%d gone_lines=%d" % (
        L2["persistent"], L2["born"], L2["exited"], L2["transient"], r["gone"]))
    out.append("reconcile process_ticks=%d attributed_ticks=%d unattributed_ticks=%d tolerance_ticks=%d "
               "ended_threads=%d run_ticks=%.1f" % (r["proc"], r["attributed"], r["unattributed"], r["tol"],
                                                    r["ended"], t["run_ns"] * tck / 1e9))
    out.append("reconcile_cgroup cgroup_s=%s process_s=%s other_s=%s tolerance_s=%s" % (
        ("n/a",) * 4 if c is None else (us(c["usage_usec"]), us(r["proc_usec"]), us(r["other_usec"]),
                                        us(r["tol_usec"]))))
    worst = "OK"
    for name, value, grade, limit in grades(r):
        out.append("check %s value=%s limit=%s grade=%s" % (name, value, limit, grade))
        if RANK[grade] > RANK[worst]:
            worst = grade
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
