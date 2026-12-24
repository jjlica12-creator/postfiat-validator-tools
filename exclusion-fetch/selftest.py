#!/usr/bin/env python3
"""selftest.py - check exclfetch.py against values worked out by hand.

    python3 selftest.py            (exit 0 = every check passed)

The expected values below were written from fixture/fixture.log and the small
cases in this file by reading the lines, not by running the tool.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exclfetch as tool_module  # noqa: E402

P = "ValidatorExclusionManager"
F = "RemoteExclusionListFetcher: "
A = "https://a.example/excl.json"
B = "https://b.example/excl.json"


def ln(stamp, level, msg, part=P, day="2026-Jan-05"):
    return "%s %s UTC %s:%s %s\n" % (day, stamp, part, level, msg)


def ok(stamp, url=A):
    return ln(stamp, "NFO", F + "Successfully fetched and verified from " + url)


def allok(stamp):
    return ln(stamp, "NFO", F + "All sources accessible, updating exclusions")


def run(tool=tool_module, out=sys.stdout):
    passed = failed = 0

    def check(name, got, want):
        nonlocal passed, failed
        if got == want:
            passed += 1
            out.write("ok   %s\n" % name)
        else:
            failed += 1
            out.write("FAIL %s: got %r, want %r\n" % (name, got, want))

    # ---- the fixture -------------------------------------------------------
    with open(os.path.join(HERE, "fixture", "fixture.log"), encoding="utf-8") as fh:
        res = tool.scan(fh)
    st = res["stats"]
    check("fixture lines read", st["total_lines"], 79)
    check("fixture not log entries", st["unparsed_lines"], 1)
    check("fixture other partitions", st["other_partition"], 3)
    check("fixture partition lines", st["partition_lines"], 75)
    check("fixture recognised", st["recognised"], 74)
    check("fixture not recognised", st["unrecognised"], 1)
    check("fixture unknown line number", [n for n, _ in res["unknown"]], [77])
    check("fixture unknown line text",
          res["unknown"][0][1].endswith("A message this tool has never seen"), True)
    check("fixture level mismatch", st["level_mismatch"], 1)
    check("fixture mismatch entry", res["mismatches"], [(76, "mgr_feature_off", "WRN")])
    check("fixture levels", res["levels"],
          {"NFO": 27, "DBG": 12, "WRN": 10, "TRC": 3, "ERR": 23})
    check("fixture interval", (res["interval"], res["interval_from"]), (120, "log"))
    check("fixture intervals seen", res["intervals_seen"], [120, 120])
    check("fixture limit", res["limit_ms"], 180000)
    check("fixture cycles", len(res["cycles"]), 11)
    check("fixture outcomes in order", [c["outcome"] for c in res["cycles"]],
          ["initial_failed", "all_ok", "partial", "no_summary", "no_summary",
           "no_summary", "no_summary", "no_summary", "no_summary", "all_ok",
           "no_summary_at_end"])
    check("fixture outcome counts", res["outcomes"],
          {"initial_failed": 1, "all_ok": 2, "partial": 1, "no_summary": 6,
           "no_summary_at_end": 1})
    check("fixture sources", res["sources"],
          {A: {"ok": 3, "fail": 8}, B: {"ok": 4, "fail": 6}})
    check("fixture source totals", (res["source_ok"], res["source_fail"]), (7, 14))
    check("fixture gaps in order", [c["gap_ms"] for c in res["cycles"]],
          [None, 120100, 120100, 120200, 420300, 120100, 119950, 120000,
           120001, 57949, 119800])
    check("fixture gap min", res["gap_min"], 57949)
    check("fixture gap median", res["gap_median"], 120051)
    check("fixture gap max", res["gap_max"], 420300)
    check("fixture missed per cycle", [c["missed"] for c in res["cycles"]],
          [0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0])
    check("fixture missed total", res["missed_total"], 3)
    check("fixture missed gaps", len(res["missed_gaps"]), 1)
    check("fixture lead and trail", (res["lead_ms"], res["trail_ms"]), (2500, 29000))
    check("fixture lead and trail missed", (res["lead_missed"], res["trail_missed"]), (0, 0))
    check("fixture window",
          (tool.show_stamp(res["log_start"]), tool.show_stamp(res["log_end"])),
          ("2026-01-05T10:00:00.000Z", "2026-01-05T10:24:30.000Z"))
    want_counts = {
        "fetch_ok": 7, "fetch_error": 1, "bad_http_status": 1, "read_error": 1,
        "parse_or_verify_failed": 10, "start_exception": 1, "all_sources_ok": 2,
        "partial_sources": 1, "initial_fetch_failed": 1, "json_parse_failed": 1,
        "invalid_issuer": 1, "parse_exception": 1, "pubkey_mismatch": 1,
        "pubkey_format": 1, "unsupported_algorithm": 1, "signature_exception": 1,
        "ed25519_size": 1, "ed25519_exception": 1, "secp256k1_decode": 1,
        "secp256k1_exception": 1, "skipped_address": 1, "list_changed": 1,
        "changed_not_marked": 1, "fetcher_initialized": 2, "fetcher_no_sources": 1,
        "fetcher_started": 2, "fetcher_stopped": 1, "dbg_already_fetching": 1,
        "dbg_fetching_all": 1, "dbg_starting_request": 1, "dbg_all_complete": 1,
        "dbg_list_unchanged": 1, "mgr_constructed": 1, "mgr_feature_off": 1,
        "mgr_account": 2, "mgr_initialized": 1, "mgr_fetcher_not_ready": 1,
        "mgr_sources_blocked": 1, "mgr_list_modified": 1, "mgr_pending": 1,
        "mgr_reasons": 1, "mgr_providing": 2, "mgr_no_account": 1,
        "mgr_no_ledger": 1, "dbg_mgr_not_ready": 1, "dbg_mgr_blocked": 1,
        "dbg_mgr_added": 1, "dbg_mgr_queued_add": 1, "dbg_mgr_queued_remove": 1,
        "dbg_mgr_no_account_root": 1, "dbg_mgr_read": 1,
        "trc_mgr_not_initialized": 1, "trc_mgr_rate_limited": 1,
        "trc_mgr_no_pending": 1,
    }
    for ident in sorted(want_counts):
        check("fixture count " + ident, res["counts"].get(ident), want_counts[ident])
    check("every catalogue id has an expected count",
          sorted(res["counts"]), sorted(want_counts))
    # id, level and role of every message, typed from the JLOG statements in the source
    want_catalogue = (
        "fetch_ok:NFO:ok fetch_error:WRN:fail bad_http_status:WRN:fail read_error:WRN:fail "
        "parse_or_verify_failed:ERR:fail start_exception:ERR:fail all_sources_ok:NFO:end_ok "
        "partial_sources:WRN:end_partial initial_fetch_failed:ERR:end_initial "
        "json_parse_failed:ERR:detail invalid_issuer:ERR:detail parse_exception:ERR:detail "
        "pubkey_mismatch:ERR:detail pubkey_format:ERR:detail unsupported_algorithm:ERR:detail "
        "signature_exception:ERR:detail ed25519_size:ERR:detail ed25519_exception:ERR:detail "
        "secp256k1_decode:ERR:detail secp256k1_exception:ERR:detail skipped_address:WRN:detail "
        "list_changed:NFO:change changed_not_marked:WRN:change fetcher_initialized:NFO:info "
        "fetcher_no_sources:NFO:info fetcher_started:NFO:life fetcher_stopped:NFO:life "
        "dbg_already_fetching:DBG:info dbg_fetching_all:DBG:info dbg_starting_request:DBG:info "
        "dbg_all_complete:DBG:info dbg_list_unchanged:DBG:info mgr_constructed:NFO:info "
        "mgr_feature_off:NFO:info mgr_account:NFO:info mgr_initialized:NFO:info "
        "mgr_fetcher_not_ready:NFO:info mgr_sources_blocked:WRN:info mgr_list_modified:NFO:info "
        "mgr_pending:NFO:info mgr_reasons:NFO:info mgr_providing:NFO:info mgr_no_account:WRN:info "
        "mgr_no_ledger:WRN:info dbg_mgr_not_ready:DBG:info dbg_mgr_blocked:DBG:info "
        "dbg_mgr_added:DBG:info dbg_mgr_queued_add:DBG:info dbg_mgr_queued_remove:DBG:info "
        "dbg_mgr_no_account_root:DBG:info dbg_mgr_read:DBG:info trc_mgr_not_initialized:TRC:info "
        "trc_mgr_rate_limited:TRC:info trc_mgr_no_pending:TRC:info").split(" ")
    check("catalogue ids, levels and roles",
          ["%s:%s:%s" % (c[0], c[1], c[2]) for c in tool.CATALOGUE], want_catalogue)
    check("catalogue size", len(tool.CATALOGUE), 54)
    check("catalogue ids unique", len({c[0] for c in tool.CATALOGUE}), 54)

    rows = tool.csv_rows(res)
    check("csv header", tool.CSV_HEAD,
          ["cycle", "ended", "outcome", "sources_ok", "sources_failed",
           "failure_messages", "detail_messages", "list_changed", "gap_ms",
           "missed_intervals"])
    want_rows = [
        [1, "2026-01-05T10:00:02.500Z", "initial_failed", 1, 1, "fetch_error", "", "", "", 0],
        [2, "2026-01-05T10:02:02.600Z", "all_ok", 2, 0, "", "skipped_address", "3", 120100, 0],
        [3, "2026-01-05T10:04:02.700Z", "partial", 1, 1, "parse_or_verify_failed",
         "json_parse_failed", "", 120100, 0],
        [4, "2026-01-05T10:06:02.900Z", "no_summary", 0, 2, "bad_http_status;read_error",
         "", "", 120200, 0],
        [5, "2026-01-05T10:13:03.200Z", "no_summary", 0, 2,
         "parse_or_verify_failed;start_exception", "pubkey_mismatch", "", 420300, 3],
        [6, "2026-01-05T10:15:03.300Z", "no_summary", 0, 2,
         "parse_or_verify_failed;parse_or_verify_failed",
         "invalid_issuer;parse_exception;pubkey_format", "", 120100, 0],
        [7, "2026-01-05T10:17:03.250Z", "no_summary", 0, 2,
         "parse_or_verify_failed;parse_or_verify_failed",
         "unsupported_algorithm;signature_exception", "", 119950, 0],
        [8, "2026-01-05T10:19:03.250Z", "no_summary", 0, 2,
         "parse_or_verify_failed;parse_or_verify_failed",
         "ed25519_size;ed25519_exception", "", 120000, 0],
        [9, "2026-01-05T10:21:03.251Z", "no_summary", 0, 2,
         "parse_or_verify_failed;parse_or_verify_failed",
         "secp256k1_decode;secp256k1_exception", "", 120001, 0],
        [10, "2026-01-05T10:22:01.200Z", "all_ok", 2, 0, "", "", "not_marked", 57949, 0],
        [11, "2026-01-05T10:24:01.000Z", "no_summary_at_end", 1, 0, "", "", "", 119800, 0],
    ]
    check("csv row count", len(rows), 11)
    for i, want in enumerate(want_rows):
        check("csv row %d" % (i + 1), rows[i] if i < len(rows) else None, want)
    buf = io.StringIO()
    tool.write_csv(res, buf)
    text = buf.getvalue().split("\n")
    check("csv text line count", len(text), 13)
    check("csv text header", text[0], ",".join(tool.CSV_HEAD))
    check("csv text row 5", text[5],
          "5,2026-01-05T10:13:03.200Z,no_summary,0,2,"
          "parse_or_verify_failed;start_exception,pubkey_mismatch,,420300,3")
    check("csv text ends with newline", text[12], "")

    rep = tool.report(res, "fixture.log", "abc123", "## Run notes\n\nhand-written part\n")
    for name, want in [
        ("file", "| File | `fixture.log` |"),
        ("sha", "| SHA-256 of the bytes read | `abc123` |"),
        ("lines read", "| Lines read | 79 |"),
        ("partition lines", "| Lines of partition `ValidatorExclusionManager` | 75 |"),
        ("other partitions", "| Lines of other partitions | 3 |"),
        ("not entries", "| Lines that are not log entries | 1 |"),
        ("window start", "| Log window start | 2026-01-05T10:00:00.000Z |"),
        ("window end", "| Log window end | 2026-01-05T10:24:30.000Z |"),
        ("interval", "| Fetch interval used | 120 s (from: log) |"),
        ("cycles", "| Fetch cycles (attempts) | 11 |"),
        ("all ok", "| Ended with every source fetched and verified | 2 |"),
        ("partial", "| Ended with only some sources | 1 |"),
        ("initial", "| First fetch after start failed | 1 |"),
        ("no summary",
         "| No closing line (every source failed, or the node stopped mid-fetch) | 6 |"),
        ("at end", "| No closing line before the end of the file | 1 |"),
        ("source ok", "| Per-source results: fetched and verified | 7 |"),
        ("source fail", "| Per-source results: failed | 14 |"),
        ("changed", "| Cycles in which the combined list changed | 2 |"),
        ("source a", "| https://a.example/excl.json | 3 | 8 |"),
        ("source b", "| https://b.example/excl.json | 4 | 6 |"),
        ("limit text", "A gap above 1.5 intervals (180.000 s) counts as missed intervals."),
        ("gaps measured", "| Gaps measured | 10 |"),
        ("shortest", "| Shortest gap | 57.949 s |"),
        ("median", "| Median gap | 120.051 s |"),
        ("longest", "| Longest gap | 420.300 s |"),
        ("above limit", "| Gaps above the limit | 1 |"),
        ("missed", "| Missed intervals in those gaps | 3 |"),
        ("lead", "| Window start to first cycle | 2.500 s (missed intervals: 0) |"),
        ("trail", "| Last cycle to window end | 29.000 s (missed intervals: 0) |"),
        ("missed row", "| 5 | 2026-01-05T10:13:03.200Z | 420.300 s | 3 |"),
        ("message row", "| parse_or_verify_failed | ERR | fail | 10 |"),
        ("message row 2", "| mgr_providing | NFO | info | 2 |"),
        ("message row 3", "| fetch_ok | NFO | ok | 7 |"),
        ("levels", "Lines by level as written in the log: DBG 12, ERR 23, NFO 27, TRC 3, WRN 10."),
        ("never", "Failure messages with no line in this input: none."),
        ("recognised line", "Recognised: 74. Not recognised: 1. Recognised at a level other "
                            "than the source's: 1."),
        ("mismatch line", "- line 76: mgr_feature_off written at WRN"),
        ("unknown head", "First 1 of 1:"),
        ("unknown line", "77: 2026-Jan-05 10:22:35.000000000 UTC ValidatorExclusionManager:NFO "
                         "RemoteExclusionListFetcher: A message this tool has never seen"),
        ("note", "hand-written part"),
    ]:
        check("report " + name, want in rep.split("\n"), True)
    lines_rep = rep.split("\n")
    check("report missed table has one row",
          [l for l in lines_rep if l.startswith("| ") and l.endswith(" s | 0 |")
           or l.endswith(" s | 3 |")],
          ["| 5 | 2026-01-05T10:13:03.200Z | 420.300 s | 3 |"])
    check("report first line", lines_rep[0], "# Exclusion-list fetcher report")
    check("report message rows in catalogue order",
          [l.split(" | ")[0][2:] for l in lines_rep
           if l.startswith("| ") and l.count("|") == 5 and " | " in l
           and l.split(" | ")[1] in ("NFO", "WRN", "ERR", "DBG", "TRC")],
          [c[0] for c in tool.CATALOGUE])
    check("report sources in order",
          lines_rep.index("| https://a.example/excl.json | 3 | 8 |") <
          lines_rep.index("| https://b.example/excl.json | 4 | 6 |"), True)
    check("report note is last", lines_rep[-2], "hand-written part")

    # ---- small cases ------------------------------------------------------
    # a healthy single source: three cycles, 300 s apart, default interval
    healthy = [ok("10:00:00.100000000"), allok("10:00:00.100050000"),
               ok("10:05:00.200000000"), allok("10:05:00.200050000"),
               ok("10:10:00.050000000"), allok("10:10:00.050050000")]
    r = tool.scan(healthy)
    check("healthy cycles", [c["outcome"] for c in r["cycles"]], ["all_ok"] * 3)
    check("healthy interval", (r["interval"], r["interval_from"], r["limit_ms"]),
          (300, "default", 450000))
    check("healthy gaps", r["gaps"], [300100, 299850])
    check("healthy median of two", r["gap_median"], 299975)
    check("healthy min max", (r["gap_min"], r["gap_max"]), (299850, 300100))
    check("healthy lead trail", (r["lead_ms"], r["trail_ms"]), (0, 0))
    check("healthy no failures listed",
          "Failure messages with no line in this input: fetch_error, bad_http_status, "
          "read_error, parse_or_verify_failed, start_exception, json_parse_failed, "
          "invalid_issuer, parse_exception, pubkey_mismatch, pubkey_format, "
          "unsupported_algorithm, signature_exception, ed25519_size, ed25519_exception, "
          "secp256k1_decode, secp256k1_exception, skipped_address, partial_sources, "
          "initial_fetch_failed, changed_not_marked." in tool.report(r).split("\n"), True)
    check("healthy report has no missed table",
          "| Cycle | Ended | Gap before it | Missed intervals |" in tool.report(r), False)
    check("healthy report has no unknown block", "```" in tool.report(r), False)
    check("report without name has no file row", "| File |" in tool.report(r), False)
    check("report without sha has no sha row", "SHA-256" in tool.report(r), False)

    # the window can be given from outside (input holds only this partition)
    s0 = tool.parse_stamp("2026-Jan-05 09:50:00.100")
    s1 = tool.parse_stamp("2026-Jan-05 10:30:00.05")
    r = tool.scan(healthy, None, s0, s1)
    check("window option lead", r["lead_ms"], 600000)
    check("window option lead missed", r["lead_missed"], 1)
    check("window option trail", r["trail_ms"], 1200000)
    check("window option trail missed", r["trail_missed"], 3)
    check("window option shown", tool.show_stamp(r["log_start"]), "2026-01-05T09:50:00.100Z")
    repw = tool.report(r).split("\n")
    check("window option report rows",
          ("| Window start to first cycle | 600.000 s (missed intervals: 1) |" in repw,
           "| Last cycle to window end | 1200.000 s (missed intervals: 3) |" in repw),
          (True, True))

    # the interval option wins over the log; the last Started line wins otherwise
    started = [ln("09:59:00.000000000", "NFO", F + "Started with interval 600 seconds"),
               ln("09:59:30.000000000", "NFO", F + "Started with interval 100 seconds")]
    r = tool.scan(started + healthy)
    check("interval from last Started line", (r["interval"], r["interval_from"]), (100, "log"))
    check("interval 100 limit", r["limit_ms"], 150000)
    check("interval 100 missed", [c["missed"] for c in r["cycles"]], [0, 2, 2])
    check("interval 100 lead", (r["lead_ms"], r["lead_missed"]), (60100, 0))
    r = tool.scan(started + healthy, 200)
    check("interval option", (r["interval"], r["interval_from"], r["limit_ms"]),
          (200, "option", 300000))
    check("interval option missed", [c["missed"] for c in r["cycles"]], [0, 1, 0])
    check("interval option missed total", r["missed_total"], 1)

    # missed-interval arithmetic at the edges (interval 300: limit 450.000 s)
    def gap_case(second_stamp):
        rr = tool.scan([ok("10:00:00.000000000"), allok("10:00:00.000000000"),
                        ok(second_stamp), allok(second_stamp)])
        return rr["cycles"][1]["gap_ms"], rr["cycles"][1]["missed"]
    check("gap exactly at the limit", gap_case("10:07:30.000000000"), (450000, 0))
    check("gap 1 ms above the limit", gap_case("10:07:30.001000000"), (450001, 1))
    check("gap 749.999 s", gap_case("10:12:29.999000000"), (749999, 1))
    check("gap 750.000 s", gap_case("10:12:30.000000000"), (750000, 2))
    check("gap 1500 s", gap_case("10:25:00.000000000"), (1500000, 4))
    check("gap rounds half up", gap_case("10:05:00.000500000"), (300001, 0))
    check("gap rounds down below half", gap_case("10:05:00.000499999"), (300000, 0))

    # a reason line belongs to the result line after it, not to the cycle before;
    # one left over at the end stays with the cycle that is still open
    r = tool.scan([
        ln("10:00:00.000000000", "ERR", F + "Public key mismatch"),
        ln("10:00:00.100000000", "ERR", F + "Failed to parse or verify from " + A),
        ln("10:05:00.000000000", "ERR", F + "Failed to parse JSON"),
        ln("10:05:00.100000000", "ERR", F + "Failed to parse or verify from " + A),
        ln("10:05:00.200000000", "ERR", F + "Invalid issuer address"),
    ])
    check("reasons per cycle", [c["details"] for c in r["cycles"]],
          [["pubkey_mismatch"], ["json_parse_failed", "invalid_issuer"]])
    check("reasons outcomes", [c["outcome"] for c in r["cycles"]],
          ["no_summary", "no_summary_at_end"])
    check("leftover reason does not move the cycle's time",
          tool.show_stamp(r["cycles"][1]["last"]), "2026-01-05T10:05:00.100Z")
    check("reasons gap", r["gaps"], [300000])
    check("reasons source", r["sources"], {A: {"ok": 0, "fail": 2}})
    # a reason line with nothing else makes a cycle of its own at the end of the file
    r = tool.scan([ok("10:00:00.000000000"), allok("10:00:00.000000000"),
                   ln("10:05:00.150000000", "ERR", F + "Failed to parse JSON"),
                   ln("10:05:00.250000000", "ERR", F + "Invalid issuer address"),
                   ln("10:05:09.000000000", "NFO", "later line", part="Peer")])
    check("reason-only cycle", [(c["outcome"], c["details"], c["results"]) for c in r["cycles"]],
          [("all_ok", [], {A: "ok"}),
           ("no_summary_at_end", ["json_parse_failed", "invalid_issuer"], {})])
    check("reason-only cycle takes the time of its last reason",
          (tool.show_stamp(r["cycles"][1]["last"]), r["cycles"][1]["gap_ms"], r["trail_ms"]),
          ("2026-01-05T10:05:00.250Z", 300250, 8750))
    # a reason line straight before a closing line stays in that cycle only
    r = tool.scan([ln("10:00:00.000000000", "WRN", F + "Skipping invalid address in exclusions"),
                   allok("10:00:00.100000000"),
                   ok("10:05:00.000000000"), allok("10:05:00.100000000")])
    check("reason before a closing line", [(c["outcome"], c["details"]) for c in r["cycles"]],
          [("all_ok", ["skipped_address"]), ("all_ok", [])])
    # first fetch fails for the only source
    r = tool.scan([ln("10:00:00.000000000", "WRN", F + "Error fetching from " + A + ": timeout"),
                   ln("10:00:00.100000000", "ERR", F + "Initial fetch failed - not all sources "
                      "accessible. No remote exclusions will be used.")])
    rep0 = tool.report(r).split("\n")
    check("initial failure alone", [c["outcome"] for c in r["cycles"]], ["initial_failed"])
    check("initial failure report rows",
          ("| First fetch after start failed | 1 |" in rep0,
           "| Ended with only some sources | 0 |" in rep0,
           "| Ended with every source fetched and verified | 0 |" in rep0), (True, True, True))

    # a reason line left over when the fetcher stops
    r = tool.scan([ln("10:00:00.000000000", "ERR", F + "Failed to parse JSON"),
                   ln("10:00:01.000000000", "NFO", F + "Stopped"),
                   ok("10:00:02.000000000")])
    check("reason before Stopped", [(c["outcome"], c["details"], c["results"])
                                    for c in r["cycles"]],
          [("no_summary", ["json_parse_failed"], {}),
           ("no_summary_at_end", [], {A: "ok"})])
    check("reason before Stopped time", tool.show_stamp(r["cycles"][0]["last"]),
          "2026-01-05T10:00:00.000Z")
    # Started closes an open cycle too, and adds nothing to an empty log
    r = tool.scan([ok("10:00:00.000000000"),
                   ln("10:00:01.000000000", "NFO", F + "Started with interval 300 seconds")])
    check("Started closes a cycle", [c["outcome"] for c in r["cycles"]], ["no_summary"])
    r = tool.scan([ln("10:00:01.000000000", "NFO", F + "Stopped")])
    check("Stopped alone makes no cycle", len(r["cycles"]), 0)

    # a closing or change line with no result line before it still makes a cycle
    r = tool.scan([allok("10:00:00.000000000"),
                   ln("10:05:00.000000000", "NFO",
                      F + "Combined exclusions CHANGED, 12 total addresses from 1 verified sources"),
                   allok("10:05:00.100000000")])
    check("closing line alone", [(c["outcome"], c["results"], c["changed"]) for c in r["cycles"]],
          [("all_ok", {}, ""), ("all_ok", {}, "12")])
    check("closing line alone gap", r["gaps"], [300100])

    # same source twice without a closing line: two cycles
    r = tool.scan([ok("10:00:00.000000000", A), ok("10:00:00.100000000", B),
                   ok("10:05:00.000000000", B), ok("10:05:00.100000000", A)])
    check("repeat of a source splits cycles",
          [(c["outcome"], c["order"]) for c in r["cycles"]],
          [("no_summary", [A, B]), ("no_summary_at_end", [B, A])])
    check("repeat gap uses the last line", r["gaps"], [300000])

    # empty input and input with no partition lines
    r = tool.scan([])
    check("empty input", (len(r["cycles"]), r["gap_min"], r["gap_median"], r["gap_max"],
                          r["lead_ms"], r["trail_ms"], r["log_start"]),
          (0, None, None, None, None, None, None))
    check("empty report gap text", "| Shortest gap | n/a s |" in tool.report(r), True)
    check("empty report sources", "| (none) | 0 | 0 |" in tool.report(r), True)
    check("empty report levels", "Lines by level as written in the log: none." in tool.report(r),
          True)
    r = tool.scan([ln("10:00:00.000000000", "NFO", "x", part="Peer"), "\n", "junk\n"])
    check("no partition lines", (r["stats"]["total_lines"], r["stats"]["other_partition"],
                                 r["stats"]["unparsed_lines"], r["stats"]["partition_lines"]),
          (3, 1, 2, 0))

    # reading a line
    r = tool.scan([ok("10:00:00.000000000").replace("\n", "\r\n"), allok("10:00:00.5")])
    check("CRLF and short fraction", [(c["outcome"], c["results"], tool.show_stamp(c["last"]))
                                      for c in r["cycles"]],
          [("all_ok", {A: "ok"}, "2026-01-05T10:00:00.500Z")])
    check("CRLF line recognised", r["stats"]["unrecognised"], 0)
    bad = [
        "2026-Jan-05 10:00:00 UTC %s:NFO %sStopped\n" % (P, F),            # no fraction
        "2026-Jan-05 10:00:00.1234567890 UTC %s:NFO %sStopped\n" % (P, F), # ten digits
        "2026-Jan-05 10:00:00.1 GMT %s:NFO %sStopped\n" % (P, F),          # other zone
        "2026-Foo-05 10:00:00.1 UTC %s:NFO %sStopped\n" % (P, F),          # no such month
        "2026-Jan-32 10:00:00.1 UTC %s:NFO %sStopped\n" % (P, F),
        "2026-Jan-00 10:00:00.1 UTC %s:NFO %sStopped\n" % (P, F),
        "2026-Jan-05 24:00:00.1 UTC %s:NFO %sStopped\n" % (P, F),
        "2026-Jan-05 10:60:00.1 UTC %s:NFO %sStopped\n" % (P, F),
        "2026-Jan-05 10:00:60.1 UTC %s:NFO %sStopped\n" % (P, F),
        "2026-Jan-05 10:00:00.1 UTC %s:INFO %sStopped\n" % (P, F),         # four-letter level
        " 2026-Jan-05 10:00:00.1 UTC %s:NFO %sStopped\n" % (P, F),         # leading space
    ]
    r = tool.scan(bad)
    check("malformed lines", (r["stats"]["unparsed_lines"], r["stats"]["partition_lines"]),
          (11, 0))
    r = tool.scan([ln("10:00:00.1", "NFO", F + "Stopped", part="ValidatorExclusionManagerX"),
                   ln("10:00:00.1", "NFO", F + "Stopped", part="XValidatorExclusionManager"),
                   ln("10:00:00.1", "NFO", F + "Stopped", part="ExclusionManager")])
    check("similar partition names are other partitions",
          (r["stats"]["other_partition"], r["stats"]["partition_lines"]), (3, 0))
    # messages must match whole, and exactly
    variants = [
        F + "Successfully fetched and verified from " + A + " again",
        F + "Successfully fetched and verified from ",
        "x" + F + "Stopped",
        F + "Stopped now",
        F + "Bad HTTP status from " + A + ": abc",
        F + "Only 1/x sources accessible, keeping existing exclusions",
        F + "Initial fetch failed - not all sources accessibleX No remote exclusions will be used.",
        F + "Started with interval  seconds",
        "ValidatorExclusionManager: Using root key to derive account: rX",
        "ValidatorExclusionManager: Providing swap for rX at ledger 1, 0 changes remaining",
        F + "all sources accessible, updating exclusions",
    ]
    r = tool.scan([ln("10:00:00.1", "NFO", v) for v in variants])
    check("near-miss messages are not recognised",
          (r["stats"]["unrecognised"], r["stats"]["recognised"], len(r["cycles"])), (11, 0, 0))
    check("unknown line numbers", [n for n, _ in r["unknown"]], list(range(1, 12)))
    rep2 = tool.report(r)
    check("unknown block lists all eleven", "First 11 of 11:" in rep2.split("\n"), True)
    r = tool.scan([ln("10:00:00.1", "NFO", F + "new message %d" % i) for i in range(25)])
    rep2 = tool.report(r).split("\n")
    check("unknown block capped at twenty", "First 20 of 25:" in rep2, True)
    check("unknown block twentieth line shown", any(l.startswith("20: ") for l in rep2), True)
    check("unknown block twenty-first line not shown", any(l.startswith("21: ") for l in rep2),
          False)
    long_line = ln("10:00:00.1", "NFO", F + "y" * 400)
    rep2 = tool.report(tool.scan([long_line])).split("\n")
    check("unknown line cut at 200 characters",
          [len(l) for l in rep2 if l.startswith("1: ")], [203])
    # level mismatch still counts the line and still drives the cycle
    r = tool.scan([ln("10:00:00.1", "WRN", F + "Successfully fetched and verified from " + A),
                   ln("10:00:00.2", "ERR", F + "All sources accessible, updating exclusions")])
    check("level mismatch counted", (r["stats"]["level_mismatch"], r["counts"]["fetch_ok"],
                                     [c["outcome"] for c in r["cycles"]]), (2, 1, ["all_ok"]))
    check("level mismatch report line",
          "Recognised: 2. Not recognised: 0. Recognised at a level other than the source's: 2."
          in tool.report(r).split("\n"), True)
    check("level mismatch list", r["mismatches"],
          [(1, "fetch_ok", "WRN"), (2, "all_sources_ok", "ERR")])

    # helpers
    check("stamp parse", tool.parse_stamp("1970-Jan-02 00:00:01.5"), 86401500000000)
    check("stamp parse nine digits", tool.parse_stamp("1970-Jan-01 00:00:00.000000001"), 1)
    check("stamp parse no fraction", tool.parse_stamp("1970-Jan-01 00:01:00"), 60000000000)
    check("stamp parse december", tool.parse_stamp("1970-Dec-31 23:59:59.0"),
          (365 * 86400 - 1) * 1000000000)
    check("stamp parse rejects", [tool.parse_stamp(x) for x in
                                  ("1970-Jan-01", "1970-jan-01 00:00:00", "x",
                                   "1970-Jan-01 00:00:00.1234567890",
                                   "1970-Jan-01 00:00:00 UTC", "1970-Jan-01 00:00:00.")],
          [None] * 6)
    check("stamp show", tool.show_stamp(86401999999999), "1970-01-02T00:00:01.999Z")
    check("stamp show none", tool.show_stamp(None), "")
    check("to_ms", [tool.to_ms(x) for x in (0, 499999, 500000, 1499999, 1500000)],
          [0, 0, 1, 1, 2])
    check("median", [tool.median_ms(x) for x in
                     ([], [5], [3, 1], [1, 2], [9, 1, 5], [4, 1, 3, 2], [10, 10, 11, 12])],
          [None, 5, 2, 2, 5, 3, 11])
    check("secs", [tool.secs(x) for x in (None, 0, 5, 1000, 61005, 450000, -1500)],
          ["n/a", "0.000", "0.005", "1.000", "61.005", "450.000", "-1.500"])
    check("fail ids", tool.FAIL_IDS, ["fetch_error", "bad_http_status", "read_error",
                                      "parse_or_verify_failed", "start_exception"])
    check("detail id count", len(tool.DETAIL_IDS), 12)
    check("default interval", tool.DEFAULT_INTERVAL, 300)
    check("partition", tool.PARTITION, "ValidatorExclusionManager")

    # command line: files written, hash of the bytes read, options
    import hashlib
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.log")
        data = "".join(healthy).encode()
        with open(src, "wb") as fh:
            fh.write(data)
        rp, cp, np_ = (os.path.join(tmp, n) for n in ("r.md", "c.csv", "n.md"))
        with open(np_, "w") as fh:
            fh.write("## Extra\n\nnote text\n")
        rc = tool.main([src, "--report", rp, "--csv", cp, "--name", "shown.log",
                        "--log-start", "2026-Jan-05 09:55:00.1",
                        "--log-end", "2026-Jan-05 10:10:30.05", "--note-file", np_])
        with open(rp) as fh:
            rt = fh.read().split("\n")
        with open(cp) as fh:
            ct = fh.read()
        check("cli exit", rc, 0)
        check("cli name", "| File | `shown.log` |" in rt, True)
        check("cli sha", "| SHA-256 of the bytes read | `%s` |" % hashlib.sha256(data).hexdigest()
              in rt, True)
        check("cli window", ("| Log window start | 2026-01-05T09:55:00.100Z |" in rt,
                             "| Log window end | 2026-01-05T10:10:30.050Z |" in rt), (True, True))
        check("cli lead", "| Window start to first cycle | 300.000 s (missed intervals: 0) |"
              in rt, True)
        check("cli trail", "| Last cycle to window end | 30.000 s (missed intervals: 0) |"
              in rt, True)
        check("cli note", rt[-2], "note text")
        check("cli csv", ct, "cycle,ended,outcome,sources_ok,sources_failed,failure_messages,"
              "detail_messages,list_changed,gap_ms,missed_intervals\n"
              "1,2026-01-05T10:00:00.100Z,all_ok,1,0,,,,,0\n"
              "2,2026-01-05T10:05:00.200Z,all_ok,1,0,,,,300100,0\n"
              "3,2026-01-05T10:10:00.050Z,all_ok,1,0,,,,299850,0\n")
        rc = tool.main([src, "--report", rp, "--interval", "100", "--sha256", "feed"])
        with open(rp) as fh:
            rt = fh.read().split("\n")
        check("cli interval option", "| Fetch interval used | 100 s (from: option) |" in rt, True)
        check("cli sha option", "| SHA-256 of the bytes read | `feed` |" in rt, True)
        check("cli default name", "| File | `%s` |" % src in rt, True)
        for label, args in (("bad interval", [src, "--interval", "0"]),
                            ("bad start", [src, "--log-start", "yesterday"]),
                            ("bad end", [src, "--log-end", "2026-13-01 00:00:00"])):
            err = io.StringIO()
            old = sys.stderr
            sys.stderr = err
            try:
                try:
                    code = tool.main(args + ["--report", rp])
                except SystemExit as e:
                    code = e.code
            finally:
                sys.stderr = old
            check("cli " + label, code, 2)

    out.write("\n%d checks: %d passed, %d failed\n" % (passed + failed, passed, failed))
    return passed, failed


if __name__ == "__main__":
    sys.exit(1 if run()[1] else 0)
