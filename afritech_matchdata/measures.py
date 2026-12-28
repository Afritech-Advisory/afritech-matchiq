"""Coach's measures: the coach's own questions, each with a written rule, counted from the key moments.

A measure is one question in the coach's words, a written rule for what counts and what does not, and a
filter over the moments table (the same filters as afritech_matchdata.ask). Ten at most: a short list a
staff will use. Every number is the length of a list of moments, so it can always be opened and watched.

    python -m afritech_matchdata.measures MATCH_DIR --set coach.yaml --past DIR [DIR ...] [--json out.json]
    python -m afritech_matchdata.measures --draft "balls lost in our own half"

What it will not do:
  * count a rule it did not fully understand: a word it does not know stops the draft
  * show 0 when this match has no data for a rule: it says "not in this match's data"
  * call something normal on a small sample: under MIN_MATCHES_FOR_RATE past matches it says how many it has
  * compare measured positions with estimated ones, or matches whose length is not known
  * add measures into one score, for a team or for a player
Format and rules: docs/COACH_MEASURES.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

import yaml

from . import ask
from .dashboard import moments_table
from .quality import LABELS, MIN_MATCHES_FOR_RATE, sure

MAX_MEASURES = 10
WANTS = ("more", "fewer")
KEYS = {"id", "question", "rule", "not_counted", "counts", "out_of", "want"}
FLAGS = ("ball_lost", "arrived", "goal_start", "midfield_line_broken")
LISTS = ("actions", "periods", "cutback", "checked", "set_piece")
NUMBERS = ("jersey", "minute_from", "minute_to", "min_bypassed", "min_defenders_bypassed", "back_line")
REQUIRED = ("id", "question", "rule", "not_counted", "counts")


class MeasureError(ValueError):
    """The set is not ready to be counted; the message says what to put right."""


# ------------------------------------------------------------------ the set

def _check_filter(mid: str, name: str, spec) -> None:
    if not isinstance(spec, dict) or not spec:
        raise MeasureError(f"{mid}: '{name}' needs at least one filter")
    odd = set(spec) - set(ask.FIELDS)
    if odd:
        raise MeasureError(f"{mid}: '{name}' has filters we do not know: {', '.join(sorted(odd))}")
    if "group_by" in spec:
        raise MeasureError(f"{mid}: a measure is one number, so '{name}' cannot be split (group_by)")
    if "min_defenders_bypassed" in spec and not spec.get("back_line"):
        raise MeasureError(f"{mid}: {ask.BACK_QUESTION}")
    for k, v in spec.items():
        whole = isinstance(v, int) and not isinstance(v, bool)
        if k in FLAGS and v is not True:
            raise MeasureError(f"{mid}: {k} can only be true. To count the opposite, say which action to count "
                               "(a pass that lost the ball is ball_lost: true)")
        if k in LISTS and not (isinstance(v, list) and v):
            raise MeasureError(f"{mid}: {k} is a list, for example {k}: [{v if v else '...'}]")
        if k in NUMBERS and not whole:
            raise MeasureError(f"{mid}: {k} is a whole number")
        if k not in FLAGS + LISTS + NUMBERS and not (isinstance(v, str) and v):
            raise MeasureError(f"{mid}: {k} is one word or name")
    if [p for p in spec.get("periods", []) if p not in (1, 2, 3, 4, 5)]:
        raise MeasureError(f"{mid}: periods are 1 to 5")
    vocab = ask.load_vocab()
    allowed = {"actions": set(vocab["actions"]), "phase": set(vocab["phases"]), "zone": set(vocab["zones"]),
               "half": set(vocab["half"]), "control_state": set(vocab["control_state"]),
               "directness": set(vocab["directness"]), "cutback": set(vocab["cutback"]) - {"marker"},
               "checked": set(vocab["checked"]) - {"marker"},
               "set_piece": set(vocab["set_piece"]) - {"any"}}
    for k, ok in allowed.items():
        if k in spec:
            values = spec[k] if isinstance(spec[k], list) else [spec[k]]
            wrong = [str(v) for v in values if v not in ok]
            if wrong:
                raise MeasureError(f"{mid}: {k} cannot be {', '.join(wrong)}; it can be {', '.join(sorted(map(str, ok)))}")


def check_set(data: dict) -> dict:
    """Validate a set ({for, measures}); returns it unchanged or says what to put right."""
    ms = data.get("measures") if isinstance(data, dict) else None
    if not ms:
        raise MeasureError("the set has no measures")
    if not data.get("for"):
        raise MeasureError("say which team the set is for ('for'), so 'we' and 'our' mean something")
    if len(ms) > MAX_MEASURES:
        raise MeasureError(f"{len(ms)} measures: ten at most. Keep the ones the staff will act on this week")
    seen = set()
    for m in ms:
        mid = str(m.get("id") or "a measure with no id")
        gone = [k for k in REQUIRED if not m.get(k)]
        if gone:
            raise MeasureError(f"{mid}: still needs {', '.join(gone)}")
        odd = set(m) - KEYS
        if odd:
            raise MeasureError(f"{mid}: we do not know {', '.join(sorted(odd))}")
        if mid in seen:
            raise MeasureError(f"{mid}: used twice")
        seen.add(mid)
        if m.get("want") is not None and m["want"] not in WANTS:
            raise MeasureError(f"{mid}: 'want' is more or fewer")
        _check_filter(mid, "counts", m["counts"])
        if m.get("out_of") is not None:
            _check_filter(mid, "out_of", m["out_of"])
    return data


def load_set(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return check_set(yaml.safe_load(f))


def draft(question: str, players=(), teams=()) -> dict:
    """A coach's sentence -> the start of a measure. 'ask_back' lists what to settle with the coach first."""
    a = ask.parse(question, players, teams)
    back = [f"What do you mean by “{w}”?" if not w.startswith("(") else w[1:-1].capitalize() for w in a.unknown]
    if a.back_line_unsaid:
        back.append(ask.BACK_QUESTION)
    if not a.spec:
        back.append("Which action should we count?")
    if "group_by" in a.spec:
        back.append("Which side of the split should be the number?")
    back.append("What should not count?")
    back.append("Do you want more of it, or fewer?")
    return {"id": "-".join(ask._norm(question).split()[:5]), "question": question, "rule": None,
            "not_counted": None, "counts": a.spec, "want": None, "read": a.read, "ask_back": back}


