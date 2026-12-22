#!/usr/bin/env python3
"""ctvotes.py - close-time voting figures from a postfiatd / rippled debug.log.

Reads the LedgerConsensus, NetworkOPs and LedgerMaster lines of a validator's
debug.log (plain or .gz), builds one record per consensus round and writes a
summary (JSON), the per-round records (CSV) and a report (Markdown).

Read-only: it only reads the file it is given. Python standard library only.

  python3 ctvotes.py parse EVENTS[.gz] [--json F] [--rounds F.csv[.gz]] [--report F.md]
  python3 ctvotes.py selftest          (see selftest.py)
"""
import argparse
import calendar
import csv
import gzip
import io
import json
import re
import sys
import time

MONTHS = {m: i + 1 for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}

LINE = re.compile(
    r"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{1,9}) UTC "
    r"([A-Za-z]+):([A-Z]{3}) (.*)$")
R_START = re.compile(r"^Consensus time for #(\d+) with LCL ([0-9A-F]{64})")
R_PROP = re.compile(r"^Proposers:(\d+) nw:(\d+) thrV:(\d+) thrC:(\d+)")
R_CONV = re.compile(r"^Converge cutoff \((\d+) participants\)")
R_CNF = re.compile(r"^CNF Val ([0-9A-F]{64})")
R_CLOSED = re.compile(r"^We closed at (\d+)")
R_VOTE = re.compile(r"^(\d+) time votes for (\d+)")
R_OFFSET = re.compile(r"^Our close offset is estimated at (-?\d+) \((\d+)\)")
R_POS = re.compile(r"^Position change: CTime (\d+), tx ")
R_DISP = re.compile(r"^No change \((YES|NO)\) on ")
R_OLD = re.compile(r"^Consensus built old ledger: (\d+) <= (\d+)")
R_ONACC = re.compile(r"^ConsensusLogger onAccept: .*?seq: (\d+)")
R_ADV = re.compile(r"^Advancing accepted ledger to (\d+) with >= (\d+) validations")
R_HB = re.compile(r"^ConsensusLogger Heartbeat Timer: ")
R_HB_OPEN = re.compile(r"Phase open\.")
R_HB_AGREE = re.compile(r"previous closeAgree: (\d+)")
R_HB_RES = re.compile(r"previous ledger close time resolution: (\d+)")
NO_CT = "We have TX consensus but not CT consensus"
IGNORED = ("Entering consensus process", "Consensus mode change")

CSV_FIELDS = [
    "ledger", "accept_utc", "round_ms", "accept_to_accept_ms", "proposers",
    "establish_steps", "nw_last", "ct_no_consensus", "position_changes",
    "disputes_no", "disputes_yes", "we_closed", "peer_votes", "total_votes",
    "distinct_times", "spread_s", "plurality_time", "plurality_votes", "tie",
    "own_votes", "own_with_plurality", "own_minus_plurality_s",
    "rounded_distinct", "offset", "offset_count", "offset_median_calc",
    "offset_mean_calc", "close_agree", "resolution_s",
    "validated_after_accept_ms", "built_old", "truncated"]


def ts_ns(m):
    """Nanoseconds since the Unix epoch from a matched log line."""
    y, mon, d, hh, mm, ss, frac = m.group(1, 2, 3, 4, 5, 6, 7)
    sec = calendar.timegm((int(y), MONTHS[mon], int(d), int(hh), int(mm), int(ss)))
    return sec * 1000000000 + int(frac.ljust(9, "0"))


