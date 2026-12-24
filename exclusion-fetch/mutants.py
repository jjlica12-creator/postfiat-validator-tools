#!/usr/bin/env python3
"""mutants.py - break exclfetch.py on purpose and see if selftest.py notices.

    python3 mutants.py           (prints one line per change; exit 0 = all caught)

Each entry replaces one piece of the tool's source with a wrong one, loads the
changed copy from a temporary folder and runs the whole self-test against it.
"caught" means at least one check failed or the changed tool crashed.
The original file is never modified.  Three changes tried earlier are left out
because they cannot change any output: a lower-case month passes the pattern
but is not in the month table; search instead of match on patterns anchored at
both ends; reading the interval from any start/stop line with a number in it
(only the Started line has one).  Three changes are made to every message
in the catalogue (wrong level, wrong role, pattern that cannot match); the
rest are listed by hand.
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
import exclfetch  # noqa: E402
import selftest  # noqa: E402

VALID = "if not (1 <= day <= 31 and hh <= 23 and mm <= 59 and ss <= 59):"
TIME = "calendar.timegm((int(m.group(1)), mon, day, hh, mm, ss, 0, 0, 0))"

# (what the change breaks, text in exclfetch.py, replacement)
MUTANTS = [
    # reading a line
    ("fraction may be 10 digits", r"(\d{2})(?:\.(\d{1,9}))?$", r"(\d{2})(?:\.(\d{1,10}))?$"),
    ("fraction optional in a log line", r"\d{2}:\d{2}:\d{2}\.\d{1,9}) UTC ", r"\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?) UTC "),
    ("any zone word accepted", r"\.\d{1,9}) UTC ", r"\.\d{1,9}) [A-Z]{3} "),
    ("four-letter level accepted", r'r"([A-Za-z]+):([A-Z]{3}) (.*)$")', r'r"([A-Za-z]+):([A-Z]{3,4}) (.*)$")'),
    ("leading space accepted", 'RE_LINE = re.compile(\n    r"^(', 'RE_LINE = re.compile(\n    r"^ ?('),
    ("unknown month accepted", "    if mon is None:\n        return None\n", "    if mon is None:\n        mon = 1\n"),
    ("date without a time accepted", r"(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?$", r"(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?"),
    ("day 32 accepted", VALID, VALID.replace("<= 31", "<= 32")),
    ("day 0 accepted", VALID, VALID.replace("1 <= day", "0 <= day")),
    ("hour 24 accepted", VALID, VALID.replace("<= 23", "<= 24")),
    ("minute 60 accepted", VALID, VALID.replace("mm <= 59", "mm <= 60")),
    ("second 60 accepted", VALID, VALID.replace("ss <= 59", "ss <= 60")),
    ("fraction padded on the left", '(m.group(7) or "0").ljust(9, "0")', '(m.group(7) or "0").rjust(9, "0")'),
    ("fraction not padded", 'int((m.group(7) or "0").ljust(9, "0"))', 'int(m.group(7) or "0")'),
    ("month fixed at January", TIME, TIME.replace("mon, day", "1, day")),
    ("seconds dropped from the time", TIME, TIME.replace("mm, ss, 0", "mm, 0, 0")),
    ("minutes dropped from the time", TIME, TIME.replace("hh, mm, ss", "hh, 0, ss")),
    ("hours dropped from the time", TIME, TIME.replace("day, hh, mm", "day, 0, mm")),
    ("day dropped from the time", TIME, TIME.replace("mon, day, hh", "mon, 1, hh")),
    ("time in microseconds", "return secs * 1000000000 + ", "return secs * 1000000 + "),
    ("stamp shows no milliseconds", "(ns % 1000000000) // 1000000)", "0)"),
    ("stamp milliseconds wrong unit", "(ns % 1000000000) // 1000000)", "(ns % 1000000000) // 10000000)"),
    ("stamp of nothing is not empty", '    if ns is None:\n        return ""\n', '    if ns is None:\n        return "n/a"\n'),
    ("CR not stripped", 'raw.rstrip("\\r\\n")', 'raw.rstrip("\\n")'),
    # arithmetic
    ("span rounds down", "return (ns + 500000) // 1000000", "return ns // 1000000"),
    ("span rounds up", "return (ns + 500000) // 1000000", "return (ns + 999999) // 1000000"),
    ("median of an even count rounds down", "return (s[n // 2 - 1] + s[n // 2] + 1) // 2", "return (s[n // 2 - 1] + s[n // 2]) // 2"),
    ("median of an even count takes the upper value", "return (s[n // 2 - 1] + s[n // 2] + 1) // 2", "return s[n // 2]"),
    ("median of an even count takes the lower value", "return (s[n // 2 - 1] + s[n // 2] + 1) // 2", "return s[n // 2 - 1]"),
    ("median not sorted", "    s = sorted(values)\n", "    s = list(values)\n"),
    ("median of an odd count off by one", "    if n % 2:\n        return s[n // 2]\n", "    if n % 2:\n        return s[n // 2 - 1]\n"),
    ("median of nothing is zero", "    if not values:\n        return None\n", "    if not values:\n        return 0\n"),
    ("limit is one interval", "limit_ms = interval * 1500", "limit_ms = interval * 1000"),
    ("limit is two intervals", "limit_ms = interval * 1500", "limit_ms = interval * 2000"),
    ("gap at the limit counts as missed", "        if ms <= limit_ms:\n", "        if ms < limit_ms:\n"),
    ("missed not reduced by one", "(ms + interval * 500) // (interval * 1000) - 1", "(ms + interval * 500) // (interval * 1000)"),
    ("missed rounds down", "(ms + interval * 500) // (interval * 1000) - 1", "ms // (interval * 1000) - 1"),
    ("missed rounds up", "(ms + interval * 500) // (interval * 1000) - 1", "(ms + interval * 999) // (interval * 1000) - 1"),
    ("default interval 600", "DEFAULT_INTERVAL = 300", "DEFAULT_INTERVAL = 600"),
    ("seconds text drops the sign", 'sign = "-" if ms < 0 else ""', 'sign = ""'),
    ("seconds text two decimals", 'return "%s%d.%03d" % (sign, abs(ms) // 1000, abs(ms) % 1000)', 'return "%s%d.%02d" % (sign, abs(ms) // 1000, abs(ms) % 1000 // 10)'),
    ("seconds text of nothing", '    if ms is None:\n        return "n/a"\n', '    if ms is None:\n        return "0.000"\n'),
    # which line is which
    ("other partitions read as this one", '        if m.group(2) != PARTITION:\n            st["other_partition"] += 1\n            continue\n', ''),
    ("other partitions not counted", '            st["other_partition"] += 1\n', ''),
    ("partition matched by its ending", "if m.group(2) != PARTITION:", "if not m.group(2).endswith(PARTITION):"),
    ("partition matched by its start", "if m.group(2) != PARTITION:", "if not m.group(2).startswith(PARTITION):"),
    ("partition matched by containing Exclusion", "if m.group(2) != PARTITION:", 'if "ExclusionManager" not in m.group(2):'),
    ("lines that are not entries not counted", '            st["unparsed_lines"] += 1\n', ''),
    ("lines that are not entries crash or count", '        if ns is None:\n            st["unparsed_lines"] += 1\n            continue\n', '        if ns is None:\n            continue\n'),
    ("window start follows every line", "        if first_ns is None:\n            first_ns = ns\n", "        first_ns = ns\n"),
    ("window end stays at the first line", "        last_ns = ns\n        if m.group(2)", "        last_ns = first_ns\n        if m.group(2)"),
    ("window ignores other partitions", "        if first_ns is None:\n            first_ns = ns\n        last_ns = ns\n        if m.group(2) != PARTITION:\n            st[\"other_partition\"] += 1\n            continue\n", "        if m.group(2) != PARTITION:\n            st[\"other_partition\"] += 1\n            continue\n        if first_ns is None:\n            first_ns = ns\n        last_ns = ns\n"),
    ("partition lines not counted", '        st["partition_lines"] += 1\n', ''),
    ("levels not counted", "        levels[level] = levels.get(level, 0) + 1\n", "        levels[level] = 1\n"),
    ("messages matched from the start only", 're.compile("^" + pat + "$")', 're.compile("^" + pat)'),
    ("messages matched ignoring case", 're.compile("^" + pat + "$")', 're.compile("^" + pat + "$", re.I)'),
    ("level never compared", "return ident, kind, m, lvl == level", "return ident, kind, m, True"),
    ("level compared the wrong way", "return ident, kind, m, lvl == level", "return ident, kind, m, lvl != level"),
    ("unknown lines not counted", '            st["unrecognised"] += 1\n', ''),
    ("unknown lines not kept", '            unknown.append((st["total_lines"], line))\n', ''),
    ("unknown lines numbered from zero", 'unknown.append((st["total_lines"], line))', 'unknown.append((st["total_lines"] - 1, line))'),
    ("unknown lines counted as recognised", '            unknown.append((st["total_lines"], line))\n            continue\n', '            unknown.append((st["total_lines"], line))\n'),
    ("recognised lines not counted", '        st["recognised"] += 1\n', ''),
    ("message counts not kept", "        counts[ident] += 1\n", "        counts[ident] = 1\n"),
    ("level mismatch not counted", '            st["level_mismatch"] += 1\n', ''),
    ("level mismatch not listed", '            mismatches.append((st["total_lines"], ident, level))\n', ''),
    ("level mismatch lists the source's level", 'mismatches.append((st["total_lines"], ident, level))', 'mismatches.append((st["total_lines"], ident, "NFO"))'),
    ("level mismatch line dropped", '            mismatches.append((st["total_lines"], ident, level))\n', '            mismatches.append((st["total_lines"], ident, level))\n            continue\n'),
    # cycles
    ("start and stop lines do not close a cycle", '            if cur is not None:\n                cur["details"] += pending\n                pending = []\n                close("no_summary")\n            if ident', '            if ident'),
    ("stop closes a cycle as all_ok", '                pending = []\n                close("no_summary")\n', '                pending = []\n                close("all_ok")\n'),
    ("reasons before a stop are lost", '            if pending and cur is None:\n                cur = new_cycle()\n                cur["last"] = pending_ns\n            if cur is not None:\n                cur["details"] += pending\n', '            if cur is not None:\n'),
    ("reason-only cycle at a stop has no time", '            if pending and cur is None:\n                cur = new_cycle()\n                cur["last"] = pending_ns\n            if cur is not None:', '            if pending and cur is None:\n                cur = new_cycle()\n                cur["last"] = ns\n            if cur is not None:'),
    ("reasons kept after a stop", '                cur["details"] += pending\n                pending = []\n                close("no_summary")', '                cur["details"] += pending\n                close("no_summary")'),
    ("interval not read from the log", "                intervals_seen.append(int(mm.group(1)))\n", "                pass\n"),
    ("first Started line wins", "interval = intervals_seen[-1] if intervals_seen", "interval = intervals_seen[0] if intervals_seen"),
    ("interval source always 'log'", 'interval_from = "log" if intervals_seen else "default"', 'interval_from = "log"'),
    ("interval option ignored", "    if interval is None:\n        interval = intervals_seen", "    if True:\n        interval = intervals_seen"),
    ("interval option labelled as log", 'interval_from = "option"', 'interval_from = "log"'),
    ("same source twice stays one cycle", '            if cur is not None and url in cur["results"]:\n                close("no_summary")\n', ''),
    ("any second result starts a new cycle", 'if cur is not None and url in cur["results"]:', 'if cur is not None and cur["results"]:'),
    ("repeat closes as all_ok", 'cur["results"]:\n                close("no_summary")', 'cur["results"]:\n                close("all_ok")'),
    ("result line does not move the cycle's time", '            cur["last"] = ns\n            cur["details"] += pending\n            pending = []\n            cur["results"][url] = kind\n', '            cur["last"] = cur["last"] or ns\n            cur["details"] += pending\n            pending = []\n            cur["results"][url] = kind\n'),
    ("reasons not attached to the result", '            cur["last"] = ns\n            cur["details"] += pending\n            pending = []\n            cur["results"]', '            cur["last"] = ns\n            pending = []\n            cur["results"]'),
    ("reasons attached twice", '            cur["details"] += pending\n            pending = []\n            cur["results"][url] = kind\n', '            cur["details"] += pending\n            cur["results"][url] = kind\n'),
    ("result kind not stored", '            cur["results"][url] = kind\n', '            cur["results"][url] = "ok"\n'),
    ("source order not kept", '            cur["order"].append(url)\n', ''),
    ("source totals not kept", "            src[kind] += 1\n", "            src[kind] = 1\n"),
    ("source failures counted as ok", "            src[kind] += 1\n", '            src["ok"] += 1\n'),
    ("failure message not kept", '            if kind == "fail":\n                cur["fails"].append(ident)\n', ''),
    ("ok lines listed as failures", '            if kind == "fail":\n                cur["fails"].append(ident)\n', '            cur["fails"].append(ident)\n'),
    ("reason lines join the open cycle at once", '            pending.append(ident)\n            pending_ns = ns\n            continue\n', '            pending.append(ident)\n            pending_ns = ns\n            if cur is not None:\n                cur["details"] += pending\n                pending = []\n            continue\n'),
    ("reason time not kept", "            pending_ns = ns\n            continue\n", "            continue\n"),
    ("reason time is the first reason's", "            pending_ns = ns\n            continue\n", "            pending_ns = pending_ns or ns\n            continue\n"),
    ("closing line does not move the cycle's time", '        if cur is None:\n            cur = new_cycle()\n        cur["last"] = ns\n        cur["details"] += pending\n        pending = []\n        if kind == "change":', '        if cur is None:\n            cur = new_cycle()\n            cur["last"] = ns\n        cur["details"] += pending\n        pending = []\n        if kind == "change":'),
    ("closing line drops waiting reasons", '        cur["last"] = ns\n        cur["details"] += pending\n        pending = []\n        if kind == "change":', '        cur["last"] = ns\n        pending = []\n        if kind == "change":'),
    ("closing line keeps reasons waiting", '        cur["last"] = ns\n        cur["details"] += pending\n        pending = []\n        if kind == "change":', '        cur["last"] = ns\n        cur["details"] += pending\n        if kind == "change":'),
    ("change size not kept", 'cur["changed"] = mm.group(1) if ident == "list_changed" else "not_marked"', 'cur["changed"] = "not_marked"'),
    ("change size taken from the source count", 'cur["changed"] = mm.group(1) if ident == "list_changed" else "not_marked"', 'cur["changed"] = mm.group(2) if ident == "list_changed" else "not_marked"'),
    ("unmarked change shown as empty", 'mm.group(1) if ident == "list_changed" else "not_marked"', 'mm.group(1) if ident == "list_changed" else ""'),
    ("change line closes the cycle", '        if kind == "change":\n            cur["changed"]', '        if kind == "change":\n            close("all_ok")\n            continue\n        if kind == "changex":\n            cur["changed"]'),
    ("partial end read as all_ok", '"end_partial": "partial"', '"end_partial": "all_ok"'),
    ("initial failure read as partial", '"end_initial": "initial_failed"', '"end_initial": "partial"'),
    ("all_ok read as partial", '{"end_ok": "all_ok"', '{"end_ok": "partial"'),
    ("open cycle at the end dropped", '    if cur is not None:\n        cur["details"] += pending\n        close("no_summary_at_end")\n', ''),
    ("open cycle at the end closed as no_summary", 'close("no_summary_at_end")', 'close("no_summary")'),
    ("reasons at the end lost", '    if cur is not None:\n        cur["details"] += pending\n        close("no_summary_at_end")', '    if cur is not None:\n        close("no_summary_at_end")'),
    ("reason-only cycle at the end dropped", '    if pending and cur is None:\n        cur = new_cycle()\n        cur["last"] = pending_ns\n    if cur', '    if cur'),
    ("reason-only cycle at the end takes the last line's time", '    if pending and cur is None:\n        cur = new_cycle()\n        cur["last"] = pending_ns\n    if cur', '    if pending and cur is None:\n        cur = new_cycle()\n        cur["last"] = last_ns\n    if cur'),
    # windows and gaps
    ("window start option ignored", "    if log_start is None:\n        log_start = first_ns\n", "    log_start = first_ns\n"),
    ("window end option ignored", "    if log_end is None:\n        log_end = last_ns\n", "    log_end = last_ns\n"),
    ("window end defaults to the first line", "        log_end = last_ns\n", "        log_end = first_ns\n"),
    ("gap measured from the first cycle", '        prev = c["last"]\n', '        prev = prev or c["last"]\n'),
    ("gap sign reversed", 'c["gap_ms"] = to_ms(c["last"] - prev)', 'c["gap_ms"] = to_ms(prev - c["last"])'),
    ("gap in whole seconds", 'c["gap_ms"] = to_ms(c["last"] - prev)', 'c["gap_ms"] = to_ms(c["last"] - prev) // 1000 * 1000'),
    ("missed not worked out per cycle", '            c["missed"] = missed(c["gap_ms"])\n', '            c["missed"] = 0\n'),
    ("gaps list not filled", '            gaps.append(c["gap_ms"])\n', ''),
    ("lead measured to the last cycle", 'lead_ms = to_ms(cycles[0]["last"] - log_start)', 'lead_ms = to_ms(cycles[-1]["last"] - log_start)'),
    ("trail measured from the first cycle", 'trail_ms = to_ms(log_end - cycles[-1]["last"])', 'trail_ms = to_ms(log_end - cycles[0]["last"])'),
    ("lead missed always zero", '"lead_missed": missed(lead_ms) if lead_ms is not None else 0', '"lead_missed": 0'),
    ("trail missed always zero", '"trail_missed": missed(trail_ms) if trail_ms is not None else 0', '"trail_missed": 0'),
    ("trail missed taken from the lead", '"trail_missed": missed(trail_ms) if trail_ms is not None else 0', '"trail_missed": missed(lead_ms) if trail_ms is not None else 0'),
    ("gap min is the max", '"gap_min": min(gaps) if gaps else None', '"gap_min": max(gaps) if gaps else None'),
    ("gap max is the min", '"gap_max": max(gaps) if gaps else None', '"gap_max": min(gaps) if gaps else None'),
    ("gap min of nothing is zero", '"gap_min": min(gaps) if gaps else None', '"gap_min": min(gaps) if gaps else 0'),
    ("gap max of nothing is zero", '"gap_max": max(gaps) if gaps else None', '"gap_max": max(gaps) if gaps else 0'),
    ("missed gaps list holds every cycle", '"missed_gaps": [c for c in cycles if c["missed"]]', '"missed_gaps": list(cycles)'),
    ("missed total counts gaps not intervals", '"missed_total": sum(c["missed"] for c in cycles)', '"missed_total": sum(1 for c in cycles if c["missed"])'),
    ("outcome counts not summed", "        outcomes[c[\"outcome\"]] = outcomes.get(c[\"outcome\"], 0) + 1\n", "        outcomes[c[\"outcome\"]] = 1\n"),
    ("source ok total counts failures", '"source_ok": sum(s["ok"] for s in sources.values())', '"source_ok": sum(s["fail"] for s in sources.values())'),
    ("source fail total counts ok", '"source_fail": sum(s["fail"] for s in sources.values())', '"source_fail": sum(s["ok"] for s in sources.values())'),
    # CSV
    ("csv cycles numbered from zero", "for n, c in enumerate(res[\"cycles\"], 1):\n        vals", "for n, c in enumerate(res[\"cycles\"], 0):\n        vals"),
    ("csv ok and failed swapped", 'vals.count("ok"),\n            vals.count("fail")', 'vals.count("fail"),\n            vals.count("ok")'),
    ("csv failure messages joined by comma", '";".join(c["fails"])', '",".join(c["fails"])'),
    ("csv reasons joined by comma", '";".join(c["details"])', '",".join(c["details"])'),
    ("csv reasons and failures swapped", '";".join(c["fails"]), ";".join(c["details"])', '";".join(c["details"]), ";".join(c["fails"])'),
    ("csv first gap shown as 0", '"" if c["gap_ms"] is None else c["gap_ms"]', '0 if c["gap_ms"] is None else c["gap_ms"]'),
    ("csv missed column dropped", 'c["gap_ms"], c["missed"]])', 'c["gap_ms"]])'),
    ("csv changed column dropped", '            c["changed"], "" if', '            "", "" if'),
    ("csv header missing", "    w.writerow(CSV_HEAD)\n", ""),
    ("csv header renamed", '"gap_ms", "missed_intervals"]', '"gap", "missed_intervals"]'),
    ("csv CRLF line ends", 'csv.writer(out, lineterminator="\\n")', 'csv.writer(out)'),
    ("csv time is the cycle number", "n, show_stamp(c[\"last\"]), c[\"outcome\"]", "n, n, c[\"outcome\"]"),
    # report
    ("report title", '"# Exclusion-list fetcher report"', '"# Report"'),
    ("report file row always shown", "    if name:\n        add(", "    if True:\n        add("),
    ("report sha row always shown", "    if sha256:\n        add(", "    if True:\n        add("),
    ("report lines read wrong field", 'add("| Lines read | %d |" % st["total_lines"])', 'add("| Lines read | %d |" % st["partition_lines"])'),
    ("report partition lines wrong field", '% (PARTITION, st["partition_lines"]))', '% (PARTITION, st["recognised"]))'),
    ("report other partitions wrong field", 'add("| Lines of other partitions | %d |" % st["other_partition"])', 'add("| Lines of other partitions | %d |" % st["unparsed_lines"])'),
    ("report not-entries wrong field", 'add("| Lines that are not log entries | %d |" % st["unparsed_lines"])', 'add("| Lines that are not log entries | %d |" % st["other_partition"])'),
    ("report window start shows the end", '(show_stamp(res["log_start"]) or "n/a")', '(show_stamp(res["log_end"]) or "n/a")'),
    ("report window end shows the start", 'add("| Log window end | %s |" % (show_stamp(res["log_end"]) or "n/a"))', 'add("| Log window end | %s |" % (show_stamp(res["log_start"]) or "n/a"))'),
    ("report interval source missing", '(res["interval"], res["interval_from"]))', '(res["interval"], "log"))'),
    ("report cycles counts gaps", 'add("| Fetch cycles (attempts) | %d |" % len(res["cycles"]))', 'add("| Fetch cycles (attempts) | %d |" % len(res["gaps"]))'),
    ("report all_ok shows partial", '% o.get("all_ok", 0))', '% o.get("partial", 0))'),
    ("report partial shows all_ok", 'add("| Ended with only some sources | %d |" % o.get("partial", 0))', 'add("| Ended with only some sources | %d |" % o.get("all_ok", 0))'),
    ("report initial shows partial", '% o.get("initial_failed", 0))', '% o.get("partial", 0))'),
    ("report no_summary includes the end one", '        % o.get("no_summary", 0))', '        % (o.get("no_summary", 0) + o.get("no_summary_at_end", 0)))'),
    ("report at-end shows no_summary", 'end of the file | %d |" % o.get("no_summary_at_end", 0))', 'end of the file | %d |" % o.get("no_summary", 0))'),
    ("report source ok and fail swapped", 'fetched and verified | %d |" % res["source_ok"])', 'fetched and verified | %d |" % res["source_fail"])'),
    ("report source fail shows ok", 'results: failed | %d |" % res["source_fail"])', 'results: failed | %d |" % res["source_ok"])'),
    ("report changed counts every cycle", '% sum(1 for c in res["cycles"] if c["changed"]))', '% sum(1 for c in res["cycles"]))'),
    ("report sources not sorted", 'for url in sorted(res["sources"]):', 'for url in sorted(res["sources"], reverse=True):'),
    ("report source columns swapped", 'add("| %s | %d | %d |" % (url, s["ok"], s["fail"]))', 'add("| %s | %d | %d |" % (url, s["fail"], s["ok"]))'),
    ("report no-source row missing", '    if not res["sources"]:\n        add("| (none) | 0 | 0 |")\n', ''),
    ("report limit shows the interval", 'counts as missed intervals." % secs(res["limit_ms"]))', 'counts as missed intervals." % secs(res["interval"] * 1000))'),
    ("report gaps measured counts cycles", 'add("| Gaps measured | %d |" % len(res["gaps"]))', 'add("| Gaps measured | %d |" % len(res["cycles"]))'),
    ("report shortest shows median", 'add("| Shortest gap | %s s |" % secs(res["gap_min"]))', 'add("| Shortest gap | %s s |" % secs(res["gap_median"]))'),
    ("report median shows max", 'add("| Median gap | %s s |" % secs(res["gap_median"]))', 'add("| Median gap | %s s |" % secs(res["gap_max"]))'),
    ("report longest shows min", 'add("| Longest gap | %s s |" % secs(res["gap_max"]))', 'add("| Longest gap | %s s |" % secs(res["gap_min"]))'),
    ("report gaps above limit shows the total", 'add("| Gaps above the limit | %d |" % len(res["missed_gaps"]))', 'add("| Gaps above the limit | %d |" % res["missed_total"])'),
    ("report missed total shows the gap count", 'add("| Missed intervals in those gaps | %d |" % res["missed_total"])', 'add("| Missed intervals in those gaps | %d |" % len(res["missed_gaps"]))'),
    ("report lead shows trail", '% (secs(res["lead_ms"]), res["lead_missed"]))', '% (secs(res["trail_ms"]), res["lead_missed"]))'),
    ("report lead missed shows trail missed", '% (secs(res["lead_ms"]), res["lead_missed"]))', '% (secs(res["lead_ms"]), res["trail_missed"]))'),
    ("report trail shows lead", '% (secs(res["trail_ms"]), res["trail_missed"]))', '% (secs(res["lead_ms"]), res["trail_missed"]))'),
    ("report trail missed shows lead missed", '% (secs(res["trail_ms"]), res["trail_missed"]))', '% (secs(res["trail_ms"]), res["lead_missed"]))'),
    ("report missed table always shown", '    if res["missed_gaps"]:\n', '    if True:\n'),
    ("report missed table lists every cycle", '            if c["missed"]:\n                add("| %d | %s | %s s | %d |"', '            if True:\n                add("| %d | %s | %s s | %d |"'),
    ("report missed table numbered from zero", 'for n, c in enumerate(res["cycles"], 1):\n            if c["missed"]:', 'for n, c in enumerate(res["cycles"], 0):\n            if c["missed"]:'),
    ("report message rows show zero", 'add("| %s | %s | %s | %d |" % (ident, lvl, kind, res["counts"][ident]))', 'add("| %s | %s | %s | %d |" % (ident, lvl, kind, 0))'),
    ("report message level and role swapped", '(ident, lvl, kind, res["counts"][ident]))', '(ident, kind, lvl, res["counts"][ident]))'),
    ("report levels not sorted", 'for k in sorted(res["levels"])) or "none")', 'for k in sorted(res["levels"], reverse=True)) or "none")'),
    ("report levels of nothing", 'for k in sorted(res["levels"])) or "none")', 'for k in sorted(res["levels"])) or "-")'),
    ("report never-list leaves out the closing lines", 'FAIL_IDS + DETAIL_IDS + ["partial_sources", "initial_fetch_failed",\n                                                 "changed_not_marked"]', 'FAIL_IDS + DETAIL_IDS'),
    ("report never-list leaves out the reasons", 'for i in FAIL_IDS + DETAIL_IDS + [', 'for i in FAIL_IDS + ['),
    ("report never-list lists seen messages", '             if res["counts"][i] == 0]', '             if res["counts"][i] >= 0]'),
    ("report never-list of nothing", '(", ".join(never) or "none"))', '(", ".join(never) or "-"))'),
    ("report recognised and not swapped", '% (st["recognised"], st["unrecognised"], st["level_mismatch"]))', '% (st["unrecognised"], st["recognised"], st["level_mismatch"]))'),
    ("report mismatch count shows unknown", '% (st["recognised"], st["unrecognised"], st["level_mismatch"]))', '% (st["recognised"], st["unrecognised"], st["unrecognised"]))'),
    ("report mismatch lines missing", '        add("- line %d: %s written at %s" % (num, ident, level))\n', '        pass\n'),
    ("report unknown block always shown", '    if res["unknown"]:\n', '    if True:\n'),
    ("report unknown cap 10", 'min(20, len(res["unknown"])), len(res["unknown"])))', 'min(10, len(res["unknown"])), len(res["unknown"])))'),
    ("report unknown lists 21", 'for num, line in res["unknown"][:20]:', 'for num, line in res["unknown"][:21]:'),
    ("report unknown lists 19", 'for num, line in res["unknown"][:20]:', 'for num, line in res["unknown"][:19]:'),
    ("report unknown line not cut", 'add("%d: %s" % (num, line[:200]))', 'add("%d: %s" % (num, line))'),
    ("report unknown line cut at 100", 'add("%d: %s" % (num, line[:200]))', 'add("%d: %s" % (num, line[:100]))'),
    ("report unknown line number missing", 'add("%d: %s" % (num, line[:200]))', 'add("%s" % (line[:200]))'),
    ("report note missing", '    if note:\n        add("")\n        add(note.rstrip("\\n"))\n', ''),
    # command line
    ("cli interval 0 accepted", "if a.interval is not None and a.interval < 1:", "if a.interval is not None and a.interval < 0:"),
    ("cli bad window time accepted", '            if ns is None:\n                ap.error(', '            if False:\n                ap.error('),
    ("cli window start and end swapped", "res = scan(lines(fh), a.interval, bounds[0], bounds[1])", "res = scan(lines(fh), a.interval, bounds[1], bounds[0])"),
    ("cli window options ignored", "res = scan(lines(fh), a.interval, bounds[0], bounds[1])", "res = scan(lines(fh), a.interval)"),
    ("cli interval option ignored", "res = scan(lines(fh), a.interval, bounds[0], bounds[1])", "res = scan(lines(fh), None, bounds[0], bounds[1])"),
    ("cli hash not of the bytes read", "            h.update(raw)\n", ""),
    ("cli sha option ignored", "a.sha256 or h.hexdigest()", "h.hexdigest()"),
    ("cli name option ignored", 'a.name or ("standard input" if a.log == "-" else a.log)', '("standard input" if a.log == "-" else a.log)'),
    ("cli note file ignored", "            note = fh.read()\n", '            note = ""\n'),
    ("cli csv not written", "            write_csv(res, fh)\n", "            pass\n"),
    ("cli report not written to the file", "            fh.write(text)\n", "            pass\n"),
    ("cli exit code 1", "        with open(a.csv, \"w\", encoding=\"utf-8\", newline=\"\") as fh:\n            write_csv(res, fh)\n    return 0", "        with open(a.csv, \"w\", encoding=\"utf-8\", newline=\"\") as fh:\n            write_csv(res, fh)\n    return 1"),
]


def catalogue_mutants(source):
    """Three changes for every message: wrong level, wrong role, dead pattern."""
    out = []
    for ident, lvl, kind, _ in exclfetch.CATALOGUE:
        head = '("%s", "%s", "%s",' % (ident, lvl, kind)
        wrong_level = "WRN" if lvl != "WRN" else "NFO"
        wrong_kind = "info" if kind != "info" else "detail"
        out.append(("%s: level %s" % (ident, wrong_level), head,
                    '("%s", "%s", "%s",' % (ident, wrong_level, kind)))
        out.append(("%s: role %s" % (ident, wrong_kind), head,
                    '("%s", "%s", "%s",' % (ident, lvl, wrong_kind)))
        start = source.index(head)
        end = source.index("),\n", start) + 3
        entry = source[start:end]
        out.append(("%s: pattern cannot match" % ident, entry,
                    entry[:-3] + ' + "Z"),\n'))
    return out


class Collector:
    """Stands in for stdout during a run; remembers the first failed check."""

    def __init__(self):
        self.first = None

    def write(self, text):
        if self.first is None and text.startswith("FAIL"):
            self.first = text[5:].split(":")[0]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with open(os.path.join(HERE, "exclfetch.py")) as fh:
        source = fh.read()
    todo = MUTANTS + catalogue_mutants(source)
    tmp = tempfile.mkdtemp(prefix="exclfetch-mutants.")
    caught = survived = bad = 0
    try:
        for i, (what, old, new) in enumerate(todo, 1):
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
    print("%d mutants: %d caught, %d survived, %d not applied" % (len(todo), caught, survived, bad))
    return 0 if survived == 0 and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
