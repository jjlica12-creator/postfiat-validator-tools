#!/usr/bin/env python3
"""Dynamic UNL scoring history: seat churn, tenure, score movement, seat changes.

Reads the round files the Post Fiat scoring service publishes (public data only)
and writes a Markdown report and a JSON result. Python standard library only.

  unl_history.py fetch    --out DIR            download the round files + fetch_index.json
  unl_history.py report   --in DIR --md REPORT.md --json result.json
  unl_history.py selftest                      constructed rounds, hand-worked numbers
  unl_history.py write-case --out DIR          write the constructed rounds as files
"""
import argparse
import hashlib
import json
import math
import os
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request

VERSION = "1.0.0"
DEFAULT_BASE = "https://explorer.testnet.postfiat.org/api/scoring"
SUBS = ("consensus", "reliability", "software", "identity", "diversity")
STAGED = ("outputs/selected_unl.json", "outputs/validator_scores.json",
          "outputs/final_scores.json", "inputs/previous_unl.json")
FLAT = ("unl.json", "scores.json")
BIG_MOVE = 10  # points; used for "moved 10 or more" and for classing seat losses


# ------------------------------------------------------------------ helpers

def short(key):
    """Shorten a validator master key for display: first 5 and last 3 characters."""
    return key if len(key) <= 12 else key[:5] + "\u2026" + key[-3:]


def labels(keys):
    """Display label per key; a longer form is used if two keys would share a label."""
    out = {k: short(k) for k in keys}
    seen = {}
    for k, v in out.items():
        seen.setdefault(v, []).append(k)
    for v, ks in seen.items():
        if len(ks) > 1:
            for k in ks:
                out[k] = k[:9] + "\u2026" + k[-6:]
    return out


def pctl(values, p):
    """Nearest-rank percentile: the value at position ceil(p/100 * n) of the sorted list."""
    s = sorted(values)
    return s[max(1, math.ceil(p / 100 * len(s))) - 1]


def summary(values):
    """n, mean, median, p90, max, and the share of values that are 0 / at least BIG_MOVE."""
    if not values:
        return {"n": 0}
    n = len(values)
    return {"n": n, "mean": round(sum(values) / n, 2), "median": statistics.median(values),
            "p90": pctl(values, 90), "max": max(values),
            "zero_pct": round(100 * sum(1 for v in values if v == 0) / n, 1),
            "big_pct": round(100 * sum(1 for v in values if v >= BIG_MOVE) / n, 1)}


# -------------------------------------------------------------------- fetch

def get(url, tries=3):
    err = "unknown"
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "unl-history/" + VERSION})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b""
            err = "HTTP %d" % e.code
        except (urllib.error.URLError, OSError) as e:
            err = str(e)
        time.sleep(2 * (n + 1))
    return err, b""


