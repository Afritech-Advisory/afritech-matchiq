"""Score automatic or corrected tags against a verified MatchIQ reference (SCORECARD_METHOD.md v1.0).

The same functions score Claude Code's automatic tags (C), Astra's corrected tags (A) and the change
between them. The reference (R) is never edited to fit a machine output.

Reference file (reference.json), written once per match from our verified report:
    match_id, mode ("events" for an event log, "counts" for team and period totals),
    teams        {canonical name: [aliases]}
    events       [{tag_id, video_time_s, period, team, event_type, outcome, jersey, player_name, x, y}]  (events)
    counts       [{metric, team, period: 1H|2H|ET|PEN|ALL, value, source_label}]                     (counts)
    key_moments  [{id, clock, team, event_type, outcome, player_name, score_state, label}]
    verdict      {text, mechanism, team_favoured, decisive_unit}
    shapes       {team: "3-4-2-1"}
"""
from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass, field

from .schema import (ON_TARGET, PERIOD_BUCKET, SOURCE_ASTRA, SOURCE_AUTO, SOURCE_REFERENCE, Tag, clock_s, fnum,
                     read_tags, same_player, same_team, tolerance)

KEY_MOMENT_WINDOW_S = 60.0     # section 3, Match B key moments: within 60 s of match clock
LOCATION_OK_M = 5.0            # section 5.2
MAX_SPEED_MS = 10.5            # section 5.3
OFF_PITCH_M = 2.0
BANDS = ((0.95, "client-ready"), (0.75, "analyst-assist"), (0.0, "not ready"))

COUNT_METRICS = ("shots", "shots_on_target", "corners", "fouls", "offsides", "yellow_cards", "substitutions",
                 "saves", "clearances", "blocked_shots", "touches_opp_box", "penalties_scored", "penalties_saved")


def band(v: float | None, all_key_moments_found: bool = True) -> str:
    if v is None:
        return "not scored"
    for lo, name in BANDS:
        if v >= lo:
            if name == "client-ready" and not all_key_moments_found:
                return "analyst-assist"
            return name
    return "not ready"


# ---------------------------------------------------------------- references

def load_reference(path: str) -> dict:
    ref = json.load(open(path, encoding="utf-8"))
    if ref.get("mode") not in ("events", "counts"):
        raise ValueError(f"{path}: mode must be 'events' or 'counts'")
    ref["_events"] = [_tag_from(d, i) for i, d in enumerate(ref.get("events", []))]
    return ref


def _tag_from(d: dict, i: int) -> Tag:
    p = fnum(d.get("period"))
    return Tag(str(d.get("tag_id", f"r{i}")), fnum(d.get("video_time_s")), int(p) if p is not None else None,
               d.get("team", ""), d.get("event_type", "").lower(), (d.get("outcome") or "").lower(),
               str(d.get("jersey") or ""), d.get("player_name") or "", d.get("match_clock") or "",
               fnum(d.get("x")), fnum(d.get("y")), fnum(d.get("end_x")), fnum(d.get("end_y")))


# ---------------------------------------------------------------- event matching (section 3, Match A)

@dataclass
class TypeScore:
    event_type: str
    n_ref: int
    n_machine: int
    tp: int
    precision: float | None
    recall: float | None
    f1: float | None
    team_accuracy: float | None
    player_accuracy: float | None
    outcome_accuracy: float | None
    median_timing_error_s: float | None
    replay_false_tags: int

    @property
    def band(self) -> str:
        return band(self.f1)


@dataclass
class EventResult:
    by_type: dict[str, TypeScore]
    pairs: list[tuple[Tag, Tag]]                  # (machine, reference) matched on type, team and time
    matched_machine: set[str]
    micro_f1: float | None
    location: dict = field(default_factory=dict)


def _f1(p, r):
    if p is None or r is None or p + r == 0:
        return None if p is None or r is None else 0.0
    return 2 * p * r / (p + r)


