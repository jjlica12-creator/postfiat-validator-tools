#!/usr/bin/env python3
"""validator_log_triage.py - read-only ERR/WRN/FTL triage for postfiatd debug logs.

Generic tool for any Post Fiat (rippled-family) validator. It only READS log files
(plain or .gz). It never talks to the node, never restarts anything, never writes
outside stdout (or --json-out if given).

What it does
  1. Parses lines like  "2026-Dec-09 00:46:01.532 UTC NodeFamily:ERR Missing node in ..."
  2. Keeps lines at levels ERR / WRN / FTL inside the lookback window.
  3. Classifies each line into one of five categories using ordered rules:
        peer      - peer connection health (timeouts, truncated streams, PeerFinder)
        consensus - consensus / validations / amendments / UNL
        ledger    - ledger data, node store, SHAMap, SQLite
        overlay   - overlay protocol / message handling / manifests
        other     - anything no rule matched (always worth a look)
  4. Prints per-hour counts per category and level, recurring message templates
     (IPs, keys and hashes redacted), and evaluates alert thresholds.

Exit code: 0 = OK, 1 = WARN, 2 = CRIT, 3 = usage / no logs readable.

Configuration (flags override env vars, env vars override defaults)
  --logs GLOB        PF_TRIAGE_LOGS     default /opt/postfiatd/logs/debug.log*
  --hours N          PF_TRIAGE_HOURS    default 24
  --rules FILE       PF_TRIAGE_RULES    JSON: {"rules":[...], "thresholds":{...}} replaces defaults
  --top N            PF_TRIAGE_TOP      default 15 recurring templates
  --now ISO          (testing) evaluate as if it were this UTC time, e.g. 2026-12-09T01:00:00
  --json-out FILE    also write the full result as JSON
  --dump-defaults    print the built-in rules + thresholds as JSON and exit (edit, then --rules)
"""
import argparse, glob, gzip, json, os, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

LINE_RE = re.compile(
    r"^(\d{4}-[A-Za-z]{3}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)? UTC (\S+?):(ERR|WRN|FTL) (.*)$")

CATEGORIES = ["peer", "consensus", "ledger", "overlay", "other"]
LEVELS = ["FTL", "ERR", "WRN"]

# Ordered: first match wins. "partition" and "message" are regexes (message may be "").
DEFAULT_RULES = [
    {"id": "PEER-PING-TIMEOUT", "category": "peer", "partition": r"^Peer$", "message": r"failed: Ping Timeout"},
    {"id": "PEER-STREAM-TRUNC", "category": "peer", "partition": r"^Peer$", "message": r"stream truncated"},
    {"id": "PEERFINDER-CONNECT-TEST", "category": "peer", "partition": r"^PeerFinder$", "message": r"Logic testing .* with error"},
    {"id": "LEDGER-REQ-MISSING-NODE", "category": "ledger", "partition": r"^Protocol$", "message": r"processLedgerRequest: .*Missing Node"},
    {"id": "OVERLAY-MANIFEST-BATCH", "category": "overlay", "partition": r"^Protocol$", "message": r"Large manifest batch"},
    {"id": "LEDGER-MISSING-NODE", "category": "ledger", "partition": r"^NodeFamily$", "message": r"Missing node in"},
    {"id": "LEDGER-SQLITE-SLOW", "category": "ledger", "partition": r"^SQLiteDatabaseImp$", "message": r"checkoutDb took"},
    {"id": "CONSENSUS-SLOW-LEDGER-LOOKUP", "category": "consensus", "partition": r"^Validations$", "message": r"getLedgerByHash took"},
    # Partition-level fallbacks (generic, message = any)
    {"id": "PEER-GENERIC", "category": "peer", "partition": r"^(Peer|PeerFinder|PeerTLS|Resolver)$", "message": ""},
    {"id": "CONSENSUS-GENERIC", "category": "consensus",
     "partition": r"^(LedgerConsensus|Consensus|NetworkOPs|Validations|ValidatorList|ValidatorSite|Amendments|Manifest|LoadManager|LoadMonitor)$",
     "message": ""},
    {"id": "LEDGER-GENERIC", "category": "ledger",
     "partition": r"^(NodeFamily|NodeObject|NodeStore|SHAMap|SHAMapStore|Ledger|LedgerMaster|LedgerHistory|InboundLedger|InboundLedgers|LedgerCleaner|TransactionAcquire|SQLiteDatabaseImp|RelationalDatabase)$",
     "message": ""},
    {"id": "OVERLAY-GENERIC", "category": "overlay", "partition": r"^(Overlay|Protocol|Server|Cluster|TxQ|Squelch|Reduce-relay)$", "message": ""},
]

