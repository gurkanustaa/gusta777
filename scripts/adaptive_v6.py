"""Chronological Adaptive Football Model V6. Trains from completed, scoped fixtures."""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import argparse
import json

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.special import gammaln
from scipy.stats import poisson
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, log_loss
from lightgbm import LGBMClassifier
from catboost import CatBoostClassifier

from half_btts_ml import (BUFFER, HALVES, State as V5HalfState, fixture,
                          fit_v5, logit, predict_v5, threshold)
from history_model import adaptive_rates, dt, teamkey
from pressure_features import summarize as pressure_summary, vector as pressure_vector

VERSION = "Adaptive Football Model V6"
DEFAULT_RATES = np.array([1.50, 1.20, .68, .52, .82, .68])
DOMESTIC_ARCHIVE = frozenset(("E0", "D1", "SP1", "I1", "N1", "F1", "T1", "P1"))
SCORE_LIMIT = 20
SCORE_AXIS = np.arange(SCORE_LIMIT)
HOME, AWAY = np.meshgrid(SCORE_AXIS, SCORE_AXIS, indexing="ij")
TOTAL = HOME + AWAY
RESULT = np.where(HOME > AWAY, 0, np.where(HOME == AWAY, 1, 2))
BANDS = np.digitize(TOTAL, [2, 4, 6])
MIN_TEST_ROWS = 600
MIN_TEST_DAYS = 60
MARKETS = ("result", "over_2_5", "btts", "total_goals", *HALVES)


@dataclass(frozen=True)
class Match:
    id: int
    date: datetime
    league: str | int
    season: int
    home: str | int
    away: str | int
    hh: int = 0
    ah: int = 0
    sh: int = 0
    sa: int = 0

    def half_row(self):
        return (self.id, self.date, self.league, self.season, self.home,
                self.away, self.hh, self.ah, self.sh, self.sa)


def verified(rows):
    """Drop conflicting IDs or team appearances and report exclusions."""
    excluded = Counter()
    by_id = defaultdict(set)
    for row in rows:
        if not row.home or not row.away or row.home == row.away or row.date.tzinfo is None:
            excluded["invalid_identity"] += 1
            continue
        if min(row.hh, row.ah, row.sh, row.sa) < 0 or max(row.hh + row.sh, row.ah + row.sa) >= SCORE_LIMIT:
            excluded["invalid_score"] += 1
            continue
        if row in by_id[row.id]:
            excluded["duplicate"] += 1
        by_id[row.id].add(row)
    by_pair = defaultdict(list)
    for candidates in by_id.values():
        if len(candidates) != 1:
            excluded["conflicting_id"] += len(candidates)
            continue
        row = next(iter(candidates))
        by_pair[row.league, row.season, row.date.date(), row.home, row.away].append(row)
    accepted = []
    for candidates in by_pair.values():
        results = {(r.hh, r.ah, r.sh, r.sa) for r in candidates}
        if len(results) > 1:
            excluded["conflicting_fixture"] += len(candidates)
        else:
            accepted.append(min(candidates, key=lambda r: r.id))
            excluded["duplicate"] += len(candidates) - 1
    appearances = Counter((r.league, r.season, r.date.date(), team)
                          for r in accepted for team in (r.home, r.away))
    clean = [r for r in accepted if all(appearances[r.league, r.season, r.date.date(), team] == 1
                                       for team in (r.home, r.away))]
    excluded["overlapping_team_fixtures"] = len(accepted) - len(clean)
    return sorted(clean, key=lambda r: (r.date, r.id)), dict(excluded)


