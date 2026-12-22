#!/usr/bin/env python3
"""Self-test for ctvotes.py. Prints one line per check; exit 1 if any fails.

The fixture (fixture/events.txt) is hand-built: one round per parsing branch.
Every expected value below was worked out by hand from the fixture's lines
(the working is in the comment above each group), not copied from a run.

  python3 selftest.py
"""
import gzip
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ctvotes as c  # noqa: E402

FIX = os.path.join(HERE, "fixture", "events.txt")
passed = failed = 0


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print("ok    %s" % name)
    else:
        failed += 1
        print("FAIL  %s: got %r, want %r" % (name, got, want))


with open(FIX, encoding="utf-8") as f:
    rounds, meta = c.parse_lines(f)
s = c.summarise(rounds, meta)
by = {r["ledger"]: r for r in rounds}

# --- unit: helpers -----------------------------------------------------------
m = c.LINE.match("2026-Dec-22 03:00:04.115144563 UTC NetworkOPs:NFO x")
check("timestamp: nanoseconds since epoch", c.ts_ns(m), 1797908404115144563)
check("timestamp: printed back to the millisecond", c.utc_ms(1797908404115144563),
      "2026-12-22T03:00:04.115Z")
check("rounding: ...14 at 10 s goes down to ...10", c.round_close(1014, 10), 1010)
check("rounding: ...15 at 10 s goes up to ...20", c.round_close(1015, 10), 1020)
check("rounding: a multiple stays", c.round_close(1020, 10), 1020)
# five votes 1017,1017,1017,1018 and own 1020: third of five is 1017 -> -3;
# mean (3051+1018+1020+2)//5 = 1018 -> -2
check("offset rule: median with an outlier", c.offset_median(1020, {1017: 3, 1018: 1}), -3)
check("offset rule: mean with an outlier", c.offset_mean(1020, {1017: 3, 1018: 1}), -2)
# four votes 1023,1023,1024,1024: lower median is the second -> 1023 -> 0;
# mean (2046+2048+2)//4 = 1024 -> +1
check("offset rule: lower median on an even count", c.offset_median(1023, {1023: 1, 1024: 2}), 0)
check("offset rule: mean on an even count", c.offset_mean(1023, {1023: 1, 1024: 2}), 1)
check("offset rule: no peers", c.offset_median(1000, {}), 0)
check("percentile: median of 1..10 is the 5th", c.rank(list(range(1, 11)), 50), 5)
check("percentile: p90 of 1..10 is the 9th", c.rank(list(range(1, 11)), 90), 9)
check("percentile: p99 of 1..10 is the 10th", c.rank(list(range(1, 11)), 99), 10)
check("percentile: single value", c.rank([7], 50), 7)
check("percentile: empty list", c.rank([], 50), None)
check("share bucket: 25 of 25", c.share_bucket(25, 25), "100%")
check("share bucket: 9 of 10 is in 90% to <100%", c.share_bucket(9, 10), "90% to <100%")
check("share bucket: 22 of 25 (88%) is in 75% to <90%", c.share_bucket(22, 25), "75% to <90%")
check("share bucket: 3 of 4 is in 75% to <90%", c.share_bucket(3, 4), "75% to <90%")
check("share bucket: 1 of 2 is in 50% to <75%", c.share_bucket(1, 2), "50% to <75%")
check("share bucket: 2 of 5 is under 50%", c.share_bucket(2, 5), "under 50%")

# --- input accounting --------------------------------------------------------
with open(FIX, encoding="utf-8") as f:
    nonempty = sum(1 for x in f if x.strip())
check("input: every non-empty line counted", meta["lines"], nonempty)
check("input: line without a timestamp skipped", meta["skipped_no_timestamp"], 1)
check("input: line of another partition counted apart", meta["other_partitions"], 1)
check("input: three unknown messages counted (one per partition)", meta["unrecognised"], 3)
check("input: unknown message kept as an example", meta["unrecognised_examples"],
      ["Unknown message quoting: We have TX consensus but not CT consensus"])
# heartbeats at 00:00:02, :05, :07.021, :08, :12, :14.060, :15, :15.500, :18, :22
check("input: heartbeat lines", meta["heartbeats"], 10)

