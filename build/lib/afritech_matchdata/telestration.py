"""Five-layer telestration renderer (mplsoccer + Pillow).

Fixed layer names and drawing order:
    1 SPACE      shaded half-space or zone
    2 STRUCTURE  linked line chain (defensive or midfield line) with its measured distance label
    3 FOCUS      spotlight ring and name pill
    4 MOVEMENT   curved run or ball arrow; an aerial arc only when the source marks the ball in the air
    5 TIME       freeze number and match clock

Cue budget on a still: at most one SPACE-or-STRUCTURE cue plus one FOCUS-or-MOVEMENT cue; TIME is
always allowed. render_still() raises CueBudgetError when a still asks for more. Films sequence
more cues, one at a time, with render_sequence().

Outputs: "carousel" (16:9, purple-to-orange gradient frame, italic white/lime headline, orange tag
bar), "navy" (report panel: #041448 frame, #006CD2 accents) and "overlay" (transparent PNG of the
cues alone, warped onto the video frame when the KeyFrame carries its homography). Every carousel
and navy export carries the Afritech Sports logo card top right, a READ line and the source line.
"""
from __future__ import annotations

import io
import math
import os
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import PITCH_LENGTH as L, PITCH_WIDTH as W, SOURCE_LABEL
from .geometry import distances_between_lines, line_heights
from .keyframe import KeyFrame, Player
from .pitch import HALF_SPACE_BANDS
from .quality import source_line

ASSETS = os.path.join(os.path.dirname(__file__), "assets")
FONT = os.path.join(ASSETS, "fonts", "Montserrat-VF.ttf")
FONT_I = os.path.join(ASSETS, "fonts", "Montserrat-Italic-VF.ttf")
LOGO = os.path.join(ASSETS, "afritech-logo.jpg")
SB_LOGO = os.path.join(ASSETS, "statsbomb-logo.png")   # from github.com/statsbomb/open-data/img, as their terms ask

NAVY, BLUE = "#041448", "#006CD2"
BLUE_ON_LIGHT, BLUE_ON_NAVY = "#0059AD", "#7DB8F2"
TINT_PAGE, TINT_CARD, TINT_BAND = "#EEF1F7", "#E4EAF3", "#E6F0FA"
PURPLE, ORANGE, LIME = "#5B2A86", "#F28C28", "#C6F432"
PITCH_LINE = "#9FB0CC"
TEAM_POSS, TEAM_DEF = "#006CD2", "#C0392B"

LAYERS = ("SPACE", "STRUCTURE", "FOCUS", "MOVEMENT", "TIME")
LAYER_ORDER = {n: i for i, n in enumerate(LAYERS)}


class CueBudgetError(ValueError):
    pass


# ---------------------------------------------------------------------------------------- cues
@dataclass
class Cue:
    layer: str
    label: str | None = None

    def __post_init__(self):
        if self.layer not in LAYERS:
            raise ValueError(f"unknown layer {self.layer!r}; layers are {LAYERS}")


@dataclass
class Space(Cue):
    layer: str = "SPACE"
    zone: tuple[float, float, float, float] | None = None   # x0, y0, x1, y1 (normalised frame)
    half_space: str | None = None                           # "left" | "right" (attacking team's view)


@dataclass
class Structure(Cue):
    layer: str = "STRUCTURE"
    team: str = ""
    line: int = 0          # 0 = deepest line of that team
    n_lines: int = 3


@dataclass
class Focus(Cue):
    layer: str = "FOCUS"
    player: Player | None = None
    name: str | None = None


@dataclass
class Movement(Cue):
    layer: str = "MOVEMENT"
    path: list[tuple[float, float]] = field(default_factory=list)   # normalised frame, start -> end
    kind: str = "ball"     # "ball" | "run"
    aerial: bool = False   # only when the source marks the ball in the air


@dataclass
class Time(Cue):
    layer: str = "TIME"
    freeze: int = 1
    clock: str = ""


def check_budget(cues: list[Cue]) -> None:
    a = sum(1 for c in cues if c.layer in ("SPACE", "STRUCTURE"))
    b = sum(1 for c in cues if c.layer in ("FOCUS", "MOVEMENT"))
    if a > 1 or b > 1:
        raise CueBudgetError(f"a still allows at most one SPACE-or-STRUCTURE cue and one FOCUS-or-MOVEMENT cue "
                             f"(TIME always allowed); this still asks for {a} and {b}. Use render_sequence() for films.")


