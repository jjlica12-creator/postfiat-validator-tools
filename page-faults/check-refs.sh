#!/bin/bash
# Check every row of refs.tsv (tag, repository, path, line, text) against the
# file at that tag, fetched from raw.githubusercontent.com into a temp folder.
# Use: bash check-refs.sh      Exit 0 when every row is found on its line.
set -u
D=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d "${TMPDIR:-/tmp}/pagefaults-refs.XXXXXX"); trap 'rm -rf "$T"' EXIT
ok=0; bad=0
while IFS=$'\t' read -r tag repo file line text; do
  case "$tag" in ''|'#'*) continue;; esac
  c="$T/$(printf '%s' "$tag-$repo-$file" | tr '/' '_')"
  [ -s "$c" ] || curl -fsSL -m 60 "https://raw.githubusercontent.com/$repo/$tag/$file" -o "$c" || true
  if [ -s "$c" ] && sed -n "${line}p" "$c" | grep -qF -- "$text"; then ok=$((ok+1)); echo "ok   $repo@$tag $file:$line"
  else bad=$((bad+1)); echo "FAIL $repo@$tag $file:$line"; fi
done < "$D/refs.tsv"
echo "refs=$((ok+bad)) ok=$ok failed=$bad"
[ "$bad" -eq 0 ] && [ "$ok" -gt 0 ]
