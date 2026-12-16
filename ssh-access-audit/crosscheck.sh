#!/usr/bin/env bash
# crosscheck.sh SNAPSHOT_DIR RESULT.json
# Recount the main numbers of an audit with grep/awk straight from the snapshot files
# and compare them with the tool's JSON result. Prints one MATCH/MISMATCH line per
# number (counts only, no addresses or names). Exit 0 when everything matches, else 1.
set -u
S=$1; R=$2
J=$S/sshd_journal.txt; SU=$S/sudo_journal.txt
tool() { python3 -c 'import json,sys; v=json.load(open(sys.argv[1]))["counts"].get(sys.argv[2]); print(",".join(map(str,v)) if isinstance(v,list) else v)' "$R" "$1"; }
src_before_port() { awk '{for(i=NF;i>1;i--) if($i=="port"){print $(i-1); break}}'; }
FAILRE='\]: (Invalid user .* from [^ ]+ port [0-9]+|(Connection closed by|Disconnected from|Disconnecting) authenticating user [^ ]+ [^ ]+ port [0-9]+)'
bad=0
cmp() { # name independent-value
  t=$(tool "$1")
  if [ "$t" = "$2" ]; then echo "MATCH    $1 tool=$t independent=$2"; else echo "MISMATCH $1 tool=$t independent=$2"; bad=1; fi
}
cmp sshd_lines          "$(grep -cE '^[^ ]+ [^ ]+ [A-Za-z0-9_-]+\[[0-9]+\]: ' "$J")"
cmp accepted            "$(grep -cE '\]: Accepted [^ ]+ for ' "$J")"
cmp accepted_publickey  "$(grep -cE '\]: Accepted publickey for ' "$J")"
cmp accepted_password   "$(grep -cE '\]: Accepted (password|keyboard-interactive) for ' "$J")"
cmp accepted_sources    "$(grep -E '\]: Accepted [^ ]+ for ' "$J" | src_before_port | sort -u | wc -l | tr -d ' ')"
cmp accepted_users      "$(grep -E '\]: Accepted [^ ]+ for ' "$J" | sed -E 's/.*\]: Accepted [^ ]+ for ([^ ]+) from .*/\1/' | sort -u | wc -l | tr -d ' ')"
cmp accepted_keys       "$(grep -E '\]: Accepted publickey for ' "$J" | grep -oE 'SHA256:[^ ]+' | sort -u | wc -l | tr -d ' ')"
cmp invalid_user        "$(grep -cE '\]: Invalid user .* from [^ ]+ port [0-9]+' "$J")"
cmp auth_preauth_end    "$(grep -cE '\]: (Connection closed by|Disconnected from|Disconnecting) authenticating user [^ ]+ [^ ]+ port [0-9]+' "$J")"
fv=$(grep -E '\]: Failed [^ ]+ for .* from [^ ]+ port [0-9]+' "$J" | grep -vc '\]: Failed [^ ]* for invalid user ')
cmp failed_valid_user   "$fv"
fe=$(( $(grep -cE "$FAILRE" "$J") + fv ))
cmp failed_events       "$fe"
cmp failed_sources      "$( { grep -E "$FAILRE" "$J"; grep -E '\]: Failed [^ ]+ for .* from [^ ]+ port [0-9]+' "$J" | grep -v '\]: Failed [^ ]* for invalid user '; } | src_before_port | sort -u | wc -l | tr -d ' ')"
H=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["window_hours"])' "$R")
cmp failed_per_hour     "$(awk -v n="$fe" -v h="$H" 'BEGIN{printf "%s", sprintf("%.2f", n/h)+0}')"
cmp throttle_drops      "$(grep -cE '\]: drop connection #' "$J")"
cmp throttle_dropped    "$(grep -E '\]: exited MaxStartups throttling after [^ ]+, [0-9]+ connections dropped' "$J" | awk '{s+=$(NF-2)} END{print s+0}')"
cmp throttle_starts     "$(grep -c 'beginning MaxStartups throttling' "$J")"
cmp sudo_commands       "$(grep -E ' sudo\[[0-9]+\]: +[^ ]+ : ' "$SU" | grep 'COMMAND=' | grep -v -e 'NOT in sudoers' -e 'incorrect password' -e 'command not allowed' -e 'a password is required' | wc -l | tr -d ' ')"
cmp sudo_not_in_sudoers "$(grep -E ' sudo\[[0-9]+\]: +[^ ]+ : ' "$SU" | grep -c 'NOT in sudoers')"
cmp authorized_keys     "$(grep -vc '^#' "$S/authorized_keys.txt")"
cmp public_listen_ports "$(awk '$1=="LISTEN"{print $4}' "$S/listen.txt" | grep -vE '^(127\.|\[::1\]:)' | sed -E 's/.*://' | sort -un | paste -sd, -)"
echo "crosscheck: $([ $bad = 0 ] && echo all MATCH || echo MISMATCH found)"
exit $bad
