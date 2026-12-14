#!/usr/bin/env python3
"""manifest_rotation_check.py - read-only validator manifest checker (Python 3 stdlib only).

Asks one or more rippled-family RPC endpoints (postfiatd) for a validator's
manifest with the public `manifest` method, plus `server_info` for context,
and reports per source:

  master key (shortened), ephemeral signing key (shortened), manifest
  sequence, domain, and whether the raw manifest blob decodes to the same
  values that the RPC's `details` claims.

Then it compares the sources and flags disagreements (sequence, signing key,
domain) - the check you run after a signing-key / validator-token rotation to
see whether the new manifest has propagated.

Read-only: only `manifest` and `server_info` are called. No key, token or
config file is ever read. Keys are printed shortened (first 6 + last 4).
Manifest signatures are NOT verified (that needs ed25519/secp256k1 code that
the stdlib does not have); the blob decode checks field consistency only.

Usage:
  manifest_rotation_check.py check --key nHxxx... \
      --source local=http://127.0.0.1:5005 \
      --source public=https://rpc.testnet.postfiat.org \
      [--admin-server-info FILE] [--json OUT.json]
  manifest_rotation_check.py selftest

--admin-server-info: optional server_info JSON taken from the node's admin
view (e.g. `docker exec postfiatd curl -s localhost:5005 -d ...`), used only to
confirm that `pubkey_validator` equals --key. Only that field and
build_version/server_state are read from it.

Exit codes: 0 PASS, 1 WARN (sources disagree), 2 FAIL (RPC error, unknown key,
inconsistent or revoked manifest), 3 usage error.
"""
import argparse
import base64
import hashlib
import json
import sys
import urllib.error
import urllib.request

TOOL_VERSION = "manifest_rotation_check 1.0.0"
B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
NODE_PUBLIC_PREFIX = 0x1C
REVOKED_SEQ = 0xFFFFFFFF
TIMEOUT = 20


# ---------------------------------------------------------------- base58 ---
def b58_encode_check(prefix, payload):
    raw = bytes([prefix]) + payload
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    pad = len(raw) - len(raw.lstrip(b"\0"))
    return B58[0] * pad + out


def b58_decode_check(s):
    """Return payload bytes (prefix stripped) or raise ValueError."""
    n = 0
    for ch in s:
        i = B58.find(ch)
        if i < 0:
            raise ValueError("not base58")
        n = n * 58 + i
    pad = len(s) - len(s.lstrip(B58[0]))
    raw = b"\0" * pad + n.to_bytes((n.bit_length() + 7) // 8, "big")
    body, chk = raw[:-4], raw[-4:]
    if len(body) < 2 or hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != chk:
        raise ValueError("bad checksum")
    if body[0] != NODE_PUBLIC_PREFIX or len(body) != 34:
        raise ValueError("not a node public key")
    return body[1:]


def short(key):
    if not isinstance(key, str) or len(key) < 12:
        return str(key)
    return key[:6] + "…" + key[-4:]


# ------------------------------------------------------- manifest decode ---
FIELD_NAMES = {(2, 4): "Sequence", (7, 1): "PublicKey", (7, 3): "SigningPubKey",
               (7, 6): "Signature", (7, 7): "Domain", (7, 18): "MasterSignature"}
FIXED = {1: 2, 2: 4, 3: 8, 4: 16, 5: 32, 16: 1, 17: 20}


def _vl_len(b, i):
    b0 = b[i]
    if b0 <= 192:
        return b0, i + 1
    if b0 <= 240:
        return 193 + (b0 - 193) * 256 + b[i + 1], i + 2
    if b0 <= 254:
        return 12481 + (b0 - 241) * 65536 + b[i + 1] * 256 + b[i + 2], i + 3
    raise ValueError("bad VL length byte")


def decode_manifest(b64):
    """Decode the serialized manifest STObject. Returns dict of known fields."""
    b = base64.b64decode(b64, validate=True)
    i, out = 0, {}
    while i < len(b):
        h = b[i]
        i += 1
        t, f = h >> 4, h & 0x0F
        if t == 0:
            t, i = b[i], i + 1
        if f == 0:
            f, i = b[i], i + 1
        if t in (7, 8):
            n, i = _vl_len(b, i)
        elif t in FIXED:
            n = FIXED[t]
        else:
            raise ValueError("unsupported field type %d" % t)
        if i + n > len(b):
            raise ValueError("truncated field")
        val = b[i:i + n]
        i += n
        name = FIELD_NAMES.get((t, f), "field_%d_%d" % (t, f))
        out[name] = int.from_bytes(val, "big") if t == 2 else val
    return out


# ------------------------------------------------------------------ RPC ---
def http_rpc(url, method, params=None):
    body = {"method": method}
    if params is not None:
        body["params"] = [params]
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode())


