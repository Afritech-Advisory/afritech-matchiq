"""One request, one reel: the moments that answer a question, cut from the match video in match order.

    python -m afritech_matchdata.reel MATCH_DIR "balls lost in our own half" --us TEAM
        --video match.mp4 --credit "Footage: ..." --out reel.mp4 [--xml reel.xml] [--plan-only]

The question is read by afritech_matchdata.ask, so the read line says exactly what was looked for, and a
question with a word it does not know makes no reel. Each moment is placed in the video by its own clip
window, or by match clock and period_video_start_s in match.json. Windows that overlap become one piece,
so nothing plays twice. A file that is already there is never written over unless --replace is given. A strip under the picture carries the clock, the question, the count and the footage credit; it never
covers play. A moment that cannot be placed is listed as "no video", never dropped quietly.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from . import ask
from .sportscode import _sec_in_period, build_xml, keyframe_moments_to_items

BEFORE_S, AFTER_S = 6.0, 5.0     # seconds shown each side of a moment placed by the match clock
STRIP = 0.12                     # height of the strip, as a share of the picture's height
HERE = os.path.dirname(__file__)


class ReelError(ValueError):
    pass


def _place(m: dict, filmed=frozenset()) -> tuple:
    """Match order: period, then the film where every moment of the period has a time on it, else the clock.
    What is not known goes last."""
    clock = str(m.get("game_clock") or "")
    mi, se = (int(v) for v in clock.split(":")) if ":" in clock else (None, None)
    known = (m.get("period"), m.get("video_time_s") if m.get("period") in filmed else None, m["minute"] if m.get("minute") is not None else mi, mi, se, m.get("video_time_s"))
    return tuple((v is None, v or 0) for v in known)


def plan(rows: list[dict], period_video_start_s: dict[int, float] | None = None,
         clip_files: dict[str, str] | None = None, match_video: str | None = None,
         before: float = BEFORE_S, after: float = AFTER_S) -> dict:
    """{pieces: [{file, start, end, moments: [...]}], no_video: [ids]} in match order,
    whatever order the rows come in. Each piece also holds 'at': where each moment sits in its file."""
    pieces, none = [], []
    filmed = {r.get("period") for r in rows} - {r.get("period") for r in rows if r.get("video_time_s") is None}
    for r in sorted(rows, key=lambda m: _place(m, filmed)):
        f = (clip_files or {}).get(r.get("clip"))
        if f and r.get("clip_start") is not None and r.get("clip_end") is not None:
            a, b = float(r["clip_start"]), float(r["clip_end"])
            t = a
        elif match_video and r.get("game_clock") and r.get("period") in (period_video_start_s or {}):
            mi, se = (int(v) for v in str(r["game_clock"]).split(":"))
            t = period_video_start_s[r["period"]] + _sec_in_period(r["period"], mi, se)
            f, a, b = match_video, max(0.0, t - before), t + after
        else:
            none.append(r["id"])
            continue
        if b <= a:
            raise ReelError(f"{r['id']}: the clip ends before it starts")
        new = {"file": f, "start": a, "end": b, "moments": [r], "at": [t]}
        met = [p for p in pieces if p["file"] == f and p["start"] <= b and a <= p["end"]]
        if met:                                    # one piece for everything that overlaps, at the earliest place
            for p in met[1:] + [new]:
                met[0].update(start=min(met[0]["start"], p["start"]), end=max(met[0]["end"], p["end"]),
                              moments=met[0]["moments"] + p["moments"], at=met[0]["at"] + p["at"])
            pieces = [p for p in pieces if not any(p is q for q in met[1:])]
        else:
            pieces.append(new)
    return {"pieces": pieces, "no_video": none}


def _clock(m: dict) -> str:
    """The match clock, or the time on the film when the match clock is not known."""
    if m.get("game_clock"):
        return str(m["game_clock"])
    t = m.get("video_time_s")
    return "" if t is None else f"Film {int(t) // 60}:{int(t) % 60:02d}"


def _free(path: str, replace: bool) -> None:
    if os.path.exists(path) and not replace:
        raise ReelError(f"{path} is already there: choose another name, or add --replace")


def _probe(path: str) -> dict:
    if not os.path.isfile(path):
        raise ReelError(f"{path}: no such video")
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                          "-of", "json", path], capture_output=True, text=True)
    if out.returncode:
        raise ReelError(f"{path}: this file cannot be read as a video")
    d = json.loads(out.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if v is None:
        raise ReelError(f"{path}: no picture in this file")
    return {"w": v["width"], "h": v["height"], "duration": float(d["format"]["duration"]),
            "sound": any(s["codec_type"] == "audio" for s in d["streams"])}


def _strip_png(path: str, w: int, h: int, left: str, middle: str, right: str, credit: str = "") -> None:
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (w, h), "#041448")
    d = ImageDraw.Draw(im)

    def font(size):
        f = ImageFont.truetype(os.path.join(HERE, "assets", "fonts", "Montserrat-VF.ttf"), size)
        f.set_variation_by_axes([700])
        return f
    pad = round(h * .18)
    logo = Image.open(os.path.join(HERE, "assets", "afritech-logo.jpg")).convert("RGB")
    lh = h - 2 * pad
    logo = logo.resize((max(1, round(logo.width * lh / logo.height)), lh))
    d.rounded_rectangle((pad, pad - 3, pad + logo.width + 12, h - pad + 3), 8, fill="white")
    im.paste(logo, (pad + 6, pad))
    x, size = pad * 2 + logo.width + 18, max(14, round(h * .30))
    f1 = font(size)
    end = w - pad - d.textlength(right, font=f1)
    y = h * .34 if credit else h / 2
    if credit:
        size2 = max(12, round(h * .21))
        while size2 > 9 and d.textlength(credit, font=font(size2)) > w - pad - x:
            size2 -= 1
        if d.textlength(credit, font=font(size2)) > w - pad - x:
            raise ReelError(f"the credit is too long to show in full at this size: {credit}")
        d.text((x, h * .72), credit, font=font(size2), fill="white", anchor="lm")
    d.text((end, y), right, font=f1, fill="#7DB8F2", anchor="lm")
    d.text((x, y), left, font=f1, fill="#7DB8F2", anchor="lm")
    x += d.textlength(left + "  ", font=f1)
    if d.textlength(middle, font=f1) > end - x - pad:
        while middle and d.textlength(middle + "…", font=f1) > end - x - pad:
            middle = middle[:-1].rstrip()
        middle += "…"
    d.text((x, y), middle, font=f1, fill="white", anchor="lm")
    im.save(path)


def render(pl: dict, question: str, credit: str, out: str, replace: bool = False) -> dict:
    """Cut and join the pieces. Returns {seconds, pieces, moments}; checks the finished file's length."""
    if not pl["pieces"]:
        raise ReelError("no moment here has video, so there is nothing to show")
    if not (credit or "").strip():
        raise ReelError("say whose footage this is (--credit)")
    credit = " ".join(credit.split())
    if any(os.path.realpath(out) == os.path.realpath(p["file"]) for p in pl["pieces"]):
        raise ReelError(f"{out} is the match video itself: choose another name for the reel")
    _free(out, replace)
    total = sum(len(p["moments"]) for p in pl["pieces"])
    info = {f: _probe(f) for f in {p["file"] for p in pl["pieces"]}}
    w, h = next(iter(info.values()))["w"], next(iter(info.values()))["h"]
    w, h = w - w % 2, h - h % 2
    sh = max(56, round(h * STRIP))
    sh += sh % 2
    seconds, n, short = 0.0, 0, []
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for i, p in enumerate(pl["pieces"]):
            src = info[p["file"]]
            late = [m["id"] for m, t in zip(p["moments"], p["at"]) if t >= src["duration"]]
            if late:
                raise ReelError(f"{', '.join(map(str, late))} sits after the end of {os.path.basename(p['file'])}: "
                                "check the kick-off times")
            end = min(p["end"], src["duration"])
            secs = end - p["start"]
            if p["end"] - end > .5:
                short.append(p["moments"][-1]["id"])
            k = len(p["moments"])
            which = f"{n + 1} of {total}" if k == 1 else f"{n + 1} to {n + k} of {total}"
            n += k
            png, part = os.path.join(tmp, f"{i}.png"), os.path.join(tmp, f"{i}.mp4")
            _strip_png(png, w, sh, _clock(p["moments"][0]), question, which, credit.strip())
            sound = ["-map", "0:a:0"] if src["sound"] else ["-map", "2:a:0"]
            cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{p['start']:.3f}", "-t", f"{secs:.3f}", "-i", p["file"],
                   "-loop", "1", "-t", f"{secs:.3f}", "-i", png,
                   "-f", "lavfi", "-t", f"{secs:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                   "-filter_complex",
                   f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:0x041448,"
                   f"setsar=1,fps=25[v];[1:v]fps=25,setsar=1[s];[v][s]vstack=inputs=2,format=yuv420p[o]",
                   "-map", "[o]", *sound, "-t", f"{secs:.3f}", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
                   "-c:a", "aac", "-ar", "48000", "-ac", "2", "-metadata", f"comment={credit}", part]
            subprocess.run(cmd, check=True)
            names.append(part)
            seconds += secs
        whole = os.path.join(tmp, "reel.mp4")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            f.writelines(f"file '{x}'\n" for x in names)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        "-metadata", f"title={question}", "-metadata", f"comment={credit}",
                        "-movflags", "+faststart", whole], check=True)
        got = _probe(whole)["duration"]
        if abs(got - seconds) > 0.15 * len(pl["pieces"]) + 0.2:
            raise ReelError(f"the reel is {got:.1f} s long and should be {seconds:.1f} s")
        shutil.move(whole, out)                    # only a finished, checked reel reaches its name
    return {"seconds": round(got, 1), "pieces": len(pl["pieces"]), "moments": total, "no_video": pl["no_video"],
            "cut_short_by_the_end_of_the_video": short}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.reel", description=__doc__.split("\n\n")[0])
    ap.add_argument("match_dir")
    ap.add_argument("question")
    ap.add_argument("--us", help="the team 'we' and 'our' mean")
    ap.add_argument("--video", help="the full match video")
    ap.add_argument("--credit", default="", help="whose footage it is; shown on the strip and stored in the file")
    ap.add_argument("--out", default="reel.mp4")
    ap.add_argument("--replace", action="store_true", help="write over a reel that is already there")
    ap.add_argument("--xml", help="also write the reel as a Hudl Sportscode timeline")
    ap.add_argument("--plan-only", action="store_true", help="list the pieces, cut nothing")
    a = ap.parse_args(argv)
    from .measures import load_match
    m = load_match(a.match_dir)
    starts = {int(k): float(v) for k, v in (m["meta"].get("period_video_start_s") or {}).items()}
    try:
        ans = ask.ask(m["moments"], a.question, us=a.us)
        print(f"How we read your question: {ans['read']}")
        if ans["ask_back"]:
            raise ReelError(ans["ask_back"])
        if ans["unknown"]:
            raise ReelError("ask again without the part we could not read")
        if a.xml:
            if a.video and os.path.realpath(a.xml) == os.path.realpath(a.video):
                raise ReelError(f"{a.xml} is the match video itself: choose another name for the timeline")
            _free(a.xml, a.replace)
        if not ans["spec"]:
            raise ReelError("say which situation to look for")
        if ans["not_in_this_data"]:
            raise ReelError("not in this match's data: " + ", ".join(ans["not_in_this_data"]))
        by_id = {str(x["id"]): x for x in m["moments"]}
        rows = [by_id[r["id"]] for r in ans["rows"]]
        if ans["left_out_low_confidence"]:
            print(f"Left out, too uncertain: {ans['left_out_low_confidence']}")
        pl = plan(rows, starts, m["meta"].get("clip_files"), a.video)
        for p in pl["pieces"]:
            print(f"  {p['start']:.1f} to {p['end']:.1f} s  " + "; ".join(x.get("title") or x["id"] for x in p["moments"]))
        for i in pl["no_video"]:
            print(f"  no video: {by_id[str(i)].get('title') or i}")
        print(f"{len(rows)} moments, {len(rows) - len(pl['no_video'])} with video, {len(pl['pieces'])} pieces")
        if not a.plan_only:
            print(json.dumps(render(pl, a.question, a.credit, a.out, a.replace)))
        if a.xml:
            timed = [r for r in rows if r.get("game_clock") and r.get("period") in starts]
            if len(timed) < len(rows):
                print(f"Not in the timeline file, no match clock or kick-off time: {len(rows) - len(timed)}")
            with open(a.xml, "w", encoding="utf-8") as f:
                f.write(build_xml(keyframe_moments_to_items(timed), starts, BEFORE_S, AFTER_S))
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        print(f"No reel: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
