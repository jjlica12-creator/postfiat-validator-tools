#!/usr/bin/env python3
"""Read-only ledger-history integrity checker for Post Fiat (rippled-family) validators.

What it checks
  1. complete_ledgers from server_info on the local node (and the public node), parsed into
     inclusive ranges, with every gap between ranges listed.
  2. The parent_hash chain over the last N validated ledgers of the local node:
     ledger[i].parent_hash must equal ledger[i-1].ledger_hash for every link.
  3. A small deterministic sample of ledger hashes from that window compared with a public
     RPC node: MATCH, MISMATCH, NOT_IN_PUBLIC_RANGE (public node doesn't hold it) or
     UNAVAILABLE (request failed / ledger not returned).

It only sends read-only RPC calls (server_info, ledger with transactions=false), one at a time,
with a configurable delay between calls. It never restarts anything, changes config, or writes
inside a container. server_info is reduced to non-identifying fields before it is saved, so node
public keys, host ids and peer details never reach the output.

Usage
  python3 ledger_history_check.py run [--local-url http://127.0.0.1:5005]
        [--public-url https://rpc.testnet.postfiat.org] [--ledgers 200] [--samples 5]
        [--delay 0.25] [--timeout 10] [--retries 1] [--out-dir DIR] [--json]
  python3 ledger_history_check.py self-test

  --public-url ''   skips the cross-check (reported as SKIPPED, not as a pass).
  --retries N       re-asks a failed ledger fetch up to N times (>= 1 s apart). Every retry is
                    listed under "retries" in the report, so transient errors stay visible.

Exit codes: 0 = no gap, chain intact, all sampled hashes match;
            1 = a gap in the local history, a broken link, or a hash mismatch;
            2 = insufficient or unavailable data (nothing contradicted, but not fully checked).

Python 3.8+, standard library only.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

VERSION = "1.1.0"


# ---------------------------------------------------------------- parsing / pure logic

def parse_ranges(text):
    """'1-5,7,9-12' -> [(1,5),(7,7),(9,12)]; 'empty' or '' -> []. Sorted, merged if adjacent."""
    if text is None:
        return []
    text = str(text).strip()
    if text in ("", "empty"):
        return []
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a, b = int(a), int(b)
        else:
            a = b = int(part)
        if b < a:
            raise ValueError("bad range %r" % part)
        out.append((a, b))
    out.sort()
    merged = []
    for a, b in out:
        if merged and a <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def range_gaps(ranges):
    """Missing inclusive spans between consecutive ranges."""
    return [(ranges[i - 1][1] + 1, ranges[i][0] - 1) for i in range(1, len(ranges))]


def in_ranges(seq, ranges):
    return any(a <= seq <= b for a, b in ranges)


def contiguous_floor(top, ranges):
    """Lowest seq such that [floor, top] is fully held, or None if top isn't held."""
    for a, b in ranges:
        if a <= top <= b:
            return a
    return None


def check_chain(headers):
    """headers: list of dicts {seq, hash, parent_hash, validated} in ascending seq order.
    Returns (links_checked, broken[list], seq_jumps[list], not_validated[list])."""
    broken, jumps, notval = [], [], []
    links = 0
    for h in headers:
        if h.get("validated") is not True:
            notval.append(h["seq"])
    for prev, cur in zip(headers, headers[1:]):
        if cur["seq"] != prev["seq"] + 1:
            jumps.append((prev["seq"], cur["seq"]))
            continue
        links += 1
        if cur["parent_hash"] != prev["hash"]:
            broken.append({"seq": cur["seq"], "parent_hash": cur["parent_hash"],
                           "prev_seq": prev["seq"], "prev_hash": prev["hash"]})
    return links, broken, jumps, notval


def sample_indices(lo, hi, k):
    """k evenly spaced, deterministic indices in [lo, hi], always including both ends."""
    if hi < lo or k <= 0:
        return []
    if k == 1 or hi == lo:
        return [hi]
    span = hi - lo
    idx = sorted({lo + round(i * span / (k - 1)) for i in range(k)})
    return idx


def classify_sample(seq, local_hash, public_ranges, public_result):
    """public_result: None (not fetched), ('ok', hash) or ('err', text)."""
    if public_ranges is not None and not in_ranges(seq, public_ranges):
        return "NOT_IN_PUBLIC_RANGE"
    if public_result is None or public_result[0] != "ok" or not public_result[1]:
        return "UNAVAILABLE"
    return "MATCH" if public_result[1].upper() == local_hash.upper() else "MISMATCH"


