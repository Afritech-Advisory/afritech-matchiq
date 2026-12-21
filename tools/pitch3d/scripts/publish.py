"""Publish the 3D pitch analyses to the MatchIQ library.

    cd tools/pitch3d && npm install && python3 scripts/publish.py && cd ../.. && python3 i18n/build.py

For every entry in library.json:
  1. builds the public 3D page (no clip; key frames from keyframes/<slug>/) in English, French, Kiswahili,
     Brazilian Portuguese and Croatian, and writes it as matches/<folder>/3d.html and <lang>/matches/<folder>/3d.html;
  2. page "new": writes matches/<folder>/index.html (the library page around the 3D view);
     page "existing": puts the 3D section into the existing page, between the pitch3d markers;
  3. rebuilds 3d/index.html (the "3D pitch analyses" index) and the 3D cards on the library home page.
Then i18n/build.py translates the library pages (wording in i18n/strings.py) and stops on any missing line.
Client editions (with the clip) are built with EDITION=client and go to the private client repository only.
"""
import html, json, os, pathlib, re, shutil, subprocess, sys

TOOL = pathlib.Path(__file__).resolve().parent.parent
SITE = TOOL.parent.parent
LANGS = ["en", "fr", "sw", "pt", "hr"]
LIB = json.loads((TOOL / "library.json").read_text())["matches"]
LIB.sort(key=lambda m: m["date"], reverse=True)
CONTACT = ('Want your own match on a 3D pitch? Send us the recording at '
           '<a href="mailto:andrewrukidi@gmail.com">andrewrukidi@gmail.com</a> or on WhatsApp '
           '<a href="https://wa.me/254723859787">+254 723 859 787</a>.')
TAGGING = {"by-eye": "Tagged by eye from broadcast footage", "automated": "Tagged by the automated pipeline"}
e = html.escape


def build_3d():
    for m in LIB:
        for lang in LANGS:
            env = {**os.environ, "MATCH": m["slug"], "LANG_CODE": lang, "EDITION": "public"}
            subprocess.run(["npx", "vite", "build", "--mode", "single", "--logLevel", "error"], cwd=TOOL, env=env, check=True)
            src = TOOL / f"dist-single/{m['slug']}/public/{lang}/index.html"
            dest = SITE / ("" if lang == "en" else lang) / "matches" / m["folder"] / "3d.html"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            print(dest.relative_to(SITE), f"{src.stat().st_size / 1024:.0f} KB")


CSS = """
  .p3d { margin:0 0 40px; }
  .p3d h2 { font-size:15px; letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin:0 0 12px; }
  .p3d .sub { font-size:17px; line-height:1.65; color:var(--muted); margin:0 0 14px; max-width:720px; }
  .p3d .frame { background:#041448; border-radius:12px; overflow:hidden; height:min(86vh,820px); min-height:560px; }
  .p3d iframe { width:100%; height:100%; border:0; display:block; }
  .p3d .badge { display:inline-block; background:#E6F0FA; color:#041448; border:1px solid #006CD2; border-radius:999px; padding:4px 12px; font-size:13px; font-weight:700; margin:0 0 12px; }
  .p3d .full { display:inline-block; margin-top:12px; color:#0059AD; font-weight:700; }
  .p3d ul.facts { margin:16px 0 0; padding:0; list-style:none; }
  .p3d ul.facts li { padding:10px 0; border-bottom:1px solid #D5DDEA; }
  .srcs { margin:28px 0 0; }
  .srcs h2 { font-size:15px; letter-spacing:.1em; text-transform:uppercase; color:var(--muted); margin:0 0 8px; }
  .srcs ul { margin:0; padding-left:18px; }
  .srcs a { color:#0059AD; }
  @media (max-width:640px){ .p3d .frame { height:88vh; min-height:520px; border-radius:8px; } }
"""


