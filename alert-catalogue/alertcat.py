#!/usr/bin/env python3
"""alertcat.py - alert catalogue for Post Fiat validator operators, with a replay checker.

The catalogue is rules.json: one entry per alert condition (source, threshold, reason,
meaning, first read-only steps). This tool is the only reader of that file:

  render   write CATALOGUE.md from rules.json (--check: fail if the file on disk differs)
  collect  take one read-only snapshot of a validator (4 admin RPC calls, /proc/meminfo,
           statvfs of one path, optionally one public VHS GET); only whitelisted fields
           are kept, so no key, address or host name reaches the snapshot
  eval     evaluate every rule against one snapshot: FIRING, OK, UNKNOWN or DISABLED
  replay   evaluate every rule against every recorded snapshot of a case list and compare
           the FIRING and UNKNOWN sets with the expected ones, exactly
  report   write FINDINGS.md from a result file

Read-only: `collect` can send only the methods in READ_ONLY, with no parameters.
Exit codes: 0 nothing firing, 1 something firing (or a replay/render check failed),
3 nothing firing but something UNKNOWN, 2 bad input.
Python 3.8+ standard library only.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import shlex
import subprocess
import sys
import urllib.request

VERSION = "1.0.0"
READ_ONLY = ("server_info", "validators", "feature", "validator_info")
SEVERITIES = ("critical", "warning", "info")
OVERRIDE_KEYS = ("threshold", "severity", "enabled")
RULE_KEYS = ("id", "title", "severity", "metric", "op", "threshold", "unit", "source",
             "rationale", "meaning", "first_steps")


class Missing(Exception):
    """The snapshot does not hold what a metric needs: the rule is UNKNOWN."""


class BadInput(Exception):
    """A file given to the tool is not usable: exit 2."""


# ---------------------------------------------------------------- snapshot access
def get(snap, path):
    cur = snap
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise Missing(f"{path}: not in the snapshot")
        cur = cur[part]
    return cur


def num(snap, path):
    v = get(snap, path)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise Missing(f"{path}: not a number")
    return v


def text(snap, path):
    v = get(snap, path)
    if not isinstance(v, str):
        raise Missing(f"{path}: not text")
    return v


def flag(snap, path):
    v = get(snap, path)
    if not isinstance(v, bool):
        raise Missing(f"{path}: not true/false")
    return v


def section(snap, name):
    v = get(snap, name)
    if not isinstance(v, dict) or not v:
        raise Missing(f"{name}: empty")
    return v


def parse_rpc_time(s):
    """'2028-Apr-21 16:12:16.000000000 UTC' -> aware datetime."""
    try:
        return dt.datetime.strptime(s[:20], "%Y-%b-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        raise Missing(f"time not understood: {s!r}")


def parse_iso(s):
    try:
        return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError):
        raise Missing(f"collected_at not understood: {s!r}")


# ---------------------------------------------------------------- metrics
def m_server_state(s):
    return text(s, "server_info.server_state")


def m_state_duration_s(s):
    v = get(s, "server_info.server_state_duration_us")
    if not isinstance(v, str) or not v.isdigit():
        raise Missing("server_info.server_state_duration_us: not a string of digits")
    return round(int(v) / 1e6, 1)


def m_uptime_s(s):
    return num(s, "server_info.uptime")


def m_has_validated_ledger(s):
    return isinstance(section(s, "server_info").get("validated_ledger"), dict)


def m_validated_age_s(s):
    return num(s, "server_info.validated_ledger.age")


def m_ledger_ranges(s):
    v = text(s, "server_info.complete_ledgers")
    if v.strip() == "empty":
        return 0
    return len([p for p in v.split(",") if p.strip()])


def m_peers(s):
    return num(s, "server_info.peers")


def m_amendment_blocked(s):
    v = section(s, "server_info").get("amendment_blocked", False)
    if not isinstance(v, bool):
        raise Missing("server_info.amendment_blocked: not true/false")
    return v


def m_unsupported_majority(s):
    pending = get(s, "feature.pending")
    if not isinstance(pending, list):
        raise Missing("feature.pending: not a list")
    n = 0
    for e in pending:
        if not isinstance(e, dict) or not isinstance(e.get("supported"), bool):
            raise Missing("feature.pending: an entry has no true/false `supported`")
        c, t = e.get("count"), e.get("threshold")
        if e["supported"] is False and isinstance(c, int) and isinstance(t, int) and c >= t:
            n += 1
    return n


def m_unl_days_left(s):
    exp = parse_rpc_time(text(s, "server_info.validator_list.expiration"))
    now = parse_iso(get(s, "collected_at"))
    return round((exp - now).total_seconds() / 86400, 2)


def m_unl_status(s):
    return text(s, "server_info.validator_list.status")


def m_quorum_excess(s):
    return num(s, "server_info.validation_quorum") - num(s, "validators.trusted_count")


def m_quorum_margin(s):
    own = 1 if text(s, "server_info.server_state") == "proposing" else 0
    return num(s, "server_info.last_close.proposers") + own - num(s, "server_info.validation_quorum")


def m_converge_time_s(s):
    return num(s, "server_info.last_close.converge_time_s")


def m_load_factor(s):
    return num(s, "server_info.load_factor")


def m_validator_key_set(s):
    return flag(s, "server_info.pubkey_validator_set")


def _agreement(s, window):
    missed = num(s, f"agreement.{window}.missed")
    total = num(s, f"agreement.{window}.total")
    if total <= 0:
        raise Missing(f"agreement.{window}.total: 0, nothing to judge")
    return round(100 * (1 - missed / total), 4)


def m_agreement_1h_pct(s):
    return _agreement(s, "1h")


def m_agreement_24h_pct(s):
    return _agreement(s, "24h")


def _pct(part, whole, what):
    if whole <= 0:
        raise Missing(f"{what}: total is 0")
    return round(100 * part / whole, 2)


def m_disk_free_pct(s):
    return _pct(num(s, "host.disk.free_bytes"), num(s, "host.disk.total_bytes"), "host.disk")


def m_mem_available_pct(s):
    return _pct(num(s, "host.mem.MemAvailable_kB"), num(s, "host.mem.MemTotal_kB"), "host.mem")


def m_swap_used_pct(s):
    total = num(s, "host.mem.SwapTotal_kB")
    free = num(s, "host.mem.SwapFree_kB")
    if total == 0:
        return 0.0
    return _pct(total - free, total, "host.mem swap")


METRICS = {n[2:]: f for n, f in sorted(globals().items()) if n.startswith("m_") and callable(f)}


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def op_lt(v, t):
    return v < t


def op_gt(v, t):
    return v > t


def op_eq(v, t):
    return v == t


def op_ne(v, t):
    return v != t


def op_not_in(v, t):
    return v not in t


OPS = {"lt": op_lt, "gt": op_gt, "eq": op_eq, "ne": op_ne, "not_in": op_not_in}
OP_WORDS = {"lt": "is below", "gt": "is above", "eq": "is", "ne": "is not", "not_in": "is not one of"}
NUMERIC_OPS = ("lt", "gt")


# ---------------------------------------------------------------- rules
def read_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        raise BadInput(f"{what}: cannot read {path}: {e.strerror}")
    except ValueError as e:
        raise BadInput(f"{what}: {path} is not JSON: {e}")


def check_threshold(rid, op, threshold):
    if op in NUMERIC_OPS and not is_number(threshold):
        raise BadInput(f"rule {rid}: threshold for `{op}` must be a number")
    if op == "not_in" and not isinstance(threshold, list):
        raise BadInput(f"rule {rid}: threshold for `not_in` must be a list")


def load_rules(path):
    doc = read_json(path, "rules")
    rules = doc.get("rules") if isinstance(doc, dict) else None
    if not isinstance(rules, list) or not rules:
        raise BadInput("rules: no `rules` list")
    seen = set()
    for r in rules:
        if not isinstance(r, dict):
            raise BadInput("rules: an entry is not an object")
        rid = r.get("id", "?")
        absent = [k for k in RULE_KEYS if k not in r]
        if absent:
            raise BadInput(f"rule {rid}: missing {', '.join(absent)}")
        if rid in seen:
            raise BadInput(f"rule {rid}: id used twice")
        seen.add(rid)
        if r["metric"] not in METRICS:
            raise BadInput(f"rule {rid}: unknown metric {r['metric']}")
        if r["op"] not in OPS:
            raise BadInput(f"rule {rid}: unknown op {r['op']}")
        if r["severity"] not in SEVERITIES:
            raise BadInput(f"rule {rid}: unknown severity {r['severity']}")
        check_threshold(rid, r["op"], r["threshold"])
        if not isinstance(r["first_steps"], list) or not r["first_steps"]:
            raise BadInput(f"rule {rid}: first_steps must be a non-empty list")
        src = r["source"]
        if (not isinstance(src, dict) or not src.get("command") or not isinstance(src.get("fields"), list)
                or not isinstance(src.get("snapshot"), list)):
            raise BadInput(f"rule {rid}: source needs `command`, `fields` and `snapshot`")
    return rules


def apply_overrides(rules, path):
    """Return a changed copy of the rules; the override file is {"rules": {id: {...}}}."""
    out = copy.deepcopy(rules)
    for r in out:
        r["enabled"] = True
    if not path:
        return out
    doc = read_json(path, "config")
    over = doc.get("rules") if isinstance(doc, dict) else None
    if not isinstance(over, dict):
        raise BadInput("config: no `rules` object")
    by_id = {r["id"]: r for r in out}
    for rid, change in sorted(over.items()):
        if rid not in by_id:
            raise BadInput(f"config: no rule called {rid}")
        if not isinstance(change, dict):
            raise BadInput(f"config: {rid} must be an object")
        for k, v in sorted(change.items()):
            if k not in OVERRIDE_KEYS:
                raise BadInput(f"config: {rid}.{k} cannot be set (allowed: {', '.join(OVERRIDE_KEYS)})")
            if k == "enabled" and not isinstance(v, bool):
                raise BadInput(f"config: {rid}.enabled must be true or false")
            if k == "severity" and v not in SEVERITIES:
                raise BadInput(f"config: {rid}.severity must be one of {', '.join(SEVERITIES)}")
            if k == "threshold":
                check_threshold(rid, by_id[rid]["op"], v)
            by_id[rid][k] = v
    return out


def evaluate(rules, snap):
    results = []
    for r in rules:
        res = {"id": r["id"], "severity": r["severity"], "metric": r["metric"], "op": r["op"],
               "threshold": r["threshold"], "unit": r["unit"], "observed": None, "why": ""}
        if not r.get("enabled", True):
            res["state"] = "DISABLED"
            res["why"] = "switched off in the config"
        else:
            try:
                v = METRICS[r["metric"]](snap)
                if r["op"] in NUMERIC_OPS and not is_number(v):
                    raise Missing(f"{r['metric']}: not a number")
                res["observed"] = v
                res["state"] = "FIRING" if OPS[r["op"]](v, r["threshold"]) else "OK"
            except Missing as e:
                res["state"] = "UNKNOWN"
                res["why"] = str(e)
            except TypeError:
                res["observed"] = None
                res["state"] = "UNKNOWN"
                res["why"] = "the value and the threshold cannot be compared"
        results.append(res)
    return results


def summarise(results):
    count = {"FIRING": 0, "OK": 0, "UNKNOWN": 0, "DISABLED": 0}
    for r in results:
        count[r["state"]] += 1
    return {"rules": len(results), "firing": count["FIRING"], "ok": count["OK"],
            "unknown": count["UNKNOWN"], "disabled": count["DISABLED"],
            "firing_ids": [r["id"] for r in results if r["state"] == "FIRING"],
            "unknown_ids": [r["id"] for r in results if r["state"] == "UNKNOWN"]}


def exit_code(summary):
    if summary["firing"] > 0:
        return 1
    if summary["unknown"] > 0:
        return 3
    return 0


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def dump(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")


def condition(r):
    return f"{r['metric']} {OP_WORDS[r['op']]} {json.dumps(r['threshold'])}" + (f" {r['unit']}" if r["unit"] else "")


def result_line(r):
    shown = "-" if r["observed"] is None else json.dumps(r["observed"])
    tail = f"  ({r['why']})" if r["why"] else ""
    return f"{r['state']:<8} {r['severity']:<8} {r['id']:<30} observed={shown}  fires when {condition(r)}{tail}"


# ---------------------------------------------------------------- render
def render(rules):
    out = ["# Alert catalogue for Post Fiat validator operators", "",
           "Generated from `rules.json` by `python3 alertcat.py render`. Do not edit by hand: "
           "`render --check` fails when this file and `rules.json` differ.", "",
           f"{len(rules)} alert conditions. Each one is evaluated by `alertcat.py eval` on a snapshot "
           "taken by `alertcat.py collect`; every threshold can be changed, or the rule switched off, "
           "in a config file (see README).", "",
           "A rule whose source is missing from the snapshot is reported **UNKNOWN**, never OK.", "",
           "| Alert | Severity | Fires when |", "| --- | --- | --- |"]
    for r in rules:
        out.append(f"| [`{r['id']}`](#{r['id']}) | {r['severity']} | `{condition(r)}` |")
    for r in rules:
        out += ["", f"## {r['id']}", "", f"**{r['title']}** ({r['severity']})", "",
                f"- Fires when: `{condition(r)}`",
                f"- Source command: `{r['source']['command']}`",
                "- Source fields: " + ", ".join(f"`{p}`" for p in r["source"]["fields"]),
                "- Snapshot fields read: " + ", ".join(f"`{p}`" for p in r["source"]["snapshot"]),
                f"- Why this threshold: {r['rationale']}",
                f"- What it means: {r['meaning']}", "",
                "First steps (read-only):", ""]
        out += [f"{i}. {step}" for i, step in enumerate(r["first_steps"], 1)]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- collect
def build_request(method):
    if method not in READ_ONLY:
        raise ValueError(f"{method}: not in the read-only list {READ_ONLY}")
    return json.dumps({"method": method, "params": [{}]})


def pick(src, keys):
    return {k: src[k] for k in keys if isinstance(src, dict) and k in src}


def build_snapshot(responses, meminfo_text, disk, vhs, now, errors):
    """Pure: raw RPC responses and host facts in, redacted snapshot out. Only the fields
    named here are copied, so keys, addresses and host ids cannot reach the snapshot."""
    snap = {"schema": 1, "collected_at": now, "errors": dict(errors)}

    info = (responses.get("server_info") or {}).get("result", {}).get("info")
    if isinstance(info, dict) and info:
        si = pick(info, ("build_version", "server_state", "server_state_duration_us", "uptime", "peers",
                         "complete_ledgers", "amendment_blocked", "load_factor", "validation_quorum"))
        if "last_close" in info:
            si["last_close"] = pick(info["last_close"], ("converge_time_s", "proposers"))
        if "validated_ledger" in info:
            si["validated_ledger"] = pick(info["validated_ledger"], ("age", "seq"))
        if "validator_list" in info:
            si["validator_list"] = pick(info["validator_list"], ("count", "expiration", "status"))
        si["pubkey_validator_set"] = info.get("pubkey_validator") not in (None, "", "none")
        snap["server_info"] = si
    elif "server_info" not in snap["errors"]:
        snap["errors"]["server_info"] = "no result.info in the response"

    val = (responses.get("validators") or {}).get("result")
    if isinstance(val, dict) and isinstance(val.get("trusted_validator_keys"), list):
        lists = val.get("publisher_lists")
        snap["validators"] = {"trusted_count": len(val["trusted_validator_keys"]),
                              "publisher_lists": len(lists) if isinstance(lists, list) else 0}
    elif "validators" not in snap["errors"]:
        snap["errors"]["validators"] = "no trusted_validator_keys in the response"

    feats = (responses.get("feature") or {}).get("result", {}).get("features")
    if isinstance(feats, dict) and feats:
        pending = []
        for fid in sorted(feats):
            e = feats[fid]
            if isinstance(e, dict) and e.get("enabled") is False:
                row = {"id": fid[:12]}
                row.update(pick(e, ("name", "supported", "count", "threshold", "vetoed")))
                pending.append(row)
        snap["feature"] = {"total": len(feats), "enabled": len(feats) - len(pending), "pending": pending}
    elif "feature" not in snap["errors"]:
        snap["errors"]["feature"] = "no result.features in the response"

    if isinstance(vhs, dict):
        agr = {"source": "vhs"}
        for w in ("1h", "24h", "30day"):
            a = vhs.get("agreement_" + w)
            if isinstance(a, dict):
                row = {}
                for k in ("missed", "total"):
                    try:
                        row[k] = int(a[k])
                    except (KeyError, TypeError, ValueError):
                        pass
                if "incomplete" in a:
                    row["incomplete"] = a["incomplete"]
                agr[w] = row
        snap["agreement"] = agr

    mem = {}
    for line in (meminfo_text or "").splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            parts = rest.split()
            if parts and parts[0].isdigit():
                mem[name + "_kB"] = int(parts[0])
    host = {}
    if mem:
        host["mem"] = mem
    if isinstance(disk, dict):
        host["disk"] = disk
    if host:
        snap["host"] = host
    return snap


def http_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "alertcat/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def cmd_collect(a):
    errors, responses = {}, {}
    for method in READ_ONLY:
        request = build_request(method)
        try:
            if a.rpc_dir:
                responses[method] = read_json(os.path.join(a.rpc_dir, method + ".json"), method)
            else:
                p = subprocess.run(shlex.split(a.live_exec), input=request.encode(),
                                   capture_output=True, timeout=30)
                responses[method] = json.loads(p.stdout.decode())
        except (BadInput, OSError, ValueError, subprocess.SubprocessError) as e:
            errors[method] = type(e).__name__ if not isinstance(e, BadInput) else "response not readable"
    # The master key is used once, to ask the public VHS for agreement figures. It is not stored.
    vhs = None
    if a.vhs_file:
        vhs = read_json(a.vhs_file, "vhs file")
    elif a.vhs:
        key = (responses.get("validator_info") or {}).get("result", {}).get("master_key")
        if not key:
            errors["agreement"] = "validator_info gave no master_key (not a validator?)"
        else:
            try:
                vhs = http_json(f"{a.vhs.rstrip('/')}/v1/network/validator/{key}")
            except (OSError, ValueError) as e:
                errors["agreement"] = "VHS request failed: " + type(e).__name__
    else:
        errors["agreement"] = "not collected (--no-vhs)"
    try:
        with open(a.meminfo, encoding="utf-8") as f:
            meminfo = f.read()
    except OSError as e:
        meminfo, errors["host.mem"] = "", f"cannot read meminfo: {e.strerror}"
    disk = None
    if a.disk_json:
        disk = read_json(a.disk_json, "disk file")
    else:
        try:
            st = os.statvfs(a.disk_path)
            disk = {"path": a.disk_path, "total_bytes": st.f_blocks * st.f_frsize,
                    "free_bytes": st.f_bavail * st.f_frsize}
        except OSError as e:
            errors["host.disk"] = f"statvfs failed: {e.strerror}"
    now = a.now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    snap = build_snapshot(responses, meminfo, disk, vhs, now, errors)
    dump(snap, a.out)
    si = snap.get("server_info", {})
    print(f"collect: {now} build={si.get('build_version', '?')} state={si.get('server_state', '?')} "
          f"sections={','.join(k for k in ('server_info', 'validators', 'feature', 'agreement', 'host') if k in snap)} "
          f"errors={len(snap['errors'])}")
    for k in sorted(snap["errors"]):
        print(f"collect: could not get {k}: {snap['errors'][k]}")
    print(f"collect: wrote {a.out}")
    return 0


# ---------------------------------------------------------------- eval / replay / report
def cmd_eval(a):
    rules = apply_overrides(load_rules(a.rules), a.config)
    snap = read_json(a.snapshot, "snapshot")
    if not isinstance(snap, dict):
        raise BadInput("snapshot: not an object")
    results = evaluate(rules, snap)
    summary = summarise(results)
    si = snap.get("server_info") if isinstance(snap.get("server_info"), dict) else {}
    print(f"alertcat {VERSION} eval: snapshot of {snap.get('collected_at', '?')} "
          f"build={si.get('build_version', '?')} state={si.get('server_state', '?')}")
    for r in results:
        print(result_line(r))
    print(f"TOTAL rules={summary['rules']} firing={summary['firing']} ok={summary['ok']} "
          f"unknown={summary['unknown']} disabled={summary['disabled']}")
    if a.out:
        dump({"tool": "alertcat", "version": VERSION, "rules_sha256": sha256_file(a.rules),
              "snapshot_sha256": sha256_file(a.snapshot), "config": bool(a.config),
              "collected_at": snap.get("collected_at"), "build_version": si.get("build_version"),
              "server_state": si.get("server_state"), "collect_errors": snap.get("errors", {}),
              "results": results, "summary": summary}, a.out)
    return exit_code(summary)


def replay(rules, cases, snap_dir):
    """Return (lines, failures). Every case: FIRING and UNKNOWN sets must equal the expected."""
    lines, failures = [], 0
    ids = [r["id"] for r in rules]
    seen = {rid: {"fire": 0, "boundary": 0, "unknown": 0} for rid in ids}
    for c in cases:
        snap = read_json(os.path.join(snap_dir, c["name"] + ".json"), "case snapshot")
        results = evaluate(rules, snap)
        s = summarise(results)
        want_f, want_u = sorted(c["expect_firing"]), sorted(c["expect_unknown"])
        ok = sorted(s["firing_ids"]) == want_f and sorted(s["unknown_ids"]) == want_u
        failures += 0 if ok else 1
        lines.append(f"{'PASS' if ok else 'FAIL'} case {c['name']:<34} kind={c['kind']:<8} "
                     f"firing={','.join(sorted(s['firing_ids'])) or '-'} unknown={len(s['unknown_ids'])}")
        if not ok:
            lines.append(f"     expected firing={want_f} unknown={want_u}")
            lines.append(f"     got      firing={sorted(s['firing_ids'])} unknown={sorted(s['unknown_ids'])}")
        state = {r["id"]: r["state"] for r in results}
        for rid in c.get("rules", []):
            if rid in seen and ok:
                if c["kind"] == "fire" and state[rid] == "FIRING":
                    seen[rid]["fire"] += 1
                if c["kind"] == "boundary" and state[rid] == "OK":
                    seen[rid]["boundary"] += 1
                if c["kind"] == "unknown" and state[rid] == "UNKNOWN":
                    seen[rid]["unknown"] += 1
    healthy = [c for c in cases if c["kind"] == "healthy"]
    ok = len(healthy) >= 2 and all(not c["expect_firing"] and not c["expect_unknown"] for c in healthy)
    failures += 0 if ok else 1
    lines.append(f"{'PASS' if ok else 'FAIL'} coverage: {len(healthy)} healthy snapshots, each expected fully quiet")
    for r in rules:
        need = ["fire", "unknown"] + (["boundary"] if r["op"] in NUMERIC_OPS else [])
        lacking = [k for k in need if seen[r["id"]][k] < 1]
        failures += 1 if lacking else 0
        got = " ".join(f"{k}={seen[r['id']][k]}" for k in ("fire", "boundary", "unknown"))
        lines.append(f"{'FAIL' if lacking else 'PASS'} coverage: {r['id']:<30} {got}"
                     + (f"  lacking {','.join(lacking)}" if lacking else ""))
    return lines, failures


def cmd_replay(a):
    rules = apply_overrides(load_rules(a.rules), None)
    doc = read_json(a.cases, "cases")
    cases = doc.get("cases") if isinstance(doc, dict) else None
    if not isinstance(cases, list):
        raise BadInput("cases: no `cases` list")
    lines, failures = replay(rules, cases, a.snapshots)
    for line in lines:
        print(line)
    print(f"REPLAY rules={len(rules)} cases={len(cases)} failures={failures}")
    return 1 if failures else 0


def cmd_render(a):
    textout = render(load_rules(a.rules))
    if a.check:
        try:
            with open(a.out, encoding="utf-8") as f:
                on_disk = f.read()
        except OSError:
            on_disk = None
        same = on_disk == textout
        print(f"render --check: {a.out} {'matches' if same else 'DIFFERS from'} {a.rules}")
        return 0 if same else 1
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(textout)
    print(f"render: wrote {a.out} ({len(textout.splitlines())} lines)")
    return 0


def cmd_report(a):
    res = read_json(a.result, "result")
    s = res["summary"]
    out = ["# Findings", "",
           f"Written by `alertcat.py report` from `{os.path.basename(a.result)}`; every figure below is a field of that file.", "",
           f"- Snapshot taken: {res['collected_at']}",
           f"- Node build: {res['build_version']}, server state: {res['server_state']}",
           f"- Rules: {s['rules']}; firing {s['firing']}, ok {s['ok']}, unknown {s['unknown']}, disabled {s['disabled']}",
           f"- Sources the collector could not get: {len(res['collect_errors'])}", "",
           "| State | Severity | Alert | Observed | Fires when |", "| --- | --- | --- | --- | --- |"]
    order = {"FIRING": 0, "UNKNOWN": 1, "OK": 2, "DISABLED": 3}
    for r in sorted(res["results"], key=lambda r: (order[r["state"]], r["id"])):
        shown = "-" if r["observed"] is None else json.dumps(r["observed"])
        out.append(f"| {r['state']} | {r['severity']} | `{r['id']}` | {shown} | `{condition(r)}` |")
    for k in sorted(res["collect_errors"]):
        out.append("")
        out.append(f"Not collected: `{k}`: {res['collect_errors'][k]}")
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"report: wrote {a.out}")
    return 0


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--version", action="version", version=VERSION)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("render")
    p.add_argument("--rules", default=os.path.join(here, "rules.json"))
    p.add_argument("--out", default=os.path.join(here, "CATALOGUE.md"))
    p.add_argument("--check", action="store_true")
    p = sp.add_parser("collect")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--live-exec", help="command that takes one JSON-RPC request on stdin and prints the response")
    g.add_argument("--rpc-dir", help="read <method>.json files instead of asking a node")
    p.add_argument("--vhs", default="https://vhs.testnet.postfiat.org")
    p.add_argument("--no-vhs", dest="vhs", action="store_const", const="")
    p.add_argument("--vhs-file", help="read the VHS validator record from a file")
    p.add_argument("--meminfo", default="/proc/meminfo")
    p.add_argument("--disk-path", default="/")
    p.add_argument("--disk-json", help="read the disk figures from a file")
    p.add_argument("--now", help="timestamp to record, YYYY-MM-DDTHH:MM:SSZ")
    p.add_argument("--out", required=True)
    p = sp.add_parser("eval")
    p.add_argument("--rules", default=os.path.join(here, "rules.json"))
    p.add_argument("--config")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--out")
    p = sp.add_parser("replay")
    p.add_argument("--rules", default=os.path.join(here, "rules.json"))
    p.add_argument("--cases", default=os.path.join(here, "fixtures", "cases.json"))
    p.add_argument("--snapshots", default=os.path.join(here, "fixtures", "snapshots"))
    p = sp.add_parser("report")
    p.add_argument("--result", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        return {"render": cmd_render, "collect": cmd_collect, "eval": cmd_eval,
                "replay": cmd_replay, "report": cmd_report}[a.cmd](a)
    except BadInput as e:
        print(f"alertcat: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
