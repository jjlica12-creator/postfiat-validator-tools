#!/usr/bin/env python3
"""txdisputes.py - disputed transactions in consensus, from a node's debug.log.

    python3 txdisputes.py parse FILE[.gz] [--report REPORT.md] [--json result.json]
                                          [--rounds rounds.csv.gz] [--disputes disputes.csv]

Reads one debug.log (or an extract of it, see README.md) of a postfiatd /
rippled-family node and puts numbers on three kinds of lines:

    No change (YES|NO) on <tx> : weight W, percent P, round(s) with this vote: C
    Position change: CTime T, tx <tx set>
    Consensus built old ledger: A <= B

Python standard library only. Reads the file, writes only the files named on
the command line. NOTE.md explains what the lines mean and where they come from.
"""
import argparse
import calendar
import csv
import gzip
import io
import json
import os
import re
import sys

VERSION = "1.0"

MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
          "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}

RE_LINE = re.compile(
    r"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{1,9}) UTC "
    r"([A-Za-z]+):([A-Z]{3}) (.*)$")
RE_START = re.compile(r"^Consensus time for #(\d+) with LCL ([0-9A-F]{64})$")
RE_NOCHANGE = re.compile(
    r"^No change \((YES|NO)\) on ([0-9A-F]{64}) : weight (-?\d+), percent (\d+), "
    r"round\(s\) with this vote: (\d+)$")
RE_PROP = re.compile(r"^Proposers:(\d+) nw:(\d+) thrV:(\d+) thrC:(\d+)$")
RE_POS = re.compile(r"^Position change: CTime (\d+), tx ([0-9A-F]{64})$")
RE_CUTOFF = re.compile(r"^Converge cutoff \((\d+) participants\)$")
RE_CNF = re.compile(r"^CNF Val ([0-9A-F]{64})$")
RE_OLD = re.compile(r"^Consensus built old ledger: (\d+) <= (\d+)$")
RE_ADV = re.compile(r"^Advancing accepted ledger to (\d+) with >= (\d+) validations$")
NOT_CT = "We have TX consensus but not CT consensus"

COUNTERS = (
    "lines", "unparsed", "other_partition", "ignored_message", "before_first_round",
    "consensus_not_info", "rounds_started", "nochange_yes", "nochange_no",
    "proposers_lines", "position_changes", "not_ct_lines", "cutoff_lines",
    "cnf_lines", "old_ledger_lines", "advancing_lines", "second_cutoff",
    "nochange_after_cutoff",
)


def to_ns(m):
    """Time of a matched line in nanoseconds since 1970 (UTC), or None."""
    mon = MONTHS.get(m.group(2))
    if mon is None:
        return None
    day, hh, mm, ss = int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6))
    if not (1 <= day <= 31 and hh <= 23 and mm <= 59 and ss <= 59):
        return None
    secs = calendar.timegm((int(m.group(1)), mon, day, hh, mm, ss, 0, 0, 0))
    return secs * 1000000000 + int(m.group(7).ljust(9, "0"))


