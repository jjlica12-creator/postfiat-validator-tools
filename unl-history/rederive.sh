#!/bin/sh
# Re-derive selected figures of the report with jq, straight from the fetched round
# files, and compare them with result.json. Shares no code with unl_history.py.
#   usage: rederive.sh DATA_DIR result.json
# Prints one MATCH / MISMATCH line per figure; exit status 1 if any figure differs.
set -u
D=${1:?data dir}; R=${2:?result.json}
bad=0

unl()    { if [ -f "$D/rounds/$1/outputs/selected_unl.json" ]; then echo "$D/rounds/$1/outputs/selected_unl.json"; else echo "$D/rounds/$1/unl.json"; fi; }
model()  { if [ -f "$D/rounds/$1/outputs/validator_scores.json" ]; then echo "$D/rounds/$1/outputs/validator_scores.json"; else echo "$D/rounds/$1/scores.json"; fi; }
final()  { echo "$D/rounds/$1/outputs/final_scores.json"; }
pad()    { printf '%03d' "$1"; }

cmp() { # name, jq value, report value
  if [ "$2" = "$3" ]; then echo "MATCH     $1: jq=$2 report=$3"; else echo "MISMATCH  $1: jq=$2 report=$3"; bad=1; fi
}
row() { jq -r --argjson n "$1" ".rounds[] | select(.round==\$n) | $2" "$R"; }
step() { jq -r --argjson a "$1" --argjson b "$2" ".movement.steps[] | select(.from==\$a and .to==\$b) | $3" "$R"; }

# --- round 36: seats, candidates and the two boundary scores, from the final scores
n=036
cmp "round 36 seats" "$(jq '.unl | length' "$(unl $n)")" "$(row 36 .seats)"
cmp "round 36 candidates" "$(jq '.scores | length' "$(final $n)")" "$(row 36 .candidates)"
cmp "round 36 lowest inside" "$(jq --slurpfile u "$(unl $n)" '[.scores[] | select(.master_key as $k | $u[0].unl | index($k)) | .final_score] | min' "$(final $n)")" "$(row 36 .lowest_inside)"
cmp "round 36 highest outside" "$(jq --slurpfile u "$(unl $n)" '[.scores[] | select(.master_key as $k | $u[0].unl | index($k) | not) | .final_score] | max' "$(final $n)")" "$(row 36 .highest_outside)"

# --- round 35: how many unseated validators scored above the lowest seated one
n=035
cmp "round 35 outsiders above lowest" "$(jq --slurpfile u "$(unl $n)" '([.scores[] | select(.master_key as $k | $u[0].unl | index($k)) | .final_score] | min) as $low | [.scores[] | select(.master_key as $k | $u[0].unl | index($k) | not) | select(.final_score > $low)] | length' "$(final $n)")" "$(row 35 .outsiders_above_lowest)"

# --- round 10 (model score only): boundary scores from the model's score
n=010
cmp "round 10 lowest inside" "$(jq --slurpfile u "$(unl $n)" '[.validator_scores[] | select(.master_key as $k | $u[0].unl | index($k)) | .score] | min' "$(model $n)")" "$(row 10 .lowest_inside)"
cmp "round 10 highest outside" "$(jq --slurpfile u "$(unl $n)" '[.validator_scores[] | select(.master_key as $k | $u[0].unl | index($k) | not) | .score] | max' "$(model $n)")" "$(row 10 .highest_outside)"

# --- seats gained and lost: 24->25 (the UNL grew), 26->27, and 5->6 (old flat layout)
for pair in "24 25" "26 27" "5 6"; do
  set -- $pair
  a=$(unl "$(pad "$1")"); b=$(unl "$(pad "$2")")
  cmp "round $2 gained" "$(jq -n --slurpfile a "$a" --slurpfile b "$b" '$b[0].unl - $a[0].unl | length')" "$(row "$2" .gained)"
  cmp "round $2 lost" "$(jq -n --slurpfile a "$a" --slurpfile b "$b" '$a[0].unl - $b[0].unl | length')" "$(row "$2" .lost)"
done

# --- totals over every step: seats lost, seats entered, steps with a change
lost=0; entered=0; changed=0; prev=""
for n in $(jq -r '.rounds[].round' "$R"); do
  cur=$(unl "$(pad "$n")")
  if [ -n "$prev" ]; then
    l=$(jq -n --slurpfile a "$prev" --slurpfile b "$cur" '$a[0].unl - $b[0].unl | length')
    e=$(jq -n --slurpfile a "$prev" --slurpfile b "$cur" '$b[0].unl - $a[0].unl | length')
    lost=$((lost + l)); entered=$((entered + e))
    if [ $((l + e)) -gt 0 ]; then changed=$((changed + 1)); fi
  fi
  prev=$cur
done
cmp "seats lost, all steps" "$lost" "$(jq .facts.seat_losses "$R")"
cmp "seats entered, all steps" "$entered" "$(jq .facts.seat_entries "$R")"
cmp "steps with a seat change" "$changed" "$(jq .facts.steps_with_change "$R")"

# --- tenure: validators ever seated, and validators seated in every usable round
files=""
for n in $(jq -r '.rounds[].round' "$R"); do files="$files $(unl "$(pad "$n")")"; done
# shellcheck disable=SC2086
cmp "validators ever seated" "$(jq -s '[.[].unl[]] | unique | length' $files)" "$(jq .facts.ever_seated "$R")"
# shellcheck disable=SC2086
cmp "validators seated in every round" "$(jq -s 'length as $n | [.[].unl[]] | group_by(.) | map(select(length == $n)) | length' $files)" "$(jq .facts.seated_every_round "$R")"

# --- score movement: model score 33->34, final score 35->36 (mean absolute change, 2 decimals)
mean_abs='def r2: (. * 100 | round) / 100;
  ($a[0] | map({key: .master_key, value: .s}) | from_entries) as $A
  | [$b[0][] | select($A[.master_key] != null) | (.s - $A[.master_key]) | fabs] | (add / length | r2), length'
ma=$(jq '[.validator_scores[] | {master_key, s: .score}]' "$(model 033)"); mb=$(jq '[.validator_scores[] | {master_key, s: .score}]' "$(model 034)")
set -- $(jq -n --argjson a "[$ma]" --argjson b "[$mb]" "$mean_abs")
cmp "step 33->34 model mean change" "$1" "$(step 33 34 .model_mean)"
cmp "step 33->34 validators in both" "$2" "$(step 33 34 .validators)"
fa=$(jq '[.scores[] | {master_key, s: .final_score}]' "$(final 035)"); fb=$(jq '[.scores[] | {master_key, s: .final_score}]' "$(final 036)")
set -- $(jq -n --argjson a "[$fa]" --argjson b "[$fb]" "$mean_abs")
cmp "step 35->36 final mean change" "$1" "$(step 35 36 .final_mean)"

if [ $bad -eq 0 ]; then echo "rederive: all figures match"; else echo "rederive: MISMATCH found"; fi
exit $bad
