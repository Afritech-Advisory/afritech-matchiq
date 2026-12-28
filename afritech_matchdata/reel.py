"""One request, one reel: the moments that answer a question, cut from the match video in match order.

    python -m afritech_matchdata.reel MATCH_DIR "balls lost in our own half" --us TEAM
        --video match.mp4 --credit "Footage: ..." --out reel.mp4 [--xml reel.xml] [--plan-only]

The question is read by afritech_matchdata.ask, so the read line says exactly what was looked for, and a
question with a word it does not know makes no reel. Each moment is placed in the video by its own clip
window, or by match clock and period_video_start_s in match.json. Windows that overlap become one piece,
so nothing plays twice. A strip under the picture carries the clock, the question and the count; it never
covers play. A moment that cannot be placed is listed as "no video", never dropped quietly.
"""
from __future__ import annotations

import argparse
import json
import os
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


def plan(rows: list[dict], period_video_start_s: dict[int, float] | None = None,
         clip_files: dict[str, str] | None = None, match_video: str | None = None,
         before: float = BEFORE_S, after: float = AFTER_S) -> dict:
    """{pieces: [{file, start, end, moments: [...]}], no_video: [ids]} in match order."""
    pieces, none = [], []
    for r in rows:
        f = (clip_files or {}).get(r.get("clip"))
        if f and r.get("clip_start") is not None and r.get("clip_end") is not None:
            a, b = float(r["clip_start"]), float(r["clip_end"])
        elif match_video and r.get("game_clock") and r.get("period") in (period_video_start_s or {}):
            mi, se = (int(v) for v in str(r["game_clock"]).split(":"))
            t = period_video_start_s[r["period"]] + _sec_in_period(r["period"], mi, se)
            f, a, b = match_video, max(0.0, t - before), t + after
        else:
            none.append(r["id"])
            continue
        if b <= a:
            raise ReelError(f"{r['id']}: the clip ends before it starts")
        last = pieces[-1] if pieces else None
        if last and last["file"] == f and a <= last["end"] and a >= last["start"]:
            last["end"] = max(last["end"], b)
            last["moments"].append(r)
        else:
            pieces.append({"file": f, "start": a, "end": b, "moments": [r]})
    return {"pieces": pieces, "no_video": none}


def _probe(path: str) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if v is None:
        raise ReelError(f"{path}: no picture in this file")
    return {"w": v["width"], "h": v["height"], "duration": float(d["format"]["duration"]),
            "sound": any(s["codec_type"] == "audio" for s in d["streams"])}


def _strip_png(path: str, w: int, h: int, left: str, middle: str, right: str) -> None:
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
    d.text((end, h / 2), right, font=f1, fill="#7DB8F2", anchor="lm")
    d.text((x, h / 2), left, font=f1, fill="#7DB8F2", anchor="lm")
    x += d.textlength(left + "  ", font=f1)
    if d.textlength(middle, font=f1) > end - x - pad:
        while middle and d.textlength(middle + "…", font=f1) > end - x - pad:
            middle = middle[:-1].rstrip()
        middle += "…"
    d.text((x, h / 2), middle, font=f1, fill="white", anchor="lm")
    im.save(path)


def render(pl: dict, question: str, credit: str, out: str) -> dict:
    """Cut and join the pieces. Returns {seconds, pieces, moments}; checks the finished file's length."""
    if not pl["pieces"]:
        raise ReelError("no moment here has video, so there is nothing to show")
    if not (credit or "").strip():
        raise ReelError("say whose footage this is (--credit)")
    total = sum(len(p["moments"]) for p in pl["pieces"])
    info = {f: _probe(f) for f in {p["file"] for p in pl["pieces"]}}
    w, h = next(iter(info.values()))["w"], next(iter(info.values()))["h"]
    w, h = w - w % 2, h - h % 2
    sh = max(56, round(h * STRIP))
    sh += sh % 2
    seconds, n = 0.0, 0
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for i, p in enumerate(pl["pieces"]):
            src = info[p["file"]]
            if p["start"] >= src["duration"]:
                raise ReelError(f"{p['moments'][0]['id']} sits after the end of {os.path.basename(p['file'])}: "
                                "check the kick-off times")
            end = min(p["end"], src["duration"])
            secs = end - p["start"]
            k = len(p["moments"])
            which = f"{n + 1} of {total}" if k == 1 else f"{n + 1} to {n + k} of {total}"
            n += k
            png, part = os.path.join(tmp, f"{i}.png"), os.path.join(tmp, f"{i}.mp4")
            _strip_png(png, w, sh, str(p["moments"][0].get("game_clock") or ""), question, which)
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
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            f.writelines(f"file '{x}'\n" for x in names)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                        "-metadata", f"title={question}", "-metadata", f"comment={credit}",
                        "-movflags", "+faststart", out], check=True)
    got = _probe(out)["duration"]
    if abs(got - seconds) > 0.15 * len(pl["pieces"]) + 0.2:
        raise ReelError(f"the reel is {got:.1f} s long and should be {seconds:.1f} s")
    return {"seconds": round(got, 1), "pieces": len(pl["pieces"]), "moments": total, "no_video": pl["no_video"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.reel", description=__doc__.split("\n\n")[0])
    ap.add_argument("match_dir")
    ap.add_argument("question")
    ap.add_argument("--us", help="the team 'we' and 'our' mean")
    ap.add_argument("--video", help="the full match video")
    ap.add_argument("--credit", default="", help="whose footage it is; printed and stored in the file")
    ap.add_argument("--out", default="reel.mp4")
    ap.add_argument("--xml", help="also write the reel as a Hudl Sportscode timeline")
    ap.add_argument("--plan-only", action="store_true", help="list the pieces, cut nothing")
    a = ap.parse_args(argv)
    from .measures import MIN_CONFIDENCE, load_match
    m = load_match(a.match_dir)
    starts = {int(k): float(v) for k, v in (m["meta"].get("period_video_start_s") or {}).items()}
    try:
        ans = ask.ask(m["moments"], a.question, us=a.us)
        print(f"How we read your question: {ans['read']}")
        if ans["ask_back"]:
            raise ReelError(ans["ask_back"])
        if "Not understood" in ans["read"]:
            raise ReelError("ask again without the words we did not understand")
        if not ans["spec"]:
            raise ReelError("say which situation to look for")
        if ans["not_in_this_data"]:
            raise ReelError("not in this match's data: " + ", ".join(ans["not_in_this_data"]))
        by_id = {x["id"]: x for x in m["moments"]}
        rows = [by_id[r["id"]] for r in ans["rows"]]
        sure = [r for r in rows if r.get("confidence") is None or r["confidence"] >= MIN_CONFIDENCE]
        if len(sure) < len(rows):
            print(f"Left out, too uncertain: {len(rows) - len(sure)}")
        pl = plan(sure, starts, m["meta"].get("clip_files"), a.video)
        for p in pl["pieces"]:
            print(f"  {p['start']:.1f} to {p['end']:.1f} s  " + "; ".join(x.get("title") or x["id"] for x in p["moments"]))
        print(f"{len(sure)} moments, {len(sure) - len(pl['no_video'])} with video, {len(pl['pieces'])} pieces")
        if not a.plan_only:
            print(json.dumps(render(pl, a.question, a.credit, a.out)))
        if a.xml:
            with open(a.xml, "w", encoding="utf-8") as f:
                f.write(build_xml(keyframe_moments_to_items(sure), starts, BEFORE_S, AFTER_S))
    except (ReelError, ValueError) as e:
        print(f"No reel: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
