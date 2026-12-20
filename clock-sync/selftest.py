#!/usr/bin/env python3
"""selftest.py - offline tests for clocksync.py. No network, no node, no chronyc needed.

Prints one line per check and a TOTAL line. Exits 1 if any check fails.
Sections: data file, runbook, replay of fixtures/cases.json, coverage, negative controls
(remove a rule, a level, a decision row or a rule's cases, or move a number by one, and the tests must notice),
config overrides, collector parsers with recorded command output, command line.
"""
import contextlib
import copy
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import clocksync as cs  # noqa: E402

FX = os.path.join(HERE, "fixtures")
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}".rstrip())


def raises(fn, exc=cs.BadInput):
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cs.main(list(argv))
    return code, out.getvalue(), err.getvalue()


TH = cs.validate(load("thresholds.json"))
CASES = load("fixtures/cases.json")
HEALTHY = load("fixtures/base/healthy.json")
RULE_IDS = [r["id"] for r in TH["rules"]]


def replay_with(th, cases=CASES):
    lines, failures, results = cs.replay(th, cases, FX)
    return failures, results


# ---- data file
check("thresholds: every rule has a metric and every metric a rule", sorted(RULE_IDS) == sorted(cs.METRICS))
check("thresholds: every WARN and FAIL a rule can grade has a decision row", cs.uncovered(TH) == [], str(cs.uncovered(TH)))
check("thresholds: FAIL is never easier to reach than WARN on numeric rules",
      all((r["fail"]["value"] > r["warn"]["value"]) if r["warn"]["op"] == "ge" else (r["fail"]["value"] < r["warn"]["value"])
          for r in TH["rules"] if r.get("warn") and r.get("fail") and r["warn"]["op"] in ("ge", "le") and r["warn"]["op"] == r["fail"]["op"]))
for label, edit in [
    ("unknown op", lambda t: t["rules"][2]["warn"].update(op="gt")),
    ("number given as text", lambda t: t["rules"][2]["warn"].update(value="100")),
    ("true given as a number", lambda t: t["rules"][2]["warn"].update(value=True)),
    ("number where true/false is needed", lambda t: t["rules"][1]["fail"].update(value=1)),
    ("empty `in` list", lambda t: t["rules"][3]["fail"].update(value=[])),
    ("rule with neither level", lambda t: t["rules"][2].update(warn=None, fail=None)),
    ("duplicate rule id", lambda t: t["rules"].append(copy.deepcopy(t["rules"][0]))),
    ("rule without a metric", lambda t: t["rules"][0].update(id="made_up")),
    ("rule without `why`", lambda t: t["rules"][0].update(why="")),
    ("bad `requires`", lambda t: t["rules"][0].update(requires="ntpd")),
    ("decision naming an unknown rule", lambda t: t["decisions"][1]["when"]["any"][0].update(rule="made_up")),
    ("decision on state OK", lambda t: t["decisions"][1]["when"]["any"][0].update(states=["OK"])),
    ("decision with empty when", lambda t: t["decisions"][1].update(when={})),
    ("decision without read-only checks", lambda t: t["decisions"][1].update(read_only_checks=[])),
    ("duplicate decision id", lambda t: t["decisions"].append(copy.deepcopy(t["decisions"][1]))),
    ("unknown rule in all_ok", lambda t: t["decisions"][9]["when"].update(all_ok=["made_up"])),
    ("wrong schema", lambda t: t.update(schema="x")),
]:
    t = copy.deepcopy(TH)
    edit(t)
    check(f"thresholds rejected: {label}", raises(lambda: cs.validate(t)))
for cmd in ["`chronyc makestep`", "`systemctl restart chrony`", "`systemctl enable --now chrony`", "`timedatectl set-ntp true`", "`apt install chrony`", "`systemctl stop ntp`"]:
    t = copy.deepcopy(TH)
    t["decisions"][4]["read_only_checks"].append(cmd)
    check(f"thresholds rejected: {cmd} listed as a read-only check", raises(lambda: cs.validate(t)))
