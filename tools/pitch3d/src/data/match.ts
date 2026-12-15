import { setAttacks, xG, xT } from './models';

/** Team code as used in the dataset's "teams" and on every event, for example "KEN". */
export type Team = string;
export type Side = 'left' | 'right';
export interface TeamInfo {
  code: Team;
  /** Short name used in labels ("Kenya"); label is the full header name ("Kenya U23"). */
  name: string;
  label?: string;
  /** Hex colours: ball-path lanes, player disc, disc rim, and the accent used in the interface. */
  lane: string; kit: string; trim: string; accent: string;
  /** Optional ring round the team dot in lists, for a second kit colour. */
  ring?: string;
  /** Goal attacked unless a sequence says otherwise: 'left' is x = 0. */
  attacks: Side;
}
export type EventType =
  | 'throw_in' | 'pass' | 'cross' | 'carry' | 'take_on' | 'shot'
  | 'clearance' | 'recovery' | 'tackle' | 'claim' | 'gk_kick';

export interface MatchEvent {
  /** Match clock, seconds. */
  t: number;
  team: Team;
  type: EventType;
  /** Shirt number where legible in the footage. */
  player?: number;
  from: [number, number];
  to?: [number, number];
  /** Shots: 'goal', 'saved' or 'off_target'. */
  outcome: 'complete' | 'incomplete' | 'goal' | 'saved' | 'off_target' | 'won' | 'lost';
  note?: string;
  /** Fixed shot quality where distance and angle do not apply, for example 0.76 for a penalty. */
  xg?: number;
  /**
   * Opponents around the player on the ball as the action starts,
   * estimated by eye from the frame. Absent where the frame does not show it.
   */
  pressure?: { within5: number; nearest: number };
}

export interface Sequence {
  id: string;
  label: string;
  title: string;
  /** 1 or 2. Only needed for first-half added time, so 45+2 is not shown as 47. Default 2. */
  half?: 1 | 2;
  /** Goal each team attacks in this sequence, where it differs from the team default. */
  attacks?: Record<Team, Side>;
  end: number;
  score: string;
  /** Seconds to add to the match clock to get the time in the source clip. */
  videoOffset: number;
  /** Coaching notes drawn from the tagged events. */
  notes: string[];
  events: MatchEvent[];
}

interface Dataset {
  match: {
    title: string; competition: string; home: string; away: string; result: string; window: string;
    /** Optional date and place, and a sentence to use in place of the plain result line. */
    played?: string; resultNote?: string;
    /** Optional link to the match video page, relative to the analysis page (shown as "Watch the video"). */
    video?: string;
    /** 'clip' when the footage shows no match clock: t is then seconds into the clip. Default 'match'. */
    timebase?: 'match' | 'clip';
    /** Goals scored before the first tagged sequence, home then away (from the claude/south-africa-v-kenya branch). */
    startScore?: [number, number];
    footage: { grade: string; kind: string; rights: string; method: string };
  };
  /** src: clip file next to the published page, loaded over http(s); the device picker is the fallback. */
  clip: { fps: number; frames: number; src?: string };
  /** Home team first. Exactly two. */
  teams: [TeamInfo, TeamInfo];
  /** Id of the sequence shown when the page opens. Default: the last one with a goal. */
  open?: string;
  sequences: Sequence[];
}

/**
 * The dataset is embedded in index.html as <script type="application/json" id="tracking-data">,
 * so the standalone file carries its own data and can be edited without a rebuild.
 * Coordinates are metres: x from the left goal line (0-105), y from the near touchline (0-68).
 */
const DATA: Dataset = JSON.parse(document.getElementById('tracking-data')!.textContent!);
export const MATCH = DATA.match;
export const CLIP = DATA.clip;
export const SEQUENCES = DATA.sequences;
export const TEAMS = DATA.teams;
if (!Array.isArray(TEAMS) || TEAMS.length !== 2) throw new Error('The dataset needs a "teams" list with the home and away team.');
for (const s of SEQUENCES) for (const e of s.events) {
  if (!TEAMS.some((t) => t.code === e.team)) throw new Error(`Event at ${e.t} s uses team "${e.team}", which is not in "teams".`);
}

/** 0 for the home team, 1 for the away team. Drives the t0 / t1 colour classes. */
export const teamIndex = (code: Team): 0 | 1 => (TEAMS[1].code === code ? 1 : 0);
export const teamInfo = (code: Team): TeamInfo => TEAMS[teamIndex(code)];
export const teamClass = (code: Team) => `t${teamIndex(code)}`;
export const hexNumber = (css: string) => parseInt(css.replace('#', ''), 16);

