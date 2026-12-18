#!/usr/bin/env python3
"""Fixture self-test for fee_audit.py. No network, no node needed.

usage: selftest.py [path/to/fee_audit.py] [--write-example DIR]

Each fixture is the healthy snapshot below with one thing changed; the test states the grade
each named check must get. Prints one line per assertion and exits 1 if any fails.
--write-example DIR also writes one unhealthy fixture (snapshot + result) so the WARN / FAIL /
UNKNOWN output can be seen without a broken node.
"""
import copy
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:]]
example_dir = None
if "--write-example" in args:
    i = args.index("--write-example")
    example_dir = args[i + 1]
    del args[i:i + 2]
TOOL = args[0] if args else os.path.join(HERE, "fee_audit.py")
spec = importlib.util.spec_from_file_location("fee_audit_under_test", TOOL)
fa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fa)

CFG = json.loads(json.dumps(fa.DEFAULT_CONFIG))
CFG["expected"]["network_id"] = 2025
H = "AB" * 32


def source(seq, state):
    return {
        "server_info": {"status": "success", "info": {
            "build_version": "1.0.9", "load_factor": 1, "network_id": 2025, "server_state": state,
            "validated_ledger": {"age": 2, "base_fee_xrp": 1e-05, "reserve_base_xrp": 10,
                                 "reserve_inc_xrp": 2, "seq": seq, "hash": H}}},
        "server_state": {"status": "success", "state": {
            "build_version": "1.0.9", "load_base": 256, "load_factor": 256,
            "load_factor_fee_escalation": 256, "load_factor_fee_queue": 256,
            "load_factor_fee_reference": 256, "load_factor_server": 256, "network_id": 2025,
            "server_state": state,
            "validated_ledger": {"base_fee": 10, "reserve_base": 10000000, "reserve_inc": 2000000,
                                 "seq": seq, "hash": H, "close_time": 1}}},
        "fee": {"status": "success", "current_ledger_size": "1", "current_queue_size": "0",
                "expected_ledger_size": "32", "max_queue_size": "2000", "ledger_current_index": seq + 1,
                "drops": {"base_fee": "10", "median_fee": "5000", "minimum_fee": "10", "open_ledger_fee": "10"},
                "levels": {"median_level": "128000", "minimum_level": "256", "open_ledger_level": "256",
                           "reference_level": "256"}},
        "ledger_entry": {"status": "success", "ledger_index": seq, "ledger_hash": H, "validated": True,
                         "node": {"BaseFee": "a", "Flags": 0, "LedgerEntryType": "FeeSettings",
                                  "ReferenceFeeUnits": 10, "ReserveBase": 10000000,
                                  "ReserveIncrement": 2000000}},
    }


def healthy():
    return {"tool": "fee_audit", "tool_version": "test", "collected_at_utc": "2026-01-01T00:00:00Z",
            "sources": {"local": {"transport": "exec", "replies": source(1000, "proposing")},
                        "public": {"transport": "url", "url": "https://rpc.example.invalid",
                                   "replies": source(1001, "full")}}}


def L(s):
    return s["sources"]["local"]["replies"]


def P(s):
    return s["sources"]["public"]["replies"]


def set_base_fee(r, drops):
    r["ledger_entry"]["node"]["BaseFee"] = "%x" % drops
    r["server_state"]["state"]["validated_ledger"]["base_fee"] = drops
    r["server_info"]["info"]["validated_ledger"]["base_fee_xrp"] = drops / 1e6
    r["fee"]["drops"]["base_fee"] = str(drops)


def set_reserve_base(r, drops):
    r["ledger_entry"]["node"]["ReserveBase"] = drops
    r["server_state"]["state"]["validated_ledger"]["reserve_base"] = drops
    r["server_info"]["info"]["validated_ledger"]["reserve_base_xrp"] = drops / 1e6


def errors(r):
    for m in list(r):
        r[m] = {"status": "error", "error": "transport: TimeoutExpired"}


