#!/usr/bin/env python3
"""Writes fixtures/cases.json: every self-test case as a complete input bundle with the
result expected for it. The expectations are written by hand here (not computed by the
checker). Each case changes one thing in a base bundle and says why.
Base: a UNL of 25 keys, validated ledger 1000100 (164 ledgers after flag ledger 999936,
92 before flag ledger 1000192), ledgers 3 s apart, quorum 17, own key = key 1."""
import copy
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = ["input", "node_copy", "disabled", "pending", "cap", "quorum", "own_key"]


def K(i):
    return "k_%012x" % i


BASE = {
    "format": "nunl-bundle-1", "validated_seq": 1000100, "server_info_quorum": 17, "validators_quorum": 17,
    "trusted": [K(i) for i in range(1, 26)], "negative_rpc": [],
    "lists": {"threshold": 1, "available": [True]},
    "nunl_object": None, "nunl_object_seq": 1000100, "own": K(1),
    "headers": {"999936": 800000000, "1000100": 800000492},
}
CASES = []


def obj(disabled=(), to_disable=None, to_reenable=None):
    return {"disabled": [{"key": K(i), "first_ledger_sequence": first} for i, first in disabled],
            "to_disable": None if to_disable is None else K(to_disable),
            "to_reenable": None if to_reenable is None else K(to_reenable)}


def case(name, why, overall, patch=None, grades=None, figures=None, text=None, drop=()):
    bundle = copy.deepcopy(BASE)
    bundle.update(copy.deepcopy(patch or {}))
    for key in drop:
        del bundle[key]
    all_grades = {rule: "OK" for rule in RULES}
    all_grades.update(grades or {})
    CASES.append({"name": name, "why": why, "bundle": bundle,
                  "expect": {"overall": overall, "exit": ["OK", "WARN", "FAIL"].index(overall),
                             "grades": all_grades, "figures": figures or {}, "text": text or {}}})


def bad(name, why, fragment, patch=None, drop=(), whole=None):
    bundle = copy.deepcopy(BASE)
    bundle.update(copy.deepcopy(patch or {}))
    for key in drop:
        del bundle[key]
    if whole is not None:
        bundle = whole[0]
    CASES.append({"name": name, "why": why, "bundle": bundle,
                  "expect": {"overall": "FAIL", "exit": 2, "grades": {"input": "FAIL"}, "figures": {},
                             "text": {"input": [fragment]}}})


F = 998912  # flag ledger 3902 * 256, 1188 ledgers before the validated ledger
one = {"nunl_object": obj([(5, F)]), "negative_rpc": [K(5)]}

case("empty", "negative control: nothing on the Negative UNL, own key on the UNL", "OK",
     figures={"unl_size": 25, "effective_unl": 25, "disabled_count": 0, "max_listed": 7, "quorum_expected": 17,
              "margin": 8, "next_flag_ledger": 1000192, "ledgers_to_flag": 92, "seconds_per_ledger": 3.0,
              "quorum_without_negative_unl": 17},
     text={"disabled": ["the Negative UNL is empty"],
           "pending": ["no change is waiting; next flag ledger 1000192 in 92 ledgers, about 4 min"],
           "own_key": ["neither disabled nor about to be"]})
case("empty_object_present", "an object with an empty list reads the same as no object", "OK",
     {"nunl_object": obj()}, figures={"disabled_count": 0, "effective_unl": 25})
case("one_disabled_other", "another validator is disabled; 24 count, quorum stays 17, time estimated from 3 s ledgers",
     "WARN", one, {"disabled": "WARN"},
     {"effective_unl": 24, "disabled_count": 1, "disabled_on_unl": 1, "quorum_expected": 17, "margin": 7,
      "disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4, "seconds": 3564,
                    "time": "estimated", "on_unl": True}]},
     {"disabled": ["1 validator(s) disabled: k_000000000005 since ledger 998912 (1188 ledgers, 59 min estimated)"],
      "quorum": ["quorum 17 as the rule gives for 24 of 25 validators counting; 7 more can drop out"]})
