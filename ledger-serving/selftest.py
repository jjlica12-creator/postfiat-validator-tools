#!/usr/bin/env python3
"""selftest.py - checks ledgerserving.py against the hand-built fixture.

    python3 selftest.py          (prints one line per check; exit 0 = all pass)

The expected values below were worked out by hand from fixture/fixture.log
(see fixture/README.md for the list of cases), not copied from the tool.
mutants.py reuses run() to test changed copies of the tool.
"""
import contextlib
import csv
import gzip
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixture", "fixture.log")
P = "processLedgerRequest: "
T = "2026-Jan-05 10:00:00.5 UTC Protocol:"


def run(mod, emit=print):
    """Run every check against module `mod`. Returns (passed, failed)."""
    tally = [0, 0]

    def check(name, got, want):
        ok = got == want
        tally[0 if ok else 1] += 1
        emit("%s  %s%s" % ("ok  " if ok else "FAIL", name,
                           "" if ok else "  (got %r, want %r)" % (got, want)))

    def kind(line):
        return mod.classify(line)[0]

    def field(line, key):
        f = mod.classify(line)[1]
        return None if f is None else f.get(key)

    # ---- classify: one line at a time -------------------------------------
    req = T + "NFO [007] " + P + "Got request for 12 nodes at depth 2, return 345 nodes"
    check("classify: request line", kind(req), "request")
    check("classify: asked", field(req, "asked"), 12)
    check("classify: depth", field(req, "depth"), 2)
    check("classify: returned", field(req, "returned"), 345)
    check("classify: zero-padded peer id [007] is peer 7", field(req, "peer"), 7)
    check("classify: month name to number", field(req, "day"), "2026-01-05")
    check("classify: December", field(req.replace("Jan", "Dec"), "day"), "2026-12-05")
    check("classify: hour", field(req, "hour"), "10")
    check("classify: second drops the fraction", field(req, "second"), "2026-01-05 10:00:00")
    check("classify: severity", field(req, "sev"), "NFO")
    check("classify: no fraction in the time", kind(req.replace("00.5", "00")), "request")
    check("classify: CRLF line end", kind(req + "\r\n"), "request")
    check("classify: no marker = ignored", kind("2026-Jan-05 10:00:00 UTC Peer:NFO hello"), "ignored")
    check("classify: empty line = ignored", kind(""), "ignored")
    check("classify: marker without timestamp = malformed", kind(P + "Got request"), "malformed")
    check("classify: unknown month = malformed", kind(req.replace("Jan", "Foo")), "malformed")
    check("classify: other partition = malformed", kind(req.replace("Protocol:", "Peer:")), "malformed")
    check("classify: text after the request = other", kind(req + " extra"), "other")
    check("classify: text before the request = other",
          kind(req.replace(P + "Got", P + "x Got")), "other")
    check("classify: trace message = other", kind(T + "TRC [007] " + P + "getNodeFat got 5 nodes"), "other")
    exc = T + "WRN [033] " + P + ("getNodeFat with nodeId NodeID(2,21) and ledger info type "
                                 "AS node throws exception: Missing Node: State Tree: hash AB")
    check("classify: exception line", kind(exc), "exception")
    check("classify: exception info type", field(exc, "info_type"), "AS node")
    check("classify: exception reason is the text before the first colon", field(exc, "reason"), "Missing Node")
    check("classify: exception with hash", field(exc, "no_hash"), False)
    exc2 = exc.replace("AS node", "TX node, no hash specified").replace("Missing Node: State Tree: hash AB", "bad lookup")
    check("classify: exception without hash, flag", field(exc2, "no_hash"), True)
    check("classify: exception without hash, type", field(exc2, "info_type"), "TX node")
    check("classify: exception reason without colon", field(exc2, "reason"), "bad lookup")
    check("classify: exception with empty reason", field(exc.replace("Missing Node: State Tree: hash AB", ""), "reason"), "(empty)")
    for k, text in (("returns_false", "getNodeFat returns false"), ("no_map", "Unable to find map"),
                    ("invalid_type", "Invalid ledger info type"), ("send_queue", "Large send queue"),
                    ("too_busy", "Too busy")):
        check("classify: %s" % k, kind(T + "WRN [1200] " + P + text), k)
        check("classify: %s with trailing text = other" % k, kind(T + "WRN [1200] " + P + text + "!"), "other")

    # ---- helpers ----------------------------------------------------------
    check("ratio: 1/3", mod.ratio(1, 3), 0.3333)
    check("ratio: zero denominator", mod.ratio(5, 0), None)
    check("pct: 1/8", mod.pct(1, 8), 12.5)
    check("pct: zero denominator", mod.pct(5, 0), None)
    check("nearest_rank: empty", mod.nearest_rank([], 50), None)
    check("nearest_rank: p50 of 4", mod.nearest_rank([1, 2, 3, 4], 50), 2)
    check("nearest_rank: p50 of 5", mod.nearest_rank([1, 2, 3, 4, 5], 50), 3)
    check("nearest_rank: p100", mod.nearest_rank([1, 2, 3, 4], 100), 4)
    check("nearest_rank: p1", mod.nearest_rank([1, 2, 3, 4], 1), 1)
    check("seconds_between: across midnight",
          mod.seconds_between("2026-01-05 23:59:59", "2026-01-06 00:00:01"), 2)
    check("seconds_between: across a month end",
          mod.seconds_between("2026-01-31 23:00:00", "2026-02-01 01:00:00"), 7200)

    # ---- the fixture as a whole -------------------------------------------
    with open(FIXTURE, "r", newline="") as fh:
        r = mod.analyse(fh)
    t, b, fl = r["totals"], r["bursts"], r["failures"]
    check("fixture: lines read", r["lines"]["lines"], 160)
    check("fixture: ignored (other partition, blank)", r["lines"]["ignored"], 2)
    check("fixture: malformed", r["lines"]["malformed"], 3)
    check("fixture: other", r["lines"]["other"], 3)
    check("fixture: used", r["lines"]["used"], 152)
    check("fixture: severity counts", r["severity"], {"DBG": 2, "ERR": 1, "NFO": 144, "WRN": 5})
    check("fixture: first second (line out of order in the file)", r["span"]["first"], "2026-01-05 09:59:57")
    check("fixture: last second", r["span"]["last"], "2026-01-06 00:01:00")
    check("fixture: span in seconds, both ends counted", r["span"]["seconds"], 50464)
    check("fixture: requests", t["requests"], 144)
    check("fixture: node IDs asked", t["asked"], 160)
    check("fixture: nodes returned", t["returned"], 41161)
    check("fixture: fill ratio", abs(t["fill_ratio"] - 257.25625) < 0.0001, True)
    check("fixture: empty replies", t["empty"], 2)
    check("fixture: empty percent", t["empty_pct"], 1.39)
    check("fixture: soft cap (8192 and 12287 count, 8191 does not)", t["at_soft_cap"], 2)
    check("fixture: hard cap (12288)", t["at_hard_cap"], 1)
    check("fixture: largest reply", t["largest_reply"],
          {"returned": 12288, "asked": 4, "depth": 0, "peer": 1200, "second": "2026-01-05 10:00:01"})
    check("fixture: peers (one of them only refused)", t["peers"], 6)
    check("fixture: requests per minute", t["requests_per_minute"], 0.17)
    check("fixture: top peer", t["top_peer"], 90002)
    check("fixture: top peer share", t["top_peer_share_pct"], 56.94)

    check("fixture: depths seen", sorted(r["depths"]), ["0", "1", "2", "3", "5"])
    check("fixture: depth 0", (r["depths"]["0"]["requests"], r["depths"]["0"]["asked"], r["depths"]["0"]["returned"]), (1, 4, 12288))
    check("fixture: depth 1", (r["depths"]["1"]["requests"], r["depths"]["1"]["asked"], r["depths"]["1"]["returned"]), (139, 141, 202))
    check("fixture: depth 2", (r["depths"]["2"]["requests"], r["depths"]["2"]["asked"], r["depths"]["2"]["returned"]), (2, 9, 20479))
    check("fixture: depth 3", (r["depths"]["3"]["requests"], r["depths"]["3"]["asked"], r["depths"]["3"]["returned"]), (1, 1, 1))
    check("fixture: depth 5", (r["depths"]["5"]["requests"], r["depths"]["5"]["asked"], r["depths"]["5"]["returned"]), (1, 5, 8191))
    check("fixture: depth 1 share", r["depths"]["1"]["share_requests_pct"], 96.53)
    check("fixture: depth 5 fill ratio", r["depths"]["5"]["fill_ratio"], 1638.2)

    check("fixture: failed lookups", fl["failed"], 6)
    check("fixture: refused while busy", fl["refused"], 2)
    check("fixture: failure kinds", fl["kinds"],
          {"exception": 3, "returns_false": 1, "no_map": 1, "invalid_type": 1, "send_queue": 1, "too_busy": 1})
    check("fixture: exception info types", fl["exception_info_types"], {"AS node": 1, "TS candidate": 1, "TX node": 1})
    check("fixture: exception reasons", fl["exception_reasons"], {"Missing Node": 2, "bad lookup": 1})
    check("fixture: exceptions without a ledger hash", fl["exception_no_hash"], 1)
    check("fixture: failure events listed (refused ones are not)", len(fl["events"]), 6)
    check("fixture: first failure event", fl["events"][0],
          {"second": "2026-01-05 10:00:02", "peer": 33, "kind": "exception", "info_type": "AS node", "reason": "Missing Node"})
    check("fixture: failure event kinds in file order", [e["kind"] for e in fl["events"]],
          ["exception", "exception", "exception", "returns_false", "no_map", "invalid_type"])

    check("fixture: active seconds", b["active_seconds"], 13)
    check("fixture: active percent", b["active_pct"], 0.03)
    check("fixture: p50 requests per active second", b["p50"], 3)
    check("fixture: p95", b["p95"], 51)
    check("fixture: p99", b["p99"], 51)
    check("fixture: busiest second", b["max"], {"requests": 51, "second": "2026-01-06 00:00:10"})
    check("fixture: band 1", b["bands"]["1"], 4)
    check("fixture: band 2-5 (bursts of 2, 2, 3, 5)", b["bands"]["2-5"], 4)
    check("fixture: band 6-10 (bursts of 6 and 10)", b["bands"]["6-10"], 2)
    check("fixture: band 11-50 (bursts of 11 and 50)", b["bands"]["11-50"], 2)
    check("fixture: band 51+ (burst of 51)", b["bands"]["51+"], 1)

    check("fixture: hours", [h["hour"] for h in r["hours"]], ["2026-01-05 09", "2026-01-05 10", "2026-01-06 00"])
    h9, h10, h0 = r["hours"]
    check("fixture: hour 09 requests/asked/returned", (h9["requests"], h9["asked"], h9["returned"]), (3, 4, 11))
    check("fixture: hour 09 fill ratio", h9["fill_ratio"], 2.75)
    check("fixture: hour 09 empty/failed/refused", (h9["empty"], h9["failed"], h9["refused"]), (1, 0, 0))
    check("fixture: hour 09 peers", h9["peers"], 2)
    check("fixture: hour 09 busiest second", h9["busiest_second"], 2)
    check("fixture: hour 10 requests/asked/returned", (h10["requests"], h10["asked"], h10["returned"]), (7, 22, 40963))
    check("fixture: hour 10 empty/failed/refused", (h10["empty"], h10["failed"], h10["refused"]), (1, 6, 2))
    check("fixture: hour 10 peers (a peer with no answered request is not counted)", h10["peers"], 3)
    check("fixture: hour 10 busiest second (two peers in one second)", h10["busiest_second"], 3)
    check("fixture: hour 00 next day requests/asked/returned", (h0["requests"], h0["asked"], h0["returned"]), (134, 134, 187))
    check("fixture: hour 00 peers", h0["peers"], 3)
    check("fixture: hour 00 busiest second", h0["busiest_second"], 51)

    check("fixture: peer order (by requests, ties by id)", [p["peer"] for p in r["peers"]], [90002, 90001, 7, 1200, 33, 44])
    by = {p["peer"]: p for p in r["peers"]}

    def trio(pid):
        return (by[pid]["requests"], by[pid]["asked"], by[pid]["returned"])

    check("fixture: peer 7 requests/asked/returned", trio(7), (4, 7, 12299))
    check("fixture: peer 7 fill ratio", by[7]["fill_ratio"], 1757.0)
    check("fixture: peer 7 share of requests", by[7]["share_requests_pct"], 2.78)
    check("fixture: peer 7 share of nodes", by[7]["share_returned_pct"], 29.88)
    check("fixture: peer 7 empty/failed/refused", (by[7]["empty"], by[7]["failed"], by[7]["refused"]), (1, 2, 0))
    check("fixture: peer 7 max per second", by[7]["max_per_second"], 2)
    check("fixture: peer 7 depths", by[7]["depths"], {"1": 3, "2": 1})
    check("fixture: peer 7 first/last", (by[7]["first"], by[7]["last"]), ("2026-01-05 09:59:58", "2026-01-06 00:00:00"))
    check("fixture: peer 7 seen seconds", by[7]["seen_seconds"], 50402)
    check("fixture: peer 1200 requests/asked/returned", trio(1200), (4, 12, 20483))
    check("fixture: peer 1200 empty/failed/refused", (by[1200]["empty"], by[1200]["failed"], by[1200]["refused"]), (0, 2, 0))
    check("fixture: peer 1200 depths", by[1200]["depths"], {"0": 1, "1": 1, "2": 1, "3": 1})
    check("fixture: peer 1200 first (earlier line later in the file)", by[1200]["first"], "2026-01-05 09:59:57")
    check("fixture: peer 1200 last (a failure line)", by[1200]["last"], "2026-01-05 10:00:04")
    check("fixture: peer 1200 max per second", by[1200]["max_per_second"], 2)
    check("fixture: peer 33 requests/asked/returned", trio(33), (3, 8, 8195))
    check("fixture: peer 33 fill ratio", by[33]["fill_ratio"], 1024.375)
    check("fixture: peer 33 empty/failed/refused", (by[33]["empty"], by[33]["failed"], by[33]["refused"]), (1, 2, 1))
    check("fixture: peer 33 max per second", by[33]["max_per_second"], 1)
    check("fixture: peer 44 only refused", trio(44) + (by[44]["refused"], by[44]["fill_ratio"], by[44]["max_per_second"]),
          (0, 0, 0, 1, None, 0))
    check("fixture: peer 90001 requests/asked/returned", trio(90001), (51, 51, 102))
    check("fixture: peer 90001 max per second", by[90001]["max_per_second"], 51)
    check("fixture: peer 90001 share", by[90001]["share_requests_pct"], 35.42)
    check("fixture: peer 90002 requests/asked/returned", trio(90002), (82, 82, 82))
    check("fixture: peer 90002 max per second", by[90002]["max_per_second"], 50)
    check("fixture: peer 90002 seen seconds", by[90002]["seen_seconds"], 40)
    check("fixture: peer shares of requests add up", round(sum(p["share_requests_pct"] for p in r["peers"]), 1), 100.0)
    check("fixture: peer requests add up", sum(p["requests"] for p in r["peers"]), t["requests"])
    check("fixture: hour requests add up", sum(h["requests"] for h in r["hours"]), t["requests"])
    check("fixture: depth requests add up", sum(d["requests"] for d in r["depths"].values()), t["requests"])
    check("fixture: band seconds add up", sum(b["bands"].values()), b["active_seconds"])

    late = "2026-Jan-05 10:00:09.0 UTC Protocol:NFO [033] " + P + "Got request for 1 nodes at depth 1, return 1 nodes"
    o = mod.analyse([late, req])
    check("order: last second when the latest line comes first", o["span"]["last"], "2026-01-05 10:00:09")
    check("order: first second when the earliest line comes last", o["span"]["first"], "2026-01-05 10:00:00")
    check("order: span", o["span"]["seconds"], 10)

    # ---- command line, files, gzip, determinism ----------------------------
    tmp = tempfile.mkdtemp(prefix="ledgerserving-selftest.")
    try:
        gz = os.path.join(tmp, "fixture.log.gz")
        with open(FIXTURE, "rb") as src, gzip.open(gz, "wb") as dst:
            shutil.copyfileobj(src, dst)

        def cli(path, tag):
            out = io.StringIO()
            names = [os.path.join(tmp, tag + ext) for ext in (".json", ".csv", ".md")]
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = mod.main(["parse", path, "--name", "fixture", "--json", names[0],
                                 "--peers", names[1], "--report", names[2]])
            return code, out.getvalue(), names

        code, text, plain = cli(FIXTURE, "plain")
        check("cli: exit code 0", code, 0)
        check("cli: summary line", text.strip(),
              "requests 144, node IDs asked 160, nodes returned 41161, peers 6, failed 6, refused 2, malformed 3")
        code2, _, zipped = cli(gz, "gz")
        check("cli: gzip input exit code", code2, 0)
        for a, z, what in zip(plain, zipped, ("json", "csv", "report")):
            with open(a, "rb") as fa, open(z, "rb") as fz:
                check("cli: gzip input gives the same %s" % what, fa.read() == fz.read(), True)
        with open(plain[0]) as fh:
            check("cli: json file equals the in-memory result", json.load(fh), json.loads(json.dumps(r)))
        with open(plain[1], newline="") as fh:
            rows = list(csv.reader(fh))
        check("csv: header", rows[0],
              ["peer", "requests", "share_requests_pct", "asked", "returned", "share_returned_pct",
               "fill_ratio", "empty", "failed", "refused", "max_per_second", "depth_1", "depth_2",
               "depth_3", "depth_other", "first", "last", "seen_seconds"])
        check("csv: one row per peer", len(rows) - 1, 6)
        col = {name: i for i, name in enumerate(rows[0])}
        row33 = [x for x in rows[1:] if x[col["peer"]] == "33"][0]
        check("csv: peer 33 depth_1 / depth_other", (row33[col["depth_1"]], row33[col["depth_other"]]), ("2", "1"))
        row1200 = [x for x in rows[1:] if x[col["peer"]] == "1200"][0]
        check("csv: peer 1200 depth_2 / depth_3 / depth_other (depth 0)",
              (row1200[col["depth_2"]], row1200[col["depth_3"]], row1200[col["depth_other"]]), ("1", "1", "1"))
        row7 = [x for x in rows[1:] if x[col["peer"]] == "7"][0]
        check("csv: peer 7 depth_1 / depth_2 / depth_3", (row7[col["depth_1"]], row7[col["depth_2"]], row7[col["depth_3"]]), ("3", "1", "0"))
        row44 = [x for x in rows[1:] if x[col["peer"]] == "44"][0]
        check("csv: empty cell for a ratio that cannot be worked out", row44[col["fill_ratio"]], "")
        with open(plain[2]) as fh:
            rep = fh.read()
        check("report: input name", "Input: `fixture`" in rep, True)
        check("report: requests row", "| Requests answered (`Got request` lines) | 144 |" in rep, True)
        check("report: largest reply row",
              "| Largest reply | 12288 nodes for 4 asked at depth 0, peer 1200, 2026-01-05 10:00:01 |" in rep, True)
        check("report: depth row", "| 2 | 2 | 1.39 | 9 | 20479 | 2275.4444 |" in rep, True)
        check("report: hour row", "| 2026-01-05 10 | 7 | 22 | 40963 | 1861.9545 | 1 | 6 | 3 | 3 |" in rep, True)
        check("report: peer row",
              "| 33 | 3 | 2.08 | 8 | 8195 | 19.91 | 1024.375 | 1 | 2 | 1 | 2026-01-05 10:00:01 | 2026-01-05 10:00:09 |" in rep, True)
        check("report: n/a for a ratio that cannot be worked out", "| 44 | 0 | 0.0 | 0 | 0 | 0.0 | n/a |" in rep, True)
        check("report: band row", "| 11-50 | 2 |" in rep, True)
        check("report: failure event row", "| 2026-01-05 10:00:04 | 1200 | no_map |  |  |" in rep, True)
        check("report: exception reasons line", "Exceptions by reason: Missing Node 2, bad lookup 1." in rep, True)

        empty = os.path.join(tmp, "empty.log")
        with open(empty, "w") as fh:
            fh.write("2026-Jan-05 10:00:00 UTC Peer:NFO nothing here\n")
        code3, text3, _ = cli(empty, "empty")
        check("cli: no usable line = exit code 1", code3, 1)
        check("cli: no usable line, summary", text3.strip(),
              "requests 0, node IDs asked 0, nodes returned 0, peers 0, failed 0, refused 0, malformed 0")
        e = mod.analyse([])
        check("empty input: span", e["span"], {"first": None, "last": None, "seconds": 0})
        check("empty input: no largest reply, no busiest second", (e["totals"]["largest_reply"], e["bursts"]["max"]), (None, None))
        check("empty input: report still renders", "# Ledger-serving report" in mod.render_report(e, "x"), True)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            check("cli: no command = exit code 2", mod.main([]), 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return tally[0], tally[1]


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    import ledgerserving
    passed, failed = run(ledgerserving)
    print("%d passed, %d failed" % (passed, failed))
    sys.exit(1 if failed else 0)