def new_format(r):
    r["ledger_entry"]["node"] = {"BaseFeeDrops": "10", "Flags": 0, "LedgerEntryType": "FeeSettings",
                                 "ReserveBaseDrops": "10000000", "ReserveIncrementDrops": "2000000"}


def lf(n):
    return lambda s: L(s)["server_state"]["state"].__setitem__("load_factor", n)


def lvl(n, both=False):
    def f(s):
        L(s)["fee"]["levels"]["open_ledger_level"] = str(n)
        if both:
            P(s)["fee"]["levels"]["open_ledger_level"] = str(n)
    return f


def queue(n):
    return lambda s: L(s)["fee"].__setitem__("current_queue_size", str(n))


def age(n):
    return lambda s: L(s)["server_info"]["info"]["validated_ledger"].__setitem__("age", n)


def pseq(n):
    def f(s):
        P(s)["server_state"]["state"]["validated_ledger"]["seq"] = n
        P(s)["server_info"]["info"]["validated_ledger"]["seq"] = n
        P(s)["ledger_entry"]["ledger_index"] = n
    return f


def chain(*fns):
    def f(s):
        for fn in fns:
            fn(s)
    return f


ALL_LOCAL = ["local.rpc", "local.server_state", "local.validated_age", "local.fee_settings",
             "local.base_fee", "local.reserve_base", "local.reserve_inc", "local.consistency",
             "local.load", "local.open_ledger_fee", "local.queue", "local.network_id"]

