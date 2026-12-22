#!/usr/bin/env python3
"""census.py: census of one validated ledger's state, with a supply check.

Read-only. The only RPC methods it calls are `ledger` and `ledger_data`.
Python 3.8+ standard library only.

  collect   page through ledger_data for one pinned ledger and save a compact raw file
  fees      read the headers and transaction fees of a ledger range (newest first)
  report    write REPORT.md and result.json from one raw file (or two, plus a fees file)
  check     regenerate both from the saved inputs and compare byte for byte
  selftest  constructed ledgers with hand-worked expected figures (no node needed)

Account addresses never reach the raw file: collect shortens them on the host.
"""
import argparse
import collections
import hashlib
import json
import sys
import time
import urllib.request

VERSION = "census.py 1.0"
RAW_SCHEMA = "census-raw-1"
FEES_SCHEMA = "census-fees-1"
RIPPLE_EPOCH = 946684800  # ledger close times count seconds from 2000-01-01 UTC
B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
B58_SHA256 = "40df8eb9aead2806b2050b2b68a09b36500485fff59030b4d616d20644a2cacd"
LSF_LOW_RESERVE = 0x00010000
LSF_HIGH_RESERVE = 0x00020000
LSF_ONE_OWNER_COUNT = 0x00010000
# Entry types that no account pays a reserve for.
NOT_OWNED = ("AccountRoot", "Amendments", "DirectoryNode", "FeeSettings",
             "LedgerHashes", "NegativeUNL")


# ---------------------------------------------------------------- addresses

def sha512half(data):
    return hashlib.sha512(data).digest()[:32]


def b58encode(raw):
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return B58[0] * pad + out


def b58decode(text):
    n = 0
    for ch in text:
        n = n * 58 + B58.find(ch)
        if B58.find(ch) < 0:
            raise ValueError("not base58: %r" % ch)
    pad = len(text) - len(text.lstrip(B58[0]))
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\x00" * pad + body


def account_from_id(account_id):
    """20-byte account ID -> classic address."""
    raw = b"\x00" + account_id
    return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])


def id_from_account(address):
    """Classic address -> 20-byte account ID (checksum verified)."""
    raw = b58decode(address)
    if len(raw) != 25 or raw[0] != 0:
        raise ValueError("not an account address")
    if hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4] != raw[21:]:
        raise ValueError("bad checksum")
    return raw[1:21]


def account_root_index(account_id):
    """Ledger index of an AccountRoot: first half of SHA-512 of 0x0061 + account ID."""
    return sha512half(b"\x00\x61" + account_id).hex().upper()


def make_labels(accounts, head=5, tail=3):
    """Shorten accounts to head..tail; lengthen the head until no two collide."""
    accounts = sorted(set(accounts))
    while True:
        lab = {a: (a if len(a) <= head + tail + 2 else a[:head] + ".." + a[-tail:])
               for a in accounts}
        if len(set(lab.values())) == len(accounts):
            return lab
        head += 1


# ---------------------------------------------------------------- collect

def rpc(url, method, params, timeout=30):
    body = json.dumps({"method": method, "params": [params]}).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp).get("result", {})


def fetch_state(call, selector, limit=2048, max_pages=100000):
    """Header and every state object of one ledger. `call(method, params)` does the RPC.

    The header is read first and every ledger_data page is asked for by its hash,
    so all pages come from the same ledger."""
    hdr = call("ledger", dict(selector))
    if hdr.get("status") != "success":
        raise RuntimeError("ledger: %s" % hdr.get("error", "no result"))
    if hdr.get("validated") is not True:
        raise RuntimeError("ledger is not validated")
    ledger = hdr["ledger"]
    state, marker, pages = [], None, 0
    while True:
        params = {"ledger_hash": ledger["ledger_hash"], "limit": limit}
        if marker:
            params["marker"] = marker
        res = call("ledger_data", params)
        if res.get("status") != "success":
            raise RuntimeError("ledger_data: %s" % res.get("error", "no result"))
        pages += 1
        state.extend(res.get("state", []))
        marker = res.get("marker")
        if not marker:
            break
        if pages >= max_pages:
            raise RuntimeError("more than %d pages" % max_pages)
    return {"ledger": ledger, "pages": pages, "state": state}


def owners_of(obj):
    """Accounts whose OwnerCount this entry adds to: list of (address, units, rule)."""
    t = obj["LedgerEntryType"]
    if t in NOT_OWNED:
        return []
    if t == "RippleState":
        out = []
        if obj.get("Flags", 0) & LSF_LOW_RESERVE:
            out.append((obj["LowLimit"]["issuer"], 1, "trust line, low side reserve flag"))
        if obj.get("Flags", 0) & LSF_HIGH_RESERVE:
            out.append((obj["HighLimit"]["issuer"], 1, "trust line, high side reserve flag"))
        return out
    if t == "NFTokenPage":
        owner = account_from_id(bytes.fromhex(obj["index"][:40]))
        return [(owner, 1, "NFT page, owner from the first 20 bytes of its index")]
    if t == "SignerList":
        if obj.get("Flags", 0) & LSF_ONE_OWNER_COUNT:
            return [(obj["Owner"], 1, "signer list with the one-owner-count flag")]
        return [(obj["Owner"], 2 + len(obj.get("SignerEntries", [])),
                 "signer list without the flag: 2 + entries")]
    if t in ("Offer", "NFTokenOffer", "Escrow", "PayChannel", "Check", "Ticket",
             "DepositPreauth"):
        field = "Owner" if "Owner" in obj and "Account" not in obj else "Account"
        return [(obj[field], 1, "%s field of %s" % (field, t))]
    for field in ("Account", "Owner"):
        if isinstance(obj.get(field), str):
            return [(obj[field], 1, "generic rule: %s field (type not known to the tool)"
                     % field)]
    return []


def locked_drops(obj):
    """Native coins held by the entry itself rather than by an account."""
    t = obj["LedgerEntryType"]
    amount = obj.get("Amount")
    if t == "Escrow" and isinstance(amount, str):
        return int(amount)
    if t == "PayChannel" and isinstance(amount, str):
        return int(amount) - int(obj.get("Balance", "0"))
    return 0


