#!/usr/bin/env python3
"""refcheck.py - fetch every page listed in refs.tsv and look for the expected text.
Needs network access; reads only public pages. Prints one line per reference."""
import sys
sys.dont_write_bytecode = True
import hashlib
import html
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
cache = {}
bad = 0
for line in open(os.path.join(HERE, "refs.tsv")):
    line = line.rstrip("\n")
    if not line or line.startswith("#"):
        continue
    rid, url, rx, claim = line.split("\t")
    if url not in cache:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "refcheck/1"})
            cache[url] = urllib.request.urlopen(req, timeout=40).read()
        except Exception as e:
            cache[url] = e
    body = cache[url]
    if isinstance(body, Exception):
        print("%s FETCH-FAILED %s (%s)" % (rid, url, body))
        bad += 1
        continue
    text = body.decode("utf-8", "replace")
    if "<html" in text[:2000].lower() or "<!doctype" in text[:200].lower():
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"\s+", " ", text)
    found = re.search(rx, text) is not None
    bad += 0 if found else 1
    print("%s %s sha256=%s bytes=%d %s" % (rid, "OK  " if found else "FAIL", hashlib.sha256(body).hexdigest()[:16], len(body), url))
print("references: %d checked, %d not confirmed" % (len([1 for l in open(os.path.join(HERE, 'refs.tsv')) if l.strip() and not l.startswith('#')]), bad))
sys.exit(1 if bad else 0)