check("thresholds: a status command is accepted as a read-only check", not cs.CHANGING.search("`systemctl status chrony --no-pager`; `chronyc -n sourcestats`"))

# ---- runbook
with open(os.path.join(HERE, "runbook.tmpl.md")) as f:
    TEMPLATE = f.read()
with open(os.path.join(HERE, "RUNBOOK.md")) as f:
    RUNBOOK = f.read()
check("runbook: RUNBOOK.md is what render produces", cs.render(TH, TEMPLATE) == RUNBOOK)
check("runbook: render --check exits 0", cli("render", "--check")[0] == 0)
t = copy.deepcopy(TH)
t["rules"][4]["warn"]["value"] = 101
check("runbook: a changed threshold changes the document", cs.render(t, TEMPLATE) != RUNBOOK and "| >= 101 |" in cs.render(t, TEMPLATE))
n_op = sum(len(d["operator_decisions"]) for d in TH["decisions"])
check("runbook: every host-changing step carries the operator-decision label", RUNBOOK.count(cs.OPERATOR_LABEL) == n_op and n_op > 0, f"{RUNBOOK.count(cs.OPERATOR_LABEL)} labels, {n_op} steps")
check("runbook: every rule id is in the signals and thresholds tables", all(RUNBOOK.count(f"| `{rid}`") == 2 for rid in RULE_IDS))
check("runbook: every decision row is a heading", all(f"### {d['id']}. {d['symptom']}" in RUNBOOK for d in TH["decisions"]))
check("runbook: no placeholder left", "{{" not in RUNBOOK)
check("runbook: template with a placeholder twice is rejected", raises(lambda: cs.render(TH, TEMPLATE + "\n{{SIGNALS}}\n")))
changing = [ln for ln in RUNBOOK.splitlines() if ln.startswith("- ") and cs.CHANGING.search(ln) and not ln.startswith("- " + cs.OPERATOR_LABEL)]
sec5 = RUNBOOK.split("## 5. Things not to do in a hurry")[1]
check("runbook: outside section 5, no list item names a changing command without the label", all(ln in sec5 for ln in changing), str(changing[:2]))

# ---- replay
failures, RESULTS = replay_with(TH)
check(f"replay: all {len(CASES['cases'])} cases grade as written by hand", failures == 0, f"{failures} failed")
check("replay: case names are unique", len({c["name"] for c in CASES["cases"]}) == len(CASES["cases"]))
check("replay: base_states list every rule", all(sorted(v) == sorted(RULE_IDS) for v in CASES["base_states"].values()))
check("coverage: every rule has OK, UNKNOWN, each level, N/A where it applies, both sides of each number; every decision row is reached", cs.coverage(TH, RESULTS) == [], str(cs.coverage(TH, RESULTS)[:3]))
a = json.dumps(cs.grade(TH, HEALTHY), sort_keys=True)
check("grade: same snapshot, same bytes", a == json.dumps(cs.grade(TH, copy.deepcopy(HEALTHY)), sort_keys=True))
check("grade: a snapshot with another schema is bad input", raises(lambda: cs.grade(TH, {"schema": "x"})))

# ---- negative controls
for rid in RULE_IDS:
    t = copy.deepcopy(TH)
    t["rules"] = [r for r in t["rules"] if r["id"] != rid]
    for d in t["decisions"]:
        d["when"]["any"] = [x for x in d["when"].get("any", []) if x["rule"] != rid] or ([] if d["when"].get("any_unknown") else [{"rule": t["rules"][0]["id"], "states": ["FAIL"]}])
        if "all_ok" in d["when"]:
            d["when"]["all_ok"] = [x for x in d["when"]["all_ok"] if x != rid]
    f, _ = replay_with(t)
    check(f"control: without rule {rid} the replay fails", f > 0, f"{f} failures")