def utc_ms(ns):
    """2026-12-22T03:00:04.115Z from nanoseconds."""
    sec, rem = divmod(ns, 1000000000)
    g = time.gmtime(sec)
    return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (
        g.tm_year, g.tm_mon, g.tm_mday, g.tm_hour, g.tm_min, g.tm_sec, rem // 1000000)


def round_close(t, res):
    """roundCloseTime() of LedgerTiming.h: to the nearest multiple of res, half up."""
    t += res // 2
    return t - (t % res)


def offset_median(self_t, peers):
    """medianCloseOffset() of ConsensusTypes.h: lower weighted median of
    {self x 1} and the peers' times, minus self."""
    total = 1 + sum(peers.values())
    half = (total + 1) // 2
    items = sorted(list(peers.items()) + [(self_t, 1)])
    tally = 0
    for t, w in items:
        tally += w
        if tally >= half:
            return t - self_t
    raise AssertionError("median not found")


def offset_mean(self_t, peers):
    """The older rippled rule: mean of all times, rounded to nearest, minus self."""
    count = 1 + sum(peers.values())
    total = self_t + sum(t * v for t, v in peers.items())
    return (total + count // 2) // count - self_t


def new_round(start_ns=None, building=None):
    return {"building": building, "start_ns": start_ns, "accept_ns": None,
            "proposers": None, "establish_steps": 0, "nw": [],
            "ct_no_consensus": 0, "position_changes": 0, "disputes_no": 0,
            "disputes_yes": 0, "cnf": None, "we_closed": None, "peers": {},
            "offset": None, "offset_count": None, "built_old": 0,
            "close_agree": None, "resolution": None,
            "truncated": start_ns is None}


def open_text(path):
    if str(path).endswith(".gz"):
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


def parse_lines(lines):
    """Return (rounds, meta). One round per 'Consensus time for #N' line: the
    lines before it describe the round that built ledger N-1."""
    rounds = []
    adv = {}
    meta = {"lines": 0, "skipped_no_timestamp": 0, "other_partitions": 0,
            "unrecognised": 0, "unrecognised_examples": [], "heartbeats": 0,
            "first_ns": None, "last_ns": None, "tail_incomplete": 0,
            "lcl_mismatch": 0, "onaccept_seq_mismatch": 0,
            "built_old_lines": []}
    cur = new_round()
    last_closed = None
    for raw in lines:
        raw = raw.rstrip("\n")
        if not raw:
            continue
        meta["lines"] += 1
        m = LINE.match(raw)
        if not m:
            meta["skipped_no_timestamp"] += 1
            continue
        ns = ts_ns(m)
        if meta["first_ns"] is None:
            meta["first_ns"] = ns
        meta["last_ns"] = ns
        part, msg = m.group(8), m.group(10)
        if part == "LedgerMaster":
            a = R_ADV.match(msg)
            if a:
                adv.setdefault(int(a.group(1)), ns)
            else:
                meta["unrecognised"] += 1
            continue
        if part == "NetworkOPs":
            s = R_START.match(msg)
            if s:
                n = int(s.group(1))
                cur["ledger"] = n - 1
                if cur["cnf"] is not None and cur["cnf"] != s.group(2):
                    meta["lcl_mismatch"] += 1
                rounds.append(cur)
                last_closed = cur
                cur = new_round(ns, n)
            elif R_HB.match(msg):
                meta["heartbeats"] += 1
                if R_HB_OPEN.search(msg) and last_closed is not None:
                    g = R_HB_AGREE.search(msg)
                    if g and last_closed["close_agree"] is None:
                        last_closed["close_agree"] = int(g.group(1))
                    g = R_HB_RES.search(msg)
                    if g and cur["resolution"] is None:
                        cur["resolution"] = int(g.group(1))
            else:
                meta["unrecognised"] += 1
            continue
        if part != "LedgerConsensus":
            meta["other_partitions"] += 1
            continue
        g = R_PROP.match(msg)
        if g:
            cur["establish_steps"] += 1
            cur["proposers"] = int(g.group(1))
            cur["nw"].append(int(g.group(2)))
            continue
        if msg.startswith(NO_CT):
            cur["ct_no_consensus"] += 1
            continue
        g = R_VOTE.match(msg)
        if g:
            t = int(g.group(2))
            cur["peers"][t] = cur["peers"].get(t, 0) + int(g.group(1))
            continue
        g = R_CLOSED.match(msg)
        if g:
            cur["we_closed"] = int(g.group(1))
            continue
        g = R_OFFSET.match(msg)
        if g:
            cur["offset"], cur["offset_count"] = int(g.group(1)), int(g.group(2))
            continue
        g = R_CONV.match(msg)
        if g:
            cur["accept_ns"] = ns
            continue
        g = R_CNF.match(msg)
        if g:
            cur["cnf"] = g.group(1)
            continue
        if R_POS.match(msg):
            cur["position_changes"] += 1
            continue
        g = R_DISP.match(msg)
        if g:
            cur["disputes_yes" if g.group(1) == "YES" else "disputes_no"] += 1
            continue
        g = R_OLD.match(msg)
        if g:
            cur["built_old"] += 1
            meta["built_old_lines"].append(int(g.group(1)))
            continue
        g = R_ONACC.match(msg)
        if g:
            if last_closed is not None and int(g.group(1)) != last_closed["ledger"]:
                meta["onaccept_seq_mismatch"] += 1
            continue
        if msg.startswith(IGNORED):
            continue
        meta["unrecognised"] += 1
        if len(meta["unrecognised_examples"]) < 5:
            meta["unrecognised_examples"].append(msg[:80])
    if cur["accept_ns"] is not None or cur["establish_steps"] or cur["we_closed"]:
        meta["tail_incomplete"] = 1
    finish(rounds, adv)
    return rounds, meta


def finish(rounds, adv):
    """Derived fields. Times are whole seconds of the network clock."""
    prev = None
    for r in rounds:
        r["has_votes"] = r["we_closed"] is not None
        r["round_ms"] = None
        if r["accept_ns"] is not None and r["start_ns"] is not None:
            r["round_ms"] = (r["accept_ns"] - r["start_ns"]) // 1000000
        r["accept_to_accept_ms"] = None
        if (prev is not None and r["accept_ns"] is not None
                and prev["accept_ns"] is not None
                and r["ledger"] == prev["ledger"] + 1):
            r["accept_to_accept_ms"] = (r["accept_ns"] - prev["accept_ns"]) // 1000000
        v = adv.get(r["ledger"])
        r["validated_after_accept_ms"] = None
        if v is not None and r["accept_ns"] is not None:
            r["validated_after_accept_ms"] = (v - r["accept_ns"]) // 1000000
        if r["has_votes"]:
            tally = dict(r["peers"])
            tally[r["we_closed"]] = tally.get(r["we_closed"], 0) + 1
            r["tally"] = tally
            r["total_votes"] = sum(tally.values())
            r["distinct_times"] = len(tally)
            r["spread_s"] = max(tally) - min(tally)
            top = max(tally.values())
            winners = sorted(t for t, n in tally.items() if n == top)
            r["plurality_time"] = winners[0]          # earliest on a tie
            r["plurality_votes"] = top
            r["tie"] = int(len(winners) > 1)
            r["own_votes"] = tally[r["we_closed"]]
            r["own_with_plurality"] = int(r["own_votes"] == top)
            r["own_minus_plurality_s"] = (
                0 if r["own_with_plurality"] else r["we_closed"] - r["plurality_time"])
            res = r["resolution"]
            r["rounded_distinct"] = (
                None if not res else len({round_close(t, res) for t in tally}))
            r["offset_median_calc"] = offset_median(r["we_closed"], r["peers"])
            r["offset_mean_calc"] = offset_mean(r["we_closed"], r["peers"])
        prev = r


def csv_row(r):
    def b(x):
        return "" if x is None else x
    row = {
        "ledger": r["ledger"],
        "accept_utc": "" if r["accept_ns"] is None else utc_ms(r["accept_ns"]),
        "round_ms": b(r["round_ms"]),
        "accept_to_accept_ms": b(r["accept_to_accept_ms"]),
        "proposers": b(r["proposers"]),
        "establish_steps": r["establish_steps"],
        "nw_last": r["nw"][-1] if r["nw"] else "",
        "ct_no_consensus": r["ct_no_consensus"],
        "position_changes": r["position_changes"],
        "disputes_no": r["disputes_no"], "disputes_yes": r["disputes_yes"],
        "we_closed": b(r["we_closed"]),
        "peer_votes": ";".join("%d:%d" % (t, n) for t, n in sorted(r["peers"].items())),
        "offset": b(r["offset"]), "offset_count": b(r["offset_count"]),
        "close_agree": b(r["close_agree"]), "resolution_s": b(r["resolution"]),
        "validated_after_accept_ms": b(r["validated_after_accept_ms"]),
        "built_old": r["built_old"], "truncated": int(r["truncated"])}
    for k in ("total_votes", "distinct_times", "spread_s", "plurality_time",
              "plurality_votes", "tie", "own_votes", "own_with_plurality",
              "own_minus_plurality_s", "rounded_distinct", "offset_median_calc",
              "offset_mean_calc"):
        row[k] = b(r.get(k))
    return row


def write_rounds(rounds, path):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rounds:
        w.writerow(csv_row(r))
    data = buf.getvalue().encode("utf-8")
    if str(path).endswith(".gz"):
        with open(path, "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(data)
    else:
        with open(path, "wb") as f:
            f.write(data)


# ---------------------------------------------------------------- statistics

def pct(n, d):
    return None if not d else round(100.0 * n / d, 2)


def rank(sorted_vals, q):
    """Nearest-rank percentile: the value at position ceil(q * n), 1-based."""
    n = len(sorted_vals)
    if not n:
        return None
    k = (q * n + 99) // 100          # ceil(q*n/100) with integers, q in percent
    return sorted_vals[max(k, 1) - 1]


def dist(vals):
    s = sorted(vals)
    if not s:
        return {"n": 0, "mean": None, "p50": None, "p90": None, "p99": None,
                "min": None, "max": None}
    return {"n": len(s), "mean": round(sum(s) / len(s), 1), "p50": rank(s, 50),
            "p90": rank(s, 90), "p99": rank(s, 99), "min": s[0], "max": s[-1]}


def counts(vals):
    out = {}
    for v in vals:
        out[v] = out.get(v, 0) + 1
    return {str(k): out[k] for k in sorted(out)}


SHARE_BUCKETS = ["100%", "90% to <100%", "75% to <90%", "50% to <75%", "under 50%"]


def share_bucket(votes, total):
    if votes == total:
        return SHARE_BUCKETS[0]
    if votes * 100 >= 90 * total:
        return SHARE_BUCKETS[1]
    if votes * 100 >= 75 * total:
        return SHARE_BUCKETS[2]
    if votes * 100 >= 50 * total:
        return SHARE_BUCKETS[3]
    return SHARE_BUCKETS[4]


def summarise(rounds, meta):
    used = [r for r in rounds if not r["truncated"]]
    voted = [r for r in used if r["has_votes"]]
    nv = len(voted)
    s = {"input": {
            "lines": meta["lines"],
            "first_line_utc": None if meta["first_ns"] is None else utc_ms(meta["first_ns"]),
            "last_line_utc": None if meta["last_ns"] is None else utc_ms(meta["last_ns"]),
            "heartbeat_lines": meta["heartbeats"],
            "skipped_no_timestamp": meta["skipped_no_timestamp"],
            "other_partitions": meta["other_partitions"],
            "unrecognised": meta["unrecognised"],
            "unrecognised_examples": meta["unrecognised_examples"]},
         "rounds": {
            "records": len(rounds),
            "truncated_at_start": len(rounds) - len(used),
            "tail_incomplete_dropped": meta["tail_incomplete"],
            "used": len(used),
            "with_vote_block": nv,
            "without_vote_block": len(used) - nv,
            "first_ledger": used[0]["ledger"] if used else None,
            "last_ledger": used[-1]["ledger"] if used else None,
            "ledger_gaps": sum(1 for a, b in zip(used, used[1:])
                               if b["ledger"] != a["ledger"] + 1),
            "lcl_mismatch": meta["lcl_mismatch"],
            "onaccept_seq_mismatch": meta["onaccept_seq_mismatch"],
            "built_old_ledgers": meta["built_old_lines"]}}
    s["proposers"] = counts(r["proposers"] for r in used if r["proposers"] is not None)
    s["total_votes"] = counts(r["total_votes"] for r in voted)
    unan = sum(1 for r in voted if r["distinct_times"] == 1)
    s["time_votes"] = {
        "unanimous": unan, "unanimous_pct": pct(unan, nv),
        "split": nv - unan, "split_pct": pct(nv - unan, nv),
        "distinct_times": counts(r["distinct_times"] for r in voted),
        "spread_s": counts(r["spread_s"] for r in voted),
        "ties_for_most_votes": sum(r["tie"] for r in voted)}
    sb = {k: 0 for k in SHARE_BUCKETS}
    for r in voted:
        sb[share_bucket(r["plurality_votes"], r["total_votes"])] += 1
    shares = sorted(r["plurality_votes"] * 10000 // r["total_votes"] for r in voted)
    s["winning_share"] = {
        "buckets": sb,
        "median_pct": None if not shares else rank(shares, 50) / 100.0,
        "p10_pct": None if not shares else rank(shares, 10) / 100.0,
        "min_pct": None if not shares else shares[0] / 100.0,
        "plurality_votes": counts(r["plurality_votes"] for r in voted)}
    own_min = [r for r in voted if not r["own_with_plurality"]]
    s["own_vote"] = {
        "with_plurality": nv - len(own_min),
        "with_plurality_pct": pct(nv - len(own_min), nv),
        "minority": len(own_min), "minority_pct": pct(len(own_min), nv),
        "minority_own_earlier": sum(1 for r in own_min if r["own_minus_plurality_s"] < 0),
        "minority_own_later": sum(1 for r in own_min if r["own_minus_plurality_s"] > 0),
        "own_minus_plurality_s": counts(r["own_minus_plurality_s"] for r in voted),
        "alone_with_own_time": sum(1 for r in voted if r["own_votes"] == 1
                                   and r["total_votes"] > 1)}
    s["offset"] = {
        "values": counts(r["offset"] for r in voted if r["offset"] is not None),
        "equals_median_rule": sum(1 for r in voted if r["offset"] == r["offset_median_calc"]),
        "equals_mean_rule": sum(1 for r in voted if r["offset"] == r["offset_mean_calc"]),
        "rules_differ": sum(1 for r in voted
                            if r["offset_median_calc"] != r["offset_mean_calc"]),
        "count_equals_total_votes": sum(1 for r in voted
                                        if r["offset_count"] == r["total_votes"])}
    dis = [r for r in used if r["ct_no_consensus"] > 0]
    clean = [r for r in used if r["ct_no_consensus"] == 0]

    def timing(group):
        return {"rounds": len(group),
                "accept_to_accept_ms": dist(r["accept_to_accept_ms"] for r in group
                                            if r["accept_to_accept_ms"] is not None),
                "round_ms": dist(r["round_ms"] for r in group if r["round_ms"] is not None)}
    s["close_time_disagreement"] = {
        "rounds_with_line": len(dis), "rounds_with_line_pct": pct(len(dis), len(used)),
        "lines": sum(r["ct_no_consensus"] for r in used),
        "lines_per_round": counts(r["ct_no_consensus"] for r in used),
        "with": timing(dis), "without": timing(clean),
        "by_rounded_distinct": {
            k: {"rounds": len(g), "with_line": sum(1 for r in g if r["ct_no_consensus"])}
            for k, g in sorted(_group(voted, "rounded_distinct").items())},
        "closed_without_agreement": sum(1 for r in used if r["close_agree"] == 0),
        "close_agree_seen": sum(1 for r in used if r["close_agree"] is not None),
        "resolution_s": counts(r["resolution"] for r in used if r["resolution"] is not None)}
    s["establish"] = {
        "steps": counts(r["establish_steps"] for r in used),
        "nw_last": counts(r["nw"][-1] for r in used if r["nw"]),
        "rounds_with_position_change": sum(1 for r in used if r["position_changes"]),
        "position_changes": sum(r["position_changes"] for r in used),
        "rounds_with_dispute": sum(1 for r in used if r["disputes_no"] or r["disputes_yes"]),
        "dispute_lines_no": sum(r["disputes_no"] for r in used),
        "dispute_lines_yes": sum(r["disputes_yes"] for r in used)}
    s["timing_all"] = timing(used)
    s["validated_after_accept_ms"] = dist(
        r["validated_after_accept_ms"] for r in used
        if r["validated_after_accept_ms"] is not None)
    hours = {}
    for r in used:
        if r["accept_ns"] is None:
            continue
        hours.setdefault(utc_ms(r["accept_ns"])[:13], []).append(r)
    s["per_hour"] = []
    for h in sorted(hours):
        g = hours[h]
        gv = [r for r in g if r["has_votes"]]
        a2a = [r["accept_to_accept_ms"] for r in g if r["accept_to_accept_ms"] is not None]
        s["per_hour"].append({
            "hour_utc": h + ":00", "rounds": len(g),
            "split": sum(1 for r in gv if r["distinct_times"] > 1),
            "split_pct": pct(sum(1 for r in gv if r["distinct_times"] > 1), len(gv)),
            "own_minority": sum(1 for r in gv if not r["own_with_plurality"]),
            "ct_disagreement_rounds": sum(1 for r in g if r["ct_no_consensus"]),
            "offset_nonzero": sum(1 for r in gv if r["offset"]),
            "mean_accept_to_accept_ms": None if not a2a else round(sum(a2a) / len(a2a), 1)})
    return s


def _group(rows, key):
    out = {}
    for r in rows:
        out.setdefault(str(r.get(key)), []).append(r)
    return out


# -------------------------------------------------------------------- report

def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(["---"] * len(head)) + "|"]
    for row in rows:
        out.append("| " + " | ".join("-" if c is None else str(c) for c in row) + " |")
    return "\n".join(out)


def count_table(name, d, total):
    return table([name, "rounds", "share"],
                 [(k, v, "%s%%" % pct(v, total)) for k, v in d.items()])


def render(s, source_name):
    r, tv, ws, ov, of = s["rounds"], s["time_votes"], s["winning_share"], s["own_vote"], s["offset"]
    cd, es = s["close_time_disagreement"], s["establish"]
    nv, nu = r["with_vote_block"], r["used"]
    L = []
    A = L.append
    A("# Close-time voting report")
    A("")
    A("Generated by `ctvotes.py parse` from `%s`. Every figure below is computed from that "
      "file; `result.json` holds the same numbers and `rounds.csv.gz` one row per round." % source_name)
    A("")
    A("## Input")
    A("")
    A(table(["item", "value"], [
        ("lines read", s["input"]["lines"]),
        ("first line (UTC)", s["input"]["first_line_utc"]),
        ("last line (UTC)", s["input"]["last_line_utc"]),
        ("round records", r["records"]),
        ("left out: first record, started before the file", r["truncated_at_start"]),
        ("left out: last round, not finished in the file", r["tail_incomplete_dropped"]),
        ("rounds used", nu),
        ("ledgers built", "%s to %s" % (r["first_ledger"], r["last_ledger"])),
        ("gaps in the ledger numbers", r["ledger_gaps"]),
        ("rounds with a time-vote block", nv),
        ("rounds without one", r["without_vote_block"]),
        ("ledger hash differs between 'CNF Val' and the next round's LCL", r["lcl_mismatch"]),
        ("'onAccept ... seq' differs from the ledger number", r["onaccept_seq_mismatch"]),
        ("lines not recognised", s["input"]["unrecognised"]),
        ("lines without a timestamp", s["input"]["skipped_no_timestamp"])]))
    A("")
    A("## What the lines mean")
    A("")
    A("- `We closed at T`: the second (network clock) at which this node closed its open ledger.")
    A("- `N time votes for T`: N proposing peers reported T as the second at which they closed. "
      "These are raw times, before rounding. Below, a round's votes are the peers' plus this "
      "node's own one.")
    A("- `Our close offset is estimated at X (C)`: the node's estimate of the network's close "
      "time minus its own, in whole seconds, from C votes.")
    A("- `Proposers:P nw:W thrV:V thrC:C`: one pass of the close-time vote on *rounded* times; "
      "a time needs V votes to be adopted as this node's position and C to count as agreed.")
    A("- `We have TX consensus but not CT consensus`: the transaction set is agreed but no "
      "rounded close time has C votes yet, so the round waits for another pass.")
    A("")
    A("## Raw close times: unanimous or split")
    A("")
    A(table(["", "rounds", "share"], [
        ("all votes name the same second", tv["unanimous"], "%s%%" % tv["unanimous_pct"]),
        ("votes split over two or more seconds", tv["split"], "%s%%" % tv["split_pct"])]))
    A("")
    A(count_table("distinct seconds named", tv["distinct_times"], nv))
    A("")
    A(count_table("latest minus earliest (s)", tv["spread_s"], nv))
    A("")
    A("Votes per round (peers + own): " + ", ".join(
        "%s votes in %s rounds" % (k, v) for k, v in s["total_votes"].items()) + ".")
    A("")
    A("## Share of the most-named second")
    A("")
    A(count_table("share of votes", ws["buckets"], nv))
    A("")
    A("Median share %s%%, 10th percentile %s%%, lowest %s%%. Rounds where two seconds tie "
      "for the most votes: %s (the earlier one is taken as the most-named)."
      % (ws["median_pct"], ws["p10_pct"], ws["min_pct"], tv["ties_for_most_votes"]))
    A("")
    A("## This node's own close time")
    A("")
    A(table(["", "rounds", "share"], [
        ("own second is the most-named one", ov["with_plurality"], "%s%%" % ov["with_plurality_pct"]),
        ("own second is in the minority", ov["minority"], "%s%%" % ov["minority_pct"]),
        ("... own earlier than the most-named", ov["minority_own_earlier"],
         "%s%%" % pct(ov["minority_own_earlier"], nv)),
        ("... own later than the most-named", ov["minority_own_later"],
         "%s%%" % pct(ov["minority_own_later"], nv)),
        ("no peer named this node's second", ov["alone_with_own_time"],
         "%s%%" % pct(ov["alone_with_own_time"], nv))]))
    A("")
    A(count_table("own minus most-named (s)", ov["own_minus_plurality_s"], nv))
    A("")
    A("## Close offset")
    A("")
    A(count_table("offset (s)", of["values"], nv))
    A("")
    A("Recomputed from the votes of each round: the logged offset equals the lower weighted "
      "median of all votes minus the own time in %s of %s rounds, and the rounded mean minus "
      "the own time in %s of %s. The two rules give different values in %s rounds. The count "
      "in brackets equals peers + 1 in %s of %s rounds."
      % (of["equals_median_rule"], nv, of["equals_mean_rule"], nv, of["rules_differ"],
         of["count_equals_total_votes"], nv))
    A("")
    A("## Close-time disagreement and what it costs")
    A("")
    A("Rounds with at least one `We have TX consensus but not CT consensus` line: **%s of %s "
      "(%s%%)**, %s lines in all." % (cd["rounds_with_line"], nu, cd["rounds_with_line_pct"], cd["lines"]))
    A("")
    A(count_table("such lines in the round", cd["lines_per_round"], nu))
    A("")

    def trow(label, t, key):
        d = t[key]
        return (label, d["n"], d["mean"], d["p50"], d["p90"], d["p99"], d["max"])
    A("Milliseconds from one round's `Converge cutoff` line to the next (rounds whose "
      "predecessor built the ledger before):")
    A("")
    A(table(["rounds", "n", "mean", "median", "p90", "p99", "max"], [
        trow("without the line", cd["without"], "accept_to_accept_ms"),
        trow("with the line", cd["with"], "accept_to_accept_ms"),
        trow("all", s["timing_all"], "accept_to_accept_ms")]))
    A("")
    A("Milliseconds from the round's start (`Consensus time for #N`) to its `Converge cutoff`:")
    A("")
    A(table(["rounds", "n", "mean", "median", "p90", "p99", "max"], [
        trow("without the line", cd["without"], "round_ms"),
        trow("with the line", cd["with"], "round_ms"),
        trow("all", s["timing_all"], "round_ms")]))
    A("")
    A("Percentiles are nearest-rank (the value at position ceil(q x n)); the median is the 50th.")
    A("")
    A("Raw votes rounded to the close-time resolution (%s): how many different rounded times a "
      "round's votes fall on, and how many of those rounds had the line."
      % ", ".join("%s s in %s rounds" % (k, v) for k, v in cd["resolution_s"].items()))
    A("")
    A(table(["different rounded times", "rounds", "with the line"],
            [(k, v["rounds"], v["with_line"]) for k, v in cd["by_rounded_distinct"].items()]))
    A("")
    A("Ledgers closed without close-time agreement (`previous closeAgree: 0` in the next "
      "round's heartbeat): **%s** of %s rounds for which the flag was seen."
      % (cd["closed_without_agreement"], cd["close_agree_seen"]))
    A("")
    A("## Establish passes, position changes, disputes")
    A("")
    A(count_table("`Proposers:` lines in the round", es["steps"], nu))
    A("")
    A(count_table("`nw` of the last pass", es["nw_last"], nu))
    A("")
    A("Rounds with a `Position change` line: %s (%s lines). Rounds with a disputed "
      "transaction line: %s (%s `No change (NO)`, %s `No change (YES)`)."
      % (es["rounds_with_position_change"], es["position_changes"],
         es["rounds_with_dispute"], es["dispute_lines_no"], es["dispute_lines_yes"]))
    A("")
    A("Proposers seen in the last pass: " + ", ".join(
        "%s in %s rounds" % (k, v) for k, v in s["proposers"].items()) + ".")
    A("")
    v = s["validated_after_accept_ms"]
    A("`Advancing accepted ledger` (quorum of validations seen) after `Converge cutoff` for "
      "the same ledger, in ms: n %s, median %s, p90 %s, p99 %s, min %s, max %s. Ledgers this "
      "node finished building only after they were already accepted (`Consensus built old "
      "ledger`): %s."
      % (v["n"], v["p50"], v["p90"], v["p99"], v["min"], v["max"],
         ", ".join(str(x) for x in r["built_old_ledgers"]) or "none"))
    A("")
    A("## Per hour")
    A("")
    A(table(["hour (UTC)", "rounds", "split votes", "split %", "own in minority",
             "rounds with CT disagreement", "offset not 0", "mean ms accept to accept"],
            [(h["hour_utc"], h["rounds"], h["split"], h["split_pct"], h["own_minority"],
              h["ct_disagreement_rounds"], h["offset_nonzero"], h["mean_accept_to_accept_ms"])
             for h in s["per_hour"]]))
    A("")
    return "\n".join(L)


def run_parse(a):
    with open_text(a.events) as f:
        rounds, meta = parse_lines(f)
    s = summarise(rounds, meta)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=1, sort_keys=True)
            f.write("\n")
    if a.rounds:
        write_rounds(rounds, a.rounds)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(render(s, a.name or a.events.split("/")[-1]))
    t, c = s["time_votes"], s["close_time_disagreement"]
    print("rounds used %d, with votes %d, split %d, own minority %d, CT-disagreement rounds %d"
          % (s["rounds"]["used"], s["rounds"]["with_vote_block"], t["split"],
             s["own_vote"]["minority"], c["rounds_with_line"]))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd")
    q = sub.add_parser("parse")
    q.add_argument("events")
    q.add_argument("--json")
    q.add_argument("--rounds")
    q.add_argument("--report")
    q.add_argument("--name", help="input name to print in the report")
    a = p.parse_args(argv)
    if a.cmd == "parse":
        return run_parse(a)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
