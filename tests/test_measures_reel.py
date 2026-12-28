"""Coach's measures and reels: the number is always the list it opens, the rule is never guessed, no usual
range on a small sample, under-18s stay out of role evidence, and a reel shows the right seconds."""
import copy
import json
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest
import yaml

from afritech_matchdata import ask, measures as ms, reel
from afritech_matchdata import statsbomb360 as sb
from afritech_matchdata.dashboard import moments_table, section_html

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOST = {"id": "lost", "question": "Where do we give it away?", "rule": "The other side had it next.",
        "not_counted": "Clearances.", "counts": {"team": "us", "ball_lost": True, "half": "own half"}, "want": "fewer"}
CUT = {"id": "cut", "question": "Do we play the cutback?", "rule": "It was played.", "not_counted": "Crosses.",
       "counts": {"team": "us", "cutback": ["taken"]}, "out_of": {"team": "us", "cutback": ["taken", "available"]},
       "want": "more"}


def mo(i, minute=10, **kw):
    d = dict(id=f"m{i}", match_id="x", period=1 if minute < 45 else 2, minute=minute, game_clock=f"{minute}:00",
             action="pass", team="Lions", player="Ann", ball_lost=False, half="own half", source="auto_video", confidence=.9,
             title=f"{minute}' pass", read="r", still=None, clip=None, source_label="s")
    d.update(kw)
    return d


def losses(n, **kw):
    return [mo(i, 5 + i, ball_lost=True, **kw) for i in range(n)] + [mo(100 + i, 50, team="Bears") for i in range(3)]


def past(*counts, minutes=90, **kw):
    return [{"name": f"p{k}", "moments": losses(n, **kw), "minutes": minutes} for k, n in enumerate(counts)]


# ------------------------------------------------------------------ the question and the rule

def test_the_request_in_the_coachs_words():
    a = ask.parse("balls lost in our own half")
    assert a.unknown == [] and a.spec == {"team": "us", "ball_lost": True, "half": "own half"}
    assert ask.read_line(a.spec, us="Lions") == "Balls lost by Lions, in the team's own half." or "own half" in a.read


@pytest.mark.parametrize("q,team,half", [
    ("when did we lose the ball in their half?", "us", "opposition half"),
    ("where did they give the ball away in their own half", "them", "own half"),
    ("balls they lost in their half", "them", "own half"),
    ("balls they lost in our half", "them", "opposition half"),
])
def test_whose_half(q, team, half):
    s = ask.parse(q).spec
    assert (s["team"], s["half"], s["ball_lost"]) == (team, half, True)


def test_halves_of_the_match_are_not_halves_of_the_pitch():
    s = ask.parse("balls we lost in the second half").spec
    assert s["periods"] == [2] and "half" not in s


def test_draft_asks_back_and_never_guesses():
    d = ms.draft("how often do we lose the ball in the zorbing zone")
    assert any("zorbing" in x for x in d["ask_back"]) and d["rule"] is None and d["not_counted"] is None
    with pytest.raises(ms.MeasureError, match="rule"):
        ms.check_set({"for": "Lions", "measures": [{k: d[k] for k in ("id", "question", "rule", "not_counted", "counts")}]})


@pytest.mark.parametrize("change,says", [
    (dict(counts={"team": "us", "half": "left half"}), "left half"), (dict(counts={"xg": 1}), "xg"), (dict(counts={}), "counts"),
    (dict(not_counted=""), "not_counted"), (dict(want="better"), "want"),
    (dict(counts={"team": "us", "group_by": "cutback"}), "one number"),
    (dict(counts={"team": "us", "min_defenders_bypassed": 2}), "back line")])
def test_a_set_that_is_not_ready_is_refused(change, says):
    with pytest.raises(ms.MeasureError, match=says):
        ms.check_set({"for": "Lions", "measures": [{**LOST, **change}]})


