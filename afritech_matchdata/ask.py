"""Ask your match: a question in plain words -> a filter over the key-moments table, a "How we read your
question" line, and the matching moments with their clip times.

No paid service and no network call: a fixed vocabulary (ask_vocab.yaml) maps words to filters, and a few
patterns read numbers. A word the vocabulary does not know is named in the read line; it is never guessed.

    python -m afritech_matchdata.ask MATCH_DIR "which passes took out 3 or more of their players?" [--us TEAM]
        [--xml out.xml] [--sql]

MATCH_DIR holds moments.json (the key moments of one match, as the worked examples write them) and, for
--xml, period_video_start_s in match.json ({"period_video_start_s": {"1": 451.5, "2": 4082}}).

Patterns read before the vocabulary:
  counts        "3 or more", "3+", "at least 3", "more than 2" (= 3 or more); numbers up to twenty in words
                too. The words after the count say what is counted: opponents (Opponents bypassed) or their
                back three / four / five (their three, four or five deepest outfield opponents). A back
                line, defenders or defence with no number is not guessed: the answer asks how many.
  shirt numbers "#10", "number 10", "shirt 10", "no. 10"
  minutes       "between 60 and 75", "minute 60 to 75", "60-75", "after 80 minutes" / "after the 80th minute",
                "before 30 minutes", "in the 84th minute", "the last 15 minutes" (of normal time, 75-90),
                "the first 20 minutes"
Two values of one field in a question ("patient, and which were direct") split the answer by that field.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field

import yaml

from .quality import sure

HERE = os.path.dirname(__file__)
VOCAB_PATH = os.path.join(HERE, "ask_vocab.yaml")
SAVED_PATH = os.path.join(HERE, "saved_questions.yaml")
SOURCE_LABEL = "Estimated automatically from match video by Afritech Sports"
MIN_PHASE_MOMENTS = 10           # phase_summary hides a team seen in fewer moments than this

NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}

# what a spec filters on, in the order the read line names it
FIELDS = ("actions", "team", "player", "jersey", "periods", "minute_from", "minute_to", "phase", "zone",
          "control_state", "directness", "min_bypassed", "min_defenders_bypassed", "midfield_line_broken",
          "back_line", "cutback", "checked", "goal_start", "ball_lost", "arrived", "set_piece", "half", "group_by")
SET_PIECES = ("free kick", "corner", "throw-in", "penalty")
ACTION_WORDS = {"pass": "passes", "carry": "carries", "reception": "receptions", "shot": "shots", "goal": "goals",
                "ball won": "balls won", "key frame": "key frames"}
BACK_NOUNS = ("back five", "back 5", "back four", "back 4", "back three", "back 3", "back line", "backline",
              "back-line", "defensive line", "last line", "defenders", "defence", "defense", "five deepest",
              "5 deepest", "four deepest", "4 deepest", "three deepest", "3 deepest")
# how many deepest outfield opponents a back-line phrase means; None = the question did not say
BACK_SIZES = {"five": 5, "5": 5, "four": 4, "4": 4, "three": 3, "3": 3}
BACK_COLUMNS = {5: "defenders_bypassed", 4: "back_four_bypassed", 3: "back_three_bypassed"}
BACK_WORDS = {5: "five", 4: "four", 3: "three"}
BACK_QUESTION = ("How many players are in their back line: 3, 4 or 5? Ask again with \"back three\", "
                 "\"back four\" or \"back five\".")


def _back_size(noun: str):
    return next((n for w, n in BACK_SIZES.items() if re.search(rf"\b{w}\b", noun)), None)


def back_column(spec: dict) -> str:
    """The moments column for the back line a spec asks about (five when a saved question does not say)."""
    return BACK_COLUMNS[spec.get("back_line") or 5]
COUNT = (r"(?:(\d+) ?(?:\+|or more|and more|plus|or over)|(?:at least|minimum of) (\d+)|(?:more than|over) (\d+))"
         r"(?: (?:of )?(?:their |the |our )?(" + "|".join(BACK_NOUNS) +
         r"|opponents|opponent|players|player|men|opposition players))?")
GROUP_WORDS = {"directness": "split into patient and direct", "cutback": "split by whether it was taken",
               "checked_before_receiving": "split into checked and not checked",
               "control_state": "split by how much pressure there was"}


@dataclass
class Asked:
    question: str
    spec: dict
    read: str
    unknown: list = field(default_factory=list)
    back_line_unsaid: bool = False   # asked about their back line without saying how many are in it


def load_vocab(path: str = VOCAB_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _norm(text: str) -> str:
    t = text.lower().replace("’", "'").replace("‘", "'").replace("–", "-").replace("—", " ")
    t = re.sub(r"[?!.,;:\"()]", " ", t)
    t = re.sub(r"\b(" + "|".join(NUMBER_WORDS) + r")\b", lambda m: str(NUMBER_WORDS[m.group(1)]), t)
    return re.sub(r"\s+", " ", t).strip()


def _phrases(vocab: dict) -> list[tuple[list[str], str, object]]:
    """(words, field, value) for every phrase, longest first."""
    out = []

    def add(phrases, fld, val):
        for ph in phrases:
            out.append((_norm(str(ph)).split(), fld, val))
    for v, ps in vocab["actions"].items():
        add(ps, "actions", v)
    for v, ps in vocab["teams"].items():
        add(ps, "team", v)
    for v, ps in vocab["periods"].items():
        add(ps, "periods", int(v))
    for v, ps in vocab["phases"].items():
        add(ps, "phase", v)
    for v, ps in vocab["zones"].items():
        add(ps, "zone", v)
    for v, ps in vocab["control_state"].items():
        add(ps, "control_state", v)
    for v, ps in vocab["directness"].items():
        add(ps, "directness", v)
    for v, ps in vocab["cutback"].items():
        add(ps, "cutback", v)
    for v, ps in vocab["checked"].items():
        add(ps, "checked", v)
    for v, ps in vocab["half"].items():
        add(ps, "half", v)
    for v, ps in vocab["set_piece"].items():
        add(ps, "set_piece", v)
    add(vocab["ball_lost"], "ball_lost", True)
    add(vocab["arrived"], "arrived", True)
    add(vocab["bypass"]["verbs"], "bypass", "verb")
    add(vocab["bypass"]["opponents"], "bypass", "opponents")
    for k in ("back five", "back four", "back three", "back line"):
        add(vocab["bypass"][k], "bypass", k)
    add(vocab["bypass"]["midfield line"], "bypass", "midfield line")
    add(vocab["goal_start"], "goal_start", True)
    add(vocab["stopwords"], "stop", None)
    out.sort(key=lambda p: -len(p[0]))
    return out


def _team_key(name: str) -> list[str]:
    drop = {"nk", "fc", "cf", "sc", "ac", "club", "the", "de", "u19", "u17", "2015"}
    return [w for w in _norm(name).split() if w not in drop] or _norm(name).split()


def parse(question: str, players=(), teams=(), vocab: dict | None = None, us: str | None = None) -> Asked:
    """Plain words -> Asked(spec, read line, unknown words). players / teams: names in this match, so a
    question can name them."""
    vocab = vocab or load_vocab()
    text = re.sub(r"\bballs? (we|they) (?:lost|lose|gave away|give away)\b", r"\1 balls lost", _norm(question))
    text = re.sub(r"\bagainst (us|our team|my team)\b", "them", text)
    spec: dict = {}
    seen: dict[str, list] = {}

    def put(fld, val):
        seen.setdefault(fld, [])
        if val not in seen[fld]:
            seen[fld].append(val)

    def cut(m):  # replace a matched pattern by a marker no vocabulary word can match
        nonlocal text
        text = text[:m.start()] + " \x00 " * 1 + text[m.end():]

    # counts: the words after the count say what is counted
    for m in list(re.finditer(COUNT, text))[::-1]:
        if re.match(r" ?(min|mins|minute|minutes)\b", text[m.end():]):
            continue
        n = int(m.group(1) or m.group(2) or (int(m.group(3)) + 1))
        back = (m.group(4) or "") in BACK_NOUNS
        put("min_defenders_bypassed" if back else "min_bypassed", n)
        if back:
            put("back_line", _back_size(m.group(4)))
        text = text[:m.start()] + " \x00 " + text[m.end():]
    m = re.search(r"(?:#|\bshirt number |\bnumber |\bno\.? ?|\bshirt )(\d{1,2})\b", text)
    if m:
        put("jersey", int(m.group(1)))
        cut(m)
    for pat, f in ((r"between (\d+) and (\d+)(?: min\w*)?", lambda a, b: (a, b)),
                   (r"(?:from )?minutes? (\d+) (?:to|and|until) (\d+)", lambda a, b: (a, b)),
                   (r"\b(\d+) ?- ?(\d+)(?: min\w*|')?", lambda a, b: (a, b)),
                   (r"(?:after|from) (?:the )?(\d+)(?:st|nd|rd|th)?(?: min\w*)?", lambda a: (a, None)),
                   (r"(?:before|up to|until) (?:the )?(\d+)(?:st|nd|rd|th)?(?: min\w*)?", lambda a: (None, a)),
                   (r"(?:in )?the (\d+)(?:st|nd|rd|th) min\w*", lambda a: (a, a)),
                   (r"(?:in )?the (?:last|final) (\d+) min\w*", lambda a: (90 - a, 90)),
                   (r"(?:in )?the (?:first|opening) (\d+) min\w*", lambda a: (0, a))):
        m = re.search(pat, text)
        if m:
            lo, hi = f(*(int(g) for g in m.groups()))
            if lo is not None:
                spec["minute_from"] = lo
            if hi is not None:
                spec["minute_to"] = hi
            cut(m)
            break
    toks = text.split()
    names = {}
    for p in players:
        for w in _norm(p).split():
            if len(w) > 2:
                names.setdefault(w, p)
    team_names = {}
    for t in teams:
        for w in _team_key(t):
            team_names.setdefault(w, t)
    phrases = _phrases(vocab)
    unknown, i, theirs, before, third, place = [], 0, False, False, False, False
    while i < len(toks):
        if toks[i] == "\x00":
            i += 1
            continue
        for words, fld, val in phrases:
            if toks[i:i + len(words)] == words:
                # "their shots", "their free kicks": the opponents made them
                # ("their completed passes" too; "their final third" is a place, not who acts)
                if fld in ("actions", "set_piece", "ball_lost", "phase"):
                    place = place or third                      # "their final third passes": whose passes?
                    theirs = theirs or (before and "third" not in words)
                    before = third = False
                elif fld == "zone":
                    before, third = False, before
                elif fld not in ("arrived", "periods", "directness", "control_state"):
                    before = words == ["their"]
                    third = False
                if fld == "bypass":
                    put("bypass", val)
                elif fld == "goal_start":
                    spec["goal_start"] = True
                elif fld in ("ball_lost", "arrived"):
                    spec[fld] = True
                elif fld != "stop":
                    put(fld, val)
                i += len(words)
                break
        else:
            w, before, third = toks[i], False, False
            if w in team_names:
                put("team", team_names[w])
            elif w in names:
                spec["player"] = names[w]
            elif re.fullmatch(r"'?s", w):
                pass
            else:
                unknown.append(w)
            i += 1

    # cutback and head-check value words only count next to their own marker
    for fld in ("cutback", "checked"):
        vals = seen.pop(fld, [])
        if "marker" in vals:
            vals = [v for v in vals if v != "marker"]
            if fld == "cutback":
                spec["cutback"] = vals or ["available", "taken"]
                if len(spec["cutback"]) > 1:
                    spec["group_by"] = "cutback"
            else:
                spec["checked"] = vals or ["yes", "no"]
                if len(spec["checked"]) > 1:
                    spec["group_by"] = "checked_before_receiving"
    if "set_piece" in seen:
        vals = seen.pop("set_piece")
        spec["set_piece"] = list(SET_PIECES) if "any" in vals else [k for k in SET_PIECES if k in vals]
    for fld in ("actions", "periods"):
        if fld in seen:
            vals = seen.pop(fld)
            spec[fld] = sorted(vals) if fld == "periods" else vals
    if spec.get("periods") == [3]:
        spec["periods"] = [3, 4]
    for fld in ("team", "phase", "zone", "half", "control_state", "directness"):
        vals = seen.pop(fld, [])
        if len(vals) == 1:
            spec[fld] = vals[0]
        elif len(vals) > 1 and fld in ("directness", "control_state"):
            spec["group_by"] = fld
        elif len(vals) > 1:
            spec[fld] = vals[0]
            unknown.append(f"(more than one {fld.replace('_', ' ')}: {', '.join(map(str, vals))}; used {vals[0]})")
    for fld in ("min_bypassed", "min_defenders_bypassed", "jersey"):
        if fld in seen:
            spec[fld] = seen.pop(fld)[0]
    byp = seen.pop("bypass", [])
    if "midfield line" in byp:
        spec["midfield_line_broken"] = True
    elif any(b.startswith("back") for b in byp) and "min_defenders_bypassed" not in spec and "verb" in byp:
        spec["min_defenders_bypassed"] = 3
    elif "verb" in byp and "min_bypassed" not in spec and "min_defenders_bypassed" not in spec:
        spec["min_bypassed"] = 1
    # the size of their back line: from the count's own noun, else from a back-line phrase in the question
    unsaid = False
    if "min_defenders_bypassed" in spec:
        sizes = [n for n in seen.pop("back_line", []) if n is not None]
        sizes += [{"back five": 5, "back four": 4, "back three": 3}[b] for b in byp if b in ("back five", "back four", "back three")]
        sizes = list(dict.fromkeys(sizes))
        if len(sizes) == 1:
            spec["back_line"] = sizes[0]
        elif len(sizes) > 1:
            spec["back_line"] = sizes[0]
            unknown.append(f"(more than one back line: {', '.join(map(str, sizes))}; used {sizes[0]})")
        else:
            unsaid = True
            spec["back_line"] = None
    if theirs and "team" not in spec:
        spec["team"] = "them"
    elif theirs and spec.get("set_piece") and spec["team"] == "us":
        unknown.append("(this names both teams, and a moment does not say whose set piece it was: ask about one team, "
                       "such as 'their corners')")
    if place and "team" not in spec:
        unknown.append("(their final third, or passes by them there: say 'by the opponents' or 'by us')")
    # "their players", "their back five", "their midfield line": the actions are ours
    if "team" not in spec and re.search(r"\btheir\b", _norm(question)) and (
            "min_bypassed" in spec or "min_defenders_bypassed" in spec or spec.get("midfield_line_broken")):
        spec["team"] = "us"
    if spec.get("half"):
        # halves are stored from the acting team's side, so whose half it is depends on who the question is about
        q = _norm(question)
        if "team" not in spec and re.search(r"\b(our|their half)\b", q):
            spec["team"] = "us"
        elif "team" not in spec and "their own half" in q:
            spec["team"] = "them"
        if spec.get("team") == "them" and "their half" in q:
            spec["half"] = "own half"
        elif spec.get("team") == "them" and re.search(r"\bour (own )?half\b", q):
            spec["half"] = "opposition half"
        elif spec.get("team") not in (None, "us", "them", us):
            # another team by name: "our half" is the one it attacks, "their half" is its own
            if re.search(r"\bour (own )?half\b", q):
                spec["half"] = "opposition half"
            elif "their half" in q:
                spec["half"] = "own half"
    if spec.get("checked") and "actions" not in spec:
        spec["actions"] = ["reception"]
    spec = {k: spec[k] for k in FIELDS if k in spec}
    return Asked(question, spec, read_line(spec, unknown), unknown, unsaid)


def _team_words(team, us=None, them=None):
    if team == "us":
        return us or "your team"
    if team == "them":
        return them or "the opponents"
    return team


def read_line(spec: dict, unknown=(), us=None, them=None) -> str:
    """The "How we read your question" sentence for a spec."""
    acts = spec.get("actions")
    if not acts:
        head = "Balls lost" if spec.get("ball_lost") else "Moments"
    else:
        words = [ACTION_WORDS.get(a, a + "s") for a in acts]
        head = (", ".join(words[:-1]) + " and " + words[-1]) if len(words) > 1 else words[0]
        head = head[0].upper() + head[1:]
    parts = [head]
    if spec.get("team"):
        parts[0] += f" by {_team_words(spec['team'], us, them)}"
    if spec.get("player"):
        parts.append(f"player {spec['player']}")
    if spec.get("jersey") is not None:
        parts.append(f"shirt number {spec['jersey']}")
    if spec.get("periods"):
        nm = {1: "first half", 2: "second half", 3: "extra time", 4: "extra time", 5: "penalties"}
        ps = list(dict.fromkeys(nm[p] for p in spec["periods"]))
        parts.append(" and ".join(ps))
    lo, hi = spec.get("minute_from"), spec.get("minute_to")
    if lo is not None and hi is not None:
        parts.append(f"minute {lo}" if lo == hi else f"minutes {lo} to {hi}")
    elif lo is not None:
        parts.append(f"from minute {lo}")
    elif hi is not None:
        parts.append(f"up to minute {hi}")
    if spec.get("phase"):
        parts.append(f"in the {spec['phase']} phase")
    if spec.get("zone"):
        parts.append({"box": "ending in the box", "wide": "out wide"}.get(spec["zone"], f"ending in the {spec['zone']}"))
    if spec.get("control_state"):
        parts.append({"under pressure": "with the player under pressure", "in control": "with the player in control",
                      "contested": "with the ball contested"}[spec["control_state"]])
    if spec.get("directness"):
        parts.append(f"in {spec['directness']} attacks")
    if spec.get("min_bypassed") is not None:
        parts.append(f"that took out {spec['min_bypassed']} or more opponents")
    if spec.get("min_defenders_bypassed") is not None:
        if not ("back_line" in spec and spec["back_line"] is None):
            k = BACK_WORDS[spec.get("back_line") or 5]
            parts.append(f"that took out {spec['min_defenders_bypassed']} or more of the opponents' back {k} "
                         f"(their {k} deepest outfield players)")
        else:
            parts.append(f"that took out {spec['min_defenders_bypassed']} or more of the opponents' back line "
                         f"(how many are in it? see below)")
    if spec.get("midfield_line_broken"):
        parts.append("that broke the opponents' midfield line")
    if spec.get("cutback"):
        parts.append("where a cutback was " + " or ".join(spec["cutback"]))
    if spec.get("checked"):
        parts.append("where the receiver's head check before the ball could be read")
    if spec.get("half"):
        parts.append(f"in the {spec['half']}" if spec["half"] != "own half" else "in the team's own half")
    if spec.get("ball_lost") and acts:
        parts.append("that lost the ball")
    if spec.get("set_piece"):
        parts.append("from a set piece" if len(spec["set_piece"]) == len(SET_PIECES)
                     else "from a " + " or ".join(spec["set_piece"]))
    if spec.get("arrived"):
        parts.append("that reached a team-mate")
    if spec.get("goal_start"):
        parts.append("that started a move ending in a goal")
    if spec.get("group_by"):
        parts.append(GROUP_WORDS[spec["group_by"]])
    line = parts[0]
    for i, p in enumerate(parts[1:]):
        attach = i == 0 and len(parts) == 2 and p.split()[0] in ("that", "where", "with", "in", "ending", "out", "from")
        line += (" " if attach else ", ") + p
    if unknown:
        plain = [u for u in unknown if not u.startswith("(")]
        notes = [u for u in unknown if u.startswith("(")]
        if plain:
            line += ". Not understood, so left out: " + ", ".join(f"“{u}”" for u in plain)
        for n in notes:
            line += ". " + n[1:-1][0].upper() + n[2:-1]
    return line + "."


def to_sql(spec: dict, us: str | None = None, them: str | None = None) -> tuple[str, list]:
    """SELECT over the moments table (afritech_matchdata.dashboard.moments_table) for a spec."""
    where, args = [], []

    def w(cond, *a):
        where.append(cond)
        args.extend(a)
    if spec.get("actions"):
        w("action IN (" + ",".join("?" * len(spec["actions"])) + ")", *spec["actions"])
    if spec.get("team"):
        t = spec["team"]
        if t == "us":
            if not us:
                raise ValueError("this question says 'we' or 'our': say which team that is (--us)")
            w("team = ?", us)
        elif t == "them":
            if us:
                w("team <> ?", us)
            elif them:
                w("team = ?", them)
            else:
                raise ValueError("this question says 'they': say which team 'we' are (--us)")
        else:
            w("team = ?", t)
    if spec.get("player"):
        w("player = ?", spec["player"])
    if spec.get("jersey") is not None:
        w("jersey = ?", int(spec["jersey"]))
    if spec.get("periods"):
        w("period IN (" + ",".join("?" * len(spec["periods"])) + ")", *spec["periods"])
    if spec.get("minute_from") is not None:
        w("minute >= ?", int(spec["minute_from"]))
    if spec.get("minute_to") is not None:
        w("minute <= ?", int(spec["minute_to"]))
    for k in ("phase", "zone", "half", "control_state", "directness"):
        if spec.get(k):
            w(f"lower({k}) = ?", spec[k].lower())
    if spec.get("group_by") in ("directness", "control_state"):
        w(f"{spec['group_by']} IS NOT NULL")
    if spec.get("min_bypassed") is not None:
        w("opponents_bypassed >= ?", int(spec["min_bypassed"]))
    if spec.get("min_defenders_bypassed") is not None:
        w(f"{back_column(spec)} >= ?", int(spec["min_defenders_bypassed"]))
    if spec.get("midfield_line_broken"):
        w("midfield_line_broken")
    if spec.get("cutback"):
        w("cutback IN (" + ",".join("?" * len(spec["cutback"])) + ")", *spec["cutback"])
    if spec.get("checked"):
        w("checked_before_receiving IN (" + ",".join("?" * len(spec["checked"])) + ")", *spec["checked"])
    if spec.get("set_piece"):
        w("set_piece IN (" + ",".join("?" * len(spec["set_piece"])) + ")", *spec["set_piece"])
    if spec.get("goal_start"):
        w("goal_start")
    if spec.get("ball_lost"):
        w("ball_lost")
    if spec.get("arrived"):
        w("arrived")
    order = (f"{spec['group_by']}, " if spec.get("group_by") else "") + "period, minute, game_clock, video_time_s"
    sql = "SELECT * FROM moments" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order}"
    return sql, args


def run(con, spec: dict, us: str | None = None, them: str | None = None) -> list[dict]:
    sql, args = to_sql(spec, us, them)
    cur = con.execute(sql, args)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def needs(spec: dict) -> list[str]:
    """Columns a spec needs to have data at all (used to say "not in this data" instead of "none")."""
    out = [k for k in ("phase", "zone", "half", "control_state", "directness") if spec.get(k) or spec.get("group_by") == k]
    for k, col in (("min_bypassed", "opponents_bypassed"), ("min_defenders_bypassed", back_column(spec)),
                   ("midfield_line_broken", "midfield_line_broken"), ("cutback", "cutback"),
                   ("checked", "checked_before_receiving"), ("goal_start", "goal_start"), ("ball_lost", "ball_lost"), ("arrived", "arrived"),
                   ("set_piece", "set_piece"),
                   ("actions", "action"), ("minute_from", "minute"), ("minute_to", "minute"), ("periods", "period")):
        if spec.get(k) not in (None, False, []) and col not in out:
            out.append(col)
    return out


def missing_reads(con, spec: dict, us: str | None = None, them: str | None = None) -> list[str]:
    """What the question needs that no moment of the team it asks about carries, so 0 would be a guess."""
    out, who, args = [], "", []
    if spec.get("team"):
        cond, args = to_sql({"team": spec["team"]}, us, them)
        who = " AND " + cond.split(" WHERE ")[1].split(" ORDER BY ")[0]

    def count(cond, *more):
        return con.execute(f"SELECT count(*) FROM moments WHERE {cond}{who}", [*more, *args]).fetchone()[0]
    if who and not count("true"):
        return [f"any moment by {_team_words(spec['team'], us, them)}"]
    for k in ("player", "jersey"):
        if spec.get(k) is not None and not count(f"{k} = ?", spec[k]):
            out.append(f"{'player' if k == 'player' else 'shirt number'} {spec[k]}")
    for col in needs(spec):
        from .dashboard import TYPES
        if TYPES.get(col, "VARCHAR") != "VARCHAR":
            n = count(f"{col} IS NOT NULL")
        else:
            n = count(f"{col} IS NOT NULL AND {col} <> 'not visible'")
        if not n:
            out.append(col.replace("_", " "))
    return out


def ask(moments: list[dict], question: str, us: str | None = None, them: str | None = None,
        vocab: dict | None = None) -> dict:
    from .dashboard import moments_table
    con = moments_table(moments)
    players = sorted({m["player"] for m in moments if m.get("player")})
    teams = sorted({m["team"] for m in moments if m.get("team")})
    a = parse(question, players, teams, vocab, us)
    read = read_line(a.spec, a.unknown, us, them)
    if a.back_line_unsaid:
        # never guess the size of their back line: ask, and run nothing until the coach says
        return {"question": question, "spec": a.spec, "read": read, "unknown": a.unknown, "sql": None, "args": [], "rows": [],
                "left_out_low_confidence": 0, "not_in_this_data": [], "ask_back": BACK_QUESTION}
    found = run(con, a.spec, us, them)
    unsure = {str(m["id"]) for m in moments if not sure(m)}
    rows = [r for r in found if r["id"] not in unsure]
    sql, args = to_sql(a.spec, us, them)
    return {"question": question, "spec": a.spec, "read": read, "unknown": a.unknown, "sql": sql,
            "args": args, "rows": rows, "left_out_low_confidence": len(found) - len(rows),
            "not_in_this_data": missing_reads(con, a.spec, us, them), "ask_back": None}


def saved_questions(path: str = SAVED_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["questions"]


def spec_filter_reference(rows: list[dict], spec: dict, us: str | None = None, them: str | None = None) -> list[str]:
    """Python twin of the page script's saved-question filter (tested against to_sql)."""
    out = []
    for r in rows:
        def low(k):
            return (r.get(k) or "").lower() if isinstance(r.get(k), str) else r.get(k)
        if spec.get("actions") and r.get("action") not in spec["actions"]:
            continue
        t = spec.get("team")
        if t == "us" and r.get("team") != us:
            continue
        if t == "them" and (r.get("team") is None or r.get("team") == us):
            continue
        if t not in (None, "us", "them") and r.get("team") != t:
            continue
        if spec.get("player") and r.get("player") != spec["player"]:
            continue
        if spec.get("jersey") is not None and r.get("jersey") != spec["jersey"]:
            continue
        if spec.get("periods") and r.get("period") not in spec["periods"]:
            continue
        if spec.get("minute_from") is not None and not (r.get("minute") is not None and r["minute"] >= spec["minute_from"]):
            continue
        if spec.get("minute_to") is not None and not (r.get("minute") is not None and r["minute"] <= spec["minute_to"]):
            continue
        if any(spec.get(k) and low(k) != spec[k].lower() for k in ("phase", "zone", "half", "control_state", "directness")):
            continue
        if spec.get("group_by") in ("directness", "control_state") and r.get(spec["group_by"]) is None:
            continue
        if spec.get("min_bypassed") is not None and not (r.get("opponents_bypassed") is not None
                                                         and r["opponents_bypassed"] >= spec["min_bypassed"]):
            continue
        bc = back_column(spec)
        if spec.get("min_defenders_bypassed") is not None and not (
                r.get(bc) is not None and r[bc] >= spec["min_defenders_bypassed"]):
            continue
        if spec.get("midfield_line_broken") and not r.get("midfield_line_broken"):
            continue
        if spec.get("cutback") and r.get("cutback") not in spec["cutback"]:
            continue
        if spec.get("checked") and r.get("checked_before_receiving") not in spec["checked"]:
            continue
        if spec.get("set_piece") and r.get("set_piece") not in spec["set_piece"]:
            continue
        if spec.get("goal_start") and not r.get("goal_start"):
            continue
        if spec.get("ball_lost") and not r.get("ball_lost"):
            continue
        if spec.get("arrived") and not r.get("arrived"):
            continue
        out.append(r["id"])
    return out


