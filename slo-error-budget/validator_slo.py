#!/usr/bin/env python3
"""validator_slo.py - read-only availability SLI and error-budget reporter for a
Post Fiat (XRPL-family) validator. Python 3 standard library only.

Subcommands
  collect   capture server_info + public VHS agreement data, then sample ledger
            freshness every --interval seconds for --minutes; writes raw.json
  report    compute SLIs, 30-day error budget and 1h/6h/24h burn rates from raw.json;
            writes report.json + report.md. Windows the data cannot cover are
            labelled INSUFFICIENT_DATA, never extrapolated.
  selftest  run the math on synthetic fixtures (no network)

Read-only: only HTTP reads (RPC server_info, VHS GETs). Nothing is written inside the
container; with --docker the admin RPC is reached via `docker exec <name> curl` (stdout
piped back to the host). Public keys are shortened (first 6 + last 4), host ids, ports,
domains and validator_list details are dropped before anything is written.

Exit codes: 0 ok, 1 budget/burn alert, 2 data error.
"""
import argparse, datetime as dt, json, os, re, subprocess, sys, time, urllib.request

VERSION = "1.0.2"
KEY_RE = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,60}\b")
DROP = {"hostid", "ports", "domain", "validator_list", "git", "ip", "signing_key"}
# Google SRE multi-window burn-rate levels (for a 30-day budget)
LEVELS = [("1h", 14.4, "PAGE"), ("6h", 6.0, "PAGE"), ("24h", 3.0, "TICKET")]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def short(k):
    return k[:6] + "…" + k[-4:]


def redact(o):
    if isinstance(o, dict):
        return {k: redact(v) for k, v in o.items() if k not in DROP}
    if isinstance(o, list):
        return [redact(v) for v in o]
    if isinstance(o, str):
        return KEY_RE.sub(lambda m: short(m.group(0)), o)
    return o