def test_ten_at_most():
    many = [{**LOST, "id": f"q{i}"} for i in range(11)]
    ms.check_set({"for": "Lions", "measures": many[:10]})
    with pytest.raises(ms.MeasureError, match="ten at most"):
        ms.check_set({"for": "Lions", "measures": many})


def test_example_set_loads():
    assert len(ms.load_set(os.path.join(ROOT, "docs", "coach-measures", "example-set.yaml"))["measures"]) == 4


# ------------------------------------------------------------------ the number

def test_number_is_the_list_it_opens():
    r = ms.answer(LOST, losses(6), "Lions", 90)
    assert r["number"] == 6 == len(set(r["ids"])) and r["with_clip"] == 0 and r["label"] == "estimated from video"


def test_no_data_is_not_zero():
    bare = [{k: v for k, v in m.items() if k != "ball_lost"} for m in losses(3)]
    r = ms.answer(LOST, bare, "Lions", 90)
    assert r["number"] is None and r["not_in_this_data"] == ["ball lost"]
    none_lost = [mo(1), mo(2)]
    assert ms.answer(LOST, none_lost, "Lions", 90)["number"] == 0


def test_uncertain_moments_are_left_out_and_said():
    rows = losses(4)
    rows[0]["confidence"], rows[1]["confidence"] = .3, .9
    r = ms.answer(LOST, rows, "Lions", 90)
    assert (r["number"], r["left_out_low_confidence"]) == (3, 1) and "m0" not in r["ids"]


def test_share_shows_when_it_happened_and_when_it_did_not():
    rows = [mo(1, cutback="taken"), mo(2, cutback="available"), mo(3, cutback="available"), mo(4, cutback="none")]
    r = ms.answer(CUT, rows, "Lions", 90)
    assert (r["number"], r["out_of"], r["ids"], r["other_ids"]) == (1, 3, ["m1"], ["m2", "m3"])
    bad = {**CUT, "out_of": {"team": "us", "cutback": ["available"]}}
    with pytest.raises(ms.MeasureError, match="part of"):
        ms.answer(bad, rows, "Lions", 90)


def test_two_moments_with_one_id_are_refused():
    with pytest.raises(ms.MeasureError, match="share the id"):
        ms.answer(LOST, [mo(1, ball_lost=True), mo(1, ball_lost=True)], "Lions", 90)


# ------------------------------------------------------------------ against their own recent matches

@pytest.mark.parametrize("n,verdict,wanted", [(9, "above", False), (6, "inside", None), (1, "below", True)])
def test_against_their_own_matches(n, verdict, wanted):
    c = ms.answer(LOST, losses(n), "Lions", 90, past(4, 6, 8))["compared"]
    assert (c["verdict"], c.get("as_wanted"), c["low"], c["high"]) == (verdict, wanted, 4.0, 8.0)


def test_extra_time_is_put_on_the_same_length():
    c = ms.answer(LOST, losses(8), "Lions", 120, past(6, 6, 6))["compared"]
    assert c["value"] == 6.0 and c["verdict"] == "inside"


def test_no_usual_range_under_three_matches():
    c = ms.answer(LOST, losses(9), "Lions", 90, past(4, 5))["compared"]
    assert c["verdict"] is None and c["low"] is None and "Only 2 earlier matches" in c["text"]


def test_matches_that_cannot_be_compared_are_left_out_with_the_reason():
    other = past(4, 5, 6)
    other[0]["minutes"] = None
    for m in other[1]["moments"]:
        m["source"] = "360"
    other[2]["moments"] = [m for m in other[2]["moments"] if m["team"] == "Bears"]
    c = ms.answer(LOST, losses(3), "Lions", 90, other)["compared"]
    assert c["n_matches"] == 0 and len(c["left_out"]) == 3
    assert "length" in ms.answer(LOST, losses(3), "Lions", None, past(1, 2, 3))["compared"]["text"]


# ------------------------------------------------------------------ the role a club needs

