#!/usr/bin/env python3
"""network_load_report.py - read-only network load and fee-escalation sampler
for Post Fiat (XRPL-family) validators.

Python 3 standard library only. Talks to a node's JSON-RPC with public,
read-only methods (server_info, fee, ledger). Never sends transactions,
never calls admin methods, never reads config, keys or env files.

Modes
  sample   : poll the RPC for --duration seconds, record every validated
             ledger in the window plus periodic fee/server_info samples,
             write one compact raw JSON file.
  report   : read a raw JSON file and write a Markdown report with load,
             fee-escalation headroom and suggested alert thresholds.
  self-test: run the analysis on synthetic data (quiet and congested
             networks) to show that every alert rule can and does fire.

Typical use on a validator host (RPC on loopback):
  python3 network_load_report.py sample --rpc-url http://127.0.0.1:5005 \
      --duration 1800 --interval 30 --out raw.json
  python3 network_load_report.py report raw.json --out report.md
"""
import argparse
import hashlib
import json
import os
import statistics
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone

VERSION = "1.0.0"
RIPPLE_EPOCH = 946684800  # 2000-01-01T00:00:00Z

# Default alert thresholds (operators can override on the command line).
DEFAULTS = {
    "fill_warn": 0.80,          # txs in a ledger / expected_ledger_size
    "queue_warn": 1,            # any queued tx sustained over N samples
    "queue_crit_frac": 0.50,    # queue / max_queue_size
    "fee_mult_warn": 2.0,       # open_ledger_level / reference_level
    "close_p95_warn_s": 6.0,    # wall-clock s per ledger, p95 over sample pairs
    "close_max_crit_s": 30.0,   # largest close_time gap (close_time is rounded)
    "load_factor_warn": 2,      # server_info load_factor
    "sustain_samples": 3,       # consecutive samples before a warn fires
}


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rpc(url, method, params=None, timeout=10):
    body = json.dumps({"method": method, "params": [params or {}]}).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    res = data.get("result", {})
    if res.get("status") != "success":
        raise RuntimeError("%s failed: %s" % (method, res.get("error", res)))
    return res


def ledger_row(res):
    """Compact per-ledger record. Keeps full hashes; no accounts."""
    led = res["ledger"]
    txs = led.get("transactions") or []
    types = Counter()
    results = Counter()
    fees = 0
    for tx in txs:
        if isinstance(tx, dict):
            types[tx.get("TransactionType", "?")] += 1
            meta = tx.get("metaData") or tx.get("meta") or {}
            results[meta.get("TransactionResult", "?")] += 1
            try:
                fees += int(tx.get("Fee", "0"))
            except ValueError:
                pass
    return {
        "i": int(led["ledger_index"]),
        "h": led["ledger_hash"],
        "ct": int(led["close_time"]),
        "pct": int(led.get("parent_close_time", 0)),
        "res": int(led.get("close_time_resolution", 0)),
        "n": len(txs),
        "types": dict(types),
        "results": dict(results),
        "fee_drops": fees,
    }