def _greedy(machine: list[Tag], ref: list[Tag], etype: str, need_team: bool, aliases) -> list[tuple[Tag, Tag, float]]:
    """Closest in time first; each reference event and each machine tag used at most once."""
    tol = tolerance(etype)
    cand = []
    for m in machine:
        if m.video_time_s is None:
            continue
        for r in ref:
            if r.video_time_s is None:
                continue
            dt = abs(m.video_time_s - r.video_time_s)
            if dt <= tol and (not need_team or same_team(m.team, r.team, aliases)):
                cand.append((dt, m.tag_id, r.tag_id, m, r))
    cand.sort(key=lambda c: (c[0], c[1], c[2]))
    um, ur, out = set(), set(), []
    for dt, mid, rid, m, r in cand:
        if mid in um or rid in ur:
            continue
        um.add(mid)
        ur.add(rid)
        out.append((m, r, dt))
    return out


def _outcome_ok(m: Tag, r: Tag) -> bool | None:
    if not m.outcome or not r.outcome:
        return None
    if m.event_type == "shot":
        return (m.outcome in ON_TARGET) == (r.outcome in ON_TARGET)
    ok = {"success", "complete", "completed", "won", "retained"}
    return (m.outcome in ok) == (r.outcome in ok)


def score_events(machine: list[Tag], ref_events: list[Tag], aliases: dict | None = None,
                 types: list[str] | None = None) -> EventResult:
    live = [t for t in machine if not t.is_replay]
    replays = [t for t in machine if t.is_replay]
    types = types or sorted({t for e in ref_events for t in e.types} | {t for e in live for t in e.types})
    by_type, pairs, matched = {}, [], set()
    tp_all = nm_all = nr_all = 0
    for et in types:
        ms = [t for t in live if et in t.types]
        rs = [t for t in ref_events if et in t.types]
        rp = sum(1 for t in replays if et in t.types)
        nm = len(ms) + rp                       # a tag inside a replay counts as a false tag
        full = _greedy(ms, rs, et, True, aliases)
        loose = _greedy(ms, rs, et, False, aliases)
        tp = len(full)
        prec = tp / nm if nm else None
        rec = tp / len(rs) if rs else None
        team_acc = (sum(1 for m, r, _ in loose if same_team(m.team, r.team, aliases)) / len(loose)) if loose else None
        pl = [same_player(m, r) for m, r, _ in full]
        pl = [x for x in pl if x is not None]
        oc = [_outcome_ok(m, r) for m, r, _ in full]
        oc = [x for x in oc if x is not None]
        by_type[et] = TypeScore(et, len(rs), nm, tp, prec, rec, _f1(prec, rec), team_acc,
                                (sum(pl) / len(pl)) if pl else None, (sum(oc) / len(oc)) if oc else None,
                                statistics.median([d for _, _, d in full]) if full else None, rp)
        for m, r, _ in full:
            pairs.append((m, r))
            matched.add(m.tag_id)
        tp_all, nm_all, nr_all = tp_all + tp, nm_all + nm, nr_all + len(rs)
    p = tp_all / nm_all if nm_all else None
    r = tp_all / nr_all if nr_all else None
    res = EventResult(by_type, pairs, matched, _f1(p, r))
    res.location = location_check(pairs)
    return res


def opta_to_m(x, y):
    return x * 1.05, y * 0.68


def location_check(pairs) -> dict:
    """Section 5.2: metres between machine and reference event locations (Opta grid to 105 x 68)."""
    d = []
    for m, r in pairs:
        if None in (m.x, m.y, r.x, r.y):
            continue
        (ax, ay), (bx, by) = opta_to_m(m.x, m.y), opta_to_m(r.x, r.y)
        d.append(math.hypot(ax - bx, ay - by))
    if not d:
        return {"n": 0, "median_m": None, "share_within_5m": None}
    return {"n": len(d), "median_m": round(statistics.median(d), 2),
            "share_within_5m": round(sum(1 for x in d if x <= LOCATION_OK_M) / len(d), 3)}


# ---------------------------------------------------------------- counts (section 3, Match B)

def _bucket(t: Tag) -> str | None:
    return PERIOD_BUCKET.get(t.period) if t.period is not None else None


def _in_opp_box(t: Tag) -> bool:
    return t.x is not None and t.y is not None and t.x >= 83.0 and 21.1 <= t.y <= 78.9


