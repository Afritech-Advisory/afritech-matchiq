# Coach's measures

**For a coaching staff that wants its own questions answered.** You say what matters to you, in your own
words. Each question becomes a number with a written rule, and pressing the number shows every moment it
counted. Ten questions at most.

## One measure

```yaml
for: TEAM                      # who "we" and "our" are
measures:
  - id: lost-own-half
    question: How often do we lose the ball in our own half?      # the coach's sentence, kept as said
    rule: The last thing we did on the ball, in our own half, before the other side had it.
    not_counted: Clearances, shots, and moves stopped by the half-time or full-time whistle.
    counts: {team: us, ball_lost: true, half: own half}           # the filter that applies the rule
    want: fewer                                                   # more, or fewer
```

Add `out_of` when the question is about a choice. "When the cutback is on, do we play it?" counts the
cutbacks played out of the cutbacks that were on, and also opens the ones that were not played.

Start from the coach's sentence:

```
python -m afritech_matchdata.measures --draft "balls lost in our own half"
```

The draft lists what to settle with the coach first. The rule and what does not count are always left blank
for the coach to agree. A word the tool does not know becomes a question back, and so does "not": say which action to count instead.

## Count a match

```
python -m afritech_matchdata.measures MATCH_DIR --set coach.yaml --past MATCH_1 MATCH_2 MATCH_3
```

Each folder holds `moments.json` and `match.json` (`name`, `minutes`, `period_video_start_s`).

| what you see | the rule behind it |
|---|---|
| The number | The length of the list of moments it opens. The page build stops if the two differ. |
| "Above", "below" or "inside the range" | The same rule on the same team's earlier matches, for each 90 minutes, or as a share when there is an `out_of`. |
| "Only 2 earlier matches, so no usual range yet" | A range needs three matches. |
| "Not in this match's data" | The match does not carry what the rule needs for the team the question is about. It is never shown as 0. |
| "Left out, too uncertain" | Automatic moments under 0.5 confidence, or with none given. They are left out and counted here, never filled in by hand. |
| "Measured" or "estimated from video" | Where the positions came from. The two kinds are never compared with each other. |

There is no overall score. The number answers one question and the video shows why.

## On a dashboard

Pass the results to `afritech_matchdata.dashboard.section_html(..., measures=results)`. The coach's questions
come first, before the chips. "Play these clips in a row" plays whatever is on show, in match order.

## The role a club needs

`measures.role_evidence` reads the same set for named players, one line for each rule, with the matches and
minutes behind it. Only matches that carry the read are counted. A question with `out_of` comes back as a
share. It never adds the lines into a total, and it gives no rate under three matches. It needs
every player's date of birth, and it leaves out anyone under 18 and names them, so that the under-18 rules
are read first.

## Worked example

`examples/coach_measures.py` counts four example questions on Croatia 3-5 Spain (Euro 2020) against Spain's
three matches before it: `docs/coach-measures/example-set.yaml` and `example-results.json`. Data: StatsBomb
Open Data. Afritech Sports wrote the four questions to show the format. No coach was asked.
