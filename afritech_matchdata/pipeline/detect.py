"""Player and ball detection with YOLOX (Apache-2.0, Megvii) through ONNX Runtime (MIT).

Weights are the official COCO release on GitHub (Megvii-BaseDetection/YOLOX, tag 0.1.1rc0):
person = class 0, sports ball = class 32. get_model() downloads them once and checks the SHA-256.
The frame is cut into overlapping tiles at 3x scale so 20-40 px players and the ball on a wide broadcast shot
are seen; boxes are merged with non-maximum suppression.
"""
from __future__ import annotations

import hashlib
import os
import urllib.request
from dataclasses import dataclass

import numpy as np

MODELS = {
    "yolox_s": ("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
                "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"),
    "yolox_m": ("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_m.onnx",
                "21ff6cfdeb53b013bac2249599e55f00bff3cfdfdab37ed7a4620818c1d15b3f"),
}
CACHE = os.environ.get("AFRITECH_MODEL_DIR", os.path.join(os.path.expanduser("~"), ".cache", "afritech"))
PERSON, BALL = 0, 32


@dataclass
class Detection:
    x0: float
    y0: float
    x1: float
    y1: float
    score: float
    cls: int

    @property
    def foot(self):
        return ((self.x0 + self.x1) / 2, self.y1)

    @property
    def centre(self):
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    @property
    def h(self):
        return self.y1 - self.y0


def get_model(name: str = "yolox_m") -> str:
    url, sha = MODELS[name]
    path = os.path.join(CACHE, f"{name}.onnx")
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)
    h = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if h != sha:
        raise RuntimeError(f"{path}: checksum {h} does not match the published release")
    return path


class Detector:
    def __init__(self, name: str = "yolox_m", size: int = 640, threads: int | None = None):
        import onnxruntime as ort
        so = ort.SessionOptions()
        if threads:
            so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(get_model(name), so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.size = size
        strides = [8, 16, 32]
        grids, exp = [], []
        for s in strides:
            n = size // s
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            exp.append(np.full((n * n, 1), s))
        self.grids = np.concatenate(grids).astype(np.float32)
        self.strides = np.concatenate(exp).astype(np.float32)

    def _run(self, tile: np.ndarray):
        s = self.size
        h, w = tile.shape[:2]
        r = min(s / h, s / w)
        import cv2
        im = cv2.resize(tile, (int(w * r), int(h * r)), interpolation=cv2.INTER_LINEAR)
        pad = np.full((s, s, 3), 114, np.uint8)
        pad[: im.shape[0], : im.shape[1]] = im
        x = pad.transpose(2, 0, 1)[None].astype(np.float32)
        out = self.sess.run(None, {self.inp: x})[0][0]
        out[:, :2] = (out[:, :2] + self.grids) * self.strides
        out[:, 2:4] = np.exp(out[:, 2:4]) * self.strides
        boxes = np.empty((len(out), 4), np.float32)
        boxes[:, 0] = out[:, 0] - out[:, 2] / 2
        boxes[:, 1] = out[:, 1] - out[:, 3] / 2
        boxes[:, 2] = out[:, 0] + out[:, 2] / 2
        boxes[:, 3] = out[:, 1] + out[:, 3] / 2
        boxes /= r
        scores = out[:, 4:5] * out[:, 5:]
        return boxes, scores

    def __call__(self, frame_bgr: np.ndarray, scale: float = 3.0, min_score: float = 0.25) -> list[Detection]:
        import cv2
        big = cv2.resize(frame_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale != 1 else frame_bgr
        H, Wd = big.shape[:2]
        t = self.size
        xs = list(range(0, max(1, Wd - t), int(t * 0.75))) + [max(0, Wd - t)]
        ys = list(range(0, max(1, H - t), int(t * 0.75))) + [max(0, H - t)]
        allb, alls, allc = [], [], []
        for y in sorted(set(ys)):
            for x in sorted(set(xs)):
                tile = big[y:y + t, x:x + t]
                b, sc = self._run(tile)
                for cls in (PERSON, BALL):
                    keep = sc[:, cls] >= (min_score if cls == PERSON else min_score * 0.6)
                    if keep.any():
                        bb = b[keep].copy()
                        bb[:, [0, 2]] += x
                        bb[:, [1, 3]] += y
                        allb.append(bb / scale)
                        alls.append(sc[keep, cls])
                        allc.append(np.full(keep.sum(), cls))
        if not allb:
            return []
        B, S, C = np.concatenate(allb), np.concatenate(alls), np.concatenate(allc)
        out = []
        for cls in (PERSON, BALL):
            m = C == cls
            if not m.any():
                continue
            idx = cv2.dnn.NMSBoxes([[float(a), float(b_), float(c - a), float(d - b_)] for a, b_, c, d in B[m]],
                                   S[m].astype(float).tolist(), 0.0, 0.45)
            idx = np.array(idx).reshape(-1)
            for i in idx:
                a, b_, c, d = B[m][i]
                out.append(Detection(float(a), float(b_), float(c), float(d), float(S[m][i]), cls))
        return out
