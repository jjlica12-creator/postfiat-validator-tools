#!/usr/bin/env python3
"""Error injection for the page-faults tools: one small fault per run in
pagefaults.py, host-collect.sh, recount.awk or compare.sh, in a temporary copy
of this folder; the self-test must fail on each. A fault that only makes the
tool stop with an exception does not count as found.
Use: python3 mutants.py     Exit 0 when every fault is found. Takes a few minutes.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
P, C, A, S = "pagefaults.py", "host-collect.sh", "recount.awk", "compare.sh"
# (file, text to find, replacement, 0 when the text must be there exactly once,
#  10 or 11 for the first or second of two occurrences)
MUTANTS = [
    (P, "MEMCG_BATCH = 64 ", "MEMCG_BATCH = 63 ", 0),
    (P, "COVERAGE_WATCH_PCT = 5.0", "COVERAGE_WATCH_PCT = 4.0", 0),
    (P, "MAJOR_WATCH_PER_S = 10.0", "MAJOR_WATCH_PER_S = 11.0", 0),
    (P, "MAJOR_ALERT_PER_S = 100.0", "MAJOR_ALERT_PER_S = 101.0", 0),
    (P, '"UNKNOWN": 2, "ALERT": 3}', '"UNKNOWN": 3, "ALERT": 2}', 0),
    (P, '"ALERT": 2, "UNKNOWN": 3}', '"ALERT": 4, "UNKNOWN": 3}', 0),
    (P, '"WATCH": 1, "ALERT": 2', '"WATCH": 0, "ALERT": 2', 0),
    (P, 'key in cur["threads"] or len(w) < 6', 'key in cur["threads"] or len(w) < 5', 0),
    (P, 'key in cur["threads"] or len(w) < 6', 'len(w) < 6', 0),
    (P, '"_".join(w[5:])', '" ".join(w[5:])', 0),
    (P, 'cur["gone"] += 1', 'cur["gone"] += 2', 0),
    (P, 'int(w[1]) if len(w) > 1 else None', 'int(w[1]) if len(w) > 1 else 0', 0),
    (P, '            else:\n                r["bad"] += 1\n        except', '            else:\n                r["bad"] += 0\n        except', 0),
    (P, '            elif cur is None:\n                r["bad"] += 1', '            elif cur is None:\n                r["bad"] += 2', 0),
    (P, '        except (ValueError, IndexError, KeyError):\n            r["bad"] += 1', '        except (ValueError, IndexError, KeyError):\n            r["bad"] += 0', 0),
    (P, 'cur["p"] = tuple(int(x) for x in w[1:5])', 'cur["p"] = tuple(int(x) for x in w[1:4]) + (0,)', 0),
    (P, '"%.2f" % (a * 100.0 / b)', '"%.2f" % (a * 100.0 / (b + 1))', 0),
    (P, '"%.3f" % (a / b)', '"%.3f" % (a / (b + 1))', 0),
    (P, "if ORDER[x] > ORDER[g]", "if ORDER[x] < ORDER[g]", 0),
    (P, "return last[key] - first[key]", "return last[key] + first[key]", 0),
    (P, 'r["bad"] == 0 and len(S) >= 2', 'r["bad"] == 0 and len(S) >= 1', 0),
    (P, 'r["bad"] == 0 and len(S) >= 2', 'r["bad"] >= 0 and len(S) >= 2', 0),
    (P, 'r["begin"] is not None and r["end"] and', 'r["begin"] is not None and', 0),
    (P, 's["p"] and s["q"] and s["threads"] for s in S', 's["p"] and s["q"] for s in S', 0),
    (P, "tol = MEMCG_BATCH * cpus", "tol = MEMCG_BATCH + cpus", 0),
    (P, 'el = (Z["q"][3] - A["q"][3]) / 1e9', 'el = (Z["q"][3] - A["t_ns"]) / 1e9', 0),
    (P, 'leds = (Z["led"] - A["led"]) if', 'leds = (Z["led"] - A["led"] + 1) if', 0),
    (P, 'len(set(s["p"][3] for s in S)) == 1', 'len(set(s["p"][3] for s in S)) >= 1', 0),
    (P, 'r["before"] == r["after"]', 'r["before"] != r["after"]', 0),
    (P, '"OK" if same else "UNKNOWN"', '"OK" if same else "WATCH"', 0),
    (P, 'pmin, pmaj = Z["q"][0] - A["q"][0], Z["q"][1] - A["q"][1]', 'pmin, pmaj = Z["p"][0] - A["q"][0], Z["q"][1] - A["q"][1]', 0),
    (P, 'pmin, pmaj = Z["q"][0] - A["q"][0], Z["q"][1] - A["q"][1]', 'pmin, pmaj = Z["q"][0] - A["q"][0], Z["q"][1] - A["p"][1]', 0),
    (P, "pall = pmin + pmaj", "pall = pmin", 0),
    (P, "pmin, pmaj, pall, pct(pmaj, pall), rate(pall, el), rate(pmaj, el),", "pmin, pmaj, pall, pct(pmaj, pmin), rate(pall, el), rate(pmaj, el),", 0),
    (P, "pmin, pmaj, pall, pct(pmaj, pall), rate(pall, el), rate(pmaj, el),", "pmin, pmaj, pall, pct(pmaj, pall), rate(pmin, el), rate(pmaj, el),", 0),
    (P, "pmin, pmaj, pall, pct(pmaj, pall), rate(pall, el), rate(pmaj, el),", "pmin, pmaj, pall, pct(pmaj, pall), rate(pall, el), rate(pall, el),", 0),
    (P, 'rate(pall, leds) if leds else "-", A["q"][2], Z["q"][2]', 'rate(pmin, leds) if leds else "-", A["q"][2], Z["q"][2]', 0),
    (P, 'A["q"][0], Z["q"][0], A["q"][1], Z["q"][1]))', 'A["p"][0], Z["q"][0], A["q"][1], Z["q"][1]))', 0),
    (P, "if mi < seen[key][3][0] or ma < seen[key][3][1]", "if mi < seen[key][3][0] and ma < seen[key][3][1]", 0),
    (P, 'seen[key][1], seen[key][3] = n, (mi, ma)', 'seen[key][1] = n', 0),
    (P, '"full" if f == 0 and l == last', '"full" if f == 0 or l == last', 0),
    (P, 'else "vanished" if f == 0 else "passing"', 'else "passing" if f == 0 else "vanished"', 0),
    (P, "base = v0 if f == 0 else (0, 0)", "base = v0", 0),
    (P, "base = v0 if f == 0 else (0, 0)", "base = (0, 0)", 0),
    (P, "        if l != last:   ", "        if l == last:   ", 0),
    (P, "            vmin += v1[0]", "            vmin += v0[0]", 0),
    (P, "            vmaj += v1[1]", "            vmaj += v0[1]", 0),
    (P, "            vmin += v1[0]", "            vmin += v1[1]", 0),
    (P, "        amin += dmi", "        amin += dma", 0),
    (P, "        amaj += dma", "        amaj += dmi", 0),
    (P, "        g[0] += 1", "        g[0] += 2", 0),
    (P, "        g[1] += dmi", "        g[1] += dma", 0),
    (P, "        g[2] += dma", "        g[2] += dmi", 0),
    (P, "dmi, dma = v1[0] - base[0], v1[1] - base[1]", "dmi, dma = v1[0] - base[0], v1[1] - base[0]", 0),
    (P, "pct(dmi + dma, amin + amaj)", "pct(dmi + dma, pall)", 10),
    (P, "pct(dmi + dma, amin + amaj)", "pct(dmi + dma, pall)", 11),
    (P, "pct(dma, dmi + dma)", "pct(dma, dmi)", 10),
    (P, "pct(dma, dmi + dma)", "pct(dmi, dmi + dma)", 11),
    (P, "key=lambda x: (-(names[x][1] + names[x][2]), x)", "key=lambda x: ((names[x][1] + names[x][2]), x)", 0),
    (P, "key=lambda x: (-(names[x][1] + names[x][2]), x)", "key=lambda x: (-(names[x][1]), x)", 0),
    (P, 'rate(dmi + dma, leds) if leds else "-", name))', 'rate(dmi, leds) if leds else "-", name))', 0),
    (P, 'gone = sum(s["gone"] for s in S)', 'gone = sum(s["gone"] for s in S[1:])', 0),
    (P, 'lives["full"], lives["appeared"], lives["vanished"], lives["passing"], gone))', 'lives["full"], lives["vanished"], lives["appeared"], lives["passing"], gone))', 0),
    (P, "un = pall - amin - amaj", "un = pall - amin", 0),
    (P, "amin, amaj, amin + amaj, pmin - amin, pmaj - amaj, un, pct(abs(un), pall)))", "amin, amaj, amin + amaj, pmin + amin, pmaj - amaj, un, pct(abs(un), pall)))", 0),
    (P, "amin, amaj, amin + amaj, pmin - amin, pmaj - amaj, un, pct(abs(un), pall)))", "amin, amaj, amin + amaj, pmin - amin, pmaj - amaj, un, pct(un, pall)))", 0),
    (P, 'y["i"], (y["q"][3] - x["q"][3]) / 1e9', 'y["i"], (y["q"][3] - x["t_ns"]) / 1e9', 0),
    (P, 'show(il), y["q"][0] - x["q"][0],', 'show(il), y["p"][0] - x["q"][0],', 0),
    (P, 'y["q"][1] - x["q"][1], show(delta(x["cg"], y["cg"], "pgfault"))', 'y["q"][1] - A["q"][1], show(delta(x["cg"], y["cg"], "pgfault"))', 0),
    (P, 'il = (y["led"] - x["led"])', 'il = (y["led"] - A["led"])', 0),
    (P, 'show(delta(x["cg"], y["cg"], "pgmajfault"))))', 'show(delta(x["cg"], y["cg"], "pgfault"))))', 0),
    (P, 'lo = [s["p"][c] - sum(', 'lo = [s["q"][c] - sum(', 0),
    (P, 'hi = [s["q"][c] - sum(', 'hi = [s["p"][c] - sum(', 0),
    (P, "            run = max(run, lo[n])", "            run = lo[n]", 0),
    (P, "            if run > hi[n]:", "            if run >= hi[n]:", 0),
    (P, "if ok and hi[-1] - lo[0] >= vsum", "if ok and hi[-1] - lo[0] > vsum", 0),
    (P, "if ok and hi[-1] - lo[0] >= vsum", "if ok or hi[-1] - lo[0] >= vsum", 0),
    (P, "if ok and hi[-1] - lo[0] >= vsum", "if ok and hi[-1] - hi[0] >= vsum", 0),
    (P, "if ok and hi[-1] - lo[0] >= vsum", "if hi[-1] - lo[0] >= vsum", 0),
    (P, "lo[0], hi[0], lo[-1], hi[-1], hi[-1] - lo[0], vsum))", "lo[0], hi[0], lo[-1], hi[-1], hi[-1] - hi[0], vsum))", 0),
    (P, '"%d..%d" % (lo[0], hi[-1])', '"%d..%d" % (lo[0], hi[0])', 0),
    (P, 'for c, label, vsum in ((0, "min", vmin), (1, "maj", vmaj)):', 'for c, label, vsum in ((0, "min", vmin), (1, "maj", vmin)):', 0),
    (P, 'return any(s["gone"] for s in S)', "return False", 0),
    (P, "mono = back == 0 and all(", "mono = back >= 0 and all(", 0),
    (P, 'S[n]["q"][c] >= S[n - 1]["q"][c] and S[n]["q"][c] >= S[n]["p"][c]', 'S[n]["q"][c] >= S[n]["p"][c]', 0),
    (P, 'S[n]["q"][c] >= S[n - 1]["q"][c] and S[n]["q"][c] >= S[n]["p"][c]', 'S[n]["q"][c] >= S[n - 1]["q"][c]', 0),
    (P, "for n in range(1, len(S)) for c in (0, 1))", "for n in range(1, len(S)) for c in (0,))", 0),
    (P, "                if d is not None and d < 0:", "                if d is not None and d < -1:", 0),
    (P, '    for src in ("cg", "vm"):', '    for src in ("cg",):', 0),
    (P, '    for src in ("cg", "vm"):', '    for src in ("vm",):', 0),
    (P, '"OK" if mono else "UNKNOWN"', '"OK" if mono else "WATCH"', 0),
    (P, "abs(un) * 100.0 < COVERAGE_WATCH_PCT * pall or un == 0", "abs(un) * 100.0 <= COVERAGE_WATCH_PCT * pall or un == 0", 0),
    (P, "abs(un) * 100.0 < COVERAGE_WATCH_PCT * pall or un == 0", "un * 100.0 < COVERAGE_WATCH_PCT * pall or un == 0", 0),
    (P, "abs(un) * 100.0 < COVERAGE_WATCH_PCT * pall or un == 0", "abs(un) * 100.0 < COVERAGE_WATCH_PCT * pall", 0),
    (P, 'check("coverage", pct(abs(un), pall)', 'check("coverage", pct(un, pall)', 0),
    (P, "cg = {k: delta(A[\"cg\"], Z[\"cg\"], k) for k in KEYS}", "cg = {k: delta(S[1][\"cg\"], Z[\"cg\"], k) for k in KEYS}", 0),
    (P, "vm = {k: delta(A[\"vm\"], Z[\"vm\"], k) for k in KEYS}", "vm = {k: delta(S[1][\"vm\"], Z[\"vm\"], k) for k in KEYS}", 0),
    (P, "show(min(procs) if procs else None), show(max(procs) if procs else None)", "show(max(procs) if procs else None), show(max(procs) if procs else None)", 0),
    (P, "show(min(procs) if procs else None), show(max(procs) if procs else None)", "show(min(procs) if procs else None), show(procs[-1] if procs else None)", 0),
    (P, 'other = cg["pgfault"] - pall if', 'other = cg["pgfault"] + pall if', 0),
    (P, 'pct(cg["pgfault"], vm["pgfault"]) if', 'pct(vm["pgfault"], cg["pgfault"]) if', 0),
    (P, 'pall, show(cg["pgfault"]), show(other), pmaj, show(cg["pgmajfault"]), show(vm["pgfault"]),', 'pall, show(cg["pgfault"]), show(other), pall, show(cg["pgmajfault"]), show(vm["pgfault"]),', 0),
    (P, 'if pall <= cg["pgfault"] + tol else "%d>%d"', 'if pall <= cg["pgfault"] else "%d>%d"', 0),
    (P, '"OK" if pall <= cg["pgfault"] + tol else "WATCH")', '"OK" if pall < cg["pgfault"] + tol else "WATCH")', 0),
    (P, '"OK" if pall <= cg["pgfault"] + tol else "WATCH")', '"OK" if pall <= cg["pgfault"] - tol else "WATCH")', 0),
    (P, '"OK" if pall <= cg["pgfault"] + tol else "WATCH")', '"OK" if pmin <= cg["pgfault"] + tol else "WATCH")', 0),
    (P, "okk = cg[k] <= vm[k] + tol", "okk = cg[k] < vm[k] + tol", 0),
    (P, "okk = cg[k] <= vm[k] + tol", "okk = cg[k] <= vm[k]", 0),
    (P, "okk = cg[k] <= vm[k] + tol", 'okk = cg["pgfault"] <= vm["pgfault"] + tol', 0),
    (P, '    for k in ("pgfault", "pgmajfault"):', '    for k in ("pgfault",):', 0),
    (P, '"OK" if okk else "WATCH")', '"OK" if okk else "ALERT")', 0),
    (P, "mps = pmaj / el if el else 0.0", "mps = pall / el if el else 0.0", 0),
    (P, '"ALERT" if mps >= MAJOR_ALERT_PER_S', '"ALERT" if mps > MAJOR_ALERT_PER_S', 0),
    (P, 'else "WATCH" if mps >= MAJOR_WATCH_PER_S', 'else "WATCH" if mps > MAJOR_WATCH_PER_S', 0),
    (P, 'check("major_rate", rate(pmaj, el)', 'check("major_rate", rate(pall, el)', 0),
    (P, '"OK" if cg["pswpin"] == 0 else "WATCH")', '"OK" if cg["pswpin"] >= 0 else "WATCH")', 0),
    (P, '"OK" if cg["pswpin"] == 0 else "WATCH")', '"OK" if cg["pswpin"] == 0 else "ALERT")', 0),
    (P, 'check("swap_in", "-", "0_pages", "UNKNOWN")', 'check("swap_in", "-", "0_pages", "OK")', 0),
    (P, 'check("process_cgroup", "-", "process<=cgroup+%d" % tol, "UNKNOWN")', 'check("process_cgroup", "-", "process<=cgroup+%d" % tol, "OK")', 0),
    (P, 'check("cgroup_host_%s" % k, "-", "cgroup<=host+%d" % tol, "UNKNOWN")', 'check("cgroup_host_%s" % k, "-", "cgroup<=host+%d" % tol, "OK")', 0),
    (P, 'need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin")', 'need = ("workingset_refault_anon", "workingset_refault_file", "pswpin")', 0),
    (P, 'need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin")', 'need = ("pgmajfault", "workingset_refault_file", "pswpin")', 0),
    (P, 'need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin")', 'need = ("pgmajfault", "workingset_refault_anon", "pswpin")', 0),
    (P, 'need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file", "pswpin")', 'need = ("pgmajfault", "workingset_refault_anon", "workingset_refault_file")', 0),
    (P, 'elif cg["pgmajfault"] == 0 and pmaj == 0:', 'elif cg["pgmajfault"] == 0 or pmaj == 0:', 0),
    (P, 'elif cg["pgmajfault"] == 0 and pmaj == 0:', 'elif cg["pgmajfault"] == 0:', 0),
    (P, 'elif cg["pgmajfault"] == 0 and pmaj == 0:', 'elif pmaj == 0:', 0),
    (P, 'elif cg["pswpin"] == 0 and cg["workingset_refault_anon"] == 0:', 'elif cg["pswpin"] == 0 or cg["workingset_refault_anon"] == 0:', 0),
    (P, 'elif cg["pswpin"] == 0 and cg["workingset_refault_anon"] == 0:', 'elif cg["pswpin"] == 0:', 0),
    (P, 'elif cg["pswpin"] == 0 and cg["workingset_refault_anon"] == 0:', 'elif cg["workingset_refault_anon"] == 0:', 0),
    (P, 'checks.count("OK"), checks.count("WATCH"), checks.count("ALERT")', 'checks.count("OK"), checks.count("ALERT"), checks.count("WATCH")', 0),
    (P, "    return EXIT[v]", "    return 0", 0),
    (P, "    if len(argv) != 2:", "    if len(argv) > 2:", 0),
    (C, '[ "$#" -ge 20 ] ||', '[ "$#" -ge 4 ] ||', 0),
    (C, 'echo "t $tid ${20} $8 ${10} $cm"', 'echo "t $tid ${20} ${10} $8 $cm"', 0),
    (C, 'echo "t $tid ${20} $8 ${10} $cm"', 'echo "t $tid ${19} $8 ${10} $cm"', 0),
    (C, 'echo "t $tid ${20} $8 ${10} $cm"', 'echo "t $tid ${20} $8 ${11} $cm"', 0),
    (C, 'local d=$1 tid=${1##*/} st cm\n  { read -r st < "$d/stat" && read -r cm < "$d/comm"; }', 'local d=$1 tid=${1##*/} st cm\n  { read -r st < "$d/stat" || read -r cm < "$d/comm"; }', 0),
    (C, "set -- ${st##*) }          # fields", "set -- ${st#*) }          # fields", 0),
    (C, 'echo "p $8 ${10} ${18} ${20}"', 'echo "p $9 ${10} ${18} ${20}"', 0),
    (C, 'echo "p $8 ${10} ${18} ${20}"', 'echo "p $8 ${10} ${18} ${19}"', 0),
    (C, 'echo "q $8 ${10} ${18} $(date +%s%N)"', 'echo "q $8 ${10} ${17} $(date +%s%N)"', 0),
    (C, 'echo "q $8 ${10} ${18} $(date +%s%N)"', 'echo "q $8 ${12} ${18} $(date +%s%N)"', 0),
    (C, "pswpin) pswpin=$v;;", "pswpin) pswpin=0;;", 0),
    (C, "    pgfault) pgfault=$v;;", "    pgfault*) pgfault=$v;;", 0),
    (C, "workingset_refault_file) workingset_refault_file=$v;;", "workingset_refault_file) workingset_refault_anon=$v;;", 0),
    (C, 'KEYS="pgfault pgmajfault', 'KEYS="pgmajfault pgfault', 0),
    (C, "thp_fault_alloc=-\n", "thp_fault_alloc=0\n", 0),
    (C, '0::*) G="$ROOT/sys/fs/cgroup${cg#0::}";;', '1:*) G="$ROOT/sys/fs/cgroup${cg#0::}";;', 0),
    (C, "n=$((n+1)); done < \"$1\"; echo \"$n\"", "n=$((n+2)); done < \"$1\"; echo \"$n\"", 0),
    (C, 'while [ "$i" -le "$N" ]; do', 'while [ "$i" -lt "$N" ]; do', 0),
    (C, 'echo "cgn procs=$(count "$G/cgroup.procs")"', 'echo "cgn procs=$(count "$G/memory.stat")"', 0),
    (C, 'echo "vm$(pick "$ROOT/proc/vmstat")"', 'echo "vm$(pick "$G/memory.stat")"', 0),
    (C, 'echo "@sample $i t_ns=$(date +%s%N)"', 'echo "@sample $i t_ns=0"', 0),
    (A, "bmin = (f[k] == 1) ? fmin[k] : 0;", "bmin = fmin[k];", 0),
    (A, "if (l[k] != n) { vmin += lmin[k];", "if (l[k] != n) { vmin += fmin[k];", 0),
    (A, "el = (qt[n] - qt[1]) / 1e9", "el = (qt[n] - qt[2]) / 1e9", 0),
    (A, "dmin = qmin[n] - qmin[1];", "dmin = pmin[n] - qmin[1];", 0),
    (A, 'nm = nm "_" $i', 'nm = nm "-" $i', 0),
    (A, "pmin[1] - summin[1], qmin[n] - summin[n], vmin", "qmin[1] - summin[1], qmin[n] - summin[n], vmin", 0),
    (A, "qmin[i] - qmin[i - 1]", "qmin[i] - qmin[1]", 0),
    (A, "cgf[n] - cgf[1] - all }", "cgf[n] - cgf[1] + all }", 0),
    (A, "else if (f[k] == 1) van++; else pas++", "else if (f[k] == 1) pas++; else van++", 0),
    (A, "tf[k] = tm + tj;", "tf[k] = tm;", 0),
    (S, 'if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]', 'if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" != "$av" ]', 0),
    (S, 'thread.faults\\ *) thr "${1#thread.faults }" faults;;', 'thread.faults\\ *) thr "${1#thread.faults }" min;;', 0),
]


def nth(text, old, k):
    pos = -1
    for _ in range(k + 1):
        pos = text.find(old, pos + 1)
        if pos < 0:
            return -1
    return pos


def main():
    killed = survived = 0
    tmp = tempfile.mkdtemp(prefix="pagefaults-mutants.")
    try:
        for n, (name, old, new, k) in enumerate(MUTANTS, 1):
            work = os.path.join(tmp, "m%d" % n)
            shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "__pycache__"))
            path = os.path.join(work, name)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            pos = nth(text, old, k - 10 if k >= 10 else 0)
            label = "%s: %s -> %s" % (name, " ".join(old.split())[:60], " ".join(new.split())[:60])
            if pos < 0 or (k == 0 and text.count(old) != 1):
                print("SURVIVED %3d not applied (text found %d times) %s" % (n, text.count(old), label))
                survived += 1
                shutil.rmtree(work, ignore_errors=True)
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(text[:pos] + new + text[pos + len(old):])
            try:
                p = subprocess.run([sys.executable, os.path.join(work, "selftest.py")], capture_output=True, text=True, timeout=300)
                lines = p.stdout.splitlines()
            except subprocess.TimeoutExpired:
                p, lines = None, []
            fails = [x for x in lines if x.startswith("FAIL ")]
            real = [x for x in fails if "got=exception" not in x and "got=<no line>" not in x]
            done = bool(lines) and lines[-1].startswith("checks=")
            if p is not None and p.returncode == 1 and done and real:
                killed += 1
                print("killed   %3d (%d checks failed) %s" % (n, len(fails), label))
            else:
                survived += 1
                print("SURVIVED %3d (%s) %s" % (n, "self-test passed" if p is not None and p.returncode == 0 else "stopped or exception only", label))
            shutil.rmtree(work, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants=%d killed=%d survived=%d" % (len(MUTANTS), killed, survived))
    return 0 if survived == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
