#!/usr/bin/env python3
"""txfail.py: failed-transaction report from the validated ledgers a node holds.

Read-only. The only RPC method it calls is `ledger` (with transactions expanded).
Python 3.8+ standard library only.

  collect   read a range of validated ledgers and save one compact raw file
  report    write the Markdown report and result.json from a raw file
  check     regenerate both from the raw file and compare byte for byte
  selftest  constructed ledgers with hand-worked expected figures (no node needed)
"""
import argparse
import collections
import json
import statistics
import sys
import time
import urllib.request

VERSION = "txfail.py 1.1"
SCHEMA = "txfail-raw-1"
RIPPLE_EPOCH = 946684800  # ledger close times count seconds from 2000-01-01 UTC
OK = "tesSUCCESS"


# ---------------------------------------------------------------- collect

def rpc_ledger(url, index, timeout=20):
    """The one RPC call this tool makes."""
    body = json.dumps({"method": "ledger", "params": [
        {"ledger_index": index, "transactions": True, "expand": True}]}).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp).get("result", {})


def plan_range(top, last=None, first=None, to=None):
    """Which ledgers to read. `top` is the newest validated ledger."""
    hi = top if to is None else to
    if first is not None:
        lo = first
    else:
        lo = hi - (900 if last is None else last) + 1
    if lo < 1 or hi < lo:
        raise ValueError("empty ledger range %s-%s" % (lo, hi))
    return lo, hi


def make_labels(accounts, head=5, tail=3):
    """Shorten accounts to head..tail; lengthen the head until no two collide."""
    accounts = sorted(set(accounts))
    while True:
        lab = {a: (a if len(a) <= head + tail + 2 else a[:head] + ".." + a[-tail:])
               for a in accounts}
        if len(set(lab.values())) == len(accounts):
            return lab
        head += 1


def compact(results):
    """results: list of (requested index, `ledger` result). Returns the raw dict."""
    ledgers, missing, unvalidated = [], [], []
    for idx, res in results:
        if res.get("status") != "success" or "ledger" not in res:
            missing.append(idx)
            continue
        if res.get("validated") is not True:
            unvalidated.append(idx)
            continue
        led = res["ledger"]
        txs = []
        for t in led.get("transactions", []):
            meta = (t.get("metaData") or t.get("meta") or {}) if isinstance(t, dict) else {}
            if "TransactionResult" not in meta:
                raise ValueError("ledger %s: a transaction has no result; "
                                 "was `expand` honoured?" % idx)
            amt = t.get("Amount")
            txs.append({
                "n": meta.get("TransactionIndex"),
                "h": t.get("hash"),
                "t": t.get("TransactionType"),
                "a": t.get("Account"),
                "r": meta["TransactionResult"],
                "f": int(t.get("Fee", 0)),
                "s": t.get("Sequence"),
                "d": t.get("Destination"),
                "m": int(amt) if isinstance(amt, str) and amt.isdigit() else None,
            })
        txs.sort(key=lambda x: (x["n"] if isinstance(x["n"], int) else 1 << 30,
                                x["h"] or ""))
        ledgers.append({"i": int(led["ledger_index"]), "c": int(led["close_time"]),
                        "h": led.get("ledger_hash"), "tx": txs})
    ledgers.sort(key=lambda l: l["i"])
    lab = make_labels([t[k] for l in ledgers for t in l["tx"]
                       for k in ("a", "d") if t[k]])
    for l in ledgers:
        for t in l["tx"]:
            for k in ("a", "d"):
                if t[k]:
                    t[k] = lab[t[k]]
    return {"schema": SCHEMA, "labelled_accounts": len(lab),
            "missing": sorted(missing), "unvalidated": sorted(unvalidated),
            "ledgers": ledgers}


def collect(fetch, last=None, first=None, to=None, pause=0.0, now=time.time):
    """fetch(index) -> `ledger` result. Returns the raw dict with run details."""
    started = now()
    calls = 0
    if to is None:
        top = int(fetch("validated")["ledger"]["ledger_index"])
        calls += 1
    else:
        top = to
    lo, hi = plan_range(top, last, first, to)
    # Newest first, and stop at the first ledger the node does not hold: asking for
    # ledgers it has already deleted makes it log "Missing node" errors.
    results, stopped = [], None
    for idx in range(hi, lo - 1, -1):
        res = fetch(idx)
        calls += 1
        results.append((idx, res))
        if res.get("status") != "success":
            stopped = idx
            break
        if pause:
            time.sleep(pause)
    raw = compact(results)
    stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))
    raw["meta"] = {"tool": VERSION, "rpc_method": "ledger", "rpc_calls": calls,
                   "requested_first": lo, "requested_last": hi,
                   "stopped_at_not_found": stopped,
                   "started_utc": stamp(started), "finished_utc": stamp(now())}
    return raw


