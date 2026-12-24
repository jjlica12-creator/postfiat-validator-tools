#!/usr/bin/env python3
"""hbdecode.py - decode the consensus heartbeat line of a postfiatd debug.log.

    python3 hbdecode.py LOG [--report REPORT.md] [--rounds rounds.csv]
                            [--hours hours.csv] [--name TEXT] [--note-file FILE]

LOG is a debug.log, or only its "ConsensusLogger Heartbeat Timer" lines, plain
or .gz ("-" reads standard input).  The file is read once, line by line.
Python 3 standard library only; nothing is written except the files named.

Once a second the node writes one line

    <time> UTC NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration D.DDDs. <clauses>

Every clause is matched against the catalogue CLAUSES below (one entry per
piece of text the v1.0.9 source can write, see NOTE.md).  Text that matches no
entry is counted as "unrecognised" and shown in the report, never dropped.
Exit status: 0 = ran, 2 = bad arguments or unreadable input.
"""
import argparse
import gzip
import hashlib
import io
import re
import sys

VERSION = "1.0"
MONTHS = {m: i + 1 for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
TS = r"\d{4}-[A-Z][a-z]{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{9} UTC"
H = r"[0-9A-F]{64}"
MARK = "ConsensusLogger Heartbeat Timer: "

RE_LINE = re.compile(
    r"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{9}) UTC "
    r"NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration (\d+)\.(\d{3})s\. (.*)$")

# (name, pattern).  Tried in this order at the current position of the line.
CLAUSES = [
    # NetworkOPs.cpp processHeartbeatTimer
    ("disconnected_set", r"set mode to DISCONNECTED: Node count \((\d+)\) has fallen below required minimum \((\d+)\)\.$"),
    ("disconnected_still", r"already DISCONNECTED\. too few peers \((\d+)\), need at least (\d+)$"),
    ("connected_set", r"setting mode to CONNECTED based on (\d+) peers\. "),
    ("mode", r"mode: ([A-Za-z]+)(?:, changing to ([A-Za-z]+))?\. "),
    ("net_phase", r"consensus phase ([a-z]+)(?: changed to ([a-z]+))?\. $"),
    # Consensus.h timerEntry / checkLedger / handleWrongLedger / startRoundInternal
    ("timer_entry", r"Consensus<Adaptor>::timerEntry\. "),
    ("accepted_idle", r"Nothing to do during accepted phase\. "),
    ("net_time", r"Set network adjusted time to (" + TS + r")\. "),
    ("phase", r"Phase ([a-z]+)\. "),
    ("check_ledger", r"checkLedger\. "),
    ("net_ledger", r"network ledgerid (" + H + r"),  previous ledger (" + H + r")\. "),
    ("view_changed", r"View of consensus changed during ([a-z]+) mode=([A-Za-z]+), (" + H + r") to (" + H + r"), .*?\. (?=State on consensus change )"),
    ("state_on_change", r"State on consensus change .*?\. (?=handleWrongLedger\. )"),
    ("prev_mismatch", r"previousLedger_\.id\(\) != prevLedgerID_: (" + H + r"),(" + H + r")\. "),
    ("handle_wrong", r"handleWrongLedger\. "),
    ("bow_out", r"Bowing out of consensus\. "),
    ("prev_equal", r"previousLedger_\.id\(\) == prevLeverID_ (" + H + r")\. "),
    ("have_ledger", r"Have the consensus ledger (" + H + r")\. "),
    ("still_wrong", r"Still on wrong ledger\. "),
    ("start_round", r"startRoundInternal transitioned to ConsensusPhase::open, previous ledgerID: (" + H + r"), seq: (\d+)\. "),
    ("peer_proposals", r"number of peer proposals,previous proposers: (\d+),(\d+)\. "),
    ("consider_close", r"consider closing the ledger immediately\. "),
    ("changed_phase", r"Changed phase to << ([a-z]+)\. "),
    ("finishing", r"timerEntry finishing in phase ([a-z]+)\. "),
    # Consensus.h phaseOpen, Consensus.cpp shouldCloseLedger
    ("phase_open", r"phaseOpen\. "),
    ("since_close", r"calculating how long since last ledger's close time based on mode : ([A-Za-z]+), previous closeAgree: ([01]), previous close time: (" + TS + r"), previous parent close time \+ 1s: (" + TS + r"), previous close time seen internally: (" + TS + r"), last close time: (" + TS + r"), since close: (-?\d+)\. "),
    ("idle_interval", r"idle interval set to (\d+)ms based on ledgerIDLE_INTERVAL: (\d+), previous ledger close time resolution: (\d+)ms\. "),
    ("close_params", r"shouldCloseLedger params anyTransactions: ([01]), prevProposers: (\d+), proposersClosed: (\d+), proposersValidated: (\d+), prevRoundTime: (-?\d+)ms, timeSincePrevClose: (-?\d+)ms, openTime: (-?\d+)ms, idleInterval: (\d+)ms, ledgerMIN_CLOSE: (\d+)ms\. "),
    ("why_unexpected", r"closing ledger: shouldCloseLedger Trans=(yes|no) Prop: (\d+)/(\d+) Secs: (-?\d+) \(last: (-?\d+)\)\. "),
    ("why_others_closed", r"closing ledger because enough others have already\. "),
    ("why_no_tx", r"no transactions, returning\. "),
    ("why_under_min_close", r"not closing because under ledgerMIN_CLOSE\. "),
    ("why_not_open_long", r"not closing because not open long enough\. "),
    ("why_nothing_against", r"no reason to not close\. "),
    ("closing", r"closing ledger\. "),
    # Consensus.h closeLedger / createDisputes
    ("close_ledger", r"closeLedger transitioned to ConsensusPhase::establish, mode: ([A-Za-z]+), number of peer positions: (\d+)\. "),
    ("dispute_set", r"createDisputes: new set\? ([01])\. "),
    ("dispute_same", r"both sets are identical\. "),
    ("dispute_compare", r"comparing existing with new set: (" + H + r"),(" + H + r")\. "),
    ("dispute_count", r"disputes: (\d+)\. "),
    # Consensus.h phaseEstablish / updateOurPositions / shouldPause / haveConsensus
    ("phase_establish", r"phaseEstablish\. "),
    ("converge", r"convergePercent_ (\d+) is based on round duration so far: (\d+)ms, previous round duration: (\d+)ms, avMIN_CONSENSUS_TIME: (\d+)ms\. "),
    ("min_not_reached", r"ledgerMIN_CONSENSUS not reached: (\d+)ms\. "),
    ("update_positions", r"updateOurPositions\. peerCutoff (" + TS + r"), ourCutoff (" + TS + r")\. "),
    ("needed_weight", r"neededWeight (\d+)\. "),
    ("proposers", r"Proposers:(\d+) nw:(\d+) thrV:(\d+) thrC:(\d+)"),
    ("no_close_time", r"No close time consensus\. "),
    ("position_change", r"Position change: CTime (\d+), tx (" + H + r")"),
    ("pause_check", r"shouldPause\? "),
    ("pause_early", r"Not pausing \(early\)\. "),
    ("pause_yes", r"pausing  consensuslog \(working seq: (\d+), validated seq: (\d+), am validator: ([01]), have validated: ([01]), roundTime: (\d+), max consensus time: (\d+), validators: (\d+), laggards: (\d+), offline: (\d+), quorum: (\d+)\)\. "),
    ("pause_no", r"not pausing\. "),
    ("tx_stalled", r"Transaction (" + H + r") is stalled\. We have been voting (YES|NO) for (\d+) rounds\. Peers have not changed their votes in (\d+) rounds\. The transaction has (\d+)% support\. "),
    ("stalled_detected", r"Consensus detects as stalled with (\d+)/(\d+) proposers, and (\d+) stalled disputed transactions\."),
    ("expired_continue", r"Consensus time has expired in round (\d+); continue until round (\d+)\. .*?\. (?=timerEntry finishing )"),
    ("expired", r"Consensus expired\. .*?\. (?=Bowing out of consensus\. |Consensus has been reached\. )"),
    ("unable", r"Unable to reach consensus .*?\. (?=Consensus has been reached\. )"),
    ("have_consensus", r"Consensus has been reached\. "),
    ("tx_not_ct", r"We have TX consensus but not CT consensus\. "),
    ("cutoff", r"Converge cutoff \((\d+) participants\)\. Transitioned to ConsensusPhase::accepted\. "),
    # Consensus.cpp checkConsensus / checkConsensusReached
    ("check", r"checkConsensus: prop=(\d+)/(\d+) agree=(\d+) validated=(\d+) time=(\d+)/(\d+) proposing\? ([01]) minimum duration to reach consensus: (\d+)ms max consensus time (\d+)ms minimum consensus percentage: (\d+)\. "),
    ("check_too_fast", r"Too fast, not enough proposers\. Not reached\. "),
    ("check_too_early", r"Not reached\. "),
    ("reached_params", r"checkConsensusReached params: agreeing: (\d+), total: (\d+), count_self: ([01]), minConsensusPct: (\d+), reachedMax: ([01])\. "),
    ("alone_reached", r"Consensus reached because nobody shares our position and maximum duration has passed\."),
    ("alone_not_reached", r"Consensus not reached and nobody shares our position\. "),
    ("stalled", r"consensus stalled\. "),
    ("adjusted", r"agreeing and total adjusted: (\d+),(\d+)\. "),
    ("percentage", r"currentPercentage: (\d+), consensus (reached|not reached)\. "),
    ("check_reached", r"reached(, but stalled)?\."),
    ("moved_on", r"We see no consensus, but enough nodes have moved on"),
    ("too_long", r"Consensus taken too long\. "),
    ("no_consensus", r"No consensus\. "),
]
COMPILED = [(n, re.compile(p)) for n, p in CLAUSES]
WHY = [("why_unexpected", "unexpected timing values (closes at once)"),
       ("why_others_closed", "more than half of the previous proposers have closed or validated"),
       ("why_no_tx", "no transactions: waits for the idle interval"),
       ("why_under_min_close", "open for less than ledgerMIN_CLOSE"),
       ("why_not_open_long", "open for less than half the previous round"),
       ("why_nothing_against", "nothing against closing")]
OUTCOMES = [("cutoff", "consensus reached, round accepted"),
            ("tx_not_ct", "transactions agreed, close time not yet"),
            ("pause_yes", "paused for lagging validators"),
            ("min_not_reached", "before ledgerMIN_CONSENSUS (first second)"),
            ("check_too_early", "checkConsensus: not past ledgerMIN_CONSENSUS"),
            ("check_too_fast", "too fast, not enough proposers"),
            ("expired_continue", "time expired, continuing"),
            ("no_consensus", "no consensus yet"),
            ("other", "other")]


def tokenize(body):
    """Split the text after 'duration D.DDDs. ' into (name, groups) clauses."""
    out, pos, n = [], 0, len(body)
    while pos < n:
        for name, rx in COMPILED:
            m = rx.match(body, pos)
            if m and m.end() > pos:
                out.append((name, m.groups()))
                pos = m.end()
                break
        else:
            cut = body.find(". ", pos)
            end = n if cut < 0 else cut + 2
            out.append(("unrecognised", (body[pos:end],)))
            pos = end
    return out


def shape(text):
    """An unrecognised piece with its numbers and hashes replaced."""
    text = re.sub(H, "<HASH>", text)
    text = re.sub(r"\d+", "<N>", text)
    return text.strip()


def to_ns(year, mon, day, hh, mm, ss, frac):
    """Nanoseconds since 1970-01-01 (proleptic Gregorian), or None."""
    y, d, h, mi, s = int(year), int(day), int(hh), int(mm), int(ss)
    mo = MONTHS.get(mon)
    if mo is None or not (1 <= d <= 31 and h <= 23 and mi <= 59 and s <= 59):
        return None
    yy = y - 1 if mo <= 2 else y
    era = yy // 400
    yoe = yy - era * 400
    doy = (153 * (mo + (-3 if mo > 2 else 9)) + 2) // 5 + d - 1
    days = era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468
    return ((days * 24 + h) * 60 + mi) * 60 * 1000000000 + s * 1000000000 + int(frac)


def iso(ns):
    """2026-12-23T06:00:04.462Z from nanoseconds (milliseconds cut, not rounded)."""
    s, frac = divmod(ns, 1000000000)
    days, rem = divmod(s, 86400)
    z = days + 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    y = yoe + era * 400 + (1 if m <= 2 else 0)
    return "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ" % (
        y, m, d, rem // 3600, rem % 3600 // 60, rem % 60, frac // 1000000)


def ms_round(ns):
    """Nanoseconds to whole milliseconds, halves up (integers only)."""
    return (ns + 500000) // 1000000


def rank(values, pct):
    """Nearest-rank percentile of a list of integers (None if empty)."""
    if not values:
        return None
    v = sorted(values)
    k = (pct * len(v) + 99) // 100
    return v[max(k, 1) - 1]


def spread(values):
    """'min / median / 95th / max' of a list of integers."""
    if not values:
        return "none"
    return "%d / %d / %d / %d" % (min(values), rank(values, 50), rank(values, 95), max(values))


class Tally(dict):
    def add(self, key, n=1):
        self[key] = self.get(key, 0) + n


def new_hour():
    return {"beats": 0, "open": 0, "establish": 0, "closes": 0, "accepted": 0,
            "no_consensus": 0, "tx_not_ct": 0, "position_change": 0,
            "late": 0, "duration_max": 0, "establish_ms": []}


class Decoder:
    """Feed lines in file order with feed(); read the totals afterwards."""

    LATE_MS = 1500  # a gap this long means at least one timer tick is missing

    def __init__(self):
        self.lines = self.beats = self.other = self.malformed = 0
        self.first = self.last = None
        self.clauses = Tally()        # clause name -> times seen
        self.clause_lines = Tally()   # clause name -> lines with it
        self.unknown = Tally()        # shape -> times seen
        self.unknown_lines = 0
        self.durations = []           # the line's own "duration" in ms
        self.duration_top = (-1, None)
        self.gaps = []                # ms between consecutive heartbeat lines
        self.gap_list = []            # (ms, time of the later line)
        self.backwards = 0
        self.modes = Tally()
        self.mode_changes = Tally()
        self.entry_phase = Tally()
        self.finish_phase = Tally()
        self.net_phase = Tally()
        self.why = Tally()            # (reason, closed?) -> open-phase ticks
        self.open_no_decision = 0
        self.close = {k: [] for k in ("any_tx", "prev_proposers", "closed", "validated",
                                      "open_ms", "since_ms", "positions")}
        self.negative_since = 0
        self.close_agree_no = 0
        self.idle = Tally()
        self.resolution = Tally()
        self.dispute_new = self.dispute_seen = self.dispute_same = 0
        self.dispute_compared = self.dispute_total = self.dispute_ticks = 0
        self.outcome = Tally()        # establish-phase tick outcome
        self.pause = Tally()
        self.percent_not_reached = Tally()
        self.rounds = []              # one dict per accepted round
        self.pending = None           # the round closed but not yet accepted
        self.closes = self.abandoned = self.accept_without_close = 0
        self.hours = {}

    def feed(self, raw):
        self.lines += 1
        line = raw.rstrip("\r\n")
        m = RE_LINE.match(line)
        ns = to_ns(*m.groups()[:7]) if m else None
        if ns is None:
            if MARK in line:
                self.malformed += 1
            else:
                self.other += 1
            return
        self.beats += 1
        dur = int(m.group(8)) * 1000 + int(m.group(9))
        late = False
        if self.last is not None:
            gap = ns - self.last
            if gap < 0:
                self.backwards += 1
            else:
                self.gaps.append(ms_round(gap))
                self.gap_list.append((ms_round(gap), ns))
                late = ms_round(gap) >= self.LATE_MS
        if self.first is None:
            self.first = ns
        self.last = ns
        hour = self.hours.setdefault(iso(ns)[:13], new_hour())
        hour["beats"] += 1
        self.durations.append(dur)
        if dur > self.duration_top[0]:
            self.duration_top = (dur, ns)
        hour["duration_max"] = max(hour["duration_max"], dur)
        if late:
            hour["late"] += 1
        toks = tokenize(m.group(10))
        seen = {}
        for name, g in toks:
            self.clauses.add(name)
            seen.setdefault(name, []).append(g)
        for name in seen:
            self.clause_lines.add(name)
        if "unrecognised" in seen:
            self.unknown_lines += 1
            for (text,) in seen["unrecognised"]:
                self.unknown.add(shape(text))
        self._line(ns, hour, seen)

    def _line(self, ns, hour, seen):
        if "mode" in seen:
            mode, new = seen["mode"][0]
            self.modes.add(mode)
            if new:
                self.mode_changes.add("%s to %s" % (mode, new))
        if "net_phase" in seen:
            a, b = seen["net_phase"][0]
            self.net_phase.add("%s to %s" % (a, b) if b else a)
        if "accepted_idle" in seen:
            self.entry_phase.add("accepted")
        elif "phase" in seen:
            self.entry_phase.add(seen["phase"][0][0])
        else:
            self.entry_phase.add("(no consensus step)")
        for (ph,) in seen.get("finishing", []):
            self.finish_phase.add(ph)
        if "close_params" in seen:
            self._open(ns, hour, seen)
        if "phase_establish" in seen:
            self._establish(ns, hour, seen)

    def _open(self, ns, hour, seen):
        hour["open"] += 1
        closed = "closing" in seen
        reason = next((k for k, _ in WHY if k in seen), None)
        if reason is None:
            self.open_no_decision += 1
        else:
            self.why.add((reason, closed))
        if "idle_interval" in seen:
            g = seen["idle_interval"][0]
            self.idle.add(int(g[0]))
            self.resolution.add(int(g[2]))
        if not closed:
            return
        self.closes += 1
        hour["closes"] += 1
        p = seen["close_params"][0]
        since = int(seen["since_close"][0][6]) if "since_close" in seen else None
        if since is not None and since < 0:
            self.negative_since += 1
        if "since_close" in seen and seen["since_close"][0][1] == "0":
            self.close_agree_no += 1
        positions = int(seen["close_ledger"][0][1]) if "close_ledger" in seen else None
        c = self.close
        c["any_tx"].append(int(p[0]))
        c["prev_proposers"].append(int(p[1]))
        c["closed"].append(int(p[2]))
        c["validated"].append(int(p[3]))
        c["open_ms"].append(int(p[6]))
        c["since_ms"].append(int(p[5]))
        if positions is not None:
            c["positions"].append(positions)
        sets = seen.get("dispute_set", [])
        self.dispute_seen += len(sets)
        self.dispute_new += sum(1 for (v,) in sets if v == "0")
        self.dispute_same += len(seen.get("dispute_same", []))
        self.dispute_compared += len(seen.get("dispute_compare", []))
        found = sum(int(v) for (v,) in seen.get("dispute_count", []))
        self.dispute_total += found
        if found:
            self.dispute_ticks += 1
        if self.pending is not None:
            self.abandoned += 1
        self.pending = {
            "closed_at": ns, "prev_ledger": seen["net_ledger"][0][1] if "net_ledger" in seen else "",
            "any_tx": int(p[0]), "proposers_closed": int(p[2]), "proposers_validated": int(p[3]),
            "open_ms": int(p[6]), "since_close_ms": int(p[5]),
            "positions_at_close": "" if positions is None else positions,
            "disputes_at_close": found, "ticks": 0, "no_consensus": 0, "tx_not_ct": 0,
            "position_changes": 0, "no_close_time": 0}

    def _establish(self, ns, hour, seen):
        hour["establish"] += 1
        r = self.pending
        key = next((k for k, _ in OUTCOMES if k in seen), "other")
        self.outcome.add(key)
        for k in ("pause_early", "pause_yes", "pause_no"):
            if k in seen:
                self.pause.add(k)
        changes = len(seen.get("position_change", []))
        hour["position_change"] += changes
        if key == "no_consensus":
            hour["no_consensus"] += 1
            if "percentage" in seen:
                self.percent_not_reached.add(int(seen["percentage"][0][0]))
        if key == "tx_not_ct":
            hour["tx_not_ct"] += 1
        if r is not None:
            r["ticks"] += 1
            r["position_changes"] += changes
            r["no_close_time"] += 1 if "no_close_time" in seen else 0
            if key in ("no_consensus", "tx_not_ct"):
                r[key] += 1
        if key != "cutoff":
            return
        hour["accepted"] += 1
        if r is None:
            self.accept_without_close += 1
            r = {"closed_at": None, "prev_ledger": seen["net_ledger"][0][1] if "net_ledger" in seen else "",
                 "any_tx": "", "proposers_closed": "", "proposers_validated": "", "open_ms": "",
                 "since_close_ms": "", "positions_at_close": "", "disputes_at_close": "",
                 "ticks": "", "no_consensus": "", "tx_not_ct": "", "position_changes": "",
                 "no_close_time": ""}
        conv = seen["converge"][0] if "converge" in seen else None
        chk = seen["check"][0] if "check" in seen else None
        pro = seen["proposers"][0] if "proposers" in seen else None
        pct = [g for g in seen.get("percentage", []) if g[1] == "reached"]
        r.update({
            "accepted_at": ns,
            "establish_ms": int(conv[1]) if conv else "",
            "converge_percent": int(conv[0]) if conv else "",
            "previous_round_ms": int(conv[2]) if conv else "",
            "proposers": int(chk[0]) if chk else "",
            "previous_proposers": int(chk[1]) if chk else "",
            "agree": int(chk[2]) if chk else "",
            "validated": int(chk[3]) if chk else "",
            "percentage": int(pct[0][0]) if pct else "",
            "needed_weight": int(pro[1]) if pro else "",
            "participants": int(seen["cutoff"][0][0]),
            "stalled": 1 if ("stalled" in seen or "stalled_detected" in seen) else 0})
        if conv:
            hour["establish_ms"].append(int(conv[1]))
        self.rounds.append(r)
        self.pending = None

    def missed_ticks(self):
        """Timer ticks that seem to be missing: a 2.2 s gap counts as one."""
        return sum((g + 500) // 1000 - 1 for g in self.gaps if g >= self.LATE_MS)


ROUND_COLUMNS = ["accepted_at", "closed_at", "prev_ledger", "any_tx", "proposers_closed",
                 "proposers_validated", "open_ms", "since_close_ms", "positions_at_close",
                 "disputes_at_close", "ticks", "establish_ms", "converge_percent",
                 "previous_round_ms", "proposers", "previous_proposers", "agree", "validated",
                 "percentage", "needed_weight", "participants", "no_consensus", "tx_not_ct",
                 "no_close_time", "position_changes", "stalled"]
HOUR_COLUMNS = ["hour_utc", "heartbeats", "open_ticks", "establish_ticks", "ledgers_closed",
                "rounds_accepted", "no_consensus_ticks", "tx_not_ct_ticks", "position_changes",
                "late_heartbeats", "duration_max_ms", "establish_ms_median", "establish_ms_max"]


def rounds_csv(d):
    rows = [",".join(ROUND_COLUMNS)]
    for r in d.rounds:
        vals = []
        for c in ROUND_COLUMNS:
            v = r.get(c, "")
            if c in ("accepted_at", "closed_at"):
                v = "" if v is None else iso(v)
            vals.append(str(v))
        rows.append(",".join(vals))
    return "\n".join(rows) + "\n"


def hour_rows(d):
    out = []
    for h in sorted(d.hours):
        x = d.hours[h]
        e = x["establish_ms"]
        out.append([h + ":00Z", x["beats"], x["open"], x["establish"], x["closes"], x["accepted"],
                    x["no_consensus"], x["tx_not_ct"], x["position_change"], x["late"],
                    x["duration_max"], "" if not e else rank(e, 50), "" if not e else max(e)])
    return out


def hours_csv(d):
    return "\n".join([",".join(HOUR_COLUMNS)] + [",".join(str(v) for v in r) for r in hour_rows(d)]) + "\n"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out + [""]


def share(n, total):
    """A percentage with two decimals, halves up, from integers."""
    if not total:
        return "n/a"
    v = (n * 100000 // total + 5) // 10
    return "%d.%02d %%" % (v // 100, v % 100)


def counted(tally, total, label):
    return [[label(k), tally[k], share(tally[k], total)] for k in sorted(tally)]


def report(d, name, sha, note=""):
    L = ["# Consensus heartbeat report", ""]
    L += ["## Input", ""]
    L += table(["Item", "Value"], [
        ["File", "`%s`" % name],
        ["SHA-256 of the bytes read", "`%s`" % sha],
        ["Lines read", d.lines],
        ["Heartbeat lines decoded", d.beats],
        ["Heartbeat lines that could not be read (bad time or duration)", d.malformed],
        ["Other lines (ignored)", d.other],
        ["First heartbeat", iso(d.first) if d.first is not None else "none"],
        ["Last heartbeat", iso(d.last) if d.last is not None else "none"],
        ["Decoder", "hbdecode.py %s" % VERSION]])
    if note:
        L += [note.rstrip("\n"), ""]
    L += ["## The timer itself", ""]
    late = sum(1 for g in d.gaps if g >= d.LATE_MS)
    L += table(["Item", "Value"], [
        ["Gaps between consecutive heartbeats", len(d.gaps)],
        ["Gap in ms: min / median / 95th / max", spread(d.gaps)],
        ["Gaps of %d ms or more (late heartbeats)" % d.LATE_MS, late],
        ["Timer ticks missing in those gaps", d.missed_ticks()],
        ["Lines whose time is earlier than the line before", d.backwards],
        ["`duration` field in ms: min / median / 95th / max", spread(d.durations)],
        ["Heartbeats with `duration` of 10 ms or more", sum(1 for v in d.durations if v >= 10)],
        ["Longest `duration`", "none" if d.duration_top[1] is None else
         "%d ms at %s" % (d.duration_top[0], iso(d.duration_top[1]))]])
    top = sorted(d.gap_list, key=lambda t: (-t[0], t[1]))[:5]
    if top:
        L += ["Five longest gaps:", ""]
        L += table(["Gap (ms)", "Ends at"], [[g, iso(t)] for g, t in top])
    L += ["## Mode and phase at each heartbeat", ""]
    L += table(["Operating mode", "Heartbeats", "Share"], counted(d.modes, d.beats, str))
    L += table(["Mode change", "Count"], [[k, d.mode_changes[k]] for k in sorted(d.mode_changes)] or [["none", 0]])
    L += table(["Phase when the heartbeat started", "Heartbeats (about seconds)", "Share"],
               counted(d.entry_phase, d.beats, str))
    L += table(["Phase when the heartbeat ended", "Heartbeats", "Share"],
               counted(d.finish_phase, d.beats, str))
    L += table(["`consensus phase` at the end of the line", "Heartbeats", "Share"],
               counted(d.net_phase, d.beats, str))
    L += ["## Open phase: why the ledger was closed or kept open", ""]
    opens = sum(d.why.values()) + d.open_no_decision
    rows = []
    for key, text in WHY:
        rows.append(["`%s`" % key, text, d.why.get((key, True), 0), d.why.get((key, False), 0)])
    rows.append(["(none)", "no reason clause on the line", 0, d.open_no_decision])
    L += table(["Reason", "Meaning", "Closed", "Kept open"], rows)
    c = d.close
    L += table(["At the heartbeat that closed the ledger", "Value"], [
        ["Open-phase heartbeats", opens],
        ["Ledgers closed", d.closes],
        ["with transactions in the open ledger", "%d (%s)" % (sum(c["any_tx"]), share(sum(c["any_tx"]), d.closes))],
        ["`prevProposers`: min / median / 95th / max", spread(c["prev_proposers"])],
        ["`proposersClosed`: min / median / 95th / max", spread(c["closed"])],
        ["`proposersValidated`: min / median / 95th / max", spread(c["validated"])],
        ["`openTime` in ms: min / median / 95th / max", spread(c["open_ms"])],
        ["`timeSincePrevClose` in ms: min / median / 95th / max", spread(c["since_ms"])],
        ["`since close` below zero", d.negative_since],
        ["previous ledger closed without close-time agreement (`closeAgree: 0`)", d.close_agree_no],
        ["peer positions already held: min / median / 95th / max", spread(c["positions"])]])
    L += table(["Idle interval (ms)", "Open-phase heartbeats"], [[k, d.idle[k]] for k in sorted(d.idle)] or [["none", 0]])
    L += table(["`previous ledger close time resolution` as printed (labelled ms; the value is in seconds)", "Open-phase heartbeats"],
               [[k, d.resolution[k]] for k in sorted(d.resolution)] or [["none", 0]])
    L += table(["Peer transaction sets at the close", "Count"], [
        ["`createDisputes` calls", d.dispute_seen],
        ["new set (`new set? 0`)", d.dispute_new],
        ["set already compared (`new set? 1`)", d.dispute_seen - d.dispute_new],
        ["new set identical to ours", d.dispute_same],
        ["new set different from ours (compared)", d.dispute_compared],
        ["disputed transactions found", d.dispute_total],
        ["closes with at least one disputed transaction", d.dispute_ticks]])
    L += ["## Establish phase: what each heartbeat decided", ""]
    est = sum(d.outcome.values())
    L += table(["Outcome", "Meaning", "Heartbeats", "Share"],
               [["`%s`" % k, t, d.outcome.get(k, 0), share(d.outcome.get(k, 0), est)] for k, t in OUTCOMES])
    L += table(["Pause check", "Heartbeats"], [
        ["`Not pausing (early)`", d.pause.get("pause_early", 0)],
        ["`not pausing`", d.pause.get("pause_no", 0)],
        ["`pausing`", d.pause.get("pause_yes", 0)]])
    L += table(["`currentPercentage` on a `no consensus yet` heartbeat", "Heartbeats"],
               [[k, d.percent_not_reached[k]] for k in sorted(d.percent_not_reached)] or [["none", 0]])
    L += ["## Rounds", ""]
    R = d.rounds
    num = lambda k: [r[k] for r in R if r.get(k, "") != ""]
    L += table(["Item", "Value"], [
        ["Rounds accepted (`Converge cutoff`)", len(R)],
        ["Closed but not accepted before the next close", d.abandoned],
        ["Accepted with no close seen (start of file)", d.accept_without_close],
        ["Closed, not yet accepted at the end of the file", 1 if d.pending is not None else 0],
        ["Establish length in ms: min / median / 95th / max", spread(num("establish_ms"))],
        ["Establish heartbeats per round: min / median / 95th / max", spread(num("ticks"))],
        ["Rounds with a `no consensus yet` heartbeat", sum(1 for r in R if r["no_consensus"] not in ("", 0))],
        ["Rounds that waited for close-time agreement", sum(1 for r in R if r["tx_not_ct"] not in ("", 0))],
        ["Rounds in which our position changed", sum(1 for r in R if r["position_changes"] not in ("", 0))],
        ["Rounds accepted as stalled", sum(1 for r in R if r["stalled"])],
        ["Proposers at acceptance: min / median / 95th / max", spread(num("proposers"))],
        ["Agreeing proposers at acceptance: min / median / 95th / max", spread(num("agree"))],
        ["Rounds accepted with a proposer not agreeing", sum(1 for r in R if r["agree"] != "" and r["agree"] < r["proposers"])],
        ["`currentPercentage` at acceptance: min / median / 95th / max", spread(num("percentage"))],
        ["Rounds with fewer proposers than the round before", sum(1 for r in R if r["proposers"] != "" and r["proposers"] < r["previous_proposers"])]])
    for key, head in (("establish_ms", "Establish length, nearest second"),
                      ("converge_percent", "`convergePercent_` at acceptance"),
                      ("proposers", "Proposers at acceptance"),
                      ("needed_weight", "`neededWeight` at acceptance")):
        t = Tally()
        for v in num(key):
            t.add((v + 500) // 1000 if key == "establish_ms" else v)
        L += table([head, "Rounds", "Share"], counted(t, len(R), str) or [["none", 0, "n/a"]])
    L += ["## Per hour (UTC)", ""]
    L += table(["Hour", "Heartbeats", "Open", "Establish", "Closed", "Accepted", "No consensus yet",
                "Waiting for close time", "Position changes", "Late heartbeats", "Longest duration (ms)",
                "Establish median (ms)", "Establish max (ms)"], hour_rows(d))
    L += ["## Clauses seen", ""]
    order = [n for n, _ in CLAUSES]
    L += table(["Clause", "Times", "Lines"], [["`%s`" % n, d.clauses.get(n, 0), d.clause_lines.get(n, 0)] for n in order])
    L += ["## Text the decoder did not recognise", ""]
    L += table(["Item", "Value"], [["Pieces", d.clauses.get("unrecognised", 0)], ["Lines with at least one", d.unknown_lines]])
    if d.unknown:
        rows = sorted(d.unknown.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        L += table(["Text (numbers and hashes replaced)", "Times"], [["`%s`" % k.replace("|", "/"), v] for k, v in rows])
    return "\n".join(L).rstrip("\n") + "\n"


def open_input(path):
    """A binary stream of the input's own bytes."""
    return sys.stdin.buffer if path == "-" else open(path, "rb")


def decode_stream(raw, gz):
    """Read every line once; return (Decoder, sha256 of the bytes read)."""
    sha = hashlib.sha256()

    class Hashing(io.RawIOBase):
        def readable(self):
            return True

        def readinto(self, b):
            chunk = raw.read(len(b))
            sha.update(chunk)
            b[:len(chunk)] = chunk
            return len(chunk)

    src = io.BufferedReader(Hashing(), 1 << 16)
    if gz:
        src = gzip.GzipFile(fileobj=src)
    d = Decoder()
    for line in io.TextIOWrapper(src, encoding="utf-8", errors="replace", newline="\n"):
        d.feed(line)
    return d, sha.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Decode the consensus heartbeat line of a postfiatd debug.log.")
    ap.add_argument("log")
    ap.add_argument("--report")
    ap.add_argument("--rounds")
    ap.add_argument("--hours")
    ap.add_argument("--name", help="how to name the input in the report (default: the path)")
    ap.add_argument("--note-file", help="text to place under the Input table of the report")
    a = ap.parse_args(argv)
    try:
        raw = open_input(a.log)
        d, sha = decode_stream(raw, a.log.endswith(".gz"))
        note = open(a.note_file, encoding="utf-8").read() if a.note_file else ""
    except (OSError, EOFError) as e:
        print("hbdecode: %s" % e, file=sys.stderr)
        return 2
    text = report(d, a.name or a.log, sha, note)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    for path, body in ((a.rounds, rounds_csv), (a.hours, hours_csv)):
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(body(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
