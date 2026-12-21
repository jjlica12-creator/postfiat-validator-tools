#!/usr/bin/env python3
"""Ledger header checker and reference generator for postfiatd (rippled family).

Works from saved replies of the read-only `ledger` RPC call (one JSON object per
line). It never contacts a node. Standard library only, Python 3.8+.

  ledgerhdr.py check FILE [--json OUT]   grade saved headers
  ledgerhdr.py extract FILE              reduce raw replies to one small line each
  ledgerhdr.py hash FILE                 print the recomputed hash of every header
  ledgerhdr.py doc [--check] [--measured RESULT.json]
                                         write (or compare) REFERENCE.md from fields.json
  ledgerhdr.py refs --source DIR         compare every source citation with the source

Exit codes of check: 0 all rules OK, 1 at least one WARN or a rule that could not
be checked, 2 at least one FAIL, 3 unreadable input or wrong usage.
The field list, the byte layout of the hash and every constant come from
fields.json, the same file REFERENCE.md is generated from."""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "fields.json")
REFERENCE = os.path.join(HERE, "REFERENCE.md")
MEASURED = os.path.join(HERE, "sample-run", "result.json")
HEX64 = re.compile(r"[0-9A-F]{64}")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
ZERO_HASH = "0" * 64
RULES = ["hash", "parent_hash", "parent_close_time", "close_time", "resolution_value",
         "resolution_step", "total_coins", "close_flags", "display", "validated",
         "continuity", "availability"]
LIMITS = {"ledger_index": (1, 2 ** 32 - 1), "total_coins": (0, 2 ** 64 - 1),
          "parent_close_time": (0, 2 ** 32 - 1), "close_time": (0, 2 ** 32 - 1),
          "close_time_resolution": (0, 255), "close_flags": (0, 255)}
HASHES = ["ledger_hash", "parent_hash", "transaction_hash", "account_hash"]
OPTIONAL = ["closed", "close_time_human", "close_time_iso", "close_time_estimated", "validated"]
MAX_LISTED = 20


class BadInput(Exception):
    pass


def load_data(path=DATA):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def hashed_fields(data):
    return sorted((f for f in data["fields"] if f.get("hash_order")), key=lambda f: f["hash_order"])


def header_bytes(h, data):
    """The bytes the node hashes: a 4-byte prefix, then the fields in hash order."""
    out = bytes.fromhex(data["constants"]["hash_prefix_hex"])
    for f in hashed_fields(data):
        value = h[f["name"]]
        if f["encoding"] == "hash256":
            out += bytes.fromhex(value)
        else:
            out += value.to_bytes(f["bytes"], "big")
    return out


def ledger_hash(h, data):
    """SHA-512Half: the first 32 bytes of SHA-512, as 64 upper-case hex digits."""
    return hashlib.sha512(header_bytes(h, data)).hexdigest()[:64].upper()


def next_resolution(prev_res, prev_agree, seq, const):
    """Close-time resolution of ledger `seq`, from the ledger before it."""
    bins = const["resolutions"]
    i = bins.index(prev_res)
    if not prev_agree and seq % const["decrease_every"] == 0:
        if i + 1 < len(bins):
            return bins[i + 1]
    if prev_agree and seq % const["increase_every"] == 0:
        if i > 0:
            return bins[i - 1]
    return prev_res


def agreed(h, const):
    return (h["close_flags"] & const["no_consensus_flag"]) == 0


def close_class(h, const):
    """on_grid, parent_plus_1, no_agreement, zero, or None when the rule is broken."""
    ct, pct, res = h["close_time"], h["parent_close_time"], h["close_time_resolution"]
    if ct == 0:
        return "zero"
    if not agreed(h, const):
        return "no_agreement" if ct == pct + 1 else None
    if res > 0 and ct % res == 0 and ct > pct:
        return "on_grid"
    if ct == pct + 1:
        return "parent_plus_1"
    return None


