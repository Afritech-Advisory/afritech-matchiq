"""Afritech Sports site bar: one shared header (Home button + menu) for pages outside the home site.
Self-contained (no fonts, images or scripts loaded), so offline match dashboards stay offline-safe."""
H = "https://afritechsports.github.io/"
# Same order as the home site menu bar (gate 6D, 4 Dec 2026): Home · What we do ▾ · Our desks ▾ · News · About us · Talk to us
LINKS = [("tech", "Sports Technology", H + "technology/"),
         ("adv", "Advisory Services", H + "advisory/"), ("inn", "Innovation", H + "innovation/")]
MORE = [("news", "News", H + "news/"), ("about", "About us", H + "about/")]
TD = "https://afritech-advisory.github.io/Afritech-Advisory-afritech-tournament-desk/"
# Every desk, the same list and order on every Afritech site and in every language (Andrew, 16 Dec 2026: "All desks get
# equal treatment across board and should be easy to find"). Same order as the home site's "Our desks" menu.
DESKS = [("icc", "Intercontinental Cup Desk", TD + "intercontinental-cup-2026/"),
         ("desk", "U-17 Tournament Desk", TD),
         ("jun", "1. HNL Juniori Desk", TD + "hnl-juniori/"),
         ("cv", "CV Desk", "https://afritech-advisory.github.io/afritech-sports-cv-desk/"),
         ("miq", "MatchIQ library", "https://afritech-advisory.github.io/afritech-matchiq/")]
CSS = """<style id="afs-bar-css">
/* Afritech brand rule (settled 3 Dec 2026): logo navy #041448 + blue #006CD2 only, Montserrat only; never plain white or black backgrounds; dark grounds = navy #041448; blue text on navy #7DB8F2, on light tints #0059AD; all text AA. */
.afs-bar{background:#041448;color:#fff;font:600 15px/1.2 Montserrat,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;position:relative;z-index:60}
.afs-bar *{box-sizing:border-box}
.afs-in{max-width:1240px;margin:0 auto;padding:0 14px;display:flex;align-items:center;gap:6px;min-height:52px}
.afs-bar a.afs-brand{flex-direction:column;align-items:flex-start;justify-content:center}
.afs-brand{color:#fff;text-decoration:none;font-weight:800;font-size:17px;letter-spacing:.3px;margin-right:10px;white-space:nowrap}
.afs-brand small{display:block;font-size:10px;font-weight:700;letter-spacing:1.4px;opacity:.7;text-transform:uppercase}
.afs-bar a,.afs-bar summary{color:#EEF1F7;text-decoration:none;padding:10px 9px;border-radius:8px;cursor:pointer;white-space:nowrap;display:inline-flex;align-items:center;min-height:44px}
.afs-bar a:hover,.afs-bar summary:hover{background:rgba(255,255,255,.1);color:#fff}
.afs-bar a.on{box-shadow:inset 0 -3px 0 #7DB8F2;color:#fff;border-radius:0}
.afs-bar summary{list-style:none}.afs-bar summary::-webkit-details-marker{display:none}
.afs-links{display:none;align-items:center;gap:2px;flex:1}
.afs-links summary:after{content:" \\25BE";white-space:pre}
.afs-bar a.afs-talk{background:#006CD2;color:#fff;font-weight:700;padding:10px 14px;margin-left:auto}
.afs-bar a.afs-talk:hover{background:#0059AD}
.afs-dd{position:relative}
.afs-list{position:absolute;top:100%;left:0;min-width:240px;background:#041448;border-radius:0 0 12px 12px;padding:6px;box-shadow:0 14px 30px rgba(10,22,56,.45);display:flex;flex-direction:column}
.afs-list a{border-radius:8px}
.afs-list .afs-talk{margin:8px 4px 4px;justify-content:center}
.afs-lab{color:#7DB8F2;font-size:11px;font-weight:800;letter-spacing:1.3px;text-transform:uppercase;padding:12px 10px 4px;border-top:1px solid rgba(255,255,255,.12);margin-top:6px}
.afs-mob{display:flex;align-items:center;margin-left:auto;gap:4px}
.afs-bar a.afs-home{font-weight:700;color:#fff}
.afs-mob a.afs-home{border:1px solid rgba(255,255,255,.28)}
.afs-mob .afs-list{left:auto;right:0}
@media (min-width:960px){.afs-links{display:flex}.afs-mob{display:none}}
@media (max-width:959px){.afs-brand small{display:none}.afs-brand{margin-right:0;font-size:16px}.afs-in{padding:0 8px}}
@media print{.afs-bar{display:none}}
/* brand fixes v7 (4 Dec 2026): accent highlight words on navy use the AA-safe soft blue #7DB8F2; buttons in one list share one width on phones; loss badges use an AA red */
.hero h1 em,.hero h2 em{color:#7DB8F2}
@media (max-width:640px){.btns{flex-direction:column;align-items:stretch}.btns>a,.btns>button{width:100%;justify-content:center;text-align:center}}
.res.L{color:#B91C1C}
/* menu bar on laptops v8 (Andrew, 16 Dec 2026: "the desktop has no menu bar at all"): the full bar shows from 900px, compact up to 1239px, so a laptop with display scaling or a half-width window still gets the menu bar in every language */
@media (min-width:900px){.afs-links{display:flex}.afs-mob{display:none}}
@media (min-width:900px) and (max-width:1239px){.afs-bar{font-size:13.5px}.afs-bar a,.afs-bar summary{padding:10px 6px}.afs-brand small{display:none}.afs-bar .afs-brand{font-size:16px;margin-right:6px}.afs-in{padding:0 8px;gap:2px}.afs-bar a.afs-talk{white-space:nowrap;max-width:none;padding:8px 10px}}
/* type scale v6 (29 Nov 2026), same as the home site: body text 17px with 1.65 line height on every width, secondary notes 16px, short labels 13px. Body text is never under 16px on a phone. */
html body :is(p,li,dd,blockquote){font-size:17px!important;line-height:1.65!important}
html body td{font-size:16px!important;line-height:1.5!important}
html body :is(p,li,dd,td) :is(a,span,em,strong,b,i):not(.badge):not(.src-ref):not(.chip):not(.pill):not(.tag){font-size:inherit!important}
html body :is(.fine,.note,.cap,.how,.howto,.when,.watch,.scout,.u,.d){font-size:16px!important;line-height:1.55!important}
html body :is(.kpi,.fact,.kn,.stat,.tile) :is(span,small,p){font-size:16px!important;line-height:1.4!important}
@media (max-width:640px){html body .kn{grid-template-columns:1fr!important}html body .kn div{display:flex;align-items:baseline;gap:12px}html body .kn b{flex:0 0 auto}}
html body :is(.eyebrow,.badge,.src-ref,.swipe,.comp,.kicker,.lbl,.label,.tag,.chip,.pill,.L){font-size:13px!important;line-height:1.35!important}
/* menu bar on laptops v8 (Andrew, 16 Dec 2026: "the desktop has no menu bar at all"): the full bar shows from 900px, compact up to 1239px, so a laptop with display scaling or a half-width window still gets the menu bar in every language */
@media (min-width:900px){.afs-links{display:flex}.afs-mob{display:none}}
@media (min-width:900px) and (max-width:1239px){.afs-bar{font-size:13.5px}.afs-bar a,.afs-bar summary{padding:10px 6px}.afs-brand small{display:none}.afs-bar .afs-brand{font-size:16px;margin-right:6px}.afs-in{padding:0 8px;gap:2px}.afs-bar a.afs-talk{white-space:nowrap;max-width:none;padding:8px 10px}}
</style>"""

