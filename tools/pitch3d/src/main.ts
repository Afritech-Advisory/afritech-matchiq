import { ArrowHelper, Vector3, type Intersection } from 'three';
import {
  createIcons, Flame, Goal, Grid3x3, Info, LayoutGrid, MousePointerClick, Pause, Play, RotateCcw,
  StepBack, StepForward, Tag, Upload, Video, Volume2, VolumeX, X,
} from 'lucide';
import { SceneManager, type ViewName } from './core/SceneManager';
import { Picker } from './core/Picker';
import { Narrator } from './ui/Narrator';
import { Pitch } from './pitch/Pitch';
import { PITCH, toWorld } from './pitch/dimensions';
import { ThreatSurface } from './viz/ThreatSurface';
import { EventLayer, type EventLabel } from './viz/EventLayer';
import {
  CLIP, CLIP_TIME, EVENT_META, MATCH, SEQUENCES, TEAMS, attackSides, clock as matchClock, deltaXT, eventDuration,
  openingSequence, optaName, pressureLevel, shotResult, shotXG, teamClass, teamInfo, useSequenceDirections, zoneName,
  type Team,
} from './data/match';
import { xT } from './data/models';
import { LANG, LOCALE, t } from './i18n';
import '@fontsource/montserrat/latin-400.css';
import '@fontsource/montserrat/latin-600.css';
import '@fontsource/montserrat/latin-700.css';
import '@fontsource/montserrat/latin-800.css';
import './style.css';

const ICONS = {
  Flame, Goal, Grid3x3, Info, LayoutGrid, MousePointerClick, Pause, Play, RotateCcw, StepBack, StepForward, Tag, Upload, Video, Volume2, VolumeX, X,
};
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const teamName = (code: Team) => teamInfo(code).name;
/** ?reel=1: the bare 3D view for video capture. No header, sidebar, timeline or buttons. */
const REEL = new URLSearchParams(location.search).has('reel');
if (REEL) document.documentElement.classList.add('reel');

// ---- Match identity: names and colours come from the dataset ------------------
document.title = MATCH.title;
$('eyebrow').textContent = `${MATCH.competition} · ${t('3D pitch analysis')}`;
$('tagged').textContent = t('Tagged by eye from broadcast footage');
TEAMS.forEach((tm, i) => {
  $(`team-${i}`).textContent = tm.label ?? tm.name;
  $(`legend-${i}`).textContent = t('{team} ball path', { team: tm.name });
  const root = document.documentElement.style;
  root.setProperty(`--t${i}-accent`, tm.accent);
  root.setProperty(`--t${i}-lane`, tm.lane);
  root.setProperty(`--t${i}-kit`, tm.kit);
  // A ring round the dot: the dataset's "ring" colour, else the accent where it differs from the shirt
  root.setProperty(`--t${i}-ring`, tm.ring ?? (tm.accent.toLowerCase() === tm.kit.toLowerCase() ? 'transparent' : tm.accent));
});
const signed = (v: number) => `${Math.abs(v) < 0.0005 ? '' : v > 0 ? '+' : '−'}${Math.abs(v).toFixed(3)}`;

// ---- Scene ----------------------------------------------------------------
const sm = new SceneManager($('scene'));
const pitch = new Pitch();
const threat = new ThreatSurface();
const layer = new EventLayer();
sm.scene.add(pitch.group, threat.mesh, layer.group);

// Axis gizmo at the near-left corner of the slab, in pitch coordinates
const origin = new Vector3(-PITCH.length / 2 - PITCH.apron, 0.1, PITCH.width / 2 + PITCH.apron);
const axes: [Vector3, string][] = [
  [new Vector3(1, 0, 0), 'x'], [new Vector3(0, 0, -1), 'y'], [new Vector3(0, 1, 0), 'z'],
];
const arrows = axes.map(([dir]) => new ArrowHelper(dir, origin, 9, 0xece8dc, 2, 1));
for (const a of arrows) { a.visible = !REEL; sm.scene.add(a); }

