#!/usr/bin/env python3
"""unl_manifest_domain_audit.py - read-only, network-wide UNL manifest + domain audit
for Post Fiat validators.

Version 1.0.0. Uses only public data:
  * the publisher validator list (default https://postfiat.org/testnet_vl.json),
  * public RPC `manifest` (default https://rpc.testnet.postfiat.org),
  * public VHS /v1/network/validators (default https://vhs.testnet.postfiat.org),
  * each declared domain's https://<domain>/.well-known/pft-ledger.toml
    (falls back to xrp-ledger.toml).

For every validator on the published list it records: manifest sequence (VL copy
and live RPC copy), signing-key rotation evidence, declared domain, manifest
signature checks, and the TOML attestation result with a specific reason.

It never talks to a local node, never reads config or keys, never writes anything
except the --out file. Identifiers in the output are hashed:
  id = "v-" + sha256(master public key string)[:10]
  signing keys are recorded only as sha256(key string)[:10].
Domains are public by design (they are published in the manifest) and are kept.

Needs Python 3.11+ (tomllib) and the `cryptography` package for signature checks
(without it, signature fields are reported as "unchecked: no cryptography").

Exit codes: 0 = all listed validators verified, 1 = at least one validator not
verified (finding, not an error), 2 = could not fetch the validator list / RPC.
"""
import argparse, base64, hashlib, json, socket, ssl, sys, time, urllib.error, urllib.request

VERSION = "1.0.1"
UA = "unl-manifest-domain-audit/" + VERSION
ALPHABET = b"rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"

try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None
try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils
    HAVE_CRYPTO = True
except ImportError:  # pragma: no cover
    HAVE_CRYPTO = False


def hid(s):
    return hashlib.sha256(s.encode()).hexdigest()[:10]


def b58decode_check(s):
    n = 0
    for ch in s.encode():
        n = n * 58 + ALPHABET.index(ch)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    pad = len(s) - len(s.lstrip("r"))
    raw = b"\x00" * pad + raw
    body, chk = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != chk:
        raise ValueError("bad base58 checksum")
    return body


def b58encode_check(body):
    data = body + hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4]
    n = int.from_bytes(data, "big")
    out = bytearray()
    while n:
        n, r = divmod(n, 58)
        out.append(ALPHABET[r])
    pad = len(data) - len(data.lstrip(b"\x00"))
    return (ALPHABET[0:1] * pad + bytes(reversed(out))).decode()


def node_pub_bytes(key_b58):
    body = b58decode_check(key_b58)
    if body[0] != 0x1C or len(body) != 34:
        raise ValueError("not a node public key")
    return body[1:]


def sha512half(b):
    return hashlib.sha512(b).digest()[:32]