def http_json(url, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def rpc(args, method):
    body = {"method": method, "params": [{}]}
    if args.docker:  # admin port inside the container; output only on stdout
        out = subprocess.run(["docker", "exec", args.docker, "curl", "-s", "--max-time", "10",
                              args.rpc, "-d", json.dumps(body)],
                             capture_output=True, text=True, timeout=20, check=True).stdout
        return json.loads(out)["result"]
    return http_json(args.rpc, body)["result"]


def try_(f):
    try:
        return f()
    except Exception as e:  # recorded, never hidden
        return {"error": f"{type(e).__name__}: {e}"[:200]}


# ---------------------------------------------------------------- collect
def collect(args):
    key = args.key or os.environ.get("PF_VALIDATOR_KEY", "")
    if not key:
        sys.exit("need --key or PF_VALIDATOR_KEY (validator master public key)")
    vhs_v = f"{args.vhs}/v1/network/validator/{key}"
    raw = {"schema": "pf-validator-slo.raw.v1", "tool_version": VERSION,
           "config": {"rpc": args.rpc if not args.docker else f"docker exec <{args.docker}> curl {args.rpc}",
                      "public_rpc": args.public_rpc, "vhs": args.vhs, "key": short(key),
                      "minutes": args.minutes, "interval_s": args.interval},
           "start": {}, "samples": [], "end": {}}

    def snap(full):
        s = {"t": now(), "server_info": try_(lambda: rpc(args, "server_info")["info"]),
             "vhs_validator": try_(lambda: http_json(vhs_v))}
        if full:
            r = try_(lambda: http_json(vhs_v + "/reports"))
            if "reports" in r:
                for x in r["reports"]:
                    x.pop("validation_public_key", None)
            s["vhs_reports"] = r
        return s

    raw["start"] = snap(True)
    deadline = time.monotonic() + args.minutes * 60
    while True:
        t0 = time.monotonic()
        smp = {"t": now()}
        li = try_(lambda: rpc(args, "server_info")["info"])
        smp["local"] = li if "error" in li else {
            "state": li.get("server_state"), "seq": li.get("validated_ledger", {}).get("seq"),
            "age": li.get("validated_ledger", {}).get("age"),
            "state_duration_us": li.get("server_state_duration_us"), "peers": li.get("peers")}
        if args.public_rpc:
            pi = try_(lambda: http_json(args.public_rpc, {"method": "server_info", "params": [{}]})["result"]["info"])
            smp["public"] = pi if "error" in pi else {"seq": pi.get("validated_ledger", {}).get("seq")}
        raw["samples"].append(smp)
        if time.monotonic() + args.interval > deadline:
            break
        time.sleep(max(0, args.interval - (time.monotonic() - t0)))
    raw["end"] = snap(False)
    raw = redact(raw)
    os.makedirs(args.out, exist_ok=True)
    p = os.path.join(args.out, "raw.json")
    with open(p, "w") as f:
        json.dump(raw, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"wrote {p}: {len(raw['samples'])} samples {raw['start']['t']} .. {raw['end']['t']}")


# ---------------------------------------------------------------- report
def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def budget_row(name, agg, slo, source):
    if not isinstance(agg, dict) or "total" not in agg:
        return {"window": name, "status": "INSUFFICIENT_DATA", "source": source,
                "why": "no aggregate for this window in the source"}
    miss, tot = int(agg["missed"]), int(agg["total"])
    if tot == 0:
        return {"window": name, "status": "INSUFFICIENT_DATA", "source": source, "why": "total=0"}
    frac = miss / tot
    return {"window": name, "status": "INCOMPLETE_WINDOW" if agg.get("incomplete") else "OK",
            "source": source, "missed": miss, "total": tot, "sli": round(1 - frac, 6),
            "burn_rate": round(frac / (1 - slo), 3)}


def report(args):
    raw = json.load(open(args.raw))
    slo = args.slo
    err = []
    end_v = raw["end"].get("vhs_validator", {})
    start_v = raw["start"].get("vhs_validator", {})
    if "error" in end_v:
        err.append("end VHS snapshot: " + end_v["error"])
        end_v = start_v
    rows = {"1h": budget_row("1h", end_v.get("agreement_1h"), slo, "VHS agreement_1h (rolling)"),
            "6h": {"window": "6h", "status": "INSUFFICIENT_DATA",
                   "source": "none", "why": "VHS publishes 1h, 24h, 30d and UTC-day aggregates only; "
                   "a 6h figure would need extrapolation, which this tool refuses"},
            "24h": budget_row("24h", end_v.get("agreement_24h"), slo, "VHS agreement_24h (rolling)"),
            "30d": budget_row("30d", end_v.get("agreement_30day"), slo, "VHS agreement_30day (rolling)")}
    b30 = rows["30d"]
    budget = None
    if b30["status"] != "INSUFFICIENT_DATA":
        allowed = b30["total"] * (1 - slo)
        budget = {"slo": slo, "window_days": 30, "allowed_missed": round(allowed, 1),
                  "missed": b30["missed"], "used_pct": round(100 * b30["missed"] / allowed, 1),
                  "remaining_missed": round(allowed - b30["missed"], 1),
                  "exhausted": b30["missed"] > allowed}

    # independent-ish reconstruction from UTC-day reports (last 30 complete days)
    daily = None
    reps = raw["start"].get("vhs_reports", {}).get("reports", [])
    if reps:
        endday = ts(raw["start"]["t"]).replace(hour=0, minute=0, second=0, microsecond=0)
        win = sorted((r for r in reps if endday - dt.timedelta(days=30) <= ts(r["date"]) < endday
               and r.get("score") not in (None, "")), key=lambda r: r["date"])
        m = sum(int(r["missed"]) for r in win); t = sum(int(r["total"]) for r in win)
        daily = {"days": len(win), "first": win[0]["date"][:10] if win else None,
                 "last": win[-1]["date"][:10] if win else None, "missed": m, "total": t,
                 "sli": round(1 - m / t, 6) if t else None,
                 "incomplete_days": sum(1 for r in win if r.get("incomplete")),
                 "missed_days": [{"date": r["date"][:10], "missed": int(r["missed"]),
                                  "leaves_window": (ts(r["date"]) + dt.timedelta(days=30)).date().isoformat()}
                                 for r in win if int(r["missed"]) > 0],
                 "note": "UTC-day buckets; differs from the rolling 30d by the partial days at each end"}

    # state accounting delta over the sampling window
    state = {"status": "INSUFFICIENT_DATA"}
    si0, si1 = raw["start"].get("server_info", {}), raw["end"].get("server_info", {})
    if "state_accounting" in si0 and "state_accounting" in si1:
        def tot_us(si):
            return {k: int(v["duration_us"]) for k, v in si["state_accounting"].items()}
        a, b = tot_us(si0), tot_us(si1)
        # server_info already adds the running time of the current mode to its bucket
        # (full == server_state_duration_us while proposing), so no correction is needed
        d ={k: b.get(k, 0) - a.get(k, 0) for k in set(a) | set(b)}
        span = sum(d.values())
        life = sum(b.values())
        state = {"status": "OK" if span > 0 else "INSUFFICIENT_DATA",
                 "window_s": round(span / 1e6, 1), "full_s": round(d.get("full", 0) / 1e6, 1),
                 "sli_window": round(d.get("full", 0) / span, 6) if span else None,
                 "since_start_s": round(life / 1e6, 1), "uptime_s": si1.get("uptime"),
                 "sli_since_start": round(b.get("full", 0) / life, 6) if life else None,
                 "server_state_end": si1.get("server_state"),
                 "note": "state_accounting has no 'proposing' bucket: proposing time is counted in 'full'"}

    # ledger freshness from samples
    good = bad = 0; bad_list = []; lags = []
    for s in raw["samples"]:
        loc = s.get("local", {})
        if "error" in loc:
            bad += 1; bad_list.append({"t": s["t"], "why": loc["error"]}); continue
        ok = loc.get("state") in ("proposing", "full") and loc.get("age") is not None and loc["age"] <= args.max_age
        lag = None
        if isinstance(s.get("public"), dict) and s["public"].get("seq") and loc.get("seq"):
            lag = s["public"]["seq"] - loc["seq"]; lags.append(lag)
            ok = ok and lag <= args.max_lag
        if ok:
            good += 1
        else:
            bad += 1; bad_list.append({"t": s["t"], "state": loc.get("state"), "age": loc.get("age"), "lag": lag})
    n = good + bad
    span_s = (ts(raw["samples"][-1]["t"]) - ts(raw["samples"][0]["t"])).total_seconds() if n > 1 else 0
    fresh = {"samples": n, "good": good, "bad": bad, "span_s": span_s,
             "interval_s": raw["config"]["interval_s"], "max_age_s": args.max_age, "max_lag": args.max_lag,
             "sli": round(good / n, 6) if n else None,
             "resolution": round(1 / n, 4) if n else None,
             "lag_min": min(lags) if lags else None, "lag_max": max(lags) if lags else None,
             "bad_samples": bad_list[:20], "windows": {}}
    for w, sec in (("1h", 3600), ("6h", 21600), ("24h", 86400)):
        if span_s + raw["config"]["interval_s"] >= 0.95 * sec:
            fresh["windows"][w] = {"status": "OK", "burn_rate": round((bad / n) / (1 - slo), 3)}
        else:
            fresh["windows"][w] = {"status": "INSUFFICIENT_DATA",
                                   "why": f"samples cover {span_s/3600:.2f} h < {sec/3600:.0f} h"}

    alerts = []
    for w, thr, lvl in LEVELS:
        r = rows[w]
        if r.get("burn_rate") is not None and r["burn_rate"] >= thr:
            alerts.append(f"{lvl}: agreement burn {w} = {r['burn_rate']} >= {thr}")
    if budget and budget["exhausted"]:
        alerts.append("FREEZE: 30-day error budget exhausted")
    out = {"schema": "pf-validator-slo.report.v1", "tool_version": VERSION, "generated": now(),
           "raw_window": {"start": raw["start"]["t"], "end": raw["end"]["t"],
                          "vhs_end_snapshot": raw["end"].get("vhs_validator", {}).get("current_index")},
           "key": raw["config"]["key"], "slo": slo, "agreement": rows, "budget_30d": budget,
           "daily_reconstruction_30d": daily, "state_accounting": state, "freshness": fresh,
           "alerts": alerts, "errors": err}
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "report.json"), "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False); f.write("\n")
    md = render(out)
    with open(os.path.join(args.out, "report.md"), "w") as f:
        f.write(md)
    print(md)
    return 2 if err and not rows["30d"].get("total") else (1 if alerts else 0)