# ---------------------------------------------------------------------------------------- fonts
_FONT_CACHE = {}


def font(size: int, weight: int = 600, italic: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, weight, italic)
    if key not in _FONT_CACHE:
        f = ImageFont.truetype(FONT_I if italic else FONT, size)
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
        _FONT_CACHE[key] = f
    return _FONT_CACHE[key]


def _text_w(d: ImageDraw.ImageDraw, s: str, f) -> int:
    b = d.textbbox((0, 0), s, font=f)
    return b[2] - b[0]


def _wrap(d, s, f, width):
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if _text_w(d, t, f) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit(d, s, width, size, weight, italic=False, max_lines=2, min_size=18):
    while size >= min_size:
        f = font(size, weight, italic)
        lines = _wrap(d, s, f, width)
        if len(lines) <= max_lines:
            return f, lines
        size -= 2
    f = font(min_size, weight, italic)
    return f, _wrap(d, s, f, width)[:max_lines]


# ---------------------------------------------------------------------------------------- pitch
@dataclass
class View:
    x0: float = 0.0
    x1: float = L
    y0: float = 0.0
    y1: float = W

    @classmethod
    def auto(cls, frame: KeyFrame, cues: list[Cue], min_len: float = 62.0) -> "View":
        """Crop to the action: from 15 m behind the ball (or the start of the arrow) to the goal line."""
        xs = []
        if frame.ball:
            xs.append(frame.ball.x)
        for c in cues:
            if isinstance(c, Movement):
                xs += [p[0] for p in c.path]
            if isinstance(c, Focus) and c.player is not None:
                xs.append(c.player.x)
        if not xs:
            return cls()
        lo = max(0.0, min(min(xs) - 15, L - min_len))
        return cls(lo, L, 0.0, W)


class PitchCanvas:
    """Maps pitch metres to pixels inside a box, draws the base pitch with mplsoccer."""

    def __init__(self, view: View, box: tuple[int, int, int, int], ss: int = 2):
        self.view, self.ss = view, ss
        bx0, by0, bx1, by1 = box
        vw, vh = view.x1 - view.x0, view.y1 - view.y0
        pad = 2.0
        scale = min((bx1 - bx0) / (vw + 2 * pad), (by1 - by0) / (vh + 2 * pad))
        self.scale = scale
        self.w = int(round((vw + 2 * pad) * scale))
        self.h = int(round((vh + 2 * pad) * scale))
        self.left = bx0 + ((bx1 - bx0) - self.w) // 2
        self.top = by0 + ((by1 - by0) - self.h) // 2
        self.pad = pad

    def px(self, x, y, ss=None):
        s = self.ss if ss is None else ss
        X = (x - self.view.x0 + self.pad) * self.scale * s
        Y = (self.view.y1 - y + self.pad) * self.scale * s
        return X, Y

    def base(self, paper: str = TINT_PAGE, line: str = PITCH_LINE) -> Image.Image:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mplsoccer import Pitch
        dpi = 100
        fig = plt.figure(figsize=(self.w * self.ss / dpi, self.h * self.ss / dpi), dpi=dpi)
        ax = fig.add_axes([0, 0, 1, 1])
        pitch = Pitch(pitch_type="custom", pitch_length=L, pitch_width=W, pitch_color=paper, line_color=line,
                      linewidth=1.6 * self.ss, goal_type="box", corner_arcs=True, pad_left=0, pad_right=0,
                      pad_top=0, pad_bottom=0, line_zorder=1)
        pitch.draw(ax=ax)
        ax.set_xlim(self.view.x0 - self.pad, self.view.x1 + self.pad)
        ax.set_ylim(self.view.y0 - self.pad, self.view.y1 + self.pad)
        fig.patch.set_facecolor(paper)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, facecolor=paper)
        plt.close(fig)
        buf.seek(0)
        return Image.open(buf).convert("RGBA").resize((self.w * self.ss, self.h * self.ss), Image.LANCZOS)