# (name, change, {check id: expected grade}, expected overall)
CASES = [
    ("F01 healthy", lambda s: None, {"*": "PASS"}, "PASS"),
    ("F02 local ledger has base fee 12", lambda s: set_base_fee(L(s), 12),
     {"local.base_fee": "FAIL", "local.consistency": "PASS", "public.base_fee": "PASS",
      "views.settings_agree": "FAIL"}, "FAIL"),
    ("F03 both ledgers have reserve 20 units", lambda s: (set_reserve_base(L(s), 20000000), set_reserve_base(P(s), 20000000)),
     {"local.reserve_base": "FAIL", "public.reserve_base": "FAIL", "views.settings_agree": "PASS",
      "local.base_fee": "PASS"}, "FAIL"),
    ("F04 FeeSettings owner reserve differs, same ledger",
     lambda s: L(s)["ledger_entry"]["node"].__setitem__("ReserveIncrement", 5000000),
     {"local.reserve_inc": "FAIL", "local.consistency": "FAIL"}, "FAIL"),
    ("F05 FeeSettings owner reserve differs, next ledger",
     lambda s: (L(s)["ledger_entry"]["node"].__setitem__("ReserveIncrement", 5000000),
                L(s)["ledger_entry"].__setitem__("ledger_index", 1001)),
     {"local.reserve_inc": "FAIL", "local.consistency": "WARN"}, "FAIL"),
    ("F06 server_info base fee in XRP units is off",
     lambda s: L(s)["server_info"]["info"]["validated_ledger"].__setitem__("base_fee_xrp", 2e-05),
     {"local.consistency": "FAIL", "local.base_fee": "PASS"}, "FAIL"),
    ("F07 fee call reports another base fee", lambda s: L(s)["fee"]["drops"].__setitem__("base_fee", "20"),
     {"local.consistency": "FAIL"}, "FAIL"),
    ("F08 server_state reserve differs, next ledger",
     lambda s: (L(s)["server_state"]["state"]["validated_ledger"].__setitem__("reserve_base", 1),
                L(s)["ledger_entry"].__setitem__("ledger_index", 999)),
     {"local.consistency": "WARN", "local.reserve_base": "PASS"}, "WARN"),
    ("F09 load factor 2x", lf(512), {"local.load": "WARN", "public.load": "PASS"}, "WARN"),
    ("F10 load factor exactly 1000x (limit)", lf(256000), {"local.load": "WARN"}, "WARN"),
    ("F11 load factor 1001x", lf(256256), {"local.load": "FAIL"}, "FAIL"),
    ("F12 load_base missing", lambda s: L(s)["server_state"]["state"].pop("load_base"),
     {"local.load": "UNKNOWN"}, "UNKNOWN"),
    ("F13 local open-ledger fee 2x", lvl(512),
     {"local.open_ledger_fee": "WARN", "public.open_ledger_fee": "PASS", "views.open_fee_agree": "WARN"}, "WARN"),
    ("F14 both open-ledger fees 2x", lvl(512, True),
     {"local.open_ledger_fee": "WARN", "public.open_ledger_fee": "WARN", "views.open_fee_agree": "PASS"}, "WARN"),
    ("F15 open-ledger fee exactly 1000x (limit)", lvl(256000), {"local.open_ledger_fee": "WARN"}, "WARN"),
    ("F16 open-ledger fee 1001x", lvl(256256), {"local.open_ledger_fee": "FAIL"}, "FAIL"),
    ("F17 queue exactly 10% (limit)", queue(200), {"local.queue": "PASS"}, "PASS"),
    ("F18 queue just above 10%", queue(201), {"local.queue": "WARN"}, "WARN"),
    ("F19 queue exactly 90% (limit)", queue(1800), {"local.queue": "WARN"}, "WARN"),
    ("F20 queue just above 90%", queue(1801), {"local.queue": "FAIL"}, "FAIL"),
    ("F21 max_queue_size 0", lambda s: L(s)["fee"].__setitem__("max_queue_size", "0"),
     {"local.queue": "UNKNOWN"}, "UNKNOWN"),
    ("F22 local RPC gave no answers", lambda s: errors(L(s)),
     dict({k: "UNKNOWN" for k in ALL_LOCAL},
          **{"views.seq_gap": "UNKNOWN", "views.settings_agree": "UNKNOWN", "views.network_id": "UNKNOWN",
             "views.build_version": "UNKNOWN", "views.open_fee_agree": "UNKNOWN", "public.base_fee": "PASS"}),
     "UNKNOWN"),
    ("F23 local unreachable and public base fee wrong", lambda s: (errors(L(s)), set_base_fee(P(s), 12)),
     {"local.base_fee": "UNKNOWN", "public.base_fee": "FAIL", "views.settings_agree": "UNKNOWN"}, "FAIL"),
    ("F24 no public source collected", lambda s: s["sources"].pop("public"),
     {"public.rpc": "UNKNOWN", "public.base_fee": "UNKNOWN", "views.seq_gap": "UNKNOWN", "local.base_fee": "PASS"},
     "UNKNOWN"),
    ("F25 only ledger_entry failed",
     lambda s: L(s).__setitem__("ledger_entry", {"status": "error", "error": "entryNotFound", "error_message": ""}),
     {"local.rpc": "UNKNOWN", "local.fee_settings": "UNKNOWN", "local.base_fee": "UNKNOWN",
      "local.reserve_base": "UNKNOWN", "local.consistency": "UNKNOWN", "local.load": "PASS"}, "UNKNOWN"),
    ("F26 FeeSettings in the newer ...Drops form", lambda s: (new_format(L(s)), new_format(P(s))),
     {"*": "PASS"}, "PASS"),
    ("F27 FeeSettings ledger not validated", lambda s: L(s)["ledger_entry"].__setitem__("validated", False),
     {"local.fee_settings": "WARN", "local.base_fee": "PASS"}, "WARN"),
    ("F28 ledger_entry returned another object type",
     lambda s: L(s)["ledger_entry"]["node"].__setitem__("LedgerEntryType", "Amendments"),
     {"local.fee_settings": "UNKNOWN", "local.base_fee": "UNKNOWN"}, "UNKNOWN"),
    ("F29 local node syncing",
     lambda s: L(s)["server_state"]["state"].__setitem__("server_state", "syncing"),
     {"local.server_state": "WARN"}, "WARN"),
    ("F30 server state missing", lambda s: L(s)["server_state"]["state"].pop("server_state"),
     {"local.server_state": "UNKNOWN"}, "UNKNOWN"),
    ("F31 validated ledger age exactly 20 s (limit)", age(20), {"local.validated_age": "PASS"}, "PASS"),
    ("F32 validated ledger age 21 s", age(21), {"local.validated_age": "WARN"}, "WARN"),
    ("F33 validated ledger age exactly 120 s (limit)", age(120), {"local.validated_age": "WARN"}, "WARN"),
    ("F34 validated ledger age 121 s", age(121), {"local.validated_age": "FAIL"}, "FAIL"),
    ("F35 validated ledger age missing",
     lambda s: L(s)["server_info"]["info"]["validated_ledger"].pop("age"),
     {"local.validated_age": "UNKNOWN"}, "UNKNOWN"),
    ("F36 local node on another network",
     lambda s: L(s)["server_state"]["state"].__setitem__("network_id", 2024),
     {"local.network_id": "FAIL", "views.network_id": "FAIL", "public.network_id": "PASS"}, "FAIL"),
    ("F37 views exactly 5 ledgers apart (limit)", pseq(1005), {"views.seq_gap": "PASS"}, "PASS"),
    ("F38 views 6 ledgers apart", pseq(1006), {"views.seq_gap": "WARN"}, "WARN"),
    ("F39 views exactly 100 ledgers apart (limit)", pseq(1100), {"views.seq_gap": "WARN"}, "WARN"),
    ("F40 views 101 ledgers apart", pseq(1101), {"views.seq_gap": "FAIL"}, "FAIL"),
    ("F41 public behind by 6 ledgers (absolute gap)", pseq(994), {"views.seq_gap": "WARN"}, "WARN"),
    ("F42 settings differ, views 6 ledgers apart", chain(pseq(1006), lambda s: set_base_fee(L(s), 12)),
     {"views.settings_agree": "WARN", "local.base_fee": "FAIL"}, "FAIL"),
    ("F43 settings differ, views exactly 5 apart", chain(pseq(1005), lambda s: set_base_fee(L(s), 12)),
     {"views.settings_agree": "FAIL"}, "FAIL"),
    ("F44 different software versions",
     lambda s: P(s)["server_state"]["state"].__setitem__("build_version", "1.1.0"),
     {"views.build_version": "WARN"}, "WARN"),
    ("F45 BaseFee is not hex", lambda s: L(s)["ledger_entry"]["node"].__setitem__("BaseFee", "zz"),
     {"local.base_fee": "UNKNOWN", "local.reserve_base": "PASS", "local.consistency": "UNKNOWN",
      "views.settings_agree": "UNKNOWN"}, "UNKNOWN"),
    ("F46 ReserveBase is a boolean", lambda s: L(s)["ledger_entry"]["node"].__setitem__("ReserveBase", True),
     {"local.reserve_base": "UNKNOWN"}, "UNKNOWN"),
    ("F47 reserve given as text", lambda s: L(s)["server_state"]["state"]["validated_ledger"].__setitem__("reserve_inc", "two"),
     {"local.consistency": "UNKNOWN", "local.reserve_inc": "PASS"}, "UNKNOWN"),
    ("F48 public endpoint syncing and escalated",
     chain(lambda s: P(s)["server_state"]["state"].__setitem__("server_state", "connected"),
           lambda s: P(s)["server_state"]["state"].__setitem__("load_factor", 2560)),
     {"public.server_state": "WARN", "public.load": "WARN", "local.load": "PASS"}, "WARN"),
]

