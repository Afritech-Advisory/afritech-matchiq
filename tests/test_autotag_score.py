"""score.py against SCORECARD_METHOD.md v1.0: the cases the Astra test brief names (section 5b)."""
import csv
import io
import json

import pytest

from afritech_matchdata.autotag import score
from afritech_matchdata.autotag.schema import TAG_COLUMNS, SchemaError, Tag, clock_s, read_tags

TEAMS = {"Trnje": ["NK Trnje U19"], "Lokomotiva": ["NK Lokomotiva"]}


def T(tid, t, team, et, outcome="", period=1, x=None, y=None, replay=False, jersey="", clock=""):
    return Tag(tid, t, period, team, et, outcome, jersey, "", clock, x, y, is_replay=replay)


def ref_events(*evs):
    return list(evs)


def test_exact_match_scores_one():
    r = [T("r1", 100.0, "Trnje", "shot", "saved", x=88, y=50)]
    m = [T("m1", 100.0, "Trnje", "shot", "saved", x=88, y=50)]
    res = score.score_events(m, r, TEAMS)
    s = res.by_type["shot"]
    assert (s.precision, s.recall, s.f1) == (1.0, 1.0, 1.0)
    assert s.median_timing_error_s == 0.0 and s.outcome_accuracy == 1.0
    assert res.location == {"n": 1, "median_m": 0.0, "share_within_5m": 1.0}


@pytest.mark.parametrize("et,dt,hit", [("shot", 1.9, True), ("shot", 2.1, False),
                                       ("pass", 1.4, True), ("pass", 1.6, False)])
def test_near_miss_inside_and_outside_tolerance(et, dt, hit):
    r = [T("r1", 50.0, "Trnje", et)]
    m = [T("m1", 50.0 + dt, "Trnje", et)]
    s = score.score_events(m, r, TEAMS).by_type[et]
    assert s.tp == (1 if hit else 0)


def test_wrong_team_is_a_miss_and_lowers_team_accuracy():
    r = [T("r1", 10.0, "Trnje", "corner")]
    m = [T("m1", 10.5, "Lokomotiva", "corner")]
    s = score.score_events(m, r, TEAMS).by_type["corner"]
    assert s.tp == 0 and s.f1 == 0.0 and s.team_accuracy == 0.0


def test_team_aliases_count_as_the_same_team():
    r = [T("r1", 10.0, "NK Trnje U19", "corner")]
    m = [T("m1", 10.0, "Trnje", "corner")]
    assert score.score_events(m, r, TEAMS).by_type["corner"].tp == 1


def test_replay_double_count_is_a_false_tag():
    r = [T("r1", 300.0, "Trnje", "shot", "goal")]
    m = [T("m1", 300.0, "Trnje", "shot", "goal"), T("m2", 301.0, "Trnje", "shot", "goal", replay=True)]
    res = score.score_events(m, r, TEAMS)
    s = res.by_type["shot"]
    assert s.tp == 1 and s.n_machine == 2 and s.precision == 0.5 and s.replay_false_tags == 1
    assert res.by_type["goal"].tp == 1          # a shot that went in is scored as a goal too


def test_each_reference_event_matches_once_closest_first():
    r = [T("r1", 10.0, "Trnje", "pass")]
    m = [T("m1", 11.0, "Trnje", "pass"), T("m2", 10.2, "Trnje", "pass")]
    res = score.score_events(m, r, TEAMS)
    assert res.matched_machine == {"m2"} and res.by_type["pass"].precision == 0.5


def test_extra_time_counts_go_to_the_extra_time_bucket():
    ref = {"mode": "counts", "teams": {"PAL": [], "SUN": []},
           "counts": [{"metric": "shots", "team": "PAL", "period": "ET", "value": 5},
                      {"metric": "shots", "team": "PAL", "period": "2H", "value": 0},
                      {"metric": "penalties_scored", "team": "SUN", "period": "PEN", "value": 1}]}
    tags = [T(f"m{i}", 6000.0 + i, "PAL", "shot", "off target", period=3 + i % 2) for i in range(5)]
    tags.append(T("p1", 9000.0, "SUN", "penalty", "scored", period=5))
    rows = score.score_counts(tags, ref)
    assert [r["machine"] for r in rows] == [5, 0, 1]
    assert [r["agreement"] for r in rows] == [1.0, 1.0, 1.0]


def test_count_agreement_formula_and_floor():
    assert score.agreement(13, 26) == 0.5
    assert score.agreement(3, 0) == 0.0          # max(reference, 1) and floored at 0
    assert score.agreement(0, 0) == 1.0


def test_uncovered_periods_are_not_scored():
    ref = {"mode": "counts", "teams": {"PAL": []},
           "counts": [{"metric": "shots", "team": "PAL", "period": "ET", "value": 5},
                      {"metric": "shots", "team": "PAL", "period": "ALL", "value": 26}]}
    rows = score.score_counts([], ref, covered={"1H"})
    assert all(r["machine"] is None and r["band"].startswith("not scored") for r in rows)


