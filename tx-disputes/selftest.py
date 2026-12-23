#!/usr/bin/env python3
"""selftest.py - checks txdisputes.py against fixture/fixture.log and small
in-memory logs. Prints one line per check; exit 0 = all passed.

    python3 selftest.py

Expected values are written out here by hand from fixture/README.md; none is
taken from the tool.
"""
import contextlib
import gzip
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixture", "fixture.log")


def tid(ch, n):
    """Transaction id used in the fixture: one hex digit 60 times, then a number."""
    return ch * 60 + "%04d" % n


# seq, tx, lines, first, last, flip, first_pass, last_pass, open_last, w_first, w_last,
# w_min, w_max, pct_first, pct_last, counter_max, counter_ok, voters, yes_first
DISPUTES = [
    (101, tid("1", 1), 1, "NO", "NO", False, 1, 1, True, 4, 4, 4, 4, 40, 40, 1, True, 25, "1"),
    (102, tid("2", 2), 2, "NO", "NO", False, 1, 2, True, 48, 44, 44, 48, 40, 60, 2, True, 25, "12"),
    (102, tid("3", 3), 1, "YES", "YES", False, 1, 1, False, 96, 96, 96, 96, 40, 40, 1, True, 25, "24"),
    (103, tid("4", 4), 1, "YES", "YES", False, 2, 2, True, 88, 88, 88, 88, 66, 66, 1, True, 25, "22"),
    (104, tid("5", 5), 2, "NO", "YES", True, 1, 3, True, 48, 52, 48, 52, 40, 80, 1, True, 25, "12"),
    (105, tid("6", 6), 2, "NO", "NO", False, 1, 2, True, 20, 20, 20, 20, 40, 60, 3, False, 25, "5"),
    (106, tid("7", 7), 1, "NO", "NO", False, 1, 1, True, -1, -1, -1, -1, 40, 40, 1, True, None, ""),
    (108, tid("8", 8), 2, "YES", "YES", False, 1, 2, True, 92, 92, 92, 92, 40, 60, 2, True, 25, "23"),
    (109, tid("9", 9), 1, "NO", "NO", False, 2, 2, True, 4, 4, 4, 4, 40, 40, 1, True, None, ""),
    (110, tid("1", 1), 1, "NO", "NO", False, 1, 1, True, 8, 8, 8, 8, 40, 40, 1, True, 24, "2"),
    (111, tid("A", 10), 1, "NO", "NO", False, 1, 1, False, 0, 0, 0, 0, 40, 40, 1, True, None, ""),
    (111, tid("B", 11), 1, "NO", "NO", False, 2, 2, True, 0, 0, 0, 0, 40, 40, 1, True, 200, "0-1"),
    (113, tid("C", 12), 1, "NO", "NO", False, 1, 1, True, 4, 4, 4, 4, 40, 40, 1, True, 25, "1"),
]

# seq, start, complete, duration_us, slow, passes, implied, participants, disputed_tx,
# yes lines, no lines, position changes, sets seen, set changed, not_ct, built_old,
# accepted line seen, lines above info level
ROUNDS = [
    (100, "2026-01-05 10:00:00.000", True, 3000100, False, 1, 0, 24, 0, 0, 0, 0, 0, False, 0, False, True, 0),
    (101, "2026-01-05 10:00:03.001", True, 3000000, False, 1, 0, 24, 1, 0, 1, 0, 0, False, 0, False, True, 0),
    (102, "2026-01-05 10:00:06.002", True, 4000000, True, 2, 0, 24, 2, 1, 2, 0, 0, False, 0, False, True, 0),
    (103, "2026-01-05 10:00:10.003", True, 3999500, True, 2, 0, 24, 1, 1, 0, 0, 0, False, 0, False, True, 0),
    (104, "2026-01-05 10:00:14.003", True, 5000000, True, 3, 0, 24, 1, 1, 1, 2, 2, True, 0, False, True, 0),
    (105, "2026-01-05 10:00:19.004", True, 4000000, True, 2, 0, 24, 1, 0, 2, 0, 0, False, 0, False, True, 0),
    (106, "2026-01-05 10:00:23.005", True, 3000000, False, 1, 1, 24, 1, 0, 1, 0, 0, False, 0, False, True, 0),
    (107, "2026-01-05 10:00:26.006", True, 4000000, True, 2, 0, 24, 0, 0, 0, 2, 1, False, 1, False, True, 0),
    (108, "2026-01-05 10:00:30.007", True, 4000000, True, 2, 0, 24, 1, 2, 0, 0, 0, False, 1, True, True, 0),
    (109, "2026-01-05 10:00:34.008", True, 3000000, False, 2, 1, 24, 1, 0, 1, 0, 0, False, 0, False, False, 0),
    (110, "2026-01-05 10:00:37.009", True, 3000000, False, 1, 0, 23, 1, 0, 1, 0, 0, False, 0, False, True, 0),
    (111, "2026-01-05 10:00:40.010", True, 3000000, False, 2, 1, 199, 2, 0, 2, 1, 1, False, 0, False, True, 0),
    (112, "2026-01-05 10:59:59.500", True, 3000000, False, 1, 0, 24, 0, 0, 0, 0, 0, False, 0, False, True, 0),
    (113, "2026-12-31 23:59:58.000", True, 3000000, False, 1, 0, 24, 1, 0, 1, 0, 0, False, 0, False, True, 1),
    (114, "2027-01-01 00:00:01.002", False, None, False, 1, 1, None, 1, 0, 1, 0, 0, False, 0, False, False, 0),
]