# --- rounds: boundaries ------------------------------------------------------
check("rounds: one record per 'Consensus time for' line",
      [r["ledger"] for r in rounds], [99, 100, 101, 102, 103, 104, 106, 107])
check("rounds: record before the first start line is marked truncated",
      [r["ledger"] for r in rounds if r["truncated"]], [99])
check("rounds: unfinished last round is dropped and counted", meta["tail_incomplete"], 1)
check("rounds: used", s["rounds"]["used"], 7)
check("rounds: jump from 104 to 106 counted as a gap", s["rounds"]["ledger_gaps"], 1)
check("rounds: round without a vote block (ledger 106)", s["rounds"]["without_vote_block"], 1)
check("rounds: CNF hash differing from the next LCL (ledger 104)", meta["lcl_mismatch"], 1)
check("rounds: onAccept seq 999 differing from ledger 104", meta["onaccept_seq_mismatch"], 1)

# --- branch: unanimous round (ledger 100: own 1003, 4 peers 1003) ------------
r = by[100]
check("unanimous: tally", r["tally"], {1003: 5})
check("unanimous: one distinct second, spread 0", (r["distinct_times"], r["spread_s"]), (1, 0))
check("unanimous: own with the most-named", r["own_with_plurality"], 1)
# start 00:00:01.010, converge 00:00:04.010; previous converge 00:00:01.001
check("timing: start to converge", r["round_ms"], 3000)
check("timing: converge to converge", r["accept_to_accept_ms"], 3009)
# Advancing 100 at 00:00:04.250
check("timing: validated 240 ms after converge", r["validated_after_accept_ms"], 240)

# --- branch: split, own with the majority (ledger 101: own 1006, 3x1006, 1x1007)
r = by[101]
check("split majority: tally includes the own vote", r["tally"], {1006: 4, 1007: 1})
check("split majority: most-named second and its votes",
      (r["plurality_time"], r["plurality_votes"], r["total_votes"]), (1006, 4, 5))
check("split majority: own with the most-named", r["own_with_plurality"], 1)
check("split majority: both seconds round to the same 10 s", r["rounded_distinct"], 1)
check("heartbeat text containing 'Proposers:' and 'Converge cutoff' is not counted",
      (r["establish_steps"], r["ct_no_consensus"]), (1, 0))

# --- branch: own in the minority and earlier, with a disagreement (ledger 102:
#     own 1014, 1x1014, 3x1015; two passes; two NO, one YES, one position change)
r = by[102]
check("minority earlier: tally", r["tally"], {1014: 2, 1015: 3})
check("minority earlier: own not with the most-named", r["own_with_plurality"], 0)
check("minority earlier: own minus most-named", r["own_minus_plurality_s"], -1)
check("minority earlier: 1014 and 1015 round to different 10 s", r["rounded_distinct"], 2)
check("disagreement: one 'not CT consensus' line", r["ct_no_consensus"], 1)
check("disagreement: two passes, nw 50 then 65", (r["establish_steps"], r["nw"]), (2, [50, 65]))
check("disagreement: position change counted", r["position_changes"], 1)
check("disagreement: dispute lines NO and YES", (r["disputes_no"], r["disputes_yes"]), (2, 1))
# start 00:00:07.030, converge 00:00:11.030, previous converge 00:00:07.020
check("disagreement: start to converge", r["round_ms"], 4000)
check("disagreement: converge to converge", r["accept_to_accept_ms"], 4010)
check("positive offset read", (r["offset"], r["offset_count"]), (1, 5))
check("heartbeat 'previous closeAgree: 0' lands on the round before it", r["close_agree"], 0)
check("built old ledger flagged", (r["built_old"], meta["built_old_lines"]), (1, [102]))
# Advancing 102 at 00:00:11.020, converge at 00:00:11.030
check("validated before converge gives a negative delay", r["validated_after_accept_ms"], -10)

# --- branch: own alone and later, negative offset (ledger 103: own 1020, 3x1017, 1x1018)
r = by[103]
check("own alone: tally", r["tally"], {1017: 3, 1018: 1, 1020: 1})
check("own alone: three seconds, spread 3", (r["distinct_times"], r["spread_s"]), (3, 3))
check("own alone: own minus most-named", r["own_minus_plurality_s"], 3)
check("own alone: counted", s["own_vote"]["alone_with_own_time"], 1)
check("negative offset read", r["offset"], -3)
check("negative offset equals the median rule, not the mean rule",
      (r["offset_median_calc"], r["offset_mean_calc"]), (-3, -2))