def archive_history(root):
    rows = []
    missing = 0
    for file in sorted(root.glob("*_*.json")):
        league, season = file.stem.split("_", 1)
        if league not in DOMESTIC_ARCHIVE:
            continue
        for row in json.loads(file.read_text()):
            if row["league"] != league or row["season"] != season:
                raise ValueError(f"Incorrect partition in {file.name}")
            ft, ht = row["ft"], row["ht"]
            if ht is None:
                missing += 1
                continue
            if any(type(x) is not int for x in (*ft, *ht)):
                raise ValueError(f"Invalid score in {file.name}")
            home, away = [f"{league}:{name}" if name else ""
                          for name in (teamkey(row["home"]), teamkey(row["away"]))]
            rows.append(Match(len(rows) + 1, dt(row["date"] + "T00:00:00Z"), league,
                              int(season[:4]), home, away, *ht, ft[0] - ht[0], ft[1] - ht[1]))
    clean, excluded = verified(rows)
    return clean, {**excluded, "missing_halftime": missing}


def weighted_rate(values, prior):
    """Gamma-Poisson posterior mean using Kish effective sample size."""
    weights = np.exp(-np.arange(len(values)) / 5)
    n = weights.sum() ** 2 / np.square(weights).sum()
    return (n * np.average(values, axis=0, weights=weights) + 6 * prior) / (n + 6)


class Form:
    def __init__(self, pressure=None):
        self.leagues = defaultdict(lambda: np.zeros(7))
        self.venue = defaultdict(lambda: deque(maxlen=10))
        self.season = defaultdict(lambda: deque(maxlen=10))
        self.season_venue = defaultdict(lambda: deque(maxlen=10))
        self.elo = defaultdict(lambda: 1500.)
        self.pressure = pressure
        self.pressure_history = defaultdict(lambda: deque(maxlen=10))

    def add(self, r):
        rh, ra = self.elo[r.home], self.elo[r.away]
        expected = 1 / (1 + 10 ** ((ra - rh - 60) / 400))
        hg, ag = r.hh + r.sh, r.ah + r.sa
        actual = 1 if hg > ag else 0 if hg < ag else .5
        change = 20 * (actual - expected)
        self.elo[r.home] += change
        self.elo[r.away] -= change
        self.leagues[r.league] += [1, hg, ag, r.hh, r.ah, r.sh, r.sa]
        for home, team, opponent_elo, goals in (
            (True, r.home, ra, (r.hh, r.ah, r.sh, r.sa)),
            (False, r.away, rh, (r.ah, r.hh, r.sa, r.sh)),
        ):
            h1, a1, h2, a2 = goals
            row = dict(gf=h1 + h2, ga=a1 + a2, hf=h1, ha=a1, sf=h2, sa=a2,
                       opponent_elo=opponent_elo)
            self.venue[r.league, team, home].appendleft(row)
            self.season[r.league, r.season, team].appendleft(row)
            self.season_venue[r.league, r.season, team, home].appendleft(row)
            if self.pressure is not None:
                self.pressure_history[team].append(pressure_vector(self.pressure.get(r.id, {}), home, goals))

    def features(self, r):
        home = self.venue[r.league, r.home, True]
        away = self.venue[r.league, r.away, False]
        if not home or not away:
            return None
        l = self.leagues[r.league]
        prior = (l[1:] + 30 * DEFAULT_RATES) / (l[0] + 30)
        aprior = prior[[1, 0, 3, 2, 5, 4]]
        stat_keys = ("gf", "ga", "hf", "ha", "sf", "sa")
        h = weighted_rate([[m[key] for key in stat_keys] for m in home], prior)
        a = weighted_rate([[m[key] for key in stat_keys] for m in away], aprior)
        rates = (h + a[[1, 0, 3, 2, 5, 4]]) / 2
        opponent = [np.mean([m["opponent_elo"] for m in recent]) for recent in (home, away)]
        elo = [self.elo[r.home], self.elo[r.away]]
        # An average faced opponent offsets strength of schedule in the two form samples.
        advantage = (elo[0] - elo[1] + .35 * (opponent[0] - opponent[1])) / 400
        features = [*rates, *prior, *h, *a, *opponent, *elo, advantage, len(home), len(away)]
        if self.pressure is not None:
            for team in (r.home, r.away):
                features.extend(pressure_summary(self.pressure_history[team], 10))
        v5_home = self.season_venue[r.league, r.season, r.home, True]
        v5_away = self.season_venue[r.league, r.season, r.away, False]
        if not v5_home or not v5_away:
            v5_home = self.season[r.league, r.season, r.home]
            v5_away = self.season[r.league, r.season, r.away]
        return features, rates, advantage, v5_home, v5_away, elo, opponent