def verdict(local_gaps, broken, jumps, notval, samples, insufficient):
    if local_gaps or broken or any(s["status"] == "MISMATCH" for s in samples):
        return 1, "FAIL"
    if insufficient or jumps or notval or any(
            s["status"] in ("UNAVAILABLE", "NOT_IN_PUBLIC_RANGE") for s in samples):
        return 2, "INCOMPLETE"
    return 0, "PASS"


# ---------------------------------------------------------------- RPC

class Rpc:
    def __init__(self, url, timeout, delay, raw):
        self.url, self.timeout, self.delay, self.raw = url, timeout, delay, raw
        self.calls = 0
        self._last = 0.0

    def call(self, method, params):
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        body = json.dumps({"method": method, "params": [params]}).encode()
        req = urllib.request.Request(self.url, data=body,
                                     headers={"Content-Type": "application/json"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode())
            err = None
        except (urllib.error.URLError, OSError, ValueError) as e:
            data, err = None, "%s: %s" % (type(e).__name__, e)
        self._last = time.monotonic()
        self.calls += 1
        res = (data or {}).get("result", {}) if isinstance(data, dict) else {}
        if res.get("status") == "error" and not err:
            err = "rpc error: %s" % res.get("error")
        self.raw(self.url, method, params, t0, res if not err else None, err)
        return res, err


def slim_server_info(res):
    info = res.get("info", {}) if res else {}
    vl = info.get("validated_ledger") or {}
    return {"server_state": info.get("server_state"),
            "build_version": info.get("build_version"),
            "complete_ledgers": info.get("complete_ledgers"),
            "validated_ledger": {"seq": vl.get("seq"), "hash": vl.get("hash"),
                                 "age": vl.get("age")}}


def ledger_header(rpc, seq, retries=0, retry_log=None):
    """Fetch one ledger header; retry up to `retries` times (each retry is logged)."""
    h, err = _ledger_header_once(rpc, seq)
    n = 0
    while err and n < retries:
        n += 1
        time.sleep(max(rpc.delay, 1.0))
        h, err2 = _ledger_header_once(rpc, seq)
        if retry_log is not None:
            retry_log.append({"seq": seq, "url": rpc.url, "first_error": err,
                              "attempt": n + 1, "recovered": err2 is None})
        err = err2
    return h, err


def _ledger_header_once(rpc, seq):
    res, err = rpc.call("ledger", {"ledger_index": seq, "transactions": False,
                                   "expand": False})
    if err:
        return None, err
    led = res.get("ledger") or {}
    h = res.get("ledger_hash") or led.get("ledger_hash") or led.get("hash")
    if not h:
        return None, "no ledger_hash in response"
    return {"seq": int(led.get("ledger_index", seq)), "hash": h,
            "parent_hash": led.get("parent_hash"), "validated": res.get("validated")}, None


# ---------------------------------------------------------------- run

def run(a):
    out_dir = a.out_dir or "ledger_history_%s" % time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    os.makedirs(out_dir, exist_ok=True)
    raw_path = os.path.join(out_dir, "raw_responses.jsonl")
    rawf = open(raw_path, "w")

    def raw(url, method, params, t0, res, err):
        if method == "server_info" and res is not None:
            res = slim_server_info(res)
        if method == "ledger" and res is not None:
            led = res.get("ledger") or {}
            res = {"ledger_hash": res.get("ledger_hash"), "validated": res.get("validated"),
                   "ledger": {k: led.get(k) for k in ("ledger_index", "ledger_hash",
                              "parent_hash", "close_time", "account_hash",
                              "transaction_hash")}}
        rawf.write(json.dumps({"t": round(t0, 3), "url": url, "method": method,
                               "params": params, "result": res, "error": err},
                              sort_keys=True) + "\n")

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    local = Rpc(a.local_url, a.timeout, a.delay, raw)
    rep = {"tool": "ledger_history_check.py", "version": VERSION, "started_utc": started,
           "settings": {"local_url": a.local_url, "public_url": a.public_url or None,
                        "ledgers": a.ledgers, "samples": a.samples,
                        "request_delay_s": a.delay, "timeout_s": a.timeout,
                        "retries": a.retries}}
    insufficient = []
    retry_log = []

    # 1. complete_ledgers
    li, err = local.call("server_info", {})
    if err:
        rawf.close()
        rep["error"] = "local server_info failed: " + err
        rep["exit_code"], rep["verdict"] = 2, "INCOMPLETE"
        return rep, out_dir, raw_path
    li = slim_server_info(li)
    lranges = parse_ranges(li["complete_ledgers"])
    lgaps = range_gaps(lranges)
    vseq = li["validated_ledger"]["seq"]
    rep["local"] = {"server_state": li["server_state"], "build_version": li["build_version"],
                    "complete_ledgers": li["complete_ledgers"],
                    "ranges": [list(r) for r in lranges],
                    "gaps": [list(g) for g in lgaps],
                    "gap_ledgers_total": sum(b - a + 1 for a, b in lgaps),
                    "held_ledgers_total": sum(b - a + 1 for a, b in lranges),
                    "validated_seq": vseq,
                    "validated_in_complete_ledgers": bool(vseq) and in_ranges(vseq, lranges)}

    public = None
    pranges = None
    if a.public_url:
        public = Rpc(a.public_url, a.timeout, a.delay, raw)
        pi, perr = public.call("server_info", {})
        if perr:
            rep["public"] = {"error": perr}
        else:
            pi = slim_server_info(pi)
            pranges = parse_ranges(pi["complete_ledgers"])
            rep["public"] = {"server_state": pi["server_state"],
                             "build_version": pi["build_version"],
                             "complete_ledgers": pi["complete_ledgers"],
                             "ranges": [list(r) for r in pranges],
                             "gaps": [list(g) for g in range_gaps(pranges)],
                             "validated_seq": pi["validated_ledger"]["seq"]}

    # 2. parent_hash chain, newest validated ledger downwards (window fixed at start)
    top = vseq
    floor = contiguous_floor(top, lranges) if top else None
    want_lo = top - a.ledgers + 1 if top else None
    if top is None or floor is None:
        insufficient.append("validated ledger not inside complete_ledgers")
        lo = None
    else:
        lo = max(want_lo, floor)
        if lo > want_lo:
            insufficient.append("asked for %d ledgers, local node holds only %d contiguous "
                                "below the validated ledger" % (a.ledgers, top - floor + 1))
    headers, fetch_err = [], []
    if lo is not None:
        for seq in range(lo, top + 1):
            h, e = ledger_header(local, seq, a.retries, retry_log)
            if e:
                fetch_err.append({"seq": seq, "error": e})
            else:
                headers.append(h)
    links, broken, jumps, notval = check_chain(headers)
    if fetch_err:
        insufficient.append("%d local ledger fetches failed" % len(fetch_err))
    rep["chain"] = {"window": [lo, top] if lo is not None else None,
                    "ledgers_fetched": len(headers), "links_checked": links,
                    "expected_links": (top - lo) if lo is not None else 0,
                    "broken_links": broken, "seq_jumps": [list(j) for j in jumps],
                    "not_validated": notval, "fetch_errors": fetch_err[:20]}

    # 3. public cross-check
    samples = []
    if public is None:
        rep["cross_check"] = {"status": "SKIPPED (no --public-url)"}
    elif lo is not None and headers:
        byseq = {h["seq"]: h["hash"] for h in headers}
        for seq in sample_indices(lo, top, a.samples):
            if seq not in byseq:
                continue
            pres = None
            if pranges is None or in_ranges(seq, pranges):
                ph, pe = ledger_header(public, seq, a.retries, retry_log)
                pres = ("ok", ph["hash"]) if ph else ("err", pe)
            st = classify_sample(seq, byseq[seq], pranges, pres)
            samples.append({"seq": seq, "local_hash": byseq[seq],
                            "public_hash": pres[1] if pres and pres[0] == "ok" else None,
                            "public_error": pres[1] if pres and pres[0] == "err" else None,
                            "status": st})
        counts = {}
        for s in samples:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        rep["cross_check"] = {"sampled": len(samples), "counts": counts, "samples": samples}
    else:
        rep["cross_check"] = {"status": "SKIPPED (no local window)"}

    rep["retries"] = retry_log
    rep["rpc_calls"] = {"local": local.calls, "public": public.calls if public else 0}
    rep["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rep["insufficient"] = insufficient
    code, word = verdict(lgaps, broken, jumps, notval, samples, insufficient)
    rep["exit_code"], rep["verdict"] = code, word
    rawf.close()
    return rep, out_dir, raw_path


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def print_human(rep, raw_path, rep_path):
    s = rep["settings"]
    print("ledger_history_check.py %s  started %s  finished %s" % (
        rep["version"], rep["started_utc"], rep.get("finished_utc", "-")))
    print("settings: ledgers=%s samples=%s request_delay_s=%s timeout_s=%s retries=%s" % (
        s["ledgers"], s["samples"], s["request_delay_s"], s["timeout_s"], s.get("retries")))
    if "error" in rep:
        print("ERROR:", rep["error"])
    L = rep.get("local", {})
    if L:
        print("\n[1] local complete_ledgers: %s  (state=%s, build=%s)" % (
            L["complete_ledgers"], L["server_state"], L["build_version"]))
        print("    ranges=%s  held=%d ledgers" % (L["ranges"], L["held_ledgers_total"]))
        print("    gaps: %s" % ("none" if not L["gaps"] else "%s (%d ledgers missing)" % (
            L["gaps"], L["gap_ledgers_total"])))
        print("    validated seq %s inside complete_ledgers: %s" % (
            L["validated_seq"], L["validated_in_complete_ledgers"]))
    P = rep.get("public")
    if P:
        if "error" in P:
            print("    public server_info: UNAVAILABLE (%s)" % P["error"])
        else:
            print("    public complete_ledgers: %s  gaps: %s" % (
                P["complete_ledgers"], P["gaps"] or "none"))
    C = rep.get("chain")
    if C:
        print("\n[2] parent_hash chain window %s: fetched %d ledgers, links checked %d/%d, "
              "broken %d, seq jumps %d, not validated %d, fetch errors %d" % (
                  C["window"], C["ledgers_fetched"], C["links_checked"], C["expected_links"],
                  len(C["broken_links"]), len(C["seq_jumps"]), len(C["not_validated"]),
                  len(C["fetch_errors"])))
        for b in C["broken_links"][:10]:
            print("    BROKEN at %(seq)s: parent_hash %(parent_hash)s != hash(%(prev_seq)s) "
                  "%(prev_hash)s" % b)
    X = rep.get("cross_check", {})
    print("\n[3] public cross-check:", X.get("status") or X.get("counts"))
    for smp in X.get("samples", []):
        print("    %-9s %-20s local %s  public %s" % (
            smp["seq"], smp["status"], smp["local_hash"][:16] + "…",
            (smp["public_hash"] or smp["public_error"] or "-")[:16] + "…"))
    print("\nrpc calls: local %d, public %d" % (rep.get("rpc_calls", {}).get("local", 0),
                                                rep.get("rpc_calls", {}).get("public", 0)))
    rl = rep.get("retries", [])
    if rl:
        print("retried fetches: %d (recovered %d): %s" % (
            len(rl), sum(1 for x in rl if x["recovered"]),
            ", ".join("%s %s" % (x["seq"], x["first_error"]) for x in rl[:10])))
    if rep.get("insufficient"):
        print("insufficient data: " + "; ".join(rep["insufficient"]))
    print("VERDICT: %s (exit %d)" % (rep["verdict"], rep["exit_code"]))
    print("\nfiles:")
    for p in (rep_path, raw_path):
        print("  %s  %s  %d bytes" % (sha256_file(p), p, os.path.getsize(p)))


# ---------------------------------------------------------------- self-test

def self_test():
    ok = 0
    fails = []

    def t(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    t("empty", parse_ranges("empty") == [])
    t("single", parse_ranges("42") == [(42, 42)])
    t("multi", parse_ranges("1-5,7,9-12") == [(1, 5), (7, 7), (9, 12)])
    t("merge adjacent", parse_ranges("1-5,6-8") == [(1, 8)])
    t("unsorted", parse_ranges("9-12,1-5") == [(1, 5), (9, 12)])
    t("gaps", range_gaps(parse_ranges("1-5,7,9-12")) == [(6, 6), (8, 8)])
    t("no gaps", range_gaps(parse_ranges("100-200")) == [])
    try:
        parse_ranges("5-1")
        t("reject reversed", False)
    except ValueError:
        t("reject reversed", True)
    t("floor", contiguous_floor(11, parse_ranges("1-5,9-12")) == 9)
    t("floor missing", contiguous_floor(7, parse_ranges("1-5,9-12")) is None)
    t("samples ends", sample_indices(100, 199, 5) == [100, 125, 150, 174, 199])
    t("samples small", sample_indices(5, 5, 3) == [5])

    def mk(n, start=1000):
        hs = []
        prev = "0" * 64
        for i in range(n):
            h = hashlib.sha256(("L%d" % (start + i)).encode()).hexdigest().upper()
            hs.append({"seq": start + i, "hash": h, "parent_hash": prev, "validated": True})
            prev = h
        return hs

    good = mk(50)
    links, br, jm, nv = check_chain(good)
    t("chain intact", links == 49 and not br and not jm and not nv)
    bad = [dict(h) for h in good]
    bad[20]["parent_hash"] = "F" * 64
    links, br, jm, nv = check_chain(bad)
    t("chain broken detected", len(br) == 1 and br[0]["seq"] == 1020)
    hole = good[:10] + good[11:]
    links, br, jm, nv = check_chain(hole)
    t("seq jump detected", jm == [(1009, 1011)] and links == 47)
    nvl = [dict(h) for h in good]
    nvl[3]["validated"] = False
    t("not validated detected", check_chain(nvl)[3] == [1003])

    pr = parse_ranges("1000-1040")
    t("match", classify_sample(1005, "ab", pr, ("ok", "AB")) == "MATCH")
    t("mismatch", classify_sample(1005, "ab", pr, ("ok", "CD")) == "MISMATCH")
    t("out of range", classify_sample(1045, "ab", pr, None) == "NOT_IN_PUBLIC_RANGE")
    t("unavailable", classify_sample(1005, "ab", pr, ("err", "timeout")) == "UNAVAILABLE")
    t("verdict pass", verdict([], [], [], [], [{"status": "MATCH"}], []) == (0, "PASS"))
    t("verdict gap", verdict([(6, 6)], [], [], [], [], [])[0] == 1)
    t("verdict mismatch", verdict([], [], [], [], [{"status": "MISMATCH"}], [])[0] == 1)
    t("verdict incomplete", verdict([], [], [], [], [{"status": "UNAVAILABLE"}], [])[0] == 2)
    t("verdict insufficient", verdict([], [], [], [], [], ["short"])[0] == 2)
    slim = slim_server_info({"info": {"pubkey_node": "n9SECRET", "hostid": "HOST",
                                      "complete_ledgers": "1-2", "server_state": "full",
                                      "validated_ledger": {"seq": 2, "hash": "X"}}})
    t("server_info redacted", "n9SECRET" not in json.dumps(slim) and
      "HOST" not in json.dumps(slim) and slim["complete_ledgers"] == "1-2")

    class FakeRpc:
        url, delay = "fake", 0.0
        def __init__(self, fails):
            self.left = fails
        def call(self, method, params):
            if self.left:
                self.left -= 1
                return {"status": "error", "error": "lgrNotFound"}, "rpc error: lgrNotFound"
            return {"ledger_hash": "AA", "validated": True,
                    "ledger": {"ledger_index": params["ledger_index"],
                               "parent_hash": "BB"}}, None
    _sleep = time.sleep
    time.sleep = lambda s: None
    try:
        log = []
        h, e = ledger_header(FakeRpc(1), 7, 1, log)
        t("retry recovers + logged", e is None and h["hash"] == "AA" and
          log == [{"seq": 7, "url": "fake", "first_error": "rpc error: lgrNotFound",
                   "attempt": 2, "recovered": True}])
        log = []
        h, e = ledger_header(FakeRpc(3), 7, 1, log)
        t("retry exhausted reported", h is None and e and len(log) == 1 and
          not log[0]["recovered"])
        h, e = ledger_header(FakeRpc(1), 7, 0, None)
        t("no retry when 0", h is None and e)
    finally:
        time.sleep = _sleep

    total = ok + len(fails)
    print("self-test: %d/%d passed" % (ok, total))
    for f in fails:
        print("  FAILED:", f)
    return 0 if not fails else 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="check the node")
    r.add_argument("--local-url", default="http://127.0.0.1:5005")
    r.add_argument("--public-url", default="https://rpc.testnet.postfiat.org")
    r.add_argument("--ledgers", type=int, default=200, help="ledgers to walk (default 200)")
    r.add_argument("--samples", type=int, default=5, help="hashes to cross-check (default 5)")
    r.add_argument("--delay", type=float, default=0.25,
                   help="seconds between RPC calls per endpoint (default 0.25)")
    r.add_argument("--timeout", type=float, default=10)
    r.add_argument("--retries", type=int, default=1,
                   help="retries per failed ledger fetch, logged in the report (default 1)")
    r.add_argument("--out-dir")
    r.add_argument("--json", action="store_true", help="print the report JSON instead")
    sub.add_parser("self-test", help="offline tests of parsing and checks")
    a = p.parse_args()
    if a.cmd == "self-test":
        sys.exit(self_test())
    if a.cmd != "run":
        p.print_help()
        sys.exit(2)
    if a.ledgers < 2 or a.samples < 0 or a.delay < 0:
        p.error("--ledgers must be >= 2, --samples >= 0, --delay >= 0")
    rep, out_dir, raw_path = run(a)
    rep_path = os.path.join(out_dir, "report.json")
    with open(rep_path, "w") as f:
        json.dump(rep, f, indent=2, sort_keys=True)
        f.write("\n")
    if a.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        print_human(rep, raw_path, rep_path)
    sys.exit(rep["exit_code"])


if __name__ == "__main__":
    main()
