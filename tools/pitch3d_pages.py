"""Build the MatchIQ 3D pitch pages from data/pitch-3d.json.

    python3 tools/pitch3d_pages.py      then   python3 i18n/build.py

Writes, in English (i18n/build.py makes the fr/, sw/ and pt/ copies):
  matches/<folder>/index.html     a library page for each analysis whose "page" is "new"
  matches/<folder>/index.html     the 3D block inside an existing film page ("page": "film"),
                                  between <!-- pitch3d:start --> and <!-- pitch3d:end -->
  pitch-3d/index.html             the "3D pitch analyses" collection, one card per entry
  index.html                      the 3D cards in the Matches grid and the link to the collection,
                                  between <!-- pitch3d-cards:start --> and <!-- pitch3d-cards:end -->
The 3D viewers themselves (matches/<folder>/3d/) come from tools/pitch-3d (npm run build:single),
their posters from tools/pitch-3d/scripts/posters.mjs. A new entry in the data file joins every
list here and on the home site on the next build; nothing else needs editing.
Brand: logo navy #041448, blue #006CD2, Montserrat only (embedded), tints for light areas."""
import base64, html, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = "https://afritech-advisory.github.io/afritech-matchiq/"
DATA = json.loads((ROOT / "data/pitch-3d.json").read_text())
FONTS = ROOT / "tools/pitch-3d/src/assets"
E = html.escape


def font_css():
    out = []
    for w in (400, 700, 800):
        b64 = base64.b64encode((FONTS / f"mont-{w}.woff2").read_bytes()).decode()
        out.append(f"@font-face{{font-family:Montserrat;font-weight:{w};font-display:swap;src:url(data:font/woff2;base64,{b64}) format('woff2')}}")
    return "".join(out)


CSS = """
:root{--navy:#041448;--blue:#006CD2;--blue-t:#0059AD;--blue-n:#7DB8F2;--ink:#041448;--muted:#3A4A6B;--page:#EEF1F7;--card:#E4EAF3;--band:#E6F0FA;--rule:#CFD8E6}
*{box-sizing:border-box}
body{margin:0;font:17px/1.65 Montserrat,system-ui,sans-serif;color:var(--ink);background:var(--page)}
.p3-head{background:var(--navy);color:#EEF1F7}
.p3-in{max-width:1040px;margin:0 auto;padding:28px 20px 30px}
.p3-top{display:flex;gap:16px;align-items:center}
.p3-top img{width:64px;height:72px;border-radius:10px;background:#EEF1F7;object-fit:contain;padding:3px;flex:none}
.p3-tag{color:var(--blue-n);font-size:13px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;margin:0}
h1{font-weight:800;font-size:clamp(30px,5.2vw,52px);line-height:1.1;margin:14px 0 10px}
.p3-lead{font-size:clamp(17px,2vw,20px);max-width:760px;margin:0;color:#D6DEEE}
.p3-meta{font-size:16px;color:#B9C4DA;margin:10px 0 0}
.p3-acts{display:grid;gap:10px;margin-top:22px}
@media(min-width:900px){.p3-acts{grid-template-columns:repeat(2,minmax(0,280px))}}
.p3-btn{display:flex;align-items:center;justify-content:center;min-height:48px;padding:10px 18px;border-radius:999px;font:700 15px Montserrat,system-ui,sans-serif;text-decoration:none;text-align:center}
.p3-btn.main{background:var(--blue);color:#fff}
.p3-btn.alt{background:rgba(255,255,255,.08);color:#EEF1F7;border:1px solid rgba(255,255,255,.28)}
main{max-width:1040px;margin:0 auto;padding:30px 20px 56px}
h2{font-weight:800;font-size:clamp(24px,3.4vw,34px);line-height:1.2;margin:34px 0 12px}
.p3-shot{display:block;border-radius:14px;overflow:hidden;background:var(--navy);line-height:0}
.p3-shot img{width:100%;height:auto;display:block}
.p3-cap{font-size:16px;color:var(--muted);margin:8px 0 0}
.p3-facts{margin:0;padding:0;list-style:none}
.p3-facts li{padding:12px 0;border-bottom:1px solid var(--rule)}
.p3-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.p3-chips span{font-size:13px;font-weight:700;background:var(--band);color:var(--blue-t);border-radius:999px;padding:4px 12px}
.p3-head .p3-chips span{background:rgba(255,255,255,.1);color:var(--blue-n)}
.p3-note{background:var(--card);border-radius:12px;padding:16px 18px;margin-top:22px;font-size:16px}
.p3-src{font-size:16px;color:var(--muted)}
.p3-src a{color:var(--blue-t)}
.p3-grid{display:grid;gap:18px;grid-template-columns:repeat(auto-fill,minmax(290px,1fr))}
a.p3-card{display:flex;flex-direction:column;text-decoration:none;color:inherit;background:var(--card);border-radius:14px;overflow:hidden;border-top:4px solid var(--blue)}
a.p3-card img{width:100%;aspect-ratio:16/10;object-fit:cover;display:block;background:var(--navy)}
.p3-cb{padding:16px 18px 18px;display:flex;flex-direction:column;flex:1}
.p3-comp{font-size:13px;color:var(--blue-t);font-weight:700;text-transform:uppercase;letter-spacing:.05em}
.p3-score{font-size:23px;font-weight:800;margin:6px 0 4px;line-height:1.2}
.p3-cm{font-size:16px;color:var(--muted)}
.p3-go{margin-top:auto;padding-top:14px;font-weight:700;color:var(--blue-t)}
.p3-cta{margin-top:44px;background:var(--navy);color:#EEF1F7;border-radius:14px;padding:24px}
.p3-cta p{margin:0 0 14px;font-size:18px}
.p3-cta .p3-acts{margin-top:0}
footer.p3-foot{text-align:center;font-size:16px;color:var(--muted);padding:24px;border-top:1px solid var(--rule)}
"""


