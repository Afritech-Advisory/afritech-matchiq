"""StatsBomb Open Data 360 freeze frames as KeyFrames (source = "360", confidence = "measured").

Read from the raw JSON files of github.com/statsbomb/open-data (events/<id>.json,
three-sixty/<id>.json, lineups/<id>.json). Anything published from this data names StatsBomb as
the source and carries the StatsBomb logo from their media pack (their terms).

StatsBomb events are recorded with the acting team attacking left to right on a 120 x 80 grid,
so every KeyFrame here has attacking_direction "right" and team_in_possession = the acting team.
360 frames carry no shirt numbers: only the actor is named (from the event).
"""
from __future__ import annotations

import json
import os
import urllib.request

from .keyframe import Ball, KeyFrame, Player
from .pitch import standardize

RAW = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
CREDIT = "Data: StatsBomb Open Data"


def fetch(match_id: int, cache_dir: str) -> dict:
    """Download (once) and return {'events', 'frames', 'lineups'} for a match."""
    out = {}
    for key, sub in (("events", "events"), ("frames", "three-sixty"), ("lineups", "lineups")):
        path = os.path.join(cache_dir, sub, f"{match_id}.json")
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            urllib.request.urlretrieve(f"{RAW}/{sub}/{match_id}.json", path)
        with open(path, encoding="utf-8") as f:
            out[key] = json.load(f)
    return out


def _xy(loc):
    x, y = standardize(loc[0], loc[1], "statsbomb", "afritech")
    return float(x[0]), float(y[0])


def clock(ev) -> str:
    return f"{ev['minute']}:{ev['second']:02d}"


def keyframe_for(ev: dict, frame: dict, match_id, home_away: tuple[str, str] | None = None) -> KeyFrame:
    team = ev["team"]["name"]
    other = None
    if home_away:
        other = home_away[1] if home_away[0] == team else home_away[0]
    other = other or "Opponent"
    players = []
    for p in frame["freeze_frame"]:
        x, y = _xy(p["location"])
        players.append(Player(team=team if p["teammate"] else other, x=x, y=y,
                              role="GK" if p.get("keeper") else "outfield",
                              actor=bool(p.get("actor")),
                              name=ev.get("player", {}).get("name") if p.get("actor") else None))
    bx, by = _xy(ev["location"])
    return KeyFrame(match_id=str(match_id), period=int(ev["period"]), source="360", players=players,
                    ball=Ball(bx, by), game_clock=clock(ev), attacking_direction="right",
                    confidence="measured", team_in_possession=team, event_id=ev["id"],
                    extra={"event_type": ev["type"]["name"], "player": ev.get("player", {}).get("name"),
                           "visible_area": frame.get("visible_area"), "credit": CREDIT}).validate()


def end_location(ev: dict):
    for k in ("pass", "carry", "shot"):
        if k in ev and "end_location" in ev[k]:
            return _xy(ev[k]["end_location"][:2])
    return None


def load_keyframes(data: dict, match_id) -> list[tuple[dict, KeyFrame]]:
    """(event, KeyFrame) for every event that has a 360 freeze frame."""
    ev_by_id = {e["id"]: e for e in data["events"]}
    teams = tuple(t["team_name"] for t in data["lineups"])
    out = []
    for fr in data["frames"]:
        ev = ev_by_id.get(fr["event_uuid"])
        if ev is None or "location" not in ev:
            continue
        out.append((ev, keyframe_for(ev, fr, match_id, teams)))
    return out


LOST_PASS = {"Incomplete", "Out", "Pass Offside"}
ON_BALL = {"Pass", "Carry", "Dribble", "Shot", "Miscontrol", "Dispossessed", "Ball Receipt*", "Clearance", "Error"}


def _is_loss(ev: dict) -> bool:
    t = ev["type"]["name"]
    if t == "Pass":
        return ev["pass"].get("outcome", {}).get("name") in LOST_PASS
    if t == "Dribble":
        return ev.get("dribble", {}).get("outcome", {}).get("name") == "Incomplete"
    return t in ("Miscontrol", "Dispossessed")


def balls_lost(events: list[dict]) -> set[str]:
    """Ids of the actions that lost the ball: the last thing a team did on the ball in a possession, when it
    was a pass that did not arrive, a bad touch, a dribble that failed or a tackle suffered, and the other
    side had the next possession of the same period. One per possession at most. Shots, clearances and moves
    stopped by the whistle at half-time or full-time are not balls lost."""
    order, by = [], {}
    for e in events:
        k = (e["period"], e["possession"])
        if k not in by:
            by[k] = []
            order.append(k)
        by[k].append(e)
    out = set()
    for k, nxt in zip(order, order[1:]):
        team = by[k][0]["possession_team"]["name"]
        if nxt[0] != k[0] or by[nxt][0]["possession_team"]["name"] == team:
            continue
        # a receipt that never happened is the other end of the failed pass, not a touch
        mine = [e for e in by[k] if e["team"]["name"] == team and e["type"]["name"] in ON_BALL
                and not (e["type"]["name"] == "Ball Receipt*" and "outcome" in e.get("ball_receipt", {}))]
        if mine and _is_loss(mine[-1]):
            out.add(mine[-1]["id"])
    return out


def minutes_played(events: list[dict]) -> float:
    """Length of the match in minutes, stoppage time included, penalties left out."""
    end = {}
    for e in events:
        if e["period"] < 5:
            h, m, s = e["timestamp"].split(":")
            end[e["period"]] = max(end.get(e["period"], 0), int(h) * 3600 + int(m) * 60 + float(s))
    return round(sum(end.values()) / 60, 1)
