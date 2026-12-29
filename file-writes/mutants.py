#!/usr/bin/env python3
"""Error injection for filewrites.py and host-collect.sh: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Use: python3 mutants.py     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "filewrites.py", "host-collect.sh"
M = [  # file, text (must occur exactly once), replacement
    # --- constants and kinds
    (PY, 'WC, SW, WB, CW = 1, 3, 5, 6', 'WC, SW, WB, CW = 1, 3, 4, 6'),
    (PY, 'WC, SW, WB, CW = 1, 3, 5, 6', 'WC, SW, WB, CW = 0, 3, 5, 6'),
    (PY, 'O_APPEND = 0o2000', 'O_APPEND = 0o1000'),
    (PY, 'BLOCK = 512          # st_blocks unit', 'BLOCK = 4096          # st_blocks unit'),
    (PY, 'DELETED = " (deleted)"', 'DELETED = "(deleted)"'),
    (PY, 'base = path.rsplit("/", 1)[-1]', 'base = path'),
    (PY, 'if path.startswith("/dev/"):', 'if path.startswith("/dev"):'),
    (PY, 'if path.startswith("/dev/"):', 'if "/dev/" in path:'),
    (PY, 'if base.endswith("-wal"):', 'if "-wal" in base:'),
    (PY, 'if base.endswith("-shm"):', 'if "-shm" in base:'),
    (PY, 'if base.endswith("-journal"):', 'if "-journal" in base:'),
    (PY, 'if base == "nudb.dat":', 'if base.endswith("nudb.dat"):'),
    (PY, 'if base == "nudb.key":', 'if base.endswith(".key"):'),
    (PY, 'if base == "nudb.log":', 'if base.endswith("nudb.log"):'),
    (PY, 'if base.endswith(".db") or base.endswith(".sqlite"):', 'if base.endswith(".db"):'),
    (PY, 'if base.endswith(".db") or base.endswith(".sqlite"):', 'if ".db" in base or base.endswith(".sqlite"):'),
    (PY, 'if base.endswith(".db") or base.endswith(".sqlite"):', 'if base.endswith(".db") or ".sqlite" in base:'),
    (PY, 'if base.endswith(".log"):', 'if ".log" in base:'),
    # --- reading the file
    (PY, '        if not line.strip():\n            continue\n', ''),
    (PY, 'd["n"], d["interval"] = int(kv["n"]), int(kv["interval"])', 'd["n"], d["interval"] = int(kv["interval"]), int(kv["n"])'),
    (PY, 'elif w[0] == "@container" and w[1] in ("before", "after"):', 'elif w[0] == "@container" and w[1] in ("before",):'),
    (PY, 'd[w[1]] = " ".join(w[2:])', 'd[w[1]] = w[2]'),
    (PY, 'd["end"] = True', 'd["end"] = False'),
    (PY, '            elif cur is None:\n                d["unreadable"] += 1\n', ''),
    (PY, 'elif w[0] in ("p", "q") and len(w) == (8 if w[0] == "p" else 9):', 'elif w[0] in ("p", "q") and len(w) >= 8:'),
    (PY, 'vals = tuple(int(x) for x in w[1:8])', 'vals = tuple(int(x) for x in w[2:9])'),
    (PY, 'if min(vals) < 0 or cur[w[0]] is not None:', 'if cur[w[0]] is not None:'),
    (PY, 'if min(vals) < 0 or cur[w[0]] is not None:', 'if min(vals) < 0:'),
    (PY, '                    d["unreadable"] += 1\n                else:\n                    cur[w[0]] = vals', '                    d["unreadable"] += 0\n                else:\n                    cur[w[0]] = vals'),
    (PY, 'cur["led"] = int(w[1]) if len(w) == 2 else None', 'cur["led"] = int(w[1]) if len(w) == 2 else 0'),
    (PY, 'elif w[0] == "gone" and len(w) == 2:', 'elif w[0] == "gone":'),
    (PY, 'd["gone"] += 1', 'd["gone"] += 0'),
    (PY, 'elif w[0] == "o" and len(w) == 4:', 'elif w[0] == "o" and len(w) >= 4:'),
    (PY, 'int(w[1]), int(w[2], 8)', 'int(w[1]), int(w[2])'),
    (PY, 'cur["others"][w[3]] = cur["others"].get(w[3], 0) + 1\n                cur["fds"] += 1', 'cur["others"][w[3]] = cur["others"].get(w[3], 0) + 1'),
    (PY, 'cur["others"][w[3]] = cur["others"].get(w[3], 0) + 1\n', 'cur["others"][w[3]] = 1\n'),
    (PY, 'rec["pos_bad"])}\n                cur["fds"] += 1', 'rec["pos_bad"])}\n                cur["fds"] += 0'),
    (PY, 'flags, pos = int(w[2], 8), int(w[3])', 'flags, pos = int(w[2]), int(w[3])'),
    (PY, 'dev, ino, size, blocks = int(w[4]), int(w[5]), int(w[6]), int(w[7])', 'dev, ino, size, blocks = int(w[4]), int(w[5]), int(w[7]), int(w[6])'),
    (PY, 'path = line.split(None, 8)[8]', 'path = w[8]'),
    (PY, 'if min(pos, size, blocks) < 0:', 'if min(size, blocks) < 0:'),
    (PY, 'if min(pos, size, blocks) < 0:', 'if min(pos, blocks) < 0:'),
    (PY, 'if min(pos, size, blocks) < 0:', 'if min(pos, size) < 0:'),
    (PY, '                    d["unreadable"] += 1\n                    continue', '                    continue'),
    (PY, 'key = (dev, ino)', 'key = (0, ino)'),
    (PY, 'key = (dev, ino)', 'key = (dev, 0)'),
    (PY, 'nfd = rec["nfd"] + 1 if rec else 1', 'nfd = 1'),
    (PY, '"append": bool(flags & O_APPEND) or bool(rec and rec["append"]),', '"append": bool(flags & O_APPEND),'),
    (PY, '"pos": pos if flags & O_APPEND else (rec["pos"] if rec else None),', '"pos": pos,'),
    (PY, '"pos_bad": (bool(flags & O_APPEND) and pos > size) or bool(rec and rec["pos_bad"])}', '"pos_bad": (bool(flags & O_APPEND) and pos > size)}'),
    (PY, '"pos_bad": (bool(flags & O_APPEND) and pos > size) or bool(rec and rec["pos_bad"])}', '"pos_bad": (bool(flags & O_APPEND) and pos >= size) or bool(rec and rec["pos_bad"])}'),
    (PY, '"pos_bad": (bool(flags & O_APPEND) and pos > size) or bool(rec and rec["pos_bad"])}', '"pos_bad": (pos > size) or bool(rec and rec["pos_bad"])}'),
    (PY, '            else:\n                d["unreadable"] += 1\n        except', '            else:\n                d["unreadable"] += 0\n        except'),
    (PY, '        except (ValueError, IndexError, KeyError):\n            d["unreadable"] += 1', '        except (ValueError, IndexError, KeyError):\n            d["unreadable"] += 0'),
    # --- window
    (PY, 'if not d["end"] or want is None or len(S) != want or d["unreadable"]:', 'if want is None or len(S) != want or d["unreadable"]:'),
    (PY, 'if not d["end"] or want is None or len(S) != want or d["unreadable"]:', 'if not d["end"] or want is None or d["unreadable"]:'),
    (PY, 'if not d["end"] or want is None or len(S) != want or d["unreadable"]:', 'if not d["end"] or want is None or len(S) != want:'),
    (PY, 'if d["before"] is None or d["before"] != d["after"]:', 'if d["before"] != d["after"]:'),
    (PY, 'if d["before"] is None or d["before"] != d["after"]:', 'if d["before"] is None:'),
    (PY, 's["p"] is None or s["q"] is None or not s["files"] for s in S', 's["q"] is None or not s["files"] for s in S'),
    (PY, 's["p"] is None or s["q"] is None or not s["files"] for s in S', 's["p"] is None or not s["files"] for s in S'),
    (PY, 's["p"] is None or s["q"] is None or not s["files"] for s in S', 's["p"] is None or s["q"] is None for s in S'),
    (PY, 'or S[-1]["t_ns"] - S[0]["t_ns"] <= 0:', 'or S[-1]["t_ns"] - S[0]["t_ns"] < 0:'),
    (PY, 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"]', 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"] + 1000000'),
    (PY, 'r["ledgers"] = (last["led"] - first["led"]) if None', 'r["ledgers"] = (last["led"] - S[1]["led"]) if None'),
    (PY, 'back += sum(1 for x, y in zip(a["p"], b["p"]) if y < x)', 'back += sum(1 for x, y in zip(a["p"], b["p"]) if y <= x)'),
    (PY, 'back += sum(1 for x, y in zip(a["p"], b["p"]) if y < x)', 'back += 0'),
    (PY, 'back += sum(1 for x, y in zip(a["p"], b["p"]) if y < x)', 'back += any(y < x for x, y in zip(a["p"], b["p"]))'),
    (PY, 'back += sum(1 for s in S for x, y in zip(s["p"], s["q"]) if y < x)', 'back += sum(1 for s in S for x, y in zip(s["p"], s["q"]) if y <= x)'),
    (PY, 'back += sum(1 for s in S for x, y in zip(s["p"], s["q"]) if y < x)', 'back += 0'),
    # --- files
    (PY, 'path = seen[-1]["path"]', 'path = seen[0]["path"]'),
    (PY, 'clean = path[:-len(DELETED)] if deleted else path', 'clean = path'),
    (PY, 'for a, b in zip(seen, seen[1:]):', 'for a, b in zip(seen, seen[2:]):'),
    (PY, 'grown += max(ds, 0)', 'grown += ds'),
    (PY, 'shrunk += max(-ds, 0)', 'shrunk += -ds'),
    (PY, 'bg += max(db, 0)', 'bg += db'),
    (PY, 'bs += max(-db, 0)', 'bs += -db'),
    (PY, '(False, True): "opened",', '(False, True): "closed",'),
    (PY, '(True, False): "closed",', '(True, False): "opened",'),
    (PY, '(False, False): "transient"}', '(False, False): "opened"}'),
    (PY, '[(k in first["files"], k in last["files"])]', '[(k in last["files"], k in first["files"])]'),
    (PY, '"size_first": seen[0]["size"], "size_last": seen[-1]["size"],', '"size_first": seen[-1]["size"], "size_last": seen[0]["size"],'),
    (PY, '"net": grown - shrunk,', '"net": grown + shrunk,'),
    (PY, '"alloc_net": (bg - bs) * BLOCK,', '"alloc_net": (bg + bs) * BLOCK,'),
    (PY, '"pos_delta": (seen[-1]["pos"] - seen[0]["pos"])', '"pos_delta": (seen[-1]["pos"] - seen[1]["pos"])'),
    (PY, '        if kind == "device":\n            continue\n', ''),
    (PY, 'paths.setdefault(clean, set()).add(k)', 'paths.setdefault(path, set()).add(k[0])'),
    (PY, '            appenders += 1\n', '            appenders += 2\n'),
    (PY, 'pos_bad += sum(1 for x in seen if x["pos_bad"])', 'pos_bad += 0'),
    (PY, 'for t in (g, tot):', 'for t in (g,):'),
    (PY, 'for t in (g, tot):', 'for t in (tot,):'),
    (PY, 'for c in ("grown", "shrunk", "net", "alloc_grown", "alloc_net"):', 'for c in ("grown", "shrunk", "net", "alloc_grown"):'),
    (PY, 'r["files"].sort(key=lambda f: (-f["grown"], f["path"], f["id"]))', 'r["files"].sort(key=lambda f: (f["grown"], f["path"], f["id"]))'),
    (PY, 'r["files"].sort(key=lambda f: (-f["grown"], f["path"], f["id"]))', 'r["files"].sort(key=lambda f: (-f["grown"], f["id"]))'),
    (PY, 'r["replaced"] = sum(1 for v in paths.values() if len(v) > 1)', 'r["replaced"] = sum(1 for v in paths.values() if len(v) >= 1)'),
    (PY, 'r["replaced"] = sum(1 for v in paths.values() if len(v) > 1)', 'r["replaced"] = sum(1 for v in paths.values() if len(v) > 2)'),
    # --- process counters and reconciliation
    (PY, 'r["proc"] = tuple(b - a for a, b in zip(first["p"], last["p"]))', 'r["proc"] = tuple(b - a for a, b in zip(first["p"], last["q"]))'),
    (PY, 'r["lo"] = tuple(b - a for a, b in zip(first["q"], last["p"]))', 'r["lo"] = tuple(b - a for a, b in zip(first["p"], last["p"]))'),
    (PY, 'r["hi"] = tuple(b - a for a, b in zip(first["p"], last["q"]))', 'r["hi"] = tuple(b - a for a, b in zip(first["q"], last["q"]))'),
    (PY, 'W, G = r["proc"][WB], tot["grown"]', 'W, G = r["proc"][WB], tot["net"]'),
    (PY, 'return "%.2f" % (100.0 * a / b) if b > 0 else "n/a"', 'return "%.2f" % (100.0 * a / b) if b >= 0 else "n/a"'),
    (PY, 'return "%.1f" % (a / n) if n and n > 0 else "n/a"', 'return "%.1f" % (a / n) if n else "n/a"'),
    (PY, 'pct(G, r["hi"][WB]), pct(G, r["lo"][WB]),', 'pct(G, r["lo"][WB]), pct(G, r["hi"][WB]),'),
    (PY, 'pct(t["alloc_grown"], W), pct(W, r["proc"][WC]), per(W, L)))', 'pct(t["alloc_net"], W), pct(W, r["proc"][WC]), per(W, L)))'),
    (PY, 'pct(t["alloc_grown"], W), pct(W, r["proc"][WC]), per(W, L)))', 'pct(t["alloc_grown"], W), pct(W, r["proc"][WC]), per(G, L)))'),
    (PY, 'G, W, pct(G, W), W - G, pct(W - G, W),', 'G, W, pct(G, W), G - W, pct(W - G, W),'),
    # --- checks and grades
    (PY, 'C.append(("counters", "UNKNOWN" if back else "OK",', 'C.append(("counters", "WATCH" if back else "OK",'),
    (PY, 'C.append(("descriptors", "WATCH" if d["gone"] else "OK",', 'C.append(("descriptors", "UNKNOWN" if d["gone"] else "OK",'),
    (PY, 'moved = life["opened"] + life["closed"] + life["transient"] ', 'moved = life["closed"] + life["transient"] '),
    (PY, 'moved = life["opened"] + life["closed"] + life["transient"] ', 'moved = life["opened"] + life["transient"] '),
    (PY, 'moved = life["opened"] + life["closed"] + life["transient"] ', 'moved = life["opened"] + life["closed"] '),
    (PY, 'C.append(("append", "WATCH" if pos_bad else "OK",', 'C.append(("append", "OK" if pos_bad else "OK",'),
    (PY, 'if G > r["hi"][WB]:', 'if G >= r["hi"][WB]:'),
    (PY, 'if G > r["hi"][WB]:', 'if G > r["lo"][WB]:'),
    (PY, 'if G > r["hi"][WB]:', 'if G > r["proc"][WB]:'),
    (PY, 'if r["ledgers"] is None or r["ledgers"] <= 0:', 'if r["ledgers"] is None or r["ledgers"] < 0:'),
    (PY, 'for tag, s in (("first", S[0]), ("last", S[-1])):', 'for tag, s in (("first", S[0]), ("last", S[0])):'),
    (PY, 'sum(f["nfd"] for f in s["files"].values()), oth))', 'len(s["files"]), oth))'),
    (PY, '"n/a" if f["kind"] == "device" else pct(f["grown"], G), f["path"]))', 'pct(f["grown"], G), f["path"]))'),
    (PY, 'if grade == "UNKNOWN" or (grade == "WATCH" and worst == "OK"):', 'if grade == "UNKNOWN" or grade == "WATCH":'),
    (PY, 'if grade == "UNKNOWN" or (grade == "WATCH" and worst == "OK"):', 'if grade == "WATCH" and worst == "OK":'),
    (PY, 'return out, {"OK": 0, "WATCH": 1, "UNKNOWN": 3}[worst]', 'return out, {"OK": 0, "WATCH": 0, "UNKNOWN": 3}[worst]'),
    (PY, 'return out, {"OK": 0, "WATCH": 1, "UNKNOWN": 3}[worst]', 'return out, {"OK": 0, "WATCH": 1, "UNKNOWN": 1}[worst]'),
    (PY, '        return out, 3\n', '        return out, 0\n'),
    # --- the collector
    (SH, 'N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}', 'N=${1:-15}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}'),
    (SH, "stat -L -f '%d %i %z %b'", "stat -L -f '%i %d %z %b'"),
    (SH, "stat -L -f '%d %i %z %b'", "stat -L -f '%d %i %b %z'"),
    (SH, 'rchar:) a=$v;; wchar:) b=$v;;', 'rchar:) b=$v;; wchar:) a=$v;;'),
    (SH, 'read_bytes:) e=$v;; write_bytes:) f=$v;;', 'read_bytes:) f=$v;; write_bytes:) e=$v;;'),
    (SH, '[ -n "$a" ] && [ -n "$b" ]', '[ -n "$b" ]'),
    (SH, '[ -n "$f" ] && [ -n "$g" ] || return 1', '[ -n "$f" ] || return 1'),
    (SH, '[ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ]', '[ -n "$c" ] && [ -n "$e" ]'),
    (SH, 't=$(readlink "$l" 2>/dev/null) && [ -r "$2/$n" ] ||', 't=$(readlink "$l" 2>/dev/null) ||'),
    (SH, '[ -n "$pos" ] && [ -n "$fl" ] || { echo "gone $n"; return; }', '[ -n "$pos" ] || { echo "gone $n"; return; }'),
    (SH, '[ -n "$pos" ] && [ -n "$fl" ] || { echo "gone $n"; return; }', '[ -n "$fl" ] || { echo "gone $n"; return; }'),
    (SH, '[ -n "$pos" ] && [ -n "$fl" ] || { echo "gone $n"; return; }', '[ -n "$pos" ] && [ -n "$fl" ] || { return; }'),
    (SH, 'case $k in pos:) pos=$v;; flags:) fl=$v;; esac', 'case $k in pos:) fl=$v;; flags:) pos=$v;; esac'),
    (SH, '/*) [ -e "$l" ] && s=$(st "$l")', '/*) s=$(st "$l")'),
    (SH, '        [ -n "$ROOT" ] && t=${t#"$ROOT"}\n', ''),
    (SH, 'echo "f $n $fl $pos $s $t";;', 'echo "f $n $pos $fl $s $t";;'),
    (SH, 'echo "f $n $fl $pos $s $t";;', 'echo "f $n $fl $pos $s ${t%% *}";;'),
    (SH, 't=${t%%:*}; echo "o $n $fl ${t:-unknown}";;', 'echo "o $n $fl ${t:-unknown}";;'),
    (SH, 'io=$(io7 "$ROOT/proc/$P/io") && echo "p $io"', 'io=$(io7 "$ROOT/proc/$P/io"); echo "p $io"'),
    (SH, 'io=$(io7 "$ROOT/proc/$P/io") && echo "q $io $(date +%s%N)"', 'io=$(io7 "$ROOT/proc/$P/io") && echo "q $io"'),
    (SH, 'while [ "$i" -le "$N" ]; do', 'while [ "$i" -lt "$N" ]; do'),
    (SH, 'echo "led $(led)"', 'echo "led"'),
    (SH, '  echo "@container after $(ins)"\n', ''),
    (SH, '  echo "@end"\n', ''),
    (SH, 'echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"', 'echo "@begin collector=1 kernel=$(uname -r) n=$IV interval=$N"'),
]


def main():
    src = {f: open(os.path.join(HERE, f)).read() for f in (PY, SH)}
    tmp = tempfile.mkdtemp(prefix="filewrites-mutants.")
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
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("filewrites-mutants."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d" % (killed + survived, killed, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
