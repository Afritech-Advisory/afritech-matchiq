"""Proof match for "Ask your match": StatsBomb free 360 data, every saved question, and the Opponents
bypassed check on every pass and carry that has a freeze frame.

    python examples/ask_360.py --out docs/worked-example/ask-360 [--match 3794686] [--cache ~/.cache/statsbomb]

Data: StatsBomb Open Data (github.com/statsbomb/open-data), credited as StatsBomb asks. Match 3794686 is
Croatia 3-5 Spain, Euro 2020 round of 16, which has extra time. Downloads three public JSON files once.

What each moment carries (all from the StatsBomb event and its 360 freeze frame; nothing is estimated
from video here, so the source is "360"):
  action           pass, carry, reception, shot, goal, ball won (ball recovery, interception, tackle won)
  phase            where the action started: build-up (first third), progression (middle), final third
  zone             where it ended: box, final third, middle third, defensive third
  control_state    under pressure (StatsBomb's under_pressure flag), contested (duels, 50-50s), else in control
  directness       per possession that gained at least 10 m towards goal: direct when it gained ground at
                   3.0 m/s or faster from its first action to its furthest point, else patient; Afritech's
                   rule, stated here so anyone can check it
  opponents_bypassed / defenders_bypassed / lines_broken   from the freeze frame (geometry), passes and
                   carries with an end location only
  cutback          taken (StatsBomb cut_back flag) or available (geometry.cutback_available on the frame)
  ball_lost, half  the other side had the next possession (statsbomb360.balls_lost); half the action started in
  arrived          the pass reached a team-mate (StatsBomb gives a pass no outcome when it did)
  goal_start       the first action of each possession that ended in a goal
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata import ask  # noqa: E402
from afritech_matchdata import statsbomb360 as sb  # noqa: E402
from afritech_matchdata.dashboard import moments_table  # noqa: E402
from afritech_matchdata.geometry import cutback_available, lines_broken, players_bypassed  # noqa: E402

M_PER_UNIT = 105 / 120
DIRECT_MIN_GAIN_M = 10.0
DIRECT_SPEED_M_S = 3.0  # Gatekeeper 1A, 29 Dec 2026: new matches only; published examples were built at 1.5


def _secs(ev):
    m, s = ev["timestamp"].split(":")[1:]
    return int(m) * 60 + float(s)


def action_of(ev):
    t = ev["type"]["name"]
    if t == "Pass":
        return "pass"
    if t == "Carry":
        return "carry"
    if t == "Ball Receipt*":
        return "reception" if "outcome" not in ev.get("ball_receipt", {}) else None
    if t == "Shot":
        return "goal" if ev["shot"]["outcome"]["name"] == "Goal" else "shot"
    if t == "Ball Recovery" and not ev.get("ball_recovery", {}).get("recovery_failure"):
        return "ball won"
    if t == "Interception" and ev.get("interception", {}).get("outcome", {}).get("name") in ("Won", "Success", "Success In Play", "Success Out"):
        return "ball won"
    if t == "Duel" and ev.get("duel", {}).get("type", {}).get("name") == "Tackle" and \
            ev["duel"].get("outcome", {}).get("name") in ("Won", "Success", "Success In Play", "Success Out"):
        return "ball won"
    return None


def zone_of(x, y):
    if x >= 102 and 18 <= y <= 62:
        return "box"
    return "final third" if x >= 80 else "middle third" if x >= 40 else "defensive third"


def directness(events, speeds=None):
    """{possession: 'direct' | 'patient'} for possessions that gained at least 10 m. speeds, if a list,
    gets each such possession's speed (m/s), for checking the threshold."""
    out, by = {}, {}
    for e in events:
        by.setdefault((e["period"], e["possession"]), []).append(e)
    for key, evs in by.items():
        team = evs[0]["possession_team"]["name"]
        own = [e for e in evs if e["team"]["name"] == team and "location" in e]
        if len(own) < 2:
            continue
        x0, t0 = own[0]["location"][0], _secs(own[0])
        best = max(own, key=lambda e: max(e["location"][0], *(e.get(k, {}).get("end_location", [0])[0]
                                                               for k in ("pass", "carry"))))
        xb = max(best["location"][0], *(best.get(k, {}).get("end_location", [0])[0] for k in ("pass", "carry")))
        gain = (xb - x0) * M_PER_UNIT
        if gain < DIRECT_MIN_GAIN_M:
            continue
        dt = max(0.5, _secs(best) + best.get("duration", 0) - t0)
        if speeds is not None:
            speeds.append(gain / dt)
        out[key] = "direct" if gain / dt >= DIRECT_SPEED_M_S else "patient"
    return out


