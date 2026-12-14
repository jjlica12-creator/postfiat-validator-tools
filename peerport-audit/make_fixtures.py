#!/usr/bin/env python3
"""Writes the synthetic offline fixtures in fixtures/ (TEST-NET IPs and made-up keys only)."""
import copy
import json
import os

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
VKEY = "nHTESTvalidatorKEYxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"   # 52 chars, not a real key
NKEY = "n9TESTnodeKEYyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyy"
PUB = "ED" + "AB" * 32
HDR = {"Server": "postfiatd-1.0.9", "Content-Type": "application/json", "Connection": "close"}
TLS13 = {"version": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384", "cert_sha256": "0" * 64,
         "cert_der_bytes": 700}

CRAWL = {"version": 2,
         "server": {"build_version": "1.0.9", "pubkey_validator": VKEY, "pubkey_node": NKEY,
                    "uptime": 904184, "load_factor": 256, "io_latency_ms": 1, "peers": 3,
                    "server_state": "full", "state_accounting": {"full": {"duration_us": "1"}},
                    "ports": [{"port": "2559", "protocol": ["peer"]},
                              {"port": "6005", "protocol": ["wss"]},
                              {"port": "50051", "protocol": ["grpc"]}]},
         "overlay": {"active": [
             {"ip": "203.0.113.10", "port": "2559", "public_key": "n9peerA", "type": "out", "version": "postfiatd-1.0.9"},
             {"ip": "198.51.100.22", "port": "51235", "public_key": "n9peerB", "type": "in", "version": "postfiatd-1.0.9"},
             {"public_key": "n9peerC-private", "type": "out", "version": "postfiatd-1.0.8"}]},
         "unl": {"validator_sites": [{"uri": "https://example.org/vl.json"}],
                 "publisher_lists": [{"pubkey_publisher": PUB, "seq": 33, "uri": "192.0.2.44:34906"}],
                 "validator_list": {"status": "active"}, "local_static_keys": [], "NegativeUNL": []}}


def ep(status, body, headers=HDR):
    return {"status": status, "headers": dict(headers), "body": body if isinstance(body, str) else json.dumps(body)}


def cap(vantage, tls, crawl, health=(200, {"info": {}}), vl=(403, "Forbidden"), vlpub=None):
    c = {"tool": "peerport_audit", "vantage": vantage, "captured_utc": "2026-12-14T00:00:00Z",
         "requests": 4 + (vlpub is not None), "tls": tls,
         "endpoints": {"/crawl": ep(*crawl), "/health": ep(*health), "/vl": ep(*vl, headers={"Server": "postfiatd-1.0.9"})}}
    if vlpub:
        c["endpoints"]["/vl/<publisher>"] = ep(*vlpub)
    return c


def main():
    os.makedirs(D, exist_ok=True)
    fx, cases = {}, []
    leak = [VKEY, NKEY, "203.0.113.10", "198.51.100.22", "192.0.2.44"]
    base_ids = ["CRAWL_BUILD_VERSION", "CRAWL_OPEN", "CRAWL_OPS_TELEMETRY", "CRAWL_PEER_IPS",
                "CRAWL_PORTS_NONPEER", "CRAWL_UNL", "CRAWL_UNL_SOURCE_IP", "CRAWL_VALIDATOR_KEY",
                "HEALTH_STATUS", "SERVER_HEADER_VERSION", "TLS_INFO", "VL_NOT_SERVED", "VL_SERVED"]
    hard_ids = ["CRAWL_CLOSED", "HEALTH_STATUS", "SERVER_HEADER_VERSION", "TLS_INFO", "VL_NOT_SERVED"]

    fx["default_exposed.json"] = cap("fixture", TLS13, (200, CRAWL), vlpub=(200, {"blob": "x"}))
    cases.append({"file": "default_exposed.json", "kind": "baseline", "status": "WARN", "exit": 1,
                  "ids": base_ids, "must_not_leak": leak})

    fx["hardened.json"] = cap("fixture", TLS13, (403, "Forbidden"))
    cases.append({"file": "hardened.json", "kind": "baseline", "status": "PASS", "exit": 0, "ids": hard_ids})

    neg = copy.deepcopy(CRAWL)
    neg["overlay"]["active"].append({"ip": "10.0.3.7", "port": "51235", "public_key": "n9peerD", "type": "out"})
    neg["overlay"]["active"].append({"ip": "[fd00::5]:51235", "public_key": "n9peerE", "type": "in"})
    fx["neg_private_ip.json"] = cap("fixture", TLS13, (200, neg), vlpub=(200, {"blob": "x"}))
    cases.append({"file": "neg_private_ip.json", "kind": "negative", "status": "FAIL", "exit": 2,
                  "ids": base_ids + ["PRIVATE_IP"], "must_not_leak": leak + ["10.0.3.7", "fd00::5"]})

    fx["neg_private_ip_text.json"] = cap("fixture", TLS13, (403, "Forbidden"),
                                         vl=(403, "Forbidden: request from 192.168.1.5 refused"))
    cases.append({"file": "neg_private_ip_text.json", "kind": "negative", "status": "FAIL", "exit": 2,
                  "ids": hard_ids + ["PRIVATE_IP"], "must_not_leak": ["192.168.1.5"]})

    old = dict(TLS13, version="TLSv1.1", cipher="ECDHE-RSA-AES256-SHA")
    fx["neg_tls_old.json"] = cap("fixture", old, (403, "Forbidden"))
    cases.append({"file": "neg_tls_old.json", "kind": "negative", "status": "FAIL", "exit": 2,
                  "ids": hard_ids + ["TLS_PROTO_OLD"]})

    fx["neg_validator_key_only.json"] = cap("fixture", TLS13, (200, {"version": 2, "server": {"pubkey_validator": VKEY}}))
    cases.append({"file": "neg_validator_key_only.json", "kind": "negative", "status": "WARN", "exit": 1,
                  "ids": ["CRAWL_OPEN", "CRAWL_VALIDATOR_KEY", "HEALTH_STATUS", "SERVER_HEADER_VERSION",
                          "TLS_INFO", "VL_NOT_SERVED"], "must_not_leak": [VKEY]})

    fx["unhealthy.json"] = cap("fixture", TLS13, (403, "Forbidden"),
                               health=(503, {"info": {"validated_ledger": 45, "peers": 2}}))
    cases.append({"file": "unhealthy.json", "kind": "edge", "status": "PASS", "exit": 0,
                  "ids": hard_ids + ["HEALTH_DETAIL"]})

    un = {"tool": "peerport_audit", "vantage": "fixture", "requests": 4,
          "tls": {"error": "ConnectionRefusedError: refused"},
          "endpoints": {p: {"error": "ConnectionRefusedError: refused"} for p in ("/crawl", "/health", "/vl")}}
    fx["unreachable.json"] = un
    cases.append({"file": "unreachable.json", "kind": "edge", "status": "PASS", "exit": 0,
                  "ids": ["CRAWL_UNREACHABLE", "HEALTH_UNREACHABLE", "TLS_UNREACHABLE", "VL_UNREACHABLE"]})

    for name, c in fx.items():
        with open(os.path.join(D, name), "w") as f:
            json.dump(c, f, indent=1, sort_keys=True)
    with open(os.path.join(D, "expected.json"), "w") as f:
        json.dump({"cases": cases}, f, indent=1)
    print("wrote %d fixtures + expected.json" % len(fx))


if __name__ == "__main__":
    main()
