"""Rating engines: the single Elo benchmark and two attack-and-defence (offence/defence) models.

single_elo
    World Football Elo (eloratings.net method): start 1500, home term 100 on non-neutral ground,
    K by competition x 1.25, goal-difference multiplier 1 / 1.5 / (11 + margin) / 8.

split_elo, variant "afritech" (the rule in the build brief)
    log lam_home = mu + h*[not neutral] + c*(A_home - D_away)
    log lam_away = mu + c*(A_away - D_home),            c = ln(10) / 400
    start A = D = 0, mu = ln(1.3), h = 0.25; after the match, goals capped at 8, w = K_comp / 40:
    A_home += k*w*(g_home - lam_home), D_away -= k*w*(g_home - lam_home) (and the same for the away
    side), k = 8; drift mu += 0.002*(r_home + r_away)/2 and, on non-neutral ground only,
    h += 0.002*(r_home - r_away)/2, r = goals - expected goals.

split_elo, variant "multielo_2elood" (port of the author's library, for the comparison)
    Pure 2eloOD from multielo-football (Rennó-Costa, MIT), ``multielo/ratings.py::_compute_2elo_od``
    at commit c6c7b7e9, with the paper's fitted parameters (params_rating_2eloOD_pure_M32_ALL.json):
    lam_home = mu * 10**((O_home - D_away + H) / Ds), lam_away = mu * 10**((O_away - D_home - H) / Ds),
    exponents clipped to +-3 and lam to [0.01, 15]; O_home += K'(g - lam), D_away += K'(lam - g),
    K' = K * M in competitive matches, K otherwise.

split_elo, variant "multielo_2eloodcac" (port of the library's production offence/defence system)
    ``_compute_2elo_odc_adaptive`` with the library's default parameters: competition tiers, a goal-margin
    multiplier capped at 3, and a home advantage that adapts each year.

The CLI ``check-library`` runs the library itself and confirms both ports give the same ratings.
The default is the brief's rule (DEFAULT_VARIANT); see README.md for why.

Method credit: C. Rennó-Costa, "Offensive-Defensive Elo Ratings for Tactical Analytics in
International Football", arXiv:2612.25619 (2026); library github.com/cesarrennocosta/multielo-football
(MIT). Internal code only: anything a client sees says "attack rating" and "defence rating".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

C = math.log(10) / 400.0
K_MULTIPLIER = 1.25
GOAL_CAP = 8

WORLD_CUP = "FIFA World Cup"
CONTINENTAL_FINALS = frozenset({
    "African Cup of Nations", "UEFA Euro", "Copa América", "AFC Asian Cup", "Gold Cup",
    "Oceania Nations Cup", "Confederations Cup", "CONCACAF Championship",
})


def competition_k(tournament: str) -> float:
    """Base K by competition, before the 1.25 multiplier."""
    t = tournament.strip()
    if t == WORLD_CUP:
        return 60.0
    if t in CONTINENTAL_FINALS:
        return 50.0
    if "qualification" in t.lower() or "nations league" in t.lower():
        return 40.0
    if t == "Friendly":
        return 20.0
    return 30.0


def goal_multiplier(margin: int) -> float:
    m = abs(int(margin))
    if m <= 1:
        return 1.0
    if m == 2:
        return 1.5
    return (11.0 + m) / 8.0


def _arrays(df: pd.DataFrame):
    teams = pd.Index(pd.unique(pd.concat([df["home_team"], df["away_team"]], ignore_index=True)))
    hi = teams.get_indexer(df["home_team"])
    ai = teams.get_indexer(df["away_team"])
    gh = df["home_score"].to_numpy(dtype=np.int64)
    ga = df["away_score"].to_numpy(dtype=np.int64)
    neutral = df["neutral"].to_numpy(dtype=bool)
    kb = np.array([competition_k(t) for t in df["tournament"]], dtype=float)
    return teams, hi, ai, gh, ga, neutral, kb


@dataclass
class RatingRun:
    """Pre-match history (one row per match, same order as the input) and the final ratings."""
    history: pd.DataFrame
    final: pd.DataFrame
    state: dict = field(default_factory=dict)


def single_elo(df: pd.DataFrame, k_multiplier: float = K_MULTIPLIER, home: float = 100.0,
               start: float = 1500.0) -> RatingRun:
    teams, hi, ai, gh, ga, neutral, kb = _arrays(df)
    r = np.full(len(teams), start)
    n = len(df)
    rh, ra, dr_out = np.empty(n), np.empty(n), np.empty(n)
    for i in range(n):
        h, a = hi[i], ai[i]
        rh[i], ra[i] = r[h], r[a]
        dr = r[h] - r[a] + (0.0 if neutral[i] else home)
        dr_out[i] = dr
        we = 1.0 / (10.0 ** (-dr / 400.0) + 1.0)
        w = 1.0 if gh[i] > ga[i] else (0.5 if gh[i] == ga[i] else 0.0)
        delta = kb[i] * k_multiplier * goal_multiplier(gh[i] - ga[i]) * (w - we)
        r[h] += delta
        r[a] -= delta
    hist = pd.DataFrame({"elo_home": rh, "elo_away": ra, "elo_dr": dr_out}, index=df.index)
    final = pd.DataFrame({"team": teams, "elo": r})
    return RatingRun(hist, final)


AFRITECH = dict(mu0=math.log(1.3), h0=0.25, k=8.0, drift=0.002, cap=GOAL_CAP)
# multielo-football 2eloOD pure, paper fit (paper_scripts/params/params_rating_2eloOD_pure_M32_ALL.json)
MULTIELO_2ELOOD = dict(K_style=11.11309, M_style=1.162237, H_style=42.158187, divisor_style=777.419355, mu=1.35)
# multielo-football 2eloODCac, the library's production offence/defence system (code defaults)
MULTIELO_2ELOODCAC = dict(K_WC=35.32482358731949, K_major=29.54315483101898, K_qual=24.490441688637137,
                          K_minor=24.49018197416705, K_friendly=24.476061977371014, G2=1.2834051719908348,
                          a_margin=0.6440307182160346, b_margin=0.1773978032648036, H_init=100.0, K_H=4.0,
                          divisor=1703.1959598265023, mu=1.35, max_margin=3)
VARIANTS = ("afritech", "multielo_2elood", "multielo_2eloodcac")
DEFAULT_VARIANT = "afritech"


def split_elo(df: pd.DataFrame, variant: str = "afritech", params: dict | None = None) -> RatingRun:
    """Attack (A) and defence (D) ratings. Higher defence = fewer goals conceded.

    History columns: att_home, def_home, att_away, def_away, xg_home, xg_away (pre-match expected
    goals), mu and h (pre-match, natural-log units). Final: team, attack, defence, and the scale used
    to turn ratings into goals (state).
    """
    if variant == "afritech":
        return _split_afritech(df, {**AFRITECH, **(params or {})})
    if variant == "multielo_2elood":
        return _split_multielo(df, {**MULTIELO_2ELOOD, **(params or {})})
    if variant == "multielo_2eloodcac":
        return _split_multielo_cac(df, {**MULTIELO_2ELOODCAC, **(params or {})})
    raise ValueError(f"unknown variant {variant!r}; choose from {VARIANTS}")


def _split_afritech(df: pd.DataFrame, p: dict) -> RatingRun:
    teams, hi, ai, gh, ga, neutral, kb = _arrays(df)
    A = np.zeros(len(teams))
    D = np.zeros(len(teams))
    mu, hadv, k, drift, cap = p["mu0"], p["h0"], p["k"], p["drift"], p["cap"]
    n = len(df)
    cols = {c: np.empty(n) for c in ("att_home", "def_home", "att_away", "def_away", "xg_home", "xg_away", "mu", "h")}
    for i in range(n):
        h, a = hi[i], ai[i]
        cols["att_home"][i], cols["def_home"][i] = A[h], D[h]
        cols["att_away"][i], cols["def_away"][i] = A[a], D[a]
        cols["mu"][i], cols["h"][i] = mu, hadv
        lh = math.exp(mu + (0.0 if neutral[i] else hadv) + C * (A[h] - D[a]))
        la = math.exp(mu + C * (A[a] - D[h]))
        cols["xg_home"][i], cols["xg_away"][i] = lh, la
        w = kb[i] / 40.0
        rh = min(gh[i], cap) - lh
        ra = min(ga[i], cap) - la
        A[h] += k * w * rh
        D[a] -= k * w * rh
        A[a] += k * w * ra
        D[h] -= k * w * ra
        mu += drift * (rh + ra) / 2.0
        if not neutral[i]:
            hadv += drift * (rh - ra) / 2.0
    hist = pd.DataFrame(cols, index=df.index)
    final = pd.DataFrame({"team": teams, "attack": A, "defence": D})
    return RatingRun(hist, final, {"mu": mu, "h": hadv, "scale": C, "log_base": "e"})


def _split_multielo(df: pd.DataFrame, p: dict) -> RatingRun:
    teams, hi, ai, gh, ga, neutral, kb = _arrays(df)
    O = np.full(len(teams), 1500.0)
    D = np.full(len(teams), 1500.0)
    K, M, H, Ds, mu = p["K_style"], p["M_style"], p["H_style"], p["divisor_style"], p["mu"]
    comp = (df["tournament"] != "Friendly").to_numpy()
    n = len(df)
    cols = {c: np.empty(n) for c in ("att_home", "def_home", "att_away", "def_away", "xg_home", "xg_away")}
    for i in range(n):
        h, a = hi[i], ai[i]
        cols["att_home"][i], cols["def_home"][i] = O[h], D[h]
        cols["att_away"][i], cols["def_away"][i] = O[a], D[a]
        hv = 0.0 if neutral[i] else H
        eh = max(-3.0, min(3.0, (O[h] - D[a] + hv) / Ds))
        ea = max(-3.0, min(3.0, (O[a] - (D[h] + hv)) / Ds))
        lh = max(0.01, min(15.0, mu * 10.0 ** eh))
        la = max(0.01, min(15.0, mu * 10.0 ** ea))
        cols["xg_home"][i], cols["xg_away"][i] = lh, la
        kk = K * M if comp[i] else K
        O[h] += kk * (gh[i] - lh)
        D[a] += kk * (lh - gh[i])
        O[a] += kk * (ga[i] - la)
        D[h] += kk * (la - ga[i])
    hist = pd.DataFrame(cols, index=df.index)
    hist["mu"] = math.log(mu)
    hist["h"] = H * math.log(10) / Ds
    final = pd.DataFrame({"team": teams, "attack": O, "defence": D})
    return RatingRun(hist, final, {"mu": math.log(mu), "h": H * math.log(10) / Ds, "h_away": True,
                                   "scale": math.log(10) / Ds, "log_base": "10"})


def _multielo_ktier(tournament: str, p: dict) -> float:
    """Port of multielo ``_get_1elo_complete_ktier`` (substring rules kept exactly as the library has them)."""
    t = str(tournament).lower()
    if "world cup" in t:
        return p["K_qual"] if "qualif" in t else p["K_WC"]
    if any(c in t for c in ("euro", "copa américa", "copa america", "african cup", "afcon", "asian cup", "gold cup")):
        return p["K_qual"] if "qualif" in t else p["K_major"]
    if "qualif" in t:
        return p["K_qual"]
    if "friendly" in t:
        return p["K_friendly"]
    return p["K_minor"]


def _split_multielo_cac(df: pd.DataFrame, p: dict) -> RatingRun:
    """Port of multielo ``_compute_2elo_odc_adaptive`` (2eloODCac): competition tiers, capped goal-margin
    multiplier, and a home advantage that adapts once a year from last year's home-match updates."""
    teams, hi, ai, gh, ga, neutral, _ = _arrays(df)
    O = np.full(len(teams), 1500.0)
    D = np.full(len(teams), 1500.0)
    ds, mu, H, kh, cap = p["divisor"], p["mu"], p["H_init"], p["K_H"], p["max_margin"]
    kt = np.array([_multielo_ktier(t, p) for t in df["tournament"]])
    years = df["date"].dt.year.to_numpy()
    n = len(df)
    cols = {c: np.empty(n) for c in ("att_home", "def_home", "att_away", "def_away", "xg_home", "xg_away", "h")}
    cur, deltas = (int(years[0]) if n else 0), []
    for i in range(n):
        if years[i] != cur:
            if deltas:
                H = max(0.0, H + kh * float(np.mean(deltas)))
            deltas, cur = [], int(years[i])
        h, a = hi[i], ai[i]
        cols["att_home"][i], cols["def_home"][i] = O[h], D[h]
        cols["att_away"][i], cols["def_away"][i] = O[a], D[a]
        cols["h"][i] = H
        hv = 0.0 if neutral[i] else H
        m = min(abs(int(gh[i]) - int(ga[i])), cap)
        g = 1.0 if m <= 1 else (p["G2"] if m == 2 else p["a_margin"] + p["b_margin"] * m)
        eh = max(-3.0, min(3.0, (O[h] - D[a] + hv) / ds))
        ea = max(-3.0, min(3.0, (O[a] - (D[h] + hv)) / ds))
        lh = max(0.01, min(15.0, mu * 10.0 ** eh))
        la = max(0.01, min(15.0, mu * 10.0 ** ea))
        cols["xg_home"][i], cols["xg_away"][i] = lh, la
        k = kt[i] * g
        d_off = k * (gh[i] - lh)
        d_def = k * (la - ga[i])
        O[h] += d_off
        D[a] -= d_off
        O[a] -= d_def
        D[h] += d_def
        if not neutral[i]:
            deltas.append(0.5 * (d_off + d_def))
    hist = pd.DataFrame(cols, index=df.index)
    hist["mu"] = math.log(mu)
    hist["h"] = hist["h"] * math.log(10) / ds
    final = pd.DataFrame({"team": teams, "attack": O, "defence": D})
    return RatingRun(hist, final, {"mu": math.log(mu), "h": H * math.log(10) / ds, "h_away": True,
                                   "scale": math.log(10) / ds, "log_base": "10"})


def expected_goals(state: dict, att_home: float, def_home: float, att_away: float, def_away: float,
                   neutral: bool) -> tuple[float, float]:
    """Expected goals for a fixture from final ratings and the model's state (natural-log form)."""
    s, mu = state["scale"], state["mu"]
    hv = 0.0 if neutral else state["h"]
    lh = math.exp(mu + hv + s * (att_home - def_away))
    la = math.exp(mu - (hv if state.get("h_away") else 0.0) + s * (att_away - def_home))
    return lh, la
