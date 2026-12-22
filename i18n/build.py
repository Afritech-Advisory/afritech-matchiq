"""Build the French, Kiswahili, Brazilian Portuguese and Croatian copies of MatchIQ under /fr/, /sw/, /pt/ and /hr/.

Run after any change to the English pages: python3 i18n/build.py
Every visible text, label and dashboard script text is looked up by its exact English wording in
i18n/strings.py (Croatian: i18n/strings_hr.py). A missing translation stops the build and is listed in i18n/missing.txt, so no
English is left on a translated page. Names, scores and the source titles stay as written."""
import json, re, sys, pathlib
from bs4 import BeautifulSoup, NavigableString
from bs4.element import PreformattedString

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "i18n"))
from strings import S, JS
from strings_hr import HR, HR_JS
sys.path.insert(0, str(ROOT / "assets"))
import brand7
import sitebar

BASE = "https://afritech-advisory.github.io/afritech-matchiq/"
HOME = "https://afritechsports.github.io/"
PAGES = ["index.html", "3d/index.html"] + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "matches").glob("*/index.html"))
TD = "https://afritech-advisory.github.io/Afritech-Advisory-afritech-tournament-desk/"
CV = "https://afritech-advisory.github.io/afritech-sports-cv-desk/"
# Desk links on a translated page go to that desk's copy in the same language (the CV Desk has one address per language since 21 Dec 2026)
DESK_LANG = {TD + "intercontinental-cup-2026/": TD + "{lang}/intercontinental-cup-2026/", TD: TD + "{lang}/",
             TD + "hnl-juniori/": TD + "hnl-juniori/{lang}/", BASE: BASE + "{lang}/", CV: CV + "{lang}.html"}
HR_DESKS = {TD + "hnl-juniori/", BASE, CV}  # desks that have a Croatian copy; the others open in English
LANGS = [("en", "English", "en"), ("fr", "Français", "fr"), ("sw", "Kiswahili", "sw"), ("pt", "Português", "pt-BR"), ("hr", "Hrvatski", "hr")]
LABEL = {"en": "Language", "fr": "Langue", "sw": "Lugha", "pt": "Idioma", "hr": "Jezik"}
ATTRS = ("alt", "title", "aria-label", "placeholder", "data-one", "data-many", "data-play")
LETTER = re.compile(r"[A-Za-z]{2}")
KEEP = {"Afritech Sports", "MatchIQ", "AFRITECH MATCHIQ™", "Stephen", "Umejiaku", "Anri Ito", "Fuki Ito", "39' Bashiru", "47' Umejiaku", "80' Fuki Ito",
        "39' Bashiru, 0–1", "47' Umejiaku, 0–2", "80' Fuki Ito, 1–2", "39' Bashiru · 47' Umejiaku · 80' Fuki Ito",
        "Afritech Sports Technology and Innovation Group Limited"}
SOURCE = re.compile(r"^[A-Z][\w .]+ \| .+?( ›)?$")  # titles in the sources list stay as written
CSS = ('<style id="afs-lang-css">.afs-lang{background:#041448;font:600 13px/1 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;'
       'text-align:center;padding:6px 8px}.afs-lang a{color:#C9D6E6;text-decoration:none;padding:6px 8px;border-radius:6px;display:inline-block}'
       '.afs-lang a.on{background:#7DB8F2;color:#041448}</style>')


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def names(html):
    """Player and coach names from the dashboard data: kept as written."""
    out = set()
    for m in re.finditer(r'"(?:a|b)": "([^"]+)"', html):
        out.add(m[1])
    return out


def switcher(rel, lang):
    links = "".join(f'<a href="{BASE + ("" if c == "en" else c + "/") + rel}" hreflang="{c}"{" class=on" if c == lang else ""}>{n}</a>' for c, n, _ in LANGS)
    return f'<!-- afs-lang:start -->{CSS}<nav class="afs-lang" aria-label="{LABEL[lang]}">{links}</nav><!-- afs-lang:end -->'


def add_switch(html, rel, lang):
    html = re.sub(r"<!-- afs-lang:start -->.*?<!-- afs-lang:end -->", "", html, flags=re.S)
    # drop every earlier language link, whatever its attribute order (the HTML parser rewrites them as
    # <link href=… hreflang=… rel="alternate"/>), so a rebuild never doubles them
    html = re.sub(r'<link\b(?=[^>]*\brel="alternate")(?=[^>]*\bhreflang=)[^>]*>', "", html)
    alt = "".join(f'<link rel="alternate" hreflang="{h}" href="{BASE + ("" if c == "en" else c + "/") + rel}">' for c, _, h in LANGS)
    html = html.replace("</head>", alt + "</head>", 1)
    i = html.find("<!-- afs-bar:end -->")
    i = i + len("<!-- afs-bar:end -->") if i >= 0 else html.index(">", html.index("<body")) + 1
    return html[:i] + switcher(rel, lang) + html[i:]


