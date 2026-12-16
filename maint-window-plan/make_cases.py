#!/usr/bin/env python3
"""Write fixtures/cases.json. Every case lists the expected status of all 13 checks.

The base snapshot uses round numbers so each expectation can be checked by hand:
two samples 120 s and 40 ledgers apart (3.0 s per ledger), validated seq 1,000,000
(next flag ledger 1,000,192 = 576 s after sample 2), now = sample 2 + 10 s,
outage 300 s + resync 120 s = 420 s away = 140 missed validations.
"""
import json, os

T2 = 1800000120.0                                  # 2027-01-15 08:02:00 UTC
BASE = {
    "server_info_1.json": {"fetched_at": T2 - 120, "info": {"validated_ledger": {"seq": 999960, "age": 2}}},
    "server_info_2.json": {"fetched_at": T2, "info": {
        "build_version": "1.0.9", "server_state": "proposing", "peers": 21, "validation_quorum": 17,
        "amendment_blocked": False, "last_close": {"proposers": 24, "converge_time_s": 2},
        "validated_ledger": {"seq": 1000000, "age": 2}}},
    "vhs.json": {"fetched_at": T2 - 100, "record": {
        "agreement_24h": {"missed": 0, "total": 28000, "score": "1.00000"},
        "agreement_30day": {"missed": 860, "total": 850000, "score": "0.99899"},
        "current_index": 999998, "unl": "rpc"}},
    "rounds.json": {"fetched_at": T2 - 100, "rounds": [
        {"round_number": 12, "status": "COMPLETE", "input_frozen_at": "2027-01-12T16:00:00+00:00"},
        {"round_number": 11, "status": "COMPLETE", "input_frozen_at": "2027-01-05T16:00:00+00:00"},
        {"round_number": 10, "status": "COMPLETE", "input_frozen_at": "2026-12-29T16:00:00+00:00"}]},
    "reboot.json": {"checked": True, "pending": True, "pkgs": ["linux-image-example"]},
    "meta.json": {"tool_version": "fixture", "collected_at": T2 + 1, "sample_seconds": 120},
}
PARAMS = {"now": T2 + 10, "start_in": 0, "outage_seconds": 300, "resync_seconds": 120, "max_ledger_age": 10,
          "min_peers": 10, "min_sample_ledgers": 5, "min_interval": 2.0, "max_interval": 6.0, "min_24h": 0.99,
          "min_30d": 0.995, "min_margin": 3, "nogo_margin": 1, "flag_guard": 60, "round_guard_hours": 24,
          "max_snapshot_age": 900, "max_vhs_lag": 40, "clock_slack": 5}
IDS = ["C%02d" % i for i in range(1, 14)]
RANK = ["GO", "WAIT", "UNKNOWN", "NO-GO"]
EXIT = {"GO": 0, "WAIT": 1, "NO-GO": 2, "UNKNOWN": 3}
S2, S1, V, R = "server_info_2.json", "server_info_1.json", "vhs.json", "rounds.json"
DEL = "__DELETE__"
NO_INTERVAL = {"C05": "UNKNOWN", "C06": "UNKNOWN", "C07": "UNKNOWN", "C08": "UNKNOWN", "C10": "UNKNOWN"}


def case(name, kind, why, patch=(), non_go=None, parameters=None, values=None):
    expect = {i: "GO" for i in IDS}
    expect.update(non_go or {})
    overall = max(expect.values(), key=RANK.index)
    c = {"name": name, "kind": kind, "why": why, "patch": [list(p) for p in patch], "expect": expect,
         "overall": overall, "exit_code": EXIT[overall]}
    if parameters:
        c["parameters"] = parameters
    if values:
        c["values"] = values
    return c


def rounds(last, prev, status="COMPLETE"):
    return [R, ["rounds"], [{"round_number": 12, "status": status, "input_frozen_at": last},
                            {"round_number": 11, "status": "COMPLETE", "input_frozen_at": prev}]]


