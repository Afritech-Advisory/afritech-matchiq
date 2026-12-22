"""The blind hand-off pack for Astra (brief section 5c): one folder per match, readable without code.

    python -m afritech_matchdata.autotag pack MATCH_DIR OUT_DIR [--music DIR] [--brand DIR]

The pack never holds the reference numbers, the reference report or our scores: Astra checks the
footage blind, or the test proves nothing. build() refuses to write a file whose name says otherwise.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import cv2

from .schema import CORRECTION_COLUMNS, read_rows, write_rows

FORBIDDEN = ("reference", "score", "scorecard", "verified", "event_log", "shots_verified", "fotmob", "report")
PART_S = 900
PUBLIC_MATCH_KEYS = ("match_id", "competition", "date", "venue", "final_score", "teams", "attacking_right",
                     "videos", "camera")

README = """AFRITECH SPORTS · AUTOMATIC TAGS FOR CHECKING · {title}

What this folder is
Every event below was found automatically by Afritech Sports' open-source video tools. Nobody tagged
anything by hand. Your job is to watch the footage, check each tag, correct what is wrong, add what
is missing, and log every change with a reason. Do not look anything up: judge from the video only.

Files
  match.json               Teams, date, venue, competition, final score, kit colours, which end each
                           team attacks per period, video files, where each period starts in the video,
                           how many minutes of the match the video covers.
  tags.csv                 One row per automatic event (columns below).
  timeline.csv             The match story: one row per key moment, with clip_in_s and clip_out_s.
  numbers.csv              Team and period totals counted from tags.csv; computed_from lists the tag_ids.
  keyframes/               One picture per key moment. Bottom left of each picture: the video time and
                           the tag_id. keyframes.json holds the same moments as data (KeyFrame v1).
  clips/                   One short video per key moment, named <tag_id>.mp4 (8 to 20 seconds).
  video_low/               The match at 720p in 15-minute parts, named by period and minutes.
  corrections_template.csv The file you fill in (one row per change).
  brand/                   Afritech Sports logo, colours and fonts for the video and the carousel.
  music/                   Three music tracks with their licence and attribution lines.

tags.csv columns
  tag_id            Our id for the event. Keep it when you correct a row.
  video_file        The video the time refers to.
  video_time_s      Seconds from the start of that video file.
  match_clock       The match clock (45+2:10 means two minutes and ten seconds into added time).
  period            1 and 2 halves, 3 and 4 extra time, 5 penalty shootout.
  team, jersey      Team, and shirt number where it was legible (blank where it was not).
  player_name       Only where the published line-up and a legible number agree; else blank.
  event_type        kick_off, pass, reception, carry, cross, cutback, shot, save, clearance, recovery, corner,
                    free_kick, throw_in, foul, offside, yellow_card, red_card, substitution, penalty, touch_in_box.
                    A goal is a shot with outcome "goal"; a goal ruled out is outcome "goal disallowed".
  outcome           shots: goal, goal disallowed, saved, off target, blocked, woodwork. Penalties: scored,
                    saved, missed. Passes: complete, incomplete.
  x, y, end_x, end_y  Where it started and ended, 0 to 100, with the team attacking left to right
                    (x = 100 is the goal they attack). Blank where the position was not visible.
  control_state, directness, cutback, checked_before_receiving, opponents_bypassed
                    Extra reads where the tools could make them; blank otherwise.
  confidence        0 to 1, how sure the tools were.
  position_source   auto_video, or "not visible".
  is_replay         yes if the event was seen in a replay. A replay is never a new event.
  source_label      Estimated automatically from match video by Afritech Sports.

corrections_template.csv columns
  correction_id     c1, c2, ...
  tag_id            The tag you change, or NEW for an event we missed (then put your new tag_id in new_value
                    and add the full row to corrected_tags.csv).
  field             The column you change (team, event_type, video_time_s, ...), or "delete".
  old_value, new_value
  reason            What you saw.
  evidence_time_s   Video time where you saw it.
  confidence_high_medium_low