def stamp(ns):
    """'YYYY-MM-DD HH:MM:SS.mmm' for a nanosecond time."""
    import time
    t = time.gmtime(ns // 1000000000)
    return "%04d-%02d-%02d %02d:%02d:%02d.%03d" % (
        t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec,
        (ns % 1000000000) // 1000000)


def yes_votes(weight, our_vote, voters):
    """Yes counts (ours included) that give this weight among `voters` votes.

    DisputedTx::updateVote: weight = (yays*100 + (100 if we vote yes)) / (nays+yays+1)
    with integer division; `voters` is nays + yays + 1 (peers with a vote, plus us).
    Returns the list of possible totals of yes votes, ours included.
    """
    out = []
    ours = 1 if our_vote == "YES" else 0
    for yays in range(0, voters):          # peers voting yes: 0 .. voters-1
        if (yays * 100 + ours * 100) // voters == weight:
            out.append(yays + ours)
    return out


def new_round(seq, lcl, ts):
    return {"seq": seq, "lcl": lcl, "start_ns": ts, "converge_ns": None,
            "participants": None, "passes": [], "pending": [], "lines": [],
            "positions": [], "not_ct": 0, "cnf": None, "built_old": None,
            "not_info": 0}


def attach_pending(rnd, implied_ts):
    """Dispute lines with no Proposers line after them get a pass of their own."""
    if rnd["pending"]:
        rnd["passes"].append({"ts": implied_ts, "proposers": None, "nw": None,
                              "thrV": None, "thrC": None, "implied": True})
        idx = len(rnd["passes"])
        for rec in rnd["pending"]:
            rec["pass"] = idx
            rnd["lines"].append(rec)
        rnd["pending"] = []


def parse(lines):
    """Read log lines; return (counters, rounds, accepted, first_ns, last_ns)."""
    st = dict((k, 0) for k in COUNTERS)
    rounds = []
    accepted = {}
    cur = None
    first_ns = last_ns = None
    for raw in lines:
        st["lines"] += 1
        m = RE_LINE.match(raw.rstrip("\r\n"))
        ts = to_ns(m) if m else None
        if ts is None:
            st["unparsed"] += 1
            continue
        if first_ns is None:
            first_ns = ts
        last_ns = ts
        part, sev, msg = m.group(8), m.group(9), m.group(10)
        if part == "NetworkOPs":
            ms = RE_START.match(msg) if sev == "NFO" else None
            if not ms:
                st["ignored_message"] += 1
                continue
            if cur is not None:
                attach_pending(cur, ts)
                rounds.append(cur)
            cur = new_round(int(ms.group(1)), ms.group(2), ts)
            st["rounds_started"] += 1
            continue
        if part == "LedgerMaster":
            ma = RE_ADV.match(msg) if sev == "NFO" else None
            if not ma:
                st["ignored_message"] += 1
                continue
            accepted[int(ma.group(1))] = int(ma.group(2))
            st["advancing_lines"] += 1
            continue
        if part != "LedgerConsensus":
            st["other_partition"] += 1
            continue
        if sev != "NFO":
            st["consensus_not_info"] += 1
            if cur is not None:
                cur["not_info"] += 1
            continue
        if cur is None:
            st["before_first_round"] += 1
            continue
        mn = RE_NOCHANGE.match(msg)
        if mn:
            st["nochange_yes" if mn.group(1) == "YES" else "nochange_no"] += 1
            if cur["converge_ns"] is not None:
                st["nochange_after_cutoff"] += 1
            cur["pending"].append({"ts": ts, "vote": mn.group(1), "tx": mn.group(2),
                                   "weight": int(mn.group(3)), "percent": int(mn.group(4)),
                                   "counter": int(mn.group(5)), "pass": None})
            continue
        mp = RE_PROP.match(msg)
        if mp:
            st["proposers_lines"] += 1
            cur["passes"].append({"ts": ts, "proposers": int(mp.group(1)),
                                  "nw": int(mp.group(2)), "thrV": int(mp.group(3)),
                                  "thrC": int(mp.group(4)), "implied": False})
            idx = len(cur["passes"])
            for rec in cur["pending"]:
                rec["pass"] = idx
                cur["lines"].append(rec)
            cur["pending"] = []
            continue
        mq = RE_POS.match(msg)
        if mq:
            st["position_changes"] += 1
            attach_pending(cur, ts)
            cur["positions"].append({"pass": len(cur["passes"]), "ctime": int(mq.group(1)),
                                     "txset": mq.group(2)})
            continue
        if msg == NOT_CT:
            st["not_ct_lines"] += 1
            cur["not_ct"] += 1
            continue
        mc = RE_CUTOFF.match(msg)
        if mc:
            st["cutoff_lines"] += 1
            attach_pending(cur, ts)
            if cur["converge_ns"] is None:
                cur["converge_ns"] = ts
                cur["participants"] = int(mc.group(1))
            else:
                st["second_cutoff"] += 1
            continue
        mv = RE_CNF.match(msg)
        if mv:
            st["cnf_lines"] += 1
            cur["cnf"] = mv.group(1)
            continue
        mo = RE_OLD.match(msg)
        if mo:
            st["old_ledger_lines"] += 1
            cur["built_old"] = (int(mo.group(1)), int(mo.group(2)))
            continue
        st["ignored_message"] += 1
    if cur is not None:
        attach_pending(cur, last_ns)
        rounds.append(cur)
    return st, rounds, accepted, first_ns, last_ns


def dispute_rows(rnd):
    """One row per disputed transaction of a round, in order of first appearance."""
    by_tx = {}
    order = []
    for rec in rnd["lines"]:
        if rec["tx"] not in by_tx:
            by_tx[rec["tx"]] = []
            order.append(rec["tx"])
        by_tx[rec["tx"]].append(rec)
    n_pass = len(rnd["passes"])
    rows = []
    for tx in order:
        recs = by_tx[tx]
        votes = [r["vote"] for r in recs]
        weights = [r["weight"] for r in recs]
        counter_ok = True
        prev = None
        for r in recs:
            if prev is None or prev["vote"] != r["vote"]:
                want = 1
            else:
                want = prev["counter"] + 1
            if r["counter"] != want:
                counter_ok = False
            prev = r
        first_pass = rnd["passes"][recs[0]["pass"] - 1]
        voters = None if first_pass["proposers"] is None else first_pass["proposers"] + 1
        yes = yes_votes(weights[0], votes[0], voters) if voters else []
        rows.append({
            "seq": rnd["seq"], "tx": tx, "lines": len(recs),
            "first_vote": votes[0], "last_vote": votes[-1],
            "vote_flip_seen": len(set(votes)) > 1,
            "first_pass": recs[0]["pass"], "last_pass": recs[-1]["pass"],
            "open_in_last_pass": recs[-1]["pass"] == n_pass,
            "weight_first": weights[0], "weight_last": weights[-1],
            "weight_min": min(weights), "weight_max": max(weights),
            "percent_first": recs[0]["percent"], "percent_last": recs[-1]["percent"],
            "counter_max": max(r["counter"] for r in recs), "counter_ok": counter_ok,
            "voters_first": voters,
            "yes_first": "" if not yes else (str(yes[0]) if len(yes) == 1
                                             else "%d-%d" % (yes[0], yes[-1])),
        })
    return rows


def round_row(rnd, accepted, slow_ms):
    drows = dispute_rows(rnd)
    txsets = []
    for p in rnd["positions"]:
        if p["txset"] not in txsets:
            txsets.append(p["txset"])
    complete = rnd["converge_ns"] is not None
    dur_us = (rnd["converge_ns"] - rnd["start_ns"]) // 1000 if complete else None
    return {
        "seq": rnd["seq"], "start": stamp(rnd["start_ns"]), "hour": stamp(rnd["start_ns"])[:13],
        "complete": complete, "duration_us": dur_us,
        "slow": bool(complete and dur_us >= slow_ms * 1000),
        "passes": len(rnd["passes"]),
        "implied_passes": sum(1 for p in rnd["passes"] if p["implied"]),
        "participants": rnd["participants"],
        "disputed_tx": len(drows), "nochange_lines": len(rnd["lines"]),
        "nochange_yes": sum(1 for r in rnd["lines"] if r["vote"] == "YES"),
        "nochange_no": sum(1 for r in rnd["lines"] if r["vote"] == "NO"),
        "position_changes": len(rnd["positions"]), "txsets_seen": len(txsets),
        "txset_changed": len(txsets) > 1,
        "not_ct": rnd["not_ct"], "built_old": rnd["built_old"] is not None,
        "accepted_seen": rnd["seq"] in accepted, "not_info": rnd["not_info"],
        "disputes": drows,
    }


def pct_rank(sorted_vals, p):
    """Nearest-rank percentile: the value at position ceil(p*n/100), 1-based."""
    n = len(sorted_vals)
    if n == 0:
        return None
    k = (p * n + 99) // 100
    return sorted_vals[max(k, 1) - 1]


def ms1(total_us, n=1):
    """total_us / n in milliseconds with one decimal, halves rounded up, no floats."""
    return ((2 * total_us + 100 * n) // (200 * n)) / 10.0


def dur_stats(rows):
    vals = sorted(r["duration_us"] for r in rows)
    n = len(vals)
    if n == 0:
        return {"rounds": 0, "mean_ms": None, "median_ms": None, "p90_ms": None,
                "max_ms": None, "slow": 0}
    return {"rounds": n, "mean_ms": ms1(sum(vals), n),
            "median_ms": ms1(pct_rank(vals, 50)),
            "p90_ms": ms1(pct_rank(vals, 90)),
            "max_ms": ms1(vals[-1]),
            "slow": sum(1 for r in rows if r["slow"])}


def summarise(st, rounds, accepted, first_ns, last_ns, slow_ms):
    rows = [round_row(r, accepted, slow_ms) for r in rounds]
    done = [r for r in rows if r["complete"]]
    drows = [d for r in done for d in r["disputes"]]
    dis = [r for r in done if r["disputed_tx"] > 0]
    und = [r for r in done if r["disputed_tx"] == 0]
    groups = {
        "all": done, "disputed": dis, "undisputed": und,
        "disputed_ct_agreed": [r for r in dis if r["not_ct"] == 0],
        "disputed_ct_split": [r for r in dis if r["not_ct"] > 0],
        "undisputed_ct_agreed": [r for r in und if r["not_ct"] == 0],
        "undisputed_ct_split": [r for r in und if r["not_ct"] > 0],
    }
    hours = {}
    for r in done:
        h = hours.setdefault(r["hour"], {"rounds": 0, "disputed_rounds": 0, "disputed_tx": 0,
                                         "nochange_yes": 0, "nochange_no": 0,
                                         "position_changes": 0, "not_ct_rounds": 0,
                                         "built_old": 0, "dur_dis": [], "dur_und": []})
        h["rounds"] += 1
        h["disputed_rounds"] += 1 if r["disputed_tx"] else 0
        h["disputed_tx"] += r["disputed_tx"]
        h["nochange_yes"] += r["nochange_yes"]
        h["nochange_no"] += r["nochange_no"]
        h["position_changes"] += r["position_changes"]
        h["not_ct_rounds"] += 1 if r["not_ct"] else 0
        h["built_old"] += 1 if r["built_old"] else 0
        h["dur_dis" if r["disputed_tx"] else "dur_und"].append(r["duration_us"])
    hour_rows = []
    for key in sorted(hours):
        h = hours[key]
        for name in ("dur_dis", "dur_und"):
            v = h.pop(name)
            h["mean_ms_" + name[4:]] = ms1(sum(v), len(v)) if v else None
        h["hour"] = key
        hour_rows.append(h)
    weight_table = {}
    for d in drows:
        key = "%s %d" % (d["first_vote"], d["weight_first"])
        weight_table[key] = weight_table.get(key, 0) + 1
    passes_table = {}
    for r in done:
        key = "%d" % r["passes"]
        e = passes_table.setdefault(key, {"rounds": 0, "disputed": 0})
        e["rounds"] += 1
        e["disputed"] += 1 if r["disputed_tx"] else 0
    per_round = {}
    for r in dis:
        key = "%d" % r["disputed_tx"]
        per_round[key] = per_round.get(key, 0) + 1
    tx_rounds = {}
    for d in drows:
        tx_rounds[d["tx"]] = tx_rounds.get(d["tx"], 0) + 1
    totals = {
        "rounds_started": len(rows), "rounds_complete": len(done),
        "rounds_incomplete": len(rows) - len(done),
        "disputed_rounds": len(dis), "disputed_tx_rows": len(drows),
        "distinct_tx": len(tx_rounds),
        "tx_in_more_than_one_round": sum(1 for v in tx_rounds.values() if v > 1),
        "first_vote_no": sum(1 for d in drows if d["first_vote"] == "NO"),
        "first_vote_yes": sum(1 for d in drows if d["first_vote"] == "YES"),
        "vote_flip_seen": sum(1 for d in drows if d["vote_flip_seen"]),
        "one_line_only": sum(1 for d in drows if d["lines"] == 1),
        "more_than_one_line": sum(1 for d in drows if d["lines"] > 1),
        "open_in_last_pass": sum(1 for d in drows if d["open_in_last_pass"]),
        "first_seen_after_pass_1": sum(1 for d in drows if d["first_pass"] > 1),
        "counter_not_as_expected": sum(1 for d in drows if not d["counter_ok"]),
        "max_lines_for_one_tx": max([d["lines"] for d in drows] or [0]),
        "nochange_lines_in_complete_rounds": sum(r["nochange_lines"] for r in done),
        "position_changes_in_complete_rounds": sum(r["position_changes"] for r in done),
        "rounds_with_position_change": sum(1 for r in done if r["position_changes"]),
        "disputed_rounds_with_position_change":
            sum(1 for r in dis if r["position_changes"]),
        "rounds_txset_changed": sum(1 for r in done if r["txset_changed"]),
        "disputed_rounds_txset_changed": sum(1 for r in dis if r["txset_changed"]),
        "rounds_not_ct": sum(1 for r in done if r["not_ct"]),
        "rounds_built_old": sum(1 for r in done if r["built_old"]),
        "disputed_rounds_built_old": sum(1 for r in dis if r["built_old"]),
        "rounds_with_implied_pass": sum(1 for r in done if r["implied_passes"]),
        "rounds_accepted_line_seen": sum(1 for r in done if r["accepted_seen"]),
    }
    return {
        "tool": "txdisputes.py " + VERSION, "slow_ms": slow_ms,
        "first_entry": stamp(first_ns) if first_ns is not None else None,
        "last_entry": stamp(last_ns) if last_ns is not None else None,
        "span_s": (last_ns - first_ns) // 1000000000 if first_ns is not None else None,
        "counters": st, "totals": totals,
        "durations": dict((k, dur_stats(v)) for k, v in groups.items()),
        "hours": hour_rows, "first_weight": weight_table, "passes": passes_table,
        "disputed_tx_per_round": per_round,
    }, rows


ROUND_COLS = ["seq", "start", "complete", "duration_us", "slow", "passes", "implied_passes",
              "participants", "disputed_tx", "nochange_yes", "nochange_no",
              "position_changes", "txsets_seen", "txset_changed", "not_ct", "built_old",
              "accepted_seen", "not_info"]
DISPUTE_COLS = ["seq", "tx", "lines", "first_vote", "last_vote", "vote_flip_seen",
                "first_pass", "last_pass", "open_in_last_pass", "weight_first",
                "weight_last", "weight_min", "weight_max", "percent_first",
                "percent_last", "counter_max", "counter_ok", "voters_first", "yes_first"]


def cell(v):
    if v is None:
        return ""
    if v is True:
        return "1"
    if v is False:
        return "0"
    return str(v)


def csv_text(cols, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([cell(r[c]) for c in cols])
    return buf.getvalue()


def write_out(path, text):
    """Write text; a name ending in .gz is gzip with no time or name inside."""
    data = text.encode("utf-8")
    if path.endswith(".gz"):
        with open(path, "wb") as fh:
            with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0,
                               compresslevel=9) as gz:
                gz.write(data)
    else:
        with open(path, "wb") as fh:
            fh.write(data)


def num(v, unit=""):
    return "n/a" if v is None else ("%s%s" % (v, unit))


def share(a, b):
    return "n/a" if not b else "%.2f %%" % (100.0 * a / b)


def by_number(d):
    return sorted(d.items(), key=lambda kv: (kv[0].split()[0], int(kv[0].split()[-1])))


def report(res, name, source, sections):
    t, c, du = res["totals"], res["counters"], res["durations"]
    o = []
    o.append("# Disputed transactions in consensus")
    o.append("")
    o.append("Made by `%s` from `%s`. NOTE.md explains the three kinds of lines counted here." %
             (res["tool"], name))
    o.append("")
    o.append("## Input")
    o.append("")
    o.append("| Item | Value |")
    o.append("| --- | --- |")
    for k, v in source:
        o.append("| %s | %s |" % (k, v))
    o.append("| File read by the tool | `%s` |" % name)
    o.append("| Lines read | %d |" % c["lines"])
    o.append("| First entry | %s UTC |" % res["first_entry"])
    o.append("| Last entry | %s UTC |" % res["last_entry"])
    o.append("| Span | %s s |" % res["span_s"])
    o.append("| Lines not in the log format | %d |" % c["unparsed"])
    o.append("| Lines of other partitions | %d |" % c["other_partition"])
    o.append("| Known partitions, message not used | %d |" % c["ignored_message"])
    o.append("| LedgerConsensus lines above info level | %d |" % c["consensus_not_info"])
    o.append("| Consensus lines before the first round start | %d |" % c["before_first_round"])
    o.append("")
    o.append("## Lines counted")
    o.append("")
    o.append("| Line | Count |")
    o.append("| --- | --- |")
    o.append("| `Consensus time for #N with LCL ...` (round start) | %d |" % c["rounds_started"])
    o.append("| `No change (NO) on ...` | %d |" % c["nochange_no"])
    o.append("| `No change (YES) on ...` | %d |" % c["nochange_yes"])
    o.append("| `Proposers:...` (one per pass) | %d |" % c["proposers_lines"])
    o.append("| `Position change: CTime ..., tx ...` | %d |" % c["position_changes"])
    o.append("| `We have TX consensus but not CT consensus` | %d |" % c["not_ct_lines"])
    o.append("| `Converge cutoff (N participants)` | %d |" % c["cutoff_lines"])
    o.append("| `CNF Val ...` | %d |" % c["cnf_lines"])
    o.append("| `Consensus built old ledger: A <= B` | %d |" % c["old_ledger_lines"])
    o.append("| `Advancing accepted ledger to N ...` | %d |" % c["advancing_lines"])
    o.append("")
    o.append("## Rounds")
    o.append("")
    o.append("A round runs from its `Consensus time for #N` line to its `Converge cutoff` line. "
             "A round with no `Converge cutoff` line in the file is incomplete and is left out "
             "of everything below.")
    o.append("")
    o.append("| Item | Value |")
    o.append("| --- | --- |")
    o.append("| Rounds started | %d |" % t["rounds_started"])
    o.append("| Complete rounds | %d |" % t["rounds_complete"])
    o.append("| Incomplete rounds (left out) | %d |" % t["rounds_incomplete"])
    o.append("| Rounds with at least one disputed transaction | %d (%s) |" %
             (t["disputed_rounds"], share(t["disputed_rounds"], t["rounds_complete"])))
    o.append("| Rounds with a position change | %d |" % t["rounds_with_position_change"])
    o.append("| Rounds with a close-time split (`not CT consensus`) | %d |" % t["rounds_not_ct"])
    o.append("| Rounds with `Consensus built old ledger` | %d |" % t["rounds_built_old"])
    o.append("| Rounds whose ledger has an `Advancing accepted ledger` line | %d |" %
             t["rounds_accepted_line_seen"])
    o.append("| Rounds with dispute lines but no `Proposers` line after them | %d |" %
             t["rounds_with_implied_pass"])
    o.append("")
    o.append("Passes per round (one `Proposers` line is one pass of the position update):")
    o.append("")
    o.append("| Passes | Rounds | Of them disputed |")
    o.append("| --- | --- | --- |")
    for k in sorted(res["passes"], key=int):
        o.append("| %s | %d | %d |" % (k, res["passes"][k]["rounds"], res["passes"][k]["disputed"]))
    o.append("")
    o.append("## Disputed transactions")
    o.append("")
    o.append("One row of `disputes.csv` is one transaction in one round.")
    o.append("")
    o.append("| Item | Value |")
    o.append("| --- | --- |")
    o.append("| Disputed transactions (round and transaction pairs) | %d |" % t["disputed_tx_rows"])
    o.append("| Distinct transaction ids | %d |" % t["distinct_tx"])
    o.append("| Ids disputed in more than one round | %d |" % t["tx_in_more_than_one_round"])
    o.append("| Our first vote NO (we did not have it in our set) | %d (%s) |" %
             (t["first_vote_no"], share(t["first_vote_no"], t["disputed_tx_rows"])))
    o.append("| Our first vote YES (we had it, some peer did not) | %d (%s) |" %
             (t["first_vote_yes"], share(t["first_vote_yes"], t["disputed_tx_rows"])))
    o.append("| With one `No change` line only | %d |" % t["one_line_only"])
    o.append("| With more than one line | %d |" % t["more_than_one_line"])
    o.append("| Most lines for one transaction in one round | %d |" % t["max_lines_for_one_tx"])
    o.append("| First line in a pass after the first | %d |" % t["first_seen_after_pass_1"])
    o.append("| Still with a line in the round's last pass | %d |" % t["open_in_last_pass"])
    o.append("| Both YES and NO lines seen in one round | %d |" % t["vote_flip_seen"])
    o.append("| Counter not 1, 2, 3 ... as the source implies | %d |" % t["counter_not_as_expected"])
    o.append("| Disputed rounds with a position change | %d |" % t["disputed_rounds_with_position_change"])
    o.append("| Disputed rounds where two different transaction sets were proposed | %d |" %
             t["disputed_rounds_txset_changed"])
    o.append("| Disputed rounds with `Consensus built old ledger` | %d |" % t["disputed_rounds_built_old"])
    o.append("")
    o.append("Disputed transactions per disputed round:")
    o.append("")
    o.append("| Transactions | Rounds |")
    o.append("| --- | --- |")
    for k in sorted(res["disputed_tx_per_round"], key=int):
        o.append("| %s | %d |" % (k, res["disputed_tx_per_round"][k]))
    o.append("")
    o.append("Our vote and the weight on the first line of each disputed transaction "
             "(weight = share of yes votes in percent, ours included, rounded down):")
    o.append("")
    o.append("| First vote | Weight | Transactions |")
    o.append("| --- | --- | --- |")
    for k, v in by_number(res["first_weight"]):
        o.append("| %s | %s | %d |" % (k.split()[0], k.split()[1], v))
    o.append("")
    o.append("## Round time, disputed against undisputed")
    o.append("")
    o.append("Time from the round start line to the `Converge cutoff` line. A round counts as "
             "slow from %d ms. Close-time splits also lengthen a round, so the rows are split "
             "by that as well. Median and 90th percentile are nearest-rank values." % res["slow_ms"])
    o.append("")
    o.append("| Rounds | Count | Mean ms | Median ms | 90th pct ms | Max ms | Slow | Slow share |")
    o.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for key, label in (("all", "All complete"), ("undisputed", "Undisputed"),
                       ("disputed", "Disputed"),
                       ("undisputed_ct_agreed", "Undisputed, close time agreed"),
                       ("undisputed_ct_split", "Undisputed, close-time split"),
                       ("disputed_ct_agreed", "Disputed, close time agreed"),
                       ("disputed_ct_split", "Disputed, close-time split")):
        d = du[key]
        o.append("| %s | %d | %s | %s | %s | %s | %d | %s |" % (
            label, d["rounds"], num(d["mean_ms"]), num(d["median_ms"]), num(d["p90_ms"]),
            num(d["max_ms"]), d["slow"], share(d["slow"], d["rounds"])))
    o.append("")
    o.append("## By hour")
    o.append("")
    o.append("| Hour (UTC) | Rounds | Disputed rounds | Disputed tx | NO lines | YES lines | "
             "Position changes | Close-time split rounds | Built old | Mean ms disputed | "
             "Mean ms undisputed |")
    o.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for h in res["hours"]:
        o.append("| %s | %d | %d | %d | %d | %d | %d | %d | %d | %s | %s |" % (
            h["hour"], h["rounds"], h["disputed_rounds"], h["disputed_tx"], h["nochange_no"],
            h["nochange_yes"], h["position_changes"], h["not_ct_rounds"], h["built_old"],
            num(h["mean_ms_dis"]), num(h["mean_ms_und"])))
    o.append("")
    o.append("## What this report cannot say")
    o.append("")
    o.append("- Whether a disputed transaction ended up in the ledger of that round. The log "
             "does not say; look the id up on the ledger.")
    o.append("- When our vote changed. The node writes that at debug level only. Two different "
             "transaction sets in one round's `Position change` lines show that our set changed.")
    o.append("- Which validator disagreed. No node key or address is in these lines.")
    o.append("- A dispute where nobody disagrees with us any more writes no line, so "
             "\"no further line\" means the peers we hear came over to our side, or we changed.")
    for title, text in sections:
        o.append("")
        o.append("## " + title)
        o.append("")
        o.append("```")
        o.extend(text.rstrip("\n").split("\n"))
        o.append("```")
    o.append("")
    return "\n".join(o)


def open_lines(path):
    if path.endswith(".gz"):
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace",
                                newline="\n")
    return open(path, "r", encoding="utf-8", errors="replace", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    pp = sub.add_parser("parse", help="read one log file and write the figures")
    pp.add_argument("file")
    pp.add_argument("--name", help="file name to show in the outputs (default: base name)")
    pp.add_argument("--slow-ms", type=int, default=3500,
                    help="a round is slow from this many ms (default 3500)")
    pp.add_argument("--json")
    pp.add_argument("--rounds", help="CSV of all rounds (.gz allowed)")
    pp.add_argument("--disputes", help="CSV of disputed transactions (.gz allowed)")
    pp.add_argument("--report", help="Markdown report")
    pp.add_argument("--source", action="append", default=[], metavar="LABEL=VALUE",
                    help="extra row for the report's input table (repeat)")
    pp.add_argument("--section", action="append", default=[], metavar="TITLE=FILE",
                    help="append FILE to the report under TITLE (repeat)")
    a = ap.parse_args(argv)
    if a.cmd != "parse":
        ap.print_help()
        return 2
    if a.slow_ms < 1:
        print("error: --slow-ms must be 1 or more", file=sys.stderr)
        return 2
    source, sections = [], []
    for item in a.source:
        if "=" not in item:
            print("error: --source needs LABEL=VALUE", file=sys.stderr)
            return 2
        source.append(tuple(item.split("=", 1)))
    for item in a.section:
        if "=" not in item:
            print("error: --section needs TITLE=FILE", file=sys.stderr)
            return 2
        title, path = item.split("=", 1)
        with open(path, "r", encoding="utf-8") as fh:
            sections.append((title, fh.read()))
    with open_lines(a.file) as fh:
        st, rounds, accepted, first_ns, last_ns = parse(fh)
    if st["rounds_started"] == 0:
        print("error: no 'Consensus time for #N' line found in %s" % a.file, file=sys.stderr)
        return 1
    res, rows = summarise(st, rounds, accepted, first_ns, last_ns, a.slow_ms)
    name = a.name or os.path.basename(a.file)
    res["input"] = name
    if a.json:
        write_out(a.json, json.dumps(res, indent=1, sort_keys=True) + "\n")
    if a.rounds:
        write_out(a.rounds, csv_text(ROUND_COLS, rows))
    if a.disputes:
        write_out(a.disputes, csv_text(
            DISPUTE_COLS, [d for r in rows if r["complete"] for d in r["disputes"]]))
    if a.report:
        write_out(a.report, report(res, name, source, sections))
    t = res["totals"]
    print("%s: %d lines, %d complete rounds, %d disputed rounds, %d disputed transactions "
          "(%d NO, %d YES first), %d position changes, %d old-ledger lines" % (
              name, st["lines"], t["rounds_complete"], t["disputed_rounds"],
              t["disputed_tx_rows"], t["first_vote_no"], t["first_vote_yes"],
              st["position_changes"], st["old_ledger_lines"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
