"""Worked example D: a fixed panorama camera plus its broadcast view (for example Pixellot).

The pitch is fitted once from the panorama (pipeline.panorama), the clock offset between the two
streams is found from their sound (pipeline.fixed.audio_offset), and then each window goes through
PanoramaPipeline in two passes. Pass one detects players and fits every broadcast frame (following the
view from frame to frame where one frame shows too few lines) and collects ground points seen in both
views. Between the passes those points give the panorama's ground correction. Pass two places players
from the corrected panorama, with ball, tall boxes and shirt numbers from the broadcast view;
head-checks are read from the broadcast view by Pipeline.scan. No person clicks anything.

    AFRITECH_MODEL_DIR=<models> python examples/worked_example_panorama.py --out <folder> \\
        --pano pano.mp4 --hd broadcast.mp4 --kit "Home=blue" --kit "Away=white" --kit referee=red \\
        --attacked-goal-left --window 84:Home:Away:Scorer:35:66 --window 86:Home:Away:Scorer:165:200

A window is minute:attacking:defending:scorer:start_s:end_s, in broadcast seconds. Use the broadcast's
own windows: replays are found and left out automatically, but they cost compute.
The pitch fit is saved to <out>/panorama_calibration.json and reused when present; the ground points
are saved to <out>/ground_correction.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import cv2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata import SOURCE_LABEL  # noqa: E402
from afritech_matchdata.keyframe import dump  # noqa: E402
from afritech_matchdata.pipeline import events as ev  # noqa: E402
from afritech_matchdata.pipeline import panorama  # noqa: E402
from afritech_matchdata.pipeline.fixed import PanoramaPipeline, audio_offset  # noqa: E402
from afritech_matchdata.pipeline.run import Pipeline  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from worked_example_clips import _moment, _save, in_box  # noqa: E402
from afritech_matchdata.geometry import GeometryError, players_bypassed  # noqa: E402
from afritech_matchdata.telestration import Movement, Space, Still, Time  # noqa: E402

COLOUR_HEX = {"blue": "#0059AD", "white": "#2E8B57", "red": "#B3261E", "green": "#2E8B57", "yellow": "#B8860B",
              "black": "#333333", "orange": "#C25A00", "purple": "#6A3D9A", "grey": "#666666", "pink": "#B0457A"}


def calibration(pano_path, out):
    path = os.path.join(out, "panorama_calibration.json")
    if os.path.exists(path):
        return panorama.PanoramaCalibration.from_dict(json.load(open(path)))
    cap = cv2.VideoCapture(pano_path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = []
    for i in range(21):                                   # the median of spread frames: the pitch without players
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i * (n - 1) / 20))
        ok, f = cap.read()
        if ok:
            frames.append(f)
    cal = panorama.calibrate(panorama.background(frames))
    json.dump(cal.as_dict(), open(path, "w"), indent=1)
    cv2.imwrite(os.path.join(out, "panorama_fit.jpg"), panorama.overlay(panorama.background(frames), cal))
    return cal


def main(a):
    os.makedirs(os.path.join(a.out, "stills"), exist_ok=True)
    kits = dict(k.split("=", 1) for k in a.kit)
    teams_only = [t for t in kits if t != "referee"]
    colours = {t: COLOUR_HEX.get(kits[t], "#333333") for t in teams_only}
    pipe = Pipeline(kits)
    t_all = time.time()
    cal = calibration(a.pano, a.out)
    if not cal.ok:
        sys.exit(f"panorama not calibrated: {cal.reason} {cal.detail}")
    offset, strength = audio_offset(a.hd, a.pano)
    pp = PanoramaPipeline(pipe, cal, attacked_goal_left=a.attacked_goal_left, overlay_boxes=a.overlay)
    report, moments, all_kfs, all_events, scans = [], [], [], [], []
    observed = []
    for spec in a.window:                                 # pass one for every window
        minute, att, dfd, scorer, s0, s1 = spec.split(":")
        cid = f"goal-{minute}"
        observed.append(pp.observe(a.pano, a.hd, match_id=a.match_id, period=a.period, offset_s=offset, fps=a.fps,
                                   start_s=float(s0), end_s=float(s1), team_in_possession=att,
                                   progress=lambda t, o, cid=cid: print(
                                       f"{cid} {t:.1f}s fit {'yes' if o.hd and o.hd['H'] is not None else 'no'}",
                                       flush=True)))
    json.dump(pp.ground.as_dict(), open(os.path.join(a.out, "ground_correction.json"), "w"))
    ground = pp.ground.check()
    print("ground correction", ground, flush=True)
    for spec, ob in zip(a.window, observed):              # pass two, with every window's ground points
        minute, att, dfd, scorer, s0, s1 = spec.split(":")
        cid = f"goal-{minute}"
        rep = pp.place(ob, progress=lambda t, r, cid=cid: print(f"{cid} {t:.1f}s {r.reason} placed {r.n_placed}",
                                                                 flush=True))
        kfs = [f.keyframe for f in rep.frames if f.keyframe is not None]
        found = ev.detect(kfs)
        all_kfs += kfs
        all_events += [dict(clip=cid, kind=e.kind, t0=e.t0, t1=e.t1, team=e.team, start=e.start, end=e.end,
                            confidence=e.confidence) for e in found]
        s = rep.summary()
        live = [kf for kf in kfs if kf.extra["broadcast"].get("live")]
        errs = sorted(kf.extra["broadcast"]["line_error_m"] for kf in live if kf.extra["broadcast"].get("line_error_m") is not None)
        gaps = sorted(kf.extra["broadcast"]["panorama_vs_broadcast_m"] for kf in live
                      if kf.extra["broadcast"].get("panorama_vs_broadcast_m") is not None)
        def med(key):
            v = sorted(kf.extra["broadcast"][key] for kf in live if kf.extra["broadcast"].get(key) is not None)
            return v[len(v) // 2] if v else None
        fitted = [kf for kf in kfs if "line_error_m" in kf.extra["broadcast"] or "followed_steps" in kf.extra["broadcast"]]
        s.update(clip=cid, seconds_of_video=round(len(rep.frames) / a.fps, 1), broadcast_live_frames=len(live),
                 broadcast_fitted_frames=len(fitted),
                 broadcast_followed_frames=sum(1 for kf in fitted if "followed_steps" in kf.extra["broadcast"]),
                 broadcast_line_error_m=errs[len(errs) // 2] if errs else None,
                 panorama_vs_broadcast_m=gaps[len(gaps) // 2] if gaps else None,
                 paired_gap_m=med("paired_gap_m"), paired_gap_uncorrected_m=med("paired_gap_uncorrected_m"),
                 events={k: sum(1 for e in found if e.kind == k) for k in ("pass", "reception", "carry", "cutback", "corner")})
        report.append(s)
        n = 0
        for e in found:
            if e.kind != "pass" or e.to_track is None or len(e.frames) < 2:
                continue
            fa, fb = kfs[e.frames[0]], kfs[e.frames[1]]
            try:
                nb = players_bypassed(fa, end_frame=fb, team=e.team)
            except GeometryError:
                continue
            n += 1
            mid = f"{cid}-reception-{n}"
            into = " into the box" if e.end[0] >= 88.5 else ""
            read = (f"{e.team} pass{into}, no opponent bypassed" if nb == 0
                    else f"{e.team} pass moves past {nb} opponent{'s' if nb != 1 else ''}{into}")
            _save(Still(fb, [Movement(path=[e.start, e.end]), Time(freeze=1, clock=f"{minute}'")], read,
                        headline=f"{minute}' {scorer}: pass and reception (automatic)", colours=colours), a.out, mid)
            checked, why = pipe.scan(a.hd, kfs, e)
            scans.append(dict(clip=cid, moment=mid, checked_before_receiving=checked, reason=why))
            rec = next((p for p in fb.players if p.name == e.to_track), None)
            who = f"{e.team} #{rec.jersey}" if rec is not None and rec.jersey else None
            moments.append(_moment(mid, fb, "Final third" if e.end[0] >= 70 else "Progression", e.team, read, nb,
                                   "taken" if any(x.kind == "cutback" and x.t0 == e.t0 for x in found) else "none",
                                   cid, e.t1, minute, scorer, a.out, checked=checked, player=who))
        picks = []
        for kf in sorted(kfs, key=lambda k: -len(k.players)):
            if len(picks) == 2:
                break
            if all(abs(kf.video_time_s - p.video_time_s) >= 4 for p in picks) and len(kf.players) >= 6:
                picks.append(kf)
        for i, kf in enumerate(sorted(picks, key=lambda k: k.video_time_s), start=1):
            na, nd = in_box(kf, att), in_box(kf, dfd)
            edge = (f"{att} have {na - nd} more in the box" if na > nd else "numbers are level in the box" if na == nd
                    else f"{dfd} have {nd - na} more in the box")
            read = f"{na} {att} against {nd} {dfd} in the box: {edge}"
            mid = f"{cid}-frame-{i}"
            _save(Still(kf, [Space(zone=(88.5, 13.84, 105, 54.16), label=f"In the box: {na} {att}, {nd} {dfd}"),
                             Time(freeze=i, clock=f"{minute}'")], read,
                        headline=f"{minute}' {scorer}: key frame {i} (automatic)", colours=colours,
                        facts=[(str(len(kf.players)), "players placed automatically"),
                               (str(kf.n_not_placed), "people seen but left out")]), a.out, mid)
            moments.append(_moment(mid, kf, "Finish", att, read, None, "none", cid, kf.video_time_s, minute, scorer, a.out))
    total = time.time() - t_all
    dump(all_kfs, os.path.join(a.out, "keyframes.jsonl"))
    json.dump(all_events, open(os.path.join(a.out, "events.json"), "w"), indent=1)
    json.dump(moments, open(os.path.join(a.out, "moments.json"), "w"), indent=1, ensure_ascii=False)
    secs = sum(r["seconds_of_video"] for r in report)
    summary = {"clips": report, "fps_sampled": a.fps, "total_compute_min": round(total / 60, 1),
               "video_min": round(secs / 60, 1), "compute_min_per_video_min": round(total / max(1, secs), 1),
               "machine": f"{os.cpu_count()} CPU cores, no GPU", "source_label": SOURCE_LABEL,
               "panorama": {"confidence": round(cal.confidence, 3), "pitch_fitted_m": [cal.length, cal.width],
                            **{k: v for k, v in cal.detail.items() if k != "anchors"}},
               "clock_offset_s": offset, "clock_match_strength": round(strength, 3),
               "ground_correction": ground,
               "pose_model": "RTMPose-m (MMPose, Apache-2.0)" if pipe.pose else None,
               "shirt_numbers_read": sum(1 for kf in all_kfs for p in kf.players if p.jersey),
               "players_with_broadcast_box": sum(1 for kf in all_kfs for bx in kf.extra.get("boxes", []) if bx),
               "players_tall_enough_for_head_and_number": sum(1 for kf in all_kfs for bx in kf.extra.get("boxes", [])
                                                              if bx and bx[3] - bx[1] >= 80),
               "players_placed": sum(len(kf.players) for kf in all_kfs),
               "checked_before_receiving": scans}
    json.dump(summary, open(os.path.join(a.out, "report.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pano", required=True, help="the fixed panorama stream")
    ap.add_argument("--hd", required=True, help="the broadcast view cut from it")
    ap.add_argument("--kit", action="append", required=True, help="team=colour (and referee=colour)")
    ap.add_argument("--window", action="append", required=True, help="minute:attacking:defending:scorer:start_s:end_s")
    ap.add_argument("--attacked-goal-left", action="store_true", help="the attacked goal is on the panorama's left")
    ap.add_argument("--overlay", type=lambda s: tuple(int(v) for v in s.split(",")), action="append", default=[],
                    help="x0,y0,x1,y1 of a broadcast graphic (scoreboard, logo) to ignore")
    ap.add_argument("--match-id", default="match")
    ap.add_argument("--period", type=int, default=2)
    ap.add_argument("--fps", type=float, default=2.0)
    main(ap.parse_args())
