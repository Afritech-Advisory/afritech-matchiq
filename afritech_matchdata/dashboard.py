"""The "Find the moment" filter for the single-file match dashboard.

moments_table() loads key moments into DuckDB; queries/moments.sql is the filter. At build time the
query gives the result rows and the chip values; the page embeds them, and the page script applies
the same predicates as the SQL (one chip = one WHERE clause), so the page needs no network and no
database at view time. Clips play inside the page from base64 blocks turned into Blob URLs (the
existing offline rule). No free-text AI box in v1.

Chips: phase, player, team, opponents bypassed >= N, cutback available, checked before receiving.
A chip whose read exists for no moment is hidden, never shown with zeros.

Saved questions (v1.2, "Ask your match"): buttons above the chips, one per saved coach question
(saved_questions.yaml) whose reads exist in this match. Pressing one applies its filter, shows the
"How we read your question" line above the results and, where the question splits its answer (patient
or direct, cutback taken or not), groups the cards.
Coach's measures (v1.3): results from afritech_matchdata.measures sit at the very top, one card per
question, in the coach's words. The number on a card is a button: it shows exactly the moments it counted.
"Play these clips in a row" plays whatever is on show as one reel, in match order. The page script mirrors ask.to_sql
(ask.spec_filter_reference is its Python twin, tested against DuckDB). No free-text box in the file.
"""
from __future__ import annotations

import base64
import html
import json
import re
import os

import duckdb

from .quality import sure

SQL = open(os.path.join(os.path.dirname(__file__), "queries", "moments.sql"), encoding="utf-8").read()
COLUMNS = ("id", "match_id", "period", "game_clock", "phase", "team", "player", "title", "read",
           "opponents_bypassed", "cutback", "checked_before_receiving", "source", "still", "clip",
           # v1.2, all optional: what "Ask your match" filters on
           "minute", "action", "jersey", "defenders_bypassed", "lines_broken", "midfield_line_broken",
           "control_state", "directness", "zone", "goal_start",
           # their three and four deepest outfield players, for a back three or back four
           "back_four_bypassed", "back_three_bypassed",
           # v1.3: the other side had the ball next, which half the action started in, a pass that reached a team-mate
           "ball_lost", "half", "arrived",
           # v1.4: what dead ball the move started from ('none' for open play), and seconds into the video
           "set_piece", "video_time_s")
TYPES = {"period": "INTEGER", "opponents_bypassed": "INTEGER", "minute": "INTEGER", "jersey": "INTEGER",
         "defenders_bypassed": "INTEGER", "lines_broken": "INTEGER", "midfield_line_broken": "BOOLEAN",
         "goal_start": "BOOLEAN", "back_four_bypassed": "INTEGER", "back_three_bypassed": "INTEGER",
         "ball_lost": "BOOLEAN", "arrived": "BOOLEAN", "video_time_s": "DOUBLE"}
BYPASS_STEPS = (1, 3, 5, 8)


def _minute(m):
    if m.get("minute") is not None:
        return int(m["minute"])
    try:
        return int(str(m.get("game_clock")).split(":")[0])
    except (TypeError, ValueError):
        return None


