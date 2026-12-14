"""Key frames from a fixed panorama camera plus the broadcast view cut from it (for example Pixellot).

A panorama camera sees the whole pitch and never moves, so the pitch is fitted once per match
(pipeline.panorama) and every player is placed from the panorama. Players there are 15 to 40 px tall:
enough to place them and split the teams, not enough for a head turn or a shirt number. Those come
from the broadcast view (1080p, players up to 150 px tall).

Linking the two, with no person clicking anything:
1. Clock. The two streams are not on one clock (on the Pixellot match we tested, the same segment
   number was 144.7 s apart). `audio_offset` finds the offset by matching the sound of the two files.
2. Pitch. Each broadcast frame is a flat (pinhole) view of the pitch, so a homography maps it onto the
   pitch. The starting guess comes from image features matched to the panorama frame (SIFT, OpenCV,
   Apache-2.0) and the fitted panorama; the guess is then snapped onto the white lines of the broadcast
   frame. Tested on 18 Oct 2026 footage: median line error 0.08 m.
3. Following the view. Where a broadcast frame shows too few lines for its own fit (midfield), the
   fit of a neighbouring frame in the same shot is carried over by the camera move between the two
   frames (`step`), then snapped to whatever lines are in view. A carried fit that cannot be snapped
   is used for at most FOLLOW_MAX_STEPS frames.
4. Ground correction. The panorama fit can be a metre or more out near the goals. Ground points seen
   in both views (grass and line features, not players) give the panorama's error wherever the
   broadcast view has been; `GroundCorrection` smooths those errors into a correction for every
   panorama position. The check is held out: each point is predicted from other frames only.
5. Players. Broadcast players are placed with the homography and paired with the corrected panorama
   players within LINK_M metres. When too few pair up (a replay, a close-up), the frame is not used.

Pitch coordinates: the fitted pitch (its own length and width) is mapped to the package's 105 x 68 pitch
with both penalty areas kept exact, and turned so the goal attacked in the clip is at x = 105.
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

from .. import PITCH_LENGTH as L, PITCH_WIDTH as W, SOURCE_LABEL
from ..keyframe import CONFIDENCE_THRESHOLD, Ball, KeyFrame, Player
from ..pitch import BOX_DEPTH
from . import jersey, teams
from .detect import BALL, PERSON
from .calibrate import grass_mask
from .panorama import PanoramaCalibration, line_mask, markings
from .run import BALL_MIN, PERSON_MIN, FrameResult, Report, _track, collapsed

PANO_DETECT_SCALE = 2.0      # tiling for 15-40 px players; 3.0 finds a few more at 2.5x the time
PANO_MARGIN_M = 0.5          # panorama feet further off the pitch than this are bench, staff or crowd
MAX_PER_TEAM = 11            # more than this in one kit: the least confident are substitutes or staff
MIN_MATCHES = 25             # broadcast-to-panorama feature matches needed for a starting guess
LOCAL_K = 20                 # matches used for each mapped point (a local affine fit)
SNAP_RADII_PX = (12, 8, 5, 3)
SNAP_MIN_SHARE = 0.3         # share of the in-view markings that must sit on a white line
SNAP_MAX_MEDIAN_M = 0.8
LINK_M = 2.0                 # after the alignment (_align), feet closer than this are the same player
LIVE_SHARE = 0.4             # share of broadcast players that must pair up for the frame to count as live
MIN_LINKED = 5               # and at least this many
MIN_LINK_PX = 40             # broadcast boxes shorter than this are fragments or far-off people
STEP_WIDTH = 960             # frame-to-frame camera moves are measured at this width
STEP_MIN_INLIERS = 40
CUT_DISTANCE = 0.35          # colour-histogram distance between frames that marks a cut
FOLLOW_MAX_STEPS = 6         # frames a carried-over fit may go without snapping to lines
GROUND_MAX_LINE_ERR_M = 0.15  # only frames this well fitted give ground points
GROUND_MIN_SHARE = 0.35
GROUND_MAX_M = 6.0
GROUND_SIGMA_M = 4.0         # smoothing of the correction
GROUND_PRIOR = 5.0           # pulls the correction to zero where ground points are few
GROUND_OUTLIER_M = 3.0      # frames disagree by about 1.3 m at one spot; further than this is a bad frame


def audio_offset(hd_path: str, pano_path: str, piece_s: float = 60.0, rate: int = 8000) -> tuple[float, float]:
    """Seconds to add to a broadcast time to get the panorama time, and the match strength (0-1).

    Both files must have sound. Uses the ffmpeg command-line tool to decode (run, not linked)."""
    def env(path):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        x = np.abs(np.frombuffer(raw, np.int16).astype(float))
        hop = rate // 100
        e = x[:len(x) // hop * hop].reshape(-1, hop).mean(1)
        return (e - e.mean()) / (e.std() or 1.0)
    from scipy.signal import correlate
    a, b = env(hd_path), env(pano_path)
    s = a[:int(piece_s * 100)]
    c = correlate(b, s, mode="full") / len(s)
    k = int(np.argmax(c))
    return (k - (len(s) - 1)) / 100.0, float(c[k])


def _box_mask(shape, boxes, pad=3):
    m = np.full(shape[:2], 255, np.uint8)
    for (x0, y0, x1, y1) in boxes:
        m[max(0, int(y0) - pad):int(y1) + pad, max(0, int(x0) - pad):int(x1) + pad] = 0
    return m


class BroadcastView:
    """Broadcast frame -> fitted-pitch metres (a homography), started from the panorama, snapped to lines."""

    def __init__(self, cal: PanoramaCalibration, n_features: int = 4000):
        self.cal = cal
        self.sift = cv2.SIFT_create(nfeatures=n_features)
        self.step_sift = cv2.SIFT_create(nfeatures=2000)
        self.matcher = cv2.BFMatcher(cv2.NORM_L2)
        self.model = markings(cal.length, cal.width, 0.25)

    def _good(self, d1, d2):
        pairs = self.matcher.knnMatch(d1, d2, k=2)
        return [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]

    def match(self, hd_bgr, pano_bgr, overlay_boxes=()):
        """(broadcast points, panorama points) after RANSAC, or None."""
        g1 = cv2.cvtColor(hd_bgr, cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(pano_bgr, cv2.COLOR_BGR2GRAY)
        k1, d1 = self.sift.detectAndCompute(g1, _box_mask(g1.shape, overlay_boxes, 0))
        k2, d2 = self.sift.detectAndCompute(g2, None)
        if d1 is None or d2 is None or len(k1) < MIN_MATCHES or len(k2) < MIN_MATCHES:
            return None
        good = self._good(d1, d2)
        if len(good) < MIN_MATCHES:
            return None
        src = np.float32([k1[m.queryIdx].pt for m in good])
        dst = np.float32([k2[m.trainIdx].pt for m in good])
        # the panorama is curved, so one homography only sorts right matches from wrong ones
        H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 25.0)
        if H is None or inl.sum() < MIN_MATCHES:
            return None
        inl = inl.ravel().astype(bool)
        return src[inl], dst[inl]

    def _inside(self, xy, margin):
        with np.errstate(invalid="ignore"):
            return (np.isfinite(xy).all(1) & (xy[:, 0] >= -margin) & (xy[:, 0] <= self.cal.length + margin)
                    & (xy[:, 1] >= -margin) & (xy[:, 1] <= self.cal.width + margin))

    @staticmethod
    def _local(fit, pts):
        """Broadcast pixels -> panorama pixels by a local affine fit (NaN far from any match)."""
        src, dst = fit
        out = np.full((len(pts), 2), np.nan)
        for i, p in enumerate(pts):
            d = np.hypot(*(src - p).T)
            idx = np.argsort(d)[:LOCAL_K]
            if len(idx) < 6 or d[idx[-1]] > 600:
                continue
            A, _ = cv2.estimateAffine2D(src[idx], dst[idx], method=cv2.RANSAC, ransacReprojThreshold=6.0)
            if A is not None:
                out[i] = A @ np.r_[p, 1.0]
        return out

    def fit(self, hd_bgr, pano_bgr, overlay_boxes=(), player_boxes=(), line_pts=None):
        """(H mapping broadcast pixels to fitted-pitch metres, detail, feature matches) or
        (None, reason, matches or None)."""
        fit = self.match(hd_bgr, pano_bgr, overlay_boxes)
        if fit is None:
            return None, "too few feature matches with the panorama", None
        h, w = hd_bgr.shape[:2]
        # starting guess: grid points near the matches -> panorama -> pitch
        hull = cv2.convexHull(fit[0])
        gx, gy = np.meshgrid(np.arange(40, w, 40), np.arange(h // 10, h, 20))
        g = np.stack([gx.ravel(), gy.ravel()], 1).astype(float)
        g = g[[cv2.pointPolygonTest(hull, (float(x), float(y)), True) > -20 for x, y in g]]
        # only grass: houses and fences behind the far touchline are not on the ground
        grass = cv2.erode(grass_mask(hd_bgr), np.ones((25, 25), np.uint8))
        g = g[grass[g[:, 1].astype(int), g[:, 0].astype(int)] > 0] if len(g) else g
        xy = self.cal.to_pitch(self._local(fit, g) * 1.0) if len(g) else np.zeros((0, 2))
        ok = self._inside(xy, 1.0) if len(xy) else np.zeros(0, bool)
        if ok.sum() < 8:
            return None, "matches do not reach the pitch", fit
        H, _ = cv2.findHomography(g[ok], xy[ok], cv2.RANSAC, 1.0)
        if H is None:
            return None, "no starting guess", fit
        if line_pts is None:
            line_pts = self.line_points(hd_bgr, list(overlay_boxes) + list(player_boxes))
        H, detail = self.snap_points(H, line_pts, (h, w), int(len(fit[0])))
        return H, detail, fit

    @staticmethod
    def line_points(bgr, ignore_boxes=()):
        """White-line pixels of a broadcast frame (thin far lines and thick near lines), as (x, y)."""
        mask = line_mask(bgr) | line_mask(bgr, 41)
        mask &= _box_mask(mask.shape, ignore_boxes)
        ys, xs = np.nonzero(mask)
        return np.stack([xs, ys], 1).astype(np.int16)

    def snap(self, H, bgr, ignore_boxes=(), feature_matches: int | None = None):
        """Moves a starting homography (image pixels -> fitted-pitch metres) onto the white lines of the
        frame. Returns (H, detail) or (None, reason)."""
        return self.snap_points(H, self.line_points(bgr, ignore_boxes), bgr.shape[:2], feature_matches)

    def snap_points(self, H, line_pts, shape, feature_matches: int | None = None):
        h, w = shape[:2]
        if len(line_pts) < 200:
            return None, "too few white-line pixels"
        pts = np.asarray(line_pts, float)
        tree = cKDTree(pts)
        share = med = 0.0
        for r in SNAP_RADII_PX:
            for _ in range(3):
                u = _apply(np.linalg.inv(H), self.model)
                vis = (u[:, 0] >= 0) & (u[:, 0] < w) & (u[:, 1] >= 0) & (u[:, 1] < h)
                if vis.sum() < 50:
                    return None, "pitch markings out of view"
                d, j = tree.query(u[vis])
                near = d < r
                if near.sum() < 50:
                    return None, f"markings not on white lines at {r} px"
                Hn, _ = cv2.findHomography(pts[j[near]], self.model[vis][near], cv2.RANSAC, 0.3)
                if Hn is None:
                    return None, "line fit failed"
                H = Hn
            share = float(near.mean())
            med = float(np.median(np.hypot(*(_apply(H, pts[j[near]]) - self.model[vis][near]).T)))
        detail = {"markings_on_lines": round(share, 3), "line_error_m": round(med, 2)}
        if feature_matches is not None:
            detail["feature_matches"] = feature_matches
        if share < SNAP_MIN_SHARE or med > SNAP_MAX_MEDIAN_M:
            return None, f"line fit too loose ({detail})"
        return H, detail

    def step_features(self, bgr, ignore_boxes=()):
        """Features for measuring the camera move between two broadcast frames (people left out)."""
        s = STEP_WIDTH / bgr.shape[1]
        g = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        k, d = self.step_sift.detectAndCompute(g, _box_mask(g.shape, [[v * s for v in b] for b in ignore_boxes], 2))
        return s, np.float32([p.pt for p in k]), d

    def step(self, prev, cur):
        """Homography taking this frame's pixels to the previous frame's pixels, or None (a cut, a blur).
        The broadcast view is a virtual camera turning about one point, so one homography holds for the
        whole picture."""
        (s, p1, d1), (_, p2, d2) = prev, cur
        if d1 is None or d2 is None or len(p1) < STEP_MIN_INLIERS or len(p2) < STEP_MIN_INLIERS:
            return None, 0
        good = self._good(d2, d1)
        if len(good) < STEP_MIN_INLIERS:
            return None, len(good)
        a = np.float32([p2[m.queryIdx] for m in good])
        b = np.float32([p1[m.trainIdx] for m in good])
        G, inl = cv2.findHomography(a, b, cv2.RANSAC, 3.0)
        n = int(inl.sum()) if inl is not None else 0
        if G is None or n < STEP_MIN_INLIERS or n < 0.3 * len(good):
            return None, n
        S = np.diag([s, s, 1.0])
        return np.linalg.inv(S) @ G @ S, n

    def ground_points(self, H, fit, hd_bgr, ignore_boxes=(), step_px: int = 40, max_points: int = 150):
        """Ground points seen in both views: (panorama metres from the panorama fit, broadcast metres).

        Few features sit on the grass itself, but the broadcast view is cut from the same camera position
        as the panorama, so the mapping between the two pictures does not depend on depth: a grass point
        is carried to the panorama by the local fit of the matches around it (fences, stands, lines).
        Only grass points inside the area the matches cover are used, never players or graphics."""
        src, _ = fit
        h, w = hd_bgr.shape[:2]
        hull = cv2.convexHull(src)
        gx, gy = np.meshgrid(np.arange(step_px // 2, w, step_px), np.arange(step_px // 2, h, step_px))
        g = np.stack([gx.ravel(), gy.ravel()], 1).astype(float)
        g = g[[cv2.pointPolygonTest(hull, (float(x), float(y)), True) > -10 for x, y in g]]
        if not len(g):
            return np.zeros((0, 2)), np.zeros((0, 2))
        ok = cv2.erode(grass_mask(hd_bgr), np.ones((9, 9), np.uint8)) & _box_mask(hd_bgr.shape, ignore_boxes, 8)
        g = g[ok[g[:, 1].astype(int), g[:, 0].astype(int)] > 0]
        if len(g) > max_points:
            g = g[np.linspace(0, len(g) - 1, max_points).astype(int)]
        if not len(g):
            return np.zeros((0, 2)), np.zeros((0, 2))
        true = _apply(H, g)
        pano = self.cal.to_pitch(self._local(fit, g))
        ok = self._inside(true, 0.0) & self._inside(pano, 2.0)
        ok &= np.hypot(*(true - np.nan_to_num(pano)).T) <= GROUND_MAX_M
        return pano[ok], true[ok]


class GroundCorrection:
    """The panorama's ground error, learnt from points both views see, as a smooth field over the pitch.

    correction(xy) is added to panorama positions (fitted-pitch metres). Far from any ground point it
    fades to zero, so the panorama fit alone is used there."""

    def __init__(self):
        self.p, self.r, self.f = [], [], []
        self._tree = None

    def add(self, pano_xy, true_xy, frame_key):
        for a, b in zip(np.asarray(pano_xy, float), np.asarray(true_xy, float)):
            self.p.append(a)
            self.r.append(b - a)
            self.f.append(frame_key)
        self._tree = None

    def __len__(self):
        return len(self.p)

    def _arrays(self):
        if self._tree is None and self.p:
            P, R = np.array(self.p), np.array(self.r)
            F = np.array([hash(k) for k in self.f])
            # drop points far from what their neighbours in other frames say
            tree = cKDTree(P)
            keep = np.ones(len(P), bool)
            for i, nb in enumerate(tree.query_ball_point(P, 3.0)):
                nb = [j for j in nb if F[j] != F[i]]
                if len(nb) >= 5 and np.hypot(*(R[i] - np.median(R[nb], 0))) > GROUND_OUTLIER_M:
                    keep[i] = False
            self._P, self._R, self._F = P[keep], R[keep], F[keep]
            self._tree = cKDTree(self._P) if keep.any() else None
        return self._tree

    def __call__(self, xy, leave_out=None):
        xy = np.asarray(xy, float).reshape(-1, 2)
        out = np.zeros_like(xy)
        tree = self._arrays()
        if tree is None or not len(xy):
            return out
        for i, nb in enumerate(tree.query_ball_point(np.nan_to_num(xy, nan=-1e6), 3 * GROUND_SIGMA_M)):
            if leave_out is not None:
                nb = [j for j in nb if self._F[j] != leave_out[i]]
            if not nb:
                continue
            w = np.exp(-((self._P[nb] - xy[i]) ** 2).sum(1) / (2 * GROUND_SIGMA_M ** 2))
            out[i] = (w[:, None] * self._R[nb]).sum(0) / (w.sum() + GROUND_PRIOR)
        out[~np.isfinite(xy).all(1)] = np.nan
        return out

    def check(self) -> dict:
        """Held-out check: each kept ground point predicted from the other frames only."""
        if self._arrays() is None:
            return {"ground_points": 0}
        pred = self(self._P, leave_out=self._F)
        before = np.hypot(*self._R.T)
        after = np.hypot(*(self._R - pred).T)
        return {"ground_points": int(len(self.p)), "ground_points_kept": int(len(self._P)),
                "frames": int(len(set(self._F.tolist()))),
                "panorama_error_before_m": round(float(np.median(before)), 2),
                "panorama_error_after_m_held_out": round(float(np.median(after)), 2),
                "largest_correction_m": round(float(np.hypot(*pred.T).max()), 2)}

    def as_dict(self) -> dict:
        return {"points": np.round(np.array(self.p), 2).tolist(), "errors": np.round(np.array(self.r), 3).tolist(),
                "frames": [str(k) for k in self.f]}

    @classmethod
    def from_dict(cls, d: dict) -> "GroundCorrection":
        g = cls()
        g.add(np.array(d["points"]), np.array(d["points"]) + np.array(d["errors"]), None)
        g.f = list(d["frames"])
        return g


def _align(src, dst):
    """A small affine correction taking broadcast feet onto panorama feet (the two fits differ by a
    metre or three far from the camera). Returns (2x3 matrix, median gap in metres before it) or
    (None, None) when no close, near-identity correction exists."""
    tree = cKDTree(dst)
    # coarse: the shift (within 6 m) that puts most feet within 1.5 m of a panorama foot
    shifts = [(dx, dy) for dx in np.arange(-6, 6.5, 0.5) for dy in np.arange(-6, 6.5, 0.5)]
    hits = [int((tree.query(src + s)[0] < 1.5).sum()) - 0.01 * np.hypot(*s) for s in shifts]
    A = np.hstack([np.eye(2), np.array(shifts[int(np.argmax(hits))], float)[:, None]])
    for r in (3.0, 2.5, 2.0):
        d, j = tree.query(src @ A[:, :2].T + A[:, 2])
        near = d < r
        if near.sum() < 3:
            return None, None
        An, _ = cv2.estimateAffinePartial2D(src[near], dst[j[near]], method=cv2.RANSAC, ransacReprojThreshold=r / 2)
        if An is None:
            return None, None
        A = An
    scale = np.sqrt(abs(np.linalg.det(A[:, :2])))
    angle = np.degrees(np.arctan2(A[1, 0], A[0, 0]))
    if not 0.85 <= scale <= 1.15 or abs(angle) > 8 or np.hypot(*A[:, 2]) > 15:
        return None, None
    d0, j0 = tree.query(src)
    d1, _ = tree.query(src @ A[:, :2].T + A[:, 2])
    used = d1 <= LINK_M
    return A, (round(float(np.median(d0[used])), 2) if used.any() else None)


def _apply(H, pts):
    pts = np.asarray(pts, np.float64).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(pts, H).reshape(-1, 2) if len(pts) else np.zeros((0, 2))


def normalise(xy, length: float, width: float, attacked_goal_left: bool) -> np.ndarray:
    """Fitted-pitch metres -> package 105 x 68, penalty areas exact, attacked goal at x = 105."""
    xy = np.asarray(xy, float).reshape(-1, 2).copy()
    x, y = xy[:, 0], xy[:, 1] * W / width
    mid_in = length - 2 * BOX_DEPTH
    mid_out = L - 2 * BOX_DEPTH
    xs = np.where(x <= BOX_DEPTH, x,
                  np.where(x >= length - BOX_DEPTH, L - (length - x), BOX_DEPTH + (x - BOX_DEPTH) * mid_out / mid_in))
    if attacked_goal_left:
        xs, y = L - xs, W - y
    return np.stack([xs, y], 1)


def follow(views: list) -> None:
    """Fills broadcast fits for frames that had none, from neighbouring frames of the same shot.

    `views` are dicts in time order with keys H, detail, G (this frame -> previous frame, None at a cut),
    line_pts and shape. A carried fit is snapped to the lines in view; if that fails it is kept for at
    most FOLLOW_MAX_STEPS frames from the last fit that was snapped. Changes `views` in place."""
    def carry(i, j, Hj, steps, view):
        # Hj: fit of frame j; returns the fit for frame i (i = j + 1 or j - 1)
        G = views[i]["G"] if i > j else views[j]["G"]
        if G is None:
            return None
        Hc = Hj @ G if i > j else Hj @ np.linalg.inv(G)
        snapped, det = view.snap_points(Hc, views[i]["line_pts"], views[i]["shape"]) \
            if views[i]["line_pts"] is not None else (None, "no line pixels")
        if snapped is not None:
            return snapped, dict(det, followed_steps=0, followed_from=j)
        if steps + 1 <= FOLLOW_MAX_STEPS:
            return Hc, {"followed_steps": steps + 1, "followed_from": j, "line_error_m": None}
        return None

    view = views[0]["view"] if views else None
    for order in (range(1, len(views)), range(len(views) - 2, -1, -1)):
        for i in order:
            j = i - 1 if order.step == 1 else i + 1
            if views[j]["H"] is None or views[i]["H"] is not None and views[i]["detail"].get("followed_steps") in (None, 0):
                continue
            steps = views[j]["detail"].get("followed_steps") or 0
            got = carry(i, j, views[j]["H"], steps, view)
            if got is None:
                continue
            old = views[i]["detail"].get("followed_steps") if views[i]["H"] is not None else None
            if old is None or got[1]["followed_steps"] < old:
                views[i]["H"], views[i]["detail"] = got[0], dict(got[1], reason_before=views[i]["detail"].get("reason"))


@dataclass
class _Obs:
    t: float
    persons: list
    balls: list
    hd: dict | None = None
    cut: bool = False


@dataclass
class Observed:
    """Pass one of a clip: detections and broadcast fits, before placement."""
    pano_path: str
    hd_path: str | None
    offset_s: float
    fps: float
    match_id: str
    period: int
    team_in_possession: str | None
    frames: list = field(default_factory=list)
    compute_s: float = 0.0


class PanoramaPipeline:
    """Places players from the panorama; ball, tall boxes and numbers from the broadcast view.

    Two passes: `observe` detects and fits each frame (and collects ground points), `place` places the
    players with the ground correction learnt so far. `clip` runs both. To let every clip of a match
    use every other clip's ground points, observe all clips first, then place them."""

    def __init__(self, pipe, cal: PanoramaCalibration, attacked_goal_left: bool, overlay_boxes=(),
                 ground: GroundCorrection | None = None):
        self.pipe, self.cal = pipe, cal
        self.attacked_goal_left = attacked_goal_left
        self.view = BroadcastView(cal)
        self.overlay_boxes = list(overlay_boxes)
        self.ground = ground if ground is not None else GroundCorrection()

    def pitch(self, raw) -> np.ndarray:
        return normalise(raw, self.cal.length, self.cal.width, self.attacked_goal_left)

    def _on_pitch(self, raw, margin):
        with np.errstate(invalid="ignore"):
            return (np.isfinite(raw).all(1) & (raw[:, 0] >= -margin) & (raw[:, 0] <= self.cal.length + margin)
                    & (raw[:, 1] >= -margin) & (raw[:, 1] <= self.cal.width + margin))

    def to_pitch(self, pano_pts) -> np.ndarray:
        """Panorama pixels -> fitted-pitch metres, with the ground correction."""
        raw = self.cal.to_pitch(pano_pts)
        return raw + self.ground(raw)

    # pass one ---------------------------------------------------------------------------------------
    def observe(self, pano_path: str, hd_path: str | None, *, match_id: str, period: int, offset_s: float = 0.0,
                fps: float = 1.0, start_s: float = 0.0, end_s: float | None = None,
                team_in_possession: str | None = None, progress=None) -> Observed:
        """Times are broadcast times; the panorama is read at time + offset_s (see audio_offset)."""
        t_all = time.time()
        ob = Observed(pano_path, hd_path, offset_s, fps, match_id, period, team_in_possession)
        if not self.cal.ok:
            return ob
        cp = cv2.VideoCapture(pano_path)
        ch = cv2.VideoCapture(hd_path) if hd_path else None
        src = ch if ch is not None else cp
        vfps = src.get(cv2.CAP_PROP_FPS) or 25.0
        end_s = end_s if end_s is not None else int(src.get(cv2.CAP_PROP_FRAME_COUNT)) / vfps
        prev_hist = prev_feat = None
        views = []
        t = start_s
        while t < end_s:
            cp.set(cv2.CAP_PROP_POS_MSEC, (t + offset_s) * 1000)
            ok, pano = cp.read()
            if not ok:
                break
            dets = self.pipe.det(pano, scale=PANO_DETECT_SCALE)
            o = _Obs(round(t, 3), [d for d in dets if d.cls == PERSON and d.score >= PERSON_MIN],
                     sorted([d for d in dets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score))
            hd = None
            if ch is not None:
                ch.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                okh, hd = ch.read()
                hd = hd if okh else None
            if hd is not None:
                hdets = self.pipe.det(hd)
                persons = [d for d in hdets if d.cls == PERSON and d.score >= PERSON_MIN]
                balls = sorted([d for d in hdets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score)
                boxes = [(d.x0, d.y0, d.x1, d.y1) for d in persons]
                hist = cv2.calcHist([cv2.cvtColor(hd, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
                cv2.normalize(hist, hist)
                o.cut = prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > CUT_DISTANCE
                prev_hist = hist
                feat = self.view.step_features(hd, self.overlay_boxes + boxes)
                G, n_step = (None, 0) if o.cut or prev_feat is None else self.view.step(prev_feat, feat)
                o.cut = o.cut or (prev_feat is not None and G is None)
                prev_feat = feat
                line_pts = self.view.line_points(hd, self.overlay_boxes + boxes)
                H, detail, fit = self.view.fit(hd, pano, self.overlay_boxes, boxes, line_pts)
                if H is None:
                    detail = {"reason": detail}
                else:
                    detail = dict(detail)
                    if detail["line_error_m"] <= GROUND_MAX_LINE_ERR_M and detail["markings_on_lines"] >= GROUND_MIN_SHARE:
                        pg, tg = self.view.ground_points(H, fit, hd, self.overlay_boxes + boxes)
                        self.ground.add(pg, tg, f"{match_id}:{hd_path}:{t:.2f}")
                        detail["ground_points"] = int(len(pg))
                o.hd = dict(persons=persons, balls=balls, H=H, detail=detail, G=G, step_inliers=n_step,
                            line_pts=line_pts, shape=hd.shape[:2], view=self.view)
                views.append(o.hd)
            ob.frames.append(o)
            if progress:
                progress(t, o)
            t += 1.0 / fps
        follow(views)
        for v in views:
            v.pop("line_pts", None)
            v.pop("view", None)
        ob.compute_s = time.time() - t_all
        return ob

    # pass two ---------------------------------------------------------------------------------------
    def _link(self, o: _Obs, pano_raw):
        """Broadcast players paired with panorama players: ({panorama index: detection}, detail)."""
        v = o.hd
        if v is None:
            return {}, {"live": False, "reason": "no broadcast frame"}
        detail = dict(v["detail"])
        if v["H"] is None:
            detail["live"] = False
            return {}, detail
        persons = v["persons"]
        hraw = _apply(v["H"], [d.foot for d in persons]) if persons else np.zeros((0, 2))
        tall = np.array([d.y1 - d.y0 >= MIN_LINK_PX for d in persons], bool)
        keep = np.flatnonzero(self._on_pitch(hraw, PANO_MARGIN_M) & tall) if len(hraw) else np.zeros(0, int)
        links = {}
        if len(keep) >= 3 and len(pano_raw) >= 3:
            srcp = hraw[keep]
            A, gap = _align(srcp, pano_raw)
            if A is not None:
                moved = srcp @ A[:, :2].T + A[:, 2]
                cost = np.hypot(*(moved[:, None, :] - pano_raw[None, :, :]).transpose(2, 0, 1))
                r, c = linear_sum_assignment(cost)
                for i, j in zip(r, c):
                    if cost[i, j] <= LINK_M:
                        links[int(j)] = persons[keep[i]]
                detail["panorama_vs_broadcast_m"] = gap
        detail["broadcast_players"] = int(len(keep))
        detail["linked"] = len(links)
        detail["live"] = len(keep) > 0 and len(links) >= max(MIN_LINKED, LIVE_SHARE * len(keep))
        if not detail["live"]:
            detail["reason"] = "broadcast players do not match the panorama (replay or close-up)"
            return {}, detail
        return links, detail

    def place(self, ob: Observed, progress=None) -> Report:
        rep, t_all = Report(), time.time()
        if not self.cal.ok:
            rep.frames = [FrameResult(None, f"panorama not calibrated: {self.cal.reason}")]
            return rep
        cp = cv2.VideoCapture(ob.pano_path)
        ch = cv2.VideoCapture(ob.hd_path) if ob.hd_path else None
        vfps = (ch if ch is not None else cp).get(cv2.CAP_PROP_FPS) or 25.0
        for o in ob.frames:
            t0 = time.time()
            cp.set(cv2.CAP_PROP_POS_MSEC, (o.t + ob.offset_s) * 1000)
            ok, pano = cp.read()
            if not ok:
                break
            r = self._place_frame(o, pano, ch, ob, vfps)
            r.compute_s = time.time() - t0
            rep.frames.append(r)
            if progress:
                progress(o.t, r)
        rep.compute_s = ob.compute_s + (time.time() - t_all)
        _track([f.keyframe for f in rep.frames if f.keyframe is not None])
        return rep

    def _place_frame(self, o: _Obs, pano_bgr, ch, ob: Observed, vfps) -> FrameResult:
        persons = o.persons
        raw = self.to_pitch([d.foot for d in persons]) if persons else np.zeros((0, 2))
        idx = np.flatnonzero(self._on_pitch(raw, PANO_MARGIN_M)) if len(raw) else np.zeros(0, int)
        on = [persons[i] for i in idx]
        raw_on = raw[idx] if len(idx) else np.zeros((0, 2))
        feet = self.pitch(raw_on)
        why = collapsed(feet.reshape(-1, 2))
        if why:
            return FrameResult(None, f"placement refused: {why}", len(persons))
        kit = teams.assign(pano_bgr, on, self.pipe.kits)
        links, bdetail = self._link(o, raw_on)
        if links:
            # paired players: the broadcast position against the panorama, with and without the correction
            ks = sorted(links)
            hraw = _apply(o.hd["H"], [links[k].foot for k in ks])
            plain = self.cal.to_pitch([on[k].foot for k in ks])
            bdetail["paired_gap_m"] = round(float(np.median(np.hypot(*(hraw - raw_on[ks]).T))), 2)
            bdetail["paired_gap_uncorrected_m"] = round(float(np.median(np.hypot(*(hraw - plain).T))), 2)
        hd_bgr = None
        if links and ch is not None:
            ch.set(cv2.CAP_PROP_POS_MSEC, o.t * 1000)
            okh, hd_bgr = ch.read()
            hd_bgr = hd_bgr if okh else None

        # no team has more than 11 on the pitch: keep the most confident in each kit
        order = sorted(range(len(on)), key=lambda i: -on[i].score)
        count, dropped = {}, set()
        for i in order:
            t = kit[i][0]
            if t in ("unknown", "referee"):
                continue
            count[t] = count.get(t, 0) + 1
            if count[t] > MAX_PER_TEAM:
                dropped.add(i)
        players, boxes, pano_boxes, unknown, jr = [], [], [], 0, 0
        for k, (d, xy, (team, _)) in enumerate(zip(on, feet, kit)):
            if k in dropped:
                continue
            if team == "unknown":
                unknown += 1
                continue
            if team == "referee":
                continue
            conf = round(min(d.score, self.cal.confidence), 3)
            if conf < CONFIDENCE_THRESHOLD:
                continue
            hd_box, num = None, None
            hb = links.get(k)
            if hb is not None:
                hd_box = [round(float(v), 1) for v in (hb.x0, hb.y0, hb.x1, hb.y1)]
                if hd_bgr is not None:
                    num, _ = jersey.read_number(hd_bgr, hb)
                    jr += num is not None
            players.append(Player(team=team, x=float(np.clip(xy[0], 0, L)), y=float(np.clip(xy[1], 0, W)), jersey=num,
                                  confidence=conf, role="outfield"))
            boxes.append(hd_box)
            pano_boxes.append([round(float(v), 1) for v in (d.x0, d.y0, d.x1, d.y1)])

        ball = None
        if bdetail.get("live") and o.hd["balls"]:
            b = o.hd["balls"][0]
            braw = _apply(o.hd["H"], [b.foot])
            if self._on_pitch(braw, 0.0)[0]:
                bxy = self.pitch(braw)[0]
                ball = Ball(float(bxy[0]), float(bxy[1]), None, round(min(b.score, self.cal.confidence), 3))
        if ball is None and o.balls:
            r = self.to_pitch([o.balls[0].foot])
            if self._on_pitch(r, 0.0)[0]:
                bxy = self.pitch(r)[0]
                ball = Ball(float(bxy[0]), float(bxy[1]), None, round(min(o.balls[0].score, self.cal.confidence), 3))
        if ball is not None and ball.confidence < CONFIDENCE_THRESHOLD:
            ball = None

        extra = {"goal_in_view": "whole pitch (fixed panorama)", "detector": "YOLOX (Apache-2.0)",
                 "camera": "fixed panorama, one calibration per match",
                 "pitch_fitted_m": [self.cal.length, self.cal.width], "ground_correction_points": len(self.ground),
                 "unknown_kit": unknown, "over_eleven_left_out": len(dropped), "boxes": boxes, "pano_boxes": pano_boxes,
                 "broadcast": bdetail}
        if o.cut:
            extra["broadcast_cut"] = True      # breaks head-check chains, not placement
        kf = KeyFrame(match_id=ob.match_id, period=ob.period, source="auto_video", players=players, ball=ball,
                      video_file=(ob.hd_path or ob.pano_path).split("/")[-1], video_frame_index=int(round(o.t * vfps)),
                      video_time_s=o.t, game_clock=None, attacking_direction="right", confidence="estimated",
                      team_in_possession=ob.team_in_possession, homography=None,
                      calibration_confidence=round(self.cal.confidence, 3),
                      n_not_placed=len(persons) - len(players), notes=SOURCE_LABEL, extra=extra).validate()
        return FrameResult(kf, "ok", len(persons), len(players), unknown, ball is not None, jr)

    def clip(self, pano_path: str, hd_path: str | None, *, match_id: str, period: int, offset_s: float = 0.0,
             fps: float = 1.0, start_s: float = 0.0, end_s: float | None = None,
             team_in_possession: str | None = None, progress=None) -> Report:
        """observe, then place. Key frames carry the broadcast file and time, so Pipeline.scan can read
        head-checks from it."""
        ob = self.observe(pano_path, hd_path, match_id=match_id, period=period, offset_s=offset_s, fps=fps,
                          start_s=start_s, end_s=end_s, team_in_possession=team_in_possession)
        return self.place(ob, progress)
