#!/usr/bin/env python3
"""Error injection for swapwatch.py and host-collect.sh.

Each mutant is one small change to a copy of the folder; the self-test is then
run on the copy. A mutant is "killed" when the self-test fails. The line shows
the first failed check, so it can be seen that an assertion (not a crash of the
test) caught it. Limits are moved by 0.02 in each direction; the boundary cases
in the self-test sit within 0.01 of every limit. An unchanged copy must pass first.
Use: python3 mutants.py
"""
import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["swapwatch.py", "selftest.py", "host-collect.sh"]
T, C = "swapwatch.py", "host-collect.sh"
M = []  # (name, file, old, new)


def m(name, old, new, f=T):
    M.append((name, f, old, new))


src = open(os.path.join(HERE, T)).read()
for line in src.splitlines():
    g = re.match(r'    \("(\w+)", "[^"]+", (F\([^)]*\)), (F\([^)]*\)), "(up|down)"\),', line)
    if g:
        name, w, h, _ = g.groups()
        for which, lim in (("watch", w), ("high", h)):
            for tag, delta in (("raised", " + F(1, 50)"), ("lowered", " - F(1, 50)")):
                new = line.replace(lim, lim + delta, 1) if which == "watch" else \
                    line[::-1].replace(lim[::-1], (lim + delta)[::-1], 1)[::-1]
                m("limit %s %s %s" % (name, which, tag), line, new)

