#!/usr/bin/env python3
"""Error injection for the fd-census tools: one small fault per run in
fdcensus.py, host-collect.sh, recount.awk or compare.sh, in a temporary copy of
this folder; the self-test must fail on each. A fault that only makes the
self-test stop with an exception does not count as found.
Use: python3 mutants.py     Exit 0 when every fault is found. Takes a few minutes.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
P, C, A, S = "fdcensus.py", "host-collect.sh", "recount.awk", "compare.sh"
# (file, text to find, replacement, which occurrence: 0 when the text must be
#  there exactly once, 1 or 2 for the first or second of two)
MUTANTS = [
    (P, "HEADROOM_WARN_PCT = 50 ", "HEADROOM_WARN_PCT = 51 ", 0),
    (P, "GROWTH_MAX = 8 ", "GROWTH_MAX = 9 ", 0),
    (P, "OTHER_SPAN_MAX = 4 ", "OTHER_SPAN_MAX = 5 ", 0),
    (P, "RACE_MAX = 2 ", "RACE_MAX = 3 ", 0),
    (P, "HOST_WARN_PCT = 50 ", "HOST_WARN_PCT = 51 ", 0),
    (P, "q = (2 * n * 10 ** places + d) // (2 * d)", "q = (2 * n * 10 ** places) // (2 * d)", 0),
    (P, "neg = (n < 0) != (d < 0)", "neg = False", 0),
    (P, 'return "-" + s if neg and q else s', 'return "-" + s if neg else s', 0),
    (P, '        elif cur is None:\n            run["bad"] += 1', '        elif cur is None:\n            run["bad"] += 0', 0),
    (P, '        else:\n            run["bad"] += 1\n    return run', '        else:\n            run["bad"] += 0\n    return run', 0),
    (P, 'elif t == "f" and len(w) >= 5:', 'elif t == "f" and len(w) >= 6:', 0),
    (P, 'nm.replace(" ", "_")', 'nm.replace(" ", " ")', 0),
    (P, 'cur["gone"] += 1', 'cur["gone"] += 2', 0),
    (P, 'cur["n"] = (int(d["first"]), int(d["second"]))', 'cur["n"] = (int(d["first"]), int(d["first"]))', 0),
    (P, 'cur["ep"][w[1]] = w[2]', 'cur["ep"][w[1]] = "ok"', 0),
    (P, 'cur["e"].append((w[1], w[2], w[3]))', 'cur["e"].append((w[1], w[1], w[3]))', 0),
    (P, '                if w[1] == "-":\n                    cur["s_noino"] += 1', '                if w[1] == "-":\n                    cur["s_noino"] += 0', 0),
    (P, 'cur["s"].append((w[1], w[2] + "/" + w[3]))', 'cur["s"].append((w[1], w[3] + "/" + w[2]))', 0),
    (P, 'cur["led"] = num(w[1])', 'cur["led"] = num(w[2])', 0),
    (P, 'cur["peers"] = num(kv(w[2:]).get("peers"))', 'cur["peers"] = num(kv(w[2:]).get("peer"))', 0),
    (P, 'return (f["fd"], f["kind"], f["id"])', 'return (f["fd"], f["kind"])', 0),
    (P, 'return (f["fd"], f["kind"], f["id"])', 'return (f["fd"], f["id"])', 0),
    (P, 'return (f["fd"], f["kind"], f["id"])', 'return (f["kind"], f["id"])', 0),
    (P, "vals[0], vals[-1], min(vals), max(vals), ratio", "vals[-1], vals[0], min(vals), max(vals), ratio", 0),
    (P, "vals[0], vals[-1], min(vals), max(vals), ratio", "vals[0], vals[-1], max(vals), min(vals), ratio", 0),
    (P, "ratio(sum(vals), len(vals), 2)", "ratio(sum(vals), len(vals) + 1, 2)", 0),
    (P, "ledgers = l1 - l0 if", "ledgers = l1 - l0 + 1 if", 0),
    (P, "elapsed = ratio(t1 - t0, 10 ** 9, 3)", "elapsed = ratio(t1 - t0, 10 ** 9, 2)", 0),
    (P, "elapsed = ratio(t1 - t0, 10 ** 9, 3)", "elapsed = ratio(t1, 10 ** 9, 3)", 0),
    (P, 'numbered = [s["i"] for s in S] == list(range(1, len(S) + 1))', "numbered = True", 0),
    (P, 'run["end"] and n_exp == len(S)', "n_exp == len(S)", 0),
    (P, "n_exp == len(S) and numbered", "numbered", 0),
    (P, 'numbered and run["bad"] == 0', "numbered", 0),
    (P, '"-" if not b or not a else "yes" if a == b else "no"', '"-" if not b or not a else "no" if a == b else "yes"', 0),
    (P, '"OK" if a == b else "WARN", "before and after', '"OK" if a != b else "WARN", "before and after', 0),
    (P, '    if not b or not a:\n        check("container_unchanged"', '    if not b and not a:\n        check("container_unchanged"', 0),
    (P, 'if s["gone"] or s["n"][0] != s["n"][1] or', 'if s["n"][0] != s["n"][1] or', 0),
    (P, 's["n"][0] != s["n"][1] or s["n"][0] != len', 's["n"][0] != len', 0),
    (P, ' or s["n"][0] != len(s["fds"]) + s["gone"]]', "]", 0),
    (P, '"OK" if not unstable else "WARN"', '"OK" if unstable else "WARN"', 0),
    (P, "if lims[i] != lims[i - 1]) if have_lim", "if lims[i] != lims[0]) if have_lim", 0),
    (P, 'soft = lims[-1][0] if have_lim else "-"', 'soft = lims[0][0] if have_lim else "-"', 0),
    (P, 'hard = lims[-1][1] if have_lim else "-"', 'hard = lims[0][1] if have_lim else "-"', 0),
    (P, '"OK" if changes == 0 else "WARN"', '"OK" if changes != 0 else "WARN"', 0),
    (P, "max(x for x in fdsizes if x is not None)", "min(x for x in fdsizes if x is not None)", 0),
    (P, "    kinds.sort(key=lambda k: (KIND_ORDER.index(k) if k in KIND_ORDER else len(KIND_ORDER), k))", "    kinds.sort()", 0),
    (P, 'per_kind[k] = [sum(1 for f in s["fds"] if f["kind"] == k) for s in listed]', 'per_kind[k] = [sum(1 for f in s["fds"] if f["kind"] != k) for s in listed]', 0),
    (P, "peak = max(totals)", "peak = min(totals)", 0),
    (P, 'peak_i = listed[totals.index(peak)]["i"]', 'peak_i = listed[-1]["i"]', 0),
    (P, "used_bp < HEADROOM_WARN_PCT * 100", "used_bp <= HEADROOM_WARN_PCT * 100", 0),
    (P, "ratio(peak * 100, soft_n, 2), soft_n - peak,", "ratio(peak * 100, soft_n, 2), soft_n + peak,", 0),
    (P, "ratio(peak * 100, soft_n, 2)", "ratio(peak * 100, hard_n, 2)", 1),
    (P, "ratio(peak * 100, soft_n, 2)", "ratio(peak * 10, soft_n, 2)", 2),
    (P, 'ratio(peak * 100, hard_n, 2) if hard_n else "-"', 'ratio(peak * 100, soft_n, 2) if hard_n else "-"', 0),
    (P, 'if f["kind"] in ("file", "delfile") and', 'if f["kind"] in ("file",) and', 0),
    (P, "nm.replace(\" \", \"_\"), v[0], v[-1], min(v), max(v)", "nm.replace(\" \", \"_\"), v[-1], v[0], min(v), max(v)", 0),
    (P, "nm.replace(\" \", \"_\"), v[0], v[-1], min(v), max(v)", "nm.replace(\" \", \"_\"), v[0], v[-1], max(v), min(v)", 0),
    (P, 'if f["kind"] == kd and f["name"] == nm)', 'if f["name"] == nm)', 0),
    (P, "op = [ck[k] for k in ck if k not in pk]", "op = [ck[k] for k in ck if k in pk]", 0),
    (P, "cl = [pk[k] for k in pk if k not in ck]", "cl = [pk[k] for k in pk if k in ck]", 0),
    (P, 'reused = len({f["fd"] for f in op} & {f["fd"] for f in cl})', 'reused = len({f["fd"] for f in op} | {f["fd"] for f in cl})', 0),
    (P, 'by_kind.setdefault(f["kind"], [0, 0])[0] += 1', 'by_kind.setdefault(f["kind"], [0, 0])[1] += 1', 0),
    (P, 'by_kind.setdefault(f["kind"], [0, 0])[1] += 1', 'by_kind.setdefault(f["kind"], [0, 0])[0] += 1', 0),
    (P, "opened_t += len(op)", "opened_t += len(cl)", 0),
    (P, "closed_t += len(cl)", "closed_t += len(op)", 0),
    (P, "reused_t += reused", "reused_t += 0", 0),
    (P, "opened_t, closed_t, opened_t - closed_t, reused_t, pairs,", "opened_t, closed_t, closed_t - opened_t, reused_t, pairs,", 0),
    (P, "ratio(opened_t, ledgers, 3) if ledgers and pairs == len(S) - 1", "ratio(closed_t, ledgers, 3) if ledgers and pairs == len(S) - 1", 0),
    (P, "ratio(opened_t, ledgers, 3) if ledgers and pairs == len(S) - 1", "ratio(opened_t, ledgers, 3) if ledgers", 0),
    (P, '(c["i"], len(op), len(cl), reused, len(c["fds"]))', '(c["i"], len(cl), len(op), reused, len(c["fds"]))', 0),
    (P, '(c["i"], len(op), len(cl), reused, len(c["fds"]))', '(c["i"], len(op), len(cl), reused, len(p["fds"]))', 0),
    (P, 'if not (p["listed"] and c["listed"]):', 'if not (p["listed"] or c["listed"]):', 0),
    (P, "rise = totals[-1] - totals[0]", "rise = totals[0] - totals[-1]", 0),
    (P, '"OK" if rise <= GROWTH_MAX else "WARN"', '"OK" if rise < GROWTH_MAX else "WARN"', 0),
    (P, "if len(listed) < 2 or not all_listed:", "if len(listed) < 1 or not all_listed:", 0),
    (P, "other = [sock[i] - peers[i] for i in range(len(S))]", "other = [peers[i] - sock[i] for i in range(len(S))]", 0),
    (P, "ok = min(other) >= 0 and", "ok = min(other) > 0 and", 0),
    (P, "max(other) - min(other) <= OTHER_SPAN_MAX", "max(other) - min(other) < OTHER_SPAN_MAX", 0),
    (P, "ok = min(other) >= 0 and max(other)", "ok = max(other)", 0),
    (P, "min(sock), max(sock), min(peers), max(peers), min(other), max(other)))", "max(sock), min(sock), min(peers), max(peers), min(other), max(other)))", 0),
    (P, "min(sock), max(sock), min(peers), max(peers), min(other), max(other)))", "min(sock), max(sock), max(peers), min(peers), min(other), max(other)))", 0),
    (P, "min(sock), max(sock), min(peers), max(peers), min(other), max(other)))", "min(sock), max(sock), min(peers), max(peers), max(other), min(other)))", 0),
    (P, 'mine = {f["id"] for f in s["fds"] if f["kind"] == "socket"}', 'mine = {f["fd"] for f in s["fds"] if f["kind"] == "socket"}', 1),
    (P, 'mine = {f["id"] for f in s["fds"] if f["kind"] == "socket"}', 'mine = {f["id"] for f in s["fds"] if f["kind"] != "socket"}', 2),
    (P, 'own.append(sum(1 for ino, x in s["s"] if x == c and ino in mine))', 'own.append(sum(1 for ino, x in s["s"] if x == c))', 0),
    (P, 'v = [sum(1 for _, x in s["s"] if x == c) for s in S]', 'v = [sum(1 for _, x in s["s"] if x != c) for s in S]', 0),
    (P, "min(v), max(v), min(own), max(own)))", "min(v), max(v), max(own), min(own)))", 0),
    (P, "nl.append(len(mine - seen))", "nl.append(len(seen - mine))", 0),
    (P, 'ln.append(sum(1 for ino, _ in s["s"] if ino not in mine))', "ln.append(len(seen - mine))", 0),
    (P, "(max(nl), min(ln), max(ln), noino))", "(min(nl), min(ln), max(ln), noino))", 0),
    (P, "(max(nl), min(ln), max(ln), noino))", "(max(nl), max(ln), min(ln), noino))", 0),
    (P, '"OK" if max(nl) <= RACE_MAX else "WARN"', '"OK" if max(nl) < RACE_MAX else "WARN"', 0),
    (P, '        if noino:\n            check("socket_listing", "UNKNOWN"', '        if not noino:\n            check("socket_listing", "UNKNOWN"', 0),
    (P, 'sets = [sum(1 for f in s["fds"] if f["kind"] == "eventpoll") for s in S]', 'sets = [sum(1 for f in s["fds"] if f["kind"] == "eventfd") for s in S]', 0),
    (P, 's["ep"].get(f["fd"]) != "ok")', 's["ep"].get(f["fd"]) == "ok")', 0),
    (P, "min(sets) > 0 and ep_missing == 0:", "min(sets) >= 0 and ep_missing == 0:", 0),
    (P, "min(sets) > 0 and ep_missing == 0:", "min(sets) > 0:", 0),
    (P, 'reg.append(len(s["e"]))', "reg.append(len(tf))", 0),
    (P, "stale.append(len(tf - fds))", "stale.append(len(fds - tf))", 0),
    (P, 'if f["kind"] == "socket" and f["fd"] not in tf))', 'if f["kind"] == "socket" and f["fd"] in tf))', 0),
    (P, 'if f["kind"] == "socket" and f["fd"] not in tf))', 'if f["fd"] not in tf))', 0),
    (P, '"OK" if max(stale) <= RACE_MAX else "WARN"', '"OK" if max(stale) < RACE_MAX else "WARN"', 0),
    (P, "min(reg), max(reg), max(stale), min(unreg), max(unreg)))", "max(reg), min(reg), max(stale), min(unreg), max(unreg)))", 0),
    (P, "min(reg), max(reg), max(stale), min(unreg), max(unreg)))", "min(reg), max(reg), min(stale), min(unreg), max(unreg)))", 0),
    (P, "min(reg), max(reg), max(stale), min(unreg), max(unreg)))", "min(reg), max(reg), max(stale), max(unreg), min(unreg)))", 0),
    (P, 'dmax = max(per_kind.get("delfile", [0]))', 'dmax = min(per_kind.get("delfile", [0]))', 0),
    (P, '"OK" if dmax == 0 else "WARN"', '"OK" if dmax != 0 else "WARN"', 0),
    (P, "share = ratio(totals[-1] * 100, al[-1], 2)", "share = ratio(totals[0] * 100, al[-1], 2)", 0),
    (P, "share = ratio(totals[-1] * 100, al[-1], 2)", "share = ratio(totals[-1] * 100, al[0], 2)", 0),
    (P, "al[0], al[-1], min(al), max(al), mx if", "al[-1], al[0], min(al), max(al), mx if", 0),
    (P, "al[0], al[-1], min(al), max(al), mx if", "al[0], al[-1], max(al), min(al), mx if", 0),
    (P, '"OK" if max(al) * 100 < HOST_WARN_PCT * mx else "WARN"', '"OK" if max(al) * 100 <= HOST_WARN_PCT * mx else "WARN"', 0),
    (P, '"OK" if max(al) * 100 < HOST_WARN_PCT * mx else "WARN"', '"OK" if min(al) * 100 < HOST_WARN_PCT * mx else "WARN"', 0),
    (P, "        if not mx:\n", "        if mx is None:\n", 0),
    (P, 'verdict = "WARN" if "WARN" in g else "UNKNOWN" if "UNKNOWN" in g else "OK"', 'verdict = "UNKNOWN" if "UNKNOWN" in g else "WARN" if "WARN" in g else "OK"', 0),
    (P, 'g.count("OK"), g.count("WARN"), g.count("UNKNOWN")))', 'g.count("OK"), g.count("UNKNOWN"), g.count("WARN")))', 0),
    (P, '{"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict]', '{"OK": 0, "WARN": 2, "UNKNOWN": 1}[verdict]', 0),
    (P, 'return ["error no samples"], 3', 'return ["error no samples"], 2', 0),
    (C, "{ so=$x; ha=${rest%% *}; }", "{ so=${rest%% *}; ha=$x; }", 0),
    (C, "FDSize:) a=$rest;; Threads:) b=$rest;;", "FDSize:) b=$rest;; Threads:) a=$rest;;", 0),
    (C, 'echo "nr alloc=$a unused=$b max=$c nr_open=$x"', 'echo "nr alloc=$b unused=$a max=$c nr_open=$x"', 0),
    (C, 'echo "nr alloc=$a unused=$b max=$c nr_open=$x"', 'echo "nr alloc=$a unused=$b max=$x nr_open=$c"', 0),
    (C, "flags:) fl=$b;; mnt_id:) mnt=$b;; ino:) ino=$b;;", "flags:) fl=$b;; mnt_id:) ino=$b;; ino:) mnt=$b;;", 0),
    (C, 'tfd:) ep="$ep$b ${d%% *}', 'tfd:) ep="$ep$b $d', 0),
    (C, "socket:\\[*\\]) k=socket;", "socket:\\[*\\]) k=pipe;", 0),
    (C, "pipe:\\[*\\]) k=pipe;", "pipe:\\[*\\]) k=socket;", 0),
    (C, '/*" (deleted)") k=delfile;', '/*" (deleted)") k=file;', 0),
    (C, "name=${t% (deleted)}; name=${name##*/};;", "name=${t% (deleted)};;", 0),
    (C, "id=$mnt:$ino; name=${t##*/};;", "id=$mnt:$ino; name=$t;;", 0),
    (C, 'then k=chr; elif [ -d "$l" ]; then k=dir;', 'then k=dir; elif [ -d "$l" ]; then k=chr;', 0),
    (C, 'if [ "$k" = eventpoll ]; then', 'if [ "$k" = eventfd ]; then', 0),
    (C, 'echo "ep $fd ok"', 'echo "ep $fd missing"', 0),
    (C, 'else echo "ep $fd missing"; fi', 'else echo "ep $fd ok"; fi', 0),
    (C, "x=${rest##*ino:}; x=${x%% *};;", "x=${rest##*sk:}; x=${x%% *};;", 0),
    (C, 'echo "s $x $a $b"; n=$((n+1))', 'echo "s $x $a $b $rest"; n=$((n+1))', 0),
    (C, '[ "$n" -gt 0 ] || echo "s missing"', '[ "$n" -ge 0 ] || echo "s missing"', 0),
    (C, 'echo "led ${s:--} peers=${p:--}"', 'echo "led ${p:--} peers=${s:--}"', 0),
    (C, '[ -L "$l" ] && m=$((m+1)); done', '[ -L "$l" ] && m=$((m+2)); done', 0),
    (C, '[ -L "$l" ] || continue; n=$((n+1)); one "$l"; done', 'n=$((n+1)); one "$l"; done', 0),
    (C, 'if [ "$so" = - ]; then echo "lim missing"', 'if [ "$so" != - ]; then echo "lim missing"', 0),
    (C, 'else echo "nr missing"; fi', 'else echo "nr alloc=0 unused=0 max=0 nr_open=0"; fi', 0),
    (C, 'else echo "n missing"; fi', 'else echo "n first=0 second=0"; fi', 0),
    (C, 'echo "@container after $(ins)"', 'echo "@container before $(ins)"', 0),
    (C, '    i=$((i+1))\n  done\n  echo "@container after', '    i=$((i+2))\n  done\n  echo "@container after', 0),
    (C, "*) k=other; id=$ino;;", "*) k=file; id=$ino;;", 0),
    (C, "k=${t#anon_inode:}; k=${k#[}; k=${k%]}; id=$ino;;", "k=${t#anon_inode:}; id=$ino;;", 0),
    (C, 'echo "f $fd $k $id $fl $name"', 'echo "f $fd $k $id $fl $t"', 0),
    (A, "(t[n] - t[1]) / 1e9", "(t[n] - t[1]) / 1e6", 0),
    (A, 'printf "window.ledgers %d\\n", led[n] - led[1]', 'printf "window.ledgers %d\\n", led[n] - led[2]', 0),
    (A, "if (tot[i] < mn) mn = tot[i]", "if (tot[i] > mn) mn = tot[i]", 0),
    (A, "mx, soft[n] - mx, mx * 100 / soft[n]", "mx, hard[n] - mx, mx * 100 / soft[n]", 0),
    (A, "mx, soft[n] - mx, mx * 100 / soft[n]", "mx, soft[n] - mx, mn * 100 / soft[n]", 0),
    (A, "ofd[parts[1]] = 1; ok[parts[2]]++ }", "ofd[parts[1]] = 1; ok[parts[1]]++ }", 0),
    (A, "if (parts[1] in ofd) r++", "if (!(parts[1] in ofd)) r++", 0),
    (A, "cur[$2, $3, $4] = 1", "cur[$2, $3] = 1", 0),
    (A, "cur[$2, $3, $4] = 1", "cur[$2, $4] = 1", 0),
    (A, "so += o; sc += c; sr += r", "so += c; sc += o; sr += r", 0),
    (A, "for (x in tfd) if (!(x in open)) st++", "for (x in tfd) if (x in open) st++", 0),
    (A, "for (x in sockfd) if (!(x in tfd)) un++", "for (x in sockfd) if (x in tfd) un++", 0),
    (A, "for (x in sockino) if (!(x in listed)) nl++", "for (x in sockino) if (x in listed) nl++", 0),
    (A, "if (!(sline[x] in sockino)) ln++", "if (sline[x] in sockino) ln++", 0),
    (A, "reg[n]++; tfd[$3] = 1; next", "reg[n]++; tfd[$2] = 1; next", 0),
    (A, 'o = kc["socket", i] - peers[i]', 'o = kc["file", i] - peers[i]', 0),
    (A, "alloc[1], alloc[n]", "alloc[n], alloc[1]", 0),
    (A, "sockfd[$2] = 1; sockino[$4] = 1", "sockfd[$2] = 1; sockino[$2] = 1", 0),
    (A, "pmin, pmax, omin, omax", "pmax, pmin, omin, omax", 0),
    (A, "a, k, b, k, s / n }", "a, k, b, k, s / nk }", 0),
    (A, "io[n] = o; ic[n] = c; ir[n] = r;", "io[n] = c; ic[n] = o; ir[n] = r;", 0),
    (S, 'if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then', 'if [ -n "$tv" ]; then', 0),
    (S, '[ "$bad" -eq 0 ] && [ "$n" -ge 40 ]', '[ "$n" -ge 40 ]', 0),
    (S, '[ "$bad" -eq 0 ] && [ "$n" -ge 40 ]', '[ "$bad" -eq 0 ]', 0),
    (S, 'hit = (s == "");', "hit = 1;", 0),
]


def main():
    tmp = tempfile.mkdtemp(prefix="fdcensus-mutants.")
    found = survived = unapplied = 0
    try:
        work = os.path.join(tmp, "w")
        for i, (name, old, new, which) in enumerate(MUTANTS, 1):
            if os.path.isdir(work):
                shutil.rmtree(work)
            shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "__pycache__"))
            path = os.path.join(work, name)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            count = text.count(old)
            label = "%3d %s: %s -> %s" % (i, name, " ".join(old.split())[:60], " ".join(new.split())[:60])
            if (which == 0 and count != 1) or (which in (1, 2) and count != 2):
                unapplied += 1
                print("NOTAPPLIED %s (text found %d times)" % (label, count))
                continue
            at = text.find(old) if which in (0, 1) else text.find(old, text.find(old) + 1)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text[:at] + new + text[at + len(old):])
            p = subprocess.run([sys.executable, os.path.join(work, "selftest.py")], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, universal_newlines=True, timeout=300)
            lines = p.stdout.rstrip("\n").split("\n")
            fails = sum(1 for l in lines if l.startswith("FAIL "))
            if p.returncode == 1 and fails and lines[-1].startswith("checks="):
                found += 1
                print("FOUND    %s (%d checks failed)" % (label, fails))
            else:
                survived += 1
                why = "self-test passed" if p.returncode == 0 else "self-test stopped without its last line"
                print("SURVIVED %s (%s)" % (label, why))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants=%d found=%d survived=%d not_applied=%d" % (len(MUTANTS), found, survived, unapplied))
    return 0 if found == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
