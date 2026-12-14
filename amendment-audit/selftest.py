#!/usr/bin/env python3
"""Offline self-test for amendment_audit.py: synthetic fixtures only, no network, no node.

Every case uses the same assertion shape:
  overall status, exit code, the exact set of non-PASS/SKIP check ids,
  and one case-specific fact. A case passes only if all four match.
Fixtures are written to fixtures/ (kept in the repo so reviewers can read them).
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import amendment_audit as aa  # noqa: E402

FX = os.path.join(HERE, "fixtures")
H = lambda c: c * 64  # synthetic 64-hex amendment ids
A, B, C, D, E = H("A"), H("B"), H("C"), H("D"), H("E")

FEATURE_ADMIN = {"result": {"status": "success", "features": {
    A: {"enabled": True, "name": "AlphaFix", "supported": True},
    B: {"enabled": True, "name": "BetaFeature", "supported": True},
    C: {"enabled": False, "name": "GammaVote", "supported": True, "vetoed": False,
        "count": 3, "threshold": 16, "validations": 25},
    D: {"enabled": False, "name": "DeltaVeto", "supported": True, "vetoed": True,
        "count": 0, "threshold": 16, "validations": 25},
    E: {"enabled": False, "name": "EpsilonOld", "supported": True, "vetoed": "Obsolete",
        "count": 0, "threshold": 16, "validations": 25}}}}
LEDGER = {"result": {"status": "success", "ledger_index": 1000, "ledger_hash": H("F"),
                     "index": aa.AMENDMENTS_INDEX,
                     "node": {"LedgerEntryType": "Amendments", "Amendments": [A, B]}}}
SINFO = {"result": {"status": "success", "info": {
    "build_version": "1.0.9", "server_state": "proposing",
    "pubkey_validator": "nHTEST0000000000000000000000000000000000000000000XYZ9"}}}


def public_of(feature):
    f = copy.deepcopy(feature)
    for v in f["result"]["features"].values():
        for k in ("vetoed", "count", "threshold", "validations"):
            v.pop(k, None)
    return f


def write(name, obj):
    path = os.path.join(FX, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(obj if isinstance(obj, str) else json.dumps(obj, indent=1))
    return path


def build():
    os.makedirs(FX, exist_ok=True)
    fx = {"feature": write("feature_admin.json", FEATURE_ADMIN),
          "ledger": write("ledger_entry.json", LEDGER),
          "sinfo": write("server_info.json", SINFO),
          "pub_feature": write("public_feature.json", public_of(FEATURE_ADMIN)),
          "pub_ledger": write("public_ledger_entry.json", LEDGER)}
    f = copy.deepcopy(FEATURE_ADMIN); f["result"]["features"][B]["supported"] = False
    fx["feature_unsup"] = write("neg_feature_enabled_unsupported.json", f)
    l = copy.deepcopy(LEDGER); l["result"]["node"]["Majorities"] = [
        {"Majority": {"Amendment": C, "CloseTime": 850000000}}]
    fx["ledger_maj"] = write("neg_ledger_majority.json", l)
    fx["pub_ledger_maj"] = fx["ledger_maj"]
    l2 = copy.deepcopy(LEDGER); l2["result"]["node"]["Amendments"] = [A, B, H("9")]
    fx["ledger_unknown"] = write("neg_ledger_unknown_amendment.json", l2)
    s = copy.deepcopy(SINFO); s["result"]["info"]["amendment_blocked"] = True
    fx["sinfo_blocked"] = write("neg_server_info_blocked.json", s)
    fx["bad_json"] = write("neg_truncated.json", '{"result": {"features": {')
    fx["rpc_err"] = write("neg_rpc_error.json", {"result": {"status": "error", "error": "noPermission"}})
    fx["pub_feature_diff"] = write("neg_public_feature_diff.json", public_of(
        {"result": {"features": {**FEATURE_ADMIN["result"]["features"],
                                 C: {"enabled": True, "name": "GammaVote", "supported": True}}}}))
    fx["missing"] = os.path.join(FX, "does_not_exist.json")
    return fx


def args(fx, **over):
    base = {"local_feature": fx["feature"], "local_ledger": fx["ledger"],
            "local_server_info": fx["sinfo"], "local_url": None,
            "public_feature": fx["pub_feature"], "public_ledger": fx["pub_ledger"],
            "public_url": None, "majority_hours": 336.0, "format": "json"}
    base.update(over)
    return type("Args", (), base)


def flagged(rep):
    return sorted(c["id"] for c in rep["checks"] if c["status"] not in ("PASS", "SKIP"))


def chk(rep, cid):
    return next(c for c in rep["checks"] if c["id"] == cid)


def main():
    fx = build()
    cases = [
        ("baseline_admin_view", {}, "PASS", 0, [],
         lambda r: r["summary"]["node_votes"] == {"yes": 1, "no (vetoed)": 1, "obsolete": 1}
         and r["summary"]["known_total"] == 5 and r["summary"]["ledger_amendments_count"] == 2),
        ("neg_enabled_unsupported", {"local_feature": fx["feature_unsup"]}, "FAIL", 2,
         ["enabled_unsupported"],
         lambda r: [i["name"] for i in chk(r, "enabled_unsupported")["items"]] == ["BetaFeature"]),
        ("neg_ledger_amendment_unknown_to_node", {"local_ledger": fx["ledger_unknown"],
                                                  "public_ledger": fx["ledger_unknown"]},
         "FAIL", 2, ["enabled_set_consistency", "enabled_unsupported"],
         lambda r: chk(r, "enabled_unsupported")["items"][0]["name"] == "UNKNOWN_TO_NODE"),
        ("neg_majority_in_progress", {"local_ledger": fx["ledger_maj"],
                                      "public_ledger": fx["pub_ledger_maj"]}, "WARN", 1,
         ["majorities"],
         lambda r: chk(r, "majorities")["items"][0] == {
             "hash": C, "name": "GammaVote", "supported": True, "node_vote": "yes",
             "majority_since": "2026-12-07T23:06:40Z",
             "expected_activation": "2026-12-21T23:06:40Z"}),
        ("neg_amendment_blocked", {"local_server_info": fx["sinfo_blocked"]}, "FAIL", 2,
         ["amendment_blocked"], lambda r: r["summary"]["amendment_blocked"] is True),
        ("neg_fetch_missing_file", {"local_feature": fx["missing"]}, "UNKNOWN", 3, ["fetch"],
         lambda r: "FileNotFoundError" in r["sources"]["local_feature"]),
        ("neg_fetch_truncated_json", {"local_ledger": fx["bad_json"]}, "UNKNOWN", 3, ["fetch"],
         lambda r: "JSONDecodeError" in r["sources"]["local_ledger"]),
        ("neg_fetch_rpc_error", {"local_feature": fx["rpc_err"]}, "UNKNOWN", 3, ["fetch"],
         lambda r: "noPermission" in r["sources"]["local_feature"]),
        ("neg_fetch_url_refused", {"local_feature": None, "local_ledger": None,
                                   "local_server_info": None,
                                   "local_url": "http://127.0.0.1:9/"}, "UNKNOWN", 3, ["fetch"],
         lambda r: "URLError" in r["sources"]["local_feature"]),
        ("neg_non_admin_view", {"local_feature": fx["pub_feature"]}, "WARN", 1, ["vote_settings"],
         lambda r: r["summary"]["view"].startswith("non-admin")),
        ("neg_public_disagrees", {"public_feature": fx["pub_feature_diff"]}, "WARN", 1,
         ["public_crosscheck"],
         lambda r: chk(r, "public_crosscheck")["feature_enabled_only_public"] == [C]),
        ("neg_public_unreachable", {"public_feature": fx["missing"], "public_ledger": fx["missing"]},
         "WARN", 1, ["public_crosscheck"],
         lambda r: "FileNotFoundError" in r["sources"]["public_feature"]),
        ("key_redaction", {}, "PASS", 0, [],
         lambda r: r["summary"]["validator_key"] == "nHTEST…XYZ9"
         and "nHTEST000000" not in json.dumps(r)),
    ]
    failed = 0
    for name, over, want, want_rc, want_flags, fact in cases:
        # A crash inside audit() is recorded as an explicit case failure (same 4-part
        # assertion, overall=CRASH), so every case reports and the run still ends in a count.
        try:
            rep, rc = aa.audit(args(fx, **over))
            got = (rep["overall"], rc, flagged(rep))
        except Exception as e:
            rep, rc, got = None, None, ("CRASH", None, [f"{type(e).__name__}: {e}"])
        ok_fact = False
        if rep is not None:
            try:
                ok_fact = bool(fact(rep))
            except Exception as e:  # a crash in the fact check is a failure
                print(f"   fact error: {e!r}")
        ok = got == (want, want_rc, want_flags) and ok_fact
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:40} overall={got[0]:7} rc={rc} "
              f"flagged={got[2]} fact={'ok' if ok_fact else 'MISMATCH'}"
              + ("" if ok else f"   (want overall={want} rc={want_rc} flagged={want_flags})"))
    print(f"\n{len(cases) - failed}/{len(cases)} cases passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
