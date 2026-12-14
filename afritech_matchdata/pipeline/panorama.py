"""One calibration per match for a fixed panorama camera (for example a Pixellot panorama stream).

A panorama camera never moves, so the pitch is fitted once per match and every frame of the match
uses the same fit. No person clicks points:

  1. the background of the panorama is the median of frames spread over the match (players vanish),
  2. the white markings are the bright, unsaturated, thin, long pixels on the grass,
  3. eight anchor points are read from the markings (both ends of the halfway line, both ends of the
     near touchline, four points of the centre circle),
  4. a cylindrical camera model is fitted to the anchors, then a smooth image correction (two
     polynomials of degree DEGREE, for the stitching between the lenses) is fitted so the projected
     markings land on white pixels whose line direction agrees (touchlines, goal lines, halfway line,
     centre circle, both penalty areas and goal areas). The pitch's own length and width are chosen
     from a grid by the same test.
  5. the score (0 to 1) is the share of projected markings, among those near any white pixel, that land
     within 3 px of one; a fit that sees under half of the markings is scored down. Under
     PANORAMA_THRESHOLD the match gets no coordinates: nothing is placed, nothing is guessed.

The score can be fooled by a fit that bends lines onto hedges or fences, so `overlay` draws the fit for
a check by eye; an over-flexible local correction was tried and dropped for that reason.

Pitch coordinates: metres, x along the length from the goal line on the image's left, y across the pitch.
Image points go back to the pitch through the inverse of the fitted mapping (interpolated on a 0.5 m grid).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from ..pitch import BOX_DEPTH, BOX_HALF, SIX_DEPTH, SIX_HALF

PANORAMA_THRESHOLD = 0.6     # share of projected markings within 3 px of a white pixel
WORK_WIDTH = 1920            # the fit runs on the panorama scaled to this width
NAMES = ("cam_x", "cam_y", "cam_z", "yaw", "tilt", "roll", "fx", "fy", "cx", "cy", "k", "length", "width")


def markings(length: float, width: float, step: float = 0.5, tangents: bool = False):
    """All standard markings of a length x width pitch as points (x, y) on the ground
    (with tangents=True also the unit direction of the marking at each point)."""
    c = width / 2
    segs = [((0, 0), (length, 0)), ((0, width), (length, width)), ((0, 0), (0, width)), ((length, 0), (length, width)),
            ((length / 2, 0), (length / 2, width))]
    for g, s in ((0.0, 1.0), (length, -1.0)):
        for depth, half in ((BOX_DEPTH, BOX_HALF), (SIX_DEPTH, SIX_HALF)):
            segs += [((g, c - half), (g + s * depth, c - half)), ((g, c + half), (g + s * depth, c + half)),
                     ((g + s * depth, c - half), (g + s * depth, c + half))]
    pts, tans = [], []
    for (x0, y0), (x1, y1) in segs:
        n = int(max(abs(x1 - x0), abs(y1 - y0)) / step) + 1
        pts.append(np.stack([np.linspace(x0, x1, n), np.linspace(y0, y1, n)], 1))
        d = np.array([x1 - x0, y1 - y0], float)
        tans.append(np.tile(d / np.linalg.norm(d), (n, 1)))
    a = np.linspace(0, 2 * np.pi, int(2 * np.pi * 9.15 / step))
    pts.append(np.stack([length / 2 + 9.15 * np.cos(a), c + 9.15 * np.sin(a)], 1))
    tans.append(np.stack([-np.sin(a), np.cos(a)], 1))
    return (np.concatenate(pts), np.concatenate(tans)) if tangents else np.concatenate(pts)


def _rot(p):
    cam_x, cam_y, cam_z, yaw, tilt, roll = p[:6]
    return np.array([cam_x, cam_y, cam_z]), np.radians(yaw), np.radians(tilt), np.radians(roll)


def project(p, xy, z=None) -> np.ndarray:
    """World points (x, y[, z]) -> panorama pixels at WORK_WIDTH scale."""
    C, yaw, tilt, roll = _rot(p)
    fx, fy, cx, cy, k = p[6:11]
    xy = np.asarray(xy, float)
    zz = np.zeros(len(xy)) if z is None else np.asarray(z, float)
    d = np.stack([xy[:, 0] - C[0], xy[:, 1] - C[1], zz - C[2]], 1)
    x1 = np.cos(yaw) * d[:, 0] + np.sin(yaw) * d[:, 1]
    y1 = -np.sin(yaw) * d[:, 0] + np.cos(yaw) * d[:, 1]
    f = y1 * np.cos(tilt) - d[:, 2] * np.sin(tilt)
    up = y1 * np.sin(tilt) + d[:, 2] * np.cos(tilt)
    az = np.arctan2(x1, f)
    el = up / np.hypot(x1, f)
    u = fx * az
    v = -fy * (el + k * el ** 3)
    return np.stack([cx + np.cos(roll) * u - np.sin(roll) * v, cy + np.sin(roll) * u + np.cos(roll) * v], 1)


def background(frames) -> np.ndarray:
    """Median of frames spread over the match: the pitch without the players."""
    return np.median(np.stack(list(frames)), 0).astype(np.uint8)


def line_mask(bgr: np.ndarray, kernel: int | None = None) -> np.ndarray:
    """Bright, unsaturated, thin, long pixels on the grass (artificial turf texture stays out).

    kernel: top-hat size in pixels; lines wider than about half of it are missed. The default suits
    the panorama; a close broadcast view needs a larger one for the near lines."""
    from .calibrate import grass_mask
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    k = kernel or max(9, int(round(bgr.shape[1] / 256)) | 1)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    m = ((th > 40) & (hsv[..., 1] < 90) & (hsv[..., 2] > 150)).astype(np.uint8) * 255
    grass = cv2.dilate(grass_mask(bgr), np.ones((15, 15), np.uint8))
    m &= grass
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros(n, bool)
    lim = max(20, bgr.shape[1] // 100)
    for i in range(1, n):
        w, h, a = st[i, 2], st[i, 3], st[i, 4]
        keep[i] = max(w, h) >= lim and a / (w * h) < 0.35
    return keep[lab].astype(np.uint8) * 255


def anchors(mask: np.ndarray) -> dict:
    """Image points of known pitch points, read from the line mask of a side-on panorama.

    halfway_near / halfway_far: ends of the halfway line (the longest near-vertical marking);
    corner_left / corner_right: ends of the near touchline (the widest marking that meets the halfway
    line at its near end); circle_near / circle_far: where the centre circle crosses the halfway line;
    circle_left / circle_right: the circle's widest points. Missing ones are left out.
    """
    h, w = mask.shape
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = {}
    best = None
    for i in range(1, n):
        ys, xs = np.nonzero(lab == i)
        if len(ys) < 50:
            continue
        # near-vertical run: split the component by rows and keep columns close to a line
        if np.ptp(ys) > 0.4 * h:
            A = np.stack([ys, np.ones_like(ys)], 1).astype(float)
            coef, *_ = np.linalg.lstsq(A, xs.astype(float), rcond=None)
            near = np.abs(xs - A @ coef) < 4
            if near.sum() > 0.3 * len(xs) and abs(coef[0]) < 0.3:
                ly = ys[near]
                if best is None or np.ptp(ly) > best[0]:
                    best = (np.ptp(ly), coef, ly.min(), ly.max(), i)
    if best is None:
        return out
    _, coef, top, bot, hw = best
    ys, xs = np.nonzero(mask)
    hx = lambda y: coef[0] * y + coef[1]
    online = np.abs(xs - hx(ys)) < 5          # the whole halfway line, across gaps left by players
    for _ in range(2):
        A = np.stack([ys[online], np.ones(online.sum())], 1).astype(float)
        coef, *_ = np.linalg.lstsq(A, xs[online].astype(float), rcond=None)
        online = np.abs(xs - hx(ys)) < 4
    top, bot = float(ys[online].min()), float(ys[online].max())
    out["halfway_far"] = (float(hx(top)), top)
    out["halfway_near"] = (float(hx(bot)), bot)
    # near touchline: the wide markings in the lower half, joined, off the halfway line
    lower = np.zeros(n, bool)
    for i in range(1, n):
        cy_ = st[i, cv2.CC_STAT_TOP] + st[i, cv2.CC_STAT_HEIGHT]
        if st[i, cv2.CC_STAT_WIDTH] > 0.2 * w and cy_ > top + 0.6 * (bot - top):
            lower[i] = True
    sel = lower[lab[ys, xs]] & ~online & (ys > top + 0.3 * (bot - top))
    if sel.sum() > 50:
        xl, yl = xs[sel].astype(float), ys[sel].astype(float)
        keep = np.ones(len(xl), bool)
        for tol in (12, 6, 3):                 # the touchline is a smooth curve: flags and posts drop out
            cf = np.polyfit(xl[keep], yl[keep], 4)
            keep = np.abs(yl - np.polyval(cf, xl)) < tol
        xl, yl = xl[keep], yl[keep]
        if len(xl) > 50 and xl.min() < hx(bot) - 0.25 * w and xl.max() > hx(bot) + 0.25 * w:
            out["corner_left"] = (float(xl.min()), float(np.polyval(cf, xl.min())))
            out["corner_right"] = (float(xl.max()), float(np.polyval(cf, xl.max())))
    # centre circle: white pixels close to the far end of the halfway line, off the line itself
    dx = np.abs(xs - hx(ys))
    band = (ys >= top - 2) & (ys < top + 0.25 * (bot - top)) & (dx > 3) & (dx < 0.07 * w)
    if band.sum() > 40:
        pts = np.stack([xs[band], ys[band]], 1).astype(np.float32)
        (ex, ey), (ma, mi), ang = cv2.fitEllipse(pts)
        if 0.02 * w < max(ma, mi) < 0.2 * w and abs(ex - hx(ey)) < 0.02 * w:
            t = np.linspace(0, 2 * np.pi, 720)
            ra, rb, r = ma / 2, mi / 2, np.radians(ang)
            px = ex + ra * np.cos(t) * np.cos(r) - rb * np.sin(t) * np.sin(r)
            py = ey + ra * np.cos(t) * np.sin(r) + rb * np.sin(t) * np.cos(r)
            out["circle_left"] = (float(px.min()), float(py[px.argmin()]))
            out["circle_right"] = (float(px.max()), float(py[px.argmax()]))
            on = np.abs(px - hx(py)) < 2
            if on.sum() >= 2:
                out["circle_far"] = (float(hx(py[on].min())), float(py[on].min()))
                out["circle_near"] = (float(hx(py[on].max())), float(py[on].max()))
    return out


def _orientation(mask):
    """Direction (radians, 0..pi) of the white marking at each pixel, from the blurred mask's gradient."""
    m = cv2.GaussianBlur(mask.astype(np.float32) / 255, (0, 0), 2.0)
    gx, gy = cv2.Sobel(m, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(m, cv2.CV_32F, 0, 1, ksize=3)
    # structure tensor, smoothed: the marking runs across the dominant gradient
    jxx, jyy, jxy = (cv2.GaussianBlur(v, (0, 0), 3.0) for v in (gx * gx, gy * gy, gx * gy))
    normal = 0.5 * np.arctan2(2 * jxy, jxx - jyy)
    return (normal + np.pi / 2) % np.pi


def _match(tree, ori_pts, uv, tan_uv, radius, max_angle=np.radians(25)):
    """For each projected model point: the nearest white pixel within radius whose marking runs the same way."""
    d, j = tree.query(uv, k=8, distance_upper_bound=radius)
    ang = np.arctan2(tan_uv[:, 1], tan_uv[:, 0]) % np.pi
    out = np.full(len(uv), -1)
    n = tree.n
    for col in range(d.shape[1]):
        jj = j[:, col]
        ok = (out < 0) & np.isfinite(d[:, col]) & (jj < n)
        if not ok.any():
            continue
        diff = np.abs(ori_pts[np.minimum(jj, n - 1)] - ang)
        diff = np.minimum(diff, np.pi - diff)
        good = ok & (diff < max_angle)
        out[good] = jj[good]
    return out


def _anchor_world(name, length, width):
    c, r = width / 2, 9.15
    return {"halfway_near": (length / 2, 0), "halfway_far": (length / 2, width), "corner_left": (0, 0),
            "corner_right": (length, 0), "circle_near": (length / 2, c - r), "circle_far": (length / 2, c + r),
            "circle_left": (length / 2 - r, c), "circle_right": (length / 2 + r, c)}[name]


def _from_anchors(anc: dict, bounds, shape, seed=0, start=None):
    """Camera from the anchor points (least squares from several starts)."""
    from scipy.optimize import least_squares
    names = list(anc)
    img = np.array([anc[k] for k in names], float)
    lo = np.array([b[0] for b in bounds]); hi = np.array([b[1] for b in bounds])

    def resid(p):
        wld = np.array([_anchor_world(k, p[11], p[12]) for k in names], float)
        r = (project(p, wld) - img).ravel()
        return np.where(np.isfinite(r), r, 1e4)

    rng = np.random.default_rng(seed)
    best = None
    for i in range(150 if start is None else 12):
        x0 = lo + rng.random(len(lo)) * (hi - lo)
        if start is not None and i == 0:
            x0 = np.clip(start, lo, hi)
        x0[11:13] = (lo[11:13] + hi[11:13]) / 2
        try:
            r = least_squares(resid, x0, bounds=(lo, hi), max_nfev=400)
        except ValueError:
            continue
        if best is None or r.cost < best.cost:
            best = r
    return best


DEGREE = 5
N_MONO = (DEGREE + 1) * (DEGREE + 2) // 2


def _mono(un, vn):
    return np.stack([un ** i * vn ** (d - i) for d in range(DEGREE + 1) for i in range(d + 1)], 1)


def project_corrected(p, corr, xy, shape):
    """Physical projection plus the smooth stitch correction (two polynomials of degree DEGREE)."""
    uv = project(p, xy)
    if corr is None:
        return uv
    h, w = shape
    M = _mono(uv[:, 0] / w - 0.5, uv[:, 1] / h - 0.5)
    return uv + np.stack([M @ corr[0], M @ corr[1]], 1)


@dataclass
class PanoramaCalibration:
    params: np.ndarray | None
    confidence: float
    scale: float                    # full-resolution pixels per WORK_WIDTH pixel
    reason: str = ""
    detail: dict = field(default_factory=dict)
    corr: np.ndarray | None = None  # 2 x N_MONO stitch-correction coefficients
    work_shape: tuple = (0, 0)
    length: float = 105.0
    width: float = 68.0
    _inv: object = None

    def _work(self, xy):
        return project_corrected(self.params, self.corr, xy, self.work_shape)

    @property
    def ok(self) -> bool:
        return self.params is not None and self.confidence >= PANORAMA_THRESHOLD

    def to_image(self, xy) -> np.ndarray:
        """Pitch metres -> full-resolution panorama pixels."""
        return self._work(np.asarray(xy, float).reshape(-1, 2)) * self.scale

    def to_pitch(self, pts_full) -> np.ndarray:
        """Full-resolution panorama pixels -> pitch metres (x, y); NaN outside the mapped area."""
        if self._inv is None:
            from scipy.interpolate import LinearNDInterpolator
            gx, gy = np.meshgrid(np.arange(-6, self.length + 6.01, 0.5), np.arange(-6, self.width + 6.01, 0.5))
            g = np.stack([gx.ravel(), gy.ravel()], 1)
            self._inv = LinearNDInterpolator(self.to_image(g), g)
        return self._inv(np.asarray(pts_full, float).reshape(-1, 2))

    def as_dict(self) -> dict:
        return dict(model="panorama: cylindrical camera + degree-5 stitch correction", confidence=round(self.confidence, 3),
                    scale=self.scale, length_m=self.length, width_m=self.width, work_shape=list(self.work_shape),
                    params=dict(zip(NAMES, [round(float(v), 4) for v in self.params])) if self.params is not None else None,
                    correction=np.round(self.corr, 4).tolist() if self.corr is not None else None,
                    reason=self.reason, **self.detail)

    @classmethod
    def from_dict(cls, d: dict) -> "PanoramaCalibration":
        return cls(np.array([d["params"][k] for k in NAMES], float), d["confidence"], d["scale"], d.get("reason", ""),
                   {}, np.array(d["correction"], float) if d.get("correction") else None, tuple(d["work_shape"]),
                   d["length_m"], d["width_m"])


def calibrate(background_bgr: np.ndarray, seed: int = 0) -> PanoramaCalibration:
    H0, W0 = background_bgr.shape[:2]
    scale = W0 / WORK_WIDTH
    full = line_mask(background_bgr)          # thin far markings survive only at full resolution
    mask = (cv2.resize(full, (WORK_WIDTH, int(round(H0 / scale))), interpolation=cv2.INTER_AREA) > 40).astype(np.uint8) * 255
    if (mask > 0).mean() < 0.002:
        return PanoramaCalibration(None, 0.0, scale, "no pitch markings found")
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    bounds = [(20, 85), (-60, -0.1), (1, 60), (-30, 30), (-10, 89), (-20, 20),
              (0.05 * w, 1.6 * w), (0.03 * w, 3.2 * w), (0, w), (-5.0 * h, 5.0 * h), (-1.5, 1.5),
              (90, 110), (55, 75)]

    anc = anchors(mask)
    detail = dict(anchors={k: [round(v[0], 1), round(v[1], 1)] for k, v in anc.items()})
    if len(anc) < 5:
        return PanoramaCalibration(None, 0.0, scale, f"only {len(anc)} anchor points found on the markings", detail)
    from scipy.spatial import cKDTree
    tree = cKDTree(np.stack([xs, ys], 1).astype(float))
    ori_pts = _orientation(mask)[ys, xs]
    best = None
    p0 = None
    sizes = [(L_, W_) for L_ in (90.0, 95.0, 100.0, 105.0) for W_ in (55.0, 58.0, 60.0, 62.0, 64.0, 66.0, 68.0)]
    for length, width in sizes:
        bl = [b if i < 11 else (v, v) for i, (b, v) in enumerate(zip(bounds, [0] * 11 + [length, width]))]
        fit = _from_anchors(anc, [(lo, hi + 1e-6) for lo, hi in bl], (h, w), seed, start=p0)
        p = fit.x
        if p0 is None:
            p0 = p.copy()
        names = list(anc)
        a_img = np.array([anc[k] for k in names], float)
        a_wld = np.array([_anchor_world(k, length, width) for k in names], float)
        model, tan = markings(length, width, 0.5, tangents=True)
        corr = np.zeros((2, N_MONO))
        for radius in (30, 20, 12, 8, 5, 4, 3):
            uv = project_corrected(p, corr, model, (h, w))
            tan_uv = project_corrected(p, corr, model + 0.3 * tan, (h, w)) - uv
            j = _match(tree, ori_pts, uv, tan_uv, radius)
            m = j >= 0
            base = project(p, np.concatenate([model[m], a_wld]))
            tgt = np.concatenate([tree.data[j[m]], a_img])
            wt = np.concatenate([np.ones(m.sum()), np.full(len(a_wld), 0.3 * max(1, m.sum()))])
            M = _mono(base[:, 0] / w - 0.5, base[:, 1] / h - 0.5) * np.sqrt(wt)[:, None]
            reg = 1e-5 * m.sum() * np.eye(N_MONO)
            for c in range(2):
                y = (tgt[:, c] - base[:, c]) * np.sqrt(wt)
                corr[c] = np.linalg.solve(M.T @ M + reg, M.T @ y)
        uv = project_corrected(p, corr, model, (h, w))
        d, _ = tree.query(uv, distance_upper_bound=12)
        seen = np.isfinite(d)
        hit = float((d[seen] <= 3).mean()) if seen.any() else 0.0
        cover = float(seen.mean())
        a_err = float(np.sqrt(((project_corrected(p, corr, a_wld, (h, w)) - a_img) ** 2).sum(1).mean()))
        score = hit * min(1.0, cover / 0.5)
        if best is None or score > best[0]:
            best = (score, p, corr, length, width, hit, cover, a_err)
    score, p, corr, length, width, hit, cover, a_err = best
    detail.update(markings_on_white=round(hit, 3), markings_seen=round(cover, 3), anchor_error_px=round(a_err, 2),
                  white_pixels=int(len(xs)))
    out = PanoramaCalibration(p, score, scale, "", detail, corr, (h, w), length, width)
    if score < PANORAMA_THRESHOLD:
        out.reason = f"only {hit:.0%} of the seen markings land on white pixels ({cover:.0%} of them seen)"
    return out


def overlay(background_bgr: np.ndarray, cal: PanoramaCalibration) -> np.ndarray:
    """The fitted markings drawn on the panorama, for checking a fit by eye."""
    img = background_bgr.copy()
    pts = cal.to_image(markings(cal.length, cal.width, 0.25))
    pts = pts[np.isfinite(pts).all(1)].astype(int)
    h, w = img.shape[:2]
    for x, y in pts:
        if 0 <= x < w and 0 <= y < h:
            cv2.circle(img, (int(x), int(y)), 2, (0, 0, 255), -1)
    return img
