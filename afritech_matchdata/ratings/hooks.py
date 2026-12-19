"""Opponent strength for MatchIQ pre-match, post-match and dossier work.

Three functions, all reading the tables under data/ratings/ (build them with
``python -m afritech_matchdata.ratings refresh``):

match_preview(home, away, date, neutral)
    expected goals both sides, win/draw/loss odds, the most likely scores, and a low-scoring flag
    when both defence ratings are in the world top 30.
match_vs_expectation(home, away, date, goals_home, goals_away)
    goals scored against what the ratings expected before kick-off.
opponent_adjusted(player_matches)
    for a player's international matches, the defence ratings scored against (forwards) or the
    attack ratings faced (defenders).

"Ratings on a date" are the ratings before kick-off that day: every match in the file played on an
earlier day counts, none on the day itself or later. Output keys are client-safe: "attack rating",
"defence rating", never the method name.
"""
from __future__ import annotations

import difflib
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import data, outputs
from .probability import OrderedLogit, most_likely_scores, score_grid

TOP_DEFENCES = 30


@dataclass
class Snapshot:
    """Every rated team's attack, defence and overall rating at one date, plus the model state."""
    date: pd.Timestamp
    table: pd.DataFrame          # index team: attack, defence, overall, active, rank_defence, rank_attack
    mu: float
    h: float
    scale: float
    h_away: bool


@lru_cache(maxsize=4)
def _load(folder: str):
    d = Path(folder)
    meta = json.loads((d / outputs.MODEL).read_text(encoding="utf-8"))
    latest = pd.read_parquet(d / f"{outputs.LATEST}.parquet").set_index("team")
    hist = pd.read_parquet(d / f"{outputs.HISTORY}.parquet")
    hist["date"] = pd.to_datetime(hist["date"])
    # one row per team appearance, with the rating that team carried out of the match: the pre-match
    # rating of its next appearance, or today's rating after its last one
    long = pd.concat([
        pd.DataFrame({"row": hist.index, "date": hist["date"], "team": hist["home_team"],
                      "attack": hist["attack_home"], "defence": hist["defence_home"], "overall": hist["overall_home"]}),
        pd.DataFrame({"row": hist.index, "date": hist["date"], "team": hist["away_team"],
                      "attack": hist["attack_away"], "defence": hist["defence_away"], "overall": hist["overall_away"]}),
    ]).sort_values(["row"], kind="stable")
    g = long.groupby("team", sort=False)
    for c in ("attack", "defence", "overall"):
        final = long["team"].map(latest["overall_rating" if c == "overall" else c])
        long[f"{c}_after"] = g[c].shift(-1).fillna(final)
    return meta, latest, hist, long.reset_index(drop=True)


def _folder() -> str:
    return str(data.ratings_dir())


def snapshot(date) -> Snapshot:
    """Ratings before kick-off on ``date`` (a string 'YYYY-MM-DD' or a Timestamp)."""
    return _snapshot(pd.Timestamp(date).normalize(), _folder())


@lru_cache(maxsize=256)
def _snapshot(date: pd.Timestamp, folder: str) -> Snapshot:
    meta, latest, hist, long = _load(folder)
    st = meta["state"]
    before = long[long["date"] < date]
    last = before.groupby("team").tail(1).set_index("team")
    t = pd.DataFrame({"attack": last["attack_after"], "defence": last["defence_after"],
                      "overall": last["overall_after"], "last_match": last["date"]})
    t["active"] = t["last_match"] > date - pd.DateOffset(years=outputs.WINDOW_YEARS)
    t["rank_defence"] = t["defence"].where(t["active"]).rank(ascending=False, method="min")
    t["rank_attack"] = t["attack"].where(t["active"]).rank(ascending=False, method="min")
    upcoming = hist[hist["date"] >= date]
    if len(upcoming):
        mu, h = float(upcoming["base_rate"].iloc[0]), float(upcoming["home_term"].iloc[0])
    else:
        mu, h = float(st["mu"]), float(st["h"])
    return Snapshot(date, t, mu, h, float(st["scale"]), bool(st.get("h_away", False)))


def _team(snap: Snapshot, name: str) -> pd.Series:
    if name not in snap.table.index:
        close = difflib.get_close_matches(name, list(snap.table.index), n=3)
        hint = f"; did you mean {', '.join(close)}?" if close else ""
        raise ValueError(f"no rating for {name!r} before {snap.date.date()}{hint}")
    return snap.table.loc[name]


def _xg(snap: Snapshot, home: pd.Series, away: pd.Series, neutral: bool) -> tuple[float, float]:
    hv = 0.0 if neutral else snap.h
    lh = math.exp(snap.mu + hv + snap.scale * (home["attack"] - away["defence"]))
    la = math.exp(snap.mu - (hv if snap.h_away else 0.0) + snap.scale * (away["attack"] - home["defence"]))
    return lh, la


def _odds(lh: float, la: float) -> dict:
    meta = _load(_folder())[0]
    m = meta["outcome_map"]
    p = OrderedLogit(m["t1"], m["t2"], m["b"]).predict([math.log(lh / la)])[0]
    return {"home_win": float(p[0]), "draw": float(p[1]), "away_win": float(p[2])}


def _int(x) -> int | None:
    return None if pd.isna(x) else int(x)


