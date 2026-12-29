# Ask your match

**For coaches and analysts who want the moments behind a question, not a spreadsheet.** You type a
question in plain words. The tool tells you how it read the question, then lists the moments that answer
it, with clip times and a Hudl Sportscode timeline. A word it does not know is named back to you. It never
guesses.

```
python -m afritech_matchdata.ask docs/worked-example/ask-360 "Which passes by Pedri took out 5 or more opponents in the second half?" --us Spain
How we read your question: Passes, player Pedri, second half, that took out 5 or more opponents.
4 moments
  48:14 (period 2) | Spain | 48' Pedri: pass | opponents bypassed 5
  ...
```

Add `--xml answer.xml` to write the answer as a Sportscode timeline (needs `match.json` with
`period_video_start_s`), and `--sql` to print the query that ran.

## How a question is read

1. Patterns read the numbers first. Counts are "3 or more", "3+", "at least 3" and "more than 2", and
   numbers up to twenty can be written as words. Shirt numbers are "#10", "number 10", "shirt 10" and
   "no. 10". Minutes are "between 60 and 75", "60-75", "after 80 minutes", "the last 15 minutes" and
   "in the 84th minute".
2. The words after a count say what is counted. "opponents" or "players" means Opponents bypassed. "back
   five", "back four" or "back three" means the five, four or three deepest outfield opponents. "Back
   line", "defenders" or "defence" with no number is not guessed: the answer asks "How many players are
   in their back line: 3, 4 or 5?" and runs nothing until the question says.
3. The vocabulary in `afritech_matchdata/ask_vocab.yaml` matches the longest phrase first. It covers
   actions, teams ("we", "they"), halves and extra time, phases, zones, pressure, direct or patient attacks,
   cutbacks, head checks and goal starts. Team and player names come from the match itself.
4. Anything left over shows in the read line as "Not understood, so left out". Nothing is guessed.
5. A question that names two values of one field, for example "which were patient, and which were
   direct", gives the answer split by that field.

"We" and "our" need the team they stand for (`--us`, or the dashboard the question is asked on). Without it
the tool says so and runs nothing.

## Saved questions

`afritech_matchdata/saved_questions.yaml` holds nine questions a coach asks most. A test checks that each
one still reads as its stored filter, so a change to the vocabulary cannot quietly change a saved question.

| id | question |
|---|---|
| bypass-3 | Which passes took out 3 or more of their players? |
| midfield-line | Where did we break their midfield line? |
| back-five | When did their back five get bypassed? |
| build-up-pace | Which of our build-ups were patient, and which were direct? |
| won-under-pressure | When were we under pressure when we won the ball? |
| cutbacks | Which cutbacks were available, and which did we take? |
| shoulder-check | Did our receivers check their shoulder before the ball came? |
| goal-starts | How did each goal start? |
| lost-own-half | Where did we lose the ball in our own half? |

On a dashboard the saved questions sit above the "Find the moment" chips as buttons. Pressing one sets the
filter and shows "How we read your question" above the moments. There is no free-text box on a page. A
question appears only when the match carries the reads it needs and at least one moment answers it.

## One request, one reel

```
python -m afritech_matchdata.reel MATCH_DIR "balls lost in our own half" --us TEAM --video match.mp4 --credit "Footage: ..." --out reel.mp4
```

The same question, cut from the match video in match order. A strip under the picture shows the clock, the
question, the count and the footage credit, and never covers play. Moments that overlap become one piece. A question with a word
the tool does not know makes no reel, and a moment with no video is counted and named. `match.json` needs
`period_video_start_s`, or `clip_files` (clip name to file) when the moments are already cut into clips. A
moment with no match clock comes last in its half and is labelled by `video_time_s`, its time on the film. Add `--plan-only` to list the pieces first.

## Asking with Claude

When Claude answers a question about a match:

1. Run `afritech_matchdata.ask` first, and quote its "How we read your question" line exactly.
2. Write SQL against the moments table (`afritech_matchdata.dashboard.moments_table`) only when the
   vocabulary cannot express the question. Say that the vocabulary could not.
3. Always show the read line and the SQL that ran, so the person can check both.
4. When the tool reports "Not in this match's data", say so. Do not answer from another source.

## The reads

