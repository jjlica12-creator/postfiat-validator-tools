#!/usr/bin/env python3
"""mutants.py - break ledgerserving.py on purpose and see if selftest.py notices.

    python3 mutants.py           (prints one line per change; exit 0 = all caught)

Each entry replaces one piece of the tool's source with a wrong one, loads the
changed copy from a temporary folder and runs the whole self-test against it.
"caught" means at least one check failed or the changed tool crashed.
The original file is never modified.
"""
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import selftest  # noqa: E402

# (what the change breaks, text in ledgerserving.py, replacement)
MUTANTS = [
    ("marker check dropped", 'if MARK not in line:\n        return "ignored", None', 'if False:\n        return "ignored", None'),
    ("malformed counted as ignored", 'if not m:\n        return "malformed", None', 'if not m:\n        return "ignored", None'),
    ("unknown month accepted", 'if mon not in MONTHS:\n        return "malformed", None', 'if mon not in MONTHS:\n        mon = "Jan"'),
    ("any partition accepted", r'r"Protocol:([A-Z]{3}) \[(\d+)\] processLedgerRequest: (.*)$")', r'r"[A-Za-z]+:([A-Z]{3}) \[(\d+)\] processLedgerRequest: (.*)$")'),
    ("fraction required in the time", r"(\d{2}):(\d{2}):(\d{2})(?:\.\d+)? UTC ", r"(\d{2}):(\d{2}):(\d{2})(?:\.\d+) UTC "),
    ("CRLF not stripped", 'line.rstrip("\\r\\n")', 'line.rstrip("\\n")'),
    ("request text not anchored at the end", r'return (\d+) nodes$")', r'return (\d+) nodes")'),
    ("December missing", '"Nov": 11, "Dec": 12}', '"Nov": 11, "Dec": 11}'),
    ("peer id kept as text", '"peer": int(peer),', '"peer": peer,'),
    ("asked and returned swapped", 'f["asked"] = int(r.group(1))', 'f["asked"] = int(r.group(3))'),
    ("depth read from the wrong group", 'f["depth"] = int(r.group(2))', 'f["depth"] = int(r.group(1))'),
    ("returned read from the wrong group", 'f["returned"] = int(r.group(3))', 'f["returned"] = int(r.group(1))'),
    ("second keeps only the minute", '"second": "%s-%02d-%s %s:%s:%s" % (year, MONTHS[mon], day, hh, mm, ss),', '"second": "%s-%02d-%s %s:%s:00" % (year, MONTHS[mon], day, hh, mm),'),
    ("hour taken from the minute", '"hour": hh,', '"hour": mm,'),
    ("day without the month number", '"day": "%s-%02d-%s" % (year, MONTHS[mon], day),', '"day": "%s-%02d-%s" % (year, 1, day),'),
    ("no-hash flag inverted", 'f["no_hash"] = info.endswith(", no hash specified")', 'f["no_hash"] = not info.endswith(", no hash specified")'),
    ("no-hash suffix left in the type", 'f["info_type"] = info[:-len(", no hash specified")] if f["no_hash"] else info', 'f["info_type"] = info'),
    ("reason is the whole message", 'what.split(":", 1)[0].strip() or "(empty)"', 'what.strip() or "(empty)"'),
    ("empty reason not labelled", 'what.split(":", 1)[0].strip() or "(empty)"', 'what.split(":", 1)[0].strip()'),
    ("fixed messages matched as a prefix", "if msg == text:", "if msg.startswith(text):"),
    ("returns-false text wrong", '"returns_false": ("getNodeFat returns false", True)', '"returns_false": ("getNodeFat returned false", True)'),
    ("no-map text wrong", '"no_map": ("Unable to find map", True)', '"no_map": ("Unable to find the map", True)'),
    ("invalid-type text wrong", '"invalid_type": ("Invalid ledger info type", True)', '"invalid_type": ("Invalid ledger type", True)'),
    ("send-queue text wrong", '"send_queue": ("Large send queue", False)', '"send_queue": ("Send queue", False)'),
    ("too-busy text wrong", '"too_busy": ("Too busy", False)', '"too_busy": ("Busy", False)'),
    ("invalid type counted as refused", 'FAIL_KINDS = ("exception", "returns_false", "no_map", "invalid_type")\nREFUSED_KINDS = ("send_queue", "too_busy")', 'FAIL_KINDS = ("exception", "returns_false", "no_map")\nREFUSED_KINDS = ("send_queue", "too_busy", "invalid_type")'),
    ("ratio upside down", "return round(num / den, 4) if den else None", "return round(den / num, 4) if num else None"),
    ("ratio rounded to 2 places", "return round(num / den, 4) if den else None", "return round(num / den, 2) if den else None"),
    ("percent not multiplied", "return round(100.0 * num / den, 2) if den else None", "return round(1.0 * num / den, 2) if den else None"),
    ("percentile rank rounds down", "k = -(-p * len(sorted_values) // 100)", "k = p * len(sorted_values) // 100"),
    ("percentile off by one", "return sorted_values[max(k, 1) - 1]", "return sorted_values[min(max(k, 1), len(sorted_values) - 1)]"),
    ("seconds_between reversed", "calendar.timegm(time.strptime(b, fmt)) - calendar.timegm(time.strptime(a, fmt))", "calendar.timegm(time.strptime(a, fmt)) - calendar.timegm(time.strptime(b, fmt))"),
    ("other lines counted as used", 'if kind in ("ignored", "malformed", "other"):', 'if kind in ("ignored", "malformed"):'),
    ("first second = first line of the file", "if first is None or sec < first:", "if first is None:"),
    ("last second = last line of the file", "if last is None or sec > last:\n            last = sec", "if True:\n            last = sec"),
    ("peer first seen not moved back", 'if sec < p["first"]:', 'if False:'),
    ("peer last seen not moved forward", 'if sec > p["last"]:', 'if False:'),
    ("hour key without the day", 'hkey = "%s %s" % (f["day"], f["hour"])', 'hkey = "%s %s" % ("day", f["hour"])'),
    ("requests counted twice", 'b["requests"] += 1\n                b["asked"] += asked', 'b["requests"] += 2\n                b["asked"] += asked'),
    ("asked summed as 1 per request", 'b["asked"] += asked', 'b["asked"] += 1'),
    ("returned summed from asked", 'b["returned"] += returned\n                if returned == 0:', 'b["returned"] += asked\n                if returned == 0:'),
    ("empty test on asked", "if returned == 0:", "if asked == 0:"),
    ("empty means one node or fewer", "if returned == 0:", "if returned <= 1:"),
    ("totals not updated per hour", "for b in (tot, p, h):\n                b[\"requests\"] += 1", "for b in (tot, p):\n                b[\"requests\"] += 1"),
    ("depth requests not counted", 'd["requests"] += 1\n            d["asked"] += asked', 'd["asked"] += asked'),
    ("depth asked and returned swapped", 'd["asked"] += asked\n            d["returned"] += returned', 'd["asked"] += returned\n            d["returned"] += asked'),
    ("peer depth count keyed by asked", 'p["depths"][depth] = p["depths"].get(depth, 0) + 1', 'p["depths"][asked] = p["depths"].get(asked, 0) + 1'),
    ("hour peers counted on every line", "            hour_peers[hkey].add(pid)\n            per_second", "            per_second"),
    ("per-second count keyed by hour", "per_second[sec] = per_second.get(sec, 0) + 1", "per_second[hkey] = per_second.get(hkey, 0) + 1"),
    ("peer per-second count ignores the peer", "peer_second[(pid, sec)] = peer_second.get((pid, sec), 0) + 1", "peer_second[(pid, hkey)] = peer_second.get((pid, hkey), 0) + 1"),
    ("hour per-second count ignores the second", "hour_second[hkey][sec] = hour_second[hkey].get(sec, 0) + 1", "hour_second[hkey][hkey] = hour_second[hkey].get(hkey, 0) + 1"),
    ("hard cap one too high", "if returned >= HARD_MAX_REPLY_NODES:", "if returned > HARD_MAX_REPLY_NODES:"),
    ("soft cap one too high", "elif returned >= SOFT_MAX_REPLY_NODES:", "elif returned > SOFT_MAX_REPLY_NODES:"),
    ("soft cap also counts hard-cap replies", "if returned >= HARD_MAX_REPLY_NODES:\n                at_hard += 1\n            elif", "if returned >= HARD_MAX_REPLY_NODES:\n                at_hard += 1\n            if"),
    ("soft cap value wrong", "SOFT_MAX_REPLY_NODES = 8192", "SOFT_MAX_REPLY_NODES = 8191"),
    ("hard cap value wrong", "HARD_MAX_REPLY_NODES = 12288", "HARD_MAX_REPLY_NODES = 12287"),
    ("largest reply = last reply", 'if returned > largest["returned"]:', "if True:"),
    ("largest reply picks the smallest", 'if returned > largest["returned"]:', 'if largest["returned"] < 0 or returned < largest["returned"]:'),
    ("failure kinds not counted", "            kinds[kind] += 1\n", "            pass\n"),
    ("failed and refused swapped", 'group = "failed" if kind in FAIL_KINDS else "refused"', 'group = "refused" if kind in FAIL_KINDS else "failed"'),
    ("exception types keyed by reason", "exc_types[t] = exc_types.get(t, 0) + 1", "exc_types[r] = exc_types.get(r, 0) + 1"),
    ("exception reasons not counted", "exc_reasons[r] = exc_reasons.get(r, 0) + 1", "exc_reasons[r] = 1"),
    ("no-hash exceptions counted always", 'if f["no_hash"]:\n                    exc_no_hash += 1', 'if True:\n                    exc_no_hash += 1'),
    ("refused lines listed as failure events", "if kind in FAIL_KINDS and len(failures) < 50:", "if len(failures) < 50:"),
    ("failure list capped at 5", "if kind in FAIL_KINDS and len(failures) < 50:", "if kind in FAIL_KINDS and len(failures) < 5:"),
    ("peer max per second = last value", "if n > peer_max.get(pid, 0):", "if True:"),
    ("peers sorted by id only", "key=lambda k: (-peers[k][\"requests\"], k)", "key=lambda k: k"),
    ("peer ties sorted by id descending", "key=lambda k: (-peers[k][\"requests\"], k)", "key=lambda k: (-peers[k][\"requests\"], -k)"),
    ("peer share uses nodes asked", '"share_requests_pct": pct(p["requests"], tot["requests"]),', '"share_requests_pct": pct(p["requests"], tot["asked"]),'),
    ("peer node share uses requests", '"share_returned_pct": pct(p["returned"], tot["returned"]),', '"share_returned_pct": pct(p["requests"], tot["requests"]),'),
    ("peer fill ratio upside down", '"fill_ratio": ratio(p["returned"], p["asked"]),\n            "empty": p["empty"],\n            "failed": p["failed"],\n            "refused": p["refused"],\n            "max_per_second"', '"fill_ratio": ratio(p["asked"], p["returned"]),\n            "empty": p["empty"],\n            "failed": p["failed"],\n            "refused": p["refused"],\n            "max_per_second"'),
    ("peer failed shows refused", '"failed": p["failed"],\n            "refused": p["refused"],\n            "max_per_second"', '"failed": p["refused"],\n            "refused": p["refused"],\n            "max_per_second"'),
    ("peer seen seconds counts both ends", '"seen_seconds": seconds_between(p["first"], p["last"]),', '"seen_seconds": seconds_between(p["first"], p["last"]) + 1,'),
    ("hours in reverse order", "for hkey in sorted(hours):", "for hkey in sorted(hours, reverse=True):"),
    ("hour fill ratio uses requests", '"fill_ratio": ratio(h["returned"], h["asked"]),', '"fill_ratio": ratio(h["returned"], h["requests"]),'),
    ("hour busiest second is the total", '"busiest_second": max(secs.values()) if secs else 0,', '"busiest_second": sum(secs.values()) if secs else 0,'),
    ("hour peers is the number of seconds", '"peers": len(hour_peers[hkey]),', '"peers": len(secs),'),
    ("band lower bound ignored", "if n >= lo and (hi is None or n <= hi)", "if (hi is None or n <= hi)"),
    ("band upper bound exclusive", "if n >= lo and (hi is None or n <= hi)", "if n >= lo and (hi is None or n < hi)"),
    ("band 2-5 ends at 4", '(2, 5, "2-5"), (6, 10, "6-10")', '(2, 4, "2-5"), (5, 10, "6-10")'),
    ("band 6-10 ends at 9", '(6, 10, "6-10"),\n               (11, 50, "11-50")', '(6, 9, "6-10"),\n               (10, 50, "11-50")'),
    ("band 11-50 ends at 49", '(11, 50, "11-50"), (51, None, "51+")', '(11, 49, "11-50"), (50, None, "51+")'),
    ("band 1 includes 2", '((1, 1, "1"), (2, 5, "2-5")', '((1, 2, "1"), (3, 5, "2-5")'),
    ("busiest second picks the latest of equals or the lowest", "top = max(per_second.values())", "top = min(per_second.values())"),
    ("span does not count both ends", "span = seconds_between(first, last) + 1 if first else 0", "span = seconds_between(first, last) if first else 0"),
    ("total fill ratio upside down", '"fill_ratio": ratio(tot["returned"], tot["asked"]),', '"fill_ratio": ratio(tot["asked"], tot["returned"]),'),
    ("empty percent of nodes asked", '"empty_pct": pct(tot["empty"], tot["requests"]),', '"empty_pct": pct(tot["empty"], tot["asked"]),'),
    ("soft and hard cap counts swapped", '"at_soft_cap": at_soft,\n            "at_hard_cap": at_hard,', '"at_soft_cap": at_hard,\n            "at_hard_cap": at_soft,'),
    ("peers counts only peers with requests", '"peers": len(peers),', '"peers": len([k for k in peers if peers[k]["requests"]]),'),
    ("requests per minute is per second", "round(60.0 * tot[\"requests\"] / span, 2) if span else None", "round(1.0 * tot[\"requests\"] / span, 2) if span else None"),
    ("top peer is the last row", "top_peer = peer_rows[0] if peer_rows and peer_rows[0][\"requests\"] else None", "top_peer = peer_rows[-1] if peer_rows else None"),
    ("depth share uses nodes asked", 'share_requests_pct=pct(depths[k]["requests"], tot["requests"]),', 'share_requests_pct=pct(depths[k]["asked"], tot["asked"]),'),
    ("depth fill ratio upside down", 'fill_ratio=ratio(depths[k]["returned"], depths[k]["asked"]))', 'fill_ratio=ratio(depths[k]["asked"], depths[k]["returned"]))'),
    ("failed total shows refused", '"failed": tot["failed"],\n            "refused": tot["refused"],\n            "kinds"', '"failed": tot["refused"],\n            "refused": tot["refused"],\n            "kinds"'),
    ("active seconds is the span", '"active_seconds": len(per),', '"active_seconds": span,'),
    ("active percent of requests", '"active_pct": pct(len(per), span),', '"active_pct": pct(len(per), tot["requests"]),'),
    ("p50 is p95", '"p50": nearest_rank(per, 50),', '"p50": nearest_rank(per, 95),'),
    ("p95 is p50", '"p95": nearest_rank(per, 95),', '"p95": nearest_rank(per, 50),'),
    ("p99 is p50", '"p99": nearest_rank(per, 99),', '"p99": nearest_rank(per, 50),'),
    ("csv depth_other includes depth 3", 'if k not in ("1", "2", "3"))', 'if k not in ("1", "2"))'),
    ("csv depth_1 shows depth 2", 'depth_1=d.get("1", 0), depth_2=d.get("2", 0)', 'depth_1=d.get("2", 0), depth_2=d.get("2", 0)'),
    ("csv depth_3 shows depth 2", 'depth_3=d.get("3", 0), depth_other=other)', 'depth_3=d.get("2", 0), depth_other=other)'),
    ("csv header order changed", 'PEER_COLUMNS = ["peer", "requests",', 'PEER_COLUMNS = ["requests", "peer",'),
    ("report shows None", 'return "n/a" if v is None else str(v)', "return str(v)"),
    ("report requests row shows nodes asked", 'a("| Requests answered (`Got request` lines) | %d |" % t["requests"])', 'a("| Requests answered (`Got request` lines) | %d |" % t["asked"])'),
    ("report largest reply swaps asked and returned", 'lr["returned"], lr["asked"], lr["depth"], lr["peer"], lr["second"]))', 'lr["asked"], lr["returned"], lr["depth"], lr["peer"], lr["second"]))'),
    ("report hour row swaps empty and failed", 'h["empty"], h["failed"], h["peers"], h["busiest_second"]))', 'h["failed"], h["empty"], h["peers"], h["busiest_second"]))'),
    ("report peer row swaps the two shares", 'p["peer"], p["requests"], show(p["share_requests_pct"]), p["asked"],\n            p["returned"], show(p["share_returned_pct"]), show(p["fill_ratio"]),', 'p["peer"], p["requests"], show(p["share_returned_pct"]), p["asked"],\n            p["returned"], show(p["share_requests_pct"]), show(p["fill_ratio"]),'),
    ("report depth row swaps asked and returned", "d[\"asked\"], d[\"returned\"], show(d[\"fill_ratio\"])))", "d[\"returned\"], d[\"asked\"], show(d[\"fill_ratio\"])))"),
    ("report band table uses the wrong band", 'a("| %s | %d |" % (name_, b["bands"][name_]))', 'a("| %s | %d |" % (name_, b["bands"]["1"]))'),
    ("report failure rows drop the kind", 'a("| %s | %d | %s | %s | %s |" % (e["second"], e["peer"], e["kind"],', 'a("| %s | %d | %s | %s | %s |" % (e["second"], e["peer"], "",'),
    ("report exception reasons show the types", '"%s %d" % kv for kv in fl["exception_reasons"].items()) + ".")', '"%s %d" % kv for kv in fl["exception_info_types"].items()) + ".")'),
    ("report ignores --name", "name = args.name or args.log", "name = args.log"),
    ("gzip input read as plain text", 'if path.endswith(".gz"):', 'if path.endswith(".gzip"):'),
    ("exit code 0 on empty input", 'file=sys.stderr)\n        return 1', 'file=sys.stderr)\n        return 0'),
    ("exit code 0 without a command", "ap.print_help()\n        return 2", "ap.print_help()\n        return 0"),
    ("summary line swaps failed and refused", 'result["failures"]["failed"], result["failures"]["refused"],\n                                        result["lines"]["malformed"]))', 'result["failures"]["refused"], result["failures"]["failed"],\n                                        result["lines"]["malformed"]))'),
    ("json keys unsorted and no indent", "json.dump(result, out, indent=1, sort_keys=True)", "json.dump({}, out, indent=1, sort_keys=True)"),
]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with open(os.path.join(HERE, "ledgerserving.py")) as fh:
        source = fh.read()
    tmp = tempfile.mkdtemp(prefix="ledgerserving-mutants.")
    caught = survived = bad = 0
    try:
        for i, (what, old, new) in enumerate(MUTANTS, 1):
            n = source.count(old)
            if n != 1 or old == new:
                bad += 1
                print("%3d  NOT APPLIED (text found %d times)  %s" % (i, n, what))
                continue
            path = os.path.join(tmp, "mutant_%03d.py" % i)
            with open(path, "w") as fh:
                fh.write(source.replace(old, new))
            first = []
            try:
                mod = load(path, "mutant_%03d" % i)
                passed, failed = selftest.run(mod, emit=lambda s: first.append(s) if s.startswith("FAIL") else None)
                detail = "%d checks failed, first: %s" % (failed, first[0][6:].split("  (")[0]) if failed else ""
            except Exception as exc:  # a crash also means the change was noticed
                failed = 1
                detail = "crashed: %s" % type(exc).__name__
            if failed:
                caught += 1
                print("%3d  caught    %s  [%s]" % (i, what, detail))
            else:
                survived += 1
                print("%3d  SURVIVED  %s" % (i, what))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d mutants: %d caught, %d survived, %d not applied" % (len(MUTANTS), caught, survived, bad))
    return 0 if survived == 0 and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
