# For the afritech-matchiq skill: section to add

Paste the block below into the afritech-matchiq skill (SKILL.md), after "Match story video export"
and before "Client-facing discipline". The skill is a synced plugin, so it is changed where Andrew
manages skills, not in this repository. Full method: `docs/PITCH_3D.md`.

---

## 3D pitch analyses (15 Dec 2026, move plan approved by Andrew)
Tool: `tools/pitch-3d/` in afritech-matchiq (moved from the old pitch-visualizer). Pages list: `data/pitch-3d.json`.
1. Four Sentences first; MOTION.md look (logo navy #041448, blue #006CD2, Montserrat only). Data colours kept for meaning.
2. **Footage-match gate, before any tagging:** check scoreboard, venue, date, kits and score against the match you mean to tag. If any differ, it is a different match and needs its own dataset. Never place one match's tags on another match's footage. If a request names the wrong match, say so first and stop until it is settled.
3. New analyses are tagged automatically and labelled "Tagged automatically" (`"tagging": "auto"`). The three moved in Dec 2026 were tagged by eye and keep the "Tagged by eye" label.
4. Facts only from the dataset and checked match reports (named in Sources). Times follow `match.timebase`. No scorer named unless the footage shows the last touch.
5. French, Kiswahili and Portuguese for every text (`matches/<slug>.i18n.json`, `i18n/strings.py`); the builds stop on a missing one.
6. Build: `npm run build:single`, posters, `python3 tools/pitch3d_pages.py`, `python3 i18n/build.py`. Public pages carry no broadcast clip; `INCLUDE_CLIP=1` only for a client edition, never committed.
7. Check 390, 768 and 1280 px in all four languages and run the sources-only check. A new entry in `data/pitch-3d.json` adds the match page, the library card, the 3D index and, on the home site's next build, its `pitch-3d/` page.
8. Caveats on every output: tagged by eye or automatically, threat and xG illustrative, players by shirt number only.
