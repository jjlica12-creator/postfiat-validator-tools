#!/bin/sh
# check-refs.sh - check every source reference of NOTE.md against the tagged source.
#
#   sh check-refs.sh            (needs curl and awk; reads refs.tsv)
#
# Fetches each file named in refs.tsv once from the public repository at tag
# v1.0.9 into a temporary folder (removed afterwards) and checks that the given
# text is on the given line.  Exit 0 = every reference holds.
set -u
cd "$(dirname "$0")" || exit 2
BASE=https://raw.githubusercontent.com/postfiatorg/postfiatd/v1.0.9
T=$(mktemp -d "${TMPDIR:-/tmp}/countsrefs.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
bad=0; n=0
for p in $(grep -v '^#' refs.tsv | cut -f1 | sort -u); do
    f="$T/$(echo "$p" | tr '/' '_')"
    curl -fsS -o "$f" "$BASE/$p" || { echo "FETCH FAILED $p"; bad=$((bad+1)); continue; }
    echo "$($SHA "$f" | cut -d' ' -f1)  $p"
done
while IFS="$(printf '\t')" read -r p l t; do
    case "$p" in '#'*) continue;; esac
    n=$((n+1))
    f="$T/$(echo "$p" | tr '/' '_')"
    [ -f "$f" ] || continue
    if ! awk -v l="$l" -v t="$t" 'NR==l { if (index($0, t)) ok=1 } END { exit ok ? 0 : 1 }' "$f"; then
        echo "MISMATCH $p:$l  expected: $t"; bad=$((bad+1))
    fi
done < refs.tsv
echo "$n references checked, $bad problems"
[ "$bad" -eq 0 ]
