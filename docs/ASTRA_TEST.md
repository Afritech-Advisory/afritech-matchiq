# Whole-match automatic tagging and the Astra check

`afritech_matchdata.autotag` tags a whole match from its video with open-source tools, scores the
result against a verified MatchIQ reference, builds a pack an outside video model (Astra) can check
blind, and scores that model's corrections. Nothing is tagged by hand: an output under its confidence
threshold is left out ("not detected", "not visible").

## Commands

```
python -m afritech_matchdata.autotag run    MATCH_DIR [--fps 2] [--detector yolox_m]
python -m afritech_matchdata.autotag score  MATCH_DIR --reference reference.json --out OUT
python -m afritech_matchdata.autotag pack   MATCH_DIR PACK_DIR [--music DIR] [--logo FILE]
python -m afritech_matchdata.autotag finish --astra ASTRA_DIR --match MATCH_DIR --reference reference.json --out OUT
```

## match.json

```json
{
  "match_id": "abc", "title": "Home v Away", "competition": "...", "date": "2026-12-12", "venue": "...",
  "final_score": "0-0 (5-4 pens)", "camera": "broadcast",
  "teams": {"Home": {"kit": "green", "aliases": []}, "Away": {"kit": "yellow", "aliases": []}},
  "referee_kit": "black",
  "attacking_right": {"1": "Home", "2": "Away"},
  "scoreboard_box": [0.0, 0.0, 0.4, 0.12],
  "sample_fps": 2,
  "videos": [{"file": "first_half.mp4", "period": 1, "kickoff_video_s": 12.0}]
}
```

`camera` is `broadcast` (scoreboard clock, cuts, replays) or `fixed` (one camera, ends from
`attacking_right`). Kits use the names in `pipeline/teams.py`.

## What each step does

| Step | Tool | Output |
|---|---|---|
| Players, goalkeepers, referees, ball | YOLOX through ONNX Runtime (pipeline.detect) | boxes |
| Pitch registration | pitch lines to a homography onto 105 x 68 m (pipeline.calibrate) | KeyFrame homography |
| Reprojection error | white-line pixels mapped to the pitch, median distance to the nearest standard marking (autotag.broadcast) | metres per frame; over 1.0 m gives no positions |
| Team split | kit colour (pipeline.teams) | team per player |
| Shirt numbers | RapidOCR where the player is at least 90 px tall (pipeline.jersey) | jersey or blank |
| Cuts, graphics, replays | histogram cuts, grass share, clockless stretches next to a wipe (autotag.broadcast) | segments; replay events marked is_replay |
| Match clock | scoreboard OCR, straight-line fit per period (autotag.broadcast) | match_clock on every tag |
| Passes, receptions, carries, cutbacks, corners | ball path and possession changes (pipeline.events) | tags |
| Shots | ball travelling at the goal in view (autotag.pipeline, SHOT rules) | tags |
| Goals | a confirmed change of score on the scoreboard | shot with outcome goal |
| Fouls, cards, substitutions, offsides, saves, clearances, throw-ins, free kicks | not detected: no action-spotting model is used (see Licences) | listed in run.json |

Every position, pitch picture and positional number carries the label
"Estimated automatically from match video by Afritech Sports". Positions are written only at key
moments (KeyFrame v1, confidence "estimated"); players off camera are left out.

## Scoring

`score.py` implements SCORECARD_METHOD.md v1.0:

- Event matching (event logs): type and team agree, times within 2.0 s (shots, goals, corners, free
  kicks, cards, substitutions) or 1.5 s (passes, receptions, carries, recoveries); other types use 2.0 s.
  Closest in time first, each reference event once. Precision, recall, F1, team, player and outcome
  accuracy, median timing error. A tag inside a replay is a false tag.
- Counts (team totals): agreement = 1 - |machine - reference| / max(reference, 1), floored at 0, per
  team and per period (1H, 2H, ET, PEN). Periods the footage does not cover are not scored.
- Key moments: right type, team and player (where named) within 60 s of match clock; timeline recall,
  order and score state.
- Verdict: three yes/no checks (mechanism, team favoured, decisive player or unit), both texts printed.
- Positions: reprojection error per period, event location error in metres (median, share within 5 m),
  plausibility (11 a side, inside the pitch by 2 m, 10.5 m/s, goalkeepers), shape lines against the
  published shape.
- Corrections: fixed, broke, neutral, new right, new wrong, missed errors, effect on F1 or agreement.
- Bands: client-ready 0.95 and above (and every key moment found), analyst-assist 0.75 to 0.94, not
  ready below 0.75.

## Hand-off pack

`pack` writes README.txt, match.json, tags.csv, timeline.csv, numbers.csv, keyframes/ (PNG with the
video time and tag_id at bottom left, plus keyframes.json), clips/ (8 to 20 s, H.264, AAC, faststart),
video_low/ (720p, about 2 Mbps, 15-minute parts), corrections_template.csv, brand/ and music/. It
refuses to write any file named like a reference, a score or a report: the outside model checks blind.

## Licences (read 14 Dec 2026)

| Tool or weights | Licence | Use |
|---|---|---|
| YOLOX code and COCO weights (Megvii, GitHub release 0.1.1rc0) | Apache-2.0 | detection |
| ONNX Runtime | MIT | runs the detector |
| OpenCV (opencv-python-headless) | Apache-2.0 | video, homography, drawing |
| RapidOCR (rapidocr-onnxruntime) and its PP-OCR models | Apache-2.0 | scoreboard and shirt numbers |
| NumPy, SciPy | BSD-3-Clause | maths |
| Matplotlib | Matplotlib licence (PSF-based) | scorecard PDF |
| Montserrat | SIL Open Font Licence 1.1 | scorecard type |
| FFmpeg | LGPL 2.1+ (GPL in some builds) | clips and low-size video; called as a program, never shipped |

No GPL or AGPL code is in this package. SoccerNet videos and anything behind an account, a
non-disclosure agreement or signed terms are not used.
