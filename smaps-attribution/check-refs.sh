#!/bin/sh
# check-refs.sh - check every source reference of NOTE.md against the tagged sources.
#
#   sh check-refs.sh            (needs curl and awk; reads refs.tsv)
#
# Fetches each file named in refs.tsv once from its public repository at the tag
# (glibc 2.39, Linux v7.0, postfiatd v1.0.9) into a temporary folder (removed
# afterwards) and checks that the given text is on the given line.
# Exit 0 = every reference holds.
set -u
cd "$(dirname "$0")" || exit 2
base() {
    case "$1" in
        glibc) echo https://raw.githubusercontent.com/bminor/glibc/glibc-2.39 ;;
        linux) echo https://raw.githubusercontent.com/torvalds/linux/v7.0 ;;
        postfiatd) echo https://raw.githubusercontent.com/postfiatorg/postfiatd/v1.0.9 ;;
        *) echo "" ;;
    esac
}
T=$(mktemp -d "${TMPDIR:-/tmp}/smapsrefs.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
TAB=$(printf '\t')
bad=0; n=0
grep -v '^#' refs.tsv | cut -f1,2 | sort -u > "$T/files"
while IFS="$TAB" read -r s p; do
    b=$(base "$s"); [ -n "$b" ] || { echo "UNKNOWN SOURCE $s"; bad=$((bad+1)); continue; }
    f="$T/${s}_$(echo "$p" | tr '/' '_')"
    curl -fsS -o "$f" "$b/$p" || { echo "FETCH FAILED $s $p"; bad=$((bad+1)); continue; }
    echo "$($SHA "$f" | cut -d' ' -f1)  $s $p"
done < "$T/files"
while IFS="$TAB" read -r s p l t; do
    case "$s" in '#'*) continue;; esac
    n=$((n+1))
    f="$T/${s}_$(echo "$p" | tr '/' '_')"
    [ -f "$f" ] || continue
    if ! awk -v l="$l" -v t="$t" 'NR==l { if (index($0, t)) ok=1 } END { exit ok ? 0 : 1 }' "$f"; then
        echo "MISMATCH $s $p:$l  expected: $t"; bad=$((bad+1))
    fi
done < refs.tsv
echo "$n references checked, $bad problems"
[ "$bad" -eq 0 ]