case("one_disabled_measured", "the header of the first disabled ledger is there: 4 s ledgers, time measured not estimated",
     "WARN", dict(one, headers={"998912": 799995740, "1000100": 800000492}), {"disabled": "WARN"},
     {"seconds_per_ledger": 4.0, "disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4,
                                               "seconds": 4752, "time": "measured", "on_unl": True}]},
     {"disabled": ["(1188 ledgers, 1.3 h measured)"]})
case("measured_beats_estimate", "measured time is used even when the pace over all headers would give another figure",
     "WARN", dict(one, headers={"998912": 799990000, "999936": 800000000, "1000100": 800000492}), {"disabled": "WARN"},
     {"disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4, "seconds": 10492,
                    "time": "measured", "on_unl": True}]})
case("estimate_rounds_half_up", "1188 ledgers at 5 s per 8 ledgers is 742.5 s: rounded up to 743",
     "WARN", dict(one, headers={"1000092": 800000487, "1000100": 800000492}), {"disabled": "WARN"},
     {"seconds_per_ledger": 0.625, "disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4,
                                                 "seconds": 743, "time": "estimated", "on_unl": True}]})
case("measured_59_min", "3599 s is still shown in minutes", "WARN",
     dict(one, headers={"998912": 799996893, "1000100": 800000492}), {"disabled": "WARN"},
     text={"disabled": ["(1188 ledgers, 59 min measured)"]})
case("measured_exactly_1h", "boundary: 3600 s is shown as 1.0 h", "WARN",
     dict(one, headers={"998912": 799996892, "1000100": 800000492}), {"disabled": "WARN"},
     text={"disabled": ["(1188 ledgers, 1.0 h measured)"]})
case("measured_under_2_days", "172799 s is still shown in hours", "WARN",
     dict(one, headers={"998912": 799827693, "1000100": 800000492}), {"disabled": "WARN"},
     text={"disabled": ["(1188 ledgers, 48.0 h measured)"]})
case("measured_exactly_2_days", "boundary: 172800 s is shown as 2.0 days", "WARN",
     dict(one, headers={"998912": 799827692, "1000100": 800000492}), {"disabled": "WARN"},
     text={"disabled": ["(1188 ledgers, 2.0 days measured)"]})
case("estimate_uses_oldest_header", "three headers: the pace is taken over the whole stretch (4 s), not the newest part (3 s)",
     "WARN", dict(one, headers={"999100": 799996000, "999936": 800000000, "1000100": 800000492}), {"disabled": "WARN"},
     {"seconds_per_ledger": 4.492, "disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4,
                                                 "seconds": 5336, "time": "estimated", "on_unl": True}]})
case("first_header_without_validated", "the header of the first disabled ledger alone gives no time", "WARN",
     dict(one, headers={"998912": 799996000}), {"disabled": "WARN"},
     {"disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4, "seconds": None,
                    "time": "unknown", "on_unl": True}]})
case("headers_same_close_time", "two ledgers with the same close time are accepted (pace 0)", "OK",
     {"headers": {"1000099": 800000492, "1000100": 800000492}}, figures={"seconds_per_ledger": 0.0})
case("own_disabled", "the operator's own key is on the Negative UNL", "FAIL",
     {"nunl_object": obj([(1, F)]), "negative_rpc": [K(1)]}, {"disabled": "WARN", "own_key": "FAIL"},
     text={"own_key": ["own key k_000000000001 is on the Negative UNL since ledger 998912"]})
case("own_to_disable", "the own key is waiting to be disabled at the next flag ledger", "FAIL",
     {"nunl_object": obj(to_disable=1)}, {"pending": "WARN", "own_key": "FAIL"},
     {"to_disable": K(1), "to_reenable": None, "effective_unl": 25},
     {"own_key": ["own key k_000000000001 will be disabled at flag ledger 1000192 (in 92 ledgers, about 4 min)"]})