# ---------------------------------------------------------------------------------------- layers
def _rgba(hex_, a=255):
    hex_ = hex_.lstrip("#")
    return tuple(int(hex_[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def _team_colours(frame: KeyFrame, colours: dict | None):
    colours = dict(colours or {})
    teams = sorted({p.team for p in frame.players if p.team != "referee"})
    poss = frame.team_in_possession
    for t in teams:
        colours.setdefault(t, TEAM_POSS if t == poss else TEAM_DEF)
    return colours


def _arrow(d, pts, colour, width, head):
    d.line(pts, fill=colour, width=width, joint="curve")
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    ang = math.atan2(y1 - y0, x1 - x0)
    a1 = (x1 - head * math.cos(ang - 0.45), y1 - head * math.sin(ang - 0.45))
    a2 = (x1 - head * math.cos(ang + 0.45), y1 - head * math.sin(ang + 0.45))
    d.polygon([(x1, y1), a1, a2], fill=colour)


def _curve(p0, p1, bend=0.12, n=40):
    (x0, y0), (x1, y1) = p0, p1
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    nx, ny = -(y1 - y0), (x1 - x0)
    cx, cy = mx + nx * bend, my + ny * bend
    return [((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x1,
             (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y1) for t in np.linspace(0, 1, n)]


def _pill(d, xy, text, f, fill, fg, pad=(14, 7), anchor="mb", taken=None):
    """A rounded label. With `taken` (a list of boxes already drawn) it steps clear of earlier labels."""
    tw = _text_w(d, text, f)
    th = f.size
    x, y = xy
    w, h = tw + 2 * pad[0], th + 2 * pad[1]
    if anchor == "mb":
        box = [x - w / 2, y - h, x + w / 2, y]
    else:
        box = [x, y, x + w, y + h]
    IW, IH = d.im.size
    dx = min(0, IW - 4 - box[2]) + max(0, 4 - box[0])
    dy = max(0, 4 - box[1]) + min(0, IH - 4 - box[3])
    box = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
    if taken is not None:
        def hits(b):
            return any(b[0] < t[2] + 4 and b[2] > t[0] - 4 and b[1] < t[3] + 4 and b[3] > t[1] - 4 for t in taken)
        for step in (1, -1, 2, -2, 3, -3, 4, -4):
            if not hits(box):
                break
            ny = box[1] - step * (h + 6)
            if 4 <= ny and ny + h <= IH - 4:
                trial = (box[0], ny, box[2], ny + h)
                if not hits(trial):
                    box = trial
                    break
        taken.append(box)
    d.rounded_rectangle(box, radius=h / 2, fill=fill)
    d.text((box[0] + pad[0], box[1] + pad[1] - f.size * 0.12), text, font=f, fill=fg)
    return box


def draw_layers(frame: KeyFrame, cues: list[Cue], pc: PitchCanvas, colours: dict, *, players: bool = True,
                light: bool = True) -> Image.Image:
    """All cues plus players and ball on a transparent layer the size of the pitch canvas (supersampled)."""
    s = pc.ss
    img = Image.new("RGBA", (pc.w * s, pc.h * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ink = NAVY if light else "#FFFFFF"
    pills = []      # labels go on last, above the players, and never on top of each other

    def _pill(_d, *args, **kw):
        pills.append((args, kw))
    for c in sorted(cues, key=lambda c: LAYER_ORDER[c.layer]):
        if isinstance(c, Space):
            if c.zone:
                x0, y0, x1, y1 = c.zone
            else:
                (r0, r1), (l0, l1) = HALF_SPACE_BANDS
                y0, y1 = (l0, l1) if c.half_space == "left" else (r0, r1)
                x0, x1 = 2 * L / 3, L
            p0, p1 = pc.px(x0, y1), pc.px(x1, y0)
            zone = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(zone).rectangle([p0, p1], fill=_rgba(BLUE, 70), outline=_rgba(BLUE, 200), width=2 * s)
            img.alpha_composite(zone)
            if c.label:
                _pill(d, (p0[0] + 8 * s, p0[1] + 8 * s), c.label, font(15 * s, 700), _rgba(BLUE), "#FFFFFF",
                      pad=(10 * s, 5 * s), anchor="lt")
        elif isinstance(c, Structure):
            lines = line_heights(frame, c.team, c.n_lines)
            line = lines[min(c.line, len(lines) - 1)]
            pts = sorted(line.players, key=lambda p: p.y)
            xy = [pc.px(p.x, p.y) for p in pts]
            col = _rgba(colours.get(c.team, TEAM_DEF))
            d.line(xy, fill=col, width=4 * s, joint="curve")
            dist = distances_between_lines(lines)
            gap = dist[min(c.line, len(dist) - 1)] if dist else None
            text = c.label or (f"{line.width:.0f} m wide" + (f", {gap:.0f} m to the next line" if gap else ""))
            top = min(xy, key=lambda q: q[1])
            if c.label != "":
                _pill(d, (top[0], top[1] - 18 * s), text, font(15 * s, 700), col, "#FFFFFF", pad=(10 * s, 5 * s))
        elif isinstance(c, Movement):
            if len(c.path) < 2:
                continue
            col = _rgba(BLUE if c.kind == "ball" else NAVY) if light else _rgba("#FFFFFF")
            pts = []
            for a, b in zip(c.path, c.path[1:]):
                seg = _curve(pc.px(*a), pc.px(*b), bend=0.22 if c.aerial else 0.06)
                pts += seg if not pts else seg[1:]
            if c.kind == "run":
                for i in range(0, len(pts) - 2, 4):
                    d.line(pts[i:i + 3], fill=col, width=4 * s)
                _arrow(d, pts[-3:], col, 4 * s, 16 * s)
            else:
                _arrow(d, pts, col, 5 * s, 20 * s)
            if c.label:
                mid = pts[len(pts) // 2]
                _pill(d, (mid[0], mid[1] - 14 * s), c.label, font(15 * s, 700), col, "#FFFFFF", pad=(10 * s, 5 * s))
    va = frame.extra.get("visible_area") if frame.extra else None
    if va:
        from .pitch import standardize
        xs, ys = standardize(va[0::2], va[1::2], "statsbomb", "afritech")
        poly = [pc.px(x, y) for x, y in zip(xs, ys)]
        mask = Image.new("L", img.size, 90)
        ImageDraw.Draw(mask).polygon(poly, fill=0)
        veil = Image.new("RGBA", img.size, _rgba("#8A99B8", 0))
        veil.putalpha(mask)
        img.alpha_composite(veil)
        d = ImageDraw.Draw(img)
    if players:
        r = 1.15 * pc.scale * s
        for p in frame.players:
            if p.team == "referee" or p.role == "referee":
                continue
            x, y = pc.px(p.x, p.y)
            col = _rgba(colours.get(p.team, TEAM_DEF))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=_rgba("#FFFFFF"), width=max(2, s * 2))
            if p.role == "GK":
                d.ellipse([x - r * 0.45, y - r * 0.45, x + r * 0.45, y + r * 0.45], fill=_rgba("#FFFFFF"))
            if p.jersey is not None:
                f = font(int(r * 1.1), 800)
                tw = _text_w(d, str(p.jersey), f)
                d.text((x - tw / 2, y - r * 0.72), str(p.jersey), font=f, fill="#FFFFFF")
        if frame.ball is not None:
            x, y = pc.px(frame.ball.x, frame.ball.y)
            rb = 0.55 * pc.scale * s
            d.ellipse([x - rb, y - rb, x + rb, y + rb], fill=_rgba("#FFFFFF"), outline=_rgba(NAVY), width=2 * s)
    for c in cues:
        if isinstance(c, Focus) and c.player is not None:
            x, y = pc.px(c.player.x, c.player.y)
            R = 3.2 * pc.scale * s
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse([x - R, y - R, x + R, y + R], fill=(255, 255, 255, 90))
            img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(6 * s)))
            d = ImageDraw.Draw(img)
            d.ellipse([x - R, y - R, x + R, y + R], outline=_rgba(BLUE if light else "#FFFFFF"), width=4 * s)
            name = c.name or c.label or c.player.name or (f"#{c.player.jersey}" if c.player.jersey is not None else None)
            if name:
                _pill(d, (x, y - R - 6 * s), name, font(17 * s, 800), _rgba(NAVY), "#FFFFFF", pad=(12 * s, 6 * s), prio=0)
    d = ImageDraw.Draw(img)
    taken = []
    for args, kw in sorted(pills, key=lambda q: q[1].get("prio", 1)):
        kw = {k: v for k, v in kw.items() if k != "prio"}
        globals()["_pill"](d, *args, taken=taken, **kw)
    return img


# ---------------------------------------------------------------------------------------- frames
def _logo_card(size_h: int) -> Image.Image:
    logo = Image.open(LOGO).convert("RGBA")
    lh = size_h - 16
    lw = int(logo.width * lh / logo.height)
    logo = logo.resize((lw, lh), Image.LANCZOS)
    fa, fs = font(int(size_h * 0.30), 900), font(int(size_h * 0.24), 800)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    tw = max(_text_w(tmp, "AFRITECH", fa), _text_w(tmp, "SPORTS", fs))
    card = Image.new("RGBA", (lw + tw + 44, size_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, card.width - 1, size_h - 1], radius=16, fill="#FFFFFF")
    card.alpha_composite(logo, (12, 8))
    tx = lw + 24
    d.text((tx, size_h * 0.17), "AFRITECH", font=fa, fill=NAVY)
    d.text((tx, size_h * 0.53), "SPORTS", font=fs, fill=BLUE)
    return card


def _gradient(w, h, c0, c1):
    a, b = np.array(_rgba(c0)[:3], float), np.array(_rgba(c1)[:3], float)
    t = np.linspace(0, 1, w)[None, :, None]
    yy = np.linspace(0, 1, h)[:, None, None]
    mix = np.clip(0.75 * t + 0.25 * yy, 0, 1)
    arr = (a * (1 - mix) + b * mix).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


def _facts(img, facts, box, fmt):
    cards = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dc = ImageDraw.Draw(cards)
    x0, y0, x1, y1 = box
    n = len(facts)
    gap = 18
    h = (y1 - y0 - gap * (n - 1)) / max(n, 1)
    h = min(h, 230)
    for i, (num, txt) in enumerate(facts):
        top = y0 + i * (h + gap)
        if fmt == "navy":
            dc.rounded_rectangle([x0, top, x1, top + h], radius=18, fill=(255, 255, 255, 20), outline=_rgba(BLUE), width=2)
        else:
            dc.rounded_rectangle([x0, top, x1, top + h], radius=18, fill=_rgba(TINT_PAGE))
    img.alpha_composite(cards)
    d = ImageDraw.Draw(img)
    num_col, txt_col = ("#FFFFFF", BLUE_ON_NAVY) if fmt == "navy" else (NAVY, BLUE_ON_LIGHT)
    for i, (num, txt) in enumerate(facts):
        top = y0 + i * (h + gap)
        f, lines = _fit(d, str(num), x1 - x0 - 48, 64, 900, max_lines=1, min_size=30)
        d.text((x0 + 24, top + 16), lines[0], font=f, fill=num_col)
        f2, l2 = _fit(d, txt, x1 - x0 - 48, 24, 600, max_lines=3, min_size=17)
        y = top + 24 + f.size * 1.05
        for ln in l2:
            d.text((x0 + 24, y), ln, font=f2, fill=txt_col)
            y += f2.size * 1.25


@dataclass
class Still:
    frame: KeyFrame
    cues: list[Cue]
    read: str                     # the decision the still shows
    headline: str = ""
    tag: str = ""                 # e.g. "LINES BROKEN" (carousel tag bar)
    clock: str | None = None
    colours: dict | None = None
    credit: str | None = None     # e.g. "Data: StatsBomb Open Data"
    view: View | None = None
    facts: list[tuple[str, str]] = field(default_factory=list)   # up to 3 (number, its consequence)


def render_still(still: Still, fmt: str = "navy", size=(1920, 1080), video_size=None,
                 video_frame: Image.Image | None = None) -> Image.Image:
    """Render one still in "carousel", "navy" or "overlay" format. Enforces the cue budget."""
    check_budget(still.cues)
    if not still.read:
        raise ValueError("every still carries a READ line: the decision it shows")
    frame = still.frame.normalised() if still.frame.attacking_direction == "left" else still.frame
    colours = _team_colours(frame, still.colours)
    if fmt == "overlay":
        return _overlay(still, frame, colours, video_size or size, video_frame)
    W_, H_ = size
    if fmt == "carousel":
        img = _gradient(W_, H_, PURPLE, ORANGE)
        inner = (40, 150, W_ - 40, H_ - 150)
        paper = TINT_PAGE
    elif fmt == "navy":
        img = Image.new("RGBA", (W_, H_), _rgba(NAVY))
        inner = (40, 150, W_ - 40, H_ - 150)
        paper = TINT_PAGE
    else:
        raise ValueError("fmt must be 'carousel', 'navy' or 'overlay'")
    d = ImageDraw.Draw(img)
    # header
    card = _logo_card(104)
    img.alpha_composite(card, (W_ - card.width - 40, 24))
    head_w = W_ - card.width - 140
    if fmt == "carousel":
        f, lines = _fit(d, still.headline or still.read, head_w, 54, 800, italic=True, max_lines=2)
        y = 30
        for i, ln in enumerate(lines):
            d.text((48, y), ln, font=f, fill=LIME if i == len(lines) - 1 and len(lines) > 1 else "#FFFFFF")
            y += int(f.size * 1.12)
    else:
        if still.tag:
            d.text((48, 26), still.tag.upper(), font=font(20, 800), fill=BLUE_ON_NAVY)
        f, lines = _fit(d, still.headline or still.read, head_w, 46, 800, max_lines=2)
        y = 56 if still.tag else 36
        for ln in lines:
            d.text((48, y), ln, font=f, fill="#FFFFFF")
            y += int(f.size * 1.12)
    # pitch
    view = still.view or View.auto(frame, still.cues)
    panel_w = 560 if still.facts else 0
    pc = PitchCanvas(view, (inner[0], inner[1], inner[2] - panel_w, inner[3]), ss=2)
    if panel_w:
        pc.left = inner[0]
    base = pc.base(paper=paper)
    base.alpha_composite(draw_layers(frame, still.cues, pc, colours))
    img.alpha_composite(base.resize((pc.w, pc.h), Image.LANCZOS), (pc.left, pc.top))
    if fmt == "navy":
        d.rectangle([pc.left - 3, pc.top - 3, pc.left + pc.w + 2, pc.top + pc.h + 2], outline=BLUE, width=3)
    if still.facts:
        _facts(img, still.facts[:3], (pc.left + pc.w + 40, pc.top, inner[2], pc.top + pc.h), fmt)
        d = ImageDraw.Draw(img)
    # TIME layer (outside the pitch, top-left of it)
    for c in still.cues:
        if isinstance(c, Time):
            txt = f"FREEZE {c.freeze}" + (f"  ·  {c.clock}" if c.clock else "")
            _pill(d, (pc.left + 14, pc.top + 14), txt, font(20, 800), NAVY if fmt == "carousel" else BLUE,
                  "#FFFFFF", pad=(14, 7), anchor="lt")
    # footer: READ line, tag bar, source line
    fy = H_ - 140
    if fmt == "carousel":
        d.rectangle([0, fy + 8, W_, fy + 64], fill=ORANGE)
        tag = (still.tag or "KEY MOMENT").upper()
        d.text((48, fy + 18), tag, font=font(26, 900), fill=NAVY)
        tagw = _text_w(d, tag, font(26, 900))
        f, lines = _fit(d, "READ: " + still.read, W_ - tagw - 140, 26, 700, max_lines=1, min_size=16)
        d.text((48 + tagw + 30, fy + 20), lines[0], font=f, fill=NAVY)
        src_col = "#FFFFFF"
    else:
        f, lines = _fit(d, "READ: " + still.read, W_ - 96, 28, 700, max_lines=2, min_size=18)
        y = fy + 10
        for ln in lines:
            d.text((48, y), ln, font=f, fill="#FFFFFF")
            y += int(f.size * 1.2)
        src_col = BLUE_ON_NAVY
    src = source_line(still.frame.source)
    if still.credit and still.frame.source != "360":
        src += f"  ·  {still.credit}"
    d.text((48, H_ - 52), src, font=font(20, 600), fill=src_col)
    if still.frame.source == "360":
        sb = Image.open(SB_LOGO).convert("RGBA")
        sh = 44
        sb = sb.resize((int(sb.width * sh / sb.height), sh), Image.LANCZOS)
        cardw = sb.width + 24
        d.rounded_rectangle([W_ - cardw - 40, H_ - 66, W_ - 40, H_ - 10], radius=10, fill="#FFFFFF")
        img.alpha_composite(sb, (W_ - cardw - 28, H_ - 60))
    return img.convert("RGB")


def render_diagram(still: Still, size=(960, 540)) -> Image.Image:
    """The pitch diagram alone, with no words on it (cue labels dropped), for cards on pages that are
    translated: the READ line and labels then sit in the page text, where the site's i18n build reaches them.
    The Afritech Sports logo card stays in the corner."""
    import copy
    check_budget(still.cues)
    frame = still.frame.normalised() if still.frame.attacking_direction == "left" else still.frame
    colours = _team_colours(frame, still.colours)
    cues = []
    for c in still.cues:
        if isinstance(c, Time):
            continue
        c2 = copy.copy(c)
        c2.label = None
        if isinstance(c2, Focus):
            c2.name = None
            c2.player = copy.copy(c2.player)
            if c2.player is not None:
                c2.player.name = None
        if isinstance(c2, Structure):
            c2.label = ""
        cues.append(c2)
    W_, H_ = size
    img = Image.new("RGBA", (W_, H_), _rgba(TINT_PAGE))
    view = still.view or View.auto(frame, still.cues)
    pc = PitchCanvas(view, (12, 12, W_ - 12, H_ - 12), ss=2)
    base = pc.base(paper=TINT_PAGE)
    layer = draw_layers(frame, cues, pc, colours)
    base.alpha_composite(layer)
    img.alpha_composite(base.resize((pc.w, pc.h), Image.LANCZOS), (pc.left, pc.top))
    card = _logo_card(int(H_ * 0.11))
    img.alpha_composite(card, (W_ - card.width - 14, 14))
    return img.convert("RGB")


def _overlay(still: Still, frame: KeyFrame, colours, size, video_frame):
    """Transparent PNG with the cues. With a homography, drawn in video coordinates."""
    import cv2
    if frame.homography is not None:
        pc = PitchCanvas(View(), (0, 0, int(L * 12), int(W * 12)), ss=1)
        layer = draw_layers(frame, still.cues, pc, colours, players=False)
        # canvas pixel -> pitch metres
        S = np.array([[1 / pc.scale, 0, -pc.pad], [0, -1 / pc.scale, W + pc.pad], [0, 0, 1]])
        H_img2pitch = np.array(frame.homography, float)
        M = np.linalg.inv(H_img2pitch) @ S
        arr = cv2.warpPerspective(np.array(layer), M, size, flags=cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        out = Image.fromarray(arr, "RGBA")
    else:
        pc = PitchCanvas(still.view or View.auto(frame, still.cues), (0, 0, size[0], size[1]), ss=2)
        layer = draw_layers(frame, still.cues, pc, colours).resize((pc.w, pc.h), Image.LANCZOS)
        out = Image.new("RGBA", size, (0, 0, 0, 0))
        out.alpha_composite(layer, (pc.left, pc.top))
    d = ImageDraw.Draw(out)
    for c in still.cues:
        if isinstance(c, Time):
            _pill(d, (24, 24), f"FREEZE {c.freeze}" + (f"  ·  {c.clock}" if c.clock else ""), font(22, 800),
                  NAVY, "#FFFFFF", pad=(14, 7), anchor="lt")
    if video_frame is not None:
        base = video_frame.convert("RGBA").resize(out.size)
        base.alpha_composite(out)
        return base
    return out


def render_sequence(frame: KeyFrame, cues: list[Cue], read: str, **kw) -> list[Image.Image]:
    """For films: one image per cue, adding cues one at a time (TIME stays on throughout)."""
    times = [c for c in cues if isinstance(c, Time)]
    others = [c for c in cues if not isinstance(c, Time)]
    out = []
    for c in others:
        out.append(render_still(Still(frame, times + [c], read, **{k: v for k, v in kw.items() if k != "fmt"}),
                                fmt=kw.get("fmt", "navy")))
    return out
