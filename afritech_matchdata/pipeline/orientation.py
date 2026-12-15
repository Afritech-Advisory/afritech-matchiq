"""Head and body orientation, and the "checked before receiving" read.

Orientation comes from COCO-17 keypoints (nose, eyes, ears, shoulders) of an open-source pose
model (for example RTMPose from MMPose, Apache-2.0, exported to ONNX; set AFRITECH_POSE_MODEL to
its path). The read follows the scanning literature (Jordet; Bekkers 2026): a player has
"checked" when, in the SCAN_WINDOW_S seconds before the ball reaches them, their head turns at
least once away from the ball by SCAN_MIN_TURN_DEG or more, and turns back.

It is "not visible" when the receiver is too small for keypoints (box under MIN_HEIGHT_PX), when
the pose model is not installed, or when fewer than MIN_SAMPLES head readings exist in the
window. "not visible" is never turned into "no".
"""
from __future__ import annotations

import math
import os

MIN_HEIGHT_PX = 80
SCAN_WINDOW_S = 1.5
SCAN_MIN_TURN_DEG = 60.0
MIN_SAMPLES = 4
KP_CONF = 0.4
NOSE, LEYE, REYE, LEAR, REAR, LSH, RSH = 0, 1, 2, 3, 4, 5, 6


def head_yaw(kps) -> float | None:
    """Image-plane facing angle (degrees, 0 = facing image right) from COCO keypoints [(x, y, conf)].

    Uses the vector from the ear midpoint to the nose when both are confident, else the shoulder
    normal. Returns None when the keypoints are not confident enough.
    """
    k = lambda i: kps[i] if kps[i][2] >= KP_CONF else None
    nose, le, re = k(NOSE), k(LEAR), k(REAR)
    if nose and (le or re):
        ears = [e for e in (le, re) if e]
        ex = sum(e[0] for e in ears) / len(ears)
        ey = sum(e[1] for e in ears) / len(ears)
        return math.degrees(math.atan2(-(nose[1] - ey), nose[0] - ex))
    ls, rs = k(LSH), k(RSH)
    if ls and rs and nose:
        mx, my = (ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2
        return math.degrees(math.atan2(-(nose[1] - my), nose[0] - mx))
    return None


def _diff(a, b):
    return abs((a - b + 180) % 360 - 180)


def checked_before_receiving(samples, ball_bearing_deg: float | None = None) -> tuple[str, str]:
    """samples: [(t_before_reception_s, yaw_deg or None, box_height_px[, ball_bearing_deg])] in the scan window.

    The bearing to the ball may be given once (ball_bearing_deg) or per sample (fourth item), since
    the ball moves while the receiver scans. Returns ("yes" | "no" | "not visible", reason).
    """
    usable = []
    for s in samples:
        t, y, h = s[:3]
        b = s[3] if len(s) > 3 and s[3] is not None else ball_bearing_deg
        if y is not None and b is not None and h >= MIN_HEIGHT_PX and 0 <= t <= SCAN_WINDOW_S:
            usable.append((t, y, b))
    if len(usable) < MIN_SAMPLES:
        return "not visible", f"{len(usable)} head readings in the {SCAN_WINDOW_S} s before receiving (needs {MIN_SAMPLES})"
    usable.sort(key=lambda s: -s[0])  # oldest first
    away = [_diff(y, b) >= SCAN_MIN_TURN_DEG for _, y, b in usable]
    turned = any(away[:-1]) and not away[-1]
    return ("yes" if turned else "no"), f"{len(usable)} head readings; turned away {sum(away)} time(s)"


def bearing(frm, to) -> float:
    """Image-plane angle (degrees, same convention as head_yaw) from point frm to point to."""
    return math.degrees(math.atan2(-(to[1] - frm[1]), to[0] - frm[0]))


POSE_URL = ("https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/"
            "rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip")
POSE_SHA256 = "f7fbb6c5c11a1bb70f3d445e4ddec5d144ea89ad5649c081ef976f9b24a0b741"


def pose_model_path(download: bool = True) -> str | None:
    """AFRITECH_POSE_MODEL, else RTMPose-m (body7, ONNX, MMPose model zoo, Apache-2.0) in the model
    folder, downloaded once from OpenMMLab and checked by sha256. None when it cannot be had."""
    path = os.environ.get("AFRITECH_POSE_MODEL")
    if path and os.path.exists(path):
        return path
    from .detect import CACHE
    base = os.path.join(CACHE, "rtmpose-m")
    target = os.path.join(base, "end2end.onnx")
    if os.path.exists(target):
        return target
    if not download:
        return None
    import hashlib
    import io
    import urllib.request
    import zipfile
    try:
        data = urllib.request.urlopen(POSE_URL, timeout=120).read()
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != POSE_SHA256:
        raise RuntimeError("RTMPose download does not match the published release")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.endswith("end2end.onnx"))
        os.makedirs(base, exist_ok=True)
        open(target + ".part", "wb").write(z.read(name))
        os.replace(target + ".part", target)
    return target


class Pose:
    """RTMPose (MMPose, Apache-2.0) top-down keypoints from its ONNX export: 17 COCO keypoints per box.

    Pre- and post-processing follow the model's pipeline.json: box centre and scale with padding 1.25,
    affine crop to 192 x 256, ImageNet mean and std on RGB, SimCC decoding with split ratio 2.
    """
    W, H, PAD, SPLIT = 192, 256, 1.25, 2.0
    MEAN = (123.675, 116.28, 103.53)
    STD = (58.395, 57.12, 57.375)

    def __init__(self, path: str, threads: int | None = None):
        import onnxruntime as ort
        so = ort.SessionOptions()
        if threads:
            so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])

    def keypoints(self, bgr, box) -> list[tuple[float, float, float]]:
        import cv2
        import numpy as np
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = (x1 - x0) * self.PAD, (y1 - y0) * self.PAD
        if w * self.H > h * self.W:
            h = w * self.H / self.W
        else:
            w = h * self.W / self.H
        src = np.float32([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx - w / 2, cy + h / 2]])
        dst = np.float32([[0, 0], [self.W, 0], [0, self.H]])
        m = cv2.getAffineTransform(src, dst)
        crop = cv2.warpAffine(bgr, m, (self.W, self.H), flags=cv2.INTER_LINEAR)
        img = ((crop[:, :, ::-1].astype(np.float32) - np.float32(self.MEAN)) / np.float32(self.STD)).astype(np.float32)
        sx, sy = self.sess.run(None, {"input": img.transpose(2, 0, 1)[None]})
        ix, iy = sx[0].argmax(-1), sy[0].argmax(-1)
        conf = np.minimum(sx[0].max(-1), sy[0].max(-1))
        inv = cv2.invertAffineTransform(m)
        out = []
        for k in range(len(ix)):
            px, py = ix[k] / self.SPLIT, iy[k] / self.SPLIT
            out.append((float(inv[0, 0] * px + inv[0, 1] * py + inv[0, 2]),
                        float(inv[1, 0] * px + inv[1, 1] * py + inv[1, 2]), float(conf[k])))
        return out


def pose_backend(threads: int | None = None):
    """The pose model, or None when it is not installed (then every read is "not visible")."""
    path = pose_model_path()
    return Pose(path, threads) if path else None
