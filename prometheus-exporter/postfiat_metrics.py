#!/usr/bin/env python3
"""postfiat_metrics.py - read-only, one-shot Prometheus exporter for a Post Fiat (postfiatd) validator.

One run = one scrape. It calls the node's admin RPC (`server_info`, `fee`) and, optionally,
the public Validator History Service (VHS) `/v1/network/validators`, and prints Prometheus
text exposition format (0.0.4) to stdout or writes it atomically to a file (for the
node_exporter textfile collector, e.g. --out /var/lib/node_exporter/textfile/postfiat.prom).

Read-only: it never restarts anything, never writes or reads node config files, never
sends transactions. Output never contains validator/node public keys, host ids, IPs,
tokens or seeds. The node's own validator key is read from server_info only to find this
validator's row in VHS; it is not printed or stored.

Unavailable data is explicit: every metric family has a matching
`postfiat_metric_available{metric="<name>"}` 1/0 series, and each data source has
`postfiat_source_up{source="server_info|fee|vhs"}` 1/0 plus a `postfiat_source_error`
info series with a short reason. A missing value is never replaced by 0.

Modes:
  python3 postfiat_metrics.py                            # print metrics (docker exec postfiatd)
  python3 postfiat_metrics.py --out metrics.prom         # atomic write
  python3 postfiat_metrics.py --rpc-url http://127.0.0.1:5005   # node without Docker (admin port)
  python3 postfiat_metrics.py --dump-raw DIR             # also save redacted RPC/VHS JSON
  python3 postfiat_metrics.py --backtest RULES.yml S1.prom S2.prom ...   # evaluate alert rules
  python3 postfiat_metrics.py --self-test RULES.yml      # synthetic breach per rule (negative controls)

Flags / env:
  --container NAME  (env PFM_CONTAINER, default postfiatd)     docker exec target
  --rpc-url URL     (env PFM_RPC_URL)  call admin RPC directly instead of docker exec + curl
  --vhs URL         (env PFM_VHS, default https://vhs.testnet.postfiat.org); --vhs '' disables VHS
  --timeout S       (default 10)
Exit codes: export 0 (written, even if a source is down - see postfiat_source_up) / 3 tool error;
backtest 0 no alert firing in the last sample, 1 warning firing, 2 critical firing; self-test 0 pass / 1 fail.

The --backtest evaluator understands the subset of Prometheus rule syntax used in
postfiat_alerts.yml: `expr: <metric>[{label="v",...}] <op> <number>` with op in
< <= > >= == != and an optional `for:` duration (s/m/h). An alert is FIRING when its
expression is true in every sample covering at least `for` (pending otherwise), which is
how Prometheus evaluates `for` when it scrapes at the sample interval.
"""
import argparse, json, os, re, subprocess, sys, tempfile, time
import urllib.request
from datetime import datetime, timezone

VERSION = "1.0.0"
STATE_CODES = {"disconnected": 0, "connected": 1, "syncing": 2, "tracking": 3,
               "full": 4, "validating": 5, "proposing": 6}
