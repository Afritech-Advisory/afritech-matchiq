"""Worked example B: the automatic pipeline on broadcast key frames (no person places a player).

Runs every key frame already published on the Japan v Nigeria final dashboard (FIFA U-17 Women's
World Cup Morocco 2026, three goals, three frames each) through detect -> calibrate -> team split ->
pitch coordinates, and reports for each frame what was placed, what was left out and why, and the
compute time. Frames that pass the calibration threshold are drawn as navy key-moment stills
(pitch diagram only: the broadcast picture itself is not reused).

    AFRITECH_MODEL_DIR=/path/to/models python examples/worked_example_auto.py \
        --dashboard matches/2026-11-07-japan-nigeria-u17w-final/index.html \
        --out docs/worked-example/japan-nigeria-auto
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from afritech_matchdata import SOURCE_LABEL  # noqa: E402
from afritech_matchdata.keyframe import dump  # noqa: E402
from afritech_matchdata.pipeline.run import Pipeline  # noqa: E402
from afritech_matchdata.telestration import Space, Still, Time, render_diagram, render_still  # noqa: E402

GOALS = {"39": ("Nigeria", "Japan", "Bashiru"), "47": ("Nigeria", "Japan", "Umejiaku"), "80": ("Japan", "Nigeria", "Fuki Ito")}
KITS = {"Japan": "blue", "Nigeria": "white", "referee": "orange"}
STEP = {"1": "build-up", "2": "the finish", "3": "after the finish"}
META = {"1": "Build-up", "2": "The finish", "3": "After the finish"}


def frames_from_dashboard(path):
    h = open(path, encoding="utf-8").read()
    out = []
    for m in re.finditer(r'"k(\d+)_(\d)":\s*"data:image/jpeg;base64,([^"]+)"', h):
        buf = np.frombuffer(base64.b64decode(m.group(3)), np.uint8)
        out.append((m.group(1), m.group(2), cv2.imdecode(buf, cv2.IMREAD_COLOR)))
    return out


def main(dashboard, out):
    os.makedirs(os.path.join(out, "stills"), exist_ok=True)
    t_load = time.time()
    pipe = Pipeline(KITS)
    load_s = time.time() - t_load
    rows, kfs, moments = [], [], []
    t_all = time.time()
    for minute, step, bgr in frames_from_dashboard(dashboard):
        att, dfd, scorer = GOALS[minute]
        r = pipe.frame(bgr, match_id="2026-11-07-japan-nigeria-u17w-final", period=1 if int(minute) <= 45 else 2,
                       video_file=f"k{minute}_{step}", team_in_possession=att)
        row = {"frame": f"k{minute}_{step}", "goal": f"{minute}' {scorer}", "moment": STEP[step],
               "result": r.reason, "persons_detected": r.n_persons, "players_placed": r.n_placed,
               "kit_not_clear": r.n_unknown_kit, "ball_detected": r.ball_detected, "shirt_numbers_read": r.jerseys_read,
               "compute_s": round(r.compute_s, 1)}
        rows.append(row)
        if r.keyframe is None:
            continue
        kf = r.keyframe
        kf.game_clock = None          # the broadcast clock is not read automatically: left out, not typed in
        kfs.append(kf)
        box = lambda t: sum(1 for p in kf.team(t) if p.x >= 88.5 and 13.84 <= p.y <= 54.16)
        n_d, n_a = box(dfd), box(att)
        cues = [Time(freeze=1, clock=f"{minute}'")]
        if n_a > n_d:
            edge = f"{att} have {n_a - n_d} more in the box, so a loose ball or cutback is more likely to fall to them"
        elif n_a == n_d:
            edge = f"level numbers in the box, so the first contact decides it"
        else:
            edge = f"{dfd} have {n_d - n_a} more in the box, so the chance has to come from a shot or a first touch"
        read = f"{n_a} {att} against {n_d} {dfd} in the box: {edge}"
        if step == "3":
            lead = (f"{att} had {n_a - n_d} more" if n_a > n_d else f"{dfd} had {n_d - n_a} more" if n_d > n_a else "numbers were level")
            read = f"After the finish, {n_a} {att} against {n_d} {dfd} in the box: {lead} in the box when the ball went in"
        cues.insert(0, Space(zone=(88.5, 13.84, 105, 54.16), label=f"In the box: {n_a} {att}, {n_d} {dfd}"))
        still = Still(kf, cues, read, headline=f"{minute}' {scorer} goal: {STEP[step]} (automatic)", tag="Automatic",
                      colours={"Japan": "#0059AD", "Nigeria": "#2E8B57"},
                      facts=[(str(r.n_placed), "players placed automatically"),
                             (str(kf.n_not_placed), "people seen but left out (below the confidence bar, or kit not clear)"),
                             (f"{r.compute_s:.0f} s", "compute for this frame on 4 CPU cores")])
        mid = f"auto-k{minute}-{step}"
        render_still(still, "navy").save(os.path.join(out, "stills", f"{mid}-navy.jpg"), quality=86)
        card = os.path.join(out, "stills", f"{mid}-card.jpg")
        render_diagram(still).save(card, quality=82)
        moments.append(dict(id=mid, match_id=kf.match_id, period=kf.period, game_clock=None, phase="Finish",
                            team=att, player=None, title=f"{minute}' {scorer}", read=read, still=card,
                            opponents_bypassed=None, cutback="not detected", checked_before_receiving="not visible",
                            source="auto_video", meta=f"{META[step]} · {att}", facts=[f"{r.n_placed} placed", f"{kf.n_not_placed} left out"],
                            source_label=SOURCE_LABEL))
    total = time.time() - t_all
    dump(kfs, os.path.join(out, "keyframes.jsonl"))
    rep = {"frames": rows, "model_load_s": round(load_s, 1), "total_compute_s": round(total, 1),
           "mean_s_per_frame": round(total / max(1, len(rows)), 1),
           "calibrated": sum(1 for x in rows if x["result"] == "ok"), "machine": f"{os.cpu_count()} CPU cores, no GPU",
           "estimate_min_per_match_at_1fps_ball_in_play": round(total / max(1, len(rows)) * 60 * 55 / 60, 0),
           "source_label": SOURCE_LABEL}
    json.dump(rep, open(os.path.join(out, "report.json"), "w"), indent=1)
    json.dump(moments, open(os.path.join(out, "moments.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in rep.items() if k != "frames"}))
    for x in rows:
        print(x)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dashboard", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    main(a.dashboard, a.out)
