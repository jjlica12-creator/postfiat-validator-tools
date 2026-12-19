#!/usr/bin/env python3
"""rpc_doctest.py - keep an admin RPC field reference honest. Read-only, standard library only.

The reference (REFERENCE.md) names response fields of read-only RPC calls in tables.
This tool reads those tables and checks every named field path against real responses:
saved samples, or one live run against a node's admin RPC. A documented field that is
missing, or whose JSON type differs, is reported and makes the run exit 1.

  rpc_doctest.py paths  --reference REFERENCE.md
  rpc_doctest.py check  --reference REFERENCE.md --samples samples [--out result.json]
  rpc_doctest.py check  --reference REFERENCE.md \\
        --live-exec "sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-" \\
        [--save-samples DIR] [--out result.json]
  rpc_doctest.py report --live live.json --samples samples.json --out FINDINGS.md

Only the calls in READ_ONLY below can be sent, with exactly the parameters listed there.
A reference that names any other method or parameter is refused before anything is sent.

Exit codes: 0 all documented fields present with the documented type, 1 at least one
missing field, type mismatch or failed call, 2 the reference or the arguments are invalid.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request

VERSION = "1.0"

# method -> the exact parameter objects that may be sent with it
READ_ONLY = {
    "server_info": [{}],
    "server_state": [{}],
    "peers": [{}],
    "validators": [{}],
    "validator_list_sites": [{}],
    "consensus_info": [{}],
    "feature": [{}],            # with parameters this call can veto an amendment: never sent
    "fee": [{}],
    "get_counts": [{}],
    "validator_info": [{}],
    "ledger_closed": [{}],
    "ledger_current": [{}],
    "ledger": [{"ledger_index": "closed"}, {"ledger_index": "validated"}, {"ledger_index": "current"}],
}
JSON_TYPES = ("string", "integer", "number", "boolean", "object", "array", "null")
BAD = ("MISSING", "TYPE_MISMATCH")
STATUSES = ("OK", "MISSING", "TYPE_MISMATCH", "ABSENT_OPTIONAL", "UNVERIFIED_EMPTY", "NOT_CHECKED")

NODE_KEY = re.compile(r"n[1-9A-HJ-NP-Za-km-z]{40,}")
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
IPV6 = re.compile(r"\[[0-9A-Fa-f:]{2,}\]")
HASHLIKE = re.compile(r"[0-9A-Fa-f]{16,}|n[1-9A-HJ-NP-Za-km-z]{40,}|\d+|nREDACTED-\d+|PEER-\d+")
SENSITIVE_KEYS = ("hostid", "pubkey_node", "pubkey_validator", "public_key", "master_key",
                  "ephemeral_key", "manifest", "address", "pubkey_publisher", "peer_id",
                  "server_domain", "domain")
PORT_KEYS = ("port", "protocol")          # replaced only inside the "ports" list


# ---------------------------------------------------------------- reference parsing

def parse_type_cell(cell):
    """'string', 'boolean or string', 'object, optional' -> (types, optional) or None."""
    text = cell.strip()
    optional = False
    if text.endswith(", optional"):
        optional = True
        text = text[: -len(", optional")].strip()
    types = [t.strip() for t in text.split(" or ")]
    if not types or any(t not in JSON_TYPES for t in types):
        return None
    return types, optional


def request_allowed(method, params):
    return method in READ_ONLY and params in READ_ONLY[method]


def parse_reference(text):
    """Return (calls, errors). A call section is a '## ' heading followed by a Request: line."""
    calls, errors = [], []
    cur = None
    heading = None
    row_re = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*([^|]*?)\s*\|")
    for no, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            heading = line[3:].strip()
            cur = None
            continue
        m = re.match(r"^Request:\s*`(.+)`\s*$", line)
        if m:
            try:
                req = json.loads(m.group(1))
                method = req["method"]
                plist = req.get("params", [{}])
                params = plist[0] if plist else {}
                extra = [k for k in req if k not in ("method", "params")]
                if not isinstance(method, str) or not isinstance(params, dict) or len(plist) > 1 or extra:
                    raise ValueError("unexpected request shape")
            except (ValueError, KeyError, TypeError, IndexError) as e:
                errors.append("line %d: Request is not a usable JSON request (%s)" % (no, e))
                cur = None
                continue
            if not request_allowed(method, params):
                errors.append("line %d: %s with params %s is not on the read-only list; refused"
                              % (no, method, json.dumps(params, sort_keys=True)))
                cur = None
                continue
            cur = {"id": heading or method, "method": method, "params": params,
                   "sample": None, "fields": [], "line": no}
            if any(c["id"] == cur["id"] for c in calls):
                errors.append("line %d: second call section named '%s'" % (no, cur["id"]))
            calls.append(cur)
            continue
        m = re.match(r"^Sample:\s*`(.+)`\s*$", line)
        if m:
            if cur is None:
                errors.append("line %d: Sample line outside a call section" % no)
            else:
                cur["sample"] = m.group(1)
            continue
        m = row_re.match(line)
        if m:
            path, cell = m.group(1), m.group(2)
            if cur is None:
                errors.append("line %d: field row `%s` is not under a call section with a Request line" % (no, path))
                continue
            parsed = parse_type_cell(cell)
            if parsed is None:
                errors.append("line %d: `%s` has an unknown type '%s'" % (no, path, cell))
                continue
            if not (path == "result" or path.startswith("result.")) or ".." in path or path.endswith("."):
                errors.append("line %d: `%s` is not a path that starts at result" % (no, path))
                continue
            if any(f["path"] == path for f in cur["fields"]):
                errors.append("line %d: `%s` is documented twice in '%s'" % (no, path, cur["id"]))
                continue
            cur["fields"].append({"path": path, "types": parsed[0], "optional": parsed[1], "line": no})
    for c in calls:
        if not c["fields"]:
            errors.append("call '%s' documents no fields" % c["id"])
        if not c["sample"]:
            errors.append("call '%s' has no Sample line" % c["id"])
    if not calls and not errors:
        errors.append("no call sections found")
    return calls, errors


# ---------------------------------------------------------------- checking

def json_type(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, dict):
        return "object"
    return "array"


def type_ok(actual, expected):
    """'number' in the reference accepts an integer too; 'integer' does not accept a fraction."""
    if actual in expected:
        return True
    return actual == "integer" and "number" in expected


def split_path(path):
    segs = []
    for part in path.split("."):
        name = part
        depth = 0
        while name.endswith("[]"):
            name = name[:-2]
            depth += 1
        segs.append(("any", None) if name == "*" else ("key", name))
        segs.extend([("each", None)] * depth)
    return segs


def walk(value, segs):
    """Yield one ('value', v), ('missing', None), ('empty', None) or ('shape', type) per instance."""
    if not segs:
        yield ("value", value)
        return
    kind, name = segs[0]
    if kind == "key":
        if isinstance(value, dict) and name in value:
            for r in walk(value[name], segs[1:]):
                yield r
        else:
            yield ("missing", None)
        return
    wanted = list if kind == "each" else dict
    if not isinstance(value, wanted):
        yield ("shape", json_type(value))
    elif not value:
        yield ("empty", None)
    else:
        items = value if kind == "each" else [value[k] for k in sorted(value)]
        for item in items:
            for r in walk(item, segs[1:]):
                yield r


def check_field(doc, field):
    found = list(walk(doc, split_path(field["path"])))
    values = [v for k, v in found if k == "value"]
    seen = sorted(set(json_type(v) for v in values) | set(t for k, t in found if k == "shape"))
    wrong = sum(1 for v in values if not type_ok(json_type(v), field["types"]))
    wrong += sum(1 for k, _ in found if k == "shape")
    missing = sum(1 for k, _ in found if k == "missing")
    empty = sum(1 for k, _ in found if k == "empty")
    if wrong:
        status = "TYPE_MISMATCH"
    elif missing and not field["optional"]:
        status = "MISSING"
    elif values:
        status = "OK"
    elif missing:
        status = "ABSENT_OPTIONAL"
    else:
        status = "UNVERIFIED_EMPTY"
    return {"path": field["path"], "expected": field["types"], "optional": field["optional"],
            "status": status, "seen_types": seen, "instances": len(found), "present": len(values),
            "missing_instances": missing, "wrong_type_instances": wrong, "empty_parents": empty}


def norm_seg(seg):
    return "*" if HASHLIKE.fullmatch(seg) else seg


def leaf_paths(value, prefix, out):
    """Paths of every leaf (a scalar, or an empty object/array) with volatile keys shown as *."""
    if isinstance(value, dict) and value:
        for k in value:
            leaf_paths(value[k], prefix + [norm_seg(k)], out)
    elif isinstance(value, list) and value:
        for item in value:
            leaf_paths(item, prefix[:-1] + [prefix[-1] + "[]"], out)
    else:
        out.add(".".join(prefix))


def path_matches(doc_path, real_path):
    a, b = doc_path.split("."), real_path.split(".")
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        xs, ys = x.rstrip("[]"), y.rstrip("[]")
        if len(x) - len(xs) != len(y) - len(ys):
            return False
        if xs != "*" and xs != ys:
            return False
    return True


def extra_paths(doc, fields):
    """Leaf paths in the response that no table row names."""
    leaves = set()
    if isinstance(doc, dict):
        for k in doc:
            leaf_paths(doc[k], [norm_seg(k)], leaves)
    documented = [f["path"] for f in fields]
    return sorted(p for p in leaves if not any(path_matches(d, p) for d in documented))


def check_call(call, doc):
    out = {"id": call["id"], "method": call["method"], "params": call["params"],
           "sample": call["sample"], "status": "CHECKED", "error": None}
    result = doc.get("result") if isinstance(doc, dict) else None
    if not isinstance(result, dict) or result.get("status") != "success":
        out["status"] = "CALL_FAILED"
        err = result.get("error") if isinstance(result, dict) else None
        out["error"] = err if isinstance(err, str) else "no result object with status success"
        out["fields"] = [{"path": f["path"], "expected": f["types"], "optional": f["optional"],
                          "status": "NOT_CHECKED", "seen_types": [], "instances": 0, "present": 0,
                          "missing_instances": 0, "wrong_type_instances": 0, "empty_parents": 0}
                         for f in call["fields"]]
        out["extra_paths"] = []
    else:
        out["fields"] = [check_field(doc, f) for f in call["fields"]]
        out["extra_paths"] = extra_paths(doc, call["fields"])
    out["counts"] = dict((s, sum(1 for f in out["fields"] if f["status"] == s)) for s in STATUSES)
    out["counts"]["documented"] = len(out["fields"])
    out["counts"]["extra_paths"] = len(out["extra_paths"])
    return out


def totals_of(calls_out):
    t = dict((s, 0) for s in STATUSES)
    t["documented"] = 0
    t["extra_paths"] = 0
    for c in calls_out:
        for k in t:
            t[k] += c["counts"][k]
    t["calls"] = len(calls_out)
    t["calls_failed"] = sum(1 for c in calls_out if c["status"] == "CALL_FAILED")
    t["methods"] = len(set(c["method"] for c in calls_out))
    return t


def exit_code_for(totals, strict=False):
    bad = totals["MISSING"] + totals["TYPE_MISMATCH"] + totals["calls_failed"]
    if strict:
        bad += totals["UNVERIFIED_EMPTY"]
    return 1 if bad else 0


# ---------------------------------------------------------------- samples: redact and trim

def redact_string(s):
    s = NODE_KEY.sub("nREDACTED", s)
    s = IPV4.sub("IP-REDACTED", s)
    return IPV6.sub("[IP-REDACTED]", s)


def redact(value, parent=None):
    """Same shape and JSON types as the input, with keys, addresses and host names replaced."""
    if isinstance(value, dict):
        out = {}
        n = 0
        for k in value:
            nk = k
            if NODE_KEY.fullmatch(k):
                n += 1
                nk = "nREDACTED-%d" % n
            elif parent == "peer_positions":
                n += 1
                nk = "PEER-%d" % n
            v = value[k]
            hide = k in SENSITIVE_KEYS or (parent == "ports" and k in PORT_KEYS)
            if hide and isinstance(v, str):
                out[nk] = "REDACTED"
            elif hide and isinstance(v, list):
                out[nk] = ["REDACTED" for _ in v]
            else:
                out[nk] = redact(v, k)
        return out
    if isinstance(value, list):
        return [redact(v, parent) for v in value]
    if isinstance(value, str):
        return redact_string(value)
    return value


def shape_of(value):
    s = set()
    leaf_paths(value, ["x"], s)
    return s


def pick_covering(items, limit):
    """Keep at most `limit` items, choosing those that show field names not seen yet."""
    kept, seen = [], set()
    for i, item in enumerate(items):
        sh = shape_of(item)
        if i == 0 or not sh <= seen:
            kept.append(i)
            seen |= sh
        if len(kept) >= limit:
            break
    return kept


def trim(value, limit, stats):
    """Shorten long arrays and long objects with volatile keys, keeping every field name seen."""
    if isinstance(value, list):
        if len(value) > limit:
            keep = pick_covering(value, limit)
            stats["arrays_trimmed"] += 1
            stats["items_dropped"] += len(value) - len(keep)
            value = [value[i] for i in keep]
        return [trim(v, limit, stats) for v in value]
    if isinstance(value, dict):
        keys = list(value)
        if len(keys) > limit and all(HASHLIKE.fullmatch(k) for k in keys):
            keep = pick_covering([value[k] for k in keys], limit)
            stats["objects_trimmed"] += 1
            stats["items_dropped"] += len(keys) - len(keep)
            keys = [keys[i] for i in keep]
        return dict((k, trim(value[k], limit, stats)) for k in keys)
    return value


def dump_json(obj):
    return json.dumps(obj, indent=1, sort_keys=True) + "\n"


def save_samples(calls, docs, out_dir, limit, collected_at):
    os.makedirs(out_dir, exist_ok=True)
    index = {"collected_at": collected_at, "trim_limit": limit, "files": {}}
    for call in calls:
        doc = docs.get(call["id"])
        if doc is None:
            continue
        stats = {"arrays_trimmed": 0, "objects_trimmed": 0, "items_dropped": 0}
        text = dump_json(trim(redact(doc), limit, stats))
        name = os.path.basename(call["sample"])
        with open(os.path.join(out_dir, name), "w") as f:
            f.write(text)
        index["files"][name] = {"call": call["id"], "method": call["method"], "params": call["params"],
                                "sha256": hashlib.sha256(text.encode()).hexdigest(), "trimmed": stats}
    with open(os.path.join(out_dir, "INDEX.json"), "w") as f:
        f.write(dump_json(index))
    return index


# ---------------------------------------------------------------- transport (read-only calls)

def send(call, live_exec, live_url, timeout):
    """Send one allow-listed request. Returns the parsed response, or an error object."""
    if not request_allowed(call["method"], call["params"]):
        raise RuntimeError("refusing to send %s: not on the read-only list" % call["method"])
    body = json.dumps({"method": call["method"], "params": [call["params"]]})
    try:
        if live_exec:
            p = subprocess.run(shlex.split(live_exec), input=body.encode(), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=timeout)
            raw = p.stdout
        else:
            req = urllib.request.Request(live_url, data=body.encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
        doc = json.loads(raw.decode())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"result": {"status": "error", "error": "transport: %s" % type(e).__name__}}
    return doc


# ---------------------------------------------------------------- commands

def read_text(path):
    with open(path) as f:
        return f.read()


def load_reference(path):
    text = read_text(path)
    calls, errors = parse_reference(text)
    return text, calls, errors


def run_check(ref_text, calls, docs, mode, meta=None, strict=False):
    calls_out = [check_call(c, docs.get(c["id"])) for c in calls]
    totals = totals_of(calls_out)
    result = {"tool": "rpc_doctest", "version": VERSION, "mode": mode,
              "reference_sha256": hashlib.sha256(ref_text.encode()).hexdigest(),
              "totals": totals, "calls": calls_out, "exit_code": exit_code_for(totals, strict)}
    result.update(meta or {})
    return result


def print_result(result, out=None):
    w = (out or sys.stdout).write
    w("rpc_doctest %s  mode=%s  reference sha256=%s\n" % (result["version"], result["mode"],
                                                          result["reference_sha256"][:16]))
    w("%-22s %5s %4s %7s %8s %8s %6s %6s\n" % ("call", "docd", "ok", "missing", "mismatch",
                                               "optional", "empty", "extra"))
    for c in result["calls"]:
        n = c["counts"]
        w("%-22s %5d %4d %7d %8d %8d %6d %6d%s\n" % (
            c["id"][:22], n["documented"], n["OK"], n["MISSING"], n["TYPE_MISMATCH"],
            n["ABSENT_OPTIONAL"], n["UNVERIFIED_EMPTY"], n["extra_paths"],
            "" if c["status"] == "CHECKED" else "  CALL_FAILED: %s" % c["error"]))
    for c in result["calls"]:
        for f in c["fields"]:
            if f["status"] in BAD:
                w("%s  %s  %s  documented %s, seen %s, missing in %d of %d, wrong type in %d\n" % (
                    f["status"], c["id"], f["path"], " or ".join(f["expected"]),
                    "/".join(f["seen_types"]) or "nothing", f["missing_instances"], f["instances"],
                    f["wrong_type_instances"]))
    t = result["totals"]
    w("TOTAL calls=%d methods=%d documented=%d ok=%d missing=%d type_mismatch=%d absent_optional=%d "
      "unverified_empty=%d calls_failed=%d extra_paths=%d exit=%d\n" % (
          t["calls"], t["methods"], t["documented"], t["OK"], t["MISSING"], t["TYPE_MISMATCH"],
          t["ABSENT_OPTIONAL"], t["UNVERIFIED_EMPTY"], t["calls_failed"], t["extra_paths"],
          result["exit_code"]))


def cmd_paths(args):
    _, calls, errors = load_reference(args.reference)
    for c in calls:
        opt = sum(1 for f in c["fields"] if f["optional"])
        print("%-22s %-22s params=%s fields=%d optional=%d sample=%s" % (
            c["id"][:22], c["method"], json.dumps(c["params"], sort_keys=True), len(c["fields"]), opt, c["sample"]))
    print("calls=%d methods=%d fields=%d errors=%d" % (
        len(calls), len(set(c["method"] for c in calls)), sum(len(c["fields"]) for c in calls), len(errors)))
    for e in errors:
        print("ERROR " + e)
    return 2 if errors else 0


def cmd_check(args):
    ref_text, calls, errors = load_reference(args.reference)
    if errors:
        for e in errors:
            sys.stderr.write("ERROR " + e + "\n")
        return 2
    modes = [bool(args.samples), bool(args.live_exec), bool(args.live_url)]
    if sum(modes) != 1:
        sys.stderr.write("ERROR give exactly one of --samples, --live-exec, --live-url\n")
        return 2
    docs, meta = {}, {}
    if args.samples:
        mode = "samples"
        for c in calls:
            path = os.path.join(args.samples, os.path.basename(c["sample"]))
            try:
                docs[c["id"]] = json.loads(read_text(path))
            except (OSError, ValueError):
                docs[c["id"]] = {"result": {"status": "error", "error": "sample file missing or not JSON"}}
        try:
            meta["collected_at"] = json.loads(read_text(os.path.join(args.samples, "INDEX.json"))).get("collected_at")
        except (OSError, ValueError):
            meta["collected_at"] = None
    else:
        mode = "live"
        for c in calls:
            docs[c["id"]] = send(c, args.live_exec, args.live_url, args.timeout)
        meta["checked_at"] = args.now or __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())
        info = docs.get(calls[0]["id"], {})
        for c in calls:
            if c["method"] == "server_info":
                info = docs[c["id"]]
        res = info.get("result") if isinstance(info, dict) else None
        inf = res.get("info") if isinstance(res, dict) else None
        meta["build_version"] = inf.get("build_version") if isinstance(inf, dict) else None
        if args.save_samples:
            good = dict((k, v) for k, v in docs.items()
                        if isinstance(v, dict) and isinstance(v.get("result"), dict)
                        and v["result"].get("status") == "success")
            save_samples(calls, good, args.save_samples, args.trim, meta["checked_at"])
    result = run_check(ref_text, calls, docs, mode, meta, args.strict)
    if args.out:
        with open(args.out, "w") as f:
            f.write(dump_json(result))
    print_result(result)
    return result["exit_code"]


def field_index(result):
    return dict(((c["id"], f["path"]), f) for c in result["calls"] for f in c["fields"])


def build_report(live, samples):
    """FINDINGS text made only from the two result files, so every figure is a field in them."""
    L = []
    lt, st = live["totals"], samples["totals"]
    L.append("# Findings: admin RPC field reference check")
    L.append("")
    L.append("Generated by `rpc_doctest.py report` from `live_result.json` and `samples_result.json`. "
             "Every figure below is read from those two files.")
    L.append("")
    L.append("- Node build: `%s`, live check at %s." % (live.get("build_version"), live.get("checked_at")))
    L.append("- Reference SHA-256: `%s` (live) and `%s` (samples)." % (live["reference_sha256"], samples["reference_sha256"]))
    L.append("")
    L.append("| | Live node | Saved samples |")
    L.append("| --- | --- | --- |")
    for label, key in (("Calls checked", "calls"), ("Distinct methods", "methods"),
                       ("Documented fields", "documented"), ("Present with documented type (OK)", "OK"),
                       ("Missing", "MISSING"), ("Type mismatch", "TYPE_MISMATCH"),
                       ("Optional and not present", "ABSENT_OPTIONAL"),
                       ("Parent array or object empty, so not verified", "UNVERIFIED_EMPTY"),
                       ("Calls failed", "calls_failed"), ("Response paths the reference does not name", "extra_paths")):
        L.append("| %s | %d | %d |" % (label, lt[key], st[key]))
    L.append("| Exit code | %d | %d |" % (live["exit_code"], samples["exit_code"]))
    L.append("")
    L.append("## Per call")
    L.append("")
    L.append("| Call | Documented | OK live | OK samples | Missing live | Mismatch live | Optional absent live | Empty live | Extra live |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    sc = dict((c["id"], c) for c in samples["calls"])
    for c in live["calls"]:
        n = c["counts"]
        s_ok = sc[c["id"]]["counts"]["OK"] if c["id"] in sc else 0
        L.append("| %s | %d | %d | %d | %d | %d | %d | %d | %d |" % (
            c["id"], n["documented"], n["OK"], s_ok, n["MISSING"], n["TYPE_MISMATCH"],
            n["ABSENT_OPTIONAL"], n["UNVERIFIED_EMPTY"], n["extra_paths"]))
    for title, res in (("live node", live), ("saved samples", samples)):
        L.append("")
        L.append("## Documented fields not confirmed on the %s" % title)
        L.append("")
        rows = [(c["id"], f) for c in res["calls"] for f in c["fields"] if f["status"] != "OK"]
        if not rows:
            L.append("None.")
        for cid, f in rows:
            L.append("- `%s` in %s: %s (documented %s%s)" % (
                f["path"], cid, f["status"], " or ".join(f["expected"]), ", optional" if f["optional"] else ""))
    L.append("")
    L.append("## Fields whose status differs between the live node and the samples")
    L.append("")
    li, si = field_index(live), field_index(samples)
    diff = [(k, li[k]["status"], si[k]["status"]) for k in sorted(li) if k in si and li[k]["status"] != si[k]["status"]]
    if not diff:
        L.append("None.")
    for (cid, path), a, b in diff:
        L.append("- `%s` in %s: live %s, samples %s" % (path, cid, a, b))
    L.append("")
    L.append("## Response paths on the live node that the reference does not name")
    L.append("")
    L.append("Names only. Keys that change from node to node (hashes, public keys, numbers) are shown as `*`.")
    L.append("")
    for c in live["calls"]:
        if c["extra_paths"]:
            L.append("- %s (%d): %s" % (c["id"], len(c["extra_paths"]), ", ".join("`%s`" % p for p in c["extra_paths"])))
    if not any(c["extra_paths"] for c in live["calls"]):
        L.append("None.")
    return "\n".join(L) + "\n"


def cmd_report(args):
    try:
        live = json.loads(read_text(args.live))
        samples = json.loads(read_text(args.samples))
    except (OSError, ValueError) as e:
        sys.stderr.write("ERROR cannot read result files: %s\n" % e)
        return 2
    with open(args.out, "w") as f:
        f.write(build_report(live, samples))
    print("wrote %s" % os.path.basename(args.out))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check an admin RPC field reference against real responses (read-only).")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("paths", help="list the calls and field counts found in the reference")
    p.add_argument("--reference", required=True, metavar="FILE")
    c = sub.add_parser("check", help="check every documented field path against samples or a live node")
    c.add_argument("--reference", required=True, metavar="FILE")
    c.add_argument("--samples", metavar="DIR", help="folder of saved responses (file names from the Sample: lines)")
    c.add_argument("--live-exec", metavar="CMD", help="command that takes a JSON-RPC body on stdin and prints the response")
    c.add_argument("--live-url", metavar="URL", help="admin RPC as an http URL (instead of --live-exec)")
    c.add_argument("--save-samples", metavar="DIR", help="with a live run: also save redacted, trimmed responses here")
    c.add_argument("--trim", type=int, default=3, metavar="N", help="longest array kept in a saved sample (default 3)")
    c.add_argument("--out", metavar="FILE", help="write the full result as JSON")
    c.add_argument("--strict", action="store_true", help="also exit 1 when a field could not be verified (empty parent)")
    c.add_argument("--timeout", type=float, default=15.0)
    c.add_argument("--now", metavar="UTC", help=argparse.SUPPRESS)
    r = sub.add_parser("report", help="write FINDINGS.md from a live result and a samples result")
    r.add_argument("--live", required=True, metavar="FILE")
    r.add_argument("--samples", required=True, metavar="FILE")
    r.add_argument("--out", required=True, metavar="FILE")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2
    if args.cmd == "paths":
        return cmd_paths(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "report":
        return cmd_report(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