# Per-hour thresholds. A category's count for an hour = ERR + WRN lines (FTL handled separately).
DEFAULT_THRESHOLDS = {
    "ftl_any": "CRIT",                       # any FTL line in the window -> CRIT
    "per_hour": {                            # [warn_at, crit_at] lines per clock hour
        "peer":      [30, 100],
        "consensus": [3, 10],
        "ledger":    [50, 200],
        "overlay":   [30, 100],
        "other":     [1, 10],
    },
    "other_err_any": "WARN",                 # any unclassified ERR line -> at least WARN
}

REDACTIONS = [
    (re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,}\b"), "<NODEKEY>"),
    (re.compile(r"\br[1-9A-HJ-NP-Za-km-z]{24,34}\b"), "<ACCOUNT>"),
    (re.compile(r"\[[0-9a-fA-F.]*:[0-9a-fA-F:.]+\](?::\d{1,5})?"), "<IPV6>"),          # bracketed only, so clock times survive
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b"), "<IP>"),
    (re.compile(r"\b[0-9A-Fa-f]{16,}\b"), "<HASH>"),
]


def redact(s):
    for rx, rep in REDACTIONS:
        s = rx.sub(rep, s)
    return s


def template(msg):
    t = redact(msg)
    t = re.sub(r"\[\d+\]", "[<peer#>]", t)        # overlay peer ids
    t = re.sub(r"\b\d+\b", "<N>", t)
    return re.sub(r"\s+", " ", t).strip()


