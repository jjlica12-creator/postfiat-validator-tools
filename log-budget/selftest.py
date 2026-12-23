#!/usr/bin/env python3
"""selftest.py - checks logbudget.py against fixture/fixture.log and small
in-memory logs. Prints one line per check; exit 0 = all passed.

    python3 selftest.py

Expected values are written out here by hand; none is taken from the tool.
Lines that would look like a node key, an account or an IP address are put
together at run time, so this repository holds no such text.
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


def run(lb, out=sys.stdout):
    """Run every check against module lb. Returns (passed, failed)."""
    res = {"ok": 0, "bad": 0}

    def check(name, got, want):
        if got == want and type(got) is type(want):
            res["ok"] += 1
            out.write("ok    %s\n" % name)
        else:
            res["bad"] += 1
            out.write("FAIL  %s: got %r, want %r\n" % (name, got, want))

    def near(name, got, want, tol=1e-9):
        good = got is not None and abs(got - want) <= tol
        res["ok" if good else "bad"] += 1
        out.write(("ok    %s\n" % name) if good else ("FAIL  %s: got %r, want %r\n" % (name, got, want)))

    # ---- classify: one case per branch ---------------------------------
    c = lb.classify(b"2026-Dec-01 10:00:00.100000000 UTC Alpha:NFO Ledger 100 closed\n")
    check("classify_header_stamp", c and c["stamp"], "2026-12-01 10:00:00")
    check("classify_header_hour", c and c["hour"], "2026-12-01 10")
    check("classify_header_fraction", c and c["frac"], "100000000")
    check("classify_header_partition", c and c["partition"], "Alpha")
    check("classify_header_severity", c and c["severity"], "NFO")
    check("classify_header_message", c and c["message"], "Ledger 100 closed")
    c = lb.classify(b"2026-Mar-09 01:02:03 UTC Beta:WRN x\n")
    check("classify_no_fraction_is_header", c and (c["stamp"], c["frac"]), ("2026-03-09 01:02:03", ""))
    c = lb.classify(b"2026-Dec-01 10:00:03.000000001 UTC Beta:NFO\n")
    check("classify_empty_message", c and c["message"], "")
    c = lb.classify(b"2026-Dec-01 10:59:59.9 UTC Alpha:NFO crlf line\r\n")
    check("classify_crlf_stripped", c and c["message"], "crlf line")
    c = lb.classify(b"2026-Dec-01 11:00:07.0 UTC Alpha:NFO bad byte \xff here\n")
    check("classify_invalid_utf8_replaced", c and c["message"], "bad byte \ufffd here")
    c = lb.classify(b"2026-Dec-01 11:00:60.0 UTC Gamma_1.x:DBG leap\n")
    check("classify_second_60_kept", c and (c["partition"], c["stamp"]), ("Gamma_1.x", "2026-12-01 11:00:60"))
    c = lb.classify(b"2026-Dec-31 23:59:59.0 UTC A:XYZ m\n")
    check("classify_edge_day31_hour23_min59", c and c["stamp"], "2026-12-31 23:59:59")
    c = lb.classify(b"2026-Dec-01 00:00:00.0 UTC A:NFO m\n")
    check("classify_edge_day1_zero_time", c and c["stamp"], "2026-12-01 00:00:00")
    check("classify_unknown_severity_is_header", c is not None and lb.classify(b"2026-Dec-01 11:00:06.0 UTC Alpha:XYZ u\n")["severity"], "XYZ")
    for name, line in [
        ("bad_month", b"2026-Foo-01 11:00:01.0 UTC Alpha:NFO m\n"),
        ("day_32", b"2026-Dec-32 11:00:01.0 UTC Alpha:NFO m\n"),
        ("day_00", b"2026-Dec-00 11:00:01.0 UTC Alpha:NFO m\n"),
        ("hour_24", b"2026-Dec-01 24:00:01.0 UTC Alpha:NFO m\n"),
        ("minute_60", b"2026-Dec-01 11:60:01.0 UTC Alpha:NFO m\n"),
        ("second_61", b"2026-Dec-01 11:00:61.0 UTC Alpha:NFO m\n"),
        ("lower_case_severity", b"2026-Dec-01 11:00:05.0 UTC Alpha:nfo m\n"),
        ("no_partition", b"2026-Dec-01 11:00:05.0 UTC :NFO m\n"),
        ("leading_space", b" 2026-Dec-01 11:00:05.0 UTC Alpha:NFO m\n"),
        ("no_utc", b"2026-Dec-01 11:00:05.0 Alpha:NFO m\n"),
        ("no_space_after_severity", b"2026-Dec-01 11:00:05.0 UTC Alpha:NFOm\n"),
        ("four_letter_severity", b"2026-Dec-01 11:00:05.0 UTC Alpha:INFO m\n"),
        ("blank", b"\n"),
        ("plain_text", b"  continued detail 42\n"),
    ]:
        check("classify_not_header_" + name, lb.classify(line), None)

    # ---- family_of: one case per rule ----------------------------------
    key = "n" + "H" * 20 + "a2b" + "K" * 28          # node-key shape, 52 characters
    acct = "r" + "B" * 20 + "x9" + "C" * 8           # account shape, 31 characters
    ip = ".".join(["10", "20", "30", "40"])
    fam = lb.family_of
    check("family_number", fam("Ledger 100 closed in 3.5s"), "Ledger <N> closed in <N>s")
    check("family_dotted_number_is_one", fam("v 1.2 x"), "v <N> x")
    check("family_negative_after_space", fam("offset -15 now"), "offset <N> now")
    check("family_negative_after_paren_eq_colon_comma", fam("(-2) x=-7 y:-8 z,-9"), "(<N>) x=<N> y:<N> z,<N>")
    check("family_negative_at_start", fam("-5 first"), "<N> first")
    check("family_dash_between_numbers_kept", fam("range 3-4"), "range <N>-<N>")
    check("family_dash_after_word_kept", fam("a-1"), "a-<N>")
    check("family_hex", fam("hash ABCDEF0123456789 ok"), "hash <HEX> ok")
    check("family_hex_lower_8", fam("id deadbeef1 ok"), "id <HEX> ok")
    check("family_hex_exactly_8", fam("id abcdef12 ok"), "id <HEX> ok")
    check("family_hex_7_not_hex", fam("id abcdefa ok"), "id abcdefa ok")
    check("family_8_digits_is_number", fam("at 12345678"), "at <N>")
    check("family_url", fam("fetched https://example.org/list?id=5 ok"), "fetched <URL> ok")
    check("family_url_http", fam("see http://example.org/a1 now"), "see <URL> now")
    check("family_base58_30", fam("token ZYXWVUTSRQPNMLKJHGFEDCBA987654 end"), "token <BASE> end")
    check("family_30_digits_is_number_not_base58", fam("k " + "9" * 30 + " tail"), "k <N> tail")
    check("family_base58_29_kept", fam("token ZYXWVUTSRQPNMLKJHGFEDCBAzyxwv end"), "token ZYXWVUTSRQPNMLKJHGFEDCBAzyxwv end")
    check("family_node_key", fam("vote with master key: %s -> x" % key), "vote with master key: <KEY> -> x")
    check("family_account", fam("Account: %s done" % acct), "Account: <ACCT> done")
    check("family_key_then_account", fam("%s -> Account: %s" % (key, acct)), "<KEY> -> Account: <ACCT>")
    check("family_short_n_word_kept", fam("n" + "H" * 20), "n" + "H" * 20)
    check("family_ip", fam("peer %s closed" % ip), "peer <IP> closed")
    check("family_ip_port", fam("peer %s:2559 closed" % ip), "peer <IP> closed")
    check("family_whitespace", fam("tabs\tand   spaces  7 "), "tabs and spaces <N>")
    check("family_empty", fam(""), "(empty message)")
    check("family_only_spaces", fam("   "), "(empty message)")
    check("family_80_chars_kept", fam("long " + "O" * 75), "long " + "O" * 75)
    check("family_81_chars_cut", fam("long " + "l" * 76), "long " + "l" * 75 + "...")
    check("family_cut_after_normalising", fam("k " + "9" * 200 + " tail"), "k <N> tail")

    # ---- helpers --------------------------------------------------------
    check("epoch_known_value", lb.epoch("2026-12-01 10:00:00"), 1796119200)
    check("epoch_one_day", lb.epoch("2026-12-02 00:00:00") - lb.epoch("2026-12-01 00:00:00"), 86400)
    check("epoch_month_edge", lb.epoch("2027-01-01 00:00:00") - lb.epoch("2026-12-31 23:59:59"), 1)
    check("epoch_ms_fraction", lb.epoch_ms("2026-12-01 10:00:00", "123456789") % 1000, 123)
    check("epoch_ms_short_fraction", lb.epoch_ms("2026-12-01 10:00:00", "5") % 1000, 500)
    check("epoch_ms_no_fraction", lb.epoch_ms("2026-12-01 10:00:01", "") - lb.epoch_ms("2026-12-01 10:00:00", ""), 1000)
    check("pct_two_places", lb.pct(1, 3), 33.33)
    check("pct_whole", lb.pct(50, 200), 25.0)
    check("pct_zero_whole", lb.pct(5, 0), None)
    check("p2_format", lb.p2(29, 1000), "2.90")
    check("p2_none", lb.p2(1, 0), "n/a")
    near("per_day", lb.per_day(100, 3600), 2400.0)
    check("per_day_zero_span", lb.per_day(100, 0), None)
    check("mb_format", lb.mb(113006834), "113.0")
    check("gb_format", lb.gb(2109956789), "2.11")
    check("size_just_under_1_gb_in_mb", lb.size(999999999), "1000 MB")
    check("size_1_gb_in_gb", lb.size(1000000000), "1.00 GB")
    check("size_small", lb.size(38400000), "38 MB")
    check("md_escape_pipe_and_backtick", lb.md_escape("a|b`c<d>"), "a\\|b'c<d>")
    check("table_shape", lb.table(["A", "B"], [[1, "x"]]), ["| A | B |", "| --- | --- |", "| 1 | x |"])

    # ---- check_free: one case per branch --------------------------------
    f = lb.check_free(1499136, 4096, 4294966928, 17592184537088)
    check("free_real_product", f["product_matches"], True)
    check("free_real_pages_in_file", f["pages_in_file"], 366)
    check("free_real_implied_max", f["implied_max_page_count"], 4294967294)
    check("free_real_not_below_512mb", f["free_space_below_512mb"], False)
    check("free_real_size_known", f["file_size_known"], True)
    f = lb.check_free(8192, 4096, 100, 409601)
    check("free_product_mismatch", f["product_matches"], False)
    check("free_mismatch_implied_max", f["implied_max_page_count"], 102)
    f = lb.check_free(18446744073709551615, 4096, 4294967294, 17592186036224)
    check("free_unknown_size", (f["file_size_known"], f["pages_in_file"], f["implied_max_page_count"]), (False, None, None))
    check("free_unknown_size_product", f["product_matches"], True)
    f = lb.check_free(5000, 4096, 10, 40960)
    check("free_size_not_whole_pages", (f["pages_in_file"], f["implied_max_page_count"]), (None, None))
    check("free_512mb_exact_is_not_below", lb.check_free(4096, 4096, 131072, 536870912)["free_space_below_512mb"], False)
    check("free_one_under_512mb_is_below", lb.check_free(4096, 4096, 131071, 536870911)["free_space_below_512mb"], True)
    check("free_unknown_size_with_page_size_1", lb.check_free(18446744073709551615, 1, 5, 5)["pages_in_file"], None)
    check("free_page_size_zero", lb.check_free(4096, 0, 5, 0)["pages_in_file"], None)

    # ---- scan of the fixture file ---------------------------------------
    with open(FIXTURE, "rb") as fh:
        r = lb.scan(fh, "fixture.log")
    i, t = r["input"], r["totals"]
    check("fx_bytes", i["bytes"], 3992)
    check("fx_lines", i["lines"], 40)
    check("fx_sha256", i["sha256"], "6d57324218ac677f66efe7c7973df13db6e7417ac00620bf4995272e33642f4a")
    check("fx_name", i["name"], "fixture.log")
    check("fx_no_final_newline", i["ends_with_newline"], False)
    check("fx_entries", t["entries"], 26)
    check("fx_continuation_lines", t["continuation_lines"], 12)
    check("fx_continuation_bytes", t["continuation_bytes"], 521)
    check("fx_orphan_lines", t["orphan_lines"], 2)
    check("fx_orphan_bytes", t["orphan_bytes"], 21)
    check("fx_blank_lines", t["blank_lines"], 2)
    check("fx_crlf_lines", t["crlf_lines"], 1)
    check("fx_longest_line", t["longest_line_bytes"], 311)
    check("fx_unknown_severity", t["unknown_severity_entries"], 1)
    check("fx_first_is_minimum_not_first_line", t["first"], "2026-12-01 09:59:58")
    check("fx_last", t["last"], "2026-12-01 11:59:59")
    check("fx_span", t["span_seconds"], 7201)
    rows = r["rows"]
    check("fx_rows_bytes_plus_orphans_equal_file", sum(x["bytes"] for x in rows) + t["orphan_bytes"], 3992)
    check("fx_rows_lines_plus_orphans_equal_file", sum(x["lines"] for x in rows) + t["orphan_lines"], 40)
    check("fx_rows_entries_sum", sum(x["entries"] for x in rows), 26)
    check("fx_rows_sorted", rows, sorted(rows, key=lambda x: (x["hour"], x["partition"], x["severity"], x["family"])))
    cell = {(x["hour"][11:], x["partition"], x["severity"], x["family"]): (x["entries"], x["lines"], x["bytes"]) for x in rows}
    check("fx_row_count", len(rows), 18)
    check("fx_cell_hour09_out_of_order_line", cell.get(("09", "Alpha", "NFO", "Ledger <N> closed in <N>s")), (1, 1, 60))
    check("fx_cell_hour10_same_family_merged", cell.get(("10", "Alpha", "NFO", "Ledger <N> closed in <N>s")), (3, 3, 210))
    check("fx_cell_no_fraction", cell.get(("10", "Alpha", "WRN", "no fraction here")), (1, 1, 52))
    check("fx_cell_empty_message_with_2_continuations", cell.get(("10", "Beta", "NFO", "(empty message)")), (1, 3, 67))
    check("fx_cell_hex", cell.get(("10", "Beta", "ERR", "hash <HEX> at <N> and deadbee")), (1, 1, 82))
    check("fx_cell_hour11_with_6_rejected_headers", cell.get(("11", "Alpha", "NFO", "Ledger <N> closed in <N>s")), (1, 7, 373))
    check("fx_cell_leap_second_with_4_rejected_headers", cell.get(("11", "Gamma_1.x", "DBG", "leap second kept")), (1, 5, 252))
    check("fx_cell_unknown_severity", cell.get(("11", "Alpha", "XYZ", "unknown severity code")), (1, 1, 59))
    check("fx_cell_invalid_utf8", cell.get(("11", "Alpha", "NFO", "bad byte \ufffd here")), (1, 1, 53))
    check("fx_cell_whitespace", cell.get(("11", "Alpha", "NFO", "tabs and spaces <N>")), (1, 1, 58))
    check("fx_cell_negative_numbers", cell.get(("11", "Alpha", "NFO", "offset <N> then <N>-<N> and (<N>) x=<N>")), (1, 1, 71))
    check("fx_cell_url", cell.get(("11", "Beta", "NFO", "fetched <URL> ok")), (1, 1, 77))
    check("fx_cell_80_chars", cell.get(("11", "Beta", "NFO", "long " + "O" * 75)), (1, 1, 117))
    check("fx_cell_81_chars_cut", cell.get(("11", "Beta", "NFO", "long " + "l" * 75 + "...")), (1, 1, 118))
    check("fx_cell_base58", cell.get(("11", "Beta", "NFO", "token <BASE> and ZYXWVUTSRQPNMLKJHGFEDCBAzyxwv")), (1, 1, 107))
    check("fx_cell_final_line_without_newline", cell.get(("11", "Alpha", "FTL", "final line without newline")), (1, 1, 63))
    check("fx_cell_free_space_family", cell.get(("11", "SQLiteDatabaseImp", "NFO",
          "Transaction DB pathname: /var/lib/postfiatd/db/transaction.db; file size: <N> by...")), (7, 7, 2046))
    check("fx_cell_free_space_unparsed_family", cell.get(("11", "SQLiteDatabaseImp", "NFO",
          "Transaction DB pathname: /x/transaction.db; nothing else")), (1, 1, 106))
    fs = r["free_space_line"]
    check("fx_free_lines", fs["lines"], 8)
    check("fx_free_unparsed", fs["unparsed"], 1)
    check("fx_free_gaps_rounded", fs["gap_seconds"], {"10": 6, "11": 1})
    check("fx_free_value_sets", [(v["file_size"], v["lines"]) for v in fs["values"]],
          [(5000, 1), (8192, 1), (12288, 1), (1499136, 3), (18446744073709551615, 1)])
    check("fx_free_real_set_checked", [(v["product_matches"], v["implied_max_page_count"]) for v in fs["values"] if v["lines"] == 3],
          [(True, 4294967294)])

    # ---- group -----------------------------------------------------------
    g = lb.group(rows, ["partition"])
    check("group_partition_order_by_bytes", [k[0] for k, v in g], ["SQLiteDatabaseImp", "Alpha", "Beta", "Gamma_1.x"])
    check("group_partition_sums", [tuple(v) for k, v in g], [(8, 8, 2152), (11, 17, 999), (6, 8, 568), (1, 5, 252)])
    g = lb.group(rows, ["severity"])
    check("group_severity", [(k[0], tuple(v)) for k, v in g],
          [("NFO", (21, 29, 3463)), ("DBG", (1, 5, 252)), ("ERR", (1, 1, 82)), ("FTL", (1, 1, 63)), ("XYZ", (1, 1, 59)), ("WRN", (1, 1, 52))])
    g = lb.group(rows, ["hour"])
    check("group_hour", sorted((k[0][11:], tuple(v)) for k, v in g), [("09", (1, 1, 60)), ("10", (6, 8, 411)), ("11", (19, 29, 3500))])
    tie = [{"a": "y", "entries": 1, "lines": 1, "bytes": 5}, {"a": "x", "entries": 2, "lines": 3, "bytes": 5},
           {"a": "z", "entries": 1, "lines": 1, "bytes": 9}]
    check("group_tie_broken_by_key", [k[0] for k, v in lb.group(tie, ["a"])], ["z", "x", "y"])

    # ---- in-memory logs ---------------------------------------------------
    mem = ("2026-Dec-01 10:00:00.0 UTC Validations:NFO vote with master key: %s -> Account: %s\n"
           "2026-Dec-01 10:00:01.0 UTC Peer:WRN peer %s:2559 closed\n" % (key, acct, ip)).encode()
    r2 = lb.scan(io.BytesIO(mem), "mem")
    dump = json.dumps(r2)
    check("mem_no_key_in_output", key in dump, False)
    check("mem_no_account_in_output", acct in dump, False)
    check("mem_no_ip_in_output", ip in dump, False)
    check("mem_families", sorted(x["family"] for x in r2["rows"]), ["peer <IP> closed", "vote with master key: <KEY> -> Account: <ACCT>"])
    check("mem_ends_with_newline", r2["input"]["ends_with_newline"], True)
    check("mem_no_free_lines", r2["free_space_line"], {"lines": 0, "unparsed": 0, "values": [], "gap_seconds": {}})
    r3 = lb.scan(io.BytesIO(b""), "empty")
    check("empty_input", (r3["input"]["bytes"], r3["input"]["lines"], r3["totals"]["first"], r3["totals"]["span_seconds"], r3["rows"]),
          (0, 0, None, 0, []))
    check("empty_input_sha256", r3["input"]["sha256"], "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
    r4 = lb.scan(io.BytesIO(b"no entry here\nnor here\n"), "orphans")
    check("only_orphans", (r4["totals"]["orphan_lines"], r4["totals"]["orphan_bytes"], r4["totals"]["entries"], r4["rows"]), (2, 23, 0, []))
    late = (b"2026-Dec-01 10:00:05.0 UTC A:NFO x\n2026-Dec-01 10:00:09.0 UTC A:NFO x\n2026-Dec-01 10:00:07.0 UTC A:NFO x\n")
    r5 = lb.scan(io.BytesIO(late), "late")
    check("last_is_maximum_not_last_line", (r5["totals"]["first"], r5["totals"]["last"], r5["totals"]["span_seconds"]),
          ("2026-12-01 10:00:05", "2026-12-01 10:00:09", 4))

    # ---- rotation figures and retention ----------------------------------
    rot = {"listing_time": "2026-12-03 06:30:00", "oldest_first_entry": "2026-12-01 09:00:00",
           "files": [
               {"name": "debug.log", "stored_bytes": 5000, "compressed": False},
               {"name": "debug.log-1", "stored_bytes": 100000, "raw_bytes": 100000, "compressed": False},
               {"name": "debug.log-2.gz", "stored_bytes": 6000, "raw_bytes": 100000, "compressed": True},
               {"name": "debug.log-3.gz", "stored_bytes": 8000, "raw_bytes": 100000, "compressed": True},
           ]}
    rf = lb.rotation_figures(rot)
    check("rot_compressed_files", rf["compressed_files"], 2)
    check("rot_stored_and_raw", (rf["stored_bytes"], rf["raw_bytes"]), (14000, 200000))
    near("rot_ratio_pooled", rf["ratio"], 0.07)
    near("rot_ratio_min", rf["ratio_min"], 0.06)
    near("rot_ratio_max", rf["ratio_max"], 0.08)
    check("rot_on_disk", rf["on_disk_bytes"], 119000)
    check("rot_files", rf["files"], 4)
    near("rot_history_hours", rf["history_hours"], 45.5)
    rf0 = lb.rotation_figures({"files": [{"name": "debug.log", "stored_bytes": 7, "compressed": False}]})
    check("rot_no_compressed_files", (rf0["ratio"], rf0["ratio_min"], rf0["history_hours"]), (None, None, None))
    ret = lb.retention(1000.0, 0.07, [2, 7])
    check("retention_days", [x["days"] for x in ret], [2, 7])
    near("retention_raw_2", ret[0]["raw_bytes"], 2000.0)
    near("retention_gzip_2", ret[0]["gzip_bytes"], 140.0)
    near("retention_raw_7", ret[1]["raw_bytes"], 7000.0)
    near("retention_gzip_7", ret[1]["gzip_bytes"], 490.0)
    check("retention_no_ratio", lb.retention(1000.0, None, [1])[0]["gzip_bytes"], None)

    # ---- report text -------------------------------------------------------
    rep = lb.make_report(r, rot, 3, [2, 7])
    lines = rep.split("\n")

    def has(name, text):
        check("report_" + name, text in lines, True)

    has("title", "# Log volume and retention budget")
    has("size", "| Size | 3992 bytes (0.0 MB) |")
    has("lines", "| Lines | 40 |")
    has("sha256", "| SHA-256 | `6d57324218ac677f66efe7c7973df13db6e7417ac00620bf4995272e33642f4a` |")
    has("span", "| Span | 7201 s (2.00 h) |")
    has("continuation", "| Continuation lines | 12 (521 bytes) |")
    has("orphans", "| Lines before the first entry | 2 (21 bytes) |")
    has("unknown_severity", "| Entries with an unknown severity code | 1 |")
    has("adds_up", "Every byte is counted once: the tables below add up to 3992 bytes and 40 lines (equal to the file).")
    has("rate_day", "| day | 480 | 0.0 MB |")
    has("rate_second", "| second | 0.0 | 1 |")
    has("partition_row", "| SQLiteDatabaseImp | 8 | 8 | 2152 | 53.91 | 269 |")
    has("partition_row_with_continuations", "| Alpha | 11 | 17 | 999 | 25.03 | 91 |")
    has("severity_row", "| NFO | 21 | 29 | 3463 | 86.75 |")
    has("family_count", "16 families in all; the 3 largest by bytes. Placeholders: `<N>` number, `<HEX>` hex string, "
        "`<KEY>` node key, `<ACCT>` account, `<IP>` address, `<URL>` link, `<BASE>` other long base58 text.")
    has("family_top_row", "| SQLiteDatabaseImp | NFO | `Transaction DB pathname: /var/lib/postfiatd/db/transaction.db; file size: <N> by...` | 7 | 2046 | 51.25 | 51.25 |")
    has("family_running_total", "| Alpha | NFO | `Ledger <N> closed in <N>s` | 5 | 643 | 16.11 | 67.36 |")
    check("report_top_limit", sum(1 for x in lines if x.startswith("| ") and "` | " in x and x.count("|") == 8), 3)
    has("hour_row", "| 2026-12-01 10 | 6 | 8 | 411 |")
    check("report_hours_in_time_order", [x[2:15] for x in lines if x.startswith("| 2026-12-01 ")],
          ["2026-12-01 09", "2026-12-01 10", "2026-12-01 11"])
    has("free_count", "8 lines, 1 not in the expected form. Distinct value sets:")
    has("free_real_row", "| 3 | 1499136 | 4096 | 4294966928 | 17592184537088 | yes | 366 | 4294967294 | no |")
    has("free_mismatch_row", "| 1 | 8192 | 4096 | 100 | 409601 | NO | 2 | 102 | YES |")
    has("free_unknown_row", "| 1 | unknown | 4096 | 4294967294 | 17592186036224 | yes | None | None | no |")
    has("free_gaps", "Seconds between consecutive lines (rounded): 10 s x 6, 11 s x 1.")
    has("rot_uncompressed_row", "| `debug.log-1` | 100000 | 100000 | not compressed |")
    has("rot_live_row", "| `debug.log` | 5000 |  | not compressed |")
    has("rot_compressed_row", "| `debug.log-2.gz` | 6000 | 100000 | 0.0600 |")
    has("rot_pooled", "Compressed files together: 14000 / 200000 = **0.0700** (14.3 to 1); single files 0.0600 to 0.0800.")
    has("rate_used", "Rate used: 3992 bytes x 86400 / 7201 s = 47897 bytes per day (0.0 MB).")
    has("retention_row_2", "| 2 | 0 MB | 0 MB |")
    has("history_files", "| Log files listed | 4 |")
    has("history_on_disk", "| Bytes on disk | 119000 (0.1 MB) |")
    has("history_hours", "| History available | 45.5 hours |")
    rep2 = lb.make_report(r, None, 25, [2])
    check("report_without_rotation_has_no_budget", "## Retention budget" in rep2 or "## History kept now" in rep2, False)
    check("report_ends_with_newline", rep.endswith("|\n"), True)
    badl = dict(r, input=dict(r["input"], lines=41))
    check("report_flags_lines_not_adding_up", "(NOT equal to the file)" in lb.make_report(badl, None, 3, [2]), True)
    bad = dict(r, input=dict(r["input"], bytes=3993))
    check("report_flags_bytes_not_adding_up", "(NOT equal to the file)" in lb.make_report(bad, None, 3, [2]), True)
    big = {"input": {"name": "b", "bytes": 3 * 10 ** 9, "lines": 1000, "sha256": "0" * 64, "ends_with_newline": True},
           "tool": "t", "totals": dict(t, span_seconds=86400), "free_space_line": {"lines": 0, "unparsed": 0, "values": [], "gap_seconds": {}},
           "rows": [{"hour": "2026-12-01 10", "partition": "P", "severity": "NFO", "family": "a|b", "entries": 1000, "lines": 1000, "bytes": 3 * 10 ** 9 - 21}]}
    rb = lb.make_report(big, rot, 5, [2, 30]).split("\n")
    check("report_big_rate_day", "| day | 1000 | 3000.0 MB |" in rb, True)
    check("report_big_rate_hour", "| hour | 42 | 125.0 MB |" in rb, True)
    check("report_big_rate_second", "| second | 0.0 | 34722 |" in rb, True)
    check("report_big_retention_2", "| 2 | 6.00 GB | 420 MB |" in rb, True)
    check("report_big_retention_30", "| 30 | 90.00 GB | 6.30 GB |" in rb, True)
    check("report_big_family_pipe_escaped", "| P | NFO | `a\\|b` | 1000 | 2999999979 | 100.00 | 100.00 |" in rb, True)

    # ---- files and command line (temporary folder, removed afterwards) -----
    tmp = tempfile.mkdtemp(prefix="logbudget-selftest.")
    try:
        with open(FIXTURE, "rb") as fh:
            data = fh.read()
        gz = os.path.join(tmp, "copy.log.gz")
        with gzip.open(gz, "wb") as fh:
            fh.write(data)
        check("open_input_plain", lb.open_input(FIXTURE).read(), data)
        check("open_input_gzip_by_magic_bytes", lb.open_input(gz).read(), data)
        js, md, rj = os.path.join(tmp, "r.json"), os.path.join(tmp, "r.md"), os.path.join(tmp, "rot.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = lb.main(["scan", gz, "--json", js])
        check("main_scan_exit", rc, 0)
        check("main_scan_summary_line", buf.getvalue(),
              "lines 40, bytes 3992, entries 26, continuation 12, before first entry 2, families 16, sha256 %s\n" % i["sha256"])
        with open(js) as fh:
            text = fh.read()
        check("main_scan_json_text", text, json.dumps(dict(r, input=dict(r["input"], name="copy.log.gz")), indent=1, sort_keys=True) + "\n")
        with contextlib.redirect_stdout(io.StringIO()):
            lb.main(["scan", gz, "--json", js, "--name", "given"])
        with open(js) as fh:
            check("main_scan_name_option", json.load(fh)["input"]["name"], "given")
        with open(rj, "w") as fh:
            json.dump(rot, fh)
        with contextlib.redirect_stdout(io.StringIO()):
            lb.main(["scan", FIXTURE, "--json", js])
            rc = lb.main(["report", js, "--rotation", rj, "--report", md])
        check("main_report_exit", rc, 0)
        with open(md) as fh:
            check("main_report_defaults_top25_days_2_7_14_30", fh.read(), lb.make_report(r, rot, 25, [2, 7, 14, 30]))
        with contextlib.redirect_stdout(io.StringIO()):
            lb.main(["report", js, "--report", md, "--top", "2", "--days", "3, 5"])
        with open(md) as fh:
            check("main_report_options", fh.read(), lb.make_report(r, None, 2, [3, 5]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    out.write("%d passed, %d failed\n" % (res["ok"], res["bad"]))
    return res["ok"], res["bad"]


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    import logbudget
    sys.exit(1 if run(logbudget)[1] else 0)