def render(o):
    L = [f"# Validator SLO report ({o['key']})", "",
         f"Generated {o['generated']} by validator_slo.py {o['tool_version']}. "
         f"Raw window {o['raw_window']['start']} .. {o['raw_window']['end']}. SLO = {o['slo']*100:.1f}% agreement, 30 days.", "",
         "## Agreement (public VHS) and burn rates", "",
         "| window | status | missed | total | SLI | burn rate | source |", "|---|---|---|---|---|---|---|"]
    for w in ("1h", "6h", "24h", "30d"):
        r = o["agreement"][w]
        L.append(f"| {w} | {r['status']} | {r.get('missed','-')} | {r.get('total','-')} | "
                 f"{r.get('sli','-')} | {r.get('burn_rate','-')} | {r['source']}{' - ' + r['why'] if 'why' in r else ''} |")
    b = o["budget_30d"]
    if b:
        L += ["", f"**30-day error budget:** allowed {b['allowed_missed']} missed ledgers, used {b['missed']} "
              f"({b['used_pct']}%), remaining {b['remaining_missed']}, exhausted={b['exhausted']}."]
    d = o["daily_reconstruction_30d"]
    if d:
        L += ["", f"UTC-day reconstruction ({d['days']} days {d['first']}..{d['last']}): missed {d['missed']} of "
              f"{d['total']}, SLI {d['sli']} ({d['note']})."]
        if d["missed_days"]:
            L.append("Days with misses (budget comes back as each leaves the window, if no new misses): " +
                     ", ".join(f"{x['date']} missed {x['missed']} -> leaves {x['leaves_window']}" for x in d["missed_days"]) + ".")
    s = o["state_accounting"]
    L += ["", "## Server state (server_info.state_accounting)", ""]
    if s["status"] == "OK":
        L += [f"- sampling window: {s['full_s']} s of {s['window_s']} s in full/proposing -> SLI {s['sli_window']}",
              f"- since process start: SLI {s['sli_since_start']} over {s['since_start_s']} s (uptime {s['uptime_s']} s); "
              f"state at end: {s['server_state_end']}", f"- {s['note']}"]
    else:
        L.append("- INSUFFICIENT_DATA")
    f = o["freshness"]
    L += ["", "## Ledger freshness samples", "",
          f"{f['samples']} samples every {f['interval_s']} s over {f['span_s']:.0f} s; good = state proposing/full, "
          f"validated age <= {f['max_age_s']} s, lag vs public RPC <= {f['max_lag']} ledgers. "
          f"Good {f['good']}, bad {f['bad']}, SLI {f['sli']} (resolution {f['resolution']}); lag range {f['lag_min']}..{f['lag_max']}.", ""]
    for w, r in f["windows"].items():
        L.append(f"- freshness {w}: {r['status']}" + (f", burn {r['burn_rate']}" if "burn_rate" in r else f" ({r['why']})"))
    L += ["", "## Alerts", ""] + ([f"- {a}" for a in o["alerts"]] or ["- none (no burn-rate level reached)"])
    if o["errors"]:
        L += ["", "## Errors", ""] + [f"- {e}" for e in o["errors"]]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- selftest
