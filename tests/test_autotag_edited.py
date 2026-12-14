"""Edited footage: a film cut from the match, so the clock jumps between scenes."""
import json

from afritech_matchdata.autotag import broadcast as bc
from afritech_matchdata.autotag.score import score_match


def test_edited_clock_uses_the_nearest_read_only():
    c = bc.EditedClock([(10.0, 406.0), (40.0, 2334.0)])
    assert c.clock(12.0) == 408.0
    assert c.clock(41.0) == 2335.0
    assert c.clock(25.0) is None          # 15 s from any read: no clock


def test_period_of_clock():
    assert [bc.period_of(m * 60) for m in (10, 60, 95, 110)] == [1, 2, 3, 4]


def test_edited_footage_scores_only_what_it_shows(tmp_path):
    ref = {"mode": "counts", "teams": {"A": [], "B": []},
           "counts": [{"metric": "shots", "team": "A", "period": "ALL", "value": 20}],
           "key_moments": [{"id": "K1", "clock": "39", "team": "A", "event_type": "shot", "outcome": "saved"},
                           {"id": "K2", "clock": "70", "team": "A", "event_type": "shot", "outcome": ""}]}
    rp = tmp_path / "reference.json"
    rp.write_text(json.dumps(ref))
    tp = tmp_path / "tags.csv"
    tp.write_text("tag_id,video_time_s,match_clock,period,team,event_type,outcome\n"
                  "t1,5,39:20,1,A,shot,saved\n")
    run = {"edited": True, "footage_note": "edited film", "clock_reads": [2340.0, 2350.0]}
    res = score_match(str(tp), str(rp), run=run)
    assert res["edited_footage"]["key_moments_shown"] == 1        # 70' is not in the film
    assert res["key_moments"]["n"] == 1 and res["key_moments"]["recall"] == 1.0
    assert "not_scored" in res["counts"]


def test_headline_with_team_totals_not_scored():
    from afritech_matchdata.autotag.finish import headline
    s = {"mode": "counts", "counts": {"not_scored": "team totals need the whole match"}}
    assert "client-ready alone: none" in headline("Edited film", s, None, None)