DROP_KEYS = ("pubkey_node", "pubkey_validator", "hostid", "validator_public_key",
             "validation_public_key", "signing_key", "master_key", "ports")


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rpc(args, method):
    body = json.dumps({"method": method, "params": [{}]})
    if args.rpc_url:
        req = urllib.request.Request(args.rpc_url, data=body.encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            data = json.loads(r.read().decode())
    else:
        out = subprocess.run(["docker", "exec", args.container, "curl", "-s", "-m", str(args.timeout),
                              "localhost:5005", "-d", body], capture_output=True, text=True, timeout=args.timeout + 5)
        if out.returncode != 0:
            raise RuntimeError(f"docker exec exit {out.returncode}: {out.stderr.strip()[:120]}")
        data = json.loads(out.stdout)
    res = data.get("result", {})
    if res.get("status") != "success":
        raise RuntimeError(f"{method} status={res.get('status')} error={res.get('error')}")
    return res


def http_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": f"postfiat_metrics/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_rippled_time(s):
    # "2028-Apr-21 16:12:16.000000000 UTC"
    try:
        return datetime.strptime(s.split(".")[0].replace(" UTC", ""), "%Y-%b-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except (AttributeError, ValueError):
        return None


def strip(obj):
    if isinstance(obj, dict):
        return {k: strip(v) for k, v in obj.items() if k not in DROP_KEYS}
    if isinstance(obj, list):
        return [strip(v) for v in obj]
    return obj


class Metrics:
    def __init__(self):
        self.families = {}   # name -> (type, help, [(labels, value)])
        self.order = []

    def add(self, name, value, help_, mtype="gauge", labels=None):
        if name not in self.families:
            self.families[name] = (mtype, help_, [])
            self.order.append(name)
        if value is not None:
            self.families[name][2].append((labels or {}, value))

    def render(self):
        def esc(v):
            return str(v).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')
        out = []
        avail = []
        for name in self.order:
            mtype, help_, series = self.families[name]
            out.append(f"# HELP {name} {help_}")
            out.append(f"# TYPE {name} {mtype}")
            for labels, value in series:
                lab = ",".join(f'{k}="{esc(v)}"' for k, v in sorted(labels.items()))
                v = int(value) if isinstance(value, float) and value.is_integer() and abs(value) < 1e15 else value
                out.append(f"{name}{{{lab}}} {v}" if lab else f"{name} {v}")
            if not name.startswith(("postfiat_metric_available", "postfiat_source_", "postfiat_exporter_")):
                avail.append((name, 1 if series else 0))
        out.append("# HELP postfiat_metric_available 1 if the metric family has a value in this scrape, 0 if the data was unavailable.")
        out.append("# TYPE postfiat_metric_available gauge")
        for name, a in avail:
            out.append(f'postfiat_metric_available{{metric="{name}"}} {a}')
        return "\n".join(out) + "\n"


def collect(args):
    M = Metrics()
    t0 = time.time()
    raw = {"t": utcnow()}
    src_up, src_err = {}, {}
    si = fee = vhs_row = None
    my_key = None
    try:
        res = rpc(args, "server_info")
        si = res.get("info", {})
        my_key = si.get("pubkey_validator")
        src_up["server_info"] = 1
        raw["server_info"] = strip(si)
    except Exception as e:  # noqa: BLE001 - exporter must report, not crash
        src_up["server_info"], src_err["server_info"] = 0, type(e).__name__ + ": " + str(e)[:100]
    try:
        fee = rpc(args, "fee")
        src_up["fee"] = 1
        raw["fee"] = strip(fee)
    except Exception as e:  # noqa: BLE001
        src_up["fee"], src_err["fee"] = 0, type(e).__name__ + ": " + str(e)[:100]
    if args.vhs:
        try:
            d = http_json(args.vhs.rstrip("/") + "/v1/network/validators", args.timeout)
            rows = d.get("validators", []) if isinstance(d, dict) else d
            src_up["vhs"] = 1
            if my_key and my_key not in ("none", ""):
                for r in rows:
                    if my_key in (r.get("validation_public_key"), r.get("master_key"), r.get("signing_key")):
                        vhs_row = r
                        break
            raw["vhs_self"] = strip(vhs_row) if vhs_row else None
            raw["vhs_rows"] = len(rows)
        except Exception as e:  # noqa: BLE001
            src_up["vhs"], src_err["vhs"] = 0, type(e).__name__ + ": " + str(e)[:100]
    else:
        src_up["vhs"], src_err["vhs"] = 0, "disabled (--vhs '')"

    si = si or {}
    vl = si.get("validated_ledger") or {}
    lc = si.get("last_close") or {}
    state = si.get("server_state")
    M.add("postfiat_up", 1 if src_up.get("server_info") else 0,
          "1 if the node's admin server_info RPC answered.")
    M.add("postfiat_build_info", 1 if si.get("build_version") else None,
          "Build version of postfiatd (value is always 1).",
          labels={"version": si.get("build_version", ""), "network_id": si.get("network_id", "")})
    M.add("postfiat_server_state_code", STATE_CODES.get(state) if state else None,
          "server_state as a number: 0 disconnected,1 connected,2 syncing,3 tracking,4 full,5 validating,6 proposing.")
    M.add("postfiat_server_state_duration_seconds", (num(si.get("server_state_duration_us")) or 0) / 1e6 if si.get("server_state_duration_us") else None,
          "Seconds the node has been in its current server_state.")
    full = (si.get("state_accounting") or {}).get("full") or {}
    M.add("postfiat_full_state_transitions_total", num(full.get("transitions")), "Times the node entered the 'full' state since start.", "counter")
    M.add("postfiat_uptime_seconds", num(si.get("uptime")), "postfiatd process uptime in seconds.")
    M.add("postfiat_peers", num(si.get("peers")), "Connected peers.")
    M.add("postfiat_peer_disconnects_total", num(si.get("peer_disconnects")), "Peer disconnects since start.", "counter")
    M.add("postfiat_peer_disconnects_resources_total", num(si.get("peer_disconnects_resources")), "Peer disconnects for resource reasons since start.", "counter")
    M.add("postfiat_validated_ledger_age_seconds", num(vl.get("age")), "Age of the last validated ledger in seconds.")
    M.add("postfiat_validated_ledger_seq", num(vl.get("seq")), "Sequence of the last validated ledger.")
    cl = si.get("complete_ledgers")
    cl_count = None
    if isinstance(cl, str) and re.fullmatch(r"[0-9,\-]+", cl):
        cl_count = 0
        for part in cl.split(","):
            a, _, b = part.partition("-")
            cl_count += (int(b or a) - int(a) + 1)
    M.add("postfiat_complete_ledgers_count", cl_count, "Number of ledgers in complete_ledgers (local history kept).")
    M.add("postfiat_load_factor", num(si.get("load_factor")), "Server load factor (1 = no local load-based fee escalation).")
    M.add("postfiat_io_latency_ms", num(si.get("io_latency_ms")), "I/O latency reported by the node, ms.")
    M.add("postfiat_jq_trans_overflow_total", num(si.get("jq_trans_overflow")), "Job-queue transaction overflows since start.", "counter")
    M.add("postfiat_last_close_proposers", num(lc.get("proposers")), "Proposers in the last closed ledger's consensus round.")
    M.add("postfiat_last_close_converge_seconds", num(lc.get("converge_time_s")), "Consensus convergence time of the last close, seconds.")
    M.add("postfiat_validation_quorum", num(si.get("validation_quorum")), "Validations needed to validate a ledger.")
    pm = (num(lc.get("proposers")) - num(si.get("validation_quorum"))) if num(lc.get("proposers")) is not None and num(si.get("validation_quorum")) is not None else None
    M.add("postfiat_proposers_over_quorum", pm, "last_close proposers minus validation_quorum (<= 0 means consensus is at risk).")
    vlist = si.get("validator_list") or {}
    exp = parse_rippled_time(vlist.get("expiration"))
    M.add("postfiat_validator_list_active", (1 if vlist.get("status") == "active" else 0) if vlist else None, "1 if the validator list (UNL publisher) status is active.")
    M.add("postfiat_validator_list_expiry_seconds", (exp - datetime.now(timezone.utc)).total_seconds() // 1 if exp else None, "Seconds until the published validator list expires.")

    fee = fee or {}
    drops, levels = fee.get("drops") or {}, fee.get("levels") or {}
    for k in ("base_fee", "minimum_fee", "median_fee", "open_ledger_fee"):
        M.add(f"postfiat_fee_{k}_drops", num(drops.get(k)), f"fee RPC drops.{k}.")
    ref, open_l = num(levels.get("reference_level")), num(levels.get("open_ledger_level"))
    M.add("postfiat_fee_open_ledger_level_ratio", (open_l / ref) if ref and open_l is not None else None,
          "open_ledger_level / reference_level (1 = no open-ledger fee escalation).")
    M.add("postfiat_txq_size", num(fee.get("current_queue_size")), "Transactions in the queue.")
    M.add("postfiat_txq_max_size", num(fee.get("max_queue_size")), "Queue capacity.")
    q, qm = num(fee.get("current_queue_size")), num(fee.get("max_queue_size"))
    M.add("postfiat_txq_fill_ratio", (q / qm) if q is not None and qm else None, "current_queue_size / max_queue_size.")
    M.add("postfiat_open_ledger_tx_count", num(fee.get("current_ledger_size")), "Transactions in the current open ledger.")
    M.add("postfiat_expected_ledger_size", num(fee.get("expected_ledger_size")), "Transactions the node expects per ledger before escalation.")

    M.add("postfiat_vhs_validator_found", (1 if vhs_row else 0) if src_up.get("vhs") and my_key else None,
          "1 if this node's validator key was found in the public VHS validator list.")
    for win in ("1h", "24h", "30day"):
        a = (vhs_row or {}).get(f"agreement_{win}") or {}
        sc = num(a.get("score")) if not a.get("incomplete") else None
        M.add(f"postfiat_vhs_agreement_{win}_ratio", sc, f"Public VHS agreement score over {win} (0-1).")
        M.add(f"postfiat_vhs_missed_{win}", num(a.get("missed")) if a else None, f"Public VHS missed validations over {win}.")
    M.add("postfiat_vhs_on_unl", (1 if (vhs_row or {}).get("unl") not in (None, False, "", "false") else 0) if vhs_row else None,
          "1 if VHS reports this validator on the UNL.")

    for s in ("server_info", "fee", "vhs"):
        M.add("postfiat_source_up", src_up.get(s, 0), "1 if the data source answered in this scrape.", labels={"source": s})
    for s, e in src_err.items():
        M.add("postfiat_source_error", 1, "Present (value 1) when a source failed; label reason is a short message.", labels={"source": s, "reason": e})
    M.add("postfiat_exporter_info", 1, "Exporter version (value is always 1).", labels={"version": VERSION})
    M.add("postfiat_exporter_scrape_timestamp_seconds", int(t0), "Unix time the scrape started.")
    M.add("postfiat_exporter_scrape_duration_seconds", round(time.time() - t0, 3), "Seconds the scrape took.")
    return M.render(), raw


# ---------------------------------------------------------------- alert rules / backtest
RULE_RE = re.compile(r"^\s*(?P<metric>[a-zA-Z_:][a-zA-Z0-9_:]*)(?P<labels>\{[^}]*\})?\s*(?P<op><=|>=|==|!=|<|>)\s*(?P<val>-?[0-9.eE+]+)\s*$")
SAMPLE_RE = re.compile(r"^(?P<metric>[a-zA-Z_:][a-zA-Z0-9_:]*)(?P<labels>\{[^}]*\})?\s+(?P<val>\S+)")
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b,
       ">=": lambda a, b: a >= b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b}


def parse_labels(s):
    return dict(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', s or ""))


def parse_duration(s):
    m = re.fullmatch(r"(\d+)([smh])", (s or "0s").strip())
    if not m:
        raise ValueError(f"bad duration {s!r}")
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600}[m.group(2)]


def load_rules(path):
    """Minimal reader for the rule file layout used here (no PyYAML needed)."""
    rules, cur = [], None
    for line in open(path, encoding="utf-8"):
        s = line.split(" #")[0].rstrip()
        m = re.match(r"^\s*-\s*alert:\s*(\S+)", s)
        if m:
            cur = {"alert": m.group(1), "for": "0s", "severity": None}
            rules.append(cur)
            continue
        if cur is None:
            continue
        for key in ("expr", "for", "severity"):
            m = re.match(rf"^\s*{key}:\s*(.+)$", s)
            if m:
                cur[key] = m.group(1).strip().strip("'\"")
    for r in rules:
        m = RULE_RE.match(r.get("expr", ""))
        if not m:
            raise ValueError(f"{r['alert']}: expr not in supported subset: {r.get('expr')!r}")
        r.update(metric=m.group("metric"), labels=parse_labels(m.group("labels")), op=m.group("op"),
                 threshold=float(m.group("val")), for_s=parse_duration(r["for"]))
    return rules


def load_sample(path):
    vals, ts = {}, None
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        m = SAMPLE_RE.match(line)
        if not m:
            continue
        v = num(m.group("val"))
        vals.setdefault(m.group("metric"), []).append((parse_labels(m.group("labels")), v))
        if m.group("metric") == "postfiat_exporter_scrape_timestamp_seconds":
            ts = v
    return ts, vals


def rule_value(rule, vals):
    for labels, v in vals.get(rule["metric"], []):
        if all(labels.get(k) == x for k, x in rule["labels"].items()):
            return v
    return None


def evaluate(rules, samples):
    """samples: list of (name, ts, vals) sorted by ts. Returns per-rule rows."""
    out = []
    for r in rules:
        since, row = None, []
        for name, ts, vals in samples:
            v = rule_value(r, vals)
            if v is None:
                state, since = "NO_DATA", None   # absent series: Prometheus would not fire either
            elif OPS[r["op"]](v, r["threshold"]):
                since = ts if since is None else since
                state = "FIRING" if ts - since >= r["for_s"] else "PENDING"
            else:
                state, since = "ok", None
            row.append((name, v, state))
        out.append((r, row))
    return out


def fmt(v):
    if v is None:
        return "n/a"
    return str(int(v)) if float(v).is_integer() else f"{v:.6g}"


def backtest(rules_path, files):
    rules = load_rules(rules_path)
    samples = []
    for f in files:
        ts, vals = load_sample(f)
        if ts is None:
            raise ValueError(f"{f}: no postfiat_exporter_scrape_timestamp_seconds")
        samples.append((os.path.basename(f), ts, vals))
    samples.sort(key=lambda x: x[1])
    res = evaluate(rules, samples)
    print(f"backtest: {len(rules)} rules x {len(samples)} samples "
          f"({datetime.fromtimestamp(samples[0][1], timezone.utc):%Y-%m-%dT%H:%M:%SZ} .. "
          f"{datetime.fromtimestamp(samples[-1][1], timezone.utc):%Y-%m-%dT%H:%M:%SZ})")
    print("| rule | severity | expr | for | " + " | ".join(f"s{i+1}" for i in range(len(samples))) + " | result |")
    print("| --- " * (5 + len(samples)) + "|")
    worst = 0
    for r, row in res:
        cells = [f"{fmt(v)} {st}" if st != "ok" else f"{fmt(v)}" for _, v, st in row]
        last = row[-1][2]
        fired = any(st == "FIRING" for _, _, st in row)
        result = "FIRED" if fired else ("NO_DATA" if all(st == "NO_DATA" for _, _, st in row) else "not fired")
        if last == "FIRING":
            worst = max(worst, 2 if r["severity"] == "critical" else 1)
        print(f"| {r['alert']} | {r['severity']} | `{r['expr']}` | {r['for']} | " + " | ".join(cells) + f" | {result} |")
    print("legend: value only = rule false (ok); PENDING = true but shorter than `for`; FIRING = alert active; n/a NO_DATA = series absent")
    return worst


def self_test(rules_path):
    """For every rule: one synthetic scrape series that must fire it, and one that must not."""
    rules = load_rules(rules_path)
    bad = 0
    print(f"postfiat_metrics {VERSION} self-test on {os.path.basename(rules_path)} ({len(rules)} rules)")
    def breach_value(r):
        t = r["threshold"]
        return {"<": t - 1, "<=": t, ">": t + 1, ">=": t, "==": t, "!=": t + 1}[r["op"]]
    for r in rules:
        t, op = r["threshold"], r["op"]
        breach = breach_value(r)
        healthy = {"<": t + 1, "<=": t + 1, ">": t - 1, ">=": t - 1, "==": t + 1, "!=": t}[op]
        steps = max(2, r["for_s"] // 60 + 2)

        def series(v):
            return [(f"t{i}", 1_000_000 + 60 * i, {r["metric"]: [(dict(r["labels"]), v)]}) for i in range(steps)]
        fire = evaluate([r], series(breach))[0][1][-1][2]
        calm = evaluate([r], series(healthy))[0][1][-1][2]
        nodata = evaluate([r], [(f"t{i}", 1_000_000 + 60 * i, {}) for i in range(steps)])[0][1][-1][2]
        ok = fire == "FIRING" and calm == "ok" and nodata == "NO_DATA"
        bad += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {r['alert']}: breach {fmt(breach)} -> {fire}, healthy {fmt(healthy)} -> {calm}, absent -> {nodata}")
    if rules and rules[0]["for_s"] > 0:
        r = rules[0]
        brief = evaluate([r], [("t0", 0, {r["metric"]: [(dict(r["labels"]), breach_value(r))]})])[0][1][-1][2]
        print(f"  [{'PASS' if brief == 'PENDING' else 'FAIL'}] for-duration honoured: single breaching sample -> {brief}")
        bad += brief != "PENDING"
    print(f"self-test: {'PASS' if not bad else 'FAIL'} ({bad} failed)")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description="Read-only one-shot Prometheus exporter for postfiatd.")
    ap.add_argument("--container", default=os.environ.get("PFM_CONTAINER", "postfiatd"))
    ap.add_argument("--rpc-url", default=os.environ.get("PFM_RPC_URL"))
    ap.add_argument("--vhs", default=os.environ.get("PFM_VHS", "https://vhs.testnet.postfiat.org"))
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--out", help="write metrics atomically to this file instead of stdout")
    ap.add_argument("--dump-raw", metavar="DIR", help="also save redacted source JSON (keys/host ids removed)")
    ap.add_argument("--backtest", metavar="RULES", help="evaluate RULES against the .prom files given as arguments")
    ap.add_argument("--self-test", metavar="RULES", help="synthetic breach / healthy / absent test for every rule")
    ap.add_argument("--version", action="version", version=VERSION)
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    if a.self_test:
        return self_test(a.self_test)
    if a.backtest:
        return backtest(a.backtest, a.files)
    try:
        text, raw = collect(a)
    except Exception as e:  # noqa: BLE001
        print(f"tool error: {e}", file=sys.stderr)
        return 3
    if a.dump_raw:
        os.makedirs(a.dump_raw, exist_ok=True)
        stamp = raw["t"].replace(":", "").replace("-", "")
        with open(os.path.join(a.dump_raw, f"raw_{stamp}.json"), "w") as f:
            json.dump(raw, f, indent=1, sort_keys=True)
            f.write("\n")
    if a.out:
        d = os.path.dirname(os.path.abspath(a.out))
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".postfiat_metrics.")
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, a.out)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
