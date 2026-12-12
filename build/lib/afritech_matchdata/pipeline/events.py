"""Passes, receptions, carries, cutbacks and corners from the ball path and possession changes.

Input: automatic KeyFrames in time order (video_time_s set), players carrying a track id in
Player.name ("t<id>") when the tracker assigned one. Possession at a frame = the nearest visible
player within POSSESSION_RADIUS_M of the ball. A possession lasts while the same track keeps it.

    pass       possession moves from one player to a team-mate, ball travels >= MIN_PASS_M
    reception  the frame where the new team-mate first has the ball (one per completed pass)
    carry      one player keeps the ball while it moves >= MIN_CARRY_M
    cutback    a pass that starts within 6 m of the byline, wide of the six-yard box, and travels
               back towards the penalty spot (ends at least 2 m further from the byline, inside the box)
    corner     the ball still within 2 m of a corner arc for >= 0.8 s, then played

Frames without a detected ball break the chain: nothing is bridged or interpolated across a gap
longer than MAX_GAP_S. Each event's confidence is the lowest confidence of the frames it uses.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import PITCH_LENGTH as L, PITCH_WIDTH as W
from ..pitch import BOX_DEPTH, BOX_HALF, SIX_HALF

POSSESSION_RADIUS_M = 1.8
MIN_PASS_M = 5.0
MIN_CARRY_M = 5.0
MAX_GAP_S = 0.6


@dataclass
class Event:
    kind: str
    t0: float
    t1: float
    team: str | None
    start: tuple[float, float]
    end: tuple[float, float]
    from_track: str | None = None
    to_track: str | None = None
    confidence: float = 0.0
    frames: list[int] = field(default_factory=list)   # indexes into the frame list


def _poss(kf):
    if kf.ball is None:
        return None
    best, bd = None, POSSESSION_RADIUS_M
    for p in kf.players:
        if p.team in ("unknown", "referee"):
            continue
        d = math.hypot(p.x - kf.ball.x, p.y - kf.ball.y)
        if d <= bd:
            best, bd = p, d
    return best


def _conf(kf):
    vals = [kf.calibration_confidence or 0.0]
    if kf.ball and kf.ball.confidence is not None:
        vals.append(kf.ball.confidence)
    return min(vals)


def detect(frames) -> list[Event]:
    seq = []   # (index, time, possessor, ball, conf)
    for i, kf in enumerate(frames):
        if kf.ball is None or kf.video_time_s is None:
            seq.append(None)
            continue
        seq.append((i, kf.video_time_s, _poss(kf), (kf.ball.x, kf.ball.y), _conf(kf)))
    events: list[Event] = []
    # corners first: ball still near a corner arc
    still = []
    for s in seq:
        if s is None:
            still = []
            continue
        bx, by = s[3]
        near = any(math.hypot(bx - cx, by - cy) <= 2.0 for cx in (0, L) for cy in (0, W))
        if near:
            still.append(s)
        else:
            if still and still[-1][1] - still[0][1] >= 0.8:
                events.append(Event("corner", still[0][1], s[1], still[0][2].team if still[0][2] else None,
                                    still[0][3], s[3], confidence=min(x[4] for x in still + [s]),
                                    frames=[x[0] for x in still] + [s[0]]))
            still = []
    # possession runs
    runs = []   # [track, team, first s, last s, all s]
    prev = None
    for s in seq:
        if s is None:
            prev = None
            continue
        if prev is not None and s[1] - prev[1] > MAX_GAP_S:
            runs.append(None)   # gap: break the chain
        prev = s
        p = s[2]
        if p is None:
            continue
        tid = p.name or f"{p.team}#{p.jersey}"
        if runs and runs[-1] is not None and runs[-1][0] == tid:
            runs[-1][3] = s
            runs[-1][4].append(s)
        else:
            runs.append([tid, p.team, s, s, [s]])
    for r in runs:
        if r is None:
            continue
        d = math.hypot(r[3][3][0] - r[2][3][0], r[3][3][1] - r[2][3][1])
        if d >= MIN_CARRY_M:
            events.append(Event("carry", r[2][1], r[3][1], r[1], r[2][3], r[3][3], r[0], r[0],
                                min(x[4] for x in r[4]), [x[0] for x in r[4]]))
    for a, b in zip(runs, runs[1:]):
        if a is None or b is None or a[0] == b[0]:
            continue
        start, end = a[3][3], b[2][3]
        dist = math.hypot(end[0] - start[0], end[1] - start[1])
        if dist < MIN_PASS_M:
            continue
        conf = min(a[3][4], b[2][4])
        if a[1] == b[1]:
            events.append(Event("pass", a[3][1], b[2][1], a[1], start, end, a[0], b[0], conf, [a[3][0], b[2][0]]))
            events.append(Event("reception", b[2][1], b[2][1], b[1], end, end, a[0], b[0], conf, [b[2][0]]))
            if _is_cutback(start, end):
                events.append(Event("cutback", a[3][1], b[2][1], a[1], start, end, a[0], b[0], conf,
                                    [a[3][0], b[2][0]]))
        else:
            events.append(Event("pass", a[3][1], b[2][1], a[1], start, end, a[0], None, conf, [a[3][0]]))
    events.sort(key=lambda e: e.t0)
    return events


def _is_cutback(start, end) -> bool:
    """Either goal: start within 6 m of a byline and wide of the six-yard box, end back towards the spot."""
    for goal_x in (L, 0.0):
        sd = abs(goal_x - start[0])
        ed = abs(goal_x - end[0])
        if sd <= 6 and abs(start[1] - W / 2) > SIX_HALF and ed >= sd + 2 and ed <= BOX_DEPTH \
                and abs(end[1] - W / 2) <= BOX_HALF:
            return True
    return False
