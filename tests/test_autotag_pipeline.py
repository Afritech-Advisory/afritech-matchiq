"""autotag: broadcast handling, the whole-match run (synthetic video, stub detector), pack and finish."""
import csv
import json
import os
import shutil

import cv2
import numpy as np
import pytest

from afritech_matchdata.autotag import broadcast as bc
from afritech_matchdata.autotag import pipeline as ap
from afritech_matchdata.autotag.pack import PackError, build, check_blind
from afritech_matchdata.autotag.schema import CORRECTION_COLUMNS, TAG_COLUMNS
from afritech_matchdata.keyframe import Ball, KeyFrame, Player
from afritech_matchdata.pipeline.run import FrameResult


def test_clock_and_score_parsing():
    assert bc.parse_clock("PAL 0-0 SUN 38:59") == 2339
    assert bc.parse_clock("105:03") == 6303 and bc.parse_clock("12:75") is None and bc.parse_clock("") is None
    assert bc.parse_score("PAL 1 - 0 SUN 38:59") == (1, 0)
    assert bc.parse_score("38:59") is None


def test_clock_fit_rejects_outliers_and_falls_back_to_kickoff():
    reads = [(100.0 + i, 600.0 + i) for i in range(8)] + [(120.0, 3000.0)]
    f = bc.fit_clock(1, reads, None)
    assert f.source == "scoreboard" and f.offset_s == 500.0 and f.n_reads == 8
    g = bc.fit_clock(2, [], kickoff_video_s=30.0)
    assert g.source.startswith("kick-off") and g.clock(30.0) == 45 * 60
    with pytest.raises(ValueError):
        bc.fit_clock(3, [], None)
    assert bc.clock_text(2832, 1) == "45+2:12" and bc.clock_text(600, 1) == "10:00"


def test_replay_is_a_clockless_football_stretch_next_to_a_wipe():
    s = []
    for t in range(0, 10):
        s.append({"t": t, "cut": t == 0, "grass": 0.8, "clock": 600 + t})
    s.append({"t": 10, "cut": True, "grass": 0.05, "clock": None})          # wipe
    for t in range(11, 16):
        s.append({"t": t, "cut": t == 11, "grass": 0.8, "clock": None})      # replay
    for t in range(16, 20):
        s.append({"t": t, "cut": t == 16, "grass": 0.8, "clock": 616 + t})
    kinds = [(g.kind, g.start_s, g.end_s) for g in bc.segments(s)]
    assert kinds == [("live", 0, 9), ("graphics", 10, 10), ("replay", 11, 15), ("live", 16, 19)]


def test_score_change_needs_confirmation():
    reads = [(t, (0, 0)) for t in range(5)] + [(5, (1, 0))] + [(6, (0, 0))] + [(t, (0, 1)) for t in range(7, 11)]
    assert bc.score_changes(reads) == [(7, 1)]


class StubPipe:
    """Stands in for the detector: a ball flying at the goal in frames 4-6 of each second-half sample."""

    def frame(self, bgr, *, match_id, period, video_file, frame_index, video_time_s, **kw):
        players = [Player("Red", 60 + i * 5, 10 + i * 6, confidence=0.9) for i in range(5)] + \
                  [Player("Blue", 85 + i * 3, 12 + i * 8, confidence=0.9) for i in range(5)]
        k = int(round(video_time_s * 2)) % 10
        bx = {4: 80.0, 5: 92.0, 6: 103.0}.get(k, 50.0)
        kf = KeyFrame(match_id=match_id, period=period, source="auto_video", players=players,
                      ball=Ball(bx, 34.0, None, 0.8), video_file=video_file, video_frame_index=frame_index,
                      video_time_s=video_time_s, attacking_direction="right", confidence="estimated",
                      homography=np.eye(3).tolist(), calibration_confidence=0.9)
        return FrameResult(kf, "ok", 10, 10)


class NoOCR:
    available = False


