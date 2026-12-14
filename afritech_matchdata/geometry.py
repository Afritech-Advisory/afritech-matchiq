"""Geometric reads from one KeyFrame (or a start/end pair).

All functions work on frames normalised so the team in possession attacks towards x = 105
(KeyFrame.normalised()). Referees are never counted. Positions that were not placed are
absent from the frame, so every count is "of the players we could see".
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import PITCH_LENGTH as L, PITCH_WIDTH as W
from .keyframe import Ball, KeyFrame, Player
from .pitch import HALF_SPACE_BANDS


class GeometryError(ValueError):
    pass


def _ball_xy(ball) -> tuple[float, float]:
    if ball is None:
        raise GeometryError("the ball was not detected in this frame, so this read is not available")
    if isinstance(ball, Ball):
        return ball.x, ball.y
    return float(ball[0]), float(ball[1])


def _goal_side(players: list[Player], ball_x: float) -> set[int]:
    """Indexes of players goal-side of the ball (between the ball and the goal being attacked)."""
    return {i for i, p in enumerate(players) if p.x > ball_x}


def players_bypassed(start_frame: KeyFrame, end_frame: KeyFrame | None = None, team: str | None = None,
                     end_ball=None, outfield_only: bool = False, deepest: int | None = None) -> int:
    """Opponents bypassed by an action, per Hudl Statsbomb's published "Players Bypassed" definition.

    Opponents goal-side of the ball at the start are counted; those no longer goal-side of the
    ball at the end are bypassed. Backward actions (ball ends no nearer the goal) count 0.

    start_frame  frame at the start of the action; team = the team on the ball (defaults to
                 start_frame.team_in_possession).
    end_frame    frame at the end; opponent positions are taken from it when given. With a single
                 freeze frame (StatsBomb 360), pass end_ball=(x, y) and the opponents are held
                 where they stood at the start, which is how the published 360 metric is built.
    deepest      only the N deepest outfield opponents (defenders_bypassed uses 5).
    """
    team = team or start_frame.team_in_possession
    if team is None:
        raise GeometryError("say which team is on the ball")
    s = start_frame.normalised()
    sx, _ = _ball_xy(s.ball)
    if end_frame is not None:
        e = end_frame.normalised()
        ex, _ = _ball_xy(e.ball if end_ball is None else end_ball)
    else:
        e = s
        if end_ball is None:
            raise GeometryError("give end_frame or end_ball")
        ex, _ = _ball_xy(end_ball)
        if start_frame.attacking_direction == "left":
            ex = L - ex
    if ex <= sx:
        return 0
    opp_s = s.opponents_of(team, outfield_only=outfield_only or deepest is not None)
    if deepest is not None:
        opp_s = sorted(opp_s, key=lambda p: -p.x)[:deepest]
    before = [p for p in opp_s if p.x > sx]
    if end_frame is None:
        return sum(1 for p in before if not p.x > ex)
    # match opponents across frames by jersey when both are known, else by nearest position
    opp_e = e.opponents_of(team, outfield_only=outfield_only or deepest is not None)
    n = 0
    for p in before:
        q = None
        if p.jersey is not None:
            q = next((o for o in opp_e if o.jersey == p.jersey and o.team == p.team), None)
        if q is None and opp_e:
            q = min(opp_e, key=lambda o: (o.x - p.x) ** 2 + (o.y - p.y) ** 2)
        if q is None:
            continue  # not visible at the end: not counted either way
        if not q.x > ex:
            n += 1
    return n


def defenders_bypassed(start_frame: KeyFrame, end_frame: KeyFrame | None = None, team: str | None = None,
                       end_ball=None) -> int:
    """Players bypassed among the five deepest outfield opponents."""
    return players_bypassed(start_frame, end_frame, team, end_ball=end_ball, deepest=5)


@dataclass
class Line:
    players: list[Player]
    x: float          # mean depth, metres from the attacking team's own goal line (normalised frame)
    width: float      # distance between the two widest players of the line


def line_heights(frame: KeyFrame, team: str, n_lines: int = 3) -> list[Line]:
    """Split a team's visible outfield players into lines (deepest first) at the largest gaps in depth.

    For the team out of possession "deepest" means nearest its own goal (largest x in the
    normalised frame); for the team in possession, nearest its own goal (smallest x).
    """
    f = frame.normalised()
    ps = [p for p in f.team(team, outfield_only=True)]
    if len(ps) < n_lines:
        raise GeometryError(f"only {len(ps)} outfield players of {team} visible: not enough for {n_lines} lines")
    defending = team != f.team_in_possession
    ps.sort(key=lambda p: -p.x if defending else p.x)
    xs = np.array([p.x for p in ps])
    gaps = np.abs(np.diff(xs))
    cuts = sorted(np.argsort(gaps)[::-1][: n_lines - 1] + 1)
    groups = np.split(np.arange(len(ps)), cuts)
    lines = []
    for g in groups:
        members = [ps[i] for i in g]
        ys = [p.y for p in members]
        lines.append(Line(members, float(np.mean([p.x for p in members])), float(max(ys) - min(ys))))
    return lines


def distances_between_lines(lines: list[Line]) -> list[float]:
    return [round(abs(b.x - a.x), 1) for a, b in zip(lines, lines[1:])]


def half_space_occupancy(frame: KeyFrame, team: str, final_third_only: bool = False) -> dict[str, int]:
    """Visible players of `team` standing in each half-space (between the box edge and the six-yard edge)."""
    f = frame.normalised()
    ps = f.team(team)
    if final_third_only:
        ps = [p for p in ps if p.x >= 2 * L / 3]
    (r0, r1), (l0, l1) = HALF_SPACE_BANDS   # y grows to the attacking team's left
    return {"right_half_space": sum(1 for p in ps if r0 <= p.y <= r1),
            "left_half_space": sum(1 for p in ps if l0 <= p.y <= l1)}


def reach_map(frame: KeyFrame, cell: float = 1.0, reaction_s: float = 0.7, max_speed: float = 5.0,
              contested_s: float = 0.3):
    """Time-to-intercept reach map (Spearman 2018 simplified to arrival times).

    For each grid cell: the earliest time any visible player of each team can arrive, with a
    reaction time, then running at max_speed from the position projected along the player's
    velocity (when velocity is known). Returns (xs, ys, t_poss, t_def, owner) where owner is
    +1 for the team in possession, -1 for the defending team, 0 when the gap is under
    contested_s. Players off camera are absent, so cells they would own are not credited.
    """
    f = frame.normalised()
    att = f.team_in_possession
    if att is None:
        raise GeometryError("reach_map needs team_in_possession")
    xs = np.arange(cell / 2, L, cell)
    ys = np.arange(cell / 2, W, cell)
    gx, gy = np.meshgrid(xs, ys)

    def team_t(ps):
        if not ps:
            return np.full(gx.shape, np.inf)
        ts = []
        for p in ps:
            px = p.x + (p.vx or 0.0) * reaction_s
            py = p.y + (p.vy or 0.0) * reaction_s
            ts.append(reaction_s + np.hypot(gx - px, gy - py) / max_speed)
        return np.min(ts, axis=0)

    tp = team_t(f.team(att))
    td = team_t(f.opponents_of(att))
    owner = np.where(np.abs(tp - td) < contested_s, 0, np.where(tp < td, 1, -1))
    return xs, ys, tp, td, owner


def in_box(x: float, y: float) -> bool:
    from .pitch import BOX_DEPTH, BOX_HALF
    return x >= L - BOX_DEPTH and abs(y - W / 2) <= BOX_HALF


def cutback_available(frame: KeyFrame, team: str | None = None, max_pass: float = 20.0) -> bool | None:
    """A cutback is available when the ball is in the attacking third close to the byline
    (within 12 m of it and wide of the six-yard box) and a team-mate stands in the zone between the
    penalty spot and the six-yard line (x 94 to 99.5, inside the box width), goal-side of no more
    than one opponent along the pass line. Returns None when the ball was not detected."""
    f = frame.normalised()
    team = team or f.team_in_possession
    if f.ball is None:
        return None
    bx, by = f.ball.x, f.ball.y
    from .pitch import SIX_HALF, BOX_HALF
    if not (bx >= L - 12 and abs(by - W / 2) > SIX_HALF - 1):
        return False
    mates = [p for p in f.team(team) if not p.actor and L - 11 <= p.x <= L - 5.5 and abs(p.y - W / 2) <= BOX_HALF]
    for m in mates:
        if np.hypot(m.x - bx, m.y - by) > max_pass:
            continue
        blockers = 0
        for o in f.opponents_of(team):
            # distance from opponent to the pass segment
            a = np.array([bx, by]); b = np.array([m.x, m.y]); c = np.array([o.x, o.y])
            t = np.clip(np.dot(c - a, b - a) / max(np.dot(b - a, b - a), 1e-9), 0, 1)
            if np.linalg.norm(a + t * (b - a) - c) < 1.5:
                blockers += 1
        if blockers <= 1:
            return True
    return False


def lines_broken(start_frame: KeyFrame, end_ball, team: str | None = None) -> list[str] | None:
    """Which of the opponents' three lines (back, midfield, front) an action took the ball past.

    The defending team's visible outfield players are split into three lines (line_heights); a line is
    broken when the ball starts short of its mean depth and ends beyond it. Opponents are held where they
    stood at the start (one freeze frame), as players_bypassed does with end_ball. Returns the names of the
    broken lines, or None when fewer than 3 outfield opponents are visible (no lines to read)."""
    team = team or start_frame.team_in_possession
    if team is None:
        raise GeometryError("say which team is on the ball")
    f = start_frame.normalised()
    sx, _ = _ball_xy(f.ball)
    ex, _ = _ball_xy(end_ball)
    if start_frame.attacking_direction == "left":
        ex = L - ex
    opp = sorted({p.team for p in f.players if p.team != team and p.team != "referee"})
    if not opp:
        return None
    try:
        lines = line_heights(f, opp[0], 3)
    except GeometryError:
        return None
    names = ("back", "midfield", "front")
    return [n for n, ln in zip(names, lines) if sx < ln.x <= ex]