def match_preview(home: str, away: str, date, neutral: bool = False, scores: int = 3) -> dict:
    """Expected goals, win/draw/loss odds and most likely scores from ratings before kick-off.

    ``low_scoring`` is True when both sides' defence ratings rank in the world top 30 (teams active
    in the last four years) on that date.
    """
    snap = snapshot(date)
    h, a = _team(snap, home), _team(snap, away)
    lh, la = _xg(snap, h, a, neutral)
    grid = score_grid(lh, la)
    rh, ra = _int(h["rank_defence"]), _int(a["rank_defence"])
    return {
        "home": home, "away": away, "date": snap.date.strftime("%Y-%m-%d"), "neutral": bool(neutral),
        "expected_goals": {"home": lh, "away": la},
        "odds": _odds(lh, la),
        "most_likely_scores": [{"score": f"{i}-{j}", "probability": p} for i, j, p in most_likely_scores(grid, scores)],
        "low_scoring": rh is not None and ra is not None and rh <= TOP_DEFENCES and ra <= TOP_DEFENCES,
        "defence_rank_world": {"home": rh, "away": ra},
        "attack_rank_world": {"home": _int(h["rank_attack"]), "away": _int(a["rank_attack"])},
    }


def _find_match(home: str, away: str, date: pd.Timestamp) -> pd.Series | None:
    hist = _load(_folder())[2]
    m = hist[(hist["date"] == date) & (hist["home_team"] == home) & (hist["away_team"] == away)]
    return None if m.empty else m.iloc[0]


def match_vs_expectation(home: str, away: str, date, goals_home: int, goals_away: int,
                         neutral: bool | None = None) -> dict:
    """Goals against what the ratings expected before kick-off.

    When the match is in the results file its own pre-match expected goals and venue are used;
    otherwise the preview for that date (``neutral`` defaults to False).
    """
    day = pd.Timestamp(date).normalize()
    row = _find_match(home, away, day)
    if row is not None:
        lh, la, neutral = float(row["xg_home"]), float(row["xg_away"]), bool(row["neutral"])
    else:
        prev = match_preview(home, away, day, bool(neutral))
        lh, la, neutral = prev["expected_goals"]["home"], prev["expected_goals"]["away"], bool(neutral)
    grid = score_grid(lh, la, max_goals=max(10, goals_home, goals_away))
    odds = _odds(lh, la)
    result = "home_win" if goals_home > goals_away else ("draw" if goals_home == goals_away else "away_win")
    return {
        "home": home, "away": away, "date": day.strftime("%Y-%m-%d"), "neutral": neutral,
        "in_results_file": row is not None,
        "expected_goals": {"home": lh, "away": la},
        "goals": {"home": int(goals_home), "away": int(goals_away)},
        "goals_minus_expected": {"home": goals_home - lh, "away": goals_away - la},
        "probability_of_score": float(grid[goals_home, goals_away]),
        "probability_of_result": odds[result],
    }


def opponent_adjusted(player_matches: list[dict]) -> dict:
    """Opponent strength behind a player's international record.

    Each item: {"date", "team", "opponent", "goals"} and optionally "role" ("forward", the default,
    or "defender"). Returns {"matches": DataFrame, "summary": dict}. Per match: the opponent's
    defence and attack ratings before kick-off, their world ranks among active sides, and the goals
    an average active side would score against that defence (and concede to that attack) on neutral
    ground. The summary weights opponent defence by goals scored (forwards) and averages the
    attack ratings faced (defenders).
    """
    rows = []
    for m in player_matches:
        snap = snapshot(m["date"])
        opp = _team(snap, m["opponent"])
        active = snap.table[snap.table["active"]]
        avg_att, avg_def = active["attack"].mean(), active["defence"].mean()
        rows.append({
            "date": snap.date, "team": m["team"], "opponent": m["opponent"], "goals": int(m.get("goals", 0)),
            "role": m.get("role", "forward"),
            "opponent_defence": float(opp["defence"]), "opponent_defence_rank": _int(opp["rank_defence"]),
            "opponent_attack": float(opp["attack"]), "opponent_attack_rank": _int(opp["rank_attack"]),
            "goals_average_side_scores": math.exp(snap.mu + snap.scale * (avg_att - opp["defence"])),
            "goals_average_side_concedes": math.exp(snap.mu + snap.scale * (opp["attack"] - avg_def)),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return {"matches": df, "summary": {"matches": 0, "goals": 0}}
    goals = int(df["goals"].sum())
    ranked = df[df["opponent_defence_rank"].notna()]
    weighted = (float(np.average(ranked["opponent_defence_rank"], weights=ranked["goals"]))
                if ranked["goals"].sum() else None)
    summary = {
        "matches": int(len(df)), "goals": goals,
        "mean_opponent_defence_rank": float(ranked["opponent_defence_rank"].mean()) if len(ranked) else None,
        "goal_weighted_opponent_defence_rank": weighted,
        "goals_against_top30_defences": int(ranked.loc[ranked["opponent_defence_rank"] <= TOP_DEFENCES, "goals"].sum()),
        "mean_opponent_attack_rank": float(df["opponent_attack_rank"].dropna().mean()) if df["opponent_attack_rank"].notna().any() else None,
        "mean_goals_average_side_scores": float(df["goals_average_side_scores"].mean()),
        "mean_goals_average_side_concedes": float(df["goals_average_side_concedes"].mean()),
    }
    return {"matches": df, "summary": summary}
