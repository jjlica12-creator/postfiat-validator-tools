#!/usr/bin/env python3
"""fake_rpc.py DIR [LOG] - stand-in for a node in the self-test. Reads one JSON-RPC body on stdin
and prints the saved response for that call from DIR. Appends the request to LOG when given."""
import json
import os
import sys

FILES = {"ledger:closed": "ledger_closed_header.json", "ledger:validated": "ledger_validated_header.json"}


def main():
    body = json.loads(sys.stdin.read())
    method = body.get("method", "")
    params = (body.get("params") or [{}])[0]
    if len(sys.argv) > 2:
        with open(sys.argv[2], "a") as f:
            f.write(json.dumps({"method": method, "params": params}, sort_keys=True) + "\n")
    name = FILES.get("%s:%s" % (method, params.get("ledger_index")), method + ".json")
    path = os.path.join(sys.argv[1], name)
    if not os.path.exists(path):
        print(json.dumps({"result": {"status": "error", "error": "unknownCmd"}}))
        return
    with open(path) as f:
        sys.stdout.write(f.read())


if __name__ == "__main__":
    main()