COUNTERS = {
    "lines": 120, "unparsed": 6, "other_partition": 1, "ignored_message": 6,
    "before_first_round": 1, "consensus_not_info": 2, "rounds_started": 15,
    "nochange_yes": 5, "nochange_no": 13, "proposers_lines": 20, "position_changes": 5,
    "not_ct_lines": 2, "cutoff_lines": 15, "cnf_lines": 14, "old_ledger_lines": 1,
    "advancing_lines": 14, "second_cutoff": 1, "nochange_after_cutoff": 1,
}

TOTALS = {
    "rounds_started": 15, "rounds_complete": 14, "rounds_incomplete": 1,
    "disputed_rounds": 11, "disputed_tx_rows": 13, "distinct_tx": 12,
    "tx_in_more_than_one_round": 1, "first_vote_no": 10, "first_vote_yes": 3,
    "vote_flip_seen": 1, "one_line_only": 9, "more_than_one_line": 4,
    "open_in_last_pass": 11, "first_seen_after_pass_1": 3, "counter_not_as_expected": 1,
    "max_lines_for_one_tx": 2, "nochange_lines_in_complete_rounds": 17,
    "position_changes_in_complete_rounds": 5, "rounds_with_position_change": 3,
    "disputed_rounds_with_position_change": 2, "rounds_txset_changed": 1,
    "disputed_rounds_txset_changed": 1, "rounds_not_ct": 2, "rounds_built_old": 1,
    "disputed_rounds_built_old": 1, "rounds_with_implied_pass": 3,
    "rounds_accepted_line_seen": 13,
}

# group: rounds, mean, median, 90th percentile, max (ms), slow rounds
DURATIONS = {
    "all": (14, 3500.0, 3000.0, 4000.0, 5000.0, 6),
    "undisputed": (3, 3333.4, 3000.1, 4000.0, 4000.0, 1),
    "disputed": (11, 3545.4, 3000.0, 4000.0, 5000.0, 5),
    "undisputed_ct_agreed": (2, 3000.1, 3000.0, 3000.1, 3000.1, 0),
    "undisputed_ct_split": (1, 4000.0, 4000.0, 4000.0, 4000.0, 1),
    "disputed_ct_agreed": (10, 3500.0, 3000.0, 4000.0, 5000.0, 4),
    "disputed_ct_split": (1, 4000.0, 4000.0, 4000.0, 4000.0, 1),
}

HOURS = [
    {"hour": "2026-01-05 10", "rounds": 13, "disputed_rounds": 10, "disputed_tx": 12,
     "nochange_no": 11, "nochange_yes": 5, "position_changes": 5, "not_ct_rounds": 2,
     "built_old": 1, "mean_ms_dis": 3600.0, "mean_ms_und": 3333.4},
    {"hour": "2026-12-31 23", "rounds": 1, "disputed_rounds": 1, "disputed_tx": 1,
     "nochange_no": 1, "nochange_yes": 0, "position_changes": 0, "not_ct_rounds": 0,
     "built_old": 0, "mean_ms_dis": 3000.0, "mean_ms_und": None},
]