def time_strings(close_time, const):
    t = datetime.datetime.fromtimestamp(close_time + const["epoch_offset"], datetime.timezone.utc)
    human = "%04d-%s-%02d %02d:%02d:%02d.000000000 UTC" % (
        t.year, MONTHS[t.month - 1], t.day, t.hour, t.minute, t.second)
    return human, t.strftime("%Y-%m-%dT%H:%M:%SZ")


def as_int(value, name, lineno):
    if isinstance(value, bool):
        raise BadInput("line %d: %s is not a number" % (lineno, name))
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if not isinstance(value, int):
        raise BadInput("line %d: %s is not a whole number" % (lineno, name))
    low, high = LIMITS[name]
    if value < low or value > high:
        raise BadInput("line %d: %s %d is outside %d..%d" % (lineno, name, value, low, high))
    return value


def parse_line(obj, lineno):
    """Return ("header", dict) or ("error", ledger_index or None, error name)."""
    if not isinstance(obj, dict):
        raise BadInput("line %d: not a JSON object" % lineno)
    if "result" in obj:
        res = obj["result"]
        if not isinstance(res, dict):
            raise BadInput("line %d: result is not an object" % lineno)
        if "error" in res or res.get("status") != "success":
            req = res.get("request") if isinstance(res.get("request"), dict) else {}
            return ("error", req.get("ledger_index"), str(res.get("error", "unknown")))
        if not isinstance(res.get("ledger"), dict):
            raise BadInput("line %d: reply has no ledger object" % lineno)
        src = dict(res["ledger"])
        if "validated" in res:
            src["validated"] = res["validated"]
    elif "error" in obj:
        return ("error", obj.get("ledger_index"), str(obj["error"]))
    else:
        src = obj
    h = {}
    for name in LIMITS:
        if name not in src:
            raise BadInput("line %d: field %s is missing" % (lineno, name))
        h[name] = as_int(src[name], name, lineno)
    for name in HASHES:
        if name not in src:
            raise BadInput("line %d: field %s is missing" % (lineno, name))
        if not isinstance(src[name], str) or not HEX64.fullmatch(src[name]):
            raise BadInput("line %d: %s is not 64 upper-case hex digits" % (lineno, name))
        h[name] = src[name]
    for name in OPTIONAL:
        if name in src:
            h[name] = src[name]
    return ("header", h)


def read_entries(path):
    headers, errors = [], []
    try:
        fh = sys.stdin if path == "-" else open(path, encoding="utf-8")
    except OSError as exc:
        raise BadInput("cannot read %s: %s" % (path, exc.strerror))
    with fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                raise BadInput("line %d: not valid JSON" % lineno)
            item = parse_line(obj, lineno)
            if item[0] == "error":
                errors.append({"ledger_index": item[1], "error": item[2]})
            else:
                if headers and item[1]["ledger_index"] <= headers[-1]["ledger_index"]:
                    raise BadInput("line %d: ledger_index %d does not come after %d" % (
                        lineno, item[1]["ledger_index"], headers[-1]["ledger_index"]))
                headers.append(item[1])
    if not headers:
        raise BadInput("no ledger header in the input")
    return headers, errors


def seq_ranges(seqs):
    """[1,2,3,7] -> "1-3, 7"."""
    parts, start, last = [], None, None
    for s in seqs:
        if start is None:
            start = last = s
        elif s == last + 1:
            last = s
        else:
            parts.append((start, last))
            start = last = s
    if start is not None:
        parts.append((start, last))
    return ", ".join(str(a) if a == b else "%d-%d" % (a, b) for a, b in parts)