def dump_raw(raw):
    """One ledger per line, so the file diffs and greps well."""
    head = {k: raw[k] for k in raw if k != "ledgers"}
    out = json.dumps(head, sort_keys=True, separators=(",", ":"))[:-1]
    rows = [json.dumps(l, sort_keys=True, separators=(",", ":")) for l in raw["ledgers"]]
    return out + ',"ledgers":[\n' + ",\n".join(rows) + "\n]}\n"


# ---------------------------------------------------------------- analyse

def _spread(values):
    if not values:
        return None
    return {"min": min(values), "median": statistics.median(values), "max": max(values)}


def analyse(raw, bucket=100, top=10, repeat=3):
    led = raw["ledgers"]
    if not led:
        raise ValueError("the raw file holds no ledgers")
    txs = [(l, t) for l in led for t in l["tx"]]
    failed = [(l, t) for l, t in txs if t["r"] != OK]
    first, last = led[0]["i"], led[-1]["i"]
    span = led[-1]["c"] - led[0]["c"]
    a = {"settings": {"bucket_ledgers": bucket, "top_senders": top, "repeat_senders": repeat}}
    a["window"] = {
        "first_ledger": first, "last_ledger": last, "ledgers": len(led),
        "absent_in_range": (last - first + 1) - len(led),
        "missing": raw.get("missing", []), "unvalidated": raw.get("unvalidated", []),
        "close_first": led[0]["c"], "close_last": led[-1]["c"], "span_seconds": span,
        "ledgers_with_tx": sum(1 for l in led if l["tx"]),
        "ledgers_with_failed": sum(1 for l in led if any(t["r"] != OK for t in l["tx"])),
        "tx": len(txs), "failed": len(failed), "succeeded": len(txs) - len(failed),
        "fail_share": (len(failed) / len(txs)) if txs else None,
        "failed_per_hour": (len(failed) * 3600 / span) if span > 0 else None,
    }

    codes = collections.Counter(t["r"] for _, t in txs)
    a["results"] = [{"code": c, "count": n,
                     "fee_drops": sum(t["f"] for _, t in txs if t["r"] == c)}
                    for c, n in sorted(codes.items(), key=lambda kv: (-kv[1], kv[0]))]

    types = collections.Counter(t["t"] for _, t in txs)
    a["types"] = []
    for ty, n in sorted(types.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        by = collections.Counter(t["r"] for _, t in txs if t["t"] == ty)
        a["types"].append({"type": ty, "count": n, "failed": n - by.get(OK, 0),
                           "by_code": dict(sorted(by.items()))})

    ffees = [t["f"] for _, t in failed]
    total_fee = sum(t["f"] for _, t in txs)
    a["fees"] = {"total_drops": total_fee, "failed_drops": sum(ffees),
                 "succeeded_drops": total_fee - sum(ffees),
                 "failed_share": (sum(ffees) / total_fee) if total_fee else None,
                 "per_failed_tx": _spread(ffees)}

    send = {}
    for l, t in txs:
        s = send.setdefault(t["a"], {"sender": t["a"], "sent": 0, "failed": 0,
                                     "failed_fee_drops": 0, "first_failed_ledger": None,
                                     "last_failed_ledger": None, "codes": set()})
        s["sent"] += 1
        if t["r"] != OK:
            s["failed"] += 1
            s["failed_fee_drops"] += t["f"]
            s["codes"].add(t["r"])
            if s["first_failed_ledger"] is None:
                s["first_failed_ledger"] = l["i"]
            s["last_failed_ledger"] = l["i"]
    ranked = sorted((s for s in send.values() if s["failed"]),
                    key=lambda s: (-s["failed"], -s["sent"], str(s["sender"])))
    for s in ranked:
        s["codes"] = sorted(s["codes"])
    nfail = len(failed)
    a["senders"] = {
        "distinct": len(send), "with_failures": len(ranked),
        "top1_share_of_failures": (ranked[0]["failed"] / nfail) if nfail else None,
        "top3_share_of_failures": (sum(s["failed"] for s in ranked[:3]) / nfail) if nfail else None,
        "ranked": ranked[:top],
    }

    rows = {}
    for l in led:
        b = (l["i"] - first) // bucket
        r = rows.setdefault(b, {"from": first + b * bucket,
                                "to": min(first + (b + 1) * bucket - 1, last),
                                "ledgers": 0, "tx": 0, "failed": 0})
        r["ledgers"] += 1
        r["tx"] += len(l["tx"])
        r["failed"] += sum(1 for t in l["tx"] if t["r"] != OK)
    a["buckets"] = [rows[b] for b in sorted(rows)]

    a["repeat"] = []
    for s in ranked[:repeat]:
        if s["failed"] < 2:
            continue
        mine = [(l, t) for l, t in failed if t["a"] == s["sender"]]
        dest = collections.Counter(str(t["d"]) for _, t in mine)
        amts = collections.Counter(str(t["m"]) for _, t in mine)
        seqs = sorted(set(t["s"] for _, t in txs
                          if t["a"] == s["sender"] and isinstance(t["s"], int) and t["s"] > 0))
        pick = lambda c: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        a["repeat"].append({
            "sender": s["sender"], "failed": s["failed"],
            "ledger_gaps": _spread([mine[k + 1][0]["i"] - mine[k][0]["i"]
                                    for k in range(len(mine) - 1)]),
            "second_gaps": _spread([mine[k + 1][0]["c"] - mine[k][0]["c"]
                                    for k in range(len(mine) - 1)]),
            "distinct_destinations": len(dest),
            "top_destination": pick(dest)[0], "top_destination_count": pick(dest)[1],
            "distinct_amounts": len(amts),
            "top_amount": pick(amts)[0], "top_amount_count": pick(amts)[1],
            "sequence_first": seqs[0] if seqs else None,
            "sequence_last": seqs[-1] if seqs else None,
            "sequences_seen": len(seqs),
            "sequences_contiguous": bool(seqs) and seqs[-1] - seqs[0] + 1 == len(seqs),
        })
    a["takeaways"] = takeaways(a)
    return a


def pct(x):
    return "n/a" if x is None else "%.1f %%" % (x * 100)


def num(x):
    if x is None:
        return "n/a"
    if isinstance(x, float) and x != int(x):
        return "%.1f" % x
    return "{:,}".format(int(x))


def takeaways(a):
    """Each sentence is chosen by the figures, never fixed in advance."""
    w, out = a["window"], []
    if w["tx"] == 0:
        return ["No transactions in this window."]
    if w["failed"] == 0:
        return ["No failed transactions in this window (%s transactions, all %s)."
                % (num(w["tx"]), OK)]
    share = "%s of %s transactions, %s" % (num(w["failed"]), num(w["tx"]), pct(w["fail_share"]))
    if w["fail_share"] >= 0.5:
        out.append("Most transactions in this window failed (%s)." % share)
    else:
        out.append("A minority of transactions in this window failed (%s)." % share)
    s = a["senders"]
    if s["top1_share_of_failures"] >= 0.5:
        r = s["ranked"][0]
        out.append("One sender accounts for most of the failures: %s with %s of %s (%s)."
                   % (r["sender"], num(r["failed"]), num(w["failed"]),
                      pct(s["top1_share_of_failures"])))
    elif s["top3_share_of_failures"] >= 0.5:
        out.append("The three senders with the most failures account for %s of them; "
                   "no single sender has half." % pct(s["top3_share_of_failures"]))
    else:
        out.append("Failures are spread over %s senders; the three largest account for "
                   "only %s." % (num(s["with_failures"]), pct(s["top3_share_of_failures"])))
    fc = [r for r in a["results"] if r["code"] != OK][0]
    out.append("The most common failure code is %s (%s of %s failures, %s)."
               % (fc["code"], num(fc["count"]), num(w["failed"]),
                  pct(fc["count"] / w["failed"])))
    out.append("Failed transactions burned %s drops in fees (%s of all fees in the window)."
               % (num(a["fees"]["failed_drops"]), pct(a["fees"]["failed_share"])))
    return out


# ---------------------------------------------------------------- render

OPERATOR_NOTE = """## Operator note

What a failure in a validated ledger is: a result code that starts with `tec` means the
transaction was well formed and correctly signed, so the network included it in a ledger,
destroyed its fee and used up its sequence number, and then did nothing else. It is a
failure of the sender's request, not of the node. `tecUNFUNDED_PAYMENT`, for example, means
the sending account did not hold enough to pay the amount.

Appropriate responses:

- Treat the figures as load information. Check the load factor and the transaction queue
  with the tools you already run; a validator processes a failed transaction like any other.
- If one sender repeats the same failure at a steady pace, it is most likely an automated
  client with an empty or underfunded account. If it is yours, fund it or stop it. If you
  know who runs it, tell them. Otherwise pass this report to the Post Fiat team; the raw
  file lists the transaction hashes.
- Run the report again later to see whether the pattern persists before drawing conclusions
  from one window.

Not appropriate:

- Do not restart or reconfigure the validator because of failed transactions. Nothing in
  this report is a node fault.
- Do not try to block senders or filter transactions on a validator. A validator must apply
  the same rules as the rest of the network; one that judges transactions differently
  disagrees with the other validators and loses agreement.
- Do not change fee settings or votes on the strength of one window.
- Do not read these figures as missed validations or a consensus problem. The ledgers in
  the window closed and were validated.
"""


def utc(c):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(c + RIPPLE_EPOCH))


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def spread_text(s):
    return "n/a" if s is None else "%s / %s / %s" % (num(s["min"]), num(s["median"]), num(s["max"]))


