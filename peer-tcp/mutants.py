#!/usr/bin/env python3
"""Error injection for peertcp.py and host-collect.sh: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Use: python3 mutants.py     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "peertcp.py", "host-collect.sh"
M = [  # file, text (must occur exactly once), replacement
    # limits
    (PY, 'RETRANS_TOTAL = (0.5, 2.0)', 'RETRANS_TOTAL = (0.6, 2.0)'),
    (PY, 'RETRANS_TOTAL = (0.5, 2.0)', 'RETRANS_TOTAL = (0.5, 2.1)'),
    (PY, 'RETRANS_CONN = (1.0, 5.0)', 'RETRANS_CONN = (1.1, 5.0)'),
    (PY, 'RETRANS_CONN = (1.0, 5.0)', 'RETRANS_CONN = (1.0, 5.1)'),
    (PY, 'MIN_BYTES = 100000', 'MIN_BYTES = 100001'),
    (PY, 'MIN_BYTES = 100000', 'MIN_BYTES = 99999'),
    (PY, 'SILENCE_MS = (15000, 60000)', 'SILENCE_MS = (15001, 60000)'),
    (PY, 'SILENCE_MS = (15000, 60000)', 'SILENCE_MS = (15000, 60001)'),
    (PY, 'LIMITED_PCT = (1.0, 10.0)', 'LIMITED_PCT = (1.01, 10.0)'),
    (PY, 'LIMITED_PCT = (1.0, 10.0)', 'LIMITED_PCT = (1.0, 10.01)'),
    (PY, 'CHURN = (1, 4)', 'CHURN = (2, 4)'),
    (PY, 'CHURN = (1, 4)', 'CHURN = (1, 5)'),
    (PY, 'RTT_HIGH_MS = 300.0', 'RTT_HIGH_MS = 300.01'),
    (PY, 'COVERAGE_PCT = 90.0', 'COVERAGE_PCT = 90.01'),
    (PY, 'COVERAGE_PCT = 90.0', 'COVERAGE_PCT = 89.9'),
    (PY, 'ORDER = {"OK": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}', 'ORDER = {"OK": 0, "WARN": 1, "FAIL": 3, "UNKNOWN": 2}'),
    (PY, 'ORDER = {"OK": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}', 'ORDER = {"OK": 1, "WARN": 0, "FAIL": 2, "UNKNOWN": 3}'),
    # reading a socket line
    (PY, 'return int(text.split("ms")[0])', 'return int(text.split("ms")[0]) + 1'),
    (PY, '"lport": local.rsplit(":", 1)[1]', '"lport": peer.rsplit(":", 1)[1]'),
    (PY, '"pport": peer.rsplit(":", 1)[1]', '"pport": local.rsplit(":", 1)[1]'),
    (PY, '"recvq": int(words[2].split("=")[1]), "sendq": int(words[3].split("=")[1])', '"recvq": int(words[3].split("=")[1]), "sendq": int(words[2].split("=")[1])'),
    (PY, '"rtt": None, "minrtt": None, "lastrcv": 0}', '"rtt": 0.0, "minrtt": None, "lastrcv": 0}'),
    (PY, '"rtt": None, "minrtt": None, "lastrcv": 0}', '"rtt": None, "minrtt": 0.0, "lastrcv": 0}'),
    (PY, 'c["retrans_total"] = int(v.split("/")[1])', 'c["retrans_total"] = int(v.split("/")[0])'),
    (PY, 'c["rtt"] = float(v.split("/")[0])', 'c["rtt"] = float(v.split("/")[1])'),
    (PY, 'c["minrtt"] = float(v)', 'c["rtt"] = float(v)'),
    (PY, 'elif k == "busy":', 'elif k == "busyx":'),
    (PY, 'c["rwnd_ms"] = ms(v)', 'c["sndbuf_ms"] = ms(v)'),
    (PY, 'elif k == "sndbuf_limited":', 'elif k == "sndbuf_limitedx":'),
    (PY, '"segs_out", "segs_in", "data_segs_out", "lastrcv"):', '"segs_out", "segs_in", "data_segs_out"):'),
    (PY, 'if k in ("bytes_sent", "bytes_acked", "bytes_received", "bytes_retrans",', 'if k in ("bytes_sent", "bytes_acked", "bytes_received",'),
    # reading the file
    (PY, 'r[w[1]] = " ".join(w[2:])', 'r[w[1]] = w[2]'),
    (PY, 'r["end"] = True', 'r["end"] = False'),
    (PY, 'except (ValueError, IndexError):\n                r["bad"] += 1', 'except (ValueError, IndexError):\n                r["bad"] += 0'),
    (PY, 'key = (c["peer"], c["pport"], c["lport"])', 'key = (c["peer"], c["lport"], c["pport"])'),
    (PY, 'key = (c["peer"], c["pport"], c["lport"])', 'key = (c["peer"], c["pport"], "")'),
    (PY, 'elif w[0] == "bad":\n            r["bad"] += 1', 'elif w[0] == "bad":\n            r["bad"] += 0'),
    (PY, 'cur["ssrc"] = w[1]', 'cur["ssrc"] = "0"'),
    (PY, 'cur["sn"] = int(w[1])', 'cur["sn"] = len(cur["socks"])'),
    (PY, 'elif w[0] == "led" and len(w) > 1 and w[1].isdigit():', 'elif w[0] == "led" and len(w) > 1 and w[1].isdigit() and cur["i"] > 0 and cur["led"] is None and False:'),
    # direction
    (PY, 'if c["peer"].startswith("self") or key[2] in others:', 'if key[2] in others:'),
    (PY, 'if c["peer"].startswith("self") or key[2] in others:', 'if c["peer"].startswith("self"):'),
    (PY, 'return "in" if key[2] == listen else "out"', 'return "out" if key[2] == listen else "in"'),
    (PY, 'return "in" if key[2] == listen else "out"', 'return "in" if key[1] == listen else "out"'),
    # small helpers
    (PY, 'return None if b <= 0 else 100.0 * a / b', 'return 0.0 if b <= 0 else 100.0 * a / b'),
    (PY, 'return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0', 'return v[n // 2]'),
    (PY, 'return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0', 'return v[0] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0'),
    (PY, '    v = sorted(v)\n', '    v = list(v)\n'),
    (PY, 'return "OK" if value < limits[0] else "WARN" if value < limits[1] else "FAIL"', 'return "OK" if value <= limits[0] else "WARN" if value < limits[1] else "FAIL"'),
    (PY, 'return "OK" if value < limits[0] else "WARN" if value < limits[1] else "FAIL"', 'return "OK" if value < limits[0] else "WARN" if value <= limits[1] else "FAIL"'),
    (PY, '    if value is None:\n        return "OK"', '    if value is None:\n        return "FAIL"'),
    # window
    (PY, 'complete = (r["end"] and len(S) == expected', 'complete = (len(S) == expected'),
    (PY, 'complete = (r["end"] and len(S) == expected', 'complete = (r["end"] and len(S) <= expected'),
    (PY, 'and len(S) >= 2 and r["bad"] == 0', 'and len(S) >= 1 and r["bad"] == 0'),
    (PY, 'and len(S) >= 2 and r["bad"] == 0', 'and len(S) >= 2'),
    (PY, 'and all(s["ssrc"] == "0" and s["sn"] == len(s["socks"]) for s in S))', 'and all(s["sn"] == len(s["socks"]) for s in S))'),
    (PY, 'and all(s["ssrc"] == "0" and s["sn"] == len(s["socks"]) for s in S))', 'and all(s["ssrc"] == "0" for s in S))'),
    (PY, 'same = r["before"] is not None and r["before"] == r["after"]', 'same = r["before"] is not None'),
    (PY, 'elapsed = (S[-1]["t"] - S[0]["t"]) / 1e9', 'elapsed = (S[-1]["t"] - S[1]["t"]) / 1e9'),
    (PY, 'all(b >= a for a, b in zip(leds, leds[1:]))', 'all(b >= 0 for a, b in zip(leds, leds[1:]))'),
    (PY, 'ledgers = leds[-1] - leds[0] if led_ok else None', 'ledgers = leds[-1] - leds[1] if led_ok else None'),
    # connections
    (PY, 'first, last = S[seen[0]]["socks"][k], S[seen[-1]]["socks"][k]', 'first, last = S[seen[0]]["socks"][k], S[seen[1 if len(seen) > 1 else 0]]["socks"][k]'),
    (PY, '"span": (S[seen[-1]]["t"] - S[seen[0]]["t"]) / 1e9}', '"span": (S[-1]["t"] - S[0]["t"]) / 1e9}'),
    (PY, 'gap = seen[-1] - seen[0] + 1 != len(seen)', 'gap = False'),
    (PY, 'elif seen[0] == 0 and seen[-1] == len(S) - 1:', 'elif seen[0] == 0:'),
    (PY, 'elif seen[0] > 0 and seen[-1] < len(S) - 1:', 'elif seen[0] > 0 and seen[-1] < len(S) - 1 and False:'),
    (PY, 'c["status"] = "opened" if seen[0] > 0 else "closed"', 'c["status"] = "closed" if seen[0] > 0 else "opened"'),
    (PY, 'c["reset"] = any(b[x] < a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS)', 'c["reset"] = any(last[x] < first[x] for x in COUNTERS)'),
    (PY, 'c["reset"] = any(b[x] < a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS)', 'c["reset"] = any(b[x] <= a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS[:1])'),
    (PY, 'c["reset"] = any(b[x] < a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS)', 'c["reset"] = any(b[x] < a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS[:7])'),
    (PY, 'c["rtt_min"] = min(rtts) if rtts else None', 'c["rtt_min"] = rtts[0] if rtts else None'),
    (PY, 'c["rtt_max"] = max(rtts) if rtts else None', 'c["rtt_max"] = rtts[-1] if rtts else None'),
    (PY, 'c["minrtt"] = min(mins) if mins else None', 'c["minrtt"] = mins[0] if mins else None'),
    (PY, 'c["lastrcv_max"] = max(x["lastrcv"] for x in rows)', 'c["lastrcv_max"] = rows[-1]["lastrcv"]'),
    (PY, 'c["recvq_n"] = sum(1 for x in rows if x["recvq"] > 0)', 'c["recvq_n"] = sum(1 for x in rows if x["sendq"] > 0)'),
    (PY, 'c["sendq_n"] = sum(1 for x in rows if x["sendq"] > 0)', 'c["sendq_n"] = sum(1 for x in rows if x["recvq"] > 0)'),
    (PY, 'c["usable"] = len(seen) >= 2 and not c["reset"] and not gap', 'c["usable"] = not c["reset"] and not gap'),
    (PY, 'c["usable"] = len(seen) >= 2 and not c["reset"] and not gap', 'c["usable"] = len(seen) >= 2 and not gap'),
    (PY, 'c["usable"] = len(seen) >= 2 and not c["reset"] and not gap', 'c["usable"] = len(seen) >= 2 and not c["reset"]'),
    (PY, 'c["retrans_pct"] = pct(c["bytes_retrans"], c["bytes_sent"]) if c["usable"] else None', 'c["retrans_pct"] = pct(c["bytes_retrans"], c["bytes_acked"]) if c["usable"] else None'),
    (PY, 'span_ms = c["span"] * 1000.0', 'span_ms = elapsed * 1000.0'),
    (PY, 'c["rwnd_pct"] = pct(c["rwnd_ms"], span_ms)', 'c["rwnd_pct"] = pct(c["rwnd_ms"], c["busy_ms"])'),
    (PY, 'c["sndbuf_pct"] = pct(c["sndbuf_ms"], span_ms)', 'c["sndbuf_pct"] = pct(c["rwnd_ms"], span_ms)'),
    (PY, 'c["busy_pct"] = pct(c["busy_ms"], span_ms)', 'c["busy_pct"] = pct(c["busy_ms"], elapsed * 1000.0)'),
    # totals
    (PY, 'peers = [c for c in conns if c["dir"] != "other"]', 'peers = list(conns)'),
    (PY, 'use = [c for c in peers if c["usable"]]', 'use = [c for c in peers if c["usable"] and c["status"] == "stable"]'),
    (PY, 'rx = sum(c["bytes_received"] for c in use)', 'rx = sum(c["bytes_acked"] for c in use)'),
    (PY, 'rt = sum(c["bytes_retrans"] for c in use)', 'rt = sum(c["retrans_total"] for c in use)'),
    (PY, 'sum(1 for c in peers if c["dir"] == "in"), sum(1 for c in peers if c["dir"] == "out"),', 'sum(1 for c in peers if c["dir"] == "out"), sum(1 for c in peers if c["dir"] == "in"),'),
    (PY, 'len(set(c["key"][0] for c in peers))))', 'len(peers)))'),
    (PY, 'per = lambda v: None if not ledgers else v / ledgers', 'per = lambda v: None if not ledgers else v / (ledgers + 1)'),
    (PY, 'f(tx * 8 / elapsed if elapsed > 0 else None, 0),', 'f(tx / elapsed if elapsed > 0 else None, 0),'),
    (PY, 'gt, gr = sum(c["bytes_sent"] for c in g), sum(c["bytes_received"] for c in g)', 'gt, gr = sum(c["bytes_received"] for c in g), sum(c["bytes_sent"] for c in g)'),
    (PY, '% (d, len(g), gt, gr, f(pct(gt, tx), 2), f(pct(gr, rx), 2)))', '% (d, len(g), gt, gr, f(pct(gt, tx), 2), f(pct(gr, tx), 2)))'),
    (PY, 'ranked = sorted(use, key=lambda c: (-(c["bytes_sent"] + c["bytes_received"]), c["id"]))', 'ranked = sorted(use, key=lambda c: (-c["bytes_sent"], c["id"]))'),
    (PY, 'if 2 * acc >= tx + rx:', 'if acc >= tx + rx:'),
    (PY, 'if 2 * acc >= tx + rx:', 'if 2 * acc > tx + rx:'),
    (PY, 'for c in sorted(conns, key=lambda c: (c["dir"] == "other", -(c["bytes_sent"] + c["bytes_received"])', 'for c in sorted(conns, key=lambda c: (c["dir"] != "other", -(c["bytes_sent"] + c["bytes_received"])'),
    (PY, 'f(pct(c["bytes_sent"], tx), 2) if u and c["dir"] != "other" else "n/a",', 'f(pct(c["bytes_sent"], tx), 2) if u else "n/a",'),
    (PY, 'f(per(c["bytes_sent"]), 1) if u and c["status"] == "stable" else "n/a",', 'f(per(c["bytes_sent"]), 1) if u else "n/a",'),
    (PY, 'f(per(c["bytes_received"]), 1) if u and c["status"] == "stable" else "n/a",', 'f(per(c["bytes_sent"]), 1) if u and c["status"] == "stable" else "n/a",'),
    # namespace
    (PY, 'allu = [c for c in conns if c["usable"]]', 'allu = [c for c in peers if c["usable"]]'),
    (PY, 'ret_sum = sum(c["retrans_total"] for c in allu)', 'ret_sum = sum(c["bytes_retrans"] for c in allu)'),
    (PY, 'if a and b and all(b.get(k, -1) >= a.get(k, 0) for k in ("OutSegs", "RetransSegs", "InSegs")):', 'if a and b:'),
    (PY, 'cover = pct(seg_sum, d["OutSegs"])', 'cover = pct(seg_sum, d["InSegs"])'),
    (PY, 'f(cover, 2), f(pct(d["RetransSegs"], d["OutSegs"]))))', 'f(cover, 2), f(pct(d["RetransSegs"], d["InSegs"]))))'),
    (PY, '% (name, y["tx_bytes"] - x["tx_bytes"], y["rx_bytes"] - x["rx_bytes"],', '% (name, y["rx_bytes"] - x["rx_bytes"], y["tx_bytes"] - x["tx_bytes"],'),
    # checks
    (PY, 'check("input", "OK" if complete else "UNKNOWN"', 'check("input", "OK" if complete else "WARN"'),
    (PY, 'check("container", "OK" if same else "UNKNOWN"', 'check("container", "OK" if same else "FAIL"'),
    (PY, 'check("ledgers", "OK" if ledgers else "UNKNOWN"', 'check("ledgers", "OK" if ledgers is not None else "UNKNOWN"'),
    (PY, 'nres = sum(1 for c in peers if c["reset"] or c["status"] == "gap")', 'nres = sum(1 for c in peers if c["reset"])'),
    (PY, 'nres = sum(1 for c in peers if c["reset"] or c["status"] == "gap")', 'nres = sum(1 for c in conns if c["reset"] or c["status"] == "gap")'),
    (PY, 'check("counter_resets", "OK" if nres == 0 else "UNKNOWN"', 'check("counter_resets", "OK" if nres == 0 else "WARN"'),
    (PY, 'check("retrans_total", "UNKNOWN" if not use else grade(v, RETRANS_TOTAL)', 'check("retrans_total", grade(v, RETRANS_TOTAL)'),
    (PY, 'big = [c for c in use if c["bytes_sent"] >= MIN_BYTES]', 'big = [c for c in use if c["bytes_sent"] > MIN_BYTES]'),
    (PY, 'worst = max(big, key=lambda c: (c["retrans_pct"], c["id"])) if big else None', 'worst = min(big, key=lambda c: (c["retrans_pct"], c["id"])) if big else None'),
    (PY, 'sil = max(peers, key=lambda c: (c["lastrcv_max"], c["id"])) if peers else None', 'sil = max(use, key=lambda c: (c["lastrcv_max"], c["id"])) if use else None'),
    (PY, 'check("silence", grade(sil["lastrcv_max"], SILENCE_MS) if sil else "UNKNOWN"', 'check("silence", grade(sil["lastrcv_max"], SILENCE_MS) if sil else "OK"'),
    (PY, 'for name, key in (("peer_window", "rwnd_pct"), ("send_buffer", "sndbuf_pct")):', 'for name, key in (("peer_window", "sndbuf_pct"), ("send_buffer", "rwnd_pct")):'),
    (PY, 'w = max(use, key=lambda c: (c[key], c["id"])) if use else None', 'w = min(use, key=lambda c: (c[key], c["id"])) if use else None'),
    (PY, 'stuck = sum(1 for c in peers if c["seen"] >= 3 and c["recvq_n"] == c["seen"])', 'stuck = sum(1 for c in peers if c["seen"] >= 2 and c["recvq_n"] == c["seen"])'),
    (PY, 'stuck = sum(1 for c in peers if c["seen"] >= 3 and c["recvq_n"] == c["seen"])', 'stuck = sum(1 for c in peers if c["seen"] >= 3 and c["recvq_n"] > 0)'),
    (PY, 'check("unread_data", "OK" if stuck == 0 else "WARN"', 'check("unread_data", "OK" if stuck == 0 else "FAIL"'),
    (PY, 'closed = count("closed") + count("brief")', 'closed = count("closed")'),
    (PY, 'closed = count("closed") + count("brief")', 'closed = count("closed") + count("brief") + count("opened")'),
    (PY, 'high = sum(1 for c in peers if c["rtt_med"] is not None and c["rtt_med"] >= RTT_HIGH_MS)', 'high = sum(1 for c in peers if c["rtt_med"] is not None and c["rtt_max"] >= RTT_HIGH_MS)'),
    (PY, 'high = sum(1 for c in peers if c["rtt_med"] is not None and c["rtt_med"] >= RTT_HIGH_MS)', 'high = sum(1 for c in peers if c["rtt_med"] is not None and c["rtt_med"] > RTT_HIGH_MS)'),
    (PY, 'check("coverage", "UNKNOWN" if cover is None else "OK" if cover >= COVERAGE_PCT else "WARN"', 'check("coverage", "OK" if cover is None else "OK" if cover >= COVERAGE_PCT else "WARN"'),
    (PY, 'check("coverage", "UNKNOWN" if cover is None else "OK" if cover >= COVERAGE_PCT else "WARN"', 'check("coverage", "UNKNOWN" if cover is None else "OK" if cover > COVERAGE_PCT else "WARN"'),
    (PY, 'overall = max(checks, key=lambda g: ORDER[g])', 'overall = min(checks, key=lambda g: ORDER[g])'),
    # command line
    (PY, 'opt[rest[0]] = rest[1]', 'opt[rest[1]] = rest[0]'),
    (PY, 'res = analyze(text, opt.get("--listen", "2559"),', 'res = analyze(text, "2559",'),
    (PY, 'tuple(opt.get("--other-ports", "5005,6005,6006,50051").split(",")))', 'tuple("5005,6005,6006,50051".split(",")))'),
    (PY, 'return ORDER[res[0]]', 'return 0'),
    (PY, 'sys.stderr.write("not a collection: no @begin line or no sample\\n")\n        return 4', 'sys.stderr.write("not a collection: no @begin line or no sample\\n")\n        return 3'),
    # collector
    (SH, 'a=${a#\\[::ffff:}; a=${a%\\]}', 'a=${a#\\[::ffff:}'),
    (SH, '*" $a="*) r=${MAP##* "$a"=}; LAB=${r%% *};;', '*" $a="*) r=${MAP#* "$a"=}; LAB=${r##* };;'),
    (SH, "NPEER=$((NPEER+1)); LAB=$(printf 'peer%02d' \"$NPEER\")", "NPEER=$((NPEER+1)); LAB=$(printf 'peer%02d' 1)"),
    (SH, 'MAP="$MAP$a=$LAB ";;', 'MAP="$MAP";;'),
    (SH, 'la=${3%:*}; lp=${3##*:}; pa=${4%:*}; pp=${4##*:}', 'la=${3%:*}; lp=${4##*:}; pa=${4%:*}; pp=${3##*:}'),
    (SH, 'label "$la" self; ll=$LAB; label "$pa" peer; pl=$LAB', 'label "$la" peer; ll=$LAB; label "$pa" peer; pl=$LAB'),
    (SH, 'HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2"', 'HEAD="$ll:$lp $pl:$pp recvq=$2 sendq=$1"'),
    (SH, 'HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2"', 'HEAD="$la:$lp $pl:$pp recvq=$1 sendq=$2"'),
    (SH, 'HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2"', 'HEAD="$ll:$lp $pa:$pp recvq=$1 sendq=$2"'),
    (SH, 'if [ "$#" -lt 4 ]; then echo "bad fields=$#"; continue; fi', 'if [ "$#" -lt 2 ]; then echo "bad fields=$#"; continue; fi'),
    (SH, 'flush; echo "sn $n"; }', 'echo "sn $n"; }'),
    (SH, 'HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2"; n=$((n+1));;', 'HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2";;'),
    (SH, 'ActiveOpens|PassiveOpens|AttemptFails|EstabResets|CurrEstab|InSegs|OutSegs|RetransSegs|InErrs|OutRsts) o="$o $a=$b";;', 'ActiveOpens|PassiveOpens|AttemptFails|EstabResets|CurrEstab|InSegs|OutSegs|InErrs|OutRsts) o="$o $a=$b";;'),
    (SH, 'for a in $h; do i=$((i+1)); eval "b=\\${$i}"', 'for a in $h; do eval "b=\\${$i}"; i=$((i+1))'),
    (SH, 'rx_bytes=$1 rx_packets=$2 tx_bytes=$9 tx_packets=${10}"', 'rx_bytes=$1 rx_packets=$2 tx_bytes=$8 tx_packets=${10}"'),
    (SH, 'rx_bytes=$1 rx_packets=$2 tx_bytes=$9 tx_packets=${10}"', 'rx_bytes=$2 rx_packets=$1 tx_bytes=$9 tx_packets=${10}"'),
    (SH, '    lo:|Inter-*|face) ;;', '    Inter-*|face) ;;'),
    (SH, 'out=$(socks "$i"); echo "ssrc $?"', 'out=$(socks "$i"); echo "ssrc 0"'),
    (SH, 'while [ "$i" -le "$N" ]; do', 'while [ "$i" -lt "$N" ]; do'),
    (SH, 'echo "@labels peers=$NPEER selves=$NSELF"', 'echo "@labels peers=$NSELF selves=$NPEER"'),
]


def main():
    src = {f: open(os.path.join(HERE, f)).read() for f in (PY, SH)}
    tmp = tempfile.mkdtemp(prefix="peertcp-mutants.")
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
                print("killed   %3d %s: %s  (%s)" % (i, f, " ".join(old.split())[:60], how), flush=True)
            else:
                survived += 1
                print("SURVIVED %3d %s: %r -> %r" % (i, f, old, new), flush=True)
    finally:
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("peertcp-mutants."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d" % (killed + survived, killed, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