def open_any(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rt", errors="replace")
    return open(path, "r", errors="replace")


def parse_ts(s):
    return datetime.strptime(s, "%Y-%b-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def load_config(args):
    rules, thresholds = DEFAULT_RULES, DEFAULT_THRESHOLDS
    if args.rules:
        with open(args.rules) as fh:
            cfg = json.load(fh)
        rules = cfg.get("rules", rules)
        thresholds = cfg.get("thresholds", thresholds)
    compiled = [(r["id"], r["category"], re.compile(r["partition"]),
                 re.compile(r["message"]) if r.get("message") else None) for r in rules]
    for _, cat, _, _ in compiled:
        if cat not in CATEGORIES:
            sys.exit(f"bad category {cat!r} in rules")
    return compiled, thresholds


def classify(compiled, partition, msg):
    for rid, cat, prx, mrx in compiled:
        if prx.search(partition) and (mrx is None or mrx.search(msg)):
            return rid, cat
    return "UNCLASSIFIED", "other"


def main():
    env = os.environ.get
    ap = argparse.ArgumentParser(description="Read-only postfiatd log ERR/WRN/FTL triage")
    ap.add_argument("--logs", default=env("PF_TRIAGE_LOGS", "/opt/postfiatd/logs/debug.log*"))
    ap.add_argument("--hours", type=float, default=float(env("PF_TRIAGE_HOURS", "24")))
    ap.add_argument("--rules", default=env("PF_TRIAGE_RULES"))
    ap.add_argument("--top", type=int, default=int(env("PF_TRIAGE_TOP", "15")))
    ap.add_argument("--now")
    ap.add_argument("--json-out")
    ap.add_argument("--dump-defaults", action="store_true")
    args = ap.parse_args()

    if args.dump_defaults:
        print(json.dumps({"rules": DEFAULT_RULES, "thresholds": DEFAULT_THRESHOLDS}, indent=2))
        return 0

    compiled, th = load_config(args)
    now = (datetime.fromisoformat(args.now).replace(tzinfo=timezone.utc) if args.now
           else datetime.now(timezone.utc)).replace(microsecond=0)
    start = now - timedelta(hours=args.hours)

    files = sorted(glob.glob(args.logs))
    if not files:
        print(f"no log files match {args.logs}", file=sys.stderr)
        return 3

    hourly = defaultdict(lambda: defaultdict(Counter))   # hour -> cat -> level -> n
    templates = {}                                       # (rid,cat,part,level,tmpl) -> [n, first, last]
    totals = defaultdict(Counter)
    scanned, kept, first_seen, last_seen, unreadable = 0, 0, None, None, []
    for path in files:
        try:
            fh = open_any(path)
        except OSError as e:
            unreadable.append(f"{path}: {e}")
            continue
        with fh:
            for line in fh:
                scanned += 1
                if ":ERR " not in line and ":WRN " not in line and ":FTL " not in line:
                    continue
                m = LINE_RE.match(line.rstrip("\n"))
                if not m:
                    continue
                ts = parse_ts(m.group(1))
                if ts < start or ts > now:
                    continue
                kept += 1
                part, lvl, msg = m.group(2), m.group(3), m.group(4)
                rid, cat = classify(compiled, part, msg)
                hour = ts.strftime("%Y-%m-%d %H:00")
                hourly[hour][cat][lvl] += 1
                totals[cat][lvl] += 1
                key = (rid, cat, part, lvl, template(msg))
                rec = templates.setdefault(key, [0, ts, ts])
                rec[0] += 1
                rec[1], rec[2] = min(rec[1], ts), max(rec[2], ts)
                first_seen = ts if first_seen is None else min(first_seen, ts)
                last_seen = ts if last_seen is None else max(last_seen, ts)

    # ---- threshold evaluation
    status, findings = "OK", []
    rank = {"OK": 0, "WARN": 1, "CRIT": 2}

    def bump(level, text):
        nonlocal status
        findings.append(f"{level}: {text}")
        if rank[level] > rank[status]:
            status = level

    ftl_total = sum(totals[c]["FTL"] for c in CATEGORIES)
    if ftl_total:
        bump(th.get("ftl_any", "CRIT"), f"{ftl_total} FTL line(s) in window")
    for hour in sorted(hourly):
        for cat in CATEGORIES:
            n = hourly[hour][cat]["ERR"] + hourly[hour][cat]["WRN"]
            warn_at, crit_at = th["per_hour"][cat]
            if n >= crit_at:
                bump("CRIT", f"{hour} UTC {cat}={n}/h (crit >= {crit_at})")
            elif n >= warn_at:
                bump("WARN", f"{hour} UTC {cat}={n}/h (warn >= {warn_at})")
    if totals["other"]["ERR"] and th.get("other_err_any"):
        bump(th["other_err_any"], f"{totals['other']['ERR']} unclassified ERR line(s) - add a rule after review")

    # ---- report
    print("validator_log_triage  read-only  " + now.strftime("%Y-%m-%d %H:%M:%S UTC"))
    print(f"config: logs={args.logs}  hours={args.hours:g}  rules={'file ' + args.rules if args.rules else 'built-in'}"
          f" ({len(compiled)} rules)  top={args.top}")
    print(f"window: {start:%Y-%m-%d %H:%M:%S} -> {now:%Y-%m-%d %H:%M:%S} UTC")
    print(f"files: {len(files)} read, {len(unreadable)} unreadable; lines scanned={scanned}; ERR/WRN/FTL kept={kept}")
    for u in unreadable:
        print("  unreadable:", u)
    print()
    print("hourly counts (ERR+WRN per category; FTL column = all categories; hours with 0 lines omitted)")
    hdr = f"{'hour (UTC)':<17}" + "".join(f"{c:>10}" for c in CATEGORIES) + f"{'FTL':>6}{'total':>7}"
    print(hdr)
    print("-" * len(hdr))
    for hour in sorted(hourly):
        row = [hourly[hour][c]["ERR"] + hourly[hour][c]["WRN"] for c in CATEGORIES]
        ftl = sum(hourly[hour][c]["FTL"] for c in CATEGORIES)
        print(f"{hour:<17}" + "".join(f"{n:>10}" for n in row) + f"{ftl:>6}{sum(row) + ftl:>7}")
    print("-" * len(hdr))
    print(f"{'total':<17}" + "".join(f"{totals[c]['ERR'] + totals[c]['WRN']:>10}" for c in CATEGORIES)
          + f"{ftl_total:>6}{kept:>7}")
    print()
    print("by category and level")
    for c in CATEGORIES:
        print(f"  {c:<10} FTL={totals[c]['FTL']:<4} ERR={totals[c]['ERR']:<5} WRN={totals[c]['WRN']}")
    print()
    print(f"recurring templates (top {args.top}; IPs, node keys, accounts and hashes redacted)")
    items = sorted(templates.items(), key=lambda kv: -kv[1][0])
    for (rid, cat, part, lvl, tmpl), (n, f, l) in items[: args.top]:
        print(f"  {n:>5}x  {cat:<9} {rid:<28} {part}:{lvl}  first {f:%m-%d %H:%M} last {l:%m-%d %H:%M}")
        print(f"          {tmpl[:160]}")
    print()
    print("alert evaluation")
    for fnd in findings or ["OK: no threshold reached"]:
        print("  " + fnd)
    print(f"OVERALL: {status}")

    if args.json_out:
        with open(args.json_out, "w") as fh:
            json.dump({
                "now": now.isoformat(), "window_start": start.isoformat(), "hours": args.hours,
                "logs": args.logs, "files": files, "lines_scanned": scanned, "kept": kept,
                "hourly": {h: {c: dict(hourly[h][c]) for c in CATEGORIES} for h in sorted(hourly)},
                "totals": {c: dict(totals[c]) for c in CATEGORIES},
                "templates": [{"rule": k[0], "category": k[1], "partition": k[2], "level": k[3],
                               "template": k[4], "count": v[0], "first": v[1].isoformat(),
                               "last": v[2].isoformat()} for k, v in items],
                "findings": findings, "overall": status,
            }, fh, indent=1)
    return rank[status]


if __name__ == "__main__":
    sys.exit(main())
