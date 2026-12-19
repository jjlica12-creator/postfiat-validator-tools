#!/usr/bin/env python3
"""make_fixtures.py - write fixtures/snapshots/<case>.json from fixtures/cases.json.

Each case names a base snapshot (fixtures/base/<base>.json) and a patch: a list of
["set", "dotted.path", value] and ["del", "dotted.path"] steps. All snapshots are
synthetic. --check writes nothing and fails if a file on disk differs.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures")


def apply(snap, patch):
    out = copy.deepcopy(snap)
    for step in patch:
        parts = step[1].split(".")
        cur = out
        for p in parts[:-1]:
            cur = cur[p]
        if step[0] == "set":
            cur[parts[-1]] = step[2]
        elif step[0] == "del":
            del cur[parts[-1]]
        else:
            raise SystemExit(f"unknown patch step {step[0]}")
    return out


def main():
    check = "--check" in sys.argv[1:]
    with open(os.path.join(FIX, "cases.json"), encoding="utf-8") as f:
        cases = json.load(f)["cases"]
    differ = 0
    names = set()
    for c in cases:
        with open(os.path.join(FIX, "base", c["base"] + ".json"), encoding="utf-8") as f:
            base = json.load(f)
        body = json.dumps(apply(base, c["patch"]), indent=1, sort_keys=True) + "\n"
        path = os.path.join(FIX, "snapshots", c["name"] + ".json")
        names.add(c["name"] + ".json")
        if check:
            try:
                with open(path, encoding="utf-8") as f:
                    same = f.read() == body
            except OSError:
                same = False
            differ += 0 if same else 1
            if not same:
                print(f"DIFFERS {c['name']}")
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
    extra = sorted(set(os.listdir(os.path.join(FIX, "snapshots"))) - names)
    for name in extra:
        print(f"EXTRA {name}")
    print(f"make_fixtures: cases={len(cases)} {'differ' if check else 'written'}={differ if check else len(cases)} extra={len(extra)}")
    return 1 if (differ or extra) else 0


if __name__ == "__main__":
    sys.exit(main())