def render(raw, a):
    w, m = a["window"], raw.get("meta", {})
    o = ["# Failed-transaction report", ""]
    o.append("Generated by `%s` from `raw.json`; do not edit by hand. Fees are in drops, the "
             "unit of the `Fee` field. Accounts are shortened." % m.get("tool", VERSION))
    o += ["", "## Summary", ""] + ["- " + t for t in a["takeaways"]]
    o += ["", "## Window", ""]
    o.append(table(["Item", "Value"], [
        ["Ledgers read", "%s (%s to %s)" % (num(w["ledgers"]), w["first_ledger"], w["last_ledger"])],
        ["Asked for", "%s to %s%s" % (
            m.get("requested_first", "n/a"), m.get("requested_last", "n/a"),
            "" if m.get("stopped_at_not_found") is None else
            "; stopped at %s, which the node no longer holds" % m["stopped_at_not_found"])],
        ["Ledgers between first and last not in the file", num(w["absent_in_range"])],
        ["Answered but not yet validated, left out", num(len(w["unvalidated"]))],
        ["Close time of first and last ledger (UTC)", "%s to %s" % (utc(w["close_first"]), utc(w["close_last"]))],
        ["Span", "%s s" % num(w["span_seconds"])],
        ["Read from the node (UTC)", "%s to %s, %s `%s` calls" % (
            m.get("started_utc", "n/a"), m.get("finished_utc", "n/a"),
            num(m.get("rpc_calls")), m.get("rpc_method", "ledger"))],
        ["Ledgers with transactions", num(w["ledgers_with_tx"])],
        ["Ledgers with a failed transaction", num(w["ledgers_with_failed"])],
        ["Transactions", num(w["tx"])],
        ["Failed (any result other than `%s`)" % OK, "%s (%s)" % (num(w["failed"]), pct(w["fail_share"]))],
        ["Failed per hour", num(round(w["failed_per_hour"], 1)) if w["failed_per_hour"] is not None else "n/a"],
        ["Sending accounts", "%s, of which %s had a failure" % (
            num(a["senders"]["distinct"]), num(a["senders"]["with_failures"]))],
    ]))
    o += ["", "## By result code", ""]
    o.append(table(["Result", "Transactions", "Share", "Fees (drops)"], [
        ["`%s`" % r["code"], num(r["count"]), pct(r["count"] / w["tx"]), num(r["fee_drops"])]
        for r in a["results"]]))
    o += ["", "## By transaction type", ""]
    o.append(table(["Type", "Transactions", "Failed", "Failed share", "Results"], [
        ["`%s`" % t["type"], num(t["count"]), num(t["failed"]), pct(t["failed"] / t["count"]),
         ", ".join("%s %s" % (c, n) for c, n in t["by_code"].items())] for t in a["types"]]))
    f = a["fees"]
    o += ["", "## Fees", ""]
    o.append(table(["Item", "Drops"], [
        ["All transactions", num(f["total_drops"])],
        ["Failed transactions (burned for nothing)", "%s (%s)" % (num(f["failed_drops"]), pct(f["failed_share"]))],
        ["Successful transactions", num(f["succeeded_drops"])],
        ["Fee per failed transaction, min / median / max", spread_text(f["per_failed_tx"])],
    ]))
    s = a["senders"]
    o += ["", "## Senders with failures", ""]
    if s["ranked"]:
        o.append("Top %s of %s by failed transactions. The largest has %s of all failures, "
                 "the three largest %s." % (len(s["ranked"]), s["with_failures"],
                                            pct(s["top1_share_of_failures"]),
                                            pct(s["top3_share_of_failures"])))
        o.append("")
        o.append(table(["Sender", "Sent", "Failed", "Failed share", "Fees burned (drops)",
                        "First and last failed ledger", "Codes"], [
            ["`%s`" % r["sender"], num(r["sent"]), num(r["failed"]), pct(r["failed"] / r["sent"]),
             num(r["failed_fee_drops"]), "%s to %s" % (r["first_failed_ledger"], r["last_failed_ledger"]),
             ", ".join(r["codes"])] for r in s["ranked"]]))
    else:
        o.append("None.")
    o += ["", "## Spread over time", ""]
    o.append("Blocks of %s ledgers, counted from the first ledger read." % a["settings"]["bucket_ledgers"])
    o.append("")
    o.append(table(["Ledgers", "Ledgers read", "Transactions", "Failed", "Failed share"], [
        ["%s to %s" % (b["from"], b["to"]), num(b["ledgers"]), num(b["tx"]), num(b["failed"]),
         pct(b["failed"] / b["tx"]) if b["tx"] else "n/a"] for b in a["buckets"]]))
    o += ["", "## Repeat pattern of the top failing senders", ""]
    if a["repeat"]:
        o.append("Gaps are between one failed transaction of the sender and its next, as "
                 "min / median / max. Sequence numbers cover all of the sender's "
                 "transactions in the window, failed or not.")
        o.append("")
        o.append(table(["Sender", "Failed", "Gap in ledgers", "Gap in seconds",
                        "Destinations (most used)", "Amounts in drops (most used)",
                        "Sequence numbers"], [
            ["`%s`" % r["sender"], num(r["failed"]), spread_text(r["ledger_gaps"]),
             spread_text(r["second_gaps"]),
             "%s (`%s` %s times)" % (r["distinct_destinations"], r["top_destination"], r["top_destination_count"]),
             "%s (%s, %s times)" % (r["distinct_amounts"],
                                    num(int(r["top_amount"])) if r["top_amount"].isdigit() else "not a plain amount",
                                    r["top_amount_count"]),
             "%s to %s, %s seen, %s" % (r["sequence_first"], r["sequence_last"], r["sequences_seen"],
                                        "no gaps" if r["sequences_contiguous"] else "with gaps")]
            for r in a["repeat"]]))
    else:
        o.append("No sender failed twice in this window.")
    o += ["", OPERATOR_NOTE]
    return "\n".join(o)


