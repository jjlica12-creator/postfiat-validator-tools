#!/usr/bin/env python3
"""Negative UNL status checker for a Post Fiat validator. Read-only, standard library only.

  nunl.py extract --validators F --server-info F --nunl F [--header F ...] [--own-key KEY]
        turn saved replies of read-only admin calls into one small bundle (JSON on
        stdout) in which every validator key is replaced by a short id
  nunl.py check BUNDLE [--json OUT]
        report who is on the Negative UNL, since when, pending changes, the next flag
        ledger, the quorum the node reports against the rule, and whether the
        operator's own key is affected. Exit 0 OK, 1 WARN, 2 FAIL
  nunl.py table UNL_SIZE
        quorum and margin for every possible number of disabled validators
  nunl.py refs DIR | --fetch
        compare every source citation in refs.json with the source files

The rules and the source lines they come from are in RUNBOOK.md and refs.json.
"""
import argparse
import hashlib
import json
import math
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLAG_INTERVAL = 256  # ledgers between flag ledgers (refs.json: flag_interval)
GRADES = ["OK", "WARN", "FAIL"]
KEY_ID = re.compile(r"^k_[0-9a-f]{12}$")
B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
NODE_PUBLIC = 0x1C  # type byte of a node public key in base58 form
# Index of the NegativeUNL ledger object: first half of SHA-512 of the two bytes 00 4E.
NUNL_INDEX = hashlib.sha512(b"\x00N").hexdigest()[:64].upper()


class BadInput(Exception):
    pass


def f32(value):
    """Round to a 32-bit float, as the node's arithmetic on `float` does."""
    return struct.unpack("f", struct.pack("f", value))[0]


def quorum_rule(unl, effective):
    """max(ceil(effective * 0.67f), ceil(unl * 0.6f)) in 32-bit float arithmetic."""
    return max(math.ceil(f32(effective * f32(0.67))), math.ceil(f32(unl * f32(0.6))))


def max_listed(unl):
    """At most ceil(25 %) of the UNL can be on the Negative UNL."""
    return math.ceil(unl * 0.25)


def b58_decode_node_public(text):
    """33 key bytes from a base58 node public key; BadInput if it is not one."""
    if not isinstance(text, str) or not text or any(c not in B58 for c in text):
        raise BadInput("not a base58 node public key")
    number = 0
    for char in text:
        number = number * 58 + B58.find(char)
    raw = number.to_bytes(38, "big") if number < 1 << 304 else b""
    if len(raw) != 38 or raw[0] != NODE_PUBLIC:
        raise BadInput("not a base58 node public key")
    if hashlib.sha256(hashlib.sha256(raw[:34]).digest()).digest()[:4] != raw[34:]:
        raise BadInput("base58 key with a wrong checksum")
    return raw[1:34]


def b58_encode_node_public(key):
    raw = bytes([NODE_PUBLIC]) + key
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    number, out = int.from_bytes(raw, "big"), ""
    while number:
        number, rest = divmod(number, 58)
        out = B58[rest] + out
    return out


def hex_key(text):
    if not isinstance(text, str) or not re.fullmatch(r"(ED|02|03)[0-9A-F]{64}", text.upper()):
        raise BadInput("not a 33-byte public key in hex")
    return bytes.fromhex(text)


def key_id(key):
    return "k_" + hashlib.sha256(key).hexdigest()[:12]


def result_of(doc, what):
    if not isinstance(doc, dict) or not isinstance(doc.get("result"), dict):
        raise BadInput("%s: no result object" % what)
    return doc["result"]


