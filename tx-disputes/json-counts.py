#!/usr/bin/env python3
"""json-counts.py - print the figures of result.json that second-opinion.awk also counts.

    python3 json-counts.py sample-run/result.json

Same names, same order as the awk script, so the two outputs can be compared with diff.
"""
import json
import sys

with open(sys.argv[1]) as fh:
    r = json.load(fh)
t, c, d = r["totals"], r["counters"], r["durations"]
rows = [
    ("rounds_started", t["rounds_started"]),
    ("rounds_complete", t["rounds_complete"]),
    ("rounds_incomplete", t["rounds_incomplete"]),
    ("disputed_rounds", t["disputed_rounds"]),
    ("disputed_tx_rows", t["disputed_tx_rows"]),
    ("distinct_tx", t["distinct_tx"]),
    ("first_vote_no", t["first_vote_no"]),
    ("first_vote_yes", t["first_vote_yes"]),
    ("nochange_no_lines", c["nochange_no"]),
    ("nochange_yes_lines", c["nochange_yes"]),
    ("position_change_lines", c["position_changes"]),
    ("rounds_with_position_change", t["rounds_with_position_change"]),
    ("disputed_rounds_with_position_change", t["disputed_rounds_with_position_change"]),
    ("not_ct_lines", c["not_ct_lines"]),
    ("rounds_not_ct", t["rounds_not_ct"]),
    ("old_ledger_lines", c["old_ledger_lines"]),
    ("rounds_built_old", t["rounds_built_old"]),
    ("rounds_with_two_or_more_passes",
     sum(v["rounds"] for k, v in r["passes"].items() if int(k) >= 2)),
    ("slow_rounds_disputed", d["disputed"]["slow"]),
    ("slow_rounds_undisputed", d["undisputed"]["slow"]),
]
for name, value in rows:
    print("%s %d" % (name, value))
