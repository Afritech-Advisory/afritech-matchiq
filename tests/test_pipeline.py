"""Automatic pipeline parts that run without model weights (detector weights are tested in the worked example)."""
import cv2
import numpy as np

from afritech_matchdata import PITCH_LENGTH as L, PITCH_WIDTH as W
from afritech_matchdata.keyframe import Ball, KeyFrame, Player
from afritech_matchdata.pipeline import calibrate as cal
from afritech_matchdata.pipeline import events, jersey, orientation, teams
from afritech_matchdata.pipeline.detect import Detection


def synthetic_view():
    """A broadcast-like view of the right-hand penalty area, drawn through a known homography."""
    world = np.array([[L - 30, 0], [L, 0], [L, W], [L - 30, W]], float)
    img_pts = np.array([[40, 340], [610, 300], [470, 95], [150, 110]], float)
    Hw2i, _ = cv2.findHomography(world, img_pts)
    im = np.zeros((360, 640, 3), np.uint8)
    im[:] = (50, 140, 60)
    im[:60] = (40, 40, 40)   # stands
    pts = cv2.perspectiveTransform(cal.MODEL_PTS.reshape(-1, 1, 2), Hw2i).reshape(-1, 2)
    for a, b in zip(pts[:-1], pts[1:]):
        if np.hypot(*(a - b)) < 20:
            cv2.line(im, tuple(a.astype(int)), tuple(b.astype(int)), (235, 235, 235), 2, cv2.LINE_AA)
    return im, Hw2i


def test_calibration_recovers_known_homography():
    im, Hw2i = synthetic_view()
    c = cal.calibrate(im)
    assert c.H is not None and c.confidence >= cal.CALIBRATION_THRESHOLD, c.reason
    probe = np.array([[L - 11, W / 2], [L - 16.5, W / 2 - 20.16], [L, W / 2]], float)
    img = cv2.perspectiveTransform(probe.reshape(-1, 1, 2), Hw2i).reshape(-1, 2)
    back = c.to_pitch(img)
    assert np.abs(back - probe).max() < 1.0


def test_no_pitch_no_coordinates():
    c = cal.calibrate(np.full((360, 640, 3), 30, np.uint8))
    assert c.H is None and c.confidence == 0.0


def test_team_split_by_kit():
    im = np.zeros((200, 200, 3), np.uint8)
    im[:] = (50, 140, 60)
    dets = []
    for i, col in enumerate([(235, 235, 235), (170, 70, 20), (240, 240, 240), (160, 60, 30), (30, 130, 245)]):
        x = 10 + i * 38
        im[50:110, x:x + 20] = col
        dets.append(Detection(x, 40, x + 20, 120, 0.9, 0))
    got = [t for t, _ in teams.assign(im, dets, {"White": "white", "Blue": "blue", "referee": "orange"})]
    assert got == ["White", "Blue", "White", "Blue", "referee"]


def test_jersey_left_blank_when_small():
    n, why = jersey.read_number(np.zeros((50, 50, 3), np.uint8), Detection(0, 0, 10, 30, 0.9, 0))
    assert n is None and "too small" in why


def test_checked_before_receiving():
    ball = 0.0
    yes = [(1.4, 0, 100), (1.0, 90, 100), (0.6, 120, 100), (0.2, 10, 100)]
    no = [(1.4, 0, 100), (1.0, 5, 100), (0.6, 10, 100), (0.2, 0, 100)]
    small = [(1.4, 0, 40), (1.0, 90, 40), (0.6, 120, 40), (0.2, 10, 40)]
    assert orientation.checked_before_receiving(yes, ball)[0] == "yes"
    assert orientation.checked_before_receiving(no, ball)[0] == "no"
    assert orientation.checked_before_receiving(small, ball)[0] == "not visible"
    kp = [(10, 10, 0.9), (0, 0, 0), (0, 0, 0), (0, 10, 0.9), (0, 10, 0.9)] + [(0, 0, 0)] * 12
    assert abs(orientation.head_yaw(kp)) < 1e-6


def _f(t, ball, players):
    return KeyFrame("m", 1, "auto_video", [Player(team, x, y, name=n, confidence=0.9) for team, x, y, n in players],
                    Ball(*ball, confidence=0.9) if ball else None, video_time_s=t, confidence="estimated",
                    calibration_confidence=0.9).validate()


def test_events_pass_reception_cutback_and_gap():
    fr = [_f(0.0, (101, 10), [("A", 101, 10, "t1"), ("A", 96, 30, "t2")]),
          _f(0.25, (101.5, 11), [("A", 101.5, 11, "t1"), ("A", 96, 30, "t2")]),
          _f(0.5, (99, 20), [("A", 101, 11, "t1"), ("A", 96, 30, "t2")]),
          _f(0.75, (96.2, 29.5), [("A", 101, 11, "t1"), ("A", 96, 30, "t2")])]
    ev = events.detect(fr)
    kinds = [e.kind for e in ev]
    assert "pass" in kinds and "reception" in kinds and "cutback" in kinds
    gap = fr[:2] + [_f(2.0, (96.2, 29.5), [("A", 96, 30, "t2")])]
    assert not any(e.kind == "pass" for e in events.detect(gap))     # never bridged across a gap


def test_collapsed_calibration_is_refused():
    import numpy as np
    from afritech_matchdata.pipeline.run import collapsed
    bunched = np.array([[105.0, 25.2 + i * 0.06] for i in range(17)])      # the 47' goalmouth frame, 12 Dec 2026
    assert collapsed(bunched) and "17 players" in collapsed(bunched)
    spread = np.array([[90 + i, 20 + 2 * i] for i in range(8)], dtype=float)
    assert collapsed(spread) is None
    assert collapsed(bunched[:4]) is None
