import pytest

from afritech_matchdata.geometry import (GeometryError, cutback_available, defenders_bypassed,
                                         distances_between_lines, half_space_occupancy, line_heights,
                                         players_bypassed, reach_map)
from afritech_matchdata.keyframe import Ball, KeyFrame, Player


def frame(ball=(40, 34), period=1, direction="right", opp=None, mates=None, jerseys=True):
    opp = opp if opp is not None else [(45, 10), (50, 30), (55, 40), (70, 20), (72, 34), (74, 48), (85, 30), (86, 40), (88, 50), (90, 15), (103, 34)]
    mates = mates if mates is not None else [(38, 30), (60, 34)]
    ps = [Player("B", x, y, jersey=(i + 1) if jerseys else None, role="GK" if i == len(opp) - 1 else "outfield") for i, (x, y) in enumerate(opp)]
    ps += [Player("A", x, y, jersey=(i + 2) if jerseys else None) for i, (x, y) in enumerate(mates)]
    return KeyFrame("t", period, "360", ps, Ball(*ball) if ball else None, attacking_direction=direction,
                    confidence="measured", team_in_possession="A").validate()


def test_bypassed_counts_opponents_passed():
    f = frame()
    assert players_bypassed(f, end_ball=(73, 34)) == 5      # 45, 50, 55, 70, 72 no longer goal-side


def test_backward_pass_counts_zero():
    f = frame()
    assert players_bypassed(f, end_ball=(30, 34)) == 0
    assert players_bypassed(f, end_ball=(40, 60)) == 0      # square pass: not forward


def test_with_end_frame_uses_end_positions():
    s = frame()
    e = frame(ball=(73, 34), opp=[(45, 10), (50, 30), (55, 40), (76, 20), (75, 34), (74, 48), (85, 30), (86, 40), (88, 50), (90, 15), (103, 34)])
    assert players_bypassed(s, e) == 3                       # 70 and 72 recovered goal-side


def test_blank_jerseys_match_by_position():
    s = frame(jerseys=False)
    e = frame(ball=(73, 34), jerseys=False)
    assert players_bypassed(s, e) == 5


def test_defenders_bypassed_only_five_deepest_outfield():
    f = frame()
    # deepest outfield: 90, 88, 86, 85, 74 -> only 74 is passed by a ball to 80
    assert defenders_bypassed(f, end_ball=(80, 34)) == 1
    assert players_bypassed(f, end_ball=(80, 34)) == 6


def test_extra_time_and_left_direction():
    f = frame(period=3)
    assert players_bypassed(f, end_ball=(73, 34)) == 5
    mirrored = KeyFrame("t", 4, "360", [Player(p.team, 105 - p.x, 68 - p.y, p.jersey, role=p.role) for p in f.players],
                        Ball(105 - 40, 34), attacking_direction="left", confidence="measured", team_in_possession="A").validate()
    assert players_bypassed(mirrored, end_ball=(105 - 73, 34)) == 5


def test_missing_ball_raises_clear_error():
    f = frame(ball=None)
    with pytest.raises(GeometryError, match="not detected"):
        players_bypassed(f, end_ball=(73, 34))
    assert cutback_available(f) is None


def test_lines_and_half_spaces():
    f = frame()
    lines = line_heights(f, "B")
    assert len(lines) == 3 and lines[0].x > lines[-1].x
    d = distances_between_lines(lines)
    assert all(v > 0 for v in d)
    hs = half_space_occupancy(f, "B")
    assert set(hs) == {"left_half_space", "right_half_space"}


def test_reach_map_shapes_and_owner():
    f = frame()
    xs, ys, tp, td, owner = reach_map(f, cell=5)
    assert owner.shape == (len(ys), len(xs))
    assert set(owner.ravel()) <= {-1, 0, 1}


def test_cutback():
    f = frame(ball=(102, 12), opp=[(103, 34)], mates=[(102, 12), (96, 30)])
    f.players[1].actor = True
    assert cutback_available(f) is True
    g = frame(ball=(60, 12), opp=[(103, 34)], mates=[(60, 12), (96, 30)])
    assert cutback_available(g) is False