def rates_for(rates, advantage, strength):
    multiplier = np.exp(np.clip(strength * advantage, -.85, .85))
    return np.clip(rates * np.stack((multiplier, 1 / multiplier), axis=-1), .04, 7.)


def dc_factor(home, away, lh, la, rho):
    # Bound rho per match so all four low-score corrections remain positive.
    rho = np.clip(rho, -.95 / np.maximum(lh, la), .95 / np.maximum(1., lh * la))
    return np.select([(home == 0) & (away == 0), (home == 0) & (away == 1),
                      (home == 1) & (away == 0), (home == 1) & (away == 1)],
                     [1 - lh * la * rho, 1 + lh * rho, 1 + la * rho, 1 - rho], default=1.)


def score_grid(rates, advantage, strength=0., rho=0., temperature=1.):
    lh, la = rates_for(np.atleast_2d(rates), np.atleast_1d(advantage), strength).T
    probabilities = poisson.pmf(SCORE_AXIS, lh[:, None])[:, :, None] * poisson.pmf(SCORE_AXIS, la[:, None])[:, None, :]
    probabilities *= dc_factor(HOME, AWAY, lh[:, None, None], la[:, None, None], rho)
    probabilities **= 1 / temperature
    return probabilities / probabilities.sum(axis=(1, 2), keepdims=True)


def fit_score(rates, advantage, scores, train, calibration):
    def loss(params):
        lh, la = rates_for(rates[train], advantage[train], params[0]).T
        h, a = scores[train].T
        ll = h * np.log(lh) - lh - gammaln(h + 1) + a * np.log(la) - la - gammaln(a + 1)
        return -np.mean(ll + np.log(dc_factor(h, a, lh, la, params[1])))
    fit = minimize(loss, [.2, -.07], bounds=[(0, 1.2), (-.25, .25)], method="L-BFGS-B")
    strength, rho = fit.x
    grid = score_grid(rates[calibration], advantage[calibration], strength, rho)
    h, a = scores[calibration].T
    indices = np.arange(len(grid))
    def objective(temperature):
        scaled = grid ** (1 / temperature)
        return -np.log(scaled[indices, h, a] / scaled.sum(axis=(1, 2))).mean()
    temperature = minimize_scalar(objective, bounds=(.65, 1.5), method="bounded").x
    return float(strength), float(rho), float(temperature)


def score_markets(grid):
    def mass(mask):
        return grid[:, mask].sum(axis=1)
    return {
        "result": np.column_stack([mass(RESULT == i) for i in range(3)]),
        "over_2_5": mass(TOTAL >= 3),
        "btts": mass((HOME > 0) & (AWAY > 0)),
        "total_goals": np.column_stack([mass(BANDS == i) for i in range(4)]),
    }


def half_probability(rates, advantage, fit, idx):
    # Use the same signed strength, while learning a separate Dixon-Coles rho per half.
    return score_markets(score_grid(rates[:, 2 + 2 * idx:4 + 2 * idx], advantage, *fit))["btts"]