def outputs(raw, bucket, top, repeat):
    a = analyse(raw, bucket, top, repeat)
    return render(raw, a), json.dumps(a, sort_keys=True, indent=1) + "\n"


# ---------------------------------------------------------------- self-test

def _tx(n, acct, ty, res, fee, seq, dest=None, amt=None):
    t = {"Account": acct, "TransactionType": ty, "Fee": str(fee), "Sequence": seq,
         "hash": "%064X" % (seq * 1000 + fee), "SigningPubKey": "00", "TxnSignature": "00",
         "metaData": {"TransactionIndex": n, "TransactionResult": res, "AffectedNodes": []}}
    if dest:
        t["Destination"] = dest
    if amt is not None:
        t["Amount"] = amt
    return t


def _fixture():
    bot, alice, carol = ("rBotBotBotBotBotBotBotBotBot111", "rAliceAliceAliceAliceAlice2222",
                         "rCarolCarolCarolCarolCarol3333")
    d1, d2 = "rDestOneDestOneDestOneDest4444", "rDestTwoDestTwoDestTwoDest5555"
    un, pay = "tecUNFUNDED_PAYMENT", "Payment"
    book = {
        1000: [_tx(0, bot, pay, un, 10, 50, d1, "1000000")],
        1001: [_tx(1, bot, pay, un, 10, 51, d1, "1000000"),      # given out of order on purpose
               _tx(0, alice, pay, OK, 12, 7, d2, "500")],
        1002: [],
        1003: [_tx(0, bot, pay, un, 10, 52, d1, "1000000")],
        1004: [_tx(0, carol, "NFTokenMint", OK, 15, 3)],
        1006: [_tx(0, bot, pay, un, 20, 53, d2, "2000000"),
               _tx(1, carol, "NFTokenBurn", "tecNO_ENTRY", 15, 4)],
        1007: [],
        1008: [_tx(0, alice, pay, "tecPATH_DRY", 12, 8, d1,
                   {"currency": "USD", "issuer": d2, "value": "1"})],
        1009: [_tx(0, bot, pay, OK, 10, 54, d1, "5")],
        1010: [_tx(0, bot, pay, un, 10, 56, d1, "1000000")],
        1011: [],
    }

    asked = []

    def fetch(idx):
        asked.append(idx)
        if idx == "validated":
            idx = 1011
        if idx < 1000:                            # 999 and older are no longer held
            return {"status": "error", "error": "lgrNotFound"}
        if idx == 1005:                           # answered, but not validated
            return {"status": "success", "validated": False,
                    "ledger": {"ledger_index": "1005", "close_time": 800000015, "transactions": []}}
        return {"status": "success", "validated": idx != 1011,   # 1011 is not validated yet
                "ledger": {"ledger_index": str(idx), "close_time": 800000000 + (idx - 1000) * 3,
                           "ledger_hash": "%064X" % idx, "transactions": book[idx]}}
    return fetch, asked