for r in TH["rules"]:
    for level in ("warn", "fail"):
        if r.get(level) is None or r.get("warn") is None or r.get("fail") is None:
            continue
        t = copy.deepcopy(TH)
        next(x for x in t["rules"] if x["id"] == r["id"])[level] = None
        f, _ = replay_with(t)
        check(f"control: without the {level} level of {r['id']} the replay fails", f > 0)
for r in TH["rules"]:
    for level in ("warn", "fail"):
        c = r.get(level)
        if c is None or c["op"] not in ("ge", "le"):
            continue
        for delta in (1, -1):
            t = copy.deepcopy(TH)
            next(x for x in t["rules"] if x["id"] == r["id"])[level]["value"] = c["value"] + delta
            f, _ = replay_with(t)
            check(f"control: {r['id']} {level} moved from {c['value']} to {c['value'] + delta} makes the replay fail", f > 0)
for d in TH["decisions"]:
    t = copy.deepcopy(TH)
    t["decisions"] = [x for x in t["decisions"] if x["id"] != d["id"]]
    f, _ = replay_with(t)
    check(f"control: without decision row {d['id']} the replay fails", f > 0)
t = copy.deepcopy(TH)
next(x for x in t["decisions"] if x["id"] == "D09")["when"].pop("all_ok")
check("control: D09 without its all_ok condition makes the replay fail", replay_with(t)[0] > 0)
for rid in RULE_IDS:
    keep = [c for c, res in RESULTS if next(x for x in res["rules"] if x["id"] == rid)["state"] in ("OK", "N/A")]
    check(f"control: some cases grade {rid} as WARN, FAIL or UNKNOWN", len(keep) < len(CASES["cases"]))
    _, res = replay_with(TH, dict(CASES, cases=keep))
    lack = [x for x in cs.coverage(TH, res) if x.startswith(rid + ":")]
    check(f"control: without those cases, coverage reports {rid} as lacking", len(lack) > 0)


def coverage_without(*names):
    left = dict(CASES, cases=[c for c in CASES["cases"] if c["name"] not in names])
    assert len(left["cases"]) == len(CASES["cases"]) - len(names)
    return cs.coverage(TH, replay_with(TH, left)[1])


check("control: without the two cases at exactly 100 ms, coverage asks for one", coverage_without("offset__100ms_fast", "offset__100ms_slow") == ["chrony_abs_offset_ms: no case exactly at the warn value 100"], str(coverage_without("offset__100ms_fast", "offset__100ms_slow")))
check("control: without the 99 ms case, coverage asks for one on the safe side", coverage_without("offset__99ms") == ["chrony_abs_offset_ms: no case just on the safe side of the warn value 100"], str(coverage_without("offset__99ms")))
check("control: without the case at exactly 1 reachable source, coverage asks for it and for the safe side of 0", coverage_without("sources__one_reachable") == ["chrony_reachable_sources: no case grades it WARN", "chrony_reachable_sources: no case exactly at the warn value 1", "chrony_reachable_sources: no case just on the safe side of the fail value 0"], str(coverage_without("sources__one_reachable")))
check("control: without the unreadable-clocksource cases, coverage asks for an UNKNOWN case", coverage_without("clocksource__not_read") == ["clocksource: no case grades it UNKNOWN"], str(coverage_without("clocksource__not_read")))
crash = copy.deepcopy(CASES)
crash["cases"][0]["patch"] = [["host.nothing.here", 1]]
lines, f, _ = cs.replay(TH, crash, FX)
check("control: a case that makes grading crash is reported as a failed case", f == 1 and lines == ["FAIL case healthy: grading crashed with KeyError"], str(lines))
t = copy.deepcopy(TH)
t["decisions"] = [d for d in t["decisions"] if d["id"] != "D11"]
check("control: a rule level with no decision row is reported", cs.uncovered(t) == [("clocksource", "WARN")], str(cs.uncovered(t)))
wrong = copy.deepcopy(CASES)
wrong["cases"][0]["exit"] = 1
check("control: a case with a wrong expected exit code fails the replay", replay_with(TH, wrong)[0] == 1)
wrong = copy.deepcopy(CASES)
wrong["cases"][0]["decisions"] = ["D01"]
check("control: a case with a wrong expected decision fails the replay", replay_with(TH, wrong)[0] == 1)
wrong = copy.deepcopy(CASES)
wrong["cases"][0]["expect"] = {"clocksource": "WARN"}
check("control: a case with a wrong expected state fails the replay", replay_with(TH, wrong)[0] == 1)

