#!/usr/bin/env python3
"""val_arrival.py: how quickly each validator's validations reach one node.

Reads a postfiatd debug.log (one pass, read-only) and reports, per validator, how long
after the node's own validation that validator's validation was recorded, and per round
how long the node waited for the "Advancing accepted ledger" (quorum) line.

  extract   debug.log -> small events file (validator keys shortened, nothing else kept)
  report    events file -> result.json and REPORT.md
  check     recompute everything from the events file and compare with result.json / REPORT.md
  selftest  hand-worked fixture, one line per check, with negative controls

Python standard library only. The log is opened for reading; nothing is written except the
files named with --out. No network, no RPC call.

Log lines used (postfiatd 1.0.9, default log level):
  Validations:NFO RCLValidations: Recording vote with master key: <key> -> Account: <account>
  LedgerConsensus:NFO CNF Val <ledger hash>          (the node's own validation; follows its own vote line)
  LedgerMaster:NFO Advancing accepted ledger to <seq> with >= <quorum> validations
  NetworkOPs:NFO Consensus time for #<seq> with LCL <ledger hash>
The vote lines carry no ledger number, so a vote is given to a round by its time; the rule
is in assign() below and in the report. The quorum line is matched by ledger number.
"""
import argparse
import bisect
import calendar
import collections
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tempfile

VERSION = 1
B58 = "1-9A-HJ-NP-Za-km-z"
MONTHS = {m: i + 1 for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
TS = r"(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{1,9}) UTC "
RE_VOTE = re.compile("^" + TS + r"Validations:NFO RCLValidations: Recording vote with "
                     r"master key: (n[" + B58 + r"]{40,60}) -> Account: \S+\s*$")
RE_CNF = re.compile("^" + TS + r"LedgerConsensus:NFO CNF Val [0-9A-F]{64}\s*$")
RE_QUO = re.compile("^" + TS + r"LedgerMaster:NFO Advancing accepted ledger to (\d+) "
                    r"with >= (\d+) validations\s*$")
RE_CON = re.compile("^" + TS + r"NetworkOPs:NFO Consensus time for #(\d+) with LCL "
                    r"[0-9A-F]{64}\s*$")
RE_TS = re.compile("^" + TS)
HIST = [(None, 0), (0, 250), (250, 500), (500, 750), (750, 1000), (1000, 1500), (1500, None)]


class Bad(Exception):
    pass


# ---------- small helpers ----------

def ts_ns(g):
    """Seven regex groups (year, month name, day, h, m, s, fraction) -> ns since 1970 UTC."""
    y, mon, d, h, mi, s, frac = g[:7]
    sec = calendar.timegm((int(y), MONTHS[mon], int(d), int(h), int(mi), int(s)))
    return sec * 10**9 + int(frac.ljust(9, "0"))


def iso(ns):
    import time
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ns // 10**9)) + " UTC"


def make_labels(keys, head=5, tail=3):
    """Short labels (first characters .. last three); the head grows until all differ."""
    keys = sorted(set(keys))
    while True:
        lab = {k: (k[:head] + ".." + k[-tail:] if len(k) > head + tail + 2 else k) for k in keys}
        if len(set(lab.values())) == len(keys) or head > 40:
            return lab
        head += 1


def median_int(values):
    """Median of integers; for an even count the mean of the two middle values, rounded down."""
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) // 2


