#!/usr/bin/env python3
"""proc-census analyzer: which processes other than the node ran in a validator
container's cgroup, how often they start, how long they live, and how much of
the cgroup's CPU time and page faults is theirs.

Use: python3 proccensus.py collect.txt        (output of host-collect.py)
Exit: 0 verdict OK or WARN, 1 FAIL, 2 UNKNOWN, 3 input not readable.
Python standard library only. NOTE.md explains every figure.
"""
import sys

VERSION = "1"
PCT_LIMIT = 5.0          # a whole-window remainder beyond +-5 % of the cgroup figure is a WARN
ORDER = {"OK": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}


def kv(tokens):
    d = {}
    for t in tokens:
        if "=" in t:
            k, v = t.split("=", 1)
            d[k] = v
    return d


def num(d, k):
    v = None if d is None else d.get(k)
    return int(v) if v is not None and v.isdigit() else None


def add(d, a, b):
    """Sum of two counters of one line, None when either is missing."""
    x, y = num(d, a), num(d, b)
    return None if x is None or y is None else x + y


def sub(a, b):
    return None if a is None or b is None else a - b


def f(x, fmt="%d"):
    return "-" if x is None else fmt % x


def parse(lines):
    D = {"begin": None, "before": None, "after": None, "c": [], "n": [], "h": [],
         "procs": {}, "order": [], "gone": 0, "polls": None, "end": False, "bad": 0}
    for raw in lines:
        w = raw.split()
        if not w:
            continue
        tag = w[0]
        if tag == "@begin":
            D["begin"] = kv(w[1:])
        elif tag == "@container" and len(w) > 1:
            D["before" if w[1] == "before" else "after"] = " ".join(w[2:])
        elif tag == "@polls":
            D["polls"] = kv(w[1:])
        elif tag == "@end":
            D["end"] = True
        elif tag in ("c", "n", "h"):
            D[tag].append(None if "missing" in w[1:] else kv(w[1:]))
        elif tag == "+":
            d = kv(w[1:])
            i = d.get("id")
            if i is None or i in D["procs"]:
                D["bad"] += 1
                continue
            D["procs"][i] = {"plus": d, "comm": d.get("comm", "?"), "kind": None, "endl": None, "ends": 0}
            D["order"].append(i)
        elif tag in ("x", "-", "="):
            d = kv(w[1:])
            p = D["procs"].get(d.get("id"))
            if p is None:
                D["bad"] += 1
            elif tag == "x":
                p["comm"] = d.get("comm", "?")
            else:
                p["ends"] += 1
                p["kind"], p["endl"] = tag, d
        elif tag == "g":
            D["gone"] += 1
    return D


def proc_figures(p, tick):
    """Window figures of one process: CPU ticks, faults, major faults, children's
    CPU ticks and faults, and for a process that started and ended in the window
    the two bounds of its lifetime in ms."""
    a, e = p["plus"], p["endl"]
    pre = a.get("pre") == "1"
    r = {"pre": pre, "cpu": None, "flt": None, "maj": None, "ccpu": None, "cflt": None,
         "lo": None, "hi": None, "polls": num(e, "polls"), "t": num(a, "t_ns")}
    if e is not None:
        for key, x, y in (("cpu", "utime", "stime"), ("flt", "minflt", "majflt"),
                          ("ccpu", "cutime", "cstime"), ("cflt", "cminflt", "cmajflt")):
            last = add(e, x, y)
            first = add(a, x, y) if pre else 0
            r[key] = sub(last, first)
        r["maj"] = sub(num(e, "majflt"), num(a, "majflt") if pre else 0)
    if e is not None and p["kind"] == "-" and not pre and tick is not None:
        age = sub(num(a, "up"), num(a, "start"))
        t, rd, te = num(a, "t_ns"), num(e, "read_ns"), num(e, "t_ns")
        if None not in (age, t, rd, te):
            r["lo"] = age * tick + (rd - t) / 1e6
            r["hi"] = age * tick + (te - t) / 1e6
    return r


def grade(checks, name, g, detail):
    checks.append((name, g, detail))


