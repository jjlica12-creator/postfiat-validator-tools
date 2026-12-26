#!/usr/bin/env python3
"""selftest.py - checks countsgrowth.py against the hand-made fixture.

  python3 selftest.py            (run inside this folder)

Every expected value below was typed by hand from the fixture files, not copied
from the tool (the per-day figures were worked out with awk).  Writes only to a
temporary folder, which it removes.  Exit 0 = every check passed.
COUNTSGROWTH_TOOL can name another copy of the tool (the mutation run uses it).
"""
import csv
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.environ.get("COUNTSGROWTH_TOOL", os.path.join(HERE, "countsgrowth.py"))
spec = importlib.util.spec_from_file_location("countsgrowth_under_test", TOOL)
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)

checks = 0
failed = 0


def check(name, got, want):
    global checks, failed
    checks += 1
    if got == want:
        print("ok    %s" % name)
    else:
        failed += 1
        print("FAIL  %s\n        got  %r\n        want %r" % (name, got, want))


def raises(fn, *a):
    try:
        fn(*a)
    except (cg.InputError, cg.RunError) as e:
        return type(e).__name__
    return "no error"


def run(args, cwd=HERE):
    p = subprocess.run([sys.executable, TOOL] + args, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True)
    return p.returncode, p.stdout, p.stderr


# ---- uptime text
for text, want in [
    ("2 days", 172800),
    ("1 day", 86400),
    ("4 days, 1 minute", 345660),
    ("4 days, 1 hour, 1 second", 349201),
    ("1 year, 2 days, 3 hours, 4 minutes, 5 seconds", 31536000 + 172800 + 10800 + 240 + 5),
    ("59 seconds", 59),
    ("22 days, 21 hours, 55 minutes, 15 seconds", 1979715),
]:
    check("uptime %r" % text, cg.parse_uptime(text), want)
for text in ["", "   ", None, 5, "2 day", "1 days", "0 days, 5 seconds", "5 seconds, 2 days",
             "2 days, 3 days", "2 days 3 hours", "2 weeks", "two days", "2  days", "-2 days",
             "2 days,", "2.5 days"]:
    check("uptime refused %r" % (text,), raises(cg.parse_uptime, text), "InputError")

# ---- times
check("time plain", cg.parse_time("2026-01-05T00:00:30Z"), 1767571230)
check("time with fraction", cg.parse_time("2026-01-01T00:00:00.123456789Z"), 1767225600)
check("time back to text", cg.fmt_time(1767571230), "2026-01-05T00:00:30Z")
for text in ["2026-01-05 00:00:30", "2026-01-05T00:00:30", "2026-13-05T00:00:30Z", "", None,
             "2026-01-05T00:00:30+00:00"]:
    check("time refused %r" % (text,), raises(cg.parse_time, text), "InputError")

# ---- number formatting (half away from zero)
for x, places, want in [
    (F(40), 1, "40"), (F(-19), 1, "-19"), (F(0), 1, "0"),
    (F(1, 20), 1, "0.1"), (F(-1, 20), 1, "-0.1"), (F(1, 25), 1, "0.0"), (F(-1, 25), 1, "0.0"),
    (F(349995, 100), 1, "3500.0"), (F(349994, 100), 1, "3499.9"), (F(29, 20), 1, "1.5"),
    (F(1, 8), 4, "0.1250"), (F(612, 10000) + F(1, 20000), 4, "0.0613"),
    (F(3, 2), 0, "2"), (F(5, 2), 0, "3"), (F(-3, 2), 0, "-2"), (F(7, 5), 0, "1"),
    (F(1, 3), 3, "0.333"), (F(2, 3), 3, "0.667"),
]:
    check("fmt %s places %d" % (x, places), cg.fmt(x, places), want)
check("fmt none", cg.fmt(None), "-")

