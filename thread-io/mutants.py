#!/usr/bin/env python3
"""Error injection for threadio.py and host-collect.sh: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Use: python3 mutants.py     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "threadio.py", "host-collect.sh"
M = [  # file, text (must occur exactly once), replacement
    # --- reading the file
    (PY, 'WB, WC, RC, RB = 5, 1, 0, 4', 'WB, WC, RC, RB = 4, 1, 0, 5'),
    (PY, 'WB, WC, RC, RB = 5, 1, 0, 4', 'WB, WC, RC, RB = 5, 0, 1, 4'),
    (PY, '        if not line.strip():\n            continue\n', ''),
    (PY, 'elif w[0] == "@container" and w[1] in ("before", "after"):', 'elif w[0] == "@container" and w[1] in ("before",):'),
    (PY, 'd[w[1]] = " ".join(w[2:])', 'd[w[1]] = w[2]'),
    (PY, '            elif cur is None:\n                d["unreadable"] += 1\n', ''),
    (PY, 'elif w[0] in ("p", "q") and len(w) == 9:', 'elif w[0] in ("p", "q") and len(w) >= 2:'),
    (PY, 'vals = tuple(int(x) for x in w[1:8])', 'vals = tuple(int(x) for x in w[2:9])'),
    (PY, 'if min(vals) < 0 or cur[w[0]] is not None:', 'if cur[w[0]] is not None:'),
    (PY, 'if min(vals) < 0 or cur[w[0]] is not None:', 'if min(vals) < 0:'),
    (PY, '                    d["unreadable"] += 1\n                else:\n                    cur[w[0]] = vals', '                    d["unreadable"] += 0\n                else:\n                    cur[w[0]] = vals'),
    (PY, 'cur["start"] = int(w[8])', 'cur["start"] = int(w[7])'),
    (PY, 'cur["led"] = int(w[1]) if len(w) == 2 else None', 'cur["led"] = int(w[1]) if len(w) == 2 else 0'),
    (PY, 'elif w[0] == "gone" and len(w) == 2:', 'elif w[0] == "gone":'),
    (PY, 'd["gone"] += 1', 'd["gone"] += 0'),
    (PY, 'elif w[0] == "t" and len(w) >= 11:', 'elif w[0] == "t" and len(w) >= 10:'),
    (PY, 'key = (int(w[1]), int(w[2]))', 'key = (int(w[1]), 0)'),
    (PY, 'vals = tuple(int(x) for x in w[3:10])', 'vals = tuple(int(x) for x in w[2:9])'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if min(vals) < 0:'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if key in cur["threads"]:'),
    (PY, 'cur["threads"][key] = (vals, " ".join(w[10:]))', 'cur["threads"][key] = (vals, w[10])'),
    (PY, '            else:\n                d["unreadable"] += 1\n        except', '            else:\n                d["unreadable"] += 0\n        except'),
    (PY, '        except (ValueError, IndexError):\n            d["unreadable"] += 1', '        except (ValueError, IndexError):\n            d["unreadable"] += 0'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) >= names.count(best)'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) < names.count(best)'),
    # --- window and identity
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if len(S) != want or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or len(S) != want:'),
    (PY, 's["p"] is None or s["q"] is None or not s["threads"] for s in S', 's["q"] is None or not s["threads"] for s in S'),
    (PY, 's["p"] is None or s["q"] is None or not s["threads"] for s in S', 's["p"] is None or not s["threads"] for s in S'),
    (PY, 's["p"] is None or s["q"] is None or not s["threads"] for s in S', 's["p"] is None or s["q"] is None for s in S'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] != d["after"] or'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] is None or'),
    (PY, 'or len({s["start"] for s in S}) != 1:', 'or False:'),
    (PY, 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"]', 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"] + 1000000'),
    (PY, 'if r["elapsed_ns"] <= 0:', 'if r["elapsed_ns"] < 0:'),
    (PY, 'r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else None',
         'r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else 0'),
    (PY, 'r["ledgers"] = (last["led"] - first["led"]) if None not in (first["led"], last["led"]) else None',
         'r["ledgers"] = (last["led"] - S[1]["led"]) if None not in (first["led"], last["led"]) else None'),
    # --- threads
    (PY, 'back += sum(1 for x, y in zip(a[0], b[0]) if y < x)', 'back += sum(1 for x, y in zip(a[0], b[0]) if y <= x)'),
    (PY, 'back += sum(1 for x, y in zip(a[0], b[0]) if y < x)', 'back += 0'),
    (PY, 'back += sum(1 for x, y in zip(a[0], b[0]) if y < x)', 'back += any(y < x for x, y in zip(a[0], b[0]))'),
    (PY, 'in_first, in_last = k in first["threads"], k in last["threads"]', 'in_last, in_first = k in first["threads"], k in last["threads"]'),
    (PY, 'base = seen[0][0] if in_first else ZERO', 'base = seen[0][0]'),
    (PY, 'base = seen[0][0] if in_first else ZERO', 'base = ZERO'),
    (PY, 'delta = sub(seen[-1][0], base)', 'delta = sub(last["threads"].get(k, seen[0])[0], base)'),
    (PY, '(False, True): "born",', '(False, True): "exited",'),
    (PY, '(True, False): "exited", (False, False): "transient"', '(True, False): "transient", (False, False): "exited"'),
    (PY, '"samples": len(seen),', '"samples": len(S),'),
    (PY, '"names": len(set(names)),', '"names": len(names),'),
    (PY, '"name": label(names),', '"name": names[-1],'),
    (PY, 'key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"])', 'key=lambda t: (t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"])'),
    (PY, 'key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"])', 'key=lambda t: (-t["d"][WB], t["d"][WC], -t["d"][RC], t["tid"], t["start"])'),
    (PY, 'key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"])', 'key=lambda t: (-t["d"][WB], -t["d"][WC], t["d"][RC], t["tid"], t["start"])'),
    (PY, 'key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], t["tid"], t["start"])', 'key=lambda t: (-t["d"][WB], -t["d"][WC], -t["d"][RC], -t["tid"], t["start"])'),
    (PY, 'g[0] += 1', 'g[0] = 1'),
    (PY, 'groups.setdefault(t["name"], [0, ZERO])', 'groups.setdefault(str(t["tid"]) + t["name"], [0, ZERO])'),
    (PY, 'key=lambda kv: (-kv[1][1][WB], -kv[1][1][WC], kv[0])', 'key=lambda kv: (kv[1][1][WB], -kv[1][1][WC], kv[0])'),
    (PY, 'key=lambda kv: (-kv[1][1][WB], -kv[1][1][WC], kv[0])', 'key=lambda kv: (-kv[1][1][WB], -kv[1][1][WC])'),
    # --- process and reconciliation
    (PY, 'r["proc"] = sub(last["p"], first["p"])', 'r["proc"] = sub(last["q"], first["p"])'),
    (PY, 'r["proc"] = sub(last["p"], first["p"])', 'r["proc"] = sub(last["p"], first["q"])'),
    (PY, 'back += sum(1 for x, y in zip(a["q"], b["p"]) if y < x)', 'back += 0  # between samples'),
    (PY, 'back += sum(1 for x, y in zip(a["q"], b["p"]) if y < x)', 'back += sum(1 for x, y in zip(a["q"], b["p"]) if y <= x)'),
    (PY, 'back += sum(1 for x, y in zip(s["p"], s["q"]) if y < x)', 'back += 0  # inside a sample'),
    (PY, 'r["maxthreads"] = max(len(s["threads"]) for s in S)', 'r["maxthreads"] = len(last["threads"])'),
    (PY, 'r["tol"] = add(sub(first["q"], first["p"]), sub(last["q"], last["p"]))', 'r["tol"] = sub(last["q"], last["p"])'),
    (PY, 'r["tol"] = add(sub(first["q"], first["p"]), sub(last["q"], last["p"]))', 'r["tol"] = sub(first["q"], first["p"])'),
    (PY, 'r["unattributed"] = sub(r["proc"], tot)', 'r["unattributed"] = sub(tot, r["proc"])'),
    (PY, 'r["ended"] = r["life"]["exited"] + r["life"]["transient"] + d["gone"]', 'r["ended"] = r["life"]["exited"] + r["life"]["transient"]'),
    (PY, 'r["ended"] = r["life"]["exited"] + r["life"]["transient"] + d["gone"]', 'r["ended"] = r["life"]["exited"] + d["gone"]'),
    (PY, 'r["ended"] = r["life"]["exited"] + r["life"]["transient"] + d["gone"]', 'r["ended"] = r["life"]["transient"] + d["gone"]'),
    (PY, 'r["renamed"] = sum(1 for t in r["threads"] if t["names"] > 1)', 'r["renamed"] = sum(1 for t in r["threads"] if t["names"] > 2)'),
    (PY, 'if abs(u) <= tol:', 'if abs(u) < tol:'),
    (PY, 'if abs(u) <= tol:', 'if u <= tol:'),
    (PY, 'if abs(u) <= tol:', 'if abs(u) <= tol + 1:'),
    (PY, 'elif u > 0 and r["ended"] > 0:', 'elif r["ended"] > 0:'),
    (PY, 'elif u > 0 and r["ended"] > 0:', 'elif u > 0:'),
    (PY, 'led = (b["led"] - a["led"]) if None not in (a["led"], b["led"]) else None', 'led = (b["led"] - a["led"]) if None not in (a["led"], b["led"]) else 0'),
    (PY, 'r["intervals"].append((b["i"], b["t_ns"] - a["t_ns"], led, sub(b["p"], a["p"])))', 'r["intervals"].append((b["i"], b["t_ns"] - a["t_ns"], led, sub(b["q"], a["p"])))'),
    (PY, 'r["intervals"].append((b["i"], b["t_ns"] - a["t_ns"], led, sub(b["p"], a["p"])))', 'r["intervals"].append((b["i"], b["t_ns"] - first["t_ns"], led, sub(b["p"], a["p"])))'),
    (PY, 'r["intervals"].append((b["i"], b["t_ns"] - a["t_ns"], led, sub(b["p"], a["p"])))', 'r["intervals"].append((a["i"], b["t_ns"] - a["t_ns"], led, sub(b["p"], a["p"])))'),
    # --- since start
    (PY, 'r["since_p"], r["since_q"] = last["p"], last["q"]', 'r["since_p"], r["since_q"] = last["q"], last["q"]'),
    (PY, 'r["since_p"], r["since_q"] = last["p"], last["q"]', 'r["since_p"], r["since_q"] = last["p"], last["p"]'),
    (PY, 'r["since_live"] = live(last)', 'r["since_live"] = live(first)'),
    (PY, 'key=lambda kv: (-kv[1][0][WB], -kv[1][0][WC], -kv[1][0][RC], kv[0]))', 'key=lambda kv: (kv[1][0][WB], -kv[1][0][WC], -kv[1][0][RC], kv[0]))'),
    (PY, 'key=lambda kv: (-kv[1][0][WB], -kv[1][0][WC], -kv[1][0][RC], kv[0]))', 'key=lambda kv: (-kv[1][0][WB], kv[1][0][WC], -kv[1][0][RC], kv[0]))'),
    (PY, 'r["ex_lo"] = sub(last["p"], r["since_live"])', 'r["ex_lo"] = sub(last["q"], r["since_live"])'),
    (PY, 'r["ex_hi"] = sub(last["q"], r["since_live"])', 'r["ex_hi"] = sub(last["p"], r["since_live"])'),
    (PY, 'r["grow_lo"] = sub(r["ex_lo"], sub(first["q"], f_live))', 'r["grow_lo"] = sub(r["ex_lo"], sub(first["p"], f_live))'),
    (PY, 'r["grow_hi"] = sub(r["ex_hi"], sub(first["p"], f_live))', 'r["grow_hi"] = sub(r["ex_hi"], sub(first["q"], f_live))'),
    (PY, 'f_live = live(first)', 'f_live = live(last)'),
    (PY, 'r["g_rem"] = "OK" if min(r["ex_hi"]) >= 0 else "OFF"', 'r["g_rem"] = "OK" if min(r["ex_hi"]) > 0 else "OFF"'),
    (PY, 'r["g_rem"] = "OK" if min(r["ex_hi"]) >= 0 else "OFF"', 'r["g_rem"] = "OK" if min(r["ex_hi"]) >= -1 else "OFF"'),
    (PY, 'r["g_rem"] = "OK" if min(r["ex_hi"]) >= 0 else "OFF"', 'r["g_rem"] = "OK" if max(r["ex_hi"]) >= 0 else "OFF"'),
    # --- printing
    (PY, 'return "%.2f" % (100.0 * a / b) if b > 0 else "n/a"', 'return "%.2f" % (100.0 * a / b) if b > 1 << 62 else "n/a"'),
    (PY, 'return "%.2f" % (100.0 * a / b) if b > 0 else "n/a"', 'return "%.2f" % (100.0 * a / max(b, 1))'),
    (PY, 'return "%.1f" % (a / b) if b else "n/a"', 'return "%.1f" % (a / b) if b is not None else "n/a"'),
    (PY, 'out.append("window samples=%d complete=no" % r["n"])', 'out.append("window samples=%d complete=no" % 0)'),
    (PY, 'out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))\n        return out, 3', 'out.append("overall UNKNOWN reasons=%s" % ",".join(r["unknown"]))\n        return out, 2'),
    (PY, 'r["n"], r["elapsed_ns"] / 1e9, "n/a" if led is None else led, r["maxthreads"]))', 'r["n"], r["elapsed_ns"] / 1e9, led or "n/a", r["maxthreads"]))'),
    (PY, 'per(P[WB], led), per(P[WC], led), per(P[RC], led), per(P[RB], led), per(P[3], led), pct(P[RB], P[RC])))', 'per(P[WB], led), per(P[WC], led), per(P[RC], led), per(P[RB], led), per(P[2], led), pct(P[RB], P[RC])))'),
    (PY, 'per(P[WB], led), per(P[WC], led), per(P[RC], led), per(P[RB], led), per(P[3], led), pct(P[RB], P[RC])))', 'per(P[WB], led), per(P[WC], led), per(P[RC], led), per(P[RB], led), per(P[3], led), pct(P[RB], P[WC])))'),
    (PY, 'x["tid"], x["start"], x["life"], x["samples"], seven(v), pct(v[WB], P[WB]),', 'x["tid"], x["start"], x["life"], x["samples"], seven(v), pct(v[WB], r["attributed"][WB]),'),
    (PY, 'pct(v[WC], P[WC]), pct(v[RC], P[RC]), per(v[WB], led), x["names"], x["name"]))', 'pct(v[WC], P[WC]), pct(v[RC], P[RC]), per(v[WC], led), x["names"], x["name"]))'),
    (PY, 'n, seven(v), pct(v[WB], P[WB]), pct(v[WC], P[WC]), pct(v[RC], P[RC]), name))', 'n, seven(v), pct(v[WB], P[WB]), pct(v[WC], P[WC]), pct(v[RC], P[WC]), name))'),
    (PY, 'i, dt / 1e9, "n/a" if il is None else il, v[RC], v[WC], v[RB], v[WB]))', 'i, dt / 1e9, "n/a" if il is None else il, v[RC], v[WC], v[WB], v[RB]))'),
    (PY, 'f, P[i], r["attributed"][i], r["unattributed"][i], r["tol"][i], r["grades"][i]))', 'f, P[i], r["attributed"][i], r["unattributed"][i], r["tol"][i], r["grades"][0]))'),
    (PY, '"name=%s" % (tid, start, seven(v), pct(v[WB], sp[WB]), pct(v[WC], sp[WC]),', '"name=%s" % (tid, start, seven(v), pct(v[WB], P[WB]), pct(v[WC], sp[WC]),'),
    (PY, 'pct(r["ex_lo"][WB], sp[WB]), pct(r["ex_hi"][WB], sq[WB]),', 'pct(r["ex_lo"][WB], sp[WB]), pct(r["ex_hi"][WB], sp[WC]),'),
    (PY, 'pct(r["ex_lo"][RC], sp[RC]), pct(r["ex_hi"][RC], sq[RC]),', 'pct(r["ex_lo"][RC], sp[RC]), pct(r["ex_hi"][RC], sp[RC]),'),
    (PY, 'pct(r["ex_lo"][RB], sp[RB]), pct(r["ex_hi"][RB], sq[RB])))', 'pct(r["ex_lo"][RB], sp[RC]), pct(r["ex_hi"][RB], sq[RB])))'),
    (PY, '"UNKNOWN" if "incomplete" in r["unknown"] else "OK")', '"WATCH" if "incomplete" in r["unknown"] else "OK")'),
    (PY, '"UNKNOWN" if "restarted" in r["unknown"] else "OK")', '"OFF" if "restarted" in r["unknown"] else "OK")'),
    (PY, 'check("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")', 'check("counters_forward", r["back"], "UNKNOWN" if r["back"] > 1 else "OK")'),
    (PY, 'worst_rec = max(r["grades"], key=lambda g: RANK[g])', 'worst_rec = r["grades"][WC]'),
    (PY, 'check("exited_remainder", min(r["ex_hi"]), r["g_rem"])', 'check("exited_remainder", min(r["ex_lo"]), r["g_rem"])'),
    (PY, 'worst = max(grades, key=lambda g: RANK[g])\n    out.append("overall %s" % worst)', 'worst = grades[3]\n    out.append("overall %s" % worst)'),
    (PY, 'RANK = {"OK": 0, "WATCH": 1, "OFF": 2, "UNKNOWN": 3}', 'RANK = {"OK": 0, "WATCH": 2, "OFF": 1, "UNKNOWN": 3}'),
    (PY, '    if len(argv) != 2:\n        sys.stderr.write(__doc__)\n        return 64', '    if len(argv) != 2:\n        sys.stderr.write(__doc__)\n        return 2'),
    (PY, '    print("\\n".join(out))\n    return code', '    print("\\n".join(out))\n    return 0'),
    # --- collector
    (SH, 'N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}', 'N=${1:-15}; IV=${2:-60}; C=${3:-postfiatd}'),
    (SH, 'rchar:) a=$v;; wchar:) b=$v;;', 'rchar:) b=$v;; wchar:) a=$v;;'),
    (SH, 'syscr:) c=$v;; syscw:) d=$v;;', 'syscr:) d=$v;; syscw:) c=$v;;'),
    (SH, 'read_bytes:) e=$v;; write_bytes:) f=$v;;', 'read_bytes:) f=$v;; write_bytes:) e=$v;;'),
    (SH, '[ -n "$a" ] && [ -n "$b" ] &&', '[ -n "$b" ] &&'),
    (SH, '[ -n "$a" ] && [ -n "$b" ] &&', '[ -n "$a" ] &&'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$c" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$c" ] && [ -n "$d" ] && [ -n "$f" ] && [ -n "$g" ] || return 1'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$g" ] || return 1'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] || return 1'),
    (SH, 'echo "$a $b $c $d $e $f $g"', 'echo "$a $b $c $d $e $g $f"'),
    (SH, '    { echo "gone $tid"; return; }', '    { return; }'),
    (SH, 'set -- ${st##*) }          # fields', 'set -- ${st#*) }          # fields'),
    (SH, 'echo "t $tid ${20} $io $cm"', 'echo "t $tid ${19} $io $cm"'),
    (SH, 'echo "t $tid ${20} $io $cm"', 'echo "t $tid ${20} $io ${cm%% *}"'),
    (SH, 'io=$(io7 "$ROOT/proc/$P/io") && echo "p $io ${20}"', 'io=$(io7 "$ROOT/proc/$P/io"); echo "p $io ${20}"'),
    (SH, 'io=$(io7 "$ROOT/proc/$P/io") && echo "p $io ${20}"', 'io=$(io7 "$ROOT/proc/$P/io") && echo "p $io ${19}"'),
    (SH, 'io=$(io7 "$ROOT/proc/$P/io") && echo "q $io $(date +%s%N)"', 'io=$(io7 "$ROOT/proc/$P/io") && echo "q $io"'),
    (SH, 'while [ "$i" -le "$N" ]; do', 'while [ "$i" -lt "$N" ]; do'),
    (SH, 'echo "led $(led)"', 'echo "led"'),
    (SH, '  echo "@container after $(ins)"\n', ''),
    (SH, '  echo "@end"\n', ''),
    (SH, 'echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"', 'echo "@begin collector=1 kernel=$(uname -r) n=$IV interval=$N"'),
]


def main():
    src = {f: open(os.path.join(HERE, f)).read() for f in (PY, SH)}
    tmp = tempfile.mkdtemp(prefix="threadio-mutants.")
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
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("threadio-mutants."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d" % (killed + survived, killed, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