// ---- Annotations drawn over the canvas -------------------------------------
const labelRoot = $('labels');
interface Note { el: HTMLElement; at: Vector3 }
const notes: Note[] = [];
function note(text: string, at: Vector3, cls = 'note'): HTMLElement {
  const el = document.createElement('span');
  el.className = cls;
  el.textContent = text;
  labelRoot.appendChild(el);
  notes.push({ el, at });
  return el;
}
for (const [dir, name] of axes) note(name, origin.clone().addScaledVector(dir, 11.5));
note('105 m', new Vector3(0, 0, PITCH.width / 2 + PITCH.apron + 2.5));
note('68 m', new Vector3(PITCH.length / 2 + PITCH.apron + 3, 0, 19));
// Each goal is named for the team defending it, which changes with the half
const leftGoal = note('', toWorld(-7, 34, 5), 'note goal-note');
const rightGoal = note('', toWorld(112, 34, 5), 'note goal-note');
function nameGoals(): void {
  const sides = attackSides(seq());
  for (const tm of TEAMS) (sides[tm.code] === 'left' ? rightGoal : leftGoal).textContent = t('{team} goal', { team: tm.name });
}

const valuePool: HTMLElement[] = [];
function valueEl(i: number): HTMLElement {
  while (valuePool.length <= i) {
    const el = document.createElement('span');
    labelRoot.appendChild(el);
    valuePool.push(el);
  }
  return valuePool[i];
}

const scrub = $<HTMLInputElement>('scrub');

// ---- State -----------------------------------------------------------------
type ThreatMode = Team | 'off';
const state = {
  seq: 0, t: 0, playing: false, speed: 1, active: -1,
  selected: null as { index: number; at: Vector3 } | null,
  threat: TEAMS[0].code as ThreatMode, threatAuto: true, labels: true,
};
const seq = () => SEQUENCES[state.seq];
const clock = (t: number) => matchClock(t, seq().half);
const seqStart = () => seq().events[0].t - 0.4;
const frameCount = () => Math.round((seq().end - seqStart()) * CLIP.fps);
const clipFrame = () => Math.round((state.t + seq().videoOffset) * CLIP.fps);
const attackingTeam = (): Team => seq().events.find((e) => e.type === 'shot')?.team ?? seq().events[0].team;

function setThreat(mode: ThreatMode): void {
  state.threat = mode;
  threat.mesh.visible = mode !== 'off';
  if (mode !== 'off') threat.setTeam(mode);
  $('threat-label').textContent = mode === 'off' ? t('Threat: off') : t('Threat: {team}', { team: teamName(mode) });
}

function icons(): void {
  createIcons({ icons: ICONS, attrs: { 'aria-hidden': 'true' } });
}

function setPlaying(on: boolean): void {
  state.playing = on;
  const btn = $('play');
  btn.setAttribute('aria-label', on ? t('Pause') : t('Play'));
  btn.innerHTML = `<i data-lucide="${on ? 'pause' : 'play'}"></i>`;
  icons();
}

