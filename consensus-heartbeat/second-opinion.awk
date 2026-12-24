# second-opinion.awk - count the main figures of REPORT.md a second way.
#
#   gzip -dc sample-run/heartbeat-lines.log.gz | awk -f second-opinion.awk
#
# Shares no code with hbdecode.py: it looks for fixed pieces of text with
# index() and match() and never splits a line into clauses.  Times are taken
# as nanoseconds since midnight (a gap across midnight gets one day added);
# a gap is rounded to milliseconds after the subtraction, halves up.
function after(s, key,    i, r) {          # the number that follows key
    i = index(s, key); if (!i) return "";
    r = substr(s, i + length(key)); match(r, /^-?[0-9]+/);
    return substr(r, 1, RLENGTH)
}
function times(s, key,    n, i) {           # how often key occurs in s
    n = 0
    while ((i = index(s, key)) > 0) { n++; s = substr(s, i + length(key)) }
    return n
}
index($0, " NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration ") == 0 { other++; next }
{
    hb++
    split($2, t, /[:.]/)
    ns = ((t[1] * 60 + t[2]) * 60 + t[3]) * 1000000000 + t[4]
    if (hb > 1) {
        g = ns - prev; if (g < 0) g += 86400 * 1000000000
        ms = int((g + 500000) / 1000000)
        if (gaps == 0 || ms < gmin) gmin = ms
        if (ms > gmax) gmax = ms
        if (ms >= 1500) late++
        gaps++
    }
    prev = ns
    d = after($0, "Heartbeat Timer: duration "); dm = after($0, "Heartbeat Timer: duration " d ".")
    dur = d * 1000 + dm; if (dur > durmax) durmax = dur; if (dur >= 10) dur10++
    if (index($0, " mode: proposing. ")) proposing++
    if (index($0, ". Phase open. ")) p_open++
    if (index($0, ". Phase establish. ")) p_est++
    if (index($0, "timerEntry finishing in phase accepted. ")) f_acc++
    if (index($0, "timerEntry finishing in phase establish. ")) f_est++
    if (index($0, "consensus phase accepted changed to establish. ")) n_acc_est++
    if (index($0, "consensus phase establish changed to open. ")) n_est_open++
    if (index($0, "consensus phase open changed to establish. ")) n_open_est++
    if (index($0, "consensus phase establish changed to accepted. ")) n_est_acc++
    if (index($0, "closing ledger because enough others have already. ")) others++
    if (index($0, ". closing ledger. ")) {
        closes++
        if (index($0, "anyTransactions: 1,")) anytx++
        if (index($0, ", since close: -")) negative++
        pc = after($0, "proposersClosed: ") + 0; if (pc > pcmax) pcmax = pc
        pv = after($0, "proposersValidated: ") + 0; if (closes == 1 || pv < pvmin) pvmin = pv
    }
    sets += times($0, "createDisputes: new set? ")
    newsets += times($0, "createDisputes: new set? 0. ")
    same += times($0, "both sets are identical. ")
    r = $0
    while ((i = index(r, ". disputes: ")) > 0) { r = substr(r, i + 12); disputes += r + 0; compared++ }
    if (index($0, "ledgerMIN_CONSENSUS not reached: ")) early++
    if (index($0, "No consensus. No consensus. ")) nocons++
    if (index($0, "We have TX consensus but not CT consensus. ")) txnotct++
    if (index($0, "No close time consensus. ")) noct++
    if (index($0, "Position change: CTime ")) poschange++
    if (index($0, "Not pausing (early). ")) pause_early++
    if (index($0, "Converge cutoff (")) {
        acc++
        e = after($0, "round duration so far: ") + 0
        if (acc == 1 || e < emin) emin = e
        if (e > emax) emax = e
        sec[int((e + 500) / 1000)]++
        cp[after($0, "convergePercent_ ")]++
        pr[after($0, "checkConsensus: prop=")]++
        a = after($0, " agree=") + 0; if (acc == 1 || a < amin) amin = a
        if (a < after($0, "checkConsensus: prop=") + 0) disagree++
    }
}
END {
    printf "other_lines=%d\nheartbeat_lines=%d\ngaps=%d\ngap_min_ms=%d\ngap_max_ms=%d\ngaps_1500ms_or_more=%d\n", other, hb, gaps, gmin, gmax, late
    printf "duration_max_ms=%d\nduration_10ms_or_more=%d\nmode_proposing=%d\n", durmax, dur10, proposing
    printf "phase_open_at_start=%d\nphase_establish_at_start=%d\nfinishing_accepted=%d\nfinishing_establish=%d\n", p_open, p_est, f_acc, f_est
    printf "net_accepted_to_establish=%d\nnet_establish_to_open=%d\nnet_open_to_establish=%d\nnet_establish_to_accepted=%d\n", n_acc_est, n_est_open, n_open_est, n_est_acc
    printf "why_others_closed=%d\nledgers_closed=%d\nclosed_with_transactions=%d\nsince_close_negative=%d\nproposers_closed_max=%d\nproposers_validated_min=%d\n", others, closes, anytx, negative, pcmax, pvmin
    printf "create_disputes_calls=%d\nnew_sets=%d\nidentical_sets=%d\ncompared_sets=%d\ndisputed_transactions=%d\n", sets, newsets, same, compared, disputes
    printf "min_not_reached=%d\nno_consensus_yet=%d\ntx_not_ct=%d\nno_close_time_clauses=%d\nposition_changes=%d\npause_early=%d\n", early, nocons, txnotct, noct, poschange, pause_early
    printf "rounds_accepted=%d\nestablish_ms_min=%d\nestablish_ms_max=%d\nagree_min=%d\naccepted_with_a_proposer_not_agreeing=%d\n", acc, emin, emax, amin, disagree
    for (k = 0; k <= 200; k++) if (k in sec) printf "establish_seconds_%d=%d\n", k, sec[k]
    for (k = 0; k <= 1000; k++) if (k in cp) printf "converge_percent_%d=%d\n", k, cp[k]
    for (k = 0; k <= 200; k++) if (k in pr) printf "proposers_%d=%d\n", k, pr[k]
}
