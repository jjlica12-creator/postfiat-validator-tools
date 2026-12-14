#!/usr/bin/env python3
"""Read-only amendment readiness and voting audit for Post Fiat (postfiatd) validators.

Inputs are saved RPC responses (files) or RPC URLs. The tool only *reads*:
it sends `feature` (no vetoed/enable parameters), `ledger_entry` (Amendments
singleton) and `server_info`. It never changes votes, config or the node.

Sources (each optional, but local feature + local ledger_entry are required):
  --local-feature F | --local-url URL     node's `feature` (admin view gives votes)
  --local-ledger F                        node's `ledger_entry` Amendments object
  --local-server-info F                   node's `server_info` (amendment_blocked)
  --public-feature F | --public-url URL   second node for the cross-check
  --public-ledger F
A URL fetches all three methods from that endpoint. Files win over URLs.

Exit: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN (a required source could not be read).
Python 3 standard library only.
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.request

TOOL_VERSION = "amendment-audit/1.0.0"
AMENDMENTS_INDEX = "7DB0788C020F02780A673DC74757F23823FA3014C1866E72CC4CD8B226CD6EF4"
RIPPLE_EPOCH = 946684800  # 2000-01-01T00:00:00Z
KEY_RE = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,60}\b")


def short_key(k):
    return f"{k[:6]}…{k[-4:]}" if isinstance(k, str) and len(k) > 12 else k


def redact(obj):
    """Shorten any node/validator public key string anywhere in the output."""
    if isinstance(obj, dict):
        return {k: redact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return KEY_RE.sub(lambda m: short_key(m.group(0)), obj)
    return obj


def iso(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rpc(url, method, params=None, timeout=15):
    body = {"method": method}
    if params is not None:
        body["params"] = [params]
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def load(path=None, url=None, method=None, params=None):
    """Return (result_dict, error_string). Never raises."""
    try:
        if path:
            with open(path, encoding="utf-8") as f:
                txt = f.read()
            if not txt.strip():
                return None, f"{path}: empty file"
            doc = json.loads(txt)
        elif url:
            doc = rpc(url, method, params)
        else:
            return None, "not provided"
    except Exception as e:  # file missing, bad JSON, HTTP/timeout
        return None, f"{type(e).__name__}: {e}"
    res = doc.get("result", doc) if isinstance(doc, dict) else None
    if not isinstance(res, dict):
        return None, "no result object"
    if res.get("status") == "error" or "error" in res:
        return None, f"rpc error: {res.get('error')} {res.get('error_message', '')}".strip()
    return res, None


def parse_feature(res):
    feats = res.get("features", res)
    out = {}
    for h, v in feats.items():
        if isinstance(v, dict) and "enabled" in v:
            out[h.upper()] = v
    return out


def parse_ledger(res):
    node = res.get("node", {})
    amends = [a.upper() for a in node.get("Amendments", [])]
    majs = []
    for m in node.get("Majorities", []) or []:
        mm = m.get("Majority", m)
        majs.append({"amendment": str(mm.get("Amendment", "")).upper(),
                     "close_time": mm.get("CloseTime")})
    return {"ledger_index": res.get("ledger_index"), "ledger_hash": res.get("ledger_hash"),
            "amendments": amends, "majorities": majs}


def vote_of(v):
    if "vetoed" not in v:
        return "unknown"
    if v["vetoed"] == "Obsolete":
        return "obsolete"
    return "no (vetoed)" if v["vetoed"] is True else "yes"


def audit(a):
    checks, sources = [], {}

    def add(cid, status, detail, **data):
        checks.append({"id": cid, "status": status, "detail": detail, **data})

    lf, lf_err = load(a.local_feature, a.local_url, "feature")
    ll, ll_err = load(a.local_ledger, a.local_url, "ledger_entry",
                      {"index": AMENDMENTS_INDEX, "ledger_index": "validated"})
    si, si_err = load(a.local_server_info, a.local_url, "server_info")
    pf = pl = None
    pf_err = pl_err = "not provided"
    if a.public_feature or a.public_url:
        pf, pf_err = load(a.public_feature, a.public_url, "feature")
    if a.public_ledger or a.public_url:
        pl, pl_err = load(a.public_ledger, a.public_url, "ledger_entry",
                          {"index": AMENDMENTS_INDEX, "ledger_index": "validated"})
    for name, ok, err in (("local_feature", lf, lf_err), ("local_ledger", ll, ll_err),
                          ("local_server_info", si, si_err), ("public_feature", pf, pf_err),
                          ("public_ledger", pl, pl_err)):
        sources[name] = "ok" if ok is not None else f"unavailable ({err})"

    if lf is None or ll is None:
        add("fetch", "UNKNOWN", "required source unreadable: " +
            "; ".join(f"{n}={sources[n]}" for n in ("local_feature", "local_ledger")
                      if sources[n] != "ok"))
        return finish(checks, sources, {}, a)

    feat = parse_feature(lf)
    led = parse_ledger(ll)
    enabled_f = {h for h, v in feat.items() if v.get("enabled")}
    ledger_set = set(led["amendments"])
    not_enabled = {h: v for h, v in feat.items() if not v.get("enabled")}
    # vote fields only exist on not-enabled amendments, and only on an admin connection
    admin_view = all("vetoed" in v for v in not_enabled.values()) if not_enabled else None
    name = lambda h: feat.get(h, {}).get("name", "UNKNOWN_TO_NODE")

    summary = {
        "known_total": len(feat),
        "enabled_per_feature": len(enabled_f),
        "not_enabled_per_feature": len(not_enabled),
        "ledger_amendments_count": len(ledger_set),
        "ledger_index": led["ledger_index"],
        "majorities_count": len(led["majorities"]),
        "view": {True: "admin", False: "non-admin (no vote fields)", None: "n/a (all enabled)"}[admin_view],
    }

    # 1. enabled sets agree (feature view vs the ledger object itself)
    only_l, only_f = sorted(ledger_set - enabled_f), sorted(enabled_f - ledger_set)
    add("enabled_set_consistency", "PASS" if not only_l and not only_f else "WARN",
        f"feature enabled={len(enabled_f)}, ledger Amendments={len(ledger_set)}",
        ledger_only=only_l, feature_only=only_f)

    # 2. enabled but unsupported -> amendment-blocked risk
    unsup = sorted({h for h in enabled_f if not feat[h].get("supported", False)} |
                   {h for h in ledger_set if h not in feat})
    add("enabled_unsupported", "FAIL" if unsup else "PASS",
        f"{len(unsup)} enabled amendment(s) this build does not support",
        items=[{"hash": h, "name": name(h)} for h in unsup])

    # 3. amendment_blocked flag (postfiatd/rippled only include it when true)
    if si is None:
        add("amendment_blocked", "WARN", f"server_info unavailable ({si_err})")
        summary["amendment_blocked"] = None
    else:
        info = si.get("info", si)
        blocked = info.get("amendment_blocked") is True
        summary["amendment_blocked"] = blocked
        summary["build_version"] = info.get("build_version")
        if info.get("pubkey_validator"):
            summary["validator_key"] = short_key(info["pubkey_validator"])
        add("amendment_blocked", "FAIL" if blocked else "PASS",
            "server_info.amendment_blocked=" + ("true" if blocked else
                                                "absent (false)" if "amendment_blocked" not in info else
                                                json.dumps(info["amendment_blocked"])))

    # 4. majorities in progress
    window = a.majority_hours * 3600
    majs, worst = [], "PASS"
    for m in led["majorities"]:
        ct = m["close_time"]
        sup = feat.get(m["amendment"], {}).get("supported", False)
        row = {"hash": m["amendment"], "name": name(m["amendment"]), "supported": sup,
               "node_vote": vote_of(feat.get(m["amendment"], {})),
               "majority_since": iso(ct + RIPPLE_EPOCH) if isinstance(ct, int) else None,
               "expected_activation": iso(ct + RIPPLE_EPOCH + window) if isinstance(ct, int) else None}
        majs.append(row)
        worst = "FAIL" if not sup else ("WARN" if worst == "PASS" else worst)
    add("majorities", worst, f"{len(majs)} amendment(s) hold a majority "
        f"(activation estimate assumes a {a.majority_hours} h majority window)", items=majs)

    # 5. supported but not enabled, with this node's vote
    sne = sorted(((h, v) for h, v in not_enabled.items() if v.get("supported")),
                 key=lambda x: x[1].get("name", ""))
    votes = {}
    rows = []
    for h, v in sne:
        vt = vote_of(v)
        votes[vt] = votes.get(vt, 0) + 1
        rows.append({"hash": h, "name": v.get("name"), "node_vote": vt,
                     "count": v.get("count"), "threshold": v.get("threshold"),
                     "validations": v.get("validations")})
    summary["supported_not_enabled"] = len(rows)
    summary["node_votes"] = votes
    add("supported_not_enabled", "PASS", f"{len(rows)} supported amendment(s) not enabled",
        items=rows)
    yes = [r["name"] for r in rows if r["node_vote"] == "yes"]
    add("vote_settings", "WARN" if admin_view is False else "PASS",
        ("admin view: votes yes on %d, vetoed %d, obsolete %d" %
         (votes.get("yes", 0), votes.get("no (vetoed)", 0), votes.get("obsolete", 0)))
        if admin_view else ("no amendment left to vote on" if admin_view is None else
                            "vote fields missing: the local endpoint is not an admin connection"),
        voting_yes=yes)

    # 6. cross-check against a second node
    if pf is None and pl is None:
        add("public_crosscheck", "WARN" if (a.public_url or a.public_feature or a.public_ledger)
            else "SKIP", f"public feature={sources['public_feature']}; ledger={sources['public_ledger']}")
    else:
        diffs = {}
        if pf is not None:
            pfe = {h for h, v in parse_feature(pf).items() if v.get("enabled")}
            diffs["feature_enabled_only_local"] = sorted(enabled_f - pfe)
            diffs["feature_enabled_only_public"] = sorted(pfe - enabled_f)
            summary["public_enabled_per_feature"] = len(pfe)
        if pl is not None:
            plp = parse_ledger(pl)
            diffs["ledger_only_local"] = sorted(ledger_set - set(plp["amendments"]))
            diffs["ledger_only_public"] = sorted(set(plp["amendments"]) - ledger_set)
            diffs["majorities_local"] = len(led["majorities"])
            diffs["majorities_public"] = len(plp["majorities"])
            summary["public_ledger_amendments_count"] = len(plp["amendments"])
            summary["public_ledger_index"] = plp["ledger_index"]
        bad = any(v for v in diffs.values() if isinstance(v, list)) or \
            ("majorities_public" in diffs and diffs["majorities_local"] != diffs["majorities_public"])
        missing = pf is None or pl is None
        add("public_crosscheck", "WARN" if bad or missing else "PASS",
            "local and public views " + ("differ" if bad else "agree") +
            (" (one public source unavailable)" if missing else ""), **diffs)
    return finish(checks, sources, summary, a)


def finish(checks, sources, summary, a):
    order = ["PASS", "SKIP", "WARN", "FAIL", "UNKNOWN"]
    overall = max((c["status"] for c in checks), key=order.index, default="UNKNOWN")
    rc = {"PASS": 0, "SKIP": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}[overall]
    rep = {"tool_version": TOOL_VERSION,
           "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "overall": overall, "exit_code": rc, "sources": sources,
           "summary": summary, "checks": checks}
    return redact(rep), rc


def text(rep):
    out = [f"{rep['tool_version']}  overall={rep['overall']}  at {rep['generated_at']}"]
    for k, v in rep["summary"].items():
        out.append(f"  {k:32} {v}")
    for c in rep["checks"]:
        out.append(f"[{c['status']:7}] {c['id']:26} {c['detail']}")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for n in ("local-feature", "local-ledger", "local-server-info", "local-url",
              "public-feature", "public-ledger", "public-url"):
        p.add_argument("--" + n)
    p.add_argument("--majority-hours", type=float, default=336.0,
                   help="majority period used for the activation estimate (default 336 h = 2 weeks)")
    p.add_argument("--format", choices=("json", "text"), default="json")
    a = p.parse_args(argv)
    rep, rc = audit(a)
    print(text(rep) if a.format == "text" else json.dumps(rep, indent=1, sort_keys=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
