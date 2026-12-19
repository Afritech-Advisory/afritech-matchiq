"""Build the rating tables under data/ratings/.

national_ratings_latest.parquet / .csv   one row per team, ratings after the last match in the file
national_ratings_history.parquet         one row per match, pre-match ratings, expected goals, odds
national_ratings_model.json              what the hooks need: model state, outcome maps, as-of date,
                                         source commit

Column names are client-safe ("overall_rating", "attack", "defence"); the method names stay in code.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import data, evaluate as E, models
from .teams import CAF

SETTLED_MIN = 25
WINDOW_YEARS = 4
LATEST = "national_ratings_latest"
HISTORY = "national_ratings_history"
MODEL = "national_ratings_model.json"


def _rank(s: pd.Series, mask: pd.Series) -> pd.Series:
    r = s.where(mask).rank(ascending=False, method="min")
    return r.astype("Int64")


def latest_table(df: pd.DataFrame, single: E.Fitted, split: E.Fitted) -> pd.DataFrame:
    as_of = df["date"].max()
    recent = df[df["date"] > as_of - pd.DateOffset(years=WINDOW_YEARS)]
    n4 = pd.concat([recent["home_team"], recent["away_team"]]).value_counts()
    last = pd.concat([df[["date", "home_team"]].rename(columns={"home_team": "team"}),
                      df[["date", "away_team"]].rename(columns={"away_team": "team"})]).groupby("team")["date"].max()
    t = split.run.final.merge(single.run.final.rename(columns={"elo": "overall_rating"}), on="team")
    t["matches_4y"] = t["team"].map(n4).fillna(0).astype(int)
    t["last_match"] = t["team"].map(last)
    active = t["matches_4y"] > 0
    st = split.run.state
    d_bar = t.loc[active, "defence"].mean()
    a_bar = t.loc[active, "attack"].mean()
    t["goals_for"] = np.exp(st["mu"] + st["scale"] * (t["attack"] - d_bar))
    t["goals_against"] = np.exp(st["mu"] + st["scale"] * (a_bar - t["defence"]))
    t["african"] = t["team"].isin(CAF)
    t["settled"] = t["matches_4y"] >= SETTLED_MIN
    for col, name in (("overall_rating", "overall"), ("attack", "attack"), ("defence", "defence")):
        t[f"rank_world_{name}"] = _rank(t[col], active)
        t[f"rank_africa_{name}"] = _rank(t[col], active & t["african"])
    t["model"] = split.name
    t["as_of"] = as_of
    cols = ["team", "overall_rating", "attack", "defence", "goals_for", "goals_against", "matches_4y", "african",
            "settled", "rank_world_overall", "rank_world_attack", "rank_world_defence", "rank_africa_overall",
            "rank_africa_attack", "rank_africa_defence", "last_match", "model", "as_of"]
    return t[cols].sort_values(["rank_world_overall", "team"], na_position="last").reset_index(drop=True)


def history_table(df: pd.DataFrame, single: E.Fitted, split: E.Fitted) -> pd.DataFrame:
    h = split.run.history
    return pd.DataFrame({
        "date": df["date"], "home_team": df["home_team"], "away_team": df["away_team"],
        "tournament": df["tournament"], "neutral": df["neutral"],
        "home_score": df["home_score"], "away_score": df["away_score"],
        "overall_home": single.run.history["elo_home"], "overall_away": single.run.history["elo_away"],
        "attack_home": h["att_home"], "defence_home": h["def_home"],
        "attack_away": h["att_away"], "defence_away": h["def_away"],
        "xg_home": split.xg_home, "xg_away": split.xg_away,
        "base_rate": h["mu"], "home_term": h["h"],
        "p_home": split.probs[:, 0], "p_draw": split.probs[:, 1], "p_away": split.probs[:, 2],
        "p_home_overall": single.probs[:, 0], "p_draw_overall": single.probs[:, 1],
        "p_away_overall": single.probs[:, 2],
        "model": split.name,
    })


def model_meta(df: pd.DataFrame, single: E.Fitted, split: E.Fitted) -> dict:
    lock = data.read_lock()
    st = dict(split.run.state)
    return {
        "variant": split.name,
        "as_of": df["date"].max().strftime("%Y-%m-%d"),
        "matches": int(len(df)),
        "source_commit": lock["commit"],
        "state": {k: (float(v) if isinstance(v, (int, float, np.floating)) and not isinstance(v, bool) else v)
                  for k, v in st.items()},
        "outcome_map": {"t1": split.logit.t1, "t2": split.logit.t2, "b": split.logit.b,
                        "input": "log(xg_home / xg_away)", "fitted_on": list(E.FIT_YEARS)},
        "outcome_map_overall": {"t1": single.logit.t1, "t2": single.logit.t2, "b": single.logit.b,
                                "input": "rating gap / 400, home term included", "fitted_on": list(E.FIT_YEARS)},
        "goals_map_overall": {"a": single.goals.a, "b": single.goals.b} if single.goals else None,
        "settled_min_matches_4y": SETTLED_MIN,
    }


def build(df: pd.DataFrame | None = None, variant: str = models.DEFAULT_VARIANT,
          out_dir: Path | None = None) -> dict[str, Path]:
    if df is None:
        df, _ = data.load_results()
    out_dir = out_dir or data.ratings_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    single = E.fit_single(df)
    split = E.fit_split(df, variant)
    latest = latest_table(df, single, split)
    hist = history_table(df, single, split)
    paths = {
        "latest_parquet": out_dir / f"{LATEST}.parquet",
        "latest_csv": out_dir / f"{LATEST}.csv",
        "history_parquet": out_dir / f"{HISTORY}.parquet",
        "model": out_dir / MODEL,
    }
    latest.to_parquet(paths["latest_parquet"], index=False)
    latest.to_csv(paths["latest_csv"], index=False, float_format="%.4f", date_format="%Y-%m-%d")
    hist.to_parquet(paths["history_parquet"], index=False)
    meta = model_meta(df, single, split)
    paths["model"].write_text(json.dumps(meta, indent=2, default=_json_default) + "\n", encoding="utf-8")
    return paths


def _json_default(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, float) and math.isnan(o):
        return None
    raise TypeError(type(o))