case("other_to_disable", "another validator is waiting to be disabled", "WARN",
     {"nunl_object": obj(to_disable=7)}, {"pending": "WARN"}, {"to_disable": K(7)},
     {"pending": ["k_000000000007 will be disabled at flag ledger 1000192 (in 92 ledgers, about 4 min)"]})
case("own_to_reenable", "the own key is disabled and its re-enable is waiting: WARN, not FAIL", "WARN",
     {"nunl_object": obj([(1, F)], to_reenable=1), "negative_rpc": [K(1)]}, {"disabled": "WARN", "own_key": "WARN"},
     {"to_reenable": K(1)},
     {"own_key": ["is disabled and will be re-enabled at flag ledger 1000192"],
      "pending": ["k_000000000001 will be re-enabled at flag ledger 1000192"]})
case("other_to_reenable", "another validator's re-enable is waiting: pending is OK", "WARN",
     {"nunl_object": obj([(5, F)], to_reenable=5), "negative_rpc": [K(5)]}, {"disabled": "WARN"}, {"to_reenable": K(5)})
case("both_pending", "one validator leaves and another enters at the same flag ledger", "WARN",
     {"nunl_object": obj([(5, F)], to_disable=6, to_reenable=5), "negative_rpc": [K(5)]},
     {"disabled": "WARN", "pending": "WARN"}, {"to_disable": K(6), "to_reenable": K(5)},
     {"pending": ["k_000000000006 will be disabled at flag ledger 1000192",
                  "; k_000000000005 will be re-enabled at the same ledger"]})
two = {"nunl_object": obj([(5, F), (6, F + 256)]), "negative_rpc": [K(5), K(6)]}
case("two_disabled", "23 count: ceil(23 x 0.67) = 16, quorum drops to 16", "WARN",
     dict(two, server_info_quorum=16, validators_quorum=16), {"disabled": "WARN"},
     {"effective_unl": 23, "quorum_expected": 16, "margin": 7, "disabled_count": 2},
     {"disabled": ["2 validator(s) disabled: k_000000000005 since ledger 998912", "; k_000000000006 since ledger 999168 (932 ledgers"]})
case("two_disabled_quorum_17", "negative control: the node reports 17 where the rule gives 16", "WARN",
     two, {"disabled": "WARN", "quorum": "WARN"}, {"quorum_expected": 16, "quorum_reported": 17, "margin": 6},
     {"quorum": ["node reports quorum 17, the rule gives 16 for 23 of 25 validators counting"]})
six = {"nunl_object": obj([(i, F) for i in range(5, 11)]), "negative_rpc": [K(i) for i in range(5, 11)]}
case("six_disabled_floor_16", "19 count: 0.67 gives 13 but the 60 % floor of 25 is 16 in 32-bit float (15 on paper)", "WARN",
     dict(six, server_info_quorum=16, validators_quorum=16), {"disabled": "WARN"},
     {"effective_unl": 19, "quorum_expected": 16, "margin": 3, "disabled_on_unl": 6},
     {"cap": ["6 of at most 7 UNL validators are disabled"]})
case("six_disabled_paper_15", "negative control: quorum 15 (the on-paper floor) does not match the node's rule", "WARN",
     dict(six, server_info_quorum=15, validators_quorum=15), {"disabled": "WARN", "quorum": "WARN"},
     {"quorum_expected": 16, "margin": 4})
seven = {"nunl_object": obj([(i, F) for i in range(5, 12)]), "negative_rpc": [K(i) for i in range(5, 12)]}
case("seven_disabled_cap", "7 of 25 is the cap (ceil of 25 %): no further validator can be disabled", "WARN",
     dict(seven, server_info_quorum=16, validators_quorum=16), {"disabled": "WARN", "cap": "WARN"},
     {"effective_unl": 18, "quorum_expected": 16, "margin": 2, "max_listed": 7, "disabled_on_unl": 7},
     {"cap": ["7 of at most 7 UNL validators are disabled: no further validator can be disabled"]})
case("quorum_above_counting", "quorum 19 with 18 validators counting cannot be reached", "FAIL",
     dict(seven, server_info_quorum=19, validators_quorum=19), {"disabled": "WARN", "cap": "WARN", "quorum": "FAIL"},
     {"margin": -1}, {"quorum": ["quorum 19 is more than the 18 validators that count"]})
