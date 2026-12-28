"""Ask your match: vocabulary parse, saved questions, read line, SQL against its Python twin, the phase
summary's minimum sample, the CLI with Sportscode XML, and a run with every outside request blocked."""
import json
import os
import random
import socket

import pytest

from conftest import DATA
from afritech_matchdata import ask
from afritech_matchdata.dashboard import moments_table

TEAMS = ("Spain", "Croatia")
PLAYERS = ("Pedri", "Luka Modrić")


def p(q, **kw):
    return ask.parse(q, kw.get("players", PLAYERS), kw.get("teams", TEAMS))


# ------------------------------------------------------------------ parse

def test_unknown_word_is_named_not_guessed():
    a = p("which passes took out 3 or more of their players in the zorbing phase?")
    assert "zorbing" in a.unknown
    assert a.spec == {"actions": ["pass"], "team": "us", "min_bypassed": 3}
    assert "Not understood, so left out: “zorbing”" in a.read


def test_shirt_number():
    for q in ("passes by #10", "passes by number 10", "passes by shirt 10", "passes by no. 10"):
        assert p(q).spec.get("jersey") == 10, q


def test_minute_ranges():
    assert {k: v for k, v in p("shots between 60 and 75").spec.items() if k.startswith("minute")} == \
        {"minute_from": 60, "minute_to": 75}
    s = p("shots in the last 15 minutes").spec
    assert (s["minute_from"], s["minute_to"]) == (75, 90)
    assert p("goals after 80 minutes").spec["minute_from"] == 80


def test_extra_time_and_periods():
    assert p("goals in extra time").spec["periods"] == [3, 4]
    assert p("shots in the second half").spec["periods"] == [2]


def test_counts_and_back_five():
    assert p("passes that took out at least 4 opponents").spec["min_bypassed"] == 4
    assert p("passes that took out more than 2 opponents").spec["min_bypassed"] == 3
    assert p("passes that took out three or more players").spec["min_bypassed"] == 3
    s = p("passes that took out 2 or more of their back five").spec
    assert s["min_defenders_bypassed"] == 2 and "min_bypassed" not in s and s["back_line"] == 5


def test_back_line_size_is_read_or_asked():
    assert p("passes that took out 2 or more of their back four").spec["back_line"] == 4
    assert p("carries through their back three").spec["back_line"] == 3
    a = p("passes that took out 3 or more of their defenders")
    assert a.back_line_unsaid and a.spec["back_line"] is None and "how many are in it" in a.read
    ms = _random_moments()
    ans = ask.ask(ms, "passes that beat their back line", us="Spain")
    assert ans["ask_back"] == ask.BACK_QUESTION and ans["rows"] == [] and ans["sql"] is None
    ans = ask.ask(ms, "passes that took out 2 or more of their back three", us="Spain")
    assert ans["ask_back"] is None and "back_three_bypassed >= ?" in ans["sql"]
    assert all(r["back_three_bypassed"] >= 2 for r in ans["rows"])


def test_team_and_player_names():
    assert p("passes by Croatia").spec["team"] == "Croatia"
    assert p("receptions by Pedri").spec["player"] == "Pedri"


# ------------------------------------------------------------------ saved questions

def test_every_saved_question_gives_its_spec():
    qs = ask.saved_questions()
    assert len(qs) == 9 and len({q["id"] for q in qs}) == 9
    for q in qs:
        a = ask.parse(q["question"])
        assert a.unknown == [], (q["id"], a.unknown)
        assert a.spec == q["spec"], q["id"]
        assert set(a.spec) <= set(ask.FIELDS)
        ask.to_sql(a.spec, us="Spain")            # valid: builds without error


def test_read_line_names_every_filter():
    for q in ask.saved_questions():
        line = ask.read_line(q["spec"], us="Spain")
        s = q["spec"]
        if s.get("team") == "us":
            assert "Spain" in line, q["id"]
        if s.get("min_bypassed") is not None:
            assert f"{s['min_bypassed']} or more opponents" in line
        if s.get("min_defenders_bypassed") is not None:
            assert f"{s['min_defenders_bypassed']} or more of the opponents' back five" in line
        if s.get("midfield_line_broken"):
            assert "midfield line" in line
        if s.get("phase"):
            assert s["phase"] in line
        if s.get("control_state"):
            assert s["control_state"] in line
        if s.get("group_by"):
            assert "split" in line
        if s.get("goal_start"):
            assert "goal" in line
        assert "—" not in line                    # house style: no em dashes


def test_we_without_a_team_is_refused():
    with pytest.raises(ValueError):
        ask.to_sql({"team": "us"})


# ------------------------------------------------------------------ SQL equals the page script's twin