check("no 'Advancing' line gives no delay", r["validated_after_accept_ms"], None)
# after ledger 103: an establish heartbeat saying 0 (ignored), the phase-open one saying 1
# (taken), then a second phase-open one saying 0 with resolution 30 (ignored)
check("closeAgree: only the first phase-open heartbeat of the next round counts", r["close_agree"], 1)
check("resolution: first phase-open heartbeat of the round counts", by[104]["resolution"], 10)
check("a message that only quotes the disagreement text is not counted", by[107]["ct_no_consensus"], 0)

# --- branch: tie, three peers (ledger 104: own 1023, 1x1023, 2x1024) ---------
r = by[104]
check("tie: flagged, earlier second taken", (r["tie"], r["plurality_time"]), (1, 1023))
check("tie: own counts as with the most-named", r["own_with_plurality"], 1)
check("tie: four votes, three proposers", (r["total_votes"], r["proposers"]), (4, 3))

# --- branch: no vote block, gap before it (ledger 106) -----------------------
r = by[106]
check("no vote block: no tally", (r["has_votes"], r.get("tally")), (False, None))
check("gap: no converge-to-converge time across a gap", r["accept_to_accept_ms"], None)
check("gap: start to converge still measured", r["round_ms"], 3000)
check("after the gap: converge to converge measured again", by[107]["accept_to_accept_ms"], 3010)
check("last round has no closeAgree flag", by[107]["close_agree"], None)

# --- summary -----------------------------------------------------------------
t = s["time_votes"]
check("summary: unanimous 100, 107; split 101-104", (t["unanimous"], t["split"]), (2, 4))
check("summary: unanimous share of 6", t["unanimous_pct"], 33.33)
check("summary: distinct seconds", t["distinct_times"], {"1": 2, "2": 3, "3": 1})
check("summary: spread", t["spread_s"], {"0": 2, "1": 3, "3": 1})
check("summary: ties", t["ties_for_most_votes"], 1)
# shares: 5/5, 4/5, 3/5, 3/5, 2/4, 5/5
check("summary: winning-share buckets", s["winning_share"]["buckets"],
      {"100%": 2, "90% to <100%": 0, "75% to <90%": 1, "50% to <75%": 3, "under 50%": 0})
check("summary: winning share median, p10, min",
      (s["winning_share"]["median_pct"], s["winning_share"]["p10_pct"],
       s["winning_share"]["min_pct"]), (60.0, 50.0, 50.0))
o = s["own_vote"]
check("summary: own with most-named / minority", (o["with_plurality"], o["minority"]), (4, 2))
check("summary: minority earlier / later",
      (o["minority_own_earlier"], o["minority_own_later"]), (1, 1))
check("summary: own minus most-named", o["own_minus_plurality_s"], {"-1": 1, "0": 4, "3": 1})
f_ = s["offset"]
check("summary: offset values", f_["values"], {"-3": 1, "0": 4, "1": 1})
check("summary: offset equals median rule in all six", f_["equals_median_rule"], 6)
check("summary: offset equals mean rule in four (not 103, 104)", f_["equals_mean_rule"], 4)
check("summary: rules differ in two", f_["rules_differ"], 2)
check("summary: bracket count equals votes", f_["count_equals_total_votes"], 6)
d = s["close_time_disagreement"]
check("summary: rounds with a disagreement line", (d["rounds_with_line"], d["lines"]), (1, 1))
check("summary: share of 7 rounds", d["rounds_with_line_pct"], 14.29)
check("summary: timing with the line",
      (d["with"]["accept_to_accept_ms"]["p50"], d["with"]["round_ms"]["p50"]), (4010, 4000))
# without: 3009, 3010, 3010, 3010, 3010 (106 has none)
check("summary: timing without the line",
      (d["without"]["accept_to_accept_ms"]["n"], d["without"]["accept_to_accept_ms"]["mean"],
       d["without"]["accept_to_accept_ms"]["p50"], d["without"]["accept_to_accept_ms"]["min"]),
      (5, 3009.8, 3010, 3009))
