"""Confidence labels per metric and the small-sample rules.

Every number shown to a reader carries one of three labels:
    measured                 from tracking data or StatsBomb 360 freeze frames
    estimated from video     placed by the automatic pipeline (SOURCE_LABEL)
    small sample             "Seen in N matches" when N is below MIN_MATCHES_FOR_RATE
A percentile radar is refused under MIN_RADAR_PEERS comparison players (existing rule).
"""
from __future__ import annotations

from . import SOURCE_LABEL

MIN_RADAR_PEERS = 10
MIN_MATCHES_FOR_RATE = 3

LABELS = {"tracking": "measured", "360": "measured", "auto_video": "estimated from video"}


class SampleTooSmall(ValueError):
    pass


def label(source: str, n_matches: int | None = None) -> str:
    base = LABELS.get(source)
    if base is None:
        raise ValueError(f"unknown source {source!r}")
    if n_matches is not None and n_matches < MIN_MATCHES_FOR_RATE:
        return f"{base}; seen in {n_matches} match{'es' if n_matches != 1 else ''}"
    return base


def source_line(source: str, credit: str | None = None) -> str:
    """The line printed under every still."""
    if source == "auto_video":
        return SOURCE_LABEL
    if source == "360":
        return "Positions measured: StatsBomb Open Data 360 freeze frame (shaded area: outside the camera view)"
    return "Positions measured from tracking data"


def seen_in(n: int) -> str:
    return f"Seen in {n} match" + ("es" if n != 1 else "")


def require_radar_peers(n_peers: int) -> None:
    if n_peers < MIN_RADAR_PEERS:
        raise SampleTooSmall(f"a percentile radar needs at least {MIN_RADAR_PEERS} comparison players; got {n_peers}")


def sure(moment: dict, threshold: float = 0.5) -> bool:
    """Whether a moment may be counted or shown: one under the threshold is left out.
    No confidence given is not a low one: older automatic moments carry none, and their source label says estimated."""
    c = moment.get("confidence")
    return c is None or c >= threshold


def keep(value, confidence: float | None, threshold: float = 0.5):
    """Return value only when its confidence clears the threshold; otherwise None (left out, never guessed)."""
    if confidence is None or confidence < threshold:
        return None
    return value