case("quorum_equals_counting", "boundary: quorum 18 with 18 counting can be reached, but is not what the rule gives", "WARN",
     dict(seven, server_info_quorum=18, validators_quorum=18), {"disabled": "WARN", "cap": "WARN", "quorum": "WARN"},
     {"margin": 0})
case("list_unavailable", "the only validator list is unavailable: the node sets an unreachable quorum", "FAIL",
     {"lists": {"threshold": 1, "available": [False]}, "server_info_quorum": 18446744073709551615,
      "validators_quorum": 18446744073709551615}, {"quorum": "FAIL"}, {"quorum_expected": None, "margin": None},
     {"quorum": ["1 of 1 validator list(s) unavailable"]})
case("one_of_two_lists_unavailable_threshold_2", "2 lists, threshold 2: error threshold is min(2, 2-2+1) = 1, one missing list is enough",
     "FAIL", {"lists": {"threshold": 2, "available": [True, False]}}, {"quorum": "FAIL"})
case("one_of_three_lists_unavailable_threshold_2", "3 lists, threshold 2: error threshold is min(2, 3-2+1) = 2, one missing list is tolerated",
     "OK", {"lists": {"threshold": 2, "available": [True, False, True]}}, figures={"quorum_expected": 17})
case("two_of_three_lists_unavailable_threshold_1", "3 lists, threshold 1: error threshold is min(1, 3) = 1", "FAIL",
     {"lists": {"threshold": 1, "available": [False, True, False]}}, {"quorum": "FAIL"})
case("no_lists", "a node with only locally configured validators has no lists to lose", "OK",
     {"lists": {"threshold": 1, "available": []}}, figures={"quorum_expected": 17})
case("quorum_calls_differ", "server_info and validators report different quorums (read in different ledgers)", "WARN",
     {"validators_quorum": 16}, {"quorum": "WARN"}, text={"quorum": ["server_info reports quorum 17, validators call 16"]})
case("node_copy_differs", "the ledger object lists a key the node's working copy does not yet", "WARN",
     {"nunl_object": obj([(5, F)])}, {"node_copy": "WARN", "disabled": "WARN"},
     {"effective_unl": 25, "disabled_on_unl": 1, "quorum_expected": 17, "margin": 8},
     {"node_copy": ["validators call lists 0 key(s), ledger object 1"]})
case("node_copy_other_key", "same number of keys on both sides but not the same key", "WARN",
     {"nunl_object": obj([(5, F)]), "negative_rpc": [K(6)]}, {"node_copy": "WARN", "disabled": "WARN"},
     {"effective_unl": 24, "disabled_on_unl": 1})
case("disabled_off_unl", "a disabled key is no longer on the UNL: it does not lower the count and takes no slot", "WARN",
     {"nunl_object": obj([(99, F)]), "negative_rpc": [K(99)]}, {"disabled": "WARN"},
     {"effective_unl": 25, "disabled_on_unl": 0, "disabled_count": 1, "quorum_expected": 17},
     {"disabled": ["Not on this node's UNL any more (will be removed at a flag ledger): k_000000000063"],
      "cap": ["0 of at most 7"]})
case("own_not_on_unl", "the own key is not on the UNL: the Negative UNL does not concern it", "OK",
     {"own": K(99)}, text={"own_key": ["is not on this node's UNL"]})
case("own_none", "no own key (a node that is not a validator)", "OK", {"own": None},
     text={"own_key": ["no own validator key given"]})
case("own_missing_field", "the own field may be left out", "OK", drop=("own",), text={"own_key": ["no own validator key given"]})
case("at_flag_ledger", "the validated ledger is a flag ledger: the next one is 256 ledgers away", "OK",
     {"validated_seq": 1000192, "headers": {"999936": 800000000, "1000192": 800000768}},
     figures={"next_flag_ledger": 1000448, "ledgers_to_flag": 256},
     text={"pending": ["next flag ledger 1000448 in 256 ledgers, about 12 min"]})
