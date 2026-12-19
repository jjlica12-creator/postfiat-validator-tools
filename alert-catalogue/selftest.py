#!/usr/bin/env python3
"""selftest.py - offline tests of alertcat.py, rules.json, CATALOGUE.md and the fixtures.

Prints one PASS/FAIL line per check and exits 1 if any check fails. Sends nothing to any
node or network: the collector is run against fixtures/rpc through fake_node.py and a
file:// address in place of the VHS.
"""
import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import alertcat as ac  # noqa: E402

TOOL = os.path.join(HERE, "alertcat.py")
FIX = os.path.join(HERE, "fixtures")
SNAP = os.path.join(FIX, "snapshots")
RPC = os.path.join(FIX, "rpc")
TOTAL = {"pass": 0, "fail": 0}


def check(name, ok, detail=""):
    TOTAL["pass" if ok else "fail"] += 1
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  [{detail}]" if detail and not ok else ""))
    return ok


def run(*args):
    p = subprocess.run([sys.executable, TOOL] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    return path


def states(rules, snap):
    return {r["id"]: r["state"] for r in ac.evaluate(rules, snap)}


def value(metric, snap):
    try:
        return ac.METRICS[metric](snap)
    except ac.Missing as e:
        return "Missing: " + str(e)


def drop(snap, path):
    out = copy.deepcopy(snap)
    cur = out
    parts = path.split(".")
    for p in parts[:-1]:
        cur = cur.get(p, {})
    cur.pop(parts[-1], None)
    return out


# ---- read-only check of every command the catalogue tells an operator to run
RPC_READ_METHODS = ("server_info", "validators", "feature", "validator_info", "peers",
                    "consensus_info", "validator_list_sites", "fee", "ledger_closed")
FIRST_WORDS = ("docker", "curl", "ss", "df", "du", "free", "uptime", "journalctl", "timedatectl",
               "grep", "ps", "swapon", "vmstat", "sort", "tail", "head")
DOCKER_READ = ("exec", "logs", "inspect", "stats", "system")
FORBIDDEN = re.compile(r"\b(restart|stop|start|rm|kill|reboot|prune|shutdown|systemctl|service|tee|mv|cp|"
                       r"chmod|chown|apt|apt-get|pip|sudo|sed|echo|dd|truncate|update|pull|run|compose)\b")
SUSPECT_FIRST = ("sudo", "systemctl", "rm", "kill", "service", "reboot", "apt", "sed", "mv", "cp", "echo", "sh", "bash")
RPC_CMD = re.compile(r"""^docker exec postfiatd curl -s localhost:5005 -d '\{"method":"([a-z_]+)"\}'$""")


def command_problem(cmd):
    """Return '' if the command only reads, else the reason it is refused."""
    if FORBIDDEN.search(cmd):
        return "forbidden word " + FORBIDDEN.search(cmd).group(1)
    if re.search(r"(?<![0-9&])>(?!&)", cmd.replace("2>&1", "")):
        return "writes to a file"
    for seg in cmd.split("|"):
        words = seg.split()
        if not words or words[0] not in FIRST_WORDS:
            return f"not a known read command: {(words or ['?'])[0]}"
    for m in re.finditer(r"(?:^|\|\s*|\$\()(docker (\S+)([^|)]*))", cmd):
        sub, rest = m.group(2), m.group(3).strip()
        if sub not in DOCKER_READ:
            return f"docker {sub} is not a read"
        if sub == "system" and not rest.startswith("df"):
            return "docker system: only df reads"
        if sub == "exec":
            mm = RPC_CMD.match(m.group(1).strip())
            if not mm or mm.group(1) not in RPC_READ_METHODS:
                return "docker exec: not one of the read-only RPC calls"
    for m in re.finditer(r"""-d '\{"method":"([a-z_]+)"\}'""", cmd):
        if m.group(1) not in RPC_READ_METHODS:
            return f"RPC method {m.group(1)} is not in the read list"
    return ""


def spans(text):
    return re.findall(r"`([^`]+)`", text)


def is_command(span):
    first = span.split()[0] if span.split() else ""
    return first in FIRST_WORDS or first in SUSPECT_FIRST


def main():
    tmp = tempfile.mkdtemp(prefix="alertcat-selftest-")
    try:
        return body(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def body(tmp):
    rules_path = os.path.join(HERE, "rules.json")
    rules = ac.apply_overrides(ac.load_rules(rules_path), None)
    ids = [r["id"] for r in rules]
    healthy = load(os.path.join(SNAP, "healthy.json"))
    limits = load(os.path.join(SNAP, "healthy_at_limits.json"))
    cases = load(os.path.join(FIX, "cases.json"))["cases"]

    print("## 1 rules file")
    check("rules: at least 20 rules, unique ids", len(ids) >= 20 and len(set(ids)) == len(ids), str(len(ids)))
    check("rules: every metric in the tool is used by a rule", sorted({r["metric"] for r in rules}) == sorted(ac.METRICS),
          str(sorted(set(ac.METRICS) - {r["metric"] for r in rules})))
    for r in rules:
        long_enough = all(len(r[k]) >= 40 for k in ("rationale", "meaning")) and len(r["first_steps"]) >= 2
        check(f"rules: {r['id']} has a reason, a meaning and at least 2 first steps", long_enough)

    print("## 2 replay: every rule against every recorded snapshot")
    lines, failures = ac.replay(rules, cases, SNAP)
    for line in lines:
        TOTAL["pass" if line.startswith("PASS") else "fail"] += 0 if line.startswith(" ") else 1
        print(line)
    check("replay: no failures", failures == 0, str(failures))
    kinds = {k: sum(1 for c in cases if c["kind"] == k) for k in ("healthy", "fire", "boundary", "unknown", "scenario")}
    check("replay: case list has all five kinds", all(v > 0 for v in kinds.values()), str(kinds))
    print(f"     cases by kind: {json.dumps(kinds, sort_keys=True)}")

    print("## 3 replay can fail (negative controls on the checker itself)")
    for c0 in (c for c in cases if c["kind"] == "fire"):
        wrong = [dict(c, expect_firing=[]) if c["name"] == c0["name"] else c for c in cases]
        _, f = ac.replay(rules, wrong, SNAP)
        check(f"control: expecting silence for {c0['name']} is reported", f >= 1)
    for c0 in (c for c in cases if c["kind"] == "boundary"):
        wrong = [dict(c, expect_firing=list(c["rules"])) if c["name"] == c0["name"] else c for c in cases]
        _, f = ac.replay(rules, wrong, SNAP)
        check(f"control: expecting an alert for {c0['name']} is reported", f >= 1)
    for rid in ids:
        fewer = [c for c in cases if not (c["kind"] == "fire" and rid in c["rules"])]
        out, f = ac.replay(rules, fewer, SNAP)
        named = any(line.startswith("FAIL coverage: " + rid + " ") and "lacking fire" in line for line in out)
        check(f"control: removing the firing cases of {rid} fails coverage", f >= 1 and named)
    for c0 in (c for c in cases if c["kind"] == "unknown"):
        wrong = [dict(c, expect_unknown=[]) if c["name"] == c0["name"] else c for c in cases]
        _, f = ac.replay(rules, wrong, SNAP)
        check(f"control: expecting nothing unknown for {c0['name']} is reported", f >= 1)
    for kind in ("boundary", "unknown"):
        for r in rules:
            if kind == "boundary" and r["op"] not in ac.NUMERIC_OPS:
                continue
            fewer = [c for c in cases if not (c["kind"] == kind and r["id"] in c["rules"])]
            out, f = ac.replay(rules, fewer, SNAP)
            named = any(line.startswith("FAIL coverage: " + r["id"] + " ") and "lacking " + kind in line for line in out)
            check(f"control: removing the {kind} cases of {r['id']} fails coverage", f >= 1 and named)
    one = [c for c in cases if c["name"] != "healthy_at_limits"]
    out, f = ac.replay(rules, one, SNAP)
    check("control: a case list with one healthy snapshot fails coverage",
          f >= 1 and any(line.startswith("FAIL coverage: 1 healthy") for line in out))
    for r in rules:
        if r["op"] in ac.NUMERIC_OPS:
            moved = copy.deepcopy(rules)
            for m in moved:
                if m["id"] == r["id"]:
                    m["threshold"] = r["threshold"] + (1 if r["op"] == "lt" else -1)
            _, f = ac.replay(moved, cases, SNAP)
            check(f"control: moving the threshold of {r['id']} by one breaks its boundary case", f >= 1)

    print("## 4 snapshots on disk are what make_fixtures.py writes")
    p = subprocess.run([sys.executable, os.path.join(HERE, "make_fixtures.py"), "--check"], capture_output=True, text=True)
    check("fixtures: make_fixtures.py --check", p.returncode == 0, p.stdout.strip()[-200:])

    print("## 5 catalogue and rules agree")
    rc, out, _ = run("render", "--check")
    check("render --check: CATALOGUE.md matches rules.json", rc == 0 and "matches" in out, out.strip())
    changed = load(rules_path)
    changed["rules"][0]["rationale"] += " Changed."
    rc, out, _ = run("render", "--check", "--rules", save(changed, os.path.join(tmp, "rules_changed.json")))
    check("render --check: fails after a rule is edited", rc == 1 and "DIFFERS" in out, out.strip())
    with open(os.path.join(HERE, "CATALOGUE.md"), encoding="utf-8") as f:
        catalogue = f.read()
    for r in rules:
        check(f"catalogue: section for {r['id']} with its condition",
              f"\n## {r['id']}\n" in catalogue and f"- Fires when: `{ac.condition(r)}`" in catalogue)

    print("## 6 a missing source is never reported OK")
    absent_means_false = {("amendment_blocked", "server_info.amendment_blocked")}
    for r in rules:
        for path in r["source"]["snapshot"]:
            base = limits if path == "server_info.amendment_blocked" else healthy
            try:
                ac.get(base, path)
                present = True
            except ac.Missing:
                present = False
            check(f"source: {r['id']} reads {path}, which is in the healthy snapshot", present)
            st = states(rules, drop(base, path)).get(r["id"])
            if (r["id"], path) in absent_means_false:
                check(f"source: without {path}, {r['id']} is OK (documented: absent means not blocked)", st == "OK", str(st))
            else:
                check(f"source: without {path}, {r['id']} is not OK", st in ("UNKNOWN", "FIRING"), str(st))

    print("## 7 every command in the catalogue only reads")
    n_cmd = 0
    for r in rules:
        texts = [r["source"]["command"]] + [s for step in r["first_steps"] for s in spans(step) if is_command(s)]
        n_cmd += len(texts)
        problems = [f"{t}: {command_problem(t)}" for t in texts if command_problem(t)]
        check(f"read-only: {r['id']} ({len(texts)} commands)", not problems, "; ".join(problems))
    check("read-only: more than 60 commands were checked", n_cmd > 60, str(n_cmd))
    print(f"     commands checked: {n_cmd}")
    for bad in ("docker restart postfiatd", "docker stop postfiatd", "docker system prune",
                """docker exec postfiatd curl -s localhost:5005 -d '{"method":"stop"}'""",
                """docker exec postfiatd curl -s localhost:5005 -d '{"method":"ledger_accept"}'""",
                "docker exec postfiatd cat /etc/postfiatd/postfiatd.cfg", "rm -rf /var/lib/docker", "df -h > /tmp/x",
                "sudo systemctl restart docker", "docker logs postfiatd | tee /tmp/log", "docker compose up -d",
                """curl -s https://rpc.testnet.postfiat.org -d '{"method":"submit"}'"""):
        check(f"read-only control: `{bad}` is refused", command_problem(bad) != "")

    print("## 8 config overrides")
    h = os.path.join(SNAP, "healthy.json")
    cfg = save({"rules": {"low_peers": {"threshold": 30}}}, os.path.join(tmp, "c1.json"))
    rc, out, _ = run("eval", "--snapshot", h, "--config", cfg)
    check("config: low_peers threshold 30 makes a 21-peer node fire, and nothing else",
          rc == 1 and "firing=1 " in out and any(line.startswith("FIRING") and " low_peers " in line for line in out.splitlines()), out[-200:])
    full = os.path.join(SNAP, "not_proposing__state_full.json")
    rc, out, _ = run("eval", "--snapshot", full)
    check("config: without a config a node in state full fires not_proposing (exit 1)", rc == 1 and "firing=1 " in out)
    cfg = save({"rules": {"not_proposing": {"threshold": ["full", "proposing"]}}}, os.path.join(tmp, "c2.json"))
    rc, out, _ = run("eval", "--snapshot", full, "--config", cfg)
    check("config: allowing state full silences it (exit 0)", rc == 0 and "firing=0 " in out, out[-200:])
    cfg = save({"rules": {"not_proposing": {"enabled": False}}}, os.path.join(tmp, "c3.json"))
    rc, out, _ = run("eval", "--snapshot", full, "--config", cfg)
    check("config: a switched-off rule is DISABLED, not OK",
          rc == 0 and "disabled=1" in out and any(line.startswith("DISABLED") and " not_proposing " in line for line in out.splitlines()))
    cfg = save({"rules": {"low_peers": {"severity": "critical"}}}, os.path.join(tmp, "c4.json"))
    rc, out, _ = run("eval", "--snapshot", os.path.join(SNAP, "low_peers__4.json"), "--config", cfg)
    check("config: severity can be changed", rc == 1 and any(re.match(r"FIRING +critical +low_peers ", line) for line in out.splitlines()))
    for label, bad in (("unknown rule", {"rules": {"no_such_rule": {"threshold": 1}}}),
                       ("unknown key", {"rules": {"low_peers": {"metric": "uptime_s"}}}),
                       ("text threshold for a numeric rule", {"rules": {"low_peers": {"threshold": "5"}}}),
                       ("true as a numeric threshold", {"rules": {"low_peers": {"threshold": True}}}),
                       ("enabled not true/false", {"rules": {"low_peers": {"enabled": "no"}}}),
                       ("unknown severity", {"rules": {"low_peers": {"severity": "page"}}}),
                       ("not_in threshold not a list", {"rules": {"not_proposing": {"threshold": "full"}}}),
                       ("no rules object", {"low_peers": {"threshold": 1}})):
        rc, out, err = run("eval", "--snapshot", h, "--config", save(bad, os.path.join(tmp, "bad.json")))
        check(f"config: {label} is refused (exit 2, nothing evaluated)", rc == 2 and "TOTAL" not in out and err.startswith("alertcat: "), err.strip())

    print("## 9 collector (against fixtures/rpc, nothing leaves this machine)")
    expected = load(os.path.join(RPC, "expected_snapshot.json"))
    fixed = ["--now", "2026-12-01T12:00:00Z", "--meminfo", os.path.join(RPC, "meminfo.txt"), "--disk-json", os.path.join(RPC, "disk.json")]
    s1 = os.path.join(tmp, "s1.json")
    rc, out, _ = run("collect", "--rpc-dir", RPC, "--vhs-file", os.path.join(RPC, "vhs", "v1", "network", "validator", "nFAKE-MASTER-KEY"), "--out", s1, *fixed)
    check("collect: from files gives the expected snapshot", rc == 0 and load(s1) == expected)
    check("collect: prints build and state", "build=1.0.9 state=proposing" in out and "errors=0" in out, out.strip())
    log = os.path.join(tmp, "requests.log")
    live = " ".join(shlex.quote(x) for x in (sys.executable, os.path.join(HERE, "fake_node.py"), RPC, log))
    s2 = os.path.join(tmp, "s2.json")
    rc, out, _ = run("collect", "--live-exec", live, "--vhs", "file://" + os.path.join(RPC, "vhs"), "--out", s2, *fixed)
    check("collect: through a command and a VHS address gives the same snapshot", rc == 0 and load(s2) == expected, out.strip()[-200:])
    sent = [json.loads(line) for line in open(log, encoding="utf-8") if line.strip()] if os.path.exists(log) else []
    check("collect: sent exactly server_info, validators, feature, validator_info, each with empty parameters",
          [q.get("method") for q in sent] == ["server_info", "validators", "feature", "validator_info"]
          and all(q.get("params") == [{}] for q in sent), str(sent))
    check("collect: READ_ONLY is those four methods", ac.READ_ONLY == ("server_info", "validators", "feature", "validator_info"))
    for m in ("stop", "ledger_accept", "connect", "validation_create", "log_level", "feature_vote"):
        try:
            ac.build_request(m)
            refused = False
        except ValueError:
            refused = True
        check(f"collect: a request for `{m}` cannot be built", refused)
    raw = open(s2, encoding="utf-8").read() if os.path.exists(s2) else "FAKE"
    for private in ("FAKE", "example.invalid", "2559", "hostid", "pubkey_node", "master_key", "manifest"):
        check(f"collect: the snapshot does not contain `{private}`", private not in raw)
    rc, out, _ = run("eval", "--snapshot", s2)
    check("collect: the collected snapshot evaluates fully quiet", rc == 0 and f"firing=0 ok={len(ids)} unknown=0" in out, out[-120:])
    part = os.path.join(tmp, "part")
    os.makedirs(part)
    shutil.copy(os.path.join(RPC, "server_info.json"), part)
    s3 = os.path.join(tmp, "s3.json")
    rc, out, _ = run("collect", "--rpc-dir", part, "--no-vhs", "--out", s3, *fixed)
    snap3 = load(s3) if os.path.exists(s3) else {}
    check("collect: failed sources are listed under errors and left out",
          rc == 0 and sorted(snap3.get("errors", {})) == ["agreement", "feature", "validator_info", "validators"]
          and "validators" not in snap3 and "feature" not in snap3 and "agreement" not in snap3, str(sorted(snap3.get("errors", {}))))
    rc, out, _ = run("eval", "--snapshot", s3)
    unknown_lines = sorted(line.split()[2] for line in out.splitlines() if line.startswith("UNKNOWN"))
    check("collect: their rules are UNKNOWN and the exit code is 3",
          rc == 3 and unknown_lines == ["agreement_1h_low", "agreement_24h_low", "quorum_unreachable", "unsupported_amendment_majority"], str(unknown_lines))
    responses = {m: load(os.path.join(RPC, m + ".json")) for m in ac.READ_ONLY}
    plain = copy.deepcopy(responses)
    plain["server_info"]["result"]["info"]["pubkey_validator"] = "none"
    snap = ac.build_snapshot(plain, "", None, None, "2026-12-01T12:00:00Z", {})
    check("collect: pubkey_validator `none` is recorded as no key, and the rule fires",
          snap.get("server_info", {}).get("pubkey_validator_set") is False and states(rules, snap).get("validator_key_unset") == "FIRING")
    check("collect: full feature ids are cut to 12 characters",
          [e.get("id") for e in expected.get("feature", {}).get("pending", [])] == ["BBBB00000000", "CCCC00000000"])
    s4 = os.path.join(tmp, "s4.json")
    rc, out, _ = run("collect", "--rpc-dir", RPC, "--no-vhs", "--disk-path", HERE, "--meminfo", os.path.join(RPC, "meminfo.txt"), "--out", s4)
    disk = (load(s4) if os.path.exists(s4) else {}).get("host", {}).get("disk", {})
    check("collect: statvfs of a real path gives a total and a smaller free figure",
          rc == 0 and ac.is_number(disk.get("total_bytes")) and ac.is_number(disk.get("free_bytes")) and 0 < disk.get("free_bytes", 0) <= disk.get("total_bytes", 0))

    print("## 10 exit codes, output and bad input")
    rc, out, _ = run("eval", "--snapshot", h)
    check("eval: healthy snapshot exits 0 with every rule OK", rc == 0 and out.strip().endswith(f"TOTAL rules={len(ids)} firing=0 ok={len(ids)} unknown=0 disabled=0"), out[-120:])
    check("eval: first line names the build and the state", "build=1.0.9 state=proposing" in out.splitlines()[0] if out else False)
    rc, out, _ = run("eval", "--snapshot", os.path.join(SNAP, "ledger_stale__21s.json"))
    check("eval: a firing rule exits 1 and prints the observed value",
          rc == 1 and any(re.match(r"FIRING +critical +ledger_stale +observed=21 +fires when validated_age_s is above 20 seconds", line) for line in out.splitlines()), out[:300])
    rc, out, _ = run("eval", "--snapshot", os.path.join(SNAP, "low_peers__field_missing.json"))
    check("eval: an UNKNOWN rule and nothing firing exits 3 and says why",
          rc == 3 and any(line.startswith("UNKNOWN") and "server_info.peers: not in the snapshot" in line for line in out.splitlines()))
    rc, out, _ = run("eval", "--snapshot", os.path.join(SNAP, "no_validated_ledger__absent.json"))
    check("eval: firing wins over unknown (exit 1)", rc == 1 and "firing=1 " in out and "unknown=1 " in out)
    notjson = os.path.join(tmp, "notjson.json")
    with open(notjson, "w") as f:
        f.write("{not json")
    for label, args in (("a snapshot that is not JSON", ["eval", "--snapshot", notjson]),
                        ("a snapshot file that does not exist", ["eval", "--snapshot", os.path.join(tmp, "nope.json")]),
                        ("a snapshot that is a list", ["eval", "--snapshot", save([1], os.path.join(tmp, "list.json"))])):
        rc, out, err = run(*args)
        check(f"bad input: {label} exits 2", rc == 2 and err.startswith("alertcat: ") and "TOTAL" not in out, err.strip())
    doc = load(rules_path)
    for label, edit in (("an unknown op", lambda d: d["rules"][1].update(op="le")),
                        ("an unknown metric", lambda d: d["rules"][1].update(metric="nothing")),
                        ("a duplicate id", lambda d: d["rules"][1].update(id=d["rules"][0]["id"])),
                        ("an unknown severity", lambda d: d["rules"][1].update(severity="page")),
                        ("a missing first_steps", lambda d: d["rules"][1].pop("first_steps")),
                        ("an empty first_steps", lambda d: d["rules"][1].update(first_steps=[])),
                        ("a text threshold on a numeric rule", lambda d: d["rules"][1].update(threshold="900")),
                        ("a source without snapshot fields", lambda d: d["rules"][1]["source"].pop("snapshot"))):
        d = copy.deepcopy(doc)
        edit(d)
        rc, out, err = run("eval", "--snapshot", h, "--rules", save(d, os.path.join(tmp, "badrules.json")))
        check(f"bad input: rules with {label} exit 2", rc == 2 and err.startswith("alertcat: rule") and "TOTAL" not in out, err.strip())

    print("## 11 result file, report and repeatability")
    r1, r2, fnd = os.path.join(tmp, "r1.json"), os.path.join(tmp, "r2.json"), os.path.join(tmp, "F.md")
    crash = os.path.join(SNAP, "scenario__node_two_minutes_after_a_crash.json")
    run("eval", "--snapshot", crash, "--out", r1)
    run("eval", "--snapshot", crash, "--out", r2)
    same = os.path.exists(r1) and os.path.exists(r2) and open(r1, "rb").read() == open(r2, "rb").read()
    check("result: two runs on one snapshot write the same bytes", same)
    res = load(r1) if os.path.exists(r1) else {}
    summary = res.get("summary", {})
    check("result: summary counts match the results list",
          summary.get("firing") == sum(1 for r in res.get("results", []) if r.get("state") == "FIRING") == 7
          and summary.get("unknown") == 1 and summary.get("ok") == len(ids) - 8, str(summary))
    check("result: records the hashes of the rules and the snapshot",
          res.get("rules_sha256") == ac.sha256_file(rules_path) and res.get("snapshot_sha256") == ac.sha256_file(crash))
    rc, out, _ = run("report", "--result", r1, "--out", fnd)
    report = open(fnd, encoding="utf-8").read() if os.path.exists(fnd) else ""
    rows = [line for line in report.splitlines() if line.startswith("| ") and "`" in line]
    check("report: one row per rule, firing rows first", len(rows) == len(ids) and all(r.startswith("| FIRING") for r in rows[:7]) and rows[7].startswith("| UNKNOWN"))
    check("report: the summary line carries the result's counts",
          f"- Rules: {len(ids)}; firing 7, ok {len(ids) - 8}, unknown 1, disabled 0" in report)

    print("## 12 small parts")
    check("unit: node time text is parsed", ac.parse_rpc_time("2028-Apr-21 16:12:16.000000000 UTC").isoformat() == "2028-04-21T16:12:16+00:00")
    check("unit: unl_days_left on the healthy snapshot", value("unl_days_left", healthy) == 507.18, str(value("unl_days_left", healthy)))
    check("unit: state duration is seconds", value("state_duration_s", healthy) == 864000.0)
    check("unit: quorum margin counts this node when proposing", value("quorum_margin", healthy) == 8)
    check("unit: agreement percent", value("agreement_24h_pct", healthy) == 99.9895, str(value("agreement_24h_pct", healthy)))
    check("unit: no swap configured reads as 0 percent used", value("swap_used_pct", limits) == 0.0)
    check("unit: true is not a number", ac.is_number(True) is False and ac.is_number(3) and ac.is_number(2.5))
    odd = [dict(r, threshold="5") for r in rules if r["id"] == "low_peers"]
    check("unit: a threshold that cannot be compared with the value gives UNKNOWN, not OK", states(odd, healthy).get("low_peers") == "UNKNOWN")
    check("unit: exit code 0 / 1 / 3", [ac.exit_code({"firing": f, "unknown": u}) for f, u in ((0, 0), (1, 0), (1, 2), (0, 2))] == [0, 1, 1, 3])

    print(f"SELFTEST checks={TOTAL['pass'] + TOTAL['fail']} pass={TOTAL['pass']} fail={TOTAL['fail']}")
    return 1 if TOTAL["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
