"""One command per match: full-match video -> automatic tags, timeline, numbers, key frames, run record.

    python -m afritech_matchdata.autotag run MATCH_DIR

MATCH_DIR/match.json describes the match (see docs/ASTRA_TEST.md). Everything is written to MATCH_DIR/auto/:

    tags.csv          every automatic event, hand-off schema (schema.TAG_COLUMNS)
    timeline.csv      the match story, one row per key moment, with clip in and out
    numbers.csv       team and period totals the video can support, each with the tag_ids it counts
    keyframes.jsonl   KeyFrame v1 at key moments only (confidence "estimated")
    story.json        verdict line and phase read (nothing printed under MIN_MOMENTS moments)
    run.json          wall time and compute minutes per step, hardware, coverage, what was not detected

Steps reuse the merged key-frame layer: detection (YOLOX), pitch registration, team split by kit colour and
shirt numbers (afritech_matchdata.pipeline), ball-path events (pipeline.events). Broadcast cuts, replays,
graphics and the scoreboard clock come from autotag.broadcast. Shots come from the ball path (SHOT rules
below); goals from a change of score on the scoreboard. Event classes that need an action-spotting model
(fouls, cards, substitutions, offsides, saves, clearances, throw-ins) are recorded as "not detected" in
run.json: no action-spotting model with weights that need no account or signed terms was found (see
docs/ASTRA_TEST.md, Licences), and nothing is filled in by hand.

Orientation. On a fixed camera match.json gives the end each team attacks per period. On a broadcast
picture the registration puts the goal in view at x = 105; the team defending that goal is the one whose
three deepest outfield players stand nearer to it (DEEPEST_N). Frames where the two teams' deepest lines
are within ORIENT_MARGIN_M of each other give no locations.
"""
from __future__ import annotations

import json
import math
import os
import platform
import statistics
import subprocess
import time
from dataclasses import dataclass, field

import cv2

from .. import SOURCE_LABEL
from ..keyframe import KeyFrame
from . import broadcast as bc
from .schema import NUMBERS_COLUMNS, TAG_COLUMNS, TIMELINE_COLUMNS, Tag, write_rows
from .score import machine_counts

MIN_MOMENTS = 10
DEEPEST_N = 3
ORIENT_MARGIN_M = 2.0
SHOT_MIN_TRAVEL_M = 8.0          # ball travels at least this far towards the goal ...
SHOT_MAX_S = 1.2                 # ... within this time ...
SHOT_END_FROM_GOAL_M = 3.0       # ... and its last position is this close to the goal line ...
SHOT_GOAL_HALF_M = 9.0           # ... within this distance of the goal's centre line
CLIP_PRE_S, CLIP_POST_S = 6.0, 6.0
NOT_DETECTED = ("foul", "yellow_card", "red_card", "substitution", "offside", "save", "clearance", "throw_in",
                "free_kick")


@dataclass
class Timer:
    steps: dict = field(default_factory=dict)

    def add(self, name, wall, cpu):
        s = self.steps.setdefault(name, {"wall_s": 0.0, "cpu_s": 0.0})
        s["wall_s"] += wall
        s["cpu_s"] += cpu

    def run(self, name, fn, *a, **kw):
        w0, c0 = time.time(), time.process_time()
        try:
            return fn(*a, **kw)
        finally:
            self.add(name, time.time() - w0, time.process_time() - c0)


def hardware() -> dict:
    cpu = platform.processor() or ""
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    gpu = None
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    return {"cpu": cpu, "cores": os.cpu_count(), "gpu": gpu or "none (CPU only)", "python": platform.python_version()}


def load_match(match_dir: str) -> dict:
    m = json.load(open(os.path.join(match_dir, "match.json"), encoding="utf-8"))
    for k in ("match_id", "teams", "videos"):
        if k not in m:
            raise ValueError(f"match.json: '{k}' is required")
    for v in m["videos"]:
        p = os.path.join(match_dir, v["file"])
        if not os.path.exists(p):
            raise FileNotFoundError(f"video not found: {p} (match.json lists it; footage is not in the folder)")
    return m