# ---- config overrides
t = copy.deepcopy(TH)
cs.apply_config(t, {"rules": {"chrony_abs_offset_ms": {"warn": 0.001}}})
res = cs.grade(cs.validate(t), HEALTHY)
check("config: a lowered warn value makes the healthy snapshot WARN on that rule only", [x["id"] for x in res["rules"] if x["state"] != "OK"] == ["chrony_abs_offset_ms"] and res["summary"]["exit_code"] == 1 and res["decisions"] == ["D04"])
check("config: the op is kept", next(r for r in t["rules"] if r["id"] == "chrony_abs_offset_ms")["warn"]["op"] == "ge")
for label, cfg in [("unknown rule", {"rules": {"made_up": {"warn": 1}}}), ("unknown key", {"rules": {"clocksource": {"why": "x"}}}),
                   ("level the rule does not have", {"rules": {"clocksource": {"fail": ["tsc"]}}}), ("top-level key", {"thresholds": {}})]:
    check(f"config rejected: {label}", raises(lambda: cs.apply_config(copy.deepcopy(TH), cfg)))
t = copy.deepcopy(TH)
cs.apply_config(t, {"rules": {"kernel_max_error_ms": {"warn": "100"}}})
check("config rejected: text where a number is needed", raises(lambda: cs.validate(t)))

# ---- collector, with recorded command output
with open(os.path.join(FX, "commands", "systemctl_show.txt")) as f:
    SYSTEMCTL = f.read()
with open(os.path.join(FX, "commands", "chronyc_tracking.csv")) as f:
    TRACKING = f.read()
with open(os.path.join(FX, "commands", "chronyc_sources.csv")) as f:
    SOURCES = f.read()
with open(os.path.join(FX, "commands", "timedatectl_show.txt")) as f:
    TIMEDATECTL = f.read()
RPC = load("fixtures/commands/rpc.json")
sent = []


def fake_run(argv, timeout=15):
    sent.append(argv)
    key = " ".join(argv[:3])
    table = {"systemctl show -p": SYSTEMCTL, "timedatectl show": TIMEDATECTL, "chronyc -c tracking": TRACKING, "chronyc -c sources": SOURCES}
    return 0, table[key if key in table else " ".join(argv[:2])]


def fake_call(live_exec, method, params):
    if method not in cs.RPC_ALLOWED or set(params) - cs.RPC_ALLOWED[method]:
        raise cs.BadInput("not allowed")
    calls.append((method, params))
    if method == "server_info":
        return RPC["server_info"]
    seq = RPC["validated_seq"] if params["ledger_index"] == "validated" else params["ledger_index"]
    return {"ledger": {"ledger_index": str(seq), "close_time": 853315198 - 3 * (RPC["validated_seq"] - seq), "parent_close_time": 853315195 - 3 * (RPC["validated_seq"] - seq),
                       "close_flags": 1 if seq == RPC["validated_seq"] - 2 else 0, "close_time_resolution": 10, "ledger_hash": "ABCD"}}


ticks = iter([1800000000.0, 1800000000.10, 1800000000.14, 1800000000.2])
calls = []
snap = cs.collect("fake", 20, run=fake_run, adjtimex=lambda: {"adjtimex_return": 0, "status": 0x2001, "maxerror_us": 8000, "esterror_us": 3, "freq_ppm": 5.9, "tai": 37},
                  read=lambda p: {"current_clocksource": "tsc\n", "available_clocksource": "tsc kvm-clock hpet acpi_pm \n"}[os.path.basename(p)], clock=lambda: next(ticks), call=fake_call)
