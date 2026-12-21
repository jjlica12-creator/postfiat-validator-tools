#!/bin/bash
# Fetches the source files cited in fields.json at the cited tag into a folder
# (default .source), for `ledgerhdr.py refs --source .source`. Text files only.
# Usage: fetch_source.sh [folder]
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/.source}"
BASE=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_raw_url"])' "$HERE/fields.json")
python3 -c 'import json,sys; print("\n".join(sorted({r["file"] for r in json.load(open(sys.argv[1]))["refs"].values()})))' "$HERE/fields.json" |
while read -r f; do
  mkdir -p "$OUT/$(dirname "$f")"
  curl -fsS "$BASE/$f" -o "$OUT/$f" && echo "fetched $f ($(wc -l < "$OUT/$f" | tr -d ' ') lines)" || { echo "FAILED $f"; exit 1; }
done
