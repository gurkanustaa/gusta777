"""Chronological comparison of Kâhin's V6 coupon selection rules."""
import argparse
from collections import defaultdict
from datetime import datetime, time
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

from adaptive_v6 import (AWAY, BUFFER, HALVES, HOME, Form, archive_history, calibrated, classifier, fit_score, logit,
                         folds, half_probability, half_targets, probabilities, score_grid, score_markets)

TZ = ZoneInfo("Europe/Istanbul")
SELECTIONS = {
    "result": ("1", "X", "2"),
    "over_2_5": ("no", "yes"),
    "btts": ("no", "yes"),
    "total_goals": ("0-1", "2-3", "4-5", "6+"),
    "first_half_btts": ("no", "yes"),
    "second_half_btts": ("no", "yes"),
}
THRESHOLDS = {"result": .56, "over_2_5": .58, "btts": .62, "total_goals": .43,
              "first_half_btts": .65, "second_half_btts": .65}
SHIFTS = (-.03, 0., .03)
LENGTHS = (5, 10)
PROFILES = {"all": set(SELECTIONS), "full_match": set(SELECTIONS) - set(HALVES)}
RULES = ("v6", "threshold", "score_agreement")


def samples(history, pressure):
    """Freeze each day's predictions before the first match using the production form builder."""
    state = Form(pressure)
    rows, features, rates, advantages = [], [], [], []
    prior = 0
    for match in history:
        day = match.date.astimezone(TZ).date()
        as_of = datetime.combine(day, time.min, tzinfo=TZ)
        while prior < len(history) and history[prior].date + BUFFER <= as_of:
            state.add(history[prior])
            prior += 1
        values = state.features(match)
        if values is None or not values[3] or not values[4]:
            continue
        x, rate, advantage, *_ = values
        rows.append(match)
        features.append(x)
        rates.append(rate)
        advantages.append(advantage)
    scores = np.asarray([(m.hh, m.ah, m.sh, m.sa) for m in rows])
    days = np.asarray([m.date.astimezone(TZ).date().isoformat() for m in rows])
    return rows, days, np.asarray(features), np.asarray(rates), np.asarray(advantages), scores