h, n = snap["host"], snap["node"]
check("collect: one service listed once although it answers to two names; services that are not installed are left out", h["services"] == [{"id": "chrony.service", "active": True}, {"id": "ntp.service", "active": False}], str(h["services"]))
check("collect: kernel flag read from the status bits (0x2001 has no unsync bit)", h["kernel"]["unsync"] is False and h["kernel"]["maxerror_us"] == 8000)
check("collect: tracking fields land in the right places", h["chrony"]["tracking"] == {"stratum": 4, "ref_time_epoch": 1799999990.25, "system_offset_s": -0.000000794, "last_offset_s": 0.000000825, "rms_offset_s": 0.000002047, "freq_ppm": -5.896, "skew_ppm": 0.063, "root_delay_s": 0.000328509, "root_dispersion_s": 0.000317433, "update_interval_s": 16.2, "leap_status": "Normal"}, str(h["chrony"].get("tracking")))
check("collect: reach is read as octal (377 -> 255) and unreachable rows stay", [x["reach"] for x in h["chrony"]["sources"]] == [255, 0, 255, 3], str([x["reach"] for x in h["chrony"]["sources"]]))
check("collect: source offset and error come from the right columns", h["chrony"]["sources"][0]["offset_s"] == 0.000005725 and h["chrony"]["sources"][0]["error_s"] == 0.000485229 and h["chrony"]["sources"][0]["last_rx_s"] == 9)
blob = json.dumps(snap)
check("collect: no source name, reference id or address is stored", not any(x in blob for x in ("time-a.example", "time-b.example", "time-c.example", "time-d.example", "A9FEA97B", "refclock.example")))
check("collect: clocksource and timedatectl stored", h["clocksource"] == {"current": "tsc", "available": ["tsc", "kvm-clock", "hpet", "acpi_pm"]} and h["timedatectl"]["NTPSynchronized"] == "yes")
check("collect: only the two read-only methods are sent, ledger with ledger_index only", {m for m, _ in calls} == {"server_info", "ledger"} and all(set(p) <= {"ledger_index"} for _, p in calls) and len(calls) == 21, str(len(calls)))
check("collect: 20 ledger headers, newest first, flag kept", len(n["ledgers"]) == 20 and n["ledgers"][0]["seq"] == RPC["validated_seq"] and [x["close_flags"] for x in n["ledgers"][:4]] == [0, 0, 1, 0])
check("collect: server_info reduced to the fields used; no keys, hashes or peers kept", sorted(n["server_info"]) == ["build_version", "server_state", "time", "validated_age", "validated_seq"] and "pubkey" not in blob and "ABCD" not in blob and "hostid" not in blob, str(sorted(n["server_info"])))
check("collect: call times recorded around server_info", (n["rpc_sent_epoch"], n["rpc_received_epoch"], n["newest_read_epoch"]) == (1800000000.10, 1800000000.14, 1800000000.2))
res = cs.grade(TH, snap)
check("collect: the collected snapshot grades with 1 of 20 ledgers flagged = 5 %, everything OK", res["summary"]["exit_code"] == 0 and next(x for x in res["rules"] if x["id"] == "no_consensus_time_pct")["observed"] == 5.0, json.dumps(res["summary"]))
RPC2 = copy.deepcopy(RPC)
RPC2["server_info"]["info"]["validated_ledger"]["close_time_offset"] = 4294967196
saved, RPC = RPC, RPC2
ticks = iter([1800000000.0, 1800000000.10, 1800000000.14, 1800000000.2])
snap2 = cs.collect("fake", 20, run=fake_run, adjtimex=lambda: {"adjtimex_return": 5, "status": 0x40, "maxerror_us": 16000000, "esterror_us": 16000000, "freq_ppm": 0, "tai": 0},
                   read=lambda p: "tsc", clock=lambda: next(ticks), call=fake_call)
