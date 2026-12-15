"""Fixed panorama camera and its broadcast view: the parts that run without model weights or footage."""
import os
import shutil
import subprocess

import cv2
import numpy as np
import pytest

from afritech_matchdata import PITCH_LENGTH as L, PITCH_WIDTH as W
from afritech_matchdata.pipeline import fixed, panorama
from afritech_matchdata.pitch import BOX_DEPTH

# a side-on camera 8 m up, 12 m back from the near touchline of a 100 x 64 pitch, in work pixels
PARAMS = np.array([50.0, -12.0, 8.0, 0.0, 20.0, 0.0, 600.0, 700.0, 960.0, 120.0, 0.0, 100.0, 64.0])


def calibration(length=100.0, width=64.0):
    return panorama.PanoramaCalibration(PARAMS.copy(), 0.9, 2.0, "", {}, np.zeros((2, panorama.N_MONO)),
                                        (400, 1920), length, width)


def test_markings_cover_the_pitch():
    pts, tan = panorama.markings(100.0, 64.0, 0.5, tangents=True)
    assert pts[:, 0].min() == pytest.approx(0) and pts[:, 0].max() == pytest.approx(100)
    assert pts[:, 1].min() == pytest.approx(0, abs=1e-9) and pts[:, 1].max() == pytest.approx(64)
    assert np.allclose(np.linalg.norm(tan, axis=1), 1.0)


def test_pitch_to_image_and_back():
    cal = calibration()
    probe = np.array([[11.0, 32.0], [50.0, 10.0], [88.5, 50.0], [5.0, 60.0]])
    img = cal.to_image(probe)
    assert np.isfinite(img).all()
    assert np.abs(cal.to_pitch(img) - probe).max() < 0.15


def test_calibration_round_trips_through_a_dict():
    cal = calibration()
    back = panorama.PanoramaCalibration.from_dict(cal.as_dict())
    probe = np.array([[30.0, 20.0], [70.0, 44.0]])
    assert np.allclose(back.to_image(probe), cal.to_image(probe))
    assert (back.length, back.width) == (100.0, 64.0)


def test_no_markings_no_calibration():
    c = panorama.calibrate(np.full((400, 1920, 3), (50, 140, 60), np.uint8))
    assert not c.ok and c.params is None


def test_normalise_keeps_penalty_areas_exact():
    xy = np.array([[0.0, 0.0], [BOX_DEPTH, 32.0], [100.0 - BOX_DEPTH, 32.0], [100.0, 64.0], [50.0, 32.0]])
    out = fixed.normalise(xy, 100.0, 64.0, attacked_goal_left=False)
    assert np.allclose(out[:, 0], [0, BOX_DEPTH, L - BOX_DEPTH, L, L / 2])
    assert np.allclose(out[:, 1], [0, W / 2, W / 2, W, W / 2])
    flipped = fixed.normalise(xy, 100.0, 64.0, attacked_goal_left=True)
    assert np.allclose(flipped, np.stack([L - out[:, 0], W - out[:, 1]], 1))


def broadcast_view(H_img2pitch, length=100.0, width=64.0):
    """A broadcast-like frame of the pitch drawn through a known homography: thick near lines, thin far ones."""
    im = np.zeros((1080, 1920, 3), np.uint8)
    im[:] = (50, 140, 60)
    rng = np.random.default_rng(1)
    im = np.clip(im.astype(int) + rng.integers(-12, 12, im.shape), 0, 255).astype(np.uint8)   # turf texture
    Hi = np.linalg.inv(H_img2pitch)
    pts = cv2.perspectiveTransform(panorama.markings(length, width, 0.1).reshape(-1, 1, 2), Hi).reshape(-1, 2)
    for a, b in zip(pts[:-1], pts[1:]):
        if np.hypot(*(a - b)) < 30 and (0 <= a).all() and a[0] < 1920 and a[1] < 1080:
            cv2.line(im, tuple(a.astype(int)), tuple(b.astype(int)), (235, 235, 235), 3 if a[1] < 600 else 9,
                     cv2.LINE_AA)
    return im


def test_line_snap_recovers_a_known_view():
    # the right-hand penalty area seen from the side, as a broadcast cut would show it
    pitch = np.array([[70.0, 0.0], [100.0, 0.0], [100.0, 64.0], [70.0, 64.0]])
    img = np.array([[150.0, 1000.0], [1850.0, 900.0], [1500.0, 150.0], [500.0, 180.0]])
    H_true, _ = cv2.findHomography(img, pitch)
    im = broadcast_view(H_true)
    view = fixed.BroadcastView(calibration())
    # a starting guess 10 to 20 px off near the box, as the panorama match gave on real footage
    shift = np.array([[1, 0, 0.3], [0, 1, -0.25], [0, 0, 1.0]])
    H, detail = view.snap(shift @ H_true, im)
    assert H is not None, detail
    probe = np.array([[88.5, 32.0], [100.0, 32.0], [94.5, 20.0]])
    u = cv2.perspectiveTransform(probe.reshape(-1, 1, 2), np.linalg.inv(H_true)).reshape(-1, 2)
    back = cv2.perspectiveTransform(u.reshape(-1, 1, 2), H).reshape(-1, 2)
    assert np.abs(back - probe).max() < 0.35
    assert detail["line_error_m"] < 0.2


