"""Worked example A: Croatia 3-5 Spain, UEFA Euro 2020 round of 16 (StatsBomb Open Data 360).

Every goal with a 360 freeze frame and the ten completed passes that bypassed the most opponents
(their receptions), drawn with the five-layer grammar in the 16:9 carousel and navy panel formats,
plus the "Find the moment" page and the players-bypassed validation table.

    python examples/worked_example_360.py --cache /tmp/sb --out docs/worked-example/croatia-spain-360

Data: StatsBomb Open Data (credited with their logo on every still, as their terms ask).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PIL import Image  # noqa: E402

from afritech_matchdata import PITCH_LENGTH as L, PITCH_WIDTH as W  # noqa: E402
from afritech_matchdata import statsbomb360 as sb  # noqa: E402
from afritech_matchdata.dashboard import section_html  # noqa: E402
from ask_360 import build as question_reads  # noqa: E402  (same folder: the v1.2 reads for every action)
from afritech_matchdata.geometry import defenders_bypassed, players_bypassed  # noqa: E402
from afritech_matchdata.keyframe import dump  # noqa: E402
from afritech_matchdata.telestration import Focus, Movement, Space, Still, Structure, Time, render_still  # noqa: E402

MATCH = 3794686


def short(name, nick):
    return nick.get(name) or name


def display_minute(ev):
    m, s, p = ev["minute"], ev["second"], ev["period"]
    base = {1: 45, 2: 90, 3: 105, 4: 120}[p]
    shown = m + 1
    if shown > base:
        return f"{base}+{shown - base}'"
    return f"{shown}'"


def phase_of(x):
    return "Build-up" if x < 35 else ("Progression" if x < 70 else "Final third")


def main(cache, out):
    t0 = time.time()
    os.makedirs(os.path.join(out, "stills"), exist_ok=True)
    data = sb.fetch(MATCH, cache)
    nick = {p["player_name"]: (p.get("player_nickname") or p["player_name"]) for t in data["lineups"] for p in t["lineup"]}
    teams = [t["team_name"] for t in data["lineups"]]
    pairs = sb.load_keyframes(data, MATCH)
    by_id = {ev["id"]: (ev, kf) for ev, kf in pairs}
    moments, keyframes, validation = [], [], []
    score = {"Croatia": 0, "Spain": 0}
    goals = []
    event_of = {}
    for ev in data["events"]:
        t = ev["type"]["name"]
        if t == "Own Goal For":       # StatsBomb puts "For" on the team that benefits
            score[ev["team"]["name"]] += 1
        elif t == "Shot" and ev["shot"]["outcome"]["name"] == "Goal":
            score[ev["team"]["name"]] += 1
            goals.append((ev, dict(score)))
    # ---------------------------------------------------------------- goals
    n = 0
    for ev, sc in goals:
        if ev["id"] not in by_id:
            continue   # own goal: no 360 frame, left out
        ev, kf = by_id[ev["id"]]
        team = ev["team"]["name"]
        opp = [t for t in teams if t != team][0]
        scorer = short(ev["player"]["name"], nick)
        gs = sum(1 for p in kf.opponents_of(team) if p.x > kf.ball.x)
        dist = math.hypot(L - kf.ball.x, W / 2 - kf.ball.y)
        line = f"{sc['Croatia']}-{sc['Spain']}"
        minute = display_minute(ev)
        pl = "player" if gs == 1 else "players"
        consequence = ("only the goalkeeper and one more stand in the way" if gs == 2 else
                       "only the goalkeeper stands in the way" if gs == 1 else
                       f"the finish has to find a way past {gs} bodies")
        read = f"{scorer} shoots from {dist:.0f} m with {gs} {opp} {pl} goal-side: {consequence}"
        cues = [Space(zone=(kf.ball.x, W / 2 - 20.16, L, W / 2 + 20.16), label=f"{gs} {opp} goal-side"),
                Focus(player=kf.actor(), name=scorer), Time(freeze=1, clock=minute)]
        still = Still(kf, cues, read, headline=f"{team} goal, {line}: {scorer} ({minute})", tag="Goal",
                      credit=sb.CREDIT,
                      facts=[(f"{gs}", f"{opp} players between the ball and the goal at the shot"),
                             (f"{dist:.0f} m", "distance from the centre of the goal")])
        n += 1
        mid = f"goal-{n}"
        event_of[mid] = ev["id"]
        for fmt in ("carousel", "navy"):
            render_still(still, fmt).save(os.path.join(out, "stills", f"{mid}-{fmt}.jpg"), quality=88)
        web = os.path.join(out, "stills", f"{mid}-web.jpg")
        Image.open(os.path.join(out, "stills", f"{mid}-navy.jpg")).resize((960, 540), Image.LANCZOS).save(web, quality=82)
        keyframes.append(kf)
        moments.append(dict(id=mid, match_id=str(MATCH), period=kf.period, game_clock=kf.game_clock, phase="Finish",
                            team=team, player=scorer, title=f"Goal {line}: {scorer}", read=read,
                            opponents_bypassed=None, cutback="taken" if ev["shot"].get("key_pass_id") and
                            by_id.get(ev["shot"]["key_pass_id"], ({},))[0].get("pass", {}).get("cut_back") else "none",
                            checked_before_receiving="not visible", source="360", still=web, clip=None,
                            meta=f"{minute} · {team}", facts=[f"{gs} goal-side", f"{dist:.0f} m"],
                            source_label="Positions measured: StatsBomb Open Data 360 freeze frame"))
    # ---------------------------------------------------------------- receptions after line-breaking passes
    cands = []
    for ev, kf in pairs:
        if ev["type"]["name"] != "Pass" or "outcome" in ev["pass"] or "recipient" not in ev["pass"]:
            continue
        end = sb.end_location(ev)
        nb = players_bypassed(kf, end_ball=end)
        db = defenders_bypassed(kf, end_ball=end)
        cands.append((nb, db, ev, kf, end))
        validation.append({"minute": ev["minute"], "second": ev["second"], "period": ev["period"],
                           "passer": short(ev["player"]["name"], nick), "players_bypassed": nb, "defenders_bypassed": db})
    # one reception per passer, no goal kicks or keeper distribution, ground passes first on a tie
    cands = [c for c in cands if c[2]["pass"].get("type", {}).get("name") != "Goal Kick"
             and c[2].get("position", {}).get("name") != "Goalkeeper"]
    cands.sort(key=lambda c: (-c[0], c[2]["pass"].get("height", {}).get("name") == "High Pass", c[2]["index"]))
    chosen, seen = [], set()
    for c in cands:
        if c[2]["player"]["name"] in seen:
            continue
        seen.add(c[2]["player"]["name"])
        chosen.append(c)
        if len(chosen) == 10:
            break
    chosen.sort(key=lambda c: c[2]["index"])
    for i, (nb, db, ev, kf, end) in enumerate(chosen, start=1):
        team = ev["team"]["name"]
        opp = [t for t in teams if t != team][0]
        passer = short(ev["player"]["name"], nick)
        rec = short(ev["pass"]["recipient"]["name"], nick)
        aerial = ev["pass"].get("height", {}).get("name") == "High Pass"
        minute = display_minute(ev)
        if db == 5:
            read = f"{passer} finds {rec} beyond the {opp} back line: {nb} opponents bypassed with one pass"
        elif end[0] > 88.5:
            read = f"{passer} finds {rec} in the box: {nb} opponents bypassed, {db} of them from the back five"
        else:
            read = f"{passer} finds {rec} between the lines: {nb} opponents bypassed, so {rec} can turn and face goal"
        cues = [Structure(team=opp, line=0), Movement(path=[(kf.ball.x, kf.ball.y), end], aerial=aerial,
                                                       label=f"{nb} opponents bypassed"), Time(freeze=1, clock=minute)]
        still = Still(kf, cues, read, headline=f"Lines broken: {passer} to {rec} ({minute})", tag="Lines broken",
                      credit=sb.CREDIT, facts=[(str(nb), "opponents bypassed by one pass"),
                                               (f"{db} of 5", "deepest defenders bypassed"),
                                               ("Lofted" if aerial else "Along the ground", "pass height as recorded")])
        try:
            render_still(still, "navy")
        except Exception:
            still.cues = [cues[1], cues[2]]      # too few defenders visible for a line: arrow only
        mid = f"reception-{i}"
        event_of[mid] = ev["id"]
        for fmt in ("carousel", "navy"):
            render_still(still, fmt).save(os.path.join(out, "stills", f"{mid}-{fmt}.jpg"), quality=88)
        web = os.path.join(out, "stills", f"{mid}-web.jpg")
        Image.open(os.path.join(out, "stills", f"{mid}-navy.jpg")).resize((960, 540), Image.LANCZOS).save(web, quality=82)
        if i == 1:
            render_still(still, "overlay").save(os.path.join(out, "stills", f"{mid}-overlay.png"))
        keyframes.append(kf)
        moments.append(dict(id=mid, match_id=str(MATCH), period=kf.period, game_clock=kf.game_clock,
                            phase=phase_of(kf.ball.x), team=team, player=rec, title=f"{rec} receives past {nb}",
                            read=read, opponents_bypassed=nb,
                            cutback="taken" if ev["pass"].get("cut_back") else "none",
                            checked_before_receiving="not visible", source="360", still=web, clip=None,
                            meta=f"{minute} · {team}", facts=[f"{nb} bypassed", f"{db} of 5 defenders"],
                            source_label="Positions measured: StatsBomb Open Data 360 freeze frame"))
    # v1.2: the reads "Ask your match" filters on, from the same event and freeze frame
    reads = {m["id"]: m for m in question_reads(data, MATCH)[0]}
    for m in moments:
        r = reads[event_of[m["id"]]]
        m.update({k: r[k] for k in ("minute", "action", "jersey", "defenders_bypassed", "lines_broken",
                                    "midfield_line_broken", "control_state", "directness", "zone", "goal_start")})
    dump(keyframes, os.path.join(out, "keyframes.jsonl"))
    json.dump(validation, open(os.path.join(out, "players_bypassed_all_passes.json"), "w"), indent=0)
    json.dump([{k: v for k, v in m.items() if k != "still"} for m in moments], open(os.path.join(out, "moments.json"), "w"),
              indent=1, ensure_ascii=False)
    page = PAGE.replace("{{SECTION}}", section_html(moments, us="Spain"))
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(page)
    print(json.dumps({"goals_drawn": sum(1 for m in moments if m["phase"] == "Finish"),
                      "receptions_drawn": sum(1 for m in moments if m["id"].startswith("reception")),
                      "passes_checked": len(validation), "seconds": round(time.time() - t0, 1)}))


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Worked example: key moments, Croatia 3-5 Spain (StatsBomb 360) | Afritech Sports</title>
<style>body{margin:0;background:#EEF1F7;font-family:Montserrat,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#041448}
main{max-width:1180px;margin:0 auto;padding:20px}h1{font-size:28px;margin:8px 0}p{font-size:17px;line-height:1.65}
.src{font-size:13px;color:#4A5A7A}</style></head><body><main>
<p class="src">Afritech Sports · worked example for the key-moment layer (test page, not part of the match library)</p>
<h1>Key moments, Croatia 3-5 Spain (UEFA Euro 2020, round of 16)</h1>
<p>Every goal with a 360 freeze frame and the ten passes that bypassed the most opponents, each drawn as one frame with
every visible player placed. The own goal in the 20th minute has no freeze frame, so it is not drawn.</p>
{{SECTION}}
<section id="sources"><h2>Sources</h2><p class="src">Data: StatsBomb Open Data (360 freeze frames, events, line-ups), github.com/statsbomb/open-data.
Players bypassed follows Hudl Statsbomb's published definition. Drawn by Afritech Sports.</p></section>
</main></body></html>"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    main(a.cache, a.out)