def opaque_id(index):
    """Stable short key for an entry that does not give away an account ID."""
    return hashlib.sha256(index.encode()).hexdigest()[:16]


def content_hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def compact(dump, collected_utc):
    """Full state objects -> the compact raw file (no full addresses)."""
    ledger, state = dump["ledger"], dump["state"]
    indexes = set(o["index"] for o in state)
    if len(indexes) != len(state):
        raise RuntimeError("an entry index appears twice")
    addresses = set()
    owned = {}
    for o in state:
        if o["LedgerEntryType"] == "AccountRoot":
            addresses.add(o["Account"])
        owned[o["index"]] = owners_of(o)
        for acct, _, _ in owned[o["index"]]:
            addresses.add(acct)
        if o["LedgerEntryType"] == "DirectoryNode" and "Owner" in o:
            addresses.add(o["Owner"])
    label = make_labels(addresses)
    index_bad = 0
    rows = []
    for o in sorted(state, key=lambda x: opaque_id(x["index"])):
        t = o["LedgerEntryType"]
        row = {"t": t, "id": opaque_id(o["index"]), "h": content_hash(o)}
        if t == "AccountRoot":
            if account_root_index(id_from_account(o["Account"])) != o["index"]:
                index_bad += 1
            row.update(a=label[o["Account"]], bal=o["Balance"],
                       oc=o.get("OwnerCount", 0), seq=o.get("Sequence", 0))
        elif t == "DirectoryNode":
            entries = o.get("Indexes", [])
            row.update(n=len(entries),
                       missing=sum(1 for i in entries if i not in indexes),
                       owner=label[o["Owner"]] if "Owner" in o else None)
        elif t == "FeeSettings":
            row.update(
                reserve_base=str(o.get("ReserveBaseDrops", o.get("ReserveBase", 0))),
                reserve_inc=str(o.get("ReserveIncrementDrops",
                                      o.get("ReserveIncrement", 0))))
        else:
            row["own"] = [[label[a], n, rule] for a, n, rule in owned[o["index"]]]
            drops = locked_drops(o)
            if drops:
                row["locked"] = str(drops)
        rows.append(row)
    if len(set(r["id"] for r in rows)) != len(rows):
        raise RuntimeError("two entries share a short id")
    return {
        "schema": RAW_SCHEMA, "tool": VERSION, "collected_utc": collected_utc,
        "ledger": {k: ledger[k] for k in ("ledger_index", "ledger_hash", "parent_hash",
                                           "account_hash", "total_coins", "close_time")},
        "pages": dump["pages"], "account_index_mismatches": index_bad, "objects": rows}


def fee_row(res):
    """One compact row from a `ledger` reply with transactions expanded."""
    led = res["ledger"]
    txs = led.get("transactions", [])
    return [int(led["ledger_index"]), led["ledger_hash"], led["parent_hash"],
            led["total_coins"], len(txs), str(sum(int(t.get("Fee", "0")) for t in txs))]


def collect_fees(call, first, last):
    """Rows for ledgers first..last, read newest first. Stops at the first ledger
    the node does not hold and says so, instead of asking for older ones."""
    rows, stopped = [], None
    for index in range(last, first - 1, -1):
        res = call("ledger", {"ledger_index": index, "transactions": True, "expand": True})
        if res.get("status") != "success" or res.get("validated") is not True:
            stopped = {"ledger_index": index, "error": res.get("error", "not validated")}
            break
        rows.append(fee_row(res))
    rows.reverse()
    return {"schema": FEES_SCHEMA, "tool": VERSION, "first": first, "last": last,
            "stopped": stopped, "rows": rows}


# ---------------------------------------------------------------- analysis

