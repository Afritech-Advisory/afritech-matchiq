# For the afritech-matchiq skill: "3D pitch graphics" section

`tools/pitch3d/README.md` refers to this section of the afritech-matchiq skill. The skill is managed
outside this repository, so paste the block below into it (after "Match story video export",
before "Client-facing discipline").

---

## 3D pitch graphics (15 Dec 2026, move plan approved by Andrew)
Tool: `tools/pitch3d/` in afritech-matchiq. Data file: `tools/pitch3d/library.json`.
1. Four Sentences first. Brand: navy #041448, blue #006CD2, Montserrat only; team colours, the threat wash and goal marks kept for meaning.
2. **Footage-match gate, before any tagging:** check scoreboard, venue, date, kits and score against the fixture you mean to tag. If any differ, it is a different match and needs its own dataset. Never place one match's tags on another match's footage. If a request names the wrong match, say so first and stop until it is settled.
3. Tagging: new matches are tagged with `afritech_matchdata.autotag` and set `"tagging": "automated"`. The three November 2026 matches were tagged by eye and keep the "Tagged by eye" label.
4. Facts only from the dataset and checked match reports, named in Sources. Times follow `match.timebase`. No scorer named unless the footage shows the last touch.
5. Languages: interface lines in `i18n/ui.json`, match text in `i18n/<slug>.json`; a missing line stops the build.
6. Publish: `python3 scripts/publish.py`, then `python3 i18n/build.py` from the repo root. Public edition: key frames, no clip. Client edition (`EDITION=client`): clip in step with the pitch, never committed here.
7. Check 390, 768 and 1280 px in all four languages and run the sources-only check before the pull request.
8. Caveats on every output: tagged by eye or automatically, threat and xG illustrative, players by shirt number only.