def section(m, h_tag="h2"):
    """The 3D view and how to read it: the same block on new and existing pages."""
    timing = ("<li>The footage carries no match clock, so times on the pitch are minutes and seconds into the clip.</li>"
              if m.get("clipTime") else "")
    return f"""<section class="p3d" id="3d">
  <{h_tag}>3D pitch analysis</{h_tag}>
  <p class="badge">{TAGGING[m['tagging']]}</p>
  <p class="sub">{e(m['summary'])} Pick a passage, press Play, and click any player or ball path to see distance, threat and pressure. Coaching notes are read aloud.</p>
  <div class="frame"><iframe src="3d.html" title="3D pitch analysis: {e(m['title'])}" loading="lazy" allow="fullscreen"></iframe></div>
  <a class="full" href="3d.html">Open the 3D pitch full screen</a>
  <ul class="facts">
    <li>{m['events']} events across {m['passages']} passages, placed by eye from the broadcast to within about 5 m.</li>
    {timing}
    <li>Each goal also shows three key frames from the official broadcast, in the Key frames tab.</li>
  </ul>
</section>"""


def sources(m):
    # written sources keep their links; video sources (the broadcaster) are credited as text, without a link
    items = "".join(f'<li><a href="{u}">{e(t)}</a></li>' if u else f"<li>{e(t)}</li>" for t, u in m["sources"])
    return f'<section class="srcs"><h2>Sources</h2><ul>{items}</ul></section>'


