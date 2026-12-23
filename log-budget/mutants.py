#!/usr/bin/env python3
"""mutants.py - break logbudget.py on purpose and see if selftest.py notices.

    python3 mutants.py           (prints one line per change; exit 0 = all caught)

Each entry replaces one piece of the tool's source with a wrong one, loads the
changed copy from a temporary folder and runs the whole self-test against it.
"caught" means at least one check failed or the changed tool crashed.
The original file is never modified.
"""
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import selftest  # noqa: E402

HDR = r'rb"([^\s:]+):([A-Z]{3})(?: (.*))?$")'
NUM = r'RE_NUM = re.compile(r"(?:(?<![^\s(=:,])-)?\d+(?:\.\d+)*")'
VALID = 'if not (1 <= int(day) <= 31 and int(hh) <= 23 and int(mm) <= 59 and int(ss) <= 60):'

# (what the change breaks, text in logbudget.py, replacement)
MUTANTS = [
    ("fraction required in the time", r'(?:\.(\d+))? UTC "', r'(?:\.(\d+)) UTC "'),
    ("four-letter severity accepted", HDR, HDR.replace("{3}", "{3,4}")),
    ("lower-case severity accepted", HDR, HDR.replace("[A-Z]{3}", "[A-Za-z]{3}")),
    ("empty partition accepted", HDR, HDR.replace(r"[^\s:]+", r"[^\s:]*")),
    ("no space needed after the severity", HDR, HDR.replace("(?: (.*))?", "(?: ?(.*))?")),
    ("unknown month accepted", 'if mon not in MONTHS:\n        return None', 'if mon not in MONTHS:\n        mon = "Jan"'),
    ("day 32 accepted", VALID, VALID.replace("<= 31", "<= 32")),
    ("day 0 accepted", VALID, VALID.replace("1 <= int(day)", "0 <= int(day)")),
    ("hour 24 accepted", VALID, VALID.replace("<= 23", "<= 24")),
    ("minute 60 accepted", VALID, VALID.replace("<= 59", "<= 60")),
    ("second 61 accepted", VALID, VALID.replace("int(ss) <= 60", "int(ss) <= 61")),
    ("second 60 rejected", VALID, VALID.replace("int(ss) <= 60", "int(ss) <= 59")),
    ("CR not stripped", 'body = raw.rstrip(b"\\r\\n")', 'body = raw.rstrip(b"\\n")'),
    ("invalid UTF-8 dropped, not marked", 'message = (m.group(10) or b"").decode("utf-8", "replace")', 'message = (m.group(10) or b"").decode("utf-8", "ignore")'),
    ("month number fixed at 1", '(year, MONTHS[mon], day, hh, mm, ss)', '(year, 1, day, hh, mm, ss)'),
    ("hour key is the day", '"hour": stamp[:13],', '"hour": stamp[:10],'),
    ("hour key is the minute", '"hour": stamp[:13],', '"hour": stamp[:16],'),
    ("fraction dropped", 'frac = m.group(7).decode("ascii") if m.group(7) else ""', 'frac = ""'),
    ("partition read from the severity group", '"partition": m.group(8).decode("utf-8", "replace"),', '"partition": m.group(9).decode("utf-8", "replace"),'),
    ("severity read from the partition group", '"severity": m.group(9).decode("ascii"),', '"severity": m.group(8).decode("ascii"),'),
    ("link rule dropped", 's = RE_URL.sub("<URL>", message)', 's = message'),
    ("node-key rule dropped", '    s = RE_KEY.sub("<KEY>", s)\n', ''),
    ("account rule dropped", '    s = RE_ACCT.sub("<ACCT>", s)\n', ''),
    ("IP rule dropped", '    s = RE_IP.sub("<IP>", s)\n', ''),
    ("hex rule dropped", '    s = RE_HEX.sub("<HEX>", s)\n', ''),
    ("base58 rule dropped", '    s = RE_B58.sub("<BASE>", s)\n', ''),
    ("number rule dropped", '    s = RE_NUM.sub("<N>", s)\n', ''),
    ("whitespace not collapsed", 's = RE_WS.sub(" ", s).strip()', 's = s.strip()'),
    ("ends not stripped", 's = RE_WS.sub(" ", s).strip()', 's = RE_WS.sub(" ", s)'),
    ("node key from 20 characters", r'RE_KEY = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,}\b")', r'RE_KEY = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{20,}\b")'),
    ("account at most 28 characters", '{24,34}', '{24,28}'),
    ("hex from 9 characters", '[0-9A-Fa-f]{8,}', '[0-9A-Fa-f]{9,}'),
    ("hex from 7 characters", '[0-9A-Fa-f]{8,}', '[0-9A-Fa-f]{7,}'),
    ("hex without a letter", '(?=[0-9]*[A-Fa-f])', ''),
    ("base58 from 29 characters", r'[1-9A-HJ-NP-Za-km-z]{30,}\b")', r'[1-9A-HJ-NP-Za-km-z]{29,}\b")'),
    ("base58 from 31 characters", r'[1-9A-HJ-NP-Za-km-z]{30,}\b")', r'[1-9A-HJ-NP-Za-km-z]{31,}\b")'),
    ("base58 without a letter", '(?=[1-9]*[A-HJ-NP-Za-km-z])', ''),
    ("IP port left in", r'(?::\d+)?\b")', r'\b")'),
    ("dotted numbers split", NUM, NUM.replace(r'(?:\.\d+)*', '')),
    ("minus sign never taken", NUM, NUM.replace(r'(?:(?<![^\s(=:,])-)?', '')),
    ("minus sign always taken", NUM, NUM.replace(r'(?:(?<![^\s(=:,])-)?', '-?')),
    ("minus after ( not a sign", NUM, NUM.replace(r'[^\s(=:,]', r'[^\s=:,]')),
    ("minus after = not a sign", NUM, NUM.replace(r'[^\s(=:,]', r'[^\s(:,]')),
    ("minus after : not a sign", NUM, NUM.replace(r'[^\s(=:,]', r'[^\s(=,]')),
    ("minus after , not a sign", NUM, NUM.replace(r'[^\s(=:,]', r'[^\s(=:]')),
    ("family cut at 79", 'FAMILY_MAX = 80', 'FAMILY_MAX = 79'),
    ("family cut at 81", 'FAMILY_MAX = 80', 'FAMILY_MAX = 81'),
    ("cut family has no dots", 'return s[:FAMILY_MAX] + "..."', 'return s[:FAMILY_MAX]'),
    ("empty message has no label", 'return "(empty message)"', 'return ""'),
    ("milliseconds from 2 digits", 'int((frac + "000")[:3])', 'int((frac + "000")[:2])'),
    ("short fraction padded on the left", 'int((frac + "000")[:3])', 'int(("000" + frac)[:3])'),
    ("epoch ignores the second", 'int(stamp[17:19]), 0, 0, 0))', '0, 0, 0, 0))'),
    ("epoch ignores the month", 'int(stamp[5:7]), int(stamp[8:10]),', '12, int(stamp[8:10]),'),
    ("milliseconds factor 100", 'epoch(stamp) * 1000 +', 'epoch(stamp) * 100 +'),
    ("unknown-size constant wrong", 'UNKNOWN_SIZE = 2 ** 64 - 1', 'UNKNOWN_SIZE = 2 ** 63 - 1'),
    ("product check is <=", 'free_pages * page_size == free_space', 'free_pages * page_size <= free_space'),
    ("part pages counted", ' and page_size > 0 and file_size % page_size == 0', ' and page_size > 0'),
    ("page size 0 not guarded", ' and page_size > 0 and file_size', ' and file_size'),
    ("unknown size used as a size", 'whole = out["file_size_known"] and page_size', 'whole = page_size'),
    ("implied max subtracts", 'free_pages + out["pages_in_file"] if whole', 'free_pages - out["pages_in_file"] if whole'),
    ("pages in file off by one", 'file_size // page_size if whole', 'file_size // page_size + 1 if whole'),
    ("512 MB limit inclusive", 'free_space < MB512', 'free_space <= MB512'),
    ("512 MB in decimal", 'MB512 = 512 * 1024 * 1024', 'MB512 = 512 * 1000 * 1000'),
    ("hash of stripped lines", 'sha.update(raw)', 'sha.update(raw.strip())'),
    ("line length without its ending", 'n = len(raw)', 'n = len(raw.rstrip(b"\\r\\n"))'),
    ("file bytes one short per line", 'total_bytes += n', 'total_bytes += n - 1'),
    ("file lines counted twice", 'total_lines += 1', 'total_lines += 2'),
    ("final newline not checked", 'ends_with_newline = raw.endswith(b"\\n")', 'ends_with_newline = True'),
    ("every line counted as CRLF", 'if raw.endswith(b"\\r\\n"):', 'if raw.endswith(b"\\n"):'),
    ("longest is the shortest", 'if n > longest:', 'if n < longest:'),
    ("blank lines not seen", 'if not raw.strip():', 'if not raw:'),
    ("lines before the first entry not separated", 'if current is None:\n                orphan_lines += 1', 'if False:\n                orphan_lines += 1'),
    ("orphan bytes counted as 1", 'orphan_bytes += n', 'orphan_bytes += 1'),
    ("continuation bytes not given to the entry", '                current[1] += 1\n                current[2] += n\n', '                current[1] += 1\n'),
    ("continuation lines not given to the entry", '                current[1] += 1\n                current[2] += n\n', '                current[2] += n\n'),
    ("continuation bytes counted as 1", 'cont_bytes += n', 'cont_bytes += 1'),
    ("continuation lines not counted", 'cont_lines += 1', 'cont_lines += 0'),
    ("unknown severity test inverted", 'if f["severity"] not in SEVERITIES:', 'if f["severity"] in SEVERITIES:'),
    ("FTL missing from the known severities", '"ERR", "FTL")', '"ERR")'),
    ("cells not split by hour", 'key = (f["hour"], f["partition"]', 'key = ("", f["partition"]'),
    ("family is the raw message", 'family_of(f["message"]))', 'f["message"])'),
    ("entries per cell not counted", '        current[0] += 1\n        current[1] += 1\n        current[2] += n\n        if first', '        current[1] += 1\n        current[2] += n\n        if first'),
    ("entry bytes not counted", '        current[1] += 1\n        current[2] += n\n        if first', '        current[1] += 1\n        if first'),
    ("total entries not counted", '        entries += 1\n', '        entries += 0\n'),
    ("first entry = first line of the file", 'if first is None or f["stamp"] < first:', 'if first is None:'),
    ("last entry = last line of the file", 'if last is None or f["stamp"] > last:', 'if True:'),
    ("free-space line only under /var", '.startswith("Transaction DB pathname: "):', '.startswith("Transaction DB pathname: /var"):'),
    ("unparsed free-space lines not counted", 'free_unparsed += 1', 'pass'),
    ("free-space value sets not counted", 'free[t] = free.get(t, 0) + 1', 'free[t] = 1'),
    ("gap rounded down", 'gap = int(round((ms - free_prev_ms) / 1000.0))', 'gap = int((ms - free_prev_ms) / 1000.0)'),
    ("gap from whole seconds", 'ms = epoch_ms(f["stamp"], f["frac"])', 'ms = epoch_ms(f["stamp"], "")'),
    ("gap from the first line, not the previous", '            free_prev_ms = ms\n', '            free_prev_ms = free_prev_ms or ms\n'),
    ("span reversed", 'span = epoch(last) - epoch(first) if first else 0', 'span = epoch(first) - epoch(last) if first else 0'),
    ("rows not sorted", 'for k, v in sorted(cells.items())]', 'for k, v in cells.items()]'),
    ("row lines and bytes swapped", '"entries": v[0], "lines": v[1], "bytes": v[2]}', '"entries": v[0], "lines": v[2], "bytes": v[1]}'),
    ("input name lost", '"input": {"name": name,', '"input": {"name": "",'),
    ("value sets not sorted", 'for t, c in sorted(free.items())]', 'for t, c in free.items()]'),
    ("gzip not detected", 'if magic == b"\\x1f\\x8b":', 'if False:'),
    ("everything opened as gzip", 'if magic == b"\\x1f\\x8b":', 'if True:'),
    ("percent not multiplied", 'round(100.0 * part / whole, 2)', 'round(1.0 * part / whole, 2)'),
    ("percent rounded to 1 place", 'part / whole, 2) if whole', 'part / whole, 1) if whole'),
    ("groups sorted smallest first", 'key=lambda kv: (-kv[1][2], kv[0]))', 'key=lambda kv: (kv[1][2], kv[0]))'),
    ("group ties not ordered by key", 'key=lambda kv: (-kv[1][2], kv[0]))', 'key=lambda kv: (-kv[1][2],))'),
    ("group entries counts rows", 'a[0] += r["entries"]', 'a[0] += 1'),
    ("group lines not summed", 'a[1] += r["lines"]', 'a[1] = r["lines"]'),
    ("per day uses an hour", 'amount * 86400.0 / span_seconds', 'amount * 3600.0 / span_seconds'),
    ("gzip ratio upside down", '"ratio": stored / raw if raw else None', '"ratio": raw / stored if raw else None'),
    ("uncompressed files in the ratio", 'comp = [f for f in rot["files"] if f.get("compressed")]', 'comp = [f for f in rot["files"] if f.get("raw_bytes")]'),
    ("bytes on disk from compressed files only", '"on_disk_bytes": sum(f["stored_bytes"] for f in rot["files"])', '"on_disk_bytes": sum(f["stored_bytes"] for f in comp)'),
    ("ratio min is the max", '"ratio_min": min(ratios)', '"ratio_min": max(ratios)'),
    ("ratio max is the min", '"ratio_max": max(ratios)', '"ratio_max": min(ratios)'),
    ("file count from compressed files", '"files": len(rot["files"]),', '"files": len(comp),'),
    ("history in minutes", '- epoch(rot["oldest_first_entry"])) / 3600.0', '- epoch(rot["oldest_first_entry"])) / 60.0'),
    ("history reversed", '(epoch(rot["listing_time"]) - epoch(rot["oldest_first_entry"]))', '(epoch(rot["oldest_first_entry"]) - epoch(rot["listing_time"]))'),
    ("gzip budget ignores the days", 'bytes_per_day * d * ratio if ratio', 'bytes_per_day * ratio if ratio'),
    ("raw budget ignores the days", '"raw_bytes": bytes_per_day * d,', '"raw_bytes": bytes_per_day,'),
    ("MB is binary", 'return "%.1f" % (n / 1e6)', 'return "%.1f" % (n / 1048576.0)'),
    ("GB is binary", 'return "%.2f" % (n / 1e9)', 'return "%.2f" % (n / 1073741824.0)'),
    ("size switches to GB at 1 GiB", 'if n >= 1e9 else', 'if n >= 1073741824 else'),
    ("size always in GB", 'if n >= 1e9 else', 'if True else'),
    ("size MB is binary", '("%.0f MB" % (n / 1e6))', '("%.0f MB" % (n / 1048576.0))'),
    ("pipe not escaped", 'return s.replace("|", "\\\\|").replace("`", "\'")', 'return s.replace("`", "\'")'),
    ("backtick not replaced", 'return s.replace("|", "\\\\|").replace("`", "\'")', 'return s.replace("|", "\\\\|")'),
    ("size row shows lines", '"%d bytes (%s MB)" % (B, mb(B))', '"%d bytes (%s MB)" % (L, mb(B))'),
    ("span hours in minutes", '(span, span / 3600.0)', '(span, span / 60.0)'),
    ("orphans left out of the sum", 'counted = sum(r["bytes"] for r in rows) + tot["orphan_bytes"]', 'counted = sum(r["bytes"] for r in rows)'),
    ("orphan lines left out of the sum", 'counted_l = sum(r["lines"] for r in rows) + tot["orphan_lines"]', 'counted_l = sum(r["lines"] for r in rows)'),
    ("sum check always passes", 'if (counted, counted_l) == (B, L) else', 'if True else'),
    ("sum check ignores lines", 'if (counted, counted_l) == (B, L) else', 'if counted == B else'),
    ("sum check ignores bytes", 'if (counted, counted_l) == (B, L) else', 'if counted_l == L else'),
    ("rate per second swapped", '"%.1f" % (L / span), "%.0f" % (B / span)', '"%.1f" % (B / span), "%.0f" % (L / span)'),
    ("rate per hour uses a minute", '"%.0f" % (L * 3600.0 / span)', '"%.0f" % (L * 60.0 / span)'),
    ("bytes per hour uses a minute", 'mb(B * 3600.0 / span)', 'mb(B * 60.0 / span)'),
    ("lines per day from bytes", '"%.0f" % per_day(L, span), "%s MB" % mb(per_day(B, span))', '"%.0f" % per_day(B, span), "%s MB" % mb(per_day(B, span))'),
    ("bytes per entry divides by lines", '"%.0f" % (v[2] / v[0])', '"%.0f" % (v[2] / v[1])'),
    ("top limit ignored", 'for k, v in fams[:top]:', 'for k, v in fams:'),
    ("family count is the limit", '% (len(fams), min(top, len(fams))), ""]', '% (top, min(top, len(fams))), ""]'),
    ("running total not accumulated", '        cum += v[2]\n', '        cum = v[2]\n'),
    ("hours sorted by size", 'hours = sorted(group(rows, ["hour"]), key=lambda kv: kv[0])', 'hours = group(rows, ["hour"])'),
    ("product column inverted", '"yes" if v["product_matches"] else "NO"', '"NO" if v["product_matches"] else "yes"'),
    ("below-512 column inverted", '"YES" if v["free_space_below_512mb"] else "no"', '"no" if v["free_space_below_512mb"] else "YES"'),
    ("unknown size shown as a number", 'v["file_size"] if v["file_size_known"] else "unknown"', 'v["file_size"]'),
    ("budget attempted without rotation data", 'if rot is not None and span:', 'if span:'),
    ("N-to-1 figure not inverted", '1 / rf["ratio"], rf["ratio_min"]', 'rf["ratio"], rf["ratio_min"]'),
    ("budget rate from lines", 'bpd = per_day(B, span)', 'bpd = per_day(L, span)'),
    ("history shown in whole hours", '("%.1f hours" % rf["history_hours"])', '("%.0f hours" % rf["history_hours"])'),
    ("default top is 10", 'r.add_argument("--top", type=int, default=25)', 'r.add_argument("--top", type=int, default=10)'),
    ("default days lack 30", 'r.add_argument("--days", default="2,7,14,30")', 'r.add_argument("--days", default="2,7,14")'),
    ("default name keeps the folder", 'a.name or a.file.rsplit("/", 1)[-1]', 'a.name or a.file'),
    ("JSON keys not sorted", 'json.dump(res, f, indent=1, sort_keys=True)', 'json.dump(res, f, indent=1, sort_keys=False)'),
    ("JSON has no final newline", '            json.dump(res, f, indent=1, sort_keys=True)\n            f.write("\\n")\n', '            json.dump(res, f, indent=1, sort_keys=True)\n'),
    ("summary counts rows, not families", 'len({(x["partition"], x["severity"], x["family"]) for x in res["rows"]})', 'len(res["rows"])'),
    ("rotation file ignored", '    if a.rotation:\n', '    if False:\n'),
]