def machine_counts(tags: list[Tag], teams: list[str], aliases=None) -> dict:
    """{(metric, team, bucket): value} from tags, replays left out. Buckets 1H, 2H, ET, PEN and ALL."""
    out: dict = {}

    def add(metric, team, b):
        for key in ((metric, team, b), (metric, team, "ALL")):
            out[key] = out.get(key, 0) + 1

    opp = {t: [o for o in teams if o != t] for t in teams}
    for t in tags:
        if t.is_replay:
            continue
        team = next((x for x in teams if same_team(t.team, x, aliases)), None)
        b = _bucket(t)
        if team is None or b is None:
            continue
        e, o = t.event_type, t.outcome
        if e == "shot" and b != "PEN":
            add("shots", team, b)
            if o in ON_TARGET:
                add("shots_on_target", team, b)
            if o == "blocked":
                add("blocked_shots", team, b)
            if o == "saved":
                for other in opp[team]:
                    add("saves", other, b)
        simple = {"corner": "corners", "foul": "fouls", "offside": "offsides", "yellow_card": "yellow_cards",
                  "substitution": "substitutions", "clearance": "clearances"}
        if e in simple:
            add(simple[e], team, b)
        if e == "penalty" and b == "PEN":
            if o == "scored":
                add("penalties_scored", team, b)
            elif o == "saved":
                for other in opp[team]:
                    add("penalties_saved", other, b)
        if e in ("touch_in_box", "reception", "carry", "shot", "pass") and _in_opp_box(t) and b != "PEN":
            add("touches_opp_box", team, b)
    return out


def agreement(machine: float, reference: float) -> float:
    return max(0.0, 1.0 - abs(machine - reference) / max(reference, 1.0))


def score_counts(tags: list[Tag], ref: dict, covered: set[str] | None = None) -> list[dict]:
    """One row per reference count: machine value, agreement, band. Periods outside `covered` are not scored."""
    teams = list(ref.get("teams", {}).keys())
    mc = machine_counts(tags, teams, ref.get("teams"))
    rows = []
    for c in ref.get("counts", []):
        b = c["period"]
        if covered is not None and b != "ALL" and b not in covered:
            rows.append({**c, "machine": None, "agreement": None, "band": "not scored (no footage)"})
            continue
        if covered is not None and b == "ALL" and not {"1H", "2H", "ET"} <= covered:
            rows.append({**c, "machine": None, "agreement": None, "band": "not scored (no footage)"})
            continue
        m = mc.get((c["metric"], c["team"], b), 0)
        a = agreement(m, float(c["value"]))
        rows.append({**c, "machine": m, "agreement": round(a, 3), "band": band(a)})
    return rows


# ---------------------------------------------------------------- key moments and story (section 4)

def _moment_hit(t: Tag, km: dict, aliases) -> bool:
    if t.is_replay or t.clock_s is None:
        return False
    if km["event_type"] not in t.types:
        return False
    if km.get("outcome") and t.outcome and km["outcome"] != t.outcome:
        return False
    if not same_team(t.team, km["team"], aliases):
        return False
    if km.get("player_name") and t.player_name:
        if km["player_name"].split()[-1].casefold() != t.player_name.split()[-1].casefold():
            return False
    return abs(t.clock_s - clock_s(km["clock"])) <= KEY_MOMENT_WINDOW_S


