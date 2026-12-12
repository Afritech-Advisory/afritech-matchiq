"""Afritech tag format, v1.0 and v1.1 (docs/DATA_FORMAT.md).

A tag file is a UTF-8 CSV, one row per event, coordinates on the Opta 0-100 grid with the
tagged team attacking left to right (x = 100 is the opponent's goal line).

v1.0 columns (required: match_id, period, minute, second, team, event):
    match_id, period, minute, second, team, jersey, player, event, outcome,
    x, y, end_x, end_y, video_time_s, notes

v1.1 adds (all optional, blank = not recorded):
    format_version      "1.1" (missing means 1.0)
    video_frame_index   frame number in the video file the KeyFrame was taken from
    period_video_start_s  where this period's kick-off sits in the video, seconds
    control_state       in control | under pressure | contested
    directness          direct | patient
    cutback             available | taken | missed | none
    checked_before_receiving  yes | no | not visible
    seen_open_side      open | tight | none
    source              auto_video | 360 | tracking | tagged (v1.0 files read as "tagged")
    confidence          0 to 1, automatic outputs only

Since 12 Dec 2026 tags are produced by the automatic pipeline (afritech_matchdata.pipeline) or
by a connector, never by hand. "tagged" is kept only so older v1.0 files still load.

The reader handles blank jerseys, extra time (periods 3 and 4, penalties 5) and event types we
have not named before; it rejects files with a clear message, and it leaves possession and ball
state empty because the tags do not record them.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field, fields
from typing import Any, Iterable

V10_REQUIRED = ("match_id", "period", "minute", "second", "team", "event")
V10_COLUMNS = ("match_id", "period", "minute", "second", "team", "jersey", "player", "event", "outcome",
               "x", "y", "end_x", "end_y", "video_time_s", "notes")
V11_COLUMNS = V10_COLUMNS + ("format_version", "video_frame_index", "period_video_start_s", "control_state",
                             "directness", "cutback", "checked_before_receiving", "seen_open_side",
                             "source", "confidence")

ENUMS = {
    "control_state": ("in control", "under pressure", "contested"),
    "directness": ("direct", "patient"),
    "cutback": ("available", "taken", "missed", "none"),
    "checked_before_receiving": ("yes", "no", "not visible"),
    "seen_open_side": ("open", "tight", "none"),
    "source": ("auto_video", "360", "tracking", "tagged"),
}
KNOWN_EVENTS = {"pass", "reception", "carry", "shot", "goal", "cutback", "corner", "cross", "dribble", "tackle",
                "interception", "clearance", "foul", "card", "save", "throw-in", "free kick", "penalty", "substitution"}


class TagFormatError(ValueError):
    pass


@dataclass
class Tag:
    match_id: str
    period: int
    minute: int
    second: int
    team: str
    event: str
    jersey: int | None = None
    player: str | None = None
    outcome: str | None = None
    x: float | None = None
    y: float | None = None
    end_x: float | None = None
    end_y: float | None = None
    video_time_s: float | None = None
    notes: str | None = None
    format_version: str = "1.0"
    video_frame_index: int | None = None
    period_video_start_s: float | None = None
    control_state: str | None = None
    directness: str | None = None
    cutback: str | None = None
    checked_before_receiving: str | None = None
    seen_open_side: str | None = None
    source: str = "tagged"
    confidence: float | None = None
    possession: Any = None      # not recorded by the tags: always empty
    ball_state: Any = None      # not recorded by the tags: always empty
    known_event: bool = True
    raw: dict = field(default_factory=dict)

    def match_seconds(self) -> int:
        return self.minute * 60 + self.second


def _num(v, kind, col, line):
    v = (v or "").strip()
    if v == "":
        return None
    try:
        return int(float(v)) if kind is int else float(v)
    except ValueError:
        raise TagFormatError(f"line {line}: column '{col}' should be a number, found {v!r}") from None


def read_tags(source: str | io.TextIOBase) -> list[Tag]:
    """Read a v1.0 or v1.1 tag file (path or open text stream)."""
    fh = open(source, newline="", encoding="utf-8-sig") if isinstance(source, str) else source
    try:
        rd = csv.DictReader(fh)
        if rd.fieldnames is None:
            raise TagFormatError("the file is empty: no header row")
        header = [h.strip() for h in rd.fieldnames]
        missing = [c for c in V10_REQUIRED if c not in header]
        if missing:
            raise TagFormatError(f"missing required column(s): {', '.join(missing)}")
        out = []
        for i, row in enumerate(rd, start=2):
            row = {k.strip(): (v if v is not None else "") for k, v in row.items() if k is not None}
            if not any(str(v).strip() for v in row.values()):
                continue
            version = (row.get("format_version") or "1.0").strip() or "1.0"
            if version not in ("1.0", "1.1"):
                raise TagFormatError(f"line {i}: format_version {version!r} is not 1.0 or 1.1")
            period = _num(row.get("period"), int, "period", i)
            if period is None or not 1 <= period <= 5:
                raise TagFormatError(f"line {i}: period must be 1 to 5 (3 and 4 extra time, 5 penalties)")
            minute = _num(row.get("minute"), int, "minute", i)
            second = _num(row.get("second"), int, "second", i)
            if minute is None or second is None or not 0 <= second < 60 or minute < 0 or minute > 150:
                raise TagFormatError(f"line {i}: minute/second out of range")
            ev = (row.get("event") or "").strip().lower()
            if not ev:
                raise TagFormatError(f"line {i}: event is blank")
            kw: dict[str, Any] = dict(match_id=row["match_id"].strip(), period=period, minute=minute, second=second,
                                      team=row["team"].strip(), event=ev, format_version=version,
                                      known_event=ev in KNOWN_EVENTS, raw=dict(row))
            kw["jersey"] = _num(row.get("jersey"), int, "jersey", i)
            for c in ("x", "y", "end_x", "end_y"):
                v = _num(row.get(c), float, c, i)
                if v is not None and not -1 <= v <= 101:
                    raise TagFormatError(f"line {i}: {c}={v} is off the Opta 0-100 grid")
                kw[c] = v
            kw["video_time_s"] = _num(row.get("video_time_s"), float, "video_time_s", i)
            kw["video_frame_index"] = _num(row.get("video_frame_index"), int, "video_frame_index", i)
            kw["period_video_start_s"] = _num(row.get("period_video_start_s"), float, "period_video_start_s", i)
            kw["confidence"] = _num(row.get("confidence"), float, "confidence", i)
            for c in ("player", "outcome", "notes"):
                kw[c] = (row.get(c) or "").strip() or None
            for c, allowed in ENUMS.items():
                v = (row.get(c) or "").strip().lower()
                if v:
                    if v not in allowed:
                        raise TagFormatError(f"line {i}: {c}={v!r}; allowed: {', '.join(allowed)}")
                    kw[c] = v
            if kw.get("source", "tagged") != "tagged" and kw.get("confidence") is None:
                raise TagFormatError(f"line {i}: automatic rows ({kw['source']}) must carry a confidence value")
            out.append(Tag(**kw))
        return out
    finally:
        if isinstance(source, str):
            fh.close()


def write_tags(tags: Iterable[Tag], dest: str | io.TextIOBase) -> None:
    """Write tags as v1.1."""
    fh = open(dest, "w", newline="", encoding="utf-8") if isinstance(dest, str) else dest
    try:
        w = csv.DictWriter(fh, fieldnames=V11_COLUMNS)
        w.writeheader()
        for t in tags:
            d = {c: getattr(t, c) for c in V11_COLUMNS}
            d["format_version"] = "1.1"
            w.writerow({k: ("" if v is None else v) for k, v in d.items()})
    finally:
        if isinstance(dest, str):
            fh.close()