def orient(kf: KeyFrame, teams: list[str]) -> str | None:
    """The team defending the goal in view (x = 105), or None when the two lines are too close to call."""
    deep = {}
    for t in teams:
        xs = sorted((p.x for p in kf.players if p.team == t and p.role != "GK"), reverse=True)[:DEEPEST_N]
        if len(xs) == DEEPEST_N:
            deep[t] = statistics.mean(xs)
    if len(deep) != 2:
        return None
    (a, xa), (b, xb) = sorted(deep.items(), key=lambda kv: -kv[1])
    return a if xa - xb >= ORIENT_MARGIN_M else None


def to_opta(x, y, team_attacks_goal_in_view: bool):
    """KeyFrame metres (goal in view at x = 105) -> Opta 0-100 for the tagged team attacking left to right."""
    if team_attacks_goal_in_view:
        return round(x / 1.05, 1), round(y / 0.68, 1)
    return round((105 - x) / 1.05, 1), round((68 - y) / 0.68, 1)


def shots_from_ball(frames: list[KeyFrame]) -> list[dict]:
    """A ball that travels SHOT_MIN_TRAVEL_M towards the goal in view within SHOT_MAX_S and is last seen
    within SHOT_END_FROM_GOAL_M of the goal line near the goal. One shot per run of frames."""
    out, i = [], 0
    pts = [(k, kf) for k, kf in enumerate(frames) if kf.ball is not None and kf.video_time_s is not None]
    while i < len(pts):
        k0, a = pts[i]
        best = None
        for j in range(i + 1, len(pts)):
            k1, b = pts[j]
            if b.video_time_s - a.video_time_s > SHOT_MAX_S or b.extra.get("after_cut"):
                break
            if (b.ball.x - a.ball.x) >= SHOT_MIN_TRAVEL_M and 105 - b.ball.x <= SHOT_END_FROM_GOAL_M \
                    and abs(b.ball.y - 34) <= SHOT_GOAL_HALF_M:
                best = (j, b)
        if best:
            j, b = best
            conf = min(a.ball.confidence or 0, b.ball.confidence or 0, a.calibration_confidence or 0)
            out.append({"t0": a.video_time_s, "t1": b.video_time_s, "frame": pts[i][0], "start": (a.ball.x, a.ball.y),
                        "end": (b.ball.x, b.ball.y), "confidence": conf})
            i = j + 1
        else:
            i += 1
    return out