/** Which goal each team attacks in a sequence. */
export function attackSides(seq: Sequence): Record<Team, Side> {
  const out: Record<Team, Side> = {};
  for (const t of TEAMS) out[t.code] = seq.attacks?.[t.code] ?? t.attacks;
  return out;
}
/** Point the threat and xG models at the right goals for this sequence. */
export function useSequenceDirections(seq: Sequence): void {
  setAttacks(attackSides(seq));
}
/** Sequence the page opens on. */
export function openingSequence(): number {
  const named = SEQUENCES.findIndex((s) => s.id === DATA.open);
  if (named >= 0) return named;
  for (let i = SEQUENCES.length - 1; i >= 0; i--) if (SEQUENCES[i].events.some((e) => e.outcome === 'goal')) return i;
  return 0;
}
useSequenceDirections(SEQUENCES[0]);

/** Opta-compatible naming for the event log. Carries are derived, as in Opta feeds. */
export const EVENT_META: Record<EventType, { label: string; opta: string; aerial: number }> = {
  throw_in: { label: 'Throw-in', opta: 'Pass (1), throw-in', aerial: 0.3 },
  pass: { label: 'Pass', opta: 'Pass (1)', aerial: 0.24 },
  cross: { label: 'Cross', opta: 'Pass (1), cross', aerial: 0.32 },
  carry: { label: 'Carry', opta: 'Carry (derived)', aerial: 0 },
  take_on: { label: 'Take-on', opta: 'Take On (3)', aerial: 0 },
  shot: { label: 'Shot', opta: 'Goal (16)', aerial: 0.16 },
  clearance: { label: 'Clearance', opta: 'Clearance (12)', aerial: 0.3 },
  recovery: { label: 'Recovery', opta: 'Ball recovery (49)', aerial: 0 },
  tackle: { label: 'Tackle', opta: 'Tackle (7)', aerial: 0 },
  claim: { label: 'Keeper claim', opta: 'Claim (11)', aerial: 0 },
  gk_kick: { label: 'Keeper kick', opta: 'Pass (1), long ball', aerial: 0.3 },
};

export const clock = (time: number, half: 1 | 2 = 2) => {
  const t = Math.floor(time);
  const base = half === 1 ? 45 : 90;
  return t >= base * 60
    ? `${base}+${Math.floor(t / 60) - base}:${String(t % 60).padStart(2, '0')}`
    : `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
};

/** Threat added by moving the ball, credited only when the action succeeds. */
export function deltaXT(e: MatchEvent): number | null {
  if (!e.to || e.type === 'shot' || e.type === 'clearance') return null;
  if (e.outcome !== 'complete') return null;
  return xT(e.to[0], e.to[1], e.team) - xT(e.from[0], e.from[1], e.team);
}

export function shotXG(e: MatchEvent): number | null {
  if (e.type !== 'shot') return null;
  return e.xg ?? xG(e.from[0], e.from[1], e.team);
}

/** Opta-style name for an event; shots are named by how they ended. */
export function optaName(e: MatchEvent): string {
  if (e.type !== 'shot') return EVENT_META[e.type].opta;
  return e.outcome === 'goal' ? 'Goal (16)' : e.outcome === 'saved' ? 'Attempt saved (15)' : 'Miss (13)';
}
/** Short word shown after a shot. */
export function shotResult(e: MatchEvent): string {
  if (e.type !== 'shot') return '';
  return e.outcome === 'goal' ? 'Goal' : e.outcome === 'saved' ? 'Saved' : 'Off target';
}
/** True when times are seconds into the clip because the footage has no match clock. */
export const CLIP_TIME = DATA.match.timebase === 'clip';

export function eventDuration(seq: Sequence, i: number): number {
  const next = i + 1 < seq.events.length ? seq.events[i + 1].t : seq.end;
  const e = seq.events[i];
  return Math.max(0.8, Math.min(next - e.t, e.type === 'shot' ? 1.4 : 6));
}

export type PressureLevel = 'high' | 'medium' | 'low';
export function pressureLevel(p: NonNullable<MatchEvent['pressure']>): PressureLevel {
  if (p.within5 >= 2 || p.nearest <= 1.5) return 'high';
  return p.within5 === 1 ? 'medium' : 'low';
}

/** 12 x 8 zone name: columns A-L from the left goal line, rows 1-8 from the near touchline. */
export function zoneName(x: number, y: number): string {
  const col = Math.max(0, Math.min(11, Math.floor((x / 105) * 12)));
  const row = Math.max(0, Math.min(7, Math.floor((y / 68) * 8)));
  return `${'ABCDEFGHIJKL'[col]}${row + 1}`;
}