def cmd_fetch(a):
    os.makedirs(a.out, exist_ok=True)
    index = {"tool_version": VERSION, "base": a.base, "files": [],
             "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    def save(rel, url):
        status, body = get(url)
        entry = {"path": rel, "url": url, "http": status}
        if status == 200:
            full = os.path.join(a.out, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(body)
            entry.update(bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        index["files"].append(entry)
        time.sleep(a.pause)
        return status, body

    status, body = save("live/rounds.json", a.base + "/rounds?limit=100")
    if status != 200:
        sys.exit("cannot read the round list: %s" % status)
    listing = json.loads(body)
    if listing.get("total", 0) > len(listing["rounds"]):
        print("warning: only the newest %d of %d rounds are listed"
              % (len(listing["rounds"]), listing["total"]))
    save("live/config.json", a.base + "/config")
    for rnd in sorted(r["round_number"] for r in listing["rounds"]):
        root = "%s/rounds/%d/" % (a.base, rnd)
        pre = "rounds/%03d/" % rnd
        first, _ = save(pre + STAGED[0], root + STAGED[0])
        for name in (STAGED[1:] if first == 200 else FLAT):
            save(pre + name, root + name)
    index["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(os.path.join(a.out, "fetch_index.json"), "w") as f:
        json.dump(index, f, indent=1)
        f.write("\n")
    counts = {}
    for e in index["files"]:
        counts[str(e["http"])] = counts.get(str(e["http"]), 0) + 1
    print("requested", len(index["files"]), "urls, by status:", json.dumps(counts, sort_keys=True))
    bad = [e for e in index["files"] if e["http"] not in (200, 404)]
    for e in bad:
        print("failed:", e["url"], e["http"])
    return 1 if bad else 0


# --------------------------------------------------------------------- load

def read_json(path):
    with open(path) as f:
        return json.load(f)


def load(directory):
    """Return (rounds, skipped, config). A round is usable when it has a UNL and scores."""
    listing = read_json(os.path.join(directory, "live/rounds.json"))
    cfg_path = os.path.join(directory, "live/config.json")
    config = read_json(cfg_path) if os.path.exists(cfg_path) else {}
    rounds, skipped = [], []
    for meta in sorted(listing["rounds"], key=lambda r: r["round_number"]):
        n = meta["round_number"]
        d = os.path.join(directory, "rounds/%03d" % n)
        staged = os.path.exists(os.path.join(d, STAGED[0]))
        unl_p = os.path.join(d, STAGED[0] if staged else FLAT[0])
        sc_p = os.path.join(d, STAGED[1] if staged else FLAT[1])
        if not (os.path.exists(unl_p) and os.path.exists(sc_p)):
            skipped.append({"round": n, "status": meta.get("status"),
                            "why": "no UNL or score file published"})
            continue
        model = {v["master_key"]: {"score": v["score"], **{s: v.get(s) for s in SUBS}}
                 for v in read_json(sc_p)["validator_scores"]}
        final, prev = None, None
        if staged:
            fp = os.path.join(d, STAGED[2])
            if os.path.exists(fp):
                final = {v["master_key"]: {"score": v["final_score"], "diversity": v.get("diversity")}
                         for v in read_json(fp)["scores"]}
            pp = os.path.join(d, STAGED[3])
            if os.path.exists(pp):
                prev = set(read_json(pp)["previous_unl"])
        rounds.append({"round": n, "date": (meta.get("started_at") or "")[:10],
                       "status": meta.get("status"), "layout": "staged" if staged else "flat",
                       "kind": "final" if final is not None else "model",
                       "unl": set(read_json(unl_p)["unl"]), "model": model, "final": final,
                       "previous_unl": prev})
    return rounds, skipped, config


def sel(r):
    """The score the seat selection used in this round: final if published, else the model's."""
    src = r["final"] if r["final"] is not None else r["model"]
    return {k: v["score"] for k, v in src.items()}


# ----------------------------------------------------------------- analyses

def per_round(rounds):
    rows, before = [], None
    for r in rounds:
        s, unl = sel(r), r["unl"]
        inside = [s[k] for k in unl if k in s]
        outside = [s[k] for k in s if k not in unl]
        low = min(inside) if inside else None
        row = {"round": r["round"], "date": r["date"], "layout": r["layout"], "kind": r["kind"],
               "candidates": len(s), "seats": len(unl),
               "gained": None if before is None else len(unl - before["unl"]),
               "lost": None if before is None else len(before["unl"] - unl),
               "lowest_inside": low, "highest_outside": max(outside) if outside else None,
               "outsiders_above_lowest": sum(1 for v in outside if low is not None and v > low),
               "seated_without_score": len(unl) - len(inside),
               "after_round": None if before is None else before["round"],
               "previous_unl_file": "n/a" if r["previous_unl"] is None or before is None
               else ("ok" if r["previous_unl"] == before["unl"] else "differs")}
        rows.append(row)
        before = r
    return rows


def tenure(rounds):
    ever = set().union(*(r["unl"] for r in rounds)) if rounds else set()
    out = []
    for k in ever:
        on = [k in r["unl"] for r in rounds]
        run = best = dropped = readmitted = 0
        seen_on = False
        for i, flag in enumerate(on):
            run = run + 1 if flag else 0
            best = max(best, run)
            if i and on[i - 1] and not flag:
                dropped += 1
            if flag and seen_on and not on[i - 1]:
                readmitted += 1
            seen_on = seen_on or flag
        idx = [i for i, flag in enumerate(on) if flag]
        out.append({"key": k, "rounds_on": len(idx), "first": rounds[idx[0]]["round"],
                    "last": rounds[idx[-1]]["round"], "longest_run": best, "dropped": dropped,
                    "readmitted": readmitted, "on_now": on[-1],
                    "rounds_scored": sum(1 for r in rounds if k in r["model"])})
    out.sort(key=lambda t: (-t["rounds_on"], -t["longest_run"], t["key"]))
    return out


def movement(rounds):
    """Absolute score change per validator between consecutive usable rounds."""
    pairs = {"model": [], "final": [], "final_diversity": [], "model_seated": [], "final_seated": []}
    subs = {s: [] for s in SUBS}
    steps = []
    for a, b in zip(rounds, rounds[1:]):
        m = [abs(b["model"][k]["score"] - a["model"][k]["score"]) for k in b["model"] if k in a["model"]]
        pairs["model"] += m
        pairs["model_seated"] += [abs(b["model"][k]["score"] - a["model"][k]["score"])
                                  for k in b["model"] if k in a["model"] and k in a["unl"]]
        for s in SUBS:
            subs[s] += [abs(b["model"][k][s] - a["model"][k][s]) for k in b["model"]
                        if k in a["model"] and a["model"][k][s] is not None and b["model"][k][s] is not None]
        f = []
        if a["final"] is not None and b["final"] is not None:
            both = [k for k in b["final"] if k in a["final"]]
            f = [abs(b["final"][k]["score"] - a["final"][k]["score"]) for k in both]
            pairs["final"] += f
            pairs["final_seated"] += [abs(b["final"][k]["score"] - a["final"][k]["score"])
                                      for k in both if k in a["unl"]]
            pairs["final_diversity"] += [abs(b["final"][k]["diversity"] - a["final"][k]["diversity"])
                                         for k in both if a["final"][k]["diversity"] is not None
                                         and b["final"][k]["diversity"] is not None]
        steps.append({"from": a["round"], "to": b["round"], "validators": len(m),
                      "model_mean": round(sum(m) / len(m), 2) if m else None,
                      "model_max": max(m) if m else None,
                      "final_mean": round(sum(f) / len(f), 2) if f else None,
                      "final_max": max(f) if f else None})
    return {"steps": steps, "overall": {k: summary(v) for k, v in pairs.items()},
            "sub_scores": {s: summary(v) for s, v in subs.items()}}


def loss_class(before, after):
    if after is None:
        return "not scored"
    if before is not None and before - after >= BIG_MOVE:
        return "score fell %d or more" % BIG_MOVE
    return "score within %d" % BIG_MOVE


def seat_changes(rounds):
    out = []
    for a, b in zip(rounds, rounds[1:]):
        sa, sb = sel(a), sel(b)
        inside_b = [sb[k] for k in b["unl"] if k in sb]
        for k in sorted(a["unl"] - b["unl"]):
            out.append({"from": a["round"], "to": b["round"], "key": k, "change": "left",
                        "before": sa.get(k), "after": sb.get(k),
                        "class": loss_class(sa.get(k), sb.get(k)),
                        "lowest_inside_after": min(inside_b) if inside_b else None})
        for k in sorted(b["unl"] - a["unl"]):
            out.append({"from": a["round"], "to": b["round"], "key": k, "change": "entered",
                        "before": sa.get(k), "after": sb.get(k),
                        "class": "new candidate" if k not in sa else "scored before",
                        "lowest_inside_after": min(inside_b) if inside_b else None})
    return out


def away_spells(rounds):
    """For every time a validator lost a seat: rounds until it was seated again (None = not yet)."""
    spells = []
    for i in range(1, len(rounds)):
        for k in sorted(rounds[i - 1]["unl"] - rounds[i]["unl"]):
            back = next((j for j in range(i + 1, len(rounds)) if k in rounds[j]["unl"]), None)
            spells.append({"key": k, "lost_at": rounds[i]["round"],
                           "rounds_away": None if back is None else back - i,
                           "back_at": None if back is None else rounds[back]["round"]})
    return spells


def analyse(rounds, skipped, config):
    rows, changes, spells, ten = per_round(rounds), seat_changes(rounds), away_spells(rounds), tenure(rounds)
    left = [c for c in changes if c["change"] == "left"]
    entered = [c for c in changes if c["change"] == "entered"]
    classes = {}
    for c in left:
        classes[c["class"]] = classes.get(c["class"], 0) + 1
    back = [s["rounds_away"] for s in spells if s["rounds_away"] is not None]
    steps = rows[1:]
    held = [c["after"] for c in left if c["class"] == "score within %d" % BIG_MOVE]
    facts = {
        "usable_rounds": len(rounds), "steps": len(steps),
        "steps_with_change": sum(1 for r in steps if r["gained"] or r["lost"]),
        "seat_losses": len(left), "seat_entries": len(entered), "loss_classes": classes,
        "entries_new_candidate": sum(1 for c in entered if c["class"] == "new candidate"),
        "returned": len(back), "not_returned": len(spells) - len(back),
        "median_rounds_away": statistics.median(back) if back else None,
        "ever_seated": len(ten), "never_dropped": sum(1 for t in ten if t["dropped"] == 0),
        "seated_every_round": sum(1 for t in ten if t["rounds_on"] == len(rounds)),
        "rounds_outsider_above_lowest": sum(1 for r in rows if r["outsiders_above_lowest"]),
        "lowest_score_ever_seated": min((r["lowest_inside"] for r in rows if r["lowest_inside"] is not None),
                                        default=None),
        "losses_within_big_move_scores": sorted(held),
        "previous_unl_files": {v: sum(1 for r in rows if r["previous_unl_file"] == v)
                               for v in ("ok", "differs", "n/a")},
    }
    return {"tool_version": VERSION, "rounds": rows, "skipped": skipped, "tenure": ten,
            "movement": movement(rounds), "seat_changes": changes, "away_spells": spells,
            "facts": facts,
            "config": {k: config.get(k) for k in ("unl_score_cutoff", "unl_max_size", "unl_min_score_gap")}}


# ------------------------------------------------------------------- report

def cell(v):
    return "–" if v is None else str(v)


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def markdown(res, lab, fetched=""):
    f, mv, cfg = res["facts"], res["movement"], res["config"]
    rows = res["rounds"]
    L = []
    L.append("# Dynamic UNL scoring history")
    L.append("")
    L.append("Generated by `unl_history.py` %s from the round files the scoring service publishes%s. "
             "Rounds %d to %d (%s to %s), %d usable rounds, %d round-to-round steps."
             % (res["tool_version"], fetched, rows[0]["round"], rows[-1]["round"], rows[0]["date"],
                rows[-1]["date"], f["usable_rounds"], f["steps"]))
    L.append("")
    L.append("Validator keys are shortened to the first 5 and last 3 characters.")
    L.append("")
    L.append("## 1. Rounds")
    L.append("")
    L.append("`score` says which score the seat selection used: the model's own score, or the final "
             "score computed from a published formula. `lowest in` is the lowest selection score among "
             "seated validators, `highest out` the highest among the rest, `out above` the number of "
             "unseated validators that scored above `lowest in`. `gained` and `lost` compare with the "
             "previous usable round.")
    L.append("")
    L.append(table(["round", "date", "layout", "score", "candidates", "seats", "gained", "lost",
                    "lowest in", "highest out", "out above", "previous_unl file"],
                   [[r["round"], r["date"], r["layout"], r["kind"], r["candidates"], r["seats"],
                     r["gained"], r["lost"], r["lowest_inside"], r["highest_outside"],
                     r["outsiders_above_lowest"], r["previous_unl_file"]] for r in rows]))
    L.append("")
    if res["skipped"]:
        L.append("Not usable: " + "; ".join("round %d (%s, %s)" % (s["round"], s["status"], s["why"])
                                            for s in res["skipped"]) + ".")
        L.append("")
    L.append("Seats changed hands in %d of %d steps: %d seats lost, %d seats entered."
             % (f["steps_with_change"], f["steps"], f["seat_losses"], f["seat_entries"]))
    L.append("")
    L.append("## 2. Seat tenure")
    L.append("")
    L.append("%d validators held a seat in at least one of the %d usable rounds; %d held one in every "
             "round; %d never lost a seat once they had it. `longest run` counts usable rounds in a row. "
             "`scored` is the number of rounds in which the validator was a candidate."
             % (f["ever_seated"], f["usable_rounds"], f["seated_every_round"], f["never_dropped"]))
    L.append("")
    L.append(table(["validator", "rounds on UNL", "first", "last", "longest run", "dropped",
                    "re-admitted", "on now", "scored"],
                   [[lab[t["key"]], t["rounds_on"], t["first"], t["last"], t["longest_run"], t["dropped"],
                     t["readmitted"], "yes" if t["on_now"] else "no", t["rounds_scored"]]
                    for t in res["tenure"]]))
    L.append("")
    L.append("## 3. Score movement between consecutive rounds")
    L.append("")
    L.append("Absolute change in points for every validator scored in both rounds of a step. "
             "p90 is the nearest-rank 90th percentile. `10 or more` is the share of changes of at "
             "least %d points." % BIG_MOVE)
    L.append("")
    names = [("model", "model score, all candidates"), ("model_seated", "model score, seated in the earlier round"),
             ("final", "final score, all candidates"), ("final_seated", "final score, seated in the earlier round"),
             ("final_diversity", "final diversity")]
    names += [(s, "model sub-score: " + s) for s in SUBS]

    def srow(label, s):
        if not s.get("n"):
            return [label, 0] + [None] * 6
        return [label, s["n"], "%.2f" % s["mean"], s["median"], s["p90"], s["max"],
                "%.1f%%" % s["zero_pct"], "%.1f%%" % s["big_pct"]]
    L.append(table(["score", "changes", "mean", "median", "p90", "max", "no change", "10 or more"],
                   [srow(label, (mv["overall"] if k in mv["overall"] else mv["sub_scores"])[k])
                    for k, label in names]))
    L.append("")
    L.append("Per step:")
    L.append("")
    L.append(table(["step", "validators in both", "model mean", "model max", "final mean", "final max"],
                   [["%d→%d" % (s["from"], s["to"]), s["validators"], s["model_mean"], s["model_max"],
                     s["final_mean"], s["final_max"]] for s in mv["steps"]]))
    L.append("")
    L.append("## 4. Every seat change")
    L.append("")
    L.append("`before` and `after` are the selection scores in the earlier and later round of the step "
             "(– means the validator was not scored in that round). `lowest in` is the lowest seated "
             "score in the later round.")
    L.append("")
    L.append(table(["step", "validator", "change", "before", "after", "lowest in", "note"],
                   [["%d→%d" % (c["from"], c["to"]), lab[c["key"]], c["change"], c["before"], c["after"],
                     c["lowest_inside_after"], c["class"]] for c in res["seat_changes"]]))
    L.append("")
    L.append("Seats lost by note: " + ", ".join("%s %d" % (k, v) for k, v in sorted(f["loss_classes"].items()))
             + ". Of %d seats entered, %d went to a validator that was not a candidate in the earlier round."
             % (f["seat_entries"], f["entries_new_candidate"]))
    L.append("")
    L.append("## 5. What this means for an operator who wants to keep a seat")
    L.append("")
    ms, fs = mv["overall"]["model_seated"], mv["overall"]["final_seated"]
    cls = f["loss_classes"]
    fell, absent, within = (cls.get("score fell %d or more" % BIG_MOVE, 0), cls.get("not scored", 0),
                            cls.get("score within %d" % BIG_MOVE, 0))
    held = f["losses_within_big_move_scores"]
    L.append("- **How often seats change.** %d of %d steps had at least one change, and %d of the %d "
             "validators that ever held a seat lost it at least once."
             % (f["steps_with_change"], f["steps"], f["ever_seated"] - f["never_dropped"], f["ever_seated"]))
    L.append("- **How seats were lost.** Of %d seats lost, %d went with a score that fell %d points or more, "
             "%d with the validator not scored at all in that round, and %d with a score within %d points of "
             "the round before. %s"
             % (f["seat_losses"], fell, BIG_MOVE, absent, within, BIG_MOVE,
                ("Most seats were lost without a large fall: the validator scored about the same and others "
                 "scored higher. Those seats were lost at scores from %d to %d (median %s)."
                 % (held[0], held[-1], statistics.median(held))) if within > fell + absent else
                "Most seats were lost with a large fall or with the validator missing from the round."))
    L.append("- **How much a seated validator's score moves.** For validators seated in the earlier round "
             "the model score changed by a median of %s points and a mean of %.2f; %.1f%% of changes were "
             "%d points or more%s."
             % (ms["median"], ms["mean"], ms["big_pct"], BIG_MOVE,
                (" (final score: median %s, mean %.2f, %.1f%%)" % (fs["median"], fs["mean"], fs["big_pct"]))
                if fs.get("n") else ""))
    ranked = sorted(SUBS, key=lambda s: -mv["sub_scores"][s].get("mean", 0))
    L.append("- **Which sub-scores move.** Mean change between rounds, largest first: %s."
             % ", ".join("%s %.2f" % (s, mv["sub_scores"][s].get("mean", 0)) for s in ranked))
    L.append("- **Outsiders above the weakest seat.** In %d of %d rounds at least one unseated validator "
             "scored above the lowest seated one. The published selection settings are: cutoff %s, at most "
             "%s seats, minimum gap %s points (a challenger must beat the weakest seated validator by at "
             "least the gap). These are today's settings; the files of early rounds do not state theirs."
             % (f["rounds_outsider_above_lowest"], f["usable_rounds"], cell(cfg.get("unl_score_cutoff")),
                cell(cfg.get("unl_max_size")), cell(cfg.get("unl_min_score_gap"))))
    L.append("- **Getting a seat back.** Of %d seats lost, %d were regained later (median %s rounds away) "
             "and %d had not been regained by round %d."
             % (f["seat_losses"], f["returned"], cell(f["median_rounds_away"]), f["not_returned"],
                rows[-1]["round"]))
    cutoff, low = cfg.get("unl_score_cutoff"), f["lowest_score_ever_seated"]
    L.append("- **The bar.** The lowest score that held a seat in any round was %s; in the latest round it "
             "was %s.%s"
             % (cell(low), cell(rows[-1]["lowest_inside"]),
                (" The cutoff of %d is below both, so rank among the candidates decides who is seated, "
                 "not the cutoff." % cutoff) if cutoff is not None and low is not None and cutoff < low else ""))
    L.append("")
    L.append("What to do with this: after each round compare your selection score with `lowest in` and "
             "`highest out` in section 1. The exposed position is the bottom of the seated list while "
             "unseated validators score above it by the minimum gap or more. Watch the sub-scores that "
             "move most, since they are where points are gained or lost between rounds.")
    L.append("")
    L.append("## Limits")
    L.append("")
    flat = [r["round"] for r in rows if r["layout"] == "flat"]
    model_only = [r["round"] for r in rows if r["kind"] == "model"]
    L.append("- Rounds %s use an older flat file layout (`unl.json`, `scores.json`); they carry the same "
             "fields used here and are included. Rounds on the same date were not a week apart."
             % (", ".join(map(str, flat)) if flat else "(none)"))
    L.append("- Rounds %s publish only the model's score; later rounds also publish a final score from a "
             "formula, and the selection uses that. Section 1 and 4 use the score the selection used, so "
             "the step from the last model-only round to the first final-score round compares two "
             "different scores. Section 3 keeps the two apart."
             % (("%d to %d" % (model_only[0], model_only[-1])) if model_only else "(none)"))
    L.append("- This is a description of what was published. It does not re-check hashes, signatures or "
             "the selection itself, and the notes in section 4 are score arithmetic, not the scoring "
             "service's stated reasons.")
    L.append("- A validator absent from a round's score file is shown as not scored; the files do not say why.")
    L.append("")
    return "\n".join(L)


def cmd_report(a):
    rounds, skipped, config = load(a.indir)
    if len(rounds) < 2:
        sys.exit("need at least two usable rounds")
    res = analyse(rounds, skipped, config)
    keys = set()
    for r in rounds:
        keys |= set(r["model"]) | r["unl"]
    lab = labels(keys)
    fetched = ""
    idx = os.path.join(a.indir, "fetch_index.json")
    if os.path.exists(idx):
        fetched = " (fetched %s)" % read_json(idx).get("finished_utc", "")
    with open(a.md, "w") as f:
        f.write(markdown(res, lab, fetched))
    pub = json.loads(json.dumps(res))
    for section in ("tenure", "seat_changes", "away_spells"):
        for item in pub[section]:
            item["key"] = lab[item["key"]]
    with open(a.json, "w") as f:
        json.dump(pub, f, indent=1, sort_keys=True)
        f.write("\n")
    fx = res["facts"]
    print("usable rounds %d (skipped %d), steps %d, with a seat change %d, seats lost %d, entered %d"
          % (fx["usable_rounds"], len(skipped), fx["steps"], fx["steps_with_change"],
             fx["seat_losses"], fx["seat_entries"]))
    print("wrote", a.md, "and", a.json)
    return 0


# ----------------------------------------------------------------- selftest
# Constructed case, all numbers worked by hand (see README "Self-test case").
A, B, C, D, E, F = ("nHTestVal" + x for x in "ABCDEF")


def case_files():
    def vs(scores, software=None):
        return {"validator_scores": [
            {"master_key": k, "score": v, "consensus": v, "reliability": 100 - v,
             "software": (software or {}).get(k, 100), "identity": 80, "diversity": 30}
            for k, v in scores.items()]}

    def fin(scores):
        return {"scores": [{"master_key": k, "final_score": v, "diversity": 50} for k, v in scores.items()]}
    meta = [{"round_number": n, "status": "FAILED" if n == 3 else "COMPLETE",
             "started_at": "2026-01-%02dT00:00:00+00:00" % (7 * n - 6)} for n in (5, 4, 3, 2, 1)]
    return {
        "live/rounds.json": {"rounds": meta, "total": 5},
        "live/config.json": {"unl_score_cutoff": 40, "unl_max_size": 4, "unl_min_score_gap": 3},
        "rounds/001/unl.json": {"unl": [A, B, C]},
        "rounds/001/scores.json": vs({A: 90, B: 80, C: 70, D: 60}),
        "rounds/002/outputs/selected_unl.json": {"unl": [A, C, D]},
        "rounds/002/outputs/validator_scores.json": vs({A: 90, B: 60, C: 75, D: 85, E: 50}, {A: 90}),
        "rounds/002/inputs/previous_unl.json": {"previous_unl": [A, B, C]},
        "rounds/004/outputs/selected_unl.json": {"unl": [A, B, C, E]},
        "rounds/004/outputs/validator_scores.json": vs({A: 88, B: 82, C: 75, D: 40, E: 91}, {A: 90}),
        "rounds/004/outputs/final_scores.json": fin({A: 89, B: 85, C: 72, D: 45, E: 86}),
        "rounds/004/inputs/previous_unl.json": {"previous_unl": [A, C, D]},
        "rounds/005/outputs/selected_unl.json": {"unl": [A, B, C, D]},
        "rounds/005/outputs/validator_scores.json": vs({A: 88, B: 82, C: 60, D: 80, F: 95}, {A: 90}),
        "rounds/005/outputs/final_scores.json": fin({A: 89, B: 85, C: 70, D: 78, F: 74}),
        "rounds/005/inputs/previous_unl.json": {"previous_unl": [A, B, C, E]},
    }


def write_case(directory, files=None):
    for rel, obj in (files or case_files()).items():
        full = os.path.join(directory, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            json.dump(obj, f)


def cmd_write_case(a):
    write_case(a.out)
    print("wrote the constructed case to", a.out)
    return 0


def cmd_selftest(_):
    results = []

    def t(name, got, want):
        ok = got == want
        results.append(ok)
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  got %r want %r" % (got, want)))

    with tempfile.TemporaryDirectory() as tmp:
        write_case(tmp)
        rounds, skipped, config = load(tmp)
        res = analyse(rounds, skipped, config)
        files = case_files()
        files["rounds/005/inputs/previous_unl.json"] = {"previous_unl": [A, B, C]}
        bad = os.path.join(tmp, "bad")
        write_case(bad, files)
        res_bad = analyse(*load(bad))
        md = markdown(res, labels({A, B, C, D, E, F}))

    rows = {r["round"]: r for r in res["rounds"]}
    t("usable rounds are 1, 2, 4, 5", [r["round"] for r in res["rounds"]], [1, 2, 4, 5])
    t("round 3 skipped as FAILED", [(s["round"], s["status"]) for s in skipped], [(3, "FAILED")])
    t("layout per round", [rows[n]["layout"] for n in (1, 2, 4, 5)], ["flat", "staged", "staged", "staged"])
    t("score kind per round", [rows[n]["kind"] for n in (1, 2, 4, 5)], ["model", "model", "final", "final"])
    t("candidates per round", [rows[n]["candidates"] for n in (1, 2, 4, 5)], [4, 5, 5, 5])
    t("seats per round", [rows[n]["seats"] for n in (1, 2, 4, 5)], [3, 3, 4, 4])
    t("gained per round", [rows[n]["gained"] for n in (1, 2, 4, 5)], [None, 1, 2, 1])
    t("lost per round", [rows[n]["lost"] for n in (1, 2, 4, 5)], [None, 1, 1, 1])
    t("lowest inside per round", [rows[n]["lowest_inside"] for n in (1, 2, 4, 5)], [70, 75, 72, 70])
    t("highest outside per round", [rows[n]["highest_outside"] for n in (1, 2, 4, 5)], [60, 60, 45, 74])
    t("outsiders above lowest per round", [rows[n]["outsiders_above_lowest"] for n in (1, 2, 4, 5)], [0, 0, 0, 1])
    t("round 4 is compared with round 2", rows[4]["after_round"], 2)
    t("previous_unl files agree", [rows[n]["previous_unl_file"] for n in (1, 2, 4, 5)], ["n/a", "ok", "ok", "ok"])
    t("a wrong previous_unl file is reported",
      [r["previous_unl_file"] for r in res_bad["rounds"]], ["n/a", "ok", "ok", "differs"])

    ten = {x["key"]: x for x in res["tenure"]}
    pick = lambda k: [ten[k][f] for f in ("rounds_on", "first", "last", "longest_run", "dropped", "readmitted", "on_now")]
    t("tenure lists A-E, not F", sorted(ten), [A, B, C, D, E])
    t("tenure A", pick(A), [4, 1, 5, 4, 0, 0, True])
    t("tenure B", pick(B), [3, 1, 5, 2, 1, 1, True])
    t("tenure C", pick(C), [4, 1, 5, 4, 0, 0, True])
    t("tenure D", pick(D), [2, 2, 5, 1, 1, 1, True])
    t("tenure E", pick(E), [1, 4, 4, 1, 1, 0, False])
    t("rounds scored D and E", [ten[D]["rounds_scored"], ten[E]["rounds_scored"]], [4, 2])

    mv = res["movement"]
    t("model movement overall", mv["overall"]["model"],
      {"n": 13, "mean": 16.54, "median": 15, "p90": 41, "max": 45, "zero_pct": 30.8, "big_pct": 53.8})
    t("model movement, seated before", mv["overall"]["model_seated"],
      {"n": 9, "mean": 9.67, "median": 2, "p90": 45, "max": 45, "zero_pct": 44.4, "big_pct": 33.3})
    t("final movement overall", mv["overall"]["final"],
      {"n": 4, "mean": 8.75, "median": 1.0, "p90": 33, "max": 33, "zero_pct": 50.0, "big_pct": 25.0})
    t("final movement, seated before", mv["overall"]["final_seated"]["n"], 3)
    t("final diversity never moves", mv["overall"]["final_diversity"]["max"], 0)
    t("software sub-score: one change of 10 in 13", (mv["sub_scores"]["software"]["mean"], mv["sub_scores"]["software"]["max"]), (0.77, 10))
    t("consensus sub-score equals model score here", mv["sub_scores"]["consensus"], mv["overall"]["model"])
    t("identity sub-score never moves", mv["sub_scores"]["identity"]["zero_pct"], 100.0)
    t("per-step model means", [s["model_mean"] for s in mv["steps"]], [12.5, 22.0, 13.75])
    t("per-step final means", [s["final_mean"] for s in mv["steps"]], [None, None, 8.75])
    t("per-step validators in both", [s["validators"] for s in mv["steps"]], [4, 5, 4])

    ch = [(c["from"], c["to"], c["key"], c["change"], c["before"], c["after"], c["class"]) for c in res["seat_changes"]]
    t("seat changes", ch, [
        (1, 2, B, "left", 80, 60, "score fell 10 or more"),
        (1, 2, D, "entered", 60, 85, "scored before"),
        (2, 4, D, "left", 85, 45, "score fell 10 or more"),
        (2, 4, B, "entered", 60, 85, "scored before"),
        (2, 4, E, "entered", 50, 86, "scored before"),
        (4, 5, E, "left", 86, None, "not scored"),
        (4, 5, D, "entered", 45, 78, "scored before")])
    t("lowest seated score after each change", [c["lowest_inside_after"] for c in res["seat_changes"]], [75, 75, 72, 72, 72, 70, 70])
    t("loss class: within 10", loss_class(90, 85), "score within 10")
    t("loss class: exactly 10 counts as a fall", loss_class(90, 80), "score fell 10 or more")
    t("loss class: 9 does not", loss_class(90, 81), "score within 10")
    t("loss class: a rise is within", loss_class(70, 90), "score within 10")
    t("loss class: unscored before", loss_class(None, 50), "score within 10")
    t("entered as a new candidate", seat_changes([
        {"round": 1, "unl": {A}, "model": {A: {"score": 90}}, "final": None},
        {"round": 2, "unl": {A, F}, "model": {A: {"score": 90}, F: {"score": 80}}, "final": None}])[0]["class"], "new candidate")

    sp = sorted((s["key"], s["lost_at"], s["rounds_away"], s["back_at"]) for s in res["away_spells"])
    two = [{"round": 1, "unl": {A, B, C, D, E}, "model": {}, "final": None},
           {"round": 2, "unl": {A}, "model": {}, "final": None}]
    t("away spells come out in key order", [x["key"] for x in away_spells(two)], [B, C, D, E])
    t("away spells", sp, [(B, 2, 1, 4), (D, 4, 1, 5), (E, 5, None, None)])
    f = res["facts"]
    t("facts: steps and changes", (f["usable_rounds"], f["steps"], f["steps_with_change"], f["seat_losses"], f["seat_entries"]), (4, 3, 3, 3, 4))
    t("facts: loss classes", f["loss_classes"], {"score fell 10 or more": 2, "not scored": 1})
    t("facts: returns", (f["returned"], f["not_returned"], f["median_rounds_away"]), (2, 1, 1))
    t("facts: tenure counts", (f["ever_seated"], f["never_dropped"], f["seated_every_round"]), (5, 2, 2))
    t("facts: outsider above lowest in 1 round", f["rounds_outsider_above_lowest"], 1)
    t("facts: lowest score ever seated", f["lowest_score_ever_seated"], 70)
    t("facts: new-candidate entries", f["entries_new_candidate"], 0)
    t("config carried", res["config"], {"unl_score_cutoff": 40, "unl_max_size": 4, "unl_min_score_gap": 3})

    t("pctl nearest rank, 10 values", pctl(list(range(1, 11)), 90), 9)
    t("pctl nearest rank, 11 values", pctl(list(range(1, 12)), 90), 10)
    t("pctl single value", pctl([7], 90), 7)
    t("summary of nothing", summary([]), {"n": 0})
    long_key = "nHAAAAbbbbbbbbbbbbbbbbbbbbZZZ"
    t("short key form", short(long_key), "nHAAA\u2026ZZZ")
    t("short test keys stay whole", short(A), A)
    twin = "nHAAAAcccccccccccccccccccZZZ"
    lab = labels({long_key, twin})
    t("colliding labels are lengthened and differ", (len(set(lab.values())), lab[long_key]), (2, "nHAAAAbbb\u2026bbbZZZ"))
    t("report has the five sections and limits", [h in md for h in ("## 1. Rounds", "## 2. Seat tenure", "## 3. Score movement", "## 4. Every seat change", "## 5. What this means", "## Limits")], [True] * 6)
    t("report row for round 5", "| 5 | 2026-01-29 | staged | final | 5 | 4 | 1 | 1 | 70 | 74 | 1 | ok |" in md, True)
    t("report sentence on losses", "Of 3 seats lost, 2 went with a score that fell 10 points or more, 1 with the validator not scored" in md, True)
    t("report says large falls dominate in the case", "Most seats were lost with a large fall or with the validator missing" in md, True)
    quiet = json.loads(json.dumps(res, default=list))
    quiet["facts"]["loss_classes"] = {"score within 10": 3, "score fell 10 or more": 1}
    quiet["facts"]["losses_within_big_move_scores"] = [81, 90, 92]
    md2 = markdown(quiet, labels({A, B, C, D, E, F}))
    t("report says the opposite when small changes dominate", "Most seats were lost without a large fall" in md2 and "from 81 to 92 (median 90)" in md2, True)
    t("report: cutoff sentence only when the cutoff is below every seated score", ("The cutoff of 40 is below both" in md, "The cutoff of" in markdown(dict(res, config={"unl_score_cutoff": 70}), labels({A, B, C, D, E, F}))), (True, False))
    t("report ranks sub-scores by mean change", "largest first: consensus 16.54, reliability 16.54, software 0.77, identity 0.00, diversity 0.00." in md, True)
    print("selftest: %d passed, %d failed" % (sum(results), len(results) - sum(results)))
    return 0 if all(results) else 1


def main():
    p = argparse.ArgumentParser(description="Dynamic UNL scoring history report (public data only).")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download round files and write fetch_index.json")
    f.add_argument("--out", required=True)
    f.add_argument("--base", default=DEFAULT_BASE)
    f.add_argument("--pause", type=float, default=0.2, help="seconds between requests")
    f.set_defaults(fn=cmd_fetch)
    r = sub.add_parser("report", help="analyse fetched rounds")
    r.add_argument("--in", dest="indir", required=True)
    r.add_argument("--md", default="REPORT.md")
    r.add_argument("--json", default="result.json")
    r.set_defaults(fn=cmd_report)
    s = sub.add_parser("selftest", help="run the constructed case")
    s.set_defaults(fn=cmd_selftest)
    w = sub.add_parser("write-case", help="write the constructed case as files")
    w.add_argument("--out", required=True)
    w.set_defaults(fn=cmd_write_case)
    a = p.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