def independent(ev, fr, deepest=None):
    """The published definition on the raw StatsBomb grid, written separately from geometry."""
    sx = ev["location"][0]
    ex = (ev.get("pass") or ev.get("carry"))["end_location"][0]
    if ex <= sx:
        return 0
    opp = [p for p in fr["freeze_frame"] if not p["teammate"]]
    if deepest:
        opp = sorted([p for p in opp if not p.get("keeper")], key=lambda p: -p["location"][0])[:deepest]
    return sum(1 for p in opp if sx < p["location"][0] <= ex)


def build(data, match_id, touches=False):
    """touches: also add the bad touches, failed dribbles and tackles suffered that lost the ball, as action
    "touch". Off by default, so the published proof matches keep the moments they were counted on; ball_lost is
    then left empty, because without the touches a count of balls lost would come out too low."""
    events = data["events"]
    frames = {f["event_uuid"]: f for f in data["frames"]}
    teams = tuple(t["team_name"] for t in data["lineups"])
    jersey = {p["player_id"]: p["jersey_number"] for t in data["lineups"] for p in t["lineup"]}
    shown = {p["player_id"]: p.get("player_nickname") or p["player_name"] for t in data["lineups"] for p in t["lineup"]}
    direct = directness(events)
    goals = {(e["period"], e["possession"]) for e in events if e["type"]["name"] == "Shot"
             and e["shot"]["outcome"]["name"] == "Goal" and e["period"] < 5}
    started = set()
    lost = sb.balls_lost(events)
    moments, checks = [], []
    for ev in events:
        act = action_of(ev)
        if touches and act is None and ev["id"] in lost:
            act = "touch"
        key = (ev["period"], ev["possession"])
        first_of_goal = (key in goals and key not in started and ev["team"]["name"] == ev["possession_team"]["name"]
                         and act is not None)
        if first_of_goal:
            started.add(key)
        if act is None or "location" not in ev or ev["period"] == 5:
            continue
        x, y = ev["location"][:2]
        end = (ev.get("pass") or ev.get("carry") or ev.get("shot") or {}).get("end_location")
        zx, zy = (end[0], end[1]) if end else (x, y)
        t = ev["type"]["name"]
        cs = "under pressure" if ev.get("under_pressure") else "contested" if t in ("Duel", "50/50") else "in control"
        m = dict(id=ev["id"], match_id=str(match_id), period=ev["period"], game_clock=sb.clock(ev), minute=ev["minute"],
                 action=act, team=ev["team"]["name"], player=shown.get(ev.get("player", {}).get("id")),
                 jersey=jersey.get(ev.get("player", {}).get("id")),
                 phase="build-up" if x < 40 else "progression" if x < 80 else "final third", zone=zone_of(zx, zy),
                 control_state=cs, directness=direct.get(key) if ev["team"]["name"] == ev["possession_team"]["name"] else None,
                 goal_start=first_of_goal, source="360", still=None, clip=None, source_label=sb.CREDIT,
                 opponents_bypassed=None, defenders_bypassed=None, back_four_bypassed=None,
                 back_three_bypassed=None, lines_broken=None, midfield_line_broken=None,
                 cutback="taken" if ev.get("pass", {}).get("cut_back") else None, checked_before_receiving=None,
                 ball_lost=ev["id"] in lost if touches else None, half="own half" if x < 60 else "opposition half",
                 arrived="outcome" not in ev["pass"] if act == "pass" else None)
        fr = frames.get(ev["id"])
        if fr is not None and act in ("pass", "carry") and end:
            kf = sb.keyframe_for(ev, fr, match_id, teams)
            eb = sb.end_location(ev)
            nb = players_bypassed(kf, end_ball=eb)
            nd = players_bypassed(kf, end_ball=eb, deepest=5)
            n4 = players_bypassed(kf, end_ball=eb, deepest=4)
            n3 = players_bypassed(kf, end_ball=eb, deepest=3)
            lb = lines_broken(kf, eb)
            m.update(opponents_bypassed=nb, defenders_bypassed=nd, back_four_bypassed=n4, back_three_bypassed=n3,
                     lines_broken=None if lb is None else len(lb), midfield_line_broken=None if lb is None else "midfield" in lb)
            if m["cutback"] is None and x >= 80:
                m["cutback"] = {True: "available", False: "none"}.get(cutback_available(kf))
            checks.append(dict(id=ev["id"], action=act, ours=nb, definition=independent(ev, fr),
                               ours_back5=nd, definition_back5=independent(ev, fr, deepest=5),
                               ours_back4=n4, definition_back4=independent(ev, fr, deepest=4),
                               ours_back3=n3, definition_back3=independent(ev, fr, deepest=3)))
        what = {"pass": "pass", "carry": "carry", "reception": "reception", "shot": "shot", "goal": "goal",
                "ball won": "ball won", "touch": "lost the ball"}[act]
        m["title"] = f"{ev['minute']}' {m['player'] or m['team']}: {what}"
        m["read"] = (f"{what.capitalize()} that took out {m['opponents_bypassed']} opponent"
                     f"{'s' if m['opponents_bypassed'] != 1 else ''}" if m["opponents_bypassed"] is not None
                     else f"{what.capitalize()} by {m['team']}")
        moments.append(m)
    return moments, checks