def analyze(D):
    out, checks = [], []
    B = D["begin"] or {}
    hz = num(B, "hz")
    tick = 1000.0 / hz if hz else None
    C, N, H, P = D["c"], D["n"], D["h"], D["polls"]
    two = len(C) >= 2 and C[0] is not None and C[-1] is not None
    t0 = num(C[0], "t_ns") if two else None
    t1 = num(C[-1], "t_ns") if two else None
    elapsed = (t1 - t0) / 1e9 if t0 is not None and t1 is not None else None
    out.append("proccensus version=%s hz=%s poll_ms=%s" % (VERSION, f(hz), B.get("poll_ms", "-")))
    out.append("window counters=%d elapsed_s=%s polls=%s max_gap_ms=%s late=%s gone=%s read_errors=%s"
               % (len(C), f(elapsed, "%.3f"), f(num(P, "n")), f(num(P, "max_gap_ms")), f(num(P, "late")),
                  f(num(P, "gone")), f(num(P, "read_errors"))))
    out.append("container before=%s" % (D["before"] or "-").replace(" ", ","))
    out.append("container after=%s" % (D["after"] or "-").replace(" ", ","))

    # --- processes
    F = {i: proc_figures(D["procs"][i], tick) for i in D["order"]}
    started = [i for i in D["order"] if not F[i]["pre"]]
    ended = [i for i in D["order"] if D["procs"][i]["kind"] == "-"]
    alive = [i for i in D["order"] if D["procs"][i]["kind"] == "="]
    out.append("procs seen=%d pre=%d started=%d ended=%d alive_end=%d unresolved=%d glimpsed=%d"
               % (len(D["order"]), len(D["order"]) - len(started), len(started), len(ended), len(alive),
                  len(D["order"]) - len(ended) - len(alive), D["gone"]))
    for i in D["order"]:
        p, r = D["procs"][i], F[i]
        a = p["plus"]
        out.append("proc id=%s comm=%s first=%s pcomm=%s prel=%s argc=%s pre=%d end=%s polls=%s cpu_ticks=%s faults=%s majflt=%s life_lo_ms=%s life_hi_ms=%s"
                   % (i, p["comm"], a.get("comm", "?"), a.get("pcomm", "?"), a.get("prel", "?"), a.get("argc", "-"),
                      1 if r["pre"] else 0, {"-": "ended", "=": "alive", None: "open"}[p["kind"]],
                      f(r["polls"]), f(r["cpu"]), f(r["flt"]), f(r["maj"]), f(r["lo"], "%.1f"), f(r["hi"], "%.1f")))
    names = {}
    for i in D["order"]:
        names.setdefault(D["procs"][i]["comm"], []).append(i)
    for nm in sorted(names):
        ids = names[nm]
        st = [i for i in ids if not F[i]["pre"]]
        his = sorted(F[i]["hi"] for i in ids if F[i]["hi"] is not None)
        los = [F[i]["lo"] for i in ids if F[i]["lo"] is not None]
        pl = [F[i]["polls"] for i in ids if F[i]["polls"] is not None]
        cpu = [F[i]["cpu"] for i in ids]
        flt = [F[i]["flt"] for i in ids]
        out.append("name comm=%s n=%d pre=%d started=%d ended=%d per_min=%s polls_min=%s polls_max=%s life_lo_min_ms=%s life_hi_med_ms=%s life_hi_max_ms=%s cpu_ticks=%s faults=%s"
                   % (nm, len(ids), len(ids) - len(st), len(st), len([i for i in ids if i in ended]),
                      f(len(st) * 60.0 / elapsed if elapsed else None, "%.3f"),
                      f(min(pl) if pl else None), f(max(pl) if pl else None),
                      f(min(los) if los else None, "%.1f"),
                      f(his[(len(his) - 1) // 2] if his else None, "%.1f"),
                      f(his[-1] if his else None, "%.1f"),
                      f(None if None in cpu else sum(cpu)), f(None if None in flt else sum(flt))))
    par = {}
    for i in D["order"]:
        a = D["procs"][i]["plus"]
        k = (a.get("prel", "?"), a.get("pcomm", "?"))
        par[k] = par.get(k, 0) + 1
    for k in sorted(par):
        out.append("parent prel=%s pcomm=%s n=%d" % (k[0], k[1], par[k]))

    # --- per-interval figures (between two counter lines)
    def d_c(i, j, key):
        return sub(num(C[j], key), num(C[i], key)) if C[i] is not None and C[j] is not None else None

    def d_n(L, i, j, x, y):
        if i >= len(L) or j >= len(L) or L[i] is None or L[j] is None:
            return None
        return sub(add(L[j], x, y), add(L[i], x, y))

    def ms(ticks):
        return None if ticks is None or tick is None else ticks * tick

    def usec_ms(u):
        return None if u is None else u / 1000.0

    quiet_rem_f, quiet_rem_c, busy_per = [], [], []
    minutes_known = True
    for i in range(len(C) - 1):
        ta = num(C[i], "t_ns") if C[i] is not None else None
        tb = num(C[i + 1], "t_ns") if C[i + 1] is not None else None
        lastiv = i == len(C) - 2
        ids = [k for k in started if ta is not None and tb is not None and F[k]["t"] is not None
               and F[k]["t"] >= ta and (F[k]["t"] < tb or lastiv)]
        if ta is None or tb is None:
            ids = None
        s_cpu = None if ids is None or any(F[k]["cpu"] is None for k in ids) else sum(F[k]["cpu"] for k in ids)
        s_flt = None if ids is None or any(F[k]["flt"] is None for k in ids) else sum(F[k]["flt"] for k in ids)
        cg_c, nd_c = usec_ms(d_c(i, i + 1, "usage_usec")), ms(d_n(N, i, i + 1, "utime", "stime"))
        cg_f, nd_f = d_c(i, i + 1, "pgfault"), d_n(N, i, i + 1, "minflt", "majflt")
        rem_c = sub(sub(cg_c, nd_c), ms(s_cpu))
        rem_f = sub(sub(cg_f, nd_f), s_flt)
        if rem_f is None or rem_c is None:
            minutes_known = False
        elif not ids:
            quiet_rem_f.append(rem_f)
            quiet_rem_c.append(rem_c)
        else:
            busy_per.append(rem_f / float(len(ids)))
        out.append("minute i=%d starts=%s cg_cpu_ms=%s node_cpu_ms=%s started_cpu_ms=%s rem_cpu_ms=%s cg_faults=%s node_faults=%s started_faults=%s rem_faults=%s"
                   % (i + 1, f(None if ids is None else len(ids)), f(cg_c, "%.3f"), f(nd_c, "%.3f"), f(ms(s_cpu), "%.3f"),
                      f(rem_c, "%.3f"), f(cg_f), f(nd_f), f(s_flt), f(rem_f)))

    # --- whole window
    last = len(C) - 1
    allcpu = [F[i]["cpu"] for i in D["order"]]
    allflt = [F[i]["flt"] for i in D["order"]]
    allmaj = [F[i]["maj"] for i in D["order"]]
    o_cpu = None if None in allcpu else ms(sum(allcpu))
    o_flt = None if None in allflt else sum(allflt)
    o_maj = None if None in allmaj else sum(allmaj)
    cg_c = usec_ms(d_c(0, last, "usage_usec")) if two else None
    nd_c = ms(d_n(N, 0, last, "utime", "stime")) if two and len(N) == len(C) else None
    cg_f = d_c(0, last, "pgfault") if two else None
    nd_f = d_n(N, 0, last, "minflt", "majflt") if two and len(N) == len(C) else None
    cg_m = d_c(0, last, "pgmajfault") if two else None
    nd_m = sub(num(N[last], "majflt"), num(N[0], "majflt")) if two and len(N) == len(C) and N[0] and N[last] else None
    rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(sub(cg_f, nd_f), o_flt), sub(sub(cg_m, nd_m), o_maj)

    def pct(r, total):
        return None if r is None or not total else r * 100.0 / total

    out.append("recon what=cpu_ms cgroup=%s node=%s others=%s remainder=%s remainder_pct=%s"
               % (f(cg_c, "%.3f"), f(nd_c, "%.3f"), f(o_cpu, "%.3f"), f(rem_c, "%.3f"), f(pct(rem_c, cg_c), "%.2f")))
    out.append("recon what=faults cgroup=%s node=%s others=%s remainder=%s remainder_pct=%s"
               % (f(cg_f), f(nd_f), f(o_flt), f(rem_f), f(pct(rem_f, cg_f), "%.2f")))
    out.append("recon what=majfaults cgroup=%s node=%s others=%s remainder=%s" % (f(cg_m), f(nd_m), f(o_maj), f(rem_m)))

    # --- counters of children that were waited for (reaped) in the window
    sh_c = d_n(H, 0, last, "cutime", "cstime") if two and len(H) == len(C) else None
    sh_f = d_n(H, 0, last, "cminflt", "cmajflt") if two and len(H) == len(C) else None
    out.append("reaped who=shim cpu_ms=%s faults=%s" % (f(ms(sh_c), "%.3f"), f(sh_f)))
    out.append("reaped who=node cpu_ms=%s faults=%s"
               % (f(ms(d_n(N, 0, last, "cutime", "cstime")) if two and len(N) == len(C) else None, "%.3f"),
                  f(d_n(N, 0, last, "cminflt", "cmajflt") if two and len(N) == len(C) else None)))
    cc = [F[i]["ccpu"] for i in D["order"]]
    cf = [F[i]["cflt"] for i in D["order"]]
    out.append("reaped who=seen cpu_ms=%s faults=%s" % (f(None if None in cc else ms(sum(cc)), "%.3f"),
                                                         f(None if None in cf else sum(cf))))
    outs = [i for i in ended if D["procs"][i]["plus"].get("prel") == "out" and not F[i]["pre"]]
    so_c = None if any(F[i]["cpu"] is None for i in outs) else sum(F[i]["cpu"] for i in outs)
    so_f = None if any(F[i]["flt"] is None for i in outs) else sum(F[i]["flt"] for i in outs)
    out.append("cover out_ended=%d seen_cpu_ms=%s seen_faults=%s shim_cpu_ms=%s shim_faults=%s faults_pct=%s"
               % (len(outs), f(ms(so_c), "%.3f"), f(so_f), f(ms(sh_c), "%.3f"), f(sh_f), f(pct(so_f, sh_f), "%.2f")))

    # --- what polling can have missed
    single = len([i for i in ended if F[i]["polls"] == 1])
    sflt = [F[i]["flt"] for i in started if F[i]["flt"] is not None]
    smallest = min(sflt) if sflt else None
    out.append("bound poll_ms=%s max_gap_ms=%s single_poll=%d smallest_started_faults=%s quiet_minutes=%d quiet_max_rem_faults=%s quiet_max_rem_cpu_ms=%s busy_minutes=%d busy_rem_faults_per_start_min=%s busy_rem_faults_per_start_max=%s"
               % (B.get("poll_ms", "-"), f(num(P, "max_gap_ms")), single, f(smallest), len(quiet_rem_f),
                  f(max(quiet_rem_f) if quiet_rem_f else None), f(max(quiet_rem_c) if quiet_rem_c else None, "%.3f"),
                  len(busy_per), f(min(busy_per) if busy_per else None, "%.1f"), f(max(busy_per) if busy_per else None, "%.1f")))
    okc = [c for c in C if c is not None]
    pids = [num(c, "pids") for c in okc if num(c, "pids") is not None]
    thr = [num(n, "threads") for n in N if n is not None and num(n, "threads") is not None]
    pk0, pk1 = (num(C[0], "peak"), num(C[-1], "peak")) if two else (None, None)
    out.append("host forks=%s pids_min=%s pids_max=%s peak_first=%s peak_last=%s node_threads_min=%s node_threads_max=%s"
               % (f(d_c(0, last, "forks") if two else None), f(min(pids) if pids else None), f(max(pids) if pids else None),
                  f(pk0), f(pk1), f(min(thr) if thr else None), f(max(thr) if thr else None)))

    # --- checks
    b, a = D["before"], D["after"]
    if not b or not a or "missing" in (b, a) or not D["end"]:
        grade(checks, "container_unchanged", "UNKNOWN", "a container line or the end line is missing")
    elif b == a:
        grade(checks, "container_unchanged", "OK", "StartedAt and RestartCount equal before and after")
    else:
        grade(checks, "container_unchanged", "FAIL", "the container lines differ")
    if P is None or None in (num(P, "n"), num(P, "late"), num(P, "read_errors")):
        grade(checks, "polling", "UNKNOWN", "no polls line")
    elif num(P, "late") == 0 and num(P, "read_errors") == 0:
        grade(checks, "polling", "OK", "no gap over twice the interval and no failed read of cgroup.procs")
    else:
        grade(checks, "polling", "WARN", "late=%d read_errors=%d" % (num(P, "late"), num(P, "read_errors")))
    if P is None and not D["order"]:
        grade(checks, "resolved", "UNKNOWN", "no polls line and no process line")
    elif D["bad"] or any(D["procs"][i]["ends"] != 1 for i in D["order"]):
        grade(checks, "resolved", "FAIL", "a process line without exactly one end line, or an end line without a process")
    else:
        grade(checks, "resolved", "OK", "every process seen has exactly one end line")
    if rem_c is None:
        grade(checks, "cpu_recon", "UNKNOWN", "a cgroup, node or process CPU figure is missing")
    else:
        p = pct(rem_c, cg_c)
        grade(checks, "cpu_recon", "OK" if p is not None and abs(p) <= PCT_LIMIT else "WARN",
              "remainder %s %% of the cgroup's CPU time" % f(p, "%.2f"))
    if rem_f is None:
        grade(checks, "fault_recon", "UNKNOWN", "a cgroup, node or process fault figure is missing")
    else:
        p = pct(rem_f, cg_f)
        grade(checks, "fault_recon", "OK" if p is not None and abs(p) <= PCT_LIMIT else "WARN",
              "remainder %s %% of the cgroup's page faults" % f(p, "%.2f"))
    if not minutes_known or not quiet_rem_f or smallest is None:
        grade(checks, "missed_bound", "UNKNOWN", "needs every interval's figures, one interval without a start and one started process")
    elif max(quiet_rem_f) < smallest:
        grade(checks, "missed_bound", "OK", "no interval without a start has a fault remainder as large as the smallest process seen")
    else:
        grade(checks, "missed_bound", "WARN", "an interval without a start has a fault remainder of %d, the smallest process seen took %d"
              % (max(quiet_rem_f), smallest))
    if sh_f is None or so_f is None:
        grade(checks, "shim_cover", "UNKNOWN", "the shim's counters or a seen process's counters are missing")
    elif so_f <= sh_f:
        grade(checks, "shim_cover", "OK", "faults of the ended outside-started processes seen do not exceed what the shim collected")
    else:
        grade(checks, "shim_cover", "WARN", "seen %d faults, the shim collected %d" % (so_f, sh_f))
    if pk0 is None or pk1 is None:
        grade(checks, "pids_peak", "UNKNOWN", "pids.peak is missing")
    elif pk0 == pk1:
        grade(checks, "pids_peak", "OK", "pids.peak did not move")
    else:
        grade(checks, "pids_peak", "WARN", "pids.peak rose from %d to %d" % (pk0, pk1))
    worst = "OK"
    for name, g, detail in checks:
        out.append("check name=%s grade=%s detail: %s" % (name, g, detail))
        if ORDER[g] > ORDER[worst]:
            worst = g
    out.append("verdict %s" % worst)
    return out, worst


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(__doc__)
        return 3
    try:
        with open(argv[1], encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as e:
        sys.stderr.write("cannot read %s: %s\n" % (argv[1], e))
        return 3
    out, worst = analyze(parse(lines))
    print("\n".join(out))
    return {"OK": 0, "WARN": 0, "FAIL": 1, "UNKNOWN": 2}[worst]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
