#!/usr/bin/env python3
"""Mutation check for the self-test. Each entry changes one comparison, constant,
field or guard in a copy of this folder (ledgerhdr.py or fields.json); the self-test
must then fail. Hand-picked changes, one at a time, in a temporary folder that is
removed afterwards. Before anything runs, every change is checked to match its file
exactly once. Usage: mutants.py [--list-only] [NUMBER ...]"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
T, D = "ledgerhdr.py", "fields.json"
IGNORE = shutil.ignore_patterns("run-*", "__pycache__", ".source", "headers.jsonl", "openssl_hashes.txt", "earlier-read",
                                "selftest.txt", "mutants.txt")
CHANGES = [
    # the hash
    (T, 'hexdigest()[:64].upper()', 'hexdigest()[64:].upper()'),
    (T, 'hashlib.sha512(header_bytes(h, data))', 'hashlib.sha256(header_bytes(h, data))'),
    (T, 'out = bytes.fromhex(data["constants"]["hash_prefix_hex"])', 'out = b""'),
    (T, 'out += value.to_bytes(f["bytes"], "big")', 'out += value.to_bytes(f["bytes"], "little")'),
    (T, 'key=lambda f: f["hash_order"])', 'key=lambda f: -f["hash_order"])'),
    (T, 'if mine != h["ledger_hash"]:\n            fail("hash"', 'if mine != h["ledger_hash"] and False:\n            fail("hash"'),
    (D, '"hash_prefix_hex": "4C575200"', '"hash_prefix_hex": "4C575201"'),
    (D, '"hash_order": 2,', '"hash_order": 3,\n   "swapped": 1,'),
    (D, '"bytes": 8,', '"bytes": 9,'),
    (D, '"hash_order": 4,', '"hash_order": 5,\n   "swapped": 1,'),
    (D, '"hash_order": 6,', '"hash_order": 7,\n   "swapped": 1,'),
    (D, '"hash_order": 8,', '"hash_order": 9,\n   "swapped": 1,'),
    # the resolution step
    (T, 'if not prev_agree and seq % const["decrease_every"] == 0:', 'if seq % const["decrease_every"] == 0:'),
    (T, 'if not prev_agree and seq % const["decrease_every"] == 0:', 'if prev_agree and seq % const["decrease_every"] == 0:'),
    (T, 'if i + 1 < len(bins):\n            return bins[i + 1]', 'if i + 2 < len(bins):\n            return bins[i + 1]'),
    (T, 'if i + 1 < len(bins):\n            return bins[i + 1]', 'if i + 2 < len(bins):\n            return bins[i + 2]'),
    (T, 'if prev_agree and seq % const["increase_every"] == 0:', 'if seq % const["increase_every"] == 0:'),
    (T, 'if prev_agree and seq % const["increase_every"] == 0:', 'if prev_agree and seq % const["increase_every"] == 1:'),
    (T, 'if prev_agree and seq % const["increase_every"] == 0:', 'if prev_agree:'),
    (T, 'if i > 0:\n            return bins[i - 1]', 'if i > 1:\n            return bins[i - 1]'),
    (T, 'if i > 0:\n            return bins[i - 1]', 'if i > 0:\n            return bins[0]'),
    (T, 'want = next_resolution(prev["close_time_resolution"], agreed(prev, const), seq, const)',
        'want = next_resolution(prev["close_time_resolution"], agreed(h, const), seq, const)'),
    (T, 'want = next_resolution(prev["close_time_resolution"], agreed(prev, const), seq, const)',
        'want = next_resolution(prev["close_time_resolution"], agreed(prev, const), prev["ledger_index"], const)'),
    (T, 'if res != want:', 'if res < want:'),
    (T, 'if res != want:', 'if res > want:'),
    (T, 'if prev["close_time_resolution"] in const["resolutions"]:\n                    rules["resolution_step"]["checked"] += 1',
        'if True:\n                    rules["resolution_step"]["checked"] += 1'),
    (D, '"increase_every": 8', '"increase_every": 4'),
    (D, '"increase_every": 8', '"increase_every": 16'),
    (D, '"decrease_every": 1', '"decrease_every": 2'),
    (D, '"resolutions": [\n   10,\n   20,\n   30,\n   60,\n   90,\n   120\n  ]', '"resolutions": [\n   10,\n   20,\n   30,\n   60,\n   90\n  ]'),
    (D, '"resolutions": [\n   10,\n   20,\n   30,', '"resolutions": [\n   10,\n   15,\n   20,\n   30,'),
    (D, '"resolutions": [\n   10,\n   20,\n   30,', '"resolutions": [\n   10,\n   30,\n   20,'),
    (T, 'if res not in const["resolutions"]:', 'if res not in const["resolutions"] and res % 5:'),
    # the close-time rule
    (T, 'return (h["close_flags"] & const["no_consensus_flag"]) == 0', 'return h["close_flags"] == 0'),
    (T, 'return (h["close_flags"] & const["no_consensus_flag"]) == 0', 'return True'),
    (D, '"no_consensus_flag": 1', '"no_consensus_flag": 2'),
    (T, 'if ct == 0:\n        return "zero"', 'if ct == 0 and False:\n        return "zero"'),
    (T, 'return "no_agreement" if ct == pct + 1 else None', 'return "no_agreement"'),
    (T, 'return "no_agreement" if ct == pct + 1 else None', 'return "no_agreement" if ct >= pct + 1 else None'),
    (T, 'return "no_agreement" if ct == pct + 1 else None', 'return "no_agreement" if ct == pct + 2 else None'),
    (T, 'if res > 0 and ct % res == 0 and ct > pct:', 'if res > 0 and ct % res == 0:'),
    (T, 'if res > 0 and ct % res == 0 and ct > pct:', 'if res > 0 and ct % res == 0 and ct > pct + 1:'),
    (T, 'if res > 0 and ct % res == 0 and ct > pct:', 'if res > 0 and ct % 10 == 0 and ct > pct:'),
    (T, 'if res > 0 and ct % res == 0 and ct > pct:', 'if res > 0 and ct > pct:'),
    (T, 'if ct == pct + 1:\n        return "parent_plus_1"', 'if ct >= pct + 1:\n        return "parent_plus_1"'),
    (T, 'if ct == pct + 1:\n        return "parent_plus_1"', 'if ct == pct + 1:\n        return "on_grid"'),
    (T, 'if cls == "zero":\n                rules["close_time"]["warned"] += 1', 'if cls == "zero":\n                pass'),
    (T, 'run = run + 1 if cls == "parent_plus_1" else 0', 'run = run + 1 if cls == "parent_plus_1" else run'),
    # links, coins, flags
    (T, 'if h["parent_hash"] != prev["ledger_hash"]:', 'if h["parent_hash"] != prev["parent_hash"] and False:'),
    (T, 'if h["parent_hash"] != prev["ledger_hash"]:', 'if h["parent_hash"] != h["ledger_hash"] and h["parent_hash"] != prev["ledger_hash"] and False:'),
    (T, 'if h["parent_close_time"] != prev["close_time"]:', 'if h["parent_close_time"] > prev["close_time"]:'),
    (T, 'if h["parent_close_time"] != prev["close_time"]:', 'if h["parent_close_time"] < prev["close_time"] - 1:'),
    (T, 'if h["total_coins"] > prev["total_coins"]:', 'if h["total_coins"] > prev["total_coins"] + 1:'),
    (T, 'if h["total_coins"] > prev["total_coins"]:', 'if h["total_coins"] < prev["total_coins"]:'),
    (T, 'burned += prev["total_coins"] - h["total_coins"]', 'burned += 1'),
    (T, 'if h["close_flags"] & ~const["no_consensus_flag"]:', 'if h["close_flags"] > 3:'),
    (T, 'if h["close_flags"] & ~const["no_consensus_flag"]:', 'if h["close_flags"]:'),
    (T, 'if seq != prev["ledger_index"] + 1:', 'if seq > prev["ledger_index"] + 2:'),
    (T, 'for r in ("parent_hash", "parent_close_time", "resolution_step", "total_coins"):\n                    rules[r]["not_checked"] += 1',
        'for r in ("parent_hash", "parent_close_time", "resolution_step"):\n                    rules[r]["not_checked"] += 1'),
    (T, 'if h["transaction_hash"] == ZERO_HASH:', 'if h["transaction_hash"] != ZERO_HASH:'),
    # display and validated
    (T, 'close_time + const["epoch_offset"]', 'close_time + const["epoch_offset"] + 1'),
    (D, '"epoch_offset": 946684800', '"epoch_offset": 946684801'),
    (T, 'if h.get("close_time_human") != human:', 'if False:'),
    (T, 'if h.get("close_time_iso") != iso:', 'if False:'),
    (T, 'if bool(h.get("close_time_estimated", False)) != (not agreed(h, const)):', 'if bool(h.get("close_time_estimated", False)) and agreed(h, const):'),
    (T, 'if bool(h.get("close_time_estimated", False)) != (not agreed(h, const)):', 'if not h.get("close_time_estimated", False) and not agreed(h, const):'),
    (T, 'if h["validated"] is not True:', 'if h["validated"] is None:'),
    (T, 'if "validated" in res:\n            src["validated"] = res["validated"]', 'if "validated" in res:\n            src["validated"] = True'),
    # grades and exit codes
    (T, 'elif r["warned"]:\n            r["grade"] = "WARN"', 'elif r["warned"]:\n            r["grade"] = "OK"'),
    (T, 'elif r["checked"] == 0:\n            r["grade"] = "SKIP"', 'elif r["checked"] == 0:\n            r["grade"] = "OK"'),
    (T, 'elif r["not_checked"]:\n            r["grade"] = "PART"', 'elif r["not_checked"]:\n            r["grade"] = "OK"'),
    (T, '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 2}', '{"OK": 0, "PART": 0, "SKIP": 1, "WARN": 1, "FAIL": 2}'),
    (T, '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 2}', '{"OK": 0, "PART": 1, "SKIP": 0, "WARN": 1, "FAIL": 2}'),
    (T, '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 2}', '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 0, "FAIL": 2}'),
    (T, '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 2}', '{"OK": 0, "PART": 1, "SKIP": 1, "WARN": 1, "FAIL": 1}'),
    (T, 'rules["availability"]["warned"] = len(errors)', 'rules["availability"]["warned"] = 0'),
    (T, '"mean_s_per_ledger": round(span / (n - 1), 3) if continuous and n > 1 else None,', '"mean_s_per_ledger": round(span / (n - 1), 3) if n > 1 else None,'),
    (T, '"mean_s_per_ledger": round(span / (n - 1), 3) if continuous and n > 1 else None,', '"mean_s_per_ledger": round(span / n, 3) if continuous and n > 1 else None,'),
    (T, 'span = headers[-1]["close_time"] - headers[0]["close_time"]', 'span = headers[-1]["close_time"] - headers[0]["parent_close_time"]'),
    (T, '"failures": failures[:MAX_LISTED]', '"failures": failures'),
    # reading the input
    (T, 'if "error" in res or res.get("status") != "success":', 'if res.get("status") != "success" and False:'),
    (T, 'return ("error", req.get("ledger_index"), str(res.get("error", "unknown")))', 'return ("error", None, str(res.get("error", "unknown")))'),
    (T, 'if not line or line.startswith("#"):', 'if not line:'),
    (T, 'if headers and item[1]["ledger_index"] <= headers[-1]["ledger_index"]:', 'if headers and item[1]["ledger_index"] < headers[-1]["ledger_index"]:'),
    (T, 'if not headers:\n        raise BadInput', 'if not headers and not errors:\n        raise BadInput'),
    (T, 'if isinstance(value, bool):\n        raise BadInput', 'if value is None:\n        raise BadInput'),
    (T, 'if value < low or value > high:', 'if value < low:'),
    (T, 'if value < low or value > high:', 'if value > high:'),
    (T, '"ledger_index": (1, 2 ** 32 - 1)', '"ledger_index": (0, 2 ** 32 - 1)'),
    (T, '"total_coins": (0, 2 ** 64 - 1)', '"total_coins": (0, 2 ** 63 - 1)'),
    (T, '"close_time": (0, 2 ** 32 - 1)', '"close_time": (0, 2 ** 31 - 1)'),
    (T, '"close_time_resolution": (0, 255)', '"close_time_resolution": (0, 256)'),
    (T, 'HEX64 = re.compile(r"[0-9A-F]{64}")', 'HEX64 = re.compile(r"[0-9A-Fa-f]{64}")'),
    (T, 'not HEX64.fullmatch(src[name])', 'not HEX64.match(src[name])'),
    (T, 'for name in OPTIONAL:\n        if name in src:', 'for name in OPTIONAL[:-1]:\n        if name in src:'),
]


def apply(folder, change):
    name, old, new = change
    path = os.path.join(folder, name)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text.count(old) != 1:
        return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(old, new))
    return True


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    stale = 0
    for n, (name, old, new) in enumerate(CHANGES, 1):
        with open(os.path.join(HERE, name), encoding="utf-8") as fh:
            found = fh.read().count(old)
        if found != 1:
            stale += 1
            print("M%03d matches %s %d times, expected once: %r" % (n, name, found, old[:60]))
    if stale:
        print("mutants: %d entries do not match the files; nothing was run" % stale)
        return 2
    if "--list-only" in sys.argv:
        print("mutants: %d entries, each matches its file exactly once" % len(CHANGES))
        return 0
    base = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), "-q"], capture_output=True, text=True)
    print("unchanged files: self-test exit %d, %s" % (base.returncode, base.stdout.strip().split("\n")[-1]))
    if base.returncode != 0:
        return 2
    killed = survived = crashed = 0
    tmp = tempfile.mkdtemp(prefix="ledgerhdr-mutants-")
    try:
        work = os.path.join(tmp, "unchanged")
        shutil.copytree(HERE, work, ignore=IGNORE)
        same = subprocess.run([sys.executable, os.path.join(work, "selftest.py"), "-q"], capture_output=True, text=True)
        print("unchanged copy in the temporary folder: self-test exit %d" % same.returncode)
        shutil.rmtree(work)
        if same.returncode != 0:
            return 2
        for n, change in enumerate(CHANGES, 1):
            if args and str(n) not in args:
                continue
            work = os.path.join(tmp, "m%03d" % n)
            shutil.copytree(HERE, work, ignore=IGNORE)
            apply(work, change)
            run = subprocess.run([sys.executable, os.path.join(work, "selftest.py"), "-q"],
                                 capture_output=True, text=True, timeout=120)
            lines = [x for x in run.stdout.split("\n") if x.startswith("FAILED CHECK: ")]
            first = lines[0][len("FAILED CHECK: "):] if lines else "(none)"
            dead = run.returncode != 0
            crashed += dead and "internal error" in first
            killed += dead
            survived += not dead
            print("M%03d %-8s %s | %s -> %s | first failed check: %s" % (
                n, ("killed" if "internal error" not in first else "crashed") if dead else "SURVIVED", change[0], " ".join(change[1].split())[:70],
                " ".join(change[2].split())[:60], first[:110]))
            shutil.rmtree(work)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants: %d run, %d killed (%d of them only by an internal error of the changed tool, which the self-test counts as a failed check), %d survived" % (
        killed + survived, killed, crashed, survived))
    return 0 if survived == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