function loadSequence(i: number, atEnd: boolean): void {
  state.seq = i;
  state.active = -1;
  useSequenceDirections(seq());
  nameGoals();
  select(null);
  narrator.load(`${SEQUENCES[i].label} ${SEQUENCES[i].title}.`, SEQUENCES[i].notes);
  layer.load(seq());
  scrub.max = String(frameCount());
  const span = seq().end - seqStart();
  $('ticks').innerHTML = seq().events.map((e) =>
    `<i class="${teamClass(e.team)}${e.outcome === 'goal' ? ' goal' : ''}" style="left:${(((e.t - seqStart()) / span) * 100).toFixed(2)}%"></i>`).join('');
  state.t = atEnd ? seq().end : seqStart();
  if (state.threatAuto) setThreat(attackingTeam());

  const strip = $('seqs');
  strip.querySelectorAll<HTMLElement>('button').forEach((b, j) => {
    b.setAttribute('aria-current', String(j === i));
    // Keep the current sequence in view when there are more buttons than fit
    if (j === i) strip.scrollLeft = Math.max(0, b.offsetLeft - strip.offsetLeft - (strip.clientWidth - b.offsetWidth) / 2);
  });

  const team = attackingTeam();
  const added = seq().events.reduce((s, e) => s + (e.team === team ? deltaXT(e) ?? 0 : 0), 0);
  const xg = seq().events.reduce((s, e) => s + (shotXG(e) ?? 0), 0);
  $('totals').innerHTML = `
    <div><dt>${t('Threat added, {team}', { team: teamName(team) })}</dt><dd>${signed(added)} xT</dd></div>
    <div><dt>${t('Shot quality')}</dt><dd>${xg > 0 ? xg.toFixed(2) + ' xG' : t('No shot')}</dd></div>
    <div><dt>${t('Tagged events')}</dt><dd>${seq().events.length}</dd></div>`;

  renderNotes();

  $('events').innerHTML = seq().events.map((e, j) => {
    const dxt = deltaXT(e), g = shotXG(e);
    const val = g !== null ? `xG ${g.toFixed(2)}` : dxt !== null ? signed(dxt) : '';
    const who = e.player ? ` <em>${t('No.')} ${e.player}</em>` : '';
    const tail = e.outcome === 'goal' ? ` <b>${t('Goal')}</b>` : e.type === 'shot' ? ` <em>${t(shotResult(e)).toLowerCase()}</em>`
      : e.outcome === 'incomplete' ? ` <em>${t('incomplete')}</em>` : '';
    return `<li><button data-i="${j}" class="${teamClass(e.team)}">
      <span class="ev-clock">${clock(e.t)}</span><span class="dot"></span>
      <span class="ev-what">${t(EVENT_META[e.type].label)}${who}${tail}</span>
      <span class="ev-val">${val}</span></button></li>`;
  }).join('');
}

function showActive(i: number): void {
  state.active = i;
  const e = seq().events[i];
  document.querySelectorAll<HTMLElement>('#events button').forEach((b, j) => {
    b.setAttribute('aria-current', String(j === i));
    if (j === i && state.playing) b.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  });
  $('now').innerHTML = `
    <p class="now-head"><span class="ev-clock">${clock(e.t)}</span>
      <span class="${teamClass(e.team)}"><span class="dot"></span>${teamName(e.team)}</span></p>
    <p class="now-what">${t(EVENT_META[e.type].label)}${e.player ? `, ${t('No.')} ${e.player}` : ''}${e.type === 'shot' ? ` · ${t(shotResult(e))}` : ''}</p>
    ${e.note ? `<p class="now-note">${e.note}</p>` : ''}
    <p class="now-opta">${optaName(e)}</p>`;
}

function updateScore(): void {
  const goals = [...(MATCH.startScore ?? [0, 0])];
  for (const s of SEQUENCES) for (const e of s.events) {
    if (e.outcome === 'goal' && e.t + 1.4 <= state.t) goals[e.team === TEAMS[0].code ? 0 : 1]++;
  }
  const text = `${goals[0]}–${goals[1]}`;
  if ($('score').textContent !== text) $('score').textContent = text;
}

const p = { x: 0, y: 0, visible: false };

// ---- Controls ----------------------------------------------------------------
$('seqs').innerHTML = SEQUENCES.map((s, i) =>
  `<button data-i="${i}"><span class="seq-min">${s.label}</span><span class="seq-title">${s.title}</span></button>`).join('');
$('seqs').addEventListener('click', (ev) => {
  const b = (ev.target as HTMLElement).closest('button');
  if (!b) return;
  loadSequence(Number(b.dataset.i), false);
  setPlaying(true);
  narrator.play(true);
});
$('events').addEventListener('click', (ev) => {
  const b = (ev.target as HTMLElement).closest('button');
  if (!b) return;
  const i = Number(b.dataset.i);
  setPlaying(false);
  narrator.stop();
  state.t = Math.min(seq().end, seq().events[i].t + eventDuration(seq(), i));
});
$('play').addEventListener('click', () => {
  if (state.playing) {
    setPlaying(false);
    narrator.stop();
    return;
  }
  if (state.t >= seq().end - 0.01) state.t = seqStart();
  const fromTop = state.t <= seqStart() + 0.5;
  setPlaying(true);
  narrator.play(fromTop);
});
$('restart').addEventListener('click', () => { state.t = seqStart(); setPlaying(true); narrator.stop(); narrator.play(true); });
scrub.addEventListener('input', () => {
  setPlaying(false);
  narrator.stop();
  state.t = seqStart() + Number(scrub.value) / CLIP.fps;
});
function step(frames: number): void {
  setPlaying(false);
  narrator.stop();
  state.t = Math.max(seqStart(), Math.min(seq().end, state.t + frames / CLIP.fps));
}
$('step-back').addEventListener('click', () => step(-1));
$('step-fwd').addEventListener('click', () => step(1));
window.addEventListener('keydown', (ev) => {
  const el = ev.target as HTMLElement;
  if (el.closest('input, button, summary')) return;
  if (ev.key === ' ') { ev.preventDefault(); $('play').click(); }
  if (ev.key === 'ArrowLeft') step(ev.shiftKey ? -10 : -1);
  if (ev.key === 'ArrowRight') step(ev.shiftKey ? 10 : 1);
  if (ev.key === 'Escape') select(null);
});