def bar(active="", src="site"):
    talk = H + "?src=" + src + "#talk"
    prim = "".join(f'<a href="{u}"{" class=on aria-current=page" if k == active else ""}>{t}</a>' for k, t, u in LINKS)
    more = "".join(f'<a href="{u}">{t}</a>' for k, t, u in MORE)
    desks = "".join(f'<a href="{u}"{" class=on aria-current=page" if k == active else ""}>{t}</a>' for k, t, u in DESKS)
    js = ("<script>(function(){var q=function(){return document.querySelectorAll('.afs-bar details')};"
          "document.addEventListener('click',function(e){q().forEach(function(d){if(d.open&&!d.contains(e.target))d.open=false})});"
          "document.addEventListener('keydown',function(e){if(e.key==='Escape')q().forEach(function(d){d.open=false})})})();</script>")
    return (f'<!-- afs-bar:start -->{CSS}<nav class="afs-bar" aria-label="Afritech Sports"><div class="afs-in">'
            f'<a class="afs-brand" href="{H}">Afritech Sports<small>Technology and Innovation Group</small></a>'
            f'<div class="afs-links"><a class="afs-home" href="{H}">Home</a>'
            f'<details class="afs-dd"><summary>What we do</summary><div class="afs-list">{prim}</div></details>'
            f'<details class="afs-dd"><summary>Our desks</summary><div class="afs-list">{desks}</div></details>{more}'
            f'<a class="afs-talk" href="{talk}">Talk to us</a></div>'
            f'<div class="afs-mob"><a class="afs-home" href="{H}">&#8962; Home</a><details class="afs-dd"><summary>&#9776; Menu</summary><div class="afs-list">'
            f'<a href="{H}">Home</a><span class="afs-lab">What we do</span>{prim}<span class="afs-lab">Our desks</span>{desks}<span class="afs-lab">Afritech Sports</span>{more}'
            f'<a class="afs-talk" href="{talk}">Talk to us on WhatsApp</a></div></details></div>'
            f'</div></nav>{js}<!-- afs-bar:end -->')

def inject(html, active, src):
    import re
    html = re.sub(r"<!-- afs-bar:start -->.*?<!-- afs-bar:end -->", "", html, flags=re.S)
    i = html.index("<body"); j = html.index(">", i) + 1
    return html[:j] + bar(active, src) + html[j:]
