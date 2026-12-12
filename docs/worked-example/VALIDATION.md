# Validation: players bypassed on 10 StatsBomb 360 actions

Match: Croatia 3-5 Spain, UEFA Euro 2020 round of 16 (StatsBomb match 3794686). Data: StatsBomb Open Data.

Definition used (as Hudl Statsbomb publishes it): an opponent is bypassed when it stood goal-side of the
ball (nearer the goal being attacked) at the start of the action and no longer does at the end. A
backward or square action bypasses no one. With a single 360 freeze frame the opponents are held where
the frame shows them and the ball is moved to the recorded end location.

The independent count works on the raw StatsBomb 120 x 80 grid straight from the JSON, with no code
from `afritech_matchdata`: opponents with x greater than the pass start and not greater than the pass end.
The Afritech count runs through the whole chain (360 frame to KeyFrame in 105 x 68 m to geometry).
`tests/test_statsbomb_validation.py` asserts that the two agree on every row.

| # | Period | Clock | Team | Passer | Pass | Afritech players bypassed | Independent count, raw grid | Defenders bypassed (five deepest) | Agree |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 00:39 | Spain | Aymeric Laporte | ground pass, forward | 0 | 0 | 0 | yes |
| 2 | 1 | 15:15 | Spain | Pedri | ground pass, forward | 6 | 6 | 5 | yes |
| 3 | 1 | 28:26 | Spain | Aymeric Laporte | ground pass, forward | 1 | 1 | 0 | yes |
| 4 | 1 | 43:53 | Croatia | Marcelo Brozović | high pass, forward | 1 | 1 | 1 | yes |
| 5 | 2 | 52:20 | Spain | Álvaro Morata | low pass, forward | 2 | 2 | 2 | yes |
| 6 | 2 | 66:30 | Croatia | Joško Gvardiol | low pass, forward | 4 | 4 | 4 | yes |
| 7 | 2 | 86:12 | Croatia | Marcelo Brozović | high pass, forward | 9 | 9 | 5 | yes |
| 8 | 3 | 97:43 | Spain | César Azpilicueta | ground pass, forward | 0 | 0 | 0 | yes |
| 9 | 4 | 109:06 | Spain | Fabián Ruiz | ground pass, forward | 1 | 1 | 1 | yes |
| 10 | 1 | 00:00 | Spain | Pedri | ground pass, backward | 0 | 0 | 0 | yes |

10 of 10 agree. Row 10 is the backward pass (0 by definition); row(s) 8, 9 are in extra time.