def selftest(_):
    slo = 0.999
    r = budget_row("30d", {"missed": "909", "total": "855250", "incomplete": False}, slo, "x")
    assert r["burn_rate"] == round((909 / 855250) / 0.001, 3) and r["status"] == "OK", r
    assert budget_row("6h", None, slo, "x")["status"] == "INSUFFICIENT_DATA"
    assert budget_row("1h", {"missed": 0, "total": 0}, slo, "x")["status"] == "INSUFFICIENT_DATA"
    assert budget_row("24h", {"missed": 5, "total": 100, "incomplete": True}, slo, "x")["status"] == "INCOMPLETE_WINDOW"
    assert budget_row("1h", {"missed": 18, "total": 1200}, slo, "x")["burn_rate"] == 15.0  # page level
    k = "nABCDE" + "a" * 40 + "WXYZ"  # synthetic key
    red = redact({"hostid": "X", "pubkey_validator": k, "domain": "d", "n": [k]})
    assert red == {"pubkey_validator": "nABCDE…WXYZ", "n": ["nABCDE…WXYZ"]}, red
    print("selftest: 6 checks passed")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = p.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("collect")
    c.add_argument("--out", required=True); c.add_argument("--key")
    c.add_argument("--rpc", default="http://127.0.0.1:5005")
    c.add_argument("--docker", help="container name: reach admin RPC via docker exec (read-only)")
    c.add_argument("--public-rpc", default="https://rpc.testnet.postfiat.org")
    c.add_argument("--vhs", default="https://vhs.testnet.postfiat.org")
    c.add_argument("--minutes", type=float, default=60); c.add_argument("--interval", type=int, default=60)
    r = sp.add_parser("report")
    r.add_argument("--raw", required=True); r.add_argument("--out", required=True)
    r.add_argument("--slo", type=float, default=0.999)
    r.add_argument("--max-age", type=int, default=10); r.add_argument("--max-lag", type=int, default=2)
    sp.add_parser("selftest")
    a = p.parse_args()
    sys.exit({"collect": collect, "report": report, "selftest": selftest}[a.cmd](a) or 0)


if __name__ == "__main__":
    main()