def check(headers, errors, data):
    const = data["constants"]
    rules = {r: {"checked": 0, "failed": 0, "not_checked": 0, "warned": 0} for r in RULES}
    failures = []
    classes = {"on_grid": 0, "parent_plus_1": 0, "no_agreement": 0, "zero": 0, "rule_broken": 0}
    resolutions, steps = {}, {}
    empty = burned = fell = 0
    run = longest_run = 0

    def fail(rule, h, detail):
        rules[rule]["failed"] += 1
        failures.append({"ledger_index": h["ledger_index"], "rule": rule, "detail": detail})

    prev = None
    for h in headers:
        seq = h["ledger_index"]
        rules["hash"]["checked"] += 1
        mine = ledger_hash(h, data)
        if mine != h["ledger_hash"]:
            fail("hash", h, "recomputed %s, reported %s" % (mine, h["ledger_hash"]))

        rules["close_time"]["checked"] += 1
        cls = close_class(h, const)
        if cls is None:
            classes["rule_broken"] += 1
            fail("close_time", h, "close_time %d, parent_close_time %d, resolution %d, flags %d" % (
                h["close_time"], h["parent_close_time"], h["close_time_resolution"], h["close_flags"]))
        else:
            classes[cls] += 1
            if cls == "zero":
                rules["close_time"]["warned"] += 1
        run = run + 1 if cls == "parent_plus_1" else 0
        longest_run = max(longest_run, run)
        delta = h["close_time"] - h["parent_close_time"]
        steps[str(delta)] = steps.get(str(delta), 0) + 1

        res = h["close_time_resolution"]
        resolutions[str(res)] = resolutions.get(str(res), 0) + 1
        rules["resolution_value"]["checked"] += 1
        if res not in const["resolutions"]:
            fail("resolution_value", h, "close_time_resolution %d is not one of %s" % (
                res, const["resolutions"]))

        rules["close_flags"]["checked"] += 1
        if h["close_flags"] & ~const["no_consensus_flag"]:
            rules["close_flags"]["warned"] += 1
            failures.append({"ledger_index": seq, "rule": "close_flags",
                             "detail": "unknown bits in close_flags %d" % h["close_flags"]})

        if "close_time_human" in h or "close_time_iso" in h or "close_time_estimated" in h:
            rules["display"]["checked"] += 1
            bad = []
            human, iso = time_strings(h["close_time"], const)
            if h.get("close_time_human") != human:
                bad.append("close_time_human")
            if h.get("close_time_iso") != iso:
                bad.append("close_time_iso")
            if bool(h.get("close_time_estimated", False)) != (not agreed(h, const)):
                bad.append("close_time_estimated")
            if bad:
                fail("display", h, "does not match the header numbers: " + ", ".join(bad))
        else:
            rules["display"]["not_checked"] += 1

        if "validated" in h:
            rules["validated"]["checked"] += 1
            if h["validated"] is not True:
                rules["validated"]["warned"] += 1
                failures.append({"ledger_index": seq, "rule": "validated",
                                 "detail": "the node had not marked this ledger validated"})
        else:
            rules["validated"]["not_checked"] += 1

        if h["transaction_hash"] == ZERO_HASH:
            empty += 1

        if prev is not None:
            rules["continuity"]["checked"] += 1
            if seq != prev["ledger_index"] + 1:
                rules["continuity"]["warned"] += 1
                for r in ("parent_hash", "parent_close_time", "resolution_step", "total_coins"):
                    rules[r]["not_checked"] += 1
                failures.append({"ledger_index": seq, "rule": "continuity",
                                 "detail": "follows %d: %d ledgers between them are not in the file" % (
                                     prev["ledger_index"], seq - prev["ledger_index"] - 1)})
            else:
                rules["parent_hash"]["checked"] += 1
                if h["parent_hash"] != prev["ledger_hash"]:
                    fail("parent_hash", h, "parent_hash is not the ledger_hash of %d" % prev["ledger_index"])
                rules["parent_close_time"]["checked"] += 1
                if h["parent_close_time"] != prev["close_time"]:
                    fail("parent_close_time", h, "parent_close_time %d, close_time of %d is %d" % (
                        h["parent_close_time"], prev["ledger_index"], prev["close_time"]))
                if prev["close_time_resolution"] in const["resolutions"]:
                    rules["resolution_step"]["checked"] += 1
                    want = next_resolution(prev["close_time_resolution"], agreed(prev, const), seq, const)
                    if res != want:
                        fail("resolution_step", h, "close_time_resolution %d, the step rule gives %d" % (res, want))
                else:
                    rules["resolution_step"]["not_checked"] += 1
                rules["total_coins"]["checked"] += 1
                if h["total_coins"] > prev["total_coins"]:
                    fail("total_coins", h, "total_coins rose by %d" % (h["total_coins"] - prev["total_coins"]))
                elif h["total_coins"] < prev["total_coins"]:
                    fell += 1
                    burned += prev["total_coins"] - h["total_coins"]
        prev = h

    rules["availability"]["checked"] = len(headers) + len(errors)
    rules["availability"]["warned"] = len(errors)
    by_error = {}
    for e in errors:
        by_error[e["error"]] = by_error.get(e["error"], 0) + 1

    worst = 0
    for name in RULES:
        r = rules[name]
        if r["failed"]:
            r["grade"] = "FAIL"
        elif r["warned"]:
            r["grade"] = "WARN"
        elif r["checked"] == 0:
            r["grade"] = "SKIP"
        elif r["not_checked"]:
            r["grade"] = "PART"
        else:
            r["grade"] = "OK"
        worst = max(worst, {"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 2}[r["grade"]])

    n = len(headers)
    continuous = rules["continuity"]["warned"] == 0
    span = headers[-1]["close_time"] - headers[0]["close_time"]
    missing = [e["ledger_index"] for e in errors]
    figures = {
        "headers": n,
        "first": headers[0]["ledger_index"],
        "last": headers[-1]["ledger_index"],
        "unavailable": len(errors),
        "unavailable_by_error": by_error,
        "unavailable_ledgers": seq_ranges(sorted(m for m in missing if isinstance(m, int) and not isinstance(m, bool))),
        "classes": classes,
        "share_pct": {k: round(v * 100 / n, 2) for k, v in classes.items()},
        "longest_parent_plus_1_run": longest_run,
        "close_minus_parent_s": steps,
        "resolutions": resolutions,
        "empty_ledgers": empty,
        "ledgers_with_transactions": n - empty,
        "ledgers_where_coins_fell": fell,
        "drops_burned": burned,
        "close_time_span_s": span,
        "mean_s_per_ledger": round(span / (n - 1), 3) if continuous and n > 1 else None,
    }
    return {"overall": ["OK", "WARN", "FAIL"][worst], "exit": worst, "rules": rules,
            "figures": figures, "failures": failures[:MAX_LISTED], "failures_total": len(failures)}


LABELS = {
    "hash": "ledger_hash recomputed from the header fields",
    "parent_hash": "parent_hash equals the ledger_hash of the ledger before",
    "parent_close_time": "parent_close_time equals the close_time of the ledger before",
    "close_time": "close_time follows the close-time rule",
    "resolution_value": "close_time_resolution is one of the allowed values",
    "resolution_step": "close_time_resolution follows the step rule",
    "total_coins": "total_coins does not rise",
    "close_flags": "close_flags has only known bits",
    "display": "display fields match the header numbers",
    "validated": "every ledger was marked validated",
    "continuity": "no ledger missing between neighbours in the file",
    "availability": "every requested ledger was served",
}


def report(result):
    f = result["figures"]
    out = ["ledger header check: %d headers, ledgers %d to %d" % (f["headers"], f["first"], f["last"])]
    for name in RULES:
        r = result["rules"][name]
        if name == "availability":
            count = "%d of %d served" % (r["checked"] - r["warned"], r["checked"])
        else:
            count = "%d of %d pass" % (r["checked"] - r["failed"] - r["warned"], r["checked"])
        extra = []
        if r["warned"] and name != "availability":
            extra.append("%d warned" % r["warned"])
        if r["not_checked"]:
            extra.append("%d NOT CHECKED" % r["not_checked"])
        if r["grade"] == "SKIP":
            extra.append("nothing to check in this file")
        out.append("[%-4s] %-17s %s%s  (%s)" % (r["grade"], name, count,
                                                 "".join(", " + e for e in extra), LABELS[name]))
    if f["unavailable"]:
        out.append("not served: %s  ledgers: %s" % (
            ", ".join("%s x%d" % kv for kv in sorted(f["unavailable_by_error"].items())),
            f["unavailable_ledgers"] or "not named in the replies"))
    c, s = f["classes"], f["share_pct"]
    out.append("close_time: on the resolution grid %d (%.2f %%), parent + 1 s %d (%.2f %%), "
               "no agreement %d (%.2f %%), zero %d, rule broken %d" % (
                   c["on_grid"], s["on_grid"], c["parent_plus_1"], s["parent_plus_1"],
                   c["no_agreement"], s["no_agreement"], c["zero"], c["rule_broken"]))
    out.append("close_time minus parent_close_time (s: ledgers): " + ", ".join(
        "%s: %d" % (k, v) for k, v in sorted(f["close_minus_parent_s"].items(), key=lambda kv: int(kv[0]))))
    out.append("longest run of parent + 1 s: %d ledgers" % f["longest_parent_plus_1_run"])
    out.append("close_time_resolution (s: ledgers): " + ", ".join(
        "%s: %d" % (k, v) for k, v in sorted(f["resolutions"].items(), key=lambda kv: int(kv[0]))))
    out.append("ledgers with transactions: %d, empty: %d, total_coins fell in %d ledgers by %d drops" % (
        f["ledgers_with_transactions"], f["empty_ledgers"], f["ledgers_where_coins_fell"], f["drops_burned"]))
    if f["mean_s_per_ledger"] is None:
        out.append("close_time span: %d s (no mean per ledger: the file has gaps or one header)" % f["close_time_span_s"])
    else:
        out.append("close_time span: %d s over %d steps, mean %.3f s per ledger" % (
            f["close_time_span_s"], f["headers"] - 1, f["mean_s_per_ledger"]))
    for item in result["failures"]:
        out.append("  ledger %d %s: %s" % (item["ledger_index"], item["rule"], item["detail"]))
    if result["failures_total"] > len(result["failures"]):
        out.append("  ... %d more not listed" % (result["failures_total"] - len(result["failures"])))
    out.append("OVERALL: %s (exit %d)" % (result["overall"], result["exit"]))
    return "\n".join(out) + "\n"


def cmd_check(args, data):
    headers, errors = read_entries(args.file)
    result = check(headers, errors, data)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, sort_keys=True)
            fh.write("\n")
    sys.stdout.write(report(result))
    return result["exit"]


def cmd_extract(args, data):
    headers, errors = read_entries(args.file)
    for e in errors:
        print(json.dumps(e, sort_keys=True))
    for h in headers:
        print(json.dumps(h, sort_keys=True))
    return 0


def cmd_hash(args, data):
    headers, _ = read_entries(args.file)
    for h in headers:
        mine = ledger_hash(h, data)
        print("%d %s %s" % (h["ledger_index"], mine, "MATCH" if mine == h["ledger_hash"] else "MISMATCH"))
    return 0


def link(ref_id, data):
    ref = data["refs"][ref_id]
    return "[`%s:%d`](%s/%s#L%d)" % (os.path.basename(ref["file"]), ref["line"],
                                     data["source_url"], ref["file"], ref["line"])


def links(ids, data):
    return ", ".join(link(i, data) for i in ids)


def make_doc(data, measured):
    const = data["constants"]
    o = ["# " + data["title"], "",
         "Generated by `ledgerhdr.py doc` from [`fields.json`](fields.json). Do not edit by hand.",
         "Source citations point at " + data["source_name"] + ".", ""]
    o += data["intro"] + [""]
    o += ["## Fields at a glance", "", "| Field | In the hash | Bytes | What it is |", "| --- | --- | --- | --- |"]
    for f in data["fields"]:
        o.append("| `%s` | %s | %s | %s |" % (
            f["name"], "yes, position %d" % f["hash_order"] if f.get("hash_order") else "no",
            f.get("bytes", "-"), f["short"]))
    o += ["", "## How the ledger hash is built", ""] + data["hash_text"] + [""]
    ex = dict(data["example"])
    parsed = parse_line(ex, 0)[1]
    raw = header_bytes(parsed, data)
    mine = ledger_hash(parsed, data)
    if mine != parsed["ledger_hash"]:
        raise BadInput("the example header in fields.json does not hash to its ledger_hash")
    o += ["Worked example, ledger %d of the Post Fiat testnet (%d bytes are hashed):" % (parsed["ledger_index"], len(raw)),
          "", "| Bytes | Field | Value | Hex |", "| --- | --- | --- | --- |",
          "| 4 | prefix | `LWR` and a zero byte | `%s` |" % const["hash_prefix_hex"]]
    for f in hashed_fields(data):
        v = parsed[f["name"]]
        hexv = v if f["encoding"] == "hash256" else v.to_bytes(f["bytes"], "big").hex().upper()
        shown = v if f["encoding"] != "hash256" else "(32 bytes)"
        o.append("| %d | `%s` | %s | `%s` |" % (f["bytes"], f["name"], shown, hexv))
    o += ["", "First half of SHA-512 over those bytes: `%s`, which is the `ledger_hash` the node reported." % mine, ""]
    o += ["## Fields", ""]
    for f in data["fields"]:
        o += ["### `%s`" % f["name"], "", f["meaning"], ""]
        if f.get("operator_note"):
            o += ["For operators: " + f["operator_note"], ""]
        if f.get("refs"):
            o += ["Source: " + links(f["refs"], data), ""]
    o += ["## Rules the checker applies", "",
          "| Rule | What must hold | If it does not | Source |", "| --- | --- | --- | --- |"]
    for r in data["rules"]:
        o.append("| `%s` | %s | %s | %s |" % (r["id"], r["text"], r["grade"], links(r.get("refs", []), data) or "-"))
    o += ["", "## Why close_time is not the wall clock", ""] + data["close_time_text"] + [""]
    o += ["Constants: allowed resolutions %s seconds; a finer resolution is tried when the ledger number is a multiple of %d "
          "and the ledger before agreed on its close time; a coarser one on every ledger (multiple of %d) after a ledger that did not; "
          "seconds are counted from 2000-01-01 00:00:00 UTC (Unix time minus %d)." % (
              ", ".join(str(x) for x in const["resolutions"]), const["increase_every"],
              const["decrease_every"], const["epoch_offset"]), ""]
    if measured is not None:
        f = measured["figures"]
        c, s = f["classes"], f["share_pct"]
        o += ["## Measured on a live validator", "",
              "From [`sample-run/result.json`](sample-run/result.json): %d validated headers, ledgers %d to %d, "
              "of a postfiatd 1.0.9 testnet validator." % (f["headers"], f["first"], f["last"]), "",
              "| Figure | Value |", "| --- | --- |",
              "| Headers whose hash was recomputed and matched | %d of %d |" % (
                  measured["rules"]["hash"]["checked"] - measured["rules"]["hash"]["failed"], measured["rules"]["hash"]["checked"]),
              "| close_time on the resolution grid | %d (%.2f %%) |" % (c["on_grid"], s["on_grid"]),
              "| close_time = parent + 1 s | %d (%.2f %%) |" % (c["parent_plus_1"], s["parent_plus_1"]),
              "| No agreement on close time (close_flags 1) | %d |" % c["no_agreement"],
              "| Longest run of parent + 1 s | %d ledgers |" % f["longest_parent_plus_1_run"],
              "| close_time minus parent_close_time | %s |" % ", ".join(
                  "%s s: %d" % (k, v) for k, v in sorted(f["close_minus_parent_s"].items(), key=lambda kv: int(kv[0]))),
              "| close_time_resolution | %s |" % ", ".join(
                  "%s s: %d" % (k, v) for k, v in sorted(f["resolutions"].items(), key=lambda kv: int(kv[0]))),
              "| Mean seconds per ledger (close_time span / steps) | %s |" % (
                  "%.3f" % f["mean_s_per_ledger"] if f["mean_s_per_ledger"] is not None else "not computed (gaps)"),
              "| Ledgers with transactions / empty | %d / %d |" % (f["ledgers_with_transactions"], f["empty_ledgers"]),
              "| Ledgers where total_coins fell, drops burned | %d, %d |" % (f["ledgers_where_coins_fell"], f["drops_burned"]),
              "| Requested ledgers the node did not serve | %d (%s) |" % (
                  f["unavailable"], f["unavailable_ledgers"] or "none"),
              ""] + data["measured_text"] + [""]
    return "\n".join(o)


def cmd_doc(args, data):
    measured = None
    if not args.measured and os.path.exists(MEASURED):
        args.measured = MEASURED
    if args.measured:
        with open(args.measured, encoding="utf-8") as fh:
            measured = json.load(fh)
    text = make_doc(data, measured)
    if args.check:
        try:
            with open(REFERENCE, encoding="utf-8") as fh:
                same = fh.read() == text
        except OSError:
            same = False
        print("REFERENCE.md %s fields.json" % ("matches" if same else "DOES NOT MATCH"))
        return 0 if same else 1
    with open(REFERENCE, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote REFERENCE.md (%d lines)" % text.count("\n"))
    return 0


def cmd_refs(args, data):
    bad = used = 0
    cited = set()
    for f in data["fields"]:
        cited.update(f.get("refs", []))
    for r in data["rules"]:
        cited.update(r.get("refs", []))
    for ref_id in sorted(data["refs"]):
        ref = data["refs"][ref_id]
        path = os.path.join(args.source, ref["file"])
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.read().split("\n")
        except OSError:
            print("MISSING  %s %s" % (ref_id, ref["file"]))
            bad += 1
            continue
        got = lines[ref["line"] - 1].strip() if 0 < ref["line"] <= len(lines) else ""
        ok = ref["expect"] in got
        bad += 0 if ok else 1
        used += 1 if ref_id in cited else 0
        print("%s %s %s:%d  %s" % ("OK      " if ok else "DIFFERS ", ref_id, ref["file"], ref["line"],
                                  ref["expect"] if ok else "expected %r, found %r" % (ref["expect"], got)))
    unused = sorted(set(data["refs"]) - cited)
    unknown = sorted(cited - set(data["refs"]))
    print("citations: %d, matching the source: %d, not matching: %d, defined but unused: %d, used but undefined: %d" % (
        len(data["refs"]), len(data["refs"]) - bad, bad, len(unused), len(unknown)))
    return 0 if not bad and not unused and not unknown else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="ledgerhdr.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--json")
    for name in ("extract", "hash"):
        sub.add_parser(name).add_argument("file")
    d = sub.add_parser("doc")
    d.add_argument("--check", action="store_true")
    d.add_argument("--measured")
    r = sub.add_parser("refs")
    r.add_argument("--source", required=True)
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 3
    if not args.cmd:
        p.print_usage(sys.stderr)
        return 3
    try:
        data = load_data()
        return {"check": cmd_check, "extract": cmd_extract, "hash": cmd_hash,
                "doc": cmd_doc, "refs": cmd_refs}[args.cmd](args, data)
    except BadInput as exc:
        sys.stderr.write("ledgerhdr: %s\n" % exc)
        return 3


if __name__ == "__main__":
    sys.exit(main())
