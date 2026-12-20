#!/usr/bin/env python3
"""Server-state reference and state_accounting checker for a postfiatd validator.

  statecheck.py check FILE|- [--role validator|node] [--log LOGFILE] [--json OUT]
  statecheck.py extract FILE|-          print only the fields the checker reads
  statecheck.py reference               print REFERENCE.md from states.json
  statecheck.py refs --source-dir DIR   compare the cited source lines with a checkout

FILE is a saved server_info reply (the whole reply, its "result", or the "info"
object). Reads only; Python 3 standard library only.
Exit codes of check: 0 OK, 1 WARN, 2 FAIL, 3 UNKNOWN, 4 usage or unreadable input,
70 internal error.
"""
import argparse
import calendar
import json
import os
import re
import sys
import time
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "states.json")
MODES = ["disconnected", "connected", "syncing", "tracking", "full"]
FULL_LABELS = ["proposing", "validating", "full"]
KEEP = ["build_version", "server_state", "server_state_duration_us",
        "initial_sync_duration_us", "uptime", "time", "state_accounting"]
ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 1, "WARN": 2, "FAIL": 3}
EXIT = {"OK": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}
US_PER_DAY = 86400 * 10 ** 6
MODE_LINE = re.compile(r"^(\d{4}-[A-Z][a-z]{2}-\d{2} \d{2}:\d{2}:\d{2})\S* UTC "
                       r"LedgerConsensus:NFO Consensus mode change "
                       r"before=(\w+), after=(\w+)\s*$")
STAMP = re.compile(r"^(\d{4}-[A-Z][a-z]{2}-\d{2} \d{2}:\d{2}:\d{2})")


def load_data():
    with open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