def test_empty_file_scores_zero_recall_not_an_error(tmp_path):
    p = tmp_path / "tags.csv"
    p.write_text(",".join(TAG_COLUMNS) + "\n")
    assert read_tags(str(p)) == []
    s = score.score_events([], [T("r1", 1.0, "Trnje", "shot")], TEAMS).by_type["shot"]
    assert s.recall == 0.0 and s.precision is None and s.f1 is None and s.band == "not scored"


def test_tags_file_errors_are_clear(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("tag_id,team,event_type\nm1,Trnje,shot\n")
    with pytest.raises(SchemaError, match="neither video_time_s nor match_clock"):
        read_tags(str(p))


def test_clock_reading():
    assert clock_s("39:12") == 2352 and clock_s("120+1") == 7260 and clock_s("6'") == 360
    assert clock_s("") is None and clock_s("HT") is None


def _events_ref():
    return {"mode": "events", "teams": TEAMS, "_events": [T("r1", 100.0, "Trnje", "shot", "saved"),
                                                         T("r2", 200.0, "Lokomotiva", "corner")]}


def test_a_correction_that_breaks_a_correct_tag_is_counted_as_broke():
    ref = _events_ref()
    original = [T("m1", 100.5, "Trnje", "shot", "saved"), T("m2", 205.0, "Lokomotiva", "corner")]
    corrected = [T("m1", 100.5, "Lokomotiva", "shot", "saved"), T("m2", 200.4, "Lokomotiva", "corner")]
    log = [{"correction_id": "c1", "tag_id": "m1", "field": "team", "old_value": "Trnje",
            "new_value": "Lokomotiva", "reason": "kit"},
           {"correction_id": "c2", "tag_id": "m2", "field": "video_time_s", "old_value": "205.0",
            "new_value": "200.4", "reason": "kick taken at 200.4"}]
    out = score.classify_corrections(original, corrected, log, ref)
    assert out["counts"]["broke"] == 1 and out["counts"]["fixed"] == 1
    assert out["top5"][0]["correction_id"] == "c1"     # the break leads the list
    assert out["effect"]["f1_change"] == 0.0


def test_new_tags_and_missed_errors():
    ref = _events_ref()
    original = [T("m1", 100.5, "Trnje", "shot", "saved"), T("m9", 400.0, "Trnje", "shot")]
    corrected = original + [T("n1", 200.0, "Lokomotiva", "corner")]
    log = [{"correction_id": "c1", "tag_id": "NEW", "field": "row", "old_value": "", "new_value": "n1"}]
    out = score.classify_corrections(original, corrected, log, ref)
    assert out["counts"]["new right"] == 1 and out["missed_errors"] == 1 and out["missed_ids"] == ["m9"]


def test_key_moments_found_by_type_team_player_and_clock():
    ref = {"teams": {"PAL": [], "SUN": []}, "key_moments": [
        {"id": "k1", "clock": "39", "team": "PAL", "event_type": "shot", "player_name": "José Manuel López"},
        {"id": "k2", "clock": "86", "team": "PAL", "event_type": "shot", "outcome": "woodwork"}]}
    tags = [Tag("a", None, 1, "PAL", "shot", "saved", "", "López", "39:40"),
            Tag("b", None, 2, "PAL", "shot", "woodwork", "", "", "88:30")]
    km = score.key_moments(tags, ref)
    assert km["found_ids"] == ["k1"] and km["missed_ids"] == ["k2"] and km["recall"] == 0.5


def test_verdict_agreement_prints_both_texts():
    v = score.verdict_agreement({"text": "m", "mechanism": "box defence", "team_favoured": "SUN",
                                 "decisive_unit": "goalkeeper"},
                                {"text": "r", "mechanism": "box defence", "team_favoured": "SUN",
                                 "decisive_unit": "back five"})
    assert v["score"] == 2 and v["machine_text"] == "m" and v["reference_text"] == "r"


def test_verified_numbers_use_the_reference_label_where_the_machine_missed():
    ref = {"mode": "counts", "teams": {"PAL": [], "SUN": []},
           "counts": [{"metric": "corners", "team": "PAL", "period": "1H", "value": 2},
                      {"metric": "corners", "team": "SUN", "period": "1H", "value": 1}]}
    tags = [T("a", 1, "PAL", "corner"), T("b", 2, "PAL", "corner")]
    rows = score.verified_numbers(tags, ref)
    assert [(r["team"], r["source_label"]) for r in rows] == [
        ("PAL", "Corrected by Astra after checking the video"), ("SUN", "Our MatchIQ report (verified)")]


def test_bands():
    assert score.band(0.96) == "client-ready" and score.band(0.96, False) == "analyst-assist"
    assert score.band(0.8) == "analyst-assist" and score.band(0.5) == "not ready"