def page(title, desc, rel, body):
    bar = re.search(r"<!-- afs-bar:start -->.*?<!-- afs-bar:end -->", (ROOT / "matches/2026-11-17-kenya-south-africa-afcon-q/index.html").read_text(), re.S)[0]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{BASE}{rel}">
<style>{font_css()}{CSS}</style>
</head>
<body>{bar}
{body}
<footer class="p3-foot">Produced by Afritech Sports Technology and Innovation Group Limited · Nairobi, Kenya</footer>
</body>
</html>
"""


def logo(up):
    # absolute, like the other library pages: the fr/, sw/ and pt/ copies sit one folder deeper
    return f'<img src="{BASE}assets/afritech-logo.jpg" alt="Afritech Sports Technology and Innovation Group Limited" width="64" height="72">'


def actions(primary, primary_label):
    return (f'<div class="p3-acts"><a class="p3-btn main" href="{primary}">{primary_label}</a>'
            '<a class="p3-btn alt" href="https://afritechsports.github.io/?src=matchiq-3d#talk">Talk to us on WhatsApp</a></div>')


TAG = {"eye": "Tagged by eye", "auto": "Tagged automatically"}
TAG_NOTE = ("How this was tagged: by eye, from the match highlights. Every position is placed from the pitch markings and is accurate "
            "to about 5 metres; threat and shot-quality values are illustrative. Our newer analyses are tagged automatically.")


def sources(a):
    if not a["sources"]:
        return ""
    items = "".join(f'<li><a href="{E(s["url"])}">{E(s["title"])}</a></li>' for s in a["sources"])
    return f'<section id="sources"><h2>Sources</h2><ul class="p3-src">{items}</ul></section>'


def what_block(a):
    return f"""<h2>What the 3D pitch shows</h2>
<ul class="p3-facts">
<li>{a['passages']} passages and {a['events']} tagged events on a 105 × 68 m pitch, played back in step with the match clock.</li>
<li>The threat each pass and carry added, and the quality of every shot, shown on the pitch as it happens.</li>
<li>Three coaching notes per passage, read aloud when you press Play, with space to add your own.</li>
<li>Three camera views: broadcast, tactical and behind the goal. Click any player or ball path for its numbers.</li>
</ul>"""


def match_page(a):
    rel = f"matches/{a['folder']}/"
    title = f"{a['fixture']} · MatchIQ 3D pitch analysis · Afritech Sports"
    desc = f"{a['fixture']}, {a['date_text']}: {a['summary'][0].lower() + a['summary'][1:]}"
    body = f"""<header class="p3-head"><div class="p3-in">
