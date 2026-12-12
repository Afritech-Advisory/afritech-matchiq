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


def checked_before_receiving(samples, ball_bearing_deg: float) -> tuple[str, str]:
    """samples: [(t_before_reception_s, yaw_deg or None, box_height_px)] in the scan window.

    Returns ("yes" | "no" | "not visible", reason).
    """
    usable = [(t, y) for t, y, h in samples if y is not None and h >= MIN_HEIGHT_PX and 0 <= t <= SCAN_WINDOW_S]
    if len(usable) < MIN_SAMPLES:
        return "not visible", f"{len(usable)} head readings in the {SCAN_WINDOW_S} s before receiving (needs {MIN_SAMPLES})"
    usable.sort(key=lambda s: -s[0])  # oldest first
    away = [_diff(y, ball_bearing_deg) >= SCAN_MIN_TURN_DEG for _, y in usable]
    turned = any(away[:-1]) and not away[-1]
    return ("yes" if turned else "no"), f"{len(usable)} head readings; turned away {sum(away)} time(s)"


def pose_backend():
    """ONNX pose model from AFRITECH_POSE_MODEL, or None (then every read is "not visible")."""
    path = os.environ.get("AFRITECH_POSE_MODEL")
    if not path or not os.path.exists(path):
        return None
    import onnxruntime as ort
    return ort.InferenceSession(path, providers=["CPUExecutionProvider"])