def dataset(history, pressure, v5_pressure):
    state = Form(pressure)
    baseline = V5HalfState(v5_pressure)
    rows = []
    index = 0
    for match in history:
        while index < len(history) and history[index].date + BUFFER <= match.date:
            past = history[index]
            state.add(past)
            baseline.add(past.half_row())
            index += 1
        f = state.features(match)
        old_x, old_poisson = baseline.features(match.half_row(), match.date)
        if f is None or old_x is None or not f[3] or not f[4]:
            continue
        x, rates, advantage, hr, ar, _, _ = f
        rows.append((match.date.date().isoformat(), match.league, x, rates, advantage,
                     (match.hh, match.ah, match.sh, match.sa), adaptive_rates(list(hr), list(ar)),
                     old_x, old_poisson))
    return tuple(np.asarray(column) for column in zip(*rows)) if rows else ()


def folds(dates):
    days = np.unique(dates)
    boundaries = [days[int(len(days) * q)] for q in (.40, .55, .70, .85)] + ["9999-12-31"]
    # Prior windows are expanding. Each test date appears once.
    for test_start, test_end in zip(boundaries[1:], boundaries[2:]):
        train_end = days[int(np.searchsorted(days, test_start) * .78)]
        yield dates < train_end, (dates >= train_end) & (dates < test_start), (dates >= test_start) & (dates < test_end), train_end, test_start


def calibrated(raw_calibration, labels, raw_test):
    cal = LogisticRegression(C=5.).fit(logit(raw_calibration).reshape(-1, 1), labels)
    return cal, cal.predict_proba(logit(raw_test).reshape(-1, 1))[:, 1]


def classifier(name):
    if name == "LightGBM":
        return LGBMClassifier(n_estimators=160, learning_rate=.045, num_leaves=15,
                              min_child_samples=40, reg_lambda=5, verbosity=-1, n_jobs=2, random_state=42)
    return CatBoostClassifier(iterations=220, depth=5, learning_rate=.045, l2_leaf_reg=7,
                              thread_count=2, random_seed=42, verbose=False, allow_writing_files=False)


def probabilities(model, x):
    # LightGBM names ndarray features during fit. Use its native booster at inference.
    if isinstance(model, LGBMClassifier):
        return model.booster_.predict(x, num_threads=2)
    return model.predict_proba(x)[:, 1]


def measures(y, p, selection=None, classes=2):
    labels = np.arange(classes)
    actual = np.eye(classes)[y]
    dist = np.column_stack((1 - p, p)) if p.ndim == 1 else p
    predicted = dist.argmax(axis=1)
    if selection is not None:
        predicted = selection.astype(int)
    result = dict(n=len(y), log_loss=float(log_loss(y, dist, labels=labels)),
                  brier=float(np.mean(np.square(dist - actual).sum(axis=1)) / (2 if classes == 2 else 1)),
                  accuracy=float(np.mean(y == predicted)))
    if classes == 2 and len(np.unique(y)) == 2:
        result.update(ap=float(average_precision_score(y, p)),
                      precision=float(y[predicted == 1].mean()) if predicted.any() else 0.,
                      recall=float(np.sum((y == 1) & (predicted == 1)) / y.sum()))
    return result


def half_targets(scores):
    return [((scores[:, 2 * i] > 0) & (scores[:, 2 * i + 1] > 0)).astype(int) for i in range(2)]