def check_source(name, rpc, key):
    """rpc(method, params) -> parsed JSON or raises. Returns a result row."""
    row = {"source": name, "status": None, "reasons": []}
    try:
        si = rpc("server_info", None)
        info = (si.get("result") or {}).get("info") or {}
        row["build_version"] = info.get("build_version")
        row["server_state"] = info.get("server_state")
        row["validated_ledger"] = (info.get("validated_ledger") or {}).get("seq")
    except Exception as e:  # server_info is context only
        row["server_info_error"] = type(e).__name__
    try:
        resp = rpc("manifest", {"public_key": key})
    except Exception as e:
        row["status"] = "RPC_ERROR"
        row["reasons"].append("manifest call failed: %s" % type(e).__name__)
        return row
    res = resp.get("result") if isinstance(resp, dict) else None
    if not isinstance(res, dict) or res.get("status") != "success":
        err = (res or {}).get("error") if isinstance(res, dict) else None
        row["status"] = "RPC_ERROR"
        row["reasons"].append("manifest status not success (error=%s)" % err)
        return row
    det = res.get("details")
    if not isinstance(det, dict) or not res.get("manifest"):
        row["status"] = "UNKNOWN_KEY"
        row["reasons"].append("node has no manifest for this master key")
        return row
    row.update({"master_key": short(det.get("master_key")),
                "ephemeral_key": short(det.get("ephemeral_key")),
                "seq": det.get("seq"), "domain": det.get("domain")})
    row["_ephemeral_full"] = det.get("ephemeral_key")
    problems = []
    if det.get("master_key") != key:
        problems.append("details.master_key differs from requested key")
    try:
        m = decode_manifest(res["manifest"])
        if m.get("PublicKey") is None or b58_encode_check(NODE_PUBLIC_PREFIX, m["PublicKey"]) != key:
            problems.append("blob PublicKey differs from requested key")
        if m.get("SigningPubKey") is None or \
                b58_encode_check(NODE_PUBLIC_PREFIX, m["SigningPubKey"]) != det.get("ephemeral_key"):
            problems.append("blob SigningPubKey differs from details.ephemeral_key")
        if m.get("Sequence") != det.get("seq"):
            problems.append("blob Sequence %s != details.seq %s" % (m.get("Sequence"), det.get("seq")))
        blob_domain = m.get("Domain", b"").decode("ascii", "replace")
        if blob_domain != (det.get("domain") or ""):
            problems.append("blob Domain differs from details.domain")
        if "MasterSignature" not in m or "Signature" not in m:
            problems.append("blob lacks Signature/MasterSignature")
        row["blob_fields"] = sorted(k for k in m if not k.startswith("field_"))
    except (ValueError, TypeError, base64.binascii.Error) as e:
        problems.append("manifest blob does not decode: %s" % e)
    if det.get("seq") == REVOKED_SEQ:
        row["status"] = "REVOKED"
        row["reasons"].append("manifest sequence 0xFFFFFFFF = master key revoked")
    elif problems:
        row["status"] = "INCONSISTENT"
        row["reasons"].extend(problems)
    else:
        row["status"] = "OK"
    return row


def compare(rows):
    ok = [r for r in rows if r["status"] == "OK"]
    out = []
    for field, label in (("seq", "SEQ_MISMATCH"), ("_ephemeral_full", "EPHEMERAL_MISMATCH"),
                         ("domain", "DOMAIN_MISMATCH")):
        vals = {r["source"]: r.get(field) for r in ok}
        if len(set(map(json.dumps, vals.values()))) > 1:
            shown = {s: (short(v) if field == "_ephemeral_full" else v) for s, v in vals.items()}
            out.append({"check": label, "values": shown})
    return out


def run_check(key, sources, admin_si=None):
    rows = [check_source(n, rpc, key) for n, rpc in sources]
    mism = compare(rows)
    admin = None
    if admin_si is not None:
        info = (admin_si.get("result") or {}).get("info") or {}
        pv = info.get("pubkey_validator")
        admin = {"pubkey_validator": short(pv), "matches_key": pv == key,
                 "server_state": info.get("server_state"), "build_version": info.get("build_version")}
    fails = [r for r in rows if r["status"] != "OK"]
    if admin is not None and not admin["matches_key"]:
        fails.append({"source": "admin", "status": "KEY_MISMATCH"})
    if fails:
        overall = "FAIL"
    elif mism or len(rows) < 2:
        overall = "WARN"
    else:
        overall = "PASS"
    for r in rows:
        r.pop("_ephemeral_full", None)
    return {"tool_version": TOOL_VERSION, "key": short(key), "overall": overall,
            "sources": rows, "mismatches": mism, "admin_server_info": admin}