def test_role_evidence_never_totals_and_keeps_under_18s_out():
    m = [{"name": f"g{i}", "moments": losses(2) + [mo(50, 30, player="Eve", ball_lost=True)],
          "minutes_played": {"Ann": 90, "Eve": 90}} for i in range(3)]
    who = {"Ann": {"team": "Lions", "born": "2000-01-01"}, "Eve": {"team": "Lions", "born": "2009-12-29"}}
    r = ms.role_evidence({"for": "Lions", "measures": [LOST]}, m, who, "2026-12-28")
    assert r["under_18"] == ["Eve"] and [p["name"] for p in r["players"]] == ["Ann"]
    line = r["players"][0]["measures"][0]
    assert line["number"] == 6 == len(line["moments"]) and line["per_90"] == 2.0
    assert not {"score", "total", "rank"} & set(r["players"][0])
    r = ms.role_evidence({"for": "Lions", "measures": [LOST]}, m[:2], who, "2026-12-28")
    assert r["players"][0]["measures"][0]["per_90"] is None
    r = ms.role_evidence({"for": "Lions", "measures": [LOST]}, m, who, "2027-12-29")
    assert r["under_18"] == []
    with pytest.raises(ms.MeasureError, match="date of birth.*Eve"):
        ms.role_evidence({"for": "Lions", "measures": [LOST]}, m, {**who, "Eve": {"team": "Lions"}}, "2026-12-28")


# ------------------------------------------------------------------ StatsBomb: what a lost ball is

def _ev(i, poss, team, kind, period=1, by=None, **kw):
    return {"id": i, "period": period, "possession": poss, "possession_team": {"name": team}, "timestamp": "00:00:01.0",
            "team": {"name": by or team}, "type": {"name": kind}, **kw}


def test_balls_lost_rule():
    bad = {"pass": {"outcome": {"name": "Incomplete"}}}
    evs = [_ev("ok", 1, "A", "Pass", **{"pass": {}}), _ev("won", 1, "A", "Pass", **bad),       # A keeps it: no loss
           _ev("gone", 2, "A", "Pass", **bad), _ev("g2", 2, "A", "Ball Receipt*", ball_receipt={"outcome": {}}),
           _ev("tackle", 2, "A", "Duel", by="B"),
           _ev("shot", 3, "B", "Shot"), _ev("touch", 4, "A", "Miscontrol"), _ev("clear", 5, "B", "Clearance"),
           _ev("half", 6, "A", "Pass", **bad), _ev("new", 7, "B", "Pass", period=2, **{"pass": {}})]
    assert sb.balls_lost(evs) == {"gone", "touch"}


# ------------------------------------------------------------------ the page

def _page_rows():
    return [mo(i, 5 + i, ball_lost=True, clip="c1" if i < 2 else None, clip_start=i * 5.0, clip_end=i * 5.0 + 2) for i in range(3)]


def test_page_opens_on_the_coachs_question_and_the_number_opens_its_moments():
    rows = _page_rows()
    res = ms.answer_set({"for": "Lions", "measures": [LOST]}, rows, 90)
    page = section_html(rows, us="Lions", saved=[], measures=res)
    assert page.index(LOST["question"]) < page.index("Find the moment</h2>")
    assert '"lost": {"ids": ["m0", "m1", "m2"]' in page
    wrong = copy.deepcopy(res)
    wrong[0]["number"] = 4
    with pytest.raises(ValueError, match="opens 3 moments"):
        section_html(rows, us="Lions", saved=[], measures=wrong)
    wrong[0]["number"], wrong[0]["ids"] = 3, ["m0", "m1", "zz"]
    with pytest.raises(ValueError, match="not on this page"):
        section_html(rows, us="Lions", saved=[], measures=wrong)


# ------------------------------------------------------------------ the reel

