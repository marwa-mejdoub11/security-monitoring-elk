"""
Module I : détection des IP au comportement anormal (Isolation Forest).

Principe : chaque IP est résumée par 8 mesures sur 24 heures. Le modèle apprend à quoi ressemble le
trafic habituel, SANS connaître les attaques, puis donne à chaque IP un score de 0 (habituel) à 100.
Les étiquettes de la simulation servent seulement à mesurer la qualité du modèle.
"""
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.ensemble import IsolationForest

from logs.security import max_failures_in_window
from logs.simulation import NORMAL, Company

FEATURES = {
    "attempts": "nombre de tentatives",
    "failure_rate": "part d'échecs",
    "failures_15min": "échecs en 15 minutes",
    "accounts": "comptes visés",
    "unknown_accounts": "part de comptes inconnus",
    "new_country": "part de pays inhabituels pour l'utilisateur",
    "night": "part d'activité la nuit",
    "regularity": "régularité du rythme (comme un robot)",
}
WINDOW = timedelta(hours=24)
HISTORY = timedelta(days=14)
RULE_FAILURES = 5  # règle du scénario C : 5 échecs en 15 minutes
SHARES = ("failure_rate", "unknown_accounts", "new_country", "night", "regularity")


# --- Mesures ------------------------------------------------------------------

def habits(events):
    """Pays habituels de chaque utilisateur, d'après ses connexions réussies"""
    known = defaultdict(set)
    for (username, country), count in Counter(
            (e["username"], e["country"]) for e in events if e["success"] and e["country"]).items():
        if count >= 2:  # une seule connexion ne fait pas une habitude
            known[username].add(country)
    return known


def regularity(timestamps):
    """Proche de 1 si les tentatives sont espacées régulièrement, 0 s'il y en a trop peu"""
    if len(timestamps) < 5:
        return 0.0
    gaps = np.diff(sorted(timestamps))
    return float(max(0.0, 1 - np.std(gaps) / np.mean(gaps))) if np.mean(gaps) > 0 else 1.0


def measure(events, known, tz=timezone.utc):
    """
    Les 8 mesures d'une IP, à partir de ses événements des dernières 24 heures.
    Sans aucun historique (known vide), aucun compte n'est considéré comme inconnu.
    """
    failures = [e for e in events if not e["success"]]
    accounts = {e["username"] for e in events}
    with_habits = [e for e in events if known.get(e["username"]) and e["country"]]
    hours = [e["ts"].astimezone(tz).hour for e in events]
    return {
        "attempts": len(events),
        "failure_rate": len(failures) / len(events),
        "failures_15min": max_failures_in_window(
            [(e["ts"].timestamp() * 1000, i) for i, e in enumerate(failures)], 15),
        "accounts": len(accounts),
        "unknown_accounts": sum(not known.get(name) for name in accounts) / len(accounts) if known else 0.0,
        "new_country": (sum(e["country"] not in known[e["username"]] for e in with_habits) / len(with_habits)
                        if with_habits else 0.0),
        "night": sum(hour < 6 or hour >= 22 for hour in hours) / len(hours),
        "regularity": regularity([e["ts"].timestamp() for e in events]),
    }


def by_ip(events):
    groups = defaultdict(list)
    for event in events:
        groups[event["ip"]].append(event)
    return groups


def vector(measures):
    """Les quantités passent en logarithme : l'écart entre 1 et 10 compte plus qu'entre 101 et 110"""
    return [math.log1p(measures[name]) if name in ("attempts", "failures_15min", "accounts") else measures[name]
            for name in FEATURES]


# --- Modèle -------------------------------------------------------------------

