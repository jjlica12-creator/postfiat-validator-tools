#!/usr/bin/env python3
"""fake_node.py DIR [LOG] - stand-in for a node, for the self-test only.

Reads one JSON-RPC request on stdin and prints DIR/<method>.json. With LOG, appends the
request it received, so the test can check exactly what the collector sent.
"""
import json
import os
import sys

request = sys.stdin.read()
if len(sys.argv) > 2:
    with open(sys.argv[2], "a", encoding="utf-8") as f:
        f.write(request + "\n")
method = json.loads(request)["method"]
with open(os.path.join(sys.argv[1], method + ".json"), encoding="utf-8") as f:
    sys.stdout.write(f.read())
