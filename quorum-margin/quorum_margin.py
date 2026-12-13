#!/usr/bin/env python3
"""quorum_margin.py - how many UNL validators can fail before validation stops?

Read-only, Python 3.8+ standard library, public data only:
  * node public RPC  server_info (validation_quorum), ledger_entry (NegativeUNL)
  * published validator list (who is on the UNL now)
  * Validator History Service (VHS) daily per-validator reports

  collect   download everything once, slowly (--pause), write raw.jsonl.
            Validators and domains appear only as hashed ids.
  report    raw.jsonl -> result.json and report.md (no network)
  selftest  brute-force proof of the bounds plus negative controls (no network)

What the numbers mean
  A daily report says how many validations a validator missed, not which
  ledgers. So "how many were missing at the same time" is NOT measured here.
  It is given as bounds that hold for every possible overlap:
    avg_missing            exact: sum(missed) / ledgers
    peak_missing_min       at least this many were missing together on some ledger
    peak_missing_max       at most this many were missing together on any ledger
    below_quorum_min/max   fewest / most ledgers that can have had fewer
                           than <quorum> validations from the UNL
  A day is OK only if every current UNL member has a complete report and all
  reports cover the same number of ledgers. Any other day is INSUFFICIENT_DATA
  with the reason; it gets no numbers and nothing is filled in.

Limits
  * The current list and current quorum are applied to past days. Members that
    were on the list then but are not now are not counted.
  * VHS reports cover validated ledgers as VHS saw them. A miss can be a VHS
    gap, and a ledger that never validated is not in the totals.
  * Hashed ids are pseudonyms: anyone holding the public keys can match them.
"""
import argparse, base64, hashlib, itertools, json, random, statistics, sys, time
import urllib.request
from datetime import date, timedelta

VERSION = "1.0.0"
B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
NEG_UNL = "2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244"
PUBLIC_HOSTS = {"github.io", "pages.dev", "vercel.app", "netlify.app", "gitlab.io", "web.app"}
ID = lambda s, p="v_": p + hashlib.sha256(s.encode()).hexdigest()[:10]


