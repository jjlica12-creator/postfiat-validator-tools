#!/usr/bin/env python3
"""vhs_rpc_consistency.py - read-only consistency audit of the public Validator
History Service (VHS) against a node's public JSON-RPC and the published
validator list (VL), for every validator on the list.

Python 3.8+ standard library only. Uses public data only:
  * VHS            GET <vhs>/v1/network/validators
  * validator list GET <vl>  (blob decoded locally; manifests parsed, not verified)
  * node RPC       server_info, manifest (per validator), ledger (header only,
                   at each index VHS reports), ledger_entry NegativeUNL
No admin methods, no transactions, no config/keys/env files. Calls are spaced
by --gap seconds (default 0.25 s).

Subcommands
  run       capture everything once, compare, recheck mismatches after
            --recheck-delay seconds, write:
              raw_responses.jsonl  every HTTP/RPC response body, unmodified,
                                   one JSON line each with UTC time, request,
                                   status, elapsed ms and body sha256
              comparison.json      per-validator expected vs observed values,
                                   classification, recheck result
            Validators are identified as v-<sha256(master key)[:10]> outside
            raw_responses.jsonl.
  redact    copy raw_responses.jsonl to a shareable file: node public keys
            (base58 or hex) become v-ids, long base64 blobs become
            <b64 sha256=...>. Everything else is kept.
  self-test run the comparison logic on synthetic data and check each
            classification can occur (no network).

Classifications per check
  OK               values agree
  MISMATCH         values disagree (confirmed if it persists on recheck)
  TIMING           disagreement that clears or moves on recheck, or a lag
                   explained by snapshot timing
  MISSING          the field or row is absent in VHS
  NOT_COMPARABLE   no public RPC source for this field (e.g. other nodes'
                   versions), or the ledger is outside the node's history
"""
import argparse, base64, hashlib, json, os, re, sys, time, urllib.request

VERSION = "1.0.1"
UA = "vhs-rpc-consistency/" + VERSION
ALPHABET = b"rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
NEG_UNL_INDEX = "2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244"
REVOKED_SEQ = 0xFFFFFFFF


# ---------------------------------------------------------------- encoding
def hid(s):
    return "v-" + hashlib.sha256(s.encode()).hexdigest()[:10]


def b58encode_check(body):
    data = body + hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4]
    n = int.from_bytes(data, "big")
    out = bytearray()
    while n:
        n, r = divmod(n, 58)
        out.append(ALPHABET[r])
    pad = len(data) - len(data.lstrip(b"\x00"))
    return (ALPHABET[0:1] * pad + bytes(reversed(out))).decode()


def node_key_from_hex(h):
    return b58encode_check(b"\x1c" + bytes.fromhex(h))


FIXED = {1: 2, 2: 4, 3: 8, 4: 16, 5: 32, 16: 1, 17: 20}
NAMES = {(2, 4): "Sequence", (7, 1): "PublicKey", (7, 3): "SigningPubKey", (7, 7): "Domain"}


def parse_manifest(b64):
    """Minimal STObject parse of a manifest (no signature verification)."""
    blob = base64.b64decode(b64)
    i, vals = 0, {}
    while i < len(blob):
        b = blob[i]; i += 1
        t, f = b >> 4, b & 0x0F
        if t == 0:
            t = blob[i]; i += 1
        if f == 0:
            f = blob[i]; i += 1
        if t in (7, 8):
            l0 = blob[i]; i += 1
            if l0 <= 192:
                ln = l0
            elif l0 <= 240:
                ln = 193 + (l0 - 193) * 256 + blob[i]; i += 1
            else:
                ln = 12481 + (l0 - 241) * 65536 + blob[i] * 256 + blob[i + 1]; i += 2
        elif t in FIXED:
            ln = FIXED[t]
        else:
            raise ValueError("unsupported field type %d" % t)
        vals[NAMES.get((t, f), "%d.%d" % (t, f))] = blob[i:i + ln]; i += ln
    seq = int.from_bytes(vals["Sequence"], "big") if "Sequence" in vals else None
    return {
        "seq": seq,
        "master": b58encode_check(b"\x1c" + vals["PublicKey"]) if "PublicKey" in vals else None,
        "signing": b58encode_check(b"\x1c" + vals["SigningPubKey"]) if "SigningPubKey" in vals else None,
        "domain": vals["Domain"].decode("ascii", "replace") if "Domain" in vals else None,
    }