def train_validate(history, pressure=None, v5_pressure=None):
    data = dataset(history, pressure, v5_pressure)
    report = {"version": VERSION, "status": "insufficient", "matches": len(history),
              "competitions": len({r.league for r in history}), "folds": []}
    if not data or len(data[0]) < 1200 or len(np.unique(data[0])) < 150:
        report["reason"] = "Walk-forward analizi için yeterli doğrulanmış maç yok."
        return report, None
    dates, leagues, x, rates, advantage, scores, v5_rates, v5_x, v5_baseline = data
    ft = scores[:, :2] + scores[:, 2:]
    target = {"result": np.where(ft[:, 0] > ft[:, 1], 0, np.where(ft[:, 0] == ft[:, 1], 1, 2)),
              "over_2_5": (ft.sum(axis=1) >= 3).astype(int), "btts": (ft > 0).all(axis=1).astype(int),
              "total_goals": np.digitize(ft.sum(axis=1), [2, 4, 6]),
              **dict(zip(HALVES, half_targets(scores)))}
    results = defaultdict(list)
    masks = []
    for train, cal, test, train_end, test_start in folds(dates):
        if min(train.sum(), cal.sum(), test.sum()) < 100 or any(
            min(target[key][mask].sum(), (1 - target[key][mask]).sum()) < 20
            for key in HALVES for mask in (train, cal, test)
        ):
            report["reason"] = "Bir zaman diliminde iki KG sınıfı için örnek yetersiz."
            return report, None
        params = fit_score(rates[:, :2], advantage, ft, train, cal)
        v5_score = score_markets(score_grid(v5_rates[test], np.zeros(test.sum())))
        v6_score = score_markets(score_grid(rates[test, :2], advantage[test], *params))
        fold = {"train_end_exclusive": str(train_end), "test_start": str(test_start),
                "test_end": str(dates[test][-1]), "train": int(train.sum()),
                "calibration": int(cal.sum()), "test": int(test.sum()), "markets": {}}
        def record(key, name, p, selection=None):
            classes = p.shape[1] if p.ndim == 2 else 2
            fold["markets"].setdefault(key, {})[name] = measures(target[key][test], p, selection, classes)
            results[key, name].append((p, selection))
        for key, p in v5_score.items():
            record(key, "V5", p)
            record(key, "Dixon-Coles", v6_score[key])
        for i, key in enumerate(HALVES):
            y = target[key]
            # V5's original classifier, features and stacking, fitted on this fold.
            v5 = fit_v5(v5_x, y, v5_baseline[:, i], train, cal)
            v5_cal = predict_v5(v5, v5_x[cal], v5_baseline[cal, i])
            p = predict_v5(v5, v5_x[test], v5_baseline[test, i])
            record(key, "V5", p, p >= threshold(y[cal], v5_cal))
            half_rates = rates[:, 2 + 2 * i:4 + 2 * i]
            fit = fit_score(half_rates, advantage, scores[:, 2 * i:2 * i + 2], train, cal)
            raw = half_probability(rates, advantage, fit, i)
            cal_model, p = calibrated(raw[cal], y[cal], raw[test])
            cut = threshold(y[cal], cal_model.predict_proba(logit(raw[cal]).reshape(-1, 1))[:, 1])
            record(key, "Dixon-Coles", p, p >= cut)
            for name in ("LightGBM", "CatBoost"):
                model = classifier(name).fit(x[train], y[train])
                raw_cal = probabilities(model, x[cal])
                cal_model, p = calibrated(raw_cal, y[cal], probabilities(model, x[test]))
                cut = threshold(y[cal], cal_model.predict_proba(logit(raw_cal).reshape(-1, 1))[:, 1])
                record(key, name, p, p >= cut)
        masks.append(test)
        report["folds"].append(fold)
    tests = np.any(masks, axis=0)
    report.update(status="tested", feature_rows=len(x), feature_count=x.shape[1],
                  test_start=str(dates[tests][0]), test_end=str(dates[tests][-1]),
                  test_rows=int(tests.sum()), test_days=len(np.unique(dates[tests])),
                  test_leagues={str(k): int(v) for k, v in Counter(leagues[tests]).items()},
                  markets={}, winners={})
    for (key, name), values in results.items():
        p = np.concatenate([v[0] for v in values])
        selection = None if values[0][1] is None else np.concatenate([v[1] for v in values])
        report["markets"].setdefault(key, {})[name] = measures(
            target[key][tests], p, selection, p.shape[1] if p.ndim == 2 else 2)
    # Pick model families using only the first two test windows. The final window is an independent gate.
    for key in MARKETS:
        candidates = [name for name in report["markets"][key] if name != "V5"]
        report["winners"][key] = min(candidates, key=lambda name: sum(
            f["markets"][key][name]["log_loss"] * f["test"] for f in report["folds"][:-1]))
    report["gate"] = gate(report)
    return report, (data, target)