ok = bad = 0


def check(label, got, want):
    global ok, bad
    if got == want:
        ok += 1
        print("ok   %s" % label)
    else:
        bad += 1
        print("FAIL %s: got %r, wanted %r" % (label, got, want))


for name, change, expect, overall in CASES:
    snap = healthy()
    change(snap)
    try:
        res = fa.build(snap, CFG)
    except Exception as e:  # a crash on odd input is a test failure, not a selftest crash
        check("%s: build ran" % name, "raised " + type(e).__name__, "a result")
        continue
    by = {c["id"]: c["status"] for c in res["checks"]}
    if "*" in expect:
        check("%s: all %d checks PASS" % (name, len(by)), sorted(set(by.values())), ["PASS"])
    else:
        for cid in sorted(expect):
            check("%s: %s" % (name, cid), by.get(cid), expect[cid])
    check("%s: overall" % name, res["overall"], overall)

# ---- unit checks
res = fa.build(healthy(), CFG)
check("U01 healthy result has 29 checks", len(res["checks"]), 29)
check("U02 exit code PASS", res["exit_code"], 0)
check("U03 build is deterministic", json.dumps(fa.build(healthy(), CFG), sort_keys=True), json.dumps(res, sort_keys=True))
s = healthy()
lf(512)(s)
r2 = fa.build(s, CFG)
check("U04 exit code WARN", r2["exit_code"], 1)
check("U05 load_ratio field", r2["views"]["local"]["load_ratio"], 2.0)
s = healthy()
set_base_fee(L(s), 12)
r3 = fa.build(s, CFG)
check("U06 exit code FAIL", r3["exit_code"], 2)
check("U07 hex base fee c reads as 12 drops", r3["views"]["local"]["fs_base_fee_drops"], 12)
s = healthy()
errors(L(s))
r4 = fa.build(s, CFG)
check("U08 exit code UNKNOWN", r4["exit_code"], 3)
check("U09 failed methods listed", r4["views"]["local"]["rpc_failed"], sorted(fa.METHODS))
s = healthy()
queue(201)(s)
check("U10 queue_fill_pct field", fa.build(s, CFG)["views"]["local"]["queue_fill_pct"], 10.05)
check("U11 xrp_to_drops(1e-05)", fa.xrp_to_drops(1e-05), 10)
check("U12 xrp_to_drops(10)", fa.xrp_to_drops(10), 10000000)
check("U13 num rejects bool / text / fraction", [fa.num(True), fa.num("1e3"), fa.num(1.5), fa.num("-4")], [None] * 4)
check("U14 num accepts int and digit string", [fa.num(7), fa.num(" 42 "), fa.num(3.0)], [7, 42, 3])
check("U15 hexnum", [fa.hexnum("a"), fa.hexnum("FF"), fa.hexnum(""), fa.hexnum(10), fa.hexnum("xyz")], [10, 255, None, None, None])
check("U16 ratio guards zero and missing", [fa.ratio(1, 0), fa.ratio(None, 2), fa.ratio(3, 2)], [None, None, 1.5])
check("U17 above()", [fa.above(None, 1, 2), fa.above(1, 1, 2), fa.above(1.5, 1, 2), fa.above(2, 1, 2), fa.above(2.1, 1, 2)],
      ["UNKNOWN", "PASS", "WARN", "WARN", "FAIL"])
