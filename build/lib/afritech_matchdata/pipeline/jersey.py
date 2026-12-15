"""Shirt numbers, only where legible.

A number is read only when the player's box is at least MIN_HEIGHT_PX tall and an OCR engine is
installed (optional: easyocr, Apache-2.0, weights from its GitHub releases). Otherwise the jersey
stays blank. A blank jersey is normal and is never filled in by a person or guessed.
"""
from __future__ import annotations

MIN_HEIGHT_PX = 90
MIN_CONFIDENCE = 0.6


def read_number(frame_bgr, det, reader=None):
    """(number or None, reason)."""
    if det.h < MIN_HEIGHT_PX:
        return None, f"player {det.h:.0f} px tall: too small to read a number (needs {MIN_HEIGHT_PX})"
    if reader is None:
        try:
            import easyocr  # noqa: F401  optional
        except ImportError:
            return None, "no OCR engine installed: number left blank"
        import easyocr
        reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    x0, y0, x1, y1 = (int(v) for v in (det.x0, det.y0, det.x1, det.y1))
    crop = frame_bgr[y0: y0 + (y1 - y0) // 2, x0:x1]
    res = reader.readtext(crop, allowlist="0123456789")
    res = [r for r in res if r[2] >= MIN_CONFIDENCE and r[1].isdigit() and 1 <= int(r[1]) <= 99]
    if not res:
        return None, "number not legible"
    best = max(res, key=lambda r: r[2])
    return int(best[1]), f"read with confidence {best[2]:.2f}"
