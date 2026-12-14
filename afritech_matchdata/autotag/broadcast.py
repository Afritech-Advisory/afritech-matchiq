"""Broadcast handling for full-match video: camera cuts, replays and graphics, the scoreboard clock.

    cuts        a new camera angle: HSV histogram distance between sampled frames over CUT_DISTANCE
    graphics    a frame with under GRASS_MIN of its lower two thirds in grass (wipes, lower thirds,
                studio, crowd close-ups); never used for positions or events
    replay      a stretch where the scoreboard clock is not readable for at least REPLAY_MIN_S while
                the picture is football, opened or closed by a graphics frame (the broadcaster's wipe).
                Replays are kept for viewing; every event inside one is marked is_replay and never counted.
    clock       the scoreboard clock read by OCR (RapidOCR, Apache-2.0) inside the scoreboard box. Per
                period a straight line video time -> match clock is fitted to the readings (slope 1,
                median offset, readings more than CLOCK_OUTLIER_S off rejected), so every event gets a
                match clock even where the clock is hidden. A period with fewer than CLOCK_MIN_READS
                readings keeps the kick-off times from match.json instead and says so.
    score       the two score digits beside the clock; a change of score is a goal candidate.

Nothing here is filled in by a person. A frame where a reading is not possible gives None.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import cv2
import numpy as np

CUT_DISTANCE = 0.35
GRASS_MIN = 0.35
REPLAY_MIN_S = 3.0
CLOCK_OUTLIER_S = 20.0
CLOCK_MIN_READS = 5
PERIOD_START_MIN = {1: 0, 2: 45, 3: 90, 4: 105}

_CLOCK = re.compile(r"(\d{1,3})\s*[:.]\s*(\d{2})")
_SCORE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–:]\s*(\d{1,2})(?!\d)")


def hsv_hist(bgr: np.ndarray) -> np.ndarray:
    h = cv2.calcHist([cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
    cv2.normalize(h, h)
    return h


def is_cut(prev_hist, hist) -> bool:
    return prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA) > CUT_DISTANCE


def grass_share(bgr: np.ndarray) -> float:
    """Share of the lower two thirds of the frame that is pitch green (hue 35-85, some saturation)."""
    h = bgr.shape[0]
    hsv = cv2.cvtColor(bgr[h // 3:], cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (35, 40, 40), (85, 255, 255))
    return float(m.mean() / 255.0)


def crop_box(bgr: np.ndarray, box) -> np.ndarray:
    """box = (x0, y0, x1, y1) as shares of width and height."""
    H, W = bgr.shape[:2]
    x0, y0, x1, y1 = box
    return bgr[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]


def parse_clock(text: str) -> float | None:
    """'45:12' -> 2712 s; '105:03' -> 6303 s. Minutes above 130 or seconds above 59 are refused."""
    m = _CLOCK.search(text or "")
    if not m:
        return None
    mi, se = int(m.group(1)), int(m.group(2))
    if mi > 130 or se > 59:
        return None
    return float(mi * 60 + se)


def parse_score(text: str) -> tuple[int, int] | None:
    t = _CLOCK.sub(" ", text or "")
    m = _SCORE.search(t)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    return (a, b) if a <= 20 and b <= 20 else None


class ScoreboardReader:
    """OCR on the scoreboard box. Returns (clock_s, score) per frame, None where unreadable."""

    def __init__(self, box=(0.0, 0.0, 0.4, 0.12)):
        self.box = box
        self.ocr = None
        try:
            from rapidocr_onnxruntime import RapidOCR
            self.ocr = RapidOCR()
        except Exception:      # OCR engine not installed: no clock, no score, said in run.json
            self.ocr = None

    @property
    def available(self) -> bool:
        return self.ocr is not None

    def read(self, bgr: np.ndarray):
        if self.ocr is None:
            return None, None
        crop = crop_box(bgr, self.box)
        if crop.size == 0:
            return None, None
        crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        res, _ = self.ocr(crop)
        text = " ".join(r[1] for r in (res or []) if r[2] >= 0.5)
        return parse_clock(text), parse_score(text)


@dataclass
class ClockFit:
    period: int
    offset_s: float                  # match clock = video time + offset
    n_reads: int
    source: str                      # "scoreboard" | "kick-off time in match.json"
    residual_s: float | None = None

    def clock(self, video_s: float) -> float:
        return video_s + self.offset_s


def fit_clock(period: int, reads: list[tuple[float, float]], kickoff_video_s: float | None) -> ClockFit:
    """reads = [(video_s, clock_s)] inside the period. Median offset, outliers dropped, refit."""
    if len(reads) >= CLOCK_MIN_READS:
        offs = [c - v for v, c in reads]
        med = statistics.median(offs)
        keep = [o for o in offs if abs(o - med) <= CLOCK_OUTLIER_S]
        if len(keep) >= CLOCK_MIN_READS:
            off = statistics.median(keep)
            res = statistics.median([abs(o - off) for o in keep])
            return ClockFit(period, off, len(keep), "scoreboard", round(res, 2))
    if kickoff_video_s is None:
        raise ValueError(f"period {period}: no readable clock and no kick-off time in match.json")
    return ClockFit(period, PERIOD_START_MIN.get(period, 0) * 60 - kickoff_video_s, len(reads),
                    "kick-off time in match.json")


class EditedClock:
    """Edited footage (a film cut from the match): the clock jumps between scenes, so each moment takes the
    nearest scoreboard read within EDITED_MAX_GAP_S, carried on by the time since that read. No read near: no
    clock (the tag keeps its video time only)."""
    MAX_GAP_S = 8.0

    def __init__(self, reads: list[tuple[float, float]]):
        self.reads = sorted(reads)

    def clock(self, t: float) -> float | None:
        best = min(self.reads, key=lambda r: abs(r[0] - t), default=None)
        if best is None or abs(best[0] - t) > self.MAX_GAP_S:
            return None
        return best[1] + (t - best[0])


def period_of(clock_s: float) -> int:
    """Period from a running match clock (minutes 0-45, 45-90, 90-105, 105-120)."""
    m = clock_s / 60.0
    return 1 if m < 45 else 2 if m < 90 else 3 if m < 105 else 4


def clock_text(clock_s: float, period: int) -> str:
    """Broadcast style: added time shown as 45+2:10 after the period's nominal end."""
    end = {1: 45, 2: 90, 3: 105, 4: 120}.get(period)
    m, s = int(clock_s // 60), int(clock_s % 60)
    if end is not None and m >= end:
        return f"{end}+{m - end}:{s:02d}"
    return f"{m}:{s:02d}"


@dataclass
class Segment:
    start_s: float
    end_s: float
    kind: str                         # "live" | "replay" | "graphics"
    frames: list[float] = field(default_factory=list)


def segments(samples: list[dict]) -> list[Segment]:
    """samples: [{t, cut, grass, clock}] in time order -> live / replay / graphics stretches.

    A shot (between two cuts) with grass under GRASS_MIN is graphics. A run of football shots with no
    clock reading for REPLAY_MIN_S or more, touching a graphics shot, is a replay."""
    shots, cur = [], []
    for s in samples:
        if s.get("cut") and cur:
            shots.append(cur)
            cur = []
        cur.append(s)
    if cur:
        shots.append(cur)
    kinds = []
    for sh in shots:
        g = statistics.median([s["grass"] for s in sh])
        kinds.append("graphics" if g < GRASS_MIN else "football")
    out: list[Segment] = []
    i = 0
    while i < len(shots):
        if kinds[i] == "graphics":
            out.append(Segment(shots[i][0]["t"], shots[i][-1]["t"], "graphics", [s["t"] for s in shots[i]]))
            i += 1
            continue
        j = i
        while j < len(shots) and kinds[j] == "football" and all(s.get("clock") is None for s in shots[j]):
            j += 1
        span = (shots[j - 1][-1]["t"] - shots[i][0]["t"]) if j > i else 0
        bracketed = (i > 0 and kinds[i - 1] == "graphics") or (j < len(shots) and kinds[j] == "graphics")
        if j > i and span >= REPLAY_MIN_S and bracketed:
            out.append(Segment(shots[i][0]["t"], shots[j - 1][-1]["t"], "replay",
                               [s["t"] for k in range(i, j) for s in shots[k]]))
            i = j
            continue
        out.append(Segment(shots[i][0]["t"], shots[i][-1]["t"], "live", [s["t"] for s in shots[i]]))
        i += 1
    return out


def score_changes(reads: list[tuple[float, tuple[int, int]]], confirm: int = 3) -> list[tuple[float, int]]:
    """[(video_s, side)] where the score shown changes and holds for `confirm` readings. side 0 home, 1 away."""
    out, cur, pending = [], None, []
    for t, sc in reads:
        if cur is None:
            cur = sc
            continue
        if sc == cur:
            pending = []
            continue
        pending.append((t, sc))
        if len(pending) >= confirm and all(p[1] == sc for p in pending):
            for side in (0, 1):
                for _ in range(max(0, sc[side] - cur[side])):
                    out.append((pending[0][0], side))
            cur, pending = sc, []
    return out


REPROJECTION_MAX_M = 1.0
_MARKS = None


def reprojection_error_m(bgr: np.ndarray, H: np.ndarray, max_points: int = 2000) -> float | None:
    """Median distance in metres from the white-line pixels of the frame, mapped onto the pitch with
    H (image -> pitch, 105 x 68), to the nearest standard pitch marking. None when too few line pixels."""
    global _MARKS
    from scipy.spatial import cKDTree
    from ..pipeline import calibrate as cal
    from ..pipeline.panorama import markings
    if _MARKS is None:
        _MARKS = cKDTree(markings(105.0, 68.0, step=0.25))
    m = cal.line_mask(bgr, cal.grass_mask(bgr))
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    if len(xs) > max_points:
        idx = np.linspace(0, len(xs) - 1, max_points).astype(int)
        xs, ys = xs[idx], ys[idx]
    pts = cv2.perspectiveTransform(np.stack([xs, ys], 1).astype(float).reshape(-1, 1, 2), np.asarray(H, float))
    pts = pts.reshape(-1, 2)
    ok = np.isfinite(pts).all(1) & (pts[:, 0] > -5) & (pts[:, 0] < 110) & (pts[:, 1] > -5) & (pts[:, 1] < 73)
    if ok.sum() < 50:
        return None
    d, _ = _MARKS.query(pts[ok])
    return float(np.median(d))
