# MatchIQ 3D pitch analyses: method

Moved from the old Afritech-Sports-Technology repository (`pitch-visualizer` and the
`afritech-pitch-graphics` skill) on 15 Dec 2026, under the move plan Andrew approved that day.
The tool lives in `tools/pitch-3d/`; the pages it makes are listed in `data/pitch-3d.json`.

## Who it is for
Coaches, analysts and federations: a real match rebuilt on a 3D pitch, with the threat each pass
added and the coaching point each passage raises. The one action is "Talk to us on WhatsApp".

## Steps
1. **Four Sentences and MOTION.md first.** Write the four for the reader of this analysis. Logo navy
   #041448 ground, blue #006CD2 accent, Montserrat only. Data colours (heat, xT, xG, team kits) are
   kept for meaning.
2. **Footage-match gate (before any tagging).** Check the footage against the match you mean to tag:
   scoreboard, venue, date, kits and score. If any differ, it is a different match and needs its own
   dataset (`tools/pitch-3d/matches/<slug>.json`). Never place one match's tags on another match's
   footage. A request can name the wrong match: say so first and stop until it is settled.
3. **Tagging.** New analyses are tagged with the automated tagger (afritech-matchiq skill). The three
   moved analyses were tagged by eye and carry the "Tagged by eye" label (`"tagging": "eye"` in
   `data/pitch-3d.json`); a new automated one uses `"tagging": "auto"`.
4. **Facts come only from the dataset and checked sources.** Times follow `match.timebase` (match
   clock when the footage shows one, clip time when it does not). No scorer is named unless the
   footage shows the last touch. Date, venue and competition come from a published match report,
   named in the page's Sources.
5. **Translate.** Every dataset text has French, Kiswahili and Brazilian Portuguese wording in
   `tools/pitch-3d/matches/<slug>.i18n.json`; interface text is in `tools/pitch-3d/src/i18n.ts`.
   The build stops on any missing translation.
6. **Build and publish** (below), then check every page at 390, 768 and 1280 px in all four
   languages, and run the sources-only check.
7. **Caveats on every output:** positions tagged by eye (or automatically), threat and xG
   illustrative, players by shirt number only.

## Build and publish
    cd tools/pitch-3d && npm ci
    npm run build:single                 # every dataset, four languages, into matches/<folder>/3d/
    node scripts/posters.mjs             # poster.png per language (needs a local server on :8765)
    cd ../.. && python3 tools/pitch3d_pages.py && python3 i18n/build.py

- Public pages carry no broadcast clip (PUBLISHING: key frames only on public dashboards). The clip
  tab is hidden when a dataset has no clip. `INCLUDE_CLIP=1 npm run build:single` makes a client
  edition with the clip, which is never committed here.
- Pages are one file each, fully offline: Three.js, icons, Montserrat and the logo are inlined.
- A new analysis joins on its own: add its dataset with a `publish.folder`, add one entry to
  `data/pitch-3d.json`, run the commands above. The match page, the 3D analyses index
  (`pitch-3d/`), the library card and the home site's index all read that file.

## Dataset format
One JSON file per match in `tools/pitch-3d/matches/`.

    {
      "match": { "title", "competition", "home", "away", "result", "played", "timebase",
                 "window", "footage", "description", "startScore" },
      "teams": [ { "code": "RSA", "name": "South Africa", "kit", "trim", "lane", "accent",
                   "ring", "attacks": "right" }, ... ],
      "open": "g4",
      "clip": { "fps": 30, "frames": 11846, "src": "clip.mp4" },
      "units": "metres",
      "sequences": [ { "id", "label", "title", "score", "end", "videoOffset", "attack",
                       "notes": ["...", "...", "..."],
                       "events": [ { "t", "team", "type", "from": [x, y], "to": [x, y],
                                     "outcome", "pressure": { "within5", "nearest" }, "note" } ] } ],
      "publish": { "folder": "2026-11-13-south-africa-kenya-afcon-q" }
    }

- `t`, `end`: seconds on the `match.timebase` clock. `videoOffset`: add to the clock to get seconds
  into the clip.
- `teams`: home team first. `code` is what events use in `team`. `kit` is the player mark, `trim`
  its rim, `lane` the ball paths and value tags, `accent` the header underline and timeline ticks,
  `ring` the ring round the dot. `attacks` is the goal the team attacks, `left` (x = 0) or `right`
  (x = 105), taken from the footage; a sequence from the other half carries its own `attack`.
- `open`: id of the sequence shown first. `match.startScore`: `[home, away]` goals before the first
  tagged sequence.
- `outcome`: `complete`, `incomplete`, `goal`, `won`, `lost`. The page stops on a team code that is
  not in `teams`.

| type | Shown as | Drawn as |
|---|---|---|
| throw_in | Throw-in | lane |
| pass | Pass | lane |
| cross | Cross | lane |
| gk_kick | Keeper kick | lane |
| clearance | Clearance | lane |
| shot | Shot | thicker lane, goal flash |
| carry | Carry | dashed ground run |
| take_on | Take-on | dashed ground run |
| recovery | Recovery | ring |
| tackle | Tackle | ring |
| claim | Keeper claim | ring |

Threat: xT is credited only for completed passes, crosses, throw-ins and carries (end minus start).
Shots get xG instead. Pressure: high if two or more opponents are within 5 m or the nearest is within
1.5 m; medium if one; low otherwise.

## Social video (reel)
`tools/pitch-3d/scripts/reel/` (plan.py, beats.py, capture.mjs, compose.py) as moved. The voiceover
is the timing reference: every replay, freeze-frame and highlight lands on the action the voice
describes. Check one frame per caption line before sending. Reels follow MOTION.md and never go on
LinkedIn before Andrew has seen them.