def key_moments(tags: list[Tag], ref: dict, timeline: list[dict] | None = None) -> dict:
    """Recall of the reference key moments, timing error, order and score state (timeline recall)."""
    aliases = ref.get("teams")
    kms = ref.get("key_moments", [])
    found, used = [], set()
    for km in kms:
        hits = [t for t in tags if t.tag_id not in used and _moment_hit(t, km, aliases)]
        if hits:
            best = min(hits, key=lambda t: abs(t.clock_s - clock_s(km["clock"])))
            used.add(best.tag_id)
            found.append((km, best))
    n = len(kms)
    errs = [abs(t.clock_s - clock_s(km["clock"])) for km, t in found]
    # order: longest run of found moments whose machine times rise in reference order
    seq = [t.clock_s for _, t in found]
    lis = _lis(seq)
    state_ok = None
    if timeline is not None and found:
        by_tag = {r.get("tag_id"): r for r in timeline}
        checks = [by_tag[t.tag_id].get("score_state") == km.get("score_state")
                  for km, t in found if t.tag_id in by_tag and km.get("score_state")]
        state_ok = (sum(checks) / len(checks)) if checks else None
    return {"n": n, "found": len(found), "recall": (len(found) / n) if n else None,
            "median_clock_error_s": statistics.median(errs) if errs else None,
            "in_order_share": (lis / len(found)) if found else None, "score_state_share": state_ok,
            "found_ids": [km["id"] for km, _ in found], "missed_ids": [km["id"] for km in kms
                                                                      if km["id"] not in {k["id"] for k, _ in found}]}


def _lis(seq):
    import bisect
    tails = []
    for v in seq:
        i = bisect.bisect_left(tails, v)
        tails[i:i + 1] = [v]
    return len(tails)


def verdict_agreement(machine: dict | None, reference: dict | None) -> dict:
    """Three yes/no checks (section 4). Both verdicts are printed in full beside the score."""
    if not machine or not reference:
        return {"score": None, "checks": {}, "machine_text": (machine or {}).get("text"),
                "reference_text": (reference or {}).get("text")}
    checks = {}
    for k in ("mechanism", "team_favoured", "decisive_unit"):
        a, b = (machine.get(k) or "").strip().casefold(), (reference.get(k) or "").strip().casefold()
        checks[k] = bool(a) and a == b
    return {"score": sum(checks.values()), "checks": checks, "machine_text": machine.get("text"),
            "reference_text": reference.get("text")}


# ---------------------------------------------------------------- positions (section 5)

def plausibility(keyframes: list) -> dict:
    """Section 5.3 on KeyFrames (afritech 105 x 68 metres, goal attacked at x = 105)."""
    too_many = off = gk = 0
    for kf in keyframes:
        teams = {}
        for p in kf.players:
            teams[p.team] = teams.get(p.team, 0) + 1
            if p.x < -OFF_PITCH_M or p.x > 105 + OFF_PITCH_M or p.y < -OFF_PITCH_M or p.y > 68 + OFF_PITCH_M:
                off += 1
            if p.role == "GK" and kf.ball is not None:
                own_goal_x = 0.0 if p.team == kf.team_in_possession else 105.0
                ball_far_third = abs(kf.ball.x - own_goal_x) > 70.0
                if ball_far_third and abs(p.x - own_goal_x) > 52.5:
                    gk += 1
        too_many += sum(1 for n in teams.values() if n > 11)
    fast = 0
    by_track: dict = {}
    for kf in keyframes:
        if kf.video_time_s is None:
            continue
        for p in kf.players:
            if p.name:
                by_track.setdefault((p.team, p.name), []).append((kf.video_time_s, p.x, p.y))
    for pts in by_track.values():
        pts.sort()
        for (t0, x0, y0), (t1, x1, y1) in zip(pts, pts[1:]):
            dt = t1 - t0
            if 0.4 <= dt <= 0.6 and math.hypot(x1 - x0, y1 - y0) / dt > MAX_SPEED_MS:
                fast += 1
    return {"frames": len(keyframes), "teams_over_11": too_many, "players_off_pitch": off,
            "speed_over_10_5": fast, "goalkeeper_out_of_half": gk,
            "pass": too_many == 0 and off == 0 and fast == 0 and gk == 0}


def shape_lines(shape: str) -> int:
    return len([p for p in shape.split("-") if p.strip()])