REPORT_LINES = [
    ("title", "# Disputed transactions in consensus"),
    ("made_by", "Made by `txdisputes.py 1.0` from `fixture.log`. NOTE.md explains the three kinds of lines counted here."),
    ("source_row", "| Source file SHA-256 | `abc` |"),
    ("lines_read", "| Lines read | 120 |"),
    ("first_entry", "| First entry | 2026-01-05 09:59:58.000 UTC |"),
    ("last_entry", "| Last entry | 2027-01-01 00:00:04.000 UTC |"),
    ("span", "| Span | 31154406 s |"),
    ("unparsed", "| Lines not in the log format | 6 |"),
    ("other_partition", "| Lines of other partitions | 1 |"),
    ("ignored", "| Known partitions, message not used | 6 |"),
    ("not_info", "| LedgerConsensus lines above info level | 2 |"),
    ("before_first", "| Consensus lines before the first round start | 1 |"),
    ("count_start", "| `Consensus time for #N with LCL ...` (round start) | 15 |"),
    ("count_no", "| `No change (NO) on ...` | 13 |"),
    ("count_yes", "| `No change (YES) on ...` | 5 |"),
    ("count_proposers", "| `Proposers:...` (one per pass) | 20 |"),
    ("count_position", "| `Position change: CTime ..., tx ...` | 5 |"),
    ("count_not_ct", "| `We have TX consensus but not CT consensus` | 2 |"),
    ("count_cutoff", "| `Converge cutoff (N participants)` | 15 |"),
    ("count_cnf", "| `CNF Val ...` | 14 |"),
    ("count_old", "| `Consensus built old ledger: A <= B` | 1 |"),
    ("count_advancing", "| `Advancing accepted ledger to N ...` | 14 |"),
    ("rounds_started", "| Rounds started | 15 |"),
    ("rounds_complete", "| Complete rounds | 14 |"),
    ("rounds_incomplete", "| Incomplete rounds (left out) | 1 |"),
    ("rounds_disputed", "| Rounds with at least one disputed transaction | 11 (78.57 %) |"),
    ("rounds_position", "| Rounds with a position change | 3 |"),
    ("rounds_not_ct", "| Rounds with a close-time split (`not CT consensus`) | 2 |"),
    ("rounds_old", "| Rounds with `Consensus built old ledger` | 1 |"),
    ("rounds_accepted", "| Rounds whose ledger has an `Advancing accepted ledger` line | 13 |"),
    ("rounds_implied", "| Rounds with dispute lines but no `Proposers` line after them | 3 |"),
    ("passes_1", "| 1 | 6 | 4 |"),
    ("passes_2", "| 2 | 7 | 6 |"),
    ("passes_3", "| 3 | 1 | 1 |"),
    ("tx_rows", "| Disputed transactions (round and transaction pairs) | 13 |"),
    ("tx_distinct", "| Distinct transaction ids | 12 |"),
    ("tx_repeat", "| Ids disputed in more than one round | 1 |"),
    ("tx_no", "| Our first vote NO (we did not have it in our set) | 10 (76.92 %) |"),
    ("tx_yes", "| Our first vote YES (we had it, some peer did not) | 3 (23.08 %) |"),
    ("tx_one_line", "| With one `No change` line only | 9 |"),
    ("tx_more_lines", "| With more than one line | 4 |"),
    ("tx_max_lines", "| Most lines for one transaction in one round | 2 |"),
    ("tx_late", "| First line in a pass after the first | 3 |"),
    ("tx_open", "| Still with a line in the round's last pass | 11 |"),
    ("tx_flip", "| Both YES and NO lines seen in one round | 1 |"),
    ("tx_counter", "| Counter not 1, 2, 3 ... as the source implies | 1 |"),
    ("dis_position", "| Disputed rounds with a position change | 2 |"),
    ("dis_sets", "| Disputed rounds where two different transaction sets were proposed | 1 |"),
    ("dis_old", "| Disputed rounds with `Consensus built old ledger` | 1 |"),
    ("per_round_1", "| 1 | 9 |"),
    ("per_round_2", "| 2 | 2 |"),
    ("slow_from", "slow from 3500 ms."),
    ("dur_all", "| All complete | 14 | 3500.0 | 3000.0 | 4000.0 | 5000.0 | 6 | 42.86 % |"),
    ("dur_undisputed", "| Undisputed | 3 | 3333.4 | 3000.1 | 4000.0 | 4000.0 | 1 | 33.33 % |"),
    ("dur_disputed", "| Disputed | 11 | 3545.4 | 3000.0 | 4000.0 | 5000.0 | 5 | 45.45 % |"),
    ("dur_und_agreed", "| Undisputed, close time agreed | 2 | 3000.1 | 3000.0 | 3000.1 | 3000.1 | 0 | 0.00 % |"),
    ("dur_und_split", "| Undisputed, close-time split | 1 | 4000.0 | 4000.0 | 4000.0 | 4000.0 | 1 | 100.00 % |"),
    ("dur_dis_agreed", "| Disputed, close time agreed | 10 | 3500.0 | 3000.0 | 4000.0 | 5000.0 | 4 | 40.00 % |"),
    ("dur_dis_split", "| Disputed, close-time split | 1 | 4000.0 | 4000.0 | 4000.0 | 4000.0 | 1 | 100.00 % |"),
    ("hour_1", "| 2026-01-05 10 | 13 | 10 | 12 | 11 | 5 | 5 | 2 | 1 | 3600.0 | 3333.4 |"),
    ("hour_2", "| 2026-12-31 23 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 3000.0 | n/a |"),
    ("section_title", "## Host command"),
]

WEIGHT_ROWS = ["| NO | -1 | 1 |", "| NO | 0 | 2 |", "| NO | 4 | 3 |", "| NO | 8 | 1 |",
               "| NO | 20 | 1 |", "| NO | 48 | 2 |", "| YES | 88 | 1 |", "| YES | 92 | 1 |",
               "| YES | 96 | 1 |"]

D_COLS = ["seq", "tx", "lines", "first_vote", "last_vote", "vote_flip_seen", "first_pass",
          "last_pass", "open_in_last_pass", "weight_first", "weight_last", "weight_min",
          "weight_max", "percent_first", "percent_last", "counter_max", "counter_ok",
          "voters_first", "yes_first"]
R_COLS = ["seq", "start", "complete", "duration_us", "slow", "passes", "implied_passes",
          "participants", "disputed_tx", "nochange_yes", "nochange_no", "position_changes",
          "txsets_seen", "txset_changed", "not_ct", "built_old", "accepted_seen", "not_info"]