# ---------------------------------------------------------------- bounds
def peak_min(m, n):
    """Smallest possible peak: spread the misses as evenly as they go."""
    return -(-sum(m) // n)


def peak_max(m):
    """Largest possible peak: everyone who missed anything overlaps once."""
    return sum(1 for x in m if x)


def most_ledgers(m, n, k):
    """Most ledgers on which >= k validators can have been missing together.
    t is possible exactly when sum(min(m_i, t)) >= k*t."""
    if k <= 0:
        return n
    lo, hi = 0, n
    while lo < hi:
        t = (lo + hi + 1) // 2
        if sum(min(x, t) for x in m) >= k * t:
            lo = t
        else:
            hi = t - 1
    return lo


def fewest_ledgers(m, n, k):
    """Fewest ledgers on which >= k validators must have been missing together.
    With t such ledgers the other n-t can hold at most k-1 misses each."""
    if k <= 0:
        return n
    lo, hi = 0, n
    while lo < hi:
        t = (lo + hi) // 2
        if sum(max(0, x - t) for x in m) <= (k - 1) * (n - t):
            hi = t
        else:
            lo = t + 1
    return lo


# ---------------------------------------------------------------- collect
def node_key(hexkey):
    raw = b"\x1c" + bytes.fromhex(hexkey)
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    num, s = int.from_bytes(raw, "big"), ""
    while num:
        num, r = divmod(num, 58)
        s = B58[r] + s
    return s


def collect(a):
    out, sources = [], []

    def get(label, url, body=None):
        time.sleep(a.pause)
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                     headers={"User-Agent": "quorum-margin/" + VERSION})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        sources.append({"rec": "source", "what": label, "bytes": len(raw),
                        "sha256": hashlib.sha256(raw).hexdigest()})
        return json.loads(raw)

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    info = get("rpc server_info", a.rpc, {"method": "server_info"})["result"]["info"]
    neg = get("rpc ledger_entry NegativeUNL", a.rpc, {"method": "ledger_entry", "params": [
        {"index": NEG_UNL, "ledger_index": "validated"}]})["result"]
    vl = get("published validator list", a.vl)
    blob = json.loads(base64.b64decode(vl["blobs_v2"][-1]["blob"] if "blobs_v2" in vl else vl["blob"]))
    members = [node_key(v["validation_public_key"]) for v in blob["validators"]]
    rows = {v.get("master_key"): v for v in get("vhs validators", a.vhs + "/validators")["validators"]}
    entry = neg.get("node", {}).get("DisabledValidators")
    out.append({"rec": "meta", "tool_version": VERSION, "started": started, "rpc": a.rpc,
                "validator_list": a.vl, "vhs": a.vhs, "validation_quorum": info["validation_quorum"],
                "ledger": info["validated_ledger"]["seq"], "list_sequence": blob.get("sequence"),
                "members": len(members),
                "negative_unl": len(entry) if entry else (0 if neg.get("error") == "entryNotFound" or "node" in neg else None)})
    days = {}
    for i, key in enumerate(members):
        row = rows.get(key) or {}
        dom = (row.get("domain") or "").lower().rstrip(".")
        suffix = ".".join(dom.split(".")[-2:])
        out.append({"rec": "validator", "i": i, "id": ID(key), "version": row.get("server_version"),
                    "domain": ID(dom, "d_") if dom else None, "domain_verified": row.get("domain_verified"),
                    "parent": (suffix if suffix in PUBLIC_HOSTS else ID(suffix, "d_")) if dom else None})
        rep = get("vhs reports " + ID(key), "%s/validator/%s/reports" % (a.vhs, key))
        for r in rep["reports"]:
            days.setdefault(r["date"][:10], []).append((i, int(r["missed"]), int(r["total"]), bool(r["incomplete"])))
        print("collected %d/%d" % (i + 1, len(members)), file=sys.stderr)
    for d in sorted(days):
        got = sorted(days[d])
        common = statistics.mode([t for _, _, t, _ in got])
        rec = {"rec": "day", "d": d, "reports": len(got), "total": common,
               "missed": {str(i): m for i, m, _, _ in got if m}}
        for name, val in (("other_total", {str(i): t for i, _, t, _ in got if t != common}),
                          ("incomplete", [i for i, _, _, x in got if x]),
                          ("no_report", sorted(set(range(len(members))) - {g[0] for g in got}))):
            if val:
                rec[name] = val
        out.append(rec)
    with open(a.out, "w") as f:
        for r in out[:1] + sources + out[1:]:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    print("wrote %s: %d members, %d days, %d requests" % (a.out, len(members), len(days), len(sources)))


# ---------------------------------------------------------------- report
def classify(day, n, today):
    why = []
    if day.get("no_report"):
        why.append("no_report:%d" % len(day["no_report"]))
    if day.get("incomplete"):
        why.append("incomplete:%d" % len(day["incomplete"]))
    if day.get("other_total"):
        why.append("unequal_totals:%d" % len(day["other_total"]))
    if day["d"] >= today:
        why.append("day_not_over")
    if not day["total"]:
        why.append("zero_ledgers")
    if day["reports"] + len(day.get("no_report", [])) != n:
        why.append("report_count_mismatch")
    return why