What to send back
  corrected_tags.csv   tags.csv with your corrections applied (same columns).
  corrections_log.csv  corrections_template.csv filled in.
  astra_run.json       start and end time of each phase, any phase repeated and why, and how you were run
                       (API with its cost, or the ChatGPT app with the plan's name).
"""

PALETTE = """Afritech Sports brand
Main colour  Afritech navy  #1B2C55
Accent       Afritech green #16843D
Light areas  #EEF1F7 page, #E4EAF3 cards, #EAF4EE green band (never plain white)
Dark areas   deep navy #0E1B3F (never plain black)
Green text on light tints #106A30; on navy #7FD39B; button text on green: white
Fonts        Montserrat (headings and body), from Google Fonts, SIL Open Font Licence
Always write "Afritech Sports", never "Afritech" alone. Logo on every visual.
Every position or pitch picture carries: Estimated automatically from match video by Afritech Sports
Contact      andrewrukidi@gmail.com · WhatsApp +254 723 859 787 · +1 404 578 9519
"""


class PackError(RuntimeError):
    pass


def _ffmpeg(args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def keyframe_png(video: str, t: float, tag_id: str, out: str) -> bool:
    cap = cv2.VideoCapture(video)
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, bgr = cap.read()
    if not ok:
        return False
    h = bgr.shape[0]
    label = f"{t:.1f} s  {tag_id}"
    scale = max(0.6, h / 720)
    (w, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    cv2.rectangle(bgr, (8, h - th - 24), (8 + w + 16, h - 8), (63, 27, 14), -1)
    cv2.putText(bgr, label, (16, h - 16), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)
    return cv2.imwrite(out, bgr)


def clip(video: str, t_in: float, t_out: float, out: str) -> None:
    t_out = max(t_out, t_in + 8.0)
    t_out = min(t_out, t_in + 20.0)
    _ffmpeg(["-ss", f"{t_in:.2f}", "-to", f"{t_out:.2f}", "-i", video, "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "23", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out])


def video_low(video: str, period: int, kickoff_s: float, out_dir: str) -> list[str]:
    cap = cv2.VideoCapture(video)
    dur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 25.0)
    start_min = {1: 0, 2: 45, 3: 90, 4: 105}.get(period, 0)
    out, t = [], 0.0
    while t < dur:
        a = start_min + max(0, int((t - kickoff_s) // 60))
        b = start_min + max(0, int((min(dur, t + PART_S) - kickoff_s) // 60))
        name = os.path.join(out_dir, f"p{period}_{a:03d}-{b:03d}min.mp4")
        _ffmpeg(["-ss", f"{t:.2f}", "-t", str(PART_S), "-i", video, "-vf", "scale=-2:720", "-c:v", "libx264",
                 "-b:v", "2M", "-maxrate", "2.5M", "-bufsize", "4M", "-c:a", "aac", "-b:a", "96k",
                 "-movflags", "+faststart", name])
        out.append(name)
        t += PART_S
    return out


def build(match_dir: str, out_dir: str, music_dir: str | None = None, brand_dir: str | None = None,
          logo: str | None = None, media: bool = True) -> dict:
    auto = os.path.join(match_dir, "auto")
    if not os.path.exists(os.path.join(auto, "tags.csv")):
        raise PackError(f"{auto}/tags.csv not found: run the automatic tagging first")
    m = json.load(open(os.path.join(match_dir, "match.json"), encoding="utf-8"))
    run = json.load(open(os.path.join(auto, "run.json"))) if os.path.exists(os.path.join(auto, "run.json")) else {}
    os.makedirs(out_dir, exist_ok=True)
    public = {k: m[k] for k in PUBLIC_MATCH_KEYS if k in m}
    public["coverage_min"] = run.get("coverage_min")
    json.dump(public, open(os.path.join(out_dir, "match.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    title = m.get("title") or m["match_id"]
    open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8").write(README.format(title=title))
    for f in ("tags.csv", "timeline.csv", "numbers.csv"):
        shutil.copy(os.path.join(auto, f), os.path.join(out_dir, f))
    write_rows(os.path.join(out_dir, "corrections_template.csv"), CORRECTION_COLUMNS, [])
    for d in ("keyframes", "clips", "video_low", "brand", "music"):
        os.makedirs(os.path.join(out_dir, d), exist_ok=True)
    kfs = []
    if os.path.exists(os.path.join(auto, "keyframes.jsonl")):
        kfs = [json.loads(line) for line in open(os.path.join(auto, "keyframes.jsonl"), encoding="utf-8") if line.strip()]
    json.dump(kfs, open(os.path.join(out_dir, "keyframes", "keyframes.json"), "w"), indent=1)
    timeline = read_rows(os.path.join(auto, "timeline.csv"))
    made = {"keyframes": 0, "clips": 0, "video_low": 0}
    if media:
        vids = {v["file"]: v for v in m["videos"]}
        for r in timeline:
            v = os.path.join(match_dir, r["video_file"])
            t = float(r["video_time_s"])
            made["keyframes"] += keyframe_png(v, t, r["tag_id"], os.path.join(out_dir, "keyframes", f"{r['tag_id']}.png"))
            clip(v, float(r["clip_in_s"]), float(r["clip_out_s"]), os.path.join(out_dir, "clips", f"{r['tag_id']}.mp4"))
            made["clips"] += 1
        for f, v in vids.items():
            made["video_low"] += len(video_low(os.path.join(match_dir, f), int(v["period"]),
                                               float(v.get("kickoff_video_s") or 0), os.path.join(out_dir, "video_low")))
    open(os.path.join(out_dir, "brand", "palette_and_fonts.txt"), "w", encoding="utf-8").write(PALETTE)
    if logo and os.path.exists(logo):
        shutil.copy(logo, os.path.join(out_dir, "brand", os.path.basename(logo)))
    for src, dst in ((brand_dir, "brand"), (music_dir, "music")):
        if src and os.path.isdir(src):
            for f in os.listdir(src):
                shutil.copy(os.path.join(src, f), os.path.join(out_dir, dst, f))
    check_blind(out_dir)
    return made


def check_blind(out_dir: str) -> None:
    for root, _, files in os.walk(out_dir):
        for f in files:
            low = f.lower()
            if any(w in low for w in FORBIDDEN) and not low.startswith("readme"):
                raise PackError(f"{os.path.join(root, f)}: the pack must not hold reference numbers or scores")