case("voting_ledger", "the validated ledger is the one before a flag ledger", "OK",
     {"validated_seq": 1000191, "headers": {"999936": 800000000, "1000191": 800000765}},
     figures={"next_flag_ledger": 1000192, "ledgers_to_flag": 1})
case("disabled_at_this_flag_ledger", "boundary: disabled in the validated ledger itself, 0 ledgers ago", "WARN",
     {"validated_seq": 1000192, "headers": {"999936": 800000000, "1000192": 800000768},
      "nunl_object": obj([(5, 1000192)]), "negative_rpc": [K(5)]}, {"disabled": "WARN"},
     {"disabled": [{"key": K(5), "first_ledger_sequence": 1000192, "ledgers": 0, "flag_periods": 0, "seconds": 0,
                    "time": "measured", "on_unl": True}]})
case("no_headers", "without ledger headers there is no time, only ledger counts", "WARN",
     dict(one, headers={}), {"disabled": "WARN"},
     {"seconds_per_ledger": None, "disabled": [{"key": K(5), "first_ledger_sequence": F, "ledgers": 1188, "flag_periods": 4,
                                                "seconds": None, "time": "unknown", "on_unl": True}]},
     {"disabled": ["(1188 ledgers, unknown time unknown)"], "pending": ["next flag ledger 1000192 in 92 ledgers"]})
case("only_validated_header", "one header gives no pace", "WARN", dict(one, headers={"1000100": 800000492}), {"disabled": "WARN"},
     {"seconds_per_ledger": None})
case("header_without_validated", "an older header alone gives no pace either", "WARN", dict(one, headers={"999936": 800000000}),
     {"disabled": "WARN"}, {"seconds_per_ledger": None})
small = {"trusted": [K(i) for i in range(1, 6)], "server_info_quorum": 4, "validators_quorum": 4}
case("unl_of_5", "5 validators: quorum ceil(3.35) = 4, at most 2 can be disabled", "OK", small,
     figures={"unl_size": 5, "quorum_expected": 4, "max_listed": 2, "margin": 1})
case("unl_of_5_one_disabled", "4 count: max(ceil(2.68), ceil(3.0)) = 3", "WARN",
     dict(small, server_info_quorum=3, validators_quorum=3, nunl_object=obj([(5, F)]), negative_rpc=[K(5)]),
     {"disabled": "WARN"}, {"quorum_expected": 3, "margin": 1, "max_listed": 2, "quorum_without_negative_unl": 4})
case("unl_of_4_cap_1", "4 validators: the cap is 1, one disabled reaches it; 3 count and all 3 are needed", "WARN",
     {"trusted": [K(i) for i in range(1, 5)], "server_info_quorum": 3, "validators_quorum": 3,
      "nunl_object": obj([(4, F)]), "negative_rpc": [K(4)]}, {"disabled": "WARN", "cap": "WARN"},
     {"max_listed": 1, "quorum_expected": 3, "margin": 0})

bad("not_an_object", "the bundle is a list", "not a nunl-bundle-1 file", whole=[[1, 2]])
bad("wrong_format", "another format label", "not a nunl-bundle-1 file", {"format": "nunl-bundle-2"})
bad("seq_zero", "validated_seq 0", "validated_seq is not a whole number from 1", {"validated_seq": 0})
bad("seq_bool", "validated_seq true", "validated_seq is not a whole number", {"validated_seq": True})
bad("seq_text", "validated_seq as text", "validated_seq is not a whole number", {"validated_seq": "1000100"})
bad("quorum_negative", "negative quorum", "server_info_quorum is not a whole number", {"server_info_quorum": -1})
bad("quorum_missing", "validators quorum missing", "validators_quorum is not a whole number", drop=("validators_quorum",))
bad("trusted_empty", "no UNL at all", "trusted is empty", {"trusted": []})
bad("trusted_twice", "a key twice in trusted", "trusted lists a key twice", {"trusted": [K(1), K(1)]})
bad("trusted_bad_id", "a full-looking key instead of an id", "trusted is not a list of key ids", {"trusted": [K(1), "ED00"]})
bad("negative_not_list", "negative_rpc is an object", "negative_rpc is not a list of key ids", {"negative_rpc": {}})
bad("lists_missing", "no lists field", "lists is malformed", drop=("lists",))
bad("lists_not_bool", "availability as text", "lists is malformed", {"lists": {"threshold": 1, "available": ["yes"]}})
bad("threshold_zero", "list threshold 0", "lists.threshold is not a whole number from 1", {"lists": {"threshold": 0, "available": [True]}})
bad("threshold_above_lists", "threshold 2 with one list", "lists.threshold is larger than the number of lists",
    {"lists": {"threshold": 2, "available": [True]}})