# ---- kinds
for name, want in [
    ("ripple::STValidation", "object"), ("ripple::HashRouter::Entry", "object"),
    ("CachedView::hit", "event"), ("CachedView::hitExpired", "event"),
    ("CachedView::miss", "event"), ("AL_size", "cache size"), ("fullbelow_size", "cache size"),
    ("treenode_cache_size", "cache size"), ("treenode_track_size", "cache size"),
    ("local_txs", "cache size"), ("read_queue", "cache size"),
    ("dbKBTotal", "SQLite memory"), ("dbKBLedger", "SQLite memory"),
    ("dbKBTransaction", "SQLite memory"), ("node_writes", "node store total"),
    ("node_reads_total", "node store total"), ("node_reads_hit", "node store total"),
    ("node_written_bytes", "node store total"), ("node_read_bytes", "node store total"),
    ("node_reads_duration_us", "node store total"), ("AL_hit_rate", "gauge"),
    ("SLE_hit_rate", "gauge"), ("ledger_hit_rate", "gauge"), ("historical_perminute", "gauge"),
    ("write_load", "gauge"), ("read_threads_total", "setting"),
    ("read_threads_running", "setting"), ("read_request_bundle", "setting"),
    ("some_new_thing", "other"), ("beast::Thing", "object"), ("a:b", "other"),
]:
    check("kind of %s" % name, cg.kind_of(name), want)

# ---- numbers taken from an answer
import decimal
check("number int", cg.to_number(7), F(7))
check("number string", cg.to_number("13246745131"), F(13246745131))
check("number negative string", cg.to_number("-4"), F(-4))
check("number decimal", cg.to_number(decimal.Decimal("49.5")), F(99, 2))
for v in [True, False, "abc", "1.5", "", None, [1], decimal.Decimal("NaN")]:
    check("not a number %r" % (v,), cg.to_number(v), None)

# ---- compare(): thresholds and edges, span of one day so per day = change
DAY = 86400


def st(series, pct=5, absv=0):
    r = cg.compare([None if v is None else F(v) for v in series], DAY, F(pct), F(absv))
    return r["status"], r["listed"]


check("flat at the edge below", st([95, 100]), ("flat", 2))
check("growing just past the edge", st([94, 100]), ("growing", 2))
check("flat at the edge above", st([105, 100]), ("flat", 2))
check("shrinking just past the edge", st([106, 100]), ("shrinking", 2))
check("first inside the later range", st([50, 10, 90, 20]), ("flat", 4))
check("first below the later range, last lowest", st([50, 90, 80, 70]), ("growing", 4))
check("first above the later range, last highest", st([90, 10, 20, 30]), ("shrinking", 4))
check("percent 0 makes any step count", st([99, 100], 0), ("growing", 2))
check("percent 0, equal is flat", st([100, 100], 0), ("flat", 2))
check("percent 10 widens", st([91, 100], 10), ("flat", 2))
check("absolute floor wins when larger", st([94, 100], 5, 6), ("flat", 2))
check("absolute floor, just past", st([93, 100], 5, 6), ("growing", 2))
check("absolute floor loses when smaller", st([94, 100], 5, 4), ("growing", 2))
check("threshold uses the largest value, not the lowest", st([198, 100, 189]), ("flat", 3))
check("threshold uses the highest later value", st([100, 104, 2000]), ("flat", 3))
check("threshold edge with first largest", st([210, 100, 200]), ("flat", 3))
check("threshold from first when first is largest", st([211, 100, 200]), ("shrinking", 3))
check("negative values", st([-100, -94]), ("growing", 2))
check("negative values at the edge", st([-100, -95]), ("flat", 2))
check("threshold counts the highest later value", st([100, 110, 300]), ("flat", 3))
check("threshold counts the first value", st([421, 200, 400]), ("flat", 3))
check("threshold counts the lowest later value", st([-100, -300, -110]), ("flat", 3))
check("missing first", st([None, 5, 6]), ("incomplete", 2))
check("missing last", st([5, 6, None]), ("incomplete", 2))
check("missing middle only", st([15, None, 16]), ("growing", 2))
r = cg.compare([F(10), F(30), F(25)], 2 * DAY, F(5), F(0))
check("compare fields", (r["first"], r["lo"], r["hi"], r["last"], r["change"], r["per_day"]),
      (F(10), F(25), F(30), F(25), F(15), F(15, 2)))
r = cg.compare([None, F(7), F(9)], DAY, F(5), F(0))
check("incomplete keeps what it has", (r["first"], r["lo"], r["hi"], r["last"], r["change"],
                                        r["per_day"]), (None, F(7), F(9), F(9), None, None))