def _random_moments(n=300, seed=7):
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        out.append(dict(
            id=f"m{i}", match_id="x", period=rnd.choice([1, 2, 3, 4]), minute=rnd.randint(0, 120),
            game_clock="0:00", action=rnd.choice(["pass", "carry", "reception", "shot", "goal", "ball won"]),
            team=rnd.choice(TEAMS), player=rnd.choice(PLAYERS + (None,)), jersey=rnd.choice([None, 6, 10]),
            phase=rnd.choice(["build-up", "Progression", "final third", None]),
            zone=rnd.choice(["box", "final third", "middle third", None]),
            control_state=rnd.choice(["in control", "under pressure", "contested", None]),
            directness=rnd.choice(["direct", "patient", None]),
            opponents_bypassed=rnd.choice([None, 0, 1, 2, 3, 5, 9]), defenders_bypassed=rnd.choice([None, 0, 2, 3, 5]),
            back_four_bypassed=rnd.choice([None, 0, 2, 4]), back_three_bypassed=rnd.choice([None, 0, 1, 3]),
            lines_broken=rnd.choice([None, 0, 1, 2]), midfield_line_broken=rnd.choice([None, True, False]),
            cutback=rnd.choice([None, "available", "taken", "none"]),
            checked_before_receiving=rnd.choice([None, "yes", "no", "not visible"]),
            goal_start=rnd.choice([None, True, False]), ball_lost=rnd.choice([None, True, False]),
            arrived=rnd.choice([None, True, False]), set_piece=rnd.choice([None, "none", "corner", "free kick"]), half=rnd.choice([None, "own half", "opposition half"]), source="360", still=None, clip=None,
            title="t", read="r", meta="", facts=[], source_label=""))
    return out


def test_sql_matches_page_filter():
    ms = _random_moments()
    con = moments_table(ms)
    specs = [q["spec"] for q in ask.saved_questions()] + [
        p("shots by #10 between 60 and 75").spec, p("goals in extra time").spec,
        p("passes by Croatia in the box under pressure").spec, p("carries in direct attacks").spec,
        p("passes past 2 or more of their back four").spec, p("carries past 2+ of their back three").spec,
        p("balls lost in our own half").spec, p("completed passes in their half").spec]
    for s in specs:
        got = [r["id"] for r in ask.run(con, s, us="Spain")]
        want = ask.spec_filter_reference(ms, s, us="Spain")
        assert sorted(got) == sorted(want), s


# ------------------------------------------------------------------ phase summary

def test_phase_summary_hides_small_samples_and_never_zero_fills():
    ms = [dict(team="Spain", control_state="in control", directness="direct")] * 12 + \
         [dict(team="Croatia", control_state="under pressure", directness=None)] * 9
    out = ask.phase_summary(ms)
    assert "Croatia" not in out                              # 9 moments: hidden
    assert out["Spain"]["control_state"]["seen_in"] == 12
    assert out["Spain"]["control_state"]["shares"] == {"in control": 1.0}   # no zero shares listed
    assert out["Spain"]["control_state"]["label"] == "seen in 12 moments"


# ------------------------------------------------------------------ CLI, XML, offline

def _match_dir(tmp_path):
    ms = _random_moments(60)
    for m in ms:
        m["clip"] = "c1"
    (tmp_path / "moments.json").write_text(json.dumps(ms))
    (tmp_path / "match.json").write_text(json.dumps({"period_video_start_s": {"1": 10, "2": 3000, "3": 6000, "4": 7000}}))
    return tmp_path


def test_cli_answer_and_sportscode_xml(tmp_path, capsys):
    d = _match_dir(tmp_path)
    xml = tmp_path / "answer.xml"
    assert ask.main([str(d), "which passes took out 3 or more of their players?", "--us", "Spain",
                     "--xml", str(xml), "--sql"]) == 0
    out = capsys.readouterr().out
    assert "How we read your question: Passes by Spain that took out 3 or more opponents." in out
    assert "SQL: SELECT * FROM moments" in out
    assert xml.read_text().lstrip().startswith("<?xml") and "<instance>" in xml.read_text()


def test_no_outside_requests(tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("outside request attempted")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    sample = json.load(open(os.path.join(DATA, "statsbomb_360_sample.json"), encoding="utf-8"))
    assert sample                                           # the sample loads from disk
    d = _match_dir(tmp_path)
    for q in ask.saved_questions():
        assert ask.main([str(d), q["question"], "--us", "Spain"]) == 0


def test_a_number_that_is_not_read_is_named():
    a = p("passes 7 times")
    assert "7" in a.unknown


def test_set_pieces_and_whose_they_are():
    p = lambda q: ask.parse(q, teams=["A", "B"]).spec
    every = list(ask.SET_PIECES)
    assert p("Set pieces against us") == {"team": "them", "set_piece": every}
    assert p("their free kicks in the second half") == {"team": "them", "periods": [2], "set_piece": ["free kick"]}
    assert p("their corners")["team"] == "them"
    assert ask.parse("How do we face their corners?").unknown      # both teams named: asked back, never swapped
    assert p("their shots in the box")["team"] == "them"
    assert p("our corners") == {"team": "us", "set_piece": ["corner"]}
    assert p("Which passes took out 3 or more of their players?")["team"] == "us"
    assert "from a corner" in ask.parse("our corners").read


def test_film_time_orders_moments_without_a_match_clock():
    base = dict(match_id="m", period=2, team="A", title="t", read="r", source="video", still=None)
    ms = [dict(base, id="late", video_time_s=4310, set_piece="free kick"),
          dict(base, id="early", video_time_s=4082, set_piece="free kick"), dict(base, id="open", video_time_s=4000, set_piece="none")]
    got = ask.ask(ms, "free kicks by A")
    assert [r["id"] for r in got["rows"]] == ["early", "late"]
    for m in ms:
        m.pop("set_piece")
    assert ask.ask(ms, "free kicks by A")["not_in_this_data"] == ["set piece"]
