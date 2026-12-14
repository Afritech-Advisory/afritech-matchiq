"""The hand-off schema shared by the automatic tagger, the Astra pack and the scorer.

One tags file format serves three readers: Claude Code's automatic tags (stage 1), Astra's
corrected tags (stage 2) and score.py (stages 1 and 3). Columns are fixed by the Astra test
brief (14 Dec 2026, section 5c). Coordinates are on the Opta 0-100 grid with the tagged team
attacking left to right (x = 100 is the opponent's goal line), as in tag format v1.1.

Event types. A goal is tagged once, as event_type "shot" with outcome "goal"; the scorer reads
"goal" from that. A goal ruled out is a shot with outcome "goal disallowed". Penalty-shootout kicks
are event_type "penalty" in period 5 with outcome "scored", "saved" or "missed".
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

TAG_COLUMNS = (
    "tag_id", "video_file", "video_time_s", "match_clock", "period", "team", "jersey", "player_name",
    "event_type", "outcome", "x", "y", "end_x", "end_y", "control_state", "directness", "cutback",
    "checked_before_receiving", "opponents_bypassed", "confidence", "position_source", "is_replay", "source_label",
)
TIMELINE_COLUMNS = ("moment_id", "tag_id", "video_file", "video_time_s", "clip_in_s", "clip_out_s", "match_clock",
                    "period", "team", "event_type", "outcome", "player_name", "score_state", "description",
                    "source_label")
NUMBERS_COLUMNS = ("metric", "team", "period", "value", "computed_from", "source_label")
CORRECTION_COLUMNS = ("correction_id", "tag_id", "field", "old_value", "new_value", "reason", "evidence_time_s",
                      "confidence_high_medium_low")

EVENT_TYPES = (
    "kick_off", "pass", "reception", "carry", "cross", "cutback", "shot", "save", "clearance", "recovery",
    "corner", "free_kick", "throw_in", "foul", "offside", "yellow_card", "red_card", "substitution",
    "penalty", "touch_in_box",
)
SHOT_OUTCOMES = ("goal", "goal disallowed", "saved", "off target", "blocked", "woodwork")
ON_TARGET = {"goal", "saved"}

# Scoring tolerances, SCORECARD_METHOD.md section 3 (seconds of video time).
TOLERANCE_S = {"shot": 2.0, "goal": 2.0, "corner": 2.0, "free_kick": 2.0, "yellow_card": 2.0, "red_card": 2.0,
               "substitution": 2.0, "pass": 1.5, "reception": 1.5, "carry": 1.5, "recovery": 1.5}
DEFAULT_TOLERANCE_S = 2.0   # types the method does not name (clearance, cross, ...): the wider window

SOURCE_AUTO = "Estimated automatically from match video by Afritech Sports"
SOURCE_ASTRA = "Corrected by Astra after checking the video"
SOURCE_REFERENCE = "Our MatchIQ report (verified)"
SOURCE_FOTMOB = "FotMob (Opta) via our MatchIQ report"

PERIOD_BUCKET = {1: "1H", 2: "2H", 3: "ET", 4: "ET", 5: "PEN"}


class SchemaError(ValueError):
    pass


def tolerance(event_type: str) -> float:
    return TOLERANCE_S.get(event_type, DEFAULT_TOLERANCE_S)


def truthy(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "y")


def fnum(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


_CLOCK = re.compile(r"^\s*(\d{1,3})(?:\+(\d{1,2}))?(?::(\d{2}))?\s*'?\s*$")


def clock_s(v) -> float | None:
    """Match clock to seconds: "39:12" -> 2352, "120+1" -> 7260, "6'" -> 360. Blank or unreadable -> None.
    Added time is counted on from the period's nominal end, as the broadcast clock shows it."""
    if v is None:
        return None
    m = _CLOCK.match(str(v))
    if not m:
        return None
    mins, added, secs = int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)
    return float((mins + added) * 60 + secs)


@dataclass
class Tag:
    tag_id: str
    video_time_s: float | None
    period: int | None
    team: str
    event_type: str
    outcome: str = ""
    jersey: str = ""
    player_name: str = ""
    match_clock: str = ""
    x: float | None = None
    y: float | None = None
    end_x: float | None = None
    end_y: float | None = None
    is_replay: bool = False
    confidence: float | None = None
    raw: dict | None = None

    @property
    def types(self) -> set[str]:
        """Types this tag is scored as: a shot that went in is also a goal."""
        t = {self.event_type}
        if self.event_type == "shot" and self.outcome == "goal":
            t.add("goal")
        return t

    @property
    def clock_s(self) -> float | None:
        return clock_s(self.match_clock)


def read_tags(source) -> list[Tag]:
    """Read a tags file in the hand-off schema (path or file object). Extra columns are kept in .raw.
    Required: tag_id, team, event_type, and video_time_s or match_clock on every row."""
    fh = open(source, newline="", encoding="utf-8-sig") if isinstance(source, str) else source
    try:
        rd = csv.DictReader(fh)
        if rd.fieldnames is None:
            return []
        missing = [c for c in ("tag_id", "team", "event_type") if c not in rd.fieldnames]
        if missing:
            raise SchemaError(f"tags file is missing the column(s) {', '.join(missing)}")
        out, seen = [], set()
        for n, r in enumerate(rd, start=2):
            tid = (r.get("tag_id") or "").strip()
            if not tid:
                raise SchemaError(f"line {n}: tag_id is blank")
            if tid in seen:
                raise SchemaError(f"line {n}: tag_id {tid} appears twice")
            seen.add(tid)
            vt = fnum(r.get("video_time_s"))
            if vt is None and clock_s(r.get("match_clock")) is None:
                raise SchemaError(f"line {n}: tag {tid} has neither video_time_s nor match_clock")
            p = fnum(r.get("period"))
            out.append(Tag(tid, vt, int(p) if p is not None else None, (r.get("team") or "").strip(),
                           (r.get("event_type") or "").strip().lower(), (r.get("outcome") or "").strip().lower(),
                           (r.get("jersey") or "").strip(), (r.get("player_name") or "").strip(),
                           (r.get("match_clock") or "").strip(), fnum(r.get("x")), fnum(r.get("y")),
                           fnum(r.get("end_x")), fnum(r.get("end_y")), truthy(r.get("is_replay")),
                           fnum(r.get("confidence")), dict(r)))
        return out
    finally:
        if isinstance(source, str):
            fh.close()


def write_rows(path_or_fh, columns, rows) -> None:
    fh = open(path_or_fh, "w", newline="", encoding="utf-8") if isinstance(path_or_fh, str) else path_or_fh
    try:
        w = csv.DictWriter(fh, fieldnames=list(columns), extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in columns})
    finally:
        if isinstance(path_or_fh, str):
            fh.close()


def read_rows(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def same_team(a: str, b: str, aliases: dict | None = None) -> bool:
    def canon(t):
        t = (t or "").strip().casefold()
        if aliases:
            for name, al in aliases.items():
                if t == name.casefold() or t in (x.casefold() for x in al):
                    return name.casefold()
        return t
    return bool(a) and canon(a) == canon(b)


def same_player(a: Tag, b: Tag) -> bool | None:
    """True/False where both sides name the player (by shirt number or surname), None where either is blank."""
    if a.jersey and b.jersey:
        return a.jersey.lstrip("0") == b.jersey.lstrip("0")
    if a.player_name and b.player_name:
        sa, sb = a.player_name.split()[-1].casefold(), b.player_name.split()[-1].casefold()
        return sa == sb
    return None


def io_text(s: str) -> io.StringIO:
    return io.StringIO(s)