def render(rep):
    lines = ["%s  key %s  OVERALL: %s" % (rep["tool_version"], rep["key"], rep["overall"])]
    lines.append("%-8s %-12s %-12s %-12s %4s %-24s %s" % (
        "source", "status", "master", "ephemeral", "seq", "domain", "ledger/state"))
    for r in rep["sources"]:
        lines.append("%-8s %-12s %-12s %-12s %4s %-24s %s/%s" % (
            r["source"], r["status"], r.get("master_key", "-"), r.get("ephemeral_key", "-"),
            r.get("seq", "-"), (r.get("domain") or "-")[:24], r.get("validated_ledger", "-"),
            r.get("server_state", "-")))
        for why in r["reasons"]:
            lines.append("         ! " + why)
    for m in rep["mismatches"]:
        lines.append("MISMATCH %s %s" % (m["check"], json.dumps(m["values"], ensure_ascii=False)))
    if not rep["mismatches"]:
        n_ok = sum(r["status"] == "OK" for r in rep["sources"])
        lines.append("cross-source: all %d OK sources agree on seq, ephemeral key and domain" % n_ok
                     if n_ok >= 2 else "cross-source: only %d OK source, nothing to compare" % n_ok)
    if rep["admin_server_info"]:
        a = rep["admin_server_info"]
        lines.append("admin server_info: pubkey_validator %s matches_key=%s state=%s" % (
            a["pubkey_validator"], a["matches_key"], a["server_state"]))
    return "\n".join(lines)


# ------------------------------------------------------------- selftest ---
def _vl(n):
    assert n <= 192
    return bytes([n])


def build_blob(seq, master, signing, domain=""):
    """Serialize a manifest-shaped STObject (fake signatures) for fixtures."""
    mb, sb = b58_decode_check(master), b58_decode_check(signing)
    b = bytes([0x24]) + seq.to_bytes(4, "big")
    b += bytes([0x71]) + _vl(len(mb)) + mb
    b += bytes([0x73]) + _vl(len(sb)) + sb
    b += bytes([0x76]) + _vl(70) + b"\x30" * 70
    if domain:
        b += bytes([0x77]) + _vl(len(domain)) + domain.encode()
    b += bytes([0x70, 0x12]) + _vl(64) + b"\x11" * 64
    return base64.b64encode(b).decode()


def _manifest_resp(seq, master, signing, domain, blob=None, details_seq=None):
    return {"result": {"status": "success", "requested": master,
                       "manifest": blob or build_blob(seq, master, signing, domain),
                       "details": {"master_key": master, "ephemeral_key": signing,
                                   "seq": seq if details_seq is None else details_seq, "domain": domain}}}


SI = {"result": {"status": "success", "info": {"build_version": "1.0.9", "server_state": "full",
                                               "validated_ledger": {"seq": 100}}}}


def _fake(manifest_resp):
    def rpc(method, params):
        if isinstance(manifest_resp, Exception) and method == "manifest":
            raise manifest_resp
        return SI if method == "server_info" else manifest_resp
    return rpc