<div class="p3-top">{logo('../../')}<p class="p3-tag">{E(a['competition'])}</p></div>
<h1>{E(a['fixture'])}</h1>
<p class="p3-lead">For coaches and analysts: {E(a['summary'][0].lower() + a['summary'][1:])}</p>
<p class="p3-meta">{E(a['date_text'])} · {E(a['place'])}</p>
<div class="p3-chips"><span>3D pitch analysis</span><span>{TAG[a['tagging']]}</span><span>Works offline</span></div>
{actions('3d/', 'Open the 3D pitch')}
</div></header>
<main>
<a class="p3-shot" href="3d/"><img src="poster.webp" alt="The 3D pitch for {E(a['fixture'])}: ball paths, threat values and the passage list" width="1280" height="800" loading="lazy"></a>
<p class="p3-cap">Press the picture to open the 3D pitch. It runs in the browser on a phone or a computer.</p>
{what_block(a)}
{f'<p class="p3-note">{TAG_NOTE}</p>' if a['tagging'] == 'eye' else ''}
{sources(a)}
<div class="p3-cta"><p>Want MatchIQ on your matches?</p>{actions('../../pitch-3d/', 'See every 3D analysis')}</div>
<p><a class="p3-go" href="../../">Back to the MatchIQ library</a></p>
</main>"""
    return page(title, desc, rel, body)


def film_block(a):
    return f"""<!-- pitch3d:start --><section class="p3-film"><h2>The goals on a 3D pitch</h2>