def head(title, desc, rel):
    base = "https://afritech-advisory.github.io/afritech-matchiq/"
    tpl = (SITE / "matches/2026-11-17-kenya-south-africa-afcon-q/index.html").read_text()
    style = re.search(r"<style>.*?</style>", tpl, re.S)[0].replace("</style>", CSS + "</style>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{base}{rel}">
{style}
</head>
<body>
"""


def bar(depth):
    """The shared site bar, taken from the library home page so every page carries the same one."""
    home = (SITE / "index.html").read_text()
    b = re.search(r"<!-- afs-bar:start -->.*?<!-- afs-bar:end -->", home, re.S)[0]
    return b


def new_page(m):
    rel = f"matches/{m['folder']}/"
    title = f"{m['title']} · MatchIQ 3D pitch analysis · Afritech Sports"
    desc = f"{m['title']}, {m['competition']}: every passage rebuilt on a 3D pitch, in a MatchIQ analysis by Afritech Sports."
    page = head(title, desc, rel) + bar(2) + f"""
<header>
  <div class="hin">
    <img src="https://afritech-advisory.github.io/afritech-matchiq/assets/afritech-logo.jpg" alt="Afritech Sports Technology and Innovation Group Limited">
    <div>
      <div class="tag">{e(m['competition'])}</div>
      <h1>{e(m['title'])}</h1>
      <p class="lead">{e(m['when'])}. For coaches and analysts: see how each goal was built, on a 3D pitch you can turn, pause and click.</p>
    </div>
  </div>
</header>
<main>
{section(m)}
{sources(m)}
  <a class="back" href="../../3d/">All 3D pitch analyses</a> · <a class="back" href="../../">Back to the MatchIQ library</a>
  <div class="cta"><p>{CONTACT}</p></div>
</main>
<footer>Produced by Afritech Sports Technology and Innovation Group Limited · Nairobi, Kenya</footer>
</body>
</html>
"""
    out = SITE / rel / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(out.relative_to(SITE))


def existing_page(m):
    p = SITE / "matches" / m["folder"] / "index.html"
    s = p.read_text()
    block = f"<!-- pitch3d:start -->\n{section(m)}\n{sources(m)}\n<!-- pitch3d:end -->"
    if "<!-- pitch3d:start -->" in s:
        s = re.sub(r"<!-- pitch3d:start -->.*?<!-- pitch3d:end -->", lambda _: block, s, flags=re.S)
    else:
        s = s.replace('  <div class="cta">', block + '\n  <div class="cta">', 1)
    if ".p3d {" not in s:
        s = s.replace("</style>", CSS + "</style>", 1)
    p.write_text(s)
    print(p.relative_to(SITE), "3D section")


def card(m, prefix):
    chips = "<span>3D pitch analysis</span><span>" + ("Tagged by eye" if m["tagging"] == "by-eye" else "Automated tagging") + "</span>"
    return f"""    <a class="card" href="{prefix}matches/{m['folder']}/{'' if m['page'] == 'new' else '#3d'}">
      <div class="comp">{e(m['competition'])}</div>
      <div class="score">{e(m['title'])}</div>
      <div class="meta">{e(m['when'])}</div>
      <div class="chips">{chips}</div>
    </a>"""


def index_page():
    rel = "3d/"
    cards = "\n".join(card(m, "../") for m in LIB)
    page = head("3D pitch analyses · MatchIQ · Afritech Sports",
                "Matches rebuilt on a 3D pitch by Afritech Sports MatchIQ: ball paths, threat and pressure for every passage.", rel) + bar(1) + f"""
<header>
  <div class="hin">
    <img src="https://afritech-advisory.github.io/afritech-matchiq/assets/afritech-logo.jpg" alt="Afritech Sports Technology and Innovation Group Limited">
    <div>
      <div class="tag">Afritech Sports · MatchIQ</div>
      <h1>3D pitch analyses</h1>
      <p class="lead">For coaches, analysts and federations: matches rebuilt on a 3D pitch, with every pass, carry and shot drawn where it happened. Pick a match, then send us yours.</p>
    </div>
  </div>
</header>
<main>
  <h2>Matches</h2>
  <div class="grid">
{cards}
  </div>
  <p class="sub" style="font-size:16px;color:var(--muted);margin-top:18px">Matches marked "Tagged by eye" were placed by an analyst from broadcast footage to within about 5 m. New matches are tagged by our automated pipeline.</p>
  <a class="back" href="../">Back to the MatchIQ library</a>
  <div class="cta"><p>{CONTACT}</p></div>
</main>
<footer>Produced by Afritech Sports Technology and Innovation Group Limited · Nairobi, Kenya</footer>
</body>
</html>
"""
    out = SITE / rel / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(out.relative_to(SITE))
    # library home: a link to the index and a card for every match whose page is new
    home = SITE / "index.html"
    s = home.read_text()
    block = ("<!-- pitch3d-cards:start -->\n" + "\n".join(card(m, "") for m in LIB if m["page"] == "new") +
             "\n<!-- pitch3d-cards:end -->")
    if "<!-- pitch3d-cards:start -->" in s:
        s = re.sub(r"<!-- pitch3d-cards:start -->.*?<!-- pitch3d-cards:end -->", lambda _: block, s, flags=re.S)
    else:
        anchor = '    <a class="card" href="matches/2026-11-07-japan-nigeria-u17w-final/">'
        s = s.replace(anchor, block + "\n" + anchor, 1)
    link = ('<!-- pitch3d-link:start --><p class="sub"><a class="back" href="3d/">See all 3D pitch analyses</a></p>'
            '<!-- pitch3d-link:end -->')
    if "<!-- pitch3d-link:start -->" not in s:
        s = s.replace('  <h2>Matches</h2>\n  <div class="grid">', '  <h2>Matches</h2>\n  ' + link + '\n  <div class="grid">', 1)
    home.write_text(s)


def feed():
    """3d/index.json: the same list for other Afritech sites (the home site's Advisory page reads it), in every site language."""
    sys.path.insert(0, str(SITE / "i18n"))
    from strings import S
    from strings_hr import HR
    tr = {row[0]: {**dict(zip(["en", "fr", "sw", "pt"], row)), "hr": HR[row[0]]} for row in S if row[0] in HR}
    def four(text):
        if text not in tr:
            raise SystemExit(f"Add a translation to i18n/strings.py and i18n/strings_hr.py for: {text}")
        return tr[text]
    base = "https://afritech-advisory.github.io/afritech-matchiq/"
    items = [{"date": m["date"], "title": four(m["title"]), "competition": four(m["competition"]), "when": four(m["when"]),
              "tagging": m["tagging"], "url": {l: base + ("" if l == "en" else l + "/") + f"matches/{m['folder']}/" + ("" if m["page"] == "new" else "#3d") for l in LANGS}}
             for m in LIB]
    (SITE / "3d/index.json").write_text(json.dumps({"index": {l: base + ("" if l == "en" else l + "/") + "3d/" for l in LANGS}, "matches": items}, ensure_ascii=False, indent=1) + "\n")
    print("3d/index.json", len(items), "matches")


if __name__ == "__main__":
    if "--pages-only" not in sys.argv:
        build_3d()
    for m in LIB:
        (new_page if m["page"] == "new" else existing_page)(m)
    index_page()
    feed()