m("grade up: high needs more than the limit", "v >= high else", "v > high else")
m("grade up: watch needs more than the limit", "\"WATCH\" if v >= watch else \"OK\"\n    return", "\"WATCH\" if v > watch else \"OK\"\n    return")
m("grade down: high at the limit", "v < high else", "v <= high else")
m("grade down: watch at the limit", "if v < watch else", "if v <= watch else")
m("grade: missing value is OK", "        return \"UNKNOWN\"\n    if direction", "        return \"OK\"\n    if direction")
m("delta: still counter is missing", "or b < a:", "or b <= a:")
m("delta: backwards counter accepted", "or b < a:", "or False:")
m("delta: one sample accepted", "if len(s) < 2 or a is None", "if a is None")
m("window: last sample is the second", "(s[0], s[-1])", "(s[0], s[min(1, len(s) - 1)])")
m("window: equal times accepted", "last[\"t_ns\"] > first[\"t_ns\"]", "last[\"t_ns\"] != first[\"t_ns\"]")
m("rate: wrong time unit", "F(x * 10 ** 9, el)", "F(x * 10 ** 6, el)")
m("pct: not a percentage", "F(x * 1000 * 100, el)", "F(x * 1000, el)")
m("ledger: zero ledgers accepted as one", "        led = None\n", "        led = 1\n")
m("s_per_ledger: wrong unit", "F(el, led * 10 ** 9)", "F(el, led * 10 ** 6)")
m("per ledger: not divided", "F(x, led)", "F(x, 1)")
m("stall: microseconds given as ms", "F(some, 1000 * led)", "F(some, led)")
m("stall: not per ledger", "F(some, 1000 * led)", "F(some, 1000)")
m("swap used: total", "else st - sf", "else st")
m("cgroup swap: 1000 not 1024", "cgswap // 1024", "cgswap // 1000")
m("reconcile: equal is violated", "\"OK\" if a <= b else", "\"OK\" if a < b else")
m("reconcile: never violated", "\"OK\" if a <= b else \"VIOLATED\"", "\"OK\"")
m("reconcile R1 compares host with itself", "delta((\"cg\", \"pswpin\")), delta((\"vm\", \"pswpin\"))", "delta((\"vm\", \"pswpin\")), delta((\"vm\", \"pswpin\"))")
m("reconcile R2 sides swapped", "delta((\"cg\", \"pgmajfault\")), delta((\"vm\", \"pgmajfault\"))", "delta((\"vm\", \"pgmajfault\")), delta((\"cg\", \"pgmajfault\"))")
m("reconcile R3 uses host faults", "delta((\"pr\", \"majflt\")), delta((\"cg\", \"pgmajfault\"))", "delta((\"pr\", \"majflt\")), delta((\"vm\", \"pgmajfault\"))")
m("reconcile R5 uses VmRSS", "last.get((\"pr\", \"VmSwap\")), cgswap_kb", "last.get((\"pr\", \"VmRSS\")), cgswap_kb")
m("reconcile R6 uses SwapTotal", "cgswap_kb, swap_used)", "cgswap_kb, st)")
m("swap_free: used share", "F(sf * 100, st)", "F((st - sf) * 100, st)")
m("swap_free: zero total accepted", "None if not st or sf is None else F(sf * 100, st)", "None if st is None or sf is None else F(sf * 100, st or 1)")
m("history: smallest swap-in", "max(allin) if allin", "min(allin) if allin")
m("history: smallest major faults", "max(allmaj) if allmaj", "min(allmaj) if allmaj")
m("history: count above, not at, the limit", "if x >= RULES[8][2])", "if x > RULES[8][2])")
m("history: zero counts as swap-in", "for x in allin if x > 0)", "for x in allin if x >= 0)")
m("history: day mean not divided", "F(sum(x), len(x))", "F(sum(x), 1)")
m("history: days grouped by month", "row[\"ts\"][:10], {\"in\": [], \"out\": [], \"maj\": []})\n        if row.get(\"pswpin/s\")", "row[\"ts\"][:7], {\"in\": [], \"out\": [], \"maj\": []})\n        if row.get(\"pswpin/s\")")
m("history: swap-out column read as swap-in", "e[\"out\"].append(row[\"pswpout/s\"])", "e[\"out\"].append(row[\"pswpin/s\"])")
m("history: paging file not counted", "mode, cols = p[1], None\n                d[\"files\"].add(p[2])", "mode, cols = p[1], None\n                d[\"files\"].add(p[2] if p[1] == \"W\" else \"file=sa20\")")
m("check swapin reads cgroup", "\"swapin_rate\": rate((\"vm\", \"pswpin\"))", "\"swapin_rate\": rate((\"cg\", \"pswpin\"))")
m("check swapout reads swap-in", "\"swapout_rate\": rate((\"vm\", \"pswpout\"))", "\"swapout_rate\": rate((\"vm\", \"pswpin\"))")
m("check majflt reads cgroup", "\"proc_majflt_rate\": rate((\"pr\", \"majflt\"))", "\"proc_majflt_rate\": rate((\"cg\", \"pgmajfault\"))")
m("check refault reads host", "\"cg_refault_anon_rate\": rate((\"cg\", \"workingset_refault_anon\"))", "\"cg_refault_anon_rate\": rate((\"vm\", \"workingset_refault_anon\"))")
m("check psi some reads cgroup", "\"psi_mem_some_pct\": pct((\"psi\", \"mem_some\"))", "\"psi_mem_some_pct\": pct((\"psi\", \"cgmem_some\"))")
m("check psi full reads some", "\"psi_mem_full_pct\": pct((\"psi\", \"mem_full\"))", "\"psi_mem_full_pct\": pct((\"psi\", \"mem_some\"))")
m("stall reads full", "some = delta((\"psi\", \"mem_some\"))", "some = delta((\"psi\", \"mem_full\"))")
m("overall: UNKNOWN before HIGH", "(\"HIGH\" if \"HIGH\" in g else \"UNKNOWN\" if \"UNKNOWN\" in g", "(\"UNKNOWN\" if \"UNKNOWN\" in g else \"HIGH\" if \"HIGH\" in g")
m("overall: WATCH before UNKNOWN", "else \"UNKNOWN\" if \"UNKNOWN\" in g\n                    else \"WATCH\" if \"WATCH\" in g", "else \"WATCH\" if \"WATCH\" in g\n                    else \"UNKNOWN\" if \"UNKNOWN\" in g")
m("exit: UNKNOWN exits 0", "\"UNKNOWN\": 3}", "\"UNKNOWN\": 0}")
m("exit: WATCH exits 0", "\"WATCH\": 1,", "\"WATCH\": 0,")
m("parse: any source name accepted", "p[0] in SOURCES and p[2].isdigit()", "p[2].isdigit()")
m("parse: four-word line accepted", "if len(p) == 3 and p[0] in SOURCES", "if len(p) >= 3 and p[0] in SOURCES")
m("parse: restart mark not recognised", "elif \"LINUX-RESTART\" in line:", "elif \"LINUX-NOPE\" in line:")
m("parse: short history row accepted", "elif cols and len(p) == len(cols):", "elif cols:")
m("parse: history columns by position", "for k, v in zip(cols[2:], p[2:]):", "for k, v in zip(W_OR_B[mode], p[2:]):\n                    pass\n                for k, v in zip(([\"pswpin/s\", \"pswpout/s\"] if mode == \"W\" else [\"pgpgin/s\", \"pgpgout/s\", \"fault/s\", \"majflt/s\"]), p[2:]):".replace("for k, v in zip(W_OR_B[mode], p[2:]):\n                    pass\n                ", ""))
m("parse: unknown @ line not counted", "            else:\n                d[\"unreadable\"] += 1\n            continue", "            continue")
m("parse: stray line not counted", "        else:\n            d[\"unreadable\"] += 1\n    return d", "    return d")
m("parse: end mark ignored", "d[\"ended\"], mode = True, None", "mode = None")
m("parse: unreadable time is zero", "int(t) if t.isdigit() else None", "int(t) if t.isdigit() else 0")
m("fmt: rounds down", "* q * 2 + 1) // 2", "* q * 2) // 2")
m("fmt: minus zero", "if v < 0 and n else s", "if v < 0 else s")
m("render: limits shown with the wrong sign", "op = \">=\" if dr == \"up\" else \"<\"", "op = \"<\" if dr == \"up\" else \">=\"")
m("render: container always unchanged", "c.get(\"before\") == c.get(\"after\") else \"no\"", "c.get(\"before\") else \"no\"")
m("cli: exit code always 0", "    return r[\"exit\"]\n", "    return 0\n")
m("collector: major faults from the wrong field", "print \"pr majflt\",$10", "print \"pr majflt\",$12", C)
m("collector: minor faults from the wrong field", "print \"pr minflt\",$8;", "print \"pr minflt\",$10;", C)
m("collector: name cut at the first bracket", "sed 's/.*) //'", "sed 's/[^)]*) //'", C)
m("collector: pressure average instead of total", "split($5,a,\"=\")", "split($4,a,\"=\")", C)
m("collector: cgroup pressure read from the host file", "psi cgmem \"$CG/memory.pressure\"", "psi cgmem \"$ROOT/proc/pressure/memory\"", C)
m("collector: cgroup counters read from the host file", "print \"cg\",$1,$2}' \"$CG/memory.stat\"", "print \"cg\",$1,$2}' \"$ROOT/proc/vmstat\"", C)
m("collector: counter names matched as prefixes", "workingset_refault_anon|oom_kill)$/{print \"vm\"", "workingset_refault_anon|oom_kill)/{print \"vm\"", C)
m("collector: status names matched as prefixes", "/^(VmRSS|VmSwap):$/", "/^(VmRSS|VmSwap)/", C)
m("collector: one sample too many", "while [ \"$i\" -le \"$N\" ]; do", "while [ \"$i\" -le \"$((N+1))\" ]; do", C)
m("collector: no end mark", "  echo \"@end\"\n", "", C)
m("collector: writes a file in the tree", "  echo \"@end\"\n", "  echo \"@end\"\n  : > \"$ROOT/left-behind\"\n", C)


