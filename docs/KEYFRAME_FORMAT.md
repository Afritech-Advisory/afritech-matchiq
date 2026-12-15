# KeyFrame format v1 (`keyframe-1`)

A KeyFrame is one moment of a match with every player we can see placed on the pitch. It is the
unit the key-moment layer draws, filters and measures. Package: `afritech_matchdata` (BSD-3-Clause),
module `afritech_matchdata/keyframe.py`.

## Who places the players

Nobody by hand. A KeyFrame comes from one of three sources, written in `source`:

| source | where the positions come from | `confidence` |
|---|---|---|
| `tracking` | a tracking file (synced to events with databallpy only when both exist) | `measured` |
| `360` | a StatsBomb Open Data 360 freeze frame | `measured` |
| `auto_video` | the automatic pipeline on match video (`afritech_matchdata.pipeline`) | `estimated` (always) |

Every `auto_video` output carries the label **"Estimated automatically from match video by Afritech Sports"**.

## Fields

| field | type | meaning |
|---|---|---|
| `schema` | str | `keyframe-1` |
| `match_id` | str | the match id used across the repo |
| `period` | int | 1, 2, 3 and 4 for extra time, 5 for penalties |
| `video_file`, `video_frame_index`, `video_time_s` | str, int, float | where the frame sits in the video (blank for 360 and tracking) |
| `game_clock` | str or null | match clock as recorded; left blank when it was not read automatically |
| `source`, `confidence` | str | see the table above |
| `attacking_direction` | `right` or `left` | `right`: the team in possession attacks x = 105 |
| `team_in_possession` | str or null | |
| `players[]` | list | `team, x, y, jersey, visible, vx, vy, confidence, role, actor, name, orientation_deg` |
| `ball` | object or null | `x, y, z, confidence`; **null when the ball was not detected** |
| `event_id` | str or null | the event the frame belongs to (360 and tracking) |
| `homography` | 3x3 or null | image to pitch, `auto_video` only |
| `calibration_confidence` | float or null | `auto_video` only; frames under 0.85 are not kept |
| `n_not_placed` | int | people the detector saw but we did not place (low confidence or kit not clear) |
| `notes`, `extra` | str, object | kept as written (`extra.visible_area` holds the 360 camera polygon; automatic frames keep `extra.boxes`, each placed player's image box in the same order as `players`) |

Coordinates are metres on a 105 x 68 pitch, origin at the bottom-left corner of the team attacking
right. Jersey numbers are blank when they were not legible. A player below confidence 0.5 is never
stored: absent means "not visible" or "not detected", never zero.

## Conversions

* `to_opta()` / `from_opta()`: the Opta-style 0-100 grid used by the tag files, through
  `afritech_matchdata.pitch.standardize()` (mplsoccer's marking-aware Standardizer, so the box
  and the six-yard area land on the same markings in both grids).
* `to_cdf()`: the Common Data Format v1.0 frame layout (centre origin, metres) where the field exists there:
  `match_id` to `meta.match.id`, `period`, `game_clock` to the frame clock, `video_frame_index` to `frame_id`,
  players and ball to `team.players[].x/y` and `ball.x/y/z`.
* `dump()` / `load()`: JSON Lines, one KeyFrame per line.

`validate()` rejects an unknown source, an `auto_video` frame marked `measured`, a period outside 1 to 5,
a player off the pitch, and any player or ball under the confidence threshold.

## Reads computed from a KeyFrame (`afritech_matchdata/geometry.py`)

| read | definition |
|---|---|
| `players_bypassed` | opponents goal-side of the ball at the start and not at the end (Hudl Statsbomb's published definition). A backward or square action is 0. |
| `defenders_bypassed` | the same, counted over the five deepest outfield opponents |
| `line_heights`, `distances_between_lines` | each team's visible outfield players split into lines at the largest depth gaps |
| `half_space_occupancy` | players in each half-space band |
| `reach_map` | who reaches each point first (reaction 0.7 s, 5 m/s, contested within 0.3 s), after Spearman's pitch-control idea |
| `cutback_available` | ball within 12 m of the byline and wide of the six-yard box, and a team-mate within 20 m standing between the penalty spot and the six-yard line, inside the box width, with at most one opponent within 1.5 m of the pass line |
| checked before receiving | from head-turn samples in the 1.5 s before the reception, read again from the video at 8 frames a second (`Pipeline.scan`): the receiver is followed back by box overlap, the head direction comes from the pose model, and the bearing to the ball from the ball detection (else the passer). Yes, no or not visible; the receiver must be at least 80 px tall in at least 4 readings |

If the ball was not detected, every read that needs it stops with "the ball was not detected in this frame"
instead of guessing.

## Fixed panorama cameras (Pixellot and similar)

Some match cameras film the whole pitch from one fixed head and also stream a 1080p view cut from it.
`afritech_matchdata.pipeline.panorama` and `pipeline.fixed` use both, with no person clicking anything:

1. **Pitch, once per match.** The panorama background (the median of frames spread over the match) is
   fitted to the pitch markings. The pitch's own size is fitted too. Under a score of 0.6 nothing is placed.
2. **Clock.** The two streams are matched by their sound (`fixed.audio_offset`). On the match we tested
   the same segment number was 144.7 s apart in the two streams, so segment numbers alone are not enough.
3. **Players.** Everyone is placed from the panorama (players there are 15 to 40 px tall). Feet more than
   0.5 m off the pitch are left out (benches, staff, crowd), and no kit keeps more than 11 players: the
   least confident extras are left out and counted.
4. **Ground correction, once per match.** The panorama fit is looser far from the camera. Wherever a
   1080p frame snaps cleanly onto its white lines, the players' feet in both views give ground points.
   A smooth correction field (Gaussian weights, 4 m smoothing) is fitted from them and applied to every
   panorama position. On the match we tested: 2,597 ground points kept from 59 frames, median panorama error
   1.98 m before and 0.84 m after, each point predicted from the other frames only (largest correction 3.78 m).
   The first pass places the 1080p frames (step 5) to collect these points; the second pass uses the corrected positions.
5. **1080p view.** Each 1080p frame is mapped onto the pitch: image features matched to the panorama
   give a starting guess, then the frame is snapped onto its own white lines. When a frame shows too few
   lines to snap (the camera is looking at open grass), it is followed from the last snapped frame by
   matching image features between the two 1080p frames; after 6 frames without a snap it is dropped.
   A small correction (shift, turn, scale) is then fitted between the two sets of feet before pairing
   them within 2 m. If fewer than 5, or under 40 % of the 1080p players, pair up (a replay, a close-up),
   the 1080p frame is not used. The paired 1080p boxes carry shirt numbers and the head-checks
   (`Pipeline.scan`). Positions always come from the panorama, so they do not jump when the 1080p view cuts.

On the two goal windows we tested (56 and 60 frames, all with the pitch fitted), the 1080p view was
placed in 47 and 55 frames (10 and 23 of them by following), and paired players were a median 1.18 m and 2.48 m
apart after the ground correction, against 2.23 m and 3.68 m without it. It took about 23 s of computer
time per frame on 4 CPU cores with no graphics card: 44 minutes for 58 s of video, about 46 minutes per minute of video.

`examples/worked_example_panorama.py` runs the whole chain on two video files.

## Licences of everything the pipeline uses

| component | licence | use |
|---|---|---|
| kloppy 3.19.1 | BSD-3-Clause | readers |
| mplsoccer | MIT | pitch drawing, grid conversion |
| databallpy | MIT | tracking and event sync, only when both exist |
| duckdb | MIT | "Find the moment" and "Ask your match" queries |
| PyYAML 6.0.3 | MIT | the "Ask your match" vocabulary and saved questions |
| numpy, pandas | BSD-3-Clause | |
| pillow | MIT-CMU | stills |
| matplotlib | PSF | pitch base |
| opencv-python-headless | Apache-2.0 | lines, homography, video, SIFT image features |
| scipy 1.18.1 | BSD-3-Clause | panorama fit, pairing players across two views, matching the sound of two streams |
| ffmpeg (command-line tool, run, never linked or shipped) | LGPL-2.1 or GPL, depending on the build | decodes the sound of two streams to find their clock offset |
| onnxruntime | MIT | detector inference |
| YOLOX ONNX weights (Megvii, release 0.1.1rc0) | Apache-2.0 | players and ball; downloaded and checked by sha256 |
| RTMPose-m ONNX (MMPose model zoo, body7, 2023-05-04) | Apache-2.0 | 17 body keypoints for head direction ("checked before receiving"); downloaded from OpenMMLab and checked by sha256 |
| RapidOCR (rapidocr-onnxruntime 1.4.4, PP-OCR models in ONNX), optional extra `[ocr]` | Apache-2.0 | shirt numbers, digits 1 to 99 only |
| Montserrat | SIL OFL 1.1 | type on every still |
| StatsBomb Open Data | StatsBomb's open-data terms: credit with their logo | worked example and validation |

Not used: statsbombpy (no licence published, so the open data is read as raw JSON), anything AGPL or GPL
in shipped code, SoccerNet (needs a signed agreement), and any paid feed. Kinovea (GPL-2.0) is named
only in the course outlines as a tool learners install themselves.

## What this cannot replace

* EPTS-grade accuracy: from one broadcast or amateur camera, positions are estimates (a metre or two
  near the camera, more far away), and speeds are not reported from single frames.
* Players off screen are not placed. A frame shows who the camera shows.
* Shirt numbers too small or turned away stay blank, and so does "checked before receiving" for
  players under 80 px tall. On 640 x 360 broadcast clips players in open play are 30 to 55 px tall,
  so both need 1080p video (a 1080p broadcast or a Pixellot hdMP4) to be read in open play.
* Video rights stay with their owners: the pipeline reads video Afritech is allowed to use and
  publishes diagrams, never the footage.