# ------------------------------------------------------------------ counting

def _sources(moments: list[dict]) -> set[str]:
    return {LABELS.get(m.get("source"), str(m.get("source"))) for m in moments}


def _count(moments: list[dict], spec: dict, us: str, needs: dict | None = None) -> tuple[list[dict], int, list[str]]:
    """(moments that match in match order, how many matched but were left out for low confidence, what is missing).
    needs: the filter whose data must be there, when it is wider than spec."""
    con = moments_table(moments)
    gone = ask.missing_reads(con, needs or spec, us)
    if gone:
        return [], 0, gone
    by_id = {}
    for m in moments:
        if str(m["id"]) in by_id:
            raise MeasureError(f"two moments share the id {m['id']}: a number would open the wrong clip")
        by_id[str(m["id"])] = {**m, "id": str(m["id"])}
    rows = [by_id[r["id"]] for r in ask.run(con, spec, us)]
    # automatic moments under the confidence line are left out and counted here, never filled in by hand
    keep = [r for r in rows if sure(r)]
    return keep, len(rows) - len(keep), []


def has_clip(m: dict) -> bool:
    return bool(m.get("clip")) and m.get("clip_start") is not None and m.get("clip_end") is not None


def _num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _compare(measure: dict, value: float, share: bool, here: dict, past: list[dict], us: str) -> dict:
    """This match against the same team's own recent matches, by the same rule."""
    used, skipped = [], []
    kinds = _sources(here["moments"])
    for p in past:
        name = p.get("name") or "a match"
        if us not in {m.get("team") for m in p["moments"]}:
            skipped.append(f"{name}: {us} did not play in it")
            continue
        if _sources(p["moments"]) != kinds:
            skipped.append(f"{name}: positions came from a different kind of source")
            continue
        rows, _, gone = _count(p["moments"], measure["counts"], us)
        if gone:
            skipped.append(f"{name}: no data for {', '.join(gone)}")
            continue
        if share:
            base, _, gone = _count(p["moments"], measure["out_of"], us)
            if gone or not base:
                skipped.append(f"{name}: nothing to take the share of")
                continue
            used.append((name, 100 * len(rows) / len(base)))
        elif not p.get("minutes"):
            skipped.append(f"{name}: length not known")
        else:
            used.append((name, 90 * len(rows) / p["minutes"]))
    out = {"n_matches": len(used), "matches": [{"name": n, "value": round(v, 1)} for n, v in used],
           "left_out": skipped, "value": round(value, 1), "unit": "%" if share else "per 90 minutes",
           "low": None, "high": None, "verdict": None}
    unit = "%" if share else ""
    if len(used) < MIN_MATCHES_FOR_RATE:
        out["text"] = ("No earlier match to compare with yet" if not used else
                       f"Only {len(used)} earlier match{'es' if len(used) > 1 else ''} to compare with, "
                       f"so no usual range yet (it needs {MIN_MATCHES_FOR_RATE})")
        return out
    lo, hi = min(v for _, v in used), max(v for _, v in used)
    word = "above" if round(value, 1) > round(hi, 1) else "below" if round(value, 1) < round(lo, 1) else "inside"
    out.update(low=round(lo, 1), high=round(hi, 1), verdict=word)
    if measure.get("want") and word != "inside":
        out["as_wanted"] = (word == "above") == (measure["want"] == "more")
    rng = f"{_num(lo)}{unit}" if round(lo, 1) == round(hi, 1) else f"{_num(lo)}{unit} to {_num(hi)}{unit}"
    out["text"] = (f"{_num(value)}{unit}{'' if share else ' per 90 minutes'}, {word} the range of their last "
                   f"{len(used)} matches ({rng})")
    return out