def translate(html, rel, lang, d, keep, missing):
    def tr(t):
        k = norm(t)
        if k in d:
            return d[k]
        if not LETTER.search(k) or k in keep or k in KEEP or SOURCE.match(k) or "@" in k:
            return t
        missing.add(k)
        return t
    soup = BeautifulSoup(html, "html.parser")
    for s in soup.find_all(string=True):
        if isinstance(s, PreformattedString) or s.parent.name in ("script", "style"):
            continue
        t = norm(s)
        if t and LETTER.search(t):
            lead, trail = s[: len(s) - len(s.lstrip())], s[len(s.rstrip()):]
            s.replace_with(NavigableString(lead + tr(t) + trail))
    for el in soup.find_all(True):
        for a in ATTRS:
            if el.has_attr(a):
                el[a] = tr(el[a])
        if el.name == "meta" and (el.get("name") == "description" or el.get("property", "").startswith("og:t") or el.get("property") == "og:description"):
            el["content"] = tr(el["content"])
        if el.name == "a" and el.get("href", "").startswith(HOME) and "lang=" not in el["href"]:
            path = el["href"][len(HOME):]
            if path in ("", "technology/", "advisory/", "innovation/", "news/", "about/"):
                el["href"] = HOME + path + lang + ".html"  # the home site's own address for each language
            elif path.startswith(("?", "#")):
                el["href"] = HOME + lang + ".html" + path  # "Talk to us": the home page in this language (was ?src=..#talk&lang=, lost after the #)
            else:
                el["href"] += ("&" if "?" in el["href"] else "?") + "lang=" + lang
        if el.name == "a" and el.get("href") in DESK_LANG and (lang != "hr" or el["href"] in HR_DESKS):  # every desk in the same language (Andrew, 16 Dec 2026)
            el["href"] = DESK_LANG[el["href"]].format(lang=lang)
    for sc in soup.find_all("script"):
        txt = sc.string or ""
        # dashboard data: translate the text values of GOALS and ROLES, keep ids, links and names
        for var in ("GOALS", "ROLES"):
            m = re.search(r"const " + var + r"=(\{.*?\});", txt, re.S)
            if not m:
                continue
            data = json.loads(m[1])
            def walk(o, key=None):
                if isinstance(o, dict):
                    return {k: walk(v, k) for k, v in o.items()}
                if isinstance(o, list):
                    return [walk(v, key) for v in o]
                if isinstance(o, str) and key in ("title", "body", "why", "note", "labels", "a", "b"):
                    return tr(o)
                return o
            txt = txt.replace(m[1], json.dumps(walk(data), ensure_ascii=False), 1)
        # "Find the moment" cards: translate the visible text, keep the values the chips filter on
        m = re.search(r"window\.FTM_MOMENTS=(\[.*?\]);window\.FTM_CHIPS", txt, re.S)
        if m:
            rows = json.loads(m[1])
            for r in rows:
                for k in ("title", "read", "meta", "source_label"):
                    if r.get(k):
                        r[k] = tr(r[k])
                r["facts"] = [tr(f) for f in r.get("facts") or []]
            txt = txt.replace(m[1], json.dumps(rows, ensure_ascii=False).replace("</", "<\\/"), 1)
        for en, t in JS.get(lang, {}).items():
            txt = txt.replace("'" + en + "'", "'" + t.replace("'", "\\'") + "'").replace(en if en.startswith("<th>") or en == " of " else "\0", t)
        if txt != (sc.string or ""):
            sc.string = txt
    if lang == "hr":
        # the films with a Croatian cut start in Croatian on the Croatian page
        for g in soup.select(".fmt"):
            btn = next((b for b in g.find_all("button") if b.get("data-f", "").endswith("-hr.mp4")), None)
            if btn:
                for b in g.find_all("button"):
                    b["aria-pressed"] = "true" if b is btn else "false"
                g.find_previous_sibling(attrs={"data-film": True}).find("source")["src"] = btn["data-f"]
    out = str(soup)
    out = re.sub(r'<html lang="[^"]*"', f'<html lang="{dict((c, h) for c, _, h in LANGS)[lang]}"', out, count=1)
    # copies sit one folder deeper: relative links to assets go up one level
    out = re.sub(r'(src|href)="assets/', r'\1="../assets/', out)
    return out


# Library front page: title and description per language, as Google shows them (the match pages have their own)
FRONT = {
    "en": ("MatchIQ | Football match analysis library | Afritech Sports", "Football match analysis from Afritech Sports: interactive match reports, 3D pitch reads and films that work on a phone, even without a signal."),
    "fr": ("MatchIQ | Analyse de matchs de football | Afritech Sports", "L’analyse de matchs de football par Afritech Sports : rapports interactifs, lectures 3D du terrain et films, sur téléphone, même sans réseau."),
    "sw": ("MatchIQ | Uchambuzi wa mechi za soka | Afritech Sports", "Uchambuzi wa mechi za soka kutoka Afritech Sports: ripoti shirikishi, uchambuzi wa uwanja wa 3D na filamu zinazofanya kazi kwenye simu, hata bila mtandao."),
    "pt": ("MatchIQ | Análise de jogos de futebol | Afritech Sports", "Análise de jogos de futebol da Afritech Sports: relatórios interativos, leituras do campo em 3D e filmes que funcionam no celular, mesmo sem sinal."),
    "hr": ("MatchIQ | Analiza nogometnih utakmica | Afritech Sports", "Analiza nogometnih utakmica iz Afritech Sportsa: interaktivni izvještaji, 3D analize na terenu i filmovi koji rade na mobitelu, i bez signala."),
}
OG = {"en": "en_GB", "fr": "fr_FR", "sw": "sw_KE", "pt": "pt_BR", "hr": "hr_HR"}