def analyse(recs):
    meta = next(r for r in recs if r["rec"] == "meta")
    vals = [r for r in recs if r["rec"] == "validator"]
    n, q = len(vals), meta["validation_quorum"]
    if n != meta["members"] or not 0 < q <= n:
        raise ValueError("raw data inconsistent: %d validator rows, %d members, quorum %s" % (n, meta["members"], q))
    k = n - q + 1                              # this many missing = below quorum
    ok, bad, prev = [], [], None
    for day in (r for r in recs if r["rec"] == "day"):
        now = date.fromisoformat(day["d"])
        while prev and (now - prev).days > 1:          # days VHS has no row for at all
            prev += timedelta(days=1)
            bad.append([prev.isoformat(), "INSUFFICIENT_DATA", "not_in_vhs"])
        prev = now
        why = classify(day, n, meta["started"][:10])
        if why:
            bad.append([day["d"], "INSUFFICIENT_DATA", ",".join(why)])
            continue
        N, m = day["total"], [day["missed"].get(str(i), 0) for i in range(n)]
        if max(m) > N:
            raise ValueError("%s: missed > total" % day["d"])
        s, top = sum(m), max(range(n), key=lambda i: m[i])
        lo, hi = peak_min(m, N), peak_max(m)
        ok.append({"d": day["d"], "ledgers": N, "missed": s, "avg_missing": round(s / N, 5),
                   "peak_missing_min": lo, "peak_missing_max": hi, "avg_margin": round(n - s / N - q, 5),
                   "margin_best_bound": n - lo - q, "margin_worst_bound": n - hi - q,
                   "below_quorum_min": fewest_ledgers(m, N, k), "below_quorum_max": most_ledgers(m, N, k),
                   "two_down_max": most_ledgers(m, N, 2),
                   "worst_id": vals[top]["id"] if s else None, "worst_missed": m[top],
                   "over_100": [[vals[i]["id"], m[i]] for i in range(n) if m[i] >= 100]})
    what_if = [{"offline": x, "left": n - x, "margin": n - x - q,
                "validates": n - x >= q} for x in range(0, k + 2) if x <= n]

    def conc(field):
        c = {}
        for v in vals:
            c[v[field] or "unknown"] = c.get(v[field] or "unknown", 0) + 1
        return [{"group": g, "validators": x, "margin_if_all_fail": n - x - q}
                for g, x in sorted(c.items(), key=lambda t: (-t[1], t[0]))]
    per = {}
    for day in recs:
        if day["rec"] == "day" and any(o["d"] == day["d"] for o in ok):
            for i, x in day["missed"].items():
                per[int(i)] = per.get(int(i), 0) + x
    return {"tool_version": VERSION, "collected": meta["started"], "ledger": meta["ledger"],
            "list_sequence": meta["list_sequence"], "unl": n, "quorum": q, "negative_unl": meta["negative_unl"],
            "can_fail": n - q, "stops_at": k, "quorum_80pct_for_comparison": -(-8 * n // 10),
            "days_ok": len(ok), "days_insufficient": len(bad), "what_if": what_if,
            "by_version": conc("version"), "by_domain": conc("domain"), "by_parent_domain": conc("parent"),
            "missed_by_validator": sorted(([vals[i]["id"], x] for i, x in per.items()), key=lambda t: -t[1]),
            "days": ok, "insufficient": bad}


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]) + "\n"


def runs(rows):
    """Join neighbouring days that have the same status and reason."""
    out = []
    for d, status, why in rows:
        prev = out[-1] if out else None
        if prev and prev[3:] == [status, why] and (date.fromisoformat(d) - date.fromisoformat(prev[1])).days == 1:
            prev[1], prev[2] = d, prev[2] + 1
        else:
            out.append([d, d, 1, status, why])
    return out