def run(d):
    p = subprocess.run([sys.executable, os.path.join(d, "selftest.py")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    fails = [x for x in p.stdout.splitlines() if x.startswith("FAIL")]
    return p.returncode, fails, p.stdout.splitlines()[-1] if p.stdout else ""


def main():
    killed = survived = notfound = crash = 0
    tmp = tempfile.mkdtemp(prefix="swapwatch-mutants-")
    try:
        for f in FILES:
            shutil.copy(os.path.join(HERE, f), tmp)
        rc, fails, tail = run(tmp)
        print("unchanged copy: exit=%d %s" % (rc, tail))
        if rc != 0:
            print("unchanged copy must pass; stopping")
            return 2
        for name, f, old, new in M:
            text = open(os.path.join(HERE, f)).read()
            if text.count(old) != 1 or old == new:
                notfound += 1
                print("NOT FOUND  %s (matches=%d)" % (name, text.count(old)))
                continue
            open(os.path.join(tmp, f), "w").write(text.replace(old, new))
            rc, fails, tail = run(tmp)
            shutil.copy(os.path.join(HERE, f), tmp)
            if rc == 0:
                survived += 1
                print("SURVIVED   %s" % name)
            else:
                killed += 1
                first = fails[0][:110] if fails else "no FAIL line: " + tail[:80]
                by_crash = (not fails) or " ran got='crash" in fails[0]
                crash += 1 if by_crash else 0
                print("killed%s %s | failed=%d | %s" % (" (crash)" if by_crash else "        ", name, len(fails), first))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants=%d killed=%d survived=%d not_found=%d killed_by_crash=%d" % (len(M), killed, survived, notfound, crash))
    return 0 if survived == 0 and notfound == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