def coins(drops):
    drops = int(drops)
    sign = "-" if drops < 0 else ""
    drops = abs(drops)
    return "%s%s.%06d" % (sign, format(drops // 10**6, ","), drops % 10**6)


def pct(part, whole):
    """Percentage with four decimals, rounded down, in integer arithmetic."""
    if whole == 0:
        return "n/a"
    v = part * 10**6 // whole
    return "%d.%04d %%" % (v // 10**4, v % 10**4)


def utc(close_time):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(close_time) + RIPPLE_EPOCH))


BUCKETS = [("below 1", 0, 10**6), ("1 to 10", 10**6, 10**7), ("10 to 100", 10**7, 10**8),
           ("100 to 1,000", 10**8, 10**9), ("1,000 to 10,000", 10**9, 10**10),
           ("10,000 to 100,000", 10**10, 10**11), ("100,000 to 1 million", 10**11, 10**12),
           ("1 million and more", 10**12, None)]


def analyse(raw, initial_drops, near_drops, top_n=10):
    objs = raw["objects"]
    led = raw["ledger"]
    by_type = collections.Counter(o["t"] for o in objs)
    accounts = [o for o in objs if o["t"] == "AccountRoot"]
    bal_sum = sum(int(a["bal"]) for a in accounts)
    locked = collections.Counter()
    for o in objs:
        if "locked" in o:
            locked[o["t"]] += int(o["locked"])
    state_sum = bal_sum + sum(locked.values())
    total = int(led["total_coins"])

    # owner counts
    found = collections.Counter()
    by_rule = collections.Counter()
    owned_by_type = collections.Counter()
    for o in objs:
        for acct, units, rule in o.get("own", []):
            found[acct] += units
            by_rule[rule] += units
            owned_by_type[o["t"]] += units
    known = set(a["a"] for a in accounts)
    mismatched = []
    for a in sorted(accounts, key=lambda x: x["a"]):
        if a["oc"] != found.get(a["a"], 0):
            mismatched.append({"account": a["a"], "owner_count": a["oc"],
                               "entries_found": found.get(a["a"], 0)})
    orphans = sorted(k for k in found if k not in known)

    # directories
    dirs = [o for o in objs if o["t"] == "DirectoryNode"]
    owner_dirs = [d for d in dirs if d.get("owner")]

    # reserve
    fee = [o for o in objs if o["t"] == "FeeSettings"]
    base = int(fee[0]["reserve_base"]) if fee else 0
    inc = int(fee[0]["reserve_inc"]) if fee else 0
    below = near = 0
    for a in accounts:
        spare = int(a["bal"]) - (base + inc * a["oc"])
        if spare < 0:
            below += 1
        elif spare < near_drops:
            near += 1

    # distribution
    bals = sorted(int(a["bal"]) for a in accounts)
    n = len(bals)
    if n == 0:
        median = 0
    elif n % 2:
        median = bals[n // 2]
    else:
        median = (bals[n // 2 - 1] + bals[n // 2]) // 2
    ranked = sorted(accounts, key=lambda a: (-int(a["bal"]), a["a"]))
    desc = [int(a["bal"]) for a in ranked]

    def top_share(k):
        return {"accounts": min(k, n), "drops": str(sum(desc[:k])),
                "share": pct(sum(desc[:k]), bal_sum)}
    buckets = []
    for name, lo, hi in BUCKETS:
        inside = [b for b in bals if b >= lo and (hi is None or b < hi)]
        buckets.append({"coins": name, "accounts": len(inside), "drops": str(sum(inside)),
                        "share": pct(sum(inside), bal_sum)})
    return {
        "ledger": {"ledger_index": int(led["ledger_index"]), "ledger_hash": led["ledger_hash"],
                   "account_hash": led["account_hash"], "close_utc": utc(led["close_time"]),
                   "collected_utc": raw["collected_utc"], "pages": raw["pages"]},
        "objects_total": len(objs),
        "objects_by_type": dict(sorted(by_type.items())),
        "supply": {
            "account_balance_sum": str(bal_sum),
            "locked_in_entries": {k: str(v) for k, v in sorted(locked.items())},
            "state_sum": str(state_sum), "total_coins": str(total),
            "gap": str(state_sum - total), "reconciled": state_sum == total,
            "initial_drops": str(initial_drops), "burned": str(initial_drops - total),
            "burned_share": pct(initial_drops - total, initial_drops)},
        "account_index_check": {"accounts": len(accounts),
                                "mismatches": raw["account_index_mismatches"]},
        "owner_count": {
            "sum_of_owner_count": sum(a["oc"] for a in accounts),
            "entries_found": sum(found.values()),
            "accounts_with_owner_count": sum(1 for a in accounts if a["oc"]),
            "entries_by_type": dict(sorted(owned_by_type.items())),
            "entries_by_rule": dict(sorted(by_rule.items())),
            "mismatched_accounts": mismatched,
            "owners_without_account": orphans,
            "consistent": not mismatched and not orphans},
        "directories": {"nodes": len(dirs), "owner_nodes": len(owner_dirs),
                        "entries": sum(d["n"] for d in dirs),
                        "entries_not_in_state": sum(d["missing"] for d in dirs)},
        "reserve": {"base": str(base), "increment": str(inc), "near_drops": str(near_drops),
                    "below_reserve": below, "within_near_of_reserve": near,
                    "zero_owner_count": sum(1 for a in accounts if not a["oc"])},
        "distribution": {
            "accounts": n, "min": str(bals[0] if n else 0), "median": str(median),
            "max": str(bals[-1] if n else 0),
            "top_1": top_share(1), "top_10": top_share(10), "top_100": top_share(100),
            "top": [{"rank": i + 1, "account": a["a"], "drops": a["bal"],
                     "share": pct(int(a["bal"]), bal_sum), "owner_count": a["oc"]}
                    for i, a in enumerate(ranked[:top_n])],
            "buckets": buckets}}


def diff(raw_a, raw_b, fees):
    """Older ledger A against newer ledger B, and the coin fall against the fees."""
    a = {o["id"]: o for o in raw_a["objects"]}
    b = {o["id"]: o for o in raw_b["objects"]}
    types = sorted(set(o["t"] for o in a.values()) | set(o["t"] for o in b.values()))
    by_type = {t: {"added": 0, "removed": 0, "changed": 0, "same": 0} for t in types}
    for k in sorted(set(a) | set(b)):
        if k not in a:
            by_type[b[k]["t"]]["added"] += 1
        elif k not in b:
            by_type[a[k]["t"]]["removed"] += 1
        elif a[k]["h"] != b[k]["h"]:
            by_type[b[k]["t"]]["changed"] += 1
        else:
            by_type[b[k]["t"]]["same"] += 1
    acc_a = {k: int(o["bal"]) for k, o in a.items() if o["t"] == "AccountRoot"}
    acc_b = {k: int(o["bal"]) for k, o in b.items() if o["t"] == "AccountRoot"}
    up = sum(1 for k in acc_b if k in acc_a and acc_b[k] > acc_a[k])
    down = sum(1 for k in acc_b if k in acc_a and acc_b[k] < acc_a[k])
    net = sum(acc_b.values()) - sum(acc_a.values())
    la, lb = raw_a["ledger"], raw_b["ledger"]
    ia, ib = int(la["ledger_index"]), int(lb["ledger_index"])
    fall = int(la["total_coins"]) - int(lb["total_coins"])
    out = {
        "a": {"ledger_index": ia, "ledger_hash": la["ledger_hash"]},
        "b": {"ledger_index": ib, "ledger_hash": lb["ledger_hash"]},
        "ledgers_apart": ib - ia,
        "seconds_apart": int(lb["close_time"]) - int(la["close_time"]),
        "by_type": by_type,
        "totals": {k: sum(v[k] for v in by_type.values())
                   for k in ("added", "removed", "changed", "same")},
        "accounts": {"created": sum(1 for k in acc_b if k not in acc_a),
                     "deleted": sum(1 for k in acc_a if k not in acc_b),
                     "balance_up": up, "balance_down": down,
                     "net_balance_change": str(net)},
        "total_coins_fall": str(fall),
        "fees": None}
    if fees is not None:
        rows = fees["rows"]
        want = list(range(ia + 1, ib + 1))
        complete = [r[0] for r in rows] == want and not fees.get("stopped")
        chain_ok = complete and bool(rows)
        step_bad = 0
        prev_hash, prev_coins = la["ledger_hash"], int(la["total_coins"])
        for r in rows:
            if r[2] != prev_hash:
                chain_ok = False
            if prev_coins - int(r[3]) != int(r[5]):
                step_bad += 1
            prev_hash, prev_coins = r[1], int(r[3])
        if rows and rows[-1][1] != lb["ledger_hash"]:
            chain_ok = False
        fee_sum = sum(int(r[5]) for r in rows)
        out["fees"] = {
            "ledgers_wanted": len(want), "ledgers_read": len(rows), "complete": complete,
            "stopped": fees.get("stopped"),
            "hash_chain_from_a_to_b": chain_ok,
            "transactions": sum(r[4] for r in rows),
            "ledgers_with_transactions": sum(1 for r in rows if r[4]),
            "fee_sum": str(fee_sum),
            "ledgers_where_fall_differs_from_fees": step_bad,
            "fall_equals_fees": complete and fee_sum == fall,
            "fall_equals_minus_net_balance_change": fall == -net}
    return out


def build(raw_a, raw_b, fees, initial_drops, near_drops):
    """result dict for one ledger (raw_b None) or two."""
    main = raw_b if raw_b is not None else raw_a
    res = {"schema": "census-result-1", "tool": VERSION}
    res.update(analyse(main, initial_drops, near_drops))
    if raw_b is not None:
        older = analyse(raw_a, initial_drops, near_drops)
        res["older_ledger"] = {k: older[k] for k in ("ledger", "objects_total",
                                                     "objects_by_type", "supply",
                                                     "account_index_check")}
        res["older_ledger"]["owner_count_consistent"] = older["owner_count"]["consistent"]
        res["diff"] = diff(raw_a, raw_b, fees)
    else:
        res["older_ledger"] = None
        res["diff"] = None
    return res


# ---------------------------------------------------------------- report

def yes(flag):
    return "yes" if flag else "NO"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def render(res):
    L, s, oc = res["ledger"], res["supply"], res["owner_count"]
    d, r, dirs = res["distribution"], res["reserve"], res["directories"]
    md = ["# Ledger state census", "",
          "Generated by `%s` from the saved raw file(s). Do not edit by hand." % res["tool"],
          "Amounts are in native coins (1 coin = 1,000,000 drops) unless marked as drops.",
          "Accounts are shortened (first characters .. last three).", "",
          "## The ledger", ""]
    md += table(["item", "value"], [
        ["ledger index", L["ledger_index"]], ["ledger hash", "`%s`" % L["ledger_hash"]],
        ["state hash in the header (account_hash)", "`%s`" % L["account_hash"]],
        ["closed (UTC)", L["close_utc"]], ["collected (UTC)", L["collected_utc"]],
        ["ledger_data pages", L["pages"]], ["state entries", res["objects_total"]]])
    md += ["", "## Entries by type", ""]
    md += table(["type", "entries", "share"],
                [[t, n, pct(n, res["objects_total"])]
                 for t, n in sorted(res["objects_by_type"].items(), key=lambda x: (-x[1], x[0]))])
    md += ["", "## Supply", ""]
    rows = [["sum of all account balances", s["account_balance_sum"],
             coins(s["account_balance_sum"])]]
    for t, v in s["locked_in_entries"].items():
        rows.append(["held in %s entries" % t, v, coins(v)])
    if not s["locked_in_entries"]:
        rows.append(["held in escrows or payment channels", 0, coins(0)])
    rows += [["state total", s["state_sum"], coins(s["state_sum"])],
             ["total_coins in the header", s["total_coins"], coins(s["total_coins"])],
             ["gap (state total minus header)", s["gap"], coins(s["gap"])],
             ["initial supply (assumed)", s["initial_drops"], coins(s["initial_drops"])],
             ["burned since genesis", s["burned"], coins(s["burned"])]]
    md += table(["item", "drops", "coins"], rows)
    md += ["", "Reconciled (state total equals total_coins): **%s**." % yes(s["reconciled"]),
           "", "Account index check: %d accounts, %d whose index is not the hash of their "
           "address." % (res["account_index_check"]["accounts"],
                         res["account_index_check"]["mismatches"]),
           "", "## Owner counts", ""]
    md += table(["item", "value"], [
        ["sum of OwnerCount over all accounts", oc["sum_of_owner_count"]],
        ["owned entries found in the state", oc["entries_found"]],
        ["accounts with OwnerCount above 0", oc["accounts_with_owner_count"]],
        ["accounts whose OwnerCount differs from the entries found",
         len(oc["mismatched_accounts"])],
        ["owners named by an entry but without an account", len(oc["owners_without_account"])]])
    md += ["", "Consistent: **%s**." % yes(oc["consistent"]), ""]
    md += table(["counting rule", "units"], sorted(oc["entries_by_rule"].items()))
    if oc["mismatched_accounts"]:
        md += ["", "Accounts that differ (first 20):", ""]
        md += table(["account", "OwnerCount", "entries found"],
                    [[m["account"], m["owner_count"], m["entries_found"]]
                     for m in oc["mismatched_accounts"][:20]])
    md += ["", "Directories: %d nodes (%d owner directories) listing %d entries; %d listed "
           "entries are not in the state." % (dirs["nodes"], dirs["owner_nodes"],
                                              dirs["entries"], dirs["entries_not_in_state"]),
           "", "## Reserve", ""]
    md += table(["item", "value"], [
        ["base reserve", coins(r["base"])], ["reserve per owned entry", coins(r["increment"])],
        ["accounts below their reserve", r["below_reserve"]],
        ["accounts less than %s above their reserve" % coins(r["near_drops"]),
         r["within_near_of_reserve"]],
        ["accounts that own nothing", r["zero_owner_count"]]])
    md += ["", "## How balances are spread", ""]
    md += table(["item", "value"], [
        ["accounts", d["accounts"]], ["smallest balance", coins(d["min"])],
        ["median balance", coins(d["median"])], ["largest balance", coins(d["max"])],
        ["largest account's share", d["top_1"]["share"]],
        ["largest 10 accounts' share", d["top_10"]["share"]],
        ["largest 100 accounts' share", d["top_100"]["share"]]])
    md += [""]
    md += table(["balance (coins)", "accounts", "coins held", "share"],
                [[b["coins"], b["accounts"], coins(b["drops"]), b["share"]]
                 for b in d["buckets"]])
    md += ["", "Largest accounts:", ""]
    md += table(["rank", "account", "coins", "share", "OwnerCount"],
                [[t["rank"], t["account"], coins(t["drops"]), t["share"], t["owner_count"]]
                 for t in d["top"]])
    df = res["diff"]
    if df:
        o = res["older_ledger"]
        md += ["", "## Two ledgers compared", "",
               "A = ledger %d (`%s`), closed %s." % (df["a"]["ledger_index"],
                                                     df["a"]["ledger_hash"],
                                                     o["ledger"]["close_utc"]),
               "B = ledger %d (the ledger described above)." % df["b"]["ledger_index"],
               "%d ledgers and %d seconds apart. A had %d entries; its state total "
               "reconciled with its header: %s; its owner counts were consistent: %s."
               % (df["ledgers_apart"], df["seconds_apart"], o["objects_total"],
                  yes(o["supply"]["reconciled"]), yes(o["owner_count_consistent"])), ""]
        md += table(["type", "added", "removed", "changed", "unchanged"],
                    [[t, v["added"], v["removed"], v["changed"], v["same"]]
                     for t, v in sorted(df["by_type"].items())]
                    + [["**all**"] + [df["totals"][k] for k in
                                      ("added", "removed", "changed", "same")]])
        ac = df["accounts"]
        md += ["", "Accounts: %d created, %d deleted, %d with a higher balance, %d with a "
               "lower one. Net change of all balances: %s drops."
               % (ac["created"], ac["deleted"], ac["balance_up"], ac["balance_down"],
                  ac["net_balance_change"]), ""]
        f = df["fees"]
        if f:
            md += table(["item", "value"], [
                ["fall in total_coins from A to B (drops)", df["total_coins_fall"]],
                ["ledgers read after A up to B", "%d of %d" % (f["ledgers_read"],
                                                              f["ledgers_wanted"])],
                ["each ledger's parent is the one before it, from A to B",
                 yes(f["hash_chain_from_a_to_b"])],
                ["transactions in those ledgers", f["transactions"]],
                ["ledgers with at least one transaction", f["ledgers_with_transactions"]],
                ["sum of their Fee fields (drops)", f["fee_sum"]],
                ["ledgers whose own fall differs from their own fees",
                 f["ledgers_where_fall_differs_from_fees"]]])
            md += ["", "Fall in total_coins equals the fees: **%s**. Fall equals the net "
                   "fall of all balances: **%s**."
                   % (yes(f["fall_equals_fees"]), yes(f["fall_equals_minus_net_balance_change"]))]
            if not f["complete"]:
                md += ["", "The ledgers between A and B were not all read (stopped at %s), so "
                       "the fee comparison is incomplete." % json.dumps(f["stopped"])]
        else:
            md += ["Fall in total_coins from A to B: %s drops. No fees file was given, so "
                   "the fall was not compared with fees." % df["total_coins_fall"]]
    return "\n".join(md) + "\n"


def outputs(args):
    raw_a = json.load(open(args.raw))
    raw_b = json.load(open(args.newer)) if args.newer else None
    fees = json.load(open(args.fees)) if args.fees else None
    for r in (raw_a, raw_b):
        if r is not None and r.get("schema") != RAW_SCHEMA:
            raise SystemExit("not a %s file" % RAW_SCHEMA)
    if raw_b is not None and int(raw_b["ledger"]["ledger_index"]) <= int(
            raw_a["ledger"]["ledger_index"]):
        raise SystemExit("--newer must be a later ledger than the first raw file")
    res = build(raw_a, raw_b, fees, args.initial_drops, args.near_drops)
    return json.dumps(res, indent=1, sort_keys=True) + "\n", render(res)


# ---------------------------------------------------------------- selftest

def selftest():
    fails = []
    n = [0]

    def eq(name, got, want):
        n[0] += 1
        if got != want:
            fails.append(name)
            print("FAIL %s: got %r, want %r" % (name, got, want))

    def guard(name, fn):
        try:
            fn()
        except Exception as exc:  # report and go on, so later checks still run
            n[0] += 1
            fails.append(name)
            print("FAIL %s: %s: %s" % (name, type(exc).__name__, exc))

    def t_addresses():
        eq("alphabet sha256", hashlib.sha256(B58.encode()).hexdigest(), B58_SHA256)
        eq("alphabet 58 distinct", len(set(B58)), 58)
        eq("account zero", account_from_id(bytes(20)), "rrrrrrrrrrrrrrrrrrrrrhoLvTp")
        eq("genesis account",
           account_from_id(bytes.fromhex("B5F762798A53D543A014CAF8B297CFF8F2F937E8")),
           "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh")
        eq("genesis id", id_from_account("rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh").hex().upper(),
           "B5F762798A53D543A014CAF8B297CFF8F2F937E8")
        eq("genesis root index",
           account_root_index(bytes.fromhex("B5F762798A53D543A014CAF8B297CFF8F2F937E8")),
           "2B6AC232AA4C4BE41BF49D2459FA4A0347E1B543A4C92FCEE0821C0201E2E9A8")
        try:
            id_from_account("rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTj")
            eq("bad checksum refused", "accepted", "refused")
        except ValueError:
            eq("bad checksum refused", "refused", "refused")
        eq("labels", make_labels(["rABCDEFGHIJK", "rABCDXXXXIJK", "short"]),
           {"rABCDEFGHIJK": "rABCDE..IJK", "rABCDXXXXIJK": "rABCDX..IJK", "short": "short"})
    guard("addresses", t_addresses)

    ids = [bytes([i]) * 20 for i in range(1, 6)]
    adr = [account_from_id(i) for i in ids]

    def acct(i, bal, oc, seq=1):
        return {"LedgerEntryType": "AccountRoot", "Account": adr[i], "Balance": str(bal),
                "OwnerCount": oc, "Sequence": seq, "index": account_root_index(ids[i])}

    def idx(n_):
        return "%064X" % n_

    fee_obj = {"LedgerEntryType": "FeeSettings", "ReserveBase": 10000000,
               "ReserveIncrement": 2000000, "index": idx(900)}
    # Ledger A (index 100). Hand-worked:
    #  account 0: 5,000,000,000 drops, owns offer + NFT page + trust line (low side)  -> 3
    #  account 1:    12,000,000 drops, owns escrow + signer list without flag, 2 entries
    #                                  (2 + 2 = 4)                                    -> 5
    #  account 2:     9,999,999 drops, owns nothing (below the 10,000,000 base)       -> 0
    #  account 3:    10,500,000 drops, owns nothing (0.5 above reserve: near)         -> 0
    #  balances 5,000,000,000 + 12,000,000 + 9,999,999 + 10,500,000 = 5,032,499,999
    #  escrow 250,000; channel 1,000,000 - 400,000 = 600,000  -> locked 850,000
    #  state total 5,033,349,999
    a_state = [
        acct(0, 5000000000, 3), acct(1, 12000000, 5), acct(2, 9999999, 0),
        acct(3, 10500000, 0), fee_obj,
        {"LedgerEntryType": "Offer", "Account": adr[0], "index": idx(1)},
        {"LedgerEntryType": "NFTokenPage", "index": ids[0].hex().upper() + "F" * 24},
        {"LedgerEntryType": "RippleState", "Flags": LSF_LOW_RESERVE,
         "LowLimit": {"issuer": adr[0]}, "HighLimit": {"issuer": adr[1]}, "index": idx(2)},
        {"LedgerEntryType": "Escrow", "Account": adr[1], "Amount": "250000", "index": idx(3)},
        {"LedgerEntryType": "SignerList", "Owner": adr[1], "Flags": 0,
         "SignerEntries": [{}, {}], "index": idx(4)},
        {"LedgerEntryType": "PayChannel", "Account": adr[3], "Amount": "1000000",
         "Balance": "400000", "index": idx(5)},
        {"LedgerEntryType": "DirectoryNode", "Owner": adr[0], "Indexes": [idx(1), idx(2)],
         "index": idx(6)},
        {"LedgerEntryType": "DirectoryNode", "Indexes": [idx(1), idx(77)], "index": idx(7)},
        {"LedgerEntryType": "LedgerHashes", "index": idx(8)},
    ]
    hdr_a = {"ledger_index": "100", "ledger_hash": "AA", "parent_hash": "99",
             "account_hash": "A0", "total_coins": "5033349999", "close_time": 0}
    # Ledger B (index 102). Between A and B, hand-worked:
    #  ledger 101: one transaction, Fee 12: account 0 pays 1,000,000 to account 2
    #  ledger 102: two transactions, Fees 10 and 15: account 0 pays 20,000,000 to the new
    #              account 4 (fee 10); account 1 cancels its escrow (fee 15) and gets the
    #              250,000 back
    #   account 0: 5,000,000,000 - 1,000,000 - 12 - 20,000,000 - 10 = 4,978,999,978
    #   account 1: 12,000,000 + 250,000 - 15 = 12,249,985, OwnerCount 5 - 1 = 4
    #   account 2: 9,999,999 + 1,000,000 = 10,999,999
    #   account 3: unchanged; account 4: 20,000,000 (created)
    #  balances 4,978,999,978 + 12,249,985 + 10,999,999 + 10,500,000 + 20,000,000
    #           = 5,032,749,962; locked 600,000; state total 5,033,349,962
    #  fall 5,033,349,999 - 5,033,349,962 = 37 = 12 + 10 + 15
    b_state = [
        acct(0, 4978999978, 3, 3), acct(1, 12249985, 4, 2), acct(2, 10999999, 0),
        acct(3, 10500000, 0), acct(4, 20000000, 0), fee_obj,
        a_state[5], a_state[6], a_state[7], a_state[9], a_state[10], a_state[11],
        a_state[12], a_state[13],
    ]
    hdr_b = {"ledger_index": "102", "ledger_hash": "CC", "parent_hash": "BB",
             "account_hash": "B0", "total_coins": "5033349962", "close_time": 7}
    fees_ok = {"schema": FEES_SCHEMA, "first": 101, "last": 102, "stopped": None, "rows": [
        [101, "BB", "AA", "5033349987", 1, "12"], [102, "CC", "BB", "5033349962", 2, "25"]]}

    def t_single():
        raw = compact({"ledger": hdr_a, "pages": 1, "state": a_state}, "t")
        eq("A index mismatches", raw["account_index_mismatches"], 0)
        eq("A no full address in raw", any(x in json.dumps(raw) for x in adr), False)
        r = build(raw, None, None, 6000000000, 1000000)
        eq("A by type", r["objects_by_type"], {
            "AccountRoot": 4, "DirectoryNode": 2, "Escrow": 1, "FeeSettings": 1,
            "LedgerHashes": 1, "NFTokenPage": 1, "Offer": 1, "PayChannel": 1,
            "RippleState": 1, "SignerList": 1})
        eq("A total entries", r["objects_total"], 14)
        s = r["supply"]
        eq("A balance sum", s["account_balance_sum"], "5032499999")
        eq("A locked", s["locked_in_entries"], {"Escrow": "250000", "PayChannel": "600000"})
        eq("A state sum", s["state_sum"], "5033349999")
        eq("A gap", s["gap"], "0")
        eq("A reconciled", s["reconciled"], True)
        eq("A burned", s["burned"], "966650001")
        eq("A burned share", s["burned_share"], "16.1108 %")
        oc = r["owner_count"]
        eq("A owner sum", oc["sum_of_owner_count"], 8)
        # 3 for account 0, 1 escrow + 4 signer list for account 1, 1 channel for account 3
        eq("A entries found", oc["entries_found"], 9)
        eq("A mismatched", oc["mismatched_accounts"],
           [{"account": make_labels(adr)[adr[3]], "owner_count": 0, "entries_found": 1}])
        eq("A consistent", oc["consistent"], False)
        eq("A by type owned", oc["entries_by_type"], {
            "Escrow": 1, "NFTokenPage": 1, "Offer": 1, "PayChannel": 1, "RippleState": 1,
            "SignerList": 4})
        eq("A directories", r["directories"], {"nodes": 2, "owner_nodes": 1, "entries": 4,
                                               "entries_not_in_state": 1})
        # reserves: acct0 10M+3*2M=16M ok; acct1 10M+5*2M=20M > 12M below; acct2 below;
        # acct3 spare 500,000 < 1,000,000 near
        eq("A below reserve", r["reserve"]["below_reserve"], 2)
        eq("A near reserve", r["reserve"]["within_near_of_reserve"], 1)
        eq("A owns nothing", r["reserve"]["zero_owner_count"], 2)
        d = r["distribution"]
        # sorted: 9,999,999  10,500,000  12,000,000  5,000,000,000 -> median (10.5M+12M)//2
        eq("A median", d["median"], "11250000")
        eq("A min max", [d["min"], d["max"]], ["9999999", "5000000000"])
        # 5,000,000,000 * 10^6 // 5,032,499,999 = 993541 -> 99.3541 %
        eq("A top1 share", d["top_1"]["share"], "99.3541 %")
        eq("A top10 share", d["top_10"], {"accounts": 4, "drops": "5032499999",
                                          "share": "100.0000 %"})
        eq("A buckets", [(b["coins"], b["accounts"]) for b in d["buckets"] if b["accounts"]],
           [("1 to 10", 1), ("10 to 100", 2), ("1,000 to 10,000", 1)])
        eq("A top order", [t["drops"] for t in d["top"]],
           ["5000000000", "12000000", "10500000", "9999999"])
        eq("A no diff", r["diff"], None)
        md = render(r)
        eq("A report says NO", "Consistent: **NO**." in md, True)
        eq("A report coins", "| state total | 5033349999 | 5,033.349999 |" in md, True)
    guard("single ledger", t_single)

    def t_two():
        ra = compact({"ledger": hdr_a, "pages": 1, "state": a_state}, "t")
        rb = compact({"ledger": hdr_b, "pages": 1, "state": b_state}, "t")
        r = build(ra, rb, fees_ok, 6000000000, 1000000)
        eq("B state sum", r["supply"]["state_sum"], "5033349962")
        eq("B reconciled", r["supply"]["reconciled"], True)
        eq("B is the main ledger", r["ledger"]["ledger_index"], 102)
        eq("older is A", r["older_ledger"]["ledger"]["ledger_index"], 100)
        df = r["diff"]
        eq("apart", [df["ledgers_apart"], df["seconds_apart"]], [2, 7])
        eq("diff accounts", df["by_type"]["AccountRoot"],
           {"added": 1, "removed": 0, "changed": 3, "same": 1})
        eq("diff escrow", df["by_type"]["Escrow"],
           {"added": 0, "removed": 1, "changed": 0, "same": 0})
        eq("diff totals", df["totals"], {"added": 1, "removed": 1, "changed": 3, "same": 10})
        eq("accounts moved", df["accounts"], {
            "created": 1, "deleted": 0, "balance_up": 2, "balance_down": 1,
            "net_balance_change": "249963"})
        eq("fall", df["total_coins_fall"], "37")
        f = df["fees"]
        eq("fees sum", [f["fee_sum"], f["transactions"], f["ledgers_with_transactions"]],
           ["37", 3, 2])
        eq("fees flags", [f["complete"], f["hash_chain_from_a_to_b"], f["fall_equals_fees"],
                          f["ledgers_where_fall_differs_from_fees"]], [True, True, True, 0])
        # balances rose by 249,963 because 250,000 left the escrow: fall != -net here
        eq("fall vs balances", f["fall_equals_minus_net_balance_change"], False)
        # a fee of 13 instead of 12 in ledger 101 must show
        bad = json.loads(json.dumps(fees_ok))
        bad["rows"][0][5] = "13"
        f2 = build(ra, rb, bad, 6000000000, 1000000)["diff"]["fees"]
        eq("wrong fee seen", [f2["fall_equals_fees"],
                              f2["ledgers_where_fall_differs_from_fees"]], [False, 1])
        # a broken parent link must show
        bad = json.loads(json.dumps(fees_ok))
        bad["rows"][1][2] = "XX"
        eq("broken chain seen",
           build(ra, rb, bad, 6000000000, 1000000)["diff"]["fees"]["hash_chain_from_a_to_b"],
           False)
        # a missing ledger must show
        bad = json.loads(json.dumps(fees_ok))
        bad["rows"] = bad["rows"][1:]
        bad["stopped"] = {"ledger_index": 101, "error": "lgrNotFound"}
        f3 = build(ra, rb, bad, 6000000000, 1000000)["diff"]["fees"]
        eq("missing ledger seen", [f3["complete"], f3["fall_equals_fees"],
                                   f3["hash_chain_from_a_to_b"]], [False, False, False])
        # a header that claims one drop more must show as a gap
        hdr_x = dict(hdr_b, total_coins="5033349963")
        rx = build(compact({"ledger": hdr_x, "pages": 1, "state": b_state}, "t"), None, None,
                   6000000000, 1000000)
        eq("gap seen", [rx["supply"]["gap"], rx["supply"]["reconciled"]], ["-1", False])
        eq("gap in report", "Reconciled (state total equals total_coins): **NO**"
           in render(rx), True)
        # same inputs give the same bytes
        one = json.dumps(build(ra, rb, fees_ok, 6000000000, 1000000), sort_keys=True)
        eq("stable", one, json.dumps(r, sort_keys=True))
    guard("two ledgers", t_two)

    def t_collect():
        asked = []
        pages = [a_state[:5], a_state[5:10], a_state[10:]]

        def call(method, params):
            asked.append((method, dict(params)))
            if method == "ledger":
                return {"status": "success", "validated": True, "ledger": hdr_a}
            i = int(params.get("marker", "0"))
            res = {"status": "success", "state": pages[i]}
            if i + 1 < len(pages):
                res["marker"] = str(i + 1)
            return res
        dump = fetch_state(call, {"ledger_hash": "AA"}, limit=5)
        eq("pages", dump["pages"], 3)
        eq("all entries", len(dump["state"]), 14)
        eq("every page pinned by hash",
           [p.get("ledger_hash") for m, p in asked if m == "ledger_data"], ["AA"] * 3)
        eq("markers passed on", [p.get("marker") for m, p in asked if m == "ledger_data"],
           [None, "1", "2"])
        try:
            fetch_state(lambda m, p: {"status": "success", "validated": False,
                                      "ledger": hdr_a}, {"ledger_index": 5})
            eq("unvalidated refused", "accepted", "refused")
        except RuntimeError:
            eq("unvalidated refused", "refused", "refused")
        # an account whose index is not the hash of its address is counted
        wrong = [dict(a_state[0], index=idx(55))] + a_state[1:]
        eq("index mismatch counted", compact({"ledger": hdr_a, "pages": 1, "state": wrong},
                                             "t")["account_index_mismatches"], 1)
        # fees: newest first, stop at the first ledger not held, never ask below it
        seen = []

        def call2(method, params):
            seen.append(params["ledger_index"])
            if params["ledger_index"] < 101:
                return {"status": "error", "error": "lgrNotFound"}
            led = {"ledger_index": str(params["ledger_index"]), "ledger_hash": "H",
                   "parent_hash": "P", "total_coins": "5",
                   "transactions": [{"Fee": "10"}, {"Fee": "12"}, {}]}
            return {"status": "success", "validated": True, "ledger": led}
        got = collect_fees(call2, 98, 102)
        eq("fees order asked", seen, [102, 101, 100])
        eq("fees rows", got["rows"], [[101, "H", "P", "5", 3, "22"], [102, "H", "P", "5", 3, "22"]])
        eq("fees stopped", got["stopped"], {"ledger_index": 100, "error": "lgrNotFound"})
    guard("collect", t_collect)

    def t_format():
        eq("coins", [coins(0), coins(1), coins("99999999963950080"), coins(-1500000)],
           ["0.000000", "0.000001", "99,999,999,963.950080", "-1.500000"])
        eq("pct", [pct(1, 3), pct(0, 5), pct(5, 5), pct(1, 0)],
           ["33.3333 %", "0.0000 %", "100.0000 %", "n/a"])
        eq("utc", utc(0), "2000-01-01 00:00:00")
    guard("format", t_format)

    print("selftest: %d checks, %d failed" % (n[0], len(fails)))
    return 1 if fails else 0


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("collect")
    c.add_argument("--rpc-url", default="http://localhost:5005")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--ledger-hash")
    g.add_argument("--ledger-index", default="validated")
    c.add_argument("--from-dump", help="compact a saved full dump instead of asking the node")
    c.add_argument("--save-dump", help="also save the full dump (contains full addresses)")
    c.add_argument("--out", default="raw.json")
    f = sub.add_parser("fees")
    f.add_argument("--rpc-url", default="http://localhost:5005")
    f.add_argument("--first", type=int, required=True)
    f.add_argument("--last", type=int, required=True)
    f.add_argument("--out", default="fees.json")
    for name in ("report", "check"):
        r = sub.add_parser(name)
        r.add_argument("--raw", default="raw.json", help="the ledger (the older one of two)")
        r.add_argument("--newer", help="raw file of a later ledger, for the comparison")
        r.add_argument("--fees", help="fees file covering the ledgers after --raw up to --newer")
        r.add_argument("--initial-drops", type=int, default=10**17)
        r.add_argument("--near-drops", type=int, default=10**6)
        r.add_argument("--report", default="REPORT.md")
        r.add_argument("--result", default="result.json")
    sub.add_parser("selftest")
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "collect":
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if args.from_dump:
            dump = json.load(open(args.from_dump))
            now = dump.get("collected_utc", now)
        else:
            sel = ({"ledger_hash": args.ledger_hash} if args.ledger_hash
                   else {"ledger_index": args.ledger_index})
            dump = fetch_state(lambda m, p: rpc(args.rpc_url, m, p), sel)
            dump.update(schema="census-dump-1", collected_utc=now)
            if args.save_dump:
                with open(args.save_dump, "w") as fh:
                    json.dump(dump, fh)
        raw = compact(dump, now)
        with open(args.out, "w") as fh:
            json.dump(raw, fh, sort_keys=True, separators=(",", ":"))
            fh.write("\n")
        print("collect: ledger %s %s, %d entries in %d pages, %d account index mismatches -> %s"
              % (raw["ledger"]["ledger_index"], raw["ledger"]["ledger_hash"],
                 len(raw["objects"]), raw["pages"], raw["account_index_mismatches"], args.out))
        return 0
    if args.cmd == "fees":
        got = collect_fees(lambda m, p: rpc(args.rpc_url, m, p), args.first, args.last)
        with open(args.out, "w") as fh:
            json.dump(got, fh, sort_keys=True, separators=(",", ":"))
            fh.write("\n")
        print("fees: ledgers %d-%d, %d read, %d transactions, stopped=%s -> %s"
              % (args.first, args.last, len(got["rows"]), sum(r[4] for r in got["rows"]),
                 json.dumps(got["stopped"]), args.out))
        return 0 if not got["stopped"] else 1
    if args.cmd == "report":
        result, report = outputs(args)
        with open(args.result, "w") as fh:
            fh.write(result)
        with open(args.report, "w") as fh:
            fh.write(report)
        res = json.loads(result)
        print("report: ledger %d, %d entries, reconciled=%s, owner counts consistent=%s -> %s, %s"
              % (res["ledger"]["ledger_index"], res["objects_total"],
                 res["supply"]["reconciled"], res["owner_count"]["consistent"],
                 args.report, args.result))
        return 0
    if args.cmd == "check":
        result, report = outputs(args)
        same = (open(args.result).read() == result, open(args.report).read() == report)
        print("check: result.json %s, REPORT.md %s"
              % tuple("identical" if s else "DIFFERENT" for s in same))
        return 0 if all(same) else 1
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