check("U18 only four methods can be sent", sorted(fa.METHODS), ["fee", "ledger_entry", "server_info", "server_state"])
try:
    fa.rpc_body("submit")
    refused = False
except ValueError:
    refused = True
check("U19 rpc_body refuses any other method", refused, True)
body = json.loads(fa.rpc_body("ledger_entry"))
check("U20 ledger_entry asks for the FeeSettings index in the validated ledger",
      body["params"][0], {"index": fa.FEE_SETTINGS_INDEX, "ledger_index": "validated"})
raw = json.dumps({"result": {"status": "success", "state": {
    "pubkey_node": "n9SECRETLOOKING", "pubkey_validator": "nHSECRETLOOKING", "hostid": "myhost",
    "ports": [{"port": "5005"}], "peers": 21, "load_base": 256, "load_factor": 256,
    "validated_ledger": {"base_fee": 10, "seq": 5, "extra": 1}}}})
red = fa.reduce_reply("server_state", raw)
check("U21 collection drops node keys, host id, ports, peers",
      red, {"status": "success", "state": {"load_base": 256, "load_factor": 256,
                                           "validated_ledger": {"base_fee": 10, "seq": 5}}})
check("U22 error reply kept as an error",
      fa.reduce_reply("fee", json.dumps({"result": {"status": "error", "error": "noNetwork", "error_message": "x"}})),
      {"status": "error", "error": "noNetwork", "error_message": "x"})