def address(rel, code):
    return BASE + ("" if code == "en" else code + "/") + ("" if rel == "index.html" else rel[: -len("index.html")])


def search_tags(html, rel, code):
    """Each language's page is its own page for Google (Andrew, 21 Dec 2026). The copies used to keep the English page's
    canonical address, which told Google to ignore them."""
    i = html.index("</head>")
    head, rest = html[:i], html[i:]
    head = re.sub(r"<!-- afs-seo:start -->.*?<!-- afs-seo:end -->", "", head, flags=re.S)
    head = re.sub(r'<link\b(?=[^>]*\brel="canonical")[^>]*>\n?', "", head)
    head = re.sub(r'<link\b(?=[^>]*\bhreflang="x-default")[^>]*>', "", head)
    head = re.sub(r'<meta\b(?=[^>]*\bproperty="og:(?:url|locale)")[^>]*>\n?', "", head)
    if rel == "index.html":
        t, d = FRONT[code]
        head = re.sub(r"<title>.*?</title>", lambda _: f"<title>{t}</title>", head, count=1, flags=re.S)
        head = re.sub(r'<meta\b(?=[^>]*\bname="description")[^>]*>', lambda _: f'<meta name="description" content="{d}">', head, count=1)
    u = address(rel, code)
    head += (f'<!-- afs-seo:start --><link rel="canonical" href="{u}"><link rel="alternate" hreflang="x-default" href="{address(rel, "en")}">'
             f'<meta property="og:url" content="{u}"><meta property="og:locale" content="{OG[code]}"><!-- afs-seo:end -->')
    return head + rest


def sitemap():
    rows = []
    for rel in PAGES:
        alt = "".join(f'<xhtml:link rel="alternate" hreflang="{h}" href="{address(rel, c)}"/>' for c, _, h in LANGS) + \
            f'<xhtml:link rel="alternate" hreflang="x-default" href="{address(rel, "en")}"/>'
        rows += [f"<url><loc>{address(rel, c)}</loc>{alt}</url>" for c, _, _ in LANGS]
    (ROOT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                                      'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(rows) + "\n</urlset>\n")


def main():
    missing, made = set(), 0
    # the shared site bar first (same menu as the home site and the CV Desk), so every language gets it
    for rel in PAGES:
        p = ROOT / rel
        p.write_text(sitebar.inject(p.read_text(), "miq", "matchiq"))
    for i, (code, _, _) in enumerate(LANGS[1:], start=1):
        # Croatian (21 Dec 2026) has its own table; a line missing from it is reported like any other
        d = dict(HR) if code == "hr" else {e[0]: e[i] for e in S}
        JS[code] = dict(HR_JS) if code == "hr" else {e[0]: e[i] for e in JS_LIST}
        for rel in PAGES:
            src = re.sub(r"<!-- afs-(?:lang|seo):start -->.*?<!-- afs-(?:lang|seo):end -->", "", (ROOT / rel).read_text(), flags=re.S)
            if rel == "index.html":  # its title and description come from FRONT
                src = re.sub(r"<title>.*?</title>", "<title>MatchIQ</title>", src, count=1, flags=re.S)
                src = re.sub(r'<meta\b(?=[^>]*\bname="description")[^>]*>', '<meta name="description" content="">', src, count=1)
            rel_url = "" if rel == "index.html" else rel[: -len("index.html")]
            keep = names(src)
            out = translate(src, rel_url, code, d, keep, missing)
            dest = ROOT / code / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(add_switch(out, rel_url, code))
            made += 1
    for rel in PAGES:  # the English pages get the language bar too
        p = ROOT / rel
        p.write_text(add_switch(p.read_text(), "" if rel == "index.html" else rel[: -len("index.html")], "en"))
    # brand v7 last, on every page and language (Andrew, 15 Dec 2026, 1D), so the palette cannot drift
    for rel in PAGES:
        for code, _, _ in LANGS:
            p = ROOT / ("" if code == "en" else code) / rel
            p.write_text(search_tags(brand7.apply(p.read_text(), rel), rel, code))
    sitemap()
    (ROOT / "i18n/missing.txt").write_text("\n".join(sorted(missing)))
    if missing:
        sys.exit(f"Missing translations: {len(missing)} (see i18n/missing.txt)")
    print(f"built {made} translated pages, no missing text")


JS_LIST = JS
JS = {}
if __name__ == "__main__":
    main()