| read | where it comes from |
|---|---|
| Opponents bypassed | Opponents goal-side of the ball at the start of a pass or carry that are no longer goal-side of it at the end. A backward action counts 0. With one freeze frame, the opponents are held where they stood. |
| Back five, four or three bypassed | The same, counting only the five, four or three deepest outfield opponents. "Back five" with no count is read as 3 or more of them. |
| Lines broken, midfield line | The defending team's visible outfield players split into three lines. A line is broken when the ball starts short of its mean depth and ends beyond it. Needs at least 3 visible outfield opponents. |
| Phase | Where the action started: build-up (first third), progression (middle third), final third. Goals are "finish". |
| Zone | Where the action ended: box, final third, middle third, defensive third. |
| Half | Which half the action started in, seen from the team that made it: own half or opposition half. |
| Ball lost | The last thing a team did on the ball before the other side had it: a pass that did not arrive, a bad touch, a failed dribble or a tackle suffered. Clearances, shots and moves ended by the half-time or full-time whistle do not count. One for each spell of possession at most. The worked example below leaves out touches that are not a pass, carry, reception, shot or ball won, so it answers "not in this data"; `examples/coach_measures.py` includes them. |
| Completed | The pass reached a team-mate. |
| Set piece | What dead ball the move started from: free kick, corner, throw-in or penalty; `none` for open play. "Set pieces" means all four. |
| Control | Under pressure (the data's pressure flag), contested (duels and 50-50s), otherwise in control. |
| Direct or patient | Per possession that gained at least 10 m towards goal: direct when it gained ground at 3.0 m/s or faster from its first action to its furthest point, otherwise patient. Possessions that gained less are not given either value. The 3.0 m/s line was settled on the two proof matches below (Andrew, 29 Dec 2026) and applies to matches built from that date: at 1.5 m/s more than three in four possessions were direct in both matches, so the label told them apart from almost nothing; 3.0 m/s, about the median speed, splits both matches near the middle. Work already published, including the worked examples in this repository, was built at 1.5 m/s and stays as it went out. |
| Cutback | Taken when the data marks it. Available when the ball is near the byline, wide of the six-yard box, and a team-mate stands between the penalty spot and the six-yard line with at most one opponent across the pass. |
| Goal start | The first action of a possession that ended in a goal. Own goals are not counted. |

Opponents bypassed follows the Players Bypassed definition published by Hudl StatsBomb (2 Dec 2026). The
pages call it "Opponents bypassed". This is our own count from the definition. It is not Hudl data, and
Afritech Sports has no partnership with Hudl.

Moments read from video carry "Estimated automatically from match video by Afritech Sports". Moments read
from StatsBomb 360 freeze frames carry the StatsBomb credit.

### Minimum sample

`ask.phase_summary` gives each team's shares by control and by directness with "seen in N moments". A team
seen in fewer than 10 moments with that read is left out. A value never seen is left out too, not shown as
0%.

## Proof: Croatia 3-5 Spain, Euro 2020 (StatsBomb Open Data 360)

`python examples/ask_360.py --out docs/worked-example/ask-360` builds every moment of the match (3,864
actions) and runs the saved questions for each team. Results are in
`docs/worked-example/ask-360/results.json`. It runs in about 9 seconds on one CPU core and needs no video.

**Opponents bypassed check.** All 2,159 passes and carries with a freeze frame and an end location (1,188
passes, 971 carries) were counted twice. The first count is the package's `geometry.players_bypassed`,
on the package's pitch grid. The second is a separate count written straight on StatsBomb's raw 120 x 80
grid. They agree on 2,159 of 2,159, for all opponents and for the back five, four and three. Ten passes are also counted
by hand in `tests/test_statsbomb_validation.py`. This checks that the code follows the definition. It is
not a comparison with Hudl StatsBomb's own published values, which are not in the free data.

| question | Spain | Croatia |
|---|---|---|
| Which passes took out 3 or more of their players? | 201 | 139 |
| Where did we break their midfield line? | 199 | 135 |
| When did their back five get bypassed? (3 or more) | 157 | 139 |
| Which of our build-ups were patient, and which were direct? | 434 moments: 304 direct, 130 patient | 336 moments: 270 direct, 66 patient |
| When were we under pressure when we won the ball? | 28 | 19 |
| Which cutbacks were available, and which did we take? | 16: 14 available, 2 taken | 9: 8 available, 1 taken |
| Did our receivers check their shoulder before the ball came? | not in this data | not in this data |
| How did each goal start? (moments that started a move ending in a goal) | 7 of the 8 goals (the own goal is not counted) | same |

Head checks need video. A 360 freeze frame does not show which way a player is looking, so that question
answers "not in this data" rather than zero.

**Second proof match: Italy 1-1 Spain (Euro 2020 semi-final, StatsBomb match 3795220).** Same build,
results in `docs/worked-example/ask-360-italy-spain/results.json` (moments not stored; rebuild with
`python examples/ask_360.py --match 3795220 --out DIR`). The two counts agree on 2,255 of 2,255 passes and
carries (1,199 passes, 1,056 carries), for all opponents and for the back five, four and three.

How fast possessions that gained at least 10 m moved, the reading behind "direct or patient":

| | Croatia v Spain | Italy v Spain |
|---|---|---|
| possessions | 173 | 167 |
| speed at the 10th, 25th, 50th, 75th, 90th percentile (m/s) | 0.95, 1.65, 3.04, 5.38, 9.97 | 0.95, 1.75, 3.34, 5.31, 9.67 |
| direct at 1.5 m/s | 133 (77 %) | 131 (78 %) |
| direct at 2.5 m/s | 103 (60 %) | 110 (66 %) |
| direct at 3.0 m/s (the line used) | 90 (52 %) | 97 (58 %) |

The worked example page `docs/worked-example/croatia-spain-360/index.html` carries the saved questions on
its 17 drawn moments, asked for Spain.

## What it does not do

- It does not understand free sentences beyond its vocabulary. That is deliberate: every answer can be
  checked against the read line.
- It does not reach any outside service. There is no paid model and no network call, and a test blocks
  every outside request.
- It does not show prices.

## Watching

Hudl's Football MCP and Video API are expected in early 2027. Nothing here is built against them. When
they are public, check whether they offer moments a coach could ask about in the same way, and under what
terms.