// ---- Sidebar tabs, coaching notes, clip slot ------------------------------------
const TABS = ['events', 'notes', 'clip'];
for (const name of TABS) {
  $(`tab-${name}`).addEventListener('click', () => {
    for (const other of TABS) {
      $(`tab-${other}`).setAttribute('aria-selected', String(other === name));
      $(`pane-${other}`).hidden = other !== name;
    }
  });
}

// ---- Coaching notes read aloud on Play ---------------------------------------
const caption = $('caption');
const narrator = new Narrator((index, text) => {
  caption.hidden = !text;
  caption.textContent = text;
  document.querySelectorAll<HTMLElement>('#notes li').forEach((li, j) =>
    li.classList.toggle('speaking', j === index));
});
const voiceBtn = $('voice');
function setVoice(on: boolean): void {
  narrator.setEnabled(on);
  voiceBtn.setAttribute('aria-pressed', String(on));
  voiceBtn.setAttribute('aria-label', on ? t('Voice notes on') : t('Voice notes off'));
  voiceBtn.innerHTML = `<i data-lucide="${on ? 'volume-2' : 'volume-x'}"></i>`;
  icons();
  try { localStorage.setItem('pitch-voice', on ? '1' : '0'); } catch { /* storage unavailable */ }
  if (on && state.playing) narrator.play(false);
}
/** Tell the viewer which voice their device is using; voices can load after the page. */
function describeVoice(): void {
  const d = narrator.describeVoice();
  if (!d) return;
  $('voice-help').textContent = LANG !== 'en' ? t('Read aloud when you press Play. Turn the voice off with the speaker button.')
    : d.african
    ? `Read aloud in a ${d.label} voice when you press Play.`
    : `Read aloud when you press Play. This device has no Kenyan or other African English voice, so it is using ${d.label}. Microsoft Edge on a computer includes Kenyan English voices.`;
}
if (narrator.supported) {
  describeVoice();
  speechSynthesis.addEventListener?.('voiceschanged', describeVoice);
  let saved = '1';
  try { saved = localStorage.getItem('pitch-voice') ?? '1'; } catch { /* storage unavailable */ }
  setVoice(saved !== '0');
  voiceBtn.addEventListener('click', () => setVoice(!narrator.enabled));
} else {
  voiceBtn.hidden = true;
  $('voice-help').textContent = t('This browser cannot read the notes aloud.');
}

const coach = $<HTMLTextAreaElement>('coach-notes');
const noteKey = () => `pitch-notes:${seq().id}`;
function renderNotes(): void {
  $('notes').innerHTML = seq().notes.map((n) =>
    `<li>${n}</li>`).join('');
  let saved = '';
  try { saved = localStorage.getItem(noteKey()) ?? ''; } catch { /* storage unavailable */ }
  coach.value = saved;
}
coach.addEventListener('input', () => {
  let ok = true;
  try { localStorage.setItem(noteKey(), coach.value); } catch { ok = false; }
  $('notes-status').textContent = ok
    ? t('Saved in this browser only. Not shared with other viewers.')
    : t('This browser is not allowing saved notes. Copy your text before closing.');
});