<p>For coaches and analysts: {E(a['summary'][0].lower() + a['summary'][1:])}</p>
<a href="3d/"><img src="poster.webp" alt="The 3D pitch for {E(a['fixture'])}: ball paths, threat values and the goal list" width="1280" height="800" loading="lazy"></a>
<ul class="facts"><li>{a['passages']} passages and {a['events']} tagged events, played back in step with the match clock.</li>
<li>Three coaching notes per goal, read aloud when you press Play.</li>
<li>Tagged by eye from the highlights, to about 5 metres. Threat and shot-quality values are illustrative.</li></ul>
<a class="p3f-btn" href="3d/">Open the 3D pitch</a></section>
<style>.p3-film{{margin-top:40px}}.p3-film h2{{font-size:clamp(24px,3.4vw,34px);letter-spacing:0;text-transform:none;color:#041448;font-weight:800}}.p3-film p{{font-size:17px;line-height:1.65}}.p3-film img{{width:100%;height:auto;border-radius:12px;display:block;background:#041448}}.p3f-btn{{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:10px 22px;border-radius:999px;background:#006CD2;color:#fff;font-weight:700;text-decoration:none;margin-top:16px}}</style><!-- pitch3d:end -->"""


def card(a, up):
    return (f'<a class="p3-card" href="{up}matches/{a["folder"]}/3d/"><img src="{up}matches/{a["folder"]}/poster.webp" alt="" loading="lazy" width="1280" height="800">'
            f'<div class="p3-cb"><div class="p3-comp">{E(a["competition"])}</div><div class="p3-score">{E(a["fixture"])}</div>'
            f'<div class="p3-cm">{E(a["date_text"])} · {E(a["place"])}</div><div class="p3-cm">{a["passages"]} passages · {TAG[a["tagging"]].lower()}</div>'
            '<div class="p3-go">Open the 3D pitch</div></div></a>')


def collection():
    cards = "".join(card(a, "../") for a in DATA["analyses"])
    body = f"""<header class="p3-head"><div class="p3-in">
<div class="p3-top">{logo('../')}<p class="p3-tag">MatchIQ library</p></div>
<h1>3D pitch analyses</h1>
<p class="p3-lead">For coaches, analysts and federations: real matches rebuilt on a 3D pitch, with the threat each pass added and the coaching point each passage raises.</p>
{actions('#all', 'See the analyses')}
</div></header>
<main id="all">
<h2>Every 3D analysis</h2>
<div class="p3-grid">{cards}</div>
<p class="p3-note">Analyses marked "tagged by eye" were placed by hand from match highlights, accurate to about 5 metres. Our newer analyses are tagged automatically.</p>
<div class="p3-cta"><p>Want MatchIQ on your matches?</p>{actions('../', 'Back to the MatchIQ library')}</div>
</main>"""
    return page("3D pitch analyses · MatchIQ · Afritech Sports",
                "Real African football matches rebuilt on a 3D pitch by Afritech Sports MatchIQ, with threat values and coaching notes.",
                "pitch-3d/", body)


def check(a):
    d = json.loads((ROOT / f"tools/pitch-3d/matches/{a['dataset']}.json").read_text())
    n, ev = len(d["sequences"]), sum(len(s["events"]) for s in d["sequences"])
    if (n, ev) != (a["passages"], a["events"]):
        sys.exit(f"{a['folder']}: data file says {a['passages']} passages / {a['events']} events, dataset has {n} / {ev}")
    if d.get("publish", {}).get("folder") != a["folder"]:
        sys.exit(f"{a['folder']}: dataset {a['dataset']} publishes to {d.get('publish')}")
    for need in ("3d/index.html", "poster.webp"):
        if not (ROOT / "matches" / a["folder"] / need).exists():
            sys.exit(f"{a['folder']}: missing {need}; run the 3D build and the posters first")


def main():
    for a in DATA["analyses"]:
        check(a)
        f = ROOT / "matches" / a["folder"] / "index.html"
        if a["page"] == "new":
            f.write_text(match_page(a))
        else:
            src = re.sub(r"[ ]*<!-- pitch3d:start -->.*?<!-- pitch3d:end -->\n", "", f.read_text(), flags=re.S)
            src = src.replace('  <div class="cta">', film_block(a) + '\n  <div class="cta">', 1)
            f.write_text(src)
    (ROOT / "pitch-3d").mkdir(exist_ok=True)
    (ROOT / "pitch-3d/index.html").write_text(collection())
    # Library home: a card for each 3D-only match in the Matches grid, plus the collection link
    home = ROOT / "index.html"
    h = re.sub(r"\n[ ]*<!-- pitch3d-cards:start -->.*?<!-- pitch3d-cards:end -->\n?[ ]*", "\n    ", home.read_text(), flags=re.S)
    cards = "".join(
        f'\n    <a class="card" href="matches/{a["folder"]}/">\n      <div class="comp">{E(a["competition"])}</div>\n'
        f'      <div class="score">{E(a["fixture"])}</div>\n      <div class="meta">{E(a["date_text"])} · {E(a["place"])}</div>\n'
        f'      <div class="chips"><span>3D pitch analysis</span><span>{TAG[a["tagging"]]}</span></div>\n    </a>'
        for a in DATA["analyses"] if a["page"] == "new")
    block = f'<!-- pitch3d-cards:start -->{cards.lstrip()}\n    <!-- pitch3d-cards:end -->\n    '
    anchor = '<a class="card" href="matches/2026-11-07-japan-nigeria-u17w-final/">'
    h = h.replace(anchor, block + anchor, 1)
    h = re.sub(r"\n[ ]*<!-- pitch3d-link:start -->.*?<!-- pitch3d-link:end -->\n?[ ]*", "\n  ", h, flags=re.S)
    link = ('<!-- pitch3d-link:start --><p class="sub p3-link">Matches rebuilt on a 3D pitch: '
            '<a href="pitch-3d/">see the 3D pitch analyses</a></p><!-- pitch3d-link:end -->\n  ')
    h = h.replace('  <div class="grid">\n', '  ' + link + '<div class="grid">\n', 1)
    home.write_text(h)
    print(f"{len(DATA['analyses'])} analyses: match pages, pitch-3d/ and the library cards written")


def export():
    """pitch-3d/analyses.json: the list in four languages, read by the home site's 3D index at build time."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("strings", ROOT / "i18n/strings.py")
    st = importlib.util.module_from_spec(spec); spec.loader.exec_module(st)
    tr = {r[0]: r for r in st.S}

    def four(en):
        if en not in tr:
            raise SystemExit(f"Add French, Kiswahili and Portuguese to i18n/strings.py for: {en}")
        return dict(zip(("en", "fr", "sw", "pt"), tr[en]))
    out = []
    for a in DATA["analyses"]:
        lead = "For coaches and analysts: " + a["summary"][0].lower() + a["summary"][1:]
        out.append({"url": BASE + f"matches/{a['folder']}/", "pitch": BASE + f"matches/{a['folder']}/3d/",
                    "poster": BASE + f"matches/{a['folder']}/poster.webp", "date": a["date"], "tagging": a["tagging"],
                    "passages": a["passages"], "events": a["events"], "fixture": four(a["fixture"]),
                    "competition": four(a["competition"]), "meta": four(f"{a['date_text']} · {a['place']}"),
                    "lead": four(lead), "tag": four(TAG[a["tagging"]]),
                    "alt": four(f"The 3D pitch for {a['fixture']}: ball paths, threat values and the "
                                f"{'goal' if a['page'] == 'film' else 'passage'} list")})
    (ROOT / "pitch-3d/analyses.json").write_text(json.dumps({"analyses": out}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
    export()