# ---------------------------------------------------------------- capture
class Recorder:
    def __init__(self, path, gap):
        self.f = open(path, "w")
        self.n = 0
        self.gap = gap

    def _log(self, source, request, status, ms, body):
        self.n += 1
        rec = {"n": self.n, "t_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "source": source, "request": request, "http_status": status,
               "elapsed_ms": ms, "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
               "body": body}
        self.f.write(json.dumps(rec, sort_keys=True) + "\n")
        self.f.flush()

    def get(self, source, url, timeout=20):
        time.sleep(self.gap)
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body, status = r.read(2 * 1024 * 1024).decode("utf-8", "replace"), r.status
        except Exception as e:  # noqa: BLE001
            body, status = "ERROR: %s: %s" % (type(e).__name__, str(e)[:200]), None
        self._log(source, {"GET": url}, status, int((time.time() - t0) * 1000), body)
        return status, body

    def rpc(self, url, method, params, timeout=20):
        time.sleep(self.gap)
        payload = {"method": method, "params": [params]}
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body, status = r.read(2 * 1024 * 1024).decode("utf-8", "replace"), r.status
        except Exception as e:  # noqa: BLE001
            body, status = "ERROR: %s: %s" % (type(e).__name__, str(e)[:200]), None
        self._log("rpc", {"POST": url, "json": payload}, status, int((time.time() - t0) * 1000), body)
        try:
            return json.loads(body).get("result", {})
        except ValueError:
            return {"status": "error", "error": body[:200]}


