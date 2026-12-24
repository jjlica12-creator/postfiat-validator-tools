#!/usr/bin/env python3
"""exclfetch.py - read the exclusion-list fetcher lines of a postfiatd debug.log.

    python3 exclfetch.py debug.log --report REPORT.md --csv fetches.csv

A postfiatd node fetches a signed exclusion list from each configured source
every `validator_exclusions_interval` seconds (default 300) and writes the
result under the log partition `ValidatorExclusionManager`.  This tool reads a
log once (plain text, `-` for standard input), groups those lines into fetch
cycles and reports attempts, successes and failures by message, the gaps
between cycles, missed intervals, the sources seen and every line of the
partition it does not recognise.  Python 3 standard library only; it reads
one file and writes the two outputs, nothing else.  See NOTE.md for what each
message means, with references to the postfiatd source at tag v1.0.9.
"""
import argparse
import calendar
import csv
import hashlib
import re
import sys
import time

PARTITION = "ValidatorExclusionManager"
DEFAULT_INTERVAL = 300  # Config.h line 219 at v1.0.9

MONTHS = {m: i + 1 for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
RE_STAMP = re.compile(
    r"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?$")
RE_LINE = re.compile(
    r"^(\d{4}-[A-Z][a-z]{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{1,9}) UTC "
    r"([A-Za-z]+):([A-Z]{3}) (.*)$")

F = "RemoteExclusionListFetcher: "
V = "ValidatorExclusionManager: "
URL = r"(\S+)"

# (id, level, kind, pattern).  kind: ok / fail = result for one source;
# end_ok / end_partial / end_initial = the line that closes a fetch cycle;
# detail = reason line written before a "Failed to parse or verify" line;
# change = the combined list changed; life = start/stop; info = everything else.
CATALOGUE = [
    ("fetch_ok", "NFO", "ok", F + "Successfully fetched and verified from " + URL),
    ("fetch_error", "WRN", "fail", F + "Error fetching from " + URL + ": .*"),
    ("bad_http_status", "WRN", "fail", F + "Bad HTTP status from " + URL + r": \d+"),
    ("read_error", "WRN", "fail", F + "Error reading from " + URL + ": .*"),
    ("parse_or_verify_failed", "ERR", "fail", F + "Failed to parse or verify from " + URL),
    ("start_exception", "ERR", "fail", F + "Exception starting fetch from " + URL + ": .*"),
    ("all_sources_ok", "NFO", "end_ok", F + "All sources accessible, updating exclusions"),
    ("partial_sources", "WRN", "end_partial",
     F + r"Only (\d+)/(\d+) sources accessible, keeping existing exclusions"),
    ("initial_fetch_failed", "ERR", "end_initial",
     F + r"Initial fetch failed - not all sources accessible\. "
         r"No remote exclusions will be used\."),
    ("json_parse_failed", "ERR", "detail", F + "Failed to parse JSON"),
    ("invalid_issuer", "ERR", "detail", F + "Invalid issuer address"),
    ("parse_exception", "ERR", "detail", F + "Parse error: .*"),
    ("pubkey_mismatch", "ERR", "detail", F + "Public key mismatch"),
    ("pubkey_format", "ERR", "detail", F + "Invalid public key format"),
    ("unsupported_algorithm", "ERR", "detail", F + "Unsupported algorithm: .*"),
    ("signature_exception", "ERR", "detail", F + "Signature verification error: .*"),
    ("ed25519_size", "ERR", "detail", F + "Invalid Ed25519 signature size"),
    ("ed25519_exception", "ERR", "detail", F + "Ed25519 verification error: .*"),
    ("secp256k1_decode", "ERR", "detail", F + "Failed to decode secp256k1 signature"),
    ("secp256k1_exception", "ERR", "detail", F + "Secp256k1 verification error: .*"),
    ("skipped_address", "WRN", "detail", F + "Skipping invalid address in exclusions"),
    ("list_changed", "NFO", "change",
     F + r"Combined exclusions CHANGED, (\d+) total addresses from (\d+) verified sources"),
    ("changed_not_marked", "WRN", "change",
     F + "Exclusions changed but not all sources accessible, not marking as modified"),
    ("fetcher_initialized", "NFO", "info", F + r"Initialized with (\d+) remote sources"),
    ("fetcher_no_sources", "NFO", "info", F + "No remote sources configured"),
    ("fetcher_started", "NFO", "life", F + r"Started with interval (\d+) seconds"),
    ("fetcher_stopped", "NFO", "life", F + "Stopped"),
    ("dbg_already_fetching", "DBG", "info", F + "Already fetching"),
    ("dbg_fetching_all", "DBG", "info", F + "Fetching from all sources"),
    ("dbg_starting_request", "DBG", "info", F + "Starting request for " + URL),
    ("dbg_all_complete", "DBG", "info", F + "All fetches complete"),
    ("dbg_list_unchanged", "DBG", "info",
     F + r"Combined exclusions unchanged, (\d+) total addresses from (\d+) verified sources"),
    ("mgr_constructed", "NFO", "info",
     V + r"Initialized with (\d+) configured exclusions and (\d+) remote sources"),
    ("mgr_feature_off", "NFO", "info", V + "PF_AccountExclusion feature not enabled"),
    ("mgr_account", "NFO", "info", V + r"Using (master key|signing key) to derive account: \S+"),
    ("mgr_initialized", "NFO", "info",
     V + r"Initialized with current exclusions: (\d+), configured: (\d+)"),
    ("mgr_fetcher_not_ready", "NFO", "info",
     V + "Remote fetcher not ready yet, no exclusion changes will be made"),
    ("mgr_sources_blocked", "WRN", "info",
     V + "Not all remote sources accessible, no exclusion changes will be made"),
    ("mgr_list_modified", "NFO", "info",
     V + "Remote exclusion list modified, updating pending changes"),
    ("mgr_pending", "NFO", "info", V + r"(\d+) pending changes queued"),
    ("mgr_reasons", "NFO", "info", V + r"Updated ExclusionManager with (\d+) exclusion reasons"),
    ("mgr_providing", "NFO", "info",
     V + r"Providing (add|remove) for \S+ at ledger (\d+), (\d+) changes remaining"),
    ("mgr_no_account", "WRN", "info", V + "No validator account set, cannot read from ledger"),
    ("mgr_no_ledger", "WRN", "info", V + "No closed ledger available"),
    ("dbg_mgr_not_ready", "DBG", "info", V + "Remote fetcher not ready, no changes allowed"),
    ("dbg_mgr_blocked", "DBG", "info", V + "Remote sources not accessible, no changes allowed"),
    ("dbg_mgr_added", "DBG", "info", V + r"Added (\d+) remote exclusions"),
    ("dbg_mgr_queued_add", "DBG", "info", V + r"Queued add for \S+"),
    ("dbg_mgr_queued_remove", "DBG", "info", V + r"Queued remove for \S+"),
    ("dbg_mgr_no_account_root", "DBG", "info", V + "Validator account not found in ledger"),
    ("dbg_mgr_read", "DBG", "info", V + r"Read (\d+) exclusions from ledger"),
    ("trc_mgr_not_initialized", "TRC", "info", V + "Not initialized yet"),
    ("trc_mgr_rate_limited", "TRC", "info", V + r"Rate limited, next change at ledger (\d+)"),
    ("trc_mgr_no_pending", "TRC", "info", V + "No pending changes"),
]
COMPILED = [(i, lvl, kind, re.compile("^" + pat + "$")) for i, lvl, kind, pat in CATALOGUE]
FAIL_IDS = [i for i, _, kind, _ in CATALOGUE if kind == "fail"]
DETAIL_IDS = [i for i, _, kind, _ in CATALOGUE if kind == "detail"]


def parse_stamp(text):
    """'2026-Dec-23 06:04:39.689748272' -> nanoseconds since 1970, or None."""
    m = RE_STAMP.match(text)
    if not m:
        return None
    mon = MONTHS.get(m.group(2))
    if mon is None:
        return None
    day, hh, mm, ss = (int(m.group(k)) for k in (3, 4, 5, 6))
    if not (1 <= day <= 31 and hh <= 23 and mm <= 59 and ss <= 59):
        return None
    secs = calendar.timegm((int(m.group(1)), mon, day, hh, mm, ss, 0, 0, 0))
    return secs * 1000000000 + int((m.group(7) or "0").ljust(9, "0"))


def show_stamp(ns):
    """nanoseconds -> '2026-12-23T06:04:39.689Z' (milliseconds, cut not rounded)."""
    if ns is None:
        return ""
    t = time.gmtime(ns // 1000000000)
    return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (
        t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec,
        (ns % 1000000000) // 1000000)


def to_ms(ns):
    """a span in nanoseconds -> whole milliseconds, halves up."""
    return (ns + 500000) // 1000000


def median_ms(values):
    """median of whole numbers, halves up when the count is even."""
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2] + 1) // 2


def classify(level, msg):
    """-> (id, kind, match, level_as_in_source) or None."""
    for ident, lvl, kind, rx in COMPILED:
        m = rx.match(msg)
        if m:
            return ident, kind, m, lvl == level
    return None


def new_cycle():
    return {"last": None, "results": {}, "order": [],
            "fails": [], "details": [], "changed": "", "outcome": None}


def scan(lines, interval=None, log_start=None, log_end=None):
    """One pass over the lines.  Returns the result dictionary."""
    st = {"total_lines": 0, "unparsed_lines": 0, "other_partition": 0,
          "partition_lines": 0, "recognised": 0, "unrecognised": 0,
          "level_mismatch": 0}
    counts = {i: 0 for i, _, _, _ in CATALOGUE}
    levels = {}
    sources = {}
    cycles = []
    unknown = []
    mismatches = []
    intervals_seen = []
    first_ns = last_ns = pending_ns = None
    cur = None
    pending = []  # reason lines waiting for the result line they belong to

    def close(outcome):
        nonlocal cur
        cur["outcome"] = outcome
        cycles.append(cur)
        cur = None

    for raw in lines:
        st["total_lines"] += 1
        line = raw.rstrip("\r\n")
        m = RE_LINE.match(line)
        ns = parse_stamp(m.group(1)) if m else None
        if ns is None:
            st["unparsed_lines"] += 1
            continue
        if first_ns is None:
            first_ns = ns
        last_ns = ns
        if m.group(2) != PARTITION:
            st["other_partition"] += 1
            continue
        st["partition_lines"] += 1
        level, msg = m.group(3), m.group(4)
        levels[level] = levels.get(level, 0) + 1
        hit = classify(level, msg)
        if hit is None:
            st["unrecognised"] += 1
            unknown.append((st["total_lines"], line))
            continue
        ident, kind, mm, level_ok = hit
        st["recognised"] += 1
        counts[ident] += 1
        if not level_ok:
            st["level_mismatch"] += 1
            mismatches.append((st["total_lines"], ident, level))
        if kind == "life":
            if pending and cur is None:
                cur = new_cycle()
                cur["last"] = pending_ns
            if cur is not None:
                cur["details"] += pending
                pending = []
                close("no_summary")
            if ident == "fetcher_started":
                intervals_seen.append(int(mm.group(1)))
            continue
        if kind == "info":
            continue
        if kind in ("ok", "fail"):
            url = mm.group(1)
            src = sources.setdefault(url, {"ok": 0, "fail": 0})
            if cur is not None and url in cur["results"]:
                close("no_summary")
            if cur is None:
                cur = new_cycle()
            cur["last"] = ns
            cur["details"] += pending
            pending = []
            cur["results"][url] = kind
            cur["order"].append(url)
            src[kind] += 1
            if kind == "fail":
                cur["fails"].append(ident)
            continue
        if kind == "detail":
            # written before the result line of the source it is about
            pending.append(ident)
            pending_ns = ns
            continue
        # change and end lines belong to the cycle in progress
        if cur is None:
            cur = new_cycle()
        cur["last"] = ns
        cur["details"] += pending
        pending = []
        if kind == "change":
            cur["changed"] = mm.group(1) if ident == "list_changed" else "not_marked"
        else:
            close({"end_ok": "all_ok", "end_partial": "partial",
                   "end_initial": "initial_failed"}[kind])
    if pending and cur is None:
        cur = new_cycle()
        cur["last"] = pending_ns
    if cur is not None:
        cur["details"] += pending
        close("no_summary_at_end")

    if log_start is None:
        log_start = first_ns
    if log_end is None:
        log_end = last_ns
    if interval is None:
        interval = intervals_seen[-1] if intervals_seen else DEFAULT_INTERVAL
        interval_from = "log" if intervals_seen else "default"
    else:
        interval_from = "option"
    limit_ms = interval * 1500  # a gap above 1.5 intervals counts as missed

    def missed(ms):
        """whole intervals that passed without a cycle, for a gap above the limit."""
        if ms <= limit_ms:
            return 0
        return (ms + interval * 500) // (interval * 1000) - 1

    gaps = []
    prev = None
    for c in cycles:
        if prev is None:
            c["gap_ms"] = None
            c["missed"] = 0
        else:
            c["gap_ms"] = to_ms(c["last"] - prev)
            c["missed"] = missed(c["gap_ms"])
            gaps.append(c["gap_ms"])
        prev = c["last"]
    lead_ms = trail_ms = None
    if cycles and log_start is not None:
        lead_ms = to_ms(cycles[0]["last"] - log_start)
    if cycles and log_end is not None:
        trail_ms = to_ms(log_end - cycles[-1]["last"])
    outcomes = {}
    for c in cycles:
        outcomes[c["outcome"]] = outcomes.get(c["outcome"], 0) + 1
    return {
        "stats": st, "counts": counts, "levels": levels, "sources": sources,
        "cycles": cycles, "unknown": unknown, "mismatches": mismatches,
        "interval": interval, "interval_from": interval_from,
        "intervals_seen": intervals_seen, "limit_ms": limit_ms,
        "log_start": log_start, "log_end": log_end,
        "gaps": gaps, "gap_min": min(gaps) if gaps else None,
        "gap_median": median_ms(gaps), "gap_max": max(gaps) if gaps else None,
        "missed_gaps": [c for c in cycles if c["missed"]],
        "missed_total": sum(c["missed"] for c in cycles),
        "lead_ms": lead_ms, "trail_ms": trail_ms,
        "lead_missed": missed(lead_ms) if lead_ms is not None else 0,
        "trail_missed": missed(trail_ms) if trail_ms is not None else 0,
        "outcomes": outcomes,
        "source_ok": sum(s["ok"] for s in sources.values()),
        "source_fail": sum(s["fail"] for s in sources.values()),
    }


CSV_HEAD = ["cycle", "ended", "outcome", "sources_ok", "sources_failed",
            "failure_messages", "detail_messages", "list_changed",
            "gap_ms", "missed_intervals"]


def csv_rows(res):
    rows = []
    for n, c in enumerate(res["cycles"], 1):
        vals = list(c["results"].values())
        rows.append([
            n, show_stamp(c["last"]), c["outcome"], vals.count("ok"),
            vals.count("fail"), ";".join(c["fails"]), ";".join(c["details"]),
            c["changed"], "" if c["gap_ms"] is None else c["gap_ms"], c["missed"]])
    return rows


def write_csv(res, out):
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_HEAD)
    for r in csv_rows(res):
        w.writerow(r)