def run(td, out=sys.stdout):
    """Run every check against module td. Returns (passed, failed)."""
    res = {"ok": 0, "bad": 0}

    def check(name, got, want):
        if got == want and type(got) is type(want):
            res["ok"] += 1
            out.write("ok    %s\n" % name)
        else:
            res["bad"] += 1
            out.write("FAIL  %s: got %r, want %r\n" % (name, got, want))

    # --- small functions -------------------------------------------------
    m = td.RE_LINE.match("2026-Dec-23 06:00:05.462566773 UTC LedgerConsensus:NFO Proposers:24")
    check("time_full_fraction", td.to_ns(m), 1798005605462566773)
    m = td.RE_LINE.match("1970-Jan-01 00:00:01.5 UTC A:NFO x")
    check("time_short_fraction_is_padded_right", td.to_ns(m), 1500000000)
    m = td.RE_LINE.match("1970-Feb-01 00:00:00.000000000 UTC A:NFO x")
    check("time_february", td.to_ns(m), 31 * 86400 * 1000000000)
    m = td.RE_LINE.match("1970-Jan-02 01:02:03.000000000 UTC A:NFO x")
    check("time_day_hour_minute_second", td.to_ns(m), (86400 + 3723) * 1000000000)
    check("time_day_0_refused", td.to_ns(td.RE_LINE.match("1970-Jan-00 00:00:01.5 UTC A:NFO x")), None)
    check("time_day_31_allowed", td.to_ns(td.RE_LINE.match("1970-Jan-31 00:00:00.0 UTC A:NFO x")), 30 * 86400 * 1000000000)
    check("time_23_59_59_allowed", td.to_ns(td.RE_LINE.match("1970-Jan-01 23:59:59.0 UTC A:NFO x")), 86399 * 1000000000)
    check("time_no_fraction_is_not_a_log_line", td.RE_LINE.match("1970-Jan-01 00:00:01 UTC A:NFO x"), None)
    check("time_ten_digit_fraction_is_not_a_log_line",
          td.RE_LINE.match("1970-Jan-01 00:00:01.0000000001 UTC A:NFO x"), None)
    check("line_needs_utc", td.RE_LINE.match("1970-Jan-01 00:00:01.5 GMT A:NFO x"), None)
    check("line_needs_three_letter_level", td.RE_LINE.match("1970-Jan-01 00:00:01.5 UTC A:INFO x"), None)
    check("stamp_milliseconds_cut_not_rounded", td.stamp(1798005605462999999), "2026-12-23 06:00:05.462")
    check("stamp_epoch", td.stamp(0), "1970-01-01 00:00:00.000")

    check("yes_votes_no_weight_4_of_25", td.yes_votes(4, "NO", 25), [1])
    check("yes_votes_no_weight_48_of_25", td.yes_votes(48, "NO", 25), [12])
    check("yes_votes_yes_weight_96_of_25_counts_ours", td.yes_votes(96, "YES", 25), [24])
    check("yes_votes_yes_weight_100_of_25", td.yes_votes(100, "YES", 25), [25])
    check("yes_votes_no_weight_0_of_25", td.yes_votes(0, "NO", 25), [0])
    check("yes_votes_no_weight_96_of_25_all_peers", td.yes_votes(96, "NO", 25), [24])
    check("yes_votes_range_when_many_voters", td.yes_votes(0, "NO", 200), [0, 1])
    check("yes_votes_rounds_down", td.yes_votes(8, "NO", 24), [2])
    check("yes_votes_impossible_weight", td.yes_votes(5, "NO", 25), [])
    check("yes_votes_minus_one", td.yes_votes(-1, "NO", 25), [])
    check("yes_votes_no_voters", td.yes_votes(0, "NO", 0), [])
    check("yes_votes_weight_is_rounded_down_not_to_nearest", td.yes_votes(20, "NO", 24), [5])
    check("yes_votes_no_cannot_reach_100", td.yes_votes(100, "NO", 25), [])
    check("yes_votes_only_the_word_yes_counts_as_ours", td.yes_votes(0, "MAYBE", 25), [0])
    check("yes_votes_one_voter_yes", td.yes_votes(100, "YES", 1), [1])
    check("yes_votes_one_voter_no", td.yes_votes(0, "NO", 1), [0])

    check("pct_rank_empty", td.pct_rank([], 50), None)
    check("pct_rank_median_of_4_is_second", td.pct_rank([1, 2, 3, 4], 50), 2)
    check("pct_rank_median_of_5_is_third", td.pct_rank([1, 2, 3, 4, 5], 50), 3)
    check("pct_rank_90_of_10_is_ninth", td.pct_rank(list(range(1, 11)), 90), 9)
    check("pct_rank_90_of_11_is_tenth", td.pct_rank(list(range(1, 12)), 90), 10)
    check("pct_rank_100_is_last", td.pct_rank([1, 2, 3], 100), 3)
    check("pct_rank_0_is_first", td.pct_rank([7, 8, 9], 0), 7)
    check("ms1_half_goes_up", td.ms1(3599950), 3600.0)
    check("ms1_below_half_goes_down", td.ms1(3599949), 3599.9)
    check("ms1_mean_of_two", td.ms1(3000000 + 3000100, 2), 3000.1)
    check("ms1_mean_of_three", td.ms1(10000100, 3), 3333.4)
    check("cell_none", td.cell(None), "")
    check("cell_true", td.cell(True), "1")
    check("cell_false", td.cell(False), "0")
    check("cell_zero_is_not_false", td.cell(0), "0")
    check("cell_number", td.cell(-1), "-1")
    check("share_two_decimals", td.share(1, 3), "33.33 %")
    check("share_of_nothing", td.share(0, 0), "n/a")
    check("num_none", td.num(None), "n/a")
    check("num_value", td.num(3000.0), "3000.0")
    check("by_number_sorts_weights_as_numbers",
          [k for k, _ in td.by_number({"NO 8": 1, "NO 96": 1, "YES 88": 1, "NO -1": 1, "NO 20": 1})],
          ["NO -1", "NO 8", "NO 20", "NO 96", "YES 88"])

    # --- the fixture -----------------------------------------------------
    with open(FIXTURE, "r", encoding="utf-8", newline="\n") as fh:
        st, rounds, accepted, first_ns, last_ns = td.parse(fh)
    for key in sorted(COUNTERS):
        check("fixture_counter_" + key, st[key], COUNTERS[key])
    check("fixture_counter_names", sorted(st), sorted(COUNTERS))
    check("fixture_accepted_ledgers", sorted(accepted),
          [99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 110, 111, 112, 113])
    check("fixture_accepted_quorum_kept", accepted[99], 17)
    check("fixture_first_time", first_ns, 1767607198000000000)
    check("fixture_last_time", last_ns, 1798761604000000000)
    res_, rows = td.summarise(st, rounds, accepted, first_ns, last_ns, 3500)
    check("fixture_round_count", len(rows), 15)
    for want in ROUNDS:
        got = [r for r in rows if r["seq"] == want[0]]
        got = tuple(got[0][c] for c in R_COLS) if len(got) == 1 else None
        check("fixture_round_%d" % want[0], got, want)
    drows = [d for r in rows if r["complete"] for d in r["disputes"]]
    check("fixture_dispute_count", len(drows), 13)
    for i, want in enumerate(DISPUTES):
        got = tuple(drows[i][c] for c in D_COLS) if i < len(drows) else None
        check("fixture_dispute_%d_round_%d_tx_%s" % (i + 1, want[0], want[1][-4:]), got, want)
    r114 = [r for r in rows if r["seq"] == 114][0]
    check("fixture_incomplete_round_keeps_its_dispute_rows", len(r114["disputes"]), 1)
    check("fixture_round_104_positions_pass_numbers",
          [p["pass"] for p in rounds[4]["positions"]], [1, 2])
    check("fixture_round_104_position_close_times",
          [p["ctime"] for p in rounds[4]["positions"]], [1000, 1000])
    check("fixture_round_107_position_close_times",
          [p["ctime"] for p in rounds[7]["positions"]], [2000, 2001])
    check("fixture_round_111_position_is_in_implied_pass_1",
          [p["pass"] for p in rounds[11]["positions"]], [1])
    check("fixture_round_102_pass_2_needed_weight", rounds[2]["passes"][1]["nw"], 65)
    check("fixture_round_102_pass_2_thresholds",
          (rounds[2]["passes"][1]["thrV"], rounds[2]["passes"][1]["thrC"]), (16, 19))
    check("fixture_round_110_proposers", rounds[10]["passes"][0]["proposers"], 23)
    check("fixture_round_108_built_old_numbers", rounds[8]["built_old"], (108, 108))
    check("fixture_round_101_validated_hash", rounds[1]["cnf"], "1C1" + "0" * 57 + "0101")
    check("fixture_round_101_previous_ledger", rounds[1]["lcl"], "1C1" + "0" * 57 + "0100")
    check("fixture_round_109_first_cutoff_time_kept", rounds[9]["converge_ns"] - rounds[9]["start_ns"], 3000000000)
    for key in sorted(TOTALS):
        check("fixture_total_" + key, res_["totals"][key], TOTALS[key])
    check("fixture_total_names", sorted(res_["totals"]), sorted(TOTALS))
    for key in sorted(DURATIONS):
        d = res_["durations"][key]
        check("fixture_duration_" + key,
              (d["rounds"], d["mean_ms"], d["median_ms"], d["p90_ms"], d["max_ms"], d["slow"]),
              DURATIONS[key])
    check("fixture_hours", res_["hours"], HOURS)
    check("fixture_first_weight_table", res_["first_weight"],
          {"NO -1": 1, "NO 0": 2, "NO 4": 3, "NO 8": 1, "NO 20": 1, "NO 48": 2,
           "YES 88": 1, "YES 92": 1, "YES 96": 1})
    check("fixture_passes_table", res_["passes"],
          {"1": {"rounds": 6, "disputed": 4}, "2": {"rounds": 7, "disputed": 6},
           "3": {"rounds": 1, "disputed": 1}})
    check("fixture_disputed_tx_per_round", res_["disputed_tx_per_round"], {"1": 9, "2": 2})
    check("fixture_first_entry", res_["first_entry"], "2026-01-05 09:59:58.000")
    check("fixture_last_entry", res_["last_entry"], "2027-01-01 00:00:04.000")
    check("fixture_span", res_["span_s"], 31154406)
    check("fixture_tool_name", res_["tool"], "txdisputes.py 1.0")

    # slow threshold
    res2, rows2 = td.summarise(st, rounds, accepted, first_ns, last_ns, 4000)
    check("slow_4000_counts_exactly_4000", res2["durations"]["all"]["slow"], 5)
    res3, rows3 = td.summarise(st, rounds, accepted, first_ns, last_ns, 3001)
    check("slow_3001_leaves_out_3000_1", res3["durations"]["all"]["slow"], 6)
    res4, rows4 = td.summarise(st, rounds, accepted, first_ns, last_ns, 3000)
    check("slow_3000_counts_every_complete_round", res4["durations"]["all"]["slow"], 14)
    check("slow_threshold_recorded", res2["slow_ms"], 4000)

    # --- in-memory logs --------------------------------------------------
    def mem(text):
        return td.parse(io.StringIO(text))

    H = "A" * 64
    base = ("2026-Jan-05 10:00:00.000000000 UTC NetworkOPs:NFO Consensus time for #7 with LCL %s\n" % H)
    st0, r0, _, f0, l0 = mem("")
    check("empty_input_no_rounds", (st0["lines"], len(r0), f0, l0), (0, 0, None, None))
    e0, _ = td.summarise(st0, r0, {}, None, None, 3500)
    check("empty_input_summary", (e0["first_entry"], e0["span_s"], e0["durations"]["all"]["mean_ms"],
                                  e0["totals"]["max_lines_for_one_tx"]), (None, None, None, 0))
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "No change (MAYBE) on %s : weight 4, percent 40, round(s) with this vote: 1\n" % H)
    check("vote_other_than_yes_no_ignored", (st1["ignored_message"], len(r1[0]["lines"])), (1, 0))
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "No change (NO) on %s : weight 4, percent 40, round(s) with this vote: 1 extra\n" % H)
    check("dispute_line_with_text_after_it_ignored", st1["ignored_message"], 1)
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "x No change (NO) on %s : weight 4, percent 40, round(s) with this vote: 1\n" % H)
    check("dispute_line_with_text_before_it_ignored", st1["ignored_message"], 1)
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "We have TX consensus but not CT consensus. More\n")
    check("not_ct_needs_the_whole_message", (st1["not_ct_lines"], st1["ignored_message"]), (0, 1))
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "Position change: CTime 5, tx %s\n" % H.lower())
    check("position_change_lower_case_set_ignored", (st1["position_changes"], st1["ignored_message"]), (0, 1))
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "Converge cutoff (24 participants) x\n")
    check("cutoff_with_text_after_it_ignored", (st1["cutoff_lines"], r1[0]["converge_ns"]), (0, None))
    st1, r1, _, _, _ = mem(base + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO "
                           "Consensus built old ledger: 7 <= 8\n")
    check("old_ledger_numbers", (st1["old_ledger_lines"], r1[0]["built_old"]), (1, (7, 8)))
    st1, r1, a1, _, _ = mem("2026-Jan-05 10:00:01.000000000 UTC LedgerMaster:NFO "
                            "Advancing accepted ledger to 7 with >= 17 validations\n" + base)
    check("accepted_line_before_the_first_round_counts", (st1["advancing_lines"], a1), (1, {7: 17}))
    e1, rr1 = td.summarise(st1, r1, a1, 0, 0, 3500)
    check("accepted_seen_matches_by_ledger_number", rr1[0]["accepted_seen"], True)
    st1, r1, _, _, _ = mem(base.replace("#7 ", "#7x "))
    check("round_start_needs_a_number", (st1["rounds_started"], st1["ignored_message"]), (0, 1))
    st1, r1, _, _, _ = mem(base.replace("\n", " and more\n"))
    check("round_start_with_text_after_the_hash_ignored", (st1["rounds_started"], st1["ignored_message"]), (0, 1))
    NCL = "2026-Jan-05 10:00:0%d.000000000 UTC LedgerConsensus:NFO No change (%s) on %s : weight %d, percent 40, round(s) with this vote: %d\n"
    PRL = "2026-Jan-05 10:00:0%d.000000000 UTC LedgerConsensus:NFO Proposers:%d nw:50 thrV:12 thrC:19\n"
    CUL = "2026-Jan-05 10:00:0%d.000000000 UTC LedgerConsensus:NFO Converge cutoff (24 participants)\n"
    B, C = "B" * 64, "C" * 64
    st1, r1, _, _, _ = mem(base + NCL % (1, "NO", H, 4, 1) + CUL % 2 + PRL % (3, 24))
    check("cutoff_closes_pending_lines_before_a_later_proposers_line",
          (len(r1[0]["passes"]), r1[0]["lines"][0]["pass"], r1[0]["passes"][0]["implied"], r1[0]["passes"][1]["implied"]),
          (2, 1, True, False))
    st1, r1, _, _, _ = mem(base + NCL % (1, "NO", H, 4, 1) + base.replace("#7", "#8").replace("10:00:00", "10:00:03"))
    check("pending_lines_kept_when_the_next_round_starts",
          (len(r1[0]["lines"]), len(r1[0]["passes"]), len(r1[1]["lines"])), (1, 1, 0))
    st1, r1, _, _, _ = mem(base + NCL % (1, "NO", C, 4, 1) + NCL % (1, "YES", B, 96, 1) + PRL % (1, 24) + CUL % 2)
    check("dispute_rows_in_order_of_first_appearance", [d["tx"] for d in td.dispute_rows(r1[0])], [C, B])
    st1, r1, _, _, _ = mem(base + NCL % (1, "NO", H, 4, 1) + PRL % (1, 24) + NCL % (2, "NO", H, 4, 2) + PRL % (2, 23) + CUL % 3)
    check("voters_come_from_the_pass_of_the_first_line", td.dispute_rows(r1[0])[0]["voters_first"], 25)
    st1, r1, _, _, _ = mem(base + NCL % (1, "NO", H, 0, 1) + PRL % (1, 24) + NCL % (2, "NO", H, 0, 2) + PRL % (2, 24)
                           + NCL % (3, "YES", H, 52, 1) + PRL % (3, 24) + CUL % 4)
    d1 = td.dispute_rows(r1[0])[0]
    check("yes_count_uses_the_first_vote", d1["yes_first"], "0")
    check("counter_max_is_not_the_last_counter", (d1["counter_max"], d1["counter_ok"]), (2, True))
    st1, r1, a1, f1, l1 = mem(base + PRL % (1, 24) + CUL % 2
                              + "2026-Jan-05 10:00:02.500000000 UTC LedgerConsensus:NFO Consensus built old ledger: 7 <= 7\n")
    e1, _ = td.summarise(st1, r1, a1, f1, l1, 3500)
    check("old_ledger_in_an_undisputed_round",
          (e1["totals"]["rounds_built_old"], e1["totals"]["disputed_rounds_built_old"]), (1, 0))
    st1, r1, _, _, _ = mem(base + base.replace("#7", "#8").replace("10:00:00", "10:00:03"))
    check("round_without_cutoff_closed_by_next_start", (len(r1), r1[0]["converge_ns"], r1[1]["seq"]), (2, None, 8))
    two = (base
           + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO No change (NO) on %s : weight 4, percent 40, round(s) with this vote: 1\n" % H
           + "2026-Jan-05 10:00:01.000000000 UTC LedgerConsensus:NFO Proposers:24 nw:50 thrV:12 thrC:19\n"
           + "2026-Jan-05 10:00:02.000000000 UTC LedgerConsensus:NFO No change (NO) on %s : weight 4, percent 60, round(s) with this vote: 2\n" % H
           + "2026-Jan-05 10:00:02.000000000 UTC LedgerConsensus:NFO Proposers:24 nw:65 thrV:16 thrC:19\n"
           + "2026-Jan-05 10:00:03.000000000 UTC LedgerConsensus:NFO No change (YES) on %s : weight 80, percent 80, round(s) with this vote: 2\n" % H
           + "2026-Jan-05 10:00:03.000000000 UTC LedgerConsensus:NFO Proposers:24 nw:65 thrV:16 thrC:19\n"
           + "2026-Jan-05 10:00:03.500000000 UTC LedgerConsensus:NFO Converge cutoff (24 participants)\n")
    st1, r1, _, f1, l1 = mem(two)
    d1 = td.dispute_rows(r1[0])[0]
    check("counter_after_a_vote_change_must_restart_at_1", d1["counter_ok"], False)
    check("three_lines_weights", (d1["weight_first"], d1["weight_last"], d1["weight_min"], d1["weight_max"]),
          (4, 80, 4, 80))
    check("three_lines_counter_max_and_percent", (d1["counter_max"], d1["percent_first"], d1["percent_last"]),
          (2, 40, 80))
    check("three_lines_flip", (d1["first_vote"], d1["last_vote"], d1["vote_flip_seen"], d1["lines"]),
          ("NO", "YES", True, 3))
    st1, r1, _, _, _ = mem(two.replace("vote: 2\n2026-Jan-05 10:00:02", "vote: 2\n2026-Jan-05 10:00:02", 1)
                           .replace("weight 4, percent 60, round(s) with this vote: 2",
                                    "weight 4, percent 60, round(s) with this vote: 1"))
    check("counter_that_does_not_grow_is_flagged", td.dispute_rows(r1[0])[0]["counter_ok"], False)
    st1, r1, _, _, _ = mem(two.replace("No change (YES) on %s : weight 80, percent 80, round(s) with this vote: 2" % H,
                                       "No change (YES) on %s : weight 80, percent 80, round(s) with this vote: 1" % H))
    check("counter_1_2_then_1_after_change_is_fine", td.dispute_rows(r1[0])[0]["counter_ok"], True)
    st1, r1, _, _, _ = mem(two.replace("vote: 1\n", "vote: 2\n", 1))
    check("first_counter_must_be_1", td.dispute_rows(r1[0])[0]["counter_ok"], False)
    check("csv_text_plain", td.csv_text(["a", "b"], [{"a": 1, "b": None}, {"a": True, "b": "x,y"}]),
          'a,b\n1,\n1,"x,y"\n')

    # --- report ----------------------------------------------------------
    text = td.report(dict(res_, input="fixture.log"), "fixture.log",
                     [("Source file SHA-256", "`abc`")], [("Host command", "line one\nline two\n")])
    lines = text.split("\n")
    for name, want in REPORT_LINES:
        if want.startswith("|") or want.startswith("#") or want.startswith("Made"):
            check("report_" + name, lines.count(want), 1)
        else:
            check("report_" + name, text.count(want), 1)
    at = lines.index("| Passes | Rounds | Of them disputed |")
    check("report_passes_rows_in_order", lines[at + 2:at + 6], ["| 1 | 6 | 4 |", "| 2 | 7 | 6 |", "| 3 | 1 | 1 |", ""])
    at = lines.index("| Transactions | Rounds |")
    check("report_per_round_rows_in_order", lines[at + 2:at + 5], ["| 1 | 9 |", "| 2 | 2 |", ""])
    at = lines.index("| Hour (UTC) | Rounds | Disputed rounds | Disputed tx | NO lines | YES lines | "
                     "Position changes | Close-time split rounds | Built old | Mean ms disputed | "
                     "Mean ms undisputed |")
    check("report_hour_rows_in_order", [x[:17] for x in lines[at + 2:at + 5]], ["| 2026-01-05 10 |", "| 2026-12-31 23 |", ""])
    start = lines.index("| First vote | Weight | Transactions |")
    check("report_weight_rows_in_order", lines[start + 2:start + 2 + len(WEIGHT_ROWS)], WEIGHT_ROWS)
    check("report_weight_table_ends", lines[start + 2 + len(WEIGHT_ROWS)], "")
    at = lines.index("## Host command")
    check("report_section_is_a_code_block", lines[at:at + 6],
          ["## Host command", "", "```", "line one", "line two", "```"])
    check("report_source_row_is_first_input_row", lines[lines.index("## Input") + 4], "| Source file SHA-256 | `abc` |")
    check("report_ends_with_one_newline", (text.endswith("```\n"), text.endswith("\n\n")), (True, False))
    plain = td.report(dict(res_, input="x"), "x", [], [])
    check("report_without_sections_has_no_code_block", plain.count("```"), 0)
    check("report_limits_section_present", plain.count("## What this report cannot say"), 1)
    check("report_slow_text_follows_option", td.report(dict(res2, input="x"), "x", [], []).count("slow from 4000 ms."), 1)

    # --- command line ----------------------------------------------------
    tmp = tempfile.mkdtemp(prefix="txdisputes-selftest.")
    try:
        js, md = os.path.join(tmp, "r.json"), os.path.join(tmp, "R.md")
        rc_, dc = os.path.join(tmp, "rounds.csv.gz"), os.path.join(tmp, "disputes.csv")
        sec = os.path.join(tmp, "host.txt")
        with open(sec, "w") as fh:
            fh.write("line one\nline two\n")
        gz = os.path.join(tmp, "copy.log.gz")
        with open(FIXTURE, "rb") as src, gzip.open(gz, "wb") as dst:
            dst.write(src.read())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = td.main(["parse", gz, "--json", js, "--rounds", rc_, "--disputes", dc, "--report", md,
                          "--source", "Source file SHA-256=`abc`", "--section", "Host command=" + sec])
        check("main_exit", rc, 0)
        check("main_summary_line", buf.getvalue(),
              "copy.log.gz: 120 lines, 14 complete rounds, 11 disputed rounds, 13 disputed transactions "
              "(10 NO, 3 YES first), 5 position changes, 1 old-ledger lines\n")
        with open(js) as fh:
            jt = fh.read()
        check("main_json_text", jt, json.dumps(dict(res_, input="copy.log.gz"), indent=1, sort_keys=True) + "\n")
        with open(md) as fh:
            check("main_report_text", fh.read(), text.replace("`fixture.log`", "`copy.log.gz`"))
        with open(dc) as fh:
            dl = fh.read().split("\n")
        check("main_disputes_csv_header", dl[0], ",".join(D_COLS))
        check("main_disputes_csv_rows", len(dl), 15)
        check("main_disputes_csv_first_row", dl[1], "101,%s,1,NO,NO,0,1,1,1,4,4,4,4,40,40,1,1,25,1" % tid("1", 1))
        check("main_disputes_csv_range_row", dl[12], "111,%s,1,NO,NO,0,2,2,1,0,0,0,0,40,40,1,1,200,0-1" % tid("B", 11))
        check("main_disputes_csv_leaves_out_incomplete_round", [x for x in dl if x.startswith("114,")], [])
        with open(rc_, "rb") as fh:
            raw = fh.read()
        check("main_rounds_gz_has_no_time_or_name", (raw[3], raw[4:8]), (0, b"\x00\x00\x00\x00"))
        rl = gzip.decompress(raw).decode().split("\n")
        check("main_rounds_csv_header", rl[0], ",".join(R_COLS))
        check("main_rounds_csv_rows", len(rl), 17)
        check("main_rounds_csv_round_104", rl[5], "104,2026-01-05 10:00:14.003,1,5000000,1,3,0,24,1,1,1,2,2,1,0,0,1,0")
        check("main_rounds_csv_incomplete_round", rl[15], "114,2027-01-01 00:00:01.002,0,,0,1,1,,1,0,1,0,0,0,0,0,0,0")
        with contextlib.redirect_stdout(io.StringIO()):
            td.main(["parse", gz, "--json", js, "--name", "given", "--slow-ms", "4000"])
        with open(js) as fh:
            j2 = json.load(fh)
        check("main_name_and_slow_options", (j2["input"], j2["slow_ms"], j2["durations"]["all"]["slow"]), ("given", 4000, 5))
        empty = os.path.join(tmp, "empty.log")
        with open(empty, "w") as fh:
            fh.write("nothing here\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = td.main(["parse", empty])
        check("main_no_round_start_is_an_error", (rc, "no 'Consensus time for #N' line" in err.getvalue()), (1, True))
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            check("main_slow_ms_zero_refused", td.main(["parse", gz, "--slow-ms", "0"]), 2)
            check("main_slow_ms_one_allowed", td.main(["parse", gz, "--slow-ms", "1"]), 0)
            check("main_source_without_equals_refused", td.main(["parse", gz, "--source", "x"]), 2)
            check("main_section_without_equals_refused", td.main(["parse", gz, "--section", "x"]), 2)
            check("main_no_command_prints_help", td.main([]), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            td.main(["parse", gz, "--report", md, "--source", "A=b=c"])
        with open(md) as fh:
            check("main_source_splits_at_first_equals", fh.read().count("| A | b=c |"), 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    out.write("%d passed, %d failed\n" % (res["ok"], res["bad"]))
    return res["ok"], res["bad"]


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    import txdisputes
    sys.exit(1 if run(txdisputes)[1] else 0)