def to_md(r):
    d = r["days"]
    o = ["# Network quorum margin\n",
         "Collected %s at ledger %s. UNL: %d validators (list sequence %s). Live quorum from `server_info`: **%d**."
         " Negative UNL entries: %s.\n" % (r["collected"], r["ledger"], r["unl"], r["list_sequence"], r["quorum"],
                                           "unknown" if r["negative_unl"] is None else r["negative_unl"]),
         "**%d of %d validators can fail and ledgers still validate. The network stops at %d.**\n"
         % (r["can_fail"], r["unl"], r["stops_at"]),
         "For comparison, an 80%% quorum would be %d of %d. The live value is what this report uses.\n"
         % (r["quorum_80pct_for_comparison"], r["unl"])]
    if d:
        w = max(d, key=lambda x: x["avg_missing"])
        o += ["## How close has it come?\n",
              "%d days with complete data (%s to %s); %d other days are INSUFFICIENT_DATA.\n"
              % (len(d), d[0]["d"], d[-1]["d"], r["days_insufficient"]),
              "- Highest daily average missing: %s validators per ledger (%s), average margin %s."
              % (w["avg_missing"], w["d"], w["avg_margin"]),
              "- Ledgers that *must* have been below quorum (lower bound): %d over all days."
              % sum(x["below_quorum_min"] for x in d),
              "- Ledgers that *could* have been below quorum if all misses lined up (upper bound): at most %d on any day, %d over all days."
              % (max(x["below_quorum_max"] for x in d), sum(x["below_quorum_max"] for x in d)),
              "- Daily totals do not show which ledgers were missed, so the min/max columns are bounds, not measurements.\n"]
    o += ["## What if validators go offline?\n",
          table(["Offline", "Still validating", "Margin over quorum", "Ledgers validate?"],
                [[x["offline"], x["left"], x["margin"], "yes" if x["validates"] else "NO"] for x in r["what_if"]]),
          "Assumes the quorum stays at %d. The negative UNL can lower it after long outages; that is not modelled.\n" % r["quorum"],
          "## Concentration\n"]
    for title, key in (("Server version", "by_version"), ("Declared domain", "by_domain"),
                       ("Parent domain (shared web hosting shown by name; says nothing about where the validator runs)",
                        "by_parent_domain")):
        g = r[key]
        many = [x for x in g if x["validators"] > 1]
        o += ["**%s** - %d group(s), %d with more than one validator.\n" % (title, len(g), len(many))]
        if many:
            o += [table(["Group", "Validators", "Margin if all fail"],
                        [[x["group"], x["validators"], x["margin_if_all_fail"]] for x in many])]
    o += ["## Days with complete data\n",
          table(["Day", "Ledgers", "Missed", "Avg missing", "Avg margin", "Peak missing (min-max bound)",
                 "Below quorum (min-max bound)", "2+ down together (max bound)", "Most missed"],
                [[x["d"], x["ledgers"], x["missed"], x["avg_missing"], x["avg_margin"],
                  "%d-%d" % (x["peak_missing_min"], x["peak_missing_max"]),
                  "%d-%d" % (x["below_quorum_min"], x["below_quorum_max"]), x["two_down_max"],
                  "%s: %d" % (x["worst_id"], x["worst_missed"]) if x["worst_id"] else "-"] for x in d]),
          "## INSUFFICIENT_DATA days\n",
          "No margin is given for these days. Neighbouring days with the same reason share a row.\n",
          table(["First day", "Last day", "Days", "Status", "Reason (number of validators)"], runs(r["insufficient"]))]
    return "\n".join(o)


def report(a):
    with open(a.raw) as f:
        res = analyse([json.loads(x) for x in f if x.strip()])
    with open(a.json, "w") as f:
        json.dump(res, f, separators=(",", ":"))
        f.write("\n")
    with open(a.md, "w") as f:
        f.write(to_md(res))
    print("unl=%(unl)d quorum=%(quorum)d can_fail=%(can_fail)d stops_at=%(stops_at)d days_ok=%(days_ok)d "
          "days_insufficient=%(days_insufficient)d" % res)


# ---------------------------------------------------------------- selftest
def brute(m, n, k):
    """Try every placement of the misses: (min peak, max peak, fewest, most ledgers with >= k)."""
    peaks, counts = set(), set()
    for combo in itertools.product(*[list(itertools.combinations(range(n), x)) for x in m]):
        col = [0] * n
        for c in combo:
            for j in c:
                col[j] += 1
        peaks.add(max(col))
        counts.add(sum(1 for c in col if c >= k))
    return min(peaks), max(peaks), min(counts), max(counts)


