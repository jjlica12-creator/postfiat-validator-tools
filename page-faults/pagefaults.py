#!/usr/bin/env python3
"""page-faults analyzer: reads the text host-collect.sh prints and reports page
faults per thread, per thread name and per ledger, the share of major faults,
reconciliations between the thread, process, cgroup and host counters, and
graded checks. Python 3 standard library only; reads one file, writes stdout.
Use: python3 pagefaults.py collect.txt     Exit 0 OK, 1 WATCH, 2 ALERT, 3 UNKNOWN.
"""
import sys

VERSION = "1.0"
KEYS = ("pgfault", "pgmajfault", "workingset_refault_anon",
        "workingset_refault_file", "pswpin", "thp_fault_alloc")
MEMCG_BATCH = 64            # MEMCG_CHARGE_BATCH: unflushed cgroup updates per CPU
COVERAGE_WATCH_PCT = 5.0    # faults of the process that no listed thread accounts for
MAJOR_WATCH_PER_S = 10.0    # process major faults per second
MAJOR_ALERT_PER_S = 100.0
ORDER = {"OK": 0, "WATCH": 1, "UNKNOWN": 2, "ALERT": 3}
EXIT = {"OK": 0, "WATCH": 1, "ALERT": 2, "UNKNOWN": 3}


def parse(text):
    """Collector text -> dict with header, samples and input problems."""
    r = {"begin": None, "before": None, "after": None, "end": False,
         "samples": [], "bad": 0}
    cur = None
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        try:
            if w[0] == "@begin":
                r["begin"] = dict(x.split("=", 1) for x in w[1:])
            elif w[0] == "@container" and w[1] in ("before", "after"):
                r[w[1]] = " ".join(w[2:])
            elif w[0] == "@sample":
                cur = {"i": int(w[1]), "t_ns": int(w[2].split("=")[1]), "p": None,
                       "q": None, "threads": {}, "gone": 0, "cg": None,
                       "cgn": None, "vm": None, "led": None}
                r["samples"].append(cur)
            elif w[0] == "@end":
                r["end"] = True
            elif cur is None:
                r["bad"] += 1
            elif w[0] == "p":
                cur["p"] = tuple(int(x) for x in w[1:5])
            elif w[0] == "q":
                cur["q"] = tuple(int(x) for x in w[1:5])
            elif w[0] == "t":
                key = (int(w[1]), int(w[2]))
                if key in cur["threads"] or len(w) < 6:
                    r["bad"] += 1
                else:
                    cur["threads"][key] = (int(w[3]), int(w[4]), "_".join(w[5:]))
            elif w[0] == "gone":
                cur["gone"] += 1
            elif w[0] in ("cg", "vm"):
                if w[1:] != ["missing"]:
                    d = dict(x.split("=", 1) for x in w[1:])
                    cur[w[0]] = {k: (int(d[k]) if d.get(k, "-") != "-" else None) for k in KEYS}
            elif w[0] == "cgn":
                if w[1:] != ["missing"]:
                    cur["cgn"] = int(w[1].split("=")[1])
            elif w[0] == "led":
                cur["led"] = int(w[1]) if len(w) > 1 else None
            else:
                r["bad"] += 1
        except (ValueError, IndexError, KeyError):
            r["bad"] += 1
    return r


def pct(a, b):
    return "%.2f" % (a * 100.0 / b) if b else "0.00"


def rate(a, b):
    return "%.3f" % (a / b) if b else "0.000"


def worst(grades):
    g = "OK"
    for x in grades:
        if ORDER[x] > ORDER[g]:
            g = x
    return g


def delta(first, last, key):
    """Counter difference between two dicts, None when either side lacks it."""
    if first is None or last is None or first.get(key) is None or last.get(key) is None:
        return None
    return last[key] - first[key]


def show(v):
    return "-" if v is None else str(v)