def full_choices(h, a):
    return {
        "result": "1" if h > a else "2" if a > h else "X",
        "over_2_5": "yes" if h + a >= 3 else "no",
        "btts": "yes" if h and a else "no",
        "total_goals": SELECTIONS["total_goals"][min((h + a) // 2, 3)],
    }


def btts_features(grid, p):
    home = np.sum(grid*HOME, axis=(1,2))
    away = np.sum(grid*AWAY, axis=(1,2))
    imbalance = np.abs(home-away)/np.maximum(home+away, .01)
    return np.column_stack((logit(p), imbalance))


def predict_folds(history, pressure, families, calibrate_btts=False):
    rows, days, x, rates, edge, scores = samples(history, pressure)
    if len(rows) < 1200 or len(np.unique(days)) < 150:
        raise ValueError("Insufficient historical fixtures or dates")
    ft = scores[:, :2] + scores[:, 2:]
    halves = half_targets(scores)
    partitions = []
    for train, cal, test, _, _ in folds(days):
        fit = fit_score(rates[:, :2], edge, ft, train, cal)
        grids = score_grid(rates[test, :2], edge[test], *fit)
        modes = np.column_stack(np.unravel_index(grids.reshape(len(grids), -1).argmax(axis=1), grids.shape[1:]))
        markets = score_markets(grids)
        if calibrate_btts:
            calibration_grid = score_grid(rates[cal, :2], edge[cal], *fit)
            raw_cal = score_markets(calibration_grid)["btts"]
            y_cal = (ft[cal]>0).all(axis=1)
            model = LogisticRegression(C=2.).fit(btts_features(calibration_grid, raw_cal), y_cal)
            markets["btts_calibrated"] = model.predict_proba(btts_features(grids, markets["btts"]))[:, 1]
        for i, market in enumerate(HALVES):
            y = halves[i]
            family = families[market]
            if family == "Dixon-Coles":
                fit = fit_score(rates[:, 2 + 2*i:4 + 2*i], edge, scores[:, 2*i:2*i + 2], train, cal)
                raw_cal = half_probability(rates[cal], edge[cal], fit, i)
                raw_test = half_probability(rates[test], edge[test], fit, i)
            else:
                model = classifier(family).fit(x[train], y[train])
                raw_cal, raw_test = probabilities(model, x[cal]), probabilities(model, x[test])
            _, markets[market] = calibrated(raw_cal, y[cal], raw_test)
        partition = defaultdict(list)
        for i, j in enumerate(np.flatnonzero(test)):
            probs = {}
            for market, values in markets.items():
                p = values[i]
                probs[market] = (1-p, p) if np.ndim(p) == 0 else p
            match = rows[j]
            actual = full_choices(*ft[j])
            actual.update({k: SELECTIONS[k][halves[n][j]] for n, k in enumerate(HALVES)})
            partition[days[j]].append((match.date, str(match.id), probs, full_choices(*modes[i]), actual))
        partitions.append(partition)
    return partitions


def rank(fixtures, profile, rule, thresholds):
    ranked = []
    for kickoff, match_id, probs, mode, actual in fixtures:
        choices = [(float(p), market, selection) for market in profile
                   for selection, p in zip(SELECTIONS[market], probs[market])
                   if (rule != "threshold" or p >= thresholds[market])
                   and (rule != "score_agreement" or mode.get(market, selection) == selection)]
        if choices:
            p, market, selection = min(choices, key=lambda c: (-c[0], c[1], c[2]))
            ranked.append((-p, kickoff, match_id, actual[market] == selection))
    return sorted(ranked)


def evaluate(days, profile, length, rules, thresholds):
    outcomes = {r: [] for r in rules}
    eligible = dict.fromkeys(rules, 0)
    for fixtures in days.values():
        ranked = {rule: rank(fixtures, profile, rule, thresholds) for rule in rules}
        for rule, picks in ranked.items():
            eligible[rule] += len(picks) >= length
        if min(map(len, ranked.values())) < length:
            continue
        for rule, picks in ranked.items():
            outcomes[rule].append(sum(c[3] for c in picks[:length]))
    paired = len(outcomes[rules[0]])
    return {"days": len(days), "common_coupons": paired, "eligible_coupons": eligible, "rules": {
        rule: {"correct_picks": sum(scores), "total_picks": paired * length,
               "all_correct_coupons": scores.count(length),
               "pick_accuracy": sum(scores)/(paired*length) if paired else None,
               "coupon_accuracy": scores.count(length)/paired if paired else None}
        for rule, scores in outcomes.items()
    }}


def choose_thresholds(dev):
    candidates = []
    for shift in SHIFTS:
        thresholds = {k: round(v+shift, 2) for k, v in THRESHOLDS.items()}
        results = evaluate(dev, PROFILES["all"], 10, ("v6", "threshold"), thresholds)
        n = results["common_coupons"]
        coverage = n / max(1, results["eligible_coupons"]["v6"])
        if n >= 25 and coverage >= .65:
            scores = results["rules"]
            gains = tuple(scores["threshold"][m]-scores["v6"][m] for m in ("coupon_accuracy", "pick_accuracy"))
            candidates.append(((gains, coverage), thresholds))
    return max(candidates, key=lambda x: x[0])[1] if candidates else THRESHOLDS


def compare(history, pressure=None, families=None):
    families = families or {k:"CatBoost" for k in HALVES}
    partitions = predict_folds(history, pressure, families, calibrate_btts=True)
    first, second, holdout = partitions
    dev = {**first, **second}
    thresholds = choose_thresholds(dev)
    results = {name: {str(n): evaluate(holdout, profile, n, RULES, thresholds) for n in LENGTHS}
               for name, profile in PROFILES.items()}
    paired = {rule: {name: {str(n): evaluate(holdout, profile, n, ("v6", rule), thresholds) for n in LENGTHS}
                     for name, profile in PROFILES.items()} for rule in RULES[1:]}
    improved = {}
    for rule, profiles in paired.items():
        primary = profiles["all"]["10"]
        eligible = primary["eligible_coupons"]["v6"]
        scores = primary["rules"]
        gains = tuple((scores[rule][m] or 0)-(scores["v6"][m] or 0)
                      for m in ("coupon_accuracy", "pick_accuracy"))
        if primary["common_coupons"] >= 30 and primary["common_coupons"] >= .65*eligible and min(gains) > 0:
            improved[rule] = gains
    winner = max(improved, key=improved.get) if improved else None
    return {"development_period":[min(dev),max(dev)],"test_period":[min(holdout),max(holdout)],
            "test_matches":sum(map(len,holdout.values())), "families":families,
            "thresholds":thresholds,"results":results,"paired":paired,"winner":winner,"kg_calibration":kg_validation(partitions)}


def kg_validation(partitions):
    """Compare a pre-match BTTS calibrator, leaving all other markets and rules identical."""
    holdout = partitions[-1]
    rows = [m for fixtures in holdout.values() for m in fixtures]
    y = np.asarray([m[4]["btts"]=="yes" for m in rows])
    def measures(key):
        p = np.asarray([m[2][key][1] for m in rows])
        return {"brier": float(np.mean((p-y)**2)), "log_loss": float(log_loss(y,p))}
    metrics = {key:measures(key) for key in ("btts","btts_calibrated")}
    result = {}
    for profile, markets in PROFILES.items():
        result[profile] = {}
        for length in LENGTHS:
            rule = "score_agreement" if profile=="full_match" and length==5 else "v6"
            scores = {"current":[],"calibrated":[]}
            for day in holdout.values():
                if len(day)<length:
                    continue
                adjusted = [(t,i,{**p,"btts":p["btts_calibrated"]},choice,actual)
                            for t,i,p,choice,actual in day]
                for key, candidates in (("current",day),("calibrated",adjusted)):
                    picked = rank(candidates, markets, rule, THRESHOLDS)[:length]
                    scores[key].append(sum(m[3] for m in picked))
            result[profile][str(length)] = {
                key:{"coupons":len(outcomes),"correct":sum(outcomes),"entire_coupons":outcomes.count(length)}
                for key,outcomes in scores.items()
            }
    return {"matches":len(rows),"period":[min(holdout),max(holdout)],"metrics":metrics,"coupons":result}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, default=Path("data/history"))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    history, _ = archive_history(args.history)
    report = compare(history)
    report["source"] = "OpenFootball (no pressure features)"
    args.report.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    print(f'Coupon backtest: {report["test_matches"]} test matches | winner: {report["winner"] or "V6"}')


if __name__ == "__main__":
    main()