def whole(value, what, least=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise BadInput("%s is not a whole number from %d" % (what, least))
    return value


def extract(validators, server_info, nunl, headers, own_key=None):
    """Build the bundle `check` reads. Every key becomes an id; nothing else is kept."""
    val = result_of(validators, "validators")
    info = result_of(server_info, "server_info").get("info")
    if not isinstance(info, dict) or not isinstance(info.get("validated_ledger"), dict):
        raise BadInput("server_info: no validated_ledger (node not synced?)")
    trusted = val.get("trusted_validator_keys")
    if not isinstance(trusted, list):
        raise BadInput("validators: no trusted_validator_keys")
    signing = val.get("signing_keys") if isinstance(val.get("signing_keys"), dict) else {}
    lists = val.get("publisher_lists") if isinstance(val.get("publisher_lists"), list) else []
    vlist = val.get("validator_list") if isinstance(val.get("validator_list"), dict) else {}
    bundle = {
        "format": "nunl-bundle-1",
        "validated_seq": info["validated_ledger"].get("seq"),
        "server_info_quorum": info.get("validation_quorum"),
        "validators_quorum": val.get("validation_quorum"),
        "trusted": sorted(key_id(b58_decode_node_public(k)) for k in trusted),
        "negative_rpc": sorted(key_id(b58_decode_node_public(k)) for k in val.get("NegativeUNL", [])),
        "lists": {"threshold": vlist.get("validator_list_threshold", 1),
                  "available": [bool(isinstance(p, dict) and p.get("available")) for p in lists]},
        "nunl_object": None, "nunl_object_seq": None, "own": None, "headers": {},
    }
    res = nunl.get("result") if isinstance(nunl, dict) else None
    if not isinstance(res, dict):
        raise BadInput("ledger_entry: no result object")
    if res.get("error") == "entryNotFound":
        bundle["nunl_object_seq"] = res.get("ledger_index", res.get("request", {}).get("ledger_index"))
    elif isinstance(res.get("node"), dict) and res["node"].get("LedgerEntryType") == "NegativeUNL":
        node = res["node"]
        disabled = []
        for item in node.get("DisabledValidators", []):
            inner = item.get("DisabledValidator") if isinstance(item, dict) else None
            if not isinstance(inner, dict):
                raise BadInput("NegativeUNL object: malformed DisabledValidators entry")
            disabled.append({"key": key_id(hex_key(inner.get("PublicKey"))),
                             "first_ledger_sequence": inner.get("FirstLedgerSequence")})
        bundle["nunl_object"] = {
            "disabled": disabled,
            "to_disable": key_id(hex_key(node["ValidatorToDisable"])) if "ValidatorToDisable" in node else None,
            "to_reenable": key_id(hex_key(node["ValidatorToReEnable"])) if "ValidatorToReEnable" in node else None,
        }
        bundle["nunl_object_seq"] = res.get("ledger_index")
    else:
        raise BadInput("ledger_entry: neither a NegativeUNL object nor entryNotFound")
    for doc in headers:
        ledger = result_of(doc, "ledger").get("ledger")
        if isinstance(ledger, dict) and "close_time" in ledger:
            seq = ledger.get("ledger_index", ledger.get("seqNum"))
            bundle["headers"][str(int(seq))] = ledger.get("close_time")
    own = own_key if own_key else info.get("pubkey_validator")
    if own and own != "none":
        for master, sign in signing.items():  # a signing key stands for its master key
            if sign == own:
                own = master
        bundle["own"] = key_id(b58_decode_node_public(own))
    return bundle


def validate(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != "nunl-bundle-1":
        raise BadInput("not a nunl-bundle-1 file")
    seq = whole(bundle.get("validated_seq"), "validated_seq", 1)
    for name in ("server_info_quorum", "validators_quorum"):
        whole(bundle.get(name), name)
    for name in ("trusted", "negative_rpc"):
        keys = bundle.get(name)
        if not isinstance(keys, list) or any(not isinstance(k, str) or not KEY_ID.match(k) for k in keys):
            raise BadInput("%s is not a list of key ids" % name)
        if len(set(keys)) != len(keys):
            raise BadInput("%s lists a key twice" % name)
    if not bundle["trusted"]:
        raise BadInput("trusted is empty: the node has no UNL")
    lists = bundle.get("lists")
    if (not isinstance(lists, dict) or not isinstance(lists.get("available"), list)
            or any(not isinstance(a, bool) for a in lists["available"])):
        raise BadInput("lists is malformed")
    whole(lists.get("threshold"), "lists.threshold", 1)
    if lists["available"] and lists["threshold"] > len(lists["available"]):
        raise BadInput("lists.threshold is larger than the number of lists")
    own = bundle.get("own")
    if own is not None and not (isinstance(own, str) and KEY_ID.match(own)):
        raise BadInput("own is not a key id")
    headers = bundle.get("headers")
    if not isinstance(headers, dict):
        raise BadInput("headers is not an object")
    for key, value in headers.items():
        if not re.fullmatch(r"[1-9]\d*", key):
            raise BadInput("headers has a key that is not a ledger sequence")
        whole(value, "close time of ledger %s" % key)
        if int(key) > seq:
            raise BadInput("headers holds a ledger after the validated ledger")
    times = [headers[k] for k in sorted(headers, key=int)]
    if any(later < earlier for earlier, later in zip(times, times[1:])):
        raise BadInput("headers: close times go backwards")
    obj = bundle.get("nunl_object")
    if obj is None:
        return
    if not isinstance(obj, dict) or not isinstance(obj.get("disabled"), list):
        raise BadInput("nunl_object is malformed")
    seen = set()
    for entry in obj["disabled"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("key"), str) or not KEY_ID.match(entry["key"]):
            raise BadInput("nunl_object.disabled has an entry without a key id")
        first = whole(entry.get("first_ledger_sequence"), "first_ledger_sequence", 1)
        if first % FLAG_INTERVAL:
            raise BadInput("first_ledger_sequence %d is not a flag ledger" % first)
        if first > seq:
            raise BadInput("first_ledger_sequence %d is after the validated ledger" % first)
        if entry["key"] in seen:
            raise BadInput("nunl_object.disabled lists a key twice")
        seen.add(entry["key"])
    for name in ("to_disable", "to_reenable"):
        key = obj.get(name)
        if key is not None and not (isinstance(key, str) and KEY_ID.match(key)):
            raise BadInput("nunl_object.%s is not a key id" % name)
    if obj.get("to_disable") is not None and obj["to_disable"] in seen:
        raise BadInput("to_disable is already disabled")
    if obj.get("to_reenable") is not None and obj["to_reenable"] not in seen:
        raise BadInput("to_reenable is not disabled")


def span(seconds):
    if seconds is None:
        return "unknown time"
    if seconds < 3600:
        return "%d min" % (seconds // 60)
    if seconds < 172800:
        return "%.1f h" % (seconds / 3600)
    return "%.1f days" % (seconds / 86400)


def pace_of(headers, seq):
    """(seconds, ledgers) between the oldest saved header and the validated one, or None."""
    if str(seq) not in headers:
        return None
    oldest = min(int(k) for k in headers)
    if oldest == seq:
        return None
    return headers[str(seq)] - headers[str(oldest)], seq - oldest


def scaled(ledgers, pace):
    """Seconds that `ledgers` ledgers take at the measured pace, rounded half up."""
    return int(math.floor(ledgers * pace[0] / pace[1] + 0.5))


def check(bundle):
    try:
        validate(bundle)
    except BadInput as err:
        return {"overall": "FAIL", "rules": [["input", "FAIL", str(err)]], "figures": {}}
    seq, trusted, headers = bundle["validated_seq"], set(bundle["trusted"]), bundle["headers"]
    obj = bundle["nunl_object"] or {"disabled": [], "to_disable": None, "to_reenable": None}
    disabled = {e["key"]: e["first_ledger_sequence"] for e in obj["disabled"]}
    to_disable, to_reenable = obj.get("to_disable"), obj.get("to_reenable")
    rules = [["input", "OK", "bundle is well formed"]]
    next_flag = (seq // FLAG_INTERVAL + 1) * FLAG_INTERVAL
    to_flag = next_flag - seq
    pace = pace_of(headers, seq)
    eta = None if pace is None else scaled(to_flag, pace)
    unl = len(trusted)
    listed = len(trusted & set(disabled))
    effective = unl - len(trusted & set(bundle["negative_rpc"]))
    fig = {"validated_seq": seq, "next_flag_ledger": next_flag, "ledgers_to_flag": to_flag,
           "seconds_per_ledger": None if pace is None else round(pace[0] / pace[1], 3),
           "unl_size": unl, "disabled_count": len(disabled), "disabled_on_unl": listed,
           "max_listed": max_listed(unl), "effective_unl": effective, "disabled": []}

    # 1. the node's working copy against the ledger object
    if set(bundle["negative_rpc"]) == set(disabled):
        rules.append(["node_copy", "OK", "validators call and ledger object list the same %d key(s)" % len(disabled)])
    else:
        rules.append(["node_copy", "WARN", "validators call lists %d key(s), ledger object %d: read again after the next ledger"
                      % (len(bundle["negative_rpc"]), len(disabled))])

    # 2. who is disabled and for how long
    parts, off_unl = [], []
    for key, first in sorted(disabled.items(), key=lambda kv: (kv[1], kv[0])):
        ledgers = seq - first
        if str(first) in headers and str(seq) in headers:
            seconds, how = headers[str(seq)] - headers[str(first)], "measured"
        elif pace is not None:
            seconds, how = scaled(ledgers, pace), "estimated"
        else:
            seconds, how = None, "unknown"
        fig["disabled"].append({"key": key, "first_ledger_sequence": first, "ledgers": ledgers,
                                "flag_periods": ledgers // FLAG_INTERVAL,
                                "seconds": seconds, "time": how,
                                "on_unl": key in trusted})
        parts.append("%s since ledger %d (%d ledgers, %s %s)" % (key, first, ledgers, span(seconds), how))
        if key not in trusted:
            off_unl.append(key)
    if not disabled:
        rules.append(["disabled", "OK", "the Negative UNL is empty"])
    else:
        text = "%d validator(s) disabled: %s" % (len(disabled), "; ".join(parts))
        if off_unl:
            text += ". Not on this node's UNL any more (will be removed at a flag ledger): " + ", ".join(off_unl)
        rules.append(["disabled", "WARN", text])

    # 3. changes waiting for the next flag ledger
    when = "at flag ledger %d (in %d ledgers%s)" % (next_flag, to_flag, "" if eta is None else ", about " + span(eta))
    fig["to_disable"], fig["to_reenable"] = to_disable, to_reenable
    if to_disable:
        text = "%s will be disabled %s" % (to_disable, when)
        if to_reenable:
            text += "; %s will be re-enabled at the same ledger" % to_reenable
        rules.append(["pending", "WARN", text])
    elif to_reenable:
        rules.append(["pending", "OK", "%s will be re-enabled %s" % (to_reenable, when)])
    else:
        rules.append(["pending", "OK", "no change is waiting; next flag ledger %d in %d ledgers%s"
                      % (next_flag, to_flag, "" if eta is None else ", about " + span(eta))])

    # 4. the 25 % cap
    if listed >= fig["max_listed"]:
        rules.append(["cap", "WARN", "%d of at most %d UNL validators are disabled: no further validator can be disabled"
                      % (listed, fig["max_listed"])])
    else:
        rules.append(["cap", "OK", "%d of at most %d UNL validators are disabled" % (listed, fig["max_listed"])])

    # 5. quorum
    lists = bundle["lists"]
    unavailable = lists["available"].count(False)
    threshold = min(lists["threshold"], len(lists["available"]) - lists["threshold"] + 1) if lists["available"] else None
    reported = bundle["server_info_quorum"]
    fig.update({"quorum_reported": reported, "quorum_validators_call": bundle["validators_quorum"],
                "quorum_without_negative_unl": quorum_rule(unl, unl)})
    if threshold is not None and unavailable >= threshold:
        fig["quorum_expected"], fig["margin"] = None, None
        rules.append(["quorum", "FAIL", "%d of %d validator list(s) unavailable: the node sets a quorum that cannot be reached"
                      % (unavailable, len(lists["available"]))])
    else:
        expected = quorum_rule(unl, effective)
        fig["quorum_expected"], fig["margin"] = expected, effective - reported
        if reported != bundle["validators_quorum"]:
            rules.append(["quorum", "WARN", "server_info reports quorum %d, validators call %d: read again"
                          % (reported, bundle["validators_quorum"])])
        elif reported > effective:
            rules.append(["quorum", "FAIL", "quorum %d is more than the %d validators that count: ledgers cannot be validated"
                          % (reported, effective)])
        elif reported != expected:
            rules.append(["quorum", "WARN", "node reports quorum %d, the rule gives %d for %d of %d validators counting "
                          "(a --quorum override or a different build?)" % (reported, expected, effective, unl)])
        else:
            rules.append(["quorum", "OK", "quorum %d as the rule gives for %d of %d validators counting; %d more can drop out "
                          "(without the Negative UNL: quorum %d of %d)"
                          % (reported, effective, unl, effective - reported, fig["quorum_without_negative_unl"], unl)])

    # 6. the operator's own key
    own = bundle.get("own")
    fig["own"] = own
    if own is None:
        rules.append(["own_key", "OK", "no own validator key given"])
    elif own == to_reenable:
        rules.append(["own_key", "WARN", "own key %s is disabled and will be re-enabled %s" % (own, when)])
    elif own in disabled:
        rules.append(["own_key", "FAIL", "own key %s is on the Negative UNL since ledger %d: its validations are not counted"
                      % (own, disabled[own])])
    elif own == to_disable:
        rules.append(["own_key", "FAIL", "own key %s will be disabled %s" % (own, when)])
    elif own not in trusted:
        rules.append(["own_key", "OK", "own key %s is not on this node's UNL: the Negative UNL does not apply to it" % own])
    else:
        rules.append(["own_key", "OK", "own key %s is on the UNL and neither disabled nor about to be" % own])

    overall = max((r[1] for r in rules), key=GRADES.index)
    return {"overall": overall, "rules": rules, "figures": fig}


def report(result):
    lines = ["Negative UNL status: %s" % result["overall"]]
    lines += ["  %-9s %-4s %s" % (name, grade, text) for name, grade, text in result["rules"]]
    return "\n".join(lines)


def table(unl):
    rows = ["disabled  counting  quorum  can still drop out"]
    for n in range(max_listed(unl) + 1):
        q = quorum_rule(unl, unl - n)
        rows.append("%8d  %8d  %6d  %d" % (n, unl - n, q, unl - n - q))
    return "\n".join(rows)


def load_refs():
    with open(os.path.join(HERE, "refs.json"), encoding="utf-8") as handle:
        return json.load(handle)


def check_refs(data, source_dir=None):
    """Every citation: the cited line of the cited file must contain the expected text."""
    cache, problems = {}, []
    for name, ref in sorted(data["refs"].items()):
        path = ref["file"]
        if path not in cache:
            if source_dir:
                try:
                    with open(os.path.join(source_dir, os.path.basename(path)), encoding="utf-8") as handle:
                        cache[path] = handle.read().split("\n")
                except OSError:
                    cache[path] = []
            else:
                out = subprocess.run(
                    ["gh", "api", "repos/%s/contents/%s?ref=%s" % (data["source"]["repo"], path, data["source"]["commit"]),
                     "-H", "Accept: application/vnd.github.raw"], capture_output=True, text=True, timeout=60)
                if out.returncode:
                    raise BadInput("cannot fetch %s" % path)
                cache[path] = out.stdout.split("\n")
        lines = cache[path]
        got = lines[ref["line"] - 1] if 0 < ref["line"] <= len(lines) else ""
        if ref["expect"] not in got:
            problems.append("%s: %s line %d does not contain %r" % (name, path, ref["line"], ref["expect"]))
    return len(data["refs"]), len(cache), problems


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as err:
        raise BadInput("%s: cannot read JSON (%s)" % (os.path.basename(path), type(err).__name__))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--validators", required=True)
    p.add_argument("--server-info", required=True)
    p.add_argument("--nunl", required=True)
    p.add_argument("--header", action="append", default=[])
    p.add_argument("--own-key")
    p = sub.add_parser("check")
    p.add_argument("bundle")
    p.add_argument("--json")
    p = sub.add_parser("table")
    p.add_argument("unl_size", type=int)
    p = sub.add_parser("refs")
    p.add_argument("dir", nargs="?")
    p.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "extract":
            bundle = extract(read_json(args.validators), read_json(args.server_info), read_json(args.nunl),
                             [read_json(h) for h in args.header], args.own_key)
            print(json.dumps(bundle, indent=1, sort_keys=True))
            return 0
        if args.cmd == "table":
            if args.unl_size < 1:
                raise BadInput("UNL size must be at least 1")
            print(table(args.unl_size))
            return 0
        if args.cmd == "refs":
            if not args.dir and not args.fetch:
                raise BadInput("give a folder with the source files or --fetch")
            refs, files, problems = check_refs(load_refs(), args.dir)
            for line in problems:
                print("MISMATCH " + line)
            print("citations checked=%d files=%d mismatches=%d" % (refs, files, len(problems)))
            return 1 if problems else 0
        try:
            bundle = read_json(args.bundle)
        except BadInput as err:
            result = {"overall": "FAIL", "rules": [["input", "FAIL", str(err)]], "figures": {}}
        else:
            result = check(bundle)
        if args.json:
            with open(args.json, "w", encoding="utf-8") as handle:
                json.dump(result, handle, indent=1, sort_keys=True)
                handle.write("\n")
        print(report(result))
        return GRADES.index(result["overall"])
    except BadInput as err:
        print("error: %s" % err, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
