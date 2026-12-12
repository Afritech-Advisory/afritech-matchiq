"""The automatic key-frame pipeline: video frame -> KeyFrame, clip -> KeyFrames + events.

    detect players and ball (YOLOX, Apache-2.0)          pipeline.detect
    pitch lines -> homography -> 105 x 68 m              pipeline.calibrate
    team split by kit colour                             pipeline.teams
    shirt numbers where legible                          pipeline.jersey
    head orientation for "checked before receiving"      pipeline.orientation
    passes, receptions, carries, cutbacks, corners       pipeline.events

Nothing here asks a person to place a player or tag a moment. Every output carries a confidence
value; anything under its threshold is left out ("not detected" / "not visible"), never guessed.
Compute time is measured per frame and per clip (Report.compute_s) and is the price basis.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from .. import PITCH_LENGTH as L, PITCH_WIDTH as W, SOURCE_LABEL
from ..keyframe import CONFIDENCE_THRESHOLD, Ball, KeyFrame, Player
from . import calibrate as cal
from . import jersey, orientation, teams
from .detect import BALL, PERSON, Detector

PERSON_MIN = 0.5
BALL_MIN = 0.5
MARGIN_M = 3.0


@dataclass
class FrameResult:
    keyframe: KeyFrame | None
    reason: str
    n_persons: int = 0
    n_placed: int = 0
    n_unknown_kit: int = 0
    ball_detected: bool = False
    jerseys_read: int = 0
    compute_s: float = 0.0


@dataclass
class Report:
    frames: list[FrameResult] = field(default_factory=list)
    compute_s: float = 0.0

    def summary(self) -> dict:
        ok = [f for f in self.frames if f.keyframe is not None]
        return {"frames": len(self.frames), "calibrated": len(ok),
                "players_placed": sum(f.n_placed for f in ok),
                "persons_detected": sum(f.n_persons for f in self.frames),
                "ball_detected_in": sum(1 for f in ok if f.ball_detected),
                "jerseys_read": sum(f.jerseys_read for f in ok),
                "compute_s": round(self.compute_s, 1),
                "compute_s_per_frame": round(self.compute_s / max(1, len(self.frames)), 2)}


COLLAPSE_MIN_PLAYERS = 6
COLLAPSE_SPREAD_M = 4.0


def collapsed(xy: np.ndarray) -> str | None:
    """A bad homography can map players spread across the picture onto one spot of the pitch (seen on a
    tight goalmouth shot, 12 Dec 2026). Six or more players inside a 4 m square is refused, not drawn."""
    if len(xy) < COLLAPSE_MIN_PLAYERS:
        return None
    sx, sy = np.ptp(np.clip(xy[:, 0], 0, L)), np.ptp(np.clip(xy[:, 1], 0, W))
    if max(sx, sy) < COLLAPSE_SPREAD_M:
        return f"{len(xy)} players would stand within {max(sx, sy):.1f} m of each other"
    return None


class Pipeline:
    def __init__(self, kits: dict, detector: str = "yolox_m", threads: int | None = None):
        self.det = Detector(detector, threads=threads)
        self.kits = kits
        self.pose = orientation.pose_backend(threads)

    def frame(self, bgr: np.ndarray, *, match_id: str, period: int, video_file: str | None = None,
              frame_index: int | None = None, video_time_s: float | None = None, game_clock: str | None = None,
              team_in_possession: str | None = None) -> FrameResult:
        t0 = time.time()
        dets = self.det(bgr)
        persons = [d for d in dets if d.cls == PERSON and d.score >= PERSON_MIN]
        balls = sorted([d for d in dets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score)
        c = cal.calibrate(bgr, boxes=[(d.x0, d.y0, d.x1, d.y1) for d in persons])
        if c.H is None or c.confidence < cal.CALIBRATION_THRESHOLD:
            return FrameResult(None, f"not calibrated: {c.reason or 'low confidence'} ({c.confidence:.2f})",
                               len(persons), compute_s=time.time() - t0)
        feet = c.to_pitch([d.foot for d in persons]) if persons else np.zeros((0, 2))
        on = [(d, xy) for d, xy in zip(persons, feet) if -MARGIN_M <= xy[0] <= L + MARGIN_M and -MARGIN_M <= xy[1] <= W + MARGIN_M]
        if persons and len(on) < 0.7 * len(persons):
            return FrameResult(None, f"calibration rejected: {len(persons) - len(on)} of {len(persons)} players would stand off the pitch",
                               len(persons), compute_s=time.time() - t0)
        why = collapsed(np.array([xy for _, xy in on]).reshape(-1, 2))
        if why:
            return FrameResult(None, f"calibration rejected: {why}", len(persons), compute_s=time.time() - t0)
        kit = teams.assign(bgr, [d for d, _ in on], self.kits)
        players, unknown, jr, boxes = [], 0, 0, []
        for (d, xy), (team, _) in zip(on, kit):
            if team == "unknown":
                unknown += 1
                continue
            if team == "referee":
                continue
            num, _ = jersey.read_number(bgr, d)
            jr += num is not None
            conf = round(min(d.score, c.confidence), 3)
            if conf < CONFIDENCE_THRESHOLD:
                continue
            players.append(Player(team=team, x=float(np.clip(xy[0], 0, L)), y=float(np.clip(xy[1], 0, W)), jersey=num,
                                  confidence=conf, role="outfield"))
            boxes.append([round(float(v), 1) for v in (d.x0, d.y0, d.x1, d.y1)])
        ball = None
        if balls:
            bxy = c.to_pitch([balls[0].foot])[0]
            if 0 <= bxy[0] <= L and 0 <= bxy[1] <= W:
                ball = Ball(float(bxy[0]), float(bxy[1]), None, round(min(balls[0].score, c.confidence), 3))
        kf = KeyFrame(match_id=match_id, period=period, source="auto_video", players=players, ball=ball,
                      video_file=video_file, video_frame_index=frame_index, video_time_s=video_time_s,
                      game_clock=game_clock, attacking_direction="right", confidence="estimated",
                      team_in_possession=team_in_possession, homography=c.H.tolist(),
                      calibration_confidence=round(c.confidence, 3),
                      n_not_placed=len(persons) - len(players),
                      notes=SOURCE_LABEL,
                      extra={"goal_in_view": "x = 105", "detector": "YOLOX (Apache-2.0)",
                             "unknown_kit": unknown, "boxes": boxes}).validate()
        return FrameResult(kf, "ok", len(persons), len(players), unknown, ball is not None, jr, time.time() - t0)

    def clip(self, path: str, *, match_id: str, period: int, fps: float = 4.0, start_s: float = 0.0,
             end_s: float | None = None, team_in_possession: str | None = None) -> Report:
        cap = cv2.VideoCapture(path)
        vfps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        end_s = end_s if end_s is not None else n / vfps
        step = max(1, int(round(vfps / fps)))
        rep = Report()
        t_all = time.time()
        prev_hist = None
        for idx in range(int(start_s * vfps), int(end_s * vfps), step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = cap.read()
            if not ok:
                break
            r = self.frame(bgr, match_id=match_id, period=period, video_file=path.split("/")[-1], frame_index=idx,
                           video_time_s=round(idx / vfps, 3), team_in_possession=team_in_possession)
            # shot cut: a new camera angle breaks every chain (events never bridge a cut)
            hist = cv2.calcHist([cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > 0.35:
                if r.keyframe is not None:
                    r.keyframe.extra["after_cut"] = True
            prev_hist = hist
            rep.frames.append(r)
        rep.compute_s = time.time() - t_all
        _track([f.keyframe for f in rep.frames if f.keyframe is not None])
        return rep


    def scan(self, path: str, kfs: list, event, fps: float = 8.0) -> tuple[str, str]:
        """"Checked before receiving" for one reception: the receiver's head in the SCAN_WINDOW_S before
        the ball arrives, read again from the video at `fps` (the key frames alone are too far apart).

        The receiver is followed back from the reception frame by box overlap; the bearing to the ball is
        taken from the ball detection in each frame, else from the passer's position at the pass. The
        window stops at a camera cut. Returns ("yes" | "no" | "not visible", reason).
        """
        if self.pose is None:
            return "not visible", "no pose model installed"
        a, b = kfs[event.frames[0]], kfs[event.frames[1]]
        rb, pb = _box_of(b, event.to_track), _box_of(a, event.from_track)
        if rb is None or b.video_time_s is None:
            return "not visible", "receiver has no image box"
        passer_xy = ((pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2) if pb else None
        cap = cv2.VideoCapture(path)
        samples, box, prev_hist = [], rb, None
        t_end = b.video_time_s
        k = 0
        while True:
            dt = k / fps
            if dt > orientation.SCAN_WINDOW_S:
                break
            cap.set(cv2.CAP_PROP_POS_MSEC, (t_end - dt) * 1000)
            ok, bgr = cap.read()
            if not ok:
                break
            hist = cv2.calcHist([cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > 0.35:
                break
            prev_hist = hist
            dets = self.det(bgr)
            persons = [d for d in dets if d.cls == PERSON and d.score >= PERSON_MIN]
            nb = _follow(box, persons)
            if nb is None:
                break
            box = (nb.x0, nb.y0, nb.x1, nb.y1)
            yaw, h = None, nb.y1 - nb.y0
            head = ((nb.x0 + nb.x1) / 2, nb.y0 + 0.1 * h)
            if h >= orientation.MIN_HEIGHT_PX:
                yaw = orientation.head_yaw(self.pose.keypoints(bgr, box))
            balls = sorted([d for d in dets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score)
            target = ((balls[0].x0 + balls[0].x1) / 2, (balls[0].y0 + balls[0].y1) / 2) if balls else passer_xy
            brg = orientation.bearing(head, target) if target else None
            samples.append((dt, yaw, h, brg))
            k += 1
        verdict, why = orientation.checked_before_receiving(samples)
        if verdict == "not visible" and samples and max(s[2] for s in samples) < orientation.MIN_HEIGHT_PX:
            why += f"; receiver at most {max(s[2] for s in samples):.0f} px tall (needs {orientation.MIN_HEIGHT_PX})"
        return verdict, why


def _box_of(kf, track):
    boxes = kf.extra.get("boxes") or []
    for p, bx in zip(kf.players, boxes):
        if track is not None and p.name == track:
            return bx
    return None


def _follow(box, persons):
    """The detection that best continues `box` (highest overlap, at least 0.3), or None."""
    x0, y0, x1, y1 = box
    best, bi = None, 0.3
    for d in persons:
        ix = max(0, min(x1, d.x1) - max(x0, d.x0))
        iy = max(0, min(y1, d.y1) - max(y0, d.y0))
        inter = ix * iy
        u = (x1 - x0) * (y1 - y0) + (d.x1 - d.x0) * (d.y1 - d.y0) - inter
        if u > 0 and inter / u > bi:
            best, bi = d, inter / u
    return best


def _track(frames, max_jump_m: float = 4.0):
    """Give each player a track id across consecutive frames (nearest same-team player within max_jump_m)."""
    nxt = 0
    prev = []
    for kf in frames:
        if kf.extra.get("after_cut"):
            prev = []
        used = set()
        for p in kf.players:
            best, bd = None, max_jump_m
            for q in prev:
                if q.team != p.team or id(q) in used:
                    continue
                d = math.hypot(p.x - q.x, p.y - q.y)
                if d < bd:
                    best, bd = q, d
            if best is not None:
                p.name = best.name
                used.add(id(best))
            else:
                p.name = f"t{nxt}"
                nxt += 1
        prev = kf.players
