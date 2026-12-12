# Telestration grammar: five layers, one decision per still

Module: `afritech_matchdata/telestration.py`. Every still answers one question for the reader: what
was the decision, and why did it work or not. The grammar keeps each still readable in under three
seconds. The FIFA Training Centre telestration brief reports 25 to 30 % higher tactical recall among
14 Championship players when video was telestrated; a fixed grammar is how we keep that benefit on every still.

## The five layers (drawn in this order)

| layer | cue | what it shows | example |
|---|---|---|---|
| SPACE | `Space(zone=…)` or `Space(half_space="left")` | the area that matters | the box, a half-space, the gap between lines |
| STRUCTURE | `Structure(team, line)` | a team's line, joined player to player, with its width and the distance to the next line | the back four |
| FOCUS | `Focus(player)` | the one player the read is about, ringed and named | the receiver |
| MOVEMENT | `Movement(path, kind="ball"/"run", aerial)` | where the ball or a run went; curved more when the source marks the ball in the air | the line-breaking pass |
| TIME | `Time(freeze, clock)` | which freeze in a sequence, and the clock | FREEZE 1 · 38' |

## Cue budget on a still

At most **one** SPACE or STRUCTURE cue plus **one** FOCUS or MOVEMENT cue. TIME is always allowed.
`check_budget()` raises `CueBudgetError` when a still asks for more, so an overloaded still never renders.
A sequence of stills (`render_sequence`, for films) can move through the layers one freeze at a time.

## Words on a still

* A **READ line** is required: decision first, then its consequence, in one sentence
  ("Laporte finds Torres beyond the Croatia back line: 10 opponents bypassed with one pass").
  `render_still` refuses a still without one.
* Up to three **fact cards**: a number and what it means.
* The **source line** on every still: "Estimated automatically from match video by Afritech Sports"
  for `auto_video`, "Positions measured: StatsBomb Open Data 360 freeze frame" for 360 (with the StatsBomb
  logo card, as their terms ask).
* Client-safe wording: no "unverified", no "fails", no "X, not Y" headlines.

## Output formats

| format | size | look | use |
|---|---|---|---|
| `carousel` | 1920 x 1080 | purple-to-orange gradient, italic white headline with lime last line, orange tag bar carrying the READ line | social carousels |
| `navy` | 1920 x 1080 | logo navy #041448, blue #006CD2 frame and accents, text #7DB8F2 on navy | reports, dashboards, decks |
| `overlay` | video size | transparent PNG; with a homography the cues are warped onto the broadcast picture | films |
| `render_diagram` | 960 x 540 | pitch only, no words, logo card | cards on translated pages, where the words sit in page text |

All type is Montserrat (embedded, OFL). The Afritech Sports logo sits on a white rounded card top right:
the emblem plus "AFRITECH" in Montserrat Black #041448 and "SPORTS" in ExtraBold #006CD2.

## Labels never sit on each other

Labels are drawn last, above the players, and a label that would touch an earlier one steps clear of it.