def whole(value):
    """A whole number >= 0 given as an int or as text of digits; else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and re.fullmatch(r"\d+", value):
        return int(value)
    return None


def find_info(doc):
    if not isinstance(doc, dict):
        return None
    if isinstance(doc.get("result"), dict):
        doc = doc["result"]
    if isinstance(doc.get("info"), dict):
        return doc["info"]
    if "state_accounting" in doc or "server_state" in doc:
        return doc
    return None


def stamp_to_epoch(text):
    m = STAMP.match(text or "")
    if not m:
        return None
    try:
        return calendar.timegm(time.strptime(m.group(1), "%Y-%b-%d %H:%M:%S"))
    except ValueError:
        return None


def secs(us):
    return float(Fraction(us, 10 ** 6))


def human(seconds):
    if seconds < 120:
        return "%.6g s" % seconds
    if seconds < 7200:
        return "%.1f min" % (seconds / 60)
    if seconds < 172800:
        return "%.1f h" % (seconds / 3600)
    return "%.1f days" % (seconds / 86400)


def per_day_grade(count, total_us, lim):
    days = max(Fraction(total_us, US_PER_DAY), Fraction(1))
    rate = Fraction(count) / days
    if rate <= Fraction(lim["per_day_ok"]):
        grade = "OK"
    elif rate <= Fraction(lim["per_day_warn"]):
        grade = "WARN"
    else:
        grade = "FAIL"
    return grade, rate


def scan_log(path):
    out = {"mode_lines": 0, "exits": 0, "exits_to": {}, "entries": 0,
           "first_stamp": None, "last_stamp": None, "last_exit_stamp": None,
           "lines": 0}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            out["lines"] += 1
            st = STAMP.match(line)
            if st:
                if out["first_stamp"] is None:
                    out["first_stamp"] = st.group(1)
                out["last_stamp"] = st.group(1)
            m = MODE_LINE.match(line)
            if not m:
                continue
            out["mode_lines"] += 1
            before, after = m.group(2), m.group(3)
            if before == "proposing" and after != "proposing":
                out["exits"] += 1
                out["exits_to"][after] = out["exits_to"].get(after, 0) + 1
                out["last_exit_stamp"] = m.group(1)
            elif before != "proposing" and after == "proposing":
                out["entries"] += 1
    return out


def evaluate(info, role, lim, log=None):
    """Return (figures, rules) where rules is a list of [id, grade, detail]."""
    fig = {}
    rules = []
    acct = info.get("state_accounting") if isinstance(info, dict) else None
    problems = []
    dur, trans = {}, {}
    if not isinstance(acct, dict):
        problems.append("state_accounting is missing")
    else:
        for mode in MODES:
            entry = acct.get(mode)
            if not isinstance(entry, dict):
                problems.append("no entry for %s" % mode)
                continue
            d, t = whole(entry.get("duration_us")), whole(entry.get("transitions"))
            if d is None:
                problems.append("%s.duration_us is not a whole number" % mode)
            if t is None:
                problems.append("%s.transitions is not a whole number" % mode)
            dur[mode], trans[mode] = d, t
    state = info.get("server_state") if isinstance(info, dict) else None
    fig["server_state"] = state
    fig["build_version"] = info.get("build_version") if isinstance(info, dict) else None
    fig["role"] = role
    if problems:
        rules.append(["accounting_complete", "UNKNOWN", "; ".join(problems)])
        for rid in ("current_state", "initial_sync", "full_exits", "full_share",
                    "disconnects", "figures_consistent"):
            rules.append([rid, "UNKNOWN", "state_accounting could not be read"])
        if log is not None:
            rules.append(log_rule(log, role, lim, info, fig))
        return fig, rules
    rules.append(["accounting_complete", "OK", "5 modes, 10 figures"])

    total = sum(dur.values())
    fig["total_s"] = secs(total)
    fig["duration_s"] = {m: secs(dur[m]) for m in MODES}
    fig["transitions"] = dict(trans)
    fig["share_pct"] = {m: (round(float(Fraction(dur[m] * 100, total)), 4) if total else None)
                        for m in MODES}
    if state in FULL_LABELS:
        mode = "full"
    elif state in MODES:
        mode = state
    else:
        mode = None
    fig["mode"] = mode
    stretch = whole(info.get("server_state_duration_us"))
    fig["current_stretch_s"] = None if stretch is None else secs(stretch)
    isync = whole(info.get("initial_sync_duration_us"))
    fig["initial_sync_s"] = None if isync is None else secs(isync)
    uptime = info.get("uptime")
    uptime = uptime if isinstance(uptime, int) and not isinstance(uptime, bool) else None
    fig["uptime_s"] = uptime

    # current_state
    if mode is None:
        rules.append(["current_state", "UNKNOWN", "server_state is %r" % (state,)])
    elif mode == "full":
        good = ["proposing"] if role == "validator" else FULL_LABELS
        if state in good:
            rules.append(["current_state", "OK", state])
        else:
            rules.append(["current_state", "WARN", "%s on a validator (not proposing)" % state])
    elif stretch is None:
        rules.append(["current_state", "WARN", "%s; server_state_duration_us not readable" % state])
    elif stretch > lim["not_full_fail_s"] * 10 ** 6:
        rules.append(["current_state", "FAIL", "%s for %s (limit %d s)"
                      % (state, human(secs(stretch)), lim["not_full_fail_s"])])
    else:
        rules.append(["current_state", "WARN", "%s for %s" % (state, human(secs(stretch)))])

    # initial_sync
    if isync is not None:
        if isync <= lim["initial_sync_ok_s"] * 10 ** 6:
            rules.append(["initial_sync", "OK", "first full after %s" % human(secs(isync))])
        else:
            rules.append(["initial_sync", "WARN", "first full after %s (over %d s)"
                          % (human(secs(isync)), lim["initial_sync_ok_s"])])
    else:
        if total > lim["never_full_fail_s"] * 10 ** 6:
            rules.append(["initial_sync", "FAIL", "not full yet after %s (limit %d s)"
                          % (human(secs(total)), lim["never_full_fail_s"])])
        else:
            rules.append(["initial_sync", "WARN", "not full yet after %s" % human(secs(total))])

    # full_exits
    if mode is None:
        fig["full_exits"] = None
        rules.append(["full_exits", "UNKNOWN", "needs a known server_state"])
    else:
        exits = trans["full"] - (1 if mode == "full" else 0)
        fig["full_exits"] = exits
        if exits < 0:
            rules.append(["full_exits", "UNKNOWN", "the mode is full but full.transitions is 0"])
        else:
            grade, rate = per_day_grade(exits, total, lim)
            fig["full_exits_per_day"] = round(float(rate), 6)
            rules.append(["full_exits", grade, "%d exits, %.6g per day" % (exits, float(rate))])

    # full_share
    if isync is None or total <= isync:
        fig["full_share_after_sync_pct"] = None
        rules.append(["full_share", "UNKNOWN", "the node has not reached full yet"])
    else:
        # The node rounds every stretch down to a whole microsecond, so the time
        # before the first full can add up to a few microseconds less than
        # initial_sync_duration_us. Never report more than 100 % or a negative time.
        share = min(Fraction(dur["full"] * 100, total - isync), Fraction(100))
        fig["full_share_after_sync_pct"] = round(float(share), 6)
        fig["outside_full_after_sync_s"] = secs(max(total - isync - dur["full"], 0))
        if share >= Fraction(lim["full_share_ok_pct"]):
            grade = "OK"
        elif share >= Fraction(lim["full_share_warn_pct"]):
            grade = "WARN"
        else:
            grade = "FAIL"
        rules.append(["full_share", grade, "%.6f %% of the time since the first full; %s outside full"
                      % (float(share), human(fig["outside_full_after_sync_s"]))])

    # disconnects
    drops = trans["disconnected"] - 1
    fig["disconnects_after_start"] = drops
    if drops < 0:
        rules.append(["disconnects", "UNKNOWN", "disconnected.transitions is 0; it starts at 1"])
    else:
        grade, rate = per_day_grade(drops, total, lim)
        fig["disconnects_per_day"] = round(float(rate), 6)
        rules.append(["disconnects", grade, "%d after the start, %.6g per day" % (drops, float(rate))])

    # figures_consistent
    bad = []
    if uptime is not None:
        if abs(Fraction(total, 10 ** 6) - uptime) > lim["uptime_tolerance_s"]:
            bad.append("durations add up to %.3f s but uptime is %d s" % (secs(total), uptime))
    if mode is not None and stretch is not None and stretch > dur[mode]:
        bad.append("current stretch is longer than the total for %s" % mode)
    if mode is not None and trans[mode] < 1:
        bad.append("the mode is %s but its transition count is 0" % mode)
    if trans["disconnected"] < 1:
        bad.append("disconnected.transitions is 0")
    if isync is not None and (trans["full"] < 1 or isync > total):
        bad.append("initial_sync_duration_us does not fit the full counters")
    if isync is None and trans["full"] > 0:
        bad.append("full was entered but initial_sync_duration_us is absent")
    note = "" if uptime is not None else " (uptime not given, sum not compared)"
    if bad:
        rules.append(["figures_consistent", "WARN", "; ".join(bad)])
    else:
        rules.append(["figures_consistent", "OK", "durations add up to %.3f s%s"
                      % (secs(total), note if uptime is None else ", uptime %d s" % uptime)])
    if log is not None:
        rules.append(log_rule(log, role, lim, info, fig))
    return fig, rules


def log_rule(log, role, lim, info, fig):
    fig["log"] = dict(log)
    now = stamp_to_epoch(info.get("time") if isinstance(info, dict) else None)
    first, last = stamp_to_epoch(log["first_stamp"]), stamp_to_epoch(log["last_stamp"])
    fig["log"]["span_s"] = (last - first) if first is not None and last is not None else None
    exit_at = stamp_to_epoch(log["last_exit_stamp"])
    fig["log"]["since_last_exit_s"] = (now - exit_at) if now is not None and exit_at is not None else None
    if role != "validator":
        return ["proposing_exits_in_log", "N/A", "not graded with --role node"]
    if log["mode_lines"] == 0:
        return ["proposing_exits_in_log", "UNKNOWN", "no consensus mode lines in %d lines" % log["lines"]]
    detail = "%d exits from proposing in %d rounds" % (log["exits"], log["mode_lines"])
    if log["exits"] == 0:
        return ["proposing_exits_in_log", "OK", detail]
    detail += ", last at %s UTC" % log["last_exit_stamp"]
    if log["exits"] > lim["log_exits_fail_over"]:
        return ["proposing_exits_in_log", "FAIL", detail]
    return ["proposing_exits_in_log", "WARN", detail]


def overall(rules):
    worst = "OK"
    for _, grade, _ in rules:
        if ORDER[grade] > ORDER[worst]:
            worst = grade
    return worst


def last_left_proposing(fig):
    """One plain sentence for the question 'when did the node last leave proposing'."""
    parts = []
    if fig.get("mode") == "full" and fig.get("current_stretch_s") is not None:
        parts.append("in full without a break for %s" % human(fig["current_stretch_s"]))
    elif fig.get("mode"):
        parts.append("not in full now, so not proposing")
    log = fig.get("log")
    if log is None:
        parts.append("exits from the proposer role inside full are not in state_accounting (use --log)")
    elif log["mode_lines"] == 0:
        parts.append("the log has no consensus mode lines")
    elif log["exits"] == 0:
        span = log.get("span_s")
        parts.append("no exit from the proposer role in the log (%d rounds%s)"
                     % (log["mode_lines"], "" if span is None else ", %s" % human(span)))
    else:
        since = log.get("since_last_exit_s")
        parts.append("last exit from the proposer role at %s UTC%s"
                     % (log["last_exit_stamp"],
                        "" if since is None else ", %s before the server_info time" % human(since)))
    return "; ".join(parts)


def cmd_check(args):
    lim = load_data()["limits"]
    try:
        raw = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    except OSError as exc:
        print("cannot read input: %s" % exc.strerror, file=sys.stderr)
        return 4
    try:
        doc = json.loads(raw)
    except ValueError:
        print("input is not JSON", file=sys.stderr)
        return 4
    log = None
    if args.log:
        try:
            log = scan_log(args.log)
        except OSError as exc:
            print("cannot read log: %s" % exc.strerror, file=sys.stderr)
            return 4
    info = find_info(doc)
    if info is None:
        fig, rules = {"server_state": None, "role": args.role}, [
            ["accounting_complete", "UNKNOWN", "no server_info object in the input"]]
    else:
        fig, rules = evaluate(info, args.role, lim, log)
    verdict = overall(rules)
    out = []
    out.append("statecheck: build=%s server_state=%s role=%s" % (
        fig.get("build_version"), fig.get("server_state"), args.role))
    if "total_s" in fig:
        out.append("accounted time %.6f s (%s); uptime %s s" % (
            fig["total_s"], human(fig["total_s"]), fig["uptime_s"]))
        out.append("%-13s %11s %22s %10s" % ("mode", "transitions", "duration_s", "share_%"))
        for mode in MODES:
            out.append("%-13s %11d %22.6f %10.4f" % (
                mode, fig["transitions"][mode], fig["duration_s"][mode],
                fig["share_pct"][mode] if fig["share_pct"][mode] is not None else float("nan")))
        out.append("first full after: %s" % (
            "not reached" if fig["initial_sync_s"] is None else "%.6f s" % fig["initial_sync_s"]))
        out.append("current stretch: %s" % (
            "unknown" if fig["current_stretch_s"] is None else "%.6f s in %s" % (
                fig["current_stretch_s"], fig["mode"])))
        out.append("exits from full: %s; disconnects after start: %s" % (
            fig.get("full_exits"), fig.get("disconnects_after_start")))
        out.append("last left proposing: %s" % last_left_proposing(fig))
    if fig.get("log"):
        lg = fig["log"]
        out.append("log: %d lines, %d consensus mode lines, %d exits from proposing %s, %d returns" % (
            lg["lines"], lg["mode_lines"], lg["exits"],
            json.dumps(lg["exits_to"], sort_keys=True), lg["entries"]))
    for rid, grade, detail in rules:
        out.append("[%-7s] %-24s %s" % (grade, rid, detail))
    out.append("OVERALL: %s" % verdict)
    print("\n".join(out))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"overall": verdict, "figures": fig,
                       "rules": [{"id": r, "grade": g, "detail": d} for r, g, d in rules],
                       "limits": lim}, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return EXIT[verdict]


def cmd_extract(args):
    try:
        raw = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
        info = find_info(json.loads(raw))
    except (OSError, ValueError):
        print("cannot read a JSON server_info reply", file=sys.stderr)
        return 4
    if info is None:
        print("no server_info object in the input", file=sys.stderr)
        return 4
    json.dump({"info": {k: info[k] for k in KEEP if k in info}}, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


def link(data, ref_id):
    ref = data["refs"][ref_id]
    return "[%s#L%d](https://github.com/%s/blob/%s/%s#L%d)" % (
        os.path.basename(ref["file"]), ref["line"], data["source"]["repo"],
        data["source"]["commit"], ref["file"], ref["line"])


def links(data, ref_ids):
    return ", ".join(link(data, r) for r in ref_ids) if ref_ids else ""


def build_reference(data):
    lim = data["limits"]
    src = data["source"]
    o = []
    o.append("# %s" % data["title"])
    o.append("")
    o.append("Generated from [`states.json`](states.json) by `statecheck.py reference`. Do not edit by hand.")
    o.append("Source links point at `%s` tag `%s` (commit `%s`)." % (src["repo"], src["tag"], src["commit"][:12]))
    o.append("")
    o.append("## 1. The short version")
    o.append("")
    o.append("`server_info` reports one `server_state`. The node has five modes, from worst to best:")
    o.append("`" + "` → `".join(MODES) + "`. A validator that is in `full` and takes part in")
    o.append("consensus shows `proposing` instead. `state_accounting` counts, since the process")
    o.append("started, how often the node entered each of the five modes and how long it stayed.")
    o.append("")
    o.append("| State | Kind | In one line |")
    o.append("| --- | --- | --- |")
    for st in data["states"]:
        o.append("| `%s` | %s | %s |" % (st["name"], "counted mode" if st["kind"] == "mode" else "label on `full`", st["short"]))
    o.append("")
    o.append("## 2. Each state")
    for st in data["states"]:
        o.append("")
        o.append("### `%s`" % st["name"])
        o.append("")
        o.append("- **Meaning.** %s" % st["meaning"])
        o.append("- **Entered.** %s" % st["entered_when"])
        o.append("- **For the operator.** %s" % st["operator"])
        o.append("- **Source.** %s" % links(data, st["refs"]))
    o.append("")
    o.append("## 3. After a start")
    o.append("")
    o.append("A healthy node walks up the list once: disconnected, connected, syncing, tracking, full,")
    o.append("and a validator then shows proposing. Example: %s" % data["example"]["note"])
    o.append("")
    o.append("| Mode | Times entered | Time spent |")
    o.append("| --- | --- | --- |")
    for row in data["example"]["rows"]:
        o.append("| `%s` | %s | %s |" % tuple(row))
    o.append("")
    o.append("## 4. Changes of state")
    o.append("")
    o.append("| From | To | Normal after a start? | Cause | Source |")
    o.append("| --- | --- | --- | --- | --- |")
    for tr in data["transitions"]:
        o.append("| %s | %s | %s | %s | %s |" % (
            tr["from"], tr["to"], "yes" if tr["normal"] else "no, look into it", tr["cause"], links(data, tr["refs"])))
    o.append("")
    o.append("## 5. The fields")
    o.append("")
    o.append("| Field of `server_info` | Meaning | Source |")
    o.append("| --- | --- | --- |")
    for fl in data["fields"]:
        o.append("| `%s` | %s | %s |" % (fl["field"], fl["meaning"], links(data, fl["refs"])))
    o.append("")
    for note in data["accounting_notes"]:
        o.append("- %s (%s)" % (note["text"], links(data, note["refs"])))
    o.append("")
    o.append("## 6. What `statecheck.py check` grades")
    o.append("")
    o.append("The limits are this reference's choices, not values from the node. They are in")
    o.append("`states.json` under `limits`.")
    o.append("")
    o.append("| Rule | What | OK | WARN | FAIL | UNKNOWN | Why |")
    o.append("| --- | --- | --- | --- | --- | --- | --- |")
    for rule in data["rules"]:
        cells = [rule[k].format(**lim) if rule[k] else "never" for k in ("ok", "warn", "fail", "unknown")]
        o.append("| `%s` | %s | %s | %s | %s | %s | %s |" % (
            rule["id"], rule["what"], cells[0], cells[1], cells[2], cells[3], rule["why"]))
    o.append("")
    o.append("The overall result is the worst grade: FAIL, then WARN, then UNKNOWN, then OK.")
    o.append("")
    o.append("## 7. What the figures cannot tell")
    o.append("")
    o.append("- When a change of mode happened. The counters give how often and how long in total; the")
    o.append("  time of each change is in the log (`STATE->`).")
    o.append("- Anything from before the last restart.")
    o.append("- Whether the validations the node signed agreed with the network. Use an agreement report for that.")
    o.append("")
    return "\n".join(o)


def cmd_reference(_args):
    sys.stdout.write(build_reference(load_data()))
    return 0


def cmd_refs(args):
    data = load_data()
    bad = 0
    for rid in sorted(data["refs"]):
        ref = data["refs"][rid]
        path = os.path.join(args.source_dir, ref["file"])
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
            got = lines[ref["line"] - 1].strip() if 0 < ref["line"] <= len(lines) else None
        except OSError:
            got = None
        ok = got is not None and got == ref["expect"]
        bad += 0 if ok else 1
        print("%-8s %-24s %s:%d" % ("MATCH" if ok else "MISMATCH", rid, ref["file"], ref["line"]))
        if not ok:
            print("         expected: %s\n         found:    %s" % (ref["expect"], got))
    used = set()
    for group in ("states", "transitions", "fields", "accounting_notes"):
        for item in data[group]:
            used.update(item["refs"])
    unused = sorted(set(data["refs"]) - used)
    missing = sorted(used - set(data["refs"]))
    print("refs=%d mismatches=%d unused=%d undefined=%d" % (len(data["refs"]), bad, len(unused), len(missing)))
    for name in unused:
        print("unused: %s" % name)
    for name in missing:
        print("undefined: %s" % name)
    return 0 if not bad and not unused and not missing else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    pc = sub.add_parser("check")
    pc.add_argument("file")
    pc.add_argument("--role", choices=["validator", "node"], default="validator")
    pc.add_argument("--log")
    pc.add_argument("--json")
    pe = sub.add_parser("extract")
    pe.add_argument("file")
    sub.add_parser("reference")
    pr = sub.add_parser("refs")
    pr.add_argument("--source-dir", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 4 if exc.code else 0
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return 4
    return {"check": cmd_check, "extract": cmd_extract,
            "reference": cmd_reference, "refs": cmd_refs}[args.cmd](args)


if __name__ == "__main__":
    try:
        code = main()
    except BrokenPipeError:
        code = 0
    except Exception as exc:  # an internal error must not look like a grade
        print("internal error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        code = 70
    sys.exit(code)