def test_line_snap_refuses_a_frame_with_no_lines():
    view = fixed.BroadcastView(calibration())
    H, why = view.snap(np.eye(3), np.full((1080, 1920, 3), (50, 140, 60), np.uint8))
    assert H is None and "white-line" in why


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_audio_offset_finds_a_known_delay(tmp_path):
    from scipy.io import wavfile
    rate = 8000
    rng = np.random.default_rng(0)
    env = np.repeat(rng.random(400) ** 4, rate // 10)              # 40 s of bursts: whistles, shouts, kicks
    sound = (rng.standard_normal(len(env)) * env * 8000).astype(np.int16)
    delay = 3.4                                                    # the second file starts 3.4 s later in the match
    a, b = tmp_path / "broadcast.wav", tmp_path / "panorama.wav"
    wavfile.write(a, rate, sound[: 30 * rate])
    wavfile.write(b, rate, sound[int(delay * rate):])
    off, strength = fixed.audio_offset(str(a), str(b), piece_s=20)
    assert off == pytest.approx(-delay, abs=0.02)
    assert strength > 0.5


def test_alignment_pairs_feet_seen_by_both_views():
    rng = np.random.default_rng(3)
    pano = rng.uniform([0, 0], [40, 68], (18, 2))
    # the broadcast sees 12 of them, 2.5 m off and slightly scaled, plus two people the panorama missed
    seen = pano[:12] * 0.97 + np.array([-2.0, 1.5]) + rng.normal(0, 0.3, (12, 2))
    broadcast = np.vstack([seen, [[60.0, 10.0], [65.0, 50.0]]])
    A, gap = fixed._align(broadcast, pano)
    assert A is not None and 1.5 < gap < 4.0
    moved = broadcast @ A[:, :2].T + A[:, 2]
    assert np.median(np.hypot(*(moved[:12] - pano[:12]).T)) < 0.6


def test_alignment_refuses_unrelated_feet():
    rng = np.random.default_rng(4)
    A, _ = fixed._align(rng.uniform(0, 105, (3, 2)), rng.uniform(0, 105, (15, 2)))
    assert A is None


def test_camera_move_between_two_frames():
    rng = np.random.default_rng(5)
    tex = cv2.GaussianBlur((rng.random((1080, 1920)) * 255).astype(np.uint8), (0, 0), 3)
    prev = cv2.cvtColor(cv2.normalize(tex, None, 0, 255, cv2.NORM_MINMAX), cv2.COLOR_GRAY2BGR)
    T = np.array([[1.0, 0, -24.0], [0, 1, 10.0], [0, 0, 1]])          # the camera pans: content moves left
    cur = cv2.warpPerspective(prev, T, (1920, 1080), borderMode=cv2.BORDER_REFLECT)
    view = fixed.BroadcastView(calibration())
    G, n = view.step(view.step_features(prev), view.step_features(cur))
    assert G is not None and n >= fixed.STEP_MIN_INLIERS
    p = np.array([[960.0, 540.0], [300.0, 800.0]])
    assert np.abs(fixed._apply(G, p) - fixed._apply(np.linalg.inv(T), p)).max() < 1.0


def test_follow_carries_a_fit_through_a_pan_and_stops_at_a_cut():
    view = fixed.BroadcastView(calibration())
    H0 = np.array([[0.05, 0, 0], [0, 0.05, 0], [0, 0, 1.0]])
    pan = np.array([[1.0, 0, 30.0], [0, 1, 0], [0, 0, 1]])             # this frame's pixels -> previous frame's
    views = [dict(H=H0, detail={"line_error_m": 0.1}, G=None, line_pts=None, shape=(1080, 1920), view=view)]
    views += [dict(H=None, detail={"reason": "x"}, G=pan, line_pts=None, shape=(1080, 1920), view=view) for _ in range(8)]
    views[5]["G"] = None                                                # a cut before frame 5
    fixed.follow(views)
    assert [v["detail"].get("followed_steps") for v in views[1:5]] == [1, 2, 3, 4]
    assert np.allclose(views[3]["H"], H0 @ pan @ pan @ pan)
    assert all(v["H"] is None for v in views[5:])


def test_follow_gives_up_after_the_step_limit():
    view = fixed.BroadcastView(calibration())
    n = fixed.FOLLOW_MAX_STEPS + 3
    views = [dict(H=np.eye(3), detail={}, G=None, line_pts=None, shape=(1080, 1920), view=view)]
    views += [dict(H=None, detail={}, G=np.eye(3), line_pts=None, shape=(1080, 1920), view=view) for _ in range(n)]
    fixed.follow(views)
    assert sum(v["H"] is not None for v in views[1:]) == fixed.FOLLOW_MAX_STEPS


def test_ground_correction_learns_a_local_shift_and_fades_away_from_it():
    rng = np.random.default_rng(6)
    g = fixed.GroundCorrection()
    shift = np.array([1.2, -0.8])
    for frame in range(10):                                             # the panorama is out near one goal
        pano = rng.uniform([0, 20], [16, 48], (60, 2))
        g.add(pano, pano + shift + rng.normal(0, 0.4, (60, 2)), f"f{frame}")
    near = g(np.array([[8.0, 34.0]]))[0]
    assert np.abs(near - shift).max() < 0.2
    assert np.abs(g(np.array([[80.0, 34.0]]))[0]).max() < 0.01
    c = g.check()
    assert c["panorama_error_after_m_held_out"] < 0.7 < c["panorama_error_before_m"]
    back = fixed.GroundCorrection.from_dict(g.as_dict())
    assert np.allclose(back(np.array([[8.0, 34.0]])), g(np.array([[8.0, 34.0]])), atol=0.02)
