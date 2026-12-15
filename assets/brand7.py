"""Brand v7 for every MatchIQ page (Andrew, 15 Dec 2026, Gatekeeper 1D): the same look as the home site
(afritechsports.github.io, brand rules of 3 Dec 2026) and the Tournament Desk (src/brand7.py there). One main colour,
Afritech logo navy #041448, one accent, Afritech blue #006CD2, Montserrat only, inlined so dashboards stay offline.

Applied last by i18n/build.py to every English and translated page, every build, so the palette cannot drift.
The pass is idempotent: running it on an already-branded page changes nothing.

Kept for meaning: chart series and team colours, the red loss and error state, and the colours inside images.
Pages in SERIES_PAGES use the old navy and green as team series colours (Japan #1B2C55, Nigeria #16843D): on those
the stylesheets move to the brand except the team variables (--jpn, --nga, --prk), and the chart drawings keep theirs."""
import base64
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

# 29 Nov 2026 palette -> 3 Dec 2026 palette (same map as the desk, plus MatchIQ's own ink, muted and bar-link tones)
HEX = {
    "1B2C55": "041448",  # navy (main colour)
    "0E1B3F": "041448",  # deep navy: dark areas use logo navy
    "0A1638": "041448",  # footer navy
    "13254F": "182757",  # card on navy
    "16843D": "006CD2",  # accent
    "106A30": "0059AD",  # accent as text on light tints
    "7FD39B": "7DB8F2",  # accent as text on navy
    "EAF4EE": "E6F0FA",  # accent band
    "1E293B": "041448",  # body ink
    "4A5670": "3A4A6B",  # muted text on tints (AA)
    "C9D6E6": "D6DEEE",  # language-bar links on navy
}
RGB = {"27,44,85": "4,20,72", "14,27,63": "4,20,72", "22,132,61": "0,108,210", "16,106,48": "0,89,173",
       "127,211,155": "125,184,242", "10,22,56": "2,10,40"}
_hex = re.compile(r"#(" + "|".join(HEX) + r")\b", re.I)
_rgb = re.compile(r"rgba?\(\s*(" + "|".join(k.replace(",", r"\s*,\s*") for k in RGB) + r")\s*([,)])")
_stack = re.compile(r"""-apple-system,\s*BlinkMacSystemFont,\s*"Segoe UI",\s*Roboto,\s*Arial,\s*sans-serif""")
_inter = re.compile(r"""(font-family=["']|font:[^;"']*?)Inter,\s*""")
_block = re.compile(r"<style id=\"afs-brand-v7\">.*?</style>", re.S)

SERIES_PAGES = {"matches/2026-11-07-japan-nigeria-u17w-final/index.html"}


def _fonts():
    faces = []
    for w in (400, 600, 700, 800):
        b64 = base64.b64encode((ROOT / f"assets/fonts/montserrat-latin-{w}.woff2").read_bytes()).decode()
        faces.append(f"@font-face{{font-family:'Montserrat';font-style:normal;font-weight:{w};font-display:swap;"
                     f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")
    return "".join(faces)


CSS = """<style id="afs-brand-v7">%s
html body,html body .afs-bar,html body .afs-bar *,html body .afs-lang{font-family:'Montserrat',-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
html body :is(h1,h2,h3){font-family:'Montserrat',-apple-system,"Segoe UI",Roboto,Arial,sans-serif;font-weight:800;letter-spacing:-.01em}
.afs-bar a:hover,.afs-bar summary:hover{background:rgba(255,255,255,.10)}
</style>"""


def _recolour(s):
    s = _hex.sub(lambda m: "#" + HEX[m.group(1).upper()], s)
    return _rgb.sub(lambda m: m.group(0).replace(m.group(1), RGB[re.sub(r"\s+", "", m.group(1))], 1), s)


def apply(html, rel):
    """Recolour and re-type one page. rel is its path from the site root (English path for translations)."""
    html = _block.sub("", html)
    if rel in SERIES_PAGES:
        # stylesheets move to the brand, except the team variables; chart drawings (SVG attributes) keep their colours
        def style(m):
            keep = {}
            def hold(v):
                keep[f"@@{len(keep)}@@"] = v.group(0)
                return f"@@{len(keep) - 1}@@"
            t = re.sub(r"--(jpn|nga|prk)\s*:\s*#[0-9A-Fa-f]{6}", hold, m.group(0))
            t = _recolour(t)
            for k, v in keep.items():
                t = t.replace(k, v)
            return t
        html = re.sub(r"<style[^>]*>.*?</style>", style, html, flags=re.S)
    else:
        html = _recolour(html)
    html = _stack.sub("'Montserrat',-apple-system,\"Segoe UI\",Roboto,Arial,sans-serif", html)
    html = _inter.sub(r"\1'Montserrat',", html)
    return html.replace("</head>", CSS % _fonts() + "</head>", 1)
