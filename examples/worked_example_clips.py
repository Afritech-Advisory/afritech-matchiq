"""Worked example C: the automatic pipeline on full goal clips (client edition).

Every clip goes through the pipeline at a fixed sampling rate; passes and receptions are found from
the ball path (pipeline.events); each reception gets players bypassed between its two frames, and
each clip also gets its best-placed frames as key frames. Output: KeyFrames, events, a compute
report and moments for "Find the moment" with the clip window to play.

    AFRITECH_MODEL_DIR=<models> python examples/worked_example_clips.py --out <folder> \
        --clip 39:Nigeria:Japan:Bashiru:goal_39.mp4 --clip 47:Nigeria:Japan:Umejiaku:goal_47.mp4 ...

The clips are not copied anywhere by this script; the dashboard embeds them only in the client edition.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata import SOURCE_LABEL  # noqa: E402
from afritech_matchdata.geometry import GeometryError, players_bypassed  # noqa: E402
from afritech_matchdata.keyframe import dump  # noqa: E402
from afritech_matchdata.pipeline import events as ev  # noqa: E402
from afritech_matchdata.pipeline.run import Pipeline  # noqa: E402
from afritech_matchdata.telestration import Movement, Space, Still, Time, render_diagram, render_still  # noqa: E402

KITS = {"Japan": "blue", "Nigeria": "white", "referee": "orange"}
COLOURS = {"Japan": "#0059AD", "Nigeria": "#2E8B57"}


def in_box(kf, team):
    return sum(1 for p in kf.team(team) if p.x >= 88.5 and 13.84 <= p.y <= 54.16)


def main(out, clips, fps):
    os.makedirs(os.path.join(out, "stills"), exist_ok=True)
    pipe = Pipeline(KITS)
    report, moments, all_kfs, all_events, scans = [], [], [], [], []
    t_all = time.time()
    for spec in clips:
        minute, att, dfd, scorer, path = spec.split(":", 4)
        cid = f"goal-{minute}"
        rep = pipe.clip(path, match_id="2026-11-07-japan-nigeria-u17w-final", period=1 if int(minute) <= 45 else 2,
                        fps=fps, team_in_possession=att)
        kfs = [f.keyframe for f in rep.frames if f.keyframe is not None]
        for kf in kfs:
            kf.video_file = os.path.basename(path)
        found = ev.detect(kfs)
        all_kfs += kfs
        all_events += [dict(clip=cid, kind=e.kind, t0=e.t0, t1=e.t1, team=e.team, start=e.start, end=e.end,
                            confidence=e.confidence) for e in found]
        s = rep.summary()
        s.update(clip=cid, seconds_of_video=round(len(rep.frames) / fps, 1), events={k: sum(1 for e in found if e.kind == k)
                                                                                   for k in ("pass", "reception", "carry", "cutback", "corner")})
        report.append(s)
        # receptions after a pass by the same team
        n = 0
        for e in found:
            if e.kind != "pass" or e.to_track is None or len(e.frames) < 2:
                continue
            a, b = kfs[e.frames[0]], kfs[e.frames[1]]
            try:
                nb = players_bypassed(a, end_frame=b, team=e.team)
            except GeometryError:
                continue
            n += 1
            mid = f"{cid}-reception-{n}"
            into = " into the box" if e.end[0] >= 88.5 else ""
            read = (f"{e.team} pass{into}, no opponent bypassed" if nb == 0
                    else f"{e.team} pass moves past {nb} opponent{'s' if nb != 1 else ''}{into}")
            still = Still(b, [Movement(path=[e.start, e.end]), Time(freeze=1, clock=f"{minute}'")], read,
                          headline=f"{minute}' {scorer}: pass and reception (automatic)", colours=COLOURS)
            _save(still, out, mid)
            checked, why = pipe.scan(path, kfs, e)
            scans.append(dict(clip=cid, moment=mid, checked_before_receiving=checked, reason=why))
            rec = next((p for p in b.players if p.name == e.to_track), None)
            who = f"{e.team} #{rec.jersey}" if rec is not None and rec.jersey else None
            moments.append(_moment(mid, b, "Final third" if e.end[0] >= 70 else "Progression", e.team, read,
                                   nb, "taken" if any(x.kind == "cutback" and x.t0 == e.t0 for x in found) else "none",
                                   cid, e.t1, minute, scorer, out, checked=checked, player=who))
        # the best-placed frames, at least 4 s apart, up to 2 per clip
        picks = []
        for kf in sorted(kfs, key=lambda k: -len(k.players)):
            if len(picks) == 2:
                break
            if all(abs(kf.video_time_s - p.video_time_s) >= 4 for p in picks) and len(kf.players) >= 6:
                picks.append(kf)
        for i, kf in enumerate(sorted(picks, key=lambda k: k.video_time_s), start=1):
            na, nd = in_box(kf, att), in_box(kf, dfd)
            if na > nd:
                edge = f"{att} have {na - nd} more in the box"
            elif na == nd:
                edge = "numbers are level in the box"
            else:
                edge = f"{dfd} have {nd - na} more in the box"
            read = f"{na} {att} against {nd} {dfd} in the box: {edge}"
            mid = f"{cid}-frame-{i}"
            still = Still(kf, [Space(zone=(88.5, 13.84, 105, 54.16), label=f"In the box: {na} {att}, {nd} {dfd}"),
                               Time(freeze=i, clock=f"{minute}'")], read,
                          headline=f"{minute}' {scorer}: key frame {i} (automatic)", colours=COLOURS,
                          facts=[(str(len(kf.players)), "players placed automatically"),
                                 (str(kf.n_not_placed), "people seen but left out")])
            _save(still, out, mid)
            moments.append(_moment(mid, kf, "Finish", att, read, None, "none", cid, kf.video_time_s, minute, scorer, out))
    total = time.time() - t_all
    dump(all_kfs, os.path.join(out, "keyframes.jsonl"))
    json.dump(all_events, open(os.path.join(out, "events.json"), "w"), indent=1)
    json.dump(moments, open(os.path.join(out, "moments.json"), "w"), indent=1, ensure_ascii=False)
    secs = sum(r["seconds_of_video"] for r in report)
    summary = {"clips": report, "fps_sampled": fps, "total_compute_min": round(total / 60, 1),
               "video_min": round(secs / 60, 1), "compute_min_per_video_min": round(total / max(1, secs), 1),
               "machine": f"{os.cpu_count()} CPU cores, no GPU", "source_label": SOURCE_LABEL,
               "pose_model": "RTMPose-m (MMPose, Apache-2.0)" if pipe.pose else None,
               "shirt_numbers_read": sum(1 for kf in all_kfs for p in kf.players if p.jersey),
               "players_tall_enough_for_head_and_number": sum(1 for kf in all_kfs for bx in kf.extra.get("boxes", [])
                                                              if bx[3] - bx[1] >= 80),
               "players_placed": sum(len(kf.players) for kf in all_kfs),
               "checked_before_receiving": scans}
    json.dump(summary, open(os.path.join(out, "report.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))


def _save(still, out, mid):
    render_still(still, "navy").save(os.path.join(out, "stills", f"{mid}-navy.jpg"), quality=86)
    render_diagram(still).save(os.path.join(out, "stills", f"{mid}-card.jpg"), quality=82)


def _moment(mid, kf, phase, team, read, nb, cutback, cid, t, minute, scorer, out, checked="not visible", player=None):
    return dict(id=mid, match_id=kf.match_id, period=kf.period, game_clock=None, phase=phase, team=team, player=player,
                title=f"{minute}' {scorer}", read=read, opponents_bypassed=nb, cutback=cutback,
                checked_before_receiving=checked, source="auto_video",
                still=os.path.join(out, "stills", f"{mid}-card.jpg"), clip=cid,
                clip_start=round(max(0.0, t - 4), 1), clip_end=round(t + 3, 1),
                meta=f"{phase} · {team}", facts=[f"{len(kf.players)} placed"], source_label=SOURCE_LABEL)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--clip", action="append", required=True, help="minute:attacking:defending:scorer:path")
    ap.add_argument("--fps", type=float, default=2.0)
    a = ap.parse_args()
    main(a.out, a.clip, a.fps)