def p95(values):
    """95th percentile, nearest rank: the value at position ceil(0.95 * n), counted from 1."""
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    return v[(95 * n + 99) // 100 - 1]


def ms(ns):
    """Integer ns -> text in ms with one decimal, rounded half up on the magnitude."""
    if ns is None:
        return "-"
    sign = "-" if ns < 0 else ""
    t = (abs(ns) + 50000) // 100000
    return "%s%d.%d" % (sign, t // 10, t % 10)


def pct(part, whole):
    if not whole:
        return "-"
    t = (part * 1000 + whole // 2) // whole
    return "%d.%d%%" % (t // 10, t % 10)


def spread(values):
    v = sorted(values)
    if not v:
        return {"n": 0, "min": None, "median": None, "p95": None, "max": None}
    return {"n": len(v), "min": v[0], "median": median_int(v), "p95": p95(v), "max": v[-1]}


# ---------- extract ----------

def parse_log(lines):
    """Iterable of text lines -> (events, counts). Events hold full keys; never written out."""
    ev = []          # (t, kind, a, b)   kind V: a=key   Q: a=seq, b=quorum   C: a=seq
    c = collections.Counter()
    first = last = None
    prev_vote_key = None
    before_cnf = collections.Counter()
    for line in lines:
        c["lines"] += 1
        m = RE_TS.match(line)
        if m:
            t = ts_ns(m.groups())
            if first is None:
                first = t
            last = t
        key_here = None
        if "Recording vote" in line:
            m = RE_VOTE.match(line)
            if m:
                key_here = m.group(8)
                ev.append((ts_ns(m.groups()), "V", key_here, 0))
                c["vote_lines"] += 1
            else:
                c["vote_like_lines_not_matched"] += 1
        elif "CNF Val" in line:
            if RE_CNF.match(line):
                c["own_validation_lines"] += 1
                if prev_vote_key:
                    before_cnf[prev_vote_key] += 1
        elif "Advancing accepted ledger" in line:
            m = RE_QUO.match(line)
            if m:
                ev.append((ts_ns(m.groups()), "Q", int(m.group(8)), int(m.group(9))))
                c["quorum_lines"] += 1
        elif "Consensus time for #" in line:
            m = RE_CON.match(line)
            if m:
                ev.append((ts_ns(m.groups()), "C", int(m.group(8)), 0))
                c["consensus_time_lines"] += 1
        prev_vote_key = key_here
    if not c["own_validation_lines"]:
        raise Bad("no 'CNF Val' line: the log has no validation by this node "
                  "(is it a validator, and is this the right file?)")
    own, hits = before_cnf.most_common(1)[0] if before_cnf else (None, 0)
    if hits * 10 < c["own_validation_lines"] * 9:
        raise Bad("cannot tell which key is this node's: a vote line comes directly before "
                  "only %d of %d 'CNF Val' lines" % (hits, c["own_validation_lines"]))
    c["own_validation_lines_after_own_vote"] = hits
    return ev, dict(c), own, first, last


def build_events(ev, counts, own, first, last, sha256=None, size=None):
    """Full-key events -> the dict written to the events file (labels only)."""
    lab = make_labels([e[2] for e in ev if e[1] == "V"])
    labels = sorted(lab.values())
    idx = {l: i for i, l in enumerate(labels)}
    t0 = first
    rows = []
    for t, kind, a, b in sorted(ev, key=lambda e: (e[0], e[1], str(e[2]))):
        if kind == "V":
            rows.append((t - t0, "V", idx[lab[a]], 0))
        else:
            rows.append((t - t0, kind, a, b))
    meta = {"format": "val-arrival events", "version": VERSION, "t0_ns": t0,
            "first_line": iso(first), "last_line": iso(last),
            "span_ns": last - first, "counts": counts, "labels": labels,
            "own": lab[own], "log_sha256": sha256, "log_bytes": size}
    return {"meta": meta, "rows": rows}


def dump_events(e):
    out = ["# val-arrival events v%d: time in ns after the first log line, then "
           "V <validator number> | Q <ledger> <quorum> | C <ledger>" % VERSION,
           "# meta " + json.dumps(e["meta"], sort_keys=True)]
    for t, kind, a, b in e["rows"]:
        out.append("%d %s %d" % (t, kind, a) + (" %d" % b if kind == "Q" else ""))
    return ("\n".join(out) + "\n").encode()


def write_bytes(path, data):
    if path.endswith(".gz"):
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as g:
            g.write(data)
        data = buf.getvalue()
    with open(path, "wb") as f:
        f.write(data)


def read_bytes(path):
    with open(path, "rb") as f:
        data = f.read()
    return gzip.decompress(data) if path.endswith(".gz") else data


def load_events(data):
    lines = data.decode().splitlines()
    if len(lines) < 2 or not lines[1].startswith("# meta "):
        raise Bad("not an events file")
    meta = json.loads(lines[1][7:])
    rows = []
    for ln in lines[2:]:
        p = ln.split()
        if len(p) < 3 or p[1] not in ("V", "Q", "C"):
            raise Bad("bad events line: %r" % ln)
        rows.append((int(p[0]), p[1], int(p[2]), int(p[3]) if len(p) > 3 else 0))
    return {"meta": meta, "rows": rows}


def extract_file(path):
    h = hashlib.sha256()
    size = [0]

    def lines():
        with open(path, "rb") as f:
            for raw in f:
                h.update(raw)
                size[0] += len(raw)
                yield raw.decode("utf-8", "replace").rstrip("\n")
    ev, counts, own, first, last = parse_log(lines())
    return build_events(ev, counts, own, first, last, h.hexdigest(), size[0])


# ---------- analyse ----------

def assign(V, own, gap_ns):
    """Give every vote a round. V is a time-ordered list of (time, validator number).
    Round k is the node's k-th own vote. Votes are first split into bursts wherever no vote
    was recorded for gap_ns. A vote in the same burst as exactly one neighbouring own vote
    belongs to that round. Any other vote (a straggler between two bursts) goes to the round
    before it if that round has no vote from this validator yet, else to the round after it
    on the same condition, else it stays unplaced (-1; counted apart when it lies before the
    first or after the last own vote, where the file cuts a round)."""
    cl, c = [], 0
    for i, (t, v) in enumerate(V):
        if i and t - V[i - 1][0] >= gap_ns:
            c += 1
        cl.append(c)
    anchors = [i for i, (t, v) in enumerate(V) if v == own]
    n = len(anchors)
    rnd = [None] * len(V)
    for k, i in enumerate(anchors):
        rnd[i] = k
    have = [set() for _ in range(n)]
    how = collections.Counter()
    later = []
    for i, (t, v) in enumerate(V):
        if v == own:
            continue
        kp = bisect.bisect_right(anchors, i) - 1
        kn = kp + 1
        p_ok = kp >= 0 and cl[anchors[kp]] == cl[i]
        n_ok = kn < n and cl[anchors[kn]] == cl[i]
        if p_ok != n_ok:
            k = kp if p_ok else kn
            rnd[i] = k
            have[k].add(v)
            how["same_burst_as_own_vote"] += 1
        else:
            later.append((i, kp, kn))
    for i, kp, kn in later:
        v = V[i][1]
        if kp >= 0 and v not in have[kp]:
            rnd[i] = kp
            have[kp].add(v)
            how["straggler_to_round_before"] += 1
        elif kn < n and v not in have[kn]:
            rnd[i] = kn
            have[kn].add(v)
            how["straggler_to_round_after"] += 1
        else:
            rnd[i] = -1
            how["outside_first_and_last_round" if kp < 0 or kn >= n else "unplaced"] += 1
    for key in ("same_burst_as_own_vote", "straggler_to_round_before", "straggler_to_round_after",
                "outside_first_and_last_round", "unplaced"):
        how.setdefault(key, 0)
    return anchors, rnd, dict(how), c + 1


def analyse(e, gap_ms=500):
    meta, rows = e["meta"], e["rows"]
    labels = meta["labels"]
    own = labels.index(meta["own"])
    V = [(t, a) for t, k, a, b in rows if k == "V"]
    anchors, rnd, how, bursts = assign(V, own, gap_ms * 10**6)
    n = len(anchors)
    if n < 3:
        raise Bad("fewer than three validations by this node: no complete round")
    A = [V[i][0] for i in anchors]
    lo, hi = 1, n - 2                            # first and last round may be cut by the file's edges
    nr = hi - lo + 1
    sens = {}
    for g in (gap_ms - 100, gap_ms + 100):
        if g > 0:
            other = assign(V, own, g * 10**6)[1]
            sens[str(g)] = sum(1 for x, y in zip(rnd, other) if x != y)

    led = [None] * n                             # ledger each round validates, from the line after the own vote
    for t, k, a, b in rows:
        if k == "C":
            j = bisect.bisect_right(A, t) - 1
            if j >= 0 and led[j] is None:
                led[j] = a - 1
    qtime, q_dup = {}, 0
    qval = {}
    for t, k, a, b in rows:
        if k == "Q":
            if a in qtime:
                q_dup += 1
            else:
                qtime[a], qval[a] = t, b

    votes = [collections.defaultdict(list) for _ in range(n)]
    edge_votes = 0
    for (t, v), k in zip(V, rnd):
        if k is None or k < 0:
            continue
        if v != own:
            if lo <= k <= hi:
                votes[k][v].append(t)
            else:
                edge_votes += 1
    per = {i: {"votes": 0, "rounds_with_vote": 0, "dup_rounds": 0, "early": 0, "after_quorum": 0,
               "rounds_with_quorum": 0, "delays": [], "first": [], "pos": []} for i in range(len(labels))}
    q_lat, q_votes, q_vals = [], collections.Counter(), collections.Counter()
    lengths, widths, own_first = [], [], []
    no_led = no_q = step_ok = step_bad = once = 0
    for k in range(lo, hi + 1):
        lengths.append(A[k + 1] - A[k])
        votes[k][own].append(A[k])
        tq = None
        if led[k] is None:
            no_led += 1
        elif led[k] not in qtime:
            no_q += 1
        else:
            tq = qtime[led[k]]
            q_lat.append(tq - A[k])
            q_vals[qval[led[k]]] += 1
        if led[k] is not None and led[k + 1] is not None and led[k + 1] == led[k] + 1:
            step_ok += 1
        else:
            step_bad += 1
        firsts = sorted((min(ts), v) for v, ts in votes[k].items())
        t_first = firsts[0][0]
        t_last = max(max(ts) for ts in votes[k].values())
        widths.append(t_last - t_first)
        if len(firsts) == len(labels) and all(len(ts) == 1 for ts in votes[k].values()):
            once += 1
        at_q = 0
        for pos, (t, v) in enumerate(firsts, 1):
            p = per[v]
            p["rounds_with_vote"] += 1
            p["votes"] += len(votes[k][v])
            if len(votes[k][v]) > 1:
                p["dup_rounds"] += 1
            d = t - A[k]
            p["delays"].append(d)
            p["first"].append(t - t_first)
            p["pos"].append(pos)
            if d < 0:
                p["early"] += 1
            if tq is not None:
                p["rounds_with_quorum"] += 1
                if t > tq:
                    p["after_quorum"] += 1
                else:
                    at_q += 1
        if tq is not None:
            q_votes[at_q] += 1

    vals = []
    for i, p in per.items():
        pos = sorted(p["pos"])
        common = collections.Counter(pos).most_common()
        best = min((x for x, cnt in common if cnt == common[0][1]), default=None)
        mp2 = None                                # median position times two (so .5 stays exact)
        if pos:
            m = len(pos)
            mp2 = 2 * pos[m // 2] if m % 2 else pos[m // 2 - 1] + pos[m // 2]
        vals.append({"validator": labels[i], "this_node": i == own, "votes": p["votes"],
                     "rounds_with_vote": p["rounds_with_vote"],
                     "rounds_without_vote": nr - p["rounds_with_vote"],
                     "rounds_with_more_than_one_vote": p["dup_rounds"],
                     "votes_before_own_validation": p["early"],
                     "delay_ns": spread(p["delays"]),
                     "after_first_vote_ns": spread(p["first"]),
                     "median_position_x2": mp2, "most_common_position": best,
                     "after_quorum": p["after_quorum"],
                     "rounds_with_quorum_line": p["rounds_with_quorum"]})
    vals.sort(key=lambda r: (r["delay_ns"]["median"] is None, r["delay_ns"]["median"] or 0,
                             r["validator"]))
    hist = []
    for a, b in HIST:
        hist.append({"from_ms": a, "to_ms": b, "rounds": sum(
            1 for x in q_lat if (a is None or x >= a * 10**6) and (b is None or x < b * 10**6))})
    return {
        "tool": "val_arrival.py", "version": VERSION, "silence_ms": gap_ms,
        "source": {k: meta[k] for k in ("first_line", "last_line", "span_ns", "counts",
                                        "log_sha256", "log_bytes")},
        "own_validator": meta["own"], "validators_seen": len(labels),
        "own_validations": n, "rounds_in_statistics": nr, "bursts": bursts,
        "placement_all_votes": how, "votes_in_the_two_edge_rounds": edge_votes,
        "votes_placed_differently_with_other_silence_ms": sens,
        "rounds_where_every_validator_voted_exactly_once": once,
        "round_length_ns": spread(lengths), "first_to_last_vote_ns": spread(widths),
        "quorum": {"rounds_with_quorum_line": len(q_lat), "rounds_without_ledger_number": no_led,
                   "rounds_without_quorum_line": no_q, "repeated_quorum_lines": q_dup,
                   "latency_ns": spread(q_lat), "quorum_line_before_own_validation": sum(1 for x in q_lat if x < 0),
                   "histogram": hist,
                   "quorum_values": {str(k): v for k, v in sorted(q_vals.items())},
                   "votes_recorded_up_to_quorum_line": {str(k): v for k, v in sorted(q_votes.items())},
                   "next_round_is_next_ledger": step_ok, "next_round_is_not_next_ledger_or_unknown": step_bad},
        "validators": vals,
    }


def pos_text(x2):
    if x2 is None:
        return "-"
    return str(x2 // 2) if x2 % 2 == 0 else "%d.5" % (x2 // 2)


def render(r):
    s, q, v = r["source"], r["quorum"], r["validators"]
    nr = r["rounds_in_statistics"]
    pl = r["placement_all_votes"]
    L = []
    A = L.append
    A("# Validation arrival timing, seen from one validator")
    A("")
    A("Made by `val_arrival.py report` (version %d) from `events.txt.gz`. Every number below "
      "can be recomputed with `val_arrival.py check`." % r["version"])
    A("")
    A("## What was read")
    A("")
    A("| | |")
    A("| --- | --- |")
    A("| Log file | one postfiatd `debug.log`, %s bytes, SHA-256 `%s` |" % (s["log_bytes"], s["log_sha256"]))
    tm = s["span_ns"] // (6 * 10**9)
    A("| First and last line | %s to %s (%d.%d minutes) |" % (s["first_line"], s["last_line"], tm // 10, tm % 10))
    c = s["counts"]
    A("| Lines read | %d |" % c.get("lines", 0))
    A("| Vote lines (`Recording vote with master key`) | %d |" % c.get("vote_lines", 0))
    A("| Own validation lines (`CNF Val`) | %d, of which %d come directly after a vote line of one key: that key is this node (`%s`) |" % (
        c.get("own_validation_lines", 0), c.get("own_validation_lines_after_own_vote", 0), r["own_validator"]))
    A("| Quorum lines (`Advancing accepted ledger`) | %d |" % c.get("quorum_lines", 0))
    A("| Vote-like lines that did not match the pattern | %d |" % c.get("vote_like_lines_not_matched", 0))
    A("| Validators seen | %d (this node and %d others) |" % (r["validators_seen"], r["validators_seen"] - 1))
    A("")
    A("## How votes were given to rounds")
    A("")
    A("The vote lines carry no ledger number. A round is one vote by this node (%d in the file). "
      "Votes come in bursts, one per ledger, so the file is cut wherever no vote was recorded for "
      "%d ms (%d bursts). A vote in the same burst as one own vote belongs to that round. A vote "
      "outside such a burst (a straggler) goes to the round before it if that round has no vote "
      "from this validator yet, otherwise to the round after it on the same condition." % (
          r["own_validations"], r["silence_ms"], r["bursts"]))
    A("")
    A("| Other validators' votes | Count |")
    A("| --- | --- |")
    A("| In the same burst as an own vote | %d |" % pl["same_burst_as_own_vote"])
    A("| Straggler, given to the round before | %d |" % pl["straggler_to_round_before"])
    A("| Straggler, given to the round after | %d |" % pl["straggler_to_round_after"])
    A("| Not placed, before the first or after the last own vote (a round cut by the file's edge) | %d |" % pl["outside_first_and_last_round"])
    A("| Not placed, between two rounds that both already had this validator's vote | %d |" % pl["unplaced"])
    A("")
    A("- The first and the last round can be cut by the file's edges and are left out: %d rounds "
      "are in the statistics, %d votes belong to the two edge rounds." % (nr, r["votes_in_the_two_edge_rounds"]))
    A("- Rounds in which every one of the %d validators has exactly one vote: %d of %d." % (
        r["validators_seen"], r["rounds_where_every_validator_voted_exactly_once"], nr))
    A("- Votes that land in a different round when the silence is set to %s: %s." % (
        " or ".join("%s ms" % k for k in sorted(r["votes_placed_differently_with_other_silence_ms"], key=int)),
        ", ".join(str(r["votes_placed_differently_with_other_silence_ms"][k])
                  for k in sorted(r["votes_placed_differently_with_other_silence_ms"], key=int))))
    A("- The ledger a round belongs to is read from the `Consensus time for #` line after the own vote, "
      "and the quorum line is matched by that ledger number, not by time. The next round is the next "
      "ledger in %d of %d rounds." % (q["next_round_is_next_ledger"], nr))
    A("")
    A("## Rounds")
    A("")
    A("| | count | shortest | median | 95th percentile | longest |")
    A("| --- | --- | --- | --- | --- | --- |")
    for name, d in (("Round length: own vote to next own vote (ms)", r["round_length_ns"]),
                    ("First to last vote of a round (ms)", r["first_to_last_vote_ns"]),
                    ("Own validation to quorum line (ms)", q["latency_ns"])):
        A("| %s | %d | %s | %s | %s | %s |" % (name, d["n"], ms(d["min"]), ms(d["median"]), ms(d["p95"]), ms(d["max"])))
    A("")
    A("- Rounds with a quorum line for their ledger: %d of %d (no ledger number: %d, no quorum line: %d; quorum lines repeated for a ledger: %d)." % (
        q["rounds_with_quorum_line"], nr, q["rounds_without_ledger_number"], q["rounds_without_quorum_line"], q["repeated_quorum_lines"]))
    A("- The quorum line came before this node's own validation in %d of %d rounds (time below zero)." % (
        q["quorum_line_before_own_validation"], q["rounds_with_quorum_line"]))
    A("- Quorum named in those lines: %s." % ", ".join(
        "%s validations: %d rounds" % kv for kv in q["quorum_values"].items()))
    A("- Votes recorded up to the quorum line, own vote included if it was in by then: %s." % ", ".join(
        "%s votes: %d rounds" % kv for kv in q["votes_recorded_up_to_quorum_line"].items()))
    A("")
    A("Own validation to quorum line, by size:")
    A("")
    A("| Time | Rounds | Share |")
    A("| --- | --- | --- |")
    for h in q["histogram"]:
        if h["from_ms"] is None:
            name = "below %d ms (quorum line first)" % h["to_ms"]
        elif h["to_ms"] is None:
            name = "%d ms or more" % h["from_ms"]
        else:
            name = "%d to under %d ms" % (h["from_ms"], h["to_ms"])
        A("| %s | %d | %s |" % (name, h["rounds"], pct(h["rounds"], q["latency_ns"]["n"])))
    A("")
    A("## Per validator")
    A("")
    A("Sorted by median delay. **Delay** is the time from this node's own validation to the line that "
      "records the validator's vote; below zero means the vote was recorded before this node validated. "
      "**After first** is the time after the first vote of the round, whoever cast it. **Position** is "
      "the order of arrival among all %d validators (1 = first). **After quorum** counts rounds where "
      "the vote was recorded after the quorum line." % r["validators_seen"])
    A("")
    A("| Validator | Votes | Rounds with no vote | Rounds with 2+ votes | Before own validation | Median delay (ms) | 95th pct delay (ms) | Min (ms) | Max (ms) | Median after first (ms) | 95th pct after first (ms) | Median position | Most common position | After quorum |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for x in v:
        d, f = x["delay_ns"], x["after_first_vote_ns"]
        A("| `%s`%s | %d | %d | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %d of %d (%s) |" % (
            x["validator"], " (this node)" if x["this_node"] else "", x["votes"], x["rounds_without_vote"],
            x["rounds_with_more_than_one_vote"], x["votes_before_own_validation"],
            ms(d["median"]), ms(d["p95"]), ms(d["min"]), ms(d["max"]), ms(f["median"]), ms(f["p95"]),
            pos_text(x["median_position_x2"]), x["most_common_position"] if x["most_common_position"] else "-",
            x["after_quorum"], x["rounds_with_quorum_line"], pct(x["after_quorum"], x["rounds_with_quorum_line"])))
    A("")
    others = [x for x in v if not x["this_node"] and x["delay_ns"]["n"]]
    me = [x for x in v if x["this_node"]]
    if others:
        fast, slow = others[0], others[-1]
        A("- Fastest other validator by median delay: `%s` at %s ms. Slowest: `%s` at %s ms." % (
            fast["validator"], ms(fast["delay_ns"]["median"]), slow["validator"], ms(slow["delay_ns"]["median"])))
    if me:
        A("- This node's own vote: median position %s of %d, median %s ms after the round's first vote, after the quorum line in %d of %d rounds." % (
            pos_text(me[0]["median_position_x2"]), r["validators_seen"], ms(me[0]["after_first_vote_ns"]["median"]),
            me[0]["after_quorum"], me[0]["rounds_with_quorum_line"]))
    ot = [x for x in v if not x["this_node"]]
    A("- Other validators with a median delay below zero (usually recorded before this node validates): %d of %d." % (
        sum(1 for x in others if x["delay_ns"]["median"] < 0), len(ot)))
    A("- Other validators with at least one round without a vote: %d of %d. Rounds without a vote, all of them together: %d." % (
        sum(1 for x in ot if x["rounds_without_vote"]), len(ot), sum(x["rounds_without_vote"] for x in ot)))
    A("- Other validators whose vote came after the quorum line in more than half of the rounds: %d of %d." % (
        sum(1 for x in ot if 2 * x["after_quorum"] > x["rounds_with_quorum_line"]), len(ot)))
    A("- Other validators with a 95th-percentile delay of 1,000 ms or more: %d of %d." % (
        sum(1 for x in others if x["delay_ns"]["p95"] >= 10**9), len(ot)))
    A("")
    A("## Limits")
    A("")
    A("- **One vantage point.** The times are what this one node saw. They add the other validator's "
      "own speed, the network path between the two and this node's own processing. A validator that "
      "is slow here can be fast as seen from somewhere else.")
    A("- **Delay is measured from this node's own validation.** It is not the age of the vote. It moves "
      "with the moment this node itself validates, which changes from round to round. The \"after "
      "first\" columns do not depend on that moment, but they depend on whoever was first.")
    A("- **Votes are given to rounds by time.** The rule is described above. A vote that arrives a "
      "whole round late could be counted for the wrong round. The straggler counts, the rounds where "
      "everyone voted exactly once and the count for other silence settings show how much room there is for that.")
    A("- **One host clock.** All times come from the log's own timestamps, so clock error against "
      "real time does not matter, but the times are when the node wrote the line, not when the "
      "packet arrived.")
    A("- **The log line is specific to postfiatd.** The tool counts a vote whenever the node writes "
      "`Recording vote with master key`; it does not check signatures, which ledger the vote was for, "
      "or whether the key is on the UNL. A round without a vote means no such line, not proof that the validator was down.")
    A("- **One log file.** The result covers only the time span named at the top.")
    A("")
    A("Validator keys are shortened (first characters .. last three). The account named on each "
      "vote line is not read. No IP addresses are read or stored.")
    return "\n".join(L) + "\n"


def result_bytes(r):
    return (json.dumps(r, indent=1, sort_keys=True) + "\n").encode()


def check(e, result_data, report_data, out=print):
    bad = 0

    def line(ok, name, detail=""):
        nonlocal bad
        if not ok:
            bad += 1
        out("%s  %s%s" % ("ok  " if ok else "FAIL", name, (" (" + detail + ")") if detail else ""))
    old = json.loads(result_data.decode())
    r = analyse(e, old.get("silence_ms", 500))
    line(result_bytes(r) == result_data, "result.json equals a fresh computation from the events file")
    if report_data is not None:
        line(render(r).encode() == report_data, "REPORT.md equals a fresh rendering")
    rows, meta = e["rows"], e["meta"]
    nv = sum(1 for x in rows if x[1] == "V")
    line(nv == meta["counts"].get("vote_lines"), "vote rows equal vote lines counted in the log", str(nv))
    pl = r["placement_all_votes"]
    line(sum(pl.values()) + r["own_validations"] == nv,
         "every vote row is an own vote, placed by one of the three rules, or counted as not placed",
         "%d + %d = %d" % (sum(pl.values()), r["own_validations"], nv))
    counted = sum(x["votes"] for x in r["validators"]) + r["votes_in_the_two_edge_rounds"] + pl["unplaced"] \
        + pl["outside_first_and_last_round"] + 2
    line(counted == nv, "votes in the table + edge rounds + not placed + the two edge own votes equal all vote rows",
         "%d = %d" % (counted, nv))
    line(all(x["rounds_with_vote"] + x["rounds_without_vote"] == r["rounds_in_statistics"] for x in r["validators"]),
         "rounds with and without a vote add up to the round count for every validator")
    line(sum(h["rounds"] for h in r["quorum"]["histogram"]) == r["quorum"]["latency_ns"]["n"],
         "histogram rows add up to the rounds with a quorum line")
    line(all(t1[0] <= t2[0] for t1, t2 in zip(rows, rows[1:])), "event times never go backwards")
    blob = json.dumps(meta) + (report_data or b"").decode()
    line(not re.search("n[" + B58 + "]{40,}", blob), "no full validator key in the events header or the report")
    line(not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", blob), "no IPv4 address in the events header or the report")
    return bad


# ---------- self-test ----------

K_OWN = "nHB" + "o" * 46 + "wn1"
K_A = "nHB" + "a" * 46 + "AA1"
K_B = "nHB" + "b" * 46 + "BB2"
K_C = "nHB" + "c" * 46 + "CC3"
HASH = "AB" * 32


def fx_time(ns):
    sec, frac = divmod(ns, 10**9)
    return "2026-Jan-01 00:%02d:%02d.%09d UTC " % (sec // 60, sec % 60, frac)


def fixture(own_cnf=True):
    """Hand-worked log. Times in ms after 00:00:00, silence 500 ms.
    Own votes at 10000 13000 16000 19000 22000 = rounds 0..4 for ledgers 100..104; rounds 0 and 4
    are edge rounds, the statistics cover rounds 1, 2, 3.
      B  9000   1000 ms before round 0's burst             -> straggler, round after (0, edge)
      A  9100   same; round 0 already has A (10100)        -> not placed, outside the first round
      round 0:  own 10000, A 10100, quorum(100) 10100.001
      round 1:  B 12800, own 13000, A 13200, quorum(101) 13200.001, C 13400, C 13500 (second vote)
      round 2:  own 16000, A 16050, B 16300, quorum(102) 16300.001
      C 17000   alone (700 ms after B)                     -> straggler, round before (2), delay +1000
      A 18200   alone (800 ms before own)                  -> round 2 has A already -> round after (3), delay -800
      round 3:  own 19000, B 19100, quorum(103) 19100.001, C 19300
      B 20000   alone; rounds 3 and 4 both have B          -> not placed
      round 4:  own 22000, B 22100, quorum(104) 22100.001, A 22200"""
    M = 10**6
    L = []

    def vote(t, k):
        L.append((t, fx_time(t) + "Validations:NFO RCLValidations: Recording vote with master key: %s -> Account: rFixtureAccount" % k))

    def own(t, seq):
        vote(t, K_OWN)
        if own_cnf:
            L.append((t + 100, fx_time(t + 100) + "LedgerConsensus:NFO CNF Val " + HASH))
        L.append((t + 200, fx_time(t + 200) + "NetworkOPs:NFO Consensus time for #%d with LCL %s" % (seq + 1, HASH)))

    def quorum(t, seq):
        L.append((t, fx_time(t) + "LedgerMaster:NFO Advancing accepted ledger to %d with >= 3 validations" % seq))
    vote(9000 * M, K_B); vote(9100 * M, K_A)
    own(10000 * M, 100); vote(10100 * M, K_A); quorum(10100 * M + 1000, 100)
    vote(12800 * M, K_B); own(13000 * M, 101); vote(13200 * M, K_A); quorum(13200 * M + 1000, 101)
    vote(13400 * M, K_C); vote(13500 * M, K_C)
    own(16000 * M, 102); vote(16050 * M, K_A); vote(16300 * M, K_B); quorum(16300 * M + 1000, 102)
    vote(17000 * M, K_C)
    vote(18200 * M, K_A)
    own(19000 * M, 103); vote(19100 * M, K_B); quorum(19100 * M + 1000, 103); vote(19300 * M, K_C)
    vote(20000 * M, K_B)
    own(22000 * M, 104); vote(22100 * M, K_B); quorum(22100 * M + 1000, 104); vote(22200 * M, K_A)
    # noise that must not count
    L.append((11000 * M, fx_time(11000 * M) + "Validations:NFO RCLValidations: Recording vote with master key: nShort -> Account: rX"))
    L.append((11001 * M, fx_time(11001 * M) + "Validations:DBG RCLValidations: Recording vote with master key: %s -> Account: rX" % K_A))
    L.append((11002 * M, fx_time(11002 * M) + "LedgerMaster:NFO Advancing accepted ledger to x with >= 3 validations"))
    L.append((11003 * M, "no timestamp: Recording vote with master key: %s -> Account: rX" % K_A))
    L.sort(key=lambda x: x[0])
    return [t for _, t in L]


def selftest():
    passed = failed = 0

    def eq(name, got, want):
        nonlocal passed, failed
        if got == want:
            passed += 1
            print("ok    %s" % name)
        else:
            failed += 1
            print("FAIL  %s\n      got  %r\n      want %r" % (name, got, want))

    def raises(name, fn, part):
        try:
            fn()
        except Bad as ex:
            eq(name, part in str(ex), True)
        else:
            eq(name, "no error", "Bad: " + part)
    M = 10**6
    # helpers, hand values
    eq("time: 1970-Jan-01 00:00:01.5 is 1,500,000,000 ns", ts_ns(("1970", "Jan", "01", "00", "00", "01", "5")), 1500000000)
    eq("time: 2000-Jan-01 00:00:00 is 946,684,800 s", ts_ns(("2000", "Jan", "01", "00", "00", "00", "000000000")), 946684800 * 10**9)
    eq("median of 10 20 30 40 is 25", median_int([40, 10, 30, 20]), 25)
    eq("median of 3 values is the middle one", median_int([7, 1, 5]), 5)
    eq("p95 of 1..20 is 19 (nearest rank)", p95(list(range(1, 21))), 19)
    eq("p95 of 1..100 is 95", p95(list(range(1, 101))), 95)
    eq("p95 of 3 values is the largest", p95([50, 200, 100]), 200)
    eq("ms text: 300001000 ns is 300.0", ms(300001000), "300.0")
    eq("ms text: 49999 ns rounds to 0.0, 50000 ns to 0.1", (ms(49999), ms(50000)), ("0.0", "0.1"))
    eq("ms text: -200 ms keeps its sign", ms(-200 * M), "-200.0")
    eq("percent text: 1 of 3 is 33.3%", pct(1, 3), "33.3%")
    eq("labels: first five .. last three, longer when two collide",
       make_labels(["nABCDEFGHIJK", "nABCDXXXXIJK", "short"]),
       {"nABCDEFGHIJK": "nABCDE..IJK", "nABCDXXXXIJK": "nABCDX..IJK", "short": "short"})

    # fixture through the real path
    ev, counts, own, first, last = parse_log(fixture())
    e = load_events(dump_events(build_events(ev, counts, own, first, last, "f" * 64, 1)))
    r = analyse(e)
    by = {x["validator"]: x for x in r["validators"]}
    a, b, c, o = by["nHBaa..AA1"], by["nHBbb..BB2"], by["nHBcc..CC3"], by["nHBoo..wn1"]
    eq("fixture: 21 vote lines matched (5 own, 6 A, 6 B, 4 C)", counts["vote_lines"], 21)
    eq("negative control: short key, DBG line and line without timestamp are not votes", counts["vote_like_lines_not_matched"], 3)
    eq("negative control: quorum line with a non-number ledger is not counted", counts["quorum_lines"], 5)
    eq("own key is the one directly before every CNF Val line", (r["own_validator"], counts["own_validation_lines_after_own_vote"]), ("nHBoo..wn1", 5))
    eq("5 own validations: 3 rounds in the statistics, 9 bursts", (r["own_validations"], r["rounds_in_statistics"], r["bursts"]), (5, 3, 9))
    eq("placement: 11 in a burst with an own vote, 1 straggler to the round before, 2 to the round after, 1 outside the first round, 1 not placed", r["placement_all_votes"],
       {"same_burst_as_own_vote": 11, "straggler_to_round_before": 1, "straggler_to_round_after": 2,
        "outside_first_and_last_round": 1, "unplaced": 1})
    eq("4 votes belong to the two edge rounds (B 9000, A 10100, B 22100, A 22200)", r["votes_in_the_two_edge_rounds"], 4)
    eq("A: 3 votes, none missed", (a["votes"], a["rounds_without_vote"]), (3, 0))
    eq("A: delays +200 +50 -800 ms -> median 50, p95 200, min -800, max 200",
       [a["delay_ns"][k] // M for k in ("median", "p95", "min", "max")], [50, 200, -800, 200])
    eq("A: the lone early vote at 18200 goes to round 3 because round 2 already has A", a["votes_before_own_validation"], 1)
    eq("A: positions 3 2 1 -> median 2, most common 1 (tie goes to the smallest)", (a["median_position_x2"], a["most_common_position"]), (4, 1))
    eq("A: never after quorum (a vote 0.001 ms before the quorum line is not after it)", (a["after_quorum"], a["rounds_with_quorum_line"]), (0, 3))
    eq("A: after the round's first vote 400 50 0 ms -> median 50", a["after_first_vote_ns"]["median"] // M, 50)
    eq("B: delays -200 +300 +100 ms -> median 100, p95 300, min -200", [b["delay_ns"][k] // M for k in ("median", "p95", "min")], [100, 300, -200])
    eq("B: 3 votes in the table; the vote at 20000 is not placed and not counted", (b["votes"], b["rounds_with_more_than_one_vote"]), (3, 0))
    eq("B: positions 1 3 3 -> median 3, most common 3", (b["median_position_x2"], b["most_common_position"]), (6, 3))
    eq("C: 4 votes in 3 rounds, 1 round with two", (c["votes"], c["rounds_with_vote"], c["rounds_without_vote"], c["rounds_with_more_than_one_vote"]), (4, 3, 0, 1))
    eq("C: delays +400 +1000 +300 ms (first vote of a round; the straggler at 17000 is +1000) -> median 400, p95 1000", [c["delay_ns"][k] // M for k in ("median", "p95")], [400, 1000])
    eq("C: after quorum in 3 of 3 rounds", (c["after_quorum"], c["rounds_with_quorum_line"]), (3, 3))
    eq("C: position 4 every time; after first vote 600 1000 1100 -> median 1000", (c["median_position_x2"], c["after_first_vote_ns"]["median"] // M), (8, 1000))
    eq("own: positions 2 1 2 -> median 2; after first vote 200 0 800 -> median 200; delay 0", (o["median_position_x2"], o["after_first_vote_ns"]["median"] // M, o["delay_ns"]["max"], o["this_node"]), (4, 200, 0, True))
    eq("validators sorted by median delay: own 0, A 50, B 100, C 400", [x["validator"] for x in r["validators"]], ["nHBoo..wn1", "nHBaa..AA1", "nHBbb..BB2", "nHBcc..CC3"])
    q = r["quorum"]
    eq("quorum latency 200.001 300.001 100.001 ms -> median 200.001, min 100.001, max 300.001",
       [q["latency_ns"][k] for k in ("median", "min", "max")], [200001000, 100001000, 300001000])
    eq("votes up to the quorum line: 3 in each of 3 rounds", q["votes_recorded_up_to_quorum_line"], {"3": 3})
    eq("quorum value 3 in 3 rounds", q["quorum_values"], {"3": 3})
    eq("quorum line matched by ledger number in 3 rounds; next round is the next ledger 3 times", (q["rounds_with_quorum_line"], q["rounds_without_quorum_line"], q["next_round_is_next_ledger"]), (3, 0, 3))
    eq("histogram: none below zero, 2 rounds in 0 to under 250 ms, 1 in 250 to under 500", [h["rounds"] for h in q["histogram"]], [0, 2, 1, 0, 0, 0, 0])
    eq("round length 3000 ms each", [r["round_length_ns"][k] // M for k in ("min", "max")], [3000, 3000])
    eq("first to last vote 700 1000 1100 ms -> median 1000", [r["first_to_last_vote_ns"][k] // M for k in ("min", "median", "max")], [700, 1000, 1100])
    eq("every validator exactly once in 2 of 3 rounds (round 1 has C twice)", r["rounds_where_every_validator_voted_exactly_once"], 2)
    eq("same placement with a silence of 400 or 600 ms", r["votes_placed_differently_with_other_silence_ms"], {"400": 0, "600": 0})

    # negative controls on the method
    r1 = analyse(e, gap_ms=1000)
    b1 = {x["validator"]: x for x in r1["validators"]}["nHBbb..BB2"]
    eq("negative control: with a silence of 1000 ms the lone B vote at 20000 joins round 3's burst (B twice there, nothing unplaced)",
       (b1["rounds_with_more_than_one_vote"], r1["placement_all_votes"]["unplaced"]), (1, 0))
    raises("negative control: a log without CNF Val lines is refused", lambda: parse_log(fixture(own_cnf=False)), "no 'CNF Val' line")
    raises("negative control: CNF Val lines that do not follow one key are refused",
           lambda: parse_log(_shuffled_own()), "cannot tell which key")
    late_q = [ln.replace("Advancing accepted ledger to 102 ", "Advancing accepted ledger to 999 ") for ln in fixture()]
    ev2, c2, own2, f2, l2 = parse_log(late_q)
    r2 = analyse(build_events(ev2, c2, own2, f2, l2))
    eq("negative control: a quorum line with another ledger number is not used for the round, even at the right time",
       (r2["quorum"]["rounds_with_quorum_line"], r2["quorum"]["rounds_without_quorum_line"]), (2, 1))

    # check command: positive and negative controls
    res, rep = result_bytes(r), render(r).encode()
    quiet = lambda *a_, **k_: None
    eq("check passes on an unchanged copy", check(e, res, rep, out=quiet), 0)
    ia = e["meta"]["labels"].index("nHBaa..AA1")
    hit = [i for i, x in enumerate(e["rows"]) if x[1] == "V" and x[2] == ia][1]
    e2 = {"meta": e["meta"], "rows": [(t + (M if i == hit else 0), k, x, y)
                                      for i, (t, k, x, y) in enumerate(e["rows"])]}
    eq("negative control: check fails when one vote in the events file moves by 1 ms", check(e2, res, rep, out=quiet) > 0, True)
    eq("negative control: check fails when one number in result.json is changed",
       check(e, res.replace(b'"rounds_in_statistics": 3', b'"rounds_in_statistics": 4'), rep, out=quiet) > 0, True)
    eq("negative control: check fails when the report is edited", check(e, res, rep.replace(b"200.0", b"150.0", 1), out=quiet) > 0, True)
    leaky = dict(e["meta"], note=K_A)
    eq("negative control: check fails when a full key is in the events header", check({"meta": leaky, "rows": e["rows"]}, res, rep, out=quiet) > 0, True)

    # privacy and reproducibility
    blob = dump_events(e) + res + rep
    eq("no full key in events, result or report", bool(re.search(("n[" + B58 + "]{40,}").encode(), blob)), False)
    eq("the account on the vote line is not kept", b"rFixtureAccount" in blob, False)
    d = tempfile.mkdtemp(prefix="valarr-selftest-")
    try:
        p = os.path.join(d, "debug.log")
        with open(p, "w") as f:
            f.write("\n".join(fixture()) + "\n")
        e_a, e_b = extract_file(p), extract_file(p)
        g1, g2 = os.path.join(d, "a.gz"), os.path.join(d, "b.gz")
        write_bytes(g1, dump_events(e_a)); write_bytes(g2, dump_events(e_b))
        eq("two extracts of one file give the same bytes (gzip included)", open(g1, "rb").read(), open(g2, "rb").read())
        eq("events read back from gzip give the same result", result_bytes(analyse(load_events(read_bytes(g1))))
           == result_bytes(analyse(e_a)), True)
        eq("extract records the log's SHA-256", e_a["meta"]["log_sha256"], hashlib.sha256(open(p, "rb").read()).hexdigest())
    finally:
        for name in os.listdir(d):
            os.remove(os.path.join(d, name))
        os.rmdir(d)
    print("selftest: %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


def _shuffled_own():
    """Fixture variant: the CNF Val line follows a different key each time (A, B, C, own)."""
    out = []
    keys = [K_A, K_B, K_C, K_OWN]
    for i, k in enumerate(keys):
        t = (10000 + 3000 * i) * 10**6
        out.append(fx_time(t) + "Validations:NFO RCLValidations: Recording vote with master key: %s -> Account: rX" % k)
        out.append(fx_time(t + 100) + "LedgerConsensus:NFO CNF Val " + HASH)
    return out


# ---------- command line ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("extract", help="debug.log -> events file")
    p.add_argument("--log", required=True)
    p.add_argument("--out", required=True, help="events file; .gz is compressed")
    p = sub.add_parser("report", help="events file -> result.json and REPORT.md")
    p.add_argument("--events", required=True)
    p.add_argument("--silence-ms", type=int, default=500, help="silence that separates two bursts of votes")
    p.add_argument("--out-json", required=True)
    p.add_argument("--out-md", required=True)
    p = sub.add_parser("check", help="recompute and compare")
    p.add_argument("--events", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--report")
    sub.add_parser("selftest", help="hand-worked fixture")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "selftest":
            return selftest()
        if a.cmd == "extract":
            e = extract_file(a.log)
            write_bytes(a.out, dump_events(e))
            m = e["meta"]
            print("extract: %d lines, %d vote lines, %d validators, own %s, %s to %s -> %s" % (
                m["counts"]["lines"], m["counts"]["vote_lines"], len(m["labels"]), m["own"],
                m["first_line"], m["last_line"], a.out))
            return 0
        if a.cmd == "report":
            r = analyse(load_events(read_bytes(a.events)), a.silence_ms)
            with open(a.out_json, "wb") as f:
                f.write(result_bytes(r))
            with open(a.out_md, "wb") as f:
                f.write(render(r).encode())
            q = r["quorum"]["latency_ns"]
            print("report: %d rounds, %d validators, own validation to quorum median %s ms (p95 %s ms) -> %s, %s" % (
                r["rounds_in_statistics"], len(r["validators"]), ms(q["median"]), ms(q["p95"]), a.out_json, a.out_md))
            return 0
        if a.cmd == "check":
            rep = open(a.report, "rb").read() if a.report else None
            bad = check(load_events(read_bytes(a.events)), open(a.result, "rb").read(), rep)
            print("check: %s" % ("all passed" if not bad else "%d FAILED" % bad))
            return 1 if bad else 0
    except Bad as ex:
        print("error: %s" % ex, file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