check("U23 garbage reply", fa.reduce_reply("fee", "<html>502</html>"), {"status": "error", "error": "unparseable reply"})
check("U24 transport failure recorded by class name only",
      fa.collect_source(lambda b, t: (_ for _ in ()).throw(OSError("connect to 192.0.2.1 failed")), 1)["fee"],
      {"status": "error", "error": "transport: OSError"})
txt = fa.render(r2)
check("U25 report shows the WARN line with its number", "[WARN   ] local.load" in txt and "load_ratio=2.0" in txt, True)
try:
    fa.load_config(None)
    cfg_ok = True
except Exception:
    cfg_ok = False
check("U26 default config loads", cfg_ok, True)
cfg2 = json.loads(json.dumps(CFG))
cfg2["expected"]["network_id"] = None
check("U27 network_id check left out when not configured",
      [c["id"] for c in fa.build(healthy(), cfg2)["checks"] if c["id"].endswith(".network_id")], ["views.network_id"])
cfg3 = json.loads(json.dumps(CFG))
cfg3["expected"]["base_fee_drops"] = 12
check("U28 expected value comes from the config",
      {c["id"]: c["status"] for c in fa.build(healthy(), cfg3)["checks"]}["local.base_fee"], "FAIL")
s = healthy()
s["sources"].pop("public")
check("U29 a source that was never collected is named as such",
      [c["detail"] for c in fa.build(s, CFG)["checks"] if c["id"] == "public.rpc"], ["no public source in the snapshot"])
import tempfile
with tempfile.TemporaryDirectory(prefix="feeaudit-selftest-") as td:
    p = os.path.join(td, "expected.json")
    with open(p, "w") as f:
        json.dump({"expected": {"base_fee_drops": 12}, "thresholds": {"seq_gap_warn": 9}}, f)
    c4 = fa.load_config(p)
    check("U30 config file overrides the defaults, the rest stays",
          [c4["expected"]["base_fee_drops"], c4["thresholds"]["seq_gap_warn"], c4["expected"]["reserve_base_drops"]],
          [12, 9, 10000000])
    with open(p, "w") as f:
        json.dump({"expected": {"base_fee": 12}}, f)
    try:
        fa.load_config(p)
        rejected = False
    except ValueError:
        rejected = True
    check("U31 misspelled config key is rejected", rejected, True)
    with open(p, "w") as f:
        json.dump({"expected": {"reserve_inc_drops": "lots"}}, f)
    try:
        fa.load_config(p)
        rejected = False
    except ValueError:
        rejected = True
    check("U32 non-numeric expected value is rejected", rejected, True)

if example_dir:
    os.makedirs(example_dir, exist_ok=True)
    s = healthy()
    lvl(1280)(s)
    queue(450)(s)
    set_reserve_base(P(s), 20000000)
    P(s)["fee"] = {"status": "error", "error": "transport: URLError"}
    with open(os.path.join(example_dir, "snapshot.json"), "w") as f:
        json.dump(s, f, indent=1, sort_keys=True)
        f.write("\n")
    r = fa.build(s, CFG)
    with open(os.path.join(example_dir, "result.json"), "w") as f:
        json.dump(r, f, indent=1, sort_keys=True)
        f.write("\n")
    with open(os.path.join(example_dir, "report.txt"), "w") as f:
        f.write(fa.render(r) + "\n")

print("selftest: %d assertions, %d ok, %d failed (%d fixtures, 32 unit checks)" % (ok + bad, ok, bad, len(CASES)))
sys.exit(1 if bad else 0)
