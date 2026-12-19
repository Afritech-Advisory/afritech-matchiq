# National-team attack and defence ratings

Internal developer notes. Every senior men's international side gets an **attack rating**, a
**defence rating** and an **overall rating**. MatchIQ pre-match, post-match and dossier work read
opponent strength from here.

> **Client wording.** Anything a client could ever see says "attack rating" and "defence rating".
> Never "Elo", "2EloOD", "multielo" or the paper names. The method names below are for this code only.

## Quick use

```python
from afritech_matchdata.ratings import match_preview, match_vs_expectation, opponent_adjusted

match_preview("Morocco", "Nigeria", "2026-12-21", neutral=True)
# expected goals both sides, win/draw/loss odds, most likely scores, low_scoring flag
match_vs_expectation("Iraq", "Iran", "2026-11-17", 1, 1)
opponent_adjusted([{"date": "2025-03-21", "team": "Nigeria", "opponent": "Rwanda", "goals": 1}])
```

DuckDB:

```python
from afritech_matchdata.ratings.db import ratings_connection
con = ratings_connection()
con.sql("SELECT team, attack, defence FROM national_ratings_latest WHERE african AND settled")
```

CLI:

```
python -m afritech_matchdata.ratings refresh          # download, verify or update the lock, rebuild
python -m afritech_matchdata.ratings refresh --offline
python -m afritech_matchdata.ratings validate         # held-out test, exits 1 if off the reference
python -m afritech_matchdata.ratings check-library    # needs requirements-ratings-check.txt
```

## Data

`github.com/martj42/international_results` (CC0): `results.csv` and `former_names.csv`, pinned in
`data/ratings/source.lock.json` (commit SHA and SHA-256 of each file), with a copy in
`data/ratings/source/` so tests run offline. Former names map to current names (Zaïre to DR Congo,
Dahomey to Benin, ...); the pinned file already uses current names, so the mapping changes no row
today but stays in place for older or edited copies. Rows with a missing score are dropped. The file
is parsed as data only; names that a spreadsheet could read as a formula are refused.

## Method

**Overall rating (benchmark):** World Football Elo. Start 1500, `We = 1 / (10^(-dr/400) + 1)`,
`dr = R_home - R_away + 100` on non-neutral ground. K: World Cup 60; continental finals (African Cup
of Nations, UEFA Euro, Copa América, AFC Asian Cup, Gold Cup, Oceania Nations Cup, Confederations
Cup, CONCACAF Championship) 50; any qualification and Nations Leagues 40; other tournaments 30;
friendlies 20; all times 1.25. Goal-difference multiplier 1 (margin 0-1), 1.5 (2), (11 + margin)/8 (3+).

**Attack and defence (default, `afritech`):** per team `A` and `D` in rating points, start 0.

```
log xg_home = mu + h*[not neutral] + c*(A_home - D_away)
log xg_away = mu + c*(A_away - D_home)            c = ln(10)/400, mu0 = ln(1.3), h0 = 0.25
A_home += k*w*(g_home - xg_home);  D_away -= k*w*(g_home - xg_home)   (and the same for the away side)
k = 8, w = K_competition / 40 (before the 1.25), goals capped at 8
mu += 0.002*(r_home + r_away)/2;   h += 0.002*(r_home - r_away)/2 on non-neutral ground (r = goals - xg)
```

Higher defence = fewer goals conceded. `goals_for` / `goals_against` in the tables are the goals the
side would score / concede against an average side active in the last four years, on neutral ground.

**Odds and scores:** an ordered logistic map from the rating gap (`log(xg_home/xg_away)`; for the
overall rating `dr/400`) to win/draw/loss, fitted on 2000-2013 only. Scores: independent Poisson grid
from the two expected-goal values.

## Validation (held-out 2014 to 17 Nov 2026)

Output of `python -m afritech_matchdata.ratings validate` on the pinned file (50,093 matches; ratings
from 1872, outcome map fitted on 2000-2013). "Single" = overall rating, "split" = attack and defence.

| Test group | Matches | Log loss single -> split | RPS single -> split | Correct calls single -> split | Total-goals error single -> split | Log-loss gap (95% interval) |
| --- | --- | --- | --- | --- | --- | --- |
| All internationals | 12,547 | 0.8794 -> 0.8717 | 0.1728 -> 0.1708 | 59.8% -> 60.3% | 1.429 -> 1.394 | 0.0077 (0.0053 to 0.0103) |
| Any African team | 3,204 | 0.9482 -> 0.9421 | 0.1837 -> 0.1822 | 54.8% -> 55.1% | 1.336 -> 1.279 | 0.0061 (0.0018 to 0.0104) |
| Africa v Africa | 2,643 | 0.9456 -> 0.9403 | 0.1826 -> 0.1812 | 54.5% -> 54.7% | 1.328 -> 1.261 | 0.0053 (0.0005 to 0.0098) |
| Africa v Africa, AFCON + World Cup qualifiers | 1,782 | 0.9089 -> 0.9029 | 0.1756 -> 0.1738 | 57.2% -> 57.2% | 1.342 -> 1.265 | 0.0060 (0.0003 to 0.0116) |

