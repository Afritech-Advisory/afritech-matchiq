"""players_bypassed checked on 10 StatsBomb 360 actions against the definition, computed independently
on the raw StatsBomb grid (Data: StatsBomb Open Data, match 3794686)."""
import json
import os

from conftest import DATA

from afritech_matchdata import statsbomb360 as sb
from afritech_matchdata.geometry import players_bypassed


def independent(ev, fr):
    sx = ev["location"][0]
    ex = ev["pass"]["end_location"][0]
    if ex <= sx:
        return 0
    opp = [p["location"][0] for p in fr["freeze_frame"] if not p["teammate"]]
    return sum(1 for x in opp if x > sx and not x > ex)


def test_ten_actions_match_definition():
    d = json.load(open(os.path.join(DATA, "statsbomb_360_sample.json")))
    teams = tuple(t["team_name"] for t in d["lineups"])
    rows = []
    for ev, fr in zip(d["events"], d["frames"]):
        kf = sb.keyframe_for(ev, fr, 3794686, teams)
        got = players_bypassed(kf, end_ball=sb.end_location(ev))
        rows.append((ev["minute"], ev["second"], got, independent(ev, fr)))
    assert len(rows) == 10
    for r in rows:
        assert r[2] == r[3], r
    assert any(r[2] == 0 for r in rows)          # the backward pass
    assert any(r[2] >= 3 for r in rows)
    assert any(ev["period"] in (3, 4) for ev in d["events"])     # extra time is in the sample
