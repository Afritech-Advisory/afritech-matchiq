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
   frame. Tested on 18 Oct 2026 footage: median line error 0.44 m.
3. Players. Broadcast players are placed with that homography and paired with panorama players within
   LINK_M metres. When too few pair up (a replay, a close-up), the broadcast frame is not used.

Pitch coordinates: the fitted pitch (its own length and width) is mapped to the package's 105 x 68 pitch
with both penalty areas kept exact, and turned so the goal attacked in the clip is at x = 105.
"""
from __future__ import annotations

import subprocess
import time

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


class BroadcastView:
    """Broadcast frame -> fitted-pitch metres (a homography), started from the panorama, snapped to lines."""

    def __init__(self, cal: PanoramaCalibration, n_features: int = 4000):
        self.cal = cal
        self.sift = cv2.SIFT_create(nfeatures=n_features)
        self.matcher = cv2.BFMatcher(cv2.NORM_L2)
        self.model = markings(cal.length, cal.width, 0.25)

    def match(self, hd_bgr, pano_bgr, overlay_boxes=()):
        """(broadcast points, panorama points) after RANSAC, or None."""
        g1 = cv2.cvtColor(hd_bgr, cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(pano_bgr, cv2.COLOR_BGR2GRAY)
        m1 = np.full(g1.shape, 255, np.uint8)
        for (x0, y0, x1, y1) in overlay_boxes:          # scoreboard, logos: not part of the scene
            m1[int(y0):int(y1), int(x0):int(x1)] = 0
        k1, d1 = self.sift.detectAndCompute(g1, m1)
        k2, d2 = self.sift.detectAndCompute(g2, None)
        if d1 is None or d2 is None or len(k1) < MIN_MATCHES or len(k2) < MIN_MATCHES:
            return None
        pairs = self.matcher.knnMatch(d1, d2, k=2)
        good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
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

    def fit(self, hd_bgr, pano_bgr, overlay_boxes=(), player_boxes=()):
        """(H mapping broadcast pixels to fitted-pitch metres, detail) or (None, reason)."""
        fit = self.match(hd_bgr, pano_bgr, overlay_boxes)
        if fit is None:
            return None, "too few feature matches with the panorama"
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
            return None, "matches do not reach the pitch"
        H, _ = cv2.findHomography(g[ok], xy[ok], cv2.RANSAC, 1.0)
        if H is None:
            return None, "no starting guess"
        return self.snap(H, hd_bgr, list(overlay_boxes) + list(player_boxes), int(len(fit[0])))

    def snap(self, H, bgr, ignore_boxes=(), feature_matches: int | None = None):
        """Moves a starting homography (image pixels -> fitted-pitch metres) onto the white lines of the
        frame: thin far lines and thick near lines. Returns (H, detail) or (None, reason)."""
        h, w = bgr.shape[:2]
        mask = line_mask(bgr) | line_mask(bgr, 41)
        for (x0, y0, x1, y1) in ignore_boxes:
            mask[max(0, int(y0) - 3):int(y1) + 3, max(0, int(x0) - 3):int(x1) + 3] = 0
        ys, xs = np.nonzero(mask)
        if len(xs) < 200:
            return None, "too few white-line pixels"
        pts = np.stack([xs, ys], 1).astype(float)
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


class PanoramaPipeline:
    """Places players from the panorama; ball, tall boxes and numbers from the broadcast view."""

    def __init__(self, pipe, cal: PanoramaCalibration, attacked_goal_left: bool, overlay_boxes=()):
        self.pipe, self.cal = pipe, cal
        self.attacked_goal_left = attacked_goal_left
        self.view = BroadcastView(cal)
        self.overlay_boxes = overlay_boxes

    def pitch(self, raw) -> np.ndarray:
        return normalise(raw, self.cal.length, self.cal.width, self.attacked_goal_left)

    def _on_pitch(self, raw, margin):
        return (np.isfinite(raw).all(1) & (raw[:, 0] >= -margin) & (raw[:, 0] <= self.cal.length + margin)
                & (raw[:, 1] >= -margin) & (raw[:, 1] <= self.cal.width + margin))

    def broadcast(self, hd_bgr, pano_bgr, pano_raw):
        """Broadcast detections linked to panorama players. Returns (links {pano index: hd detection},
        hd ball raw xy or None, ball detection, detail)."""
        hdets = self.pipe.det(hd_bgr)
        persons = [d for d in hdets if d.cls == PERSON and d.score >= PERSON_MIN]
        H, detail = self.view.fit(hd_bgr, pano_bgr, self.overlay_boxes, [(d.x0, d.y0, d.x1, d.y1) for d in persons])
        if H is None:
            return {}, None, None, {"live": False, "reason": detail}
        detail = dict(detail)
        hraw = _apply(H, [d.foot for d in persons]) if persons else np.zeros((0, 2))
        tall = np.array([d.y1 - d.y0 >= MIN_LINK_PX for d in persons], bool)
        keep = np.flatnonzero(self._on_pitch(hraw, PANO_MARGIN_M) & tall) if len(hraw) else np.zeros(0, int)
        links = {}
        if len(keep) >= 3 and len(pano_raw) >= 3:
            src = hraw[keep]
            A, gap = _align(src, pano_raw)
            if A is not None:
                moved = src @ A[:, :2].T + A[:, 2]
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
            return {}, None, None, detail
        balls = sorted([d for d in hdets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score)
        braw = _apply(H, [balls[0].foot])[0] if balls else None
        return links, braw, (balls[0] if balls else None), detail

    def frame(self, pano_bgr, hd_bgr=None, *, match_id: str, period: int, video_file: str | None = None,
              frame_index: int | None = None, video_time_s: float | None = None,
              team_in_possession: str | None = None) -> FrameResult:
        t0 = time.time()
        if not self.cal.ok:
            return FrameResult(None, f"panorama not calibrated: {self.cal.reason}", compute_s=time.time() - t0)
        dets = self.pipe.det(pano_bgr, scale=PANO_DETECT_SCALE)
        persons = [d for d in dets if d.cls == PERSON and d.score >= PERSON_MIN]
        raw = self.cal.to_pitch([d.foot for d in persons]) if persons else np.zeros((0, 2))
        idx = np.flatnonzero(self._on_pitch(raw, PANO_MARGIN_M)) if len(raw) else np.zeros(0, int)
        on = [persons[i] for i in idx]
        raw_on = raw[idx] if len(idx) else np.zeros((0, 2))
        feet = self.pitch(raw_on)
        why = collapsed(feet.reshape(-1, 2))
        if why:
            return FrameResult(None, f"placement refused: {why}", len(persons), compute_s=time.time() - t0)
        kit = teams.assign(pano_bgr, on, self.pipe.kits)

        links, braw, bdet, bdetail = {}, None, None, {"live": False, "reason": "no broadcast frame"}
        if hd_bgr is not None:
            links, braw, bdet, bdetail = self.broadcast(hd_bgr, pano_bgr, raw_on)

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
                num, _ = jersey.read_number(hd_bgr, hb)
                jr += num is not None
            players.append(Player(team=team, x=float(np.clip(xy[0], 0, L)), y=float(np.clip(xy[1], 0, W)), jersey=num,
                                  confidence=conf, role="outfield"))
            boxes.append(hd_box)
            pano_boxes.append([round(float(v), 1) for v in (d.x0, d.y0, d.x1, d.y1)])

        ball = None
        if braw is not None and self._on_pitch(braw[None], 0.0)[0]:
            bxy = self.pitch(braw[None])[0]
            ball = Ball(float(bxy[0]), float(bxy[1]), None, round(min(bdet.score, self.cal.confidence), 3))
        if ball is None:
            pb = sorted([d for d in dets if d.cls == BALL and d.score >= BALL_MIN], key=lambda d: -d.score)
            if pb:
                r = self.cal.to_pitch([pb[0].foot])
                if self._on_pitch(r, 0.0)[0]:
                    bxy = self.pitch(r)[0]
                    ball = Ball(float(bxy[0]), float(bxy[1]), None, round(min(pb[0].score, self.cal.confidence), 3))
        if ball is not None and ball.confidence < CONFIDENCE_THRESHOLD:
            ball = None

        kf = KeyFrame(match_id=match_id, period=period, source="auto_video", players=players, ball=ball,
                      video_file=video_file, video_frame_index=frame_index, video_time_s=video_time_s,
                      game_clock=None, attacking_direction="right", confidence="estimated",
                      team_in_possession=team_in_possession, homography=None,
                      calibration_confidence=round(self.cal.confidence, 3),
                      n_not_placed=len(persons) - len(players), notes=SOURCE_LABEL,
                      extra={"goal_in_view": "whole pitch (fixed panorama)", "detector": "YOLOX (Apache-2.0)",
                             "camera": "fixed panorama, one calibration per match",
                             "pitch_fitted_m": [self.cal.length, self.cal.width],
                             "unknown_kit": unknown, "over_eleven_left_out": len(dropped), "boxes": boxes, "pano_boxes": pano_boxes,
                             "broadcast": bdetail}).validate()
        return FrameResult(kf, "ok", len(persons), len(players), unknown, ball is not None, jr, time.time() - t0)

    def clip(self, pano_path: str, hd_path: str | None, *, match_id: str, period: int, offset_s: float = 0.0,
             fps: float = 1.0, start_s: float = 0.0, end_s: float | None = None,
             team_in_possession: str | None = None, progress=None) -> Report:
        """Times are broadcast times; the panorama is read at time + offset_s (see audio_offset).

        Key frames carry the broadcast file and time, so Pipeline.scan can read head-checks from it."""
        cp = cv2.VideoCapture(pano_path)
        ch = cv2.VideoCapture(hd_path) if hd_path else None
        src = ch if ch is not None else cp
        vfps = src.get(cv2.CAP_PROP_FPS) or 25.0
        n = int(src.get(cv2.CAP_PROP_FRAME_COUNT))
        end_s = end_s if end_s is not None else n / vfps
        rep, t_all = Report(), time.time()
        prev_hist = None
        t = start_s
        while t < end_s:
            cp.set(cv2.CAP_PROP_POS_MSEC, (t + offset_s) * 1000)
            ok, pano = cp.read()
            if not ok:
                break
            hd = None
            if ch is not None:
                ch.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                okh, hd = ch.read()
                hd = hd if okh else None
            r = self.frame(pano, hd, match_id=match_id, period=period,
                           video_file=(hd_path or pano_path).split("/")[-1], frame_index=int(round(t * vfps)),
                           video_time_s=round(t, 3), team_in_possession=team_in_possession)
            if hd is not None and r.keyframe is not None:
                # a cut in the broadcast view breaks head-check chains, not placement
                hist = cv2.calcHist([cv2.cvtColor(hd, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
                cv2.normalize(hist, hist)
                if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > 0.35:
                    r.keyframe.extra["broadcast_cut"] = True
                prev_hist = hist
            rep.frames.append(r)
            if progress:
                progress(t, r)
            t += 1.0 / fps
        rep.compute_s = time.time() - t_all
        _track([f.keyframe for f in rep.frames if f.keyframe is not None])
        return rep