RPC = saved
res2 = cs.grade(TH, snap2)
st2 = {x["id"]: (x["state"], x["observed"]) for x in res2["rules"]}
check("collect: close_time_offset is taken from validated_ledger; -100 sent as unsigned grades FAIL with 100 observed", st2["close_time_offset_s"] == ("FAIL", 100), str(st2["close_time_offset_s"]))
check("collect: status 0x40 is the unsync bit; maxerror 16 s grades FAIL", st2["kernel_unsync"] == ("FAIL", True) and st2["kernel_max_error_ms"] == ("FAIL", 16000.0))


def run_no_chrony(argv, timeout=15):
    return (None, "") if argv[0] == "chronyc" else fake_run(argv)


def run_chrony_down(argv, timeout=15):
    return (1, "506 Cannot talk to daemon\n") if argv[0] == "chronyc" else fake_run(argv)


def run_chrony_short(argv, timeout=15):
    return (0, "A,B,4\n") if argv[:3] == ["chronyc", "-c", "tracking"] else fake_run(argv)


def run_sources_down(argv, timeout=15):
    return (1, "") if argv[:3] == ["chronyc", "-c", "sources"] else fake_run(argv)


def bad_adjtimex():
    raise OSError(1, "adjtimex failed")


def failing_call(live_exec, method, params):
    raise ValueError("server_info: noPermission")


common = dict(adjtimex=bad_adjtimex, read=lambda p: open("/nonexistent/clocksource"), clock=lambda: 1800000000.0)
s3 = cs.collect(None, 20, run=run_no_chrony, **common)
g3 = {x["id"]: x["state"] for x in cs.grade(TH, s3)["rules"]}
check("collect: no chronyc -> chrony rules N/A; no --live-exec -> node rules N/A", all(g3[r["id"]] == "N/A" for r in TH["rules"] if r.get("requires")))
check("collect: adjtimex error and unreadable clocksource -> UNKNOWN, not OK", g3["kernel_unsync"] == g3["kernel_max_error_ms"] == g3["clocksource"] == "UNKNOWN" and g3["sync_service_count"] == "OK")
s4 = cs.collect("fake", 20, run=run_chrony_down, call=failing_call, **common)
g4 = {x["id"]: x["state"] for x in cs.grade(TH, s4)["rules"]}
check("collect: chronyc present but failing -> chrony rules UNKNOWN; failed RPC -> node rules UNKNOWN", all(g4[r["id"]] == "UNKNOWN" for r in TH["rules"] if r.get("requires")), str(g4))
s5 = cs.collect(None, 20, run=run_chrony_short, **common)
check("collect: tracking output with the wrong number of fields -> chrony rules UNKNOWN", {x["id"]: x["state"] for x in cs.grade(TH, s5)["rules"]}["chrony_stratum"] == "UNKNOWN" and "14" in s5["host"]["chrony"]["error"])
s6 = cs.collect(None, 20, run=run_sources_down, **common)
g6 = {x["id"]: x["state"] for x in cs.grade(TH, s6)["rules"]}
check("collect: tracking read but sources failed -> all six chrony rules UNKNOWN, none graded on half the data", "tracking" in s6["host"]["chrony"] and all(g6[r["id"]] == "UNKNOWN" for r in TH["rules"] if r.get("requires") == "chrony"), str(g6))
check("collect: a method outside the read-only list is refused before anything is sent", raises(lambda: cs.rpc("false", "sign", {})) and raises(lambda: cs.rpc("false", "stop", {})))
check("collect: ledger with any parameter but ledger_index is refused", raises(lambda: cs.rpc("false", "ledger", {"ledger_index": 5, "transactions": True})))
check("collect: server_info with parameters is refused", raises(lambda: cs.rpc("false", "server_info", {"counters": True})))
check("collect: every command it runs is one of four read-only ones", {" ".join(a[:3]) if a[0] != "timedatectl" else " ".join(a[:2]) for a in sent} == {"systemctl show -p", "timedatectl show", "chronyc -c tracking", "chronyc -c sources"}, str({" ".join(a[:3]) for a in sent}))
check("parse: node time with and without fraction", cs.parse_node_time("2027-Jan-15 08:00:00.500000 UTC") == 1800000000.5 and cs.parse_node_time("2026-Dec-20 01:24:04 UTC") == 1797729844)