def sample(args):
    url = args.rpc_url
    t_end = time.time() + args.duration
    raw = {
        "tool": "network_load_report.py",
        "version": VERSION,
        "script_sha256": file_sha256(os.path.abspath(__file__)),
        "rpc_url": url,
        "interval_s": args.interval,
        "duration_s": args.duration,
        "started_utc": utc_now(),
        "samples": [],
        "ledgers": [],
        "errors": [],
    }
    last_seen = None
    calls = 0
    while True:
        ts = utc_now()
        s = {"t": ts, "epoch": round(time.time(), 3)}
        try:
            fee = rpc(url, "fee"); calls += 1
            si = rpc(url, "server_info")["info"]; calls += 1
            s.update({
                "cur_size": int(fee["current_ledger_size"]),
                "exp_size": int(fee["expected_ledger_size"]),
                "queue": int(fee["current_queue_size"]),
                "max_queue": int(fee["max_queue_size"]),
                "open_fee_drops": int(fee["drops"]["open_ledger_fee"]),
                "base_fee_drops": int(fee["drops"]["base_fee"]),
                "open_level": int(fee["levels"]["open_ledger_level"]),
                "ref_level": int(fee["levels"]["reference_level"]),
                "load_factor": si.get("load_factor"),
                "state": si.get("server_state"),
                "peers": si.get("peers"),
                "validated": (si.get("validated_ledger") or {}).get("seq"),
            })
            vseq = s["validated"]
            if vseq:
                start = vseq if last_seen is None else last_seen + 1
                # cap catch-up so one slow sample cannot cause a burst
                start = max(start, vseq - args.max_catchup + 1)
                for idx in range(start, vseq + 1):
                    try:
                        lr = rpc(url, "ledger", {"ledger_index": idx,
                                                 "transactions": True,
                                                 "expand": True}); calls += 1
                        raw["ledgers"].append(ledger_row(lr))
                    except Exception as e:  # noqa: BLE001
                        raw["errors"].append({"t": ts, "ledger": idx,
                                              "error": str(e)[:200]})
                last_seen = vseq
        except Exception as e:  # noqa: BLE001
            s["error"] = str(e)[:200]
            raw["errors"].append({"t": ts, "error": str(e)[:200]})
        raw["samples"].append(s)
        if not args.quiet:
            print("%s cur=%s exp=%s q=%s open_fee=%s lf=%s v=%s ledgers=%d"
                  % (ts, s.get("cur_size"), s.get("exp_size"), s.get("queue"),
                     s.get("open_fee_drops"), s.get("load_factor"),
                     s.get("validated"), len(raw["ledgers"])), flush=True)
        if time.time() + args.interval > t_end:
            break
        time.sleep(args.interval)
    raw["ended_utc"] = utc_now()
    raw["rpc_calls"] = calls
    write_json(args.out, raw)
    print("wrote %s (%d samples, %d ledgers, %d errors, %d rpc calls)"
          % (args.out, len(raw["samples"]), len(raw["ledgers"]),
             len(raw["errors"]), calls))


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def pct(vals, p):
    if not vals:
        return None
    v = sorted(vals)
    k = (len(v) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def longest_run(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def analyse(raw, th):
    S = [s for s in raw["samples"] if "error" not in s]
    L = sorted({l["i"]: l for l in raw["ledgers"]}.values(), key=lambda x: x["i"])
    out = {"samples_ok": len(S), "samples_err": len(raw["samples"]) - len(S),
           "ledgers": len(L)}
    gaps = []
    for a, b in zip(L, L[1:]):
        if b["i"] == a["i"] + 1:
            gaps.append(b["ct"] - a["ct"])
    out["missing_ledgers"] = (L[-1]["i"] - L[0]["i"] + 1 - len(L)) if L else 0
    out["first_ledger"] = L[0]["i"] if L else None
    out["last_ledger"] = L[-1]["i"] if L else None
    # close_time is rounded to close_time_resolution (often 10 s), so single
    # gaps are coarse. Use them only for stall detection; measure the ledger
    # rate from wall-clock time between samples instead.
    rate = []
    for a, b in zip(S, S[1:]):
        if a.get("validated") and b.get("validated") and b["validated"] > a["validated"] \
                and "epoch" in a and "epoch" in b:
            rate.append((b["epoch"] - a["epoch"]) / (b["validated"] - a["validated"]))
    span_ct = (L[-1]["ct"] - L[0]["ct"]) if len(L) > 1 else 0
    out["close_interval_s"] = {
        "n_pairs": len(rate),
        "mean_wall": round(statistics.mean(rate), 3) if rate else None,
        "p50": round(pct(rate, 50), 3) if rate else None,
        "p95": round(pct(rate, 95), 3) if rate else None,
        "mean_close_time": round(span_ct / (len(L) - 1), 3) if len(L) > 1 else None,
        "max_close_time_gap": max(gaps) if gaps else None,
        "close_time_resolution": sorted({l["res"] for l in L})}
    ntx = [l["n"] for l in L]
    out["tx_per_ledger"] = {
        "total": sum(ntx), "mean": round(statistics.mean(ntx), 3) if ntx else None,
        "p95": pct(ntx, 95), "max": max(ntx) if ntx else None,
        "empty_ledgers": sum(1 for n in ntx if n == 0)}
    span_s = (L[-1]["ct"] - L[0]["ct"]) if len(L) > 1 else 0
    out["tps"] = round(sum(ntx[1:]) / span_s, 4) if span_s else None
    types, results = Counter(), Counter()
    fee_total = 0
    for l in L:
        types.update(l["types"]); results.update(l["results"])
        fee_total += l["fee_drops"]
    out["tx_types"] = dict(types.most_common())
    out["tx_results"] = dict(results.most_common())
    out["fees_burned_drops"] = fee_total
    exp = [s["exp_size"] for s in S]
    out["expected_ledger_size"] = {"min": min(exp) if exp else None,
                                   "max": max(exp) if exp else None}
    exp_min = min(exp) if exp else None
    fills = [l["n"] / exp_min for l in L] if exp_min else []
    out["max_fill"] = round(max(fills), 4) if fills else None
    out["headroom_tx_per_ledger"] = (exp_min - max(ntx)) if (exp_min and ntx) else None
    q = [s["queue"] for s in S]
    mult = [s["open_level"] / s["ref_level"] for s in S if s["ref_level"]]
    lf = [s["load_factor"] for s in S if isinstance(s.get("load_factor"), (int, float))]
    out["queue"] = {"max": max(q) if q else None,
                    "max_queue_size": S[0]["max_queue"] if S else None}
    out["open_fee_multiplier"] = {"max": max(mult) if mult else None,
                                  "samples_above_1": sum(1 for m in mult if m > 1)}
    out["open_fee_drops_max"] = max(s["open_fee_drops"] for s in S) if S else None
    out["base_fee_drops"] = S[0]["base_fee_drops"] if S else None
    out["load_factor_max"] = max(lf) if lf else None
    out["states"] = dict(Counter(s.get("state") for s in S))
    # alert evaluation
    n = th["sustain_samples"]
    alerts = []
    def add(name, sev, fired, detail):
        alerts.append({"rule": name, "severity": sev, "fired": bool(fired),
                       "detail": detail})
    fill_run = longest_run([l["n"] / exp_min >= th["fill_warn"] for l in L]) if exp_min else 0
    add("LedgerFillHigh", "warn", fill_run >= n,
        "ledgers >= %.0f%% of expected_ledger_size: longest run %d (fires at %d)"
        % (th["fill_warn"] * 100, fill_run, n))
    qrun = longest_run([s["queue"] >= th["queue_warn"] for s in S])
    add("TxQueueSustained", "warn", qrun >= n,
        "samples with queue >= %d: longest run %d (fires at %d)" % (th["queue_warn"], qrun, n))
    qcrit = any(s["max_queue"] and s["queue"] / s["max_queue"] >= th["queue_crit_frac"] for s in S)
    add("TxQueueNearFull", "crit", qcrit,
        "any sample with queue >= %.0f%% of max_queue_size" % (th["queue_crit_frac"] * 100))
    frun = longest_run([m >= th["fee_mult_warn"] for m in mult])
    add("OpenLedgerFeeEscalated", "warn", frun >= n,
        "open_ledger_level/reference_level >= %.1f: longest run %d (fires at %d)"
        % (th["fee_mult_warn"], frun, n))
    p95 = out["close_interval_s"]["p95"]
    add("LedgerCloseSlow", "warn", p95 is not None and p95 > th["close_p95_warn_s"],
        "p95 wall-clock s/ledger over sample pairs %s (fires above %.1f s)" % (p95, th["close_p95_warn_s"]))
    mx = out["close_interval_s"]["max_close_time_gap"]
    add("LedgerCloseStalled", "crit", mx is not None and mx > th["close_max_crit_s"],
        "max close_time gap %s s (fires above %.1f s)" % (mx, th["close_max_crit_s"]))
    lrun = longest_run([x >= th["load_factor_warn"] for x in lf])
    add("LocalLoadFactorHigh", "warn", lrun >= n,
        "load_factor >= %s: longest run %d (fires at %d)" % (th["load_factor_warn"], lrun, n))
    add("LedgerGap", "crit", out["missing_ledgers"] > 0,
        "%d ledger(s) missing from the sampled range" % out["missing_ledgers"])
    out["alerts"] = alerts
    return out


def fmt_report(raw, a, th, raw_path):
    sha = file_sha256(raw_path)
    lines = []
    w = lines.append
    w("# Network load and fee-escalation report")
    w("")
    w("Generated by `network_load_report.py` v%s from `%s` (sha256 `%s`)."
      % (raw["version"], os.path.basename(raw_path), sha))
    w("Window: %s to %s, %d samples every %d s, %d validated ledgers (%s..%s), %d RPC calls."
      % (raw["started_utc"], raw.get("ended_utc"), len(raw["samples"]),
         raw["interval_s"], a["ledgers"], a["first_ledger"], a["last_ledger"],
         raw.get("rpc_calls", 0)))
    w("")
    w("## Load")
    c, t = a["close_interval_s"], a["tx_per_ledger"]
    w("| Metric | Value |")
    w("| --- | --- |")
    w("| Seconds per ledger, wall clock: mean / p50 / p95 (%s sample pairs) | %s / %s / %s |"
      % (c["n_pairs"], c["mean_wall"], c["p50"], c["p95"]))
    w("| Seconds per ledger from close_time span / largest close_time gap | %s / %s |"
      % (c["mean_close_time"], c["max_close_time_gap"]))
    w("| close_time_resolution seen (s) | %s |" % c["close_time_resolution"])
    w("| Transactions in window | %s |" % t["total"])
    w("| Tx per ledger mean / p95 / max | %s / %s / %s |" % (t["mean"], t["p95"], t["max"]))
    w("| Empty ledgers | %s of %s |" % (t["empty_ledgers"], a["ledgers"]))
    w("| Throughput (tx/s) | %s |" % a["tps"])
    w("| Fees burned in window (drops) | %s |" % a["fees_burned_drops"])
    w("| Missing ledgers in range | %s |" % a["missing_ledgers"])
    w("| Server states seen | %s |" % a["states"])
    w("")
    w("Transaction types: %s" % (a["tx_types"] or "none"))
    w("")
    w("Transaction results: %s" % (a["tx_results"] or "none"))
    w("")
    w("## Fee-escalation headroom")
    e = a["expected_ledger_size"]
    w("| Metric | Value |")
    w("| --- | --- |")
    w("| expected_ledger_size (min..max) | %s..%s |" % (e["min"], e["max"]))
    w("| Busiest ledger / fill of expected size | %s tx / %s |" % (t["max"], a["max_fill"]))
    w("| Headroom before open-ledger fee escalates | %s tx per ledger |" % a["headroom_tx_per_ledger"])
    w("| Queue max / max_queue_size | %s / %s |" % (a["queue"]["max"], a["queue"]["max_queue_size"]))
    w("| Open-ledger fee multiplier max (samples > 1x) | %s (%s) |"
      % (a["open_fee_multiplier"]["max"], a["open_fee_multiplier"]["samples_above_1"]))
    w("| Open-ledger fee max / base fee (drops) | %s / %s |" % (a["open_fee_drops_max"], a["base_fee_drops"]))
    w("| load_factor max | %s |" % a["load_factor_max"])
    w("")
    w("Escalation starts once a ledger holds more than `expected_ledger_size` "
      "transactions; until then the open-ledger fee stays at the base fee. "
      "Headroom is `expected_ledger_size` minus the busiest sampled ledger.")
    w("")
    w("## Alert rules evaluated on this window")
    w("| Rule | Severity | Fired | Detail |")
    w("| --- | --- | --- | --- |")
    for r in a["alerts"]:
        w("| %s | %s | %s | %s |" % (r["rule"], r["severity"],
                                     "YES" if r["fired"] else "no", r["detail"]))
    w("")
    w("Thresholds used: `%s`" % json.dumps(th, sort_keys=True))
    w("")
    w("## Errors")
    w("%d sample/ledger errors recorded." % len(raw["errors"]))
    for er in raw["errors"][:20]:
        w("- %s" % json.dumps(er, sort_keys=True))
    return "\n".join(lines) + "\n"


def report(args, th):
    with open(args.raw) as f:
        raw = json.load(f)
    a = analyse(raw, th)
    md = fmt_report(raw, a, th, args.raw)
    if args.out:
        with open(args.out, "w") as f:
            f.write(md)
        print("wrote %s" % args.out)
    else:
        sys.stdout.write(md)
    if args.json:
        print(json.dumps(a, sort_keys=True))


def synth(n_ledgers, tx_fn, queue_fn, level_fn, gap_fn, lf_fn):
    raw = {"version": VERSION, "started_utc": "synthetic", "ended_utc": "synthetic",
           "interval_s": 30, "samples": [], "ledgers": [], "errors": []}
    ct = 850000000
    for i in range(n_ledgers):
        ct += gap_fn(i)
        n = tx_fn(i)
        raw["ledgers"].append({"i": 1000 + i, "h": "%064X" % i, "ct": ct, "pct": ct - 3,
                               "res": 10, "n": n, "types": {"Payment": n} if n else {},
                               "results": {"tesSUCCESS": n} if n else {}, "fee_drops": 10 * n})
    epoch = 0.0
    for k in range(n_ledgers // 10):
        epoch += sum(gap_fn(i) for i in range(k * 10, k * 10 + 10))
        raw["samples"].append({"t": "s%d" % k, "epoch": epoch, "cur_size": 0, "exp_size": 32,
                               "queue": queue_fn(k), "max_queue": 2000,
                               "open_fee_drops": 10, "base_fee_drops": 10,
                               "open_level": level_fn(k), "ref_level": 256,
                               "load_factor": lf_fn(k), "state": "proposing",
                               "peers": 21, "validated": 1000 + k * 10})
    return raw


def self_test(th):
    ok = True
    def check(name, cond):
        nonlocal ok
        print("[%s] %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond
    quiet = analyse(synth(100, lambda i: 0, lambda k: 0, lambda k: 256,
                          lambda i: 3, lambda k: 1), th)
    check("quiet network: no rule fires", not any(r["fired"] for r in quiet["alerts"]))
    check("quiet network: headroom = 32", quiet["headroom_tx_per_ledger"] == 32)
    check("quiet network: 3.0 s per ledger (wall clock p95)", quiet["close_interval_s"]["p95"] == 3.0)
    busy = analyse(synth(100, lambda i: 30, lambda k: 1200, lambda k: 256 * 5,
                         lambda i: 40 if i == 50 else 7, lambda k: 4), th)
    fired = {r["rule"] for r in busy["alerts"] if r["fired"]}
    for rule in ["LedgerFillHigh", "TxQueueSustained", "TxQueueNearFull",
                 "OpenLedgerFeeEscalated", "LedgerCloseSlow", "LedgerCloseStalled",
                 "LocalLoadFactorHigh"]:
        check("congested network: %s fires" % rule, rule in fired)
    gap = synth(30, lambda i: 1, lambda k: 0, lambda k: 256, lambda i: 3, lambda k: 1)
    del gap["ledgers"][10]
    g = analyse(gap, th)
    check("missing ledger detected: LedgerGap fires",
          any(r["rule"] == "LedgerGap" and r["fired"] for r in g["alerts"]))
    blip = analyse(synth(100, lambda i: 0, lambda k: 1 if k == 4 else 0,
                         lambda k: 256, lambda i: 3, lambda k: 1), th)
    check("single queued-tx blip below sustain count: no warn",
          not any(r["fired"] for r in blip["alerts"]))
    print("SELF-TEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--rpc-url", default="http://127.0.0.1:5005")
    s.add_argument("--duration", type=int, default=1800)
    s.add_argument("--interval", type=int, default=30)
    s.add_argument("--max-catchup", type=int, default=40,
                   help="max ledgers fetched per sample (bounds RPC bursts)")
    s.add_argument("--out", default="raw.json")
    s.add_argument("--quiet", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("raw")
    r.add_argument("--out")
    r.add_argument("--json", action="store_true", help="also print analysis JSON")
    sub.add_parser("self-test")
    for sp in (r, sub.choices["self-test"]):
        for k, v in DEFAULTS.items():
            sp.add_argument("--" + k.replace("_", "-"), type=type(v), default=v)
    args = p.parse_args()
    if args.cmd == "sample":
        return sample(args)
    th = {k: getattr(args, k) for k in DEFAULTS}
    if args.cmd == "report":
        return report(args, th)
    return self_test(th)


if __name__ == "__main__":
    sys.exit(main())