check("summary: start-to-converge without the line, six rounds of 3000",
      (d["without"]["round_ms"]["n"], d["without"]["round_ms"]["max"]), (6, 3000))
# all: 3009 + 4 x 3010 + 4010 = 19059 over 6
check("summary: timing over all rounds",
      (s["timing_all"]["accept_to_accept_ms"]["mean"], s["timing_all"]["accept_to_accept_ms"]["p90"]),
      (3176.5, 4010))
check("summary: disagreement only where votes round apart", d["by_rounded_distinct"],
      {"1": {"rounds": 5, "with_line": 0}, "2": {"rounds": 1, "with_line": 1}})
check("summary: one ledger closed without agreement, flag seen for six",
      (d["closed_without_agreement"], d["close_agree_seen"]), (1, 6))
check("summary: resolution read from the heartbeat", d["resolution_s"], {"10": 7})
e = s["establish"]
check("summary: passes per round", e["steps"], {"1": 6, "2": 1})
check("summary: nw of the last pass", e["nw_last"], {"50": 6, "65": 1})
check("summary: position changes and disputes",
      (e["rounds_with_position_change"], e["rounds_with_dispute"],
       e["dispute_lines_no"], e["dispute_lines_yes"]), (1, 1, 2, 1))
check("summary: proposers", s["proposers"], {"3": 1, "4": 6})
check("summary: votes per round", s["total_votes"], {"4": 1, "5": 5})
v = s["validated_after_accept_ms"]
check("summary: validated delay -10, 240, 480", (v["n"], v["min"], v["p50"], v["max"]),
      (3, -10, 240, 480))
h = s["per_hour"]
check("per hour: one hour with all seven rounds", (len(h), h[0]["hour_utc"], h[0]["rounds"]),
      (1, "2026-01-01T00:00", 7))
check("per hour: split, minority, disagreement, offset not 0",
      (h[0]["split"], h[0]["split_pct"], h[0]["own_minority"],
       h[0]["ct_disagreement_rounds"], h[0]["offset_nonzero"]), (4, 66.67, 2, 1, 2))
check("per hour: mean converge to converge", h[0]["mean_accept_to_accept_ms"], 3176.5)

# --- outputs -----------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="ctvotes-selftest-")
try:
    gz = os.path.join(tmp, "events.txt.gz")
    with open(FIX, "rb") as fi, gzip.open(gz, "wb") as fo:
        fo.write(fi.read())
    with c.open_text(gz) as f:
        r2, m2 = c.parse_lines(f)
    check("gz input gives the same summary as plain",
          json.dumps(c.summarise(r2, m2), sort_keys=True), json.dumps(s, sort_keys=True))
    p1, p2 = os.path.join(tmp, "a.csv.gz"), os.path.join(tmp, "b.csv.gz")
    c.write_rounds(rounds, p1)
    c.write_rounds(r2, p2)
    with open(p1, "rb") as a, open(p2, "rb") as b:
        check("rounds file is byte-identical on a second run", a.read() == b.read(), True)
    with open(p1, "rb") as a:
        check("rounds file: gzip header carries no timestamp", a.read()[4:8], b"\x00\x00\x00\x00")
    with gzip.open(p1, "rt", encoding="utf-8") as f:
        rows = f.read().splitlines()
    check("rounds file: header plus one row per record", len(rows), 9)
    check("rounds file: header", rows[0].split(","), c.CSV_FIELDS)
    row = dict(zip(rows[0].split(","), rows[4].split(",")))
    check("rounds file: row of ledger 102",
          (row["ledger"], row["accept_utc"], row["peer_votes"], row["own_with_plurality"],
           row["ct_no_consensus"], row["offset"], row["close_agree"]),
          ("102", "2026-01-01T00:00:11.030Z", "1014:1;1015:3", "0", "1", "1", "0"))
    rep = c.render(s, "fixture/events.txt")
    check("report is identical on a second render", rep == c.render(c.summarise(r2, m2),
                                                                    "fixture/events.txt"), True)
    check("report shows the disagreement count",
          "line: **1 of 7 (14.29%)**, 1 lines in all." in rep, True)
finally:
    for n in os.listdir(tmp):
        os.remove(os.path.join(tmp, n))
    os.rmdir(tmp)

print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
