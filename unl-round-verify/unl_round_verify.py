#!/usr/bin/env python3
"""Independent Dynamic UNL round verifier and inclusion-margin report.

Reads only the public scoring artifacts served by a Post Fiat explorer and
recomputes, without using any Post Fiat code, what those artifacts claim:

  hashes     canonical-JSON SHA-256 of each fetched file vs the round's own index
  evidence   same validators in evidence and scores; country and resolved-endpoint
             counts recounted from the evidence vs the published diversity inputs
  diversity  diversity sub-score from the published concentration counts
  score      final score from the published sub-scores and the round's own weights
  selection  UNL and alternates from scores, cutoff, seat cap and minimum gap
  previous   previous_unl input vs the list selected in the preceding round
  signed_vl  validators inside the signed list vs the selected UNL, and its sequence

Each check is MATCH, MISMATCH or NOT_CHECKABLE (with the reason).

Subcommands:
  fetch     download the artifacts (GET only, rate limited) into a directory
  verify    check a fetched directory offline; writes JSON and Markdown
  id        print the hashed id of a validator key read from stdin
  selftest  offline tests with negative controls

Python 3.8+ standard library only. Nothing here talks to a validator node.
Validators appear only as hashed ids: "v_" + first 10 hex of SHA-256(master key).
"""
import argparse
import base64
import copy
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

VERSION = "1.0.0"
DEFAULT_BASE = "https://explorer.testnet.postfiat.org/api/scoring"
STAGED = ["bundle.json", "runtime/execution_manifest.json", "inputs/previous_unl.json",
          "inputs/diversity_inputs.json", "inputs/validator_evidence.json", "outputs/validator_scores.json",
          "outputs/final_scores.json", "outputs/selected_unl.json",
          "outputs/signed_validator_list.json", "outputs/verification_hashes.json"]
FLAT = ["metadata.json", "scoring_config.json", "snapshot.json", "scores.json", "unl.json", "vl.json"]
DIMS = ("consensus", "reliability", "software", "diversity", "identity")
EVIDENCE = ("inputs/validator_evidence.json", "snapshot.json")
OK, BAD, NA = "MATCH", "MISMATCH", "NOT_CHECKABLE"
B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"


# ---------------------------------------------------------------- pure rules

def canonical_sha256(obj):
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def restore_floats(obj, field="score"):
    """Undo the explorer's number formatting: it serves 1.0 as 1.

    Agreement scores are floats in the hashed original, so an integer there has
    lost its ".0". Nothing else is touched.
    """
    if isinstance(obj, dict):
        return {k: float(v) if k == field and type(v) is int else restore_floats(v, field) for k, v in obj.items()}
    if isinstance(obj, list):
        return [restore_floats(x, field) for x in obj]
    return obj


def hashed_id(key):
    return "v_" + hashlib.sha256(key.encode()).hexdigest()[:10]


def node_key_hex(key):
    """Decode an n... node public key (base58check, prefix 0x1C) to hex."""
    num = 0
    for ch in key:
        num = num * 58 + B58.index(ch)
    raw = num.to_bytes(38, "big")
    body, check = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != check or body[0] != 0x1C:
        raise ValueError("not a valid node public key")
    return body[1:].hex().upper()


def diversity_score(country, provider, resolved, p):
    others = resolved - 1
    unknown, pts, pen = p["unknown_axis_points"], p["axis_points"], p["axis_penalty"]
    if others < 1:
        return sum(unknown if v is None else pts for v in (country, provider))
    total = 0
    for v in (country, provider):
        total += unknown * others if v is None else max(0, pts * others - pen * (v - 1))
    return (2 * total + others) // (2 * others)          # round half up, integers only


def final_score(sub, p):
    weighted = sum(p["weights"][d] * sub[d] for d in DIMS) // 100
    return min(weighted, sub["consensus"] + p["consensus_gate_margin"])