def selftest():
    M = b58_encode_check(NODE_PUBLIC_PREFIX, b"\xED" + hashlib.sha256(b"master").digest())
    E1 = b58_encode_check(NODE_PUBLIC_PREFIX, b"\x02" + hashlib.sha256(b"eph1").digest())
    E2 = b58_encode_check(NODE_PUBLIC_PREFIX, b"\x03" + hashlib.sha256(b"eph2").digest())
    good = _manifest_resp(2, M, E1, "example.org")
    unknown = {"result": {"status": "success", "requested": M}}
    invalid = {"result": {"status": "error", "error": "invalidParams", "error_code": 31}}
    admin_ok = {"result": {"info": {"pubkey_validator": M, "server_state": "proposing"}}}
    admin_bad = {"result": {"info": {"pubkey_validator": E2, "server_state": "proposing"}}}
    cases = [
        # name, sources, admin, expect_overall, expect_statuses, expect_mismatch_checks
        ("agree", [("a", _fake(good)), ("b", _fake(good))], admin_ok, "PASS", ["OK", "OK"], []),
        ("neg_seq_mismatch", [("a", _fake(good)), ("b", _fake(_manifest_resp(3, M, E2, "example.org")))],
         None, "WARN", ["OK", "OK"], ["SEQ_MISMATCH", "EPHEMERAL_MISMATCH"]),
        ("neg_seq_only_mismatch", [("a", _fake(good)), ("b", _fake(_manifest_resp(3, M, E1, "example.org")))],
         None, "WARN", ["OK", "OK"], ["SEQ_MISMATCH"]),
        ("neg_domain_mismatch", [("a", _fake(good)), ("b", _fake(_manifest_resp(2, M, E1, "other.org")))],
         None, "WARN", ["OK", "OK"], ["DOMAIN_MISMATCH"]),
        ("neg_unknown_key", [("a", _fake(good)), ("b", _fake(unknown))], None, "FAIL", ["OK", "UNKNOWN_KEY"], []),
        ("neg_rpc_error_exception", [("a", _fake(good)), ("b", _fake(urllib.error.URLError("refused")))],
         None, "FAIL", ["OK", "RPC_ERROR"], []),
        ("neg_rpc_error_status", [("a", _fake(invalid)), ("b", _fake(good))], None, "FAIL", ["RPC_ERROR", "OK"], []),
        ("neg_rpc_error_not_json_shape", [("a", _fake(["junk"])), ("b", _fake(good))], None, "FAIL",
         ["RPC_ERROR", "OK"], []),
        ("neg_blob_details_disagree", [("a", _fake(_manifest_resp(2, M, E1, "example.org", details_seq=5))),
                                       ("b", _fake(good))], None, "FAIL", ["INCONSISTENT", "OK"], []),
        ("neg_blob_garbage", [("a", _fake(_manifest_resp(2, M, E1, "example.org", blob="!!notbase64"))),
                              ("b", _fake(good))], None, "FAIL", ["INCONSISTENT", "OK"], []),
        ("neg_revoked", [("a", _fake(_manifest_resp(REVOKED_SEQ, M, E1, ""))), ("b", _fake(good))],
         None, "FAIL", ["REVOKED", "OK"], []),
        ("neg_admin_key_mismatch", [("a", _fake(good)), ("b", _fake(good))], admin_bad, "FAIL", ["OK", "OK"], []),
        ("neg_single_source", [("a", _fake(good))], None, "WARN", ["OK"], []),
    ]
    failed = 0
    for name, srcs, admin, exp_overall, exp_status, exp_mism in cases:
        try:
            rep = run_check(M, srcs, admin)
            got_status = [r["status"] for r in rep["sources"]]
            got_mism = [m["check"] for m in rep["mismatches"]]
            ok = rep["overall"] == exp_overall and got_status == exp_status and got_mism == exp_mism
            detail = "overall=%s statuses=%s mismatches=%s" % (rep["overall"], got_status, got_mism)
        except Exception as e:  # a crash is a reported case failure, never a pass
            ok, detail = False, "CRASH %s: %s" % (type(e).__name__, e)
        if not ok:
            failed += 1
        print("%s %-30s %s%s" % ("PASS" if ok else "FAIL", name, detail,
                                 "" if ok else "  (expected overall=%s statuses=%s mismatches=%s)" % (
                                     exp_overall, exp_status, exp_mism)))
    # leak test: full keys must never appear in rendered or JSON output
    rep = run_check(M, [("a", _fake(good)), ("b", _fake(_manifest_resp(3, M, E2, "example.org")))], admin_ok)
    text = render(rep) + json.dumps(rep)
    leak_ok = all(k not in text for k in (M, E1, E2))
    print("%s %-30s full keys absent from output=%s" % ("PASS" if leak_ok else "FAIL", "leak_full_keys", leak_ok))
    failed += 0 if leak_ok else 1
    # base58 round trip (encode -> decode -> encode) and checksum rejection
    rt = b58_encode_check(NODE_PUBLIC_PREFIX, b58_decode_check(M)) == M
    try:
        b58_decode_check(M[:-1] + ("a" if M[-1] != "a" else "b"))
        rt = False  # a corrupted key must not decode
    except ValueError:
        pass
    print("%s %-30s round_trip=%s" % ("PASS" if rt else "FAIL", "base58_round_trip", rt))
    failed += 0 if rt else 1
    total = len(cases) + 2
    print("SELFTEST %s %d/%d" % ("PASS" if not failed else "FAIL", total - failed, total))
    return 0 if not failed else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--key", required=True, help="validator master public key (n...)")
    c.add_argument("--source", action="append", required=True, metavar="NAME=URL")
    c.add_argument("--admin-server-info", metavar="FILE", help="server_info JSON from the admin view, or - for stdin")
    c.add_argument("--json", metavar="OUT", help="also write the report as JSON")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    try:
        b58_decode_check(a.key)
    except ValueError as e:
        print("bad --key: %s" % e, file=sys.stderr)
        return 3
    sources = []
    for s in a.source:
        if "=" not in s:
            print("--source must be NAME=URL", file=sys.stderr)
            return 3
        n, u = s.split("=", 1)
        sources.append((n, lambda m, p, u=u: http_rpc(u, m, p)))
    admin = None
    if a.admin_server_info:
        f = sys.stdin if a.admin_server_info == "-" else open(a.admin_server_info)
        admin = json.load(f)
    rep = run_check(a.key, sources, admin)
    print(render(rep))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rep, f, indent=1, ensure_ascii=False)
            f.write("\n")
    return {"PASS": 0, "WARN": 1, "FAIL": 2}[rep["overall"]]


if __name__ == "__main__":
    sys.exit(main())
