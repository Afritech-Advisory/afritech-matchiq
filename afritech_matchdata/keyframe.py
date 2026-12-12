"""KeyFrame schema v1: one moment of a match with every visible player placed.

Fields (see docs/KEYFRAME_FORMAT.md):
    match_id, period, video_file, video_frame_index, video_time_s, game_clock,
    source            "tracking" | "360" | "auto_video"
    players           [{team, jersey, x, y, vx?, vy?, visible, confidence?, role?, actor?, name?}]
    ball              {x, y, z?, confidence?} or None when the ball was not detected
    attacking_direction  "right" (team in possession attacks x = 105) or "left"
    confidence        "measured" | "estimated"
    team_in_possession, event_id, homography (3x3 image -> pitch, auto_video only),
    calibration_confidence, notes, extra (anything else, kept as is)

Coordinates are metres on the 105 x 68 Afritech pitch (afritech_matchdata.pitch).
Positions below the confidence threshold are never stored: a player we could not place is
simply absent, and ``n_not_placed`` records how many detections were dropped.

CDF v1.0 mapping (Common Data Format, Anzer et al. 2025) where the field exists there:
    match_id -> meta.match.id, period -> period, game_clock -> timestamp/clock,
    players[].x/y -> team.players[].x/y (metres, centre origin in CDF: use to_cdf()),
    ball.x/y/z -> ball.x/y/z, video_frame_index -> frame_id.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from . import PITCH_LENGTH as L, PITCH_WIDTH as W
from .pitch import standardize

SCHEMA_VERSION = "keyframe-1"
SOURCES = ("tracking", "360", "auto_video")
CONFIDENCE = ("measured", "estimated")
DIRECTIONS = ("right", "left")
CONFIDENCE_THRESHOLD = 0.5


class KeyFrameError(ValueError):
    pass


@dataclass
class Player:
    team: str
    x: float
    y: float
    jersey: int | None = None
    visible: bool = True
    vx: float | None = None
    vy: float | None = None
    confidence: float | None = None
    role: str | None = None          # "GK", "outfield", "referee" (referees are never counted)
    actor: bool = False              # the player on the ball in this moment
    name: str | None = None
    orientation_deg: float | None = None  # body facing, 0 = towards x+, only when measured

    def as_dict(self):
        return {k: v for k, v in asdict(self).items() if v is not None and not (k == "actor" and v is False)}


@dataclass
class Ball:
    x: float
    y: float
    z: float | None = None
    confidence: float | None = None

    def as_dict(self):
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class KeyFrame:
    match_id: str
    period: int
    source: str
    players: list[Player]
    ball: Ball | None = None
    video_file: str | None = None
    video_frame_index: int | None = None
    video_time_s: float | None = None
    game_clock: str | None = None
    attacking_direction: str = "right"
    confidence: str = "estimated"
    team_in_possession: str | None = None
    event_id: str | None = None
    homography: list[list[float]] | None = None
    calibration_confidence: float | None = None
    n_not_placed: int = 0
    notes: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    schema: str = SCHEMA_VERSION

    # ------------------------------------------------------------------ checks
    def validate(self) -> "KeyFrame":
        if self.source not in SOURCES:
            raise KeyFrameError(f"source must be one of {SOURCES}, got {self.source!r}")
        if self.confidence not in CONFIDENCE:
            raise KeyFrameError(f"confidence must be one of {CONFIDENCE}, got {self.confidence!r}")
        if self.attacking_direction not in DIRECTIONS:
            raise KeyFrameError(f"attacking_direction must be 'right' or 'left', got {self.attacking_direction!r}")
        if self.source == "auto_video" and self.confidence != "estimated":
            raise KeyFrameError("frames placed automatically from video are 'estimated', never 'measured'")
        if not isinstance(self.period, int) or self.period < 1 or self.period > 5:
            raise KeyFrameError(f"period must be 1 to 5 (3 and 4 are extra time, 5 penalties), got {self.period!r}")
        for p in self.players:
            if not (-5 <= p.x <= L + 5 and -5 <= p.y <= W + 5):
                raise KeyFrameError(f"player {p.team} #{p.jersey} at ({p.x:.1f}, {p.y:.1f}) is off the 105 x 68 pitch")
            if p.confidence is not None and p.confidence < CONFIDENCE_THRESHOLD:
                raise KeyFrameError("a player below the confidence threshold must be left out, not stored")
            if p.jersey is not None and not isinstance(p.jersey, int):
                raise KeyFrameError(f"jersey must be a whole number or blank, got {p.jersey!r}")
        if self.ball is not None and self.ball.confidence is not None and self.ball.confidence < CONFIDENCE_THRESHOLD:
            raise KeyFrameError("a ball below the confidence threshold must be stored as None")
        return self

    # ------------------------------------------------------------------ views
    def team(self, team: str, outfield_only: bool = False) -> list[Player]:
        out = [p for p in self.players if p.team == team and p.role != "referee"]
        if outfield_only:
            out = [p for p in out if p.role != "GK"]
        return out

    def opponents_of(self, team: str, outfield_only: bool = False) -> list[Player]:
        out = [p for p in self.players if p.team != team and p.role != "referee" and p.team != "referee"]
        if outfield_only:
            out = [p for p in out if p.role != "GK"]
        return out

    def actor(self) -> Player | None:
        return next((p for p in self.players if p.actor), None)

    def normalised(self) -> "KeyFrame":
        """Copy in which the team in possession attacks towards x = 105."""
        if self.attacking_direction == "right":
            return self
        flip = lambda x, y: (L - x, W - y)
        ps = []
        for p in self.players:
            d = p.as_dict()
            d["x"], d["y"] = flip(p.x, p.y)
            if p.vx is not None:
                d["vx"], d["vy"] = -p.vx, -(p.vy or 0.0)
            if p.orientation_deg is not None:
                d["orientation_deg"] = (p.orientation_deg + 180.0) % 360.0
            ps.append(Player(**d))
        b = None
        if self.ball is not None:
            bx, by = flip(self.ball.x, self.ball.y)
            b = Ball(bx, by, self.ball.z, self.ball.confidence)
        kf = KeyFrame(**{**self.__dict__, "players": ps, "ball": b, "attacking_direction": "right"})
        return kf

    # ------------------------------------------------------------------ io
    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k not in ("players", "ball")}
        d["players"] = [p.as_dict() for p in self.players]
        d["ball"] = self.ball.as_dict() if self.ball else None
        d["pitch"] = {"length": L, "width": W, "origin": "bottom-left corner seen from the main camera",
                      "x": "along the touchline, 0 to 105", "y": "across, 0 to 68"}
        return {k: v for k, v in d.items() if v is not None and v != {}}

    @classmethod
    def from_dict(cls, d: dict) -> "KeyFrame":
        d = dict(d)
        d.pop("pitch", None)
        schema = d.pop("schema", SCHEMA_VERSION)
        if not str(schema).startswith("keyframe-1"):
            raise KeyFrameError(f"unknown KeyFrame schema {schema!r}")
        players = [Player(**p) for p in d.pop("players", [])]
        b = d.pop("ball", None)
        ball = Ball(**b) if b else None
        known = set(cls.__dataclass_fields__)
        extra = d.pop("extra", {}) or {}
        for k in list(d):
            if k not in known:
                extra[k] = d.pop(k)
        return cls(players=players, ball=ball, extra=extra, **d).validate()

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "KeyFrame":
        return cls.from_dict(json.loads(s))

    # ------------------------------------------------------------------ conversions
    def to_opta(self) -> dict:
        """Same frame on the Opta 0-100 grid (the chart kit's frame)."""
        d = self.to_dict()
        for p in d["players"]:
            x, y = standardize(p["x"], p["y"], "afritech", "opta")
            p["x"], p["y"] = float(x[0]), float(y[0])
        if d.get("ball"):
            x, y = standardize(d["ball"]["x"], d["ball"]["y"], "afritech", "opta")
            d["ball"]["x"], d["ball"]["y"] = float(x[0]), float(y[0])
        d["pitch"] = {"type": "opta", "length": 100, "width": 100}
        return d

    @classmethod
    def from_opta(cls, d: dict) -> "KeyFrame":
        d = json.loads(json.dumps(d))
        for p in d.get("players", []):
            x, y = standardize(p["x"], p["y"], "opta", "afritech")
            p["x"], p["y"] = float(x[0]), float(y[0])
        if d.get("ball"):
            x, y = standardize(d["ball"]["x"], d["ball"]["y"], "opta", "afritech")
            d["ball"]["x"], d["ball"]["y"] = float(x[0]), float(y[0])
        return cls.from_dict(d)

    def to_cdf(self) -> dict:
        """A CDF v1.0 style tracking frame (centre origin, metres) for exchange."""
        c = lambda x, y: (round(x - L / 2, 3), round(y - W / 2, 3))
        teams: dict[str, list] = {}
        for p in self.players:
            cx, cy = c(p.x, p.y)
            teams.setdefault(p.team, []).append({"jersey_number": p.jersey, "x": cx, "y": cy})
        ball = None
        if self.ball:
            bx, by = c(self.ball.x, self.ball.y)
            ball = {"x": bx, "y": by, "z": self.ball.z}
        return {"frame_id": self.video_frame_index, "period": self.period, "timestamp": self.game_clock,
                "match": {"id": self.match_id}, "ball": ball,
                "teams": [{"id": t, "players": ps} for t, ps in teams.items()]}


def dump(frames: Iterable[KeyFrame], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for kf in frames:
            f.write(kf.validate().to_json() + "\n")


def load(path: str) -> list[KeyFrame]:
    with open(path, encoding="utf-8") as f:
        return [KeyFrame.from_json(line) for line in f if line.strip()]


def distance(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)
