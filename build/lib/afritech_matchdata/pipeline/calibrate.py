"""Automatic pitch calibration: white line markings -> homography -> 105 x 68 m coordinates.

No person clicks points. The calibrator
  1. finds the grass and the white line pixels inside it (top-hat filter),
  2. extracts straight line segments (probabilistic Hough) and merges them into lines,
  3. splits them into the two families of a penalty-area view: lines parallel to the goal line
     (goal line, six-yard line, 18-yard line) and lines parallel to the touchline (box sides,
     six-yard sides, touchline),
  4. tries every assignment of two lines of each family to the model lines (in image order,
     goal on either side), builds the homography from the four intersections, and scores it by
     how much of the projected penalty-area model lands on white line pixels,
  5. refines the best one on the matched line pixels.
The score is the calibration confidence (0 to 1). Below CALIBRATION_THRESHOLD the frame gets no
coordinates at all: nothing is placed, nothing is guessed.

The visible goal is placed at x = 105 (the attacked goal in a key moment); this choice is stored
in KeyFrame.extra["goal_in_view"].
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import cv2
import numpy as np

from .. import PITCH_LENGTH as L, PITCH_WIDTH as W
from ..pitch import BOX_DEPTH, BOX_HALF, SIX_DEPTH, SIX_HALF

CALIBRATION_THRESHOLD = 0.85   # tested 12 Dec 2026: fits under this landed on the wrong lines

# model with the goal in view at x = 105
G_LINES = {"goal line": L, "six-yard line": L - SIX_DEPTH, "18-yard line": L - BOX_DEPTH}
T_LINES = {"far touchline": W, "far box side": W / 2 + BOX_HALF, "far six side": W / 2 + SIX_HALF,
           "near six side": W / 2 - SIX_HALF, "near box side": W / 2 - BOX_HALF, "near touchline": 0.0}


def _model_segments():
    """Penalty-area markings as world segments (x, y) for scoring."""
    c = W / 2
    segs = [((L, 0), (L, W)),
            ((L - BOX_DEPTH, c - BOX_HALF), (L - BOX_DEPTH, c + BOX_HALF)),
            ((L - BOX_DEPTH, c - BOX_HALF), (L, c - BOX_HALF)), ((L - BOX_DEPTH, c + BOX_HALF), (L, c + BOX_HALF)),
            ((L - SIX_DEPTH, c - SIX_HALF), (L - SIX_DEPTH, c + SIX_HALF)),
            ((L - SIX_DEPTH, c - SIX_HALF), (L, c - SIX_HALF)), ((L - SIX_DEPTH, c + SIX_HALF), (L, c + SIX_HALF)),
            ((L - 30, 0), (L, 0)), ((L - 30, W), (L, W))]
    pts = []
    for (x0, y0), (x1, y1) in segs:
        n = int(max(abs(x1 - x0), abs(y1 - y0)) / 0.5) + 1
        pts.append(np.stack([np.linspace(x0, x1, n), np.linspace(y0, y1, n)], 1))
    # penalty arc
    a = np.linspace(-0.927, 0.927, 40)
    pts.append(np.stack([L - 11 - 9.15 * np.cos(a), c + 9.15 * np.sin(a)], 1))
    return np.concatenate(pts)


MODEL_PTS = _model_segments()


@dataclass
class Calibration:
    H: np.ndarray | None          # image -> pitch (metres)
    confidence: float
    reason: str = ""

    def to_pitch(self, pts):
        pts = np.asarray(pts, float).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, self.H).reshape(-1, 2)

    def to_image(self, pts):
        pts = np.asarray(pts, float).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, np.linalg.inv(self.H)).reshape(-1, 2)


def grass_mask(bgr):
    """The playing surface: the largest green region, filled column by column (boards stay out)."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (30, 40, 35), (90, 255, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if n <= 1:
        return np.zeros_like(m)
    big = 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])
    g = lab == big
    out = np.zeros_like(m)
    h = g.shape[0]
    for x in range(g.shape[1]):
        ys = np.nonzero(g[:, x])[0]
        if len(ys) > 0.05 * h:
            top = ys[int(0.01 * len(ys))]   # ignore a few stray green pixels above the pitch
            out[top:, x] = 255
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((1, 9), np.uint8))
    return out


