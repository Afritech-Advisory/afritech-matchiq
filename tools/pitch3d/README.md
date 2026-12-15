# MatchIQ 3D pitch analysis (pitch3d)

The engine behind the "3D pitch analyses" in the MatchIQ library. It replays tagged match passages as ball-path
arcs over an expected-threat surface on a 3D pitch, with pressure, xG, an event log and coaching notes read aloud.
Moved here on 15 Dec 2026 from `Afritech-Advisory/Afritech-Sports-Technology/pitch-visualizer` (main), with the
work from its two open branches folded in: the starting-score field and dataset reference from
`claude/south-africa-v-kenya`, and the reel capture notes from `claude/south-africa-v-kenya-pitch-graphics`
(already restored on main as `scripts/reel/`).

## Publish

    cd tools/pitch3d && npm install
    python3 scripts/publish.py          # 3D pages in four languages, match pages, 3D index, library cards
    cd ../.. && python3 i18n/build.py   # French, Kiswahili and Brazilian Portuguese library pages

`library.json` is the data file: one entry per match (dataset slug, library folder, date, competition, title, venue,
tagging, sources). Add an entry and run the two commands; the match joins the 3D index and the library on its own.

Each 3D page is one offline file (Three.js, Montserrat, icons, dataset and key frames inlined; no outside request).
Brand: navy #041448, blue #006CD2, Montserrat only (Andrew, 3 Dec 2026). Team colours, the threat wash and the
amber goal marks are kept for meaning.

## Two editions

- **Public** (default, `EDITION=public`): no clip. Each goal shows three key frames (build-up, strike, ball in the
  net) from `keyframes/<slug>/<sequence>-<n>.jpg`, credited in the page. This follows the MatchIQ publishing rule:
  public dashboards carry key frames, never clips.
- **Client** (`EDITION=client`, English only): the match clip plays in step with the pitch. Clips are never committed
  here; client editions go to the private client repository.

    MATCH=<slug> LANG_CODE=en EDITION=client npx vite build --mode single   # dist-single/<slug>/client/en/

## Languages

`LANG_CODE` is en, fr, sw or pt. Interface lines: `i18n/ui.json`, looked up by exact English wording (`t()` in
`src/i18n.ts`). Match text: `i18n/<slug>.json`. A missing line stops the build. Spoken notes use a voice in the page
language (Kenyan English first in English, Kenyan Kiswahili first in Kiswahili, Brazilian Portuguese in Portuguese).

## Tagging rule

The three November 2026 matches were tagged by eye from broadcast footage (to within about 5 m) and are labelled
"Tagged by eye" on every page. New matches follow the automated-tagging rule: tag with `afritech_matchdata.autotag`
and set `"tagging": "automated"` in `library.json`. Before tagging any footage, pass the footage-match gate
(scoreboard, venue, date and kits match the fixture), as in the afritech-matchiq skill, 3D pitch graphics section.

## Structure

- `src/core/SceneManager.ts` renderer (antialiased), perspective camera, ambient and directional light, resize handling, damped OrbitControls, render loop
- `src/core/Picker.ts` raycast picking on click or tap (drags are ignored); opens the inspect card with coordinates, zone, threat and the 5 m pressure pocket
- `src/pitch/` FIFA dimensions (105 x 68 m, 1 unit = 1 m) and the pitch slab with markings, goals and the 12 x 8 zone grid
- `src/viz/ThreatSurface.ts` custom `ShaderMaterial`: positional xT plus a dynamic `vec3[32]` uniform of intensity points (x m, y m, weight), blended cyan to magenta to amber in the fragment shader
- `src/viz/PassingLanes.ts` `buildPassingLanes(json, options)`: tracking JSON in, volumetric lanes out (`CatmullRomCurve3` and `TubeGeometry`, glowing waypoint sprites, translucent direction arrows that rescale with camera distance)
- `src/data/coordinates.ts` maps tracker coordinates (metres, normalised, or image pixels with a homography) to pitch metres
- `src/viz/EventLayer.ts` carries, duels, the ball and playback
- `index.html` page markup; nothing in it is specific to one match, and nothing loads from the network
- `matches/<match>.json` the dataset for each match: teams, colours, attack direction, sequences. The build puts it in the page's `tracking-data` block
- `scripts/build-single.mjs` builds each match and writes the published copy and the preview copy
- `src/data/match.ts` types and helpers for the dataset, including the two teams; `src/data/models.ts` the xT and xG estimates
- `src/main.ts` interface wiring and playback


## Dataset format

One JSON file per match in `matches/<slug>.json`:

    {
      "match": { "title", "competition", "home", "away", "result", "window", "played", "resultNote",
                 "timebase": "match" | "clip", "startScore": [0, 0],
                 "footage": { "grade", "kind", "rights", "method" } },
      "teams": [
        { "code": "RSA", "name": "South Africa", "kit": "#ffcf00", "trim": "#00854a", "lane": "#ffd84d", "accent": "#ffcf00", "attacks": "right" },
        { "code": "KEN", "name": "Kenya", "kit": "#e5343f", "trim": "#111318", "lane": "#ff5a5f", "accent": "#e5343f", "attacks": "left" }
      ],
      "open": "g4",
      "clip": { "fps": 30, "frames": 5799, "src": "clip.mp4" },
      "sequences": [
        { "id": "g1", "label": "Clip 1:05", "title": "South Africa 1–0", "end": 69, "videoOffset": 0,
          "attacks": { "RSA": "left", "KEN": "right" },
          "notes": ["...", "...", "..."],
          "events": [ { "t": 65, "team": "KEN", "type": "pass", "from": [12, 50], "to": [14, 32], "outcome": "complete",
                        "player": 4, "pressure": { "within5": 1, "nearest": 3 }, "note": "..." } ] }
      ]
    }

- `t`, `end`: seconds on the match clock (or into the clip when `timebase` is `clip`). `videoOffset`: add it to `t`
  for seconds into the clip.
- `teams`: home team first; `code` is what events use. `attacks`: the goal each team attacks (`left` is x = 0,
  `right` is x = 105); a sequence from the other half carries its own `attacks`.
- `open`: the sequence shown first; default is the last one with a goal.
- `startScore`: goals scored before the first tagged sequence. The header counts tagged goals on top of it, so tag
  every goal the clip shows.
- `outcome`: complete, incomplete, goal, saved, off, won, lost. Types: throw_in, pass, cross, carry, take_on, shot,
  clearance, recovery, tackle, claim, gk_kick. Coordinates are metres on a 105 x 68 m pitch.
- Threat (xT) is credited only for completed passes, crosses, throw-ins and carries; shots get xG from distance and
  angle. Pressure: high if two or more opponents within 5 m or the nearest within 1.5 m; medium if one; low otherwise.

## Reel (social video)

`scripts/reel/` builds a captioned 4:5 film from a match page: see `scripts/reel/README.md`. Capture with `?reel=1`.