def shape_check(keyframes: list, team: str, published: str, min_frames: int = 10, gap_m: float = 6.0) -> dict:
    """Section 5.4: average positions of the team's tracked players; lines = gaps over gap_m in depth.
    Yes/no only with at least min_frames frames and 10 tracked players; else 'not enough frames'."""
    sums: dict = {}
    n_frames = 0
    for kf in keyframes:
        ps = [p for p in kf.players if p.team == team and p.name and p.role != "GK"]
        if not ps:
            continue
        n_frames += 1
        for p in ps:
            s = sums.setdefault(p.name, [0.0, 0.0, 0])
            s[0] += p.x
            s[1] += p.y
            s[2] += 1
    avg = sorted(s[0] / s[2] for s in sums.values() if s[2] >= min_frames)
    if n_frames < min_frames or len(avg) < 10:
        return {"team": team, "published": published, "result": "not enough frames", "frames": n_frames,
                "players": len(avg)}
    lines = 1 + sum(1 for a, b in zip(avg, avg[1:]) if b - a > gap_m)
    return {"team": team, "published": published, "lines_found": lines, "lines_published": shape_lines(published),
            "result": "yes" if lines == shape_lines(published) else "no", "frames": n_frames, "players": len(avg)}


# ---------------------------------------------------------------- Astra's corrections (section 6)

def classify_corrections(original: list[Tag], corrected: list[Tag], log: list[dict], ref: dict) -> dict:
    """Fixed / Broke / Neutral / New right / New wrong per correction row, plus missed errors."""
    aliases = ref.get("teams")
    by_id_c = {t.tag_id: t for t in original}
    by_id_a = {t.tag_id: t for t in corrected}
    rows, counts = [], {"fixed": 0, "broke": 0, "neutral": 0, "new right": 0, "new wrong": 0}
    if ref["mode"] == "events":
        rc = score_events(original, ref["_events"], aliases)
        ra = score_events(corrected, ref["_events"], aliases)
        right_c, right_a = rc.matched_machine, ra.matched_machine
        for row in log:
            tid = (row.get("tag_id") or "").strip()
            if tid.upper() == "NEW" or tid not in by_id_c:
                new_id = (row.get("new_value") or "").strip() if tid.upper() == "NEW" else tid
                cls = "new right" if new_id in right_a else "new wrong"
            else:
                was, now = tid in right_c, tid in right_a
                cls = "fixed" if (not was and now) else "broke" if (was and not now) else "neutral"
            counts[cls] += 1
            rows.append({**row, "class": cls})
        touched = {(r.get("tag_id") or "").strip() for r in log}
        missed = [t.tag_id for t in original if t.tag_id not in right_c and t.tag_id not in touched]
        effect = {"f1_before": rc.micro_f1, "f1_after": ra.micro_f1,
                  "f1_change": (ra.micro_f1 - rc.micro_f1) if None not in (ra.micro_f1, rc.micro_f1) else None}
    else:
        base = {(r["metric"], r["team"], r["period"]): r["agreement"] for r in score_counts(original, ref)}
        for row in log:
            tid = (row.get("tag_id") or "").strip()
            trial = [t for t in original if t.tag_id != tid]
            if tid in by_id_a:
                trial.append(by_id_a[tid])
            elif tid.upper() == "NEW":
                nid = (row.get("new_value") or "").strip()
                if nid in by_id_a:
                    trial.append(by_id_a[nid])
            after = {(r["metric"], r["team"], r["period"]): r["agreement"] for r in score_counts(trial, ref)}
            delta = sum((after[k] or 0) - (base[k] or 0) for k in base)
            if tid.upper() == "NEW":
                cls = "new right" if delta > 0 else "new wrong"
            else:
                cls = "fixed" if delta > 1e-9 else "broke" if delta < -1e-9 else "neutral"
            counts[cls] += 1
            rows.append({**row, "class": cls, "agreement_change": round(delta, 3)})
        missed = []   # the reference holds totals, not events: untouched wrong tags cannot be named
        ca = [r["agreement"] for r in score_counts(original, ref) if r["agreement"] is not None]
        aa = [r["agreement"] for r in score_counts(corrected, ref) if r["agreement"] is not None]
        effect = {"mean_agreement_before": statistics.mean(ca) if ca else None,
                  "mean_agreement_after": statistics.mean(aa) if aa else None}
    weight = {"broke": 0, "fixed": 1, "new right": 2, "new wrong": 3, "neutral": 4}
    top = sorted(rows, key=lambda r: (weight[r["class"]], -abs(r.get("agreement_change", 0))))[:5]
    return {"counts": counts, "rows": rows, "missed_errors": len(missed), "missed_ids": missed[:50],
            "effect": effect, "top5": top}


