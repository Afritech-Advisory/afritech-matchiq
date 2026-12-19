"""Check our attack-and-defence rule against the author's own library, multielo-football (MIT).

Runs ``multielo.compute_ratings`` on the same pinned results file for three offence/defence systems:

* ``2eloOD``    pure model with the paper's fitted parameters (params_rating_2eloOD_pure_M32_ALL.json);
* ``2eloODCh``  competition tiers, goal-margin multiplier, linear home decay (library defaults);
* ``2eloODCac`` the library's production offence/defence part of ``3eloCh`` (library defaults).

For each it reports (a) Spearman rank correlation of today's attack and defence ratings with ours,
over teams that played in the last four years, and (b) held-out log loss and ranked probability
score from 2014, through the same outcome map protocol as ``evaluate`` (fitted on 2000-2013). It
also confirms that the in-package ports ``models.split_elo(variant="multielo_2elood")`` and
``"multielo_2eloodcac"`` give the library's ratings, so the library is needed for this check only.

The library is optional: install it with ``pip install --no-deps -r requirements-ratings-check.txt``.
Its paper parameters were tuned by cross-validation over 1950 onwards, which includes the 2014+
test years, so its held-out numbers are not a clean out-of-sample test; ours are.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from . import evaluate as E
from . import models
from .probability import OrderedLogit, outcome_codes

PROBE = "__probe__"
LIBRARY_COMMIT = "c6c7b7e913de27a2c24d726c60f0d461829e358c"


def _library_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df[["date", "home_team", "away_team", "home_score", "away_score", "tournament"]].copy()
    out["neutral"] = df["neutral"].astype(int)
    return out


def _with_probes(lib_df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """One extra row per team after the last match: its pre-match ratings there are the final ratings."""
    teams = sorted(set(lib_df["home_team"]) | set(lib_df["away_team"]))
    day = lib_df["date"].max() + pd.Timedelta(days=1)
    probes = pd.DataFrame({"date": day, "home_team": teams, "away_team": PROBE, "home_score": 0,
                           "away_score": 0, "tournament": "Friendly", "neutral": 1})
    return pd.concat([lib_df, probes], ignore_index=True), teams


def _xg(res: pd.DataFrame, system: str, years: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Expected goals each library system used inside its own update, per match."""
    if system == "2eloOD":
        p = models.MULTIELO_2ELOOD
        ds, mu, H = p["divisor_style"], p["mu"], np.full(len(res), p["H_style"])
    elif system == "2eloODCh":
        ds, mu = 1935.0339, 1.35
        frac = np.clip((years - 1950.0) / 76.0, 0.0, 1.0)
        H = np.maximum(0.0, 74.1727 + (35.0 - 74.1727) * frac)
    else:  # 2eloODCac
        ds, mu, H = 1703.1959598265023, 1.35, res["H_y_od"].to_numpy()
    hv = np.where(res["neutral"].to_numpy() == 0, H, 0.0)
    eh = np.clip((res["off_home"].to_numpy() - res["def_away"].to_numpy() + hv) / ds, -3, 3)
    ea = np.clip((res["off_away"].to_numpy() - (res["def_home"].to_numpy() + hv)) / ds, -3, 3)
    return np.clip(mu * 10 ** eh, 0.01, 15), np.clip(mu * 10 ** ea, 0.01, 15)