class MatchRun:
    def __init__(self, match_dir: str, fps: float | None = None, detector: str | None = None, pipe=None,
                 reader=None, threads: int | None = None):
        self.dir = match_dir
        self.m = load_match(match_dir)
        self.out = os.path.join(match_dir, "auto")
        os.makedirs(self.out, exist_ok=True)
        self.fps = fps or float(self.m.get("sample_fps", 2.0))
        self.teams = list(self.m["teams"].keys())
        kits = {t: v["kit"] for t, v in self.m["teams"].items()}
        if self.m.get("referee_kit"):
            kits["referee"] = self.m["referee_kit"]
        self.timer = Timer()
        self.reproj: list[dict] = []
        if pipe is None:
            from ..pipeline.run import Pipeline
            pipe = self.timer.run("load models", Pipeline, kits, detector or self.m.get("detector", "yolox_m"),
                                  threads)
        self.pipe = pipe
        self.reader = reader if reader is not None else bc.ScoreboardReader(tuple(self.m.get("scoreboard_box",
                                                                                            (0.0, 0.0, 0.4, 0.12))))
        self.broadcast = self.m.get("camera", "broadcast") == "broadcast"

    # --------------------------------------------------------------- pass over the video
    def sample(self, v: dict):
        path = os.path.join(self.dir, v["file"])
        cap = cv2.VideoCapture(path)
        vfps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        start = float(v.get("start_video_s", 0.0))
        end = float(v.get("end_video_s") or n / vfps)
        step = 1.0 / self.fps
        samples, frames, clock_reads, score_reads = [], [], [], []
        prev = None
        t = start
        while t < end:
            w0, c0 = time.time(), time.process_time()
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, bgr = cap.read()
            self.timer.add("decode", time.time() - w0, time.process_time() - c0)
            if not ok:
                break
            h = bc.hsv_hist(bgr)
            s = {"t": round(t, 3), "cut": bc.is_cut(prev, h), "grass": bc.grass_share(bgr), "clock": None}
            prev = h
            if self.broadcast and self.reader.available:
                ck, sc = self.timer.run("scoreboard OCR", self.reader.read, bgr)
                s["clock"] = ck
                if ck is not None:
                    clock_reads.append((t, ck))
                if sc is not None:
                    score_reads.append((t, sc))
            samples.append(s)
            if s["grass"] >= bc.GRASS_MIN:
                r = self.timer.run("detect, register, teams, numbers", self.pipe.frame, bgr,
                                   match_id=self.m["match_id"], period=int(v["period"]), video_file=v["file"],
                                   frame_index=int(t * vfps), video_time_s=round(t, 3))
                if r.keyframe is not None:
                    err = self.timer.run("reprojection error", bc.reprojection_error_m, bgr, r.keyframe.homography)
                    r.keyframe.extra["reprojection_error_m"] = None if err is None else round(err, 3)
                    self.reproj.append({"period": int(v["period"]), "error_m": err})
                    if err is None or err > bc.REPROJECTION_MAX_M:
                        r.keyframe = None      # registration not good enough: no positions from this frame
                if r.keyframe is not None:
                    if s["cut"]:
                        r.keyframe.extra["after_cut"] = True
                    frames.append(r.keyframe)
            t += step
        return samples, frames, clock_reads, score_reads

    # --------------------------------------------------------------- the whole match
    def run(self) -> dict:
        from ..pipeline import events as ev
        from ..pipeline.run import _track
        w_all, c_all = time.time(), time.process_time()
        tags, keymoments, kfs_out, regs, coverage, clocks, segs_all = [], [], [], [], {}, {}, []
        n = 0
        for v in self.m["videos"]:
            period = int(v["period"])
            samples, frames, creads, sreads = self.sample(v)
            segs = bc.segments(samples) if self.broadcast else [bc.Segment(samples[0]["t"], samples[-1]["t"], "live")]
            segs_all += [{"file": v["file"], "start_s": s.start_s, "end_s": s.end_s, "kind": s.kind} for s in segs]
            edited = bool(self.m.get("edited"))
            if edited:
                fit = bc.EditedClock(creads)
                self.clock_reads = getattr(self, "clock_reads", []) + [round(c, 1) for _, c in creads]
                clocks[f"{v['file']}"] = {"source": "nearest scoreboard read (edited footage)", "reads": len(creads)}
            else:
                fit = bc.fit_clock(period, creads, v.get("kickoff_video_s"))
                clocks[period] = vars(fit)
            covered = sum(s.end_s - s.start_s for s in segs)
            coverage[period] = round(covered / 60.0, 1)
            replay = lambda t: any(s.kind == "replay" and s.start_s <= t <= s.end_s for s in segs)  # noqa: E731
            self.timer.run("tracking", _track, frames)
            regs += [{"period": period, "calibration_confidence": kf.calibration_confidence} for kf in frames]
            evs = self.timer.run("events from ball path", ev.detect, frames)
            shots = self.timer.run("shots from ball path", shots_from_ball, frames)
            goals = bc.score_changes(sreads) if sreads else []

            def emit(kind, t, team, start=None, end=None, conf=None, outcome="", frame_idx=None, jersey=""):
                nonlocal n
                n += 1
                kf = frames[frame_idx] if frame_idx is not None and frame_idx < len(frames) else None
                defending = orient(kf, self.teams) if kf is not None and self.broadcast else None
                x = y = ex = ey = None
                if team and start is not None and (defending or not self.broadcast):
                    attacks = (defending != team) if self.broadcast else self._attacks_right(team, period)
                    x, y = to_opta(start[0], start[1], attacks)
                    if end is not None:
                        ex, ey = to_opta(end[0], end[1], attacks)
                c = fit.clock(t)
                p_ = bc.period_of(c) if edited and c is not None else period
                tags.append({"tag_id": f"{self.m['match_id']}-{n:05d}", "video_file": v["file"], "video_time_s": round(t, 2),
                             "match_clock": bc.clock_text(c, p_) if c is not None else "", "period": p_,
                             "team": team or "",
                             "jersey": jersey, "player_name": "", "event_type": kind, "outcome": outcome,
                             "x": x, "y": y, "end_x": ex, "end_y": ey, "control_state": "", "directness": "",
                             "cutback": "taken" if kind == "cutback" else "", "checked_before_receiving": "",
                             "opponents_bypassed": "", "confidence": round(conf, 3) if conf is not None else "",
                             "position_source": "auto_video" if x is not None else "not visible",
                             "is_replay": "yes" if replay(t) else "no", "source_label": SOURCE_LABEL})
                return tags[-1]

            for e in evs:
                fi = e.frames[0] if e.frames else None
                emit(e.kind, e.t0, e.team, e.start, e.end, e.confidence, frame_idx=fi)
            for s in shots:
                kf = frames[s["frame"]]
                team = None
                d = orient(kf, self.teams)
                if d is not None:
                    team = next(t for t in self.teams if t != d)
                tag = emit("shot", s["t0"], team, s["start"], s["end"], s["confidence"], frame_idx=s["frame"])
                keymoments.append(tag)
            for t, side in goals:
                team = self.teams[side]
                prior = [g for g in tags if g["event_type"] == "shot" and g["team"] == team
                         and t - 60 <= g["video_time_s"] <= t and g["is_replay"] == "no"]
                if prior:
                    prior[-1]["outcome"] = "goal"
                    keymoments.append(prior[-1])
                else:
                    keymoments.append(emit("shot", t, team, outcome="goal", conf=0.5))
            for kf in frames:
                if any(abs((kf.video_time_s or -1) - k["video_time_s"]) < 0.01 for k in keymoments
                       if k["video_file"] == v["file"]):
                    kfs_out.append(kf)
        tags.sort(key=lambda r: (r["period"], r["video_time_s"]))
        self.write(tags, keymoments, kfs_out, regs, coverage, clocks, segs_all, time.time() - w_all,
                   time.process_time() - c_all)
        return json.load(open(os.path.join(self.out, "run.json")))

    def _attacks_right(self, team, period) -> bool:
        return self.m.get("attacking_right", {}).get(str(period)) == team

    # --------------------------------------------------------------- outputs
    def write(self, tags, keymoments, kfs, regs, coverage, clocks, segs, wall, cpu):
        write_rows(os.path.join(self.out, "tags.csv"), TAG_COLUMNS, tags)
        with open(os.path.join(self.out, "keyframes.jsonl"), "w", encoding="utf-8") as fh:
            for kf in kfs:
                kf.notes = SOURCE_LABEL
                fh.write(json.dumps(kf.to_dict(), ensure_ascii=False) + "\n")
        tl, score = [], {t: 0 for t in self.teams}
        for i, k in enumerate(sorted(keymoments, key=lambda r: (r["period"], r["video_time_s"])), start=1):
            if k["outcome"] == "goal" and k["team"]:
                score[k["team"]] += 1
            tl.append({"moment_id": f"k{i:03d}", "tag_id": k["tag_id"], "video_file": k["video_file"],
                       "video_time_s": k["video_time_s"], "clip_in_s": max(0.0, k["video_time_s"] - CLIP_PRE_S),
                       "clip_out_s": k["video_time_s"] + CLIP_POST_S, "match_clock": k["match_clock"],
                       "period": k["period"], "team": k["team"], "event_type": k["event_type"],
                       "outcome": k["outcome"], "player_name": k["player_name"],
                       "score_state": "-".join(str(score[t]) for t in self.teams),
                       "description": f"{k['team'] or 'Team not visible'}: {k['event_type']}"
                                      + (f" ({k['outcome']})" if k["outcome"] else ""),
                       "source_label": SOURCE_LABEL})
        write_rows(os.path.join(self.out, "timeline.csv"), TIMELINE_COLUMNS, tl)
        tag_objs = [Tag(r["tag_id"], r["video_time_s"], r["period"], r["team"], r["event_type"], r["outcome"],
                        x=r["x"], y=r["y"], is_replay=r["is_replay"] == "yes") for r in tags]
        mc = machine_counts(tag_objs, self.teams)
        nums = []
        supported = {"shots", "shots_on_target", "corners", "touches_opp_box"}
        for (metric, team, b), val in sorted(mc.items()):
            if metric not in supported:
                continue
            ids = [t.tag_id for t in tag_objs if not t.is_replay and t.team == team
                   and (b == "ALL" or bc_bucket(t.period) == b)]
            nums.append({"metric": metric, "team": team, "period": b, "value": val,
                         "computed_from": " ".join(ids[:200]), "source_label": SOURCE_LABEL})
        write_rows(os.path.join(self.out, "numbers.csv"), NUMBERS_COLUMNS, nums)
        story = {"moments": len(tl), "verdict": None, "phase_read": None,
                 "note": f"Fewer than {MIN_MOMENTS} key moments: no verdict or phase read printed."}
        if len(tl) >= MIN_MOMENTS:
            shots = {t: mc.get(("shots", t, "ALL"), 0) for t in self.teams}
            lead = max(shots, key=shots.get)
            story = {"moments": len(tl), "verdict": {
                "text": f"{lead} had more shots in the minutes covered ({' to '.join(str(shots[t]) for t in self.teams)}).",
                "mechanism": "", "team_favoured": lead, "decisive_unit": ""},
                "phase_read": None, "note": "Mechanism and decisive unit need event classes not detected."}
        json.dump(story, open(os.path.join(self.out, "story.json"), "w"), indent=1)
        cal = [r["calibration_confidence"] for r in regs if r["calibration_confidence"] is not None]
        video_min = sum(coverage.values())
        run = {"match_id": self.m["match_id"], "hardware": hardware(), "sample_fps": self.fps,
               "wall_s": round(wall, 1), "cpu_s": round(cpu, 1),
               "compute": {"steps": {k: {kk: round(vv, 1) for kk, vv in s.items()} for k, s in self.timer.steps.items()},
                           "wall_min": round(wall / 60, 2), "video_min": round(video_min, 1),
                           "wall_min_per_match_hour": round((wall / 60) / (video_min / 60), 2) if video_min else None},
               "coverage_min": coverage, "covered_periods": sorted({bc_bucket(int(p)) for p in coverage}),
               "clock": clocks, "segments": segs,
               "registration": reprojection_summary(self.reproj, len(cal)),
               "not_detected": {t: "no open-licence action-spotting model; left out, never filled by hand"
                                for t in NOT_DETECTED},
               "ocr": "RapidOCR" if self.reader.available else "not installed: no clock or score read",
               "n_tags": len(tags), "n_key_moments": len(tl), "source_label": SOURCE_LABEL}
        if self.m.get("edited"):
            run["edited"] = True
            run["footage_note"] = self.m.get("footage_note", "")
            run["clock_reads"] = sorted(getattr(self, "clock_reads", []))
            run["covered_periods"] = sorted({bc_bucket(bc.period_of(c)) for c in run["clock_reads"]})
        json.dump(run, open(os.path.join(self.out, "run.json"), "w"), indent=1)


def reprojection_summary(rows: list[dict], n_kept: int) -> dict:
    """Section 5.1: median and 90th percentile reprojection error per period, frames over 1.0 m refused."""
    import numpy as np
    out = {"frames_with_positions": n_kept, "max_error_m": bc.REPROJECTION_MAX_M, "per_period": {}}
    for p in sorted({r["period"] for r in rows}):
        e = [r["error_m"] for r in rows if r["period"] == p and r["error_m"] is not None]
        out["per_period"][str(p)] = {"frames": len(e), "median_m": round(float(np.median(e)), 3) if e else None,
                                     "p90_m": round(float(np.percentile(e, 90)), 3) if e else None,
                                     "refused": sum(1 for x in e if x > bc.REPROJECTION_MAX_M)}
    return out


def bc_bucket(period: int) -> str:
    return {1: "1H", 2: "2H", 3: "ET", 4: "ET", 5: "PEN"}.get(int(period), "?")


def run(match_dir: str, **kw) -> dict:
    return MatchRun(match_dir, **kw).run()