def gate(report):
    """Require gains on mean Log Loss and Brier plus per-market guardrails."""
    failures = []
    if report["test_rows"] < MIN_TEST_ROWS or report["test_days"] < MIN_TEST_DAYS:
        failures.append("Test kapsamı yetersiz (600 maç, 60 gün).")
    for label, markets in (("Tüm dilimler", report["markets"]),
                           ("Son bağımsız dilim", report["folds"][-1]["markets"])):
        ratios = defaultdict(list)
        for key, winner in report["winners"].items():
            base, new = markets[key]["V5"], markets[key][winner]
            for metric in ("log_loss", "brier"):
                ratios[metric].append(new[metric] / base[metric])
                if new[metric] > 1.02 * base[metric]:
                    failures.append(f"{label} / {key}: {metric} %2 sınırını aştı.")
            if key in HALVES and new["ap"] < base["ap"] - .01:
                failures.append(f"{label} / {key}: PR-AUC farkı −0,01 altında.")
        for metric, values in ratios.items():
            if np.mean(values) >= 1.:
                failures.append(f"{label}: ortalama {metric} iyileşmedi.")
    return {"passed": not failures, "failures": failures}


def apply_validated(matches, fixtures, history, pressure, report, prepared, now):
    data, target = prepared
    dates, _, x, rates, advantage, scores, *_ = data
    unique = np.unique(dates)
    train = dates < unique[int(len(unique) * .85)]
    cal = ~train
    ft = scores[:, :2] + scores[:, 2:]
    score_fit = fit_score(rates[:, :2], advantage, ft, train, cal)
    half_models = {}
    for i, key in enumerate(HALVES):
        name = report["winners"][key]
        if name == "Dixon-Coles":
            fit = fit_score(rates[:, 2 + 2 * i:4 + 2 * i], advantage, scores[:, 2 * i:2 * i + 2], train, cal)
            raw = half_probability(rates[cal], advantage[cal], fit, i)
            model = None
        else:
            model = classifier(name).fit(x[train], target[key][train])
            raw = probabilities(model, x[cal])
            fit = None
        calibration, p = calibrated(raw, target[key][cal], raw)
        half_models[key] = model, fit, calibration, threshold(target[key][cal], p)
    state = Form(pressure)
    for match in history:
        if match.date + BUFFER <= now:
            state.add(match)
    by_id = {str(f["fixture"]["id"]): f for f in fixtures}
    updates = []
    for match in matches:
        raw = by_id.get(str(match.get("api_fixture_id")))
        identity = fixture(raw) if raw else None
        if not identity or identity[1] <= now or match.get("model_status") != "ready":
            continue
        fields = state.features(Match(*identity))
        if fields is None:
            continue
        features, r, edge, _, _, elo, opponent = fields
        grid = score_grid(r[:2], edge, *score_fit)
        markets = score_markets(grid)
        probabilities_1x2 = markets["result"][0].tolist()
        mode = np.unravel_index(grid[0].argmax(), grid[0].shape)
        lh, la = float((grid[0] * HOME).sum()), float((grid[0] * AWAY).sum())
        patch = dict(model_version=VERSION, model_label="Lig Bayes · Dixon-Coles · Elo",
                     home_win=probabilities_1x2[0], draw=probabilities_1x2[1], away_win=probabilities_1x2[2],
                     over_2_5=float(markets["over_2_5"][0]), btts=float(markets["btts"][0]),
                     predicted_score=f"{mode[0]}-{mode[1]}", expected_goals_home=lh, expected_goals_away=la,
                     expected_total_goals=lh + la, total_goals=dict(zip(("0-1", "2-3", "4-5", "6+"),
                                                                         markets["total_goals"][0].tolist())),
                     elo_home=elo[0], elo_away=elo[1], opponent_elo_home=float(opponent[0]),
                     opponent_elo_away=float(opponent[1]))
        halves = {}
        for i, (key, (ml, params, calibrator, cut)) in enumerate(half_models.items()):
            raw_p = probabilities(ml, np.asarray([features])) if ml is not None else half_probability(
                r[None, :], np.asarray([edge]), params, i)
            p = float(calibrator.predict_proba(logit(raw_p).reshape(-1, 1))[0, 1])
            patch[key] = p
            halves[key] = {"probability": p, "threshold": cut, "yes": p >= cut}
        patch["half_ml"] = {"version": VERSION, "halves": halves, "pressure_features": pressure is not None}
        updates.append((match, patch))
    # Preserve live coverage as part of model promotion.
    ready = sum(match.get("model_status") == "ready" and dt(match["kickoff"]) > now
                for match in matches)
    if not updates or len(updates) < ready:
        return 0
    for match, patch in updates:
        match.update(patch)
    # Do not silently mix unvalidated fallback probabilities into a V6 bulletin.
    projected = {id(match) for match, _ in updates}
    from history_model import unavailable
    for match in matches:
        if id(match) not in projected:
            match.update(unavailable("V6 için doğrulanmış takım geçmişi yetersiz.",
                                     match.get("history_home"), match.get("history_away")))
            for field in ("half_ml", "expected_goals_home", "expected_goals_away", "model_version"):
                match.pop(field, None)
    return len(updates)