def test_plan_joins_overlaps_and_names_what_has_no_video():
    rows = [mo(1, 10), mo(2, 10, game_clock="10:06"), mo(3, 50), mo(4, 60, game_clock=None)]
    p = reel.plan(rows, {1: 100.0, 2: 4000.0}, None, "m.mp4", 6, 5)
    assert [(x["start"], x["end"], len(x["moments"])) for x in p["pieces"]] == [(694, 711, 2), (4294, 4305, 1)]
    assert p["no_video"] == ["m4"]
    assert reel.plan(rows, {}, None, "m.mp4")["pieces"] == []


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


@pytest.fixture(scope="module")
def clock_video(tmp_path_factory):
    """120 s of flat grey whose brightness is 40 + the second, so any frame says when it is from."""
    path = str(tmp_path_factory.mktemp("v") / "match.mp4")
    raw = b"".join(np.full((180, 320, 3), 40 + t, np.uint8).tobytes() for t in range(120) for _ in range(5))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "320x180", "-r", "5", "-i", "-",
                    "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", path], input=raw, check=True)
    return path


def _second_at(path, t):
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt",
                          "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, 320, 3)[20:160, 20:300].mean() - 40


@needs_ffmpeg
def test_reel_shows_the_right_seconds(clock_video, tmp_path, capsys):
    rows = [mo(1, 0, game_clock="0:20", ball_lost=True), mo(2, 1, game_clock="1:10", ball_lost=True), mo(3, 1, game_clock="1:30")]
    d = tmp_path / "match"
    d.mkdir()
    (d / "moments.json").write_text(json.dumps(rows))
    (d / "match.json").write_text(json.dumps({"period_video_start_s": {"1": 10}}))
    out, xml = str(tmp_path / "r.mp4"), str(tmp_path / "r.xml")
    args = [str(d), "balls lost in our own half", "--us", "Lions", "--video", clock_video, "--out", out, "--xml", xml]
    assert reel.main(args) == 2 and "whose footage" in capsys.readouterr().err
    assert reel.main(args + ["--credit", "Footage: test"]) == 0
    assert reel._probe(out)["duration"] == pytest.approx(22, abs=.4) and reel._probe(out)["sound"]
    # first piece is 24-35 s of the match video, second is 74-85 s
    for at, want in ((.5, 24.5), (10, 34), (11.6, 74.6), (21, 84)):
        assert _second_at(out, at) == pytest.approx(want, abs=1.6), at
    assert open(xml).read().count("<instance>") == 2


@needs_ffmpeg
def test_no_reel_when_the_question_or_the_times_are_wrong(clock_video, tmp_path, capsys):
    d = tmp_path / "match"
    d.mkdir()
    (d / "moments.json").write_text(json.dumps([mo(1, 40, ball_lost=True)]))
    (d / "match.json").write_text(json.dumps({"period_video_start_s": {"1": 10}}))
    base = ["--us", "Lions", "--video", clock_video, "--credit", "x", "--out", str(tmp_path / "r.mp4")]
    assert reel.main([str(d), "balls lost in our zorbing half"] + base) == 2
    assert reel.main([str(d), "balls lost in our own half"] + base) == 2
    assert "kick-off" in capsys.readouterr().err
    assert not os.path.exists(tmp_path / "r.mp4")