def run(df: pd.DataFrame, ours: E.Fitted | None = None) -> dict:
    import multielo  # optional, check only

    ours = ours or E.fit_split(df, "afritech")
    ours_pm = E.per_match(ours, df)
    test = E.groups(df)["All internationals"]
    african = E.groups(df)["Any African team"]
    last = df["date"].max()
    recent = df[df["date"] > last - pd.DateOffset(years=4)]
    active = sorted(set(recent["home_team"]) | set(recent["away_team"]))
    our_final = ours.run.final.set_index("team").loc[active]

    lib_df, teams = _with_probes(_library_frame(df))
    n = len(df)
    y = outcome_codes(df["home_score"], df["away_score"])
    w = E._fit_window(df)
    years = df["date"].dt.year.to_numpy().astype(float)
    out = {"library_version": getattr(multielo, "__version__", "?"), "commit": LIBRARY_COMMIT, "systems": {}}

    ports = {"2eloOD": models.split_elo(df, "multielo_2elood").history,
             "2eloODCac": models.split_elo(df, "multielo_2eloodcac").history}
    for system in ("2eloOD", "2eloODCh", "2eloODCac"):
        params = dict(models.MULTIELO_2ELOOD) if system == "2eloOD" else None
        res = multielo.compute_ratings(lib_df.copy(), system=system, params=params)
        final = res.iloc[n:].set_index("home_team")[["off_home", "def_home"]].loc[active]
        res = res.iloc[:n].reset_index(drop=True)
        lh, la = _xg(res, system, years)
        x = np.log(lh / la)
        logit = OrderedLogit.fit(x[w], y[w])
        f = E.Fitted(system, models.RatingRun(pd.DataFrame(), pd.DataFrame()), logit, x, logit.predict(x), lh, la)
        pm = E.per_match(f, df)
        entry = {
            "spearman_attack": float(spearmanr(our_final["attack"], final["off_home"]).statistic),
            "spearman_defence": float(spearmanr(our_final["defence"], final["def_home"]).statistic),
            "logloss": float(pm["logloss"][test].mean()), "rps": float(pm["rps"][test].mean()),
            "logloss_africa": float(pm["logloss"][african].mean()), "rps_africa": float(pm["rps"][african].mean()),
            "gap_vs_ours": E.bootstrap_gap(ours_pm["logloss"].to_numpy()[test], pm["logloss"].to_numpy()[test]),
            "teams_compared": len(active),
        }
        if system in ports:
            port = ports[system]
            entry["port_max_abs_diff"] = float(max(
                np.abs(port[a].to_numpy() - res[b].to_numpy()).max()
                for a, b in (("att_home", "off_home"), ("def_home", "def_home"),
                             ("att_away", "off_away"), ("def_away", "def_away"))))
        out["systems"][system] = entry
    out["ours"] = {"logloss": float(ours_pm["logloss"][test].mean()), "rps": float(ours_pm["rps"][test].mean()),
                   "logloss_africa": float(ours_pm["logloss"][african].mean()),
                   "rps_africa": float(ours_pm["rps"][african].mean())}
    out["elite_normalisation"] = ("not in the library API: the 0-10 index anchored on ranks 3-8 of active teams "
                                  "lives in website/scripts/update_website.py, so it is not applied here")
    return out


def format_report(r: dict) -> str:
    o = r["ours"]
    lines = [f"multielo-football {r['library_version']} at commit {r['commit'][:8]}",
             "| Model | Rank corr. attack | Rank corr. defence | Log loss 2014+ | RPS 2014+ | Log loss, any African team "
             "| RPS, any African team | Log-loss gap ours - library (95% interval) |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |",
             f"| Ours (brief rule) | 1 | 1 | {o['logloss']:.4f} | {o['rps']:.4f} | {o['logloss_africa']:.4f} "
             f"| {o['rps_africa']:.4f} | |"]
    for name, e in r["systems"].items():
        g = e["gap_vs_ours"]
        lines.append(f"| {name} | {e['spearman_attack']:.3f} | {e['spearman_defence']:.3f} | {e['logloss']:.4f} "
                     f"| {e['rps']:.4f} | {e['logloss_africa']:.4f} | {e['rps_africa']:.4f} "
                     f"| {g[0]:+.4f} ({g[1]:+.4f} to {g[2]:+.4f}) |")
    for name, variant in (("2eloOD", "multielo_2elood"), ("2eloODCac", "multielo_2eloodcac")):
        port = r["systems"][name]["port_max_abs_diff"]
        lines.append(f"Port check: largest difference between multielo {name} and models.split_elo('{variant}') "
                     f"= {port:.2e} rating points over every match.")
    lines.append(f"Teams in the rank correlation: {r['systems']['2eloOD']['teams_compared']} (played in the last 4 years).")
    lines.append(f"Elite-era normalisation: {r['elite_normalisation']}.")
    return "\n".join(lines)

