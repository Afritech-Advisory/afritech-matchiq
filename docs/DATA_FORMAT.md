# Afritech tag format, v1.0 and v1.1

Module: `afritech_matchdata/tags.py` (`read_tags`, `write_tags`). A tag file is UTF-8 CSV, one row per
event, on the Opta-style 0-100 grid with the team of the row attacking left to right (x = 100 is the
opponent's goal line).

From 12 Dec 2026 tag rows are written by the automatic pipeline (`afritech_matchdata.pipeline.events`)
or read from an open data source. No step asks a person to tag a moment or place a player. The value
`tagged` in `source` exists only so older v1.0 files still load.

## v1.0 columns

Required: `match_id, period, minute, second, team, event`.
Optional: `jersey, player, outcome, x, y, end_x, end_y, video_time_s, notes`.

## v1.1 adds (all optional; blank means "not recorded")

| column | values | meaning |
|---|---|---|
| `format_version` | `1.1` | missing means 1.0 |
| `video_frame_index` | int | frame in the video the KeyFrame came from |
| `period_video_start_s` | float | where the period's kick-off sits in the video (Sportscode export uses it) |
| `control_state` | in control, under pressure, contested | |
| `directness` | direct, patient | |
| `cutback` | available, taken, missed, none | |
| `checked_before_receiving` | yes, no, not visible | from head-turn samples; "not visible" when the head could not be seen |
| `seen_open_side` | open, tight, none | |
| `source` | auto_video, 360, tracking, tagged | v1.0 files read as `tagged` |
| `confidence` | 0 to 1 | required on every automatic row; rows under 0.5 are not written |

A v1.0 file reads unchanged; writing it back as v1.1 and reading it again gives the same rows
(`tests/test_keyframe_tags.py`). The reader accepts blank jerseys, extra time (periods 3 and 4,
penalties 5) and event names it has not seen before, and stops with a plain message on a missing
required column or a value outside the lists above. Possession and ball state are left empty because
tags do not record them.

## Tools

* `tools/afritech_reader.py`: read a tag file and print a summary.
* `tools/load_match.py`: load a match folder (tags, KeyFrames, tracking if present).
* `tools/to_sportscode.py`: export to Sportscode XML, period-aware, with key-frame moments as codes.
* `tools/add_key_moments.py`: put the "Find the moment" section into a dashboard.