def main(a):
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)
    data = sb.fetch(a.match, os.path.expanduser(a.cache))
    moments, checks = build(data, a.match)
    teams = [t["team_name"] for t in data["lineups"]]
    agree = sum(c["ours"] == c["definition"] for c in checks)
    agree5 = sum(c["ours_back5"] == c["definition_back5"] for c in checks)
    agree4 = sum(c["ours_back4"] == c["definition_back4"] for c in checks)
    agree3 = sum(c["ours_back3"] == c["definition_back3"] for c in checks)
    speeds = []
    directness(data["events"], speeds)
    speeds.sort()

    def pct(p):
        return round(speeds[min(len(speeds) - 1, int(p / 100 * len(speeds)))], 2) if speeds else None
    pace = dict(possessions=len(speeds), percentiles_m_s={p: pct(p) for p in (10, 25, 50, 75, 90)},
                direct_at={str(t): sum(v >= t for v in speeds) for t in (1.5, 2.5, 3.0)})
    answers = {}
    con = moments_table(moments)
    for us in teams:
        answers[us] = []
        for q in ask.saved_questions():
            rows = ask.run(con, q["spec"], us)
            groups = {}
            g = q["spec"].get("group_by")
            if g:
                for r in rows:
                    groups[str(r[g])] = groups.get(str(r[g]), 0) + 1
            answers[us].append(dict(id=q["id"], question=q["question"], read=ask.read_line(q["spec"], us=us),
                                    sql=ask.to_sql(q["spec"], us)[0], moments=len(rows), groups=groups or None,
                                    not_in_this_data=ask.missing_reads(con, q["spec"], us),
                                    first=[f"{r['game_clock']} {r['title']}" for r in rows[:3]]))
    summary = dict(match_id=a.match, teams=teams, credit=sb.CREDIT, moments=len(moments),
                   validation=dict(actions_checked=len(checks), agree_opponents_bypassed=agree,
                                   agree_back_five=agree5, agree_back_four=agree4, agree_back_three=agree3,
                                   share=round(agree / max(1, len(checks)), 4),
                                   passes=sum(c["action"] == "pass" for c in checks),
                                   carries=sum(c["action"] == "carry" for c in checks),
                                   disagreements=[c for c in checks if c["ours"] != c["definition"]][:10]),
                   phase_summary=ask.phase_summary(moments), possession_pace=pace, answers=answers,
                   compute_s=round(time.time() - t0, 1))
    json.dump(summary, open(os.path.join(a.out, "results.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(moments, open(os.path.join(a.out, "moments.json"), "w"), ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k != "answers"}, indent=1, ensure_ascii=False))
    for us, ans in answers.items():
        print(f"\nus = {us}")
        for x in ans:
            print(f"  {x['moments']:4d}  {x['read']}  {x['groups'] or ''}  {x['not_in_this_data'] or ''}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--match", type=int, default=3794686)
    ap.add_argument("--cache", default="~/.cache/statsbomb")
    main(ap.parse_args())