def selftest(_):
    bad = 0

    def check(name, good):
        nonlocal bad
        bad += not good
        print("%-4s %s" % ("ok" if good else "FAIL", name))

    rnd, cases, wrong = random.Random(7), 0, 0
    naive_wrong = 0
    for _i in range(400):
        n, v = rnd.randint(2, 5), rnd.randint(2, 4)
        m = [rnd.randint(0, n) for _j in range(v)]
        for k in range(1, v + 1):
            want = brute(m, n, k)
            got = (peak_min(m, n), peak_max(m), fewest_ledgers(m, n, k), most_ledgers(m, n, k))
            cases += 1
            wrong += want != got
            naive_wrong += want[3] != min(n, sum(m) // k)      # deliberately wrong formula
    check("bounds equal exhaustive search on %d small cases (%d wrong)" % (cases, wrong), wrong == 0)
    check("negative control: naive bound sum/k is caught (%d of %d wrong)" % (naive_wrong, cases), naive_wrong > 0)

    def raw(**day):
        base = {"rec": "day", "d": "2026-01-01", "reports": 5, "total": 1000, "missed": {"0": 1000, "1": 400, "2": 400}}
        base.update(day)
        return [{"rec": "meta", "started": "2026-01-02T00:00:00Z", "members": 5, "validation_quorum": 4, "ledger": 1,
                 "list_sequence": 1, "negative_unl": 0}] + \
               [{"rec": "validator", "i": i, "id": "v_%d" % i, "version": "1", "domain": "d_%d" % i, "parent": "p"}
                for i in range(5)] + [base]

    r = analyse(raw())
    x = r["days"][0]
    check("known day: avg 1.8 missing, margin -0.8", (x["avg_missing"], x["avg_margin"]) == (1.8, -0.8))
    check("known day: below quorum between 400 and 800 ledgers", (x["below_quorum_min"], x["below_quorum_max"]) == (400, 800))
    check("what-if: 1 can fail, 2 stops the network", [w["validates"] for w in r["what_if"][:3]] == [True, True, False])
    check("no misses: full margin, zero below quorum",
          (lambda z: (z["margin_worst_bound"], z["below_quorum_max"]))(analyse(raw(missed={}))["days"][0]) == (1, 0))
    for name, day in (("missing report", {"reports": 4, "no_report": [3]}), ("incomplete report", {"incomplete": [2]}),
                      ("unequal totals", {"other_total": {"1": 900}}), ("unfinished day", {"d": "2026-01-02"}),
                      ("zero ledgers", {"total": 0, "missed": {}}), ("silently dropped report", {"reports": 4})):
        z = analyse(raw(**day))
        check("negative control: %s -> INSUFFICIENT_DATA, no numbers" % name,
              not z["days"] and z["insufficient"][0][1] == "INSUFFICIENT_DATA")
    for name, recs in (("missed > total", raw(missed={"0": 1001})), ("validator row lost", raw()[:1] + raw()[2:])):
        try:
            analyse(recs)
            check("negative control: %s is rejected" % name, False)
        except ValueError as e:
            check("negative control: %s is rejected (%s)" % (name, e), True)
    gap = raw() + [dict(raw()[-1], d="2026-01-04")]
    gap[0]["started"] = "2026-01-05T00:00:00Z"
    check("negative control: days absent from VHS are listed, not skipped",
          [b[0] for b in analyse(gap)["insufficient"]] == ["2026-01-02", "2026-01-03"])
    check("grouping joins only neighbouring days with the same reason",
          [g[2] for g in runs([["2026-01-01", "X", "a"], ["2026-01-02", "X", "a"], ["2026-01-03", "X", "b"],
                               ["2026-01-05", "X", "b"]])] == [2, 1, 1])
    print("selftest: %s" % ("PASS" if not bad else "%d FAILED" % bad))
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("collect")
    c.add_argument("--rpc", default="https://rpc.testnet.postfiat.org")
    c.add_argument("--vl", default="https://postfiat.org/testnet_vl.json")
    c.add_argument("--vhs", default="https://vhs.testnet.postfiat.org/v1/network")
    c.add_argument("--pause", type=float, default=1.0, help="seconds between requests")
    c.add_argument("--out", default="raw.jsonl")
    c.set_defaults(fn=collect)
    r = s.add_parser("report")
    r.add_argument("raw")
    r.add_argument("--json", default="result.json")
    r.add_argument("--md", default="report.md")
    r.set_defaults(fn=report)
    s.add_parser("selftest").set_defaults(fn=selftest)
    a = p.parse_args()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