@dataclass
class Detector:
    forest: IsolationForest
    typical: np.ndarray   # valeur médiane de chaque mesure
    low: float            # anomalie médiane -> score 0
    high: float           # anomalie extrême -> score 100

    @classmethod
    def train(cls, rows, seed=0):
        forest = IsolationForest(n_estimators=200, max_samples=min(1024, len(rows)), random_state=seed).fit(rows)
        raw = -forest.score_samples(rows)
        return cls(forest, np.median(rows, axis=0), float(np.median(raw)), float(np.quantile(raw, 0.999)))

    def points(self, rows):
        """Score avant limitation entre 0 et 100"""
        raw = -self.forest.score_samples(np.asarray(rows))
        return 100 * (raw - self.low) / (self.high - self.low)

    def scores(self, rows):
        return np.clip(self.points(rows), 0, 100)

    def reasons(self, row, limit=4):
        """
        Mesures qui font monter le score : on remplace chacune par sa valeur habituelle
        et on regarde de combien le score baisse.
        """
        variants = np.tile(row, (len(row) + 1, 1))
        for i in range(len(row)):
            variants[i + 1, i] = self.typical[i]
        points = self.points(variants)
        gains = sorted(((float(points[0] - value), name) for value, name in zip(points[1:], FEATURES)), reverse=True)
        return [name for gain, name in gains[:limit] if gain >= 1]


    def explain(self, measures):
        """Raisons lisibles : « comptes visés : 14 (habituel : 1) »"""
        def show(name, value):
            return f"{value:.0%}".replace("%", " %") if name in SHARES else f"{value:.0f}"
        usual = {name: value if name in SHARES else math.expm1(value) for name, value in zip(FEATURES, self.typical)}
        return [f"{FEATURES[name]} : {show(name, measures[name])} (habituel : {show(name, usual[name])})"
                for name in self.reasons(vector(measures))]


# --- Entraînement et évaluation -------------------------------------------------

def windows(seed, days=60, attacks_per_day=0.6):
    """
    Exemples (une ligne par IP et par période de 24 h) d'une entreprise simulée.
    Les 14 premiers jours servent seulement à apprendre les habitudes de pays.
    """
    company = Company(seed)
    first = datetime(2026, 1, 5, tzinfo=timezone.utc)
    events = company.traffic(first, days, attacks_per_day)
    samples = []
    for day in range(HISTORY.days, days - 1):
        start = first + timedelta(days=day, hours=company.rng.randrange(24))
        known = habits(e for e in events if start - HISTORY <= e["ts"] < start)
        for ip, group in by_ip(e for e in events if start <= e["ts"] < start + WINDOW).items():
            labels = {e["label"] for e in group} - {NORMAL}
            samples.append({"ip": ip, "measures": measure(group, known),
                            "label": labels.pop() if labels else NORMAL})
    return samples


def best_threshold(scores, attacks, max_false_alarms=0.01):
    """Plus petit seuil qui garde au plus 1 % de fausses alertes sur le trafic normal"""
    return int(min(95, math.ceil(np.quantile(scores[~attacks], 1 - max_false_alarms))))


def quality(flagged, attacks):
    found = int((flagged & attacks).sum())
    false_alarms = int((flagged & ~attacks).sum())
    return {"found": found, "attacks": int(attacks.sum()), "false_alarms": false_alarms,
            "normal": int((~attacks).sum()),
            "recall": round(100 * found / max(1, attacks.sum()), 1),
            "precision": round(100 * found / max(1, found + false_alarms), 1)}


def train_and_evaluate(test_seeds=(401, 402, 403, 404, 405)):
    """
    Trois jeux séparés, issus d'entreprises différentes : entraînement (sans étiquettes),
    réglage du seuil, puis test. Les résultats publiés viennent uniquement du test.
    """
    rows = lambda samples: np.array([vector(s["measures"]) for s in samples])
    is_attack = lambda samples: np.array([s["label"] != NORMAL for s in samples])

    # Dans une vraie entreprise, les attaques sont rares : l'entraînement respecte cette proportion
    training = [s for seed in (101, 102, 103, 104, 105) for s in windows(seed, attacks_per_day=0.05)]
    detector = Detector.train(rows(training))
    tuning = [s for seed in (201, 202) for s in windows(seed)]
    threshold = best_threshold(detector.scores(rows(tuning)), is_attack(tuning))

    test = [s for seed in test_seeds for s in windows(seed)]
    attacks = is_attack(test)
    model = detector.scores(rows(test)) >= threshold
    rule = np.array([s["measures"]["failures_15min"] >= RULE_FAILURES for s in test])
    labels = np.array([s["label"] for s in test])
    return detector, {
        "threshold": threshold, "training_size": len(training), "test_size": len(test),
        "test_days": len(test_seeds) * (60 - HISTORY.days - 1),
        "model": quality(model, attacks), "rule": quality(rule, attacks), "both": quality(model | rule, attacks),
        "by_attack": {label: {"total": int((labels == label).sum()),
                              "model": int((model & (labels == label)).sum()),
                              "rule": int((rule & (labels == label)).sum())}
                      for label in sorted(set(labels) - {NORMAL})},
    }