def selftest():
    from datetime import timedelta, timezone

    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    history = [
        Match(1, base, 10, 2025, 1, 2, 1, 0, 2, 1),
        Match(2, base, 10, 2025, 3, 4, 0, 1, 1, 1),
    ]
    clean, audit = verified([*history, history[0]])
    assert clean == history and audit["duplicate"] == 1
    assert verified([history[0], Match(1, base, 10, 2025, 2, 1)])[0] == []
    assert verified([Match(1, base, 10, 2025, 1, 1)])[1]["invalid_identity"] == 1
    state = Form({})
    target = Match(3, base + timedelta(days=7), 10, 2025, 1, 4)
    assert state.features(target) is None
    for row in history:
        state.add(row)
    features, rates, advantage, _, _, elo, opponents = state.features(target)
    assert elo[0] > 1500 and opponents == [1500., 1500.]
    assert rates[0] != DEFAULT_RATES[0] and np.isnan(features).any()
    assert state.features(Match(3, target.date, 11, target.season, target.home, target.away)) is None
    grid = score_grid(rates[:2], advantage, .2, -.1)
    assert np.isclose(grid.sum(), 1.) and (grid > 0).all()
    assert np.isclose(score_markets(grid)["result"].sum(), 1.)
    assert np.isclose(score_markets(grid)["total_goals"].sum(), 1.)
    assert not np.isclose(grid[0, 0, 0], score_grid(rates[:2], advantage, .2, 0.)[0, 0, 0])
    assert np.array_equal(dataset(history, None, None), ())
    dates = np.arange("2025-01", "2026-01", dtype="datetime64[D]").astype(str)
    previous = np.zeros(len(dates), dtype=bool)
    for train, cal, test, *_ in folds(dates):
        assert max(dates[train]) < min(dates[cal]) < min(dates[test])
        assert not (test & previous).any()
        previous |= test
    print("V6 integrity, Elo, league isolation, Dixon-Coles and walk-forward tests passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, default=Path("data/history"))
    parser.add_argument("--report", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return
    if not args.report:
        parser.error("--report is required for walk-forward validation")
    history, integrity = archive_history(args.history)
    report, _ = train_validate(history)
    report.update(source="OpenFootball", integrity=integrity, pressure_features=False)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(f"V6: {report['status']} | {report.get('test_rows', 0)} test rows | gate: {report.get('gate')}")


if __name__ == "__main__":
    main()