def analyze(r):
    out, checks = [], []

    def check(name, value, limit, grade):
        checks.append(grade)
        out.append("check %s value=%s limit=%s grade=%s" % (name, value, limit, grade))

    S = r["samples"]
    complete = (r["begin"] is not None and r["end"] and r["bad"] == 0 and len(S) >= 2
                and all(s["p"] and s["q"] and s["threads"] for s in S))
    if not complete:
        out.append("window samples=%d" % len(S))
        check("input", "begin=%s end=%s bad_lines=%d samples=%d" % (
            "yes" if r["begin"] is not None else "no", "yes" if r["end"] else "no",
            r["bad"], len(S)), "complete,2+_samples", "UNKNOWN")
        out.append("verdict grade=UNKNOWN")
        return out, "UNKNOWN"
    A, Z = S[0], S[-1]
    b = r["begin"]
    cpus = int(b.get("cpus", "1"))
    tol = MEMCG_BATCH * cpus
    el = (Z["q"][3] - A["q"][3]) / 1e9
    leds = (Z["led"] - A["led"]) if A["led"] is not None and Z["led"] is not None else None
    out.append("window samples=%d elapsed_s=%.3f ledgers=%s first_ledger=%s last_ledger=%s kernel=%s page_size=%s cpus=%d" % (
        len(S), el, show(leds), show(A["led"]), show(Z["led"]), b.get("kernel", "-"),
        b.get("page_size", "-"), cpus))
    check("input", "begin=yes end=yes bad_lines=0 samples=%d" % len(S), "complete,2+_samples", "OK")
    same = (r["before"] is not None and r["before"] == r["after"]
            and len(set(s["p"][3] for s in S)) == 1)
    out.append("container before=%s" % show(r["before"]))
    out.append("container after=%s" % show(r["after"]))
    check("container_unchanged", "yes" if same else "no", "same_start_and_restart_count",
          "OK" if same else "UNKNOWN")

    # process
    pmin, pmaj = Z["q"][0] - A["q"][0], Z["q"][1] - A["q"][1]
    pall = pmin + pmaj
    out.append("process min=%d maj=%d faults=%d maj_pct=%s per_s=%s maj_per_s=%s per_ledger=%s threads_first=%d threads_last=%d" % (
        pmin, pmaj, pall, pct(pmaj, pall), rate(pall, el), rate(pmaj, el),
        rate(pall, leds) if leds else "-", A["q"][2], Z["q"][2]))
    out.append("process_counters min_first=%d min_last=%d maj_first=%d maj_last=%d" % (
        A["q"][0], Z["q"][0], A["q"][1], Z["q"][1]))

    # threads
    seen, back = {}, 0          # key -> [first sample index, last sample index, first, last, name]
    for n, s in enumerate(S):
        for key, (mi, ma, name) in s["threads"].items():
            if key not in seen:
                seen[key] = [n, n, (mi, ma), (mi, ma), name]
            else:
                if mi < seen[key][3][0] or ma < seen[key][3][1]:
                    back += 1
                seen[key][1], seen[key][3] = n, (mi, ma)
    last = len(S) - 1
    rows, names, amin, amaj, vmin, vmaj = [], {}, 0, 0, 0, 0
    lives = {"full": 0, "appeared": 0, "vanished": 0, "passing": 0}
    for key in sorted(seen):
        f, l, v0, v1, name = seen[key]
        life = ("full" if f == 0 and l == last else "appeared" if l == last
                else "vanished" if f == 0 else "passing")
        base = v0 if f == 0 else (0, 0)       # a thread born in the window started at 0
        dmi, dma = v1[0] - base[0], v1[1] - base[1]
        if l != last:                         # its counters moved to the process when it exited
            vmin += v1[0]
            vmaj += v1[1]
        lives[life] += 1
        amin += dmi
        amaj += dma
        rows.append((key, name, life, dmi, dma))
        g = names.setdefault(name, [0, 0, 0])
        g[0] += 1
        g[1] += dmi
        g[2] += dma
    for key, name, life, dmi, dma in rows:
        out.append("thread tid=%d start=%d life=%s min=%d maj=%d faults=%d share_pct=%s maj_pct=%s name=%s" % (
            key[0], key[1], life, dmi, dma, dmi + dma, pct(dmi + dma, amin + amaj),
            pct(dma, dmi + dma), name))
    for name in sorted(names, key=lambda x: (-(names[x][1] + names[x][2]), x)):
        c, dmi, dma = names[name]
        out.append("name threads=%d min=%d maj=%d faults=%d share_pct=%s maj_pct=%s per_ledger=%s name=%s" % (
            c, dmi, dma, dmi + dma, pct(dmi + dma, amin + amaj), pct(dma, dmi + dma),
            rate(dmi + dma, leds) if leds else "-", name))
    gone = sum(s["gone"] for s in S)
    out.append("lifecycle full=%d appeared=%d vanished=%d passing=%d gone_lines=%d" % (
        lives["full"], lives["appeared"], lives["vanished"], lives["passing"], gone))
    un = pall - amin - amaj
    out.append("attributed min=%d maj=%d faults=%d unattributed_min=%d unattributed_maj=%d unattributed=%d unattributed_pct=%s" % (
        amin, amaj, amin + amaj, pmin - amin, pmaj - amaj, un, pct(abs(un), pall)))

    # intervals
    for n in range(1, len(S)):
        x, y = S[n - 1], S[n]
        il = (y["led"] - x["led"]) if x["led"] is not None and y["led"] is not None else None
        out.append("interval i=%d s=%.3f ledgers=%s min=%d maj=%d cgroup_pgfault=%s cgroup_pgmajfault=%s" % (
            y["i"], (y["q"][3] - x["q"][3]) / 1e9, show(il), y["q"][0] - x["q"][0],
            y["q"][1] - x["q"][1], show(delta(x["cg"], y["cg"], "pgfault")),
            show(delta(x["cg"], y["cg"], "pgmajfault"))))

    # R1: process counter = live threads + threads that exited
    for c, label, vsum in ((0, "min", vmin), (1, "maj", vmaj)):
        lo = [s["p"][c] - sum(t[c] for t in s["threads"].values()) for s in S]
        hi = [s["q"][c] - sum(t[c] for t in s["threads"].values()) for s in S]
        ok, run = True, lo[0]
        for n in range(len(S)):
            run = max(run, lo[n])
            if run > hi[n]:
                ok = False
        if s_gone(S):
            grade = "UNKNOWN"
        else:
            grade = "OK" if ok and hi[-1] - lo[0] >= vsum else "WATCH"
        out.append("exited_%s first_lo=%d first_hi=%d last_lo=%d last_hi=%d growth_max=%d seen_exit=%d" % (
            label, lo[0], hi[0], lo[-1], hi[-1], hi[-1] - lo[0], vsum))
        check("thread_process_%s" % label, "%d..%d" % (lo[0], hi[-1]) if grade != "UNKNOWN" else "gone_lines",
              "exited_counter_never_falls,growth>=%d" % vsum, grade)
    mono = back == 0 and all(
        S[n]["q"][c] >= S[n - 1]["q"][c] and S[n]["q"][c] >= S[n]["p"][c]
        for n in range(1, len(S)) for c in (0, 1))
    for src in ("cg", "vm"):
        for k in KEYS:
            for n in range(1, len(S)):
                d = delta(S[n - 1][src], S[n][src], k)
                if d is not None and d < 0:
                    mono = False
    check("counters_monotonic", "yes" if mono else "no", "no_counter_falls", "OK" if mono else "UNKNOWN")
    check("coverage", pct(abs(un), pall), "<%.2f" % COVERAGE_WATCH_PCT,
          "OK" if abs(un) * 100.0 < COVERAGE_WATCH_PCT * pall or un == 0 else "WATCH")

    # cgroup and host
    cg = {k: delta(A["cg"], Z["cg"], k) for k in KEYS}
    vm = {k: delta(A["vm"], Z["vm"], k) for k in KEYS}
    procs = [s["cgn"] for s in S if s["cgn"] is not None]
    out.append("cgroup " + " ".join("%s=%s" % (k, show(cg[k])) for k in KEYS)
               + " procs_min=%s procs_max=%s" % (show(min(procs) if procs else None), show(max(procs) if procs else None)))
    out.append("host " + " ".join("%s=%s" % (k, show(vm[k])) for k in KEYS))
    other = cg["pgfault"] - pall if cg["pgfault"] is not None else None
    out.append("reconcile process_faults=%d cgroup_pgfault=%s cgroup_minus_process=%s process_maj=%d cgroup_pgmajfault=%s host_pgfault=%s cgroup_pct_of_host=%s tolerance=%d" % (
        pall, show(cg["pgfault"]), show(other), pmaj, show(cg["pgmajfault"]), show(vm["pgfault"]),
        pct(cg["pgfault"], vm["pgfault"]) if cg["pgfault"] is not None and vm["pgfault"] else "-", tol))
    if cg["pgfault"] is None:
        check("process_cgroup", "-", "process<=cgroup+%d" % tol, "UNKNOWN")
    else:
        check("process_cgroup", "%d<=%d" % (pall, cg["pgfault"]) if pall <= cg["pgfault"] + tol else "%d>%d" % (pall, cg["pgfault"]),
              "process<=cgroup+%d" % tol, "OK" if pall <= cg["pgfault"] + tol else "WATCH")
    for k in ("pgfault", "pgmajfault"):
        if cg[k] is None or vm[k] is None:
            check("cgroup_host_%s" % k, "-", "cgroup<=host+%d" % tol, "UNKNOWN")
        else:
            okk = cg[k] <= vm[k] + tol
            check("cgroup_host_%s" % k, "%d%s%d" % (cg[k], "<=" if okk else ">", vm[k]),
                  "cgroup<=host+%d" % tol, "OK" if okk else "WATCH")
    mps = pmaj / el if el else 0.0
    check("major_rate", rate(pmaj, el), "watch>=%.0f/s,alert>=%.0f/s" % (MAJOR_WATCH_PER_S, MAJOR_ALERT_PER_S),
          "ALERT" if mps >= MAJOR_ALERT_PER_S else "WATCH" if mps >= MAJOR_WATCH_PER_S else "OK")
    if cg["pswpin"] is None:
        check("swap_in", "-", "0_pages", "UNKNOWN")
    else:
        check("swap_in", str(cg["pswpin"]), "0_pages", "OK" if cg["pswpin"] == 0 else "WATCH")
    need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin")
    if any(cg[k] is None for k in need):
        cause = "unknown"
    elif cg["pgmajfault"] == 0 and pmaj == 0:
        cause = "none"
    elif cg["pswpin"] == 0 and cg["workingset_refault_anon"] == 0:
        cause = "file_only"
    else:
        cause = "swap_seen"
    out.append("cause value=%s process_maj=%d cgroup_pgmajfault=%s pswpin=%s refault_anon=%s refault_file=%s" % (
        cause, pmaj, show(cg["pgmajfault"]), show(cg["pswpin"]), show(cg["workingset_refault_anon"]),
        show(cg["workingset_refault_file"])))
    v = worst(checks)
    out.append("verdict grade=%s checks=%d ok=%d watch=%d alert=%d unknown=%d" % (
        v, len(checks), checks.count("OK"), checks.count("WATCH"), checks.count("ALERT"), checks.count("UNKNOWN")))
    return out, v


def s_gone(S):
    """True when a thread exited while a sample was being read."""
    return any(s["gone"] for s in S)


def main(argv):
    if len(argv) != 2:
        print("use: pagefaults.py collect.txt", file=sys.stderr)
        return 3
    with open(argv[1], encoding="utf-8", errors="replace") as f:
        out, v = analyze(parse(f.read()))
    print("pagefaults.py %s" % VERSION)
    print("\n".join(out))
    return EXIT[v]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
