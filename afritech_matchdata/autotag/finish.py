"""Stage 3: score Astra's corrections and fill the scorecard (brief section 5d).

    python -m afritech_matchdata.autotag finish --astra ASTRA_DIR --match MATCH_DIR --reference REF.json --out OUT

ASTRA_DIR holds Astra's corrected_tags.csv, corrections_log.csv and astra_run.json. Writes to OUT:
    score_code.json, score_astra.json    the two full scores (C v R and A v R)
    corrections_scored.csv               every correction with its class (fixed, broke, neutral, new right, new wrong)
    verified_numbers.csv                 the only numbers Astra may print in the video and the carousel
    scorecard.csv, scorecard.pdf         one page, Code and Astra columns filled
"""
from __future__ import annotations

import json
import os

from . import score as sc
from . import scorecard as card
from .schema import read_rows, read_tags, write_rows

ASTRA_FILES = ("corrected_tags.csv", "corrections_log.csv", "astra_run.json")


def _load_auto(match_dir):
    auto = os.path.join(match_dir, "auto")
    tl = os.path.join(auto, "timeline.csv")
    st = os.path.join(auto, "story.json")
    rn = os.path.join(auto, "run.json")
    return (read_rows(tl) if os.path.exists(tl) else None, json.load(open(st)) if os.path.exists(st) else None,
            json.load(open(rn)) if os.path.exists(rn) else None)


def astra_cost(astra_run: dict, video_min: float | None) -> dict:
    """Section 8: per-hour money only where Astra ran through the API with a cost on the usage page."""
    out = {"mode": astra_run.get("mode"), "andrew_minutes": astra_run.get("andrew_minutes")}
    phases = astra_run.get("phases", [])
    from datetime import datetime
    wall = 0.0
    for p in phases:
        try:
            wall += (datetime.fromisoformat(p["end"]) - datetime.fromisoformat(p["start"])).total_seconds() / 60
        except (KeyError, ValueError):
            pass
    out["astra_wall_min"] = round(wall, 1)
    hours = (video_min or 0) / 60
    out["astra_per_match_hour"] = f"{wall / hours:.1f} min" if hours else "video minutes not known"
    if astra_run.get("mode") == "api" and astra_run.get("cost_usd") is not None and hours:
        out["usd_per_video_hour"] = round(float(astra_run["cost_usd"]) / hours, 3)
        out["note"] = f"API cost {astra_run['cost_usd']} USD for {video_min} video minutes"
    else:
        out["note"] = f"ChatGPT app, plan {astra_run.get('plan', 'not stated')}: per-hour price not testable in the app"
    out["reruns"] = astra_run.get("reruns", [])
    return out


def finish(astra_dir: str, match_dir: str, ref_path: str, out_dir: str, match_label: str | None = None,
           logo: str | None = None) -> dict:
    for f in ASTRA_FILES:
        if not os.path.exists(os.path.join(astra_dir, f)):
            raise FileNotFoundError(f"{astra_dir}/{f} is missing: Astra returns three files ({', '.join(ASTRA_FILES)})")
    os.makedirs(out_dir, exist_ok=True)
    ref = sc.load_reference(ref_path)
    timeline, story, run = _load_auto(match_dir)
    code_tags = os.path.join(match_dir, "auto", "tags.csv")
    astra_tags = os.path.join(astra_dir, "corrected_tags.csv")
    s_c = sc.score_match(code_tags, ref_path, timeline=timeline, story=story, run=run)
    s_a = sc.score_match(astra_tags, ref_path, timeline=timeline, story=story, run=run)
    log = read_rows(os.path.join(astra_dir, "corrections_log.csv"))
    cls = sc.classify_corrections(read_tags(code_tags), read_tags(astra_tags), log, ref)
    covered = set(run["covered_periods"]) if run and run.get("covered_periods") else None
    ver = sc.verified_numbers(read_tags(astra_tags), ref, covered)
    astra_run = json.load(open(os.path.join(astra_dir, "astra_run.json")))
    cost = astra_cost(astra_run, (run or {}).get("compute", {}).get("video_min"))
    json.dump(s_c, open(os.path.join(out_dir, "score_code.json"), "w"), indent=1, default=str)
    json.dump(s_a | {"corrections": {k: v for k, v in cls.items() if k != "rows"}, "astra_cost": cost},
              open(os.path.join(out_dir, "score_astra.json"), "w"), indent=1, default=str)
    write_rows(os.path.join(out_dir, "corrections_scored.csv"),
               list(log[0].keys()) + ["class"] if log else ["class"], cls["rows"])
    write_rows(os.path.join(out_dir, "verified_numbers.csv"),
               ("metric", "team", "period", "value", "source_label", "machine_matched"), ver)
    label = match_label or ref.get("match_id", "")
    rows = card.rows_for(label, s_c, s_a, cost)
    card.write_csv(rows, os.path.join(out_dir, "scorecard.csv"))
    verdict = headline(label, s_c, s_a, cost)
    card.render_pdf(rows, verdict, os.path.join(out_dir, "scorecard.pdf"), cls["top5"], logo)
    return {"verdict": verdict, "corrections": cls["counts"], "verified_rows": len(ver)}


def ready_types(s: dict) -> list[str]:
    if s.get("mode") == "events":
        return [k for k, v in s.get("events", {}).items() if v.get("band") == "client-ready"]
    counts = s.get("counts", [])
    if not isinstance(counts, list):  # edited footage: team totals not scored
        return []
    return sorted({f"{r['metric']} ({r['team']}, {r['period']})" for r in counts
                   if r.get("band") == "client-ready"})


def headline(label: str, s_c: dict, s_a: dict | None, cost: dict | None) -> str:
    rc = ready_types(s_c)
    if s_a is None:
        return (f"{label}: client-ready alone: {', '.join(rc) if rc else 'none'}. "
                f"With Astra: {card.PENDING}.")
    ra = ready_types(s_a)
    return (f"{label}: client-ready alone: {', '.join(rc) if rc else 'none'}; with Astra: "
            f"{', '.join(ra) if ra else 'none'}; Astra step {cost.get('astra_per_match_hour') if cost else '-'} "
            f"per match hour.")