def moments_table(moments: list[dict]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE moments (" + ", ".join(f"{c} {TYPES.get(c, 'VARCHAR')}" for c in COLUMNS) + ")")
    if moments:
        con.executemany("INSERT INTO moments VALUES (" + ",".join("?" * len(COLUMNS)) + ")",
                        [[_minute(m) if c == "minute" else m.get(c) or None if c == "game_clock" else m.get(c)
                          for c in COLUMNS] for m in moments])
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
.ftm .ftm-ask{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 14px}
.ftm button.ask{font:700 15px/1.3 Montserrat,Arial,sans-serif;text-align:left;border:2px solid var(--n);background:#fff;color:var(--n);border-radius:12px;padding:10px 14px;cursor:pointer;min-height:44px;max-width:100%}
.ftm button.ask[aria-pressed=true]{background:var(--n);color:#fff}
.ftm .ftm-howread{background:var(--bb);border-left:4px solid var(--b);border-radius:8px;padding:10px 12px;font-size:16px;line-height:1.5;margin:10px 0}
.ftm .ftm-howread b{display:block;font-size:13px;letter-spacing:.06em;text-transform:uppercase;color:var(--bl)}
.ftm .ftm-group{grid-column:1/-1;font-size:13px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--bl);margin:6px 0 -4px}
.ftm .ftm-measures{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:16px;margin:8px 0 24px}
.ftm .ftm-m{background:var(--bb);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:8px}
.ftm .ftm-m h3{margin:0;font-size:18px;line-height:1.35;font-weight:800}
.ftm .ftm-m p{margin:0;font-size:16px;line-height:1.5}
.ftm button.num{font:800 40px/1 Montserrat,Arial,sans-serif;text-align:left;background:none;border:0;border-bottom:3px solid var(--b);color:var(--bl);padding:4px 0;cursor:pointer;min-height:48px;align-self:flex-start}
.ftm button.num small{font-size:16px;font-weight:700}
.ftm button.num[aria-pressed=true]{background:var(--b);color:#fff;border-radius:10px 10px 0 0;padding:4px 10px}
.ftm button.other{font:700 15px/1.3 Montserrat,Arial,sans-serif;text-align:left;background:none;border:2px solid var(--b);color:var(--bl);border-radius:10px;padding:9px 12px;min-height:44px;cursor:pointer;align-self:flex-start}
.ftm button.other[aria-pressed=true]{background:var(--b);color:#fff}
.ftm .ftm-m .ftm-src{margin:0;font-size:14px}
.ftm .ftm-reel{margin:0 0 16px}
.ftm .ftm-reel p,.ftm .ftm-novideo{font-size:16px;font-weight:700;margin:8px 0}
.ftm .ftm-noframe{padding:14px 14px 0}
@media (max-width:600px){.ftm{padding:14px}.ftm .ftm-lab{min-width:100%}.ftm .ftm-list{grid-template-columns:1fr}}
@media (prefers-reduced-motion:reduce){.ftm .ftm-card{transition:none;opacity:1;transform:none}}
"""

JS = r"""
(function(){
var M=window.FTM_MOMENTS||[],C=window.FTM_CHIPS||{},root=document.getElementById('ftm');
if(!root)return;
var st={phase:null,player:null,team:null,min_bypassed:null,cutback:false,checked:false,spec:null,ids:null};
var list=root.querySelector('.ftm-list'),count=root.querySelector('.ftm-count'),how=root.querySelector('.ftm-howread');
var US=root.dataset.us||null;
function esc(v){return String(v==null?'':v).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function low(v){return typeof v==='string'?v.toLowerCase():v;}
function keepSpec(r,s){
 if(!s)return true;
 if(s.actions&&s.actions.indexOf(r.action)<0)return false;
 if(s.team==='us'&&r.team!==US)return false;
 if(s.team==='them'&&(r.team===null||r.team===undefined||r.team===US))return false;
 if(s.team&&s.team!=='us'&&s.team!=='them'&&r.team!==s.team)return false;
 if(s.player&&r.player!==s.player)return false;
 if(s.jersey!=null&&r.jersey!==s.jersey)return false;
 if(s.periods&&s.periods.indexOf(r.period)<0)return false;
 if(s.minute_from!=null&&!(r.minute!=null&&r.minute>=s.minute_from))return false;
 if(s.minute_to!=null&&!(r.minute!=null&&r.minute<=s.minute_to))return false;
 var ks=['phase','zone','half','control_state','directness'];
 for(var i=0;i<ks.length;i++){if(s[ks[i]]&&low(r[ks[i]])!==s[ks[i]].toLowerCase())return false;}
 if((s.group_by==='directness'||s.group_by==='control_state')&&r[s.group_by]==null)return false;
 if(s.min_bypassed!=null&&!(r.opponents_bypassed!=null&&r.opponents_bypassed>=s.min_bypassed))return false;
 var bc={3:'back_three_bypassed',4:'back_four_bypassed'}[s.back_line]||'defenders_bypassed';
 if(s.min_defenders_bypassed!=null&&!(r[bc]!=null&&r[bc]>=s.min_defenders_bypassed))return false;
 if(s.midfield_line_broken&&!r.midfield_line_broken)return false;
 if(s.cutback&&s.cutback.indexOf(r.cutback)<0)return false;
 if(s.checked&&s.checked.indexOf(r.checked_before_receiving)<0)return false;
 if(s.set_piece&&s.set_piece.indexOf(r.set_piece)<0)return false;
 if(s.goal_start&&!r.goal_start)return false;
 if(s.ball_lost&&!r.ball_lost)return false;
 if(s.arrived&&!r.arrived)return false;
 return true;}
function keep(r){
 if(st.ids)return st.ids.indexOf(r.id)>=0;
 if(st.phase!==null&&r.phase!==st.phase)return false;
 if(st.player!==null&&r.player!==st.player)return false;
 if(st.team!==null&&r.team!==st.team)return false;
 if(st.min_bypassed!==null&&!(r.opponents_bypassed!==null&&r.opponents_bypassed>=st.min_bypassed))return false;
 if(st.cutback&&r.cutback!=='available'&&r.cutback!=='taken')return false;
 if(st.checked&&r.checked_before_receiving!=='yes')return false;
 return keepSpec(r,st.spec);}
var io=('IntersectionObserver' in window)?new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target);}});},{threshold:.15}):null;
function pageClip(id){return window.FTM_CLIP_SOURCE?window.FTM_CLIP_SOURCE(id):null;}
function hasClip(id){return !!(id&&(document.getElementById('ftm-clip-'+id)||pageClip(id)));}
function clipURL(id){var el=document.getElementById('ftm-clip-'+id);if(!el)return pageClip(id);if(el._u)return el._u;
 var b=atob(el.textContent.trim()),a=new Uint8Array(b.length);for(var i=0;i<b.length;i++)a[i]=b.charCodeAt(i);
 el._u=URL.createObjectURL(new Blob([a],{type:'video/mp4'}));return el._u;}
// one reel: the clips on show, in match order, one after the other
var reel=root.querySelector('.ftm-reel'),reelBtn=reel&&reel.querySelector('button'),reelNote=reel&&reel.querySelector('p'),noVideo=root.querySelector('.ftm-novideo');
function playable(r){return hasClip(r.clip);}
function sayNoVideo(n){noVideo.hidden=!n;noVideo.textContent=n?root.dataset.novideo+': '+n:'';}
function stopReel(){if(!reel)return;var v=reel.querySelector('video');if(v){v.pause();v.remove();}reelNote.textContent='';}
function setReel(rows){if(!reel)return;stopReel();var on=rows.filter(playable);reel._rows=on;reel._gone=rows.length-on.length;sayNoVideo(reel._gone);reel.hidden=on.length<2;
 reelBtn.textContent=root.dataset.reel+' ('+on.length+')';}
if(reel)reelBtn.addEventListener('click',function(){
 var rows=reel._rows,i=0,busy=false,gone=reel._gone;stopReel();sayNoVideo(gone);
 var v=document.createElement('video');v.controls=true;v.playsInline=true;v.setAttribute('playsinline','');reel.appendChild(v);
 function go(){var r=rows[i];busy=true;reelNote.textContent=(i+1)+' / '+rows.length+'  '+r.title;
  reel.dataset.now=r.id;var u=clipURL(r.clip);
  function start(){v.currentTime=r.clip_start||0;var p=v.play();if(p&&p.catch)p.catch(function(){});}
  v.addEventListener('seeked',function(){busy=false;},{once:true});
  if(v._u===u){start();}else{v._u=u;v.addEventListener('loadedmetadata',start,{once:true});v.src=u;}}
 function next(){if(busy)return;if(i<rows.length-1){i++;go();}else{busy=true;v.pause();reel.dataset.now='end';}}
 v.addEventListener('timeupdate',function(){if(!busy&&rows[i].clip_end!=null&&v.currentTime>=rows[i].clip_end)next();});
 v.addEventListener('error',function(){if(!v.isConnected)return;sayNoVideo(++gone);v._u=null;busy=false;next();});
 v.addEventListener('ended',next);go();});
function draw(){
 var rows=M.filter(keep),g=st.spec&&st.spec.group_by,last;setReel(rows);  // the reel keeps match order when the list is grouped
 if(g)rows=rows.slice().sort(function(a,b){return String(a[g]).localeCompare(String(b[g]));});
 count.textContent=rows.length+' '+(rows.length===1?root.dataset.one:root.dataset.many);
 list.innerHTML='';
 rows.forEach(function(r){
  if(g&&r[g]!==last){last=r[g];var h=document.createElement('div');h.className='ftm-group';h.textContent=r[g];list.appendChild(h);}
  var c=document.createElement('article');c.className='ftm-card';
  var fs=(r.facts||[]).slice();
  if(r.opponents_bypassed!==null&&r.opponents_bypassed!==undefined){fs=fs.filter(function(f){return !/^\d+ bypassed$/.test(f);});fs.unshift(root.dataset.bypassed+': '+r.opponents_bypassed);}
  var facts=fs.map(function(f){return '<span class="ftm-fact">'+esc(f)+'</span>';}).join('');
  c.innerHTML=(r.still?'<img alt="" loading="lazy" src="'+esc(r.still)+'">':'')+'<div class="ftm-body"><div class="ftm-meta">'+esc(r.meta)+'</div>'+
   '<div class="ftm-title">'+esc(r.title)+'</div><p class="ftm-read">'+esc(r.read)+'</p><div class="ftm-facts">'+facts+'</div>'+
   (hasClip(r.clip)?'<button class="ftm-play" type="button">'+root.dataset.play+'</button>':'')+
   '<div class="ftm-src">'+esc(r.source_label)+'</div></div>';
  var b=c.querySelector('.ftm-play');
  if(b)b.addEventListener('click',function(){var v=c.querySelector('video');if(!v){v=document.createElement('video');v.controls=true;v.playsInline=true;v.setAttribute('playsinline','');
   v.src=clipURL(r.clip);if(r.clip_start)v.addEventListener('loadedmetadata',function(){v.currentTime=r.clip_start;},{once:true});
   if(r.clip_end)v.addEventListener('timeupdate',function(){if(v.currentTime>=r.clip_end)v.pause();});b.after(v);}v.play();});
  list.appendChild(c);if(io&&!matchMedia('(prefers-reduced-motion: reduce)').matches)io.observe(c);else c.classList.add('in');
 });}
function clearAsk(){st.spec=null;st.ids=null;root.querySelectorAll('.ftm-m button').forEach(function(o){o.setAttribute('aria-pressed','false');});if(how)how.hidden=true;root.querySelectorAll('button.ask').forEach(function(o){o.setAttribute('aria-pressed','false');});}
root.querySelectorAll('button.ask').forEach(function(b){b.addEventListener('click',function(){
 var on=b.getAttribute('aria-pressed')==='true';
 st.phase=st.player=st.team=st.min_bypassed=null;st.cutback=st.checked=false;
 root.querySelectorAll('button.chip').forEach(function(o){o.setAttribute('aria-pressed','false');});
 clearAsk();
 if(!on){var q=(window.FTM_SAVED||{})[b.dataset.q];st.spec=q.spec;b.setAttribute('aria-pressed','true');
  if(how){how.querySelector('span').textContent=q.read;how.hidden=false;}
  // chips that say the same thing light up too
  if(q.spec.phase){var c=root.querySelector('button.chip[data-k="phase"][data-v="'+q.spec.phase+'"]');if(c)c.setAttribute('aria-pressed','true');}}
 draw();});});
root.querySelectorAll('.ftm-m button').forEach(function(b){b.addEventListener('click',function(){
 var on=b.getAttribute('aria-pressed')==='true';
 st.phase=st.player=st.team=st.min_bypassed=null;st.cutback=st.checked=false;
 root.querySelectorAll('button.chip').forEach(function(o){o.setAttribute('aria-pressed','false');});
 clearAsk();
 if(!on){var m=(window.FTM_MEASURES||{})[b.dataset.m];st.ids=m[b.dataset.list];b.setAttribute('aria-pressed','true');
  if(how){how.querySelector('span').textContent=m.read;how.hidden=false;}}
 draw();if(!on)(how||count).scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});});});
