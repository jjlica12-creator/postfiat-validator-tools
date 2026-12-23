#!/usr/bin/env python3
"""mutants.py - break txdisputes.py on purpose and see if selftest.py notices.

    python3 mutants.py           (prints one line per change; exit 0 = all caught)

Each entry replaces one piece of the tool's source with a wrong one, loads the
changed copy from a temporary folder and runs the whole self-test against it.
"caught" means at least one check failed or the changed tool crashed.
The original file is never modified.
"""
import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import selftest  # noqa: E402

VALID = "if not (1 <= day <= 31 and hh <= 23 and mm <= 59 and ss <= 59):"
NC = ('r"^No change \\((YES|NO)\\) on ([0-9A-F]{64}) : weight (-?\\d+), percent (\\d+), "')

# (what the change breaks, text in txdisputes.py, replacement)
MUTANTS = [
    # reading a line
    ("fraction may be 10 digits", r"\.(\d{1,9}) UTC ", r"\.(\d{1,10}) UTC "),
    ("fraction optional", r"\.(\d{1,9}) UTC ", r"(?:\.(\d{1,9}))? UTC "),
    ("any zone word accepted", r"\.(\d{1,9}) UTC ", r"\.(\d{1,9}) [A-Z]{3} "),
    ("four-letter level accepted", r'r"([A-Za-z]+):([A-Z]{3}) (.*)$")', r'r"([A-Za-z]+):([A-Z]{3,4}) (.*)$")'),
    ("unknown month accepted", "    if mon is None:\n        return None\n", "    if mon is None:\n        mon = 1\n"),
    ("day 32 accepted", VALID, VALID.replace("<= 31", "<= 32")),
    ("day 0 accepted", VALID, VALID.replace("1 <= day", "0 <= day")),
    ("hour 24 accepted", VALID, VALID.replace("<= 23", "<= 24")),
    ("minute 60 accepted", VALID, VALID.replace("mm <= 59", "mm <= 60")),
    ("second 60 accepted", VALID, VALID.replace("ss <= 59", "ss <= 60")),
    ("fraction padded on the left", 'int(m.group(7).ljust(9, "0"))', 'int(m.group(7).rjust(9, "0"))'),
    ("fraction not padded", 'int(m.group(7).ljust(9, "0"))', 'int(m.group(7))'),
    ("month fixed at January", "calendar.timegm((int(m.group(1)), mon, day", "calendar.timegm((int(m.group(1)), 1, day"),
    ("seconds dropped from the time", "mon, day, hh, mm, ss, 0, 0, 0))", "mon, day, hh, mm, 0, 0, 0, 0))"),
    ("minutes dropped from the time", "mon, day, hh, mm, ss, 0, 0, 0))", "mon, day, hh, 0, ss, 0, 0, 0))"),
    ("hours dropped from the time", "mon, day, hh, mm, ss, 0, 0, 0))", "mon, day, 0, mm, ss, 0, 0, 0))"),
    ("time in microseconds", "return secs * 1000000000 + ", "return secs * 1000000 + "),
    ("stamp rounds to seconds", "(ns % 1000000000) // 1000000)", "0)"),
    ("stamp shows microseconds/1000 wrongly", "(ns % 1000000000) // 1000000)", "(ns % 1000000000) // 10000000)"),
    ("CR not stripped", 'raw.rstrip("\\r\\n")', 'raw.rstrip("\\n")'),
    # which line is which
    ("round start at any level", "ms = RE_START.match(msg) if sev == \"NFO\" else None", "ms = RE_START.match(msg)"),
    ("round start pattern not anchored at the end", 'with LCL ([0-9A-F]{64})$")', 'with LCL ([0-9A-F]{64})")'),
    ("round number may be missing", r'Consensus time for #(\d+) with', r'Consensus time for #(\d*)x? with'),
    ("accepted line at any level", "ma = RE_ADV.match(msg) if sev == \"NFO\" else None", "ma = RE_ADV.match(msg)"),
    ("accepted map keyed by quorum", "accepted[int(ma.group(1))] = int(ma.group(2))", "accepted[int(ma.group(2))] = int(ma.group(1))"),
    ("accepted lines not counted", '            st["advancing_lines"] += 1\n', ''),
    ("other partitions read as consensus", '        if part != "LedgerConsensus":\n            st["other_partition"] += 1\n            continue\n', ''),
    ("other partitions counted as ignored", 'st["other_partition"] += 1', 'st["ignored_message"] += 1'),
    ("warning lines read as info", '        if sev != "NFO":\n            st["consensus_not_info"] += 1\n            if cur is not None:\n                cur["not_info"] += 1\n            continue\n', ''),
    ("warning lines not noted on the round", '                cur["not_info"] += 1\n', '                pass\n'),
    ("lines before the first round crash or count", '        if cur is None:\n            st["before_first_round"] += 1\n            continue\n', '        if cur is None:\n            continue\n'),
    ("unparsed lines not counted", '            st["unparsed"] += 1\n            continue\n        if first_ns', '            continue\n        if first_ns'),
    ("first time follows every line", "        if first_ns is None:\n            first_ns = ts\n", "        first_ns = ts\n"),
    ("last time is the first", "        last_ns = ts\n        part, sev", "        last_ns = first_ns\n        part, sev"),
    ("dispute pattern accepts lower-case ids", NC, NC.replace("[0-9A-F]{64}", "[0-9A-Fa-f]{64}")),
    ("dispute pattern accepts 63-character ids", NC, NC.replace("{64}", "{63,64}")),
    ("dispute pattern accepts any vote word", NC, NC.replace("(YES|NO)", "([A-Z]+)")),
    ("negative weight refused", NC, NC.replace("(-?\\d+)", "(\\d+)")),
    ("dispute pattern not anchored at the end", r'r"round\(s\) with this vote: (\d+)$")', r'r"round\(s\) with this vote: (\d+)")'),
    ("YES and NO counters swapped", 'st["nochange_yes" if mn.group(1) == "YES" else "nochange_no"] += 1', 'st["nochange_no" if mn.group(1) == "YES" else "nochange_yes"] += 1'),
    ("line after the cutoff not flagged", '            if cur["converge_ns"] is not None:\n                st["nochange_after_cutoff"] += 1\n', ''),
    ("vote read from the id group", '"vote": mn.group(1), "tx": mn.group(2),', '"vote": mn.group(1), "tx": mn.group(1),'),
    ("weight and percent swapped", '"weight": int(mn.group(3)), "percent": int(mn.group(4)),', '"weight": int(mn.group(4)), "percent": int(mn.group(3)),'),
    ("counter read from the percent", '"counter": int(mn.group(5)), "pass": None})', '"counter": int(mn.group(4)), "pass": None})'),
    ("Proposers lines not counted", '            st["proposers_lines"] += 1\n', ''),
    ("proposers and needed weight swapped", '"proposers": int(mp.group(1)),\n                                  "nw": int(mp.group(2))', '"proposers": int(mp.group(2)),\n                                  "nw": int(mp.group(1))'),
    ("thrV and thrC swapped", '"thrV": int(mp.group(3)),\n                                  "thrC": int(mp.group(4))', '"thrV": int(mp.group(4)),\n                                  "thrC": int(mp.group(3))'),
    ("pending lines get the pass before", "            idx = len(cur[\"passes\"])\n            for rec in cur[\"pending\"]:", "            idx = len(cur[\"passes\"]) - 1\n            for rec in cur[\"pending\"]:"),
    ("pending lines kept after a Proposers line", "                cur[\"lines\"].append(rec)\n            cur[\"pending\"] = []\n            continue\n        mq", "                cur[\"lines\"].append(rec)\n            continue\n        mq"),
    ("position change does not close pending lines", "            st[\"position_changes\"] += 1\n            attach_pending(cur, ts)\n", "            st[\"position_changes\"] += 1\n"),
    ("position change not counted", '            st["position_changes"] += 1\n', ''),
    ("position pass number one too high", '{"pass": len(cur["passes"]), "ctime"', '{"pass": len(cur["passes"]) + 1, "ctime"'),
    ("position close time and set swapped", '"ctime": int(mq.group(1)),\n                                     "txset": mq.group(2)})', '"ctime": int(mq.group(1)),\n                                     "txset": mq.group(1)})'),
    ("position pattern accepts lower case", r'RE_POS = re.compile(r"^Position change: CTime (\d+), tx ([0-9A-F]{64})$")', r'RE_POS = re.compile(r"^Position change: CTime (\d+), tx ([0-9A-Fa-f]{64})$")'),
    ("not-CT line matched by its start", "        if msg == NOT_CT:", "        if msg.startswith(NOT_CT):"),
    ("not-CT not counted on the round", '            cur["not_ct"] += 1\n', ''),
    ("not-CT lines not counted", '            st["not_ct_lines"] += 1\n', ''),
    ("cutoff pattern not anchored at the end", r'RE_CUTOFF = re.compile(r"^Converge cutoff \((\d+) participants\)$")', r'RE_CUTOFF = re.compile(r"^Converge cutoff \((\d+) participants\)")'),
    ("cutoff does not close pending lines", '            st["cutoff_lines"] += 1\n            attach_pending(cur, ts)\n', '            st["cutoff_lines"] += 1\n'),
    ("second cutoff replaces the first", '            if cur["converge_ns"] is None:\n                cur["converge_ns"] = ts', '            if True:\n                cur["converge_ns"] = ts'),
    ("second cutoff not counted", '                st["second_cutoff"] += 1\n', '                pass\n'),
    ("cutoff lines not counted", '            st["cutoff_lines"] += 1\n', ''),
    ("participants not stored", '                cur["participants"] = int(mc.group(1))\n', ''),
    ("validated hash not stored", '            cur["cnf"] = mv.group(1)\n', ''),
    ("CNF lines not counted", '            st["cnf_lines"] += 1\n', ''),
    ("old-ledger numbers swapped", 'cur["built_old"] = (int(mo.group(1)), int(mo.group(2)))', 'cur["built_old"] = (int(mo.group(2)), int(mo.group(1)))'),
    ("old-ledger lines not counted", '            st["old_ledger_lines"] += 1\n', ''),
    ("unknown consensus messages not counted", '            continue\n        st["ignored_message"] += 1\n    if cur', '            continue\n    if cur'),
    ("last round dropped at end of file", "    if cur is not None:\n        attach_pending(cur, last_ns)\n        rounds.append(cur)\n    return st", "    return st"),
    ("last round's pending lines dropped", "    if cur is not None:\n        attach_pending(cur, last_ns)\n        rounds.append(cur)", "    if cur is not None:\n        rounds.append(cur)"),
    ("pending lines dropped when the next round starts", "            if cur is not None:\n                attach_pending(cur, ts)\n                rounds.append(cur)", "            if cur is not None:\n                rounds.append(cur)"),
    ("previous round dropped when the next starts", "                attach_pending(cur, ts)\n                rounds.append(cur)\n            cur = new_round", "                attach_pending(cur, ts)\n            cur = new_round"),
    ("round start lines not counted", '            st["rounds_started"] += 1\n', ''),
    ("previous ledger hash not stored", "cur = new_round(int(ms.group(1)), ms.group(2), ts)", "cur = new_round(int(ms.group(1)), \"\", ts)"),
    ("implied pass not marked", '"thrV": None, "thrC": None, "implied": True})', '"thrV": None, "thrC": None, "implied": False})'),
    ("implied pass borrows 24 proposers", 'rnd["passes"].append({"ts": implied_ts, "proposers": None,', 'rnd["passes"].append({"ts": implied_ts, "proposers": 24,'),
    ("implied pass added even with nothing pending", "    if rnd[\"pending\"]:\n        rnd[\"passes\"].append", "    if True:\n        rnd[\"passes\"].append"),
    # yes votes
    ("our yes vote not added to the count", "            out.append(yays + ours)", "            out.append(yays)"),
    ("our yes vote not in the weight", "if (yays * 100 + ours * 100) // voters == weight:", "if (yays * 100) // voters == weight:"),
    ("weight rounded to nearest", "if (yays * 100 + ours * 100) // voters == weight:", "if round((yays * 100 + ours * 100) / voters) == weight:"),
    ("peers may all be counted plus one", "    for yays in range(0, voters):", "    for yays in range(0, voters + 1):"),
    ("peers start at one", "    for yays in range(0, voters):", "    for yays in range(1, voters):"),
    ("our vote read as yes for anything but NO", 'ours = 1 if our_vote == "YES" else 0', 'ours = 0 if our_vote == "NO" else 1'),
    ("our vote always yes", 'ours = 1 if our_vote == "YES" else 0', 'ours = 1'),
    # one row per disputed transaction
    ("rows in id order, not first appearance", "    for tx in order:\n", "    for tx in sorted(order):\n"),
    ("counter may restart at any change of weight", "            if prev is None or prev[\"vote\"] != r[\"vote\"]:\n                want = 1", "            if prev is None or prev[\"weight\"] != r[\"weight\"]:\n                want = 1"),
    ("counter never has to restart", "            if prev is None or prev[\"vote\"] != r[\"vote\"]:\n                want = 1", "            if prev is None:\n                want = 1"),
    ("counter may repeat", "                want = prev[\"counter\"] + 1", "                want = prev[\"counter\"]"),
    ("counter check off", "            if r[\"counter\"] != want:\n                counter_ok = False", "            if r[\"counter\"] != want:\n                counter_ok = True"),
    ("voters taken from the last pass", "        first_pass = rnd[\"passes\"][recs[0][\"pass\"] - 1]", "        first_pass = rnd[\"passes\"][recs[-1][\"pass\"] - 1]"),
    ("voters taken from the pass after", "        first_pass = rnd[\"passes\"][recs[0][\"pass\"] - 1]", "        first_pass = rnd[\"passes\"][min(recs[0][\"pass\"], len(rnd[\"passes\"]) - 1)]"),
    ("voters without our own vote", 'first_pass["proposers"] + 1', 'first_pass["proposers"]'),
    ("yes count from the last weight", "yes = yes_votes(weights[0], votes[0], voters)", "yes = yes_votes(weights[-1], votes[0], voters)"),
    ("yes count from the last vote", "yes = yes_votes(weights[0], votes[0], voters)", "yes = yes_votes(weights[0], votes[-1], voters)"),
    ("first vote is the last", '"first_vote": votes[0], "last_vote": votes[-1],', '"first_vote": votes[-1], "last_vote": votes[-1],'),
    ("last vote is the first", '"first_vote": votes[0], "last_vote": votes[-1],', '"first_vote": votes[0], "last_vote": votes[0],'),
    ("flip needs three votes", '"vote_flip_seen": len(set(votes)) > 1,', '"vote_flip_seen": len(set(votes)) > 2,'),
    ("flip from the number of lines", '"vote_flip_seen": len(set(votes)) > 1,', '"vote_flip_seen": len(votes) > 1,'),
    ("first pass is the last", '"first_pass": recs[0]["pass"], "last_pass": recs[-1]["pass"],', '"first_pass": recs[-1]["pass"], "last_pass": recs[-1]["pass"],'),
    ("last pass is the first", '"first_pass": recs[0]["pass"], "last_pass": recs[-1]["pass"],', '"first_pass": recs[0]["pass"], "last_pass": recs[0]["pass"],'),
    ("open in last pass from the first line", '"open_in_last_pass": recs[-1]["pass"] == n_pass,', '"open_in_last_pass": recs[0]["pass"] == n_pass,'),
    ("open in last pass always", '"open_in_last_pass": recs[-1]["pass"] == n_pass,', '"open_in_last_pass": recs[-1]["pass"] <= n_pass,'),
    ("first weight is the last", '"weight_first": weights[0], "weight_last": weights[-1],', '"weight_first": weights[-1], "weight_last": weights[-1],'),
    ("last weight is the first", '"weight_first": weights[0], "weight_last": weights[-1],', '"weight_first": weights[0], "weight_last": weights[0],'),
    ("min and max weight swapped", '"weight_min": min(weights), "weight_max": max(weights),', '"weight_min": max(weights), "weight_max": min(weights),'),
    ("first percent is the last", '"percent_first": recs[0]["percent"], "percent_last": recs[-1]["percent"],', '"percent_first": recs[-1]["percent"], "percent_last": recs[-1]["percent"],'),
    ("last percent is the first", '"percent_first": recs[0]["percent"], "percent_last": recs[-1]["percent"],', '"percent_first": recs[0]["percent"], "percent_last": recs[0]["percent"],'),
    ("counter max is the last counter", '"counter_max": max(r["counter"] for r in recs),', '"counter_max": recs[-1]["counter"],'),
    ("yes range shows only the low end", 'else "%d-%d" % (yes[0], yes[-1])),', 'else "%d" % yes[0]),'),
    ("line count is the pass count", '"seq": rnd["seq"], "tx": tx, "lines": len(recs),', '"seq": rnd["seq"], "tx": tx, "lines": n_pass,'),
    # one row per round
    ("same set counted twice", "        if p[\"txset\"] not in txsets:\n            txsets.append(p[\"txset\"])", "        txsets.append(p[\"txset\"])"),
    ("duration in nanoseconds", '(rnd["converge_ns"] - rnd["start_ns"]) // 1000 if complete', '(rnd["converge_ns"] - rnd["start_ns"]) if complete'),
    ("slow only above the limit", 'bool(complete and dur_us >= slow_ms * 1000)', 'bool(complete and dur_us > slow_ms * 1000)'),
    ("slow limit read as microseconds", 'bool(complete and dur_us >= slow_ms * 1000)', 'bool(complete and dur_us >= slow_ms)'),
    ("hour key is the minute", '"hour": stamp(rnd["start_ns"])[:13],', '"hour": stamp(rnd["start_ns"])[:16],'),
    ("hour key is the day", '"hour": stamp(rnd["start_ns"])[:13],', '"hour": stamp(rnd["start_ns"])[:10],'),
    ("implied passes counts all passes", 'sum(1 for p in rnd["passes"] if p["implied"]),', 'sum(1 for p in rnd["passes"]),'),
    ("disputed count is the line count", '"disputed_tx": len(drows), "nochange_lines": len(rnd["lines"]),', '"disputed_tx": len(rnd["lines"]), "nochange_lines": len(rnd["lines"]),'),
    ("round yes and no lines swapped", '"nochange_yes": sum(1 for r in rnd["lines"] if r["vote"] == "YES"),', '"nochange_yes": sum(1 for r in rnd["lines"] if r["vote"] == "NO"),'),
    ("set changed from one set", '"txset_changed": len(txsets) > 1,', '"txset_changed": len(txsets) > 0,'),
    ("sets seen counts position lines", '"position_changes": len(rnd["positions"]), "txsets_seen": len(txsets),', '"position_changes": len(rnd["positions"]), "txsets_seen": len(rnd["positions"]),'),
    ("built old always false", '"not_ct": rnd["not_ct"], "built_old": rnd["built_old"] is not None,', '"not_ct": rnd["not_ct"], "built_old": False,'),
    ("accepted line looked up by the round before", '"accepted_seen": rnd["seq"] in accepted,', '"accepted_seen": (rnd["seq"] - 1) in accepted,'),
    ("accepted line always seen", '"accepted_seen": rnd["seq"] in accepted,', '"accepted_seen": True,'),
    # figures
    ("percentile index rounds down", "    k = (p * n + 99) // 100\n", "    k = (p * n) // 100\n"),
    ("percentile index one too high", "    return sorted_vals[max(k, 1) - 1]", "    return sorted_vals[min(max(k, 1), n - 1)]"),
    ("percentile 0 wraps to the last value", "    return sorted_vals[max(k, 1) - 1]", "    return sorted_vals[k - 1]"),
    ("ms1 rounds down", "    return ((2 * total_us + 100 * n) // (200 * n)) / 10.0", "    return ((2 * total_us) // (200 * n)) / 10.0"),
    ("ms1 in whole ms", "    return ((2 * total_us + 100 * n) // (200 * n)) / 10.0", "    return float((2 * total_us + 1000 * n) // (2000 * n))"),
    ("mean is the sum", '"mean_ms": ms1(sum(vals), n),', '"mean_ms": ms1(sum(vals)),'),
    ("median is the 90th percentile", '"median_ms": ms1(pct_rank(vals, 50)),', '"median_ms": ms1(pct_rank(vals, 90)),'),
    ("90th percentile is the median", '"p90_ms": ms1(pct_rank(vals, 90)),', '"p90_ms": ms1(pct_rank(vals, 50)),'),
    ("90th percentile is the 100th", '"p90_ms": ms1(pct_rank(vals, 90)),', '"p90_ms": ms1(pct_rank(vals, 100)),'),
    ("max is the first value", '"max_ms": ms1(vals[-1]),', '"max_ms": ms1(vals[0]),'),
    ("durations not sorted", '    vals = sorted(r["duration_us"] for r in rows)', '    vals = [r["duration_us"] for r in rows]'),
    ("slow counts every round", '"slow": sum(1 for r in rows if r["slow"])}', '"slow": len(rows)}'),
    ("incomplete rounds kept", '    done = [r for r in rows if r["complete"]]', '    done = rows'),
    ("disputed means two or more", '    dis = [r for r in done if r["disputed_tx"] > 0]', '    dis = [r for r in done if r["disputed_tx"] > 1]'),
    ("undisputed is everything", '    und = [r for r in done if r["disputed_tx"] == 0]', '    und = done'),
    ("ct-agreed and ct-split swapped (disputed)", '"disputed_ct_agreed": [r for r in dis if r["not_ct"] == 0],', '"disputed_ct_agreed": [r for r in dis if r["not_ct"] > 0],'),
    ("ct-split takes all disputed", '"disputed_ct_split": [r for r in dis if r["not_ct"] > 0],', '"disputed_ct_split": dis,'),
    ("ct-agreed takes all undisputed", '"undisputed_ct_agreed": [r for r in und if r["not_ct"] == 0],', '"undisputed_ct_agreed": und,'),
    ("ct-split takes all undisputed", '"undisputed_ct_split": [r for r in und if r["not_ct"] > 0],', '"undisputed_ct_split": und,'),
    ("hour: every round disputed", '        h["disputed_rounds"] += 1 if r["disputed_tx"] else 0', '        h["disputed_rounds"] += 1'),
    ("hour: disputed tx counts rounds", '        h["disputed_tx"] += r["disputed_tx"]', '        h["disputed_tx"] += 1 if r["disputed_tx"] else 0'),
    ("hour: yes and no swapped", '        h["nochange_yes"] += r["nochange_yes"]\n        h["nochange_no"] += r["nochange_no"]', '        h["nochange_yes"] += r["nochange_no"]\n        h["nochange_no"] += r["nochange_yes"]'),
    ("hour: position changes count rounds", '        h["position_changes"] += r["position_changes"]', '        h["position_changes"] += 1 if r["position_changes"] else 0'),
    ("hour: not-CT counts lines of all rounds", '        h["not_ct_rounds"] += 1 if r["not_ct"] else 0', '        h["not_ct_rounds"] += 1'),
    ("hour: built old counts all rounds", '        h["built_old"] += 1 if r["built_old"] else 0', '        h["built_old"] += 1'),
    ("hour: disputed and undisputed times swapped", '        h["dur_dis" if r["disputed_tx"] else "dur_und"].append(r["duration_us"])', '        h["dur_und" if r["disputed_tx"] else "dur_dis"].append(r["duration_us"])'),
    ("hours not in time order", "    for key in sorted(hours):", "    for key in sorted(hours, reverse=True):"),
    ("weight table from the last weight", '        key = "%s %d" % (d["first_vote"], d["weight_first"])', '        key = "%s %d" % (d["first_vote"], d["weight_last"])'),
    ("weight table from the last vote", '        key = "%s %d" % (d["first_vote"], d["weight_first"])', '        key = "%s %d" % (d["last_vote"], d["weight_first"])'),
    ("passes table: every round disputed", '        e["disputed"] += 1 if r["disputed_tx"] else 0', '        e["disputed"] += 1'),
    ("per-round table over all rounds", "    for r in dis:\n        key = \"%d\" % r[\"disputed_tx\"]", "    for r in done:\n        key = \"%d\" % r[\"disputed_tx\"]"),
    ("ids in more than one round: at least one", 'sum(1 for v in tx_rounds.values() if v > 1),', 'sum(1 for v in tx_rounds.values() if v > 0),'),
    ("first vote no counts last vote", '"first_vote_no": sum(1 for d in drows if d["first_vote"] == "NO"),', '"first_vote_no": sum(1 for d in drows if d["last_vote"] == "NO"),'),
    ("one line only includes two", '"one_line_only": sum(1 for d in drows if d["lines"] == 1),', '"one_line_only": sum(1 for d in drows if d["lines"] <= 2),'),
    ("more than one line includes one", '"more_than_one_line": sum(1 for d in drows if d["lines"] > 1),', '"more_than_one_line": sum(1 for d in drows if d["lines"] > 0),'),
    ("first seen after pass 1 includes pass 1", 'sum(1 for d in drows if d["first_pass"] > 1),', 'sum(1 for d in drows if d["first_pass"] > 0),'),
    ("counter total counts the good ones", 'sum(1 for d in drows if not d["counter_ok"]),', 'sum(1 for d in drows if d["counter_ok"]),'),
    ("position rounds over disputed only", '"rounds_with_position_change": sum(1 for r in done if r["position_changes"]),', '"rounds_with_position_change": sum(1 for r in dis if r["position_changes"]),'),
    ("disputed position rounds over all", '            sum(1 for r in dis if r["position_changes"]),', '            sum(1 for r in done if r["position_changes"]),'),
    ("set-changed rounds count position rounds", '"rounds_txset_changed": sum(1 for r in done if r["txset_changed"]),', '"rounds_txset_changed": sum(1 for r in done if r["position_changes"]),'),
    ("not-CT rounds count lines", '"rounds_not_ct": sum(1 for r in done if r["not_ct"]),', '"rounds_not_ct": sum(r["not_ct"] + 1 for r in done if r["not_ct"]),'),
    ("disputed built-old over all rounds", '"disputed_rounds_built_old": sum(1 for r in dis if r["built_old"]),', '"disputed_rounds_built_old": sum(1 for r in done if r["built_old"]),'),
    ("implied-pass rounds count passes", '"rounds_with_implied_pass": sum(1 for r in done if r["implied_passes"]),', '"rounds_with_implied_pass": sum(1 for r in done if r["passes"] > 1),'),
    ("accepted rounds count all", '"rounds_accepted_line_seen": sum(1 for r in done if r["accepted_seen"]),', '"rounds_accepted_line_seen": len(done),'),
    ("span in milliseconds", '"span_s": (last_ns - first_ns) // 1000000000 if', '"span_s": (last_ns - first_ns) // 1000000 if'),
    ("last entry shows the first", '"last_entry": stamp(last_ns) if last_ns is not None else None,', '"last_entry": stamp(first_ns) if last_ns is not None else None,'),
    # output
    ("None written as the word", '    if v is None:\n        return ""', '    if v is None:\n        return "None"'),
    ("True written as the word", '    if v is True:\n        return "1"', '    if v is True:\n        return "True"'),
    ("False written as empty", '    if v is False:\n        return "0"', '    if v is False:\n        return ""'),
    ("CSV without header", "    w.writerow(cols)\n    for r in rows:", "    for r in rows:"),
    ("CSV with CR LF", 'w = csv.writer(buf, lineterminator="\\n")', 'w = csv.writer(buf, lineterminator="\\r\\n")'),
    ("gzip keeps a time stamp", "fileobj=fh, mtime=0,", "fileobj=fh, mtime=1,"),
    ("gz name not honoured", '    if path.endswith(".gz"):\n        with open(path, "wb") as fh:\n            with gzip.GzipFile', '    if path.endswith(".gzip"):\n        with open(path, "wb") as fh:\n            with gzip.GzipFile'),
    ("share with one decimal", 'return "n/a" if not b else "%.2f %%" % (100.0 * a / b)', 'return "n/a" if not b else "%.1f %%" % (100.0 * a / b)'),
    ("share as a fraction", 'return "n/a" if not b else "%.2f %%" % (100.0 * a / b)', 'return "n/a" if not b else "%.2f %%" % (1.0 * a / b)'),
    ("weights sorted as text", "key=lambda kv: (kv[0].split()[0], int(kv[0].split()[-1])))", "key=lambda kv: (kv[0].split()[0], kv[0].split()[-1]))"),
    ("weights sorted without the vote", "key=lambda kv: (kv[0].split()[0], int(kv[0].split()[-1])))", "key=lambda kv: int(kv[0].split()[-1]))"),
    ("report: source rows dropped", '    for k, v in source:\n        o.append("| %s | %s |" % (k, v))\n', ''),
    ("report: yes and no line counts swapped", 'o.append("| `No change (NO) on ...` | %d |" % c["nochange_no"])', 'o.append("| `No change (NO) on ...` | %d |" % c["nochange_yes"])'),
    ("report: yes line count wrong", 'o.append("| `No change (YES) on ...` | %d |" % c["nochange_yes"])', 'o.append("| `No change (YES) on ...` | %d |" % c["nochange_no"])'),
    ("report: disputed share of started rounds", 'share(t["disputed_rounds"], t["rounds_complete"])))', 'share(t["disputed_rounds"], t["rounds_started"])))'),
    ("report: first-vote share of rounds", '(t["first_vote_no"], share(t["first_vote_no"], t["disputed_tx_rows"])))', '(t["first_vote_no"], share(t["first_vote_no"], t["disputed_rounds"])))'),
    ("report: passes sorted as text", "    for k in sorted(res[\"passes\"], key=int):", "    for k in sorted(res[\"passes\"], reverse=True):"),
    ("report: passes columns swapped", 'o.append("| %s | %d | %d |" % (k, res["passes"][k]["rounds"], res["passes"][k]["disputed"]))', 'o.append("| %s | %d | %d |" % (k, res["passes"][k]["disputed"], res["passes"][k]["rounds"]))'),
    ("report: slow share of all rounds", 'num(d["max_ms"]), d["slow"], share(d["slow"], d["rounds"])))', 'num(d["max_ms"]), d["slow"], share(d["slow"], du["all"]["rounds"])))'),
    ("report: disputed and undisputed labels swapped", '(("all", "All complete"), ("undisputed", "Undisputed"),\n                       ("disputed", "Disputed"),', '(("all", "All complete"), ("disputed", "Undisputed"),\n                       ("undisputed", "Disputed"),'),
    ("report: hour means swapped", '            num(h["mean_ms_dis"]), num(h["mean_ms_und"])))', '            num(h["mean_ms_und"]), num(h["mean_ms_dis"])))'),
    ("report: hour NO and YES swapped", 'h["hour"], h["rounds"], h["disputed_rounds"], h["disputed_tx"], h["nochange_no"],\n            h["nochange_yes"],', 'h["hour"], h["rounds"], h["disputed_rounds"], h["disputed_tx"], h["nochange_yes"],\n            h["nochange_no"],'),
    ("report: section text not in a code block", '        o.append("```")\n        o.extend(text.rstrip("\\n").split("\\n"))\n        o.append("```")', '        o.extend(text.rstrip("\\n").split("\\n"))'),
    ("report: section keeps its last empty line", 'o.extend(text.rstrip("\\n").split("\\n"))', 'o.extend(text.split("\\n"))'),
    ("report: no final newline", '    o.append("")\n    return "\\n".join(o)', '    return "\\n".join(o)'),
    ("report: slow limit fixed in the text", 'by that as well. Median and 90th percentile are nearest-rank values." % res["slow_ms"])', 'by that as well. Median and 90th percentile are nearest-rank values." % 3500)'),
    # command line
    ("gz input not unpacked", '    if path.endswith(".gz"):\n        return io.TextIOWrapper(gzip.open(path, "rb")', '    if path.endswith(".gzip"):\n        return io.TextIOWrapper(gzip.open(path, "rb")'),
    ("default slow limit 3000", 'pp.add_argument("--slow-ms", type=int, default=3500,', 'pp.add_argument("--slow-ms", type=int, default=3000,'),
    ("slow limit 0 allowed", "    if a.slow_ms < 1:", "    if a.slow_ms < 0:"),
    ("slow limit 1 refused", "    if a.slow_ms < 1:", "    if a.slow_ms <= 1:"),
    ("source split at the last equals", "        source.append(tuple(item.split(\"=\", 1)))", "        source.append(tuple(item.rsplit(\"=\", 1)))"),
    ("file with no round start accepted", '    if st["rounds_started"] == 0:', '    if st["rounds_started"] < 0:'),
    ("no-round error returns 0", "in %s\" % a.file, file=sys.stderr)\n        return 1", "in %s\" % a.file, file=sys.stderr)\n        return 0"),
    ("default name keeps the folder", "    name = a.name or os.path.basename(a.file)", "    name = a.name or a.file"),
    ("name option ignored", "    name = a.name or os.path.basename(a.file)", "    name = os.path.basename(a.file)"),
    ("JSON keys not sorted", 'json.dumps(res, indent=1, sort_keys=True) + "\\n")', 'json.dumps(res, indent=1) + "\\n")'),
    ("JSON has no final newline", 'json.dumps(res, indent=1, sort_keys=True) + "\\n")', 'json.dumps(res, indent=1, sort_keys=True))'),
    ("disputes file keeps incomplete rounds", 'DISPUTE_COLS, [d for r in rows if r["complete"] for d in r["disputes"]]))', 'DISPUTE_COLS, [d for r in rows for d in r["disputes"]]))'),
    ("rounds file leaves out incomplete rounds", "        write_out(a.rounds, csv_text(ROUND_COLS, rows))", "        write_out(a.rounds, csv_text(ROUND_COLS, [r for r in rows if r[\"complete\"]]))"),
    ("summary line counts started rounds", '              name, st["lines"], t["rounds_complete"], t["disputed_rounds"],', '              name, st["lines"], t["rounds_started"], t["disputed_rounds"],'),
    ("summary line swaps NO and YES", 't["disputed_tx_rows"], t["first_vote_no"], t["first_vote_yes"],', 't["disputed_tx_rows"], t["first_vote_yes"], t["first_vote_no"],'),
    ("slow option not passed on", "    res, rows = summarise(st, rounds, accepted, first_ns, last_ns, a.slow_ms)", "    res, rows = summarise(st, rounds, accepted, first_ns, last_ns, 3500)"),
]


class Collector:
    """Stands in for stdout during a run; remembers the first failed check."""

    def __init__(self):
        self.first = None

    def write(self, text):
        if self.first is None and text.startswith("FAIL"):
            self.first = text[6:].split(":")[0]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with open(os.path.join(HERE, "txdisputes.py")) as fh:
        source = fh.read()
    tmp = tempfile.mkdtemp(prefix="txdisputes-mutants.")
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
            col = Collector()
            try:
                mod = load(path, "mutant_%03d" % i)
                with contextlib.redirect_stderr(io.StringIO()):
                    passed, failed = selftest.run(mod, col)
                detail = "%d checks failed, first: %s" % (failed, col.first) if failed else ""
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
