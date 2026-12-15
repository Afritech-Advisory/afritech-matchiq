"""Pitch frame used everywhere in the package.

Afritech pitch: 105 x 68 m, origin at the bottom-left corner seen from the main camera,
x along the touchline (0 to 105), y across the pitch (0 to 68). In a KeyFrame the team in
possession always attacks towards x = 105 unless ``attacking_direction`` says "left".

Conversions to and from the Opta 0-100 grid and the StatsBomb 120 x 80 grid go through
mplsoccer's Standardizer, the same routine the chart kit's standardize() wraps.
"""
from __future__ import annotations

import numpy as np
from mplsoccer import Standardizer

from . import PITCH_LENGTH as L, PITCH_WIDTH as W

_STD = {}


def _std(src: str, dst: str) -> Standardizer:
    key = (src, dst)
    if key not in _STD:
        kw = {}
        if src == "afritech":
            kw.update(pitch_from="custom", length_from=L, width_from=W)
        else:
            kw.update(pitch_from=src)
        if dst == "afritech":
            kw.update(pitch_to="custom", length_to=L, width_to=W)
        else:
            kw.update(pitch_to=dst)
        _STD[key] = Standardizer(**kw)
    return _STD[key]


def standardize(x, y, src: str = "opta", dst: str = "afritech"):
    """Convert coordinates between pitch types ("opta", "statsbomb", "afritech", any mplsoccer type).

    StatsBomb's y axis runs top to bottom; mplsoccer handles the flip, so the result is in
    the Afritech frame described above.
    """
    x = np.atleast_1d(np.asarray(x, dtype=float))
    y = np.atleast_1d(np.asarray(y, dtype=float))
    if src == dst:
        return x, y
    return _std(src, dst).transform(x, y)


def to_opta(x, y):
    return standardize(x, y, "afritech", "opta")


def from_opta(x, y):
    return standardize(x, y, "opta", "afritech")


# Line markings in the Afritech frame (left goal at x=0), used by the calibrator and the renderer.
BOX_DEPTH, BOX_HALF = 16.5, 20.16
SIX_DEPTH, SIX_HALF = 5.5, 9.16
GOAL_HALF = 3.66
SPOT = 11.0
HALF_SPACE_BANDS = ((W / 2 - BOX_HALF, W / 2 - SIX_HALF), (W / 2 + SIX_HALF, W / 2 + BOX_HALF))
