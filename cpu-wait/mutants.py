#!/usr/bin/env python3
"""Error injection for cpuwait.py and host-collect.sh: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Use: python3 mutants.py     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "cpuwait.py", "host-collect.sh"
M = [  # file, text (must occur exactly once), replacement
    # reading the collector's text
    (PY, 'miss = w[-1] == "missing"', 'miss = False'),
    (PY, 'd[w[1]] = " ".join(w[2:])', 'd[w[1]] = w[2]'),
    (PY, '"weight": int(c["weight"])}', '"weight": int(c.get("weight", 0))}'),
    (PY, 'elif w[0] == "p" and len(w) == 5:', 'elif w[0] == "p" and len(w) >= 5:'),
    (PY, 'elif w[0] == "q" and len(w) == 5:', 'elif w[0] == "q" and len(w) >= 5:'),
    (PY, 'cur["led"] = int(w[1]) if len(w) == 2 else None', 'cur["led"] = int(w[1]) if len(w) == 2 else 0'),
    (PY, 'elif w[0] == "gone" and len(w) == 2:', 'elif w[0] == "gone":'),
    (PY, 'd["gone"] += 1', 'd["gone"] += 0'),
    (PY, 'cur["cg"] = None if miss else kvints(w[1:], CG)', 'cur["cg"] = kvints(w[1:], CG)'),
    (PY, 'cur["cgn"] = None if miss else kvints(', 'cur["cgn"] = kvints('),
    (PY, 'elif w[0] == "psi" and w[1] in ("cgroup", "host"):', 'elif w[0] == "psi":'),
    (PY, 'cur["psi_" + w[1]] = None if miss', 'cur["psi_host"] = None if miss'),
    (PY, 'cur["hst"] = None if miss else kvints(w[1:], HST)', 'cur["hst"] = kvints(w[1:], HST)'),
    (PY, 'cur["load"] = None if miss else float(w[1])', 'cur["load"] = None if miss else float(w[2])'),
    (PY, 'elif w[0] == "t" and len(w) >= 11:', 'elif w[0] == "t" and len(w) >= 10:'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if min(vals) < 0:'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if key in cur["threads"]:'),
    (PY, '" ".join(w[10:]))', 'w[10])'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) >= names.count(best)'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) < names.count(best)'),
    (PY, 'return None if min(out.values()) < 0 else out', 'return out'),
    (PY, 'return None if min(out.values()) < 0 else out', 'return None if min(out.values()) <= 0 else out'),
    # limits
    (PY, 'return part * 100 >= limit_pct * whole', 'return part * 100 > limit_pct * whole'),
    (PY, 'return part * 100 >= limit_pct * whole', 'return part * 10 >= limit_pct * whole'),
    (PY, '    if back:\n        return "UNKNOWN"', '    if False:\n        return "UNKNOWN"'),
    (PY, '            and at_least(wait_ns, run_ns + wait_ns, LIM["thread_wait"])):',
         '            or at_least(wait_ns, run_ns + wait_ns, LIM["thread_wait"])):'),
    (PY, 'at_least(wait_ns, elapsed_ns, LIM["thread_floor"])', 'at_least(wait_ns, elapsed_ns, LIM["thread_wait"])'),
    (PY, 'at_least(wait_ns, run_ns + wait_ns, LIM["thread_wait"])', 'at_least(wait_ns, run_ns, LIM["thread_wait"])'),
    (PY, 'at_least(wait_ns, run_ns + wait_ns, LIM["thread_wait"])', 'at_least(wait_ns, run_ns + wait_ns, LIM["thread_floor"])'),
    # the window
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if len(S) != want or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or len(S) != want:'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] != d["after"] or'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] is None or'),
    (PY, 'or len({s["p"][3] for s in S}) != 1:', 'or False:'),
    (PY, 'el = r["elapsed_ns"] = last["t_ns"] - first["t_ns"]', 'el = r["elapsed_ns"] = last["q"][3] - first["t_ns"]'),
    (PY, 'r["ledgers"] = (last["led"] - first["led"])', 'r["ledgers"] = (last["led"] - S[1]["led"] + 25)'),
    # threads
    (PY, 'if y < x)', 'if y <= x)'),
    (PY, 'back += tback', 'back += 0'),
    (PY, 'in_first, in_last = k in first["threads"], k in last["threads"]', 'in_last, in_first = k in first["threads"], k in last["threads"]'),
    (PY, 'base = seen[0][1][0] if in_first else (0,) * 7', 'base = seen[0][1][0]'),
    (PY, 'base = seen[0][1][0] if in_first else (0,) * 7', 'base = (0,) * 7'),
    (PY, 'zip(base, seen[-1][1][0])', 'zip(base, last["threads"].get(k, seen[0][1])[0])'),
    (PY, 'elif j == seen[0][0]:', 'elif True:'),
    (PY, 'was = (0,) * 7  # first sighting', 'was = now  # first sighting'),
    (PY, 'iv[j - 1][0] += now[2] - was[2]', 'iv[j - 1][0] += now[3] - was[3]'),
    (PY, 'iv[j - 1][1] += now[3] - was[3]', 'iv[j - 1][1] += now[2] - was[2]'),
    (PY, 'iv[j - 1][1] += now[3] - was[3]', 'iv[0][1] += now[3] - was[3]'),
    (PY, '(False, True): "born",', '(False, True): "exited",'),
    (PY, '(True, False): "exited", (False, False): "transient"', '(True, False): "transient", (False, False): "exited"'),
    (PY, '"samples": len(seen),', '"samples": len(S),'),
    (PY, 't["grade"] = tgrade(t["run_ns"], t["wait_ns"], el, tback)', 't["grade"] = tgrade(t["run_ns"], t["wait_ns"], el, 0)'),
    (PY, 't["grade"] = tgrade(t["run_ns"], t["wait_ns"], el, tback)', 't["grade"] = tgrade(t["wait_ns"], t["run_ns"], el, tback)'),
    (PY, 'key=lambda t: (-t["wait_ns"], t["tid"])', 'key=lambda t: (t["wait_ns"], t["tid"])'),
    (PY, 'key=lambda t: (-t["wait_ns"], t["tid"])', 'key=lambda t: (-t["wait_ns"], -t["tid"])'),
    (PY, 'key=lambda kv: (-kv[1]["wait_ns"], kv[0])', 'key=lambda kv: (kv[1]["wait_ns"], kv[0])'),
    (PY, 'key=lambda kv: (-kv[1]["wait_ns"], kv[0])', 'key=lambda kv: -kv[1]["wait_ns"]'),
    (PY, 'g["threads"] += 1', 'g["threads"] = 1'),
    (PY, 'groups.setdefault(t["name"],', 'groups.setdefault(str(t["tid"]) + t["name"],'),
    # totals and reconciliation
    (PY, 'r["attributed"] = tot["utime"] + tot["stime"]', 'r["attributed"] = tot["utime"]'),
    (PY, 'r["proc"] = last["p"][0] + last["p"][1] - first', 'r["proc"] = last["q"][0] + last["q"][1] - first'),
    (PY, '(1 if last["p"][0] < first["p"][0] or last["p"][1] < first["p"][1] else 0)', '(1 if last["p"][1] < first["p"][1] else 0)'),
    (PY, '(1 if last["p"][0] < first["p"][0] or last["p"][1] < first["p"][1] else 0)', '(1 if last["p"][0] < first["p"][0] else 0)'),
    (PY, 'r["maxthreads"] = max(len(', 'r["maxthreads"] = min(len('),
    (PY, 'for s in (first, last))', 'for s in (last,))'),
    (PY, 'for s in (first, last))', 'for s in (first,))'),
    (PY, 'r["tol"] = 2 * r["maxthreads"] + r["skew"]', 'r["tol"] = 2 * r["maxthreads"]'),
    (PY, 'r["tol"] = 2 * r["maxthreads"] + r["skew"]', 'r["tol"] = 1 * r["maxthreads"] + r["skew"]'),
    (PY, 'r["tol_run"] = 2 * r["maxthreads"]', 'r["tol_run"] = r["tol"]'),
    (PY, 'r["unattributed"] = r["proc"] - r["attributed"]', 'r["unattributed"] = r["attributed"] - r["proc"]'),
    (PY, 'r["run_diff"] = tot["run_ns"] * r["tck"] / 1e9 - r["attributed"]', 'r["run_diff"] = tot["run_ns"] * r["tck"] / 1e9 - r["proc"]'),
    (PY, 'in ("exited", "transient")) + d["gone"]', 'in ("exited", "transient"))'),
    (PY, 'in ("exited", "transient")) + d["gone"]', 'in ("exited",)) + d["gone"]'),
    (PY, 'if t["grade"] == "WATCH")', 'if t["grade"] != "OK")'),
    (PY, '        dt = S[j]["t_ns"] - S[j - 1]["t_ns"]', '        dt = el'),
    (PY, 'p = diff(S[j - 1]["psi_cgroup"], S[j]["psi_cgroup"], ("some",))', 'p = diff(first["psi_cgroup"], S[j]["psi_cgroup"], ("some",))'),
    (PY, 'r["cg"] = diff(first["cg"], last["cg"], CG)', 'r["cg"] = diff(first["cg"], S[len(S) // 2]["cg"], CG)'),
    (PY, 'r["psi_cgroup"] = diff(first["psi_cgroup"], last["psi_cgroup"],', 'r["psi_cgroup"] = diff(first["psi_cgroup"], S[len(S) // 2]["psi_cgroup"],'),
    (PY, 'r["psi_host"] = diff(first["psi_host"], last["psi_host"],', 'r["psi_host"] = diff(first["psi_cgroup"], last["psi_host"],'),
    (PY, 'r["hst"] = diff(first["hst"], last["hst"], HST)', 'r["hst"] = diff(first["hst"], S[len(S) // 2]["hst"], HST)'),
    (PY, 'r["hst_total"] = sum(r["hst"].values()) if r["hst"] else 0', 'r["hst_total"] = sum(r["hst"].values()) - r["hst"]["steal"] if r["hst"] else 0'),
    (PY, 'for f in (min, max))', 'for f in (max, min))'),
    (PY, '(first["load"], last["load"], max(loads))', '(first["load"], last["load"], min(loads))'),
    (PY, '(first["load"], last["load"], max(loads))', '(last["load"], first["load"], max(loads))'),
    (PY, 'r["proc_usec"] = r["proc"] * 1000000 // r["tck"]', 'r["proc_usec"] = r["attributed"] * 1000000 // r["tck"]'),
    (PY, 'r["other_usec"] = r["cg"]["usage_usec"] - r["proc_usec"]', 'r["other_usec"] = r["proc_usec"] - r["cg"]["usage_usec"]'),
    (PY, 'r["tol_usec"] = (4 + r["skew"]) * 1000000 // r["tck"]', 'r["tol_usec"] = 4 * 1000000 // r["tck"]'),
    (PY, 'r["tol_usec"] = (4 + r["skew"]) * 1000000 // r["tck"]', 'r["tol_usec"] = (2 + r["skew"]) * 1000000 // r["tck"]'),
    # grades
    (PY, 'add("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")', 'add("counters_forward", r["back"], "WATCH" if r["back"] else "OK")'),
    (PY, 'add("complete", "no" if inc else "yes", "UNKNOWN" if inc else "OK")', 'add("complete", "no" if inc else "yes", "WATCH" if inc else "OK")'),
    (PY, 'add("same_process", "no" if res else "yes", "UNKNOWN" if res else "OK")', 'add("same_process", "no" if res else "yes", "WATCH" if res else "OK")'),
    (PY, 'lim("wait_share", busy > 0, t["wait_ns"], busy)', 'lim("wait_share", True, t["wait_ns"], busy)'),
    (PY, 'lim("wait_share", busy > 0, t["wait_ns"], busy)', 'lim("wait_share", busy > 0, t["wait_ns"], t["run_ns"])'),
    (PY, 'lim("slice_us", t["slices"] > 0, t["wait_ns"], t["slices"] * 100000)', 'lim("slice_us", t["slices"] > 0, t["wait_ns"], t["slices"] * 1000000)'),
    (PY, 'lim("slice_us", t["slices"] > 0, t["wait_ns"], t["slices"] * 100000)', 'lim("slice_us", True, t["wait_ns"], t["slices"] * 100000)'),
    (PY, '"WATCH" if r["waiting"] else "OK"', '"WATCH" if r["waiting"] > 1 else "OK"'),
    (PY, 'sw = t["vol"] + t["invol"]', 'sw = t["vol"]'),
    (PY, 'lim("involuntary", sw > 0, t["invol"], sw)', 'lim("involuntary", sw > 0, t["vol"], sw)'),
    (PY, 'lim("involuntary", sw > 0, t["invol"], sw)', 'lim("involuntary", True, t["invol"], sw)'),
    (PY, 'if cg is None or r["quota"] is None:', 'if cg is None:'),
    (PY, '"WATCH" if cg["nr_throttled"] > 0 or cg["throttled_usec"] > 0 else "OK"', '"WATCH" if cg["throttled_usec"] > 0 else "OK"'),
    (PY, '"WATCH" if cg["nr_throttled"] > 0 or cg["throttled_usec"] > 0 else "OK"', '"WATCH" if cg["nr_throttled"] > 0 else "OK"'),
    (PY, 'lim("pressure", p is not None, p["some"] * 1000 if p else 0, el)', 'lim("pressure", p is not None, p["full"] * 1000 if p else 0, el)'),
    (PY, 'lim("pressure", p is not None, p["some"] * 1000 if p else 0, el)', 'lim("pressure", True, p["some"] * 1000 if p else 0, el)'),
    (PY, 'lim("steal", ht > 0, h["steal"] if h else 0, ht)', 'lim("steal", ht > 0, h["iowait"] if h else 0, ht)'),
    (PY, 'lim("steal", ht > 0, h["steal"] if h else 0, ht)', 'lim("steal", True, h["steal"] if h else 0, ht)'),
    (PY, '"OK" if abs(r["run_diff"]) <= r["tol_run"] else "UNKNOWN"', '"OK" if r["run_diff"] <= r["tol_run"] else "UNKNOWN"'),
    (PY, '"OK" if abs(r["run_diff"]) <= r["tol_run"] else "UNKNOWN"', '"OK" if abs(r["run_diff"]) < r["tol_run"] else "UNKNOWN"'),
    (PY, '"OK" if abs(r["unattributed"]) <= r["tol"] else "UNKNOWN"', '"OK" if r["unattributed"] <= r["tol"] else "UNKNOWN"'),
    (PY, '"OK" if abs(r["unattributed"]) <= r["tol"] else "UNKNOWN"', '"OK" if abs(r["unattributed"]) < r["tol"] else "UNKNOWN"'),
    (PY, 'or r["other_usec"] < -r["tol_usec"]:', 'or r["other_usec"] <= -r["tol_usec"]:'),
    (PY, 'or r["other_usec"] < -r["tol_usec"]:', 'or r["other_usec"] < 0:'),
    (PY, 'if not known:\n            return "UNKNOWN"', 'if not known:\n            return "OK"'),
    # printing and exit
    (PY, '"none" if q["max"].startswith("max")', '"none" if q["max"] == "max"'),
    (PY, 'pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]), pct(x["wait_ns"], t["wait_ns"]),', 'pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]), pct(x["wait_ns"], t["run_ns"]),'),
    (PY, 'per(x["vol"] + x["invol"], L),', 'per(x["vol"], L),'),
    (PY, 'pct(ht - h["idle"] - h["iowait"], ht)', 'pct(ht - h["idle"], ht)'),
    (PY, 'if RANK[grade] > RANK[worst]:', 'if RANK[grade] < RANK[worst]:'),
    (PY, 'RANK = {"OK": 0, "WATCH": 1, "UNKNOWN": 3}', 'RANK = {"OK": 0, "WATCH": 3, "UNKNOWN": 1}'),
    (PY, '        return 64', '        return 0'),
    # the collector
    (SH, 'voluntary_ctxt_switches:) vol=$v;; nonvoluntary_ctxt_switches:) inv=$v;;', 'voluntary_ctxt_switches:) inv=$v;; nonvoluntary_ctxt_switches:) vol=$v;;'),
    (SH, '[ -n "$vol" ] && [ -n "$inv" ] ||', '[ -n "$vol" ] ||'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${20} ${13} ${12} $ss $vol $inv $cm"'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${19} ${12} ${13} $ss $vol $inv $cm"'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${20} ${12} ${13} $ss $inv $vol $cm"'),
    (SH, 'echo "p ${12} ${13} ${18} ${20}"', 'echo "p ${13} ${12} ${18} ${20}"'),
    (SH, 'echo "q ${12} ${13} ${18} $(date +%s%N)"', 'echo "q ${12} ${13} ${20} $(date +%s%N)"'),
    (SH, '0::*) G="$ROOT/sys/fs/cgroup${cg#0::}";;', '1:*) G="$ROOT/sys/fs/cgroup${cg#1:}";;'),
    (SH, 'echo "@cgroup max=${st// /,} weight=$d"', 'echo "@cgroup max=$st weight=$d"'),
    (SH, 'o="$o $w=${r##*total=}"', 'o="$o $w=${r#*avg10=}"'),
    (SH, 'count() { local n=0 x; while read -r x; do n=$((n+1));', 'count() { local n=0 x; while read -r x; do n=$((n+2));'),
    (SH, 'softirq=$8 steal=$9"', 'softirq=$8 steal=$8"'),
    (SH, 'echo "hst user=$2 nice=$3', 'echo "hst user=$1 nice=$3'),
    (SH, 'echo "load $1 $2 $3 $4"', 'echo "load $2 $1 $3 $4"'),
    (SH, 'while [ "$i" -le "$N" ]; do', 'while [ "$i" -lt "$N" ]; do'),
    (SH, 'echo "psi cgroup$(psi "$G/cpu.pressure")"', 'echo "psi cgroup$(psi "$ROOT/proc/pressure/cpu")"'),
    (SH, 'echo "cgn procs=$(count "$G/cgroup.procs") threads=$(count "$G/cgroup.threads")"', 'echo "cgn procs=$(count "$G/cgroup.threads") threads=$(count "$G/cgroup.procs")"'),
    (SH, 'while read -r k v; do o="$o $k=$v"; done < "$1"; echo "$o"; }', 'while read -r k v; do o="$o $k=$k"; done < "$1"; echo "$o"; }'),
]


def main():
    src = {f: open(os.path.join(HERE, f)).read() for f in (PY, SH)}
    tmp = tempfile.mkdtemp(prefix="cpuwait-mutants.")
    killed = survived = 0
    try:
        for i, (f, old, new) in enumerate(M, 1):
            if src[f].count(old) != 1:
                print("ERROR mutant %d: text occurs %d times in %s: %r" % (i, src[f].count(old), f, old))
                return 2
            for g in (PY, SH):
                with open(os.path.join(tmp, g), "w") as h:
                    h.write(src[g].replace(old, new) if g == f else src[g])
            pr = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True,
                                env=dict(os.environ, TOOL_DIR=tmp, PYTHONDONTWRITEBYTECODE="1"))
            fails = sum(1 for ln in pr.stdout.splitlines() if ln.startswith("FAIL"))
            how = "%d checks failed" % fails if fails else ("self-test stopped with an error" if pr.returncode else "")
            if pr.returncode:
                killed += 1
                print("killed   %3d %s: %s  (%s)" % (i, f, " ".join(old.split())[:60], how))
            else:
                survived += 1
                print("SURVIVED %3d %s: %r -> %r" % (i, f, old, new))
    finally:
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("cpuwait-mutants."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d" % (killed + survived, killed, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