@needs_ffmpeg
def test_numbers_and_reel_in_a_real_browser(clock_video, tmp_path):
    has = shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], cwd=ROOT, capture_output=True).returncode == 0
    if not has:
        pytest.skip("needs node and playwright")
    small = str(tmp_path / "c.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", clock_video, "-t", "60", "-c", "copy", small], check=True)
    rows = [mo(i, 5 + i, title=f"clip {i}", ball_lost=i != 2, cutback=("taken", "available", "available", None)[i], clip="c1",
               clip_start=i * 12.0, clip_end=i * 12.0 + 1.2) for i in range(4)] + [mo(9, 80, title="no video", ball_lost=True)]
    res = ms.answer_set({"for": "Lions", "measures": [LOST, CUT]}, rows, 90, past(1, 2, 3))
    page = tmp_path / "p.html"
    page.write_text("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><body>"
                    + section_html(rows, us="Lions", saved=[], clips={"c1": small}, measures=res), encoding="utf-8")
    r = subprocess.run(["node", os.path.join(ROOT, "tests", "browser", "check_measures.js"), str(page)], cwd=ROOT,
                       capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stdout + r.stderr


# ------------------------------------------------------------------ found by the independent check, 28 Dec 2026

@pytest.mark.parametrize("counts,says", [
    ({"actions": ["pass"], "arrived": False}, "can only be true"), ({"ball_lost": False}, "can only be true"),
    ({"actions": "pass"}, "is a list"), ({"cutback": "taken"}, "is a list"), ({"periods": 1}, "is a list"),
    ({"periods": [9]}, "1 to 5"), ({"minute_from": "ten"}, "whole number"), ({"team": ["us"]}, "one word"),
])
def test_a_filter_that_would_be_ignored_or_misread_is_refused(counts, says):
    with pytest.raises(ms.MeasureError, match=says):
        ms.check_set({"for": "Lions", "measures": [{**LOST, "counts": counts}]})


@pytest.mark.parametrize("change,counts", [
    ({"action": None}, {"team": "us", "actions": ["shot"]}),
    ({"minute": None, "game_clock": None}, {"team": "us", "minute_from": 3}),
    ({"ball_lost": None}, {"team": "us", "ball_lost": True}),
    ({}, {"team": "us", "player": "Annn"}),
])
def test_missing_data_is_never_zero(change, counts):
    rows = [{**mo(i), **change} for i in range(3)] + [mo(9, team="Bears", player="Bo", ball_lost=True)]
    r = ms.answer({**LOST, "counts": counts}, rows, "Lions")
    assert r["number"] is None and r["not_in_this_data"]


def test_no_data_for_the_base_of_a_share_does_not_stop_the_set():
    rows = [mo(i, ball_lost=True) for i in range(3)]
    share = {**LOST, "id": "s", "counts": {"team": "us", "ball_lost": True}, "out_of": {"team": "us", "zone": "box"}}
    a, b = ms.answer_set({"for": "Lions", "measures": [share, LOST]}, rows)
    assert a["number"] is None and a["not_in_this_data"] == ["zone"] and b["number"] == 3


def test_role_evidence_counts_only_matches_that_carry_the_read():
    m = [{"name": f"g{i}", "moments": losses(2), "minutes_played": {"Ann": 90}} for i in range(3)]
    for x in m[2]["moments"]:
        x["ball_lost"] = None
    who = {"Ann": {"team": "Lions", "born": "2000-01-01"}}

    def line(measure, matches=m):
        return ms.role_evidence({"for": "Lions", "measures": [measure]}, matches, who, "2026-12-28")["players"][0]["measures"][0]
    got = line(LOST)
    assert (got["matches"], got["minutes"], got["per_90"], got["not_in_this_data"]) == (2, 180, None, ["ball lost"])
    assert "2 matches" in got["note"]
    low = line(LOST, [{"name": "g", "moments": losses(2, confidence=.2), "minutes_played": {"Ann": 90}}])
    assert low["number"] == 0 and low["left_out_low_confidence"] == 2
    cuts = [{"name": f"c{i}", "minutes_played": {"Ann": 90},
             "moments": [mo(1, cutback="taken"), mo(2, cutback="available"), mo(3, cutback="available")]} for i in range(3)]
    got = line(CUT, cuts)
    assert (got["number"], got["out_of"], got["share"], got["per_90"]) == (3, 9, 33.3, None)
    with pytest.raises(ms.MeasureError, match="must be part"):
        line({**CUT, "out_of": {"team": "us", "cutback": ["available"]}}, cuts)
    with pytest.raises(ms.MeasureError, match="team: us"):
        line({**LOST, "counts": {"team": "them", "ball_lost": True}})
    m[0]["moments"] = [{**x, "player": "A. Nn"} for x in m[0]["moments"]]
    p = ms.role_evidence({"for": "Lions", "measures": [LOST]}, m, who, "2026-12-28")["players"][0]
    assert p["no_moment_with_this_name"] == ["g0"]
    p = ms.role_evidence({"for": "Lions", "measures": [LOST]}, m[:1], who, "2026-12-28")["players"][0]
    assert p["measures"][0]["number"] is None


@pytest.mark.parametrize("q", ["passes that were not completed", "Where did we not lose the ball in our own half",
                               "set pieces with no corner"])
def test_a_question_turned_round_is_not_read_as_its_opposite(q):
    a = ask.parse(q)
    assert set(a.unknown) & {"not", "no"} and "Not understood" in a.read
    assert ask.parse("our cutbacks not taken").unknown == []


@pytest.mark.parametrize("q,us,half", [
    ("balls lost by Beta in our half", None, "opposition half"), ("balls lost by Beta in our half", "Alpha", "opposition half"),
    ("balls lost by Beta in their half", "Alpha", "own half"), ("balls lost by Alpha in our half", "Alpha", "own half"),
])
def test_whose_half_when_a_team_is_named(q, us, half):
    s = ask.parse(q, teams=["Alpha", "Beta"], us=us).spec
    assert s["half"] == half


def test_uncertain_moments_are_left_out_the_same_way_everywhere():
    rows = losses(2) + [mo(7, 20, ball_lost=True, confidence=.2), mo(8, 21, ball_lost=True, confidence=None)]   # none given is kept
    got = ask.ask(rows, "balls lost in our own half", us="Lions")
    assert len(got["rows"]) == 3 and got["left_out_low_confidence"] == 1
    res = ms.answer_set({"for": "Lions", "measures": [LOST]}, rows, 90)
    assert res[0]["number"] == 3 and res[0]["left_out_low_confidence"] == 1
    page = section_html(rows, us="Lions", measures=res)
    assert '"id": "m7"' not in page and "1 left out because" in page


def test_whole_number_ids_and_names_kept_as_written():
    rows = [mo(0, id=i, ball_lost=True, source="Afritech Sports tags", confidence=None) for i in (1, 2)]
    res = ms.answer_set({"for": "Lions", "measures": [LOST]}, rows)
    assert res[0]["ids"] == ["1", "2"] and "Afritech Sports tags." in section_html(rows, us="Lions", measures=res)


def test_plan_is_in_match_order_and_never_shows_a_second_twice():
    rows = [mo(i, i) for i in (2, 4, 1, 3)]
    assert [p["moments"][0]["id"] for p in reel.plan(rows, {1: 0.0}, None, "m.mp4")["pieces"]] == ["m1", "m2", "m3", "m4"]
    at = [(10, 20), (8, 15), (40, 50), (14, 42)]
    rows = [mo(i, i, clip="c", clip_start=a, clip_end=b) for i, (a, b) in enumerate(at)]
    p = reel.plan(rows[:2], {}, {"c": "c.mp4"})["pieces"]
    assert [(x["start"], x["end"], len(x["moments"])) for x in p] == [(8, 20, 2)]
    p = reel.plan(rows, {}, {"c": "c.mp4"})["pieces"]
    assert [(x["start"], x["end"], len(x["moments"])) for x in p] == [(8, 50, 4)]


@needs_ffmpeg
def test_reel_never_writes_over_the_match_video_or_hides_a_late_moment(clock_video, tmp_path, capsys):
    video = str(tmp_path / "match.mp4")
    shutil.copy(clock_video, video)
    size = os.path.getsize(video)
    d = tmp_path / "match"
    d.mkdir()

    def run(rows, *more, src=video):
        (d / "moments.json").write_text(json.dumps(rows))
        (d / "match.json").write_text(json.dumps({"period_video_start_s": {"1": 0}}))
        code = reel.main([str(d), "balls lost in our own half", "--us", "Lions", "--video", src, "--credit", "x", *more])
        return code, "".join(capsys.readouterr())
    one, out = [mo(1, 0, game_clock="0:20", ball_lost=True)], str(tmp_path / "r.mp4")
    code, said = run(one, "--out", video, "--replace")
    assert code == 2 and "the match video itself" in said and os.path.getsize(video) == size
    assert run(one, "--out", out)[0] == 0
    code, said = run(one, "--out", out)
    assert code == 2 and "already there" in said
    assert run(one, "--out", out, "--replace")[0] == 0
    code, said = run([mo(1, 2, game_clock="2:03", ball_lost=True)], "--out", str(tmp_path / "late.mp4"))
    assert code == 2 and "after the end" in said and not os.path.exists(tmp_path / "late.mp4")
    code, said = run(one, "--out", str(tmp_path / "n.mp4"), src=str(tmp_path / "gone.mp4"))
    assert code == 2 and "no such video" in said
    code, said = run(one + [mo(2, 5, game_clock=None, title="nowhere", ball_lost=True)], "--plan-only")
    assert code == 0 and "no video: nowhere" in said


@needs_ffmpeg
def test_page_reel_order_missing_clips_and_safe_text_in_a_browser(clock_video, tmp_path):
    has = shutil.which("node") and subprocess.run(["node", "-e", "require('playwright')"], cwd=ROOT, capture_output=True).returncode == 0
    if not has:
        pytest.skip("needs node and playwright")
    small = str(tmp_path / "c.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", clock_video, "-t", "5", "-c", "copy", small], check=True)
    rows = [mo(i, i, cutback=("taken" if i % 2 else "available"), clip="c1" if i < 5 else None, clip_start=0, clip_end=1,
               title='<img src=x onerror="window.XSS=1">' if i == 1 else f"clip {i}") for i in range(1, 6)]
    q = [{"id": "g", "question": "Which?", "spec": {"team": "us", "cutback": ["taken", "available"], "group_by": "cutback"}},
         {"id": "one", "question": "Late?", "spec": {"team": "us", "minute_from": 4}}]
    page = tmp_path / "p.html"
    page.write_text("<!doctype html><meta charset=utf-8><body>" + section_html(rows, us="Lions", saved=q, clips={"c1": small}), encoding="utf-8")
    js = tmp_path / "c.js"
    js.write_text("""const {chromium}=require('playwright');(async()=>{const b=await chromium.launch(),p=await b.newPage();
await p.goto('file://'+process.argv[2]);const r=await p.evaluate(()=>{const $=s=>document.querySelector(s);$('button.ask[data-q=g]').click();
const o={order:$('.ftm-reel')._rows.map(r=>r.id),cards:document.querySelectorAll('.ftm-card').length,note:$('.ftm-novideo').textContent};
$('.ftm-reel button').click();o.playing=$('.ftm-novideo').textContent;$('button.ask[data-q=one]').click();
o.one=[$('.ftm-reel').hidden,$('.ftm-novideo').hidden,$('.ftm-novideo').textContent];return o});
await p.waitForTimeout(200);r.xss=await p.evaluate(()=>window.XSS||0);await b.close();console.log(JSON.stringify(r))})()""")
    r = subprocess.run(["node", str(js), str(page)], cwd=ROOT, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "NODE_PATH": os.pathsep.join(
                           [os.path.join(ROOT, "node_modules"), os.environ.get("NODE_PATH", ""),
                            subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()])})
    assert r.returncode == 0, r.stderr
    got, note = json.loads(r.stdout), "Moments here with no video: 1"
    assert got == {"order": ["m1", "m2", "m3", "m4"], "cards": 5, "note": note, "playing": note, "one": [True, False, note], "xss": 0}