def verify(pub, msg, sig):
    """True/False, or a string when it cannot be checked."""
    if not HAVE_CRYPTO:
        return "unchecked: no cryptography"
    try:
        if pub[0] == 0xED:
            ed25519.Ed25519PublicKey.from_public_bytes(pub[1:]).verify(sig, msg)
        else:
            k = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256K1(), pub)
            k.verify(sig, sha512half(msg), ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        return True
    except InvalidSignature:
        return False
    except Exception as e:  # malformed key/signature
        return "error: " + type(e).__name__


# --- minimal STObject parser for manifests -------------------------------------
FIXED = {1: 2, 2: 4, 3: 8, 4: 16, 5: 32, 16: 1, 17: 20}
NAMES = {(2, 4): "Sequence", (1, 2): "Version", (7, 1): "PublicKey", (7, 3): "SigningPubKey",
         (7, 6): "Signature", (7, 7): "Domain", (7, 18): "MasterSignature"}
NON_SIGNING = {(7, 6), (7, 18)}


def parse_manifest(blob):
    i, fields = 0, []
    while i < len(blob):
        start = i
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
        val = blob[i:i + ln]; i += ln
        fields.append(((t, f), blob[start:i], val))
    return fields


def check_manifest(b64):
    """Decode a base64 manifest and verify both signatures."""
    out = {"parse": "ok"}
    try:
        blob = base64.b64decode(b64)
        fields = parse_manifest(blob)
    except Exception as e:
        return {"parse": "error: %s" % e}
    vals = {NAMES.get(k, str(k)): v for k, _, v in fields}
    signing_data = b"MAN\x00" + b"".join(raw for k, raw, _ in fields if k not in NON_SIGNING)
    seq = int.from_bytes(vals["Sequence"], "big") if "Sequence" in vals else None
    out["seq"] = seq
    out["revoked"] = seq == 0xFFFFFFFF
    master = vals.get("PublicKey")
    signing = vals.get("SigningPubKey")
    out["master_b58"] = b58encode_check(b"\x1c" + master) if master else None
    out["signing_b58"] = b58encode_check(b"\x1c" + signing) if signing else None
    out["master_key_type"] = ("ed25519" if master and master[0] == 0xED else "secp256k1") if master else None
    out["domain"] = vals["Domain"].decode("ascii", "replace") if "Domain" in vals else None
    out["master_sig_valid"] = verify(master, signing_data, vals["MasterSignature"]) if master and "MasterSignature" in vals else "missing"
    if out["revoked"]:
        out["signing_sig_valid"] = "n/a (revoked)"
    else:
        out["signing_sig_valid"] = verify(signing, signing_data, vals["Signature"]) if signing and "Signature" in vals else "missing"
    out["blob_sha256"] = hashlib.sha256(blob).hexdigest()
    return out


# --- network helpers ----------------------------------------------------------
def http_get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        return r.status, r.read(512 * 1024)


def rpc(url, method, params, timeout):
    body = json.dumps({"method": method, "params": [params]}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())["result"]


def fetch_toml(domain, timeout):
    """Return (reason, path, parsed_or_None). reason == 'ok' on success.
    If both paths fail softly, reason lists every attempt and path is the primary one."""
    last, tried = None, []
    for path in ("/.well-known/pft-ledger.toml", "/.well-known/xrp-ledger.toml"):
        url = "https://" + domain + path
        try:
            status, data = http_get(url, timeout)
        except urllib.error.HTTPError as e:
            last = ("HTTP_%d" % e.code, path, None)
            tried.append("%s %s" % (path.rsplit("/", 1)[1], last[0]))
            continue
        except urllib.error.URLError as e:
            r = e.reason
            if isinstance(r, socket.gaierror):
                return ("DNS_FAIL", path, None)
            if isinstance(r, ssl.SSLError):
                return ("TLS_FAIL: " + (getattr(r, "reason", None) or type(r).__name__), path, None)
            if isinstance(r, (socket.timeout, TimeoutError)):
                return ("TIMEOUT", path, None)
            return ("CONNECT_FAIL: " + str(r)[:60], path, None)
        except (socket.timeout, TimeoutError):
            return ("TIMEOUT", path, None)
        except Exception as e:
            return ("FETCH_ERROR: " + type(e).__name__, path, None)
        if tomllib is None:
            return ("TOML_PARSER_MISSING", path, None)
        try:
            return ("ok", path, tomllib.loads(data.decode("utf-8")))
        except Exception as e:
            last = ("TOML_PARSE_FAIL: " + type(e).__name__, path, None)
            tried.append("%s %s" % (path.rsplit("/", 1)[1], last[0]))
            continue
    if len(tried) > 1:
        return ("%s (%s)" % (last[0], "; ".join(tried)), "/.well-known/pft-ledger.toml", None)
    return last


def attestation(domain, master_b58, toml):
    entries = toml.get("VALIDATORS") or toml.get("validators") or []
    match = [e for e in entries if isinstance(e, dict) and e.get("public_key") == master_b58]
    if not entries:
        return "NO_VALIDATORS_TABLE", len(entries)
    if not match:
        return "KEY_NOT_LISTED", len(entries)
    att = match[0].get("attestation")
    if not att:
        return "NO_ATTESTATION", len(entries)
    try:
        sig = bytes.fromhex(att)
    except ValueError:
        return "BAD_ATTESTATION_HEX", len(entries)
    msg = ("[domain-attestation-blob:%s:%s]" % (domain, master_b58)).encode()
    ok = verify(node_pub_bytes(master_b58), msg, sig)
    if ok is True:
        return "VERIFIED", len(entries)
    if ok is False:
        return "BAD_ATTESTATION_SIGNATURE", len(entries)
    return "ATTESTATION_" + str(ok), len(entries)


def self_test(a):
    """Prove the checks can fail: take the first listed manifest and its domain TOML,
    tamper with them, and require the verifier to reject every tampered copy."""
    _, vlraw = http_get(a.vl, a.timeout)
    vl = json.loads(vlraw)
    lst = json.loads(base64.b64decode(vl["blobs_v2"][0]["blob"] if "blobs_v2" in vl else vl["blob"]))
    ent = lst["validators"][0]
    good = check_manifest(ent["manifest"])
    blob = bytearray(base64.b64decode(ent["manifest"]))
    blob[-5] ^= 0x01  # last field is a signature in canonical order
    bad = check_manifest(base64.b64encode(bytes(blob)).decode())
    mk = good["master_b58"]
    reason, path, toml = fetch_toml(good["domain"], a.timeout)
    att_good = attestation(good["domain"], mk, toml)[0] if reason == "ok" else reason
    att_wrong_domain = attestation("example.invalid", mk, toml)[0] if reason == "ok" else reason
    tampered = json.loads(json.dumps(toml)) if toml else {}
    for e in tampered.get("VALIDATORS", []):
        if e.get("public_key") == mk and e.get("attestation"):
            h = e["attestation"]
            e["attestation"] = ("0" if h[0] != "0" else "1") + h[1:]
    att_tampered = attestation(good["domain"], mk, tampered)[0] if toml else reason
    dns = fetch_toml("no-such-host.invalid", a.timeout)[0]
    checks = [
        ("untampered manifest: both signatures valid", good["master_sig_valid"] is True and good["signing_sig_valid"] is True),
        ("1 bit flipped in manifest: a signature fails", bad.get("master_sig_valid") is not True or bad.get("signing_sig_valid") is not True),
        ("untampered attestation: VERIFIED", att_good == "VERIFIED"),
        ("attestation checked against wrong domain: rejected", att_wrong_domain == "BAD_ATTESTATION_SIGNATURE"),
        ("1 hex digit changed in attestation: rejected", att_tampered == "BAD_ATTESTATION_SIGNATURE"),
        ("unresolvable domain: DNS_FAIL", dns == "DNS_FAIL"),
    ]
    print("self-test on v-%s (%s, %s key)" % (hid(mk), good["domain"], good["master_key_type"]))
    for name, ok in checks:
        print("  [%s] %s" % ("PASS" if ok else "FAIL", name))
    print("  detail: tampered manifest master_sig=%s signing_sig=%s; wrong-domain=%s; tampered-att=%s; dns=%s"
          % (bad.get("master_sig_valid"), bad.get("signing_sig_valid"), att_wrong_domain, att_tampered, dns))
    return 0 if all(ok for _, ok in checks) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--vl", default="https://postfiat.org/testnet_vl.json")
    ap.add_argument("--rpc", default="https://rpc.testnet.postfiat.org")
    ap.add_argument("--vhs", default="https://vhs.testnet.postfiat.org")
    ap.add_argument("--previous", help="earlier --out file; compares signing keys/seq to detect rotations")
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--all-vhs", action="store_true", help="also audit validators VHS knows that are not on the list (reported separately)")
    ap.add_argument("--out", help="raw JSON output file (required unless --self-test)")
    ap.add_argument("--self-test", action="store_true", help="negative controls: tampered signatures and a bad domain must fail")
    a = ap.parse_args()
    if a.self_test:
        return self_test(a)
    if not a.out:
        ap.error("--out is required")

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        _, vlraw = http_get(a.vl, a.timeout)
        vl = json.loads(vlraw)
        blob = vl["blobs_v2"][0]["blob"] if "blobs_v2" in vl else vl["blob"]
        lst = json.loads(base64.b64decode(blob))
    except Exception as e:
        print("FATAL: cannot read validator list: %s" % e, file=sys.stderr)
        return 2
    vl_seq = lst.get("sequence")
    try:
        _, vraw = http_get(a.vhs.rstrip("/") + "/v1/network/validators", a.timeout)
        vhs = {v.get("master_key") or v.get("validation_public_key"): v for v in json.loads(vraw)["validators"]}
    except Exception as e:
        vhs, vhs_err = {}, str(e)
    else:
        vhs_err = None
    prev = {}
    if a.previous:
        with open(a.previous) as fh:
            prev = {r["id"]: r for r in json.load(fh)["validators"]}

    targets = []
    for ent in lst["validators"]:
        mk = ent["validation_public_key"]
        if all(c in "0123456789abcdefABCDEF" for c in mk):  # VL v2 lists keys as hex
            mk = b58encode_check(b"\x1c" + bytes.fromhex(mk))
        targets.append((mk, ent["manifest"]))
    listed = {mk for mk, _ in targets}
    if a.all_vhs:
        targets += [(mk, None) for mk in sorted(vhs) if mk and mk not in listed]

    rows, extra = [], []
    for mk, vl_manifest in targets:
        row = {"id": "v-" + hid(mk), "on_list": vl_manifest is not None}
        if vl_manifest is not None:
            vlm = check_manifest(vl_manifest)
            row["vl_manifest"] = {k: vlm.get(k) for k in ("parse", "seq", "revoked", "master_key_type", "domain", "master_sig_valid", "signing_sig_valid", "blob_sha256")}
            row["vl_manifest"]["signing_key_h"] = hid(vlm["signing_b58"]) if vlm.get("signing_b58") else None
            row["vl_manifest"]["master_matches_list_key"] = vlm.get("master_b58") == mk
        else:
            vlm = {}
            row["vl_manifest"] = {"error": "not on the published list"}
        try:
            res = rpc(a.rpc, "manifest", {"public_key": mk}, a.timeout)
            if res.get("status") == "success" and res.get("manifest"):
                rm = check_manifest(res["manifest"])
                det = res.get("details", {})
                row["rpc_manifest"] = {k: rm.get(k) for k in ("parse", "seq", "revoked", "domain", "master_sig_valid", "signing_sig_valid", "blob_sha256")}
                row["rpc_manifest"]["signing_key_h"] = hid(rm["signing_b58"]) if rm.get("signing_b58") else None
                row["rpc_manifest"]["details_seq"] = det.get("seq")
                row["rpc_manifest"]["details_domain"] = det.get("domain")
                row["rpc_manifest"]["details_signing_key_h"] = hid(det["ephemeral_key"]) if det.get("ephemeral_key") else None
            else:
                row["rpc_manifest"] = {"error": res.get("error") or "no manifest returned"}
        except Exception as e:
            row["rpc_manifest"] = {"error": "rpc failed: %s" % type(e).__name__}
        v = vhs.get(mk)
        if v:
            row["vhs"] = {"unl": v.get("unl"), "domain": v.get("domain"), "domain_verified": v.get("domain_verified"),
                          "signing_key_h": hid(v["signing_key"]) if v.get("signing_key") else None,
                          "server_version": v.get("server_version"),
                          "agreement_24h": (v.get("agreement_24h") or {}).get("score")}
        else:
            row["vhs"] = {"error": vhs_err or "not in VHS validator list"}

        # rotation evidence
        rpcm = row["rpc_manifest"]
        live_seq = rpcm.get("seq")
        live_sk = rpcm.get("signing_key_h")
        rot = {"vl_seq": vlm.get("seq"), "live_seq": live_seq}
        if live_seq is None:
            rot["status"] = "UNAVAILABLE: no live manifest from public RPC"
        elif vlm.get("seq") is not None and live_seq > vlm["seq"]:
            rot["status"] = "ROTATED_SINCE_LIST: seq %d in list -> %d live" % (vlm["seq"], live_seq)
        elif live_seq == 1:
            rot["status"] = "NONE_OBSERVED: original manifest (seq 1)"
        else:
            rot["status"] = "REISSUED_BEFORE_LIST: seq %d (earlier keys not publicly observable)" % live_seq
        rot["signing_key_consistent"] = {
            "vl_vs_live": row["vl_manifest"]["signing_key_h"] == live_sk if live_sk and vl_manifest is not None else None,
            "vhs_vs_live": (row["vhs"].get("signing_key_h") == live_sk) if live_sk and "signing_key_h" in row["vhs"] else None,
        }
        p = prev.get(row["id"])
        if p:
            pr = p.get("rpc_manifest", {})
            rot["vs_previous"] = {"previous_seq": pr.get("seq"), "previous_signing_key_h": pr.get("signing_key_h"),
                                  "changed": (pr.get("seq"), pr.get("signing_key_h")) != (live_seq, live_sk)}
        row["rotation"] = rot

        # domain + TOML attestation
        domain = rpcm.get("domain") or vlm.get("domain")
        row["domain"] = domain
        if not domain:
            row["toml"] = {"result": "NO_DOMAIN", "reason": "manifest declares no domain"}
        else:
            reason, path, toml = fetch_toml(domain, a.timeout)
            if reason != "ok":
                row["toml"] = {"result": "FAILED", "reason": reason, "path": path}
            else:
                res, n = attestation(domain, mk, toml)
                row["toml"] = {"result": "VERIFIED" if res == "VERIFIED" else "FAILED", "reason": res, "path": path, "validators_in_toml": n}
        row["toml"]["vhs_domain_verified"] = row["vhs"].get("domain_verified")
        row["toml"]["agrees_with_vhs"] = (row["toml"]["result"] == "VERIFIED") == bool(row["vhs"].get("domain_verified")) if "domain_verified" in row["vhs"] else None
        (rows if vl_manifest is not None else extra).append(row)

    summary = {
        "validators_in_list": len(rows),
        "vhs_unl_count": sum(1 for v in vhs.values() if v.get("unl")),
        "listed_but_not_vhs_unl": sum(1 for r in rows if not r["vhs"].get("unl")),
        "vhs_unl_not_in_list": sorted("v-" + hid(k) for k, v in vhs.items() if v.get("unl") and "v-" + hid(k) not in {r["id"] for r in rows}),
        "manifest_sigs_valid_vl": sum(1 for r in rows if r["vl_manifest"].get("master_sig_valid") is True and r["vl_manifest"]["signing_sig_valid"] is True),
        "manifest_sigs_valid_live": sum(1 for r in rows if r["rpc_manifest"].get("master_sig_valid") is True and r["rpc_manifest"].get("signing_sig_valid") is True),
        "domain_declared": sum(1 for r in rows if r["domain"]),
        "toml_verified": sum(1 for r in rows if r["toml"]["result"] == "VERIFIED"),
        "toml_failed": sum(1 for r in rows if r["toml"]["result"] == "FAILED"),
        "no_domain": sum(1 for r in rows if r["toml"]["result"] == "NO_DOMAIN"),
        "disagree_with_vhs": sum(1 for r in rows if r["toml"]["agrees_with_vhs"] is False),
        "rotated_since_list": sum(1 for r in rows if r["rotation"]["status"].startswith("ROTATED")),
        "seq_gt_1": sum(1 for r in rows if (r["rotation"]["live_seq"] or 0) > 1),
        "master_key_types": {t: sum(1 for r in rows if r["vl_manifest"].get("master_key_type") == t) for t in ("ed25519", "secp256k1")},
    }
    extra_summary = None
    if a.all_vhs:
        extra_summary = {"validators": len(extra),
                         "toml_verified": sum(1 for r in extra if r["toml"]["result"] == "VERIFIED"),
                         "no_domain": sum(1 for r in extra if r["toml"]["result"] == "NO_DOMAIN"),
                         "failed_by_reason": {}}
        for r in extra:
            if r["toml"]["result"] == "FAILED":
                k = r["toml"]["reason"].split(":")[0].split(" (")[0]
                extra_summary["failed_by_reason"][k] = extra_summary["failed_by_reason"].get(k, 0) + 1
        extra_summary["disagree_with_vhs"] = sum(1 for r in extra if r["toml"]["agrees_with_vhs"] is False)
    out = {"tool": "unl_manifest_domain_audit.py", "version": VERSION, "started_utc": started,
           "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "sources": {"vl": a.vl, "rpc": a.rpc, "vhs": a.vhs, "previous": bool(a.previous)},
           "crypto_checks": HAVE_CRYPTO,
           "validator_list": {"sequence": vl_seq, "effective": lst.get("effective"), "expiration": lst.get("expiration"),
                              "publisher_key_h": hid(vl.get("public_key", ""))},
           "summary": summary, "validators": rows}
    if a.all_vhs:
        out["not_on_list_summary"] = extra_summary
        out["not_on_list"] = extra
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
        fh.write("\n")

    print("unl_manifest_domain_audit %s  list seq %s  %d validators  (%s .. %s)" % (VERSION, vl_seq, len(rows), started, out["finished_utc"]))
    print("%-13s %-7s %-7s %-34s %-9s %s" % ("id", "vl_seq", "live", "domain", "toml", "reason / rotation"))
    for r in sorted(rows, key=lambda r: (r["toml"]["result"] != "FAILED", r["domain"] or "")):
        print("%-13s %-7s %-7s %-34s %-9s %s | %s" % (r["id"], r["rotation"]["vl_seq"], r["rotation"]["live_seq"],
              (r["domain"] or "-")[:34], r["toml"]["result"], r["toml"]["reason"], r["rotation"]["status"]))
    print("SUMMARY " + json.dumps(summary, sort_keys=True))
    if a.all_vhs:
        print("-- not on the published list (VHS only): %d" % len(extra))
        for r in sorted(extra, key=lambda r: (r["toml"]["result"], r["domain"] or "")):
            print("%-13s %-7s %-7s %-34s %-9s %s" % (r["id"], "-", r["rotation"]["live_seq"],
                  (r["domain"] or "-")[:34], r["toml"]["result"], r["toml"]["reason"]))
        print("NOT_ON_LIST_SUMMARY " + json.dumps(extra_summary, sort_keys=True))
    return 0 if summary["toml_verified"] == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
