#!/usr/bin/env python3
"""selftest.py - check hbdecode.py against the files in fixture/.

    python3 selftest.py          (prints one line per check; exit 0 = all passed)

Every expected value below was worked out by hand from the fixture lines
(fixture/README.md lists them) and typed in; none is taken from the decoder.
"""
import contextlib
import gzip
import hashlib
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixture")
A, B, C, D_, E = ("A" * 64, "B" * 64, "C" * 64, "D" * 64, "E" * 64)


def run(hb, out=sys.stdout):
    """Run every check against module hb; return (checks, failures)."""
    count = [0, 0]

    def check(label, got, want):
        count[0] += 1
        if got == want:
            print("ok    %s" % label, file=out)
        else:
            count[1] += 1
            print("FAIL  %s: got %r, expected %r" % (label, got, want), file=out)

    def load(name):
        d = hb.Decoder()
        with open(os.path.join(FIX, name), encoding="utf-8", newline="\n") as f:
            for line in f:
                d.feed(line)
        return d

    def section(text, title):
        """The lines of one '## title' section of a report."""
        keep, on = [], False
        for line in text.split("\n"):
            if line.startswith("## "):
                on = line == "## " + title
            elif on and line:
                keep.append(line)
        return keep

    # ---- small helpers
    check("to_ns epoch", hb.to_ns("1970", "Jan", "01", "00", "00", "00", "000000000"), 0)
    check("to_ns one day one ns", hb.to_ns("1970", "Jan", "02", "00", "00", "00", "000000001"), 86400000000001)
    check("to_ns 2026-12-23 15:00:04.5", hb.to_ns("2026", "Dec", "23", "15", "00", "04", "500000000"), 1798038004500000000)
    check("to_ns leap day 2028", hb.to_ns("2028", "Feb", "29", "12", "00", "00", "000000000"), 1835438400000000000)
    check("to_ns 1 March after a leap day", hb.to_ns("2028", "Mar", "01", "00", "00", "00", "000000000"), 1835481600000000000)
    check("to_ns unknown month", hb.to_ns("2026", "Foo", "05", "10", "00", "00", "000000000"), None)
    check("to_ns day 0", hb.to_ns("2026", "Jan", "00", "10", "00", "00", "000000000"), None)
    check("to_ns day 32", hb.to_ns("2026", "Jan", "32", "10", "00", "00", "000000000"), None)
    check("to_ns hour 24", hb.to_ns("2026", "Jan", "05", "24", "00", "00", "000000000"), None)
    check("to_ns minute 60", hb.to_ns("2026", "Jan", "05", "10", "60", "00", "000000000"), None)
    check("to_ns second 60", hb.to_ns("2026", "Jan", "05", "10", "00", "60", "000000000"), None)
    check("iso epoch", hb.iso(0), "1970-01-01T00:00:00.000Z")
    check("iso cuts to ms", hb.iso(1798038004528999999), "2026-12-23T15:00:04.528Z")
    check("iso leap day", hb.iso(1835438400000000000), "2028-02-29T12:00:00.000Z")
    check("iso last second of a year", hb.iso(1798761599999000000), "2026-12-31T23:59:59.999Z")
    check("ms_round below half", hb.ms_round(1499499999), 1499)
    check("ms_round half goes up", hb.ms_round(1499500000), 1500)
    check("ms_round zero", hb.ms_round(0), 0)
    check("rank empty", hb.rank([], 50), None)
    check("rank median of 4 is the 2nd", hb.rank([40, 10, 30, 20], 50), 20)
    check("rank median of 5 is the 3rd", hb.rank([5, 1, 4, 2, 3], 50), 3)
    check("rank 95 of 20 is the 19th", hb.rank(list(range(1, 21)), 95), 19)
    check("rank 95 of 21 is the 20th", hb.rank(list(range(1, 22)), 95), 20)
    check("rank 100 is the max", hb.rank([3, 9, 6], 100), 9)
    check("rank 1 is the min", hb.rank([3, 9, 6], 1), 3)
    check("rank 0 is the min", hb.rank([3, 9, 6], 0), 3)
    check("rank 91 of 10 is the 10th", hb.rank(list(range(1, 11)), 91), 10)
    check("spread", hb.spread([7, 1, 5, 3]), "1 / 3 / 7 / 7")
    check("spread empty", hb.spread([]), "none")
    check("share thirds", hb.share(1, 3), "33.33 %")
    check("share two thirds rounds up", hb.share(2, 3), "66.67 %")
    check("share 1/32 half goes up", hb.share(1, 32), "3.13 %")
    check("share 1/16", hb.share(1, 16), "6.25 %")
    check("share all", hb.share(7, 7), "100.00 %")
    check("share of nothing", hb.share(0, 0), "n/a")
    check("shape", hb.shape("Brand new clause 12 for %s. " % A), "Brand new clause <N> for <HASH>.")

    # ---- tokenize
    tok = hb.tokenize
    check("tokenize order", [n for n, _ in tok("mode: full. Consensus<Adaptor>::timerEntry. Nothing to do during accepted phase. consensus phase accepted. ")],
          ["mode", "timer_entry", "accepted_idle", "net_phase"])
    check("tokenize mode change", tok("mode: syncing, changing to tracking. "), [("mode", ("syncing", "tracking"))])
    check("tokenize joined clauses", tok("Proposers:5 nw:50 thrV:3 thrC:4Position change: CTime 81, tx %sshouldPause? not pausing. " % D_),
          [("proposers", ("5", "50", "3", "4")), ("position_change", ("81", D_)), ("pause_check", ()), ("pause_no", ())])
    check("tokenize reached then have", [n for n, _ in tok("currentPercentage: 83, consensus reached. reached.Consensus has been reached. ")],
          ["percentage", "check_reached", "have_consensus"])
    check("tokenize stalled wording", tok("consensus stalled. reached, but stalled.Consensus has been reached. "),
          [("stalled", ()), ("check_reached", (", but stalled",)), ("have_consensus", ())])
    check("tokenize closing reasons are not 'closing'", [n for n, _ in tok("closing ledger because enough others have already. closing ledger. ")],
          ["why_others_closed", "closing"])
    check("tokenize too fast before too early", [n for n, _ in tok("Too fast, not enough proposers. Not reached. No consensus. ")],
          ["check_too_fast", "no_consensus"])
    check("tokenize unknown in the middle", tok("checkLedger. New thing 5. phaseOpen. "),
          [("check_ledger", ()), ("unrecognised", ("New thing 5. ",)), ("phase_open", ())])
    check("tokenize unknown tail without a full stop", tok("phaseOpen. tail"), [("phase_open", ()), ("unrecognised", ("tail",))])
    check("tokenize net_phase only at the end", [n for n, _ in tok("consensus phase open. phaseOpen. ")], ["unrecognised", "phase_open"])
    check("tokenize negative since close", tok("since close: -5. ")[0][0], "unrecognised")
    check("tokenize json with a full stop inside",
          [n for n, _ in tok('Consensus time has expired in round 3; continue until round 8. {"a":"b. c"}. timerEntry finishing in phase establish. ')],
          ["expired_continue", "finishing"])
    check("tokenize unknown with a decimal point", tok("Ver 1.5 here. phaseOpen. "), [("unrecognised", ("Ver 1.5 here. ",)), ("phase_open", ())])
    check("tokenize empty", tok(""), [])
    check("every clause name is unique", len(set(n for n, _ in hb.CLAUSES)), len(hb.CLAUSES))
    check("catalogue size", len(hb.CLAUSES), 73)

    # ---- fixture/normal.log
    d = load("normal.log")
    check("normal lines", (d.lines, d.beats, d.other, d.malformed), (28, 23, 3, 2))
    check("normal window", (hb.iso(d.first), hb.iso(d.last)), ("2026-01-05T10:59:57.000Z", "2026-01-05T12:00:05.000Z"))
    check("normal durations", hb.spread(d.durations), "0 / 0 / 3 / 4")
    check("normal longest duration", (d.duration_top[0], hb.iso(d.duration_top[1])), (4, "2026-01-05T11:00:01.000Z"))
    check("normal gaps", (len(d.gaps), hb.spread(d.gaps)), (22, "1000 / 1000 / 1000 / 3587000"))
    check("normal missed ticks", d.missed_ticks(), 3586)
    check("normal backwards", d.backwards, 0)
    check("normal modes", (dict(d.modes), dict(d.mode_changes)), ({"proposing": 23}, {}))
    check("normal phase at start", dict(d.entry_phase), {"open": 9, "establish": 13, "accepted": 1})
    check("normal phase at end", dict(d.finish_phase), {"establish": 14, "accepted": 5, "open": 3})
    check("normal consensus phase clause", dict(d.net_phase), {
        "open to establish": 3, "establish": 8, "establish to accepted": 5, "accepted": 1,
        "accepted to open": 1, "open": 2, "accepted to establish": 3})
    check("normal close reasons", dict(d.why), {
        ("why_others_closed", True): 3, ("why_no_tx", False): 1, ("why_no_tx", True): 1,
        ("why_under_min_close", False): 1, ("why_not_open_long", False): 1,
        ("why_nothing_against", True): 1, ("why_unexpected", True): 1})
    check("normal open ticks without a reason", d.open_no_decision, 0)
    check("normal closes", (d.closes, d.abandoned, d.accept_without_close, d.pending is not None), (6, 0, 0, True))
    check("normal anyTransactions at close", d.close["any_tx"], [1, 1, 0, 1, 0, 0])
    check("normal prevProposers at close", d.close["prev_proposers"], [6, 5, 4, 4, 1, 2])
    check("normal proposersClosed at close", d.close["closed"], [3, 2, 0, 1, 2, 2])
    check("normal proposersValidated at close", d.close["validated"], [4, 0, 0, 1, 3, 2])
    check("normal openTime at close", d.close["open_ms"], [990, 3500, 1000, 100, 999, 998])
    check("normal timeSincePrevClose at close", d.close["since_ms"], [3000, -2000, 20000, 601000, 3000, 3000])
    check("normal positions at close", d.close["positions"], [3, 2, 0, 1, 0, 1])
    check("normal negative since close", (d.negative_since, d.close_agree_no), (1, 1))
    check("normal idle and resolution", (dict(d.idle), dict(d.resolution)), ({20000: 9}, {10: 9}))
    check("normal disputes", (d.dispute_seen, d.dispute_new, d.dispute_same, d.dispute_compared, d.dispute_total, d.dispute_ticks),
          (4, 3, 1, 2, 2, 1))
    check("normal establish outcomes", dict(d.outcome), {
        "cutoff": 5, "tx_not_ct": 1, "pause_yes": 1, "min_not_reached": 2, "check_too_early": 1,
        "check_too_fast": 1, "expired_continue": 1, "no_consensus": 1})
    check("normal pause", dict(d.pause), {"pause_early": 8, "pause_no": 2, "pause_yes": 1})
    check("normal percentage when not reached", dict(d.percent_not_reached), {50: 1})
    check("normal rounds", len(d.rounds), 5)
    want = [
        # establish_ms, converge, prev_round, ticks, proposers, prev, agree, pct, nw, participants, no_cons, tx_not_ct, no_ct, pos_changes, stalled
        (4000, 80, 2500, 4, 5, 6, 4, 83, 70, 5, 1, 1, 2, 1, 0),
        (2500, 50, 4000, 2, 4, 5, 4, 100, 50, 3, 0, 0, 0, 0, 0),
        (4000, 80, 2000, 4, 4, 4, 3, "", 70, 4, 0, 0, 0, 0, 1),
        (17000, 11, 700000, 2, 1, 4, 0, "", 95, 1, 0, 0, 0, 0, 0),
        (2000, 40, 17000, 1, 2, 1, 0, 100, 50, 2, 0, 0, 0, 0, 0)]
    keys = ("establish_ms", "converge_percent", "previous_round_ms", "ticks", "proposers", "previous_proposers", "agree",
            "percentage", "needed_weight", "participants", "no_consensus", "tx_not_ct", "no_close_time", "position_changes", "stalled")
    for i, w in enumerate(want):
        r = d.rounds[i] if i < len(d.rounds) else {}
        check("normal round %d" % (i + 1), tuple(r.get(k) for k in keys), w)
    want = [(1, 3, 4, 990, 3000, 3, 2), (1, 2, 0, 3500, -2000, 2, 0), (0, 0, 0, 1000, 20000, 0, 0),
            (1, 1, 1, 100, 601000, 1, 0), (0, 2, 3, 999, 3000, 0, 0)]
    keys = ("any_tx", "proposers_closed", "proposers_validated", "open_ms", "since_close_ms", "positions_at_close", "disputes_at_close")
    for i, w in enumerate(want):
        r = d.rounds[i] if i < len(d.rounds) else {}
        check("normal round %d at its close" % (i + 1), tuple(r.get(k) for k in keys), w)
    check("normal round 1 times", (hb.iso(d.rounds[0]["closed_at"]), hb.iso(d.rounds[0]["accepted_at"])),
          ("2026-01-05T10:59:57.000Z", "2026-01-05T11:00:01.000Z"))
    check("normal round 5 times", (hb.iso(d.rounds[4]["closed_at"]), hb.iso(d.rounds[4]["accepted_at"])),
          ("2026-01-05T12:00:03.000Z", "2026-01-05T12:00:04.000Z"))
    check("normal pending round", (hb.iso(d.pending["closed_at"]), d.pending["ticks"], d.pending["positions_at_close"]),
          ("2026-01-05T12:00:05.000Z", 0, 1))
    check("normal hour rows", hb.hour_rows(d), [
        ["2026-01-05T10:00Z", 3, 1, 2, 1, 0, 1, 0, 1, 0, 2, "", ""],
        ["2026-01-05T11:00Z", 14, 5, 8, 2, 3, 0, 1, 0, 0, 4, 4000, 4000],
        ["2026-01-05T12:00Z", 6, 3, 3, 3, 2, 0, 0, 0, 1, 0, 2000, 17000]])
    check("normal clause counts", [(k, d.clauses.get(k, 0), d.clause_lines.get(k, 0)) for k in (
        "percentage", "no_consensus", "dispute_set", "reached_params", "check", "have_consensus", "check_reached",
        "finishing", "net_time", "too_long", "unrecognised")], [
        ("percentage", 11, 7), ("no_consensus", 4, 3), ("dispute_set", 4, 2), ("reached_params", 12, 8), ("check", 10, 10),
        ("have_consensus", 6, 6), ("check_reached", 4, 4), ("finishing", 22, 22), ("net_time", 22, 22), ("too_long", 2, 2),
        ("unrecognised", 0, 0)])
    csv = hb.rounds_csv(d).split("\n")
    check("normal rounds.csv size", (len(csv), csv[-1]), (7, ""))
    check("normal rounds.csv header", csv[0], ",".join(hb.ROUND_COLUMNS))
    check("normal rounds.csv row 1", csv[1],
          "2026-01-05T11:00:01.000Z,2026-01-05T10:59:57.000Z,%s,1,3,4,990,3000,3,2,4,4000,80,2500,5,6,4,0,83,70,5,1,1,2,1,0" % A)
    check("normal rounds.csv row 3", csv[3],
          "2026-01-05T11:00:13.000Z,2026-01-05T11:00:09.000Z,%s,0,0,0,1000,20000,0,0,4,4000,80,2000,4,4,3,0,,70,4,0,0,0,0,1" % A)
    check("normal hours.csv", hb.hours_csv(d).split("\n"), [
        ",".join(hb.HOUR_COLUMNS), "2026-01-05T10:00Z,3,1,2,1,0,1,0,1,0,2,,",
        "2026-01-05T11:00Z,14,5,8,2,3,0,1,0,0,4,4000,4000", "2026-01-05T12:00Z,6,3,3,3,2,0,0,0,1,0,2000,17000", ""])

    with open(os.path.join(FIX, "normal.log"), encoding="utf-8") as f:
        lines = f.read().split("\n")
    m = hb.Decoder()          # lines 8 and 9 alone: a file that starts in the middle of a round
    m.feed(lines[7] + "\n")
    m.feed(lines[8] + "\n")
    check("mid-round start", (m.beats, m.closes, m.accept_without_close, len(m.rounds), dict(m.outcome)),
          (2, 0, 1, 1, {"tx_not_ct": 1, "cutoff": 1}))
    check("mid-round start csv row", hb.rounds_csv(m).split("\n")[1],
          "2026-01-05T11:00:01.000Z,," + A + ",,,,,,,,,4000,80,2500,5,6,4,0,83,70,5,,,,,0")
    check("mid-round start report", section(hb.report(m, "x", "x"), "Rounds")[2:9], [
        "| Rounds accepted (`Converge cutoff`) | 1 |", "| Closed but not accepted before the next close | 0 |",
        "| Accepted with no close seen (start of file) | 1 |", "| Closed, not yet accepted at the end of the file | 0 |",
        "| Establish length in ms: min / median / 95th / max | 4000 / 4000 / 4000 / 4000 |",
        "| Establish heartbeats per round: min / median / 95th / max | none |",
        "| Rounds with a `no consensus yet` heartbeat | 0 |"])
    v = hb.Decoder()          # line 5 with a different network ledger id: the round keeps the previous ledger's id
    v.feed(lines[4].replace("network ledgerid " + A, "network ledgerid " + B) + "\n")
    check("previous ledger id of a round", (v.closes, v.pending["prev_ledger"] if v.pending else None), (1, A))

    # ---- the report of normal.log
    rep = hb.report(d, "normal.log", "abc123", "A note.\n")
    check("report title", rep.split("\n")[0], "# Consensus heartbeat report")
    check("report ends with one newline", (rep.endswith("|\n"), rep.endswith("\n\n")), (True, False))
    check("report input", section(rep, "Input"), [
        "| Item | Value |", "| --- | --- |", "| File | `normal.log` |", "| SHA-256 of the bytes read | `abc123` |",
        "| Lines read | 28 |", "| Heartbeat lines decoded | 23 |",
        "| Heartbeat lines that could not be read (bad time or duration) | 2 |", "| Other lines (ignored) | 3 |",
        "| First heartbeat | 2026-01-05T10:59:57.000Z |", "| Last heartbeat | 2026-01-05T12:00:05.000Z |",
        "| Decoder | hbdecode.py 1.0 |", "A note."])
    check("report without a note", "A note." in hb.report(d, "normal.log", "abc123"), False)
    check("report timer", section(rep, "The timer itself"), [
        "| Item | Value |", "| --- | --- |", "| Gaps between consecutive heartbeats | 22 |",
        "| Gap in ms: min / median / 95th / max | 1000 / 1000 / 1000 / 3587000 |",
        "| Gaps of 1500 ms or more (late heartbeats) | 1 |", "| Timer ticks missing in those gaps | 3586 |",
        "| Lines whose time is earlier than the line before | 0 |",
        "| `duration` field in ms: min / median / 95th / max | 0 / 0 / 3 / 4 |",
        "| Heartbeats with `duration` of 10 ms or more | 0 |", "| Longest `duration` | 4 ms at 2026-01-05T11:00:01.000Z |",
        "Five longest gaps:", "| Gap (ms) | Ends at |", "| --- | --- |", "| 3587000 | 2026-01-05T12:00:00.000Z |",
        "| 1000 | 2026-01-05T10:59:58.000Z |", "| 1000 | 2026-01-05T10:59:59.000Z |", "| 1000 | 2026-01-05T11:00:00.000Z |",
        "| 1000 | 2026-01-05T11:00:01.000Z |"])
    check("report mode and phase", section(rep, "Mode and phase at each heartbeat"), [
        "| Operating mode | Heartbeats | Share |", "| --- | --- | --- |", "| proposing | 23 | 100.00 % |",
        "| Mode change | Count |", "| --- | --- |", "| none | 0 |",
        "| Phase when the heartbeat started | Heartbeats (about seconds) | Share |", "| --- | --- | --- |",
        "| accepted | 1 | 4.35 % |", "| establish | 13 | 56.52 % |", "| open | 9 | 39.13 % |",
        "| Phase when the heartbeat ended | Heartbeats | Share |", "| --- | --- | --- |",
        "| accepted | 5 | 21.74 % |", "| establish | 14 | 60.87 % |", "| open | 3 | 13.04 % |",
        "| `consensus phase` at the end of the line | Heartbeats | Share |", "| --- | --- | --- |",
        "| accepted | 1 | 4.35 % |", "| accepted to establish | 3 | 13.04 % |", "| accepted to open | 1 | 4.35 % |",
        "| establish | 8 | 34.78 % |", "| establish to accepted | 5 | 21.74 % |", "| open | 2 | 8.70 % |",
        "| open to establish | 3 | 13.04 % |"])
    op = section(rep, "Open phase: why the ledger was closed or kept open")
    check("report close reasons", op[2:9], [
        "| `why_unexpected` | unexpected timing values (closes at once) | 1 | 0 |",
        "| `why_others_closed` | more than half of the previous proposers have closed or validated | 3 | 0 |",
        "| `why_no_tx` | no transactions: waits for the idle interval | 1 | 1 |",
        "| `why_under_min_close` | open for less than ledgerMIN_CLOSE | 0 | 1 |",
        "| `why_not_open_long` | open for less than half the previous round | 0 | 1 |",
        "| `why_nothing_against` | nothing against closing | 1 | 0 |",
        "| (none) | no reason clause on the line | 0 | 0 |"])
    check("report close values", op[11:22], [
        "| Open-phase heartbeats | 9 |", "| Ledgers closed | 6 |", "| with transactions in the open ledger | 3 (50.00 %) |",
        "| `prevProposers`: min / median / 95th / max | 1 / 4 / 6 / 6 |",
        "| `proposersClosed`: min / median / 95th / max | 0 / 2 / 3 / 3 |",
        "| `proposersValidated`: min / median / 95th / max | 0 / 1 / 4 / 4 |",
        "| `openTime` in ms: min / median / 95th / max | 100 / 998 / 3500 / 3500 |",
        "| `timeSincePrevClose` in ms: min / median / 95th / max | -2000 / 3000 / 601000 / 601000 |",
        "| `since close` below zero | 1 |",
        "| previous ledger closed without close-time agreement (`closeAgree: 0`) | 1 |",
        "| peer positions already held: min / median / 95th / max | 0 / 1 / 3 / 3 |"])
    check("report idle and sets", op[22:], [
        "| Idle interval (ms) | Open-phase heartbeats |", "| --- | --- |", "| 20000 | 9 |",
        "| `previous ledger close time resolution` as printed (labelled ms; the value is in seconds) | Open-phase heartbeats |",
        "| --- | --- |", "| 10 | 9 |", "| Peer transaction sets at the close | Count |", "| --- | --- |",
        "| `createDisputes` calls | 4 |", "| new set (`new set? 0`) | 3 |", "| set already compared (`new set? 1`) | 1 |",
        "| new set identical to ours | 1 |", "| new set different from ours (compared) | 2 |",
        "| disputed transactions found | 2 |", "| closes with at least one disputed transaction | 1 |"])
    check("report establish", section(rep, "Establish phase: what each heartbeat decided"), [
        "| Outcome | Meaning | Heartbeats | Share |", "| --- | --- | --- | --- |",
        "| `cutoff` | consensus reached, round accepted | 5 | 38.46 % |",
        "| `tx_not_ct` | transactions agreed, close time not yet | 1 | 7.69 % |",
        "| `pause_yes` | paused for lagging validators | 1 | 7.69 % |",
        "| `min_not_reached` | before ledgerMIN_CONSENSUS (first second) | 2 | 15.38 % |",
        "| `check_too_early` | checkConsensus: not past ledgerMIN_CONSENSUS | 1 | 7.69 % |",
        "| `check_too_fast` | too fast, not enough proposers | 1 | 7.69 % |",
        "| `expired_continue` | time expired, continuing | 1 | 7.69 % |",
        "| `no_consensus` | no consensus yet | 1 | 7.69 % |", "| `other` | other | 0 | 0.00 % |",
        "| Pause check | Heartbeats |", "| --- | --- |", "| `Not pausing (early)` | 8 |", "| `not pausing` | 2 |",
        "| `pausing` | 1 |", "| `currentPercentage` on a `no consensus yet` heartbeat | Heartbeats |", "| --- | --- |",
        "| 50 | 1 |"])
    check("report rounds", section(rep, "Rounds"), [
        "| Item | Value |", "| --- | --- |", "| Rounds accepted (`Converge cutoff`) | 5 |",
        "| Closed but not accepted before the next close | 0 |", "| Accepted with no close seen (start of file) | 0 |",
        "| Closed, not yet accepted at the end of the file | 1 |",
        "| Establish length in ms: min / median / 95th / max | 2000 / 4000 / 17000 / 17000 |",
        "| Establish heartbeats per round: min / median / 95th / max | 1 / 2 / 4 / 4 |",
        "| Rounds with a `no consensus yet` heartbeat | 1 |", "| Rounds that waited for close-time agreement | 1 |",
        "| Rounds in which our position changed | 1 |", "| Rounds accepted as stalled | 1 |",
        "| Proposers at acceptance: min / median / 95th / max | 1 / 4 / 5 / 5 |",
        "| Agreeing proposers at acceptance: min / median / 95th / max | 0 / 3 / 4 / 4 |",
        "| Rounds accepted with a proposer not agreeing | 4 |",
        "| `currentPercentage` at acceptance: min / median / 95th / max | 83 / 100 / 100 / 100 |",
        "| Rounds with fewer proposers than the round before | 3 |",
        "| Establish length, nearest second | Rounds | Share |", "| --- | --- | --- |", "| 2 | 1 | 20.00 % |",
        "| 3 | 1 | 20.00 % |", "| 4 | 2 | 40.00 % |", "| 17 | 1 | 20.00 % |",
        "| `convergePercent_` at acceptance | Rounds | Share |", "| --- | --- | --- |", "| 11 | 1 | 20.00 % |",
        "| 40 | 1 | 20.00 % |", "| 50 | 1 | 20.00 % |", "| 80 | 2 | 40.00 % |",
        "| Proposers at acceptance | Rounds | Share |", "| --- | --- | --- |", "| 1 | 1 | 20.00 % |", "| 2 | 1 | 20.00 % |",
        "| 4 | 2 | 40.00 % |", "| 5 | 1 | 20.00 % |",
        "| `neededWeight` at acceptance | Rounds | Share |", "| --- | --- | --- |", "| 50 | 2 | 40.00 % |",
        "| 70 | 2 | 40.00 % |", "| 95 | 1 | 20.00 % |"])
    check("report per hour", section(rep, "Per hour (UTC)")[2:], [
        "| 2026-01-05T10:00Z | 3 | 1 | 2 | 1 | 0 | 1 | 0 | 1 | 0 | 2 |  |  |",
        "| 2026-01-05T11:00Z | 14 | 5 | 8 | 2 | 3 | 0 | 1 | 0 | 0 | 4 | 4000 | 4000 |",
        "| 2026-01-05T12:00Z | 6 | 3 | 3 | 3 | 2 | 0 | 0 | 0 | 1 | 0 | 2000 | 17000 |"])
    cl = section(rep, "Clauses seen")
    check("report clause table", (len(cl), cl[2], cl[5], cl[-1]), (
        75, "| `disconnected_set` | 0 | 0 |", "| `mode` | 23 | 23 |", "| `no_consensus` | 4 | 3 |"))
    check("report clause table order", [line.split("`")[1] for line in cl[2:]], [n for n, _ in hb.CLAUSES])
    check("report nothing unrecognised", section(rep, "Text the decoder did not recognise"),
          ["| Item | Value |", "| --- | --- |", "| Pieces | 0 |", "| Lines with at least one | 0 |"])

    # ---- CRLF copy and gzip copy give the same figures
    c = load("normal-crlf.log")
    check("crlf same report", hb.report(c, "normal.log", "abc123", "A note.\n"), rep)
    with open(os.path.join(FIX, "normal.log"), "rb") as f:
        plain = f.read()
    g, sha = hb.decode_stream(io.BytesIO(plain), False)
    check("decode_stream plain", (hb.report(g, "normal.log", "abc123", "A note.\n") == rep, sha), (True, hashlib.sha256(plain).hexdigest()))
    packed = gzip.compress(plain, 6, mtime=0)
    g, sha = hb.decode_stream(io.BytesIO(packed), True)
    check("decode_stream gzip hashes the compressed bytes", (hb.report(g, "normal.log", "abc123", "A note.\n") == rep, sha),
          (True, hashlib.sha256(packed).hexdigest()))
    g, sha = hb.decode_stream(io.BytesIO(b""), False)
    check("decode_stream empty", (g.lines, g.beats, sha), (0, 0, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"))
    er = hb.report(g, "empty", sha)
    check("empty report window", [x for x in section(er, "Input") if "heartbeat" in x],
          ["| First heartbeat | none |", "| Last heartbeat | none |"])
    check("empty report timer", section(er, "The timer itself")[2:], [
        "| Gaps between consecutive heartbeats | 0 |", "| Gap in ms: min / median / 95th / max | none |",
        "| Gaps of 1500 ms or more (late heartbeats) | 0 |", "| Timer ticks missing in those gaps | 0 |",
        "| Lines whose time is earlier than the line before | 0 |", "| `duration` field in ms: min / median / 95th / max | none |",
        "| Heartbeats with `duration` of 10 ms or more | 0 |", "| Longest `duration` | none |"])
    check("empty report rounds", section(er, "Rounds")[2:4] + section(er, "Rounds")[-3:], [
        "| Rounds accepted (`Converge cutoff`) | 0 |", "| Closed but not accepted before the next close | 0 |",
        "| `neededWeight` at acceptance | Rounds | Share |", "| --- | --- | --- |", "| none | 0 | n/a |"])
    check("empty csv", (hb.rounds_csv(g), hb.hours_csv(g)), (",".join(hb.ROUND_COLUMNS) + "\n", ",".join(hb.HOUR_COLUMNS) + "\n"))

    # ---- fixture/modes.log
    d = load("modes.log")
    check("modes lines", (d.lines, d.beats, d.other, d.malformed), (8, 8, 0, 0))
    check("modes operating modes", (dict(d.modes), dict(d.mode_changes)), ({"connected": 1, "syncing": 1, "full": 4}, {"syncing to tracking": 1}))
    check("modes phase at start", dict(d.entry_phase), {"(no consensus step)": 2, "open": 2, "establish": 4})
    check("modes phase at end", dict(d.finish_phase), {"open": 1, "establish": 5, "accepted": 1})
    check("modes consensus phase clause", dict(d.net_phase), {"open": 1, "open to establish": 1, "establish": 3, "establish to accepted": 1})
    check("modes close reasons", dict(d.why), {("why_no_tx", False): 1, ("why_others_closed", True): 2})
    check("modes closes", (d.closes, d.abandoned, d.accept_without_close, d.pending), (2, 1, 0, None))
    check("modes outcomes", (dict(d.outcome), dict(d.pause), dict(d.percent_not_reached)),
          ({"min_not_reached": 2, "no_consensus": 1, "cutoff": 1}, {"pause_early": 2}, {}))
    check("modes round", [d.rounds[0].get(k) for k in hb.ROUND_COLUMNS[2:]] if d.rounds else None,
          [B, 1, 4, 0, 997, 3000, 4, 0, 2, 16000, 320, 2000, 0, 4, 0, 0, "", "", 0, 1, 0, 0, 0, 0])
    check("modes round count", len(d.rounds), 1)
    check("modes close lists", (d.close["any_tx"], d.close["positions"], d.close["closed"]), ([0, 1], [3, 4], [3, 4]))
    check("modes clause counts", [(k, d.clauses.get(k, 0), d.clause_lines.get(k, 0)) for k in (
        "disconnected_set", "disconnected_still", "connected_set", "view_changed", "state_on_change", "prev_mismatch",
        "handle_wrong", "bow_out", "prev_equal", "have_ledger", "still_wrong", "start_round", "peer_proposals",
        "consider_close", "changed_phase", "timer_entry", "phase", "finishing", "alone_reached", "alone_not_reached",
        "check_reached", "unrecognised")], [
        ("disconnected_set", 1, 1), ("disconnected_still", 1, 1), ("connected_set", 1, 1), ("view_changed", 2, 2),
        ("state_on_change", 2, 2), ("prev_mismatch", 1, 1), ("handle_wrong", 3, 3), ("bow_out", 1, 1), ("prev_equal", 1, 1),
        ("have_ledger", 1, 1), ("still_wrong", 1, 1), ("start_round", 1, 1), ("peer_proposals", 1, 1), ("consider_close", 1, 1),
        ("changed_phase", 1, 1), ("timer_entry", 7, 6), ("phase", 7, 6), ("finishing", 7, 6), ("alone_reached", 1, 1),
        ("alone_not_reached", 2, 1), ("check_reached", 1, 1), ("unrecognised", 0, 0)])
    seen = set(k for k, v in d.clauses.items() if v)
    seen |= set(k for k, v in load("normal.log").clauses.items() if v)
    check("every clause of the catalogue is in normal.log or modes.log", sorted(n for n, _ in hb.CLAUSES if n not in seen), [])
    rep = hb.report(d, "modes.log", "x")
    check("modes report mode table", section(rep, "Mode and phase at each heartbeat")[2:9], [
        "| connected | 1 | 12.50 % |", "| full | 4 | 50.00 % |", "| syncing | 1 | 12.50 % |",
        "| Mode change | Count |", "| --- | --- |", "| syncing to tracking | 1 |",
        "| Phase when the heartbeat started | Heartbeats (about seconds) | Share |"])
    check("modes report rounds", section(rep, "Rounds")[3:5] + section(rep, "Rounds")[12:17], [
        "| Closed but not accepted before the next close | 1 |", "| Accepted with no close seen (start of file) | 0 |",
        "| Proposers at acceptance: min / median / 95th / max | 0 / 0 / 0 / 0 |",
        "| Agreeing proposers at acceptance: min / median / 95th / max | 0 / 0 / 0 / 0 |",
        "| Rounds accepted with a proposer not agreeing | 0 |",
        "| `currentPercentage` at acceptance: min / median / 95th / max | none |",
        "| Rounds with fewer proposers than the round before | 1 |"])

    # ---- fixture/timer.log
    d = load("timer.log")
    check("timer lines", (d.lines, d.beats, d.backwards), (9, 9, 1))
    check("timer gaps in file order", d.gaps, [1000, 1499, 1500, 2600, 3500, 0, 36676794000])
    check("timer gap spread", hb.spread(d.gaps), "0 / 1500 / 36676794000 / 36676794000")
    check("timer missed ticks", d.missed_ticks(), 36676799)
    check("timer durations", (d.durations, d.duration_top[0], hb.iso(d.duration_top[1])),
          ([9, 10, 1234, 0, 0, 0, 0, 0, 0], 1234, "2026-12-31T23:59:59.499Z"))
    check("timer window", (hb.iso(d.first), hb.iso(d.last)), ("2026-12-31T23:59:57.000Z", "2028-02-29T12:00:00.000Z"))
    check("timer hour rows", hb.hour_rows(d), [
        ["2026-12-31T23:00Z", 3, 0, 3, 0, 0, 0, 0, 0, 0, 1234, "", ""],
        ["2027-01-01T00:00Z", 5, 0, 5, 0, 0, 0, 0, 0, 3, 0, "", ""],
        ["2028-02-29T12:00Z", 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, "", ""]])
    check("timer report", section(hb.report(d, "timer.log", "x"), "The timer itself")[2:], [
        "| Gaps between consecutive heartbeats | 7 |", "| Gap in ms: min / median / 95th / max | 0 / 1500 / 36676794000 / 36676794000 |",
        "| Gaps of 1500 ms or more (late heartbeats) | 4 |", "| Timer ticks missing in those gaps | 36676799 |",
        "| Lines whose time is earlier than the line before | 1 |",
        "| `duration` field in ms: min / median / 95th / max | 0 / 0 / 1234 / 1234 |",
        "| Heartbeats with `duration` of 10 ms or more | 2 |", "| Longest `duration` | 1234 ms at 2026-12-31T23:59:59.499Z |",
        "Five longest gaps:", "| Gap (ms) | Ends at |", "| --- | --- |", "| 36676794000 | 2028-02-29T12:00:00.000Z |",
        "| 3500 | 2027-01-01T00:00:07.099Z |", "| 2600 | 2027-01-01T00:00:03.599Z |", "| 1500 | 2027-01-01T00:00:00.999Z |",
        "| 1499 | 2026-12-31T23:59:59.499Z |"])
    check("timer outcomes", (dict(d.outcome), dict(d.entry_phase), len(d.rounds), d.pending), ({"min_not_reached": 9}, {"establish": 9}, 0, None))

    # ---- fixture/unknown.log
    d = load("unknown.log")
    check("unknown lines", (d.lines, d.beats), (3, 3))
    check("unknown pieces", (d.clauses.get("unrecognised", 0), d.unknown_lines), (4, 2))
    check("unknown shapes", dict(d.unknown), {"Brand new clause <N> for <HASH>.": 2, "consensus phase open.": 1, "trailing words": 1})
    check("unknown open ticks", (dict(d.entry_phase), d.open_no_decision, dict(d.why), d.closes, dict(d.net_phase)),
          ({"open": 3}, 1, {}, 0, {"open": 2}))
    rep = hb.report(d, "unknown.log", "x")
    check("unknown report", section(rep, "Text the decoder did not recognise"), [
        "| Item | Value |", "| --- | --- |", "| Pieces | 4 |", "| Lines with at least one | 2 |",
        "| Text (numbers and hashes replaced) | Times |", "| --- | --- |", "| `Brand new clause <N> for <HASH>.` | 2 |",
        "| `consensus phase open.` | 1 |", "| `trailing words` | 1 |"])
    check("unknown report open table", section(rep, "Open phase: why the ledger was closed or kept open")[8:12], [
        "| (none) | no reason clause on the line | 0 | 1 |", "| At the heartbeat that closed the ledger | Value |", "| --- | --- |",
        "| Open-phase heartbeats | 1 |"])
    d2 = hb.Decoder()
    for i in range(25):
        d2.feed("2026-Jun-01 01:00:%02d.000000000 UTC NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration 0.000s. Odd%sthing %d|x. " % (i, "a" * i, i))
    rows = section(hb.report(d2, "many", "x"), "Text the decoder did not recognise")
    check("first of equal durations is the longest", (d2.duration_top[0], hb.iso(d2.duration_top[1])), (0, "2026-06-01T01:00:00.000Z"))
    check("unknown list is capped at 20, sorted by text, bars replaced", (len(rows), rows[6], rows[-1]),
          (26, "| `Odd" + "a" * 24 + "thing <N>/x.` | 1 |", "| `Oddaaaaathing <N>/x.` | 1 |"))

    # ---- command line
    tmp = tempfile.mkdtemp(prefix="hbdecode-selftest.")
    try:
        gz = os.path.join(tmp, "normal.log.gz")
        with open(gz, "wb") as f:
            f.write(packed)
        note = os.path.join(tmp, "note.md")
        with open(note, "w", encoding="utf-8") as f:
            f.write("A note.\n")
        paths = [os.path.join(tmp, n) for n in ("REPORT.md", "rounds.csv", "hours.csv")]
        rc = hb.main([gz, "--report", paths[0], "--rounds", paths[1], "--hours", paths[2], "--name", "normal.log", "--note-file", note])
        d = load("normal.log")
        got = [open(p, encoding="utf-8").read() for p in paths]
        check("cli exit status", rc, 0)
        check("cli report", got[0], hb.report(d, "normal.log", hashlib.sha256(packed).hexdigest(), "A note.\n"))
        check("cli csv files", (got[1], got[2]), (hb.rounds_csv(d), hb.hours_csv(d)))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hb.main([os.path.join(FIX, "timer.log")])
        check("cli report to standard output, name defaults to the path",
              (rc, buf.getvalue().split("\n")[6]), (0, "| File | `%s` |" % os.path.join(FIX, "timer.log")))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = hb.main([os.path.join(tmp, "missing.log")])
        check("cli missing file", (rc, err.getvalue().startswith("hbdecode: ")), (2, True))
        bad = os.path.join(tmp, "bad.gz")
        with open(bad, "wb") as f:
            f.write(b"not gzip")
        with contextlib.redirect_stderr(io.StringIO()):
            rc = hb.main([bad])
        check("cli file that is not gzip", rc, 2)
    finally:
        for n in os.listdir(tmp):
            os.remove(os.path.join(tmp, n))
        os.rmdir(tmp)

    print("%d checks, %d failed" % (count[0], count[1]), file=out)
    return count[0], count[1]


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    import hbdecode
    sys.exit(1 if run(hbdecode)[1] else 0)
