> **Moved on 30 December 2026.** This desk runs from the main website: https://afritechsports.github.io/matchiq/
> The pages here only forward old links there, because those links are in posts, emails and PDFs. Never delete this repository, and don't run the build here: it would overwrite the forwarding pages.
> Work on the desk in https://github.com/AfritechSports/matchiq, where `tools/old_address.py` writes these pages.

# Afritech Sports MatchIQ

Public match library for Afritech Sports Technology and Innovation Group Limited.

Website: https://afritech-advisory.github.io/afritech-matchiq/

Each match lives in `matches/<date-teams-competition>/`. Every dashboard is a single file that works offline on a phone. Public dashboards use broadcast key frames; the full clip editions are kept in the private client repo.

To add a match, follow the publishing checklist in Afritech Sports' private files (see [PUBLISHING.md](PUBLISHING.md)).

Contact: andrewrukidi@gmail.com

## Four languages

Every page is published in English, French, Kiswahili and Brazilian Portuguese (copies under `fr/`, `sw/` and `pt/`, each with a language bar). After adding or changing a page, add the French, Kiswahili and Brazilian Portuguese wording for any new text to `i18n/strings.py` and run `python3 i18n/build.py`. The build stops and lists any text that has no translation in `i18n/missing.txt`. Names, scores and source titles stay as written.

## Nothing on a public page sends people away (Andrew, 20 Nov 2026)

Goal footage plays inside the dashboard only. No "watch on" links to broadcasters or video sites on any public MatchIQ page, and video sources in the sources list are credited as text without a link. Written sources (match reports, federations, statistics) keep their links so every figure can be checked.

## Key-moment layer: `afritech_matchdata` (12 Dec 2026)

Every key moment as one frame with every visible player placed, drawn with a fixed five-layer
grammar, plus three reads (opponents bypassed, cutback available, checked before receiving) and a
"Find the moment" filter that finds moments and plays the clip in the page, offline.

* Package `afritech_matchdata/` (BSD-3-Clause): KeyFrame format, tag format v1.1, geometry, stills,
  the filter, Sportscode export, tracking sync, and the automatic video pipeline (no person places a
  player or tags a moment).
* Coach's measures (the coach's own questions, each number opening its moments): `docs/COACH_MEASURES.md`.
* Docs: `docs/KEYFRAME_FORMAT.md` (with every licence), `docs/TELESTRATION_GRAMMAR.md`, `docs/DATA_FORMAT.md`.
* Worked example and validation: `docs/worked-example/`.
* Install: `pip install -r requirements.txt` (Python 3.12). Tests: `python -m pytest -q`.
* Detector weights: YOLOX (Apache-2.0), fetched on first run from the YOLOX GitHub release and checked by
  sha256; set `AFRITECH_MODEL_DIR` to keep them in one folder.

## National-team ratings: `afritech_matchdata.ratings` (19 Dec 2026)

Attack, defence and overall ratings for every senior men's international side, for MatchIQ previews,
post-match reads and dossiers (`match_preview`, `match_vs_expectation`, `opponent_adjusted`).

* Tables in `data/ratings/` (parquet and csv, readable by DuckDB); source results pinned in
  `data/ratings/source.lock.json`.
* `python -m afritech_matchdata.ratings refresh` rebuilds; `... validate` reruns the held-out test.
* Method, validation and limits: `afritech_matchdata/ratings/README.md`. Method after C. Rennó-Costa,
  arXiv:2612.25619, checked against his library `multielo-football` (MIT); results data
  `martj42/international_results` (CC0).