# ------------------------------------------------------------------ found by the second reading

def test_a_page_with_nothing_sure_enough_still_builds_and_the_page_file_survives_a_failure(tmp_path):
    page = section_html([mo(1, confidence=.1)], us="Lions")
    assert "1 left out because" in page
    assert "Moments" in section_html([mo(1, game_clock="")], us="Lions", saved=[])
    assert '"id": "m9"' in section_html([mo(9, confidence=None)], us="Lions")
    f, bad = tmp_path / "p.html", tmp_path / "moments.json"
    f.write_text("<html><body>keep me</body></html>")
    bad.write_text(json.dumps([{"id": "x", "still": None, "game_clock": "zz:yy"}]))
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "add_key_moments.py"), "--page", str(f), "--moments", str(bad)], capture_output=True, text=True)
    assert r.returncode != 0 and "keep me" in f.read_text()


def test_their_final_third_passes_is_reported():
    assert ask.parse("their final third passes").unknown
    assert not ask.parse("our passes in their final third").unknown


def test_names_cannot_end_the_page_script():
    assert "<!--<script>" not in section_html([mo(1, player="<!--<script>")], us="Lions", saved=[])
    assert "</script><img" not in section_html([mo(1, player="</script><img src=x>")], us="Lions", saved=[])


@pytest.mark.parametrize("q", ["When did we win the ball from their corners?", "Our shots from their free kicks",
                               "Which of our direct attacks came from their corners?", "where were we under pressure from their corners",
                               "our corners and their corners", "How do we face their corners?", "did we get cutbacks from their corners"])