def phase_summary(moments: list[dict], min_moments: int = MIN_PHASE_MOMENTS) -> dict:
    """Per team: share of moments by control state and by directness, with the sample size.

    A team seen in fewer than min_moments moments with that read is left out (never zero-filled)."""
    out = {}
    teams = sorted({m["team"] for m in moments if m.get("team")})
    for t in teams:
        mine = [m for m in moments if m.get("team") == t]
        entry = {}
        for k, values in (("control_state", ("in control", "under pressure", "contested")),
                          ("directness", ("direct", "patient"))):
            seen = [m[k] for m in mine if m.get(k)]
            if len(seen) < min_moments:
                continue
            entry[k] = {"seen_in": len(seen),
                        "shares": {v: round(seen.count(v) / len(seen), 3) for v in values if seen.count(v)},
                        "label": f"seen in {len(seen)} moments"}
        if entry:
            out[t] = entry
    return out


def _clip_line(r: dict) -> str:
    bits = [f"{r.get('game_clock') or '?'} (period {r.get('period')})", r.get("team") or "", r.get("title") or r.get("id")]
    if r.get("opponents_bypassed") is not None:
        bits.append(f"opponents bypassed {r['opponents_bypassed']}")
    if r.get("clip"):
        bits.append(f"clip {r['clip']} {r.get('clip_start', '')}-{r.get('clip_end', '')} s")
    return " | ".join(b for b in bits if b)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.ask", description=__doc__.split("\n\n")[0])
    ap.add_argument("match_dir")
    ap.add_argument("question")
    ap.add_argument("--us", help="the team 'we' and 'our' mean")
    ap.add_argument("--xml", help="write the answer as a Hudl Sportscode XML timeline")
    ap.add_argument("--sql", action="store_true", help="also print the SQL that ran")
    a = ap.parse_args(argv)
    moments = json.load(open(os.path.join(a.match_dir, "moments.json"), encoding="utf-8"))
    try:
        ans = ask(moments, a.question, us=a.us)
    except ValueError as e:
        print(f"How we read your question: {e}")
        return 2
    print(f"How we read your question: {ans['read']}")
    if ans["ask_back"]:
        print(ans["ask_back"])
        return 3
    if ans["not_in_this_data"]:
        print("Not in this match's data: " + ", ".join(ans["not_in_this_data"]) + ". The answer below cannot include it.")
    if a.sql:
        print(f"SQL: {ans['sql']}  -- with {ans['args']}")
    print(f"{len(ans['rows'])} moment{'s' if len(ans['rows']) != 1 else ''}")
    for r in ans["rows"]:
        print("  " + _clip_line(r))
    print(SOURCE_LABEL if any(r.get("source") == "auto_video" for r in ans["rows"]) else "")
    if a.xml:
        from .sportscode import build_xml, keyframe_moments_to_items
        meta = json.load(open(os.path.join(a.match_dir, "match.json"), encoding="utf-8"))
        starts = {int(k): float(v) for k, v in meta["period_video_start_s"].items()}
        open(a.xml, "w", encoding="utf-8").write(build_xml(keyframe_moments_to_items(ans["rows"]), starts))
        print(f"Sportscode XML: {a.xml}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
