"""Team split by kit colour.

The torso of each detected person (rows 20-50 % of the box, grass pixels removed) gives a mean
colour in CIE Lab. Each person goes to the nearest kit in the match's kit list, which comes from
the fixture record (e.g. {"Japan": "blue", "Nigeria": "white", "referee": "orange"}), not from a
person tagging players. A person further than MAX_KIT_DISTANCE from every kit is "unknown" and is
left out of every count (usually a goalkeeper in a third colour, an official or a ball-boy).
"""
from __future__ import annotations

import cv2
import numpy as np

KIT_COLOURS = {  # BGR
    "white": (235, 235, 235), "blue": (170, 70, 20), "navy": (90, 30, 20), "sky blue": (230, 170, 90),
    "red": (40, 40, 210), "green": (60, 150, 40), "yellow": (40, 220, 240), "orange": (30, 130, 245),
    "black": (25, 25, 25), "purple": (130, 40, 110), "grey": (140, 140, 140), "pink": (180, 120, 240),
}
MAX_KIT_DISTANCE = 42.0


def _lab(bgr):
    return cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2LAB)[0, 0].astype(float)


def torso_colour(frame_bgr, det):
    x0, y0, x1, y1 = (int(round(v)) for v in (det.x0, det.y0, det.x1, det.y1))
    h = y1 - y0
    crop = frame_bgr[max(0, y0 + int(0.2 * h)): max(0, y0 + int(0.5 * h)), max(0, x0): max(0, x1)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    keep = ~((hsv[..., 0] > 30) & (hsv[..., 0] < 90) & (hsv[..., 1] > 50))
    px = crop[keep]
    if len(px) < 6:
        return None
    lab = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float)
    return np.median(lab, axis=0)


def assign(frame_bgr, dets, kits: dict[str, str | tuple], iterations: int = 6):
    """[(team or "unknown", distance)] for each detection.

    The kit colours from the fixture record seed a k-means in Lab space, which then adapts the
    centres to this frame's light (floodlights, shade). A person further than MAX_KIT_DISTANCE from
    the adapted centre is "unknown".
    """
    names = list(kits)
    cents = np.array([_lab(KIT_COLOURS[c] if isinstance(c, str) else c) for c in kits.values()])
    cols = [torso_colour(frame_bgr, d) for d in dets]
    X = np.array([c for c in cols if c is not None]) if any(c is not None for c in cols) else np.zeros((0, 3))
    wts = np.array([0.5, 1.0, 1.0])

    def dist(a, b):
        return np.sqrt((((a - b) ** 2) * wts).sum(-1))

    for _ in range(iterations if len(X) else 0):
        D = np.stack([dist(X, c) for c in cents], 1)
        lab = D.argmin(1)
        for k in range(len(cents)):
            m = (lab == k) & (D[:, k] < 2.2 * MAX_KIT_DISTANCE)
            if m.sum() >= 2:
                cents[k] = 0.5 * cents[k] + 0.5 * X[m].mean(0)
    out = []
    for c in cols:
        if c is None:
            out.append(("unknown", None))
            continue
        D = dist(c[None], cents)[0] if False else np.array([dist(c, k) for k in cents])
        k = int(D.argmin())
        # second-best must be clearly further, otherwise the kit is ambiguous
        srt = np.sort(D)
        ok = D[k] <= MAX_KIT_DISTANCE and (len(srt) < 2 or srt[1] - srt[0] > 6)
        out.append((names[k] if ok else "unknown", float(D[k])))
    return out
