"""Held-out test of the rating models (the table in the build brief, section 6).

Protocol: ratings run over the whole file from 1872 (each match sees only earlier matches); the
win/draw/loss map and the single Elo goals map are fitted on 2000-2013 only; every match from
1 January 2014 to the end of the file is scored. Metrics per test group: log loss, ranked
probability score, share of correct calls (the most likely of win/draw/loss happened), and mean
absolute error of total goals (goals capped at 8). The log-loss gap single - split gets a paired
bootstrap (4,000 resamples, fixed seed).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import models
from .probability import GoalsMap, OrderedLogit, outcome_codes
from .teams import AFRICA_COMPETITIVE, CAF

FIT_YEARS = (2000, 2013)
TEST_FROM = "2014-01-01"
REFERENCE_CUTOFF = "2026-11-17"
BOOTSTRAP_N = 4000
SEED = 20261219
GOAL_CAP = models.GOAL_CAP

# Brief section 6 (Claude Duet, 19 Dec 2026, file to 17 Nov 2026): matches, log loss single/split,
# correct calls single/split, total-goals error single/split.
REFERENCE = {
    "All internationals": (12547, 0.8794, 0.8717, 0.598, 0.604, 1.429, 1.394),
    "Any African team": (3204, 0.9482, 0.9421, 0.548, 0.551, 1.336, 1.279),
    "Africa v Africa": (2643, 0.9456, 0.9403, 0.545, 0.547, 1.328, 1.261),
    "Africa v Africa, AFCON + World Cup qualifiers": (1782, 0.9089, 0.9029, 0.572, 0.572, 1.342, 1.265),
}
REFERENCE_BOOTSTRAP = {"All internationals": (0.0077, 0.0052, 0.0102), "Africa v Africa": (0.0053, 0.0008, 0.0099)}
TOLERANCE = 0.002


@dataclass
class Fitted:
    """One model fitted end to end: ratings, outcome map, expected goals and odds for every match."""
    name: str
    run: models.RatingRun
    logit: OrderedLogit
    x: np.ndarray            # rating gap fed to the outcome map
    probs: np.ndarray        # (n, 3) home win, draw, away win
    xg_home: np.ndarray
    xg_away: np.ndarray
    goals: GoalsMap | None = None


def _fit_window(df: pd.DataFrame) -> np.ndarray:
    y = df["date"].dt.year
    return ((y >= FIT_YEARS[0]) & (y <= FIT_YEARS[1])).to_numpy()


def fit_single(df: pd.DataFrame) -> Fitted:
    run = models.single_elo(df)
    x = run.history["elo_dr"].to_numpy() / 400.0
    w = _fit_window(df)
    y = outcome_codes(df["home_score"], df["away_score"])
    logit = OrderedLogit.fit(x[w], y[w])
    goals = GoalsMap.fit(x[w], df["home_score"].to_numpy()[w], df["away_score"].to_numpy()[w])
    lh, la = goals.predict(x)
    return Fitted("single", run, logit, x, logit.predict(x), lh, la, goals)


def fit_split(df: pd.DataFrame, variant: str = "afritech") -> Fitted:
    run = models.split_elo(df, variant)
    lh = run.history["xg_home"].to_numpy()
    la = run.history["xg_away"].to_numpy()
    x = np.log(lh / la)
    w = _fit_window(df)
    y = outcome_codes(df["home_score"], df["away_score"])
    logit = OrderedLogit.fit(x[w], y[w])
    return Fitted(variant, run, logit, x, logit.predict(x), lh, la)


def groups(df: pd.DataFrame) -> dict[str, np.ndarray]:
    test = (df["date"] >= pd.Timestamp(TEST_FROM)).to_numpy()
    h = df["home_team"].isin(CAF).to_numpy()
    a = df["away_team"].isin(CAF).to_numpy()
    comp = df["tournament"].isin(AFRICA_COMPETITIVE).to_numpy()
    return {
        "All internationals": test,
        "Any African team": test & (h | a),
        "Africa v Africa": test & h & a,
        "Africa v Africa, AFCON + World Cup qualifiers": test & h & a & comp,
    }


def per_match(f: Fitted, df: pd.DataFrame) -> pd.DataFrame:
    y = outcome_codes(df["home_score"], df["away_score"])
    p = f.probs
    onehot = np.eye(3)[y]
    cum_p = np.cumsum(p, axis=1)[:, :2]
    cum_o = np.cumsum(onehot, axis=1)[:, :2]
    total = np.minimum(df["home_score"].to_numpy(), GOAL_CAP) + np.minimum(df["away_score"].to_numpy(), GOAL_CAP)
    return pd.DataFrame({
        "logloss": -np.log(p[np.arange(len(y)), y]),
        "rps": 0.5 * ((cum_p - cum_o) ** 2).sum(axis=1),
        "correct": (p.argmax(axis=1) == y).astype(float),
        "goals_err": np.abs(total - (f.xg_home + f.xg_away)),
    }, index=df.index)


def bootstrap_gap(a: np.ndarray, b: np.ndarray, n: int = BOOTSTRAP_N, seed: int = SEED) -> tuple[float, float, float]:
    """Mean of a - b and its 95% paired-bootstrap percentile interval."""
    d = np.asarray(a) - np.asarray(b)
    rng = np.random.default_rng(seed)
    means = np.array([d[rng.integers(0, len(d), len(d))].mean() for _ in range(n)])
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)


def table(df: pd.DataFrame, single: Fitted, split: Fitted) -> pd.DataFrame:
    ms, mp = per_match(single, df), per_match(split, df)
    rows = []
    for name, m in groups(df).items():
        gap = bootstrap_gap(ms["logloss"].to_numpy()[m], mp["logloss"].to_numpy()[m])
        rows.append({
            "group": name, "matches": int(m.sum()),
            "logloss_single": ms["logloss"][m].mean(), "logloss_split": mp["logloss"][m].mean(),
            "rps_single": ms["rps"][m].mean(), "rps_split": mp["rps"][m].mean(),
            "correct_single": ms["correct"][m].mean(), "correct_split": mp["correct"][m].mean(),
            "goals_err_single": ms["goals_err"][m].mean(), "goals_err_split": mp["goals_err"][m].mean(),
            "gap": gap[0], "gap_lo": gap[1], "gap_hi": gap[2],
        })
    return pd.DataFrame(rows)


def check_reference(t: pd.DataFrame, tol: float = TOLERANCE) -> list[str]:
    """Problems against the brief's reference table; empty when every log loss is within tol."""
    problems = []
    for _, r in t.iterrows():
        ref = REFERENCE[r["group"]]
        if r["matches"] != ref[0]:
            problems.append(f"{r['group']}: {r['matches']} matches, reference {ref[0]}")
        for got, want, what in ((r["logloss_single"], ref[1], "single"), (r["logloss_split"], ref[2], "split")):
            if abs(got - want) > tol:
                problems.append(f"{r['group']}: log loss {what} {got:.4f}, reference {want:.4f}")
    return problems


def format_table(t: pd.DataFrame) -> str:
    lines = ["| Test group | Matches | Log loss single -> split | RPS single -> split | Correct calls single -> split "
             "| Total-goals error single -> split | Log-loss gap (95% interval) |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for _, r in t.iterrows():
        lines.append(
            f"| {r['group']} | {r['matches']:,} | {r['logloss_single']:.4f} -> {r['logloss_split']:.4f} "
            f"| {r['rps_single']:.4f} -> {r['rps_split']:.4f} "
            f"| {100 * r['correct_single']:.1f}% -> {100 * r['correct_split']:.1f}% "
            f"| {r['goals_err_single']:.3f} -> {r['goals_err_split']:.3f} "
            f"| {r['gap']:.4f} ({r['gap_lo']:.4f} to {r['gap_hi']:.4f}) |")
    return "\n".join(lines)