# ---------------------------------------------------------------- verified numbers (section 7)

def verified_numbers(corrected: list[Tag], ref: dict, covered: set[str] | None = None) -> list[dict]:
    rows = []
    if ref["mode"] == "counts":
        for r in score_counts(corrected, ref, covered):
            if r["machine"] is not None and float(r["machine"]) == float(r["value"]):
                rows.append({"metric": r["metric"], "team": r["team"], "period": r["period"], "value": r["value"],
                             "source_label": SOURCE_ASTRA, "machine_matched": "yes"})
            else:
                rows.append({"metric": r["metric"], "team": r["team"], "period": r["period"], "value": r["value"],
                             "source_label": r.get("source_label") or SOURCE_REFERENCE, "machine_matched": "no"})
        return rows
    res = score_events(corrected, ref["_events"], ref.get("teams"))
    teams = list(ref.get("teams", {}).keys())
    for et, ts in sorted(res.by_type.items()):
        for team in teams:
            n_ref = sum(1 for e in ref["_events"] if et in e.types and same_team(e.team, team, ref.get("teams")))
            if n_ref == 0:
                continue
            n_hit = sum(1 for m, r in res.pairs if et in r.types and same_team(r.team, team, ref.get("teams")))
            n_mach = sum(1 for t in corrected if et in t.types and not t.is_replay
                         and same_team(t.team, team, ref.get("teams")))
            ok = n_hit == n_ref == n_mach
            rows.append({"metric": et, "team": team, "period": "ALL", "value": n_ref,
                         "source_label": SOURCE_ASTRA if ok else SOURCE_REFERENCE,
                         "machine_matched": "yes" if ok else "no"})
    return rows


# ---------------------------------------------------------------- whole match

def score_match(tags_path: str, ref_path: str, *, timeline: list[dict] | None = None, story: dict | None = None,
                keyframes: list | None = None, run: dict | None = None) -> dict:
    ref = load_reference(ref_path)
    tags = read_tags(tags_path)
    covered = set(run.get("covered_periods", [])) if run and run.get("covered_periods") is not None else None
    out = {"match_id": ref.get("match_id"), "mode": ref["mode"], "n_tags": len(tags), "covered_periods":
           sorted(covered) if covered is not None else None}
    edited = bool(run and run.get("edited"))
    if edited:
        # Edited footage shows only some minutes: score only reference items those minutes contain.
        reads = run.get("clock_reads") or []
        shown = lambda c: c is not None and any(abs(c - r) <= KEY_MOMENT_WINDOW_S for r in reads)  # noqa: E731
        ref = dict(ref)
        ref["key_moments"] = [k for k in ref.get("key_moments", []) if shown(clock_s(k.get("clock")))]
        ref["_events"] = [e for e in ref["_events"] if shown(e.clock_s)]
        out["edited_footage"] = {"note": run.get("footage_note", ""), "clock_reads": len(reads),
                                 "key_moments_shown": len(ref["key_moments"]), "reference_events_shown":
                                 len(ref["_events"])}
    if ref["mode"] == "events":
        er = score_events(tags, ref["_events"], ref.get("teams"))
        out["events"] = {k: vars(v) | {"band": v.band} for k, v in er.by_type.items()}
        out["micro_f1"] = er.micro_f1
        out["location"] = er.location
    elif edited:
        out["counts"] = {"not_scored": "team totals need the whole match; edited footage shows part of it"}
    else:
        out["counts"] = score_counts(tags, ref, covered)
    out["key_moments"] = key_moments(tags, ref, timeline)
    out["verdict"] = verdict_agreement((story or {}).get("verdict"), ref.get("verdict"))
    if keyframes is not None:
        out["plausibility"] = plausibility(keyframes)
        out["shapes"] = [shape_check(keyframes, t, s) for t, s in ref.get("shapes", {}).items()]
    if run:
        out["registration"] = run.get("registration")
        out["compute"] = run.get("compute")
    return out
