#!/usr/bin/env python3
"""mutants.py - break hbdecode.py on purpose and see if selftest.py notices.

    python3 mutants.py           (prints one line per change; exit 0 = all caught)

Each entry replaces one piece of the decoder's source with a wrong one, loads
the changed copy from a temporary folder and runs the whole self-test against
it.  "caught" means at least one check failed or the changed decoder crashed.
The original file is never modified.  The first group is written by hand; the
second makes every clause of the catalogue unmatchable, one at a time.
Left out because they cannot change any output: trying `closing` before the
`why_...` clauses or `check_too_early` before `check_too_fast` (their texts
start differently), and testing `converge` instead of `phase_establish` (the
source always writes the two together).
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
import hbdecode  # noqa: E402
import selftest  # noqa: E402

# (what the change breaks, text in hbdecode.py, replacement)
MUTANTS = [
    # reading a line
    ("duration may have fewer decimals", r"duration (\d+)\.(\d{3})s\. (.*)$", r"duration (\d+)\.(\d{1,3})s\. (.*)$"),
    ("timer lines told apart by another label", 'MARK = "ConsensusLogger Heartbeat Timer: "', 'MARK = "ConsensusLogger onAccept: "'),
    ("unreadable timer lines counted as other lines", "if MARK in line:", "if MARK not in line:"),
    ("seconds as hundreds in the duration", "dur = int(m.group(8)) * 1000 + int(m.group(9))", "dur = int(m.group(8)) * 100 + int(m.group(9))"),
    ("line ending kept", 'line = raw.rstrip("\\r\\n")', 'line = raw.rstrip("\\n")'),
    # time arithmetic
    ("day 0 accepted", "1 <= d <= 31", "0 <= d <= 31"),
    ("day 32 accepted", "d <= 31 and h <= 23", "d <= 32 and h <= 23"),
    ("hour 24 accepted", "h <= 23 and", "h <= 24 and"),
    ("minute 60 accepted", "mi <= 59 and", "mi <= 60 and"),
    ("second 60 accepted", "s <= 59):", "s <= 60):"),
    ("February counted in the wrong year", "yy = y - 1 if mo <= 2 else y", "yy = y - 1 if mo <= 1 else y"),
    ("March counted with the months before it", "(-3 if mo > 2 else 9)", "(-3 if mo > 3 else 9)"),
    ("epoch off by a day", "+ doy - 719468", "+ doy - 719467"),
    ("fraction of the second dropped", "+ s * 1000000000 + int(frac)", "+ s * 1000000000"),
    ("minutes weighed as hours", "((days * 24 + h) * 60 + mi) * 60 * 1000000000", "((days * 24 + h) * 60 + mi) * 3600 * 1000000000"),
    ("iso rounds the milliseconds", "rem % 60, frac // 1000000)", "rem % 60, (frac + 500000) // 1000000)"),
    ("iso month table shifted", "m = mp + 3 if mp < 10 else mp - 9", "m = mp + 3 if mp < 9 else mp - 9"),
    ("iso year of January and February", "(1 if m <= 2 else 0)", "(1 if m <= 1 else 0)"),
    ("iso minutes", "rem % 3600 // 60", "rem % 3600 // 6"),
    ("milliseconds cut instead of rounded", "return (ns + 500000) // 1000000", "return ns // 1000000"),
    ("milliseconds: an exact half rounds down", "return (ns + 500000) // 1000000", "return (ns + 499999) // 1000000"),
    # statistics helpers
    ("percentile rank rounds down", "k = (pct * len(v) + 99) // 100", "k = (pct * len(v)) // 100"),
    ("percentile rank rounds to nearest", "k = (pct * len(v) + 99) // 100", "k = (pct * len(v) + 50) // 100"),
    ("percentile rank 0 wraps to the largest", "return v[max(k, 1) - 1]", "return v[k - 1]"),
    ("percentile on unsorted values", "v = sorted(values)", "v = list(values)"),
    ("spread shows the 90th percentile", "rank(values, 50), rank(values, 95), max(values))", "rank(values, 50), rank(values, 90), max(values))"),
    ("spread shows the mean as median", "min(values), rank(values, 50)", "min(values), sum(values) // len(values)"),
    ("share cut instead of rounded", "v = (n * 100000 // total + 5) // 10", "v = (n * 100000 // total) // 10"),
    ("share: an exact half rounds down", "v = (n * 100000 // total + 5) // 10", "v = (n * 100000 // total + 4) // 10"),
    ("share of nothing is zero", 'if not total:\n        return "n/a"', 'if not total:\n        return "0.00 %"'),
    ("hashes left in unrecognised text", 'text = re.sub(H, "<HASH>", text)', 'text = re.sub(H, "<H>", text)'),
    ("numbers left in unrecognised text", 'text = re.sub(r"\\d+", "<N>", text)', "pass"),
    # splitting the line into clauses
    ("unknown text ends at any full stop", 'cut = body.find(". ", pos)', 'cut = body.find(".", pos)'),
    ("unknown text keeps the space for the next clause", "end = n if cut < 0 else cut + 2", "end = n if cut < 0 else cut + 1"),
    ("unknown text dropped", 'out.append(("unrecognised", (body[pos:end],)))', "pass"),
    ("consensus phase clause accepted anywhere", r'(?: changed to ([a-z]+))?\. $"),', r'(?: changed to ([a-z]+))?\. "),'),
    ("mode change not understood", r'r"mode: ([A-Za-z]+)(?:, changing to ([A-Za-z]+))?\. "', r'r"mode: ([A-Za-z]+)()\. "'),
    ("negative since-close not understood", r"last close time: (" + '" + TS + r"' + r"), since close: (-?\d+)\. ", r"last close time: (" + '" + TS + r"' + r"), since close: (\d+)\. "),
    ("negative timeSincePrevClose not understood", r"timeSincePrevClose: (-?\d+)ms", r"timeSincePrevClose: (\d+)ms"),
    ("'reached, but stalled' not understood", r'("check_reached", r"reached(, but stalled)?\."),', r'("check_reached", r"reached()\."),'),
    ("view-change text stops at the first full stop", r", .*?\. (?=State on consensus change )", r", .*?\. "),
    ("state text stops at the first full stop", r"State on consensus change .*?\. (?=handleWrongLedger\. )", r"State on consensus change .*?\. "),
    ("expired-continue text stops at the first full stop", r"continue until round (\d+)\. .*?\. (?=timerEntry finishing )", r"continue until round (\d+)\. .*?\. "),
    ("expired text stops at the first full stop", r"Consensus expired\. .*?\. (?=Bowing out of consensus\. |Consensus has been reached\. )", r"Consensus expired\. .*?\. "),
    ("unable text stops at the first full stop", r"Unable to reach consensus .*?\. (?=Consensus has been reached\. )", r"Unable to reach consensus .*?\. "),
    # the timer
    ("a 1500 ms gap is not late", "LATE_MS = 1500", "LATE_MS = 1501"),
    ("a 1499 ms gap is late", "LATE_MS = 1500", "LATE_MS = 1499"),
    ("late per hour needs more than the limit", "late = ms_round(gap) >= self.LATE_MS", "late = ms_round(gap) > self.LATE_MS"),
    ("late in the report needs more than the limit", "late = sum(1 for g in d.gaps if g >= d.LATE_MS)", "late = sum(1 for g in d.gaps if g > d.LATE_MS)"),
    ("backwards lines counted as gaps", "if gap < 0:", "if gap < -86400000000000000:"),
    ("gap measured from the first line", "        self.last = ns\n", "        self.last = self.first\n"),
    ("missed ticks cut instead of rounded", "sum((g + 500) // 1000 - 1 for g in self.gaps", "sum(g // 1000 - 1 for g in self.gaps"),
    ("missed ticks count the late one too", "sum((g + 500) // 1000 - 1 for g in self.gaps", "sum((g + 500) // 1000 for g in self.gaps"),
    ("missed ticks counted for every gap", "for g in self.gaps if g >= self.LATE_MS)", "for g in self.gaps)"),
    ("last of equal durations wins", "if dur > self.duration_top[0]:", "if dur >= self.duration_top[0]:"),
    ("10 ms is not a long duration", "sum(1 for v in d.durations if v >= 10)", "sum(1 for v in d.durations if v > 10)"),
    ("shortest duration per hour", 'hour["duration_max"] = max(hour["duration_max"], dur)', 'hour["duration_max"] = min(hour["duration_max"], dur)'),
    ("hours grouped by day", "self.hours.setdefault(iso(ns)[:13], new_hour())", "self.hours.setdefault(iso(ns)[:10], new_hour())"),
    ("four longest gaps", "key=lambda t: (-t[0], t[1]))[:5]", "key=lambda t: (-t[0], t[1]))[:4]"),
    ("shortest gaps listed", "top = sorted(d.gap_list, key=lambda t: (-t[0], t[1]))[:5]", "top = sorted(d.gap_list, key=lambda t: (t[0], t[1]))[:5]"),
    ("equal gaps listed latest first", "key=lambda t: (-t[0], t[1]))[:5]", "key=lambda t: (-t[0], -t[1]))[:5]"),
    # mode and phase
    ("mode after the change counted", "            self.modes.add(mode)\n", "            self.modes.add(new or mode)\n"),
    ("mode change counted when there is none", "            if new:\n", "            if not new:\n"),
    ("phase change written backwards", 'self.net_phase.add("%s to %s" % (a, b) if b else a)', 'self.net_phase.add("%s to %s" % (b, a) if b else a)'),
    ("phase change counted as no change", 'self.net_phase.add("%s to %s" % (a, b) if b else a)', "self.net_phase.add(a)"),
    ("accepted heartbeats counted as open", 'self.entry_phase.add("accepted")', 'self.entry_phase.add("open")'),
    ("phase at start taken from the last Phase clause", 'self.entry_phase.add(seen["phase"][0][0])', 'self.entry_phase.add(seen["phase"][-1][0])'),
    ("only the first finishing clause counted", 'for (ph,) in seen.get("finishing", []):', 'for (ph,) in seen.get("finishing", [])[:1]:'),
    ("lines without a consensus step not counted", 'self.entry_phase.add("(no consensus step)")', "pass"),
    # open phase
    ("open tick recognised by phaseOpen", '        if "close_params" in seen:\n', '        if "phase_open" in seen:\n'),
    ("closed and kept open swapped", "self.why.add((reason, closed))", "self.why.add((reason, not closed))"),
    ("ticks without a reason not counted", "            self.open_no_decision += 1\n", "            pass\n"),
    ("ticks without a reason left out of the total", "opens = sum(d.why.values()) + d.open_no_decision", "opens = sum(d.why.values())"),
    ("idle interval taken from the constant", "self.idle.add(int(g[0]))", "self.idle.add(int(g[1]))"),
    ("resolution taken from the constant", "self.resolution.add(int(g[2]))", "self.resolution.add(int(g[1]))"),
    ("kept-open ticks counted as closes", "        if not closed:\n            return\n", ""),
    ("positive since-close counted as negative", "if since is not None and since < 0:", "if since is not None and since > 0:"),
    ("closeAgree 1 counted as no agreement", 'seen["since_close"][0][1] == "0"', 'seen["since_close"][0][1] == "1"'),
    ("anyTransactions list holds prevProposers", 'c["any_tx"].append(int(p[0]))', 'c["any_tx"].append(int(p[1]))'),
    ("prevProposers list holds proposersClosed", 'c["prev_proposers"].append(int(p[1]))', 'c["prev_proposers"].append(int(p[2]))'),
    ("proposersClosed list holds proposersValidated", 'c["closed"].append(int(p[2]))', 'c["closed"].append(int(p[3]))'),
    ("proposersValidated list holds proposersClosed", 'c["validated"].append(int(p[3]))', 'c["validated"].append(int(p[2]))'),
    ("openTime list holds timeSincePrevClose", 'c["open_ms"].append(int(p[6]))', 'c["open_ms"].append(int(p[5]))'),
    ("timeSincePrevClose list holds prevRoundTime", 'c["since_ms"].append(int(p[5]))', 'c["since_ms"].append(int(p[4]))'),
    ("positions list holds the previous value", 'c["positions"].append(positions)', 'c["positions"].append(int(p[2]))'),
    ("sets already compared counted as new", 'sum(1 for (v,) in sets if v == "0")', 'sum(1 for (v,) in sets if v == "1")'),
    ("identical sets counted from the comparisons", 'self.dispute_same += len(seen.get("dispute_same", []))', 'self.dispute_same += len(seen.get("dispute_compare", []))'),
    ("disputes counted per clause, not summed", 'found = sum(int(v) for (v,) in seen.get("dispute_count", []))', 'found = len(seen.get("dispute_count", []))'),
    ("closes without disputes counted as with", "        if found:\n            self.dispute_ticks += 1\n", "        self.dispute_ticks += 1\n"),
    ("already-compared sets shown as a sum", "d.dispute_seen - d.dispute_new]", "d.dispute_seen + d.dispute_new]"),
    ("abandoned round not noticed", "        if self.pending is not None:\n            self.abandoned += 1\n", "        if self.pending is None:\n            self.abandoned += 1\n"),
    ("round keeps the network ledger id", '"closed_at": ns, "prev_ledger": seen["net_ledger"][0][1]', '"closed_at": ns, "prev_ledger": seen["net_ledger"][0][0]'),
    ("round column proposers_closed", '"proposers_closed": int(p[2]),', '"proposers_closed": int(p[3]),'),
    ("round column proposers_validated", '"proposers_validated": int(p[3]),', '"proposers_validated": int(p[2]),'),
    ("round column open_ms", '"open_ms": int(p[6]),', '"open_ms": int(p[5]),'),
    ("round column since_close_ms", '"since_close_ms": int(p[5]),', '"since_close_ms": int(p[6]),'),
    ("round column any_tx", '"any_tx": int(p[0]), "proposers_closed"', '"any_tx": int(p[1]), "proposers_closed"'),
    ("round column disputes_at_close", '"disputes_at_close": found, "ticks": 0', '"disputes_at_close": 0, "ticks": 0'),
    ("share of closes with transactions over all heartbeats", 'share(sum(c["any_tx"]), d.closes)', 'share(sum(c["any_tx"]), d.beats)'),
    ("closed and kept-open columns swapped", "d.why.get((key, True), 0), d.why.get((key, False), 0)]", "d.why.get((key, False), 0), d.why.get((key, True), 0)]"),
    # establish phase
    ("'no consensus' wins over the earlier outcomes", '("min_not_reached", "before ledgerMIN_CONSENSUS (first second)"),', '("no_consensus", "x"), ("min_not_reached", "before ledgerMIN_CONSENSUS (first second)"),'),
    ("waiting for close time counted as accepted", 'OUTCOMES = [("cutoff", "consensus reached, round accepted"),\n            ("tx_not_ct", "transactions agreed, close time not yet"),', 'OUTCOMES = [("have_consensus", "x"), ("cutoff", "consensus reached, round accepted"),\n            ("tx_not_ct", "transactions agreed, close time not yet"),'),
    ("pause results not counted", '            if k in seen:\n                self.pause.add(k)\n', "            pass\n"),
    ("last percentage of a not-reached tick", 'self.percent_not_reached.add(int(seen["percentage"][0][0]))', 'self.percent_not_reached.add(int(seen["percentage"][-1][0]))'),
    ("position changes not counted per hour", 'hour["position_change"] += changes', "pass"),
    ("position changes not counted per round", 'r["position_changes"] += changes', "pass"),
    ("no-close-time ticks counted from the wrong clause", 'r["no_close_time"] += 1 if "no_close_time" in seen else 0', 'r["no_close_time"] += 1 if "tx_not_ct" in seen else 0'),
    ("ticks of a round not counted", '            r["ticks"] += 1\n', "            pass\n"),
    ("waiting ticks not counted per round", '            if key in ("no_consensus", "tx_not_ct"):\n', '            if key in ("no_consensus",):\n'),
    ("no-consensus ticks not counted per hour", '            hour["no_consensus"] += 1\n', "            pass\n"),
    ("waiting ticks not counted per hour", '            hour["tx_not_ct"] += 1\n', "            pass\n"),
    ("every establish tick ends the round", '        if key != "cutoff":\n            return\n', '        if key == "min_not_reached":\n            return\n'),
    ("accepted rounds not counted per hour", '        hour["accepted"] += 1\n', "        pass\n"),
    ("round without a close not noticed", "            self.accept_without_close += 1\n", "            pass\n"),
    ("round column establish_ms", '"establish_ms": int(conv[1]) if conv else "",', '"establish_ms": int(conv[2]) if conv else "",'),
    ("round column converge_percent", '"converge_percent": int(conv[0]) if conv else "",', '"converge_percent": int(conv[1]) if conv else "",'),
    ("round column previous_round_ms", '"previous_round_ms": int(conv[2]) if conv else "",', '"previous_round_ms": int(conv[3]) if conv else "",'),
    ("round column proposers", '"proposers": int(chk[0]) if chk else "",', '"proposers": int(chk[1]) if chk else "",'),
    ("round column previous_proposers", '"previous_proposers": int(chk[1]) if chk else "",', '"previous_proposers": int(chk[0]) if chk else "",'),
    ("round column agree", '"agree": int(chk[2]) if chk else "",', '"agree": int(chk[3]) if chk else "",'),
    ("round column validated", '"validated": int(chk[3]) if chk else "",', '"validated": int(chk[2]) if chk else "",'),
    ("round column needed_weight", '"needed_weight": int(pro[1]) if pro else "",', '"needed_weight": int(pro[0]) if pro else "",'),
    ("round column participants", '"participants": int(seen["cutoff"][0][0]),', '"participants": int(chk[0]) if chk else 0,'),
    ("round percentage taken from a not-reached check", 'pct = [g for g in seen.get("percentage", []) if g[1] == "reached"]', 'pct = [g for g in seen.get("percentage", [])]'),
    ("stalled rounds not marked", '"stalled": 1 if ("stalled" in seen or "stalled_detected" in seen) else 0})', '"stalled": 0})'),
    ("establish length not kept per hour", '            hour["establish_ms"].append(int(conv[1]))\n', "            pass\n"),
    ("accepted round stays pending", "        self.rounds.append(r)\n        self.pending = None\n", "        self.rounds.append(r)\n"),
    ("round accepted twice", "        self.rounds.append(r)\n", "        self.rounds.append(r)\n        self.rounds.append(r)\n"),
    # tables
    ("hour table: 95th percentile as median", '"" if not e else rank(e, 50), "" if not e else max(e)])', '"" if not e else rank(e, 95), "" if not e else max(e)])'),
    ("hour table: shortest as longest", '"" if not e else rank(e, 50), "" if not e else max(e)])', '"" if not e else rank(e, 50), "" if not e else min(e)])'),
    ("hour table: closed and accepted swapped", 'x["closes"], x["accepted"],', 'x["accepted"], x["closes"],'),
    ("hour table: open and establish swapped", 'x["beats"], x["open"], x["establish"],', 'x["beats"], x["establish"], x["open"],'),
    ("hour table in reverse order", "for h in sorted(d.hours):", "for h in sorted(d.hours, reverse=True):"),
    ("outcome shares over all heartbeats", "est = sum(d.outcome.values())", "est = d.beats"),
    ("a proposer agreeing counted as not agreeing", 'r["agree"] != "" and r["agree"] < r["proposers"])', 'r["agree"] != "" and r["agree"] <= r["proposers"])'),
    ("equal proposers counted as fewer", 'r["proposers"] != "" and r["proposers"] < r["previous_proposers"])', 'r["proposers"] != "" and r["proposers"] <= r["previous_proposers"])'),
    ("establish seconds cut instead of rounded", 't.add((v + 500) // 1000 if key == "establish_ms" else v)', 't.add(v // 1000 if key == "establish_ms" else v)'),
    ("stalled rounds counted from all rounds", 'sum(1 for r in R if r["stalled"])', "len(R)"),
    ("rounds with a position change count zero changes", 'sum(1 for r in R if r["position_changes"] not in ("", 0))', 'sum(1 for r in R if r["position_changes"] not in ("",))'),
    ("pending round not shown", "1 if d.pending is not None else 0]", "0]"),
    ("unknown list capped at 19", "key=lambda kv: (-kv[1], kv[0]))[:20]", "key=lambda kv: (-kv[1], kv[0]))[:19]"),
    ("unknown list rarest first", "key=lambda kv: (-kv[1], kv[0]))[:20]", "key=lambda kv: (kv[1], kv[0]))[:20]"),
    ("bars kept in unknown text", 'k.replace("|", "/")', "k"),
    ("clause table sorted by name", "order = [n for n, _ in CLAUSES]", "order = sorted(n for n, _ in CLAUSES)"),
    ("clause table: lines and times swapped", 'd.clauses.get(n, 0), d.clause_lines.get(n, 0)] for n in order', 'd.clause_lines.get(n, 0), d.clauses.get(n, 0)] for n in order'),
    ("note left out of the report", "    if note:\n", "    if not note:\n"),
    ("csv times left as numbers", '                v = "" if v is None else iso(v)\n', '                v = "" if v is None else v\n'),
    # reading the file and the command line
    ("hash of the text instead of the file", "sha.update(chunk)", "sha.update(chunk[:1])"),
    ("gzip never unpacked", "    if gz:\n        src = gzip.GzipFile(fileobj=src)\n", ""),
    ("gzip recognised by another ending", 'a.log.endswith(".gz")', 'a.log.endswith(".gzip")'),
    ("unreadable input exits 1", '        print("hbdecode: %s" % e, file=sys.stderr)\n        return 2\n', '        print("hbdecode: %s" % e, file=sys.stderr)\n        return 1\n'),
    ("--name ignored", "report(d, a.name or a.log, sha, note)", "report(d, a.log, sha, note)"),
    ("--note-file ignored", 'note = open(a.note_file, encoding="utf-8").read() if a.note_file else ""', 'note = ""'),
    ("rounds and hours files swapped", "((a.rounds, rounds_csv), (a.hours, hours_csv))", "((a.rounds, hours_csv), (a.hours, rounds_csv))"),
    ("report always printed", "    if a.report:\n", "    if not a.report:\n"),
]


def clause_mutants():
    """One change per clause of the catalogue: its pattern can no longer match."""
    return [("clause `%s` never matches" % name, '    ("%s", r"' % name, '    ("%s", r"\\x00' % name)
            for name, _ in hbdecode.CLAUSES]


class Collector(io.StringIO):
    """Keeps the first failing check of a self-test run."""
    first = ""

    def write(self, text):
        if text.startswith("FAIL") and not self.first:
            self.first = text[6:].split(":")[0]
        return len(text)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with open(os.path.join(HERE, "hbdecode.py")) as fh:
        source = fh.read()
    todo = MUTANTS + clause_mutants()
    tmp = tempfile.mkdtemp(prefix="hbdecode-mutants.")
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
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    _, failed = selftest.run(mod, col)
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