def snapshot(rec, a, listed=None, only=None):
    """One pass over every source. Returns dict of parsed data (keys kept in memory only)."""
    snap = {"t_start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    st, body = rec.get("vhs", a.vhs.rstrip("/") + "/v1/network/validators")
    try:
        vrows = json.loads(body)["validators"]
    except Exception:  # noqa: BLE001
        vrows = None
    snap["vhs_rows"] = vrows
    if listed is None:
        st, body = rec.get("vl", a.vl)
        vl = json.loads(body)
        blob = vl["blobs_v2"][0]["blob"] if "blobs_v2" in vl else vl["blob"]
        lst = json.loads(base64.b64decode(blob))
        listed = []
        for ent in lst["validators"]:
            mk = ent["validation_public_key"]
            if all(c in "0123456789abcdefABCDEF" for c in mk):
                mk = node_key_from_hex(mk)
            listed.append({"master": mk, "vl_manifest": parse_manifest(ent["manifest"])})
        snap["vl_sequence"] = lst.get("sequence")
        snap["vl_expiration"] = lst.get("expiration")
    snap["listed"] = listed
    si = rec.rpc(a.rpc, "server_info", {}).get("info", {})
    snap["server_info"] = {k: si.get(k) for k in ("build_version", "complete_ledgers", "validated_ledger",
                                                  "validation_quorum", "server_state")}
    nu = rec.rpc(a.rpc, "ledger_entry", {"index": NEG_UNL_INDEX, "ledger_index": "validated"})
    neg = []
    if nu.get("status") == "success":
        for d in (nu.get("node", {}).get("DisabledValidators") or []):
            pk = d.get("DisabledValidator", {}).get("PublicKey")
            if pk:
                neg.append(node_key_from_hex(pk))
    snap["negative_unl"] = neg
    snap["negative_unl_status"] = nu.get("status") + ("" if nu.get("status") == "success" else ":" + str(nu.get("error")))
    by_master = {}
    for r in (vrows or []):
        k = r.get("master_key") or r.get("validation_public_key")
        if k:
            by_master[k] = r
    snap["manifests"], snap["ledgers"] = {}, {}
    for ent in listed:
        mk = ent["master"]
        if only is not None and mk not in only:
            continue
        m = rec.rpc(a.rpc, "manifest", {"public_key": mk})
        snap["manifests"][mk] = {"status": m.get("status"), "details": m.get("details"),
                                 "manifest": m.get("manifest"), "error": m.get("error")}
        row = by_master.get(mk)
        idx = row.get("current_index") if row else None
        if isinstance(idx, int) and idx not in snap["ledgers"]:
            lr = rec.rpc(a.rpc, "ledger", {"ledger_index": idx})
            led = lr.get("ledger") or {}
            snap["ledgers"][idx] = {"status": lr.get("status"), "error": lr.get("error"),
                                    "hash": led.get("ledger_hash"), "validated": lr.get("validated")}
    snap["vhs_by_master"] = by_master
    snap["t_end"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return snap


# ---------------------------------------------------------------- compare
def agreement_check(name, ag, window_s, s_per_ledger):
    if not isinstance(ag, dict):
        return {"check": name, "class": "MISSING", "observed": ag}
    out = {"check": name, "observed": ag}
    try:
        missed, total, score = int(ag["missed"]), int(ag["total"]), float(ag["score"])
    except Exception as e:  # noqa: BLE001
        out.update({"class": "MISMATCH", "detail": "unparseable: %s" % e})
        return out
    problems = []
    if missed < 0 or missed > total:
        problems.append("missed outside 0..total")
    if total:
        exp_score = round(1 - missed / total, 5)
        if abs(exp_score - score) > 0.00001:
            problems.append("score %.5f != 1-missed/total %.5f" % (score, exp_score))
    if window_s and s_per_ledger and not ag.get("incomplete"):
        exp_total = window_s / s_per_ledger
        if total and not (0.8 * exp_total <= total <= 1.2 * exp_total):
            problems.append("total %d vs ~%d ledgers expected in window (+-20%%)" % (total, exp_total))
    out["class"] = "MISMATCH" if problems else "OK"
    if problems:
        out["detail"] = "; ".join(problems)
    return out


def compare(snap, s_per_ledger):
    si = snap["server_info"]
    vled = si.get("validated_ledger") or {}
    node_seq = vled.get("seq")
    cl = si.get("complete_ledgers") or ""
    lo, hi = None, None
    m = re.match(r"^(\d+)-(\d+)$", cl.split(",")[-1].strip()) if cl else None
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
    fee = {"base_fee": round((vled.get("base_fee_xrp") or 0) * 1e6),
           "reserve_base": round((vled.get("reserve_base_xrp") or 0) * 1e6),
           "reserve_inc": round((vled.get("reserve_inc_xrp") or 0) * 1e6)}
    neg = set(snap.get("negative_unl") or [])
    results = []
    for ent in snap["listed"]:
        mk = ent["master"]
        if mk not in snap["manifests"]:
            continue
        vid = hid(mk)
        row = snap["vhs_by_master"].get(mk)
        man = snap["manifests"][mk]
        det = man.get("details") or {}
        checks = []
        if row is None:
            checks.append({"check": "vhs_row", "class": "MISSING", "expected": "row for listed validator"})
            results.append({"id": vid, "checks": checks})
            continue
        unl = row.get("unl", "<absent>")
        # membership: any truthy value counts as "on the UNL"
        checks.append({"check": "unl_membership", "expected": True, "observed": unl,
                       "class": "MISSING" if unl == "<absent>" else ("OK" if unl not in (False, None, "", 0) else "MISMATCH")})
        # type: the field should be a JSON boolean like in non-UNL rows
        checks.append({"check": "unl_flag_type", "expected": "bool", "observed": type(unl).__name__,
                       "observed_value": unl,
                       "class": "MISSING" if unl == "<absent>" else ("OK" if isinstance(unl, bool) else "MISMATCH")})
        rpc_sign = det.get("ephemeral_key") if man.get("status") == "success" else None
        vl_sign = ent["vl_manifest"].get("signing")
        vhs_sign = row.get("signing_key")
        c = {"check": "signing_key",
             "expected_rpc": hid(rpc_sign) if rpc_sign else None,
             "expected_vl": hid(vl_sign) if vl_sign else None,
             "observed": hid(vhs_sign) if vhs_sign else None,
             "rpc_seq": det.get("seq"), "vl_seq": ent["vl_manifest"].get("seq")}
        if not vhs_sign:
            c["class"] = "MISSING"
        elif rpc_sign is None:
            c["class"] = "NOT_COMPARABLE"; c["detail"] = "node manifest RPC: %s" % (man.get("error") or man.get("status"))
        else:
            c["class"] = "OK" if vhs_sign == rpc_sign else "MISMATCH"
        if rpc_sign and vl_sign and rpc_sign != vl_sign:
            c["note"] = "live manifest (seq %s) newer than list manifest (seq %s)" % (det.get("seq"), ent["vl_manifest"].get("seq"))
        checks.append(c)
        rpc_dom = det.get("domain") if man.get("status") == "success" else None
        vhs_dom = row.get("domain")
        c = {"check": "domain", "expected": rpc_dom, "observed": vhs_dom}
        if rpc_sign is None:
            c["class"] = "NOT_COMPARABLE"
        elif (rpc_dom or None) == (vhs_dom or None):
            c["class"] = "OK"
        elif not vhs_dom:
            c["class"] = "MISSING"
        else:
            c["class"] = "MISMATCH"
        checks.append(c)
        rev = det.get("seq") == REVOKED_SEQ if det else None
        c = {"check": "revoked", "expected": rev, "observed": row.get("revoked")}
        c["class"] = "NOT_COMPARABLE" if rev is None else ("OK" if bool(row.get("revoked")) == rev else "MISMATCH")
        checks.append(c)
        idx, vhash = row.get("current_index"), row.get("ledger_hash")
        c = {"check": "ledger_hash", "vhs_index": idx, "observed": vhash}
        led = snap["ledgers"].get(idx) if isinstance(idx, int) else None
        if not isinstance(idx, int) or not vhash:
            c["class"] = "MISSING"
        elif led is None or led.get("status") != "success":
            c["class"] = "NOT_COMPARABLE"
            c["detail"] = "ledger %s not available from node (%s; node history %s)" % (idx, (led or {}).get("error"), cl)
        else:
            c["expected"] = led.get("hash")
            c["class"] = "OK" if led.get("hash") == vhash else "MISMATCH"
        if isinstance(idx, int) and node_seq:
            c["lag_ledgers"] = node_seq - idx
            c["lag_s_est"] = round((node_seq - idx) * s_per_ledger, 1)
            if c["class"] == "OK" and node_seq - idx > 20:
                c["class"] = "TIMING"
                c["detail"] = "VHS index %d ledgers behind node validated %d" % (node_seq - idx, node_seq)
        checks.append(c)
        for k in ("base_fee", "reserve_base", "reserve_inc"):
            ob = row.get(k, "<absent>")
            checks.append({"check": k, "expected": fee[k], "observed": ob,
                           "class": "MISSING" if ob == "<absent>" else ("OK" if ob == fee[k] else "MISMATCH")})
        checks.append({"check": "server_version", "observed": row.get("server_version"),
                       "class": "NOT_COMPARABLE",
                       "detail": "public RPC exposes only this node's own build_version (%s)" % si.get("build_version")})
        for name, win in (("agreement_1h", 3600), ("agreement_24h", 86400), ("agreement_30day", None)):
            checks.append(agreement_check(name, row.get(name), win, s_per_ledger))
        checks.append({"check": "negative_unl", "observed": "VHS has no negative-UNL field",
                       "expected": mk in neg, "class": "NOT_COMPARABLE" if mk not in neg else "MISSING",
                       "detail": "validator is on the ledger's NegativeUNL" if mk in neg else "not on NegativeUNL"})
        results.append({"id": vid, "domain": row.get("domain"), "server_version": row.get("server_version"),
                        "checks": checks})
    # VHS rows marked UNL but not on the list
    listed = {e["master"] for e in snap["listed"]}
    extra = []
    for k, r in snap["vhs_by_master"].items():
        if k not in listed and r.get("unl") not in (False, None):
            extra.append({"id": hid(k), "unl": r.get("unl"), "unl_type": type(r.get("unl")).__name__})
    # schema audit over all VHS rows
    types = {}
    for r in (snap["vhs_rows"] or []):
        for k, v in r.items():
            types.setdefault(k, {}).setdefault(type(v).__name__, 0)
            types[k][type(v).__name__] += 1
    keys = set(types)
    missing = {k: sum(1 for r in snap["vhs_rows"] or [] if k not in r) for k in keys}
    schema = {"field_types": types, "rows_missing_field": {k: v for k, v in missing.items() if v}}
    return results, extra, schema, {"node_validated_seq": node_seq, "node_history": cl, "node_fee": fee}


def summarize(results):
    tally = {}
    for r in results:
        for c in r["checks"]:
            tally.setdefault(c["check"], {}).setdefault(c["class"], 0)
            tally[c["check"]][c["class"]] += 1
    return tally


def run(a):
    os.makedirs(a.outdir, exist_ok=True)
    rec = Recorder(os.path.join(a.outdir, "raw_responses.jsonl"), a.gap)
    print("pass 1 start %s" % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), flush=True)
    s1 = snapshot(rec, a)
    r1, extra1, schema1, ctx1 = compare(s1, a.s_per_ledger)
    bad = {}
    for ent, r in zip([e for e in s1["listed"] if e["master"] in s1["manifests"]], r1):
        flagged = [c["check"] for c in r["checks"] if c["class"] in ("MISMATCH", "TIMING", "MISSING")
                   and c["check"] != "negative_unl"]
        if flagged:
            bad[ent["master"]] = flagged
    print("pass 1 done: %d validators, %d with MISMATCH/TIMING/MISSING, %d raw records"
          % (len(r1), len(bad), rec.n), flush=True)
    r2 = []
    if bad and a.recheck_delay >= 0:
        time.sleep(a.recheck_delay)
        print("recheck start %s (%d validators)" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), len(bad)), flush=True)
        s2 = snapshot(rec, a, listed=s1["listed"], only=set(bad))
        r2, _, _, ctx2 = compare(s2, a.s_per_ledger)
    by_id2 = {r["id"]: {c["check"]: c for c in r["checks"]} for r in r2}
    for r in r1:
        second = by_id2.get(r["id"])
        for c in r["checks"]:
            if second is None or c["check"] not in second:
                continue
            c2 = second[c["check"]]
            c["recheck_class"] = c2["class"]
            c["recheck_observed"] = c2.get("observed")
            if c["class"] == "MISMATCH" and c2["class"] == "MISMATCH":
                c["final"] = "CONFIRMED_MISMATCH"
            elif c["class"] in ("MISMATCH", "TIMING") and c2["class"] in ("OK", "TIMING"):
                c["final"] = "TIMING"
            elif c["class"] == "MISSING" and c2["class"] == "MISSING":
                c["final"] = "CONFIRMED_MISSING"
            else:
                c["final"] = c2["class"]
    out = {"tool": "vhs_rpc_consistency.py", "version": VERSION,
           "script_sha256": hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest(),
           "endpoints": {"vhs": a.vhs, "vl": a.vl, "rpc": a.rpc},
           "pass1": {"t_start": s1["t_start"], "t_end": s1["t_end"]},
           "recheck_delay_s": a.recheck_delay, "s_per_ledger_assumed": a.s_per_ledger,
           "vl_sequence": s1.get("vl_sequence"), "vl_expiration": s1.get("vl_expiration"),
           "vhs_row_count": len(s1["vhs_rows"] or []), "listed_count": len(s1["listed"]),
           "negative_unl": [hid(k) for k in s1["negative_unl"]], "negative_unl_status": s1["negative_unl_status"],
           "context": ctx1, "tally_pass1": summarize(r1), "validators": r1,
           "vhs_unl_flag_not_on_list": extra1, "vhs_schema": schema1, "raw_records": rec.n}
    with open(os.path.join(a.outdir, "comparison.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")
    print("wrote %s/comparison.json and raw_responses.jsonl (%d records)" % (a.outdir, rec.n))
    print(json.dumps(out["tally_pass1"], sort_keys=True))
    return 0


# ---------------------------------------------------------------- redact
B58KEY = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{50,52}\b")
HEXKEY = re.compile(r"\b(?:ED|02|03)[0-9A-Fa-f]{64}\b")
B64 = re.compile(r"[A-Za-z0-9+/]{80,}={0,2}")


def redact_text(s):
    s = B58KEY.sub(lambda m: hid(m.group(0)), s)
    s = HEXKEY.sub(lambda m: hid(node_key_from_hex(m.group(0))), s)
    s = B64.sub(lambda m: "<b64 sha256=%s>" % hashlib.sha256(m.group(0).encode()).hexdigest()[:16], s)
    return s


def redact(a):
    n = 0
    with open(a.src) as fi, open(a.dst, "w") as fo:
        for line in fi:
            rec = json.loads(line)
            rec["body_redacted"] = True
            rec["body"] = redact_text(rec["body"])
            rec["request"] = json.loads(redact_text(json.dumps(rec["request"])))
            fo.write(json.dumps(rec, sort_keys=True) + "\n")
            n += 1
    print("redacted %d records -> %s (body_sha256 kept = hash of the unmodified body)" % (n, a.dst))
    return 0


# ---------------------------------------------------------------- self-test
def self_test():
    ok = True

    def check(name, cond):
        nonlocal ok
        print("[%s] %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond
    mk = [b58encode_check(b"\x1c\xed" + bytes([i]) * 32) for i in range(4)]
    sk = [b58encode_check(b"\x1c\x02" + bytes([i + 9]) * 32) for i in range(4)]
    listed = [{"master": m, "vl_manifest": {"seq": 1, "signing": s, "domain": "d%d.example" % i}}
              for i, (m, s) in enumerate(zip(mk, sk))]
    ag = {"missed": 0, "total": 1188, "score": "1.00000", "incomplete": False}
    good = lambda i: {"master_key": mk[i], "signing_key": sk[i], "domain": "d%d.example" % i, "unl": True,
                      "revoked": False, "current_index": 100, "ledger_hash": "AA", "server_version": "1.0.9",
                      "base_fee": 10, "reserve_base": 10000000, "reserve_inc": 2000000,
                      "agreement_1h": ag, "agreement_24h": {"missed": 2, "total": 28512, "score": "0.99993", "incomplete": False},
                      "agreement_30day": {"missed": 0, "total": 10, "score": "1.00000", "incomplete": True}}
    rows = [good(0), good(1), good(2)]
    rows[1].update({"signing_key": sk[3], "unl": "rpc", "current_index": 50, "ledger_hash": "BB",
                    "agreement_1h": {"missed": 5, "total": 100, "score": "1.00000", "incomplete": False}})
    rows[2]["base_fee"] = 12
    del rows[2]["domain"]
    snap = {"listed": listed, "vhs_rows": rows,
            "vhs_by_master": {r["master_key"]: r for r in rows},
            "server_info": {"build_version": "1.0.9", "complete_ledgers": "60-110",
                            "validated_ledger": {"seq": 110, "base_fee_xrp": 0.00001, "reserve_base_xrp": 10, "reserve_inc_xrp": 2}},
            "negative_unl": [mk[0]],
            "manifests": {m: {"status": "success", "details": {"ephemeral_key": s, "seq": 1, "domain": "d%d.example" % i}}
                          for i, (m, s) in enumerate(zip(mk, sk))},
            "ledgers": {100: {"status": "success", "hash": "AA"}, 50: {"status": "error", "error": "lgrNotFound"}}}
    res, extra, schema, ctx = compare(snap, 3.03)
    cls = {(r["id"], c["check"]): c["class"] for r in res for c in r["checks"]}
    v = [hid(m) for m in mk]
    check("clean validator: all comparable checks OK",
          all(cls[(v[0], k)] == "OK" for k in ("unl_membership", "unl_flag_type", "signing_key", "domain", "ledger_hash", "base_fee",
                                               "agreement_1h", "agreement_24h", "agreement_30day")))
    check("signing key differs from live manifest -> MISMATCH", cls[(v[1], "signing_key")] == "MISMATCH")
    check("unl flag as string 'rpc': membership OK", cls[(v[1], "unl_membership")] == "OK")
    check("unl flag as string 'rpc': type -> MISMATCH", cls[(v[1], "unl_flag_type")] == "MISMATCH")
    check("ledger outside node history -> NOT_COMPARABLE", cls[(v[1], "ledger_hash")] == "NOT_COMPARABLE")
    check("score inconsistent with missed/total -> MISMATCH", cls[(v[1], "agreement_1h")] == "MISMATCH")
    check("base_fee differs -> MISMATCH", cls[(v[2], "base_fee")] == "MISMATCH")
    check("domain absent in VHS row -> MISSING", cls[(v[2], "domain")] == "MISSING")
    check("listed validator without VHS row -> MISSING", cls[(v[3], "vhs_row")] == "MISSING")
    check("server_version -> NOT_COMPARABLE", cls[(v[0], "server_version")] == "NOT_COMPARABLE")
    check("negative UNL member reported", cls[(v[0], "negative_unl")] == "MISSING")
    snap["ledgers"][100]["hash"] = "CC"
    res2, _, _, _ = compare(snap, 3.03)
    check("ledger hash differs from node -> MISMATCH",
          {c["check"]: c["class"] for c in res2[0]["checks"]}["ledger_hash"] == "MISMATCH")
    red = redact_text('{"k":"%s","h":"ED%s","b":"%s"}' % (mk[0], "AB" * 32, "QUJD" * 30))
    check("redact: no base58 key, hex key or long base64 left",
          not B58KEY.search(red) and not HEXKEY.search(red) and "QUJDQUJD" not in red and hid(mk[0]) in red)
    print("SELF-TEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--vhs", default="https://vhs.testnet.postfiat.org")
    r.add_argument("--vl", default="https://postfiat.org/testnet_vl.json")
    r.add_argument("--rpc", default="http://127.0.0.1:5005")
    r.add_argument("--gap", type=float, default=0.25, help="seconds between requests")
    r.add_argument("--recheck-delay", type=int, default=60)
    r.add_argument("--s-per-ledger", type=float, default=3.03, help="for agreement window sanity checks")
    r.add_argument("--outdir", default="vhs_audit")
    d = sub.add_parser("redact")
    d.add_argument("src")
    d.add_argument("dst")
    sub.add_parser("self-test")
    a = p.parse_args()
    if a.cmd == "run":
        return run(a)
    if a.cmd == "redact":
        return redact(a)
    return self_test()


if __name__ == "__main__":
    sys.exit(main())