def answer(measure: dict, moments: list[dict], us: str, minutes: float | None = None,
           past: list[dict] = ()) -> dict:
    """One measure on one match. 'number' is always len(ids): the moments the number opens."""
    rows, low_conf, gone = _count(moments, measure["counts"], us)
    out = {"id": measure["id"], "question": measure["question"], "rule": measure["rule"],
           "not_counted": measure["not_counted"], "want": measure.get("want"),
           "read": ask.read_line(measure["counts"], us=us), "number": None, "ids": [], "with_clip": 0,
           "out_of": None, "other_ids": [], "left_out_low_confidence": low_conf, "not_in_this_data": gone,
           "label": None, "compared": None}
    share = measure.get("out_of") is not None
    if share and not gone:
        base, base_low, gone = _count(moments, measure["out_of"], us)
        out["not_in_this_data"] = gone
    if gone:
        return out
    out.update(number=len(rows), ids=[r["id"] for r in rows], with_clip=sum(map(has_clip, rows)),
               label=" and ".join(sorted(_sources(rows or moments))))
    if share:
        ids = {r["id"] for r in base}
        stray = [i for i in out["ids"] if i not in ids]
        if stray:
            raise MeasureError(f"{measure['id']}: 'counts' must be part of 'out_of'")
        got = set(out["ids"])
        out.update(out_of=len(base), other_ids=[r["id"] for r in base if r["id"] not in got],
                   left_out_low_confidence=base_low)
    if share and out["out_of"]:
        out["compared"] = _compare(measure, 100 * len(rows) / out["out_of"], True, {"moments": moments}, past, us)
    elif not share and minutes:
        out["compared"] = _compare(measure, 90 * len(rows) / minutes, False, {"moments": moments}, past, us)
    elif not share and past:
        out["compared"] = {"n_matches": 0, "verdict": None,
                           "text": "Not compared: the length of this match is not known"}
    return out


def answer_set(data: dict, moments: list[dict], minutes: float | None = None, past: list[dict] = ()) -> list[dict]:
    """Every measure in a set, in the coach's order."""
    check_set(data)
    if data["for"] not in {m.get("team") for m in moments}:
        raise MeasureError(f"{data['for']} is not a team in this match")
    return [answer(m, moments, data["for"], minutes, past) for m in data["measures"]]


# ------------------------------------------------------------------ the same rules for a role a club needs

def _age(born: str, on: str) -> int:
    b, d = dt.date.fromisoformat(born), dt.date.fromisoformat(on)
    return d.year - b.year - ((d.month, d.day) < (b.month, b.day))