def _mini(fail_by_sender, successes):
    """A raw file with len(fail_by_sender) failing senders and one successful sender."""
    txs, seq = [], 1
    for k, n in enumerate(fail_by_sender):
        for _ in range(n):
            txs.append({"n": len(txs), "h": "%064X" % seq, "t": "Payment", "a": "rS%02d" % k,
                        "r": "tecUNFUNDED_PAYMENT", "f": 10, "s": seq, "d": "rD", "m": 1})
            seq += 1
    for _ in range(successes):
        txs.append({"n": len(txs), "h": "%064X" % seq, "t": "Payment", "a": "rGood",
                    "r": OK, "f": 10, "s": seq, "d": "rD", "m": 1})
        seq += 1
    return {"schema": SCHEMA, "missing": [], "unvalidated": [],
            "ledgers": [{"i": 1, "c": 100, "h": "00", "tx": txs}, {"i": 2, "c": 103, "h": "01", "tx": []}]}


def selftest():
    checks = []

    def eq(name, got, want):
        checks.append((name, got == want, got, want))

    ticks = iter([1000.0, 1009.0])
    try:
        fetch, asked = _fixture()
        raw = collect(fetch, last=14, now=lambda: next(ticks))
        a = analyse(raw, bucket=4, top=10, repeat=3)
        w = a["window"]
        eq("C01 requested range from --last", (raw["meta"]["requested_first"], raw["meta"]["requested_last"]), (998, 1011))
        eq("C02 rpc calls counted", raw["meta"]["rpc_calls"], 14)
        eq("C03 stops at the first ledger not held", (raw["missing"], raw["meta"]["stopped_at_not_found"]), ([999], 999))
        eq("C04 unvalidated ledgers left out", raw["unvalidated"], [1005, 1011])
        eq("C10 reads newest first and never asks below the stop", asked, ["validated"] + list(range(1011, 998, -1)))
        eq("C05 accounts shortened", sorted(set(t["a"] for l in raw["ledgers"] for t in l["tx"])),
           ["rAlic..222", "rBotB..111", "rCaro..333"])
        eq("C06 no full account in raw", "rBotBotBot" in dump_raw(raw), False)
        eq("C07 transactions ordered by index", [t["a"] for t in raw["ledgers"][1]["tx"]], ["rAlic..222", "rBotB..111"])
        eq("C08 non-drops amount stored as null", raw["ledgers"][7]["tx"][0]["m"], None)
        eq("C09 run times", (raw["meta"]["started_utc"], raw["meta"]["finished_utc"]),
           ("1970-01-01 00:16:40", "1970-01-01 00:16:49"))
        eq("W01 ledgers / first / last", (w["ledgers"], w["first_ledger"], w["last_ledger"]), (10, 1000, 1010))
        eq("W02 absent in range", w["absent_in_range"], 1)
        eq("W03 span seconds", w["span_seconds"], 30)
        eq("W04 ledgers with tx / with failed", (w["ledgers_with_tx"], w["ledgers_with_failed"]), (8, 6))
        eq("W05 tx / failed / succeeded", (w["tx"], w["failed"], w["succeeded"]), (10, 7, 3))
        eq("W06 fail share", pct(w["fail_share"]), "70.0 %")
        eq("W07 failed per hour", w["failed_per_hour"], 840.0)
        eq("R01 result codes in order", [(r["code"], r["count"], r["fee_drops"]) for r in a["results"]],
           [("tecUNFUNDED_PAYMENT", 5, 60), (OK, 3, 37), ("tecNO_ENTRY", 1, 15), ("tecPATH_DRY", 1, 12)])
        eq("T01 types", [(t["type"], t["count"], t["failed"]) for t in a["types"]],
           [("Payment", 8, 6), ("NFTokenBurn", 1, 1), ("NFTokenMint", 1, 0)])
        eq("T02 payment results", a["types"][0]["by_code"], {"tecPATH_DRY": 1, "tecUNFUNDED_PAYMENT": 5, OK: 2})
        f = a["fees"]
        eq("F01 fees total / failed / succeeded", (f["total_drops"], f["failed_drops"], f["succeeded_drops"]), (124, 87, 37))
        eq("F02 failed fee share", pct(f["failed_share"]), "70.2 %")
        eq("F03 fee per failed tx", spread_text(f["per_failed_tx"]), "10 / 10 / 20")
        s = a["senders"]
        eq("S01 senders distinct / failing", (s["distinct"], s["with_failures"]), (3, 3))
        eq("S02 ranking", [(r["sender"], r["sent"], r["failed"], r["failed_fee_drops"]) for r in s["ranked"]],
           [("rBotB..111", 6, 5, 60), ("rAlic..222", 2, 1, 12), ("rCaro..333", 2, 1, 15)])
        eq("S03 first / last failed ledger of top sender", (s["ranked"][0]["first_failed_ledger"], s["ranked"][0]["last_failed_ledger"]), (1000, 1010))
        eq("S04 top-1 and top-3 share", (pct(s["top1_share_of_failures"]), pct(s["top3_share_of_failures"])), ("71.4 %", "100.0 %"))
        eq("S05 codes of top sender", s["ranked"][0]["codes"], ["tecUNFUNDED_PAYMENT"])
        eq("B01 buckets", [(b["from"], b["to"], b["ledgers"], b["tx"], b["failed"]) for b in a["buckets"]],
           [(1000, 1003, 4, 4, 3), (1004, 1007, 3, 3, 2), (1008, 1010, 3, 3, 2)])
        eq("P01 only senders with two failures get a repeat row", [r["sender"] for r in a["repeat"]], ["rBotB..111"])
        r = a["repeat"][0]
        eq("P02 ledger gaps", spread_text(r["ledger_gaps"]), "1 / 2.5 / 4")
        eq("P03 second gaps", spread_text(r["second_gaps"]), "3 / 7.5 / 12")
        eq("P04 destinations", (r["distinct_destinations"], r["top_destination"], r["top_destination_count"]), (2, "rDest..444", 4))
        eq("P05 amounts", (r["distinct_amounts"], r["top_amount"], r["top_amount_count"]), (2, "1000000", 4))
        eq("P06 sequences", (r["sequence_first"], r["sequence_last"], r["sequences_seen"], r["sequences_contiguous"]), (50, 56, 6, False))
        eq("K01 takeaway: most failed", a["takeaways"][0], "Most transactions in this window failed (7 of 10 transactions, 70.0 %).")
        eq("K02 takeaway: one sender", a["takeaways"][1], "One sender accounts for most of the failures: rBotB..111 with 5 of 7 (71.4 %).")
        eq("K03 takeaway: code", a["takeaways"][2], "The most common failure code is tecUNFUNDED_PAYMENT (5 of 7 failures, 71.4 %).")
        eq("K04 takeaway: fees", a["takeaways"][3], "Failed transactions burned 87 drops in fees (70.2 % of all fees in the window).")
        k = analyse(_mini([1], 3))["takeaways"]
        eq("K05 minority branch", k[0], "A minority of transactions in this window failed (1 of 4 transactions, 25.0 %).")
        k = analyse(_mini([1, 1, 1, 1], 6))["takeaways"]
        eq("K06 three-sender branch", k[1], "The three senders with the most failures account for 75.0 % of them; no single sender has half.")
        k = analyse(_mini([1] * 7, 0))["takeaways"]
        eq("K07 spread branch", k[1], "Failures are spread over 7 senders; the three largest account for only 42.9 %.")
        eq("K08 no failures", analyse(_mini([], 2))["takeaways"], ["No failed transactions in this window (2 transactions, all tesSUCCESS)."])
        eq("K09 no transactions", analyse(_mini([], 0))["takeaways"], ["No transactions in this window."])
        eq("K10 repeat row needs two failures", analyse(_mini([1], 3))["repeat"], [])
        eq("K11 contiguous sequences", analyse(_mini([3], 0))["repeat"][0]["sequences_contiguous"], True)
        lab = make_labels(["rSAMEaXXXXXXXXXXXXXXXXXXXXXend", "rSAMEbXXXXXXXXXXXXXXXXXXXXXend", "rOtherXXXXXXXXXXXXXXXXXXXXXzzz"])
        eq("L01 colliding labels are lengthened", sorted(lab.values()), ["rOther..zzz", "rSAMEa..end", "rSAMEb..end"])
        eq("L02 range from --first/--to", plan_range(500, first=10, to=20), (10, 20))
        eq("L03 default range is 900 ledgers", plan_range(5000), (4101, 5000))
        md1, js1 = outputs(raw, 4, 10, 3)
        md2, js2 = outputs(json.loads(dump_raw(raw)), 4, 10, 3)
        eq("D01 report identical after a save and reload", (md1, js1), (md2, js2))
        eq("D02 report names the top sender", "| `rBotB..111` | 6 | 5 | 83.3 % | 60 | 1000 to 1010 | tecUNFUNDED_PAYMENT |" in md1, True)
        eq("D03 report has the operator note", "## Operator note" in md1, True)
        try:
            compact([(1, {"status": "success", "validated": True,
                          "ledger": {"ledger_index": "1", "close_time": 1, "transactions": ["ABCD"]}})])
            eq("E01 unexpanded transactions are refused", "accepted", "ValueError")
        except ValueError:
            eq("E01 unexpanded transactions are refused", "ValueError", "ValueError")
    except Exception as e:                        # report instead of stopping with a traceback
        eq("X00 self-test ran to the end", "%s: %s" % (type(e).__name__, e), "no exception")
    bad = 0
    for name, ok, got, want in checks:
        print("%s  %s" % ("PASS" if ok else "FAIL", name))
        if not ok:
            bad += 1
            print("      got:  %r\n      want: %r" % (got, want))
    print("selftest: %d checks, %d failed" % (len(checks), bad))
    return 1 if bad else 0


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="read validated ledgers and save raw.json")
    c.add_argument("--rpc-url", default="http://localhost:5005")
    c.add_argument("--last", type=int, help="newest N validated ledgers (default 900)")
    c.add_argument("--first", type=int)
    c.add_argument("--to", type=int)
    c.add_argument("--pause", type=float, default=0.0, help="seconds between calls")
    c.add_argument("--out", default="raw.json")
    for name in ("report", "check"):
        r = sub.add_parser(name)
        r.add_argument("--raw", default="raw.json")
        r.add_argument("--md", default="REPORT.md")
        r.add_argument("--json", default="result.json")
        r.add_argument("--bucket", type=int, default=100)
        r.add_argument("--top", type=int, default=10)
        r.add_argument("--repeat", type=int, default=3)
    sub.add_parser("selftest")
    args = p.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "collect":
        raw = collect(lambda idx: rpc_ledger(args.rpc_url, idx), args.last, args.first,
                      args.to, args.pause)
        with open(args.out, "w") as fh:
            fh.write(dump_raw(raw))
        n = sum(len(l["tx"]) for l in raw["ledgers"])
        print("collect: %d ledgers (%d to %d), %d transactions, %d not found, %d not validated, "
              "%d rpc calls -> %s" % (len(raw["ledgers"]), raw["meta"]["requested_first"],
                                      raw["meta"]["requested_last"], n, len(raw["missing"]),
                                      len(raw["unvalidated"]), raw["meta"]["rpc_calls"], args.out))
        return 0
    with open(args.raw) as fh:
        raw = json.load(fh)
    if raw.get("schema") != SCHEMA:
        print("not a %s file: %s" % (SCHEMA, args.raw))
        return 2
    md, js = outputs(raw, args.bucket, args.top, args.repeat)
    if args.cmd == "report":
        with open(args.md, "w") as fh:
            fh.write(md)
        with open(args.json, "w") as fh:
            fh.write(js)
        print("report: wrote %s and %s" % (args.md, args.json))
        return 0
    bad = 0
    for path, want in ((args.md, md), (args.json, js)):
        with open(path) as fh:
            same = fh.read() == want
        print("check: %s %s" % (path, "matches a fresh run" if same else "DIFFERS from a fresh run"))
        bad += 0 if same else 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
