#!/usr/bin/env python3
"""Builds the self-test inputs: fixtures/cases/NAME.jsonl (complete input files) and
fixtures/cases.json (what each must produce). It does not import ledgerhdr.py: the
hash, the resolution step and the time strings are written a second time here, so
the checker is compared with an independent implementation. The real cases are cut
from fixtures/real_40.jsonl (40 neighbouring validated headers of the Post Fiat
testnet, public ledger data) with one field changed.
Usage: make_cases.py          rebuild everything (the result is deterministic)"""
import hashlib
import json
import os
import struct
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fixtures", "cases")
BINS = [10, 20, 30, 60, 90, 120]
ZERO = "0" * 64
PER_HEADER = ["hash", "close_time", "resolution_value", "close_flags", "display", "validated"]
NEIGHBOUR = ["parent_hash", "parent_close_time", "resolution_step", "total_coins", "continuity"]
CASES = []
ORDER = []  # class of every ledger of the chain built last, in order


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest().upper()


def header_hash(h):
    blob = b"LWR\x00" + struct.pack(">IQ", int(h["ledger_index"]), int(h["total_coins"]))
    blob += bytes.fromhex(h["parent_hash"] + h["transaction_hash"] + h["account_hash"])
    blob += struct.pack(">IIBB", h["parent_close_time"], h["close_time"],
                        h["close_time_resolution"], h["close_flags"])
    return hashlib.sha512(blob).hexdigest()[:64].upper()


def strings(close_time):
    t = time.gmtime(close_time + 946684800)
    mon = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[t.tm_mon - 1]
    return (time.strftime("%Y-", t) + mon + time.strftime("-%d %H:%M:%S.000000000 UTC", t),
            time.strftime("%Y-%m-%dT%H:%M:%SZ", t))


def step(prev_res, prev_disagreed, seq):
    i = BINS.index(prev_res)
    if prev_disagreed:
        return BINS[min(i + 1, 5)]
    if seq % 8 == 0:
        return BINS[max(i - 1, 0)]
    return prev_res