def line_mask(bgr, field, boxes=()):
    """White line pixels on the grass: bright, unsaturated, thin (top-hat), away from players."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    k = max(7, int(round(bgr.shape[1] / 70)) | 1)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    inner = cv2.erode(field, np.ones((5, 5), np.uint8))
    m = ((th > 20) & (hsv[..., 1] < 150) & (inner > 0)).astype(np.uint8) * 255
    for (x0, y0, x1, y1) in boxes:
        cv2.rectangle(m, (int(x0) - 2, int(y0) - 2), (int(x1) + 2, int(y1) + 2), 0, -1)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    for i in range(1, n):
        w, h, a = st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT], st[i, cv2.CC_STAT_AREA]
        if a < 10 or (max(w, h) < 20):
            m[lab == i] = 0
    return m


def _lines(mask):
    segs = cv2.HoughLinesP(mask, 1, np.pi / 360, threshold=25, minLineLength=max(20, mask.shape[1] // 30),
                           maxLineGap=12)
    if segs is None:
        return []
    segs = np.asarray(segs).reshape(-1, 4).astype(float)
    # merge into infinite lines (theta, rho), weighted by length
    lines = []
    for x0, y0, x1, y1 in segs:
        th = np.arctan2(y1 - y0, x1 - x0) % np.pi
        nx, ny = -np.sin(th), np.cos(th)
        rho = x0 * nx + y0 * ny
        ln = np.hypot(x1 - x0, y1 - y0)
        for l in lines:
            dth = min(abs(l["th"] - th), np.pi - abs(l["th"] - th))
            if dth < np.radians(3) and abs(l["rho"] - rho * (1 if abs(l["th"] - th) < np.pi / 2 else -1)) < 6:
                w = l["len"] + ln
                l["pts"] += [(x0, y0), (x1, y1)]
                l["len"] = w
                break
        else:
            lines.append({"th": th, "rho": rho, "len": ln, "pts": [(x0, y0), (x1, y1)]})
    out = []
    for l in lines:
        p = np.array(l["pts"])
        vx, vy, cx, cy = cv2.fitLine(p.astype(np.float32), cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        out.append({"p": np.array([cx, cy]), "d": np.array([vx, vy]), "len": l["len"], "pts": p})
    out.sort(key=lambda l: -l["len"])
    return out[:14]


def _intersect(a, b):
    A = np.array([a["d"], -b["d"]]).T
    if abs(np.linalg.det(A)) < 1e-6:
        return None
    t = np.linalg.solve(A, b["p"] - a["p"])
    return a["p"] + t[0] * a["d"]


def _render_model(H_w2i, shape):
    h, w = shape
    img = np.zeros((h, w), np.uint8)
    pts = cv2.perspectiveTransform(MODEL_PTS.reshape(-1, 1, 2), H_w2i).reshape(-1, 2)
    ok = np.isfinite(pts).all(1) & (np.abs(pts) < 10 * max(h, w)).all(1)
    p = pts[ok].astype(int)
    for a, b in zip(p[:-1], p[1:]):
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) < 0.2 * w:
            cv2.line(img, tuple(a), tuple(b), 255, 1)
    return img, pts


def _score(H_w2i, dist, mask_pts, shape):
    """Two-way agreement: projected model points on white pixels, and white pixels on the model."""
    h, w = shape
    pts = cv2.perspectiveTransform(MODEL_PTS.reshape(-1, 1, 2), H_w2i).reshape(-1, 2)
    inside = np.isfinite(pts).all(1) & (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
    n_in = int(inside.sum())
    if n_in < 60:
        return 0.0
    # the 18-yard line must look like a line of real length in the image
    front = cv2.perspectiveTransform(np.array([[[L - BOX_DEPTH, W / 2 - BOX_HALF]], [[L - BOX_DEPTH, W / 2 + BOX_HALF]]], float), H_w2i).reshape(-1, 2)
    flen = np.hypot(*(front[1] - front[0]))
    if not (0.12 * w < flen < 4 * w):
        return 0.0
    p = pts[inside].astype(int)
    model_hit = float((dist[p[:, 1], p[:, 0]] <= 2.5).mean())
    model_img, _ = _render_model(H_w2i, shape)
    md = cv2.distanceTransform(255 - model_img, cv2.DIST_L2, 3)
    explained = float((md[mask_pts[:, 1], mask_pts[:, 0]] <= 3.0).mean()) if len(mask_pts) else 0.0
    coverage = min(1.0, n_in / 250.0)
    return (0.5 * model_hit + 0.5 * explained) * coverage


def _plausible(H_w2i, shape, goal_right=True):
    h, w = shape
    c = np.array([[L, 0], [L, W], [L - 30, 0], [L - 30, W]], float).reshape(-1, 1, 2)
    hw = np.c_[c.reshape(-1, 2), np.ones(4)] @ H_w2i.T
    if (hw[:, 2] <= 0).any():
        return False
    p = hw[:, :2] / hw[:, 2:]
    if np.abs(p).max() > 40 * max(h, w):
        return False
    if goal_right:
        return p[0, 1] > p[1, 1] and p[2, 1] > p[3, 1]
    return p[0, 1] < p[1, 1] and p[2, 1] < p[3, 1]


def _split_families(lines):
    ang = np.array([np.degrees(np.arctan2(l["d"][1], l["d"][0])) % 180 for l in lines])
    order = np.argsort(ang)
    a = ang[order]
    gaps = np.diff(np.r_[a, a[0] + 180])
    k = int(np.argmax(gaps))
    g1 = [lines[i] for i in order[: k + 1]]
    g2 = [lines[i] for i in order[k + 1:]]
    if min(len(g1), len(g2)) == 0 or gaps[k] < 8:
        return None
    return g1, g2


def calibrate(bgr: np.ndarray, boxes=()) -> Calibration:
    field = grass_mask(bgr)
    if field.mean() < 0.15 * 255:
        return Calibration(None, 0.0, "not enough pitch in view")
    mask = line_mask(bgr, field, boxes)
    lines = _lines(mask)[:10]
    if len(lines) < 4:
        return Calibration(None, 0.0, f"only {len(lines)} pitch lines found")
    fam = _split_families(lines)
    if fam is None:
        return Calibration(None, 0.0, "the two families of box lines are not both visible")
    h, w = mask.shape
    dist = cv2.distanceTransform(255 - cv2.dilate(mask, np.ones((3, 3), np.uint8)), cv2.DIST_L2, 3)
    ys, xs_ = np.nonzero(mask)
    sel = np.random.default_rng(0).permutation(len(xs_))[:1500]
    mask_pts = np.stack([xs_[sel], ys[sel]], 1)
    gnames = list(G_LINES.values())
    tnames = list(T_LINES.values())   # decreasing y: far touchline first
    best = (0.0, None, True)

    def y_at_centre(l):
        d = l["d"]
        return l["p"][1] + (w / 2 - l["p"][0]) * d[1] / (d[0] if abs(d[0]) > 1e-6 else 1e-6)

    def x_at_centre(l):
        d = l["d"]
        return l["p"][0] + (h / 2 - l["p"][1]) * d[0] / (d[1] if abs(d[1]) > 1e-6 else 1e-6)

    for T, G in (fam, fam[::-1]):
        T = sorted(T[:5], key=y_at_centre)
        G = G[:4]
        if len(T) < 2 or len(G) < 2:
            continue
        for (i, j) in itertools.combinations(range(len(T)), 2):
            for (a, b) in itertools.combinations(range(len(tnames)), 2):
                for gp in itertools.combinations(G, 2):
                    gsel = sorted(gp, key=x_at_centre)
                    for goal_right in (True, False):
                        xs = sorted(gnames) if goal_right else sorted(gnames, reverse=True)
                        for (u, v) in itertools.combinations(range(3), 2):
                            img_pts, wld = [], []
                            for gl, gx in ((gsel[0], xs[u]), (gsel[1], xs[v])):
                                for tl, ty in ((T[i], tnames[a]), (T[j], tnames[b])):
                                    q = _intersect(gl, tl)
                                    if q is None or not (-2 * w < q[0] < 3 * w and -2 * h < q[1] < 3 * h):
                                        break
                                    img_pts.append(q)
                                    wld.append((gx, ty if goal_right else W - ty))
                            if len(img_pts) != 4:
                                continue
                            Hw2i, _ = cv2.findHomography(np.array(wld, float), np.array(img_pts, float), 0)
                            if Hw2i is None or not _plausible(Hw2i, (h, w), goal_right):
                                continue
                            sc = _score(Hw2i, dist, mask_pts, (h, w))
                            if sc > best[0]:
                                best = (sc, Hw2i, goal_right)
    if best[1] is None:
        return Calibration(None, 0.0, "no consistent fit to the penalty-area markings")
    sc, Hw2i, goal_right = best
    # refine on the matched line pixels (three rounds)
    for _ in range(3):
        pts = cv2.perspectiveTransform(MODEL_PTS.reshape(-1, 1, 2), Hw2i).reshape(-1, 2)
        ok = (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
        ys, xs_ = np.nonzero(mask)
        if len(xs_) < 20 or ok.sum() < 20:
            break
        cand = np.stack([xs_, ys], 1).astype(float)
        src, dst = [], []
        P = pts[ok]
        W_ = MODEL_PTS[ok]
        for k in range(0, len(P), 2):
            dd = np.hypot(cand[:, 0] - P[k, 0], cand[:, 1] - P[k, 1])
            m = dd.argmin()
            if dd[m] < 4:
                src.append(W_[k])
                dst.append(cand[m])
        if len(src) < 12:
            break
        Hn, _ = cv2.findHomography(np.array(src), np.array(dst), cv2.RANSAC, 2.0)
        if Hn is None or not _plausible(Hn, (h, w), goal_right):
            break
        sn = _score(Hn, dist, mask_pts, (h, w))
        if sn >= sc:
            sc, Hw2i = sn, Hn
        else:
            break
    conf = float(min(1.0, sc / 0.75))
    return Calibration(np.linalg.inv(Hw2i), conf, "" if conf >= CALIBRATION_THRESHOLD else "low line agreement")