Total-goals error = mean absolute error of total goals (each side capped at 8); for the overall
rating, expected goals come from one pooled Poisson fit `exp(a +- b*dr/400)` on 2000-2013. Paired
bootstrap: 4,000 resamples, seed 20261219. "African" = the 54 CAF members that are FIFA members
(`teams.py`). Every log loss matches the brief's reference within 0.002 (the test in
`tests/test_ratings.py` enforces it).

## Check against the author's library

`check-library` runs `multielo-football` 0.2.65 (commit c6c7b7e9) on the same file:

| Model | Rank corr. attack | Rank corr. defence | Log loss 2014+ | RPS 2014+ | Log loss, any African team | RPS, any African team | Log-loss gap ours - library (95% interval) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Ours (brief rule) | 1 | 1 | 0.8717 | 0.1708 | 0.9421 | 0.1822 | |
| 2eloOD | 0.994 | 0.996 | 0.8711 | 0.1706 | 0.9429 | 0.1823 | +0.0007 (-0.0007 to +0.0021) |
| 2eloODCh | 0.980 | 0.990 | 0.8770 | 0.1723 | 0.9490 | 0.1840 | -0.0052 (-0.0076 to -0.0029) |
| 2eloODCac | 0.994 | 0.996 | 0.8702 | 0.1703 | 0.9414 | 0.1820 | +0.0015 (+0.0004 to +0.0027) |

Rank correlations over the 256 sides that played in the last four years. Both `2eloOD` and
`2eloODCac` are ported into `models.py` (`variant="multielo_2elood"`, `"multielo_2eloodcac"`) and
reproduce the library to 0.00 rating points on every match, so either can be selected without the
library (`refresh --variant ...`, `validate --variant ...`).

**Default: the brief's rule (`afritech`).** The update rule is the same family as the library's
(log-linear expected goals, attack up and opposing defence down by the same goal surprise); the
differences are the scale (400 vs 777-1935 points), the home term (ours on the home side's scoring
only, the library's on both sides), our drift in the base rate and home term, and the library's
competition tiers and goal-margin weights. The library's production system (2eloODCac) scores 0.0015
better in log loss, but its parameters were tuned by cross-validation over 1950 onwards, which
includes our 2014-2026 test years; ours were fixed on 1990-2013 before the test window. A 0.0015 edge
from a model that has seen the test years is not a held-out win, so the default stays with the clean
result. Re-tuning 2eloODCac on 1990-2013 only and re-running this table is the test that would justify
switching. The paper's elite-era normalisation (a 0-10 index anchored on ranks 3-8 of active sides)
is not exposed by the library API (it lives in the library's website script), so it is not applied.

## Dossier wording rule (from Crandall, Hu and Yu, "From Shots to Skills", arXiv:2612.23717)

Expected goals per 90 is far more stable season to season than goals above expected (0.79 vs 0.19).
Forward grades lean on chance getting; finishing above or below expected goals is labelled low
confidence until there is at least a full season of shots. This is a note for the dossier team; the
scouting skill change waits for Andrew's ruling.

## Known limits

* Results only: no shots, xG, line-ups or red cards. A side's rating moves on scores alone.
* Unsettled ratings: `settled` is false for sides with fewer than 25 internationals in the last four
  years; their ratings carry more noise. Teams that played nothing in four years have no rank.
* Men's senior internationals only (the source file includes non-FIFA sides such as CONIFA members;
  they are rated so that their opponents' ratings stay right, and are not flagged African).
* Ratings on a date are the ratings before that day's matches; the outcome map was fitted on
  2000-2013, so odds for earlier dates are in-sample.

## Credits

* C. Rennó-Costa, "Offensive-Defensive Elo Ratings for Tactical Analytics in International Football",
  arXiv:2612.25619 (2026); library `github.com/cesarrennocosta/multielo-football` (MIT, declared in its
  pyproject and README; the repository has no LICENSE file).
* Results data: `github.com/martj42/international_results` (CC0 1.0).
* World Football Elo method: eloratings.net.
