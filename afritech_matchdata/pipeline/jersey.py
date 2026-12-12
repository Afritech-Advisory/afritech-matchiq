"""Shirt numbers, only where legible.

A number is read only when the player's box is at least MIN_HEIGHT_PX tall and an OCR engine is
installed: RapidOCR (PP-OCR models in ONNX, Apache-2.0, from PyPI as rapidocr-onnxruntime) or
easyocr (Apache-2.0). Otherwise the jersey stays blank. A blank jersey is normal and is never
filled in by a person or guessed. The number is read on the back and the front of the shirt (the
upper half of the box), digits only, 1 to 99.
"""
from __future__ import annotations

MIN_HEIGHT_PX = 90
MIN_CONFIDENCE = 0.6
_READER = None


class _Rapid:
    """RapidOCR wrapped to easyocr's readtext() shape: [(box, text, confidence)]."""

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.eng = RapidOCR()

    def readtext(self, crop, allowlist="0123456789"):
        res, _ = self.eng(crop, use_det=False, use_cls=False, use_rec=True)
        out = []
        for r in res or []:
            text, conf = r[0], float(r[1])
            text = "".join(c for c in text if c in allowlist)
            if text:
                out.append((None, text, conf))
        return out


def default_reader():
    """RapidOCR, else easyocr, else None. Loaded once."""
    global _READER
    if _READER is None:
        try:
            _READER = _Rapid()
        except ImportError:
            try:
                import easyocr
                _READER = easyocr.Reader(["en"], gpu=False, verbose=False)
            except ImportError:
                _READER = False
    return _READER or None


def read_number(frame_bgr, det, reader=None):
    """(number or None, reason)."""
    if det.h < MIN_HEIGHT_PX:
        return None, f"player {det.h:.0f} px tall: too small to read a number (needs {MIN_HEIGHT_PX})"
    if reader is None:
        reader = default_reader()
        if reader is None:
            return None, "no OCR engine installed: number left blank"
    x0, y0, x1, y1 = (max(0, int(v)) for v in (det.x0, det.y0, det.x1, det.y1))
    crop = frame_bgr[y0 + (y1 - y0) // 8: y0 + (y1 - y0) // 2, x0:x1]
    if crop.size == 0:
        return None, "number not legible"
    res = reader.readtext(crop, allowlist="0123456789")
    res = [r for r in res if r[2] >= MIN_CONFIDENCE and r[1].isdigit() and 1 <= int(r[1]) <= 99]
    if not res:
        return None, "number not legible"
    best = max(res, key=lambda r: r[2])
    return int(best[1]), f"read with confidence {best[2]:.2f}"