bad("own_bad_id", "own key not an id", "own is not a key id", {"own": "me"})
bad("headers_not_object", "headers as a list", "headers is not an object", {"headers": []})
bad("header_key_text", "a header key that is no sequence", "headers has a key that is not a ledger sequence", {"headers": {"abc": 1}})
bad("header_key_zero", "ledger 0 does not exist", "headers has a key that is not a ledger sequence", {"headers": {"0": 1}})
bad("header_key_leading_zero", "a sequence written with a leading zero", "headers has a key that is not a ledger sequence",
    {"headers": {"0999936": 800000000}})
bad("header_after_validated", "a header newer than the validated ledger", "headers holds a ledger after the validated ledger",
    {"headers": {"1000101": 800000495}})
bad("header_time_negative", "negative close time", "close time of ledger 999936 is not a whole number", {"headers": {"999936": -5}})
bad("header_times_backwards", "a later ledger closing earlier", "headers: close times go backwards",
    {"headers": {"999936": 800000492, "1000100": 800000000}})
bad("object_not_dict", "nunl_object as a list", "nunl_object is malformed", {"nunl_object": []})
bad("disabled_without_key", "a disabled entry without key", "nunl_object.disabled has an entry without a key id",
    {"nunl_object": {"disabled": [{"first_ledger_sequence": F}], "to_disable": None, "to_reenable": None}})
bad("first_not_flag_ledger", "FirstLedgerSequence one after a flag ledger", "first_ledger_sequence 998913 is not a flag ledger",
    {"nunl_object": obj([(5, F + 1)]), "negative_rpc": [K(5)]})
bad("first_after_validated", "FirstLedgerSequence in the future", "first_ledger_sequence 1000192 is after the validated ledger",
    {"nunl_object": obj([(5, 1000192)]), "negative_rpc": [K(5)]})
bad("first_bool", "FirstLedgerSequence true", "first_ledger_sequence is not a whole number",
    {"nunl_object": {"disabled": [{"key": K(5), "first_ledger_sequence": True}], "to_disable": None, "to_reenable": None}})
bad("disabled_twice", "the same key disabled twice", "nunl_object.disabled lists a key twice",
    {"nunl_object": obj([(5, F), (5, F + 256)])})
bad("to_disable_already_disabled", "ToDisable names a key that is already disabled", "to_disable is already disabled",
    {"nunl_object": obj([(5, F)], to_disable=5)})
bad("to_reenable_not_disabled", "ToReEnable names a key that is not disabled", "to_reenable is not disabled",
    {"nunl_object": obj([(5, F)], to_reenable=6)})
bad("to_disable_bad_id", "ToDisable is not an id", "nunl_object.to_disable is not a key id",
    {"nunl_object": {"disabled": [], "to_disable": 7, "to_reenable": None}})

names = [c["name"] for c in CASES]
assert len(set(names)) == len(names)
with open(os.path.join(HERE, "fixtures", "cases.json"), "w", encoding="utf-8") as handle:
    json.dump(CASES, handle, indent=1, sort_keys=True)
    handle.write("\n")
print("cases written: %d (%d malformed-input cases)" % (len(CASES), sum(1 for c in CASES if c["expect"]["grades"] == {"input": "FAIL"})))