def test_our_action_from_their_set_piece_asks_back(q):
    a = ask.parse(q)
    assert a.spec["team"] == "us" and any("ask about one team" in u for u in a.unknown)
    assert any("ask about one team" in b.lower() for b in ms.draft(q)["ask_back"])


@pytest.mark.parametrize("q,team", [("their completed passes", "them"), ("their successful corners", "them"),
                                    ("their second half shots", "them"),
                                    ("our passes in their final third", "us"), ("passes in their final third", None)])
def test_their_reaches_the_word_it_belongs_to(q, team):
    assert ask.parse(q).spec.get("team") == team


def test_the_match_clock_orders_and_a_moment_without_one_comes_last(tmp_path, capsys):
    rows = [mo(1, 3, video_time_s=100), mo(2, 40, video_time_s=5), {**mo(3, 1, video_time_s=130), "game_clock": None, "minute": None}]
    kw = dict(clip="c", clip_end=1)
    rows = [{**r, **kw, "clip_start": 0, "clip": f"c{i}"} for i, r in enumerate(rows)]
    got = reel.plan(rows, {}, {"c0": "a", "c1": "b", "c2": "d"})["pieces"]
    assert [p["moments"][0]["id"] for p in got] == ["m1", "m2", "m3"]
    page = section_html(rows, us="Lions", saved=[])
    assert page.index('"id": "m1"') < page.index('"id": "m2"') < page.index('"id": "m3"')
    con = moments_table(rows)
    listed = [r[0] for r in con.execute(ask.to_sql({"team": "us"}, us="Lions")[0].replace("SELECT *", "SELECT id"), ask.to_sql({"team": "us"}, us="Lions")[1]).fetchall()]
    assert listed == ["m1", "m2", "m3"]


def test_timeline_file_and_long_credit(tmp_path, capsys):
    d = tmp_path / "match"
    d.mkdir()
    (d / "moments.json").write_text(json.dumps([mo(1, ball_lost=True)]))
    video = tmp_path / "v.mp4"
    video.write_text("video")
    base = [str(d), "balls lost in our own half", "--us", "Lions", "--plan-only", "--video", str(video)]
    assert reel.main(base + ["--xml", str(video), "--replace"]) == 2 and video.read_text() == "video"
    assert reel.main(base + ["--xml", str(tmp_path / "x.mp4"), "--out", str(tmp_path / "x.mp4")]) == 2
    (tmp_path / "t.xml").write_text("mine")
    assert reel.main(base + ["--xml", str(tmp_path / "t.xml")]) == 2 and (tmp_path / "t.xml").read_text() == "mine"
    with pytest.raises(reel.ReelError, match="too long"):
        reel._strip_png(str(tmp_path / "s.png"), 640, 56, "1:00", "q", "1 of 1", "Footage: " + "a long name " * 14)