def role_evidence(data: dict, matches: list[dict], players: dict[str, dict], on: str) -> dict:
    """The club's own rules read for named players, one line per rule and never a total.

    matches: [{name, moments, minutes_played: {player: minutes}}]; players: {name: {team, born: YYYY-MM-DD}}.
    A missing date of birth stops the job: age decides which protection rules apply. Players under 18 on
    the date `on` are left out here and named in 'under_18', for the under-18 rules to be read first."""
    check_set(data)
    unknown = [n for n, p in players.items() if not p.get("born")]
    if unknown:
        raise MeasureError("find the date of birth first: " + ", ".join(unknown))
    if any((q.get(k) or {}).get("team") not in (None, "us") for q in data["measures"] for k in ("counts", "out_of")):
        raise MeasureError("role evidence counts what the player did: use team: us")
    young = [n for n, p in players.items() if _age(p["born"], on) < 18]
    out = {"for": data["for"], "under_18": young, "players": []}
    for name, p in players.items():
        if name in young:
            continue
        mine = [(m, m.get("minutes_played", {}).get(name)) for m in matches]
        mine = [(m, t) for m, t in mine if t]
        # played, but no moment carries the name: a quiet spell, or the name is written another way there
        silent = [m["name"] for m, _ in mine if not any(x.get("player") == name for x in m["moments"])]
        if len(silent) == len(mine):
            mine = []
        lines = []
        for q in data["measures"]:
            opened, minutes, gone, n, low, base = [], 0, [], 0, 0, 0
            share = q.get("out_of") is not None
            for m, t in mine:
                def only(spec):
                    team = {**spec, "team": p["team"]}
                    return _count(m["moments"], {**team, "player": name}, p["team"], needs=team)
                rows, unsure, miss = only(q["counts"])
                if share and not miss:
                    whole, unsure, miss = only(q["out_of"])
                    if {r["id"] for r in rows} - {r["id"] for r in whole}:
                        raise MeasureError(f"{q['id']}: 'counts' must be part of 'out_of'")
                if miss:
                    gone += [g for g in miss if g not in gone]
                    continue
                n, low, minutes = n + 1, low + unsure, minutes + t
                base += len(whole) if share else 0
                opened += [{"match": m["name"], "id": r["id"], "has_clip": has_clip(r)} for r in rows]
            enough = n >= MIN_MATCHES_FOR_RATE
            lines.append({"id": q["id"], "question": q["question"], "rule": q["rule"],
                          "number": len(opened) if n else None, "moments": opened, "matches": n, "minutes": minutes,
                          "out_of": base if share and n else None,
                          "share": round(100 * len(opened) / base, 1) if share and enough and base else None,
                          "per_90": round(90 * len(opened) / minutes, 2) if enough and not share else None,
                          "left_out_low_confidence": low,
                          "note": None if enough else f"seen in {n} match{'es' if n != 1 else ''}: no rate yet",
                          "not_in_this_data": gone})
        out["players"].append({"name": name, "team": p["team"], "matches": len(mine),
                               "no_moment_with_this_name": silent, "measures": lines})
    return out


# ------------------------------------------------------------------ command line

def load_match(folder: str) -> dict:
    """moments.json and, when there, match.json ({name, minutes, period_video_start_s})."""
    with open(os.path.join(folder, "moments.json"), encoding="utf-8") as f:
        moments = json.load(f)
    meta, path = {}, os.path.join(folder, "match.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
    return {"name": meta.get("name") or os.path.basename(os.path.normpath(folder)), "moments": moments,
            "minutes": meta.get("minutes"), "meta": meta}


def text(results: list[dict]) -> str:
    out = []
    for r in results:
        out.append(r["question"])
        if r["not_in_this_data"]:
            out.append("  Not in this match's data: " + ", ".join(r["not_in_this_data"]))
        else:
            n = f"{r['number']}" + (f" of {r['out_of']}" if r["out_of"] is not None else "")
            out.append(f"  {n}   ({r['with_clip']} with video; {r['label']})")
            if r["compared"]:
                out.append("  " + r["compared"]["text"])
        out.append(f"  Counts: {r['rule']}")
        out.append(f"  Does not count: {r['not_counted']}")
        if r["left_out_low_confidence"]:
            out.append(f"  Left out, too uncertain: {r['left_out_low_confidence']}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.measures", description=__doc__.split("\n\n")[0])
    ap.add_argument("match_dir", nargs="?")
    ap.add_argument("--set", dest="set_path", help="the coach's measures (YAML)")
    ap.add_argument("--past", nargs="*", default=[], help="folders of the same team's earlier matches")
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--draft", help="turn one sentence from the coach into the start of a measure")
    a = ap.parse_args(argv)
    try:
        if a.draft:
            print(yaml.safe_dump(draft(a.draft), sort_keys=False, allow_unicode=True), end="")
            return 0
        if not (a.match_dir and a.set_path):
            ap.error("give a match folder and --set, or --draft")
        here = load_match(a.match_dir)
        res = answer_set(load_set(a.set_path), here["moments"], here["minutes"], [load_match(p) for p in a.past])
    except MeasureError as e:
        print(f"Not counted: {e}", file=sys.stderr)
        return 2
    print(text(res))
    if a.json_path:
        with open(a.json_path, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