def select(scores, previous, cutoff, max_size, min_gap):
    """Replay the selection. scores: {key: int}. Returns (unl, alternates)."""
    rank = lambda k: (-scores[k], k)
    qualified = sorted((k for k in scores if scores[k] >= cutoff), key=rank)
    if not previous:
        return qualified[:max_size], qualified[max_size:]
    prev = set(previous)
    incumbents = [k for k in qualified if k in prev]
    seats, spare = incumbents[:max_size], incumbents[max_size:]
    for ch in (k for k in qualified if k not in prev):
        if len(seats) < max_size:
            seats.append(ch)
            continue
        weakest = min(seats, key=lambda k: (scores[k], k))
        if scores[ch] >= scores[weakest] + min_gap:
            seats.remove(weakest)
            seats.append(ch)
            spare.append(weakest)
        else:
            spare.append(ch)
    return sorted(seats, key=rank), sorted(spare, key=rank)


def points_to_flip(key, scores, previous, params):
    """Smallest score change that flips this validator's seat, others unchanged."""
    inside = key in select(scores, previous, *params)[0]
    step = -1 if inside else 1
    trial = dict(scores)
    while 0 <= trial[key] + step <= 100:
        trial[key] += step
        if (key in select(trial, previous, *params)[0]) != inside:
            return trial[key] - scores[key]
    return None


# ------------------------------------------------------------------- fetch

def get(url, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "unl-round-verify/" + VERSION})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b""
            err = "HTTP %d" % e.code
        except (urllib.error.URLError, OSError) as e:
            err = str(e)
        time.sleep(2 * (n + 1))
    return err, b""