CASES = [
    case("healthy_baseline", "positive", "all inputs good", values={
        "interval_s": 3.0, "expected_missed": 140, "quorum_margin": 7, "next_flag_ledger": 1000192,
        "flag_seconds_after_start": 566.0, "hours_to_next_round": 103.96}),
    case("long_sample_vhs_vs_sample_1", "positive", "200 ledgers between samples; VHS is 10 ledgers from sample 1 (210 from sample 2)",
         [[S1, ["fetched_at"], T2 - 600], [S1, ["info", "validated_ledger", "seq"], 999800], [V, ["record", "current_index"], 999790]],
         values={"interval_s": 3.0, "vhs_lag_ledgers": 10}),
    case("no_reboot_pending", "positive", "reboot flag absent is a known state", [["reboot.json", ["pending"], False]]),
    # --- named negative controls -------------------------------------------------
    case("neg_thin_quorum", "negative", "18 other proposers - quorum 17 = 1 spare (< 3)",
         [[S2, ["info", "last_close", "proposers"], 18]], {"C09": "WAIT"}, values={"quorum_margin": 1}),
    case("neg_no_quorum_spare", "negative", "17 other proposers - quorum 17 = 0 spare (< 1)",
         [[S2, ["info", "last_close", "proposers"], 17]], {"C09": "NO-GO"}, values={"quorum_margin": 0}),
    case("neg_not_proposing", "negative", "node is only tracking", [[S2, ["info", "server_state"], "full"]], {"C01": "NO-GO"}),
    case("neg_ledger_stale", "negative", "validated ledger 45 s old", [[S2, ["info", "validated_ledger", "age"], 45]], {"C02": "NO-GO"}),
    case("neg_few_peers", "negative", "4 peers (< 10)", [[S2, ["info", "peers"], 4]], {"C03": "WAIT"}),
    case("neg_amendment_blocked", "negative", "node is amendment blocked", [[S2, ["info", "amendment_blocked"], True]], {"C04": "NO-GO"}),
    case("neg_scoring_round_close", "negative", "next round expected 19.96 h after the start (< 24 h)",
         [rounds("2027-01-09T04:00:00+00:00", "2027-01-02T04:00:00+00:00")], {"C11": "WAIT"}, values={"hours_to_next_round": 19.96}),
    case("neg_scoring_round_running", "negative", "latest round not COMPLETE",
         [rounds("2027-01-12T16:00:00+00:00", "2027-01-05T16:00:00+00:00", "RUNNING")], {"C11": "WAIT"}),
    case("neg_scoring_round_overdue", "negative", "next round was expected 24 h ago",
         [rounds("2027-01-07T08:00:00+00:00", "2026-12-31T08:00:00+00:00")], {"C11": "WAIT"}),
    case("neg_flag_ledger_inside", "negative", "flag ledger 1,000,192 due 266 s after the start, outage lasts 420 s",
         [[S1, ["info", "validated_ledger", "seq"], 1000060], [S2, ["info", "validated_ledger", "seq"], 1000100],
          [V, ["record", "current_index"], 1000099]], {"C10": "WAIT"}, values={"flag_seconds_after_start": 266.0}),
    case("neg_long_outage_24h_floor", "negative", "900 s outage: 340 missed, 24 h falls to 0.987857; too long to dodge flag ledgers",
         [], {"C07": "WAIT"}, parameters={"outage_seconds": 900}, values={"expected_missed": 340}),
    case("neg_30d_floor", "negative", "(4200 + 140) / 850000 missed leaves 0.994894 (< 0.995)",
         [[V, ["record", "agreement_30day", "missed"], 4200]], {"C08": "WAIT"}),
    case("neg_slow_ledgers", "negative", "40 ledgers in 320 s = 8 s per ledger (> 6)",
         [[S1, ["fetched_at"], T2 - 320]], {"C05": "WAIT"}, values={"interval_s": 8.0, "expected_missed": 53}),
    case("neg_stale_snapshot", "negative", "snapshot 1879 s old; by then a later flag ledger falls inside the outage",
         [], {"C10": "WAIT", "C13": "WAIT"}, parameters={"now": T2 + 1880}),
    case("neg_vhs_lagging", "negative", "VHS index 60 ledgers behind sample 1 (> 40)", [[V, ["record", "current_index"], 999900]], {"C13": "WAIT"},
         values={"vhs_lag_ledgers": 60}),
    case("neg_snapshot_from_future", "negative", "snapshot stamped 300 s after now: clocks disagree",
         [["meta.json", ["collected_at"], T2 + 310]], {"C13": "WAIT"}),
    # --- missing data must be UNKNOWN, never GO ----------------------------------
    case("missing_server_info_2", "missing", "second sample file absent", [[S2, [], DEL]],
         dict(NO_INTERVAL, C01="UNKNOWN", C02="UNKNOWN", C03="UNKNOWN", C04="UNKNOWN", C09="UNKNOWN")),
    case("missing_server_info_1", "missing", "first sample file absent", [[S1, [], DEL]], dict(NO_INTERVAL, C13="UNKNOWN")),
    case("missing_vhs", "missing", "VHS fetch failed", [[V, [], {"error": "URLError"}]], {"C07": "UNKNOWN", "C08": "UNKNOWN", "C13": "UNKNOWN"}),
    case("missing_rounds", "missing", "scoring fetch failed", [[R, [], {"error": "URLError"}]], {"C11": "UNKNOWN"}),
    case("missing_reboot", "missing", "reboot flag not read", [["reboot.json", [], {"error": "RuntimeError"}]], {"C12": "UNKNOWN"}),
    case("missing_meta", "missing", "meta.json absent", [["meta.json", [], DEL]], {"C13": "UNKNOWN"}),
    case("missing_state", "missing", "server_state absent", [[S2, ["info", "server_state"], DEL]], {"C01": "UNKNOWN"}),
    case("missing_ledger_age", "missing", "validated_ledger.age absent", [[S2, ["info", "validated_ledger", "age"], DEL]], {"C02": "UNKNOWN"}),
    case("missing_peers", "missing", "peers absent", [[S2, ["info", "peers"], DEL]], {"C03": "UNKNOWN"}),
    case("peers_is_boolean", "missing", "peers = true is not a number", [[S2, ["info", "peers"], True]], {"C03": "UNKNOWN"}),
    case("missing_amendment_flag", "missing", "amendment_blocked absent", [[S2, ["info", "amendment_blocked"], DEL]], {"C04": "UNKNOWN"}),
    case("too_few_sample_ledgers", "missing", "2 ledgers between samples (need 5)",
         [[S1, ["info", "validated_ledger", "seq"], 999998]], NO_INTERVAL),
    case("missing_24h_total", "missing", "agreement_24h.total absent", [[V, ["record", "agreement_24h", "total"], DEL]], {"C07": "UNKNOWN"}),
    case("missing_30d_missed", "missing", "agreement_30day.missed absent", [[V, ["record", "agreement_30day", "missed"], DEL]], {"C08": "UNKNOWN"}),
    case("missing_proposers", "missing", "last_close.proposers absent", [[S2, ["info", "last_close", "proposers"], DEL]], {"C09": "UNKNOWN"}),
    case("missing_quorum", "missing", "validation_quorum absent", [[S2, ["info", "validation_quorum"], DEL]], {"C09": "UNKNOWN"}),
    case("one_round_only", "missing", "one round cannot give a period",
         [[R, ["rounds"], [{"round_number": 12, "status": "COMPLETE", "input_frozen_at": "2027-01-12T16:00:00+00:00"}]]], {"C11": "UNKNOWN"}),
    case("reboot_pending_not_boolean", "missing", "pending = 'yes' is not a boolean", [["reboot.json", ["pending"], "yes"]], {"C12": "UNKNOWN"}),
    case("missing_vhs_index", "missing", "VHS current_index absent", [[V, ["record", "current_index"], DEL]], {"C13": "UNKNOWN"}),
    # --- overall precedence -------------------------------------------------------
    case("nogo_beats_unknown", "precedence", "not proposing + no rounds",
         [[S2, ["info", "server_state"], "full"], [R, [], DEL]], {"C01": "NO-GO", "C11": "UNKNOWN"}),
    case("unknown_beats_wait", "precedence", "thin quorum + reboot flag not read",
         [[S2, ["info", "last_close", "proposers"], 18], ["reboot.json", [], DEL]], {"C09": "WAIT", "C12": "UNKNOWN"}),
]

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "fixtures", "cases.json"), "w") as f:
    json.dump({"base_snapshot": BASE, "parameters": PARAMS, "cases": CASES}, f, indent=1)
    f.write("\n")
print("wrote %d cases" % len(CASES))