// ---- Footage: key frames (public edition) or the match clip (client edition) ----------
/** Key frames embedded by the build: per sequence id, three JPEGs (build-up, strike, ball in the net). */
const KEY_FRAMES: Record<string, string[]> = JSON.parse(document.getElementById('key-frames')?.textContent || '{}');
const PUBLIC = Object.keys(KEY_FRAMES).length > 0 || !CLIP.src;
if (PUBLIC) {
  $('tab-clip').textContent = t('Key frames');
  $('pane-clip').innerHTML = `<div class="frames">${SEQUENCES.filter((s) => KEY_FRAMES[s.id]).map((s) => `
    <figure><figcaption>${s.label} · ${s.title}</figcaption><div class="row">${KEY_FRAMES[s.id].map((src, j) =>
      `<img src="${src}" alt="${t(['Build-up', 'Strike', 'Ball in the net'][j] ?? 'Key frame')}, ${s.title}" loading="lazy">`).join('')}</div></figure>`).join('')}
    <p class="frames-credit">${t('Key frames: match broadcast, used for match analysis with the permission of the rights holder.')}</p></div>`;
  if (!Object.keys(KEY_FRAMES).length) $('tab-clip').hidden = true;
}
const video = (document.getElementById('clip') ?? document.createElement('video')) as HTMLVideoElement;
let clipLoaded = false;
const clipStatus = (text: string) => { $('clip-status').textContent = text; };

/** Attach a clip source; report whether it plays and whether its length matches the tags. */
function useClip(src: string, name: string, onFail: () => void): void {
  clipLoaded = false;
  const ok = () => {
    video.removeEventListener('error', bad);
    clipLoaded = true;
    $('clip-empty').hidden = true;
    const expected = CLIP.frames / CLIP.fps;
    clipStatus(Math.abs(video.duration - expected) < 2
      ? `${name} loaded. It follows the timeline.`
      : `${name} loaded, but it runs ${Math.round(video.duration)} s and the tags were made on a ${Math.round(expected)} s clip, so it will not line up.`);
    syncClip();
  };
  const bad = () => { video.removeEventListener('loadedmetadata', ok); onFail(); };
  video.addEventListener('loadedmetadata', ok, { once: true });
  video.addEventListener('error', bad, { once: true });
  video.src = src;
}

/**
 * iPhones (Low Power Mode, mobile data) fetch nothing from a video until it is asked to play, and
 * may refuse that until the viewer touches the page. Ask now, and again on each touch until it loads.
 */
function wakeClip(): void {
  if (clipLoaded) { stopWaking(); return; }
  if (!video.getAttribute('src')) return;
  void video.play().then(() => { if (!state.playing) video.pause(); }).catch(() => {});
}
function stopWaking(): void {
  for (const type of ['touchend', 'click', 'keydown']) document.removeEventListener(type, wakeClip, true);
}

document.getElementById('clip-file')?.addEventListener('change', (ev) => {
  const file = (ev.target as HTMLInputElement).files?.[0];
  if (!file) return;
  useClip(URL.createObjectURL(file), file.name,
    () => clipStatus('That file could not be played here. Try an MP4 (H.264).'));
});

// Published with the page (GitHub Pages): fetch the clip from its own URL next to index.html.
// Anywhere it is missing (a downloaded copy, an embed), the device picker stays as the fallback.
if (!PUBLIC && CLIP.src && location.protocol.startsWith('http')) {
  // No upload button while the published clip is on its way: it reads as a request to upload.
  $('clip-pick').hidden = true;
  $('clip-empty').textContent = 'The match clip is loading. Nothing to upload.';
  clipStatus('Loading the match clip… If it has not appeared in a few seconds, press Play.');
  for (const type of ['touchend', 'click', 'keydown']) document.addEventListener(type, wakeClip, true);
  useClip(new URL(CLIP.src, location.href).href, 'Match clip', () => {
    stopWaking();
    video.removeAttribute('src'); video.load();
    $('clip-pick').hidden = false;
    $('clip-empty').textContent = 'Load the match clip to watch it alongside the 3D pitch.';
    clipStatus('The match clip is not online with this copy of the page. Load it from your device and it plays in step with the timeline, frame for frame.');
  });
  wakeClip();
}