def secs(ms):
    """milliseconds -> '300.123' (seconds with three decimals)."""
    if ms is None:
        return "n/a"
    sign = "-" if ms < 0 else ""
    return "%s%d.%03d" % (sign, abs(ms) // 1000, abs(ms) % 1000)


def report(res, name="", sha256="", note=""):
    st, o = res["stats"], res["outcomes"]
    L = []
    add = L.append
    add("# Exclusion-list fetcher report")
    add("")
    add("## Input")
    add("")
    add("| Item | Value |")
    add("| --- | --- |")
    if name:
        add("| File | `%s` |" % name)
    if sha256:
        add("| SHA-256 of the bytes read | `%s` |" % sha256)
    add("| Lines read | %d |" % st["total_lines"])
    add("| Lines of partition `%s` | %d |" % (PARTITION, st["partition_lines"]))
    add("| Lines of other partitions | %d |" % st["other_partition"])
    add("| Lines that are not log entries | %d |" % st["unparsed_lines"])
    add("| Log window start | %s |" % (show_stamp(res["log_start"]) or "n/a"))
    add("| Log window end | %s |" % (show_stamp(res["log_end"]) or "n/a"))
    add("| Fetch interval used | %d s (from: %s) |" % (res["interval"], res["interval_from"]))
    add("")
    add("## Fetch cycles")
    add("")
    add("| Item | Count |")
    add("| --- | --- |")
    add("| Fetch cycles (attempts) | %d |" % len(res["cycles"]))
    add("| Ended with every source fetched and verified | %d |" % o.get("all_ok", 0))
    add("| Ended with only some sources | %d |" % o.get("partial", 0))
    add("| First fetch after start failed | %d |" % o.get("initial_failed", 0))
    add("| No closing line (every source failed, or the node stopped mid-fetch) | %d |"
        % o.get("no_summary", 0))
    add("| No closing line before the end of the file | %d |" % o.get("no_summary_at_end", 0))
    add("| Per-source results: fetched and verified | %d |" % res["source_ok"])
    add("| Per-source results: failed | %d |" % res["source_fail"])
    add("| Cycles in which the combined list changed | %d |"
        % sum(1 for c in res["cycles"] if c["changed"]))
    add("")
    add("## Sources seen")
    add("")
    add("| Source | Fetched and verified | Failed |")
    add("| --- | --- | --- |")
    for url in sorted(res["sources"]):
        s = res["sources"][url]
        add("| %s | %d | %d |" % (url, s["ok"], s["fail"]))
    if not res["sources"]:
        add("| (none) | 0 | 0 |")
    add("")
    add("## Gaps between fetch cycles")
    add("")
    add("A gap is the time from the last line of one cycle to the last line of the next.")
    add("A gap above 1.5 intervals (%s s) counts as missed intervals." % secs(res["limit_ms"]))
    add("")
    add("| Item | Value |")
    add("| --- | --- |")
    add("| Gaps measured | %d |" % len(res["gaps"]))
    add("| Shortest gap | %s s |" % secs(res["gap_min"]))
    add("| Median gap | %s s |" % secs(res["gap_median"]))
    add("| Longest gap | %s s |" % secs(res["gap_max"]))
    add("| Gaps above the limit | %d |" % len(res["missed_gaps"]))
    add("| Missed intervals in those gaps | %d |" % res["missed_total"])
    add("| Window start to first cycle | %s s (missed intervals: %d) |"
        % (secs(res["lead_ms"]), res["lead_missed"]))
    add("| Last cycle to window end | %s s (missed intervals: %d) |"
        % (secs(res["trail_ms"]), res["trail_missed"]))
    if res["missed_gaps"]:
        add("")
        add("| Cycle | Ended | Gap before it | Missed intervals |")
        add("| --- | --- | --- | --- |")
        for n, c in enumerate(res["cycles"], 1):
            if c["missed"]:
                add("| %d | %s | %s s | %d |" % (n, show_stamp(c["last"]),
                                                secs(c["gap_ms"]), c["missed"]))
    add("")
    add("## Messages")
    add("")
    add("Every message the source can write under this partition, with the level it "
        "has in the source. DBG and TRC lines appear only if the log level is raised.")
    add("")
    add("| Message id | Level | Role | Lines |")
    add("| --- | --- | --- | --- |")
    for ident, lvl, kind, _ in CATALOGUE:
        add("| %s | %s | %s | %d |" % (ident, lvl, kind, res["counts"][ident]))
    add("")
    add("Lines by level as written in the log: %s."
        % (", ".join("%s %d" % (k, res["levels"][k]) for k in sorted(res["levels"])) or "none"))
    add("")
    never = [i for i in FAIL_IDS + DETAIL_IDS + ["partial_sources", "initial_fetch_failed",
                                                 "changed_not_marked"]
             if res["counts"][i] == 0]
    add("Failure messages with no line in this input: %s." % (", ".join(never) or "none"))
    add("")
    add("## Lines not recognised")
    add("")
    add("Recognised: %d. Not recognised: %d. Recognised at a level other than the "
        "source's: %d." % (st["recognised"], st["unrecognised"], st["level_mismatch"]))
    for num, ident, level in res["mismatches"][:20]:
        add("")
        add("- line %d: %s written at %s" % (num, ident, level))
    if res["unknown"]:
        add("")
        add("First %d of %d:" % (min(20, len(res["unknown"])), len(res["unknown"])))
        add("")
        add("```")
        for num, line in res["unknown"][:20]:
            add("%d: %s" % (num, line[:200]))
        add("```")
    if note:
        add("")
        add(note.rstrip("\n"))
    add("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Exclusion-list fetcher lines of a postfiatd debug.log")
    ap.add_argument("log", help="log file, or - for standard input")
    ap.add_argument("--report", help="write the Markdown report here (default: standard output)")
    ap.add_argument("--csv", help="write one row per fetch cycle here")
    ap.add_argument("--interval", type=int,
                    help="fetch interval in seconds (default: the log's 'Started with interval' "
                         "line, else %d)" % DEFAULT_INTERVAL)
    ap.add_argument("--log-start", help="start of the window, e.g. '2026-Dec-23 15:00:02.123', "
                                        "when the input holds only this partition's lines")
    ap.add_argument("--log-end", help="end of the window, same form")
    ap.add_argument("--name", help="file name to show in the report")
    ap.add_argument("--sha256", help="SHA-256 to show instead of the one of the bytes read")
    ap.add_argument("--note-file", help="Markdown file to append to the report as it is")
    a = ap.parse_args(argv)
    if a.interval is not None and a.interval < 1:
        ap.error("--interval must be at least 1")
    bounds = []
    for label, text in (("--log-start", a.log_start), ("--log-end", a.log_end)):
        ns = None
        if text is not None:
            ns = parse_stamp(text)
            if ns is None:
                ap.error("%s: not a time like '2026-Dec-23 15:00:02.123'" % label)
        bounds.append(ns)
    h = hashlib.sha256()

    def lines(stream):
        for raw in stream:
            h.update(raw)
            yield raw.decode("utf-8", "replace")

    if a.log == "-":
        res = scan(lines(sys.stdin.buffer), a.interval, bounds[0], bounds[1])
    else:
        with open(a.log, "rb") as fh:
            res = scan(lines(fh), a.interval, bounds[0], bounds[1])
    note = ""
    if a.note_file:
        with open(a.note_file, encoding="utf-8") as fh:
            note = fh.read()
    text = report(res, a.name or ("standard input" if a.log == "-" else a.log),
                  a.sha256 or h.hexdigest(), note)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8", newline="") as fh:
            write_csv(res, fh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
