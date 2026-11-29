# Afritech Sports: working rule for this repo

Before writing or changing any page, card, dashboard or text in this repo, read
the Afritech Four Sentences (the afritech-four-sentences skill and the
afritech-four-sentences memory file):

1. Who this is for
2. What they get
3. Why they'd believe us
4. The one action we want them to take

Every page's first screen must pass the stranger test: someone outside football
can say who it's for and what to do next. If they would ask "so what do you
actually do?", rewrite before publishing.

When work here shows a sharper way to say one of the four sentences for this
repo's reader, put it to Andrew as a lettered Gatekeeper question. Don't change
the master yourself.

## Brand colours (Andrew, 29 Nov 2026)
- Same rule as the home site (afritechsports.github.io, CLAUDE.md "Brand rules"): one main colour, Afritech navy #1B2C55, and one accent, Afritech green #16843D. No orange, teal, gold or blue accents.
- Never plain white or plain black backgrounds. Light areas use tints (#EEF1F7 page, #E4EAF3 cards, #EAF4EE green band); dark areas use deep navy #0E1B3F.
- Green text on light tints is #106A30; green text on navy is #7FD39B; button text on green is white. All text passes WCAG AA.
- Chart series colours, the red error and loss state and the amber "to fill" markers on sample templates are kept for meaning.
- The shared top bar (sitebar.py) carries a small "brand fixes v6" block that every page gets.

## Type scale (Andrew, 29 Nov 2026, Gatekeeper 1D)
- Same as the home site: body text 17px with 1.65 line height on every width; secondary notes and number-tile captions 16px; short labels (eyebrows, badges, source tags) 13px. Body text is never under 16px on a phone.
- It lives in the "type scale v6" block of the shared bar CSS (sitebar.py), so every page gets it. On phones the three-across number tiles stack, one per row.