# ---- the fixture through the command line
T = tempfile.mkdtemp(prefix="countsgrowth-selftest.")
try:
    sysfile = os.path.join(T, "sysstat.txt")
    with open(sysfile, "w") as f:
        head_m = "interval;timestamp;kbmemfree;kbavail;kbmemused;%memused;kbbuffers;kbcached;kbcommit;%commit;kbactive;kbinact;kbdirty\n"
        head_s = "interval;timestamp;kbswpfree;kbswpused;%swpused;kbswpcad;%swpcad\n"

        def stamp(day, i):
            return "2026-01-%02d %02d:%02d:07 UTC" % (day, (i * 10) // 60, (i * 10) % 60)
        # day 1: 144 samples, kbcommit 1000..1143 (mean 1071.5), kbmemused 500, kbavail 700
        # day 2: 139 samples (not a full day), kbcommit 9000
        # day 3: 144 samples, kbcommit 2000, kbmemused 520..663 (mean 591.5), kbavail 650
        # day 4: 140 samples (just full), kbcommit 3000, kbmemused 600, kbavail 640
        f.write("== sa01 memory\n" + head_m)
        for i in range(144):
            f.write("600;%s;1;700;500;1.00;2;3;%d;4.00;5;6;7\n" % (stamp(1, i), 1000 + i))
        f.write("== sa01 swap\n" + head_s)
        for i in range(144):
            f.write("600;%s;9000;%d;1.00;8;2.00\n" % (stamp(1, i), 100))
        f.write("== sa02 memory\n" + head_m)
        for i in range(139):
            f.write("600;%s;1;690;510;1.00;2;3;9000;4.00;5;6;7\n" % stamp(2, i))
        f.write("this line is noise\n")
        f.write("600;2026-01-02 23:50:07 UTC;1;690;510\n")
        f.write("600;2026-01-02 23:50:07 UTC;1;690;x;1.00;2;3;9000;4.00;5;6;7\n")
        f.write("== sa03 memory\n" + head_m)
        for i in range(144):
            f.write("600;%s;1;650;%d;1.00;2;3;2000;4.00;5;6;7\n" % (stamp(3, i), 520 + i))
        f.write("== sa03 other\n")
        f.write("interval;timestamp;kbcommit;kbmemused;kbavail\n")
        f.write("600;2026-01-03 00:00:07 UTC;1;2;3\n")
        f.write("== sa04 memory\n" + head_m)
        for i in range(140):
            f.write("600;%s;1;640;600;1.00;2;3;3000;4.00;5;6;7\n" % stamp(4, i))
        f.write("== sa04 swap\n" + head_s)
        for i in range(144):
            f.write("600;%s;9000;%d;1.00;8;2.00\n" % (stamp(4, i), 400))
        # day 5: 139 samples, one short of a full day, so it is not the last full day
        f.write("== sa05 memory\n" + head_m)
        for i in range(139):
            f.write("600;%s;1;630;610;1.00;2;3;7000;4.00;5;6;7\n" % stamp(5, i))
    section = os.path.join(T, "section.md")
    with open(section, "w") as f:
        f.write("## Hand-written part\n\nSection text here.\n\n\n")
    section2 = os.path.join(T, "section2.md")
    with open(section2, "w") as f:
        f.write("## Second part\n\nLast line.\n")
    csvfile = os.path.join(T, "out.csv")
    report = os.path.join(T, "REPORT.md")
    code, out, err = run(["--csv", csvfile, "--report", report, "--sysstat", sysfile,
                          "--source", "first source line", "--source", "second source line",
                          "--section", section, "--section", section2, "fixture/series.jsonl",
                          "fixture/old.json"])
    check("fixture exit code", code, 0)
    check("fixture stderr empty", err, "")
    lines = out.splitlines()
    check("line: snapshots", lines[0], "snapshots compared: 4 (skipped: 3)")
    check("line: span", lines[1],
          "uptime of first: 172800 s, of last: 349201 s, span: 176401 s = 2.042 days")
    for want in [
        "object: growing 3, shrinking 2, flat 3, incomplete 2",
        "event: growing 2, incomplete 1",
        "cache size: growing 1, flat 1",
        "SQLite memory: flat 1",
        "node store total: growing 2",
        "gauge: flat 2",
        "setting: flat 1",
        "other: flat 1",
        "skipped fixture/series.jsonl:4: no answer (the node gave nothing or not an object)",
        "skipped fixture/series.jsonl:5: not JSON",
        "skipped fixture/series.jsonl:6: answer status is 'error', not success",
        "Container start time given by the input: 2026-01-01T00:00:00Z.",
        "3 of 4 snapshots carry the time they were taken; time minus uptime gives a process "
        "start between 2026-01-01T00:00:30Z and 2026-01-01T00:00:30Z (allowed spread 120 s).",
        "fixture/old.json carries no time; its uptime puts it at 2026-01-03T00:00:00Z if it "
        "is from the same run (not checked by the tool).",
        "sysstat kbcommit 2026-01-01 to 2026-01-04 (3 days): 1929 kB, 643 kB per day",
        "sysstat kbswpused 2026-01-01 to 2026-01-04 (3 days): 300 kB, 100 kB per day",
        "sysstat kbmemused 2026-01-01 to 2026-01-04 (3 days): 100 kB, 33 kB per day",
        "sysstat lines not understood: 4",
    ]:
        check("stdout has: %s" % want[:60], out.count(want + "\n"), 1)
    check("sysstat lines in order", out.find("sysstat kbcommit") < out.find("sysstat kbswpused")
          < out.find("sysstat kbmemused") < out.find("sysstat lines not understood"), True)
    with open(csvfile, newline="") as f:
        rows = list(csv.reader(f))
    want_rows = [
        ["counter", "kind", "listed", "first", "later low", "later high", "last", "change",
         "per day", "status"],
        ["ripple::Alpha", "object", "4/4", "1000", "990", "1040", "1040", "40", "19.6", "flat"],
        ["ripple::Beta", "object", "4/4", "500", "790", "820", "820", "320", "156.7", "growing"],
        ["ripple::Delta", "object", "1/4", "77", "-", "-", "-", "-", "-", "incomplete"],
        ["ripple::Epsilon", "object", "3/4", "-", "7", "9", "7", "-", "-", "incomplete"],
        ["ripple::Eta", "object", "4/4", "95", "100", "100", "100", "5", "2.4", "flat"],
        ["ripple::Gamma", "object", "4/4", "40", "20", "22", "21", "-19", "-9.3", "shrinking"],
        ["ripple::Iota", "object", "4/4", "105", "100", "100", "100", "-5", "-2.4", "flat"],
        ["ripple::Kappa", "object", "4/4", "106", "100", "100", "100", "-6", "-2.9",
         "shrinking"],
        ["ripple::Theta", "object", "4/4", "94", "100", "100", "100", "6", "2.9", "growing"],
        ["ripple::Zeta", "object", "2/4", "15", "16", "16", "16", "1", "0.5", "growing"],
        ["(all counted classes together)", "object", "4/4", "2032", "2210", "2304", "2304",
         "272", "133.2", "growing"],
        ["CachedView::hit", "event", "4/4", "100", "300", "350", "350", "250", "122.4",
         "growing"],
        ["CachedView::hitExpired", "event", "3/4", "-", "0", "1", "1", "-", "-", "incomplete"],
        ["CachedView::miss", "event", "4/4", "7", "9", "9", "9", "2", "1.0", "growing"],
        ["AL_size", "cache size", "4/4", "3", "4", "5", "5", "2", "1.0", "growing"],
        ["treenode_cache_size", "cache size", "4/4", "200", "180", "210", "190", "-10", "-4.9",
         "flat"],
        ["dbKBTotal", "SQLite memory", "4/4", "2600", "2600", "2604", "2604", "4", "2.0",
         "flat"],
        ["node_reads_total", "node store total", "4/4", "900", "1890", "1990", "1990", "1090",
         "533.9", "growing"],
        ["node_writes", "node store total", "4/4", "5000", "9000", "9100", "9100", "4100",
         "2008.2", "growing"],
        ["AL_hit_rate", "gauge", "4/4", "49.5000", "49.6250", "49.7500", "49.6250", "0.1250",
         "0.0612", "flat"],
        ["write_load", "gauge", "4/4", "0", "0", "0", "0", "0", "0", "flat"],
        ["read_threads_total", "setting", "4/4", "4", "4", "4", "4", "0", "0", "flat"],
        ["some_new_thing", "other", "4/4", "12", "12", "12", "12", "0", "0", "flat"],
        ["VmHWM", "process memory (kB)", "3/3", "2500", "2500", "2500", "2500", "0", "0",
         "flat"],
        ["VmRSS", "process memory (kB)", "3/3", "1000", "1010", "1020", "1020", "20", "479.9",
         "flat"],
        ["VmSwap", "process memory (kB)", "3/3", "3000", "2990", "3000", "2990", "-10",
         "-239.9", "flat"],
        ["VmRSS+VmSwap", "process memory (kB)", "3/3", "4000", "4010", "4010", "4010", "10",
         "239.9", "flat"],
    ]
    check("csv row count", len(rows), len(want_rows))
    for i, want in enumerate(want_rows):
        check("csv row %d (%s)" % (i, want[0]), rows[i] if i < len(rows) else None, want)
    # the text table shows the same rows in the same order
    names_in_text = [l.split("  ")[0] for l in lines if l.split("  ")[0] in
                     [w[0] for w in want_rows[1:]]]
    check("text table order", names_in_text, [w[0] for w in want_rows[1:]])
    with open(report) as f:
        rep = f.read()
    order = ["# get_counts comparison", "Threshold for flat: 5 % of the largest value, at least 0.",
             "## Input", "- first source line", "- second source line",
             "| `fixture/series.jsonl` | 2094 |", "| `fixture/old.json` | 571 |",
             "- snapshots compared: 4 (skipped: 3)",
             "- skipped `fixture/series.jsonl:5`: not JSON", "## One process run?",
             "- Container start time given by the input: 2026-01-01T00:00:00Z.",
             "## Counters", "### object: live instances", "### event: tally",
             "### cache size:", "### SQLite memory:", "### node store total:", "### gauge:",
             "### setting:", "### other:", "## Process memory in the snapshots that carry it",
             "3 snapshots over 3601 s.", "## Host memory history (sysstat)",
             "Lines not understood: 4.",
             "| 2026-01-01 | 144 | 1072 | 500 | 700 | 144 | 100 |",
             "| 2026-01-02 | 139 | 9000 | 510 | 690 | 0 | - |",
             "| 2026-01-03 | 144 | 2000 | 592 | 650 | 0 | - |",
             "| 2026-01-04 | 140 | 3000 | 600 | 640 | 144 | 400 |",
             "| 2026-01-05 | 139 | 7000 | 610 | 630 | 0 | - |",
             "- `kbcommit`, first to last full day (2026-01-01 to 2026-01-04, 3 days): 1929 kB, 643 kB per day",
             "- `kbswpused`, first to last full day (2026-01-01 to 2026-01-04, 3 days): 300 kB, 100 kB per day",
             "- `kbmemused`, first to last full day (2026-01-01 to 2026-01-04, 3 days): 100 kB, 33 kB per day",
             "## Hand-written part", "Section text here.", "## Second part", "Last line."]
    pos, in_order = -1, True
    for piece in order:
        check("report has once: %s" % piece[:50], rep.count(piece), 1)
        p = rep.find(piece)
        if p <= pos:
            in_order = False
        pos = max(pos, p)
    check("report pieces in order", in_order, True)
    check("report ends with one newline", rep.endswith("\n\nLast line.\n"), True)
    check("one blank line between sections",
          rep.count("Section text here.\n\n## Second part\n\nLast line.\n"), 1)
    check("report row Beta", rep.count(
        "| `ripple::Beta` | object | 4/4 | 500 | 790 | 820 | 820 | 320 | 156.7 | growing |\n"), 1)
    check("report row memory", rep.count(
        "| `VmRSS+VmSwap` | process memory (kB) | 3/3 | 4000 | 4010 | 4010 | 4010 | 10 | 239.9 "
        "| flat |\n"), 1)
    import hashlib
    for name in ["fixture/series.jsonl", "fixture/old.json"]:
        with open(os.path.join(HERE, name), "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        check("report has hash of %s" % name, rep.count("`%s`" % h), 1)

    # thresholds from the command line
    code, out, err = run(["--flat-pct", "0", "fixture/old.json", "fixture/series.jsonl"])
    check("pct 0 exit", code, 0)
    check("pct 0 object line", out.count("object: growing 4, shrinking 3, flat 1, incomplete 2\n"), 1)
    code, out, err = run(["--flat-abs", "400", "fixture/old.json", "fixture/series.jsonl"])
    check("abs 400 object line", out.count("object: flat 8, incomplete 2\n"), 1)
    check("abs 400 node store line", out.count("node store total: growing 2\n"), 1)
    # only the series: three snapshots, the first is the lowest uptime (file line 3)
    code, out, err = run(["fixture/series.jsonl"])
    check("series alone exit", code, 0)
    check("series alone span", out.count(
        "uptime of first: 345600 s, of last: 349201 s, span: 3601 s = 0.042 days\n"), 1)
    alpha = [l.split() for l in out.splitlines() if l.startswith("ripple::Alpha")]
    check("series alone Alpha row", alpha,
          [["ripple::Alpha", "object", "3/3", "1010", "990", "1040", "1040", "30", "719.8",
            "flat"]])

    # ---- refused input
    def write(name, text):
        p = os.path.join(T, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def answer(uptime, extra=""):
        return '{"result":{"ripple::A":5,"status":"success","uptime":"%s"%s}}' % (uptime, extra)

    def wrapped(taken, uptime):
        return '{"taken_utc":"%s","process_kB":{"VmRSS":1},"response":%s}\n' % (
            taken, answer(uptime))
    one = write("one.json", answer("1 day"))
    two = write("two.json", answer("2 days"))
    same = write("same.json", answer("1 day", ',"ripple::B":6'))
    bad = write("bad.json", "{not json")
    nouptime = write("nouptime.json", '{"result":{"status":"success"}}')
    small = os.path.join(T, "small.md")
    code, out, err = run(["--report", small, one, two])
    with open(small) as f:
        small_text = f.read()
    check("small report: only the kinds present", [l for l in small_text.splitlines()
                                                    if l.startswith("##")],
          ["## Input", "## One process run?", "## Counters",
           "### object: live instances of a counted class (goes up and down)"])
    check("two raw answers exit", code, 0)
    check("two raw answers, same run not checked",
          out.count("carries no time; same run not checked.\n"), 2)
    for name, args, want_code, want_err in [
        ("no files", [], 2, "countsgrowth: no input files\n"),
        ("one snapshot", [one], 2,
         "countsgrowth: need at least 2 readable snapshots, have 1\n"),
        ("one readable of two", [one, bad], 2,
         "countsgrowth: need at least 2 readable snapshots, have 1\n"),
        ("no uptime", [one, nouptime], 2,
         "countsgrowth: need at least 2 readable snapshots, have 1\n"),
        ("missing file", [one, os.path.join(T, "nope.json")], 2, None),
        ("unknown option", ["--nope", one, two], 2, "countsgrowth: unknown option --nope\n"),
        ("option without value", [one, two, "--csv"], 2, "countsgrowth: --csv needs a value\n"),
        ("negative percent", ["--flat-pct", "-1", one, two], 2,
         "countsgrowth: --flat-pct must be a number, 0 or more\n"),
        ("percent not a number", ["--flat-pct", "x", one, two], 2,
         "countsgrowth: --flat-pct must be a number, 0 or more\n"),
        ("negative floor", ["--flat-abs", "-0.5", one, two], 2,
         "countsgrowth: --flat-abs must be a number, 0 or more\n"),
        ("missing sysstat file", ["--sysstat", os.path.join(T, "nope.txt"), one, two], 2, None),
        ("same uptime twice", [one, same], 3, None),
    ]:
        code, out, err = run(args)
        check("refused: %s (exit)" % name, code, want_code)
        check("refused: %s (no table)" % name, out, "")
        if want_err is not None:
            check("refused: %s (message)" % name, err, want_err)
    # start times: 2026-01-01T00:00:00Z + 1 day = 2026-01-02T00:00:00Z
    ok120 = write("ok120.jsonl", wrapped("2026-01-02T00:00:00Z", "1 day")
                  + wrapped("2026-01-03T00:02:00Z", "2 days"))
    off121 = write("off121.jsonl", wrapped("2026-01-02T00:00:00Z", "1 day")
                   + wrapped("2026-01-03T00:02:01Z", "2 days"))
    early121 = write("early121.jsonl", wrapped("2026-01-02T00:02:01Z", "1 day")
                     + wrapped("2026-01-03T00:00:00Z", "2 days"))
    meta_ok = write("meta_ok.jsonl", '{"meta":{"started_at":"2026-01-01T00:02:00Z"}}\n'
                    + wrapped("2026-01-02T00:00:00Z", "1 day")
                    + wrapped("2026-01-03T00:04:00Z", "2 days"))
    meta_off = write("meta_off.jsonl", '{"meta":{"started_at":"2026-01-01T00:02:01Z"}}\n'
                     + wrapped("2026-01-02T00:00:00Z", "1 day")
                     + wrapped("2026-01-03T00:00:00Z", "2 days"))
    meta_a = write("meta_a.jsonl", '{"meta":{"started_at":"2026-01-01T00:00:00Z"}}\n'
                   + wrapped("2026-01-02T00:00:00Z", "1 day"))
    meta_b = write("meta_b.jsonl", '{"meta":{"started_at":"2026-01-01T00:02:01Z"}}\n'
                   + wrapped("2026-01-03T00:00:00Z", "2 days"))
    meta_b_ok = write("meta_b_ok.jsonl", '{"meta":{"started_at":"2026-01-01T00:02:00Z"}}\n'
                      + wrapped("2026-01-03T00:00:00Z", "2 days"))
    meta_bad = write("meta_bad.jsonl", '{"meta":{"started_at":"yesterday"}}\n{"meta":7}\n'
                     + wrapped("2026-01-02T00:00:00Z", "1 day")
                     + wrapped("2026-01-03T00:00:00Z", "2 days"))
    badtime = write("badtime.jsonl", wrapped("2026-01-02 00:00:00", "1 day")
                    + wrapped("2026-01-03T00:00:00Z", "2 days")
                    + wrapped("2026-01-04T00:00:00Z", "3 days"))
    meta_c = write("meta_c.jsonl", '{"meta":{"started_at":"2026-01-01T00:00:00Z"}}\n'
                   + wrapped("2026-01-02T00:01:00Z", "1 day"))
    meta_d = write("meta_d.jsonl", '{"meta":{"started_at":"2026-01-01T00:02:01Z"}}\n'
                   + wrapped("2026-01-03T00:01:00Z", "2 days"))
    blank = write("blank.jsonl", "\n\nnot json here\n" + wrapped("2026-01-02T00:00:00Z", "1 day")
                  + wrapped("2026-01-03T00:00:00Z", "2 days"))
    code, out, err = run([blank])
    check("line numbers count blank lines", out.count("skipped %s:3: not JSON\n" % blank), 1)
    code, out, err = run([ok120])
    check("start range lowest first", out.count(
        "process start between 2026-01-01T00:00:00Z and 2026-01-01T00:02:00Z"), 1)
    for name, args, want_code in [
        ("two metas 121 s apart, snapshots between them", [meta_c, meta_d], 3),
        ("starts 120 s apart", [ok120], 0), ("starts 121 s apart", [off121], 3),
        ("starts 121 s apart, other way", [early121], 3),
        ("meta 120 s from a snapshot", [meta_ok], 0), ("meta 121 s from snapshots", [meta_off], 3),
        ("two metas 121 s apart", [meta_a, meta_b], 3),
        ("two metas 120 s apart", [meta_a, meta_b_ok], 0),
        ("bad meta lines are skipped", [meta_bad], 0),
        ("a wrapper with a bad time is skipped", [badtime], 0),
    ]:
        code, out, err = run(args)
        check("one run? %s" % name, code, want_code)
        check("one run? %s (table or not)" % name, out != "", want_code == 0)
        check("one run? %s (stderr)" % name, err.startswith("countsgrowth: not one process run: "),
              want_code == 3)
    code, out, err = run([meta_bad])
    check("bad meta: skipped lines named", out.count("skipped %s:1: time not understood" % meta_bad),
          1)
    check("bad meta: 2 compared", out.count("snapshots compared: 2 (skipped: 1)\n"), 1)
    code, out, err = run([badtime])
    check("bad time: 2 compared", out.count("snapshots compared: 2 (skipped: 1)\n"), 1)
    # memory rows need two snapshots that carry memory
    code, out, err = run([ok120, one.replace("one.json", "three.json")]
                         if os.path.exists(write("three.json", answer("3 days"))) else [])
    check("memory rows over the two wrapped snapshots only", out.count("VmRSS  "), 1)
    check("memory rows 2/2", [l.split()[4] for l in out.splitlines() if l.startswith("VmRSS ")],
          ["2/2"])
    code, out, err = run([one, two])
    check("no memory rows without memory", out.count("VmRSS"), 0)
finally:
    if T and os.path.isdir(T) and os.path.basename(T).startswith("countsgrowth-selftest."):
        shutil.rmtree(T)

print("%d checks, %d failed" % (checks, failed))
sys.exit(1 if failed else 0)