def chain(n=24, seq0=1001, res0=10, t0=800000010, coins=10 ** 17, tweaks=None):
    """A chain of headers with correct hashes. Ledgers close 3 s apart on a clock that
    starts on the grid. tweaks: {ledger number: {...}} changes one ledger before it is
    hashed, and the ledgers after it follow from the changed one.
    Returns (headers, classes by construction)."""
    tweaks = tweaks or {}
    del ORDER[:]
    order = ORDER
    out, classes = [], {"on_grid": 0, "parent_plus_1": 0, "no_agreement": 0, "zero": 0, "rule_broken": 0}
    clock, pct, parent, prev = t0, t0 - 1, sha("before the first ledger"), None
    for seq in range(seq0, seq0 + n):
        tw = tweaks.get(seq, {})
        if "res" in tw:
            res = tw["res"]
        elif prev is None:
            res = res0
        else:
            res = step(prev["close_time_resolution"], prev["close_flags"] & 1, seq)
        flags = tw.get("flags", 0)
        my_pct = tw["pct"](pct) if "pct" in tw else pct
        rounded = (clock + res // 2) // res * res
        if flags & 1:
            ct, cls = my_pct + 1, "no_agreement"
        elif rounded > my_pct:
            ct, cls = rounded, "on_grid"
        else:
            ct, cls = my_pct + 1, "parent_plus_1"
        if "ct" in tw:
            ct, cls = tw["ct"](my_pct), tw["cls"]
        classes[cls] += 1
        order.append(cls)
        burn = tw.get("burn", 0)
        coins -= burn
        h = {"ledger_index": seq, "total_coins": coins, "parent_hash": tw.get("parent_hash", parent),
             "transaction_hash": sha("transactions %d" % seq) if burn > 0 else ZERO,
             "account_hash": sha("state %d" % seq), "parent_close_time": my_pct, "close_time": ct,
             "close_time_resolution": res, "close_flags": flags}
        h["ledger_hash"] = header_hash(h)
        out.append(h)
        prev, parent, pct, clock = h, h["ledger_hash"], ct, clock + 3
    return out, classes


def reply(h, validated=True):
    """A header as the node prints it (API version 1)."""
    led = dict(h)
    led["ledger_index"] = str(h["ledger_index"])
    led["total_coins"] = str(h["total_coins"])
    led["closed"] = True
    if h["close_time"] != 0:
        led["close_time_human"], led["close_time_iso"] = strings(h["close_time"])
        if h["close_flags"] & 1:
            led["close_time_estimated"] = True
    return {"result": {"ledger": led, "ledger_hash": h["ledger_hash"], "ledger_index": h["ledger_index"],
                       "status": "success", "validated": validated}}


def not_found(seq):
    return {"result": {"error": "lgrNotFound", "error_code": 21, "error_message": "ledgerNotFound",
                       "request": {"command": "ledger", "ledger_index": seq}, "status": "error"}}


def counts(n, errors=0, **over):
    c = {r: [n, 0, 0, 0] for r in PER_HEADER}
    c.update({r: [n - 1, 0, 0, 0] for r in NEIGHBOUR})
    c["availability"] = [n + errors, 0, errors, 0]
    c.update({k: list(v) for k, v in over.items()})
    return c


def add(name, why, lines, exit_code, n=None, grades=None, failures=None, figures=None,
        stderr=None, errors=0, raw_text=None, **over):
    path = os.path.join(OUT, name + ".jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        if raw_text is not None:
            fh.write(raw_text)
        else:
            for line in lines:
                fh.write((line if isinstance(line, str) else json.dumps(line, sort_keys=True)) + "\n")
    case = {"name": name, "file": "fixtures/cases/%s.jsonl" % name, "why": why, "exit": exit_code}
    if exit_code == 3:
        case["stderr"] = stderr
    else:
        case["overall"] = ["OK", "WARN", "FAIL"][exit_code]
        case["grades"] = grades or {}
        case["counts"] = counts(n, errors, **over)
        case["failures"] = failures or []
        case["figures"] = figures or {}
    CASES.append(case)


def replies(headers):
    return [reply(h) for h in headers]


def synthetic():
    hs, cl = chain()
    add("syn_ok", "24 made-up ledgers that follow every rule; the first is both on the grid and parent + 1 s and must count as on the grid",
        replies(hs), 0, 24, figures={"classes": cl, "resolutions": {"10": 24}, "headers": 24, "first": 1001, "last": 1024,
                                     "empty_ledgers": 24, "drops_burned": 0, "unavailable": 0,
                                     "close_time_span_s": hs[-1]["close_time"] - hs[0]["close_time"],
                                     "longest_parent_plus_1_run": 3, "mean_s_per_ledger": 3.087})
    assert ORDER[:6] == ["on_grid", "parent_plus_1", "on_grid", "parent_plus_1", "parent_plus_1", "on_grid"], ORDER
    assert hs[-1]["close_time"] - hs[0]["close_time"] == 71
    assert cl == {"on_grid": 8, "parent_plus_1": 16, "no_agreement": 0, "zero": 0, "rule_broken": 0}, cl

    hs, cl = chain(res0=30)
    add("syn_resolution_walk", "starts at 30 s and moves one step finer at ledgers 1008 and 1016, then stays at 10 s at 1024",
        replies(hs), 0, 24, figures={"resolutions": {"30": 7, "20": 8, "10": 9}, "classes": cl})

    hs, cl = chain(tweaks={1004: {"flags": 1}})
    add("syn_no_agreement", "ledger 1004 has no agreed close time: parent + 1 s, flag 1, estimated; 1005 to 1007 use 20 s, 1008 is back at 10 s",
        replies(hs), 0, 24, figures={"resolutions": {"10": 21, "20": 3}, "classes": cl})
    assert cl["no_agreement"] == 1

    hs, cl = chain(tweaks={1004: {"flags": 1}, 1005: {"flags": 1}})
    add("syn_no_agreement_twice", "two ledgers in a row without agreement: 20 s at 1005, 30 s at 1006, finer again at 1008 and 1016",
        replies(hs), 0, 24, figures={"resolutions": {"10": 13, "20": 9, "30": 2}, "classes": cl})

    hs, cl = chain(tweaks={1007: {"flags": 1}})
    add("syn_no_agreement_before_8", "ledger 1007 has no agreement, so 1008 (a multiple of 8) goes coarser, not finer",
        replies(hs), 0, 24, figures={"resolutions": {"10": 16, "20": 8}, "classes": cl})

    hs, cl = chain(res0=120, tweaks={1002: {"flags": 1}})
    add("syn_top_of_list", "at 120 s a ledger without agreement cannot go coarser: 1003 stays at 120 s; finer at 1008, 1016, 1024",
        replies(hs), 0, 24, figures={"resolutions": {"120": 7, "90": 8, "60": 8, "30": 1}, "classes": cl})

    hs, cl = chain(res0=90, tweaks={1002: {"flags": 1}})
    add("syn_coarser_to_top", "from 90 s a ledger without agreement moves the next one to 120 s, the last value in the list",
        replies(hs), 0, 24, figures={"resolutions": {"90": 10, "120": 5, "60": 8, "30": 1}, "classes": cl})

    hs, cl = chain(res0=120, tweaks={1007: {"flags": 1}})
    add("syn_top_no_agreement_before_8", "at 120 s, ledger 1007 has no agreement: 1008 cannot go coarser and must not go finer either",
        replies(hs), 0, 24, figures={"resolutions": {"120": 15, "90": 8, "60": 1}, "classes": cl})

    hs, _ = chain(res0=20, tweaks={1008: {"res": 20}})
    add("syn_step_missed_finer", "ledger 1008 keeps 20 s although the rule gives 10 s",
        replies(hs), 2, 24, {"resolution_step": "FAIL"}, [[1008, "resolution_step"]], resolution_step=[23, 1, 0, 0])

    hs, _ = chain(res0=20, tweaks={1005: {"res": 10}})
    add("syn_step_early_finer", "ledger 1005 goes finer although 1005 is not a multiple of 8",
        replies(hs), 2, 24, {"resolution_step": "FAIL"}, [[1005, "resolution_step"]], resolution_step=[23, 1, 0, 0])

    hs, _ = chain(tweaks={1004: {"flags": 1}, 1005: {"res": 10}})
    add("syn_step_no_coarser", "ledger 1004 has no agreement but 1005 stays at 10 s",
        replies(hs), 2, 24, {"resolution_step": "FAIL"}, [[1005, "resolution_step"]], resolution_step=[23, 1, 0, 0])

    hs, _ = chain(res0=30, tweaks={1008: {"res": 10}})
    add("syn_step_skips_one", "ledger 1008 jumps from 30 s to 10 s, two steps at once",
        replies(hs), 2, 24, {"resolution_step": "FAIL"}, [[1008, "resolution_step"]], resolution_step=[23, 1, 0, 0])

    hs, _ = chain(tweaks={1005: {"res": 20}})
    add("syn_step_coarser_no_cause", "ledger 1005 goes coarser although 1004 agreed on its close time",
        replies(hs), 2, 24, {"resolution_step": "FAIL"}, [[1005, "resolution_step"]], resolution_step=[23, 1, 0, 0])

    hs, _ = chain(tweaks={1005: {"res": 15}, 1006: {"res": 10}})
    add("syn_resolution_not_allowed", "ledger 1005 has resolution 15 s, which is not in the list; the step into 1006 cannot be checked",
        replies(hs), 2, 24, {"resolution_value": "FAIL", "resolution_step": "FAIL"},
        [[1005, "resolution_value"], [1005, "resolution_step"]],
        resolution_value=[24, 1, 0, 0], resolution_step=[22, 1, 0, 1])

    hs, cl = chain(tweaks={1005: {"ct": lambda p: p + 3 if (p + 3) % 10 else p + 4, "cls": "rule_broken"}})
    add("syn_close_off_grid", "ledger 1005 closes 3 s after its parent on a time that is not a multiple of 10",
        replies(hs), 2, 24, {"close_time": "FAIL"}, [[1005, "close_time"]], figures={"classes": cl}, close_time=[24, 1, 0, 0])

    hs, cl = chain(tweaks={1005: {"ct": lambda p: p // 10 * 10, "cls": "rule_broken"}})
    add("syn_close_grid_not_later", "ledger 1005 is on the grid but not later than its parent",
        replies(hs), 2, 24, {"close_time": "FAIL"}, [[1005, "close_time"]], figures={"classes": cl}, close_time=[24, 1, 0, 0])

    hs, cl = chain(tweaks={1004: {"flags": 1, "ct": lambda p: p + 2, "cls": "rule_broken"}})
    add("syn_no_agreement_wrong_time", "ledger 1004 has flag 1 but closes 2 s after its parent",
        replies(hs), 2, 24, {"close_time": "FAIL"}, [[1004, "close_time"]], figures={"classes": cl}, close_time=[24, 1, 0, 0])

    hs, cl = chain(tweaks={1004: {"flags": 1, "ct": lambda p: (p + 10) // 10 * 10 + 10, "cls": "rule_broken"}})
    add("syn_no_agreement_on_grid", "ledger 1004 has flag 1 and a close time on the grid: without agreement only parent + 1 s is allowed",
        replies(hs), 2, 24, {"close_time": "FAIL"}, [[1004, "close_time"]], figures={"classes": cl}, close_time=[24, 1, 0, 0])

    hs, cl = chain(tweaks={1005: {"ct": lambda p: 0, "cls": "zero"}})
    add("syn_close_zero", "ledger 1005 has close time 0: reported as WARN, and it has no display fields to check",
        replies(hs), 1, 24, {"close_time": "WARN", "display": "PART"}, [], figures={"classes": cl},
        close_time=[24, 0, 1, 0], display=[23, 0, 0, 1])

    hs, _ = chain(tweaks={1010: {"burn": -1}})
    add("syn_coins_rise", "total_coins is one drop higher in ledger 1010 than in 1009 (hash correct)",
        replies(hs), 2, 24, {"total_coins": "FAIL"}, [[1010, "total_coins"]], total_coins=[23, 1, 0, 0])

    hs, _ = chain(tweaks={1003: {"burn": 12}, 1010: {"burn": 30}})
    add("syn_coins_fall", "fees of 12 and 30 drops are burned in two ledgers that hold transactions",
        replies(hs), 0, 24, figures={"drops_burned": 42, "ledgers_where_coins_fell": 2,
                                     "ledgers_with_transactions": 2, "empty_ledgers": 22})

    hs, _ = chain(tweaks={1010: {"parent_hash": "AB" * 32}})
    add("syn_bad_parent_hash", "ledger 1010 names a parent hash that is not ledger 1009 (its own hash is correct)",
        replies(hs), 2, 24, {"parent_hash": "FAIL"}, [[1010, "parent_hash"]], parent_hash=[23, 1, 0, 0])

    hs, _ = chain(tweaks={1010: {"pct": lambda p: p - 1}})
    add("syn_bad_parent_close_time", "ledger 1010 carries a parent close time one second before the close time of 1009",
        replies(hs), 2, 24, {"parent_close_time": "FAIL"}, [[1010, "parent_close_time"]], parent_close_time=[23, 1, 0, 0])

    hs, _ = chain()
    add("syn_gap", "ledger 1010 is left out of the file: the neighbour rules across the gap are not checked and no mean is given",
        replies(hs[:9] + hs[10:]), 1, 23,
        {"continuity": "WARN", "parent_hash": "PART", "parent_close_time": "PART", "resolution_step": "PART", "total_coins": "PART"},
        [[1011, "continuity"]], figures={"mean_s_per_ledger": None, "headers": 23},
        continuity=[22, 0, 1, 0], parent_hash=[21, 0, 0, 1], parent_close_time=[21, 0, 0, 1],
        resolution_step=[21, 0, 0, 1], total_coins=[21, 0, 0, 1])

    add("syn_unavailable", "three lgrNotFound replies before the first header and one error without a ledger number",
        ["# range 998 1024", ""] + [not_found(s) for s in (998, 999, 1000)] + [{"error": "noNetwork"}] + replies(hs),
        1, 24, {"availability": "WARN"}, [], errors=4,
        figures={"unavailable": 4, "unavailable_by_error": {"lgrNotFound": 3, "noNetwork": 1}, "unavailable_ledgers": "998-1000"})

    hs, cl = chain(tweaks={1005: {"flags": 2}})
    add("syn_flag_unknown_bit", "ledger 1005 has close_flags 2: an unknown bit is WARN, and the close time still counts as agreed",
        replies(hs), 1, 24, {"close_flags": "WARN"}, [[1005, "close_flags"]],
        figures={"classes": cl, "resolutions": {"10": 24}}, close_flags=[24, 0, 1, 0])

    hs, cl = chain(tweaks={1004: {"flags": 3}})
    add("syn_flag_3", "ledger 1004 has close_flags 3: no agreement (bit 1) plus an unknown bit",
        replies(hs), 1, 24, {"close_flags": "WARN"}, [[1004, "close_flags"]],
        figures={"classes": cl, "resolutions": {"10": 21, "20": 3}}, close_flags=[24, 0, 1, 0])

    hs, _ = chain()
    rs = replies(hs)
    rs[4]["result"]["ledger"]["close_time_iso"] = strings(hs[4]["close_time"] + 1)[1]
    add("syn_display_iso_wrong", "close_time_iso of ledger 1005 is one second late",
        rs, 2, 24, {"display": "FAIL"}, [[1005, "display"]], display=[24, 1, 0, 0])
    rs = replies(hs)
    rs[4]["result"]["ledger"]["close_time_human"] = strings(hs[4]["close_time"] + 86400)[0]
    add("syn_display_human_wrong", "close_time_human of ledger 1005 is one day late",
        rs, 2, 24, {"display": "FAIL"}, [[1005, "display"]], display=[24, 1, 0, 0])
    rs = replies(hs)
    rs[4]["result"]["ledger"]["close_time_estimated"] = True
    add("syn_display_estimated_extra", "ledger 1005 is marked estimated although its close time was agreed",
        rs, 2, 24, {"display": "FAIL"}, [[1005, "display"]], display=[24, 1, 0, 0])
    hs2, _ = chain(tweaks={1004: {"flags": 1}})
    rs = replies(hs2)
    del rs[3]["result"]["ledger"]["close_time_estimated"]
    add("syn_display_estimated_missing", "ledger 1004 has no agreement but is not marked estimated",
        rs, 2, 24, {"display": "FAIL"}, [[1004, "display"]], display=[24, 1, 0, 0])

    rs = replies(hs)
    for key in ("close_time_human", "close_time_iso"):
        del rs[4]["result"]["ledger"][key]
    add("syn_display_partly_missing", "ledger 1005 came without display fields: one header NOT CHECKED is the only finding, and the exit code is 1",
        rs, 1, 24, {"display": "PART"}, [], display=[23, 0, 0, 1])

    add("syn_bare_headers", "headers with only the hashed fields and numbers as numbers: display and validated have nothing to check",
        hs, 1, 24, {"display": "SKIP", "validated": "SKIP"}, [], display=[0, 0, 0, 24], validated=[0, 0, 0, 24])

    rs = replies(hs)
    rs[-1]["result"]["validated"] = False
    add("syn_not_validated", "the newest ledger was not yet validated when it was read",
        rs, 1, 24, {"validated": "WARN"}, [[1024, "validated"]], validated=[24, 0, 1, 0])

    add("syn_single", "one header: the neighbour rules have nothing to check",
        replies(hs[:1]), 1, 1, {r: "SKIP" for r in NEIGHBOUR}, [], figures={"mean_s_per_ledger": None})

    hs, cl = chain(n=2, seq0=2 ** 32 - 2, t0=4294967290, coins=2 ** 64 - 1)
    add("syn_upper_bounds", "largest ledger number, largest coin count and a close time near the top of 32 bits",
        replies(hs), 0, 2, figures={"first": 4294967294, "last": 4294967295, "classes": cl})


def real():
    with open(os.path.join(HERE, "fixtures", "real_40.jsonl"), encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh if x.strip() and not x.startswith("#")]
    hs = [dict(r["result"]["ledger"]) for r in lines]
    seqs = [int(h["ledger_index"]) for h in hs]
    cl = {"on_grid": 0, "parent_plus_1": 0, "no_agreement": 0, "zero": 0, "rule_broken": 0}
    for h in hs:
        assert header_hash(h) == h["ledger_hash"]
        on = h["close_time"] % 10 == 0 and h["close_time"] > h["parent_close_time"]
        cl["on_grid" if on else "parent_plus_1"] += 1
    busy = sum(1 for h in hs if h["transaction_hash"] != ZERO)
    burned = int(hs[0]["total_coins"]) - int(hs[-1]["total_coins"])
    add("real_40_ok", "40 neighbouring validated headers as the node returned them, with a comment line and an empty line",
        ["# 40 headers from a Post Fiat testnet validator", ""] + lines, 0, 40,
        figures={"classes": cl, "resolutions": {"10": 40}, "first": seqs[0], "last": seqs[-1],
                 "ledgers_with_transactions": busy, "empty_ledgers": 40 - busy, "drops_burned": burned,
                 "close_time_span_s": hs[-1]["close_time"] - hs[0]["close_time"],
                 "mean_s_per_ledger": round((hs[-1]["close_time"] - hs[0]["close_time"]) / 39, 3)})

    def pick(cond):
        for i in range(5, 35):
            if cond(i):
                return i
        raise SystemExit("no ledger in real_40.jsonl fits a tamper case")

    def tampered(i, field, value, outer=False):
        out = json.loads(json.dumps(lines))
        out[i]["result"]["ledger"][field] = value
        return out

    def grid(i):
        return hs[i]["close_time"] % 10 == 0

    def flip(hexstr):
        return ("1" if hexstr[0] != "1" else "2") + hexstr[1:]

    i = pick(lambda i: hs[i]["total_coins"] == hs[i - 1]["total_coins"] == hs[i + 1]["total_coins"])
    add("real_tamper_total_coins", "total_coins of ledger %d lowered by one drop: the hash no longer fits and the next ledger seems to gain a drop" % seqs[i],
        tampered(i, "total_coins", str(int(hs[i]["total_coins"]) - 1)), 2, 40, {"hash": "FAIL", "total_coins": "FAIL"},
        [[seqs[i], "hash"], [seqs[i + 1], "total_coins"]], hash=[40, 1, 0, 0], total_coins=[39, 1, 0, 0])
    i = pick(lambda i: True)
    add("real_tamper_parent_hash", "first digit of parent_hash of ledger %d changed" % seqs[i],
        tampered(i, "parent_hash", flip(hs[i]["parent_hash"])), 2, 40, {"hash": "FAIL", "parent_hash": "FAIL"},
        [[seqs[i], "hash"], [seqs[i], "parent_hash"]], hash=[40, 1, 0, 0], parent_hash=[39, 1, 0, 0])
    add("real_tamper_transaction_hash", "first digit of transaction_hash of ledger %d changed" % seqs[i],
        tampered(i, "transaction_hash", flip(hs[i]["transaction_hash"])), 2, 40, {"hash": "FAIL"},
        [[seqs[i], "hash"]], hash=[40, 1, 0, 0])
    add("real_tamper_account_hash", "first digit of account_hash of ledger %d changed" % seqs[i],
        tampered(i, "account_hash", flip(hs[i]["account_hash"])), 2, 40, {"hash": "FAIL"},
        [[seqs[i], "hash"]], hash=[40, 1, 0, 0])
    add("real_tamper_ledger_hash", "first digit of ledger_hash of ledger %d changed: its own hash check and the next ledger's link fail" % seqs[i],
        tampered(i, "ledger_hash", flip(hs[i]["ledger_hash"])), 2, 40, {"hash": "FAIL", "parent_hash": "FAIL"},
        [[seqs[i], "hash"], [seqs[i + 1], "parent_hash"]], hash=[40, 1, 0, 0], parent_hash=[39, 1, 0, 0])
    i = pick(grid)
    add("real_tamper_parent_close_time", "parent_close_time of ledger %d (which is on the grid) lowered by one second" % seqs[i],
        tampered(i, "parent_close_time", hs[i]["parent_close_time"] - 1), 2, 40, {"hash": "FAIL", "parent_close_time": "FAIL"},
        [[seqs[i], "hash"], [seqs[i], "parent_close_time"]], hash=[40, 1, 0, 0], parent_close_time=[39, 1, 0, 0])
    add("real_tamper_close_time", "close_time of ledger %d raised by one second: hash, close-time rule, display strings and the next ledger's copy all disagree" % seqs[i],
        tampered(i, "close_time", hs[i]["close_time"] + 1), 2, 40,
        {"hash": "FAIL", "close_time": "FAIL", "display": "FAIL", "parent_close_time": "FAIL"},
        [[seqs[i], "hash"], [seqs[i], "close_time"], [seqs[i], "display"], [seqs[i + 1], "parent_close_time"]],
        hash=[40, 1, 0, 0], close_time=[40, 1, 0, 0], display=[40, 1, 0, 0], parent_close_time=[39, 1, 0, 0])
    i = pick(lambda i: hs[i]["close_time"] % 20 == 0 and hs[i]["close_time"] > hs[i]["parent_close_time"] and (seqs[i] + 1) % 8 != 0)
    add("real_tamper_resolution", "close_time_resolution of ledger %d changed from 10 to 20: the hash and the steps into and out of it fail" % seqs[i],
        tampered(i, "close_time_resolution", 20), 2, 40, {"hash": "FAIL", "resolution_step": "FAIL"},
        [[seqs[i], "hash"], [seqs[i], "resolution_step"], [seqs[i + 1], "resolution_step"]],
        hash=[40, 1, 0, 0], resolution_step=[39, 2, 0, 0])
    i = pick(lambda i: not grid(i) and (seqs[i] + 1) % 8 != 0)
    add("real_tamper_close_flags", "close_flags of ledger %d (parent + 1 s) changed from 0 to 1: the hash fails, it is not marked estimated, and the next ledger did not go coarser" % seqs[i],
        tampered(i, "close_flags", 1), 2, 40, {"hash": "FAIL", "display": "FAIL", "resolution_step": "FAIL"},
        [[seqs[i], "hash"], [seqs[i], "display"], [seqs[i + 1], "resolution_step"]],
        hash=[40, 1, 0, 0], display=[40, 1, 0, 0], resolution_step=[39, 1, 0, 0])
    out = json.loads(json.dumps(lines))
    out[-1]["result"]["ledger"]["ledger_index"] = str(seqs[-1] + 1)
    add("real_tamper_ledger_index", "number of the last ledger raised by one: the hash fails and there seems to be a gap",
        out, 2, 40, {"hash": "FAIL", "continuity": "WARN", "parent_hash": "PART", "parent_close_time": "PART",
                     "resolution_step": "PART", "total_coins": "PART"},
        [[seqs[-1] + 1, "hash"], [seqs[-1] + 1, "continuity"]], hash=[40, 1, 0, 0], continuity=[39, 0, 1, 0],
        parent_hash=[38, 0, 0, 1], parent_close_time=[38, 0, 0, 1], resolution_step=[38, 0, 0, 1], total_coins=[38, 0, 0, 1])


def unreadable():
    hs, _ = chain(n=3)
    good = [json.dumps(h, sort_keys=True) for h in hs]

    def bad(name, why, lines, stderr, raw_text=None):
        add(name, why, lines, 3, stderr=stderr, raw_text=raw_text)

    def changed(i, **kw):
        h = dict(hs[i])
        for k, v in kw.items():
            if v is None:
                del h[k]
            else:
                h[k] = v
        return good[:i] + [json.dumps(h, sort_keys=True)] + good[i + 1:]

    bad("bad_empty_file", "an empty file", [], "no ledger header in the input", raw_text="")
    bad("bad_only_comments", "only a comment and an empty line", ["# nothing here", ""], "no ledger header in the input")
    bad("bad_only_errors", "only error replies", [not_found(5), not_found(6)], "no ledger header in the input")
    bad("bad_json", "a line that is not JSON", good[:1] + ["{not json"], "line 2: not valid JSON")
    bad("bad_array", "a line that is a JSON list", ["[1, 2]"], "line 1: not a JSON object")
    bad("bad_missing_field", "account_hash is missing", changed(1, account_hash=None), "line 2: field account_hash is missing")
    bad("bad_missing_number", "close_flags is missing", changed(1, close_flags=None), "line 2: field close_flags is missing")
    bad("bad_lowercase_hash", "a hash in lower case", changed(0, parent_hash=hs[0]["parent_hash"].lower()), "line 1: parent_hash is not 64 upper-case hex digits")
    bad("bad_short_hash", "a hash with 63 digits", changed(0, account_hash=hs[0]["account_hash"][:63]), "line 1: account_hash is not 64 upper-case hex digits")
    bad("bad_long_hash", "a hash with 65 digits", changed(0, account_hash=hs[0]["account_hash"] + "0"), "line 1: account_hash is not 64 upper-case hex digits")
    bad("bad_negative_time", "a negative close time", changed(0, close_time=-1), "line 1: close_time -1 is outside 0..4294967295")
    bad("bad_time_too_large", "a close time that does not fit in 32 bits", changed(0, close_time=2 ** 32), "line 1: close_time 4294967296 is outside 0..4294967295")
    bad("bad_bool_flags", "close_flags given as true", changed(0, close_flags=True), "line 1: close_flags is not a number")
    bad("bad_float_coins", "total_coins with a fraction", changed(0, total_coins=1.5), "line 1: total_coins is not a whole number")
    bad("bad_coins_too_large", "total_coins that does not fit in 64 bits", changed(0, total_coins=str(2 ** 64)), "line 1: total_coins 18446744073709551616 is outside 0..18446744073709551615")
    bad("bad_resolution_too_large", "a resolution that does not fit in one byte", changed(0, close_time_resolution=256), "line 1: close_time_resolution 256 is outside 0..255")
    bad("bad_ledger_zero", "ledger number 0", changed(0, ledger_index=0), "line 1: ledger_index 0 is outside 1..4294967295")
    bad("bad_duplicate", "the same ledger twice", good[:2] + good[1:], "line 3: ledger_index 1002 does not come after 1002")
    bad("bad_descending", "ledgers in falling order", [good[1], good[0]], "line 2: ledger_index 1001 does not come after 1002")
    bad("bad_no_ledger", "a success reply without a ledger object", [{"result": {"status": "success"}}], "line 1: reply has no ledger object")
    bad("bad_result_type", "a reply whose result is text", [{"result": "oops"}], "line 1: result is not an object")


def main():
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):
        os.remove(os.path.join(OUT, name))
    synthetic()
    real()
    unreadable()
    with open(os.path.join(HERE, "fixtures", "cases.json"), "w", encoding="utf-8") as fh:
        json.dump(CASES, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("wrote %d cases" % len(CASES))


if __name__ == "__main__":
    main()