def _video(path, seconds=12, fps=10):
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 180))
    for i in range(seconds * fps):
        f = np.zeros((180, 320, 3), np.uint8)
        f[:] = (40, 150, 60)
        cv2.putText(f, str(i), (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        w.write(f)
    w.release()


@pytest.fixture
def match_dir(tmp_path, monkeypatch):
    _video(str(tmp_path / "h1.mp4"))
    json.dump({"match_id": "t", "title": "Red v Blue", "teams": {"Red": {"kit": "red"}, "Blue": {"kit": "blue"}},
               "camera": "broadcast", "videos": [{"file": "h1.mp4", "period": 1, "kickoff_video_s": 0}]},
              open(tmp_path / "match.json", "w"))
    monkeypatch.setattr(bc, "reprojection_error_m", lambda bgr, H: 0.2)
    return tmp_path


def test_whole_match_run_writes_every_output(match_dir):
    run = ap.MatchRun(str(match_dir), fps=2.0, pipe=StubPipe(), reader=NoOCR()).run()
    auto = match_dir / "auto"
    for f in ("tags.csv", "timeline.csv", "numbers.csv", "keyframes.jsonl", "story.json", "run.json"):
        assert (auto / f).exists(), f
    rows = list(csv.DictReader(open(auto / "tags.csv")))
    assert tuple(rows[0].keys()) == TAG_COLUMNS
    shots = [r for r in rows if r["event_type"] == "shot"]
    assert shots and all(r["team"] == "Red" and r["source_label"].startswith("Estimated automatically") for r in shots)
    assert float(shots[0]["x"]) > 70             # Red attack the goal in view: Blue's line is deeper
    assert run["covered_periods"] == ["1H"] and run["compute"]["wall_min_per_match_hour"] is not None
    assert "yellow_card" in run["not_detected"] and run["ocr"].startswith("not installed")
    story = json.load(open(auto / "story.json"))
    assert story["verdict"] is None              # under ten key moments: nothing printed


def test_frames_over_one_metre_give_no_positions(match_dir, monkeypatch):
    monkeypatch.setattr(bc, "reprojection_error_m", lambda bgr, H: 1.4)
    run = ap.MatchRun(str(match_dir), fps=2.0, pipe=StubPipe(), reader=NoOCR()).run()
    assert run["n_tags"] == 0 and run["registration"]["per_period"]["1"]["refused"] > 0


def test_missing_footage_is_named(tmp_path):
    json.dump({"match_id": "x", "teams": {}, "videos": [{"file": "full.mp4", "period": 1}]},
              open(tmp_path / "match.json", "w"))
    with pytest.raises(FileNotFoundError, match="footage is not in the folder"):
        ap.load_match(str(tmp_path))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_pack_is_blind_and_complete(match_dir, tmp_path):
    ap.MatchRun(str(match_dir), fps=2.0, pipe=StubPipe(), reader=NoOCR()).run()
    out = tmp_path / "pack"
    made = build(str(match_dir), str(out))
    for f in ("README.txt", "match.json", "tags.csv", "timeline.csv", "numbers.csv", "corrections_template.csv",
              "keyframes/keyframes.json", "brand/palette_and_fonts.txt"):
        assert (out / f).exists(), f
    assert made["keyframes"] == made["clips"] > 0 and made["video_low"] == 1
    assert next(csv.reader(open(out / "corrections_template.csv"))) == list(CORRECTION_COLUMNS)
    (out / "reference.json").write_text("{}")
    with pytest.raises(PackError):
        check_blind(str(out))


def test_finish_scores_astra_and_writes_verified_numbers(match_dir, tmp_path):
    from afritech_matchdata.autotag.finish import finish
    ap.MatchRun(str(match_dir), fps=2.0, pipe=StubPipe(), reader=NoOCR()).run()
    tags = list(csv.DictReader(open(match_dir / "auto" / "tags.csv")))
    shot = next(r for r in tags if r["event_type"] == "shot")
    ref = {"match_id": "t", "mode": "events", "teams": {"Red": [], "Blue": []},
           "events": [{"tag_id": "r1", "video_time_s": float(shot["video_time_s"]), "period": 1, "team": "Red",
                       "event_type": "shot", "outcome": "saved", "x": 95, "y": 50}],
           "key_moments": [], "verdict": {"text": "r"}}
    json.dump(ref, open(tmp_path / "ref.json", "w"))
    astra = tmp_path / "astra"
    astra.mkdir()
    for r in tags:
        if r["tag_id"] == shot["tag_id"]:
            r["outcome"] = "saved"
    with open(astra / "corrected_tags.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, TAG_COLUMNS)
        w.writeheader()
        w.writerows(tags)
    with open(astra / "corrections_log.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, CORRECTION_COLUMNS)
        w.writeheader()
        w.writerow({"correction_id": "c1", "tag_id": shot["tag_id"], "field": "outcome", "old_value": "",
                    "new_value": "saved", "reason": "keeper parries", "evidence_time_s": shot["video_time_s"],
                    "confidence_high_medium_low": "high"})
    json.dump({"mode": "app", "plan": "Plus", "andrew_minutes": 20,
               "phases": [{"name": "check", "start": "2026-12-15T10:00:00", "end": "2026-12-15T10:30:00"}]},
              open(astra / "astra_run.json", "w"))
    out = tmp_path / "out"
    res = finish(str(astra), str(match_dir), str(tmp_path / "ref.json"), str(out), "Red v Blue")
    for f in ("score_code.json", "score_astra.json", "corrections_scored.csv", "verified_numbers.csv",
              "scorecard.csv", "scorecard.pdf"):
        assert (out / f).exists(), f
    assert res["corrections"]["neutral"] == 1     # outcome is not part of the match: neither fixed nor broke
    cost = json.load(open(out / "score_astra.json"))["astra_cost"]
    assert "not testable in the app" in cost["note"] and cost["astra_wall_min"] == 30.0


def test_score_without_a_run_writes_a_not_run_scorecard(tmp_path):
    import json as _json
    from afritech_matchdata.autotag.__main__ import main
    (tmp_path / "m").mkdir()
    ref = tmp_path / "reference.json"
    ref.write_text(_json.dumps({"mode": "counts", "teams": {}, "counts": []}))
    out = tmp_path / "out"
    assert main(["score", str(tmp_path / "m"), "--reference", str(ref), "--out", str(out), "--label", "X"]) == 2
    assert "not run" in (out / "scorecard.csv").read_text()
    assert (out / "scorecard.pdf").stat().st_size > 1000