# ---- command line
tmp = tempfile.mkdtemp(prefix="clocksync-selftest-")
try:
    code, out, _ = cli("grade", "--snapshot", os.path.join(FX, "base", "healthy.json"), "--out", os.path.join(tmp, "r.json"))
    with open(os.path.join(tmp, "r.json")) as f:
        r = json.load(f)
    check("cli: grade on the healthy base prints 15 rule lines and a TOTAL line, exit 0", code == 0 and len(out.splitlines()) == 16 and out.splitlines()[-1] == "TOTAL rules=15 OK=15 WARN=0 FAIL=0 UNKNOWN=0 N/A=0 decisions=0 worst=OK exit=0", out.splitlines()[-1])
    check("cli: the result file holds the same summary", r["summary"] == {"OK": 15, "WARN": 0, "FAIL": 0, "UNKNOWN": 0, "N/A": 0, "worst": "OK", "exit_code": 0, "rules": 15})
    bad = cs.patched(HEALTHY, [["host.services.0.active", False], ["host.chrony.tracking.system_offset_s", 0.2]])
    with open(os.path.join(tmp, "bad.json"), "w") as f:
        json.dump(bad, f)
    code, out, _ = cli("grade", "--snapshot", os.path.join(tmp, "bad.json"))
    check("cli: FAIL and WARN -> exit 2, both decision rows printed with the operator label on changing steps", code == 2 and "DECISION D01:" in out and "DECISION D04:" in out and out.count("OPERATOR DECISION, NOT DONE HERE:") == 2 and "worst=FAIL exit=2" in out, out[-300:])
    check("cli: no changing command is printed as a read-only check", not any(cs.CHANGING.search(ln) for ln in out.splitlines() if ln.startswith("  read-only check:")))
    with open(os.path.join(tmp, "cfg.json"), "w") as f:
        json.dump({"rules": {"chrony_stratum": {"warn": 4}}}, f)
    code, out, _ = cli("grade", "--snapshot", os.path.join(FX, "base", "healthy.json"), "--config", os.path.join(tmp, "cfg.json"))
    check("cli: --config with stratum warn at 4 -> exit 1 and row D12", code == 1 and "WARN    chrony_stratum" in out and "DECISION D12:" in out)
    with open(os.path.join(tmp, "broken.json"), "w") as f:
        f.write("{not json")
    check("cli: unreadable snapshot -> exit 4", cli("grade", "--snapshot", os.path.join(tmp, "broken.json"))[0] == 4 and cli("grade", "--snapshot", os.path.join(tmp, "absent.json"))[0] == 4)
    check("cli: unreadable config -> exit 4", cli("grade", "--snapshot", os.path.join(FX, "base", "healthy.json"), "--config", os.path.join(tmp, "broken.json"))[0] == 4)
    check("cli: --ledgers 0 -> exit 4", cli("collect", "--ledgers", "0", "--out", os.path.join(tmp, "x.json"))[0] == 4)
    code, out, _ = cli("replay")
    check("cli: replay prints its total and exits 0", code == 0 and out.strip() == f"REPLAY cases={len(CASES['cases'])} passed={len(CASES['cases'])} failed=0 coverage_gaps=0", out.strip()[-120:])
finally:
    shutil.rmtree(tmp)

print(f"TOTAL checks={passed + failed} passed={passed} failed={failed}")
sys.exit(1 if failed else 0)