class Collector:
    def __init__(self):
        self.first = None

    def write(self, text):
        if self.first is None and text.startswith("FAIL"):
            self.first = text[6:].split(":")[0]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    with open(os.path.join(HERE, "logbudget.py")) as fh:
        source = fh.read()
    tmp = tempfile.mkdtemp(prefix="logbudget-mutants.")
    caught = survived = bad = 0
    try:
        for i, (what, old, new) in enumerate(MUTANTS, 1):
            n = source.count(old)
            if n != 1 or old == new:
                bad += 1
                print("%3d  NOT APPLIED (text found %d times)  %s" % (i, n, what))
                continue
            path = os.path.join(tmp, "mutant_%03d.py" % i)
            with open(path, "w") as fh:
                fh.write(source.replace(old, new))
            col = Collector()
            try:
                mod = load(path, "mutant_%03d" % i)
                passed, failed = selftest.run(mod, col)
                detail = "%d checks failed, first: %s" % (failed, col.first) if failed else ""
            except Exception as exc:  # a crash also means the change was noticed
                failed = 1
                detail = "crashed: %s" % type(exc).__name__
            if failed:
                caught += 1
                print("%3d  caught    %s  [%s]" % (i, what, detail))
            else:
                survived += 1
                print("%3d  SURVIVED  %s" % (i, what))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d mutants: %d caught, %d survived, %d not applied" % (len(MUTANTS), caught, survived, bad))
    return 0 if survived == 0 and bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