/** Keep the clip on the same frame as the timeline. */
function syncClip(): void {
  if (!clipLoaded) return;
  const target = Math.max(0, state.t + seq().videoOffset);
  if (state.playing) {
    video.playbackRate = state.speed;
    if (video.paused) { video.currentTime = target; void video.play().catch(() => {}); }
    else if (Math.abs(video.currentTime - target) > 0.35) video.currentTime = target;
  } else {
    if (!video.paused) video.pause();
    if (Math.abs(video.currentTime - target) > 1 / CLIP.fps) video.currentTime = target;
  }
}

// ---- Click to inspect -----------------------------------------------------------
const card = $('card');
const m1 = (v: number) => v.toFixed(1);
function select(hit: { index: number; at: Vector3 } | null): void {
  state.selected = hit;
  layer.select(hit ? hit.index : null);
  card.hidden = !hit;
  if (!hit) return;
  const e = seq().events[hit.index];
  const from = `${m1(e.from[0])}, ${m1(e.from[1])} m · ${t('zone')} ${zoneName(e.from[0], e.from[1])}`;
  const rows: [string, string][] = [[t('Start'), from]];
  if (e.to) {
    rows.push([t('End'), `${m1(e.to[0])}, ${m1(e.to[1])} m · ${t('zone')} ${zoneName(e.to[0], e.to[1])}`]);
    rows.push([t('Distance'), `${m1(Math.hypot(e.to[0] - e.from[0], e.to[1] - e.from[1]))} m`]);
  }
  const g = shotXG(e), d = deltaXT(e);
  if (g !== null) rows.push([t('Shot quality'), `${g.toFixed(2)} xG${e.xg !== undefined ? ` (${t('fixed value')})` : ''}`]);
  else if (e.to) {
    const a = xT(e.from[0], e.from[1], e.team), b = xT(e.to[0], e.to[1], e.team);
    rows.push([t('Threat'), `${a.toFixed(3)} → ${b.toFixed(3)}${d !== null ? ` (${signed(d)})` : `, ${t('not credited')}`}`]);
  } else rows.push([t('Threat here'), `${xT(e.from[0], e.from[1], e.team).toFixed(3)} xT`]);
  const px = hit.at.x + PITCH.length / 2, py = PITCH.width / 2 - hit.at.z;
  rows.push([t('Clicked point'), `${m1(px)}, ${m1(py)} m${hit.at.y > 0.9 ? ` · ${m1(hit.at.y)} m ${t('up')}` : ''}`]);
  rows.push([t('Clip frame'), `${Math.round((e.t + seq().videoOffset) * CLIP.fps).toLocaleString(LOCALE)}`]);
  const pr = e.pressure;
  const level = pr ? pressureLevel(pr) : null;
  card.innerHTML = `
    <header><span class="ev-clock">${clock(e.t)}</span>
      <span class="${teamClass(e.team)}"><span class="dot"></span>${teamName(e.team)}</span>
      <button class="card-close" id="card-close" aria-label="${t('Close')}"><i data-lucide="x"></i></button></header>
    <h2>${t(EVENT_META[e.type].label)}${e.player ? `, ${t('No.')} ${e.player}` : ''}${e.type === 'shot' ? ` · ${t(shotResult(e))}` : ''}</h2>
    <dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
    <div class="pressure ${level ?? 'none'}">
      <p class="p-head">${t('Pressure on the ball')}${level ? `<b>${t(level)}</b>` : ''}</p>
      <p>${pr
        ? t(pr.within5 === 1 ? '{n} opponent within 5 m, nearest about {d} m. Read from the frame by eye.' : '{n} opponents within 5 m, nearest about {d} m. Read from the frame by eye.', { n: pr.within5, d: pr.nearest })
        : t('The surrounding players are out of shot at this moment. The ring marks the 5 m zone around the ball.')}</p>
    </div>`;
  icons();
  $('card-close').addEventListener('click', () => select(null));
  document.querySelectorAll<HTMLElement>('#events button').forEach((b, j) =>
    b.classList.toggle('picked', j === hit.index));
}
new Picker(sm, () => layer.pickTargets(), (hit: Intersection | null) => {
  const index = hit?.object.userData.eventIndex as number | undefined;
  const snap = hit?.object.userData.snap as Vector3 | undefined; // player marks report the player's own position
  select(hit && index !== undefined ? { index, at: (snap ?? hit.point).clone() } : null);
});
const view = $('view');
function placeCard(): void {
  if (!state.selected) return;
  sm.project(state.selected.at, p);
  const x = Math.max(8, Math.min(view.clientWidth - card.offsetWidth - 8, p.x + 18));
  const y = Math.max(8, Math.min(view.clientHeight - card.offsetHeight - 8, p.y - card.offsetHeight - 14));
  card.style.transform = `translate(${x.toFixed(0)}px, ${y.toFixed(0)}px)`;
}
$('speed').addEventListener('click', () => {
  state.speed = state.speed === 1 ? 2 : state.speed === 2 ? 0.5 : 1;
  $('speed').textContent = `${state.speed === 0.5 ? '½' : state.speed}×`;
});
$('threat').addEventListener('click', () => {
  state.threatAuto = false;
  // Home team, away team, off
  setThreat(state.threat === TEAMS[0].code ? TEAMS[1].code : state.threat === TEAMS[1].code ? 'off' : TEAMS[0].code);
});
$('toggle-labels').addEventListener('click', (ev) => {
  state.labels = !state.labels;
  (ev.currentTarget as HTMLElement).setAttribute('aria-pressed', String(state.labels));
});
$('toggle-grid').addEventListener('click', (ev) => {
  pitch.zoneGrid.visible = !pitch.zoneGrid.visible;
  (ev.currentTarget as HTMLElement).setAttribute('aria-pressed', String(pitch.zoneGrid.visible));
});
document.querySelectorAll<HTMLElement>('[data-view]').forEach((b) =>
  b.addEventListener('click', () => {
    sm.setView(b.dataset.view as ViewName);
    document.querySelectorAll('[data-view]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
  }));
sm.controls.addEventListener('start', () => document.querySelector('.hint')?.classList.add('gone'));

if (MATCH.video && !REEL) {
  const a = document.createElement('a');
  a.className = 'watch';
  a.href = MATCH.video;
  a.innerHTML = `<i data-lucide="play"></i><span>${t('Watch the video')}</span>`;
  document.querySelector('.bar .match')?.appendChild(a);
}

const eventCount = SEQUENCES.reduce((n, s) => n + s.events.length, 0);
$('source').innerHTML = `
  <div><dt>${t('Match')}</dt><dd>${MATCH.competition}${MATCH.played ? `, ${MATCH.played}` : ''}. ${MATCH.resultNote ?? `${MATCH.home} ${MATCH.result} ${MATCH.away}.`}</dd></div>${CLIP_TIME ? `
  <div><dt>${t('Timing')}</dt><dd>${t('The footage has no match clock or scoreboard, so every time on this page is minutes and seconds into the clip, not the match minute.')}</dd></div>` : ''}
  <div><dt>${t('Footage')}</dt><dd>${MATCH.footage.kind}, ${MATCH.window}. ${MATCH.footage.rights}</dd></div>
  <div><dt>${t('Data')}</dt><dd>${t('Tagged by eye: we tagged {n} events across {s} sequences on a 105 × 68 m pitch.', { n: eventCount, s: SEQUENCES.length })} ${MATCH.footage.method}</dd></div>
  <div><dt>${t('Threat and xG')}</dt><dd>${t('The threat surface shows how likely possession in each area is to lead to a goal, rising toward the penalty box, and lifts where the selected team built threat in the sequence on screen. Shot quality (xG) comes from shot distance and goal angle.')}</dd></div>
  <div><dt>${t('Next')}</dt><dd>${t('Full-match footage lets us extend this to every possession and every player on the pitch.')}</dd></div>`;

// ---- Frame loop -----------------------------------------------------------------
/**
 * Intensity points for the shader: where the selected team moved or struck the ball
 * in this sequence, weighted by the threat gained, fading in as playback reaches them.
 */
const context: number[] = [];
function contextPoints(): number[] {
  context.length = 0;
  if (state.threat === 'off') return context;
  seq().events.forEach((e, i) => {
    if (e.team !== state.threat) return;
    const k = Math.max(0, Math.min(1, (state.t - e.t) / eventDuration(seq(), i)));
    if (k <= 0) return;
    const g = shotXG(e), d = deltaXT(e);
    const weight = g !== null ? 0.35 + g
      : d !== null ? 0.12 + Math.max(0, d) * 4
      : e.outcome === 'won' ? 0.15 : 0.05;
    const at = e.to && e.outcome !== 'incomplete' && e.outcome !== 'lost' && g === null ? e.to : e.from;
    context.push(at[0], at[1], Math.min(1, weight) * k);
  });
  return context;
}
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function place(el: HTMLElement, at: Vector3, show: boolean): void {
  sm.project(at, p);
  const on = show && p.visible;
  el.hidden = !on;
  if (on) el.style.transform = `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px) translate(-50%, -50%)`;
}

sm.onFrame((dt, elapsed) => {
  if (state.playing) {
    state.t += dt * state.speed;
    if (state.t >= seq().end) { state.t = seq().end; setPlaying(false); }
  }
  const active = layer.update(state.t, elapsed, sm.camera);
  threat.setPoints(contextPoints());
  if (!still) threat.setTime(elapsed);
  if (active !== state.active) showActive(active);
  updateScore();

  const f = String(Math.round((state.t - seqStart()) * CLIP.fps));
  if (scrub.value !== f) scrub.value = f;
  const label = `${CLIP_TIME ? t('clip') + ' ' : ''}${clock(Math.max(state.t, seq().events[0].t))}`;
  if ($('clock').textContent !== label) $('clock').textContent = label;
  const frame = `${t('frame')} ${clipFrame().toLocaleString(LOCALE)}`;
  if ($('frame').textContent !== frame) $('frame').textContent = frame;
  if (state.selected && state.t < seq().events[state.selected.index].t) select(null);
  placeCard();
  syncClip();

  for (const n of notes) place(n.el, n.at, true);
  layer.labels.forEach((l: EventLabel, i) => {
    const el = valueEl(i);
    el.className = `value ${l.kind} ${teamClass(l.event.team)}`;
    if (el.textContent !== l.text) el.textContent = l.text;
    place(el, l.anchor, state.labels && l.reveal > 0.55);
  });
  for (let i = layer.labels.length; i < valuePool.length; i++) valuePool[i].hidden = true;
});

// Open on the sequence the dataset names (the winning goal), fully drawn, so the page reads at rest.
icons();
loadSequence(openingSequence(), true);
sm.start();

// ---- Reel capture hooks (?reel=1 only) ------------------------------------------
if (REEL) {
  sm.controls.enableDamping = false;
  let base: Vector3 | null = null;
  const smooth = (k: number) => { const c = Math.max(0, Math.min(1, k)); return c * c * (3 - 2 * c); };
  Object.assign(window, {
    reel: {
      sequences: SEQUENCES.map((s) => s.id),
      /** Open a sequence at its first frame, paused, with the default camera. */
      load(i: number) {
        loadSequence(i, false); setPlaying(false); narrator.stop(); layer.highlight(null);
        sm.controls.target.set(0, 0, 0); base = null;
      },
      start: () => seqStart(),
      end: () => seq().end,
      /** Put the timeline at match time t (seconds, dataset timebase). */
      set(t: number) { state.t = Math.max(seqStart(), Math.min(seq().end, t)); },
      highlight(i: number | number[] | null) { layer.highlight(i); },
      /**
       * Camera for the reel: k = 0 is the opening view, k = 1 is 42% closer; the view centres on the pitch
       * point 'at' by the share 'follow' (0.7 by default; 1 keeps 'at' in the middle of the frame).
       */
      camera(k: number, at: [number, number], follow = 0.7) {
        if (!base) base = sm.camera.position.clone();
        const e = smooth(k);
        sm.controls.target.set(0, 0, 0).lerp(toWorld(at[0], at[1], 0), Math.max(e, follow > 0.7 ? 1 : 0) * follow);
        sm.camera.position.copy(base).multiplyScalar(1 - 0.42 * e).add(sm.controls.target);
      },
      frame: () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r)))),
    },
  });
}