def cmd_fetch(a):
    os.makedirs(a.out, exist_ok=True)
    index = {"tool_version": VERSION, "base": a.base, "files": []}

    def save(rel, url):
        status, body = get(url)
        entry = {"path": rel, "http": status}
        if status == 200:
            full = os.path.join(a.out, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(body)
            entry.update(bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        index["files"].append(entry)
        time.sleep(a.delay)
        return status, body

    index["started_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    status, body = save("live/rounds.json", a.base + "/rounds?limit=100")
    if status != 200:
        sys.exit("cannot read the round list: %s" % status)
    listing = json.loads(body)
    if listing.get("total", 0) > len(listing["rounds"]):
        print("warning: only the newest %d of %d rounds are listed" % (len(listing["rounds"]), listing["total"]))
    save("live/config.json", a.base + "/config")
    for rnd in sorted(r["round_number"] for r in listing["rounds"]):
        root = "%s/rounds/%d/" % (a.base, rnd)
        pre = "rounds/%03d/" % rnd
        first, _ = save(pre + "bundle.json", root + "bundle.json")
        for name in (STAGED[1:] if first == 200 else FLAT):
            save(pre + name, root + name)
    index["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(os.path.join(a.out, "fetch_index.json"), "w") as f:
        json.dump(index, f, indent=1)
    counts = {}
    for e in index["files"]:
        counts[str(e["http"])] = counts.get(str(e["http"]), 0) + 1
    print("fetched", len(index["files"]), "urls, by status:", counts)


# ------------------------------------------------------------------ verify

def verdict(status, detail=""):
    return {"status": status, "detail": detail}


def compare(diffs, total, what):
    if diffs:
        return verdict(BAD, "%d of %d %s differ: %s" % (len(diffs), total, what, "; ".join(diffs[:5])))
    return verdict(OK, "%d of %d %s" % (total, total, what))


def check_round(meta, files, prior_unl):
    """Check one round. files: {relative name: parsed JSON}. Returns (record, unl)."""
    num = meta["round_number"]
    staged = "bundle.json" in files
    rec = {"round": num, "published_status": meta["status"], "completed_at": (meta.get("completed_at") or "")[:19],
           "layout": "staged" if staged else ("flat" if files else "none"), "checks": {}}
    c = rec["checks"]
    sel = files.get("outputs/selected_unl.json" if staged else "unl.json")
    raw = files.get("outputs/validator_scores.json" if staged else "scores.json")
    if not sel or not raw:
        for name in ("hashes", "evidence", "diversity", "score", "selection", "previous", "signed_vl"):
            c[name] = verdict(NA, "no score or list artifact published for this round")
        rec["verdict"], rec["reason"] = NA, "no score or list artifact published"
        return rec, None

    # 1. file hashes, against both published indexes
    listed = (files["bundle.json"] if staged else files.get("metadata.json", {})).get("file_hashes", {})
    diffs, total, restored = [], 0, []
    for name, obj in files.items():
        if name in listed:
            total += 1
            if canonical_sha256(obj) == listed[name]:
                continue
            if name in EVIDENCE and canonical_sha256(restore_floats(obj)) == listed[name]:
                restored.append(name)
            else:
                diffs.append(name)
    for field, want in files.get("outputs/verification_hashes.json", {}).items():
        obj = files.get("outputs/" + field[:-len("_hash")] + ".json")
        if obj is not None and want:
            total += 1
            if canonical_sha256(obj) != want:
                diffs.append("verification_hashes." + field)
    c["hashes"] = compare(diffs, total, "file hashes") if total else verdict(NA, "no published hash index")
    if restored:
        c["hashes"]["detail"] += "; as served %s does not match, it matches once 1 is restored to 1.0" % ", ".join(restored)

    subs = {v["master_key"]: v for v in raw["validator_scores"]}
    code = files.get("runtime/execution_manifest.json", {}).get("code", {})
    selector = code.get("selector", {})
    sp = selector.get("parameters")
    formula = code.get("score_formula", {}).get("parameters")
    dform = code.get("diversity_formula", {}).get("parameters")
    rec["selector_sha256"] = (selector.get("content_sha256") or "")[:12] or None
    published = {s["master_key"]: s for s in files.get("outputs/final_scores.json", {}).get("scores", [])}

    # 2. evidence
    dinp = files.get("inputs/diversity_inputs.json")
    ev = files.get("inputs/validator_evidence.json" if staged else "snapshot.json")
    evidence = {v["master_key"]: v for v in ev["validators"]} if ev else {}
    if ev:
        country = {k: (v.get("geolocation") or {}).get("country") for k, v in evidence.items()}
        resolved = sum(1 for v in evidence.values() if v.get("asn"))
        rec["endpoints_resolved"] = resolved
        diffs, total = [hashed_id(k) + " in only one file" for k in sorted(set(evidence) ^ set(subs))], len(subs)
        what = "validators present in both evidence and scores"
        if dinp:
            tally = {}
            for x in country.values():
                tally[x] = tally.get(x, 0) + 1
            for v in dinp["validators"]:
                x = country.get(v["master_key"])
                if (tally[x] if x else None) != v["country_validators"]:
                    diffs.append(hashed_id(v["master_key"]) + " country count")
            if resolved != dinp["resolved_endpoints"]:
                diffs.append("resolved endpoints %s vs %s" % (resolved, dinp["resolved_endpoints"]))
            what += ", country and resolved counts recounted"
        c["evidence"] = compare(diffs, total, what)
    else:
        c["evidence"] = verdict(NA, "no evidence file published")

    # 3. diversity
    div = {k: v["diversity"] for k, v in subs.items()}
    if dform and dinp:
        counts = {v["master_key"]: v for v in dinp["validators"]}
        diffs = []
        for k in subs:
            if k not in counts:
                diffs.append(hashed_id(k) + " has no input")
                continue
            div[k] = diversity_score(counts[k]["country_validators"], counts[k]["provider_validators"],
                                     dinp["resolved_endpoints"], dform)
            if published.get(k, {}).get("diversity") != div[k]:
                diffs.append("%s published %s recomputed %s" % (hashed_id(k), published.get(k, {}).get("diversity"), div[k]))
        c["diversity"] = compare(diffs, len(subs), "diversity scores")
    else:
        c["diversity"] = verdict(NA, "diversity formula not in use in this round")

    # 4. final score
    if formula:
        scores = {k: final_score(dict(v, diversity=div[k]), formula) for k, v in subs.items()}
        diffs = ["%s published %s recomputed %s" % (hashed_id(k), published.get(k, {}).get("final_score"), scores[k])
                 for k in sorted(subs) if published.get(k, {}).get("final_score") != scores[k]]
        diffs += [hashed_id(k) + " only in final_scores" for k in published if k not in subs]
        c["score"] = compare(diffs, len(subs), "final scores")
    else:
        scores = {k: v["score"] for k, v in subs.items()}
        c["score"] = verdict(NA, "score formula not in use; the model's own score was the final score")

    # 5. previous list
    prev_file = files.get("inputs/previous_unl.json")
    if prev_file is not None:
        previous = prev_file["previous_unl"] or []
        if prior_unl is None:
            c["previous"] = verdict(NA, "no earlier list to compare with")
        else:
            odd = sorted(set(previous) ^ set(prior_unl))
            c["previous"] = compare([hashed_id(k) for k in odd], len(set(previous) | set(prior_unl)), "previous-UNL members")
    else:
        previous = prior_unl or []
        c["previous"] = verdict(NA, "previous_unl not published; the preceding round's list was used")

    # 6. selection replay
    unl, alternates = sel["unl"], sel["alternates"]
    if sp:
        params = (sp["score_cutoff"], sp["max_size"], sp["min_score_gap"])
        rec["params"] = {"cutoff": params[0], "max_size": params[1], "min_gap": params[2]}
        got_unl, got_alt = select(scores, previous, *params)
        diffs = [hashed_id(k) + " UNL membership" for k in sorted(set(got_unl) ^ set(unl))]
        if not diffs and got_unl != unl:
            diffs.append("same UNL members, different order")
        if got_alt != alternates:
            diffs.append("alternates list differs")
        c["selection"] = compare(diffs, len(scores), "validators placed")
    else:
        params = None
        c["selection"] = verdict(NA, "cutoff, seat cap and minimum gap not published for this round")

    # 7. signed list
    vl = files.get("outputs/signed_validator_list.json" if staged else "vl.json")
    if vl:
        blobs = [json.loads(base64.b64decode(b["blob"])) for b in vl["blobs_v2"]]
        blob = max(blobs, key=lambda b: b["sequence"])
        signed = {v["validation_public_key"].upper() for v in blob["validators"]}
        want = {node_key_hex(k): k for k in unl}
        diffs = ["%d keys differ" % len(signed ^ set(want))] if signed != set(want) else []
        if blob["sequence"] != meta["vl_sequence"]:
            diffs.append("sequence %s vs round list %s" % (blob["sequence"], meta["vl_sequence"]))
        c["signed_vl"] = compare(diffs, len(want), "signed-list members (content only, signature not checked)")
    else:
        c["signed_vl"] = verdict(NA, "signed list not published in this round")

    # margins, entries, exits
    inside = [scores[k] for k in unl if k in scores]
    outside = [scores[k] for k in scores if k not in set(unl)]
    rec.update(validators_scored=len(scores), seats=len(unl), lowest_selected=min(inside),
               highest_unselected=max(outside) if outside else None)
    rec["margin"] = rec["lowest_selected"] - rec["highest_unselected"] if outside else None
    rec["entries"], rec["exits"] = [], []
    if prior_unl is not None:
        for k in sorted(set(unl) - set(prior_unl), key=hashed_id):
            rec["entries"].append({"id": hashed_id(k), "score": scores.get(k)})
        for k in sorted(set(prior_unl) - set(unl), key=hashed_id):
            why = ("not scored in this round" if k not in scores else
                   "below cutoff" if params and scores[k] < params[0] else "lost seat on score")
            e = evidence.get(k, {})
            rec["exits"].append({"id": hashed_id(k), "score": scores.get(k), "why": why,
                                 "consensus": subs.get(k, {}).get("consensus"),
                                 "software": subs.get(k, {}).get("software"),
                                 "agreement_24h": (e.get("agreement_24h") or {}).get("score"),
                                 "agreement_30d": (e.get("agreement_30d") or {}).get("score"),
                                 "server_version": e.get("server_version")})
    if params and c["selection"]["status"] == OK:
        rec["_flip"] = [{"id": hashed_id(k), "score": scores[k], "on_unl": k in set(unl),
                         "points_to_flip": points_to_flip(k, scores, previous, params)}
                        for k in sorted(scores, key=lambda k: (-scores[k], k))]

    states = [c[n]["status"] for n in c]
    core = [c["score"]["status"], c["selection"]["status"]]
    if BAD in states:
        rec["verdict"] = BAD
        rec["reason"] = "; ".join("%s: %s" % (n, c[n]["detail"]) for n in c if c[n]["status"] == BAD)
    elif c["selection"]["status"] == NA:
        rec["verdict"], rec["reason"] = NA, c["selection"]["detail"]
    else:
        rec["verdict"] = OK
        rec["reason"] = ("scores and selection recomputed" if core[0] == OK
                         else "selection recomputed from the model's own scores (no formula yet)")
    return rec, unl


def load(directory):
    with open(os.path.join(directory, "live/rounds.json")) as f:
        metas = sorted(json.load(f)["rounds"], key=lambda r: r["round_number"])
    for m in metas:
        files, root = {}, os.path.join(directory, "rounds", "%03d" % m["round_number"])
        for name in STAGED + FLAT:
            path = os.path.join(root, name)
            if os.path.exists(path):
                with open(path) as f:
                    files[name] = json.load(f)
        yield m, files


def verify(rounds):
    out, prior = [], None
    for meta, files in rounds:
        rec, unl = check_round(meta, files, prior)
        out.append(rec)
        if unl is not None:
            prior = unl
    flips = None
    for rec in out:
        flips = rec.pop("_flip", None) or flips
    return out, flips or []


def markdown(recs, flips):
    short = {OK: "ok", BAD: "**BAD**", NA: "n/a"}
    names = ("hashes", "evidence", "diversity", "score", "selection", "previous", "signed_vl")
    lines = ["| round | verdict | " + " | ".join(names) + " | reason |", "|" + " --- |" * (len(names) + 3)]
    for r in recs:
        lines.append("| %d | %s | %s | %s |" % (r["round"], r["verdict"],
                     " | ".join(short[r["checks"][n]["status"]] for n in names), r["reason"]))
    lines += ["", "| round | scored | seats | lowest selected | highest unselected | margin | endpoints located | entries | exits |", "|" + " --- |" * 9]
    for r in recs:
        if "seats" in r:
            show = lambda xs: ", ".join("%s (%s%s)" % (x["id"], x["score"], ", " + x["why"] if "why" in x else "") for x in xs) or "-"
            lines.append("| %d | %d | %d | %d | %s | %s | %s | %s | %s |" % (r["round"], r["validators_scored"], r["seats"],
                         r["lowest_selected"], r["highest_unselected"], r["margin"], r.get("endpoints_resolved", "-"), show(r["entries"]), show(r["exits"])))
    if flips:
        lines += ["", "Latest round, score change that would flip each seat with all other scores unchanged:", "",
                  "| id | score | on UNL | points to flip |", "| --- | --- | --- | --- |"]
        lines += ["| %s | %d | %s | %s |" % (f["id"], f["score"], "yes" if f["on_unl"] else "no",
                  "none possible" if f["points_to_flip"] is None else "%+d" % f["points_to_flip"]) for f in flips]
    return "\n".join(lines) + "\n"


EXIT_FIELDS = ("id", "score", "why", "consensus", "software", "agreement_24h", "agreement_30d", "server_version")


CHECKS = ("hashes", "evidence", "diversity", "score", "selection", "previous", "signed_vl")


def compact(rec):
    """One short JSON record per round; the file header explains the coded fields."""
    r = {"round": rec["round"], "date": rec["completed_at"][:10], "status": rec["published_status"],
         "verdict": rec["verdict"], "checks": "".join({OK: "M", BAD: "X", NA: "N"}[rec["checks"][n]["status"]] for n in CHECKS)}
    if "params" in rec:
        r["cutoff_cap_gap"] = [rec["params"][k] for k in ("cutoff", "max_size", "min_gap")]
    if "seats" in rec:
        for k in ("validators_scored", "endpoints_resolved", "seats", "lowest_selected", "highest_unselected", "margin"):
            r[k] = rec.get(k)
        r["entries"] = [[e["id"], e["score"]] for e in rec["entries"]]
        r["exits"] = [[e[k] for k in EXIT_FIELDS] for e in rec["exits"]]
    if rec["verdict"] == BAD:
        r["mismatch"] = rec["reason"]
    return r


def reasons(recs):
    """{check: {reason: [rounds]}} for every NOT_CHECKABLE entry."""
    out = {}
    for rec in recs:
        for n in CHECKS:
            if rec["checks"][n]["status"] == NA:
                out.setdefault(n, {}).setdefault(rec["checks"][n]["detail"], []).append(rec["round"])
    return out


def cmd_verify(a):
    recs, flips = verify(load(a.data))
    with open(os.path.join(a.data, "fetch_index.json"), "rb") as f:
        index_sha = hashlib.sha256(f.read()).hexdigest()
    with open(a.json, "w") as f:                 # one record per line
        dump = lambda x: json.dumps(x, separators=(",", ":"))
        head = {"tool_version": VERSION, "fetch_index_sha256": index_sha, "checks_order": CHECKS,
                "checks_codes": "M=MATCH X=MISMATCH N=NOT_CHECKABLE", "not_checkable_reasons": reasons(recs), "exit_fields": EXIT_FIELDS}
        f.write(dump(head)[:-1] + ',"rounds":[\n')
        f.write(",\n".join(dump(compact(r)) for r in recs))
        f.write('\n],"latest_points_to_flip_fields":["id","score","on_unl","points_to_flip"],"latest_points_to_flip":[\n')
        rows = [dump([x["id"], x["score"], int(x["on_unl"]), x["points_to_flip"]]) for x in flips]
        f.write(",\n".join(",".join(rows[i:i + 5]) for i in range(0, len(rows), 5)) + "\n]}\n")
    with open(a.md, "w") as f:
        f.write(markdown(recs, flips))
    tally = {}
    for r in recs:
        tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
    print("rounds:", len(recs), "verdicts:", tally)
    for r in recs:
        if r["verdict"] != OK:
            print("round %d %s: %s" % (r["round"], r["verdict"], r["reason"]))
    return 1 if BAD in tally else 0


# ---------------------------------------------------------------- selftest

def encode_node_key(body33):
    raw = b"\x1c" + body33
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    num, s = int.from_bytes(raw, "big"), ""
    while num:
        num, r = divmod(num, 58)
        s = B58[r] + s
    return s


def fixture(cons=(100, 90, 80, 85, 81, 0), prev_index=(0, 2, 5), cap=3):
    """A synthetic, internally consistent round with invented keys (no network)."""
    keys = [encode_node_key(b"\xed" + hashlib.sha256(b"fixture%d" % i).digest()) for i in range(len(cons))]
    sp = {"max_size": cap, "score_cutoff": 40, "min_score_gap": 3}
    fp = {"weights": {"consensus": 50, "reliability": 20, "software": 10, "diversity": 10, "identity": 10}, "consensus_gate_margin": 25}
    dp = {"axis_points": 50, "axis_penalty": 119, "unknown_axis_points": 10}
    subs = [{"master_key": k, "score": 1, "consensus": x, "reliability": 80, "software": 100, "diversity": 1, "identity": 50} for k, x in zip(keys, cons)]
    dinp = {"resolved_endpoints": 11, "validators": [{"master_key": k, "country_validators": None, "provider_validators": None} for k in keys]}
    scores = {v["master_key"]: final_score(dict(v, diversity=20), fp) for v in subs}
    prev = [keys[i] for i in prev_index]
    unl, alt = select(scores, prev, 40, cap, 3)
    blob = {"sequence": 7, "validators": [{"validation_public_key": node_key_hex(k)} for k in unl]}
    evid = [{"master_key": k, "asn": {"asn": 1} if i < 1 else None, "geolocation": None} for i, k in enumerate(keys)]
    dinp["resolved_endpoints"] = 1
    files = {
        "inputs/validator_evidence.json": {"validators": evid},
        "runtime/execution_manifest.json": {"code": {"selector": {"parameters": sp, "content_sha256": "0" * 64}, "score_formula": {"parameters": fp}, "diversity_formula": {"parameters": dp}}},
        "inputs/previous_unl.json": {"previous_unl": prev}, "inputs/diversity_inputs.json": dinp,
        "outputs/validator_scores.json": {"validator_scores": subs},
        "outputs/final_scores.json": {"scores": [{"master_key": k, "final_score": scores[k], "diversity": 20} for k in keys]},
        "outputs/selected_unl.json": {"unl": unl, "alternates": alt},
        "outputs/signed_validator_list.json": {"blobs_v2": [{"blob": base64.b64encode(json.dumps(blob).encode()).decode()}]}}
    return {"round_number": 9, "status": "COMPLETE", "vl_sequence": 7}, files, prev, keys


def rehash(files):
    files["bundle.json"] = {"file_hashes": {n: canonical_sha256(o) for n, o in files.items() if n != "bundle.json"}}
    return files


def cmd_selftest(_):
    results = []

    def t(name, cond):
        results.append(bool(cond))
        print(("ok   " if cond else "FAIL ") + name)

    fp = fixture()[1]["runtime/execution_manifest.json"]["code"]["score_formula"]["parameters"]
    for row, want in (((100, 90, 100, 40, 80), 90), ((99, 91, 100, 55, 75), 90), ((96, 70, 100, 62, 50), 83), ((0, 85, 100, 40, 80), 25)):
        t("published worked example %s -> %d" % (row, want), final_score(dict(zip(DIMS, row)), fp) == want)
    dp = {"axis_points": 50, "axis_penalty": 119, "unknown_axis_points": 10}
    t("diversity: both axes unknown -> 20", diversity_score(None, None, 11, dp) == 20)
    t("diversity: alone on both axes -> 100", diversity_score(1, 1, 11, dp) == 100)
    t("diversity: lone resolved validator -> 100", diversity_score(1, 1, 1, dp) == 100)
    t("diversity: half rounds up (2 of 15 share: 50 + 41.5 -> 92)", diversity_score(1, 2, 15, dp) == 92)
    t("selection: gap 2 < 3 keeps incumbent", select({"a": 80, "b": 82}, ["a"], 40, 1, 3) == (["a"], ["b"]))
    t("selection: gap 3 displaces incumbent", select({"a": 80, "b": 83}, ["a"], 40, 1, 3) == (["b"], ["a"]))
    t("selection: score 39 is below cutoff 40", select({"a": 39, "b": 40}, ["a"], 40, 2, 3) == (["b"], []))
    t("selection: open seat needs no gap", select({"a": 80, "b": 41}, ["a"], 40, 2, 3) == (["a", "b"], []))
    t("selection: ties broken by key", select({"b": 80, "a": 80}, [], 40, 1, 3) == (["a"], ["b"]))
    t("selection: more incumbents than seats are capped", select({"a": 90, "b": 80}, ["a", "b"], 40, 1, 3) == (["a"], ["b"]))
    t("points to flip: incumbent 80 vs challenger 82 flips at -1", points_to_flip("a", {"a": 80, "b": 82}, ["a"], (40, 1, 3)) == -1)
    meta, files, prev, keys = fixture()
    t("key round trip", node_key_hex(keys[0]).startswith("ED") and len(node_key_hex(keys[0])) == 66)
    base = check_round(meta, rehash(copy.deepcopy(files)), prev)[0]
    t("clean fixture -> every check MATCH", all(v["status"] == OK for v in base["checks"].values()) and base["verdict"] == OK)

    def negative(name, check, mutate, redo_hashes=True, m=meta):
        f = rehash(copy.deepcopy(files))
        mutate(f)
        if redo_hashes:
            rehash(f)
        r = check_round(m, f, prev)[0]
        hit = [n for n, v in r["checks"].items() if v["status"] == BAD]
        t("negative: %s -> MISMATCH in %s (got %s)" % (name, check, hit), check in hit and r["verdict"] == BAD)

    negative("final score +1", "score", lambda f: f["outputs/final_scores.json"]["scores"][0].update(final_score=99))
    negative("diversity +1", "diversity", lambda f: f["outputs/final_scores.json"]["scores"][0].update(diversity=21))
    negative("country count edited", "evidence", lambda f: f["inputs/diversity_inputs.json"]["validators"][0].update(country_validators=3))
    negative("validator removed from evidence", "evidence", lambda f: f["inputs/validator_evidence.json"]["validators"].pop())
    negative("alternate swapped into the UNL", "selection", lambda f: f["outputs/selected_unl.json"]["unl"].__setitem__(0, f["outputs/selected_unl.json"]["alternates"][0]))
    negative("UNL order changed", "selection", lambda f: f["outputs/selected_unl.json"]["unl"].reverse())
    negative("previous UNL edited", "previous", lambda f: f["inputs/previous_unl.json"]["previous_unl"].pop())
    negative("one byte changed without re-hashing", "hashes", lambda f: f["outputs/validator_scores.json"]["validator_scores"][0].update(score=2), False)
    negative("signed list sequence wrong", "signed_vl", lambda f: None, m=dict(meta, vl_sequence=8))
    # The three selection limits with the live parameters (40 / 25 / 3): publish a list that breaks one.
    def broken_list(name, cons, prev_index, change):
        m, f, pv, ks = fixture(cons, prev_index, 25)
        good = check_round(m, rehash(copy.deepcopy(f)), pv)[0]["checks"]["selection"]["status"]
        change(f["outputs/selected_unl.json"], ks)
        got = check_round(m, rehash(f), pv)[0]["checks"]["selection"]["status"]
        t("negative: %s -> %s (correct list: %s)" % (name, got, good), good == OK and got == BAD)

    def move(sel, key, seat_out=None):
        sel["alternates"] = [k for k in sel["alternates"] if k != key] + ([seat_out] if seat_out else [])
        sel["unl"] = [k for k in sel["unl"] if k != seat_out] + [key]

    broken_list("26th seat published, cap 25", [100] * 25 + [90, 80], range(25), lambda sel, ks: move(sel, ks[25]))
    broken_list("validator with final score 25 seated, cutoff 40", [100] * 10 + [0], range(10), lambda sel, ks: move(sel, ks[10]))
    broken_list("challenger 2 points ahead takes a seat, gap 3", [100] * 24 + [80, 84], range(25), lambda sel, ks: move(sel, ks[25], ks[24]))
    broken_list("challenger 3 points ahead refused, gap 3", [100] * 24 + [80, 86], range(25), lambda sel, ks: move(sel, ks[24], ks[25]))

    def lost_float(f, value):
        f["inputs/validator_evidence.json"]["validators"][0]["agreement_24h"] = {"score": 1.0}
        rehash(f)
        f["inputs/validator_evidence.json"]["validators"][0]["agreement_24h"] = {"score": value}
        return check_round(meta, f, prev)[0]["checks"]["hashes"]

    got = lost_float(copy.deepcopy(files), 1)
    t("evidence served as 1 instead of 1.0 -> MATCH, and the detail says so", got["status"] == OK and "restored" in got["detail"])
    t("negative: evidence score really changed (1.0 -> 0) -> MISMATCH in hashes", lost_float(copy.deepcopy(files), 0)["status"] == BAD)
    f = rehash(copy.deepcopy(files))
    del f["runtime/execution_manifest.json"]["code"]["selector"]["parameters"]
    r = check_round(meta, rehash(f), prev)[0]
    t("missing parameters -> NOT_CHECKABLE, never MATCH", r["verdict"] == NA)
    bad_key = keys[0][:-1] + ("r" if keys[0][-1] != "r" else "p")
    try:
        node_key_hex(bad_key)
        t("negative: damaged key rejected", False)
    except ValueError:
        t("negative: damaged key rejected", True)
    print("%d/%d passed" % (sum(results), len(results)))
    return 0 if all(results) else 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    s = p.add_subparsers(dest="cmd", required=True)
    f = s.add_parser("fetch")
    f.add_argument("--base", default=DEFAULT_BASE)
    f.add_argument("--out", required=True)
    f.add_argument("--delay", type=float, default=0.2, help="seconds between requests")
    v = s.add_parser("verify")
    v.add_argument("--data", required=True)
    v.add_argument("--json", required=True)
    v.add_argument("--md", required=True)
    s.add_parser("id")
    s.add_parser("selftest")
    a = p.parse_args()
    if a.cmd == "fetch":
        return cmd_fetch(a)
    if a.cmd == "verify":
        return cmd_verify(a)
    if a.cmd == "id":
        print(hashed_id(sys.stdin.read().strip()))
        return 0
    return cmd_selftest(a)


if __name__ == "__main__":
    sys.exit(main())
