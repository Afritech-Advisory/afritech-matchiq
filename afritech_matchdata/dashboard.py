"""The "Find the moment" filter for the single-file match dashboard.

moments_table() loads key moments into DuckDB; queries/moments.sql is the filter. At build time the
query gives the result rows and the chip values; the page embeds them, and the page script applies
the same predicates as the SQL (one chip = one WHERE clause), so the page needs no network and no
database at view time. Clips play inside the page from base64 blocks turned into Blob URLs (the
existing offline rule). No free-text AI box in v1.

Chips: phase, player, team, opponents bypassed >= N, cutback available, checked before receiving.
A chip whose read exists for no moment is hidden, never shown with zeros.
"""
from __future__ import annotations

import base64
import html
import json
import re
import os

import duckdb

SQL = open(os.path.join(os.path.dirname(__file__), "queries", "moments.sql"), encoding="utf-8").read()
COLUMNS = ("id", "match_id", "period", "game_clock", "phase", "team", "player", "title", "read",
           "opponents_bypassed", "cutback", "checked_before_receiving", "source", "still", "clip")
BYPASS_STEPS = (1, 3, 5, 8)


def moments_table(moments: list[dict]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("""CREATE TABLE moments (id VARCHAR, match_id VARCHAR, period INTEGER, game_clock VARCHAR,
                   phase VARCHAR, team VARCHAR, player VARCHAR, title VARCHAR, read VARCHAR,
                   opponents_bypassed INTEGER, cutback VARCHAR, checked_before_receiving VARCHAR,
                   source VARCHAR, still VARCHAR, clip VARCHAR)""")
    con.executemany("INSERT INTO moments VALUES (" + ",".join("?" * len(COLUMNS)) + ")",
                    [[m.get(c) for c in COLUMNS] for m in moments])
    return con


def query(con, phase=None, player=None, team=None, min_bypassed=None, cutback=None, checked=None) -> list[dict]:
    params = {"phase": phase, "player": player, "team": team, "min_bypassed": min_bypassed,
              "cutback": cutback, "checked": checked}
    cur = con.execute(SQL, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def chip_values(con) -> dict:
    one = lambda q: [r[0] for r in con.execute(q).fetchall()]
    return {
        "phase": one("SELECT DISTINCT phase FROM moments WHERE phase IS NOT NULL ORDER BY 1"),
        "player": one("SELECT DISTINCT player FROM moments WHERE player IS NOT NULL ORDER BY 1"),
        "team": one("SELECT DISTINCT team FROM moments WHERE team IS NOT NULL ORDER BY 1"),
        "bypassed": [n for n in BYPASS_STEPS
                     if con.execute("SELECT count(*) FROM moments WHERE opponents_bypassed >= ?", [n]).fetchone()[0]],
        "cutback": bool(con.execute("SELECT count(*) FROM moments WHERE cutback IN ('available','taken')").fetchone()[0]),
        "checked": bool(con.execute("SELECT count(*) FROM moments WHERE checked_before_receiving = 'yes'").fetchone()[0]),
    }


def js_filter_reference(rows: list[dict], phase=None, player=None, team=None, min_bypassed=None, cutback=None,
                        checked=None) -> list[str]:
    """Python twin of the page script's filter (tested against the DuckDB query)."""
    out = []
    for r in rows:
        if phase is not None and r["phase"] != phase:
            continue
        if player is not None and r["player"] != player:
            continue
        if team is not None and r["team"] != team:
            continue
        if min_bypassed is not None and not (r["opponents_bypassed"] is not None and r["opponents_bypassed"] >= min_bypassed):
            continue
        if cutback and r["cutback"] not in ("available", "taken"):
            continue
        if checked and r["checked_before_receiving"] != "yes":
            continue
        out.append(r["id"])
    return out


def data_uri(path: str) -> str:
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[ext]
    return f"data:{mime};base64," + base64.b64encode(open(path, "rb").read()).decode()


CSS = """
.ftm{--n:#041448;--b:#006CD2;--bl:#0059AD;--t:#EEF1F7;--c:#E4EAF3;--bb:#E6F0FA;font-family:Montserrat,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:var(--n);background:var(--t);border-radius:16px;padding:20px;margin:24px 0}
.ftm h2{margin:0 0 4px;font-size:24px;font-weight:800}
.ftm .ftm-lede{margin:0 0 14px;font-size:17px;line-height:1.65}
.ftm .ftm-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}
.ftm .ftm-lab{font-size:13px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--bl);min-width:140px}
.ftm button.chip{font:700 15px/1 Montserrat,Arial,sans-serif;border:2px solid var(--b);background:#fff;color:var(--bl);border-radius:999px;padding:9px 14px;cursor:pointer;min-height:40px}
.ftm button.chip[aria-pressed=true]{background:var(--b);color:#fff}
.ftm .ftm-count{font-size:16px;font-weight:700;margin:12px 0}
.ftm .ftm-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.ftm .ftm-card{background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 1px 3px rgba(4,20,72,.12);opacity:0;transform:translateY(14px);transition:opacity .5s ease,transform .5s ease}
.ftm .ftm-card.in{opacity:1;transform:none}
.ftm .ftm-card img{width:100%;display:block;aspect-ratio:16/9;object-fit:cover;background:var(--c)}
.ftm .ftm-body{padding:12px 14px 14px}
.ftm .ftm-meta{font-size:13px;font-weight:800;color:var(--bl);letter-spacing:.04em;text-transform:uppercase}
.ftm .ftm-title{font-size:17px;font-weight:800;margin:4px 0}
.ftm .ftm-read{font-size:16px;line-height:1.5;margin:0 0 8px}
.ftm .ftm-facts{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.ftm .ftm-fact{background:var(--bb);color:var(--bl);font-size:13px;font-weight:800;border-radius:8px;padding:5px 8px}
.ftm .ftm-src{font-size:13px;color:#4A5A7A;margin-top:6px}
.ftm .ftm-play{font:800 15px/1 Montserrat,Arial,sans-serif;background:var(--b);color:#fff;border:0;border-radius:10px;padding:10px 14px;cursor:pointer;margin-top:6px}
.ftm video{width:100%;border-radius:10px;margin-top:8px;background:#000}
@media (max-width:600px){.ftm{padding:14px}.ftm .ftm-lab{min-width:100%}.ftm .ftm-list{grid-template-columns:1fr}}
@media (prefers-reduced-motion:reduce){.ftm .ftm-card{transition:none;opacity:1;transform:none}}
"""

JS = r"""
(function(){
var M=window.FTM_MOMENTS||[],C=window.FTM_CHIPS||{},root=document.getElementById('ftm');
if(!root)return;
var st={phase:null,player:null,team:null,min_bypassed:null,cutback:false,checked:false};
var list=root.querySelector('.ftm-list'),count=root.querySelector('.ftm-count');
function keep(r){
 if(st.phase!==null&&r.phase!==st.phase)return false;
 if(st.player!==null&&r.player!==st.player)return false;
 if(st.team!==null&&r.team!==st.team)return false;
 if(st.min_bypassed!==null&&!(r.opponents_bypassed!==null&&r.opponents_bypassed>=st.min_bypassed))return false;
 if(st.cutback&&r.cutback!=='available'&&r.cutback!=='taken')return false;
 if(st.checked&&r.checked_before_receiving!=='yes')return false;
 return true;}
var io=('IntersectionObserver' in window)?new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target);}});},{threshold:.15}):null;
function pageClip(id){return window.FTM_CLIP_SOURCE?window.FTM_CLIP_SOURCE(id):null;}
function hasClip(id){return !!(id&&(document.getElementById('ftm-clip-'+id)||pageClip(id)));}
function clipURL(id){var el=document.getElementById('ftm-clip-'+id);if(!el)return pageClip(id);if(el._u)return el._u;
 var b=atob(el.textContent.trim()),a=new Uint8Array(b.length);for(var i=0;i<b.length;i++)a[i]=b.charCodeAt(i);
 el._u=URL.createObjectURL(new Blob([a],{type:'video/mp4'}));return el._u;}
function draw(){
 var rows=M.filter(keep);
 count.textContent=rows.length+' '+(rows.length===1?root.dataset.one:root.dataset.many);
 list.innerHTML='';
 rows.forEach(function(r){
  var c=document.createElement('article');c.className='ftm-card';
  var facts=(r.facts||[]).map(function(f){return '<span class="ftm-fact">'+f+'</span>';}).join('');
  c.innerHTML='<img alt="" loading="lazy" src="'+r.still+'"><div class="ftm-body"><div class="ftm-meta">'+r.meta+'</div>'+
   '<div class="ftm-title">'+r.title+'</div><p class="ftm-read">'+r.read+'</p><div class="ftm-facts">'+facts+'</div>'+
   (hasClip(r.clip)?'<button class="ftm-play" type="button">'+root.dataset.play+'</button>':'')+
   '<div class="ftm-src">'+r.source_label+'</div></div>';
  var b=c.querySelector('.ftm-play');
  if(b)b.addEventListener('click',function(){var v=c.querySelector('video');if(!v){v=document.createElement('video');v.controls=true;v.playsInline=true;v.setAttribute('playsinline','');
   v.src=clipURL(r.clip);if(r.clip_start)v.addEventListener('loadedmetadata',function(){v.currentTime=r.clip_start;},{once:true});
   if(r.clip_end)v.addEventListener('timeupdate',function(){if(v.currentTime>=r.clip_end)v.pause();});b.after(v);}v.play();});
  list.appendChild(c);if(io&&!matchMedia('(prefers-reduced-motion: reduce)').matches)io.observe(c);else c.classList.add('in');
 });}
root.querySelectorAll('button.chip').forEach(function(b){b.addEventListener('click',function(){
 var k=b.dataset.k,v=b.dataset.v,on=b.getAttribute('aria-pressed')==='true';
 root.querySelectorAll('button.chip[data-k="'+k+'"]').forEach(function(o){o.setAttribute('aria-pressed','false');});
 if(k==='cutback'||k==='checked'){st[k]=!on;}else{st[k]=on?null:(k==='min_bypassed'?parseInt(v,10):v);}
 if(!on)b.setAttribute('aria-pressed','true');draw();});});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',draw);else draw();})();
"""


def section_html(moments: list[dict], labels: dict | None = None, clips: dict[str, str] | None = None,
                 clip_var: str | None = None) -> str:
    """The section (CSS + markup + data + script), ready to drop into a single-file dashboard.

    moments: dicts with COLUMNS plus meta, facts, source_label, clip_start, clip_end; still may be a
    path (embedded as a data URI) or a data URI. clips: {clip id: path to an MP4} embedded as base64.
    labels: visible wording (English by default; the site's i18n build translates it).
    clip_var: name of a JavaScript object the page already holds ({clip id: video URL or data URI}),
    so a dashboard that already embeds its goal clips is not given a second copy.
    """
    L = {"title": "Find the moment", "lede": "Pick a chip to find the key moments that match it, then open the frame or play the clip.",
         "phase": "Phase", "player": "Player", "team": "Team", "bypassed": "Opponents bypassed", "cutback": "Cutback available",
         "checked": "Checked before receiving", "one": "moment", "many": "moments", "play": "Play the clip",
         "at_least": "at least", "yes": "Yes"}
    L.update(labels or {})
    con = moments_table(moments)
    rows = query(con)
    chips = chip_values(con)
    by_id = {m["id"]: m for m in moments}
    data = []
    for r in rows:
        m = by_id[r["id"]]
        still = m["still"]
        if still and not str(still).startswith("data:"):
            still = data_uri(still)
        data.append({**{k: r[k] for k in ("id", "phase", "team", "player", "opponents_bypassed", "cutback",
                                          "checked_before_receiving", "clip")},
                     "title": m["title"], "read": m["read"], "meta": m.get("meta", ""), "facts": m.get("facts", []),
                     "source_label": m.get("source_label", ""), "still": still,
                     "clip_start": m.get("clip_start"), "clip_end": m.get("clip_end")})
    esc = html.escape

    def row(key, label, values, fmt=lambda v: v):
        if not values:
            return ""
        bs = "".join(f'<button class="chip" type="button" data-k="{key}" data-v="{esc(str(v))}" aria-pressed="false">{esc(str(fmt(v)))}</button>' for v in values)
        return f'<div class="ftm-row"><span class="ftm-lab">{esc(label)}</span>{bs}</div>'

    chips_html = (row("phase", L["phase"], chips["phase"]) + row("team", L["team"], chips["team"]) +
                  row("player", L["player"], chips["player"]) +
                  row("min_bypassed", L["bypassed"], chips["bypassed"], lambda n: f"{n}+") +
                  (row("cutback", L["cutback"], [L["yes"]]) if chips["cutback"] else "") +
                  (row("checked", L["checked"], [L["yes"]]) if chips["checked"] else ""))
    clip_blocks = ""
    for cid, path in (clips or {}).items():
        clip_blocks += f'<script type="text/plain" id="ftm-clip-{esc(cid)}">{base64.b64encode(open(path, "rb").read()).decode()}</script>'
    if clip_var:
        if not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", clip_var):
            raise ValueError(f"clip_var must be a JavaScript name: {clip_var!r}")
        clip_blocks += ("<script>window.FTM_CLIP_SOURCE=function(id){try{return (typeof %s!=='undefined'&&%s[id])||null;}"
                        "catch(e){return null;}};</script>" % (clip_var, clip_var))
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (f'<!-- ftm:start --><style id="ftm-css">{CSS}</style>'
            f'<section id="ftm" class="ftm" data-one="{esc(L["one"])}" data-many="{esc(L["many"])}" data-play="{esc(L["play"])}">'
            f'<h2>{esc(L["title"])}</h2><p class="ftm-lede">{esc(L["lede"])}</p>{chips_html}'
            f'<div class="ftm-count" aria-live="polite"></div><div class="ftm-list"></div></section>'
            f'{clip_blocks}<script>window.FTM_MOMENTS={payload};window.FTM_CHIPS={json.dumps(chips, ensure_ascii=False)};</script>'
            f'<script>{JS}</script><!-- ftm:end -->')


def inject(dashboard_html: str, section: str, before: str = '<section id="sources"', inside: str | None = None) -> str:
    """Put (or replace) the section in a dashboard: at the end of the element with id `inside` (for
    tabbed dashboards, e.g. the goals tab), else before its Sources section, else before </body>."""
    import re
    dashboard_html = re.sub(r"<!-- ftm:start -->.*?<!-- ftm:end -->", "", dashboard_html, flags=re.S)
    if inside:
        m = re.search(r'<(section|div)\b[^>]*\bid="' + re.escape(inside) + r'"', dashboard_html)
        if not m:
            raise ValueError(f'no element with id="{inside}" in the page')
        tag, depth, pos = m.group(1), 0, m.start()
        for t in re.finditer(r"<(/?)" + tag + r"\b[^>]*>", dashboard_html[m.start():]):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                pos = m.start() + t.start()
                return dashboard_html[:pos] + section + dashboard_html[pos:]
        raise ValueError(f'element id="{inside}" is not closed')
    i = dashboard_html.find(before)
    if i < 0:
        i = dashboard_html.rfind("</body>")
    return dashboard_html[:i] + section + dashboard_html[i:]
