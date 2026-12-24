# Afritech Sports: working rules for this repo

## Afritech Sports, every repository (short form, Andrew's yes 24 Dec 2026)
- Andrew decides on content, tools, order of work and what goes live. Where a choice is open, ask him a lettered Gatekeeper question; don't decide it yourself.
- A template he shares is there for its ideas, its thought process and its visualisation. Build on it; don't replace it with your own approach.
- New published content waits in a pull request until he has seen it and merged it. Nothing goes on LinkedIn while the work behind it isn't ready.
- Every rule, skill, template and check already set applies in full. If one can't be met, stop and say so; don't ship around it.
- Every fact, number, name and claim comes from a checked source. Anything unconfirmed stays out.
- If Claude can't make a deliverable to the set standard (for example a LinkedIn PDF carousel to his template), the work goes to Gemini or ChatGPT and their result is sent. Nothing weak ships.
- Before writing or changing any page, card, dashboard or text, read the Four Sentences (the afritech-four-sentences skill and memory file): who it's for, what they get, why they'd believe us, the one action. Every page's first screen passes the stranger test: someone outside football can say who it's for and what to do next. If not, rewrite before publishing. A sharper sentence goes to Andrew as a lettered Gatekeeper question; never change the master yourself.

## Brand colours (Andrew, 3 Dec 2026; MatchIQ re-skinned 15 Dec 2026, Gatekeeper 1D)
- Same rule as the home site (afritechsports.github.io, .claude/rules/design.md "Brand rules") and the Tournament Desk: one main colour, Afritech logo navy #041448, and one accent, Afritech blue #006CD2. No orange, teal, gold or green accents. Montserrat only, inlined (assets/fonts, SIL OFL 1.1).
- Never plain white or plain black backgrounds. Light areas use tints (#EEF1F7 page, #E4EAF3 cards, #E6F0FA blue band); dark areas use logo navy #041448.
- Blue text on light tints is #0059AD; blue text on navy is #7DB8F2; never #006CD2 as text on navy. Button text on blue is white. All text passes WCAG AA.
- Chart series and team colours, the red error and loss state and the amber "to fill" markers on sample templates are kept for meaning (the Japan v Nigeria dashboard keeps its team colours, --jpn and --nga).
- `assets/brand7.py` applies the brand last to every page in every language, at the end of `i18n/build.py`, so new pages cannot drift. Write new pages in the new colours from the start; the pass is the safety net.

## Type scale (Andrew, 29 Nov 2026, Gatekeeper 1D)
- Same as the home site: body text 17px with 1.65 line height on every width; secondary notes and number-tile captions 16px; short labels (eyebrows, badges, source tags) 13px. Body text is never under 16px on a phone.
- It lives in the "type scale v6" block of the shared bar CSS (sitebar.py), so every page gets it. On phones the three-across number tiles stack, one per row.

## Every desk, equal and easy to find (Andrew, 16 Dec 2026)
In his words: "HNL Juniori desk should be added to all the appropriate language pages not just the Croatian section. All desks get equal treatment across board and should be easy to find and not buried somewhere in and on the website."
- One desk list, same order and wording on every Afritech site and in every language: Intercontinental Cup Desk · U-17 Tournament Desk · 1. HNL Juniori Desk · CV Desk · MatchIQ. It lives in the home site's DESK_LIST (redesign/site_chrome.py) and in DESKS in each shared bar (Tournament Desk src/sitebar.py, CV Desk tools/sitebar.py, MatchIQ assets/sitebar.py). A new desk goes into all four in the same session.
- A desk link on a page in another language opens that desk's copy in the same language where one exists (the CV Desk switches language in place).
- Every desk exists in every language the site offers: the Juniori desk is in English, Croatian, French, Kiswahili and Brazilian Portuguese (hnl-juniori/<lang>/, dictionaries src/i18n/juniori_hr.py and juniori_tr.py; a missing word stops the build and is listed in src/i18n/missing-juniori-<lang>.txt).