root.querySelectorAll('button.chip').forEach(function(b){b.addEventListener('click',function(){
 var k=b.dataset.k,v=b.dataset.v,on=b.getAttribute('aria-pressed')==='true';
 clearAsk();
 root.querySelectorAll('button.chip[data-k="'+k+'"]').forEach(function(o){o.setAttribute('aria-pressed','false');});
 if(k==='cutback'||k==='checked'){st[k]=!on;}else{st[k]=on?null:(k==='min_bypassed'?parseInt(v,10):v);}
 if(!on)b.setAttribute('aria-pressed','true');draw();});});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',draw);else draw();})();
"""


def section_html(moments: list[dict], labels: dict | None = None, clips: dict[str, str] | None = None,
                 clip_var: str | None = None, saved: list[dict] | None = None, us: str | None = None,
                 measures: list[dict] | None = None) -> str:
    """The section (CSS + markup + data + script), ready to drop into a single-file dashboard.

    moments: dicts with COLUMNS plus meta, facts, source_label, clip_start, clip_end; still may be a
    path (embedded as a data URI) or a data URI. clips: {clip id: path to an MP4} embedded as base64.
    labels: visible wording (English by default; the site's i18n build translates it).
    clip_var: name of a JavaScript object the page already holds ({clip id: video URL or data URI}),
    so a dashboard that already embeds its goal clips is not given a second copy.
    saved: saved questions ({id, question, spec}); None means the package's saved_questions.yaml, [] none.
    us: the team the dashboard is for ("we" and "our" in the saved questions). Without it, questions that
    say "we" are left out. A question is shown only when this match carries the reads it needs.
    measures: results of afritech_matchdata.measures.answer_set for this match, shown first.
    """
    L = {"title": "Find the moment", "lede": "Pick a chip to find the key moments that match it, then open the frame or play the clip.",
         "phase": "Phase", "player": "Player", "team": "Team", "bypassed": "Opponents bypassed", "cutback": "Cutback available",
         "checked": "Checked before receiving", "one": "moment", "many": "moments", "play": "Play the clip",
         "at_least": "at least", "yes": "Yes", "ask": "Ask your match", "howread": "How we read your question",
         "ask_lede": "Or press a question a coach would ask: the answer shows how we read it, then the moments.",
         "reel": "Play these clips in a row", "novideo": "Moments here with no video",
         "measures": "Your questions", "measures_lede": "Press a number to see every moment it counted.",
         "counts": "What counts", "not_counted": "What does not", "of": "of",
         "other": "See the other", "unsure": "left out because the video was not clear enough",
         "nodata": "Not in this match's data"}
    L.update(labels or {})
    moments = [{**m, "id": str(m["id"])} for m in moments]
    unsure = sum(not sure(m) for m in moments)
    moments = [m for m in moments if sure(m)]      # too uncertain to show: left out and counted, here as in the measures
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
                                          "checked_before_receiving", "clip", "period", "minute", "action", "jersey",
                                          "defenders_bypassed", "lines_broken", "midfield_line_broken",
                                          "control_state", "directness", "zone", "goal_start",
                                          "back_four_bypassed", "back_three_bypassed", "ball_lost", "half", "arrived", "set_piece")},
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
    from . import ask as _ask
    saved = _ask.saved_questions() if saved is None else saved
    shown = {}
    for q in saved:
        if q["spec"].get("team") in ("us", "them") and not us:
            continue
        if _ask.missing_reads(con, q["spec"], us) or not _ask.run(con, q["spec"], us):
            continue
        shown[q["id"]] = {"spec": q["spec"], "read": _ask.read_line(q["spec"], us=us), "question": q["question"]}
    ask_html = ""
    if shown:
        bs = "".join(f'<button class="ask" type="button" data-q="{esc(k)}" aria-pressed="false">{esc(v["question"])}</button>'
                     for k, v in shown.items())
        ask_html = (f'<div class="ftm-lab">{esc(L["ask"])}</div><p class="ftm-lede">{esc(L["ask_lede"])}</p>'
                    f'<div class="ftm-ask">{bs}</div>')
    measures_html, opened = "", {}
    for r in measures or []:
        lists = {"ids": r["ids"], "other": r["other_ids"]}
        for i in lists["ids"] + lists["other"]:
            if i not in by_id:
                raise ValueError(f"measure {r['id']}: moment {i} is not on this page, so its number could not be opened")
        if r["number"] is not None and r["number"] != len(r["ids"]):
            raise ValueError(f"measure {r['id']}: the number is {r['number']} but it opens {len(r['ids'])} moments")
        key = esc(str(r["id"]))
        body = f'<h3>{esc(r["question"])}</h3>'
        if r["number"] is None:
            body += f'<p><b>{esc(L["nodata"])}:</b> {esc(", ".join(r["not_in_this_data"]))}</p>'
        else:
            opened[str(r["id"])] = {**lists, "read": r["read"]}
            tail = f' <small>{esc(L["of"])} {r["out_of"]}</small>' if r["out_of"] is not None else ""
            body += (f'<button class="num" type="button" data-m="{key}" data-list="ids" aria-pressed="false" '
                     f'aria-label="{r["number"]}: {esc(r["question"])}">{r["number"]}{tail}</button>')
            if r.get("compared"):
                body += f'<p>{esc(r["compared"]["text"])}.</p>'
        body += (f'<p><b>{esc(L["counts"])}:</b> {esc(r["rule"])}</p>'
                 f'<p><b>{esc(L["not_counted"])}:</b> {esc(r["not_counted"])}</p>')
        if r["other_ids"]:
            body += (f'<button class="other" type="button" data-m="{key}" data-list="other" aria-pressed="false">'
                     f'{esc(L["other"])} {len(r["other_ids"])}</button>')
        src = [r["label"][0].upper() + r["label"][1:]] if r.get("label") else []
        if r.get("left_out_low_confidence"):
            src.append(f'{r["left_out_low_confidence"]} {L["unsure"]}')
        if src:
            body += f'<p class="ftm-src">{esc(". ".join(src))}.</p>'
        measures_html += f'<article class="ftm-m">{body}</article>'
    if measures_html:
        measures_html = (f'<h2>{esc(L["measures"])}</h2><p class="ftm-lede">{esc(L["measures_lede"])}</p>'
                         f'<div class="ftm-measures">{measures_html}</div>')
    clip_blocks = ""
    for cid, path in (clips or {}).items():
        clip_blocks += f'<script type="text/plain" id="ftm-clip-{esc(cid)}">{base64.b64encode(open(path, "rb").read()).decode()}</script>'
    if clip_var:
        if not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", clip_var):
            raise ValueError(f"clip_var must be a JavaScript name: {clip_var!r}")
        clip_blocks += ("<script>window.FTM_CLIP_SOURCE=function(id){try{return (typeof %s!=='undefined'&&%s[id])||null;}"
                        "catch(e){return null;}};</script>" % (clip_var, clip_var))
    unsure_html = f'<p class="ftm-src">{unsure} {esc(L["unsure"])}.</p>' if unsure else ""
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return (f'<!-- ftm:start --><style id="ftm-css">{CSS}</style>'
            f'<section id="ftm" class="ftm" data-one="{esc(L["one"])}" data-many="{esc(L["many"])}" data-play="{esc(L["play"])}"'
            f' data-bypassed="{esc(L["bypassed"])}" data-us="{esc(us or "")}"'
            f' data-reel="{esc(L["reel"])}" data-novideo="{esc(L["novideo"])}">{measures_html}'
            f'<h2>{esc(L["title"])}</h2><p class="ftm-lede">{esc(L["lede"])}</p>{ask_html}{chips_html}'
            f'<p class="ftm-howread" hidden><b>{esc(L["howread"])}</b><span></span></p>'
            f'<div class="ftm-count" aria-live="polite"></div>'
            f'<div class="ftm-reel" hidden><button class="ftm-play" type="button"></button><p aria-live="polite"></p></div>'
            f'<p class="ftm-novideo" hidden></p>{unsure_html}<div class="ftm-list"></div></section>'
            f'{clip_blocks}<script>window.FTM_MOMENTS={payload};window.FTM_CHIPS={json.dumps(chips, ensure_ascii=False).replace("<", "\\u003c")};'
            f'window.FTM_SAVED={json.dumps(shown, ensure_ascii=False).replace("<", "\\u003c")};</script>'
            f'<script>window.FTM_MEASURES={json.dumps(opened, ensure_ascii=False).replace("<", "\\u003c")};</script>'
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
