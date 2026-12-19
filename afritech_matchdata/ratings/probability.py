"""Win/draw/loss odds and score probabilities from ratings.

OrderedLogit: P(away win) = s(t1 - b*x), P(draw) = s(t2 - b*x) - s(t1 - b*x), P(home win) = 1 - s(t2 - b*x),
s the logistic function, fitted by maximum likelihood on 2000-2013 matches only. The input x is
the rating gap: dr / 400 for the single Elo (home term included), log(xg_home / xg_away) for the
attack-and-defence models.

GoalsMap (single Elo only): one pooled Poisson regression of goals (capped at 8) on +-dr / 400,
fitted on the same 2000-2013 window, so the single Elo has an expected-goals line to compare.

score_grid: independent Poisson score grid for two expected-goal values, rows = home goals.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, gammaln

EPS = 1e-12


@dataclass
class OrderedLogit:
    t1: float
    t2: float
    b: float

    def predict(self, x) -> np.ndarray:
        """(n, 3) array of [home win, draw, away win]; each row sums to 1."""
        x = np.asarray(x, dtype=float)
        lo = expit(self.t1 - self.b * x)
        hi = expit(self.t2 - self.b * x)
        out = np.column_stack([1.0 - hi, hi - lo, lo])
        return np.clip(out, EPS, 1.0) / np.clip(out, EPS, 1.0).sum(axis=1, keepdims=True)

    @classmethod
    def fit(cls, x, outcome) -> "OrderedLogit":
        """outcome: 0 home win, 1 draw, 2 away win."""
        x = np.asarray(x, dtype=float)
        y = np.asarray(outcome, dtype=int)

        def nll(theta):
            t1, gap, b = theta
            m = cls(t1, t1 + np.exp(gap), b).predict(x)
            return -np.log(m[np.arange(len(y)), y]).sum()

        res = minimize(nll, x0=np.array([-1.0, np.log(1.0), 1.0]), method="Nelder-Mead",
                       options={"xatol": 1e-9, "fatol": 1e-9, "maxiter": 20000})
        t1, gap, b = res.x
        return cls(float(t1), float(t1 + np.exp(gap)), float(b))


@dataclass
class GoalsMap:
    """Single Elo expected goals: lam_home = exp(a + b*x), lam_away = exp(a - b*x), x = dr / 400.

    One pooled Poisson regression on both sides' goals (capped at 8), symmetric in the rating gap.
    """
    a: float
    b: float

    def predict(self, x) -> tuple[np.ndarray, np.ndarray]:
        x = np.asarray(x, dtype=float)
        return np.exp(self.a + self.b * x), np.exp(self.a - self.b * x)

    @classmethod
    def fit(cls, x, goals_home, goals_away, cap: int = 8) -> "GoalsMap":
        x = np.asarray(x, dtype=float)
        xx = np.concatenate([x, -x])
        g = np.minimum(np.concatenate([np.asarray(goals_home), np.asarray(goals_away)]), cap).astype(float)

        def nll(beta):
            eta = beta[0] + beta[1] * xx
            return -(g * eta - np.exp(eta) - gammaln(g + 1)).sum()

        r = minimize(nll, x0=np.array([np.log(g.mean() + EPS), 0.0]), method="BFGS")
        return cls(float(r.x[0]), float(r.x[1]))


def outcome_codes(goals_home, goals_away) -> np.ndarray:
    gh = np.asarray(goals_home)
    ga = np.asarray(goals_away)
    return np.where(gh > ga, 0, np.where(gh == ga, 1, 2))


def score_grid(xg_home: float, xg_away: float, max_goals: int = 10) -> np.ndarray:
    """(max_goals+1)^2 independent Poisson grid, renormalised to sum to 1."""
    k = np.arange(max_goals + 1)
    ph = np.exp(k * np.log(xg_home) - xg_home - gammaln(k + 1))
    pa = np.exp(k * np.log(xg_away) - xg_away - gammaln(k + 1))
    g = np.outer(ph, pa)
    return g / g.sum()


def grid_outcome(grid: np.ndarray) -> tuple[float, float, float]:
    return float(np.tril(grid, -1).sum()), float(np.trace(grid)), float(np.triu(grid, 1).sum())


def most_likely_scores(grid: np.ndarray, n: int = 3) -> list[tuple[int, int, float]]:
    flat = np.argsort(grid, axis=None)[::-1][:n]
    return [(int(i), int(j), float(grid[i, j])) for i, j in zip(*np.unravel_index(flat, grid.shape))]
